"""Score core output against simulator ground truth (spec 9.2)."""
from __future__ import annotations

import math
from collections import defaultdict

import numpy as np
from scipy import stats

from core.slotcore import ALERT_NAMES, OK, RECONCILED
from sim.config import load_params

EVENT_KINDS_NONE = ("press", "bump")
_EP = load_params()
TRUTH_MIN_FRAC = float(_EP["evaluation.truth_min_frac"])   # smaller true changes are not counting events
DISPLAY_POLL_S = float(_EP["evaluation.display_poll_s"])   # dashboard polling interval


# ------------------------------------------------------------------ intervals

def wilson(k, n, z=1.959963984540054):
    if n == 0:
        return (float("nan"), float("nan"), float("nan"))
    ph = k / n
    den = 1 + z * z / n
    c = (ph + z * z / (2 * n)) / den
    h = z * math.sqrt(ph * (1 - ph) / n + z * z / (4 * n * n)) / den
    return (ph, max(0.0, c - h), min(1.0, c + h))


def poisson_rate(k, exposure):
    """Exact (Garwood) 95% CI for a Poisson rate."""
    lo = 0.0 if k == 0 else stats.chi2.ppf(0.025, 2 * k) / 2
    hi = stats.chi2.ppf(0.975, 2 * k + 2) / 2
    return (k / exposure, lo / exposure, hi / exposure)


def quantile_ci(x, q=0.95, conf=0.95):
    """Distribution-free CI for a quantile from order statistics."""
    x = np.sort(np.asarray(x))
    n = len(x)
    if n < 20:
        return (float("nan"),) * 3
    est = float(np.quantile(x, q))
    lo_i = int(stats.binom.ppf((1 - conf) / 2, n, q))
    hi_i = int(stats.binom.ppf(1 - (1 - conf) / 2, n, q)) + 1
    return (est, float(x[max(0, lo_i - 1)]), float(x[min(n - 1, hi_i - 1)]))


def bootstrap_mean(x, nboot=2000, seed=0):
    x = np.asarray(x, dtype=float)
    if len(x) == 0:
        return (float("nan"),) * 3
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(x), (nboot, len(x)))
    m = x[idx].mean(axis=1)
    return (float(x.mean()), float(np.quantile(m, 0.025)), float(np.quantile(m, 0.975)))


# ------------------------------------------------------------------ per slot-day

def displayed_count_at(events, initial, times):
    te = np.array([e[2] for e in events]) if events else np.zeros(0)
    ce = np.array([e[7] for e in events]) if events else np.zeros(0, dtype=int)
    idx = np.searchsorted(te, times, side="right") - 1
    out = np.where(idx >= 0, ce[np.clip(idx, 0, None)] if len(ce) else initial, initial)
    return out


def score_slot(slot, res, initial_count, mu, capacity, reorder, internals=None, day_s=None):
    """Returns a dict of counts and lists for aggregation."""
    truth = [e for e in slot.truth if e.kind not in EVENT_KINDS_NONE and abs(e.mass) >= TRUTH_MIN_FRAC * mu]
    all_events = res["events"]
    dets = [e for e in all_events if e[6] != RECONCILED]
    n_reconciled = len(all_events) - len(dets)
    matched_truth = [None] * len(truth)
    det_truth = [[] for _ in dets]
    for di, d in enumerate(dets):
        # a detection covers a true interaction if [onset, settled] overlaps [hand arrives, load settled]
        for ti, te in enumerate(truth):
            if matched_truth[ti] is None and te.t0 - 1.0 <= d[1] and te.t_settle + 1.0 >= d[0]:
                matched_truth[ti] = di
                det_truth[di].append(ti)
    n_det = len(dets)
    n_det_matched = sum(1 for x in det_truth if x)
    n_truth = len(truth)
    n_truth_matched = sum(1 for x in matched_truth if x is not None)

    single_total = single_correct = 0
    all_correct = 0
    delays_single, delays_all = [], []
    for ti, te in enumerate(truth):
        di = matched_truth[ti]
        one_to_one = di is not None and len(det_truth[di]) == 1
        if one_to_one:
            delays_all.append(dets[di][2] - te.t_settle)
        if te.foreign_product is None and abs(te.k) == 1 and te.n_items == 1:
            single_total += 1
            if one_to_one and dets[di][4] == te.k and dets[di][6] == OK:
                single_correct += 1
            if one_to_one:
                delays_single.append(dets[di][2] - te.t_settle)
    for di, d in enumerate(dets):
        if det_truth[di]:
            if sum(truth[ti].k for ti in det_truth[di]) == d[4]:
                all_correct += 1

    # displayed quantity vs truth, once per second
    T = day_s if day_s is not None else slot.tl.duration_s
    times = np.arange(0.5, T, 1.0)
    shown = displayed_count_at(all_events, initial_count, times)
    true = slot.true_count_at(times)
    time_correct = float(np.mean(shown == true))

    # alerts
    false_alerts = defaultdict(int)
    true_alerts = defaultdict(int)
    all_truth = slot.truth

    def near(t, kinds=None, before=30.0, after=1.0):
        return [e for e in all_truth if (t - before) <= e.t_settle <= (t + after) and (kinds is None or e.kind in kinds)]

    for (t, code, a, b) in res["alerts"]:
        name = ALERT_NAMES[code]
        ok = False
        if name == "LOW_STOCK":
            ok = int(slot.true_count_at(np.array([t + 0.01]))[0]) <= reorder
        elif name in ("UNKNOWN_CHANGE", "POSSIBLE_MISPLACE"):
            ok = any(e.foreign_product is not None or e.kind in ("damaged", "misplace_in", "fix")
                     for e in near(t))
        elif name == "RECOUNT_NEEDED":
            ok = int(displayed_count_at(all_events, initial_count, np.array([t + 0.01]))[0]) != \
                int(slot.true_count_at(np.array([t + 0.01]))[0])
        elif name == "SENSOR_FAULT":
            ok = bool((~slot.tl.valid).any() or slot.tl.rail.any())
        elif name == "SLOT_BUSY":
            ok = False   # the simulated days have no endless vibration: any SLOT_BUSY counts as false
        elif name == "OVERLOAD":
            i1 = int(t * slot.fs)
            i0 = max(0, i1 - int(3 * slot.fs))
            ok = bool(np.max(slot.tl.L[i0:i1 + 1] + slot.tl.v[i0:i1 + 1]) > capacity)
        (true_alerts if ok else false_alerts)[name] += 1

    # misplacements
    mis = [e for e in all_truth if e.kind == "misplace_in"]
    mis_detected = 0
    for e in mis:
        for (t, code, a, b) in res["alerts"]:
            # alerts are deliberately held (unknown_hold_s, add_hold_s), so allow 60 s after settling
            if ALERT_NAMES[code] in ("POSSIBLE_MISPLACE", "UNKNOWN_CHANGE") and e.t_change <= t <= e.t_settle + 60:
                mis_detected += 1
                break
    return {
        "n_det": n_det, "n_det_matched": n_det_matched, "n_truth": n_truth, "n_truth_matched": n_truth_matched,
        "single_total": single_total, "single_correct": single_correct, "all_correct": all_correct,
        "delays_single": delays_single, "delays_all": delays_all, "time_correct": time_correct,
        "false_alerts": dict(false_alerts), "true_alerts": dict(true_alerts),
        "misplace_total": len(mis), "misplace_detected": mis_detected,
        "n_reconciled": n_reconciled,
        "final_true": int(slot.count), "final_shown": int(res["final_count"]),
    }


ALERT_TYPES = ["LOW_STOCK", "UNKNOWN_CHANGE", "POSSIBLE_MISPLACE", "RECOUNT_NEEDED", "SENSOR_FAULT", "OVERLOAD",
               "SLOT_BUSY"]


def aggregate(scores: list[dict], slot_days: int | None = None) -> dict:
    s = lambda k: sum(x[k] for x in scores)
    slot_days = slot_days if slot_days is not None else len(scores)
    out = {
        "slot_days": slot_days,
        "precision": wilson(s("n_det_matched"), s("n_det")),
        "recall": wilson(s("n_truth_matched"), s("n_truth")),
        "single_k_correct": wilson(s("single_correct"), s("single_total")),
        "single_events": s("single_total"),
        "all_k_correct": wilson(s("all_correct"), s("n_det_matched")),
        "time_correct": bootstrap_mean([x["time_correct"] for x in scores]),
        "false_alerts_total": poisson_rate(sum(sum(x["false_alerts"].values()) for x in scores), slot_days),
        "false_alerts_by_type": {a: poisson_rate(sum(x["false_alerts"].get(a, 0) for x in scores), slot_days)
                                 for a in ALERT_TYPES},
        "true_alerts_by_type": {a: sum(x["true_alerts"].get(a, 0) for x in scores) for a in ALERT_TYPES},
        "delay_p95_single": quantile_ci(sum((x["delays_single"] for x in scores), [])),
        # on screen: the dashboard polls every DISPLAY_POLL_S, so add a uniform 0..poll wait (fixed RNG)
        "delay_p95_display": quantile_ci(display_delays(sum((x["delays_single"] for x in scores), []))),
        # every matched update, multi-box changes included (they wait add_hold_s longer)
        "delay_p95_all": quantile_ci(sum((x["delays_all"] for x in scores), [])),
        "delay_median_single": float(np.median(sum((x["delays_single"] for x in scores), []) or [np.nan])),
        "misplace": wilson(s("misplace_detected"), s("misplace_total")),
        "misplace_total": s("misplace_total"),
        "end_of_day_correct": wilson(sum(1 for x in scores if x["final_true"] == x["final_shown"]), len(scores)),
    }
    return out


def display_delays(delays, poll_s=None):
    poll_s = DISPLAY_POLL_S if poll_s is None else poll_s
    d = np.asarray(delays, dtype=float)
    return list(d + np.random.default_rng(0).uniform(0.0, poll_s, len(d)))


def passes(agg: dict) -> dict:
    """Spec 9.3: the 95% CI bound must meet the target.  The delay is checked where the core
    emits the update (single-box events, as tuned) AND on the dashboard screen."""
    out = {
        "single_k_correct>=98%": agg["single_k_correct"][1] >= 0.98,
        "time_correct>=98%": agg["time_correct"][1] >= 0.98,
        "delay_p95<3s": agg["delay_p95_single"][2] < 3.0,
        "false_alerts<1/day": agg["false_alerts_total"][2] < 1.0,
    }
    if "delay_p95_display" in agg:
        out["delay_p95<3s on screen"] = agg["delay_p95_display"][2] < 3.0
    return out
