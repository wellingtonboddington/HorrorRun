"""Regression tests for the code-review findings of 2026-12-18 (PROGRESS.md, "Adversarial review").
Each test runs on the Python reference core and on the C++ core the firmware runs."""
import shutil

import numpy as np
import pytest

from core import settings
from core.slotcore import ALERT_NAMES, STABLE, SlotCore

CAL = {"tare_counts": 1000.0, "K_hat": 429.5, "var_idle": 1.0, "sigma_m": 0.35, "sigma_w": 0.4,
       "mu_hat": 30.0, "sigma_hat": 0.6, "p": 25}
FS = 10.0
OTHERS = [(1, 52.0, 1.0)]

ENGINES = ["py"] + (["c"] if (shutil.which("g++") or shutil.which("clang++")) else [])


def core(engine, count=20, restore=None, **ov):
    P = settings.make_params(FS, 5000.0, 5, 30.0)
    P.update(ov)
    if engine == "py":
        return SlotCore(P, CAL, OTHERS, count, restore=restore)
    from core.cbinding import CCore
    return CCore(P, CAL, OTHERS, count, restore=restore)


def trace(levels, seed=0, sd=1.0):
    rng = np.random.default_rng(seed)
    g = np.concatenate([np.full(int(round(s * FS)), v, dtype=float) for s, v in levels])
    g = g + rng.normal(0, sd, len(g))
    raw = np.rint(g * CAL["K_hat"] + CAL["tare_counts"]).astype(np.int64)
    return np.arange(len(raw)) / FS, raw


def names(c):
    return [ALERT_NAMES[a[1]] for a in c.alerts]


@pytest.mark.parametrize("engine", ENGINES)
def test_recount_entered_while_settling_is_not_added_twice(engine):
    t, raw = trace([(30, 600), (40, 900)], seed=1)          # 20 boxes, staff add 10
    c = core(engine)
    cut = int(32 * FS)                                     # recount typed 2 s after the last box
    c.run(t[:cut], raw[:cut])
    assert c.state != STABLE
    assert c.set_count(t[cut], 30)
    c.run(t[cut:], raw[cut:])
    assert c.count == 30 and not c.uncertain and not c.alerts


@pytest.mark.parametrize("engine", ENGINES)
def test_confirm_empty_while_settling(engine):
    t, raw = trace([(30, 150), (40, 0)], seed=2)
    c = core(engine, count=5)
    cut = int(31.5 * FS)
    c.run(t[:cut], raw[:cut])
    c.confirm_empty(t[cut])
    c.run(t[cut:], raw[cut:])
    assert c.count == 0 and not c.uncertain and "RECOUNT_NEEDED" not in names(c)


@pytest.mark.parametrize("engine", ENGINES)
def test_negative_count_is_rejected(engine):
    t, raw = trace([(30, 600), (30, 600)], seed=3)
    c = core(engine)
    c.run(t[:300], raw[:300])
    assert c.set_count(t[300], -1) is False
    c.run(t[300:], raw[300:])
    assert c.count == 20


@pytest.mark.parametrize("engine", ENGINES)
def test_two_misplaced_boxes_taken_together_and_recount(engine):
    # two 52 g boxes of another product put in, later both taken in one grab (-104 g)
    t, raw = trace([(30, 600), (30, 652), (30, 704), (200, 600)], seed=4)
    c = core(engine)
    c.run(t, raw)
    assert names(c).count("POSSIBLE_MISPLACE") == 2
    assert "UNKNOWN_CHANGE" not in names(c) and "RECOUNT_NEEDED" not in names(c)
    assert c.count == 20 and c.nvs["offsets"] == []


@pytest.mark.parametrize("engine", ENGINES)
def test_recount_clears_misplaced_records_the_weight_disproves(engine):
    # a misplaced box goes in, then is taken out together with 3 own boxes; the user recounts 17
    t, raw = trace([(30, 600), (30, 652), (5, 600), (300, 510)], seed=5)
    c = core(engine)
    cut = int(80 * FS)
    c.run(t[:cut], raw[:cut])
    c.set_count(t[cut], 17)
    c.run(t[cut:], raw[cut:])
    assert c.count == 17 and "RECOUNT_NEEDED" not in names(c)
    assert all(o[2] != 0 for o in c.nvs["offsets"])


@pytest.mark.parametrize("engine", ENGINES)
def test_confirm_empty_clears_a_negative_fault(engine):
    # a 400 g tray is zeroed in by mistake, then removed: the plate reads -400 g (below -250 g)
    t, raw = trace([(30, 400), (30, 400), (60, 0)], seed=6)
    c = core(engine, count=0)
    cut = int(40 * FS)
    c.run(t[:cut], raw[:cut])
    c.confirm_empty(t[cut])                                # zero includes the tray
    cut2 = int(80 * FS)
    c.run(t[cut:cut2], raw[cut:cut2])
    assert "SENSOR_FAULT" in names(c)
    c.confirm_empty(t[cut2])
    c.run(t[cut2:], raw[cut2:])
    assert c.state == STABLE and c.count == 0


@pytest.mark.parametrize("engine", ENGINES)
def test_single_glitched_sample_is_not_a_fault(engine):
    t, raw = trace([(60, 600)], seed=7)
    raw = raw.copy()
    raw[400] = 2 ** 23 - 1                                 # one sample at the rail
    raw[500] = int(CAL["tare_counts"] - 400 * CAL["K_hat"])  # one sample far below zero
    c = core(engine)
    c.run(t, raw)
    assert "SENSOR_FAULT" not in names(c)
    raw[200:203] = 2 ** 23 - 1                             # three in a row is a fault
    c = core(engine)
    c.run(t, raw)
    assert "SENSOR_FAULT" in names(c)


@pytest.mark.parametrize("engine", ENGINES)
def test_plate_that_never_settles_raises_slot_busy(engine):
    t = np.arange(0, 400 * FS) / FS
    g = 600 + np.where(t > 30, 4 * np.sin(2 * np.pi * 0.25 * t), 0) + np.random.default_rng(8).normal(0, 1, len(t))
    raw = np.rint(g * CAL["K_hat"] + CAL["tare_counts"]).astype(np.int64)
    c = core(engine)
    c.run(t, raw)
    assert names(c).count("SLOT_BUSY") >= 1   # one per unsettled stretch of 120 s or more


@pytest.mark.parametrize("engine", ENGINES)
def test_reboot_during_alert_hold_still_alerts(engine):
    t, raw = trace([(30, 600), (5, 618), (60, 618)], seed=9)   # +18 g that stays
    c = core(engine)
    cut = int(40 * FS)                                      # reboot 5 s into the 10 s hold
    c.run(t[:cut], raw[:cut])
    nv = c.nvs
    assert any(o[5] == 0 for o in nv["offsets"])
    c2 = core(engine, count=nv["count"], restore=nv)
    c2.run(t[cut:], raw[cut:])
    assert "UNKNOWN_CHANGE" in names(c2) and c2.uncertain


@pytest.mark.parametrize("engine", ENGINES)
def test_alerted_unexplained_records_merge(engine):
    # eight small objects left on a 60-box shelf (absolute check off): the record list must not fill up
    lv, seg = 1800.0, [(30, 1800.0)]
    for i in range(8):
        lv += 13.0 if i % 2 == 0 else -9.0
        seg.append((20, lv))
    t, raw = trace(seg, seed=10)
    c = core(engine, count=60)
    c.run(t, raw)
    assert len(c.nvs["offsets"]) <= 1


def test_cpp_core_refuses_a_window_it_cannot_hold():
    if "c" not in ENGINES:
        pytest.skip("no C++ compiler")
    P = settings.make_params(80.0, 5000.0, 5, 30.0, overrides={"window_s": 2.0})
    from core.cbinding import CCore
    with pytest.raises(ValueError):
        CCore(P, CAL, OTHERS, 20)
