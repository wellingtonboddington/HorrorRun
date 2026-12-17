"""Monte Carlo runner (spec 9.1).  Tuning seeds: 0..99,999.  Test seeds: 1,000,000 and up."""
from __future__ import annotations

import json
import os
import time
from multiprocessing import Pool

from experiments.evaluate import aggregate, passes, score_slot
from experiments.pipeline import run_day

TUNING_SEED0 = 0
TUNING_SEED_MAX = 99_999
TEST_SEED0 = 1_000_000


def _one(args):
    seed, kw = args
    out = run_day(seed, **kw)
    scores = []
    for s in out["slots"]:
        sc = score_slot(s["slot"], s["res"], out["stock"], s["product"]["mu_g"], s["P"]["capacity_g"],
                        s["P"]["reorder_level"])
        sc["seed"] = seed
        sc["slot_id"] = s["slot"].id
        sc["mu_hat"] = s["cal"]["mu_hat"]
        sc["sigma_m"] = s["cal"]["sigma_m"]
        scores.append(sc)
    return scores


def run_condition(seeds, workers=None, **kw):
    workers = workers or os.cpu_count() or 1
    t0 = time.time()
    args = [(int(sd), kw) for sd in seeds]
    if workers > 1:
        with Pool(workers) as pool:
            parts = pool.map(_one, args, chunksize=max(1, len(args) // (workers * 8)))
    else:
        parts = [_one(a) for a in args]
    scores = [x for p in parts for x in p]
    agg = aggregate(scores)
    agg["passes"] = passes(agg)
    agg["seconds"] = time.time() - t0
    agg["seeds"] = [int(seeds[0]), int(seeds[-1])] if len(seeds) else []
    agg["n_runs"] = len(seeds)
    return agg, scores


def tuning_seeds(n, offset=0):
    assert offset + n - 1 <= TUNING_SEED_MAX
    return list(range(TUNING_SEED0 + offset, TUNING_SEED0 + offset + n))


def test_seeds(n, offset=0):
    return list(range(TEST_SEED0 + offset, TEST_SEED0 + offset + n))


def fmt(agg):
    f = lambda x: f"{x[0]*100:.2f}% [{x[1]*100:.2f}, {x[2]*100:.2f}]"
    r = lambda x: f"{x[0]:.3f} [{x[1]:.3f}, {x[2]:.3f}]"
    lines = [
        f"runs={agg['n_runs']} slot-days={agg['slot_days']} ({agg['seconds']:.0f}s)",
        f"precision {f(agg['precision'])}   recall {f(agg['recall'])}",
        f"single-item k correct {f(agg['single_k_correct'])} (n={agg['single_events']})",
        f"all events k correct {f(agg['all_k_correct'])}",
        f"time displayed==truth {f(agg['time_correct'])}",
        f"delay p95 {r(agg['delay_p95_single'])} s  median {agg['delay_median_single']:.2f}s",
        f"false alerts/slot/day {r(agg['false_alerts_total'])}",
        "   " + ", ".join(f"{k}={v[0]:.3f}" for k, v in agg['false_alerts_by_type'].items() if v[0] > 0),
        f"misplacements detected {f(agg['misplace'])} (n={agg['misplace_total']})",
        f"PASS: {agg['passes']}",
    ]
    return "\n".join(lines)


def save(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=1, default=float)
