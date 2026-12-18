// Smart Shelf Sensor Kit - ESP32 firmware.
// 4 x (load cell + HX711) -> shared core (core_c/slotcore.cpp) -> counts, events, alerts.
// Serves the same dashboard and JSON API as the Python simulator (dashboard/server.py).
//
// Serial commands (115200 baud), slot s = 1..4:
//   status                      print every slot
//   tare s                      record 120 s of the EMPTY slot (zero + noise level)
//   ref s <grams>               put the reference mass on, then run this (10 s average)
//   item s                      put ONE item alone on the plate, run, take it off; repeat p times
//   done s <count>              finish calibration; <count> = items now on the plate (usually 0)
//   cancel s                    stop a calibration job (the slot counts again)
//   count s <n>                 enter a hand recount (n >= 0)
//   empty s                     confirm the slot is empty (re-zero)
//   reorder s <n>               LOW_STOCK level
//   name s <product name>       the product shown on the dashboard, e.g. name 1 Biogesic 500 mg (up to 47 bytes)
//   forget s                    erase the slot's stored state and calibration
// A slot that was never calibrated is not run (no counts, no alerts) until 'done s'.
#include <Arduino.h>
#include <Preferences.h>
#include <WebServer.h>
#include <WiFi.h>
#include <math.h>
#include <stdlib.h>

#include "config.h"
#include "esp_timer.h"
#include "dashboard_html.h"
#include "hx711.h"
#include "slotcore.h"
#include "slotname.h"

struct SlotConf {
  SSCal cal;
  float capacity_g;
  int32_t reorder;
  int32_t calibrated;
  char name[48];   // product name typed by staff (47 bytes of UTF-8)
};

static HX711Reader hx[N_SLOTS];
static SlotCore core[N_SLOTS];
static SlotConf conf[N_SLOTS];
static Preferences prefs;
static WebServer web(80);
static int last_dirty[N_SLOTS];
static SSNvs last_saved[N_SLOTS];
static uint32_t last_save_ms[N_SLOTS];
#define REF_ONLY_SAVE_MS 600000UL   // a change of the slowly tracked zero point alone is saved at most every 10 min
static uint32_t last_sample_ms[N_SLOTS];
static double wsum[N_SLOTS];
static int wn[N_SLOTS];

// ------------------------------------------------------------------ recent history for the API
#define HIST 240
struct HistPt { float t, w; int16_t count; };
static HistPt hist[N_SLOTS][HIST];
static int hist_n[N_SLOTS], hist_head[N_SLOTS];
#define LOGN 40
struct EvLog { int slot; SSEvent e; };
struct AlLog { int slot; SSAlert a; };
static EvLog evlog[LOGN];
static AlLog allog[LOGN];
static int ev_n = 0, ev_head = 0, al_n = 0, al_head = 0;

static const char* STATE_NAMES[] = {"WARMUP", "STABLE", "ACTIVE", "SETTLING", "FAULT"};
static const char* STATUS_NAMES[] = {"OK", "AMBIGUOUS", "UNKNOWN", "MISPLACED", "CLEARED", "RECONCILED"};
static const char* ALERT_NAMES[] = {"", "LOW_STOCK", "UNKNOWN_CHANGE", "POSSIBLE_MISPLACE", "RECOUNT_NEEDED",
                                    "SENSOR_FAULT", "OVERLOAD", "SLOT_BUSY"};

// ------------------------------------------------------------------ calibration job
enum { CAL_NONE = 0, CAL_IDLE, CAL_REF, CAL_ITEM };
#define CAL_IDLE_MAX 1200
static struct {
  int mode = CAL_NONE, slot = -1, need = 0, got = 0;
  double sum = 0, ref_g = 0;
  int32_t idle[CAL_IDLE_MAX];
  int n_idle = 0;
  float items[64];
  int n_items = 0;
  bool active[N_SLOTS] = {false, false, false, false};
} cj;

// 64-bit microsecond timer: does not wrap like millis() does after 49.7 days
static double now_s() { return esp_timer_get_time() / 1e6; }

static void default_conf(int s) {
  SlotConf& c = conf[s];
  memset(&c, 0, sizeof(c));
  c.capacity_g = 5000;
  c.reorder = 5;
#ifdef WOKWI
  // Wokwi 5 kg HX711: raw 0..2100 for 0..5 kg, noise-free.  Demo product: 100 g boxes.
  c.cal.tare_counts = 0;
  c.cal.K_hat = 2100.0 / 5000.0;
  c.cal.var_idle = 1.0;
  c.cal.sigma_m = 0.5;
  c.cal.sigma_w = 0.5;
  c.cal.mu_hat = 100.0;
  c.cal.sigma_hat = 1.5;
  c.cal.p = 25;
  c.calibrated = 1;
#else
  c.cal.K_hat = 429.5;  // 1 mV/V, 5 kg cell (DERIVED) until calibrated
  c.cal.var_idle = 0.4;
  c.cal.sigma_m = 0.35;
  c.cal.sigma_w = 0.35;
  c.cal.mu_hat = 30;
  c.cal.sigma_hat = 0.6;
  c.cal.p = 25;
  c.calibrated = 0;
#endif
  snprintf(c.name, sizeof(c.name), "Slot %d", s + 1);
}

static SSParams params_for(int s) {
  SSParams P = CORE_PARAMS;  // from core_params.h (frozen thresholds)
  P.fs = SAMPLE_RATE_SPS;
  P.settle_s = 4.0 / SAMPLE_RATE_SPS;
  P.capacity_g = conf[s].capacity_g;
  P.reorder_level = conf[s].reorder;
  double mu_min = conf[s].cal.mu_hat;
  for (int j = 0; j < N_SLOTS; j++)
    if (conf[j].calibrated) mu_min = fmin(mu_min, conf[j].cal.mu_hat);
  P.mu_min = mu_min;
#ifdef WOKWI
  P.fault_repeat_n = 1000000;  // Wokwi readings are noise-free: identical values are normal there
#endif
  return P;
}

static void start_core(int s, int32_t count, bool restore) {
  SSOther others[N_SLOTS];
  int n = 0;
  for (int j = 0; j < N_SLOTS; j++)  // product ids are 1-based, as in the API
    if (j != s && conf[j].calibrated) others[n++] = {j + 1, conf[j].cal.mu_hat, conf[j].cal.sigma_hat};
  SSParams P = params_for(s);
  SSNvs nv;
  bool have = false;
  if (restore) {
    char ns[16];
    snprintf(ns, sizeof(ns), "slot%d", s + 1);
    prefs.begin(ns, true);
    have = prefs.getBytesLength("nvs") == sizeof(SSNvs) && prefs.getBytes("nvs", &nv, sizeof(nv)) == sizeof(nv);
    prefs.end();
  }
  core[s].init(P, conf[s].cal, others, n, count, have ? &nv : nullptr);
  if (core[s].config_error) Serial.printf("slot %d: SETTINGS ERROR - window longer than SS_MAX_WINDOW\n", s + 1);
  last_dirty[s] = core[s].nvs_dirty;
  last_saved[s] = core[s].nvs;
  last_save_ms[s] = millis();
  Serial.printf("slot %d: core started (%s), count=%d\n", s + 1, have ? "restored from NVS" : "fresh", (int)core[s].count);
}

static void save_conf(int s) {
  char ns[16];
  snprintf(ns, sizeof(ns), "slot%d", s + 1);
  prefs.begin(ns, false);
  prefs.putBytes("conf", &conf[s], sizeof(SlotConf));
  prefs.end();
}

// Product name typed by staff; cleaned so it is safe inside the JSON the dashboard reads.
static bool set_slot_name(int s, const char* text) {
  char tmp[sizeof(conf[0].name)];
  if (clean_slot_name(text, tmp, sizeof(tmp)) == 0) return false;
  memcpy(conf[s].name, tmp, sizeof(tmp));
  save_conf(s);
  return true;
}

static void load_conf(int s) {
  char ns[16];
  snprintf(ns, sizeof(ns), "slot%d", s + 1);
  prefs.begin(ns, true);
  bool ok = prefs.getBytesLength("conf") == sizeof(SlotConf) && prefs.getBytes("conf", &conf[s], sizeof(SlotConf)) == sizeof(SlotConf);
  prefs.end();
  if (!ok) default_conf(s);
}

static bool same_but_ref(const SSNvs& a, const SSNvs& b) {
  if (a.count != b.count || a.uncertain != b.uncertain || a.tare != b.tare || a.n_offsets != b.n_offsets ||
      a.rebase != b.rebase)
    return false;
  for (int i = 0; i < a.n_offsets; i++) {
    const SSOffset &x = a.offsets[i], &y = b.offsets[i];
    if (x.mass != y.mass || x.sd != y.sd || x.kind != y.kind || x.pid != y.pid || x.alerted != y.alerted) return false;
  }
  return true;
}

// Flash wear: write when the count, flags, zero or records change; a change of the tracked
// zero point alone (most settles) only every REF_ONLY_SAVE_MS.
static void persist(int s, bool force = false) {
  if (core[s].nvs_dirty == last_dirty[s]) return;
  const SSNvs& nv = core[s].nvs;
  if (!force && same_but_ref(nv, last_saved[s])) {
    if (nv.ref == last_saved[s].ref || millis() - last_save_ms[s] < REF_ONLY_SAVE_MS) return;
  }
  last_dirty[s] = core[s].nvs_dirty;
  last_saved[s] = nv;
  last_save_ms[s] = millis();
  char ns[16];
  snprintf(ns, sizeof(ns), "slot%d", s + 1);
  prefs.begin(ns, false);
  prefs.putBytes("nvs", &core[s].nvs, sizeof(SSNvs));
  prefs.end();
}

// ------------------------------------------------------------------ calibration maths (mirrors core/calibrate.py)
static double med3(double a, double b, double c) {
  if (a > b) { double t = a; a = b; b = t; }
  if (b > c) b = c;
  return a > b ? a : b;
}

static void finish_idle_stats(int s) {
  // Streams over the idle recording: one float buffer (4.8 KB, static) and no large stack
  // arrays (the Arduino loop task has only ~8 KB of stack).
  SSCal& cal = conf[s].cal;
  int n = cj.n_idle;
  if (n < 50) return;
  static float m[CAL_IDLE_MAX];
  double g0 = 0, g1 = 0;
  for (int i = 0; i < n; i++) {
    double g = (cj.idle[i] - cal.tare_counts) / cal.K_hat;
    m[i] = (float)((i >= 2) ? med3(g0, g1, g) : g);
    g0 = g1;
    g1 = g;
  }
  SSParams P = params_for(s);
  int Nw = (int)floor(P.window_s * P.fs + 0.5), Na = (int)floor(P.after_s * P.fs + 0.5);
  double vs = 0;
  int vc = 0;
  for (int i = 0; i + Nw <= n; i++) {
    double mu = 0, v = 0;
    for (int j = 0; j < Nw; j++) mu += m[i + j];
    mu /= Nw;
    for (int j = 0; j < Nw; j++) v += (m[i + j] - mu) * (m[i + j] - mu);
    vs += v / Nw;
    vc++;
  }
  cal.var_idle = vs / vc;
  auto block_mean = [&](int b, int B) {
    double a = 0;
    for (int j = 0; j < B; j++) a += m[b * B + j];
    return a / B;
  };
  auto block_sd = [&](int B) {  // two passes, no array of means
    int nb = n / B;
    if (nb < 3) return 0.0;
    double mm = 0, ss = 0;
    for (int b = 0; b < nb; b++) mm += block_mean(b, B);
    mm /= nb;
    for (int b = 0; b < nb; b++) {
      double d = block_mean(b, B) - mm;
      ss += d * d;
    }
    return sqrt(ss / (nb - 1));
  };
  cal.sigma_m = block_sd(Na);
  cal.sigma_w = block_sd(Nw);
}

static void cal_sample(int s, int32_t raw) {
  if (cj.mode == CAL_NONE || cj.slot != s) return;
  if (cj.mode == CAL_IDLE) {
    // ignore the first 5 s after the job starts, as core/calibrate.py does
    if (cj.got < (int)(5 * SAMPLE_RATE_SPS)) {
      cj.got++;
      return;
    }
    if (cj.n_idle < CAL_IDLE_MAX) cj.idle[cj.n_idle++] = raw;
  }
  cj.sum += raw;
  if (++cj.got < cj.need) return;
  SSCal& cal = conf[s].cal;
  double mean = cj.sum / (cj.mode == CAL_IDLE ? cj.got - (int)(5 * SAMPLE_RATE_SPS) : cj.got);
  if (cj.mode == CAL_IDLE) {
    cal.tare_counts = mean;
    Serial.printf("slot %d: tare = %.1f counts. Now place the reference mass and type: ref %d <grams>\n", s + 1, mean, s + 1);
  } else if (cj.mode == CAL_REF) {
    cal.K_hat = (mean - cal.tare_counts) / cj.ref_g;
    finish_idle_stats(s);
    Serial.printf("slot %d: K_hat = %.3f counts/g, idle var %.3f g^2, sigma_m %.3f g. Remove it; then 'item %d' per item.\n",
                  s + 1, cal.K_hat, cal.var_idle, cal.sigma_m, s + 1);
  } else if (cj.mode == CAL_ITEM) {
    float w = (mean - cal.tare_counts) / cal.K_hat;
    if (cj.n_items < 64) cj.items[cj.n_items++] = w;
    Serial.printf("slot %d: item %d = %.2f g. Take it off and place the next, or 'done %d <count>'.\n", s + 1, cj.n_items, w, s + 1);
  }
  cj.mode = CAL_NONE;
}

static void cal_start(int s, int mode, double seconds, double ref_g = 0) {
  if (cj.slot >= 0 && cj.slot != s && cj.active[cj.slot]) {
    Serial.printf("slot %d is being calibrated: 'done %d <count>' or 'cancel %d' first\n", cj.slot + 1, cj.slot + 1,
                  cj.slot + 1);
    return;
  }
  if (mode != CAL_IDLE && cj.slot != s) {
    Serial.printf("start with 'tare %d' (empty slot)\n", s + 1);
    return;
  }
  cj.mode = mode;
  cj.slot = s;
  cj.need = (int)(seconds * SAMPLE_RATE_SPS);
  cj.got = 0;
  cj.sum = 0;
  cj.ref_g = ref_g;
  if (mode == CAL_IDLE) {
    cj.n_idle = 0;
    cj.n_items = 0;
  }
  cj.active[s] = true;
  Serial.printf("slot %d paused for calibration (counting stops until 'done %d' or 'cancel %d')\n", s + 1, s + 1, s + 1);
}

static void cal_reset() {
  cj.mode = CAL_NONE;
  cj.slot = -1;
  cj.n_idle = 0;
  cj.n_items = 0;
  cj.got = 0;
  cj.sum = 0;
}

static void cal_cancel(int s) {
  if (!cj.active[s]) return;
  cj.active[s] = false;
  if (cj.slot == s) cal_reset();
  start_core(s, core[s].count, true);
  Serial.printf("slot %d: calibration cancelled, old calibration kept\n", s + 1);
}

static void cal_done(int s, int count) {
  SSCal& cal = conf[s].cal;
  if (cj.slot != s || !cj.active[s]) {
    Serial.printf("slot %d is not being calibrated (start with 'tare %d')\n", s + 1, s + 1);
    return;
  }
  if (cj.n_items < 2) {
    Serial.printf("slot %d: weigh at least 2 single items first ('item %d')\n", s + 1, s + 1);
    return;
  }
  {
    double m = 0, v = 0;
    for (int i = 0; i < cj.n_items; i++) m += cj.items[i];
    m /= cj.n_items;
    for (int i = 0; i < cj.n_items; i++) v += (cj.items[i] - m) * (cj.items[i] - m);
    cal.mu_hat = m;
    cal.sigma_hat = sqrt(v / (cj.n_items - 1));
    cal.p = cj.n_items;
  }
  conf[s].calibrated = 1;
  cj.active[s] = false;
  cal_reset();
  save_conf(s);
  for (int j = 0; j < N_SLOTS; j++) start_core(j, j == s ? count : core[j].count, j != s);
  Serial.printf("slot %d calibrated: mu_hat %.2f g, sigma_hat %.3f g (p=%d)\n", s + 1, cal.mu_hat, cal.sigma_hat, (int)cal.p);
}

// ------------------------------------------------------------------ serial commands
static void print_status() {
  for (int s = 0; s < N_SLOTS; s++)
    Serial.printf("slot %d [%s] count=%d%s state=%s weight=%.1f g mu_hat=%.2f %s\n", s + 1, conf[s].name, (int)core[s].count,
                  core[s].uncertain ? " (uncertain)" : "", STATE_NAMES[core[s].state], core[s].mean, conf[s].cal.mu_hat,
                  conf[s].calibrated ? "" : "(NOT CALIBRATED)");
}

static void handle_command(String line) {
  line.trim();
  char cmd[16] = {0};
  int s = 0;
  double v = 0;
  int n = sscanf(line.c_str(), "%15s %d %lf", cmd, &s, &v);
  s -= 1;
  bool slot_ok = n >= 2 && s >= 0 && s < N_SLOTS;
  bool count_ok = n == 3 && v >= 0 && v == floor(v) && v < 100000;   // a whole number was given
  String c(cmd);
  if (c == "status") print_status();
  else if (c == "tare" && slot_ok) { cal_start(s, CAL_IDLE, 120); Serial.println("recording the empty slot for 120 s..."); }
  else if (c == "ref" && slot_ok && v > 0) cal_start(s, CAL_REF, 10, v);
  else if (c == "item" && slot_ok) cal_start(s, CAL_ITEM, 3);
  else if (c == "done" && slot_ok && count_ok) cal_done(s, (int)v);
  else if (c == "cancel" && slot_ok) cal_cancel(s);
  else if (c == "count" && slot_ok && count_ok) { core[s].set_count(now_s(), (int)v); persist(s, true); }
  else if (c == "empty" && slot_ok) { core[s].confirm_empty(now_s()); persist(s, true); }
  else if (c == "reorder" && slot_ok && count_ok) { conf[s].reorder = (int)v; save_conf(s); start_core(s, core[s].count, true); }
  else if (c == "name" && slot_ok) {
    char word[16];
    int ss = 0, off = 0;
    sscanf(line.c_str(), "%15s %d %n", word, &ss, &off);
    if (off > 0 && set_slot_name(s, line.c_str() + off))
      Serial.printf("slot %d is now '%s'\n", s + 1, conf[s].name);
    else
      Serial.println("usage: name s <product name>, e.g. name 1 Biogesic 500 mg");
  }
  else if (c == "forget" && slot_ok) {
    char ns[16];
    snprintf(ns, sizeof(ns), "slot%d", s + 1);
    prefs.begin(ns, false);
    prefs.clear();
    prefs.end();
    if (cj.slot == s) cal_reset();
    cj.active[s] = false;
    default_conf(s);
    start_core(s, 0, false);
  } else Serial.println("commands: status | tare s | ref s g | item s | done s count | cancel s | count s n | empty s | reorder s n | name s text | forget s");
}

// ------------------------------------------------------------------ web API (same as dashboard/server.py)
static String clock_str(double t) {
  char b[16];
  long s = (long)t;
  snprintf(b, sizeof(b), "%02ld:%02ld:%02ld", (s / 3600) % 24, (s / 60) % 60, s % 60);
  return String(b);
}

static void api_state() {
  String j = "{\"device\":\"esp32\",\"time_s\":" + String(now_s(), 1) + ",\"clock\":\"" + clock_str(now_s()) + "\",\"slots\":[";
  for (int s = 0; s < N_SLOTS; s++) {
    char b[400];
    snprintf(b, sizeof(b),
             "%s{\"id\":%d,\"product\":\"%d\",\"name\":\"%s\",\"count\":%d,\"uncertain\":%s,\"state\":\"%s\",\"fault\":%s,"
             "\"weight_g\":%.1f,\"reorder\":%d,\"low\":%s,\"mu_hat_g\":%.2f,\"capacity_g\":%.0f,\"calibrated\":%s}",
             s ? "," : "", s + 1, s + 1, conf[s].name, (int)core[s].count, core[s].uncertain ? "true" : "false",
             STATE_NAMES[core[s].state], core[s].state == SS_FAULT ? "true" : "false", core[s].mean, (int)conf[s].reorder,
             core[s].count <= conf[s].reorder ? "true" : "false", conf[s].cal.mu_hat, conf[s].capacity_g,
             conf[s].calibrated ? "true" : "false");
    j += b;
  }
  j += "],\"events\":[";
  for (int i = 0; i < ev_n; i++) {
    const EvLog& L = evlog[(ev_head + ev_n - 1 - i) % LOGN];
    char b[200];
    snprintf(b, sizeof(b), "%s{\"t\":%.1f,\"clock\":\"%s\",\"slot\":%d,\"delta_g\":%.1f,\"k\":%d,\"status\":\"%s\",\"count\":%d}",
             i ? "," : "", L.e.t_emit, clock_str(L.e.t_emit).c_str(), L.slot, L.e.delta, (int)L.e.k, STATUS_NAMES[L.e.status],
             (int)L.e.count);
    j += b;
  }
  j += "],\"alerts\":[";
  for (int i = 0; i < al_n; i++) {
    const AlLog& L = allog[(al_head + al_n - 1 - i) % LOGN];
    char d[96];
    int pid = (int)L.a.a;   // POSSIBLE_MISPLACE: a = product id (1-based slot), b = grams
    if (L.a.code == SS_POSSIBLE_MISPLACE && pid >= 1 && pid <= N_SLOTS)
      snprintf(d, sizeof(d), "looks like %s (%.0f g)", conf[pid - 1].name, L.a.b);
    else
      snprintf(d, sizeof(d), "a=%.1f b=%.1f", L.a.a, L.a.b);
    char b[280];
    snprintf(b, sizeof(b), "%s{\"t\":%.1f,\"clock\":\"%s\",\"slot\":%d,\"type\":\"%s\",\"detail\":\"%s\"}",
             i ? "," : "", L.a.t, clock_str(L.a.t).c_str(), L.slot, ALERT_NAMES[L.a.code], d);
    j += b;
  }
  j += "]}";
  web.send(200, "application/json", j);
}

// Sends in small chunks from a fixed buffer (no large Strings on the heap).  With ?since=<t> only
// the newer points are sent: the dashboard asks for the full window once, then only for new points.
static char hbuf[512];
static int hlen;
static void hflush() {
  if (hlen) web.sendContent(hbuf);
  hlen = 0;
  hbuf[0] = 0;
}
static void hput(const char* fmt, double a = 0, double b = 0) {
  char tmp[64];
  snprintf(tmp, sizeof(tmp), fmt, a, b);
  int n = strlen(tmp);
  if (hlen + n >= (int)sizeof(hbuf)) hflush();
  memcpy(hbuf + hlen, tmp, n + 1);
  hlen += n;
}

static void api_history() {
  double win = web.hasArg("window") ? web.arg("window").toFloat() : 120;
  double since = web.hasArg("since") ? web.arg("since").toFloat() : -1e9;
  double t1 = now_s();
  web.setContentLength(CONTENT_LENGTH_UNKNOWN);
  web.send(200, "application/json", "");
  hlen = 0;
  hput("{\"time_s\":%.1f,\"window_s\":%.0f,\"slots\":[", t1, win);
  for (int s = 0; s < N_SLOTS; s++) {
    hput(s ? ",{\"id\":%.0f" : "{\"id\":%.0f", s + 1);
    for (int field = 0; field < 3; field++) {
      hput(field == 0 ? ",\"t\":[" : field == 1 ? "],\"w\":[" : "],\"count\":[");
      bool first = true;
      for (int i = 0; i < hist_n[s]; i++) {
        const HistPt& p = hist[s][(hist_head[s] + i) % HIST];
        if (p.t < t1 - win || p.t <= since) continue;
        double v = field == 0 ? p.t : field == 1 ? p.w : p.count;
        hput(first ? (field == 2 ? "%.0f" : "%.1f") : (field == 2 ? ",%.0f" : ",%.1f"), v);
        first = false;
      }
    }
    hput("],\"mu_hat_g\":%.2f}", conf[s].cal.mu_hat);
  }
  hput("]}");
  hflush();
  web.sendContent("");
}

static void api_slot_post() {
  // /api/slot/<id>/recount  {"n": 20}   or   /api/slot/<id>/empty   or   /api/slot/<id>/name {"name": "..."}
  String u = web.uri();
  int s = u.substring(10).toInt() - 1;
  if (s < 0 || s >= N_SLOTS) return web.send(400, "application/json", "{\"error\":\"slot\"}");
  if (u.endsWith("/recount")) {
    String body = web.arg("plain");
    int k = body.indexOf("\"n\"");
    int colon = k < 0 ? -1 : body.indexOf(':', k);
    if (colon < 0) return web.send(400, "application/json", "{\"error\":\"n missing\"}");
    const char* p = body.c_str() + colon + 1;
    while (*p == ' ') p++;
    char* end = nullptr;
    long n = strtol(p, &end, 10);
    // a whole number of 0 or more: rejects null, text, negatives and fractions
    if (end == p || n < 0 || n > 100000 || (*end != '}' && *end != ',' && *end != ' '))
      return web.send(400, "application/json", "{\"error\":\"count must be a whole number, 0 or more\"}");
    core[s].set_count(now_s(), (int32_t)n);
  } else if (u.endsWith("/empty")) {
    core[s].confirm_empty(now_s());
  } else if (u.endsWith("/name")) {
    // /api/slot/<id>/name  {"name": "Biogesic 500 mg"}
    char raw[160];
    if (!json_string_field(web.arg("plain").c_str(), "name", raw, sizeof(raw)) || !set_slot_name(s, raw))
      return web.send(400, "application/json", "{\"error\":\"name must be some text\"}");
    return web.send(200, "application/json", "{\"ok\":true}");
  } else {
    return web.send(404, "application/json", "{\"error\":\"not found\"}");
  }
  persist(s, true);
  web.send(200, "application/json", "{\"ok\":true}");
}

static void start_web() {
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  uint32_t t0 = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - t0 < 10000) delay(200);
  if (WiFi.status() == WL_CONNECTED) {
    Serial.printf("Wi-Fi connected, dashboard at http://%s/\n", WiFi.localIP().toString().c_str());
  } else {
    WiFi.mode(WIFI_AP);
    WiFi.softAP(AP_SSID, AP_PASS);
    Serial.printf("Access point '%s' started, dashboard at http://%s/\n", AP_SSID, WiFi.softAPIP().toString().c_str());
  }
  web.on("/", HTTP_GET, [] { web.send_P(200, "text/html", DASHBOARD_HTML); });
  web.on("/api/state", HTTP_GET, api_state);
  web.on("/api/history", HTTP_GET, api_history);
  web.onNotFound([] {
    if (web.method() == HTTP_POST && web.uri().startsWith("/api/slot/")) return api_slot_post();
    web.send(404, "application/json", "{\"error\":\"not found\"}");
  });
  web.begin();
}

// ------------------------------------------------------------------ main loop
static void drain(int s) {
  SSEvent e;
  SSAlert a;
  while (core[s].pop_event(&e)) {
    Serial.printf("EVENT slot=%d k=%+d delta=%.1f status=%s count=%d\n", s + 1, (int)e.k, e.delta, STATUS_NAMES[e.status], (int)e.count);
    evlog[(ev_head + ev_n) % LOGN] = {s + 1, e};
    if (ev_n < LOGN) ev_n++; else ev_head = (ev_head + 1) % LOGN;
  }
  while (core[s].pop_alert(&a)) {
    Serial.printf("ALERT slot=%d type=%s a=%.1f b=%.1f\n", s + 1, ALERT_NAMES[a.code], a.a, a.b);
    allog[(al_head + al_n) % LOGN] = {s + 1, a};
    if (al_n < LOGN) al_n++; else al_head = (al_head + 1) % LOGN;
  }
  persist(s);
}

void setup() {
  Serial.begin(115200);
  delay(200);
  Serial.println("\nSmart Shelf firmware");
  for (int s = 0; s < N_SLOTS; s++) {
    hx[s].begin(PIN_DT[s], PIN_SCK[s]);
    load_conf(s);
  }
  for (int s = 0; s < N_SLOTS; s++) start_core(s, 0, true);
  start_web();
  for (int s = 0; s < N_SLOTS; s++) last_sample_ms[s] = millis();
  Serial.println("READY");
}

void loop() {
  const uint32_t period_ms = (uint32_t)(1000.0 / SAMPLE_RATE_SPS);
  for (int s = 0; s < N_SLOTS; s++) {
    uint32_t now = millis();
#ifdef WOKWI
    if (now - last_sample_ms[s] < period_ms) continue;  // Wokwi's HX711 is always ready: pace it at the real rate
#endif
    if (hx[s].ready()) {
      int32_t raw = hx[s].read();
      last_sample_ms[s] = now;
      if (cj.active[s]) {
        cal_sample(s, raw);
        continue;
      }
      if (!conf[s].calibrated) continue;  // unwired or not yet set up: no counts, no alerts
      core[s].process(now_s(), raw, true);
      wsum[s] += ((double)raw - core[s].nvs.tare) / conf[s].cal.K_hat;
      wn[s]++;
      if (wn[s] >= (int)(SAMPLE_RATE_SPS / 2)) {  // 2 Hz history for the dashboard
        HistPt& p = hist[s][(hist_head[s] + hist_n[s]) % HIST];
        p.t = now_s();
        p.w = wsum[s] / wn[s];
        p.count = core[s].count;
        if (hist_n[s] < HIST) hist_n[s]++; else hist_head[s] = (hist_head[s] + 1) % HIST;
        wsum[s] = 0;
        wn[s] = 0;
      }
      drain(s);
    } else if (now - last_sample_ms[s] > period_ms + period_ms / 2) {
      // no data-ready: tell the core one conversion is missing (SENSOR_FAULT after > 3)
      last_sample_ms[s] += period_ms;
      if (!cj.active[s] && conf[s].calibrated) {
        core[s].process(now_s(), 0, false);
        drain(s);
      }
    }
  }
  web.handleClient();
  static String line;
  while (Serial.available()) {
    char ch = Serial.read();
    if (ch == '\n' || ch == '\r') {
      if (line.length()) handle_command(line);
      line = "";
    } else {
      line += ch;
    }
  }
  delay(1);
}
