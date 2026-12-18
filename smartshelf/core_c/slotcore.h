// Smart Shelf core: event detector, counter and alerts for ONE weighing slot.
// Portable C++ (no heap, no exceptions, no STL): builds for the host (shared library,
// called from Python through ctypes) and for the ESP32 firmware.
// Mirrors core/slotcore.py line by line; the golden-trace parity test checks it.
#pragma once
#include <stdint.h>

#define SS_MAX_WINDOW 128   // 1.5 s at 80 SPS = 120 samples
#define SS_MAX_OTHERS 8
#define SS_MAX_OFFSETS 16
#define SS_QUEUE 16         // drained after every sample

enum { SS_WARMUP = 0, SS_STABLE, SS_ACTIVE, SS_SETTLING, SS_FAULT };
enum { SS_OK = 0, SS_AMBIGUOUS, SS_UNKNOWN, SS_MISPLACED, SS_CLEARED, SS_RECONCILED };
enum { SS_LOW_STOCK = 1, SS_UNKNOWN_CHANGE, SS_POSSIBLE_MISPLACE, SS_RECOUNT_NEEDED, SS_SENSOR_FAULT, SS_OVERLOAD,
       SS_SLOT_BUSY };

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
  double fs, window_s, stable_s, after_s, settle_s, ref_tau_s, var_k, shift_h, accept_nsig, band_frac,
      abs_sd_gate;
  int32_t recount_n;
  double abs_interval_s;
  int32_t fault_missing_n, fault_repeat_n;
  double fault_neg_frac, overload_hold_s;
  int32_t misplace_kmax;
  double unknown_hold_s;
  int32_t add_hold_k;
  double add_hold_s;
  double capacity_g;
  int32_t reorder_level;
  double mu_min;
  int32_t fault_confirm_n;
  double busy_alert_s;
} SSParams;

typedef struct {
  double tare_counts, K_hat, var_idle, sigma_m, sigma_w, mu_hat, sigma_hat, p;
} SSCal;

typedef struct {
  int32_t pid;
  double mu, sigma;
} SSOther;

typedef struct {
  double t_onset, t_settled, t_emit, delta;
  int32_t k;
  double residual;
  int32_t status, count, flags;
} SSEvent;

typedef struct {
  double t;
  int32_t code;
  double a, b;
} SSAlert;

typedef struct {
  double mass, sd;
  int32_t kind, pid;
  double t_added;
  int32_t alerted;
} SSOffset;

typedef struct {
  int32_t count, uncertain;
  double tare, ref;
  int32_t n_offsets;
  SSOffset offsets[SS_MAX_OFFSETS];
  int32_t rebase;   // a manual count waits for the next settled weight (1 count, 2 empty)
} SSNvs;

#ifdef __cplusplus
}
#endif

class SlotCore {
 public:
  void init(const SSParams& P, const SSCal& cal, const SSOther* others, int n_others, int32_t initial_count,
            const SSNvs* restore);
  void process(double t, int32_t raw, bool valid);
  bool pop_event(SSEvent* e);
  bool pop_alert(SSAlert* a);
  void confirm_empty(double t);
  bool set_count(double t, int32_t n);   // false for n < 0 (nothing changed)

  // read-only state for dashboards
  int32_t count;
  bool uncertain;
  int state;
  double mean, var, ref;
  SSNvs nvs;
  int nvs_dirty;   // incremented whenever nvs changed (firmware writes flash then)
  int config_error;   // 1: settings need a window longer than SS_MAX_WINDOW (do not run this core)

 private:
  int Nw, Nst, Na, abs_n, over_n, miss_n, rep_n, reorder, recount_n, kmax, add_hold_k, Nhold, bad_n;
  double neg_g, capacity, nsig, band_frac, gate, hold_s, busy_s;
  double tare, K, mu, s, p, sm, var_thr, shift_thr, min_delta, alpha;
  SSOther others[SS_MAX_OTHERS];
  int n_others;
  double m0, m1, m2;
  int med_n;
  double buf[SS_MAX_WINDOW];
  int pos, filled;
  bool init_pending, resync;
  double baseline, qmean, acc_sum, t_onset, t_settled;
  int quiet, acc_n, trig, abs_ctr;
  bool busy_alerted;
  int rebase;
  SSOffset offsets[SS_MAX_OFFSETS];
  int n_offsets;
  int mismatch;
  bool recount_latched;
  int32_t recon_n;
  int recon_ctr;
  bool fault;
  int fault_reason, bad;
  int missing, repeat;
  int32_t last_raw;
  bool have_last;
  double saved_ref;
  int over_ctr;
  bool over_latched;
  SSEvent evq[SS_QUEUE];
  int ev_head, ev_n;
  SSAlert alq[SS_QUEUE];
  int al_head, al_n;

  void alert(double t, int code, double a, double b);
  void push_event(const SSEvent& e);
  void persist();
  double offset_mass() const;
  double misplaced_mass() const;
  bool has_pending() const;
  void reconcile(double t, int32_t na);
  bool has_unexplained() const;
  double abs_sd(int32_t n) const;
  bool gated(int32_t n) const;
  int32_t n_abs(double level) const;
  void enter_fault(double t, int reason);
  void exit_fault();
  void step(double t, double g);
  void finish(double t, double after);
  void abs_check(double t, double level);
  void rezero(double level);
  void pop_offset(int idx);
  void add_offset(double t, double mass, double sd, int kind, int pid);
  void check_pending(double t);
  void merge_unexplained();
  int first_of_pid(int j) const;
  void pop_records(int j, int m);
  void drop_explained_misplaced(double level);
};
