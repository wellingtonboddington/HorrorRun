"""Phase C: Monte Carlo on TEST seeds with the frozen thresholds (spec 9).

    python -m experiments.run_all            # full: 1,000 runs per condition (~30-40 min on 4 cores)
    python -m experiments.run_all --quick    # 100 runs per condition, for a quick look

Writes results/mc/*.json.  Test seeds start at 1,000,000 and never overlap tuning seeds.
All 1-slot conditions use the SAME test seeds (common random numbers).
"""
from __future__ import annotations

import argparse
import json
import math
import os
import time
from multiprocessing import Pool

import numpy as np

from core import calibrate as cal_mod
from core.setup_checks import abs_count_nmax, abs_count_sd, k_band_limit, look_alike_pairs, silent_multiples
from experiments.mc import fmt, run_condition, save, test_seeds
from sim.config import derive, load_params, load_products
from sim.model import Timeline, make_unit, render
from sim.shelf import simulate_setup

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "results", "mc")

SWEEPS = [
    ("sigma_x", "noise.sigma_x_g", [0.1, 0.5, 2.0, 3.0, 5.0]),
    ("gamma", "items.gamma_pct", [0.5, 1.0, 3.0, 5.0]),
    ("mu", "items.mu_g", [10, 100, 300, 500]),
    ("stock", "items.stock", [10, 50, 100]),
    ("temp", "environment.temp_profile", ["ramp", "constant"]),
    ("capacity", "loadcell.capacity_g", [1000]),
    ("excitation", "power.option", ["B"]),
    ("noise_mode", "noise.mode", ["ar1"]),
    ("rate", "hx711.sample_rate_sps", [80]),
    # added after the method review (2026-12-18): assumptions the results depend on
    ("lot_sd", "items.lot_sd_pct", [0.5, 1.0, 2.0]),
    ("dwell_max", "traffic.dwell_max_s", [8.0]),
    ("hand_contact", "traffic.hand_contact_prob", [0.8, 1.0]),
    ("traffic", "traffic.events_per_day", [60]),
]
GRID_MU = [10, 30, 100, 300]
GRID_GAMMA = [0.5, 1.0, 2.0, 3.0, 5.0]


def strip(agg):
    return {k: v for k, v in agg.items() if k != "scores"}


def nominal(n):
    agg, scores = run_condition(test_seeds(n))
    save(os.path.join(OUT, "nominal.json"), {"condition": "nominal (1 slot)", "agg": agg,
                                             "per_run": [{k: s[k] for k in ("seed", "time_correct", "single_total",
                                                                           "single_correct", "n_truth", "n_det")}
                                                         for s in scores],
                                             "delays_single": sum((s["delays_single"] for s in scores), [])})
    print("NOMINAL\n" + fmt(agg), flush=True)
    return agg


def shelf4(n):
    agg, scores = run_condition(test_seeds(n, offset=100_000), n_slots=4, misplace=True)
    by_slot = {}
    for sid in range(1, 5):
        from experiments.evaluate import aggregate
        by_slot[sid] = strip(aggregate([s for s in scores if s["slot_id"] == sid]))
    save(os.path.join(OUT, "shelf4.json"), {"condition": "4 slots (A 30 g, B 52 g, C 70 g, D 180 g), misplacements",
                                            "agg": agg, "by_slot": by_slot})
    print("4 SLOTS\n" + fmt(agg), flush=True)
    return agg


def sweeps(n):
    out = {}
    for name, key, vals in SWEEPS:
        out[name] = []
        for v in vals:
            agg, _ = run_condition(test_seeds(n), overrides={key: v})
            out[name].append({"value": v, "agg": agg})
            print(f"SWEEP {name}={v}: single {agg['single_k_correct'][0]*100:.2f}% time {agg['time_correct'][0]*100:.2f}% "
                  f"p95 {agg['delay_p95_single'][0]:.2f}s screen {agg['delay_p95_display'][0]:.2f}s false {agg['false_alerts_total'][0]:.3f} ({agg['seconds']:.0f}s)",
                  flush=True)
        save(os.path.join(OUT, "sweeps.json"), out)
    return out


def grid(n):
    cells = []
    for mu in GRID_MU:
        for g in GRID_GAMMA:
            # seeds 1,600,000+ (was 1,200,000+, which overlapped the camera study's test days)
            agg, _ = run_condition(test_seeds(n, offset=600_000), overrides={"items.mu_g": mu, "items.gamma_pct": g})
            cells.append({"mu": mu, "gamma": g, "agg": agg})
            print(f"GRID mu={mu} gamma={g}: single {agg['single_k_correct'][0]*100:.2f}% all {agg['all_k_correct'][0]*100:.2f}%"
                  f" time {agg['time_correct'][0]*100:.2f}%", flush=True)
            save(os.path.join(OUT, "grid.json"), {"runs_per_cell": n, "cells": cells})
    return cells


# ------------------------------------------------------------------ absolute counting vs Steiner-MacKay

def _abs_cell(args):
    gamma, n_items, reps, seed0 = args
    p = load_params({"items.gamma_pct": gamma, "environment.temp_profile": "constant"})
    d = derive(p)
    mu = float(p["items.mu_g"])
    prod = {"id": "X", "mu_g": mu, "sigma_g": mu * gamma / 100}
    errs, correct, pred = [], 0, []
    for r in range(reps):
        rng = np.random.default_rng(seed0 + r)
        unit = make_unit(p, rng)
        su = simulate_setup(p, unit, prod, rng)
        cal = cal_mod.calibrate(su["raw"], su["windows"], su["ref_nominal_g"], d.fs, p["core.window_s"], p["core.after_s"])
        w = rng.normal(mu, prod["sigma_g"], n_items) * (1 + rng.normal(0, unit.offcentre_sd, n_items))
        tl = Timeline(d.fs, 40.0)
        tl.set_initial_load(float(w.sum()))
        raw, _ = render(tl, unit, rng, drift=True)
        level = (np.mean(raw[-int(1.0 * d.fs):]) - cal["tare_counts"]) / cal["K_hat"]   # one T_after mean
        x = level / cal["mu_hat"]
        errs.append(x - n_items)
        correct += int(round(x)) == n_items
        pred.append(abs_count_sd(n_items, cal["sigma_hat"] / cal["mu_hat"], cal["p"], cal["sigma_m"], cal["mu_hat"]))
    e = np.array(errs)
    return {"gamma": gamma, "n": n_items, "reps": reps, "correct": correct, "emp_sd": float(e.std(ddof=1)),
            "emp_bias": float(e.mean()), "pred_sd_median": float(np.median(pred)),
            "theory_sd": abs_count_sd(n_items, gamma / 100, int(p["items.calib_p"]), p["evaluation.sigma_m_typical_g"], mu)}


def abs_counting(reps):
    p = load_params()
    cap_items = int(float(p["items.stock_cap_frac"]) * float(p["loadcell.capacity_g"]) / float(p["items.mu_g"]))
    ns = [n for n in [1, 5, 10, 20, 30, 50, 75, 100, 133] if n <= cap_items]
    jobs = []
    for gi, g in enumerate(GRID_GAMMA):
        for ni, n_ in enumerate(ns):
            jobs.append((g, n_, reps, 3_000_000 + 100_000 * gi + 1_000 * ni))
    with Pool() as pool:
        cells = pool.map(_abs_cell, jobs)
    sm = float(p["evaluation.sigma_m_typical_g"])
    nmax = {g: abs_count_nmax(g / 100, int(p["items.calib_p"]), sm, float(p["items.mu_g"])) for g in GRID_GAMMA}
    save(os.path.join(OUT, "abs_counting.json"), {"reps": reps, "mu_g": p["items.mu_g"], "cells": cells,
                                                  "nmax_pred_sd_0.19": nmax})
    print("ABS", [(c["gamma"], c["n"], round(c["correct"] / c["reps"], 3), round(c["emp_sd"], 3), round(c["theory_sd"], 3))
                  for c in cells], flush=True)


def tables():
    """Setup-time numbers per product (spec 6.4/6.5): n_max for the absolute check, k band limit, look-alikes."""
    cat = load_products()
    sm = float(load_params()["evaluation.sigma_m_typical_g"])   # typical measured sigma_m at nominal
    rows = []
    for pid in ["A", "B", "C", "D"]:
        pr = cat[pid]
        g = pr["sigma_g"] / pr["mu_g"]
        rows.append({"product": pid, "mu_g": pr["mu_g"], "gamma": g,
                     "abs_nmax": abs_count_nmax(g, 25, sm, pr["mu_g"]), "k_band_limit": k_band_limit(g, 25, sm, pr["mu_g"])})
    band = {f"{g}%": k_band_limit(g / 100, 25, 0.0, 30.0) for g in [1, 2, 3, 5]}
    sd_table = {f"{g}%": {n: round(abs_count_sd(n, g / 100, 25, 0.0, 30.0), 2) for n in (20, 50, 100)} for g in (1, 3, 5)}
    reg = {k: (cat[k]["mu_g"], cat[k]["sigma_g"]) for k in ["A", "B", "C", "D", "A2", "M60", "S15"]}
    shelf = {k: reg[k] for k in ["A", "B", "C", "D"]}
    save(os.path.join(OUT, "tables.json"), {"products": rows, "k_band_limit_sigma_m0": band, "abs_sd_sigma_m0": sd_table,
                                            "lookalikes_shelf": look_alike_pairs(shelf, sm),
                                            "silent_multiples_shelf": silent_multiples(shelf, shelf, sm),
                                            "lookalikes_with_scenario_products": look_alike_pairs(reg, sm)})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true", help="100 runs per condition instead of 1,000")
    ap.add_argument("--only", default="", help="comma list: nominal,shelf4,sweeps,grid,abs,tables")
    a = ap.parse_args()
    n = 100 if a.quick else 1000
    only = set(a.only.split(",")) if a.only else {"nominal", "shelf4", "sweeps", "grid", "abs", "tables"}
    os.makedirs(OUT, exist_ok=True)
    t0 = time.time()
    meta = {"runs_per_condition": n, "test_seed_start": 1_000_000, "started": time.strftime("%Y-%m-%d %H:%M:%S")}
    if "tables" in only:
        tables()
    if "nominal" in only:
        nominal(n)
    if "shelf4" in only:
        shelf4(n)
    if "abs" in only:
        abs_counting(100 if a.quick else 400)
    if "grid" in only:
        grid(max(100, n // 4))
    if "sweeps" in only:
        sweeps(n)
    meta["seconds"] = time.time() - t0
    save(os.path.join(OUT, "meta.json"), meta)
    print(f"done in {meta['seconds']:.0f}s")


if __name__ == "__main__":
    main()
