"""Setup-time calibration from raw readings only (spec 6.4, 6.3 step 7).

The user, guided by the setup UI, records: an idle empty slot, a reference mass of
known NOMINAL value, then p items one at a time.  The UI knows when each was
confirmed, so the calibration receives the raw readings and the confirmed windows.
"""
from __future__ import annotations

import math

import numpy as np


def median3(x: np.ndarray) -> np.ndarray:
    y = x.copy()
    if len(x) >= 3:
        y[2:] = np.median(np.stack([x[:-2], x[1:-1], x[2:]]), axis=0)
    return y


def block_sd(x: np.ndarray, n: int) -> float:
    nb = len(x) // n
    if nb < 3:
        return float("nan")
    means = x[: nb * n].reshape(nb, n).mean(axis=1)
    return float(np.std(means, ddof=1))


def calibrate(raw, windows: dict, ref_nominal_g: float, fs: float, window_s: float, after_s: float,
              stable_var_k: float = 9.0) -> dict:
    raw = np.asarray(raw, dtype=float)
    i0, i1 = windows["idle"]
    idle = raw[i0:i1]
    skip = int(5 * fs)                       # ignore the first seconds after power-up
    idle = idle[skip:]
    tare = float(np.mean(idle))
    r0, r1 = windows["ref"]
    K_hat = (float(np.mean(raw[r0:r1])) - tare) / ref_nominal_g
    g = median3((idle - tare) / K_hat)
    Nw = max(2, int(math.floor(window_s * fs + 0.5)))
    Na = max(1, int(math.floor(after_s * fs + 0.5)))
    # moving (population) variance over Nw samples, averaged over the idle recording
    win = np.lib.stride_tricks.sliding_window_view(g, Nw)
    var_idle = float(np.mean(np.var(win, axis=1)))
    sigma_m = block_sd(g, Na)
    sigma_w = block_sd(g, Nw)
    weights, unstable = [], 0
    for a, b in windows["items"]:
        seg = (raw[a:b] - tare) / K_hat
        if np.var(seg) > stable_var_k * max(var_idle, 1e-12) * 4:
            unstable += 1
        weights.append(float(np.mean(seg)))
    w = np.array(weights)
    return {
        "tare_counts": tare, "K_hat": K_hat, "var_idle": var_idle, "sigma_m": sigma_m,
        "sigma_w": sigma_w, "mu_hat": float(np.mean(w)), "sigma_hat": float(np.std(w, ddof=1)),
        "p": len(w), "unstable_item_windows": unstable,
    }
