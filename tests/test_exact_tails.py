"""p_above and p_inside as exact rational numbers rounded once to the nearest double, and the one interval definition
(the exact decision thresholds) against the order statistics of the binomial quantile function."""
import math
import random
from fractions import Fraction
from math import comb

import pytest
from scipy.stats import binom

from panel_mic import Reference, certify
from panel_mic.integrated import exact_tails
from panel_mic.wording import _B, _W, _kth, _label, _spans, interval_by_rule, report, sample_and_interval

PS = (.5, .9, .95, .99, .999)


def oracle(n, above, possible, p):
    """Independent exact computation: every term of the binomial distribution in integers over the common denominator
    v^n (eps = u/v), each tail summed term by term and divided once."""
    eps = 1 - Fraction(str(p))
    u, v = eps.numerator, eps.denominator
    powers_u, powers_w = [1], [1]
    for _ in range(n):
        powers_u.append(powers_u[-1] * u)
        powers_w.append(powers_w[-1] * (v - u))
    term = [comb(n, k) * powers_u[k] * powers_w[n - k] for k in range(n + 1)]
    total = powers_u[0] * v ** n
    return float(Fraction(sum(term[max(above, 0):]), total)), float(Fraction(sum(term[:max(possible + 1, 0)]), total))


@pytest.mark.parametrize('p', PS)
def test_exact_tails_equal_the_rational_oracle_for_small_n(p):
    for n in range(1, 26):
        for above in range(-1, n + 3):
            for possible in range(-1, n + 2):
                assert exact_tails(n, above, possible, p) == oracle(n, above, possible, p), (n, above, possible, p)


@pytest.mark.parametrize('p', PS)
def test_exact_tails_for_every_count_up_to_300_isolates(p):
    """Every n from 1 to 300 and every count A and possible from -1 to n + 2, against integer sums of the binomial
    terms C(n, k) u^k (v - u)^(n - k) over v^n (eps = u/v as written), each tail rounded once."""
    eps = 1 - Fraction(str(p))
    u, v = eps.numerator, eps.denominator
    for n in range(1, 301):
        terms = [comb(n, k) * u ** k * (v - u) ** (n - k) for k in range(n + 1)]
        total = v ** n
        assert sum(terms) == total
        upper, lower = [0] * (n + 2), [0] * (n + 1)
        for k in range(n, -1, -1):
            upper[k] = upper[k + 1] + terms[k]
        running = 0
        for k in range(n + 1):
            running += terms[k]
            lower[k] = running
        for k in range(-1, n + 3):
            want_above = 1.0 if k <= 0 else 0.0 if k > n else float(Fraction(upper[k], total))
            want_inside = 0.0 if k < 0 else 1.0 if k >= n else float(Fraction(lower[k], total))
            assert exact_tails(n, k, k, p) == (want_above, want_inside), (n, k, p)


def test_exact_tails_against_mpmath():
    mpmath = pytest.importorskip('mpmath')
    mpmath.mp.prec = 300
    rng = random.Random(5)
    for _ in range(40):
        n, p = rng.choice([10, 100, 1000, 3000]), rng.choice(PS)
        k = rng.randint(0, n)
        eps = mpmath.mpf(1) - mpmath.mpf(str(p))
        above = mpmath.fsum(mpmath.binomial(n, j) * eps ** j * (1 - eps) ** (n - j) for j in range(k, n + 1))
        assert exact_tails(n, k, k, p)[0] == float(above)


def test_exact_tails_equal_the_rational_oracle_for_larger_n():
    rng = random.Random(7)
    for _ in range(60):
        n, p = rng.choice([50, 300, 1000, 2500, 5000]), rng.choice(PS)
        above, possible = rng.randint(0, n // 5), rng.randint(0, n // 3)
        assert exact_tails(n, above, possible, p) == oracle(n, above, possible, p)


def test_exact_tails_use_p_as_written_not_the_float():
    """eps is 1 - 0.95 = 1/20 exactly; the float 1 - 0.95 is 0.050000000000000044."""
    n = 40
    assert exact_tails(n, 3, 3, .95)[0] == float(sum(Fraction(comb(n, k), 20 ** k) * Fraction(19, 20) ** (n - k) for k in range(3, n + 1)))


def test_exact_tails_round_to_nearest_including_subnormal_and_underflow():
    n = 107
    assert exact_tails(n, n, 0, .999)[0] == float(Fraction(1, 1000) ** n) and 0 < exact_tails(n, n, 0, .999)[0] < 2.3e-308
    assert exact_tails(1000, 1000, 0, .999)[0] == 0.0 == float(Fraction(1, 1000) ** 1000)
    assert exact_tails(1, 1, 0, .999) == (0.001, 0.999)


def test_exact_tails_large_n_finishes():
    above, inside = exact_tails(20000, 2100, 2100, .9)
    assert 0 < above < 1 and 0 < inside < 1 and above + inside > 1


def test_exact_tails_of_large_groups_are_fast_and_exact():
    """A group of 200,000 readings: both tails on each side of the mode in well under a second each (the exact sum of
    every term took about 12 s), equal to the rational value; the time grows about linearly with n."""
    import time
    for above, possible in ((19000, 21500), (20500, 19500), (3, 199990)):
        start = time.perf_counter()
        tails = exact_tails(200000, above, possible, .9)
        assert time.perf_counter() - start < 2
        assert tails == oracle_tails_by_sum(200000, above, possible, .9)


def oracle_tails_by_sum(n, above, possible, p):
    """The exact tails by the sum of every term of the smaller side, divided once (the method of 3.1.0 before the
    bounded sum): slow for large n, used here only to check the result."""
    from panel_mic.integrated import _terms
    eps = 1 - Fraction(str(p))
    u, v = eps.numerator, eps.denominator
    total = v ** n
    upper = (_terms(n, u, v - u, above, n) if n - above + 1 <= above else total - _terms(n, u, v - u, 0, above - 1))
    lower = (_terms(n, u, v - u, 0, possible) if possible + 1 <= n - possible else
             total - _terms(n, u, v - u, possible + 1, n))
    return upper / total, lower / total


def test_a_value_halfway_between_two_doubles_is_summed_exactly():
    """With p = 0.5 and 54 isolates a tail can lie exactly halfway between two doubles; the two bounds then round to
    different doubles and the tail is summed exactly, on both sides of the mode and for both tails."""
    from panel_mic import integrated
    calls = []
    original = integrated._terms
    try:
        integrated._terms = lambda *args: calls.append(args) or original(*args)
        for k in range(0, 55):
            assert exact_tails(54, k, k, .5) == oracle(54, k, k, .5)
    finally:
        integrated._terms = original
    assert {args[3] == 0 for args in calls} == {True, False} and {args[4] == 54 for args in calls} == {True, False}


@pytest.mark.parametrize('p', PS)
def test_certify_reports_the_exact_tails_and_scipy_agrees_closely(p):
    ref = Reference((1, 2), [30, 8, 2], iid=True)
    c = certify(ref, 1, p, .025)
    assert (c['p_above'], c['p_inside']) == exact_tails(40, 10, 10, p)
    eps = float(1 - Fraction(str(p)))
    assert math.isclose(c['p_above'], binom.sf(9, 40, eps), rel_tol=1e-9)
    assert math.isclose(c['p_inside'], binom.cdf(10, 40, eps), rel_tol=1e-9)


# ---------------------------------------------------------------- the interval

def ppf_ranks(n, p, alpha):
    return int(binom.ppf(alpha, n, p)), int(binom.ppf(1 - alpha, n, p)) + 1


def threshold_ranks(n, p, alpha):
    w, b = _W(n, p, alpha, 1), _B(n, p, alpha, 1)
    return (n - b + 1 if b <= n else 0), (n - w if w >= 0 else n + 1)


def test_threshold_ranks_equal_binomial_quantile_ranks_except_one_case():
    """The ends from the exact thresholds are the order statistics X(L) and X(H) of the binomial quantile function for
    every n to 1000, four error levels and five percentiles, except n = 2, p = 0.9, alpha = 0.01, where scipy's ppf
    rounds a probability of exactly 0.01 down (lower end open with the thresholds, X(1) with scipy)."""
    differences = [(n, p, a) for a in (.005, .01, .025, .05) for p in PS for n in range(1, 1001)
                   if ppf_ranks(n, p, a) != threshold_ranks(n, p, a)]
    assert differences == [(2, .9, .01)]
    assert ppf_ranks(2, .9, .01) == (1, 3) and threshold_ranks(2, .9, .01) == (0, 3)


def test_sample_and_interval_is_the_threshold_form_for_every_reading_layout():
    rng = random.Random(11)
    g = (1, 2, 4, 8, 16)
    for _ in range(150):
        n = rng.randint(1, 60)
        counts = [0] * 6
        for _ in range(n):
            counts[rng.randint(0, 5)] += 1
        ref = Reference(g, counts)
        p, alpha = rng.choice(PS), rng.choice([.01, .025, .05])
        sample, lo, hi = sample_and_interval(ref, g, p, alpha)
        assert (lo, hi) == interval_by_rule(ref, g, p, alpha, 1)
        low, high = _spans(ref, g)
        rank = math.ceil(Fraction(str(p)) * n)
        assert sample == _label(_kth(low, rank), g)  # exact intervals: both orderings agree
        lower, upper = threshold_ranks(n, p, alpha)
        assert lo == (_label(_kth(low, lower), g) if lower >= 1 else None)
        assert hi == (_label(_kth(high, upper), g) if upper <= n else None)


def test_the_corrected_case_has_an_open_lower_end():
    """n = 2, p = 0.9, alpha = 0.01: both ends are open (too few isolates for the rule), where 3.0.0 gave the lower end '≤1'."""
    ref = Reference((1, 2), [1, 1, 0])
    assert sample_and_interval(ref, (1, 2), .9, .01) == ('2', None, None)
