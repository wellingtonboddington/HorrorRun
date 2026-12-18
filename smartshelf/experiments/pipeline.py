"""Glue between the simulator (ground truth) and the core (raw readings only).

This is the only place that holds both.  It passes the core exactly what a real
installation would have: raw counts with timestamps, the setup (capacity, reorder
level, product list) and the results of the SIMULATED calibration procedure.
"""
from __future__ import annotations

import math

import numpy as np

from core import calibrate as cal_mod
from core import settings
from core.slotcore import SlotCore
from sim.config import derive, load_params, load_products
from sim.shelf import simulate_day, simulate_setup


def get_engine(name: str):
    if name == "py":
        return None
    from core import cbinding
    return cbinding


def calibrate_slot(p, slot, rng):
    d = derive(p)
    su = simulate_setup(p, slot.unit, slot.product, rng)
    return cal_mod.calibrate(su["raw"], su["windows"], su["ref_nominal_g"], d.fs,
                             float(p["core.window_s"]), float(p["core.after_s"]))


def core_params_for(p, cals, slot, reorder, core_overrides=None):
    d = derive(p)
    mu_min = min(c["mu_hat"] for c in cals)
    ov = dict(core_overrides or {})
    # the sim's own copy of core.* (possibly swept via overrides on p) wins over the file
    for k in ("window_s", "stable_s", "after_s", "ref_tau_s", "var_k", "shift_h", "accept_nsig",
              "band_frac", "abs_sd_gate", "recount_n", "abs_interval_s", "overload_hold_s", "unknown_hold_s",
              "add_hold_k", "add_hold_s"):
        ov.setdefault(k, p[f"core.{k}"])
    return settings.make_params(d.fs, d.capacity_g, reorder, mu_min, overrides=ov)


def run_core(P, cal, others, initial_count, t, raw, valid, engine="c"):
    if engine == "py":
        c = SlotCore(P, cal, others, initial_count)
        c.run(t, raw, valid)
        return {"events": c.events, "alerts": c.alerts, "final_count": c.count}
    from core import cbinding
    return cbinding.run(P, cal, others, initial_count, t, raw, valid)


def run_day(seed: int, overrides: dict | None = None, n_slots: int = 1, product_ids=None, stock=None,
            misplace: bool = False, engine: str = "c", keep_trace: bool = False, core_overrides=None,
            temperature: bool = True, date_seed: int | None = None):
    p = load_params(overrides)
    rng = np.random.default_rng(seed)
    cat = load_products()
    if product_ids is None:
        if n_slots == 1:
            mu = float(p["items.mu_g"])
            g = float(p["items.gamma_pct"]) / 100
            prods = [{"id": "X", "name": "nominal", "mu_g": mu, "sigma_g": mu * g}]
        else:
            prods = [cat[k] for k in ["A", "B", "C", "D"][:n_slots]]
    else:
        prods = [cat[k] for k in product_ids]
    d = derive(p)
    if stock is None:
        stock = int(p["items.stock"])
    # never load more than items.stock_cap_frac of capacity (ASSUMPTION; matters for heavy items)
    cap = float(p["items.stock_cap_frac"])
    stock = int(min(stock, max(1, math.floor(cap * d.capacity_g / max(pr["mu_g"] for pr in prods)))))
    slots = simulate_day(p, prods, rng, stock, misplace=misplace, date_seed=date_seed)
    cals = [calibrate_slot(p, s, rng) for s in slots]
    out = {"seed": seed, "stock": stock, "fs": d.fs, "slots": []}
    for i, s in enumerate(slots):
        others = [(j, cals[j]["mu_hat"], cals[j]["sigma_hat"]) for j in range(len(slots)) if j != i]
        P = core_params_for(p, cals, s, s.reorder, core_overrides)
        if keep_trace:
            raw, valid, internals = s.render(temperature=temperature, return_internals=True)
        else:
            raw, valid = s.render(temperature=temperature)
            internals = None
        t = np.arange(len(raw)) / d.fs
        res = run_core(P, cals[i], others, stock, t, raw, valid, engine)
        o = {"slot": s, "cal": cals[i], "P": P, "res": res, "product": s.product}
        if keep_trace:
            o.update({"raw": raw, "valid": valid, "t": t, "internals": internals})
        out["slots"].append(o)
    return out
