"""The counting rule against a separate implementation, and the calculator page against the package.

The separate implementation computes the exact (Clopper-Pearson) limits with SciPy's beta quantiles, as in the
article, and derives for every n the largest A + M that places the percentile within the panel and the smallest
A that places it above. certify must agree on both sides of both thresholds, for n = 1 to 1,000."""
import json
import random
import re
from pathlib import Path

import pytest
from scipy.stats import beta

from panel_mic import Reference, certify, report
from panel_mic.integrated import epsilon
from panel_mic.wording import _within, _above

ROOT = Path(__file__).resolve().parents[1]
LEVELS = [(p, a) for p in (.9, .95, .99) for a in (.025, .05)]


def cp_thresholds(n, p, a):
    up = lambda x: 1. if x == n else beta.ppf(1 - a, x + 1, n - x)
    lo = lambda x: 0. if x == 0 else beta.ppf(a, x, n - x + 1)
    within = max((x for x in range(n + 1) if up(x) <= 1 - p), default=-1)
    above = min((x for x in range(n + 1) if lo(x) > 1 - p), default=n + 1)
    return within, above


def decision(n, x, p, a):
    return certify(Reference([1.], [n - x, x], iid=True), 1., p, alpha=a)['decision']


@pytest.mark.parametrize('p,a', LEVELS)
def test_certify_matches_clopper_pearson_for_every_n_up_to_1000(p, a):
    for n in range(1, 1001):
        w, b = cp_thresholds(n, p, a) if n <= 120 else _fast(n, p, a)
        if w >= 0:
            assert decision(n, w, p, a) == 'within the panel', (n, p, a)
        if w + 1 <= n:
            assert decision(n, w + 1, p, a) != 'within the panel', (n, p, a)
        if b <= n:
            assert decision(n, b, p, a) == 'above the panel', (n, p, a)
            assert decision(n, b - 1, p, a) != 'above the panel', (n, p, a)


def _fast(n, p, a):
    """The same thresholds, found by bisection on the monotone Clopper-Pearson limits."""
    up = lambda x: 1. if x == n else beta.ppf(1 - a, x + 1, n - x)
    lo = lambda x: 0. if x == 0 else beta.ppf(a, x, n - x + 1)
    i, j = -1, n                      # largest x with up(x) <= 1 - p
    while i < j:
        k = (i + j + 1) // 2
        if up(k) <= 1 - p: i = k
        else: j = k - 1
    s, t = 0, n + 1                   # smallest x with lo(x) > 1 - p
    while s < t:
        k = (s + t) // 2
        if lo(k) > 1 - p: t = k
        else: s = k + 1
    return i, s


def test_calculator_page_thresholds_match_the_package():
    html = (ROOT/'docs'/'index.html').read_text(encoding='utf-8')
    T = json.loads(re.search(r'const THRESHOLDS = (\{.*?\});', html).group(1))
    assert len(T['series']) == 6
    for key, s in T['series'].items():
        p, a = map(float, key.split('|'))
        vw, vb, iw, ib = s['w_start'], s['b_start'], 0, 0
        for n in range(1, 1001):
            while iw < len(s['w_steps']) and s['w_steps'][iw] == n:
                vw += 1; iw += 1
            while ib < len(s['b_steps']) and s['b_steps'][ib] == n:
                vb += 1; ib += 1
            assert (_within(n, epsilon(p), a), _above(n, epsilon(p), a)) == (vw, vb), (key, n)


def test_interval_agrees_with_the_decision():
    """The article's equivalence: within the panel exactly when X(H) <= U, above it exactly when X(L) > U."""
    rng = random.Random(11)
    g = (0.5, 1., 2., 4., 8.)
    for _ in range(600):
        counts = [rng.choice([0, 1, 2, 5, 20, 60]) for _ in range(len(g) + 1)]
        if sum(counts) == 0:
            continue
        p, a = rng.choice(LEVELS)
        r = report(Reference(g, counts, iid=True), p, alpha=a)
        assert (r['decision'] == 'within the panel') == (r['interval_upper'] is not None and r['interval_upper'] != '>8')
        assert (r['decision'] == 'above the panel') == (r['interval_lower'] == '>8')
