"""Print truth vs core events for one seed (tuning seeds only)."""
import sys
from experiments.pipeline import run_day
from experiments.evaluate import score_slot
from core.slotcore import STATUS_NAMES, ALERT_NAMES

seed = int(sys.argv[1])
o = run_day(seed)
s = o['slots'][0]
sl = s['slot']
sc = score_slot(sl, s['res'], o['stock'], s['product']['mu_g'], 5000, s['P']['reorder_level'])
print('time_correct', sc['time_correct'], 'false', sc['false_alerts'], 'cal mu_hat', s['cal']['mu_hat'], 'sm', s['cal']['sigma_m'])
rows = [(e.t0, f"T {e.kind:9s} t0={e.t0:8.1f} chg={e.t_change:8.1f} settle={e.t_settle:8.1f} k={e.k:+d} m={e.mass:7.1f} cnt={e.count_after}") for e in sl.truth]
rows += [(e[0], f"   C on={e[0]:8.1f} st={e[1]:8.1f} emit={e[2]:8.1f} d={e[3]:7.2f} k={e[4]:+d} res={e[5]:5.2f} {STATUS_NAMES[e[6]]} cnt={e[7]} fl={e[8]}") for e in s['res']['events']]
rows += [(a[0], f"   A {ALERT_NAMES[a[1]]} t={a[0]:.1f} {a[2]:.2f} {a[3]:.2f}") for a in s['res']['alerts']]
for _, r in sorted(rows): print(r)
