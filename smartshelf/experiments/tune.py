"""Phase B tuning on TUNING seeds only (0..99,999).  Writes results/tuning.json.

Objective (fixed before looking at any test data): among settings whose 95% CI
bounds meet the delay (<3 s) and false-alert (<1/day) targets, pick the one with the
highest lower bound of single-item k accuracy; ties broken by time-correct share.
"""
from __future__ import annotations

import itertools
import json
import sys

from experiments.mc import fmt, run_condition, save, tuning_seeds

GRID = {
    "core.window_s": [0.7, 0.8, 1.0],
    "core.stable_s": [0.6, 0.8, 1.0],
    "core.after_s": [0.6, 0.8, 1.0],
    "core.var_k": [6, 9],
}


def main(n_runs=200):
    rows = []
    keys = list(GRID)
    for vals in itertools.product(*[GRID[k] for k in keys]):
        ov = dict(zip(keys, vals))
        agg, _ = run_condition(tuning_seeds(n_runs, offset=10_000), overrides=ov)
        row = {"overrides": ov, "single_lo": agg["single_k_correct"][1], "single": agg["single_k_correct"][0],
               "time_lo": agg["time_correct"][1], "time": agg["time_correct"][0],
               "delay_p95_hi": agg["delay_p95_single"][2], "delay_p95": agg["delay_p95_single"][0],
               "false_hi": agg["false_alerts_total"][2], "false": agg["false_alerts_total"][0],
               "precision": agg["precision"][0], "recall": agg["recall"][0]}
        rows.append(row)
        print(json.dumps(row), flush=True)
    ok = [r for r in rows if r["delay_p95_hi"] < 3.0 and r["false_hi"] < 1.0]
    ok.sort(key=lambda r: (r["single_lo"], r["time_lo"]), reverse=True)
    save("results/tuning.json", {"seeds": f"tuning seeds 10000..{10000 + n_runs - 1}", "grid": GRID,
                                 "rows": rows, "chosen": ok[0] if ok else None})
    print("CHOSEN", ok[0] if ok else None)


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 200)
