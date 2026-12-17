import pytest

from core.setup_checks import abs_count_nmax, abs_count_sd, k_band_limit, look_alike_pairs, operating_range_ok


@pytest.mark.parametrize("gamma,expected", [(0.05, 9), (0.03, 18), (0.02, 32), (0.01, 72)])
def test_band_reaches_half_item_where_spec_says(gamma, expected):
    # spec 6.4: band reaches half an item at |k| ~ 9, 18, 32, 72 (sigma_m small, p = 25)
    assert abs(k_band_limit(gamma, 25, 0.0, 30.0) + 1 - expected) <= 1


@pytest.mark.parametrize("gamma,n,sd", [(0.01, 20, 0.06), (0.01, 50, 0.12), (0.01, 100, 0.22),
                                        (0.03, 20, 0.18), (0.03, 50, 0.37), (0.03, 100, 0.67),
                                        (0.05, 20, 0.30), (0.05, 50, 0.61), (0.05, 100, 1.12)])
def test_abs_count_sd_table(gamma, n, sd):
    assert abs_count_sd(n, gamma, 25, 0.0, 30.0) == pytest.approx(sd, abs=0.006)


def test_nmax_gate():
    n = abs_count_nmax(0.02, 25, 0.0, 30.0)
    assert abs_count_sd(n, 0.02, 25, 0, 30) < 0.19 <= abs_count_sd(n + 1, 0.02, 25, 0, 30)


def test_lookalike_catches_multiples_and_near_identical():
    reg = {"A": (30.0, 0.6), "M60": (60.0, 1.2), "A2": (30.3, 0.606), "D": (180.0, 3.6)}
    w = look_alike_pairs(reg, 0.35)
    pairs = {(x["a"], x["ka"], x["b"], x["kb"]) for x in w}
    assert ("A", 2, "M60", 1) in pairs
    assert ("A", 1, "A2", 1) in pairs
    assert not any(x["a"] == "D" and x["b"] == "D" for x in w)


def test_operating_range():
    assert operating_range_ok(30.0, 0.35, 30.0)[0]
    assert not operating_range_ok(10.0, 1.8, 10.0)[0]      # 10 g boxes with sigma_x = 5 g
