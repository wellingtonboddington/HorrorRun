"""Physical model of one weighing slot: load cell + HX711 (spec section 6.1).

    m(t)   = (1 + a*dT(t)) * (L(t) + c(t)) + b*dT(t) + d(t) + v(t)
    y(t)   = H(m)(t)                     4-tap moving average (HX711 settling, ASSUMPTION shape)
    raw(t) = clip(round(K*(y(t) + e(t))) + offset, -2^23, 2^23-1)

Implementation notes (also in the report):
* L and v are built at the conversion rate, but every step and waveform is
  averaged exactly over each conversion period (the HX711 integrates over its
  conversion).  Waveforms use a fine grid of >= 160 Hz, so 5-15 Hz bumps are not
  aliased.
* Noise e is added after H, so that sigma_x and the datasheet noise are the
  per-sample output sd, as they are specified.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from scipy.signal import lfilter

from .config import derive

RAIL_HI = 2 ** 23 - 1
RAIL_LO = -(2 ** 23)


class Timeline:
    """True load L and disturbance force v, sampled per conversion period."""

    def __init__(self, fs: float, duration_s: float, fine_hz: float = 160.0):
        self.fs = float(fs)
        self.n = int(round(duration_s * fs))
        self.duration_s = self.n / self.fs
        self.L = np.zeros(self.n)
        self.v = np.zeros(self.n)
        self.M = max(2, int(math.ceil(fine_hz / fs)))
        self.valid = np.ones(self.n, dtype=bool)      # False = no data-ready (disconnected / powered down)
        self.rail = np.zeros(self.n, dtype=bool)      # True = broken wire, reading stuck at a rail

    def idx(self, t):
        return int(min(max(0, math.floor(t * self.fs)), self.n))

    def set_initial_load(self, grams: float):
        self.L += grams

    def add_step(self, tc: float, ramp: float, delta: float):
        """Load change of `delta` g, linear ramp from tc to tc+ramp, exact per-bin average."""
        if delta == 0.0 or tc >= self.duration_s:
            return
        r = max(ramp, 1e-6)
        fs = self.fs
        k0 = max(0, int(math.floor(tc * fs)))
        k1 = min(self.n, int(math.ceil((tc + r) * fs)) + 1)
        t0 = np.arange(k0, k1) / fs
        t1 = t0 + 1.0 / fs

        def G(t):  # integral of clip((s-tc)/r, 0, 1) ds from -inf to t
            return np.where(t < tc, 0.0,
                            np.where(t < tc + r, (t - tc) ** 2 / (2 * r), r / 2 + (t - tc - r)))

        self.L[k0:k1] += delta * (G(t1) - G(t0)) * fs
        self.L[k1:] += delta

    def add_wave(self, t0: float, dur: float, func, target: str = "v"):
        """Add func(t - t0) on [t0, t0+dur), averaged over each conversion period."""
        fs, M = self.fs, self.M
        k0 = max(0, int(math.floor(t0 * fs)))
        k1 = min(self.n, int(math.ceil((t0 + dur) * fs)))
        if k1 <= k0:
            return
        tf = (np.arange(k0 * M, k1 * M) + 0.5) / (M * fs)
        rel = tf - t0
        vals = np.where((rel >= 0) & (rel < dur), func(np.clip(rel, 0, dur)), 0.0)
        arr = self.v if target == "v" else self.L
        arr[k0:k1] += vals.reshape(-1, M).mean(axis=1)

    def disconnect(self, t0, t1):
        self.valid[self.idx(t0):self.idx(t1)] = False

    def broken_wire(self, t0, t1):
        self.rail[self.idx(t0):self.idx(t1)] = True


# ---------------------------------------------------------------- waveforms

def damped_sine(A, tau, f):
    w = 2 * math.pi * f
    return lambda t: A * np.exp(-t / tau) * np.sin(w * t)


def hand_force(rng, A, cv, dur, edge=0.15, floor_sd=0.0, nf=4, fmin=0.3, fmax=6.0):
    """Hand pressing/resting: trapezoid envelope with physiological unsteadiness.

    Unsteadiness = sum of nf sinusoids (fmin-fmax Hz, random phase), scaled to sd = cv*A
    (or floor_sd, whichever is larger).  All ASSUMPTION (traffic.tremor_*, hand_* in params.yaml).
    """
    fr = rng.uniform(fmin, fmax, nf)
    ph = rng.uniform(0, 2 * math.pi, nf)
    am = rng.rayleigh(1.0, nf)
    norm = math.sqrt(float(np.sum(am ** 2)) / 2.0)
    sd = max(cv * A, floor_sd)
    e = max(min(edge, dur / 2), 1e-3)

    def f(t):
        env = np.clip(t / e, 0, 1) * np.clip((dur - t) / e, 0, 1)
        wob = np.zeros_like(t)
        for i in range(nf):
            wob += am[i] * np.sin(2 * math.pi * fr[i] * t + ph[i])
        return env * (A + sd * wob / norm)
    return f


# ---------------------------------------------------------------- temperature

def body_temperature(p: dict, duration_s: float, fs_T: float = 1.0):
    """Returns (t, T_air, T_body) on a 1 Hz grid; t=0 is the start of the operating day."""
    prof = p["environment.temp_profile"]
    tmin, tmax = float(p["environment.temp_min_c"]), float(p["environment.temp_max_c"])
    h0 = float(p["environment.day_start_h"])
    tau_h = float(p["environment.body_lag_tau_min"]) / 60.0
    t = np.arange(0.0, duration_s + 2.0, 1.0 / fs_T)
    h = h0 + t / 3600.0
    mid, amp = (tmin + tmax) / 2, (tmax - tmin) / 2
    if prof == "cycle":
        w = 2 * math.pi / 24.0
        air = mid - amp * np.cos(w * (h - 3.0))
        # periodic steady state of a first-order lag
        g = 1.0 / math.sqrt(1 + (w * tau_h) ** 2)
        body = mid - amp * g * np.cos(w * (h - 3.0) - math.atan(w * tau_h))
        return t, air, body
    if prof == "constant":
        air = np.full_like(t, mid)
        return t, air, air.copy()
    if prof == "ramp":
        rs = float(p["environment.ramp_start_h"]) * 3600
        rd = float(p["environment.ramp_duration_h"]) * 3600
        air = tmin + (tmax - tmin) * np.clip((t - rs) / rd, 0, 1)
        a = math.exp(-1.0 / (fs_T * tau_h * 3600))
        body = lfilter([1 - a], [1, -a], air, zi=[a * tmin])[0]
        return t, air, body
    raise ValueError(f"unknown temperature profile {prof}")


# ---------------------------------------------------------------- one unit

@dataclass
class Unit:
    """One physical slot: load cell + HX711 module.  Ground truth; never given to core/."""
    fs: float
    capacity_g: float
    K: float
    offset: int
    span_tc: float
    zero_tc_g: float
    creep_frac: float
    creep_tau_s: float
    drift_step_g: float
    e_sd: float
    x_sd: float
    noise_mode: str
    ar1_phi: float
    offcentre_sd: float


def make_unit(p: dict, rng: np.random.Generator) -> Unit:
    d = derive(p)
    tol = float(p["loadcell.k_unit_tolerance_pct"]) / 100
    return Unit(
        fs=d.fs, capacity_g=d.capacity_g,
        K=d.K_nom * (1 + rng.uniform(-tol, tol)),
        offset=int(round(rng.normal(0, float(p["hx711.offset_counts_sd"])))),
        span_tc=d.span_tc, zero_tc_g=d.zero_tc_g,
        creep_frac=float(p["loadcell.creep_frac_pct"]) / 100,
        creep_tau_s=float(p["loadcell.creep_tau_min"]) * 60,
        drift_step_g=float(p["loadcell.zero_drift_g_sqrth"]) * math.sqrt(1.0 / d.fs / 3600.0),
        e_sd=d.e_noise_g, x_sd=d.x_noise_g,
        noise_mode=str(p["noise.mode"]), ar1_phi=float(p["noise.ar1_phi"]),
        offcentre_sd=float(p["loadcell.offcentre_sd_pct"]) / 100,
    )


def moving_average_causal(x, taps):
    c = np.cumsum(np.concatenate([np.full(taps - 1, x[0]), x]))
    c = np.concatenate([[0.0], c])
    return (c[taps:] - c[:-taps]) / taps


def render(tl: Timeline, unit: Unit, rng: np.random.Generator, dT=None, drift=True,
           creep0: float = 0.0, taps: int = 4, return_internals: bool = False):
    """Turn a Timeline into raw HX711 counts.  dT: body temperature minus calibration temperature,
    one value per sample (or None for 0)."""
    n, fs = tl.n, tl.fs
    L = tl.L
    a = math.exp(-1.0 / (fs * unit.creep_tau_s))
    c = lfilter([(1 - a) * unit.creep_frac], [1, -a], L, zi=[a * creep0])[0]
    if dT is None:
        dT = np.zeros(n)
    d = np.cumsum(rng.normal(0, unit.drift_step_g, n)) if drift else np.zeros(n)
    m = (1 + unit.span_tc * dT) * (L + c) + unit.zero_tc_g * dT + d + tl.v
    y = moving_average_causal(m, taps)
    e = rng.normal(0, unit.e_sd, n)
    if unit.noise_mode == "ar1":
        phi = unit.ar1_phi ** (10.0 / fs)
        e += lfilter([math.sqrt(1 - phi ** 2) * unit.x_sd], [1, -phi], rng.normal(0, 1, n))
    else:
        e += rng.normal(0, unit.x_sd, n)
    raw = np.rint(unit.K * (y + e)) + unit.offset
    raw = np.clip(raw, RAIL_LO, RAIL_HI).astype(np.int32)
    raw[tl.rail] = RAIL_HI
    if return_internals:
        return raw, tl.valid.copy(), {"L": L.copy(), "c": c, "d": d, "m": m, "y": y}
    return raw, tl.valid.copy()


def dT_for(p: dict, n: int, fs: float, t_offset: float = 0.0):
    """Body temperature minus calibration temperature (calibration at t=0 of the day)."""
    t, _, body = body_temperature(p, t_offset + n / fs + 2)
    ts = t_offset + np.arange(n) / fs
    return np.interp(ts, t, body) - body[0], np.interp(ts, t, body)


class FixedNoiseRenderer:
    """Renders a Timeline repeatedly with the SAME noise and drift draws (live dashboard):
    after an injected action only the load/disturbance part of the future changes."""

    def __init__(self, tl: Timeline, unit: Unit, seed: int, dT=None, taps: int = 4):
        rng = np.random.default_rng(seed)
        n, fs = tl.n, tl.fs
        self.tl, self.unit, self.taps = tl, unit, taps
        self.dT = dT if dT is not None else np.zeros(n)
        self.d = np.cumsum(rng.normal(0, unit.drift_step_g, n))
        e = rng.normal(0, unit.e_sd, n)
        if unit.noise_mode == "ar1":
            phi = unit.ar1_phi ** (10.0 / fs)
            e += lfilter([math.sqrt(1 - phi ** 2) * unit.x_sd], [1, -phi], rng.normal(0, 1, n))
        else:
            e += rng.normal(0, unit.x_sd, n)
        self.e = e

    def render(self):
        u, tl = self.unit, self.tl
        a = math.exp(-1.0 / (tl.fs * u.creep_tau_s))
        c = lfilter([(1 - a) * u.creep_frac], [1, -a], tl.L, zi=[0.0])[0]
        m = (1 + u.span_tc * self.dT) * (tl.L + c) + u.zero_tc_g * self.dT + self.d + tl.v
        y = moving_average_causal(m, self.taps)
        raw = np.clip(np.rint(u.K * (y + self.e)) + u.offset, RAIL_LO, RAIL_HI).astype(np.int32)
        raw[tl.rail] = RAIL_HI
        return raw, tl.valid.copy()
