"""integrated.py: the top-well rule's guards, its result record and its unresolved types, against exact oracles."""
import math
import re
from decimal import Decimal
from fractions import Fraction

import pytest

from panel_mic import Reference, certify, integrated, n_zero, numerics, wording
from panel_mic.errors import ValidationError
from exact_oracles import binom_cdf, binom_sf, exact_zero_count_minimum, float_down, float_up

CACHES = (numerics._cutoff, numerics._cp_upper, wording._within, wording._above, wording._W, wording._B_at)


@pytest.fixture
def fresh_caches():
    for cache in CACHES:
        cache.cache_clear()
    yield
    for cache in CACHES:
        cache.cache_clear()


def counts(n, a, m):
    """A reference with n readings: a above 1 mg/L, m - a unclear (could lie on either side), n - m at or below."""
    rows = [r for r in ({'lower': None, 'upper': 1.0, 'count': n - m}, {'lower': None, 'upper': None, 'count': m - a},
                        {'lower': 1.0, 'upper': None, 'count': a}) if r['count']]
    return Reference.from_intervals(rows, iid=True)


def oracle_verdict(n, a, m, eps, alpha):
    """ABOVE when P(X >= a) < alpha, INSIDE when P(X <= m) <= alpha, else UNDECIDED (X ~ Bin(n, eps), exact)."""
    above = binom_sf(n, a, eps) < Fraction(alpha)
    inside = binom_cdf(n, m, eps) <= Fraction(alpha)
    assert not (above and inside)
    return 'ABOVE' if above else 'INSIDE' if inside else 'UNDECIDED'


def test_I_a_certify_requires_a_reference():
    for bad in ('not a reference', None, {'thresholds': [1], 'counts': [36, 0]}, 36):
        with pytest.raises(ValidationError, match='^' + re.escape('Reference required') + '$'):
            certify(bad, 1, .9)


def test_I_b_inconsistent_decisions_guard(monkeypatch, fresh_caches):
    """Proof that the guard cannot fire: ABOVE needs P(X >= a) < alpha and INSIDE needs P(X <= m) <= alpha with
    a <= m, so P(X >= a) + P(X <= m) >= P(X >= a) + P(X <= a - 1) = 1, while the sum would be below 2 alpha <= 1.
    The guard is exercised by replacing the two collaborators; the same call unpatched is UNDECIDED."""
    ref = counts(40, 2, 3)
    assert certify(ref, 1., .9)['verdict'] == 'UNDECIDED'
    monkeypatch.setattr(integrated, 'excess_tail_significant', lambda *args: True)
    monkeypatch.setattr(integrated, '_lower_tail', lambda *args: True)
    with pytest.raises(ArithmeticError, match='^' + re.escape('inconsistent count decisions') + '$'):
        certify(ref, 1., .9)


def test_I_b_the_guard_is_never_needed_on_an_exhaustive_domain():
    """n = 1..40, every count, p in {0.9, 0.95, 0.99}, alpha in {0.025, 0.05, 0.4999}: the two tail decisions equal
    the exact ones, and ABOVE at a with INSIDE at some m >= a never occurs."""
    for p in (.9, .95, .99):
        eps = integrated.epsilon(p)
        for alpha in (.025, .05, .4999):
            for n in range(1, 41):
                cdf = [binom_cdf(n, k, eps) for k in range(n + 1)]
                above = [k > 0 and 1 - cdf[k - 1] < Fraction(alpha) for k in range(n + 1)]
                inside = [cdf[k] <= Fraction(alpha) for k in range(n + 1)]
                for k in range(n + 1):
                    assert integrated.excess_tail_significant(k, n, eps, alpha) == above[k], (p, alpha, n, k)
                    assert integrated._lower_tail(n, k, eps, alpha) == inside[k], (p, alpha, n, k)
                for a in range(n + 1):
                    assert not (above[a] and any(inside[a:]))


def test_certify_verdicts_against_exact_tails_for_every_small_count():
    """Every A <= A + M <= n for n <= 9 at two percentiles and two levels."""
    for p in (.9, .95):
        eps = float(1 - Fraction(str(p)))
        for alpha in (.025, .4999):
            for n in range(1, 10):
                for a in range(n + 1):
                    for m in range(a, n + 1):
                        c = certify(counts(n, a, m), 1., p, alpha)
                        assert c['verdict'] == oracle_verdict(n, a, m, eps, alpha), (p, alpha, n, a, m)


def test_certify_result_record():
    """All fields for one unresolved group, each against an exact or independent value: n = 40, A = 3,
    3 unclear, p = 0.9, alpha = 0.05."""
    ref = counts(40, 3, 6)
    c = certify(ref, 1., .9, alpha=.05)
    eps = 0.1
    assert set(c) == {'n', 'A', 'M', 'possible', 'threshold', 'p', 'alpha', 'verdict', 'decision', 'unresolved_type',
                      'q_bounds', 'p_above', 'p_inside'}
    assert (c['n'], c['A'], c['M'], c['possible'], c['threshold'], c['p'], c['alpha']) == (40, 3, 3, 6, 1., .9, .05)
    assert oracle_verdict(40, 3, 6, eps, .05) == 'UNDECIDED'
    assert (c['verdict'], c['decision'], c['unresolved_type']) == ('UNDECIDED', 'unresolved', 'readings above U')
    assert math.isclose(c['p_above'], float(binom_sf(40, 3, eps)), rel_tol=1e-12)
    assert math.isclose(c['p_inside'], float(binom_cdf(40, 6, eps)), rel_tol=1e-12)
    lower, upper = c['q_bounds']
    # valid exact limits, and tight to a few units of 2^-52 (the lower one is 1 minus an upper limit)
    assert binom_sf(40, 3, lower) <= Fraction(.05) < binom_sf(40, 3, Fraction(lower) + Fraction(1, 2**50))
    assert binom_cdf(40, 6, upper) <= Fraction(.05) < binom_cdf(40, 6, Fraction(upper) - Fraction(1, 2**52))


def test_certify_bounds_at_the_ends():
    """A = 0 gives the lower bound 0; A + M = n gives the upper bound 1."""
    c = certify(counts(30, 0, 0), 1., .9)
    assert c['q_bounds'][0] == 0.0 and c['verdict'] == 'UNDECIDED' and c['unresolved_type'] == 'too few isolates'
    c = certify(counts(30, 30, 30), 1., .9)
    assert c['q_bounds'][1] == 1.0 and c['verdict'] == 'ABOVE' and c['decision'] == 'above the panel'
    assert c['p_inside'] == 1.0 and c['p_above'] == pytest.approx(float(Fraction(1, 10) ** 30), rel=1e-12)


def test_certify_without_iid_declaration():
    """Without the declaration only the counts are reported."""
    c = certify(Reference.from_intervals([{'lower': None, 'upper': 1., 'count': 30},
                                          {'lower': 1., 'upper': None, 'count': 6}]), 1., .9)
    assert c == {'n': 36, 'A': 6, 'M': 0, 'possible': 6, 'threshold': 1., 'p': .9, 'alpha': .025,
                 'verdict': 'IID_NOT_DECLARED', 'decision': None, 'unresolved_type': None, 'q_bounds': None}


def test_unresolved_types_at_the_minimum_sample_size():
    """n_zero(0.9) = 36: below it no count is 'within' (too few isolates), from it on an unresolved result is
    caused by readings above U."""
    assert exact_zero_count_minimum(0.1, 0.025) == 36
    assert certify(counts(35, 0, 0), 1., .9)['unresolved_type'] == 'too few isolates'
    assert certify(counts(35, 1, 1), 1., .9)['unresolved_type'] == 'too few isolates'
    assert certify(counts(36, 1, 1), 1., .9)['unresolved_type'] == 'readings above U'
    assert certify(counts(36, 0, 0), 1., .9)['verdict'] == 'INSIDE'


def test_unresolved_types_at_the_minimum_sample_size_follow_alpha():
    """The minimum n behind 'too few isolates' is that of the alpha in use: at alpha = 0.05 it is 29 (exact:
    0.9^29 = 0.047 <= 0.05 < 0.9^28 = 0.052), not the 36 of alpha = 0.025."""
    assert exact_zero_count_minimum(0.1, 0.05) == 29
    assert certify(counts(28, 1, 1), 1., .9, .05)['unresolved_type'] == 'too few isolates'
    assert certify(counts(29, 1, 1), 1., .9, .05)['unresolved_type'] == 'readings above U'


def test_unresolved_type_when_no_minimum_exists():
    """p = 0.9999999999999999: epsilon = 1e-16 and the exact minimum exceeds 2^53 - 1 (ln 0.025 / ln(1 - 1e-16) is
    about 3.7e16), so n_zero is None and an unresolved result is 'too few isolates' whatever n is."""
    p = 0.9999999999999999
    assert integrated.epsilon(p) == 1e-16
    assert n_zero(p) is None
    c = certify(counts(5000, 0, 0), 1., p)
    assert (c['verdict'], c['unresolved_type']) == ('UNDECIDED', 'too few isolates')


@pytest.mark.parametrize('p,expected', [(.9, 36), (.95, 72), (.99, 368), (.999, 3688), (.5, 6), (.8, 17)])
def test_n_zero_is_the_exact_minimum(p, expected):
    eps = float(Fraction(1) - Fraction(str(p)))
    assert exact_zero_count_minimum(eps, 0.025) == expected
    assert n_zero(p) == expected
    assert n_zero(p, .05) == exact_zero_count_minimum(eps, 0.05)


@pytest.mark.parametrize('p', [.9, .95, .99, .999, .5, .123456789, 0.9999999999999999, 5e-324])
def test_epsilon_is_one_minus_the_decimal_percentile(p):
    """epsilon(p) is the float nearest to 1 - p read as the decimal it prints as (0.9 -> exactly 0.1)."""
    assert integrated.epsilon(p) == float(Decimal(1) - Decimal(repr(p)))


def test_epsilon_and_certify_validation_messages():
    for p, message in ((1, 'p is above its permitted range'), (0, 'p is below its permitted range'),
                       (1.5, 'p is above its permitted range'), (float('nan'), 'p must be a finite real number'),
                       (True, 'p must be a finite real number')):
        with pytest.raises(ValidationError, match='^' + re.escape(message) + '$'):
            integrated.epsilon(p)
    ref = counts(40, 0, 0)
    for alpha, message in ((0, 'alpha is below its permitted range'), (-0.1, 'alpha is below its permitted range'),
                           (.5, 'alpha is above its permitted range'), (.6, 'alpha is above its permitted range'),
                           ('x', 'alpha must be a finite real number')):
        with pytest.raises(ValidationError, match='^' + re.escape(message) + '$'):
            certify(ref, 1., .9, alpha)
    # without the IID declaration no later step validates alpha again: certify itself must refuse it
    plain = Reference([1.], [40, 0])
    for alpha, message in ((0, 'alpha is below its permitted range'), (-0.5, 'alpha is below its permitted range'),
                           (-1e-300, 'alpha is below its permitted range'), (.5, 'alpha is above its permitted range'),
                           (.75, 'alpha is above its permitted range'), (2, 'alpha is above its permitted range')):
        with pytest.raises(ValidationError, match='^' + re.escape(message) + '$'):
            certify(plain, 1., .9, alpha)
    assert certify(plain, 1., .9, math.nextafter(.5, 0))['alpha'] == math.nextafter(.5, 0)
    assert certify(plain, 1., .9, 5e-324)['alpha'] == 5e-324
    c = certify(ref, 1., .9, math.nextafter(.5, 0))
    assert c['alpha'] == math.nextafter(.5, 0) and c['verdict'] == 'INSIDE'
    c = certify(ref, 1., .9, 1e-300)
    assert c['verdict'] == 'UNDECIDED'
    with pytest.raises(ValidationError, match='^' + re.escape('threshold is below its permitted range') + '$'):
        certify(ref, -1., .9)


def test_decision_words():
    assert integrated.DECISION == {'INSIDE': 'within the panel', 'ABOVE': 'above the panel', 'UNDECIDED': 'unresolved'}
