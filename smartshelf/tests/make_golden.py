"""Regenerate tests/golden/day_seed5_2h.npz (only after an intended core change)."""
import os

import numpy as np

from experiments.pipeline import run_day

if __name__ == "__main__":
    o = run_day(5, overrides={"environment.day_length_h": 2}, engine="py", keep_trace=True)
    s = o["slots"][0]
    os.makedirs("tests/golden", exist_ok=True)
    np.savez_compressed("tests/golden/day_seed5_2h.npz", t=s["t"], raw=s["raw"], valid=s["valid"], P=s["P"], cal=s["cal"],
                        others=np.zeros((0, 3)), count=o["stock"], events=np.array(s["res"]["events"], dtype=object))
    print("events:", len(s["res"]["events"]))
