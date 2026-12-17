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
//   count s <n>                 enter a hand recount
//   empty s                     confirm the slot is empty (re-zero)
//   reorder s <n>               LOW_STOCK level
//   forget s                    erase the slot's stored state and calibration
#include <Arduino.h>
#include <Preferences.h>
#include <WebServer.h>
#include <WiFi.h>
#include <math.h>

#include "config.h"
#include "dashboard_html.h"
#include "hx711.h"
#include "slotcore.h"

struct SlotConf {
  SSCal cal;
  float capacity_g;
  int32_t reorder;
  int32_t calibrated;
  char name[24];
};

static HX711Reader hx[N_SLOTS];
static SlotCore core[N_SLOTS];
static SlotConf conf[N_SLOTS];
static Preferences prefs;
static WebServer web(80);
static int last_dirty[N_SLOTS];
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
                                    "SENSOR_FAULT", "OVERLOAD"};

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

static double now_s() { return millis() / 1000.0; }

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
  double mu_min = 1e9;
  for (int j = 0; j < N_SLOTS; j++) mu_min = fmin(mu_min, conf[j].cal.mu_hat);
  P.mu_min = mu_min;
#ifdef WOKWI
  P.fault_repeat_n = 1000000;  // Wokwi readings are noise-free: identical values are normal there
#endif
  return P;
}

static void start_core(int s, int32_t count, bool restore) {
  SSOther others[N_SLOTS];
  int n = 0;
  for (int j = 0; j < N_SLOTS; j++)
    if (j != s) others[n++] = {j, conf[j].cal.mu_hat, conf[j].cal.sigma_hat};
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
  last_dirty[s] = core[s].nvs_dirty;
  Serial.printf("slot %d: core started (%s), count=%d\n", s + 1, have ? "restored from NVS" : "fresh", (int)core[s].count);
}

static void save_conf(int s) {
  char ns[16];
  snprintf(ns, sizeof(ns), "slot%d", s + 1);
  prefs.begin(ns, false);
  prefs.putBytes("conf", &conf[s], sizeof(SlotConf));
  prefs.end();
}

static void load_conf(int s) {
  char ns[16];
  snprintf(ns, sizeof(ns), "slot%d", s + 1);
  prefs.begin(ns, true);
  bool ok = prefs.getBytesLength("conf") == sizeof(SlotConf) && prefs.getBytes("conf", &conf[s], sizeof(SlotConf)) == sizeof(SlotConf);
  prefs.end();
  if (!ok) default_conf(s);
}

static void persist(int s) {
  if (core[s].nvs_dirty == last_dirty[s]) return;
  last_dirty[s] = core[s].nvs_dirty;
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
  if (cj.mode == CAL_IDLE && cj.n_idle < CAL_IDLE_MAX) cj.idle[cj.n_idle++] = raw;
  cj.sum += raw;
  if (++cj.got < cj.need) return;
  SSCal& cal = conf[s].cal;
  double mean = cj.sum / cj.got;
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
}

static void cal_done(int s, int count) {
  SSCal& cal = conf[s].cal;
  if (cj.n_items >= 2) {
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
  String c(cmd);
  if (c == "status") print_status();
  else if (c == "tare" && slot_ok) { cal_start(s, CAL_IDLE, 120); Serial.println("recording the empty slot for 120 s..."); }
  else if (c == "ref" && slot_ok && v > 0) cal_start(s, CAL_REF, 10, v);
  else if (c == "item" && slot_ok) cal_start(s, CAL_ITEM, 3);
  else if (c == "done" && slot_ok) cal_done(s, (int)v);
  else if (c == "count" && slot_ok) { core[s].set_count(now_s(), (int)v); persist(s); }
  else if (c == "empty" && slot_ok) { core[s].confirm_empty(now_s()); persist(s); }
  else if (c == "reorder" && slot_ok) { conf[s].reorder = (int)v; save_conf(s); start_core(s, core[s].count, true); }
  else if (c == "forget" && slot_ok) {
    char ns[16];
    snprintf(ns, sizeof(ns), "slot%d", s + 1);
    prefs.begin(ns, false);
    prefs.clear();
    prefs.end();
    default_conf(s);
    start_core(s, 0, false);
  } else Serial.println("commands: status | tare s | ref s g | item s | done s count | count s n | empty s | reorder s n | forget s");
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
             "\"weight_g\":%.1f,\"reorder\":%d,\"low\":%s,\"mu_hat_g\":%.2f,\"capacity_g\":%.0f}",
             s ? "," : "", s + 1, s + 1, conf[s].name, (int)core[s].count, core[s].uncertain ? "true" : "false",
             STATE_NAMES[core[s].state], core[s].state == SS_FAULT ? "true" : "false", core[s].mean, (int)conf[s].reorder,
             core[s].count <= conf[s].reorder ? "true" : "false", conf[s].cal.mu_hat, conf[s].capacity_g);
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
    char b[200];
    snprintf(b, sizeof(b), "%s{\"t\":%.1f,\"clock\":\"%s\",\"slot\":%d,\"type\":\"%s\",\"detail\":\"a=%.1f b=%.1f\"}",
             i ? "," : "", L.a.t, clock_str(L.a.t).c_str(), L.slot, ALERT_NAMES[L.a.code], L.a.a, L.a.b);
    j += b;
  }
  j += "]}";
  web.send(200, "application/json", j);
}

static void api_history() {
  double win = web.hasArg("window") ? web.arg("window").toFloat() : 120;
  double t1 = now_s();
  String j = "{\"time_s\":" + String(t1, 1) + ",\"window_s\":" + String(win, 0) + ",\"slots\":[";
  for (int s = 0; s < N_SLOTS; s++) {
    String ts, ws, cs;
    for (int i = 0; i < hist_n[s]; i++) {
      const HistPt& p = hist[s][(hist_head[s] + i) % HIST];
      if (p.t < t1 - win) continue;
      if (ts.length()) { ts += ","; ws += ","; cs += ","; }
      ts += String(p.t, 1);
      ws += String(p.w, 1);
      cs += String(p.count);
    }
    j += (s ? "," : "") + String("{\"id\":") + (s + 1) + ",\"t\":[" + ts + "],\"w\":[" + ws + "],\"count\":[" + cs +
         "],\"mu_hat_g\":" + String(conf[s].cal.mu_hat, 2) + "}";
  }
  j += "]}";
  web.send(200, "application/json", j);
}

static void api_slot_post() {
  // /api/slot/<id>/recount  {"n": 20}   or   /api/slot/<id>/empty
  String u = web.uri();
  int s = u.substring(10).toInt() - 1;
  if (s < 0 || s >= N_SLOTS) return web.send(400, "application/json", "{\"error\":\"slot\"}");
  if (u.endsWith("/recount")) {
    String body = web.arg("plain");
    int k = body.indexOf("\"n\"");
    if (k < 0) return web.send(400, "application/json", "{\"error\":\"n\"}");
    core[s].set_count(now_s(), body.substring(body.indexOf(':', k) + 1).toInt());
  } else if (u.endsWith("/empty")) {
    core[s].confirm_empty(now_s());
  } else {
    return web.send(404, "application/json", "{\"error\":\"not found\"}");
  }
  persist(s);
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
      core[s].process(now / 1000.0, raw, true);
      wsum[s] += ((double)raw - core[s].nvs.tare) / conf[s].cal.K_hat;
      wn[s]++;
      if (wn[s] >= (int)(SAMPLE_RATE_SPS / 2)) {  // 2 Hz history for the dashboard
        HistPt& p = hist[s][(hist_head[s] + hist_n[s]) % HIST];
        p.t = now / 1000.0;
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
      if (!cj.active[s]) {
        core[s].process(now / 1000.0, 0, false);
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
