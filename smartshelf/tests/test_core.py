"""Unit tests of the core on small synthetic raw traces (no simulator)."""
import numpy as np
import pytest

from core import settings
from core.slotcore import (ALERT_NAMES, OK, OVERLOAD, SENSOR_FAULT, UNKNOWN_CHANGE, SlotCore, rnd)

CAL = {"tare_counts": 1000.0, "K_hat": 429.5, "var_idle": 1.0, "sigma_m": 0.35, "sigma_w": 0.4,
       "mu_hat": 30.0, "sigma_hat": 0.6, "p": 25}


def make(count=20):
    P = settings.make_params(10.0, 5000.0, 5, 30.0)
    return SlotCore(P, CAL, [(1, 52.0, 1.0)], count)


def trace(levels, rng, sd=1.0, fs=10.0):
    """levels: list of (seconds, grams) segments -> raw counts."""
    g = np.concatenate([np.full(int(s * fs), v) for s, v in levels]) + rng.normal(0, sd, int(sum(s for s, _ in levels) * fs))
    raw = np.rint(g * CAL["K_hat"] + CAL["tare_counts"]).astype(np.int32)
    return np.arange(len(raw)) / fs, raw


def test_round_half_away_from_zero():
    assert rnd(2.5) == 3 and rnd(-2.5) == -3 and rnd(0.49) == 0


def test_single_removal_and_return():
    rng = np.random.default_rng(1)
    t, raw = trace([(30, 600), (30, 570.4), (30, 600.1)], rng)
    c = make().run(t, raw)
    assert [e[4] for e in c.events] == [-1, 1]
    assert all(e[6] == OK for e in c.events)
    assert c.count == 20 and not c.alerts


def test_unknown_change_is_held_then_alerted():
    rng = np.random.default_rng(2)
    t, raw = trace([(30, 600), (40, 618)], rng)      # +18 g: 0.6 of an item
    c = make().run(t, raw)
    assert [ALERT_NAMES[a[1]] for a in c.alerts] == ["UNKNOWN_CHANGE"]
    assert c.count == 20 and c.uncertain


def test_transient_mass_is_not_alerted():
    rng = np.random.default_rng(3)
    t, raw = trace([(30, 600), (4, 618), (30, 600)], rng)   # something rests for 4 s then leaves
    c = make().run(t, raw)
    assert not c.alerts and c.count == 20


def test_misplaced_product_detected():
    rng = np.random.default_rng(4)
    t, raw = trace([(30, 600), (40, 652)], rng)       # one 52 g box of the other product
    c = make().run(t, raw)
    assert [ALERT_NAMES[a[1]] for a in c.alerts] == ["POSSIBLE_MISPLACE"]
    assert c.count == 20


def test_missing_samples_raise_sensor_fault():
    rng = np.random.default_rng(5)
    t, raw = trace([(30, 600)], rng)
    valid = np.ones(len(raw), bool)
    valid[100:110] = False
    c = make().run(t, raw, valid)
    assert [a[1] for a in c.alerts] == [SENSOR_FAULT] and c.alerts[0][2] == 1


def test_stuck_value_raises_sensor_fault():
    rng = np.random.default_rng(6)
    t, raw = trace([(30, 600)], rng)
    raw[200:215] = raw[200]
    c = make().run(t, raw)
    assert [(a[1], a[2]) for a in c.alerts] == [(SENSOR_FAULT, 3)]


def test_overload():
    rng = np.random.default_rng(7)
    t, raw = trace([(30, 600), (10, 5600), (30, 600)], rng)
    c = make().run(t, raw)
    assert OVERLOAD in [a[1] for a in c.alerts]


def test_restore_from_nvs_resyncs():
    rng = np.random.default_rng(8)
    t, raw = trace([(30, 600)], rng)
    c1 = make().run(t, raw)
    nvs = c1.nvs
    t2, raw2 = trace([(30, 540.2)], rng)            # two boxes gone while powered off
    P = settings.make_params(10.0, 5000.0, 5, 30.0)
    c2 = SlotCore(P, CAL, [(1, 52.0, 1.0)], 0, restore=nvs).run(t2, raw2)
    assert c2.count == 18
    assert c2.events[0][8] & 1                      # flagged as a resync event
