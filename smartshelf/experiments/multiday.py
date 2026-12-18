"""Several days in a row from ONE calibration and ONE starting count (added after the method
review of 2026-12-18).

    python -m experiments.multiday            # 200 shelves x 5 days, test seeds 1,400,000+
    python -m experiments.multiday --quick    # 40 shelves
    python -m experiments.multiday --tuning   # seeds 50,000+ (checks only, never results)

The single-day runs (run_all, camera_study) start every day from the true count, a fresh
calibration and a plate with no misplaced boxes: as if staff recounted, tidied and
recalibrated every morning.  Here a shelf runs DAYS opening days of 12 h back to back (the
nights, with no traffic, are left out; the 24 h temperature cycle still runs) with the
traffic of the single-day runs per 12 h.  Nobody acts on alerts.  Scored per 12 h day.

Variants:
  nominal        4 slots, misplacements, half of the misplaced boxes are never taken back
  all_fixed      the same, but staff always take a misplaced box back within 2 h
  one_slot       1 slot, no misplacements (weight only)
Systems: weight only (W), weight + camera (F, nominal camera), camera only (C).
Expiry dates (nominal variant): the ledger starts from what staff typed at installation
(nothing in the "no date entry" rows), then follows each system's count changes.
"""
from __future__ import annotations

import argparse
import os
import time
from multiprocessing import Pool

import numpy as np

from core.camfusion import FusedCounter, VisionCounter, replay_dates
from experiments.camera_study import CATALOG, _changes_from_core, _level_fn, _res
from experiments.evaluate import bootstrap_mean, displayed_count_at
from experiments.mc import save
from experiments.pipeline import run_day
from sim.camera import camera_params, observe
from sim.config import load_params

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "results", "mc")
DAYS = 5
DAY_S = 12 * 3600.0
DATE_VARIANTS = {
    "weight, no date entry":                 ("W", dict(use_entry=False, use_verify=False, use_ocr=False)),
    "weight + dates keyed (install, restock)": ("W", dict(use_entry=True, use_verify=False, use_ocr=False)),
    "… + staff check returns":               ("W", dict(use_entry=True, use_verify=True, use_ocr=False)),
    "weight + camera reads dates":           ("F", dict(use_entry=True, use_verify=False, use_ocr=True)),
    "weight + camera + staff check returns": ("F", dict(use_entry=True, use_verify=True, use_ocr=True)),
    "camera only, reads dates":              ("C", dict(use_entry=True, use_verify=False, use_ocr=True)),
}


def overrides(days, fix_prob=None):
    ov = {"environment.day_length_h": 12 * days, "traffic.events_per_day": 20 * days,
          "disturbances.bumps_per_day": 3 * days, "disturbances.presses_per_day": 2 * days,
          "traffic.misplace_per_day": 1.0 * days}
    if fix_prob is not None:
        ov["traffic.misplace_fix_prob"] = fix_prob
    return ov


def _blocks(sl, res, stock, days):
    """Per 12 h day: share of seconds the shown count is right, and right at the end of the day."""
    out = []
    for b in range(days):
        times = np.arange(b * DAY_S + 0.5, (b + 1) * DAY_S, 1.0)
        shown = displayed_count_at(res["events"], stock, times)
        true = sl.true_count_at(times)
        tend = np.array([(b + 1) * DAY_S - 1.0])
        eod = int(displayed_count_at(res["events"], stock, tend)[0]) == int(sl.true_count_at(tend)[0])
        out.append((float(np.mean(shown == true)), bool(eod)))
    return out


def _foreign_at_end(sl, days):
    own = sl.product["id"]
    steps = sorted((ev.t_settle, d) for ev in sl.truth for (prod, d, _e, _l) in ev.moved if prod != own)
    out = []
    for b in range(days):
        tend = (b + 1) * DAY_S
        out.append(sum(d for t, d in steps if t <= tend))
    return out


def _shelf(args):
    seed, variant, days = args
    p0 = load_params()
    fcfg = {k.split(".", 1)[1]: v for k, v in p0.items() if k.startswith("fusion.")}
    c = camera_params(p0)
    if variant == "one_slot":
        o = run_day(seed, overrides=overrides(days), n_slots=1, misplace=False)
        s = o["slots"][0]
        return {"seed": seed, "variant": variant, "slots": [{"W": _blocks(s["slot"], s["res"], o["stock"], days)}]}
    fix = 1.0 if variant == "all_fixed" else None
    o = run_day(seed, overrides=overrides(days, fix), n_slots=4, misplace=True, keep_trace=True, date_seed=seed)
    stock, fs = o["stock"], o["fs"]
    cals = {s["product"]["id"]: (s["cal"]["mu_hat"], s["cal"]["sigma_hat"]) for s in o["slots"]}
    out = {"seed": seed, "variant": variant, "slots": []}
    for i, s in enumerate(o["slots"]):
        sl, cal, P = s["slot"], s["cal"], s["P"]
        own = s["product"]["id"]
        others = {k: v for k, v in cals.items() if k != own}
        T = sl.tl.duration_s
        checks = np.arange(60.0, T, 60.0)
        obs, snaps = observe(sl, CATALOG, c, np.random.default_rng([seed, i, 7]))
        rt = [t for t, kind, _ in sl.ui_inputs if kind == "restock"]
        F = FusedCounter(own, stock, sl.reorder, cal, others, P, c, fcfg).run(
            s["res"]["events"], obs, snaps, _level_fn(s["raw"], cal, fs), checks, rt)
        C = VisionCounter(own, stock, sl.reorder).run(obs, snaps, c)
        rec = {"product": own, "W": _blocks(sl, s["res"], stock, days), "F": _blocks(sl, _res(F), stock, days),
               "C": _blocks(sl, _res(C), stock, days), "foreign_end": _foreign_at_end(sl, days),
               "alerts_W": len(s["res"]["alerts"]), "alerts_F": len(F.alerts)}
        if variant == "nominal":
            hours = np.arange(3600.0, T + 1.0, 3600.0)

            def truth_at(t, sl=sl):
                v = sl.date_steps[0][1]
                for ts, d in sl.date_steps:
                    if ts <= t:
                        v = d
                    else:
                        break
                return list(v)

            ch = {"W": _changes_from_core(s["res"]["events"]), "F": F.changes, "C": C.changes}
            true0 = list(sl.date_steps[0][1])
            rec["dates"] = {}
            for name, (sys_, kw) in DATE_VARIANTS.items():
                init = true0 if kw["use_entry"] else [None] * len(true0)   # what staff typed at installation
                sc = replay_dates(ch[sys_], sl.ui_inputs, init, check_times=hours, truth_at=truth_at, **kw)
                rec["dates"][name] = [sc[b * 12:(b + 1) * 12] for b in range(days)]
        out["slots"].append(rec)
    return out


def summarise(rs, days):
    res = {}
    for variant in ("nominal", "all_fixed", "one_slot"):
        sub = [sl for r in rs if r["variant"] == variant for sl in r["slots"]]
        if not sub:
            continue
        v = {"slot_runs": len(sub)}
        for sys_ in ("W", "F", "C"):
            if sys_ not in sub[0]:
                continue
            v[sys_] = []
            for b in range(days):
                tc = bootstrap_mean([x[sys_][b][0] for x in sub])
                eod = sum(x[sys_][b][1] for x in sub) / len(sub)
                v[sys_].append({"day": b + 1, "time_correct": tc, "end_of_day_correct": eod})
            if variant != "one_slot":
                v[sys_ + "_by_product"] = {
                    pid: [bootstrap_mean([x[sys_][b][0] for x in sub if x["product"] == pid])[0] for b in range(days)]
                    for pid in CATALOG}
        if variant != "one_slot":
            v["foreign_on_plate_end"] = [float(np.mean([x["foreign_end"][b] for x in sub])) for b in range(days)]
        if variant == "nominal":
            v["dates"] = {}
            for name in DATE_VARIANTS:
                rows = []
                for b in range(days):
                    # clustered by slot-run: one mean per slot and day, bootstrap over slots
                    acc = bootstrap_mean([np.mean([s_[0] for s_ in x["dates"][name][b]]) for x in sub])
                    early = bootstrap_mean([np.mean([s_[1] for s_ in x["dates"][name][b]]) for x in sub])
                    early_k = bootstrap_mean([np.mean([s_[2] for s_ in x["dates"][name][b]]) for x in sub])
                    rows.append({"day": b + 1, "right_date": acc, "earliest_right": early, "earliest_known_right": early_k})
                v["dates"][name] = rows
        res[variant] = v
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--tuning", action="store_true")
    a = ap.parse_args()
    n = 40 if a.quick else 200
    s4 = 50_000 if a.tuning else 1_400_000
    s1 = 55_000 if a.tuning else 1_450_000
    jobs = ([(s4 + i, "nominal", DAYS) for i in range(n)] + [(s4 + i, "all_fixed", DAYS) for i in range(n)]
            + [(s1 + i, "one_slot", DAYS) for i in range(n)])
    t0 = time.time()
    with Pool() as pool:
        rs = pool.map(_shelf, jobs, chunksize=2)
    res = {"days": DAYS, "shelves_per_variant": n, "seeds_4slot": [s4, s4 + n - 1], "seeds_1slot": [s1, s1 + n - 1]}
    res.update(summarise(rs, DAYS))
    res["seconds"] = time.time() - t0
    save(os.path.join(OUT, "multiday_tuning.json" if a.tuning else "multiday.json"), res)
    for variant in ("nominal", "all_fixed", "one_slot"):
        v = res[variant]
        for sys_ in ("W", "F", "C"):
            if sys_ in v:
                print(f"{variant:9s} {sys_} " + "  ".join(f"d{x['day']} {x['time_correct'][0]*100:.1f}%/{x['end_of_day_correct']*100:.0f}%"
                                                         for x in v[sys_]))
        if "foreign_on_plate_end" in v:
            print(f"{variant:9s} misplaced boxes on a plate at day end: " + " ".join(f"{x:.2f}" for x in v["foreign_on_plate_end"]))
    for name, rows in res["nominal"]["dates"].items():
        print(f"dates {name:42s} " + "  ".join(f"d{x['day']} {x['right_date'][0]*100:.0f}%/{x['earliest_right'][0]*100:.0f}%/"
                                                 f"{x['earliest_known_right'][0]*100:.0f}%" for x in rows))
    print(f"done in {res['seconds']:.0f}s")


if __name__ == "__main__":
    main()
