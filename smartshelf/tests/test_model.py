import numpy as np
import pytest

from sim.config import load_params
from sim.model import RAIL_HI, Timeline, make_unit, moving_average_causal, render


def test_step_bin_average_is_exact():
    tl = Timeline(10, 10)
    tl.add_step(2.05, 0.0, 30.0)          # step half-way through bin 20
    assert tl.L[19] == pytest.approx(0)
    assert tl.L[20] == pytest.approx(15.0, abs=1e-3)
    assert tl.L[21] == pytest.approx(30.0)


def test_ramp_reaches_full_value():
    tl = Timeline(10, 10)
    tl.add_step(1.0, 4.0, -60.0)
    assert tl.L[9] == 0.0
    assert -60.0 < tl.L[30] < 0.0                 # mid-ramp
    assert tl.L[60] == pytest.approx(-60.0)


def test_hx711_filter_settles_in_4_conversions():
    x = np.r_[np.zeros(10), np.ones(10)]
    y = moving_average_causal(x, 4)
    assert y[12] < 1 and y[13] == pytest.approx(1.0)


def test_render_counts_and_rails():
    p = load_params()
    rng = np.random.default_rng(0)
    u = make_unit(p, rng)
    assert abs(u.K / 429.5 - 1) <= 0.0101
    tl = Timeline(10, 60)
    tl.set_initial_load(600)
    tl.broken_wire(30, 31)
    raw, valid = render(tl, u, rng)
    assert raw.dtype == np.int32 and valid.all()
    assert (raw[300:310] == RAIL_HI).all()
    g = (raw[:250] - u.offset) / u.K
    assert np.mean(g[50:]) == pytest.approx(600, abs=2)
