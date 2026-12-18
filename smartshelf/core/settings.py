"""Core thresholds.  These come from the `core:` section of config/params.yaml (tuned,
then frozen) plus the slot's setup.  Nothing here is ground truth."""
from __future__ import annotations

import os

import yaml

_CFG = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config", "params.yaml")
SETTLING_CONVERSIONS = 4   # HX711 datasheet [3]


def core_section(path: str = _CFG) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return {k: v["value"] for k, v in data["core"].items()}


def make_params(fs: float, capacity_g: float, reorder_level: int, mu_min: float,
                overrides: dict | None = None, path: str = _CFG) -> dict:
    c = core_section(path)
    c.update(overrides or {})
    return {
        "fs": float(fs),
        "window_s": float(c["window_s"]),
        "stable_s": float(c["stable_s"]),
        "after_s": float(c["after_s"]),
        "settle_s": SETTLING_CONVERSIONS / float(fs),
        "ref_tau_s": float(c["ref_tau_s"]),
        "var_k": float(c["var_k"]),
        "shift_h": float(c["shift_h"]),
        "accept_nsig": float(c["accept_nsig"]),
        "band_frac": float(c["band_frac"]),
        "abs_sd_gate": float(c["abs_sd_gate"]),
        "recount_n": int(c["recount_n"]),
        "abs_interval_s": float(c["abs_interval_s"]),
        "fault_missing_n": int(c["fault_missing_n"]),
        "fault_repeat_n": int(c["fault_repeat_n"]),
        "fault_neg_frac": float(c["fault_neg_frac"]),
        "overload_hold_s": float(c["overload_hold_s"]),
        "misplace_kmax": int(c["misplace_kmax"]),
        "unknown_hold_s": float(c["unknown_hold_s"]),
        "add_hold_k": int(c["add_hold_k"]),
        "add_hold_s": float(c["add_hold_s"]),
        "capacity_g": float(capacity_g),
        "reorder_level": int(reorder_level),
        "mu_min": float(mu_min),
        "fault_confirm_n": int(c["fault_confirm_n"]),
        "busy_alert_s": float(c["busy_alert_s"]),
    }
