// Mirrors core/slotcore.py.  Keep the arithmetic order identical (parity test).
// Build with -ffp-contract=off and without -ffast-math.
#include "slotcore.h"

#include <math.h>
#include <string.h>

static const int32_t RAIL_HI = 8388607;
static const int32_t RAIL_LO = -8388608;
enum { FAULT_NODATA = 1, FAULT_RAIL, FAULT_STUCK, FAULT_NEGATIVE };
enum { RECOUNT_AMBIGUOUS = 1, RECOUNT_ABS, RECOUNT_RESYNC };
enum { EV_RESYNC = 1, EV_SHIFT_TRIGGER = 2, EV_OFFSET_MATCH = 4 };

static int32_t rnd(double x) { return x >= 0 ? (int32_t)floor(x + 0.5) : -(int32_t)floor(-x + 0.5); }
static int iround_pos(double x) { return (int)floor(x + 0.5); }
static int imax(int a, int b) { return a > b ? a : b; }

void SlotCore::init(const SSParams& P, const SSCal& cal, const SSOther* oth, int n_oth, int32_t initial_count,
                    const SSNvs* restore) {
  double fs = P.fs;
  Nw = imax(2, iround_pos(P.window_s * fs));
  config_error = 0;
  if (Nw > SS_MAX_WINDOW) {
    Nw = SS_MAX_WINDOW;
    config_error = 1;
  }
  Nst = imax(1, iround_pos((P.stable_s > P.settle_s ? P.stable_s : P.settle_s) * fs));
  Na = imax(1, iround_pos(P.after_s * fs));
  abs_n = imax(1, iround_pos(P.abs_interval_s * fs));
  over_n = imax(1, iround_pos(P.overload_hold_s * fs));
  miss_n = P.fault_missing_n;
  rep_n = P.fault_repeat_n;
  neg_g = -P.fault_neg_frac * P.capacity_g;
  capacity = P.capacity_g;
  reorder = P.reorder_level;
  nsig = P.accept_nsig;
  band_frac = P.band_frac;
  gate = P.abs_sd_gate;
  recount_n = P.recount_n;
  kmax = P.misplace_kmax;
  hold_s = P.unknown_hold_s;
  add_hold_k = P.add_hold_k;
  Nhold = iround_pos(P.add_hold_s * fs);
  if (Nhold < 0) Nhold = 0;
  bad_n = P.fault_confirm_n > 1 ? P.fault_confirm_n : 1;
  busy_s = P.busy_alert_s;

  tare = cal.tare_counts;
  K = cal.K_hat;
  mu = cal.mu_hat;
  s = cal.sigma_hat;
  p = cal.p;
  sm = cal.sigma_m;
  var_thr = P.var_k * cal.var_idle;
  shift_thr = P.shift_h * cal.sigma_w;
  double md1 = 5.0 * sqrt(2.0) * sm, md2 = 0.2 * P.mu_min;
  min_delta = md1 > md2 ? md1 : md2;
  alpha = 1.0 / (P.ref_tau_s * fs);
  n_others = n_oth > SS_MAX_OTHERS ? SS_MAX_OTHERS : n_oth;
  for (int i = 0; i < n_others; i++) others[i] = oth[i];

  m0 = m1 = m2 = 0.0;
  med_n = 0;
  for (int i = 0; i < SS_MAX_WINDOW; i++) buf[i] = 0.0;
  pos = 0;
  filled = 0;
  mean = 0.0;
  var = 0.0;
  state = SS_WARMUP;
  init_pending = true;
  resync = false;
  ref = 0.0;
  baseline = 0.0;
  quiet = 0;
  qmean = 0.0;
  acc_sum = 0.0;
  acc_n = 0;
  t_onset = 0.0;
  t_settled = 0.0;
  trig = 0;
  abs_ctr = 0;
  busy_alerted = false;
  rebase = 0;
  count = initial_count;
  uncertain = false;
  n_offsets = 0;
  mismatch = 0;
  recount_latched = false;
  recon_n = -1;
  recon_ctr = 0;
  fault = false;
  fault_reason = 0;
  bad = 0;
  missing = 0;
  repeat = 0;
  last_raw = 0;
  have_last = false;
  saved_ref = 0.0;
  over_ctr = 0;
  over_latched = false;
  ev_head = ev_n = 0;
  al_head = al_n = 0;
  nvs_dirty = 0;
  if (restore) {
    count = restore->count;
    uncertain = restore->uncertain != 0;
    tare = restore->tare;
    saved_ref = restore->ref;
    n_offsets = restore->n_offsets > SS_MAX_OFFSETS ? SS_MAX_OFFSETS : restore->n_offsets;
    for (int i = 0; i < n_offsets; i++) {
      offsets[i] = restore->offsets[i];
      offsets[i].t_added = -1.0;   // a record still on hold restarts its hold at the first sample
    }
    rebase = restore->rebase;
    init_pending = false;
    resync = true;
    baseline = saved_ref;
  }
  persist();
}

void SlotCore::alert(double t, int code, double a, double b) {
  int idx = (al_head + al_n) % SS_QUEUE;
  if (al_n == SS_QUEUE) {  // full: drop oldest
    al_head = (al_head + 1) % SS_QUEUE;
    al_n--;
  }
  alq[idx].t = t;
  alq[idx].code = code;
  alq[idx].a = a;
  alq[idx].b = b;
  al_n++;
}

void SlotCore::push_event(const SSEvent& e) {
  int idx = (ev_head + ev_n) % SS_QUEUE;
  if (ev_n == SS_QUEUE) {
    ev_head = (ev_head + 1) % SS_QUEUE;
    ev_n--;
  }
  evq[idx] = e;
  ev_n++;
}

bool SlotCore::pop_event(SSEvent* e) {
  if (ev_n == 0) return false;
  *e = evq[ev_head];
  ev_head = (ev_head + 1) % SS_QUEUE;
  ev_n--;
  return true;
}

bool SlotCore::pop_alert(SSAlert* a) {
  if (al_n == 0) return false;
  *a = alq[al_head];
  al_head = (al_head + 1) % SS_QUEUE;
  al_n--;
  return true;
}

void SlotCore::persist() {
  double r = !(resync || init_pending) ? ref : saved_ref;
  nvs.count = count;
  nvs.uncertain = uncertain ? 1 : 0;
  nvs.tare = tare;
  nvs.ref = r;
  nvs.n_offsets = n_offsets;
  for (int i = 0; i < n_offsets; i++) nvs.offsets[i] = offsets[i];
  nvs.rebase = rebase;
  nvs_dirty++;
}

void SlotCore::add_offset(double t, double mass, double sd, int kind, int pid) {
  if (n_offsets < SS_MAX_OFFSETS) {
    offsets[n_offsets].mass = mass;
    offsets[n_offsets].sd = sd;
    offsets[n_offsets].kind = kind;
    offsets[n_offsets].pid = pid;
    offsets[n_offsets].t_added = t;
    offsets[n_offsets].alerted = 0;
    n_offsets++;
  } else {
    uncertain = true;
    alert(t, SS_UNKNOWN_CHANGE, mass, 0.0);
  }
}

void SlotCore::check_pending(double t) {
  bool merge = false;
  for (int i = 0; i < n_offsets; i++) {
    SSOffset& o = offsets[i];
    if (o.alerted == 0) {
      if (o.t_added < 0.0) {
        o.t_added = t;
      } else if (t - o.t_added >= hold_s) {
        o.alerted = 1;
        if (o.kind == 0) {
          alert(t, SS_POSSIBLE_MISPLACE, o.pid, o.mass);
        } else {
          uncertain = true;
          alert(t, SS_UNKNOWN_CHANGE, o.mass, 0.0);
          merge = true;
        }
        persist();
      }
    }
  }
  if (merge) {
    merge_unexplained();
    persist();
  }
}

void SlotCore::merge_unexplained() {
  int first = -1;
  int j = 0;
  while (j < n_offsets) {
    if (offsets[j].kind == 1 && offsets[j].alerted != 0) {
      if (first < 0) {
        first = j;
      } else {
        offsets[first].mass += offsets[j].mass;
        pop_offset(j);
        continue;
      }
    }
    j++;
  }
  if (first >= 0 && fabs(offsets[first].mass) < min_delta) pop_offset(first);
}

int SlotCore::first_of_pid(int j) const {
  int32_t pid = offsets[j].pid;
  for (int i = 0; i < n_offsets; i++)
    if (offsets[i].kind == 0 && offsets[i].pid == pid) return i;
  return -1;
}

void SlotCore::pop_records(int j, int m) {
  if (m == 1) {
    pop_offset(j);
    return;
  }
  int32_t pid = offsets[j].pid;
  int i = j;
  while (m > 0 && i < n_offsets) {
    if (offsets[i].kind == 0 && offsets[i].pid == pid) {
      pop_offset(i);
      m--;
    } else {
      i++;
    }
  }
}

void SlotCore::drop_explained_misplaced(double level) {
  if (misplaced_mass() == 0.0 || !gated(count)) return;
  double x = level / mu;
  int32_t na = rnd(x);
  if (na == count && fabs(x - na) <= nsig * abs_sd(na)) {
    int w = 0;
    for (int i = 0; i < n_offsets; i++)
      if (offsets[i].kind != 0) offsets[w++] = offsets[i];
    n_offsets = w;
  }
}

double SlotCore::offset_mass() const {
  double tot = 0.0;
  for (int i = 0; i < n_offsets; i++) tot += offsets[i].mass;
  return tot;
}

bool SlotCore::has_unexplained() const {
  for (int i = 0; i < n_offsets; i++)
    if (offsets[i].kind == 1) return true;
  return false;
}

double SlotCore::abs_sd(int32_t n) const {
  double g = s / mu;
  double r = sm / mu;
  return sqrt(n * g * g * (1.0 + n / p) + 2.0 * r * r);
}

bool SlotCore::gated(int32_t n) const { return abs_sd(n) < gate; }

double SlotCore::misplaced_mass() const {
  double tot = 0.0;
  for (int i = 0; i < n_offsets; i++)
    if (offsets[i].kind == 0) tot += offsets[i].mass;
  return tot;
}

bool SlotCore::has_pending() const {
  for (int i = 0; i < n_offsets; i++)
    if (offsets[i].alerted == 0) return true;
  return false;
}

int32_t SlotCore::n_abs(double level) const { return rnd((level - misplaced_mass()) / mu); }

void SlotCore::process(double t, int32_t raw, bool valid) {
  if (!valid) {
    missing++;
    if (missing > miss_n && !fault) enter_fault(t, FAULT_NODATA);
    return;
  }
  missing = 0;
  if (have_last && raw == last_raw)
    repeat++;
  else
    repeat = 1;
  last_raw = raw;
  have_last = true;
  double g = ((double)raw - tare) / K;
  int reason = 0;
  if (raw >= RAIL_HI || raw <= RAIL_LO)
    reason = FAULT_RAIL;
  else if (repeat >= rep_n)
    reason = FAULT_STUCK;
  else if (g < neg_g)
    reason = FAULT_NEGATIVE;
  if (reason != 0) {
    if (!fault) {
      if (reason == FAULT_STUCK) {
        enter_fault(t, reason);
      } else {
        bad++;
        if (bad >= bad_n) enter_fault(t, reason);
      }
    }
    return;
  }
  bad = 0;
  if (fault) exit_fault();
  step(t, g);
}

void SlotCore::enter_fault(double t, int reason) {
  fault = true;
  fault_reason = reason;
  alert(t, SS_SENSOR_FAULT, reason, 0.0);
  if (state == SS_ACTIVE || state == SS_SETTLING || resync || init_pending) {
    if (!init_pending) saved_ref = baseline;
  } else {
    saved_ref = ref;
  }
  state = SS_FAULT;
}

void SlotCore::exit_fault() {
  fault = false;
  med_n = 0;
  filled = 0;
  pos = 0;
  over_ctr = 0;
  if (!init_pending) {
    resync = true;
    baseline = saved_ref;
  }
  state = SS_WARMUP;
}

void SlotCore::step(double t, double g) {
  if (n_offsets > 0) check_pending(t);
  m0 = m1;
  m1 = m2;
  m2 = g;
  if (med_n < 3) med_n++;
  double x;
  if (med_n == 3) {
    double a = m0, b = m1, c = m2;
    if (a > b) {
      double tmp = a;
      a = b;
      b = tmp;
    }
    if (b > c) b = c;
    x = a > b ? a : b;
  } else {
    x = g;
  }
  bool has_old = filled == Nw;
  double x_old = buf[pos];
  buf[pos] = x;
  pos++;
  if (pos == Nw) pos = 0;
  if (filled < Nw) filled++;
  if (filled < Nw) return;
  double sum = 0.0;
  for (int i = 0; i < Nw; i++) sum += buf[i];
  double mn = sum / Nw;
  double v = 0.0;
  for (int i = 0; i < Nw; i++) {
    double d = buf[i] - mn;
    v += d * d;
  }
  double vr = v / Nw;
  mean = mn;
  var = vr;

  if (mn > capacity) {
    over_ctr++;
    if (over_ctr >= over_n && !over_latched) {
      over_latched = true;
      alert(t, SS_OVERLOAD, mn, 0.0);
    }
  } else {
    over_ctr = 0;
    if (over_latched && mn < 0.95 * capacity) over_latched = false;
  }

  if (state == SS_WARMUP) {
    state = SS_ACTIVE;
    quiet = 0;
    t_onset = t;
    trig = 0;
    busy_alerted = false;
  }
  if ((state == SS_ACTIVE || state == SS_SETTLING) && !busy_alerted && t - t_onset >= busy_s) {
    busy_alerted = true;
    alert(t, SS_SLOT_BUSY, t - t_onset, 0.0);
  }
  if (state == SS_STABLE) {
    if (has_old) ref += alpha * (x_old - ref);
    bool tv = vr > var_thr;
    bool ts = fabs(mn - ref) > shift_thr;
    if (tv || ts) {
      state = SS_ACTIVE;
      t_onset = t;
      baseline = ref;
      quiet = 0;
      trig = tv ? 1 : 2;
      busy_alerted = false;
      return;
    }
    abs_ctr++;
    if (abs_ctr >= abs_n) {
      abs_ctr = 0;
      abs_check(t, ref);
    }
    return;
  }
  if (state == SS_ACTIVE) {
    if (vr <= var_thr) {
      if (quiet == 0 || fabs(mn - qmean) > shift_thr) {
        qmean = mn;
        quiet = 1;
      } else {
        quiet++;
      }
      if (quiet >= Nst) {
        state = SS_SETTLING;
        t_settled = t;
        acc_sum = 0.0;
        acc_n = 0;
      }
    } else {
      quiet = 0;
    }
    return;
  }
  if (state == SS_SETTLING) {
    if (vr > var_thr || fabs(mn - qmean) > shift_thr) {
      state = SS_ACTIVE;
      quiet = 0;
      return;
    }
    acc_sum += x;
    acc_n++;
    if (acc_n >= Na) {
      double after = acc_sum / acc_n;
      if (!init_pending && !resync && rebase == 0 && acc_n < Na + Nhold) {
        double d = after - baseline;
        if (d > 0.0 && rnd(d / mu) >= add_hold_k) return;
      }
      finish(t, after);
    }
  }
}

void SlotCore::pop_offset(int idx) {
  for (int i = idx; i < n_offsets - 1; i++) offsets[i] = offsets[i + 1];
  n_offsets--;
}

void SlotCore::finish(double t, double after) {
  state = SS_STABLE;
  abs_ctr = 0;
  if (init_pending || rebase != 0) {
    bool rz = rebase == 2;
    init_pending = false;
    resync = false;
    rebase = 0;
    ref = after;
    if (rz)
      rezero(after);
    else
      drop_explained_misplaced(after);
    persist();
    return;
  }
  bool was_resync = resync;
  resync = false;
  double delta = after - baseline;
  ref = after;
  if (fabs(delta) < min_delta) {
    if (was_resync) abs_check(t, after);
    persist();
    return;
  }
  int32_t k = rnd(delta / mu);
  double res = delta - k * mu;
  int32_t ak = k < 0 ? -k : k;
  double vk = 2.0 * sm * sm + ak * s * s + (double)(k * k) * s * s / p;
  double band = nsig * sqrt(vk);
  int status;
  if (k == 0)
    status = SS_UNKNOWN;
  else if (band >= band_frac * mu)
    status = SS_AMBIGUOUS;
  else if (fabs(res) <= band)
    status = SS_OK;
  else
    status = SS_UNKNOWN;
  if (status == SS_OK && count + k < 0) status = SS_AMBIGUOUS;
  int32_t old = count;
  int32_t applied = 0;
  int32_t flags = 0;
  // Composite hypothesis (see slotcore.py).
  int best = -1;
  int32_t bestk = 0;
  double bestz = 0.0, bestr = 0.0;
  for (int j = 0; j < n_offsets; j++) {
    if (offsets[j].kind == 1 && offsets[j].alerted != 0) continue;
    double d2 = delta + offsets[j].mass;
    int32_t k2 = rnd(d2 / mu);
    double r2 = d2 - k2 * mu;
    int32_t ak2 = k2 < 0 ? -k2 : k2;
    double v2 = offsets[j].sd * offsets[j].sd + 2.0 * sm * sm + ak2 * s * s + (double)(k2 * k2) * s * s / p;
    double sd2 = sqrt(v2);
    if (nsig * sd2 < band_frac * mu && count + k2 >= 0) {
      double z = fabs(r2) / sd2;
      if (z <= nsig && (best < 0 || z < bestz)) {
        best = j;
        bestz = z;
        bestk = k2;
        bestr = r2;
      }
    }
  }
  int bestm = 1;
  for (int j = 0; j < n_offsets; j++) {
    if (offsets[j].kind != 0 || first_of_pid(j) != j) continue;
    double msum = offsets[j].mass;
    double vsum = offsets[j].sd * offsets[j].sd;
    int m = 1;
    for (int i = j + 1; i < n_offsets; i++) {
      if (offsets[i].kind != 0 || offsets[i].pid != offsets[j].pid) continue;
      msum += offsets[i].mass;
      vsum += offsets[i].sd * offsets[i].sd;
      m++;
      double d2 = delta + msum;
      int32_t k2 = rnd(d2 / mu);
      double r2 = d2 - k2 * mu;
      int32_t ak2 = k2 < 0 ? -k2 : k2;
      double v2 = vsum + 2.0 * sm * sm + ak2 * s * s + (double)(k2 * k2) * s * s / p;
      double sd2 = sqrt(v2);
      if (nsig * sd2 < band_frac * mu && count + k2 >= 0) {
        double z = fabs(r2) / sd2;
        if (z <= nsig && (best < 0 || z < bestz)) {
          best = j;
          bestz = z;
          bestk = k2;
          bestr = r2;
          bestm = m;
        }
      }
    }
  }
  if (best >= 0 && status == SS_OK && bestz >= fabs(res) / sqrt(vk)) best = -1;
  if (best >= 0) status = SS_UNKNOWN;
  if (status == SS_UNKNOWN) {
    if (best >= 0) {
      pop_records(best, bestm);
      count += bestk;
      applied = bestk;
      res = bestr;
      status = bestk != 0 ? SS_OK : SS_CLEARED;
      flags |= EV_OFFSET_MATCH;
    } else if (delta > 0.0) {
      int bo = -1, bk = 0;
      double bz = 0.0;
      for (int j = 0; j < n_others; j++) {
        double mb = others[j].mu, sb = others[j].sigma;
        for (int kb = 1; kb <= kmax; kb++) {
          double z = fabs(delta - kb * mb) / sqrt(kb * sb * sb + 2.0 * sm * sm);
          if (z <= nsig && (bo < 0 || z < bz)) {
            bo = j;
            bz = z;
            bk = kb;
          }
        }
      }
      if (bo >= 0) {
        double mb = others[bo].mu, sb = others[bo].sigma;
        status = SS_MISPLACED;
        add_offset(t, bk * mb, sqrt(bk * sb * sb), 0, others[bo].pid);
      } else {
        add_offset(t, delta, 0.0, 1, -1);
      }
    } else {
      add_offset(t, delta, 0.0, 1, -1);
    }
  } else if (status == SS_OK) {
    count += k;
    applied = k;
  } else {
    int32_t nc = count + k;
    count = nc > 0 ? nc : 0;
    applied = count - old;
    uncertain = true;
    alert(t, SS_RECOUNT_NEEDED, RECOUNT_AMBIGUOUS, k);
  }
  SSEvent e;
  e.t_onset = t_onset;
  e.t_settled = t_settled;
  e.t_emit = t;
  e.delta = delta;
  e.k = applied;
  e.residual = res;
  e.status = status;
  e.count = count;
  e.flags = flags | (was_resync ? EV_RESYNC : 0) | (trig == 2 ? EV_SHIFT_TRIGGER : 0);
  push_event(e);
  if (count != old) {
    mismatch = 0;
    recount_latched = false;
    if (old > reorder && count <= reorder) alert(t, SS_LOW_STOCK, count, reorder);
  }
  if (was_resync && applied != 0) {
    uncertain = true;
    if (gated(count) && n_abs(after) == count) {
      uncertain = false;
    } else {
      alert(t, SS_RECOUNT_NEEDED, RECOUNT_RESYNC, applied);
      recount_latched = true;
    }
  } else {
    abs_check(t, after);
  }
  if (count == 0 && n_offsets == 0 && fabs(after) <= 3.0 * sm) rezero(after);
  persist();
}

void SlotCore::abs_check(double t, double level) {
  if (has_pending()) return;
  if (!gated(count)) {
    mismatch = 0;
    recon_ctr = 0;
    return;
  }
  double x = (level - misplaced_mass()) / mu;
  int32_t na = rnd(x);
  if (uncertain) {
    if (na >= 0 && gated(na) && fabs(x - na) <= nsig * abs_sd(na)) {
      if (na == recon_n) {
        recon_ctr++;
      } else {
        recon_n = na;
        recon_ctr = 1;
      }
      if (recon_ctr >= recount_n) reconcile(t, na);
    } else {
      recon_ctr = 0;
    }
    return;
  }
  if (na != count) {
    mismatch++;
    if (mismatch >= recount_n && !recount_latched) {
      recount_latched = true;
      alert(t, SS_RECOUNT_NEEDED, RECOUNT_ABS, na);
    }
  } else {
    mismatch = 0;
  }
}

void SlotCore::reconcile(double t, int32_t na) {
  int32_t old = count;
  count = na;
  int w = 0;
  for (int i = 0; i < n_offsets; i++)
    if (offsets[i].kind == 0) offsets[w++] = offsets[i];
  n_offsets = w;
  uncertain = false;
  mismatch = 0;
  recon_ctr = 0;
  recount_latched = false;
  SSEvent e;
  e.t_onset = t;
  e.t_settled = t;
  e.t_emit = t;
  e.delta = 0.0;
  e.k = na - old;
  e.residual = 0.0;
  e.status = SS_RECONCILED;
  e.count = count;
  e.flags = 0;
  push_event(e);
  if (old > reorder && count <= reorder) alert(t, SS_LOW_STOCK, count, reorder);
  persist();
}

void SlotCore::rezero(double level) {
  tare += level * K;
  for (int i = 0; i < Nw; i++) buf[i] -= level;
  m0 -= level;
  m1 -= level;
  m2 -= level;
  ref -= level;
}

void SlotCore::confirm_empty(double t) {
  (void)t;
  count = 0;
  n_offsets = 0;
  uncertain = false;
  mismatch = 0;
  recount_latched = false;
  recon_n = -1;
  recon_ctr = 0;
  if (state == SS_STABLE) {
    rezero(ref);
  } else {
    rebase = 2;
    if (fault && fault_reason == FAULT_NEGATIVE && have_last) tare = (double)last_raw;
  }
  persist();
}

bool SlotCore::set_count(double t, int32_t n) {
  (void)t;
  if (n < 0) return false;
  count = n;
  uncertain = false;
  int w = 0;
  for (int i = 0; i < n_offsets; i++)
    if (offsets[i].kind == 0) offsets[w++] = offsets[i];
  n_offsets = w;
  mismatch = 0;
  recount_latched = false;
  recon_n = -1;
  recon_ctr = 0;
  if (state == SS_STABLE)
    drop_explained_misplaced(ref);
  else
    rebase = 1;
  persist();
  return true;
}
