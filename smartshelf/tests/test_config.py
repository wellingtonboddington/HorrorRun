import math

import pytest

from sim.config import VALID_TAGS, derive, load_params, load_table


def test_every_parameter_is_tagged():
    t = load_table()
    assert len(t) > 80
    for k, p in t.items():
        assert p.tag in VALID_TAGS, k
        assert p.unit != "", k


def test_K_matches_spec():
    d = derive(load_params())
    assert d.K_nom == pytest.approx(429.5, abs=0.1)                      # 5 kg cell
    d1 = derive(load_params({"loadcell.capacity_g": 1000}))
    assert d1.K_nom == pytest.approx(2147, abs=1)                         # 1 kg cell


def test_K_independent_of_excitation_noise_not():
    a = derive(load_params({"power.option": "A"}))
    b = derive(load_params({"power.option": "B"}))
    assert a.K_nom == b.K_nom
    assert a.e_noise_g == pytest.approx(0.058, abs=0.001)
    assert b.e_noise_g == pytest.approx(0.083, abs=0.001)


def test_80sps_noise():
    d = derive(load_params({"hx711.sample_rate_sps": 80}))
    assert d.e_noise_g == pytest.approx(0.105, abs=0.001)
    assert d.x_noise_g == pytest.approx(math.sqrt(8), rel=1e-9)
    assert d.settle_s == pytest.approx(0.05)


def test_zero_tc_conversion():
    d = derive(load_params())
    assert d.zero_tc_g == pytest.approx(0.1 + 0.007, abs=0.001)          # 0.1 g/C cell + ~0.007 g/C HX711


def test_option_b_respects_datasheet_limit():
    with pytest.raises(ValueError):
        derive(load_params({"power.option": "B", "power.excitation_b_v": 3.25}))


def test_saturation_far_above_rated_load():
    d = derive(load_params())
    assert d.adc_full_scale_v == pytest.approx(0.0168, abs=1e-4)
    assert d.rated_output_v == pytest.approx(0.0043, abs=1e-5)


def test_thresholds_frozen():
    assert "2026" in str(load_params()["core.frozen_on"])
