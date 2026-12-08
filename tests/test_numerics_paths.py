"""Paths of numerics.py beyond the release tests, each against an independent exact oracle (exact_oracles.py).

Gap ids (N_a to N_q) follow the validation plan. Monkeypatching is used only for guards that no valid input
reaches; such a test also asserts the unpatched result for the same arguments, and the result caches of the
rule are cleared before and after it."""
import math
import re
import types
from decimal import Decimal, localcontext, ROUND_CEILING, ROUND_FLOOR
from fractions import Fraction

import pytest
from scipy.stats import beta, binom

from panel_mic import numerics, wording
from panel_mic.errors import ValidationError
from exact_oracles import (binom_cdf, binom_sf, exact_zero_count_minimum, float_down, float_up,
                           zero_count_at_most)

MAX = 2**53 - 1
CACHES = (numerics._cutoff, numerics._cp_upper, numerics._cp_lower, wording._within, wording._above, wording._W,
          wording._B_at)


@pytest.fixture
def fresh_caches():
    for cache in CACHES:
        cache.cache_clear()
    yield
    for cache in CACHES:
        cache.cache_clear()


def fake_math(**overrides):
    """A copy of the math module with some functions replaced (assigned to numerics.math by monkeypatch)."""
    names = {k: getattr(math, k) for k in dir(math) if not k.startswith('_')}
    names.update(overrides)
    return types.SimpleNamespace(**names)


# ---------------------------------------------------------------- N_a: _exact_cdf outside 0 <= k < n

@pytest.mark.parametrize('q', [0.0, 0.1, 0.25, 0.5, 1 / 3, 0.75, 1.0])
def test_N_a_exact_cdf_ends_of_the_support(q):
    """A distribution function on {0, ..., n} is 0 below 0 and 1 from n on, for every q in [0, 1]; the two
    guards of the helper state exactly this. No public caller reaches them: excess_tail_significant(0, ...)
    has value 1, far from any alpha <= 0.5, and k = n never reaches the exact branch (CDF = 1). With q = 1 the
    term recurrence would divide by z = 0, so the k >= n guard is also what keeps the helper total."""
    for n in (1, 2, 5, 17):
        for k in (-1, -2, -7):
            value = numerics._exact_cdf(k, n, q)
            assert isinstance(value, Fraction) and value == 0
        for k in (n, n + 1, n + 3):
            value = numerics._exact_cdf(k, n, q)
            assert isinstance(value, Fraction) and value == 1


@pytest.mark.parametrize('q', [0.0, 0.1, 0.25, 0.5, 1 / 3, 0.75, 0.9990234375, 1e-9])
def test_N_a_exact_cdf_inside_the_support_equals_the_horner_sum(q):
    """0 <= k < n: the forward recurrence of _exact_cdf equals the Horner sum with math.comb, exactly."""
    for n in (1, 2, 3, 8, 21, 60):
        for k in range(n):
            assert numerics._exact_cdf(k, n, q) == binom_cdf(n, k, q), (n, k, q)


# ---------------------------------------------------------------- N_c, N_d: abstention above n = 10,000

def _relative(value, r):
    return value * (1 + r)


INSIDE = (0., 5e-12, -5e-12, 9e-12, -9e-12)          # |alpha - value| below the guard 1e-11 alpha
OUTSIDE = (1.1e-11, -1.1e-11, 1.5e-11, -1.5e-11, 3e-11, -3e-11, 1e-10, -1e-10)


@pytest.mark.parametrize('n,k', [(10001, 950), (12000, 1100)])
def test_N_c_cdf_at_most_abstains_on_unresolved_boundary_above_10000(n, k):
    """n > 10,000: within the guard band the function abstains (False), so it never accepts a count whose exact
    CDF exceeds alpha; outside the band the float CDF decides and agrees with exact arithmetic."""
    q = 0.1
    value = float(binom.cdf(k, n, q))
    exact = binom_cdf(n, k, q)
    # SciPy is accurate here, far inside the guard 1e-11 (measured: SciPy 1.18 below 1e-13, SciPy 1.11.4 about 2e-13)
    assert abs(exact - Fraction(value)) < Fraction(value) * Fraction(1, 10**12)
    band = [value, math.nextafter(value, 0), math.nextafter(value, 1)] + [_relative(value, r) for r in INSIDE]
    for alpha in band:
        assert abs(value - alpha) <= 1e-11 * alpha
        assert numerics._cdf_at_most(k, n, q, alpha) is False
    for alpha in (_relative(value, r) for r in OUTSIDE):
        assert abs(value - alpha) > 1e-11 * alpha
        assert numerics._cdf_at_most(k, n, q, alpha) == (exact <= Fraction(alpha))
    # soundness: never True where the exact CDF exceeds alpha
    for alpha in band + [_relative(value, r) for r in OUTSIDE]:
        if numerics._cdf_at_most(k, n, q, alpha):
            assert exact <= Fraction(alpha)


def test_N_c_cdf_at_most_resolves_exactly_at_10000():
    """n = 10,000 is the largest n with the exact comparison: inside the guard band the answer is the exact one,
    including alphas where the abstaining branch would have said False. Alphas: the floats just above and just below
    the exact CDF, which are accepted and refused whatever the SciPy release (the float CDF value itself is not used:
    SciPy 1.18 rounds it above the exact CDF, SciPy 1.11.4 below, so its exact answer depends on the release)."""
    n, k, q = 10000, 950, 0.1
    value = float(binom.cdf(k, n, q))
    exact = binom_cdf(n, k, q)
    up, down = float_up(exact), float_down(exact)
    assert Fraction(down) < exact < Fraction(up)
    for alpha in (up, down):
        assert abs(value - alpha) <= 1e-11 * alpha                # inside the guard band
    assert numerics._cdf_at_most(k, n, q, up) is True             # the abstaining branch would have said False
    assert numerics._cdf_at_most(k, n, q, down) is False


def _band_edge_alphas(values):
    """Alphas whose band edge alpha - fl(1e-11 alpha) rounds to the float tail value although the exact distance
    alpha - value is not above the guard (searched among the floats next to value * (1 + 1e-11))."""
    hits = []
    for value in values:
        alpha = math.nextafter(value * (1 + 1e-11), 0)
        for _ in range(6):
            alpha = math.nextafter(alpha, 0)
        for _ in range(13):
            g = 1e-11 * alpha
            if alpha - value <= g and alpha - g == value:
                hits.append((value, alpha))
            alpha = math.nextafter(alpha, 1)
    return hits


def test_N_c_abstention_uses_a_strict_comparison_below_the_band():
    """The abstaining comparison is strict: at an alpha whose band edge alpha - 1e-11 alpha rounds to the float CDF
    itself (the exact distance alpha - value being within the guard) the count is not accepted."""
    n, q = 10001, 0.1
    found = 0
    for k in range(940, 990):
        value = float(binom.cdf(k, n, q))
        for _, alpha in _band_edge_alphas([value]):
            assert Fraction(alpha) - Fraction(value) <= Fraction(1e-11 * alpha)
            assert numerics._cdf_at_most(k, n, q, alpha) is False
            found += 1
        if found >= 3:
            break
    assert found >= 3


@pytest.mark.parametrize('n,k', [(10001, 1058), (12000, 1255)])
def test_N_d_excess_tail_abstains_on_unresolved_boundary_above_10000(n, k):
    """Strict upper tail P(X >= k) < alpha, n > 10,000: abstention (False) within the guard band, exact agreement
    outside it, and never True where the exact tail is at least alpha."""
    q = 0.1
    value = float(binom.sf(k - 1, n, q))
    exact = binom_sf(n, k, q)
    assert abs(exact - Fraction(value)) < Fraction(value) * Fraction(1, 10**12)   # as in the CDF test above
    band = [value, math.nextafter(value, 0), math.nextafter(value, 1)] + [_relative(value, r) for r in INSIDE]
    for alpha in band:
        assert numerics.excess_tail_significant(k, n, q, alpha) is False
    for alpha in (_relative(value, r) for r in OUTSIDE):
        assert numerics.excess_tail_significant(k, n, q, alpha) == (exact < Fraction(alpha))
    for alpha in band + [_relative(value, r) for r in OUTSIDE]:
        if numerics.excess_tail_significant(k, n, q, alpha):
            assert exact < Fraction(alpha)


def test_N_d_excess_tail_resolves_exactly_at_10000():
    n, k, q = 10000, 1058, 0.1
    value = float(binom.sf(k - 1, n, q))
    exact = binom_sf(n, k, q)
    up, down = float_up(exact), float_down(exact)
    assert Fraction(down) < exact < Fraction(up)
    for alpha in (up, down):
        assert abs(value - alpha) <= 1e-11 * alpha                # inside the guard band
    assert numerics.excess_tail_significant(k, n, q, up) is True
    assert numerics.excess_tail_significant(k, n, q, down) is False


def test_N_d_abstention_uses_a_strict_comparison_below_the_band():
    n, q = 10001, 0.1
    found = 0
    for k in range(1040, 1090):
        value = float(binom.sf(k - 1, n, q))
        for _, alpha in _band_edge_alphas([value]):
            assert Fraction(alpha) - Fraction(value) <= Fraction(1e-11 * alpha)
            assert numerics.excess_tail_significant(k, n, q, alpha) is False
            found += 1
        if found >= 3:
            break
    assert found >= 3


def test_N_c_guard_that_underflows_to_zero_still_abstains_above_10000():
    """For a subnormal alpha the guard 1e-11 alpha underflows to 0, so the band is the single point alpha = value.
    There, above n = 10,000, the function still abstains (False): accepting the float CDF value as equal would need
    the exact comparison, which is not made above 10,000. Example: P(X <= 1) for Bin(10500, 0.067), about 4.3e-314."""
    k, n, q = 1, 10500, 0.067
    value = float(binom.cdf(k, n, q))
    assert 0 < value < 2.2250738585072014e-308 and 1e-11 * value == 0.0
    assert numerics._cdf_at_most(k, n, q, value) is False
    assert numerics._cdf_at_most(k, n, q, math.nextafter(value, 1)) is True     # outside the band: the float decides


def test_N_d_guard_that_underflows_to_zero_uses_exact_arithmetic_up_to_10000():
    """The same single-point band for the upper tail at n <= 10,000 is decided by exact arithmetic. P(X >= 1) for
    Bin(10, q) with the subnormal q = 1e-318 is 1 - (1 - q)^10, just below 10 q; the float tail value is 10 q (a
    subnormal multiple of 2^-1074, exact), so the exact tail is below alpha = value and the tail is significant."""
    k, n, q = 1, 10, 1e-318
    value = float(binom.sf(k - 1, n, q))
    assert 1e-11 * value == 0.0
    exact = 1 - (1 - Fraction(q)) ** n
    assert exact == binom_sf(n, k, q)
    assert numerics.excess_tail_significant(k, n, q, value) == (exact < Fraction(value))
    if Fraction(value) == n * Fraction(q):         # the tail value this SciPy returns for 1 - (1 - q)^n
        assert exact < Fraction(value) and numerics.excess_tail_significant(k, n, q, value) is True


def test_zero_counts_above_10000_are_decided_by_the_directed_bounds():
    """k = 0 does not take the abstaining float path: with n = 20,000 and q = 1e-4 the float CDF lies within the guard
    band of the floats next to the exact (1 - q)^n, yet the directed 100-digit bounds decide exactly: the smallest
    float at or above the exact value is accepted, the largest float below it is not."""
    n, q = 20000, 0.0001
    exact = (1 - Fraction(q)) ** n
    up, down = float_up(exact), float_down(exact)
    value = float(binom.cdf(0, n, q))
    assert abs(value - up) <= 1e-11 * up and abs(value - down) <= 1e-11 * down
    assert numerics._cdf_at_most(0, n, q, up) is True
    assert numerics._cdf_at_most(0, n, q, down) is False
    assert numerics.binomial_cutoff(n, q, up) == 0 and numerics.binomial_cutoff(n, q, down) is None


def test_exact_ties_with_a_long_decimal_expansion_belong_to_the_acceptance_set():
    """(1/2)^400 = 2^-400 is a float whose decimal expansion has about 280 digits: the 100-digit bounds straddle it
    and the exact comparison decides, with equality counted as 'at most'. So 400 isolates are the exact minimum for
    q = 1/2 and delta = 2^-400, and P(X <= 1) = 401 * 2^-400 is at most itself."""
    level = 2.0 ** -400
    assert Fraction(1, 2) ** 400 == Fraction(level)
    lower, upper = numerics._decimal_cdf_bounds(400, 0, 0.5)
    assert Fraction(lower) < Fraction(level) < Fraction(upper)
    assert numerics._cdf_relation(400, 0, 0.5, level) == -1
    assert numerics._cdf_relation(400, 1, 0.5, 401 * level) == -1
    assert numerics._cdf_relation(400, 1, 0.5, math.nextafter(401 * level, 0)) == 1
    assert numerics.minimum_reference(0.5, level) == 400
    assert numerics.binomial_cutoff(400, 0.5, level) == 0
    assert numerics.binomial_cutoff(400, 0.5, math.nextafter(level, 0)) is None


@pytest.mark.parametrize('n', [1, 7, 10000, 10001, 50000])
def test_N_d_zero_count_is_never_significant(n):
    """P(X >= 0) = 1 > alpha for every alpha <= 0.5."""
    for alpha in (0.5, 0.25, 0.05, 0.025, 1e-12, 5e-324):
        assert numerics.excess_tail_significant(0, n, 0.3, alpha) is False


def test_N_d_small_samples_against_exact_tails():
    """Away from ties the float tail decides; at every exact tail value (as alpha) the strict test is False and
    one ULP above it True, both decided exactly (n <= 12)."""
    for n in range(1, 13):
        for q in (0.125, 0.5, 0.875):
            for k in range(1, n + 1):
                tail = binom_sf(n, k, q)
                if not 0 < tail < Fraction(1, 2):
                    continue
                alpha = float(tail)
                assert numerics.excess_tail_significant(k, n, q, alpha) == (tail < Fraction(alpha))
                above = float_up(tail) if Fraction(float_up(tail)) > tail else math.nextafter(float_up(tail), 1)
                assert numerics.excess_tail_significant(k, n, q, above) is True
                below = float_down(tail) if Fraction(float_down(tail)) < tail else math.nextafter(float_down(tail), 0)
                assert numerics.excess_tail_significant(k, n, q, below) is False


# ---------------------------------------------------------------- N_e to N_h: _cdf_relation

def test_N_e_to_g_cdf_relation_definitional_returns():
    """CDF(k; n, q) = 0 for k < 0 and for q = 1 with k < n; = 1 for k >= n and for q = 0. The relation is -1 for
    CDF <= level and +1 otherwise; above k = 100,000 the helper declines (None)."""
    R = numerics._cdf_relation
    for level in (0.025, 0.5, 1.0):
        assert R(5, -1, 0.3, level) == -1
        assert R(5, -4, 0.0, level) == -1
        assert R(5, 3, 1.0, level) == -1
        assert R(5, 0, 1.0, level) == -1
    for level, expected in ((0.025, 1), (0.5, 1), (math.nextafter(1.0, 0), 1), (1.0, -1)):
        assert R(5, 5, 1.0, level) == expected
        assert R(5, 5, 0.3, level) == expected
        assert R(5, 9, 0.3, level) == expected
        assert R(5, 2, 0.0, level) == expected
        assert R(5, 0, 0.0, level) == expected
    assert R(200001, 100001, 0.5, 0.025) is None
    assert R(300000, 150000, 0.4, 0.5) is None


def test_N_g_cdf_relation_resolves_at_k_100000():
    """k = 100,000 is the largest count the directed sum handles: X ~ Bin(200001, 0.5) has P(X <= 100000) = 1/2
    exactly by symmetry (n odd), so the relation is -1 to 0.75 and +1 to 0.25 (the bounds are 1e-90 wide)."""
    R = numerics._cdf_relation
    assert R(200001, 100000, 0.5, 0.75) == -1
    assert R(200001, 100000, 0.5, 0.25) == 1


def _straddle(level):
    """Replacement bounds lower < level < upper, 1e-30 from the level."""
    with localcontext() as ctx:
        ctx.prec = 100
        exact_level = Decimal.from_float(level)
        bounds = exact_level - Decimal('1e-30'), exact_level + Decimal('1e-30')
    return lambda n, k, q: bounds


@pytest.mark.parametrize('n,k,q', [(50, 3, 0.1), (10000, 3, 0.0005)])
def test_N_h_unresolved_straddle_falls_back_to_exact_arithmetic(monkeypatch, fresh_caches, n, k, q):
    """Bounds that straddle the level (impossible in practice: 100-digit bounds of a rational CDF around a binary
    float different from it) send n <= 10,000 to exact arithmetic. The levels are the floats just above and just
    below the exact CDF."""
    exact = binom_cdf(n, k, q)
    up, down = float_up(exact), float_down(exact)
    assert Fraction(down) < exact < Fraction(up)
    assert numerics._cdf_relation(n, k, q, up) == -1          # unpatched: resolved by the bounds
    assert numerics._cdf_relation(n, k, q, down) == 1
    monkeypatch.setattr(numerics, '_decimal_cdf_bounds', _straddle(up))
    assert numerics._cdf_relation(n, k, q, up) == -1          # exact <= up
    monkeypatch.setattr(numerics, '_decimal_cdf_bounds', _straddle(down))
    assert numerics._cdf_relation(n, k, q, down) == 1         # exact > down


def test_N_h_unresolved_straddle_above_10000_is_none(monkeypatch, fresh_caches):
    n, k, q, level = 10001, 900, 0.1, 0.25
    assert numerics._cdf_relation(n, k, q, level) == -1        # unpatched: CDF(900; 10001, 0.1) is about 1e-3
    monkeypatch.setattr(numerics, '_decimal_cdf_bounds', _straddle(level))
    assert numerics._cdf_relation(n, k, q, level) is None


def test_N_h_bound_comparisons_include_equality(monkeypatch, fresh_caches):
    """upper == level resolves to -1 (equality belongs to the acceptance set); lower == level is unresolved
    (for n > 10,000: None); lower just above level resolves to +1."""
    level = 0.25
    with localcontext() as ctx:
        ctx.prec = 100
        exact_level = Decimal.from_float(level)
        tiny = Decimal('1e-30')
        cases = [((exact_level - 2 * tiny, exact_level), -1), ((exact_level, exact_level + 2 * tiny), None),
                 ((exact_level + tiny, exact_level + 2 * tiny), 1), ((exact_level - 2 * tiny, exact_level - tiny), -1)]
    assert all(lo < hi for (lo, hi), _ in cases)
    for bounds, expected in cases:
        monkeypatch.setattr(numerics, '_decimal_cdf_bounds', lambda n, k, q, b=bounds: b)
        assert numerics._cdf_relation(10001, 900, 0.1, level) == expected, bounds


# ---------------------------------------------------------------- N_i to N_n: minimum_reference

def test_N_i_minimum_above_the_largest_supported_integer_is_none():
    """q = 1e-17: ln(0.05) / ln(1 - 1e-17) is about 3.0e17 > 2^53 - 1, so no exact minimum is reported. The same for
    seeds between 2^53 and 2^54 and for a seed of exactly 2^53."""
    for q, delta in ((1e-17, 0.05), (2.4964435612949923e-16, 0.05), (3.325930945712308e-16, 0.05),
                     (4.0954789050239697e-16, 0.025)):
        assert not zero_count_at_most(MAX, q, delta)
        assert numerics.minimum_reference(q, delta) is None


def test_N_i_minimum_at_the_largest_supported_integer():
    """q = 3.3259309457123086e-16: the seed is exactly 2^53 - 1 and so is the exact minimum, shown by 200-digit
    logarithms on both sides of the boundary."""
    q, delta = 3.3259309457123086e-16, 0.05
    assert math.log(delta) / math.log1p(-q) == MAX
    assert zero_count_at_most(MAX, q, delta) and not zero_count_at_most(MAX - 1, q, delta)
    assert numerics.minimum_reference(q, delta) == MAX


def test_N_k_seed_at_the_limit_with_a_larger_true_minimum_is_none():
    """q = 4.09547890502397e-16, delta = 0.025: the seed is 2^53 - 1 but (1 - q)^(2^53 - 1) > 0.025, so the true
    minimum exceeds the largest supported integer."""
    q, delta = 4.09547890502397e-16, 0.025
    assert math.log(delta) / math.log1p(-q) == MAX
    assert not zero_count_at_most(MAX, q, delta)
    assert numerics.minimum_reference(q, delta) is None


@pytest.mark.parametrize('q,delta', [(0.5271291954984121, 0.05), (0.99, 0.05), (0.95, 0.05), (0.5, 0.25),
                                     (0.5, 0.5 - 2**-54), (0.05, 0.05), (0.1, 0.025), (0.01, 0.025),
                                     (0.001, 0.025), (0.12212338890652306, 0.05), (0.010529795839263549, 0.05),
                                     (0.13227460449775413, 0.025), (0.03484830658767405, 0.025)])
def test_N_k_to_n_minimum_equals_the_exact_minimum(q, delta):
    """The reported minimum is the exact smallest n with (1 - q)^n <= delta (exact Fractions, counted up from 1)."""
    expected = exact_zero_count_minimum(q, delta)
    assert numerics.minimum_reference(q, delta) == expected
    assert zero_count_at_most(expected, q, delta)
    assert expected == 1 or not zero_count_at_most(expected - 1, q, delta)


def test_N_l_minimum_of_one():
    """(1 - 0.99)^1 = 0.01 <= 0.05: one isolate suffices; the n == 1 return skips the n - 1 = 0 check."""
    assert (1 - Fraction(0.99)) <= Fraction(0.05)
    assert numerics.minimum_reference(0.99, 0.05) == 1
    assert numerics.minimum_reference(0.9999, 0.025) == 1


def test_N_k_increment_path_seed_too_small_by_one():
    """q = 0.5271291954984121: the logarithmic seed is 4 but (1 - q)^4 > 0.05, so the loop adds one."""
    q, delta = 0.5271291954984121, 0.05
    assert math.ceil(math.log(delta) / math.log1p(-q)) == 4
    assert numerics.minimum_reference(q, delta) == 5 == exact_zero_count_minimum(q, delta)


def test_N_n_overshooting_seeds_are_corrected_downwards():
    """With the Windows C library (MSVC) the logarithmic seed of these constants is one above the exact minimum and
    the loop must step down after proving the boundary; with glibc the same seeds are exact (a search of 2 million
    random q found no overshoot with either library, so such constants are rare and platform-specific). The minimum
    is checked exactly in every case; the step down itself is pinned independently of the C library by the
    patched-seed tests test_N_j_seed_above_the_minimum_is_walked_down."""
    cases = [(0.12212338890652306, 0.05, 23), (0.010529795839263549, 0.05, 283),
             (0.13227460449775413, 0.025, 26), (0.03484830658767405, 0.025, 104)]
    for q, delta, expected in cases:
        assert exact_zero_count_minimum(q, delta) == expected
        assert numerics.minimum_reference(q, delta) == expected
        assert math.ceil(math.log(delta) / math.log1p(-q)) in (expected, expected + 1)


def _seed_patch(monkeypatch, delta, target):
    """Make the logarithmic seed equal target: log1p(-q) is replaced by log(delta) / (target - 0.5)."""
    log_delta = math.log(delta)
    monkeypatch.setattr(numerics, 'math', fake_math(log1p=lambda x: log_delta / (target - 0.5)))
    assert math.ceil(log_delta / numerics.math.log1p(-0.05)) == target


@pytest.mark.parametrize('offset', [1, 2, 5, 127])
def test_N_j_seed_above_the_minimum_is_walked_down(monkeypatch, fresh_caches, offset):
    """q = delta = 0.05, exact minimum 59. A seed up to 127 above it is walked down one step per pass and the
    128th pass proves the boundary."""
    q = delta = 0.05
    expected = exact_zero_count_minimum(q, delta)
    assert expected == 59
    assert numerics.minimum_reference(q, delta) == expected
    _seed_patch(monkeypatch, delta, expected + offset)
    assert numerics.minimum_reference(q, delta) == expected


@pytest.mark.parametrize('offset', [128, 129, 300])
def test_N_j_exhausted_search_reports_no_minimum(monkeypatch, fresh_caches, offset):
    """A seed 128 or more above the minimum exhausts the 128 passes: no minimum is reported without proof."""
    q = delta = 0.05
    _seed_patch(monkeypatch, delta, 59 + offset)
    assert numerics.minimum_reference(q, delta) is None


@pytest.mark.parametrize('target', [58, 57, 30, 1])
def test_N_j_seed_below_the_minimum_is_walked_up(monkeypatch, fresh_caches, target):
    """Seeds below the exact minimum 59 are raised one step per pass (58 steps from a seed of 1)."""
    q = delta = 0.05
    _seed_patch(monkeypatch, delta, target)
    assert numerics.minimum_reference(q, delta) == 59


@pytest.mark.parametrize('offset,expected', [(1, 299), (2, 299), (127, 299), (128, None), (200, None)])
def test_N_j_seed_far_below_the_minimum(monkeypatch, fresh_caches, offset, expected):
    """q = 0.01, delta = 0.05, exact minimum 299. Walking up one isolate per pass, a seed 127 below the minimum is
    resolved in the 128th pass; 128 or more below exhausts the passes and no minimum is reported."""
    q, delta = 0.01, 0.05
    assert exact_zero_count_minimum(q, delta) == 299
    log_delta = math.log(delta)
    target = 299 - offset
    monkeypatch.setattr(numerics, 'math', fake_math(log1p=lambda x: log_delta / (target - 0.5)))
    assert math.ceil(log_delta / numerics.math.log1p(-q)) == target
    assert numerics.minimum_reference(q, delta) == expected


def test_N_m_unresolved_previous_relation_reports_no_minimum(monkeypatch, fresh_caches):
    """If the relation at n - 1 cannot be decided, the minimum is not reported. Unpatched the same call gives 59."""
    q = delta = 0.05
    assert numerics.minimum_reference(q, delta) == 59
    real = numerics._cdf_relation
    monkeypatch.setattr(numerics, '_cdf_relation', lambda n, k, qq, level: None if (n, k) == (58, 0) else real(n, k, qq, level))
    assert numerics.minimum_reference(q, delta) is None


def test_N_m_unresolved_previous_relation_is_not_skipped(monkeypatch, fresh_caches):
    """The relation at n - 1 is unresolved only on its first evaluation: the search stops there (None) instead of
    stepping down and deciding later with a value it could not prove the first time."""
    q = delta = 0.05
    real = numerics._cdf_relation
    calls = []

    def once(n, k, qq, level):
        if (n, k) == (58, 0) and not calls:
            calls.append(n)
            return None
        return real(n, k, qq, level)
    monkeypatch.setattr(numerics, '_cdf_relation', once)
    assert numerics.minimum_reference(q, delta) is None and calls == [58]


def test_N_l_seed_of_two_with_a_minimum_of_one(monkeypatch, fresh_caches):
    """q = 0.99, delta = 0.05: one isolate suffices ((0.01)^1 <= 0.05). A seed of 2 is walked down after proving
    that n = 1 is already enough; only n = 1 itself skips the check below it."""
    q, delta = 0.99, 0.05
    log_delta = math.log(delta)
    monkeypatch.setattr(numerics, 'math', fake_math(log1p=lambda x: log_delta / 1.5))
    assert math.ceil(log_delta / numerics.math.log1p(-q)) == 2
    assert numerics.minimum_reference(q, delta) == 1


def test_N_m_unresolved_current_relation_reports_no_minimum(monkeypatch, fresh_caches):
    q = delta = 0.05
    real = numerics._cdf_relation
    monkeypatch.setattr(numerics, '_cdf_relation', lambda n, k, qq, level: None if (n, k) == (59, 0) else real(n, k, qq, level))
    assert numerics.minimum_reference(q, delta) is None


def test_minimum_reference_validation_messages():
    with pytest.raises(ValidationError, match='^' + re.escape('q is above its permitted range') + '$'):
        numerics.minimum_reference(1.0)
    with pytest.raises(ValidationError, match='^' + re.escape('q is below its permitted range') + '$'):
        numerics.minimum_reference(-0.1)
    with pytest.raises(ValidationError, match='^' + re.escape('delta is above its permitted range') + '$'):
        numerics.minimum_reference(0.1, 0.5)
    with pytest.raises(ValidationError, match='^' + re.escape('delta is below its permitted range') + '$'):
        numerics.minimum_reference(0.1, 0)
    assert numerics.minimum_reference(0) is None
    assert numerics.minimum_reference(0.0, 0.25) is None
    assert numerics.minimum_reference(0.1) == exact_zero_count_minimum(0.1, 0.05) == 29


# ---------------------------------------------------------------- N_o to N_q: confidence bounds

def test_N_o_count_pair_validation():
    for f in (numerics.cp_upper, numerics.cp_lower):
        with pytest.raises(ValidationError, match='^' + re.escape('k cannot exceed n') + '$'):
            f(5, 3, .05)
        with pytest.raises(ValidationError, match='^' + re.escape(f'n must be an exact integer in [1, {MAX}]') + '$'):
            f(0, 0, .05)
        with pytest.raises(ValidationError, match='^' + re.escape(f'k must be an exact integer in [0, {MAX}]') + '$'):
            f(-1, 3, .05)
        with pytest.raises(ValidationError, match='^' + re.escape('alpha is below its permitted range') + '$'):
            f(1, 3, 0)
        with pytest.raises(ValidationError, match='^' + re.escape('alpha is above its permitted range') + '$'):
            f(1, 3, 0.5)
    assert numerics.cp_upper(3, 3, .05) == 1.0
    assert numerics.cp_lower(3, 3, .05) == _maximal_lower(3, 3, .05)
    assert numerics._count_pair(3, 3, .05) == (3, 3, .05)


def _minimal_upper(k, n, alpha):
    """Smallest float u with P(X <= k; n, u) <= alpha, by exact bisection over the floats (k < n)."""
    lo, hi = 0.0, 1.0                     # CDF(k; n, 0) = 1 > alpha, CDF(k; n, 1) = 0 <= alpha
    while math.nextafter(lo, 1) < hi:
        mid = (lo + hi) / 2
        if mid in (lo, hi):
            mid = math.nextafter(lo, 1)
        if binom_cdf(n, k, mid) <= Fraction(alpha):
            hi = mid
        else:
            lo = mid
    return hi


def _maximal_lower(k, n, alpha):
    """Largest float l with P(X >= k; n, l) <= alpha, by exact bisection over the floats (k >= 1)."""
    lo, hi = 0.0, 1.0                     # P(X >= k; n, 0) = 0 <= alpha, P(X >= k; n, 1) = 1 > alpha
    while math.nextafter(lo, 1) < hi:
        mid = (lo + hi) / 2
        if mid in (lo, hi):
            mid = math.nextafter(lo, 1)
        if binom_sf(n, k, mid) <= Fraction(alpha):
            lo = mid
        else:
            hi = mid
    return lo


def _steps(x, d):
    """The float d floats above x (below for d < 0)."""
    for _ in range(abs(d)):
        x = math.nextafter(x, 1 if d > 0 else 0)
    return x


@pytest.mark.parametrize('k,n,alpha', [(0, 10, .05), (0, 1, .025), (2, 10, .05), (7, 10, .05), (1, 3, .25),
                                       (9, 10, .025), (5, 40, .025)])
def test_cp_upper_is_a_valid_and_tight_float_bound(fresh_caches, k, n, alpha):
    """cp_upper is the smallest float u with P(X <= k; n, u) <= alpha (exact bisection over the floats)."""
    u = numerics.cp_upper(k, n, alpha)
    assert u == _minimal_upper(k, n, alpha)
    assert binom_cdf(n, k, u) <= Fraction(alpha) < binom_cdf(n, k, math.nextafter(u, 0))


@pytest.mark.parametrize('k,n,alpha', [(1, 10, .05), (3, 10, .05), (8, 10, .05), (10, 10, .025), (2, 3, .25),
                                       (35, 40, .025), (1, 1, .001)])
def test_cp_lower_is_the_largest_valid_float(fresh_caches, k, n, alpha):
    """cp_lower is the largest float l with P(X >= k; n, l) <= alpha (exact bisection over the floats); by
    complemented symmetry it is at least the largest float at or below 1 - cp_upper(n - k), and it can be many
    floats above it: for k = n = 1, alpha = 0.001 the bound is 0.001 itself, while 1 - cp_upper(0, 1, 0.001) is
    only known to the spacing of floats near 0.999."""
    lower = numerics.cp_lower(k, n, alpha)
    assert lower == _maximal_lower(k, n, alpha)
    assert binom_sf(n, k, lower) <= Fraction(alpha) < binom_sf(n, k, math.nextafter(lower, 1))
    assert lower >= float_down(1 - Fraction(numerics.cp_upper(n - k, n, alpha)))
    assert numerics.cp_lower(0, n, alpha) == 0.0
    if (k, n, alpha) == (1, 1, .001):
        assert lower == .001 and float_down(1 - Fraction(numerics.cp_upper(0, 1, .001))) < _steps(.001, -128)


GRID_N = (1, 2, 3, 4, 6, 9, 13, 20, 31, 47, 54, 70)
GRID_ALPHA = (.001, .025, .4999)


@pytest.mark.parametrize('alpha', GRID_ALPHA)
def test_cp_bounds_are_the_extreme_valid_floats_on_a_grid(fresh_caches, alpha):
    """For k = 0..6 and k = n - 2..n, every n of GRID_N: cp_upper is the smallest float u with P(X <= k) <= alpha
    and cp_lower the largest float l with P(X >= k) <= alpha; both checked with the next float on the other side
    (exact Fractions, independent of numerics). k = 0, n = 54, alpha = 0.001 is a case where the k = 0 seed from the
    Windows C library lies one float above the smallest valid float (with glibc it is that float); only the bound is
    asserted, not the seed."""
    fa = Fraction(alpha)
    for n in GRID_N:
        for k in sorted(set(range(min(n, 7))) | {max(0, n - 2), max(0, n - 1), n}):
            if k < n:
                u = numerics.cp_upper(k, n, alpha)
                assert binom_cdf(n, k, u) <= fa < binom_cdf(n, k, math.nextafter(u, 0)), (k, n, alpha, u)
            if k >= 1:
                lo = numerics.cp_lower(k, n, alpha)
                assert binom_sf(n, k, lo) <= fa < binom_sf(n, k, math.nextafter(lo, 1)), (k, n, alpha, lo)
    assert _minimal_upper(0, 54, .001) == numerics.cp_upper(0, 54, .001)
    for k in ((997, 998, 999, 1000) if alpha == .025 else ()):          # large k near n
        if k < 1000:
            u = numerics.cp_upper(k, 1000, alpha)
            assert binom_cdf(1000, k, u) <= fa < binom_cdf(1000, k, math.nextafter(u, 0)), (k, alpha, u)
        lo = numerics.cp_lower(k, 1000, alpha)
        assert binom_sf(1000, k, lo) <= fa < binom_sf(1000, k, math.nextafter(lo, 1)), (k, alpha, lo)


SEED_STEPS = [-1000, -129, -128, -127, -5, -1, 0, 1, 5, 127, 128, 129, 1000]
ODD_SEEDS = [float('nan'), float('inf'), float('-inf'), -0.25, 0.0, 5e-324, 1.0, 1.5]


def _counting(monkeypatch, name):
    """Wrap a relation of numerics and count its calls."""
    calls, real = [], getattr(numerics, name)
    monkeypatch.setattr(numerics, name, lambda *args: calls.append(args) or real(*args))
    return calls


@pytest.mark.parametrize('d', SEED_STEPS)
def test_cp_upper_does_not_depend_on_the_seed(monkeypatch, fresh_caches, d):
    """A seed d floats from the smallest valid float u (d up to 1000 either way) gives u: the search gallops
    from the seed until the exact comparison changes side, then bisects."""
    for k, n, alpha in ((0, 54, .001), (2, 10, .05), (7, 10, .05)):
        best = _minimal_upper(k, n, alpha)
        numerics._cp_upper.cache_clear()
        monkeypatch.setattr(numerics, '_cp_upper_seed', lambda k, n, alpha, s=_steps(best, d): s)
        assert numerics.cp_upper(k, n, alpha) == best, (k, n, alpha, d)


@pytest.mark.parametrize('d', SEED_STEPS)
def test_cp_lower_does_not_depend_on_the_seed(monkeypatch, fresh_caches, d):
    """A seed d floats from the largest valid float l (d up to 1000 either way) gives l."""
    for k, n, alpha in ((1, 1, .001), (3, 10, .05), (8, 10, .05)):
        best = _maximal_lower(k, n, alpha)
        numerics._cp_lower.cache_clear()
        monkeypatch.setattr(numerics, '_cp_lower_seed', lambda k, n, alpha, s=_steps(best, d): s)
        assert numerics.cp_lower(k, n, alpha) == best, (k, n, alpha, d)


def test_seeds_outside_the_unit_interval_or_not_a_number(monkeypatch, fresh_caches):
    """A seed outside (0, 1), infinite or not a number carries no information: the search bisects the whole of
    [0, 1] and still returns the extreme valid float. k = 1, n = 2, alpha = 5e-324 has no positive valid lower
    bound (P(X >= 1) = 2q - q^2 > 5e-324 for every positive float q), so the lower bound is 0."""
    assert binom_sf(2, 1, 5e-324) > Fraction(5e-324)
    for seed in ODD_SEEDS:
        for cache in (numerics._cp_upper, numerics._cp_lower):
            cache.cache_clear()
        monkeypatch.setattr(numerics, '_cp_upper_seed', lambda k, n, alpha, s=seed: s)
        monkeypatch.setattr(numerics, '_cp_lower_seed', lambda k, n, alpha, s=seed: s)
        assert numerics.cp_upper(2, 10, .05) == _minimal_upper(2, 10, .05), seed
        assert numerics.cp_lower(3, 10, .05) == _maximal_lower(3, 10, .05), seed
        assert numerics.cp_lower(1, 2, 5e-324) == 0.0, seed


def test_comparisons_per_search(monkeypatch, fresh_caches):
    """The documented search, counted in exact comparisons (k = 2 or 3, n = 10, alpha = 0.05; the seed d floats from
    the extreme valid float, positive d on the proven side): 2 for d = 0 (the seed, then the refused float next to
    it) and d = -1; 4 for d = 1 (the seed, the bound, the float beyond it, one bisection step); 20 for d = +-1000
    (the seed, 9 gallop steps of 1, 2, ..., 256 floats on the seed's side, the step of 512 floats that crosses, 9
    bisection steps); 62 for a seed that carries no information (0, 1, not a number: bisection of [0, 1]); and at
    most 126 for a seed at the far end of (0, 1)."""
    k, n, alpha = 2, 10, .05
    best_u, best_l = _minimal_upper(k, n, alpha), _maximal_lower(k + 1, n, alpha)
    cdf_calls, tail_calls = _counting(monkeypatch, '_cdf_relation'), _counting(monkeypatch, '_tail_relation')
    cases = [(_steps(best_u, d), _steps(best_l, -d), count) for d, count in ((0, 2), (-1, 2), (1, 4), (1000, 20), (-1000, 20))]
    cases += [(s, s, 62) for s in (float('nan'), 0.0, 1.0)]
    cases += [(5e-324, math.nextafter(1.0, 0), None), (math.nextafter(1.0, 0), 5e-324, None)]
    for seed_u, seed_l, count in cases:
        for cache in (numerics._cp_upper, numerics._cp_lower):
            cache.cache_clear()
        monkeypatch.setattr(numerics, '_cp_upper_seed', lambda k, n, alpha, s=seed_u: s)
        monkeypatch.setattr(numerics, '_cp_lower_seed', lambda k, n, alpha, s=seed_l: s)
        del cdf_calls[:], tail_calls[:]
        assert numerics.cp_upper(k, n, alpha) == best_u and numerics.cp_lower(k + 1, n, alpha) == best_l
        if count is None:
            assert len(cdf_calls) <= 126 and len(tail_calls) <= 126, (seed_u, len(cdf_calls), len(tail_calls))
        else:
            assert len(cdf_calls) == len(tail_calls) == count, (seed_u, count, len(cdf_calls), len(tail_calls))


def test_extreme_never_compares_the_ends():
    """_extreme never compares 0.0 or 1.0: they are the known ends. Relations that accept or refuse every float, and
    seeds 2^20 - 1 positions from either end, make a gallop end exactly at an end (after 19 steps the step equals
    the remaining distance). Accepting everything gives the float next to the refused end (position 1), refusing
    everything gives the accepting end itself (1.0 for cp_upper's positions, 0.0 for cp_lower's)."""
    one = numerics._ONE
    for to, next_to_refused, accepting_end in ((numerics._as_is, 5e-324, 1.0),
                                               (numerics._mirrored, math.nextafter(1.0, 0), 0.0)):
        for t0 in (2 ** 20 - 1, one - 2 ** 20 + 1, 1, one - 1):
            seed = numerics._index_float(to(t0))
            for answer, expected in ((True, next_to_refused), (False, accepting_end)):
                seen = []
                got = numerics._extreme(lambda q: seen.append(q) or answer, seed, to)
                assert got == expected, (to.__name__, t0, answer, got)
                assert 0.0 not in seen and 1.0 not in seen, (to.__name__, t0, answer)
                assert all(0.0 < q < 1.0 for q in seen)


def test_no_comparison_outside_the_directed_regime(monkeypatch, fresh_caches):
    """k = n and k > 100,000 give the upper bound 1 at once, without a seed or a comparison; k = 100,000 searches
    (with a relation that accepts every float the search ends at the smallest positive float)."""
    calls = _counting(monkeypatch, '_cdf_relation')
    seeds = []
    monkeypatch.setattr(numerics, '_cp_upper_seed', lambda k, n, alpha: seeds.append(k) or .5)
    assert numerics.cp_upper(10, 10, .05) == 1.0 and numerics.cp_upper(100001, 200000, .025) == 1.0
    assert calls == [] and seeds == []
    monkeypatch.setattr(numerics, '_cdf_relation', lambda n, k, q, level: -1)
    assert numerics.cp_upper(100000, 200000, .025) == 5e-324 and seeds == [100000]


def test_cp_lower_seed_is_close_to_the_exact_bound():
    """The SciPy seed of the lower bound (beta.ppf(alpha, k, n - k + 1)) is an unverified inverse; it lies within 1e-9
    (relative) of the largest valid float."""
    for k, n, alpha in ((1, 10, .05), (5, 9, .025), (7, 10, .05), (10, 10, .025), (1, 1, .001)):
        best = _maximal_lower(k, n, alpha)
        assert abs(numerics._cp_lower_seed(k, n, alpha) - best) <= 1e-9 * best


@pytest.mark.parametrize('side,k,n,alpha', [('lower', 310, 613, .025), ('upper', 303, 613, .025),
                                            ('lower', 117, 236, .025), ('upper', 533, 1079, .05),
                                            ('upper', 545, 1103, .1), ('upper', 212, 420, .001)])
def test_far_seed_regression(fresh_caches, side, k, n, alpha):
    """Cases whose SciPy seed lies 128 to 190 floats from the bound (both SciPy 1.11.4 and 1.18.1), found by an
    exact scan: n = 613, k = 310, alpha = 0.025, where beta.ppf lies 146 floats above the largest valid lower bound
    and a walk of 128 floats returned 0; its mirrored upper bound (k = 303, isf 74 floats away); and lower (117, 236,
    0.025; 149 floats), upper (533, 1079, 0.05; 190), (545, 1103, 0.1; 128) and (212, 420, 0.001; 146). Each bound
    is the extreme valid float: valid, and the next float beyond it is not (exact Fractions; validity is monotone)."""
    fa = Fraction(alpha)
    if side == 'lower':
        lo = numerics.cp_lower(k, n, alpha)
        assert binom_sf(n, k, lo) <= fa < binom_sf(n, k, math.nextafter(lo, 1))
    else:
        u = numerics.cp_upper(k, n, alpha)
        assert binom_cdf(n, k, u) <= fa < binom_cdf(n, k, math.nextafter(u, 0))


def test_bound_searches_stop_at_an_unresolved_comparison(monkeypatch, fresh_caches):
    """Above n = 10000 a comparison can stay unresolved (None). The search then keeps the last proven bound: the
    seed, when the comparison beyond it is unresolved."""
    k, n, alpha = 2, 10, .05
    seed_u = _steps(_minimal_upper(k, n, alpha), 3)
    seed_l = _steps(_maximal_lower(k, n, alpha), -3)
    real_cdf, real_tail = numerics._cdf_relation, numerics._tail_relation
    monkeypatch.setattr(numerics, '_cp_upper_seed', lambda k, n, alpha: seed_u)
    monkeypatch.setattr(numerics, '_cp_lower_seed', lambda k, n, alpha: seed_l)
    monkeypatch.setattr(numerics, '_cdf_relation', lambda n, k, q, a: real_cdf(n, k, q, a) if q == seed_u else None)
    monkeypatch.setattr(numerics, '_tail_relation', lambda n, k, q, a: real_tail(n, k, q, a) if q == seed_l else None)
    assert numerics.cp_upper(k, n, alpha) == seed_u
    assert numerics.cp_lower(k, n, alpha) == seed_l


def test_cp_lower_count_limit_of_the_directed_regime(monkeypatch, fresh_caches):
    """k > 100001 returns the valid bound 0 without a seed; k = 100001 still searches (the tail sums k - 1 terms;
    the relation is replaced by one that accepts everything, so the search ends at the largest float below 1)."""
    calls = []
    monkeypatch.setattr(numerics, '_cp_lower_seed', lambda k, n, alpha: calls.append(k) or .5)
    monkeypatch.setattr(numerics, '_tail_relation', lambda n, k, q, level: -1)
    assert numerics.cp_lower(100002, 200000, .025) == 0.0 and calls == []
    assert numerics.cp_lower(100001, 200000, .025) == math.nextafter(1.0, 0) and calls == [100001]


def _exact_decimal(x):
    """A Fraction with a terminating decimal expansion as an exact Decimal."""
    with localcontext() as ctx:
        ctx.prec = 2000
        d = Decimal(x.numerator) / Decimal(x.denominator)
    assert Fraction(d) == x
    return d


@pytest.mark.parametrize('n', [40, 10001])
def test_tail_relation_paths(monkeypatch, fresh_caches, n):
    """_tail_relation(n, k, q, level) compares P(X >= k) with level, equality accepted: from the 100-digit
    enclosure of P(X <= k - 1) when it decides (an enclosure end equal to 1 - level counts on the accepting side
    only for the lower end), else exactly up to n = 10000, else None. Unpatched, against exact tails (also at a
    level equal to the float nearest the tail); then with patched enclosures around 1 - level."""
    k, q = 5, .05
    if n <= 10000:
        tail = binom_sf(n, k, q)
        for level in (.025, .1, float(tail), math.nextafter(float(tail), 0), math.nextafter(float(tail), 1)):
            assert numerics._tail_relation(n, k, q, level) == (-1 if tail <= Fraction(level) else 1), level
    for level in (.025, .1):
        c = 1 - Fraction(level)
        eps, tiny = Fraction(1, 10**30), Fraction(1, 10**40)
        exact = (-1 if binom_cdf(n, k - 1, q) >= c else 1) if n <= 10000 else None
        for (lo, hi), want in (((c, c + eps), -1), ((c + tiny, c + eps), -1), ((c - eps, c - tiny), 1),
                               ((c - eps, c), exact), ((c - eps, c + eps), exact)):
            monkeypatch.setattr(numerics, '_decimal_cdf_bounds',
                                lambda n_, k_, q_, lo=_exact_decimal(lo), hi=_exact_decimal(hi): (lo, hi))
            assert numerics._tail_relation(n, k, q, level) == want, (level, lo - c, hi - c, want)
    if n <= 10000:
        assert {-1 if binom_cdf(n, k - 1, q) >= 1 - Fraction(level) else 1 for level in (.025, .1)} == {-1, 1}


def test_tail_relation_exact_fallback_at_its_limits(monkeypatch, fresh_caches):
    """With an enclosure that straddles 1 - level the exact comparison decides up to n = 10000 inclusive (n =
    10,000, k = 1, q = 2^-18: P(X >= 1) = 1 - (1 - q)^n, about 0.0374, so alpha 0.04 accepts and 0.035 refuses; exact
    Fractions), and an exact tie reached there is accepted (n = k = 1, q = level: P(X >= 1) = q = level)."""
    q = 2.0 ** -18
    cdf0 = Fraction(2 ** 18 - 1, 2 ** 18) ** 10000
    assert 1 - Fraction(.04) <= cdf0 < 1 - Fraction(.035)
    assert binom_cdf(1, 0, .025) == 1 - Fraction(.025)
    for n, k, qq, level, want in ((10000, 1, q, .04, -1), (10000, 1, q, .035, 1), (1, 1, .025, .025, -1), (1, 1, .05, .05, -1)):
        c = 1 - Fraction(level)
        monkeypatch.setattr(numerics, '_decimal_cdf_bounds',
                            lambda n_, k_, q_, lo=_exact_decimal(c - Fraction(1, 10**60)),
                            hi=_exact_decimal(c + Fraction(1, 10**60)): (lo, hi))
        assert numerics._tail_relation(n, k, qq, level) == want, (n, level)


def test_tail_relation_exact_tie_is_accepted():
    """n = k = 1: P(X >= 1) = q, so q = level is an exact tie and belongs to the acceptance set; the next float
    above is refused."""
    for level in (.025, .05, .001):
        assert numerics._tail_relation(1, 1, level, level) == -1
        assert numerics._tail_relation(1, 1, math.nextafter(level, 1), level) == 1


def test_N_q_seed_of_one_for_an_extreme_alpha():
    """k = 4 of 5, alpha = 1e-300: the exact bound u solves 1 - u^5 = 1e-300, so u = (1 - 1e-300)^(1/5) lies above
    the largest float below 1, and the smallest float not below u is 1.0. Likewise k = 3 of 10 with the smallest
    subnormal alpha."""
    assert Fraction(math.nextafter(1.0, 0)) ** 5 < 1 - Fraction(1e-300)      # so nextafter(1, 0) < u
    assert numerics.cp_upper(4, 5, 1e-300) == 1.0
    assert binom_cdf(10, 3, math.nextafter(1.0, 0)) > Fraction(5e-324)
    assert numerics.cp_upper(3, 10, 5e-324) == 1.0


def test_cp_upper_count_limit_of_the_directed_regime():
    """k > 100,000 returns the valid bound 1; k = 100,000 still gives the verified bound, the smallest float u with
    P(X <= 100,000; 200,000, u) <= 0.025. Summing the binomial terms at 60 digits gives 0.0249999999999999327 at
    0.5021937930539151 and 0.0250000000000057364 at the float below it. The rounded beta quantile of SciPy depends on
    the platform (0.5021937930539135 on macOS arm64, 14 floats too low), so it is only a coarse check."""
    assert numerics.cp_upper(100001, 200000, .025) == 1.0
    u = numerics.cp_upper(100000, 200000, .025)
    assert u == 0.5021937930539151
    ref = float(beta.isf(.025, 100001, 100000))
    assert abs(u - ref) <= 32 * math.ulp(ref)
    assert numerics.cp_lower(100000, 200000, .025) < 0.5 < u


def test_cp_upper_zero_count_seed_and_bound():
    """k = 0: the exact bound solves (1 - u)^n = alpha, u = 1 - alpha^(1/n); the result is the smallest valid
    float (n = 54, alpha = 0.001: the seed of the Windows C library lies one float above it, that of glibc on it)."""
    for n, alpha in ((1, .025), (10, .05), (59, .05), (1000, .025), (54, .001)):
        u = numerics.cp_upper(0, n, alpha)
        assert (1 - Fraction(u)) ** n <= Fraction(alpha)
        assert (1 - Fraction(math.nextafter(u, 0))) ** n > Fraction(alpha)
        with localcontext() as ctx:
            ctx.prec = 50
            root = 1 - Decimal(alpha) ** (Decimal(1) / Decimal(n))
        assert abs(Fraction(numerics._cp_upper_seed(0, n, alpha)) - Fraction(root)) <= Fraction(root) * Fraction(1, 10**12)


def test_cp_upper_seed_for_positive_counts_is_close_to_the_exact_bound():
    """The SciPy seed is an unverified inverse; it lies within 1e-9 (relative) of the exact bound."""
    for k, n, alpha in ((1, 10, .05), (5, 9, .025), (7, 10, .05)):
        best = _minimal_upper(k, n, alpha)
        assert abs(numerics._cp_upper_seed(k, n, alpha) - best) <= 1e-9 * best


# ---------------------------------------------------------------- directed-rounding helpers

def test_decimal_integer_power_against_integer_powers():
    with localcontext() as ctx:
        ctx.prec = 400
        for base in (3, 7, 10, 123):
            for e in list(range(0, 21)) + [31, 32, 33, 53, 64, 100]:
                assert numerics._decimal_integer_power(Decimal(base), e) == Decimal(base ** e), (base, e)


def test_decimal_integer_power_squares_only_as_often_as_needed():
    """123^(2^18) is about 10^548000, inside the default exponent range (Emax 999,999), while one more squaring of
    the base would reach about 10^1096000 and overflow: the power is computed without that squaring. Accuracy against
    Python's correctly rounded power: a squaring doubles the relative error, so 18 squarings and the products at 28
    digits stay below 2^20 units of 10^-27."""
    with localcontext() as ctx:
        ctx.prec, ctx.Emax = 28, 999999
        value = numerics._decimal_integer_power(Decimal(123), 2 ** 18)
        reference = Decimal(123) ** (2 ** 18)
        assert abs(value - reference) <= reference * Decimal(2 ** 20) * Decimal('1e-27')


def test_decimal_integer_power_is_directed_in_a_short_context():
    """With 12 digits the powers are rounded; floor rounding stays at or below the exact power and ceiling at or
    above, each within the error of at most 2 log2(e) + 1 rounded products."""
    for e in (5, 11, 53, 99, 1000):
        exact = Fraction(3) ** e
        for rounding, side in ((ROUND_FLOOR, -1), (ROUND_CEILING, 1)):
            with localcontext() as ctx:
                ctx.prec, ctx.rounding = 12, rounding
                value = Fraction(numerics._decimal_integer_power(Decimal(3), e))
            assert (value - exact) * side >= 0
            assert abs(value - exact) <= exact * Fraction(2 * e.bit_length() + 2, 10**11)


@pytest.mark.parametrize('n,k,q', [(1, 0, 0.5), (300, 0, 0.5), (60, 3, 0.1), (200, 20, 1 / 3), (500, 7, 0.01),
                                   (40, 39, 0.9), (1000, 0, 1e-17), (5000, 12, 3e-3), (7, 2, 0.4999999999999999)])
def test_decimal_cdf_bounds_enclose_the_exact_cdf(n, k, q):
    """lower <= CDF <= upper exactly, upper <= 1, and the width is below 1e-90 relative. q = 0.5 with n = 300
    and q = 1e-17 force rounding in the power and in the complement 1 - q."""
    lower, upper = numerics._decimal_cdf_bounds(n, k, q)
    exact = binom_cdf(n, k, q)
    assert isinstance(lower, Decimal) and isinstance(upper, Decimal)
    assert Fraction(lower) <= exact <= Fraction(upper) <= 1
    assert Fraction(upper) - Fraction(lower) <= exact * Fraction(1, 10**90)


def _directed_digits(x, digits, upward):
    """x (a Fraction in (0.1, 1)) rounded to `digits` significant decimal digits, down or up, as an exact Fraction."""
    assert Fraction(1, 10) < x < 1
    scaled = x * 10 ** digits
    m = math.floor(scaled) if not upward else math.ceil(scaled)
    return Fraction(m, 10 ** digits)


@pytest.mark.parametrize('q', [1e-17, 3e-3, 0.1 + 0.2 - 0.3, 2.0 ** -60 * 3, 0.123456789])
def test_decimal_cdf_bounds_are_100_digit_directed_values(q):
    """n = 1, k = 0: the bounds are 1 - q rounded down and up to 100 significant digits (q is dyadic, so 1 - q has
    a finite decimal expansion, longer than 100 digits for these q unless stated): the directed complement itself."""
    lower, upper = numerics._decimal_cdf_bounds(1, 0, q)
    exact = 1 - Fraction(q)
    assert Fraction(lower) == _directed_digits(exact, 100, upward=False)
    assert Fraction(upper) == min(Fraction(1), _directed_digits(exact, 100, upward=True))
    assert len(lower.as_tuple().digits) <= 100


def _directed_significant(x, up):
    """Positive Fraction x rounded down or up to 100 significant decimal digits (exact integer arithmetic)."""
    e = 0
    while Fraction(10) ** (e + 1) <= x:
        e += 1
    while Fraction(10) ** e > x:
        e -= 1
    scale = Fraction(10) ** (99 - e)
    m = math.ceil(x * scale) if up else math.floor(x * scale)
    return Fraction(m) / scale


@pytest.mark.parametrize('q', [1e-17, 1.3436424411240987e-17, 4.9543508709194595e-17, 2.0 ** -60 * 3, 0.1 + 0.2 - 0.3])
def test_decimal_cdf_bounds_square_the_100_digit_complement(q):
    """n = 2, k = 0: the lower bound is the square of 1 - q rounded down to 100 digits, itself rounded down to 100
    digits; the upper bound the same with rounding up (capped at 1). Recomputed with exact fractions."""
    lower, upper = numerics._decimal_cdf_bounds(2, 0, q)
    c = 1 - Fraction(q)
    assert Fraction(lower) == _directed_significant(_directed_significant(c, False) ** 2, False)
    assert Fraction(upper) == min(Fraction(1), _directed_significant(_directed_significant(c, True) ** 2, True))


@pytest.mark.parametrize('q', [1e-17, 1.3436424411240987e-17, 4.9543508709194595e-17, 2.0 ** -60 * 3, 0.123456789])
def test_decimal_cdf_bounds_one_term_recurrence(q):
    """n = 2, k = 1, every step rounded to 100 digits in the bound's direction: power (1 - q)^2, then the term
    times 2, times q, divided by 1 and by the opposite complement (upper complement for the lower bound and lower
    complement for the upper bound), and the sum. Recomputed with exact fractions."""
    c, dq = 1 - Fraction(q), Fraction(q)
    for up in (False, True):
        r = lambda x: _directed_significant(x, up)
        base, other = r(c), _directed_significant(c, not up)
        term = r(base * base)
        t = r(r(r(r(term * 2) * dq) / 1) / other)
        expected = r(term + t)
        got = numerics._decimal_cdf_bounds(2, 1, q)[1 if up else 0]
        assert Fraction(got) == (min(Fraction(1), expected) if up else expected), up


def test_decimal_cdf_bounds_round_each_product_to_100_digits():
    """(1/2)^300 has 210 significant digits (5^300 / 10^300): both bounds are rounded to exactly 100 digits, on
    either side of the exact power."""
    lower, upper = numerics._decimal_cdf_bounds(300, 0, 0.5)
    exact = Fraction(1, 2 ** 300)
    assert len(lower.as_tuple().digits) == 100 and len(upper.as_tuple().digits) == 100
    assert Fraction(lower) < exact < Fraction(upper)
    assert Fraction(upper) - Fraction(lower) <= exact * Fraction(40, 10 ** 99)


def test_decimal_cdf_bounds_cap_the_upper_bound_at_one():
    """With k = n - 1 and q tiny the sum is 1 - q^n, which rounds upward to 1 or above: the upper bound is 1."""
    lower, upper = numerics._decimal_cdf_bounds(3, 2, 1e-200)
    exact = binom_cdf(3, 2, 1e-200)
    assert upper == 1 and Fraction(lower) <= exact < 1


def test_probability_and_error_probability_bounds():
    assert numerics.probability(0.5, 'q') == 0.5
    assert numerics.probability(math.nextafter(1.0, 0), 'q') == math.nextafter(1.0, 0)
    assert numerics.probability(5e-324, 'q') == 5e-324
    for value, message in ((1.0, 'q is above its permitted range'), (0.0, 'q is below its permitted range'),
                           (1.5, 'q is above its permitted range'), (-1e-300, 'q is below its permitted range')):
        with pytest.raises(ValidationError, match='^' + re.escape(message) + '$'):
            numerics.probability(value, 'q')
    assert numerics.error_probability(math.nextafter(0.5, 0)) == math.nextafter(0.5, 0)
    assert numerics.error_probability(5e-324) == 5e-324
    for value, message in ((0.5, 'alpha is above its permitted range'), (0.6, 'alpha is above its permitted range'),
                           (0, 'alpha is below its permitted range'), (-0.1, 'alpha is below its permitted range')):
        with pytest.raises(ValidationError, match='^' + re.escape(message) + '$'):
            numerics.error_probability(value)
    with pytest.raises(ValidationError, match='^' + re.escape('delta is above its permitted range') + '$'):
        numerics.error_probability(0.5, 'delta')
    with pytest.raises(ValidationError, match='^' + re.escape('alpha must be a finite real number') + '$'):
        numerics.error_probability(float('nan'))


def test_binomial_cutoff_validation_and_small_cases():
    with pytest.raises(ValidationError, match='^' + re.escape(f'n must be an exact integer in [1, {MAX}]') + '$'):
        numerics.binomial_cutoff(0, .5, .05)
    with pytest.raises(ValidationError, match='^' + re.escape('q is above its permitted range') + '$'):
        numerics.binomial_cutoff(5, 1.0, .05)
    with pytest.raises(ValidationError, match='^' + re.escape('alpha is above its permitted range') + '$'):
        numerics.binomial_cutoff(5, .5, .5)
    # largest k with CDF(k) <= alpha, by exact enumeration
    for n in (1, 2, 3, 10, 37):
        for q in (0.1, 0.5, 0.9):
            for alpha in (0.025, 0.05, 0.3, 0.4999):
                ks = [k for k in range(n + 1) if binom_cdf(n, k, q) <= Fraction(alpha)]
                assert numerics.binomial_cutoff(n, q, alpha) == (max(ks) if ks else None), (n, q, alpha)
