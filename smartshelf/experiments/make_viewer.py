"""Builds viewer/sim_viewer.html: a self-contained, offline replay of one simulated
4-slot day (truth vs what the kit showed).  Open the HTML file directly; no server.

    python -m experiments.make_viewer [--seed 2026]
"""
from __future__ import annotations

import argparse
import json
import os

import numpy as np

from core.slotcore import ALERT_NAMES, STATUS_NAMES
from experiments.pipeline import run_day

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def build(seed: int):
    o = run_day(seed, n_slots=4, misplace=True, keep_trace=True)
    fs = o["fs"]
    slots = []
    for s in o["slots"]:
        sl, cal = s["slot"], s["cal"]
        g = (s["raw"].astype(float) - cal["tare_counts"]) / cal["K_hat"]
        n = len(g) // int(fs)
        w = g[: n * int(fs)].reshape(n, int(fs)).mean(axis=1)            # 1 Hz, what the kit measured
        Lt = (sl.tl.L + sl.tl.v)[: n * int(fs)].reshape(n, int(fs)).mean(axis=1)  # true force on the plate
        truth = [{"t": round(e.t0, 1), "end": round(e.t_settle, 1), "kind": e.kind, "k": e.k, "mass": round(e.mass, 1),
                  "count": e.count_after, "foreign": e.foreign_product} for e in sl.truth]
        events = [{"t": round(e[2], 1), "on": round(e[0], 1), "delta": round(e[3], 1), "k": e[4],
                   "status": STATUS_NAMES[e[6]], "count": e[7]} for e in s["res"]["events"]]
        alerts = [{"t": round(a[0], 1), "type": ALERT_NAMES[a[1]], "a": round(a[2], 1), "b": round(a[3], 1)}
                  for a in s["res"]["alerts"]]
        slots.append({
            "id": sl.id, "product": sl.product["id"], "name": sl.product["name"], "mu": round(cal["mu_hat"], 2),
            "stock": o["stock"], "reorder": sl.reorder,
            "w": [round(float(x), 1) for x in w], "true_w": [round(float(x), 1) for x in Lt],
            "count_steps": [[round(t, 1), int(c)] for t, c in sorted(sl.count_steps)],
            "truth": truth, "events": events, "alerts": alerts,
        })
    return {"seed": seed, "fs": fs, "day_start_h": 8, "duration_s": n, "slots": slots}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=2026)
    a = ap.parse_args()
    data = build(a.seed)
    tpl = open(os.path.join(ROOT, "viewer", "template.html"), encoding="utf-8").read()
    html = tpl.replace("/*__DATA__*/null", json.dumps(data, separators=(",", ":")))
    out = os.path.join(ROOT, "viewer", "sim_viewer.html")
    with open(out, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"wrote {out} ({os.path.getsize(out) / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
