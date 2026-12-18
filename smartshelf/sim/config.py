"""Config loader: reads config/*.yaml, keeps the source tags, computes DERIVED values.

Parameters are addressed by flat keys such as "loadcell.capacity_g".  Sweeps pass
an overrides dict with the same keys.
"""
from __future__ import annotations

import math
import os
from dataclasses import dataclass, field

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_DIR = os.path.join(ROOT, "config")
VALID_TAGS = {"PAPER", "DATASHEET", "DERIVED", "ASSUMPTION", "MEASURED"}


@dataclass
class Param:
    key: str
    value: object
    unit: str
    tag: str
    source: str
    note: str


def _read(name):
    with open(os.path.join(CONFIG_DIR, name), "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_table(path: str | None = None) -> dict[str, Param]:
    data = _read(path or "params.yaml")
    table = {}
    for section, entries in data.items():
        for key, e in entries.items():
            tag = e.get("tag")
            if tag not in VALID_TAGS:
                raise ValueError(f"{section}.{key}: tag {tag!r} not in {sorted(VALID_TAGS)}")
            for req in ("value", "unit", "source", "note"):
                if req not in e:
                    raise ValueError(f"{section}.{key}: missing '{req}'")
            table[f"{section}.{key}"] = Param(f"{section}.{key}", e["value"], str(e["unit"]), tag,
                                              str(e["source"]), str(e["note"]))
    return table


def load_params(overrides: dict | None = None) -> dict:
    p = {k: v.value for k, v in load_table().items()}
    for k, v in (overrides or {}).items():
        if k not in p:
            raise KeyError(f"unknown parameter override {k}")
        p[k] = v
    return p


def load_products() -> dict:
    out = {}
    for pid, e in _read("products.yaml")["products"].items():
        out[pid] = {"id": pid, "name": e["name"], "mu_g": float(e["mu_g"]),
                    "sigma_g": float(e["mu_g"]) * float(e["gamma_pct"]) / 100.0, "lookalike_of": e.get("lookalike_of")}
    return out


def load_slots() -> list:
    return _read("slots.yaml")["slots"]


@dataclass
class Derived:
    fs: float
    capacity_g: float
    excitation_v: float
    K_nom: float                 # counts per gram (nominal, before unit tolerance)
    e_noise_g: float             # electronic noise, g rms per sample
    x_noise_g: float             # extra noise, g per sample at this rate
    span_tc: float               # per degC (load cell + HX711 gain drift)
    zero_tc_g: float             # g per degC (load cell + HX711 offset drift)
    settle_s: float
    adc_full_scale_v: float
    rated_output_v: float
    notes: list = field(default_factory=list)


def derive(p: dict) -> Derived:
    fs = float(p["hx711.sample_rate_sps"])
    if fs not in (10.0, 80.0):
        raise ValueError("HX711 internal oscillator rates are 10 or 80 SPS")
    cap = float(p["loadcell.capacity_g"])
    S = float(p["loadcell.sensitivity_mv_v"]) * 1e-3          # V/V
    E = float(p["power.excitation_a_v"] if p["power.option"] == "A" else p["power.excitation_b_v"])
    if p["power.option"] == "B" and E > 3.3 - float(p["hx711.avdd_headroom_v"]):
        raise ValueError("option B excitation exceeds the 3.3 V - 100 mV limit of the datasheet")
    gain = float(p["hx711.gain"])
    bits = int(p["hx711.adc_bits"])
    # K = S*gain*2^24/capacity  (ratiometric: E cancels)
    K = S * gain * 2 ** bits / cap
    v_per_g = S * E / cap
    nv = float(p["hx711.noise_nv_10sps"] if fs == 10 else p["hx711.noise_nv_80sps"]) * 1e-9
    e_g = nv / v_per_g
    # extra noise is specified per sample at 10 SPS; white noise of the same
    # spectral density has sqrt(8) times the per-sample sd at 80 SPS.
    x_g = float(p["noise.sigma_x_g"]) * (1.0 if fs == 10 else math.sqrt(8.0))
    span = float(p["loadcell.span_tc_pct_C"]) / 100.0 + float(p["hx711.gain_drift_ppm_C"]) * 1e-6
    zero = (float(p["loadcell.zero_tc_pct_cap_10C"]) / 100.0 * cap / 10.0
            + float(p["hx711.offset_drift_nv_C"]) * 1e-9 / v_per_g)
    return Derived(fs=fs, capacity_g=cap, excitation_v=E, K_nom=K, e_noise_g=e_g, x_noise_g=x_g,
                   span_tc=span, zero_tc_g=zero,
                   settle_s=float(p["hx711.settling_conversions"]) / fs,
                   adc_full_scale_v=0.5 * E / gain, rated_output_v=S * E)


def derived_table(p: dict) -> list[tuple[str, str, str, str]]:
    """Rows (name, value, unit, how) for the report's DERIVED block."""
    d = derive(p)
    return [
        ("K (counts per gram)", f"{d.K_nom:.1f}", "counts/g", "S*128*2^24/capacity"),
        ("Electronic noise", f"{d.e_noise_g:.3f}", "g rms", "datasheet nV / (S*E/capacity)"),
        ("Extra noise at this rate", f"{d.x_noise_g:.3f}", "g per sample", "sigma_x (x sqrt(8) at 80 SPS)"),
        ("Span coefficient a", f"{d.span_tc*100:.4f}", "%/C", "load cell + HX711 gain drift"),
        ("Zero coefficient b", f"{d.zero_tc_g:.4f}", "g/C", "load cell + HX711 offset drift"),
        ("HX711 settling", f"{d.settle_s*1000:.0f}", "ms", "4 conversions"),
        ("ADC full scale", f"{d.adc_full_scale_v*1000:.1f}", "mV", "0.5*AVDD/128"),
        ("Cell output at rated load", f"{d.rated_output_v*1000:.2f}", "mV", "S*E"),
    ]
