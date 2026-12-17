"""Run the section-8 scenarios through the core and check expected outcomes.

    python -m experiments.run_scenarios            # 1 and 4 slots, 10 tuning seeds each
"""
from __future__ import annotations

import json
import sys

import numpy as np

from core import calibrate as cal_mod
from core import settings
from core.setup_checks import look_alike_pairs, operating_range_ok
from core.slotcore import (ALERT_NAMES, EV_SHIFT_TRIGGER, RECONCILED, STATUS_NAMES, SlotCore)
from sim import scenarios as S
from sim.config import derive, load_products
from sim.shelf import simulate_setup


def _core(engine):
    if engine == "py":
        return SlotCore
    from core.cbinding import CCore
    return CCore


def run_scenario(builder, seed, n_slots=1, engine="py"):
    rng = np.random.default_rng(seed)
    spec = builder(rng, n_slots)
    p = spec.p
    d = derive(p)
    cat = load_products()
    # simulated calibration: each shelf product on its own slot; other registered products on slot 1
    reg = {}
    slot_cal = []
    for s in spec.slots:
        su = simulate_setup(p, s.unit, s.product, rng)
        c = cal_mod.calibrate(su["raw"], su["windows"], su["ref_nominal_g"], d.fs, p["core.window_s"], p["core.after_s"])
        slot_cal.append(c)
        reg[s.product["id"]] = (c["mu_hat"], c["sigma_hat"])
    for pid in spec.catalog:
        if pid not in reg:
            su = simulate_setup(p, spec.slots[0].unit, cat[pid], rng)
            c = cal_mod.calibrate(su["raw"], su["windows"], su["ref_nominal_g"], d.fs, p["core.window_s"],
                                  p["core.after_s"])
            reg[pid] = (c["mu_hat"], c["sigma_hat"])
    pids = list(reg)
    mu_min = min(v[0] for v in reg.values())
    warnings = look_alike_pairs(reg, slot_cal[0]["sigma_m"])
    rng_ok = operating_range_ok(slot_cal[0]["mu_hat"], slot_cal[0]["sigma_m"], mu_min)
    Core = _core(engine)
    out = []
    for i, s in enumerate(spec.slots):
        own = s.product["id"]
        others = [(pids.index(q), reg[q][0], reg[q][1]) for q in pids if q != own]
        reorder = int(np.floor(spec.stock[i] * p["items.reorder_frac"]))
        P = settings.make_params(d.fs, d.capacity_g, reorder, mu_min,
                                 overrides={k: p[f"core.{k}"] for k in ("window_s", "stable_s", "after_s", "shift_h",
                                                                        "ref_tau_s", "var_k", "unknown_hold_s",
                                                                        "add_hold_k", "add_hold_s")})
        raw, valid = s.render(temperature=spec.temperature)
        t = np.arange(len(raw)) / d.fs
        if spec.restart is not None and i == 0:
            t_off, t_on = spec.restart
            i_off, i_on = int(t_off * d.fs), int(t_on * d.fs)
            c1 = Core(P, slot_cal[i], others, spec.stock[i]).run(t[:i_off], raw[:i_off], valid[:i_off])
            nvs = c1.nvs
            c2 = Core(P, slot_cal[i], others, spec.stock[i], restore=nvs).run(t[i_on:], raw[i_on:], valid[i_on:])
            events, alerts, final = c1.events + c2.events, c1.alerts + c2.alerts, c2.count
        else:
            c = Core(P, slot_cal[i], others, spec.stock[i]).run(t, raw, valid)
            events, alerts, final = c.events, c.alerts, c.count
        out.append({"events": events, "alerts": alerts, "final": final, "true_final": s.count,
                    "initial": spec.stock[i], "cal": slot_cal[i], "raw": raw, "t": t, "slot": s})
    return spec, out, warnings, rng_ok


def _ev(r):
    return [e for e in r["events"] if e[6] != RECONCILED]


def _alerts(r, name=None):
    return [a for a in r["alerts"] if name is None or ALERT_NAMES[a[1]] == name]


def check(spec, out, warnings):
    """Returns (passed, detail) for slot 1, plus a check that idle slots stayed quiet."""
    r = out[0]
    ev = _ev(r)
    ks = [e[4] for e in ev]
    al = [ALERT_NAMES[a[1]] for a in r["alerts"]]
    n = spec.num
    ok, det = False, ""
    if n == 1:
        ok = all(len(x["events"]) == 0 and len(x["alerts"]) == 0 for x in out)
        det = f"events={sum(len(x['events']) for x in out)} alerts={sum(len(x['alerts']) for x in out)}"
    elif n == 2:
        ok = ks == [-1, 1]
        det = f"k={ks}"
    elif n == 3:
        ok = ks == [-2, -3, -4, -5]
        det = f"k={ks}"
    elif n == 4:
        ok = sum(ks) == -2 and r["final"] == r["true_final"]
        det = f"k={ks} ({'merged into one event' if len(ks) == 1 else 'separate events'})"
    elif n == 5:
        ok = all(e[7] == r["initial"] for e in r["events"]) and r["final"] == r["initial"]
        det = f"events={len(ev)} statuses={[STATUS_NAMES[e[6]] for e in ev]} alerts={al}"
    elif n == 6:
        ok = ks == [1]
        det = f"k={ks} alerts={al}"
    elif n == 7:
        flagged = [a for a in r["alerts"] if ALERT_NAMES[a[1]] in ("POSSIBLE_MISPLACE", "UNKNOWN_CHANGE") and a[0] > 80]
        la = any(w["a"] == "A" and w["b"] == "A2" and w["ka"] == 1 and w["kb"] == 1 for w in warnings)
        ok = len(flagged) > 0 and la
        det = (f"misplace alerts={[ALERT_NAMES[a[1]] for a in flagged]}; A/A2 look-alike warning={la}; "
               f"final count {r['final']} vs true {r['true_final']} (A2 counted silently)")
    elif n == 8:
        ok = len(ev) == 0
        det = "no event: the swap is invisible (expected failure reproduced)" if ok else f"events k={ks}"
    elif n == 9:
        recount = len(_alerts(r, "RECOUNT_NEEDED")) > 0
        x = r["raw"][-int(10 * r["slot"].fs):]
        level = (np.mean(x) - r["cal"]["tare_counts"]) / r["cal"]["K_hat"]
        n_abs = int(round(level / r["cal"]["mu_hat"]))
        bias_items = level / r["cal"]["mu_hat"] - r["true_final"]
        ok = len(ev) == 0 and (n_abs == r["final"] or recount)
        det = (f"events={len(ev)}; end level/mu_hat - true count = {bias_items:+.3f} items; n_abs={n_abs}; "
               f"RECOUNT_NEEDED={recount}")
    elif n == 10:
        ok = "UNKNOWN_CHANGE" in al
        det = f"k={ks} alerts={al}"
    elif n == 11:
        rec = "RECOUNT_NEEDED" in al
        ok = r["final"] == r["true_final"] or rec
        det = (f"final count {r['final']} (true {r['true_final']}); resync events="
               f"{[(e[4], STATUS_NAMES[e[6]]) for e in r['events'] if e[8] & 1]}; RECOUNT_NEEDED={rec}")
    elif n == 12:
        faults = sorted({int(a[2]) for a in _alerts(r, "SENSOR_FAULT")})
        over = len(_alerts(r, "OVERLOAD")) > 0
        ok = 1 in faults and 2 in faults and over
        det = f"SENSOR_FAULT reasons={faults} (1=no data, 2=rail) OVERLOAD={over}; final {r['final']} true {r['true_final']}"
    elif n == 13:
        hit = [e for e in ev if e[4] == 1]
        need_shift = spec.info.get("variant") != "30g"
        ok = len(hit) == 1 and (not need_shift or bool(hit[0][8] & EV_SHIFT_TRIGGER))
        det = (f"k={ks}; trigger={'mean-shift' if hit and hit[0][8] & EV_SHIFT_TRIGGER else 'variance'}"
               if hit else f"k={ks}")
    elif n == 14:
        la = any({(w["a"], w["ka"]), (w["b"], w["kb"])} == {("A", 2), ("M60", 1)} for w in warnings)
        ok = la
        det = f"look-alike A x2 ~ M60 x1 warned={la}; k={ks}; final {r['final']} vs true own count {r['true_final']}"
    quiet = True
    for x in out[1:]:
        exp_k = [-1] if (n == 7 and len(out) > 1 and x is out[1]) else []
        if [e[4] for e in _ev(x)] != exp_k or (n != 7 and len(x["alerts"]) > 0):
            quiet = False
    if len(out) > 1:
        det += f" | other slots as expected={quiet}"
    return ok and quiet, det


def run_all(seeds=range(10), slot_counts=(1, 4), engine="c", verbose=True):
    rows = []
    for b in S.ALL:
        for ns in slot_counts:
            res = []
            for sd in seeds:
                spec, out, warnings, _ = run_scenario(b, sd, ns, engine)
                ok, det = check(spec, out, warnings)
                res.append((sd, ok, det))
            npass = sum(1 for x in res if x[1])
            row = {"num": spec.num, "title": spec.title, "expected": spec.expected, "slots": ns,
                   "passed": npass, "runs": len(res), "example": res[0][2],
                   "failures": [(sd, det) for sd, ok, det in res if not ok][:3]}
            rows.append(row)
            if verbose:
                print(f"#{spec.num:2d} [{ns} slot] {npass}/{len(res)}  {spec.title}\n      {res[0][2]}", flush=True)
                for sd, det in row["failures"]:
                    print(f"      FAIL seed {sd}: {det}")
    return rows


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 10
    rows = run_all(range(n))
    with open("results/scenarios.json", "w") as f:
        json.dump({"seeds": f"tuning seeds 0..{n-1}", "rows": rows}, f, indent=1)
