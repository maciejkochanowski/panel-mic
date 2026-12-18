"""wording.py: every branch of the reporting phrase and next step, the design-effect thresholds and the helpers,
against independent oracles: phrases recorded from the calculator page's own script, exact binomial thresholds,
closed forms of the incomplete beta function, and brute force over small domains."""
import math
import random
import re
from fractions import Fraction

import pytest
from scipy.special import betainc
from scipy.stats import beta, binom

from panel_mic import Reference, certify, report, wording
from panel_mic.errors import ValidationError
from panel_mic.wording import (NAMES, NMAX, _B, _W, _big, _cell, _isolates_at_share, _isolates_for_within, _kth,
                               _label, _level, _pct, _round, _spans, check_design_effect, decide, interval_by_rule,
                               name, sample_and_interval, words)
from exact_oracles import binom_cdf, exact_thresholds, exact_within_count, exact_zero_count_minimum


def counts(n, a, m):
    """n readings: a above 1 mg/L, m unclear at 1 mg/L, the rest at or below it."""
    rows = [r for r in ({'lower': None, 'upper': 1.0, 'count': n - a - m}, {'lower': None, 'upper': None, 'count': m},
                        {'lower': 1.0, 'upper': None, 'count': a}) if r['count']]
    return Reference.from_intervals(rows, iid=True)


# ---------------------------------------------------------------- the page's phrases

# Recorded by running the rule script and the function words of the calculator page (docs/index.html, the S1 File)
# in Node with the paper's check_words.js: case (n, A, M, p, alpha, U[, D]) -> decision, type, report, next step.
PAGE = [
    # the two cases above the panel are recorded again from the page of 3.1.1, which words the next step from the counts
    ((161, 119, 0, .9, .025, '64'), ['above the panel', None, '>64 mg/L', 'a panel reaching higher places MIC90 within it if at '
     'least 111 of the 119 readings above 64 mg/L read at or below its highest concentration']),
    ((33, 2, 1, .9, .025, '32'), ['unresolved', 'too few isolates',
     'the sample MIC90 for the 33 isolates tested; population MIC90 not determined (85 isolates needed)',
     'test at least 52 more isolates (enough only if all of them read at or below U); a wider panel cannot help']),
    ((5000, 0, 0, .99, .025, '2', 100), ['unresolved', 'too few isolates',
     'the sample P99 for the 5,000 isolates tested; population P99 not determined (more than 5,000 isolates needed)',
     'test more than 0 more isolates; a wider panel cannot help']),
    ((4999, 0, 0, .99, .025, '2', 100), ['unresolved', 'too few isolates',
     'the sample P99 for the 4,999 isolates tested; population P99 not determined (more than 5,000 isolates needed)',
     'test more than 1 more isolates; a wider panel cannot help']),
    ((100, 0, 100, .9, .025, '8', 100), ['unresolved', 'too few isolates',
     'the sample MIC90 for the 100 isolates tested; population MIC90 not determined (more than 5,000 isolates needed)',
     'test more than 4,900 more isolates; a wider panel cannot help']),
    ((170, 5, 5, .9, .025, '8'), ['unresolved', 'readings above U', 'within only after the unclear readings are resolved',
     're-read or retest the 5 isolates with unclear readings; MIC90 is within the panel if at most 4 of them read above 8 mg/L']),
    ((200, 19, 0, .9, .025, '8'), ['unresolved', 'readings above U', 'not determined: 19 of 200 readings above 8 mg/L',
     'more isolates or a wider panel. A panel reaching higher places MIC90 within it if at least 8 of the 19 readings above '
     '8 mg/L read at or below its highest concentration. At an unchanged share of 9.5%, more than 5,000 isolates would be '
     'needed, so a wider panel is the practical route']),
    ((200, 21, 0, .9, .025, '8'), ['unresolved', 'readings above U', 'not determined: 21 of 200 readings above 8 mg/L',
     'more isolates or a wider panel. A panel reaching higher places MIC90 within it if at least 10 of the 21 readings above '
     '8 mg/L read at or below its highest concentration. At an unchanged share of 10.5% (limit 10%), more isolates would not '
     'place it within the panel']),
    ((200, 18, 0, .9, .025, '8'), ['unresolved', 'readings above U', 'not determined: 18 of 200 readings above 8 mg/L',
     'more isolates or a wider panel. A panel reaching higher places MIC90 within it if at least 7 of the 18 readings above '
     '8 mg/L read at or below its highest concentration. At an unchanged share of 9.0%, 3,668 isolates or more would place '
     'it within the panel']),
    ((50, 5, 0, .9, .05, '2'), ['unresolved', 'readings above U', 'not determined: 5 of 50 readings above 2 mg/L',
     'more isolates or a wider panel. A panel reaching higher places MIC90 within it if at least 4 of the 5 readings above '
     '2 mg/L read at or below its highest concentration. At an unchanged share of 10.0% (limit 10%), more isolates would not '
     'place it within the panel']),
    ((2000, 111, 0, .95, .05, '4'), ['unresolved', 'readings above U', 'not determined: 111 of 2,000 readings above 4 mg/L',
     'more isolates or a wider panel. A panel reaching higher places P95 within it if at least 28 of the 111 readings above '
     '4 mg/L read at or below its highest concentration. At an unchanged share of 5.5% (limit 5%), more isolates would not '
     'place it within the panel, and 4,847 isolates or more would show it lies above']),
    ((400, 30, 2, .95, .05, '4'), ['above the panel', None, '>4 mg/L', 'a panel reaching higher places P95 within it if at least 20 '
     'of the 32 readings above or unclear at 4 mg/L read at or below its highest concentration']),
    ((3000, 40, 0, .99, .025, '1'), ['unresolved', 'readings above U', 'not determined: 40 of 3,000 readings above 1 mg/L',
     'more isolates or a wider panel. A panel reaching higher places P99 within it if at least 21 of the 40 readings above '
     '1 mg/L read at or below its highest concentration. At an unchanged share of 1.3% (limit 1%), more isolates would not '
     'place it within the panel, and 4,500 isolates or more would show it lies above']),
    ((1000, 12, 0, .99, .025, '1'), ['unresolved', 'readings above U', 'not determined: 12 of 1,000 readings above 1 mg/L',
     'more isolates or a wider panel. A panel reaching higher places P99 within it if at least 9 of the 12 readings above '
     '1 mg/L read at or below its highest concentration. At an unchanged share of 1.2% (limit 1%), more isolates would not '
     'place it within the panel']),
    ((300, 20, 5, .9, .025, '16', 2), ['unresolved', 'readings above U', 'not determined: 20 of 300 readings above 16 mg/L',
     'more isolates or a wider panel. A panel reaching higher places MIC90 within it if at least 10 of the 25 readings above '
     'or unclear at 16 mg/L read at or below its highest concentration. At an unchanged share of 8.3% above or unclear at '
     '16 mg/L, 2,618 isolates or more would place it within the panel']),
    ((300, 40, 0, .9, .025, '16', 1.65), ['unresolved', 'readings above U', 'not determined: 40 of 300 readings above 16 mg/L',
     'more isolates or a wider panel. A panel reaching higher places MIC90 within it if at least 24 of the 40 readings above '
     '16 mg/L read at or below its highest concentration. At an unchanged share of 13.3% (limit 10%), more isolates would not '
     'place it within the panel, and 690 isolates or more would show it lies above']),
    ((60, 3, 0, .9, .025, '16', 1.65), ['unresolved', 'readings above U', 'not determined: 3 of 60 readings above 16 mg/L',
     'more isolates or a wider panel. A panel reaching higher places MIC90 within it if at least 3 of the 3 readings above '
     '16 mg/L read at or below its highest concentration. At an unchanged share of 5.0%, 265 isolates or more would place it '
     'within the panel']),
    ((4000, 380, 30, .9, .025, '8'), ['unresolved', 'readings above U', 'not determined: 380 of 4,000 readings above 8 mg/L',
     'more isolates or a wider panel. A panel reaching higher places MIC90 within it if at least 48 of the 410 readings above '
     'or unclear at 8 mg/L read at or below its highest concentration. At an unchanged share of 10.3% above or unclear at '
     '8 mg/L (limit 10%), more isolates would not place it within the panel']),
    ((5000, 510, 0, .9, .025, '8'), ['unresolved', 'readings above U', 'not determined: 510 of 5,000 readings above 8 mg/L',
     'more isolates or a wider panel. A panel reaching higher places MIC90 within it if at least 52 of the 510 readings above '
     '8 mg/L read at or below its highest concentration. At an unchanged share of 10.2% (limit 10%), more isolates would not '
     'place it within the panel']),
    ((5000, 400, 50, .9, .025, '8'), ['within the panel', None, 'the sample MIC90 with its 95% interval', 'none']),
    ((35, 0, 0, .9, .025, '8'), ['unresolved', 'too few isolates',
     'the sample MIC90 for the 35 isolates tested; population MIC90 not determined (36 isolates needed)',
     'test at least 1 more isolates (enough only if all of them read at or below U); a wider panel cannot help']),
    ((80, 4, 4, .9, .025, '0.5'), ['unresolved', 'readings above U', 'not determined: 4 of 80 readings above 0.5 mg/L',
     'more isolates or a wider panel. A panel reaching higher places MIC90 within it if at least 6 of the 8 readings above or '
     'unclear at 0.5 mg/L read at or below its highest concentration. At an unchanged share of 10.0% above or unclear at '
     '0.5 mg/L (limit 10%), more isolates would not place it within the panel']),
    ((367, 0, 0, .99, .025, '2'), ['unresolved', 'too few isolates',
     'the sample P99 for the 367 isolates tested; population P99 not determined (368 isolates needed)',
     'test at least 1 more isolates (enough only if all of them read at or below U); a wider panel cannot help']),
    ((200, 12, 9, .9, .025, '8'), ['unresolved', 'readings above U', 'not determined: 12 of 200 readings above 8 mg/L',
     'more isolates or a wider panel. A panel reaching higher places MIC90 within it if at least 10 of the 21 readings above '
     'or unclear at 8 mg/L read at or below its highest concentration. At an unchanged share of 10.5% above or unclear at '
     '8 mg/L (limit 10%), more isolates would not place it within the panel']),
]


PAGE += [
    ((200, 11, 1, .9, .025, '8'), ['unresolved', 'readings above U', 'within only after the unclear readings are resolved',
     're-read or retest the 1 isolates with unclear readings; MIC90 is within the panel if at most 0 of them read above 8 mg/L']),
    ((2000, 111, 1, .95, .05, '4'), ['unresolved', 'readings above U', 'not determined: 111 of 2,000 readings above 4 mg/L',
     'more isolates or a wider panel. A panel reaching higher places P95 within it if at least 29 of the 112 readings above '
     'or unclear at 4 mg/L read at or below its highest concentration. At an unchanged share of 5.6% above or unclear at '
     '4 mg/L (limit 5%), more isolates would not place it within the panel, and with 5.5% definitely above 4 mg/L, 4,847 '
     'isolates or more would show it lies above']),
    # 3.1.0 added ", and with 1.3% definitely above 1 mg/L, 5,000 isolates or more would show it lies above": at 13 of
    # 1,000 the decision holds from 5,000 to 5,023 isolates but fails at 5,024 and other numbers up to 5,384 (corrected
    # in 3.1.1; recorded again from the page after the correction)
    ((1000, 13, 1, .99, .025, '1'), ['unresolved', 'readings above U', 'not determined: 13 of 1,000 readings above 1 mg/L',
     'more isolates or a wider panel. A panel reaching higher places P99 within it if at least 11 of the 14 readings above '
     'or unclear at 1 mg/L read at or below its highest concentration. At an unchanged share of 1.4% above or unclear at '
     '1 mg/L (limit 1%), more isolates would not place it within the panel']),
]


@pytest.mark.parametrize('case,expected', PAGE)
def test_words_every_branch_as_on_the_page(case, expected):
    n, a, m, p, alpha, u, *rest = case
    d = rest[0] if rest else 1
    if d == 1:
        c = certify(counts(n, a, m), 1., p, alpha)
        decision, kind = c['decision'], c['unresolved_type']
    else:
        decision, kind = decide(n, a, m, p, alpha, d)
    assert [decision, kind] == expected[:2]
    assert list(words(n, a, m, p, alpha, u + ' mg/L', decision, kind, None, d)) == expected[2:]


# ---------------------------------------------------------------- beyond the page: n > 5,000 and other percentiles

def test_words_beyond_the_page_limit_too_few_with_design_effect():
    """n = 6,000 > NMAX: the search goes to 2n = 12,000. With D = 100 and p = 0.99 no count is within until
    0.99^(k/100) <= 0.025, i.e. k >= 100 ln(0.025)/ln(0.99) = 36,703.4 (closed form of the incomplete beta with first
    parameter 1: I_x(1, b) = 1 - (1 - x)^b), far beyond 12,000."""
    n, p, alpha, d = 6000, .99, .025, 100
    assert d * math.log(alpha) / math.log(p) > 2 * n
    assert decide(n, 0, 0, p, alpha, d) == ('unresolved', 'too few isolates')
    report_, step = words(n, 0, 0, p, alpha, '2 mg/L', 'unresolved', 'too few isolates', None, d)
    assert report_ == 'the sample P99 for the 6,000 isolates tested; population P99 not determined (more than 12,000 isolates needed)'
    assert step == 'test more than 6,000 more isolates; a wider panel cannot help'


def test_words_beyond_the_page_limit_share_within():
    """n = 6,000, 590 readings above U, p = 0.9: the share 9.83% is below 10%, but at the limit 12,000 the count
    ceil(590 * 12000 / 6000) = 1,180 exceeds W(12,000) (exact: P(X <= 1180) > 0.025 for X ~ Bin(12000, 0.1)), so
    no number up to the limit works. W(6,000) is found exactly from a float seed."""
    n, a, p, alpha = 6000, 590, .9, .025
    assert binom_cdf(12000, 1180, 0.1) > Fraction(alpha)
    w = exact_within_count(n, 0.1, alpha, int(binom.ppf(alpha, n, 0.1)))
    c = certify(counts(n, a, 0), 1., p, alpha)
    assert (c['decision'], c['unresolved_type']) == ('unresolved', 'readings above U')
    report_, step = words(n, a, 0, p, alpha, '8 mg/L', c['decision'], c['unresolved_type'])
    assert report_ == 'not determined: 590 of 6,000 readings above 8 mg/L'
    assert step == (f'more isolates or a wider panel. A panel reaching higher places MIC90 within it if at least {a - w} '
                    'of the 590 readings above 8 mg/L read at or below its highest concentration. At an unchanged share '
                    'of 9.8%, more than 12,000 isolates would be needed, so a wider panel is the practical route')


@pytest.mark.parametrize('n,a,p,expected_step_end', [
    (40, 21, .4, 'At an unchanged share of 52.5% (limit 60%), more isolates would not place it within the panel'),
    (30, 10, .7, 'At an unchanged share of 33.3% (limit 30%), more isolates would not place it within the panel'),
])
def test_words_limit_for_other_percentiles(n, a, p, expected_step_end):
    """Percentiles off the page: the limit printed is round(100 (1 - p)) (60% for P40: 100 x 0.6, not 59 or 61); the
    'above' clause needs A L > n with L = round(1 / (1 - p)) (P70: L = 3 and A L = n = 30, so no clause although the
    share 33.3% exceeds 30%). W from exact thresholds gives the number of readings to resolve."""
    q = float(1 - Fraction(str(p)))
    w, b = exact_thresholds(n, q, .025)
    assert w < a < b
    c = certify(counts(n, a, 0), 1., p, .025)
    assert (c['decision'], c['unresolved_type']) == ('unresolved', 'readings above U')
    report_, step = words(n, a, 0, p, .025, '8 mg/L', c['decision'], c['unresolved_type'])
    assert report_ == f'not determined: {a} of {n} readings above 8 mg/L'
    assert step == (f'more isolates or a wider panel. A panel reaching higher places {name(p)} within it if at least '
                    f'{a - w} of the {a} readings above 8 mg/L read at or below its highest concentration. '
                    + expected_step_end)


@pytest.mark.parametrize('n,p,alpha,which', [(22, .25, 0.48320256547941653, 'W'), (30, .25, 0.02159364087985547, 'W'),
                                             (28, .25, 0.13845353492881307, 'W'), (28, .25, 0.2637899990699003, 'B')])
def test_d_equal_one_thresholds_are_exact_at_ties(n, p, alpha, which):
    """At D = 1 the thresholds come from exact arithmetic: at these alphas (exact binomial tail values of
    Bin(n, 0.75) as floats) the regularized incomplete beta function would put the threshold one count off."""
    w, b = exact_thresholds(n, 0.75, alpha)
    assert (_W(n, p, alpha, 1), _B(n, p, alpha, 1)) == (w, b)


def test_design_effect_extreme_thresholds():
    """W can reach n - 1 (n = 2, p = 0.001, D = 1.01: I_0.999(1/1.01 + 1, 1/1.01) = 0.998 >= 0.975), and B can be 1
    (n = 1, p = 0.99, D = 1.2, D_above = 1.24: I_x(a, 1) = x^a gives 0.01^(1/1.24) = 0.0244 < 0.025)."""
    assert betainc(1 / 1.01 + 1, 1 / 1.01, 0.999) >= 0.975
    assert _W(2, .001, .025, 1.01) == 1
    assert 0.01 ** (1 / 1.24) < 0.025 and betainc(1 / 1.24, 1, 0.01) < 0.025
    assert _B(1, .99, .025, 1.2) == 1


@pytest.mark.parametrize('p,label', [(.5, 'MIC50'), (.8, 'P80'), (.999, 'P99.9'), (.975, 'P97.5'), (.25, 'P25')])
def test_names_of_percentiles(p, label):
    assert name(p) == label
    assert NAMES == {0.5: 'MIC50', 0.9: 'MIC90', 0.95: 'P95', 0.99: 'P99'} and NMAX == 5000


def test_words_with_readings_within():
    """With the readings the within phrase gives the sample value and its interval (open lower end: 'up to');
    when the unclear readings leave the sample undetermined it says so."""
    v = {'sample': '2 mg/L', 'lo': '1', 'hi': '4', 'unit': 'mg/L'}
    assert words(200, 0, 0, .9, .025, '8 mg/L', 'within the panel', None, v) == ('2 mg/L (95% interval 1 to 4 mg/L)', 'none')
    assert words(200, 0, 0, .9, .05, '8 mg/L', 'within the panel', None, dict(v, lo=None)) == \
        ('2 mg/L (90% interval up to 4 mg/L)', 'none')
    assert words(200, 0, 0, .95, .025, '8 mg/L', 'within the panel', None, dict(v, sample=None)) == \
        ('95% interval 1 to 4 mg/L (the sample P95 depends on the unclear readings)', 'none')
    assert words(200, 0, 0, .5, .1, '8 ug/mL', 'within the panel', None, dict(v, sample=None, lo=None, unit='ug/mL')) == \
        ('80% interval up to 4 ug/mL (the sample MIC50 depends on the unclear readings)', 'none')


def test_words_with_readings_too_few():
    v = {'sample': '8 mg/L', 'lo': None, 'hi': None, 'unit': 'mg/L'}
    report_, step = words(33, 0, 0, .9, .025, '32 mg/L', 'unresolved', 'too few isolates', v)
    assert report_ == '8 mg/L for the 33 isolates tested; population MIC90 not determined (36 isolates needed)'
    report_, _ = words(33, 0, 0, .9, .025, '32 mg/L', 'unresolved', 'too few isolates', dict(v, sample=None))
    assert report_ == 'the sample MIC90 for the 33 isolates tested; population MIC90 not determined (36 isolates needed)'


# ---------------------------------------------------------------- report() fields and paths

def test_Wd_c_report_requires_a_reference():
    for bad in ('x', None, 3):
        with pytest.raises(ValidationError, match='^' + re.escape('Reference required') + '$'):
            report(bad, .9)
    ref = Reference.from_intervals([{'point': 1, 'count': 36}], iid=True)
    with pytest.raises(ValidationError, match='^' + re.escape('Declare the tested concentrations (grid) for interval input.') + '$'):
        report(ref, .9)


def test_Wd_d_design_effect_without_iid():
    """D = 2 without the IID declaration: no decision, no words; the limits are the regularized incomplete beta
    inverses at the effective counts, checked by the defining property I_q(x, y) = alpha: the lower limit from A at
    n/D_above with D_above = 1 + 1.2 (2 - 1) = 2.2, the upper one from A + M at n/2."""
    for cnt in ([30, 5, 3, 2], [40, 0, 0, 0], [0, 0, 0, 7]):
        ref = Reference((1, 2, 4), cnt)
        r = report(ref, .9, design_effect=2)
        n, a = sum(cnt), cnt[-1]
        assert (r['decision'], r['verdict'], r['report_as'], r['next_step'], r['unresolved_type']) == \
            (None, 'IID_NOT_DECLARED', None, None, None)
        assert r['effective_n'] == n / 2 and r['design_effect'] == 2.0
        assert r['p_above'] is None and r['p_inside'] is None
        assert (r['interval_lower'], r['interval_upper']) == (None, None)
        ne, x = n / 2, a / 2
        na, xa = n / 2.2, a / 2.2
        lo, hi = r['q_bounds']
        if xa <= 0:
            assert lo == 0.0
        else:
            assert math.isclose(betainc(xa, na - xa + 1, lo), .025, rel_tol=1e-9)
        if x >= ne:
            assert hi == 1.0
        else:
            assert math.isclose(betainc(x + 1, ne - x, hi), .975, rel_tol=1e-9)


def test_report_record_exact_rule():
    """D = 1: all fields for the Table 4 'within' example (Spain 2016, streptomycin)."""
    ref = Reference((0.25, 0.5, 1, 2, 4, 8, 16), [3, 16, 118, 16, 2, 0, 0, 6], iid=True, label='STR')
    r = report(ref, .9)
    assert {k: r[k] for k in ('quantile', 'p', 'confidence', 'threshold', 'unit', 'n', 'A', 'M', 'possible',
                              'design_effect', 'effective_n', 'decision', 'unresolved_type', 'verdict', 'sample',
                              'interval_lower', 'interval_upper', 'report_as', 'next_step')} == {
        'quantile': 'MIC90', 'p': .9, 'confidence': .95, 'threshold': 16.0, 'unit': 'mg/L', 'n': 161, 'A': 6, 'M': 0,
        'possible': 6, 'design_effect': 1.0, 'effective_n': 161.0, 'decision': 'within the panel', 'unresolved_type': None,
        'verdict': 'INSIDE', 'sample': '2', 'interval_lower': '1', 'interval_upper': '2',
        'report_as': '2 mg/L (95% interval 1 to 2 mg/L)', 'next_step': 'none'}
    assert r['q_bounds'] == certify(ref, 16., .9)['q_bounds']
    assert math.isclose(r['p_above'], float(1 - binom_cdf(161, 5, 0.1)), rel_tol=1e-12)
    assert math.isclose(r['p_inside'], float(binom_cdf(161, 6, 0.1)), rel_tol=1e-12)
    assert set(r) == {'quantile', 'p', 'confidence', 'threshold', 'unit', 'n', 'A', 'M', 'possible', 'design_effect',
                      'effective_n', 'decision', 'unresolved_type', 'verdict', 'sample', 'interval_lower',
                      'interval_upper', 'report_as', 'next_step', 'q_bounds', 'p_above', 'p_inside', 'advice'}


@pytest.mark.parametrize('counts_,decision,verdict', [([20, 60, 15, 5, 0], 'within the panel', 'INSIDE'),
                                                       ([20, 30, 20, 5, 25], 'above the panel', 'ABOVE'),
                                                       ([20, 60, 6, 4, 10], 'unresolved', 'UNDECIDED')])
def test_report_with_design_effect_and_iid(counts_, decision, verdict):
    """D = 2 with IID: the decision is that of the effective-sample-size rule, checked with Clopper-Pearson limits by
    beta quantiles (upper from A + M at n/2, lower from A at n/2.2, D_above = 1 + 1.2 (2 - 1)), and the interval is
    the rule's inversion."""
    g = (1, 2, 4, 8)
    ref = Reference(g, counts_, iid=True)
    n, a = sum(counts_), counts_[-1]
    ne, x = n / 2, a / 2
    na, xa = n / 2.2, a / 2.2
    up = 1. if x >= ne else beta.ppf(.975, x + 1, ne - x)
    lo = 0. if xa <= 0 else beta.ppf(.025, xa, na - xa + 1)
    article = 'within the panel' if up <= .1 else 'above the panel' if lo > .1 else 'unresolved'
    r = report(ref, .9, design_effect=2)
    assert (r['decision'], r['verdict']) == (article, verdict) == (decision, verdict)
    assert (r['interval_lower'], r['interval_upper']) == interval_by_rule(ref, g, .9, .025, 2)
    assert r['p_above'] is None and r['p_inside'] is None and r['effective_n'] == n / 2
    assert r['report_as'] is not None and r['next_step'] is not None


def test_report_uses_the_requested_alpha():
    """report applies the alpha it is given: 29 readings at or below 1 mg/L are 'within' at alpha = 0.05 (exact:
    0.9^29 = 0.047 <= 0.05, a 90% interval) and 'unresolved' with too few isolates at the default 0.025
    (0.9^29 > 0.025)."""
    assert Fraction(9, 10) ** 29 <= Fraction(5, 100) and Fraction(9, 10) ** 29 > Fraction(25, 1000)
    ref = Reference((1, 2), [29, 0, 0], iid=True)
    r = report(ref, .9, alpha=.05)
    assert (r['confidence'], r['decision'], r['verdict'], r['unresolved_type']) == (.9, 'within the panel', 'INSIDE', None)
    assert (r['report_as'], r['next_step']) == ('≤1 mg/L (90% interval ≤1 to ≤1 mg/L)', 'none')
    r = report(ref, .9)
    assert (r['confidence'], r['decision'], r['unresolved_type']) == (.95, 'unresolved', 'too few isolates')


def test_report_grid_and_parameter_validation():
    ref = Reference((1, 2), [30, 5, 1], iid=True)
    with pytest.raises(ValidationError, match='^' + re.escape('design_effect must be between 1 and 100') + '$'):
        report(ref, .9, design_effect=0.5)
    with pytest.raises(ValidationError, match='^' + re.escape('concentrations must be nonempty, strictly increasing and distinct') + '$'):
        report(ref, .9, grid=[2, 1])
    r = report(ref, .9, grid=[1, 2, 4])
    assert r['threshold'] == 4.0 and r['A'] == 0 and r['possible'] == 1


# ---------------------------------------------------------------- helpers

def test_Wd_a_isolates_at_share_loop_without_break():
    """No readings above U at n = 35 (p = 0.9): every k from 100 down to 36 accepts, because W(k) >= 0 exactly when
    k >= 36 (exact minimum), so the first accepted k is 36. At n = 36 the scan stops at 37; a share that fails at the
    limit gives None."""
    assert exact_zero_count_minimum(0.1, 0.025) == 36
    assert _isolates_at_share(35, 0, .9, .025, 1, 'within', 100) == 36
    assert _isolates_at_share(36, 0, .9, .025, 1, 'within', 100) == 37
    assert _isolates_at_share(10, 9, .9, .025, 1, 'within', 100) is None


@pytest.fixture(scope='module')
def thresholds():
    """Exact W and B for k = 1..160 at p = 0.9 and 0.95, alpha = 0.025 and 0.05."""
    return {(p, al): {k: exact_thresholds(k, float(1 - Fraction(str(p))), al) for k in range(1, 161)}
            for p in (.9, .95) for al in (.025, .05)}


def test_W_and_B_are_the_exact_thresholds(thresholds):
    for (p, al), table in thresholds.items():
        for k, (w, b) in table.items():
            assert (_W(k, p, al, 1), _B(k, p, al, 1)) == (w, b), (p, al, k)


def test_isolates_at_share_by_brute_force(thresholds):
    """The fewest N beyond n, up to the limit, such that the share num/n of k readings gives the decision for every
    k >= N: ceil(num k / n) <= W(k) for 'within', B(k) <= k and floor(num k / n) >= B(k) for 'above'; None if no N up to
    the limit does. Every k is checked up to 4,000 isolates (exact thresholds up to 160, the package's above), far beyond
    the limit of 160."""
    limit, horizon = 160, 4000
    rng = random.Random(3)
    for (p, al), table in thresholds.items():
        ext = {k: (_W(k, p, al, 1), _B(k, p, al, 1)) for k in range(161, horizon + 1)}
        for _ in range(150):
            n = rng.randint(1, 100)
            num = rng.randint(0, n)
            for side in ('within', 'above'):
                def ok(k):
                    w, b = table[k] if k <= 160 else ext[k]
                    return -(-num * k // n) <= w if side == 'within' else (b <= k and num * k // n >= b)
                fails = [k for k in range(n + 1, horizon + 1) if not ok(k)]
                N = fails[-1] + 1 if fails else n + 1
                assert _isolates_at_share(n, num, p, al, 1, side, limit) == (N if N <= limit else None), (p, al, n, num, side)


def test_isolates_at_share_holds_for_every_larger_group():
    """'N isolates or more' holds for every number of isolates from N on, beyond the search limit too. The rounded
    count steps up as k grows, so near the threshold the decision can hold at one k and fail at the next. At 13 of 142
    readings (MIC90) it holds for every k from 4,997 to 5,000 but fails at 5,001 and at other k up to 5,080, so no N up
    to 5,000 qualifies (3.1.0 gave 4,997). The same for 29 of 267 above the panel (3.1.0: 5,000; every k only from
    5,064), 3 of 417 for P99 (4,977; from 5,440) and 27 of 303 at D = 1.65 (4,996; from 5,007). At 57 of 622 the
    decision holds at 4,976 and 4,997 but at every k only from 5,185, so 'more than 5,000' stays. Numbers below the
    limit do not change: 19 of 161 above the panel gives 1,255 (the guide)."""
    def every_k_from(n, num, p, d, side, horizon=12000):
        def ok(k):
            if side == 'within':
                return -(-num * k // n) <= _W(k, p, .025, d)
            b = _B(k, p, .025, d)
            return b <= k and num * k // n >= b
        assert ok(NMAX), (n, num, p, d, side)
        fails = [k for k in range(n + 1, horizon + 1) if not ok(k)]
        assert fails[-1] < horizon - 5000
        return fails[-1] + 1
    for n, num, p, d, side, old, first in ((142, 13, .9, 1, 'within', 4997, 5081), (267, 29, .9, 1, 'above', 5000, 5064),
                                          (417, 3, .99, 1, 'within', 4977, 5440), (303, 27, .9, 1.65, 'within', 4996, 5007)):
        assert every_k_from(n, num, p, d, side) == first
        assert all(-(-num * k // n) <= _W(k, p, .025, d) if side == 'within' else num * k // n >= _B(k, p, .025, d)
                   for k in range(old, NMAX + 1))
        assert _isolates_at_share(n, num, p, .025, d, side, NMAX) is None, (n, num, p, d, side)
    assert -(-57 * 4976 // 622) <= _W(4976, .9, .025, 1) and -(-57 * 4977 // 622) > _W(4977, .9, .025, 1)
    assert _isolates_at_share(622, 57, .9, .025, 1, 'within', NMAX) is None
    assert _isolates_at_share(161, 19, .9, .025, 1, 'above', NMAX) == 1255
    _, step = words(142, 13, 0, .9, .025, '16 mg/L', 'unresolved', 'readings above U')
    assert step.endswith('At an unchanged share of 9.2%, more than 5,000 isolates would be needed, '
                         'so a wider panel is the practical route')
    _, step = words(267, 29, 0, .9, .025, '16 mg/L', 'unresolved', 'readings above U')
    assert step.endswith('more isolates would not place it within the panel')


def test_isolates_for_within_by_brute_force(thresholds):
    """The fewest isolates k in [n, limit] whose W(k) reaches c; None when there is none."""
    rng = random.Random(4)
    for (p, al), table in thresholds.items():
        for _ in range(200):
            n, c = rng.randint(1, 150), rng.randint(0, 12)
            limit = rng.randint(n, 160)
            expected = next((k for k in range(n, limit + 1) if table[k][0] >= c), None)
            assert _isolates_for_within(n, c, p, al, 1, limit) == expected


def test_Wd_b_order_statistics():
    """_kth(cells, k): the cell of the k-th smallest reading. Brute force: expand the cells into readings. A rank
    beyond n cannot come from sample_and_interval (the counts sum to n and every rank is at most n), so it is a
    defect and raises."""
    cells = [(1, 2), (0, 3)]
    expanded = sorted(c for c, k in cells for _ in range(k))
    for k in range(1, 6):
        assert _kth(cells, k) == expanded[k - 1]
    assert _kth(cells, 3) == 0 and _kth(cells, 4) == 1 and _kth(cells, 5) == 1
    for bad in (6, 100):
        with pytest.raises(ArithmeticError, match='^' + re.escape('order statistic beyond n') + '$'):
            _kth(cells, bad)
    with pytest.raises(ArithmeticError, match='^' + re.escape('order statistic beyond n') + '$'):
        _kth([], 1)


def test_cell_and_label():
    g = (0.5, 1, 2)
    for value, j in ((0.25, 0), (0.5, 0), (0.75, 1), (1, 1), (1.5, 2), (2, 2), (2.5, 3), (1e9, 3)):
        assert _cell(value, g) == j
    assert [_label(j, g) for j in range(4)] == ['≤0.5', '1', '2', '>2']
    assert [_label(j, (0.125, 64)) for j in range(3)] == ['≤0.125', '64', '>64']


def test_spans_by_brute_force():
    """Lowest and highest panel interval each reading can occupy, by enumerating dyadic values in each reading's
    set of possible values (open or closed lower end) and taking the cell of each; zero counts are skipped."""
    g = (0.5, 1, 2, 4)
    rows = [{'point': 1, 'count': 2}, {'lower': 1, 'upper': 4, 'count': 3}, {'lower': 1, 'upper': None, 'lower_closed': True, 'count': 4},
            {'lower': None, 'upper': 0.5, 'count': 5}, {'lower': 2, 'upper': None, 'count': 6}, {'lower': None, 'upper': None, 'count': 7},
            {'lower': 0.75, 'upper': 1.5, 'count': 8}, {'lower': 4, 'upper': None, 'count': 9}, {'lower': 3, 'upper': 3.5, 'count': 1},
            {'lower': 5, 'upper': 6, 'count': 0}]
    ref = Reference.from_intervals(rows)
    values = [k / 64 for k in range(1, 64 * 8)]
    cell = lambda v: next((j for j, c in enumerate(g) if v <= c), len(g))
    low, high = [], []
    for r in ref.intervals:
        if r.count == 0:
            continue
        inside = [v for v in values if (r.lower < v or (r.lower_closed and r.lower == v)) and v <= r.upper]
        low.append((min(map(cell, inside)), r.count))
        high.append((max(map(cell, inside)), r.count))
    assert _spans(ref, g) == (low, high)


def test_sample_and_interval_ranks():
    """X(L) and X(H) use L = the alpha quantile of Bin(n, p) and H = the 1 - alpha quantile plus 1; open ends are None.
    Brute force on n = 1..30 with all readings in distinct cells."""
    for n in range(1, 31):
        g = tuple(range(1, n + 1))
        ref = Reference(g, [1] * n + [0])
        for p in (.5, .9, .95):
            for alpha in (.025, .05):
                rank = math.ceil(n * Fraction(str(p)))
                cdf = lambda k: binom_cdf(n, k, p)
                L = next(k for k in range(n + 1) if cdf(k) >= Fraction(alpha))
                H = next(k for k in range(n + 1) if cdf(k) >= 1 - Fraction(alpha)) + 1
                lab = lambda j: _label(j, g)
                expected = (lab(rank - 1), lab(L - 1) if L >= 1 else None, lab(H - 1) if H <= n else None)
                assert sample_and_interval(ref, g, p, alpha) == expected, (n, p, alpha)


@pytest.mark.parametrize('x,expected', [(0.5, '50.0%'), (1 / 3, '33.3%'), (0.0125, '1.3%'), (0.0025, '0.3%'),
                                        (0.0225, '2.3%'), (0.4375, '43.8%'), (0.0075, '0.8%'), (0.095, '9.5%'),
                                        (19 / 200, '9.5%'), (1 / 12, '8.3%'), (0.0105, '1.1%'), (0.0115, '1.1%'),
                                        (0, '0.0%'), (1, '100.0%'), (0.99995, '100.0%')])
def test_pct_rounds_half_up_like_javascript_toFixed(x, expected):
    """(100 x).toFixed(1): the exact binary value of the float 100 x rounded half up to one decimal (Fraction oracle)."""
    v = Fraction(100 * x)
    tenths = math.floor(v * 10 + Fraction(1, 2))
    assert f'{tenths // 10}.{tenths % 10}%' == expected
    assert _pct(x) == expected


def test_round_level_and_big():
    for x, expected in ((2.5, 3), (2.4999999999999996, 2), (1 / (1 - .9), 10), (1 / (1 - .95), 20), (1 / (1 - .99), 100),
                        (100 * (1 - .9), 10), (100 * (1 - .99), 1), (0.5, 1), (7.0, 7)):
        assert _round(x) == math.floor(Fraction(x) + Fraction(1, 2)) == expected
    assert [_level(a) for a in (.025, .05, .1, .005, .0005, .25)] == ['95%', '90%', '80%', '99%', '99.9%', '50%']
    assert [_big(x) for x in (0, 999, 1000, 12000, 1234567)] == ['0', '999', '1,000', '12,000', '1,234,567']


def test_check_design_effect():
    assert check_design_effect(1) == 1.0 and check_design_effect(100) == 100.0 and check_design_effect(1.65) == 1.65
    for d in (0.999, 100.001, 0, -2):
        with pytest.raises(ValidationError, match='^' + re.escape('design_effect must be between 1 and 100') + '$'):
            check_design_effect(d)
    for d in ('x', float('nan'), None, True):
        with pytest.raises(ValidationError, match='^' + re.escape('design_effect must be a finite real number') + '$'):
            check_design_effect(d)


def _article_thresholds(n, p, alpha, d):
    """Largest A + M for 'within' and smallest A for 'above' from the article's Clopper-Pearson limits at n/D."""
    ne = n / d
    up = lambda x: 1. if x >= ne else beta.ppf(1 - alpha, x + 1, ne - x)
    da = 1.0 + 1.2 * (d - 1.0)                            # the 'above' side uses D_above (remedy R4b)
    na = n / da
    lo = lambda x: 0. if x <= 0 else beta.ppf(alpha, x, na - x + 1)
    w = max((c for c in range(n + 1) if up(c / d) <= 1 - p), default=-1)
    b = min((a for a in range(n + 1) if lo(a / da) > 1 - p), default=n + 1)
    return w, b


@pytest.mark.parametrize('n,p,alpha,d', [(161, .9, .025, 1.65), (300, .95, .05, 2), (60, .9, .025, 3.69),
                                         (1000, .99, .025, 1.2), (20, .9, .05, 7.5), (5, .9, .025, 2)])
def test_decide_boundaries_with_design_effect(n, p, alpha, d):
    """decide at both sides of both thresholds, the thresholds from the article's formula."""
    w, b = _article_thresholds(n, p, alpha, d)
    assert (_W(n, p, alpha, d), _B(n, p, alpha, d)) == (w, b)
    if w >= 0:
        assert decide(n, 0, w, p, alpha, d) == ('within the panel', None)
        assert decide(n, w, 0, p, alpha, d) == ('within the panel', None)
    if w + 1 <= n:
        assert decide(n, 0, w + 1, p, alpha, d)[0] != 'within the panel'
    if b <= n:
        assert decide(n, b, 0, p, alpha, d) == ('above the panel', None)
        assert decide(n, b - 1, 0, p, alpha, d)[0] != 'above the panel'
    kind = 'too few isolates' if w < 0 else 'readings above U'
    for a, m in ((0, w + 1), (max(b - 1, 0), max(w + 1 - max(b - 1, 0), 0))):
        if a + m <= n and a + m > w and a < b:
            assert decide(n, a, m, p, alpha, d) == ('unresolved', kind)


def test_design_effect_thresholds_closed_forms():
    """I_x(1, b) = 1 - (1 - x)^b and I_x(a, 1) = x^a give the zero-count thresholds in closed form: W(n) >= 0 exactly
    when p^(n/D) <= alpha, and B(n) = n + 1 when even all n readings above U leave (1 - p)^(n/D_above) >= alpha,
    D_above = 1 + 1.2 (D - 1) (2.2 at D = 2)."""
    for p, alpha, d in ((.9, .025, 2), (.95, .05, 1.65), (.99, .025, 3)):
        n0 = math.ceil(d * math.log(alpha) / math.log(p))
        assert _W(n0, p, alpha, d) >= 0 and _W(n0 - 1, p, alpha, d) == -1
    assert _B(3, .9, .025, 2) == 4         # (0.1)^(3/2.2) = 0.0432 >= 0.025: even 3 of 3 above is not 'above'
    assert _B(4, .9, .025, 2) == 4         # (0.1)^(4/2.2) = 0.0152 < 0.025
    assert _W(1, .9, .025, 2) == -1 and _B(1, .9, .025, 2) == 2


def test_interval_by_rule_open_ends():
    """Without any 'within' count the upper end is open (None); without any 'above' count the lower end is open."""
    g = (1, 2, 4)
    ref = Reference(g, [1, 0, 0, 0], iid=True)          # n = 1: W = -1 and B = 2 > n (P(X >= 1) = 0.1)
    assert interval_by_rule(ref, g, .9, .025, 1) == (None, None)
    assert interval_by_rule(ref, g, .9, .025, 2) == (None, None)
    three = Reference(g, [3, 0, 0, 0], iid=True)        # n = 3: B = 3 (P(X >= 3) = 0.001), W = -1
    assert exact_thresholds(3, 0.1, .025) == (-1, 3)
    assert interval_by_rule(three, g, .9, .025, 1) == ('≤1', None)
    big = Reference(g, [100, 0, 0, 0], iid=True)
    assert interval_by_rule(big, g, .9, .025, 1) == ('≤1', '≤1')
    assert interval_by_rule(big, g, .9, .025, 2) == ('≤1', '≤1')


# ---------------------------------------------------------------- exact boundaries of the D > 1 rule and of the helpers

def _float_tie(f, target, lo, hi, steps=3000):
    """A design effect in (lo, hi) at which the monotone f equals target exactly in floating point: bisection to the
    crossing, then a scan of the neighbouring floats; None if none of them hits the target."""
    upper_side = f(lo) > target
    for _ in range(200):
        mid = (lo + hi) / 2
        if mid in (lo, hi):
            break
        if (f(mid) > target) == upper_side:
            lo = mid
        else:
            hi = mid
    x = lo
    for _ in range(steps):
        x = math.nextafter(x, 0)
    for _ in range(2 * steps):
        if f(x) == target:
            return x
        x = math.nextafter(x, math.inf)
    return None


def test_design_effect_ties_belong_to_within_and_not_to_above():
    """With D > 1, 'within' needs I_{1-p}(c/D + 1, (n - c)/D) >= 1 - alpha (equality included) and 'above' needs
    I_{1-p}(a/D_a, (n - a)/D_a + 1) < alpha (equality excluded), D_a = 1 + 1.2 (D - 1). Design effects at which the
    tail equals its level exactly in floating point are searched with the installed SciPy (bisection, then the
    neighbouring floats); at such a tie the count c is still 'within' (W = c) and the count a is not yet 'above'
    (B = a + 1). For c = 0 the tie is checked against the closed form I_x(1, b) = 1 - (1 - x)^b: p^(n/D) = alpha."""
    n, p, alpha = 161, .9, .025

    def within(c):
        return lambda d: betainc(c / d + 1, (n - c) / d, 1 - p)

    def above(a):
        return lambda d: betainc(a / (1 + 1.2 * (d - 1)), (n - a) / (1 + 1.2 * (d - 1)) + 1, 1 - p)

    ties = [(c, d) for c in range(6) for d in [_float_tie(within(c), 1 - alpha, 1.0001, 100.)] if d is not None]
    assert ties, 'no exact tie on the within side'
    for c, d in ties:
        assert within(c)(d) == 1 - alpha and within(c + 1)(d) < 1 - alpha
        assert _W(n, p, alpha, d) == c
        assert decide(n, c, 0, p, alpha, d) == ('within the panel', None)
        if c == 0:
            assert math.isclose(p ** (n / d), alpha, rel_tol=1e-12)
    found = 0
    for a in range(1, n):
        f = above(a)
        if not f(1.0001) < alpha < f(100.):
            continue
        d = _float_tie(f, alpha, 1.0001, 100.)
        if d is None:
            continue
        assert f(d) == alpha and above(a + 1)(d) < alpha
        assert _B(n, p, alpha, d) == a + 1
        assert decide(n, a, 0, p, alpha, d) == ('unresolved', 'readings above U')
        assert decide(n, a + 1, 0, p, alpha, d) == ('above the panel', None)
        found += 1
        if found == 2:
            break
    assert found, 'no exact tie on the above side'


def test_isolates_at_share_counts_readings_exactly_for_large_n():
    """The share test of the 'above' clause counts readings exactly: num of n readings scaled to N isolates give
    floor(num N / n) readings. With n = 2^28 - 1 and N = n + 1, num = B(N) - 1 scales to B(N) - r/n readings,
    r = N - B(N) >= 1, which is below B(N) although the floating-point quotient rounds up to B(N)."""
    n, p, alpha, d = 2 ** 28 - 1, 5e-8, .025, 2
    b = _B(n + 1, p, alpha, d)
    r = n + 1 - b
    assert r >= 1 and (b - 1) * (n + 1) == b * n - r
    assert (b - 1) * (n + 1) / n >= b and (b - 1) * (n + 1) // n == b - 1
    assert _isolates_at_share(n, b - 1, p, alpha, d, 'above', n + 1) is None
    assert _isolates_at_share(n, b, p, alpha, d, 'above', n + 1) == n + 1


def test_sample_rank_is_exact_rational_arithmetic_on_p_as_written():
    """The sample percentile is X(rank), rank = ceil(n p) computed exactly from p as written (Fraction(str(p))), with no
    allowance for rounding. Two readings in different panel intervals: p = 0.5 gives rank 1, and p = 0.5 plus 3.5e-13
    (written so) gives rank 2; 100 x 0.07 = 7.000000000000001 in floating point but exactly 7 as written, so rank 7."""
    g = (1, 2, 4)
    two = Reference(g, [1, 1, 0, 0])
    for p, label in ((0.5, '\u22641'), (0.5 + 3.5e-13, '2'), (0.5 + 7.5e-13, '2')):
        rank = math.ceil(2 * Fraction(str(p)))
        assert rank == (1 if label == '\u22641' else 2)
        assert sample_and_interval(two, g, p)[0] == label
    assert 100 * 0.07 > 7
    hundred = tuple(range(1, 101))
    assert sample_and_interval(Reference(hundred, [1] * 100 + [0]), hundred, .07)[0] == '7'


def test_sample_is_undetermined_when_the_rank_reading_spans_intervals():
    """X(rank) gives a sample value only if it lies in one panel interval in both orderings: with 8 readings at or
    below 1 and 2 readings in (1, 4] (intervals 2 and 4), the 9th of 10 readings (P90) may be 2 or 4, so there is no
    sample value; with the two readings at 2 there is."""
    g = (1, 2, 4)
    unclear = Reference.from_intervals([{'lower': None, 'upper': 1, 'count': 8}, {'lower': 1, 'upper': 4, 'count': 2}])
    assert sample_and_interval(unclear, g, .9)[0] is None
    assert sample_and_interval(Reference(g, [8, 2, 0, 0]), g, .9)[0] == '2'


def test_report_within_with_an_undetermined_sample():
    """'within' with readings whose sample percentile is undetermined: 85 readings at or below 1, 10 in (1, 4] and 5
    in (4, 8] mg/L. The 90th reading may be 2 or 4 (no sample value); X(84) and X(96) (L = 84 and H = 96 for
    Bin(100, 0.9) at 2.5%) are at or below 1 and 8."""
    g = (1, 2, 4, 8)
    ref = Reference.from_intervals([{'lower': None, 'upper': 1, 'count': 85}, {'lower': 1, 'upper': 4, 'count': 10},
                                    {'lower': 4, 'upper': 8, 'count': 5}], iid=True)
    cdf = lambda k: binom_cdf(100, k, .9)
    assert next(k for k in range(101) if cdf(k) >= Fraction(.025)) == 84
    assert next(k for k in range(101) if cdf(k) >= 1 - Fraction(.025)) + 1 == 96
    r = report(ref, .9, grid=g)
    assert (r['decision'], r['sample'], r['interval_lower'], r['interval_upper']) == ('within the panel', None, '≤1', '8')
    assert r['report_as'] == '95% interval ≤1 to 8 mg/L (the sample MIC90 depends on the unclear readings)'
    assert r['next_step'] == 'none'


def test_report_verdict_follows_the_design_effect_decision():
    """The verdict is that of the D > 1 decision also where the exact D = 1 rule decides otherwise: 2 of 100 readings
    above 8 mg/L are 'within' at D = 1 (Clopper-Pearson upper limit 0.070) and 'unresolved' at D = 2 (upper limit
    0.106 at n/2 = 50 with 1 above; lower limit 0.0004 at n/2.2)."""
    g = (1, 2, 4, 8)
    ref = Reference(g, [88, 5, 5, 0, 2], iid=True)
    assert beta.ppf(.975, 3, 98) <= .1 < beta.ppf(.975, 2, 50) and beta.ppf(.025, 2 / 2.2, 98 / 2.2 + 1) <= .1
    assert certify(ref, 8., .9)['verdict'] == 'INSIDE'
    r = report(ref, .9, design_effect=2)
    assert (r['decision'], r['unresolved_type'], r['verdict']) == ('unresolved', 'readings above U', 'UNDECIDED')
    assert set(r) == {'quantile', 'p', 'confidence', 'threshold', 'unit', 'n', 'A', 'M', 'possible', 'design_effect',
                      'effective_n', 'decision', 'unresolved_type', 'verdict', 'sample', 'interval_lower',
                      'interval_upper', 'report_as', 'next_step', 'q_bounds', 'p_above', 'p_inside', 'advice'}


def test_interval_by_rule_defaults_are_the_exact_rule_at_alpha_0025():
    """interval_by_rule without alpha and D is the exact rule at alpha = 0.025, i.e. the distribution-free interval;
    alpha = 0.05, alpha = 0.0125 and D = 2 give other intervals for this reference."""
    g = (0.25, 0.5, 1, 2, 4, 8, 16, 32)
    ref = Reference(g, [0, 4, 6, 5, 6, 12, 3, 4, 1], iid=True)
    default = interval_by_rule(ref, g, .9)
    assert default == interval_by_rule(ref, g, .9, .025, 1) == sample_and_interval(ref, g, .9, .025)[1:] == ('8', '>32')
    assert interval_by_rule(ref, g, .9, .05, 1) == ('16', '>32')
    assert interval_by_rule(ref, g, .9, .0125, 1) == ('8', None)
    assert interval_by_rule(ref, g, .9, .025, 2) == ('8', None)
