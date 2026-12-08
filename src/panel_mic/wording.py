"""The report and the next step for one percentile of one group, worded as in Table 4 of the
article and on the calculator page (docs/index.html), whose rule script this module follows.

With the readings at hand, the reporting phrase also gives the sample percentile and its
distribution-free interval, from the order statistics X(L) and X(H) of the article.

A design effect D > 1 (isolates clustered by farm, flock or region) gives exact limits for effective sample
sizes, with the regularized incomplete beta function for non-integer counts. The 'within' side divides n and
A + M by D; the 'above' side divides n and A by the larger D_above = 1 + 1.2 (D - 1), because under clustered
sampling every excess error of the plain division by D was a false 'above'. D = 1 is the exact rule
(D_above(1) = 1).
"""
from decimal import Decimal, ROUND_HALF_UP
from functools import lru_cache
import math
from scipy.special import betainc, betaincinv
from scipy.stats import binom
from .errors import ValidationError
from .integrated import certify, epsilon
from .models import Reference, grid as validate_grid, real
from .numerics import binomial_cutoff, excess_tail_significant

#: Numbers of isolates in a next step are searched up to this n, as on the page (up to 2n for larger groups).
NMAX = 5000
NAMES = {0.5: 'MIC50', 0.9: 'MIC90', 0.95: 'P95', 0.99: 'P99'}
#: Slope of the 'above' design effect D_above = 1 + ABOVE_SLOPE (D - 1). In the exact clustered-sampling study of
#: validation run 20261206 (beta-binomial and logit-normal clusters, equal clusters and the NARMS structure), 1.2 is
#: the smallest slope on a 0.1 grid for which every exact error of the evaluated scenarios is at most alpha; 1.1 fails.
ABOVE_SLOPE = 1.2


def name(p):
    return NAMES.get(p, f'P{100 * p:g}')


def _big(x):
    return f'{x:,}'


def _pct(x):
    """JavaScript (100 * x).toFixed(1) + '%'."""
    return str(Decimal(100 * x).quantize(Decimal('0.1'), rounding=ROUND_HALF_UP)) + '%'


def _round(x):
    """JavaScript Math.round for positive x."""
    return math.floor(x + 0.5)


def _level(alpha):
    return f'{100 * (1 - 2 * alpha):g}%'


@lru_cache(maxsize=None)
def _within(n, eps, alpha):
    """Largest A + M that places the percentile within the panel; -1 if none."""
    c = binomial_cutoff(n, eps, alpha)
    return -1 if c is None else c


@lru_cache(maxsize=None)
def _above(n, eps, alpha):
    """Smallest A that places the percentile above the panel; n + 1 if none."""
    lo, hi = _within(n, eps, alpha) + 1, n + 1
    while lo < hi:
        mid = (lo + hi) // 2
        if excess_tail_significant(mid, n, eps, alpha):
            hi = mid
        else:
            lo = mid + 1
    return lo


def check_design_effect(d):
    d = real(d, 'design_effect')
    if not 1 <= d <= 100:
        raise ValidationError('design_effect must be between 1 and 100')
    return d


def _within_d(n, c, p, alpha, d):
    """Effective sample size: is c of n readings above or unclear at U few enough for 'within'?"""
    return c < n and betainc(c / d + 1, (n - c) / d, 1 - p) >= 1 - alpha


def _above_d(n, a, p, alpha, d):
    """Effective sample size: are a of n readings above U enough for 'above'?"""
    return a > 0 and betainc(a / d, (n - a) / d + 1, 1 - p) < alpha


@lru_cache(maxsize=None)
def _W(n, p, alpha, d):
    """Largest count above or unclear at U that places the percentile within the panel; -1 if none."""
    if d == 1:
        return _within(n, epsilon(p), alpha)
    lo, hi = -1, n - 1
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if _within_d(n, mid, p, alpha, d):
            lo = mid
        else:
            hi = mid - 1
    return lo


def above_design_effect(d):
    """Design effect used on the 'above' side: 1 + 1.2 (D - 1); 1.0 exactly at D = 1."""
    return 1.0 + ABOVE_SLOPE * (d - 1.0)


@lru_cache(maxsize=None)
def _B_at(n, p, alpha, da):
    """Smallest count above U that places the percentile above the panel, with n and the counts
    divided by the design effect da; n + 1 if none. da = 1 is the exact rule."""
    if da == 1:
        return _above(n, epsilon(p), alpha)
    lo, hi = 1, n + 1
    while lo < hi:
        mid = (lo + hi) // 2
        if _above_d(n, mid, p, alpha, da):
            hi = mid
        else:
            lo = mid + 1
    return lo


def _B(n, p, alpha, d):
    """'Above' threshold for the design effect d used for the 'within' side: B from D_above(d)."""
    return _B_at(n, p, alpha, above_design_effect(d))


def decide(n, a, m, p, alpha, d):
    """Decision and type of an unresolved result with a design effect d > 1: 'within' from n and A + M divided by d,
    'above' from n and A divided by D_above = 1 + 1.2 (d - 1)."""
    if a + m <= _W(n, p, alpha, d):
        return 'within the panel', None
    if a >= _B(n, p, alpha, d):
        return 'above the panel', None
    return 'unresolved', 'too few isolates' if _W(n, p, alpha, d) < 0 else 'readings above U'


def _isolates_for_within(n, c, p, alpha, d, limit):
    """Fewest isolates (at least n) for which c readings above or unclear could place the percentile within."""
    return next((k for k in range(n, limit + 1) if _W(k, p, alpha, d) >= c), None)


def _isolates_at_share(n, num, p, alpha, d, side, limit):
    """Fewest isolates N beyond n such that from N to the limit a share num/n of readings gives the decision."""
    first = None
    for k in range(limit, n, -1):
        if side == 'within':
            ok = (num * k + n - 1) // n <= _W(k, p, alpha, d)
        else:
            b = _B(k, p, alpha, d)
            ok = b <= k and (num * k) // n >= b
        if not ok:
            break
        first = k
    return first


def words(n, a, m, p, alpha, u, decision, kind, values=None, d=1):
    """Reporting phrase and next step. u: the highest tested concentration with its unit, as text.
    values: sample, lo and hi labels with the unit, from the readings; without them the phrase is the page's.
    d: design effect; numbers of isolates are numbers of isolates tested, not effective numbers."""
    nm, limit = name(p), NMAX if n <= NMAX else 2 * n
    if decision == 'within the panel':
        if values is None:
            report = f'the sample {nm} with its {_level(alpha)} interval'
        else:
            span = f"{values['lo']} to {values['hi']}" if values['lo'] is not None else f"up to {values['hi']}"
            report = (f"{values['sample']} ({_level(alpha)} interval {span} {values['unit']})" if values['sample'] is not None
                      else f"{_level(alpha)} interval {span} {values['unit']} (the sample {nm} depends on the unclear readings)")
        return report, 'none'
    if decision == 'above the panel':
        return '>' + u, f'only concentrations well above {u} would locate it'
    if kind == 'too few isolates':
        extra = _isolates_for_within(n, a + m, p, alpha, d, limit)
        need = 'more than ' + _big(limit) if extra is None else _big(extra)
        sample = f'the sample {nm}' if values is None or values['sample'] is None else values['sample']
        report = f'{sample} for the {_big(n)} isolates tested; population {nm} not determined ({need} isolates needed)'
        step = ('test more than ' + _big(limit - n) + ' more isolates' if extra is None else
                'test at least ' + _big(extra - n) + ' more isolates (enough only if all of them read at or below U)')
        return report, step + '; a wider panel cannot help'
    w = _W(n, p, alpha, d)
    if m > 0 and a <= w:
        return ('within only after the unclear readings are resolved',
                f're-read or retest the {_big(m)} isolates with unclear readings; '
                f'{nm} is within the panel if at most {_big(w - a)} of them read above {u}')
    report = f'not determined: {_big(a)} of {_big(n)} readings above {u}'
    L = _round(1 / (1 - p))  # the share limit 1 - p is 1/L
    share = _pct((a + m) / n) + (f' above or unclear at {u}' if m > 0 else '')
    step = (f'more isolates or a wider panel. A panel reaching higher places {nm} within it if at least {_big(a + m - w)} '
            f"of the {_big(a + m)} readings {'above or unclear at ' if m > 0 else 'above '}{u} "
            'read at or below its highest concentration. ')
    if (a + m) * L < n:
        k = _isolates_at_share(n, a + m, p, alpha, d, 'within', limit)
        step += (f'At an unchanged share of {share}, more than {_big(limit)} isolates would be needed, '
                 'so a wider panel is the practical route' if k is None else
                 f'At an unchanged share of {share}, {_big(k)} isolates or more would place it within the panel')
    else:
        step += (f'At an unchanged share of {share} (limit {_round(100 * (1 - p))}%), '
                 'more isolates would not place it within the panel')
        k = _isolates_at_share(n, a, p, alpha, d, 'above', limit) if a * L > n else None
        if k is not None:
            step += (', and ' + (f'with {_pct(a / n)} definitely above {u}, ' if m > 0 else '')
                     + f'{_big(k)} isolates or more would show it lies above')
    return report, step


def _cell(value, g):
    """Panel interval of a concentration: 0 for (0, g[0]], j for (g[j-1], g[j]], len(g) above the panel."""
    return next((j for j, c in enumerate(g) if value <= c), len(g))


def _label(j, g):
    return f'≤{g[0]:g}' if j == 0 else f'>{g[-1]:g}' if j == len(g) else f'{g[j]:g}'


def _kth(cells, k):
    total = 0
    for cell, count in sorted(cells):
        total += count
        if total >= k:
            return cell
    raise ArithmeticError('order statistic beyond n')


def _spans(ref, g):
    """Lowest and highest panel interval each reading can occupy, with its count."""
    low, high = [], []
    for r in ref.intervals:
        if r.count == 0:
            continue
        lo = 0 if r.lower == 0 else _cell(r.lower, g) if r.lower_closed else next(
            (j for j, c in enumerate(g) if c > r.lower), len(g))
        hi = len(g) if math.isinf(r.upper) else _cell(r.upper, g)
        low.append((lo, r.count))
        high.append((hi, r.count))
    return low, high


def sample_and_interval(ref, g, p, alpha=.025):
    """Labels of the sample percentile and of its distribution-free interval X(L) to X(H) on the panel g.

    A reading that may lie in several panel intervals takes its lowest one for X(L), its highest for X(H),
    and gives a sample percentile only if both positions agree. None marks an open end or an
    undetermined sample value."""
    low, high = _spans(ref, g)
    n = ref.n
    rank = math.ceil(n * p - 1e-12)
    s_low, s_high = _kth(low, rank), _kth(high, rank)
    L = int(binom.ppf(alpha, n, p))
    H = int(binom.ppf(1 - alpha, n, p)) + 1
    return (_label(s_low, g) if s_low == s_high else None,
            _label(_kth(low, L), g) if L >= 1 else None,
            _label(_kth(high, H), g) if H <= n else None)


def interval_by_rule(ref, g, p, alpha=.025, d=1):
    """The interval as the panel concentrations the rule cannot exclude: X(H) is the lowest concentration at
    which the percentile is within, X(L) lies above the highest concentration at which it is above.
    With d = 1 this is the distribution-free interval (the article's equivalence); with d > 1 it uses the
    effective sample sizes: n/d for the upper end and n/D_above, D_above = 1 + 1.2 (d - 1), for the lower end.
    Labels and open ends (None) as in sample_and_interval."""
    low, high = _spans(ref, g)
    n = ref.n
    w, b = _W(n, p, alpha, d), _B(n, p, alpha, d)
    hi = next((j for j in range(len(g)) if sum(c for cell, c in high if cell > j) <= w), len(g))
    above = [j for j in range(len(g)) if sum(c for cell, c in low if cell > j) >= b]
    lo = max(above) + 1 if above else 0
    return None if b > n else _label(lo, g), None if w < 0 else _label(hi, g)


def report(ref, p, alpha=.025, grid=None, design_effect=1):
    """Decision at the highest tested concentration U of the panel, with the reporting phrase and the next step.
    design_effect: D >= 1 for isolates clustered by farm, flock or region: n and A + M are divided by D for 'within'
    and the upper limit, n and A by D_above = 1 + 1.2 (D - 1) for 'above' and the lower limit."""
    if not isinstance(ref, Reference):
        raise ValidationError('Reference required')
    if grid is None and not ref.thresholds_declared:
        raise ValidationError('Declare the tested concentrations (grid) for interval input.')
    g = validate_grid(ref.thresholds if grid is None else grid)
    d = check_design_effect(design_effect)
    c = certify(ref, g[-1], p, alpha)
    p, alpha = c['p'], c['alpha']
    sample, lo, hi = sample_and_interval(ref, g, p, alpha)
    out = {'quantile': name(p), 'p': p, 'confidence': 1 - 2 * alpha, 'threshold': g[-1], 'unit': ref.unit,
           'n': c['n'], 'A': c['A'], 'M': c['M'], 'possible': c['possible'], 'design_effect': d, 'effective_n': c['n'] / d,
           'decision': c['decision'], 'unresolved_type': c['unresolved_type'], 'verdict': c['verdict'],
           'sample': sample, 'interval_lower': None, 'interval_upper': None, 'report_as': None, 'next_step': None,
           'q_bounds': c['q_bounds'], 'p_above': c.get('p_above'), 'p_inside': c.get('p_inside')}
    if d != 1:
        ne, x = c['n'] / d, c['possible'] / d
        da = above_design_effect(d)
        na, xa = c['n'] / da, c['A'] / da
        out['q_bounds'] = [0. if xa <= 0 else float(betaincinv(xa, na - xa + 1, alpha)),
                           1. if x >= ne else float(betaincinv(x + 1, ne - x, 1 - alpha))]
        out['p_above'] = out['p_inside'] = None
        if ref.iid:
            out['decision'], out['unresolved_type'] = decide(c['n'], c['A'], c['M'], p, alpha, d)
            out['verdict'] = {'within the panel': 'INSIDE', 'above the panel': 'ABOVE', 'unresolved': 'UNDECIDED'}[out['decision']]
            lo, hi = interval_by_rule(ref, g, p, alpha, d)
    if not ref.iid:
        return out
    u = f'{g[-1]:g} {ref.unit}'
    values = {'sample': None if sample is None else f'{sample} {ref.unit}', 'lo': lo, 'hi': hi, 'unit': ref.unit}
    out['report_as'], out['next_step'] = words(c['n'], c['A'], c['M'], p, alpha, u, out['decision'], out['unresolved_type'], values, d)
    out['interval_lower'], out['interval_upper'] = lo, hi
    return out
