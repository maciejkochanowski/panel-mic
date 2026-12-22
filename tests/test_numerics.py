"""Exact rational checks of the numerical routines behind the top-well rule."""
import math
from fractions import Fraction
from math import comb

import pytest

from panel_mic.numerics import binomial_cutoff, cp_lower, cp_upper, minimum_reference


def exact_cdf(n, k, q):
    """Closed polynomial, independent of the production positive recurrence."""
    if k < 0:
        return Fraction(0)
    if k >= n:
        return Fraction(1)
    a, b = Fraction(q).as_integer_ratio()
    return Fraction(sum(math.comb(n, j)*a**j*(b-a)**(n-j)
                        for j in range(k+1)), b**n)


@pytest.mark.parametrize('n,k,alpha', [
    (4, 1, .05), (8, 0, .05), (10, 1, .025), (874, 0, .01),
    (1250, 0, .05639926893788604), (1303, 0, .01),
    (1499, 0, .001), (3, 1, .125), (3, 3, .05),
])
def test_cp_upper_is_on_safe_side_of_exact_inverse(n, k, alpha):
    upper = cp_upper(k, n, alpha)
    if k == n:
        assert upper == 1.
    else:
        assert exact_cdf(n, k, upper) <= Fraction(alpha)
    lower = cp_lower(k, n, alpha)
    if k == 0:
        assert lower == 0.
    else:
        assert 1-exact_cdf(n, k-1, lower) <= Fraction(alpha)

def test_minimum_reference_proves_both_sides_of_logarithmic_tie():
    q = .002991249545095296
    n = minimum_reference(q, .05)
    assert n == 1001
    assert exact_cdf(n, 0, q) <= Fraction(.05)
    assert exact_cdf(n-1, 0, q) > Fraction(.05)
    assert binomial_cutoff(n, q, .05) == 0
    assert binomial_cutoff(n-1, q, .05) is None

def test_minimum_reference_exact_equality_and_large_zero_count_regime():
    assert minimum_reference(.5, .25) == 2
    q = .0001
    n = minimum_reference(q, .05)
    assert n > 10000
    assert exact_cdf(n, 0, q) <= Fraction(.05)
    assert exact_cdf(n-1, 0, q) > Fraction(.05)
    assert binomial_cutoff(n, q, .05) == 0
    assert binomial_cutoff(n-1, q, .05) is None

def test_unresolved_numerics_do_not_invent_a_bound_or_an_exact_minimum(monkeypatch):
    from panel_mic import numerics
    numerics._cp_upper.cache_clear()
    monkeypatch.setattr(numerics, '_cdf_relation', lambda *args: None)
    assert numerics.cp_upper(1, 12, .05) == 1.
    assert numerics.minimum_reference(.01, .05) is None
    numerics._cp_upper.cache_clear()


def test_small_cutoffs_against_independent_rational_enumeration():
    alpha = Fraction(1, 16)
    for n in range(1, 25):
        for q in (Fraction(1, 4), Fraction(1, 2), Fraction(3, 4)):
            cumulative = Fraction(0)
            expected = None
            for k in range(n + 1):
                cumulative += comb(n, k) * q**k * (1-q)**(n-k)
                if cumulative <= alpha:
                    expected = k
            assert binomial_cutoff(n, float(q), float(alpha)) == expected

def test_small_exact_cdf_and_strict_sf_ties():
    from panel_mic.numerics import excess_tail_significant, _cdf_at_most
    for n in range(2, 10):
        for q in (Fraction(1, 4), Fraction(1, 2), Fraction(3, 4)):
            cumulative = Fraction(0)
            for k in range(n + 1):
                cumulative += comb(n, k) * q**k * (1-q)**(n-k)
                if 0 < cumulative < Fraction(1, 2):
                    a = float(cumulative)
                    assert _cdf_at_most(k, n, float(q), a)
                    assert not _cdf_at_most(k, n, float(q), math.nextafter(a, 0))
                survival = 1 - cumulative
                if 0 < survival < Fraction(1, 2):
                    a = float(survival)
                    assert not excess_tail_significant(k+1, n, float(q), a)
                    assert excess_tail_significant(k+1, n, float(q), math.nextafter(a, 1))
