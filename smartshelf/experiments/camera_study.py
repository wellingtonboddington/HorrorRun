"""Camera study: weight only vs camera only vs weight + camera, and expiry-date tracking.

    python -m experiments.camera_study            # 1,000 test days (4 slots each) + blind-spot cases
    python -m experiments.camera_study --quick    # 100 days
    python -m experiments.camera_study --tuning   # tuning seeds (used while building, never for results)

Seeds: test days 1,200,000+, blind-spot cases 1,300,000+ (the mu x gamma grid moved to
1,600,000+ after the method review found it overlapped 1,200,000-1,200,249).
The weight core runs with its frozen thresholds.  The fusion rules were written before any
test run and checked on tuning seeds 30,000+ only.

Controls (added after the claims review, 2026-12-18), on the nominal camera:
  hand_only  - the camera reports hand visits but no boxes at all
  no_recog   - every seen box is reported as the slot's own product (no recognition)
  mismatch   - the real camera is worse (seen 0.6, product right 0.8, phantoms 0.1) than the
               rates the fusion assumes (nominal)
  cam_fast   - camera only, every box in view, snapshots every 10 s
Expiry dates are studied over several days in experiments/multiday.py.
"""
from __future__ import annotations

import argparse
import itertools
import os
import time
from multiprocessing import Pool

import numpy as np

from core import calibrate as cal_mod
from core import settings
from core.camfusion import FusedCounter, VisionCounter
from core.slotcore import SlotCore
from experiments.evaluate import aggregate, score_slot
from experiments.mc import save
from experiments.pipeline import run_day
from sim.camera import CamObs, camera_params, observe
from sim.config import derive, load_params, load_products
from sim.shelf import Item, SlotSim, simulate_setup

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "results", "mc")
CATALOG = ["A", "B", "C", "D"]
SEEN = [0.6, 0.75, 0.9, 0.97]
PID = [0.8, 0.9, 0.95, 0.99]
SETTINGS = ([{}] + [{"p_item_seen": a, "p_id": b} for a, b in itertools.product(SEEN, PID)]
            + [{"visible_capacity": 30}, {"visible_capacity": 30, "p_item_seen": 0.97, "p_id": 0.99}])
ALL_VISIBLE = len(SETTINGS) - 2          # index of "every box in view" (nominal accuracy)
MISMATCH_TRUE = {"p_item_seen": 0.6, "p_id": 0.8, "p_phantom": 0.1}
FAST = {"visible_capacity": 30, "snapshot_s": 10}
CONTROLS = ["hand_only", "no_recog", "mismatch", "cam_fast"]


def _level_fn(raw, cal, fs):
    g = (raw.astype(float) - cal["tare_counts"]) / cal["K_hat"]
    n = int(fs)
    blocks = g[: len(g) // n * n].reshape(-1, n).mean(axis=1)
    return lambda t: float(blocks[max(0, min(len(blocks) - 1, int(t) - 1))])


def _res(counter):
    return {"events": counter.events, "alerts": counter.alerts, "final_count": counter.count}


def _changes_from_core(events):
    return [(e[2], e[0], e[4], [], []) for e in events if e[4] != 0]


def _day(seed):
    p = load_params()
    o = run_day(seed, n_slots=4, misplace=True, keep_trace=True, date_seed=seed)
    fs, stock = o["fs"], o["stock"]
    T = o["slots"][0]["slot"].tl.duration_s
    checks = np.arange(60.0, T, 60.0)
    hours = np.arange(3600.0, T, 3600.0)
    cals = {s["product"]["id"]: (s["cal"]["mu_hat"], s["cal"]["sigma_hat"]) for s in o["slots"]}
    out = {"seed": seed, "slots": []}
    fcfg = {k.split(".", 1)[1]: v for k, v in p.items() if k.startswith("fusion.")}
    for i, s in enumerate(o["slots"]):
        sl, cal, P = s["slot"], s["cal"], s["P"]
        own = s["product"]["id"]
        mu = s["product"]["mu_g"]
        sc = lambda res: score_slot(sl, res, stock, mu, P["capacity_g"], P["reorder_level"])
        others = {k: v for k, v in cals.items() if k != own}
        lvl = _level_fn(s["raw"], cal, fs)
        rec = {"W": sc(s["res"]), "cams": [], "controls": {}}
        rt = [t for t, kind, _ in sl.ui_inputs if kind == "restock"]

        def fused(ob, sn, c):
            return FusedCounter(own, stock, sl.reorder, cal, others, P, c, fcfg).run(s["res"]["events"], ob, sn, lvl,
                                                                                     checks, rt)

        for si, cset in enumerate(SETTINGS):
            c = camera_params(p, cset)
            obs, snaps = observe(sl, CATALOG, c, np.random.default_rng([seed, i, si]))
            C = VisionCounter(own, stock, sl.reorder).run(obs, snaps, c)
            F = fused(obs, snaps, c)
            rec["cams"].append({"C": sc(_res(C)), "F": sc(_res(F))})
            if si == 0:
                hand = [CamObs(x.t0, x.t1, x.t_report, [], x.t_seen) for x in obs]
                nore = [CamObs(x.t0, x.t1, x.t_report, [(own, d, e) for _, d, e in x.items], x.t_seen) for x in obs]
                rec["controls"]["hand_only"] = sc(_res(fused(hand, snaps, c)))
                rec["controls"]["no_recog"] = sc(_res(fused(nore, snaps, c)))
                ct = camera_params(p, MISMATCH_TRUE)
                ob2, sn2 = observe(sl, CATALOG, ct, np.random.default_rng([seed, i, 101]))
                rec["controls"]["mismatch"] = sc(_res(fused(ob2, sn2, c)))
                cf = camera_params(p, FAST)
                ob3, sn3 = observe(sl, CATALOG, cf, np.random.default_rng([seed, i, 102]))
                rec["controls"]["cam_fast"] = sc(_res(VisionCounter(own, stock, sl.reorder).run(ob3, sn3, cf)))
        out["slots"].append(rec)
    return out


# ---------------------------------------------------------------- blind spots of weight

CASES = ["look-alike 30.3 g box in the 30 g slot", "60 g box in the 30 g slot", "180 g box in the 30 g slot",
         "30 g box swapped for a 30.3 g look-alike", "heavy steady hand rests 4 s while a box is taken",
         "hand presses 400 g for 5 s, nothing taken", "two 60 g boxes put in the 30 g slot together"]


def _case(args):
    case, seed = args
    over = {}
    if case == 4:   # a heavy, steady resting hand
        over = {"traffic.hand_contact_min_g": 120, "traffic.hand_contact_max_g": 150,
                "traffic.hand_cv_min": 0.03, "traffic.hand_cv_max": 0.03}
    p = load_params(over)
    d = derive(p)
    rng = np.random.default_rng(seed)
    cat = load_products()
    s = SlotSim(1, cat["A"], p, rng, 300)
    s.load_initial_stock(20)
    s.reorder = 5
    t = 120.0
    foreign = None
    if case in (0, 1, 2):
        foreign = {0: "A2", 1: "M60", 2: "D"}[case]
        s.interaction(t, "misplace_in", add_items=[s.draw_item(cat[foreign])])
    elif case == 3:
        old = s.items[0]
        s.interaction(t, "swap", remove_items=[old], add_items=[s.draw_item(cat["A2"])], simultaneous=True)
        foreign = "A2"
    elif case == 4:
        s.interaction(t, "single", remove_own=1, dwell=4.0, contact=True)
    elif case == 5:
        s.press(t, A=400, dur=5.0, cv=0.03)
    else:
        foreign = "M60"
        s.interaction(t, "misplace_in", add_items=[s.draw_item(cat["M60"]), s.draw_item(cat["M60"])])
    su = simulate_setup(p, s.unit, cat["A"], rng)
    cal = cal_mod.calibrate(su["raw"], su["windows"], su["ref_nominal_g"], d.fs, p["core.window_s"], p["core.after_s"])
    reg = {}
    for pid in ["B", "C", "D", "A2", "M60"]:
        su2 = simulate_setup(p, s.unit, cat[pid], rng)
        c2 = cal_mod.calibrate(su2["raw"], su2["windows"], su2["ref_nominal_g"], d.fs, p["core.window_s"], p["core.after_s"])
        reg[pid] = (c2["mu_hat"], c2["sigma_hat"])
    P = settings.make_params(d.fs, d.capacity_g, 5, min(v[0] for v in reg.values()) if reg else cal["mu_hat"])
    raw, valid = s.render()
    tt = np.arange(len(raw)) / d.fs
    others = [(j, v[0], v[1]) for j, v in enumerate(reg.values())]
    core = SlotCore(P, cal, others, 20).run(tt, raw, valid)
    c = camera_params(p)
    obs, snaps = observe(s, CATALOG + ["A2", "M60"], c, np.random.default_rng([seed, 99]))
    fcfg = {k.split(".", 1)[1]: v for k, v in p.items() if k.startswith("fusion.")}
    F = FusedCounter("A", 20, 5, cal, reg, P, c, fcfg).run(core.events, obs, snaps, _level_fn(raw, cal, d.fs),
                                                          np.arange(60.0, 300.0, 60.0))
    C = VisionCounter("A", 20, 5).run(obs, snaps, c)
    true_own = s.count
    res = {}
    for name, cnt, alerts in (("W", core.count, core.alerts), ("C", C.count, C.alerts), ("F", F.count, F.alerts)):
        flagged = any(a[1] in (2, 3) for a in alerts)
        if foreign is not None:
            ok = flagged and cnt == true_own
        else:
            ok = cnt == true_own and not flagged
        res[name] = ok
    return case, res


def blind_spots(n, seed0):
    jobs = [(c, seed0 + 1000 * c + i) for c in range(len(CASES)) for i in range(n)]
    with Pool() as pool:
        rs = pool.map(_case, jobs)
    out = {}
    for ci, name in enumerate(CASES):
        sub = [r for c, r in rs if c == ci]
        out[name] = {k: sum(x[k] for x in sub) / len(sub) for k in ("W", "C", "F")}
        out[name]["n"] = len(sub)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--tuning", action="store_true")
    a = ap.parse_args()
    n = 100 if a.quick else 1000
    seed0 = 30_000 if a.tuning else 1_200_000
    t0 = time.time()
    with Pool() as pool:
        days = pool.map(_day, list(range(seed0, seed0 + n)), chunksize=4)
    slots = [r for d in days for r in d["slots"]]
    res = {"seeds": [seed0, seed0 + n - 1], "n_days": n, "settings": SETTINGS}
    res["W"] = {k: v for k, v in aggregate([r["W"] for r in slots]).items()}
    res["by_setting"] = []
    for si, cset in enumerate(SETTINGS):
        res["by_setting"].append({"setting": cset,
                                  "C": aggregate([r["cams"][si]["C"] for r in slots]),
                                  "F": aggregate([r["cams"][si]["F"] for r in slots])})
    res["controls"] = {k: aggregate([r["controls"][k] for r in slots]) for k in CONTROLS}
    res["blind_spots"] = blind_spots(50 if a.quick else 200, 40_000 if a.tuning else 1_300_000)
    res["seconds"] = time.time() - t0
    name = "camera_study_tuning.json" if a.tuning else "camera_study.json"
    save(os.path.join(OUT, name), res)
    nom = res["by_setting"][0]
    f = lambda x: f"{x[0]*100:.2f}%"
    for label, agg in (("weight", res["W"]), ("camera", nom["C"]), ("fused", nom["F"])):
        print(f"{label:7s} single {f(agg['single_k_correct'])} time {f(agg['time_correct'])} end {f(agg['end_of_day_correct'])} "
              f"misplace {f(agg['misplace'])} false/day {agg['false_alerts_total'][0]:.3f} p95 {agg['delay_p95_single'][0]:.2f}s")
    for k, agg in res["controls"].items():
        print(f"{k:9s} single {f(agg['single_k_correct'])} time {f(agg['time_correct'])} end {f(agg['end_of_day_correct'])} "
              f"misplace {f(agg['misplace'])} false/day {agg['false_alerts_total'][0]:.3f}")
    for k, v in res["blind_spots"].items():
        print(f"blind  {k:45s} W {v['W']*100:.0f}%  C {v['C']*100:.0f}%  F {v['F']*100:.0f}%")
    print(f"done in {res['seconds']:.0f}s")


if __name__ == "__main__":
    main()
