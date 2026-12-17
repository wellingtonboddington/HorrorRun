"""Checks the software runs at setup, on CALIBRATED values (mu_hat, sigma_hat, sigma_m)."""
from __future__ import annotations

import math


def min_delta(sigma_m: float, mu_min: float) -> float:
    return max(5 * math.sqrt(2) * sigma_m, 0.2 * mu_min)


def operating_range_ok(mu_hat: float, sigma_m: float, mu_min: float) -> tuple[bool, float]:
    """Spec 6.3 step 6: require min_delta < 0.5*mu_i."""
    md = min_delta(sigma_m, mu_min)
    return md < 0.5 * mu_hat, md


def look_alike_pairs(products: dict, sigma_m: float, kmax: int = 3, nsig: float = 3.0):
    """Spec 6.5 (v2 rule).  products: {pid: (mu_hat, sigma_hat)}.

    Warn if |ka*mu_a - kb*mu_b| < nsig*(s_a + s_b), s_x = sqrt(kx*sigma_x^2 + 2*sigma_m^2),
    for every pair (including a product with itself) and ka, kb in 1..kmax.
    """
    out = []
    ids = sorted(products)
    for i, a in enumerate(ids):
        for b in ids[i:]:
            mu_a, s_a0 = products[a]
            mu_b, s_b0 = products[b]
            for ka in range(1, kmax + 1):
                for kb in range(1, kmax + 1):
                    if a == b and ka == kb:
                        continue
                    if a == b and ka > kb:
                        continue
                    sa = math.sqrt(ka * s_a0 ** 2 + 2 * sigma_m ** 2)
                    sb = math.sqrt(kb * s_b0 ** 2 + 2 * sigma_m ** 2)
                    gap = abs(ka * mu_a - kb * mu_b)
                    thr = nsig * (sa + sb)
                    if gap < thr:
                        out.append({"a": a, "ka": ka, "b": b, "kb": kb, "gap_g": gap, "threshold_g": thr})
    return out


def silent_multiples(slot_products: dict, others: dict, sigma_m: float, p: int = 25, nsig: float = 3.0, kb_max: int = 3):
    """Extension of the spec's look-alike rule (which stops at k = 3): an addition of kb items of
    another product is SILENT in slot a if it fits ANY whole number ka of a's items that the
    counter would accept (ka up to a's band limit).  Example: one 180 g box in a 30 g slot = +6."""
    out = []
    for a, (mu_a, s_a) in slot_products.items():
        ka_max = k_band_limit(s_a / mu_a, p, sigma_m, mu_a, nsig)
        for b, (mu_b, s_b) in others.items():
            if b == a:
                continue
            for kb in range(1, kb_max + 1):
                ka = int(round(kb * mu_b / mu_a))
                if ka < 1 or ka > ka_max:
                    continue
                band = nsig * math.sqrt(2 * sigma_m ** 2 + ka * s_a ** 2 + ka * ka * s_a ** 2 / p)
                gap = abs(kb * mu_b - ka * mu_a)
                if gap <= band + nsig * math.sqrt(kb) * s_b:
                    out.append({"slot_product": a, "ka": ka, "foreign": b, "kb": kb, "gap_g": gap, "band_g": band})
    return out


def abs_count_sd(n: int, gamma: float, p: int, sigma_m: float, mu: float) -> float:
    """Spec 6.4: var(n_abs) ~ n*g^2*(1+n/p) + 2*(sigma_m/mu)^2."""
    return math.sqrt(n * gamma ** 2 * (1 + n / p) + 2 * (sigma_m / mu) ** 2)


def abs_count_nmax(gamma: float, p: int, sigma_m: float, mu: float, gate: float = 0.19, nlim: int = 10000):
    """Largest n with predicted SD below the gate (0 if even n=1 fails)."""
    n = 0
    while n + 1 <= nlim and abs_count_sd(n + 1, gamma, p, sigma_m, mu) < gate:
        n += 1
    return n


def abs_count_bias(n: int, gamma: float, p: int, drift_g: float, mu: float) -> float:
    return n * gamma ** 2 / p + drift_g / mu


def k_band_limit(gamma: float, p: int, sigma_m: float, mu: float, nsig: float = 3.0, frac: float = 0.5):
    """Largest |k| whose acceptance band stays below frac*mu (beyond it: AMBIGUOUS)."""
    s = gamma * mu
    k = 0
    while k < 10000:
        kk = k + 1
        band = nsig * math.sqrt(2 * sigma_m ** 2 + kk * s * s + kk * kk * s * s / p)
        if band >= frac * mu:
            break
        k = kk
    return k
