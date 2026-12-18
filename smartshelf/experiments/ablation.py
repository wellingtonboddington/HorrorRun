"""What the two hand-related design choices buy (TUNING seeds 0-199, 1 slot).

    python -m experiments.ablation

Frozen core vs the same core with the 10 s alert hold off (unknown_hold_s = 0), with the
add-hold off (add_hold_k = 99), and with both off.  Composite matching and reconciliation
stay on (they have no switch).  Tuning seeds only: this explains the design, it is not a
test result.  Writes results/mc/ablation_tuning.json.
"""
from __future__ import annotations

import os

from experiments.mc import run_condition, save

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "results", "mc")
VARIANTS = [
    ("frozen core", {}),
    ("no alert hold", {"unknown_hold_s": 0.0}),
    ("no add-hold", {"add_hold_k": 99}),
    ("neither", {"unknown_hold_s": 0.0, "add_hold_k": 99}),
]


def main():
    seeds = list(range(0, 200))
    rows = []
    for name, ov in VARIANTS:
        agg, _ = run_condition(seeds, core_overrides=ov)
        rows.append({"name": name, "core_overrides": ov, "agg": {k: v for k, v in agg.items() if k != "scores"}})
        print(f"{name:14s} single {agg['single_k_correct'][0]*100:.2f}% time {agg['time_correct'][0]*100:.2f}% "
              f"false/day {agg['false_alerts_total'][0]:.3f}", flush=True)
    save(os.path.join(OUT, "ablation_tuning.json"), {"seeds": [seeds[0], seeds[-1]], "rows": rows})


if __name__ == "__main__":
    main()
