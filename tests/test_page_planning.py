"""The planning functions of the calculator page against SciPy: the number of isolates for a new study and the probability
that more isolates decide an unresolved group. The thresholds are taken here from binomial tails, not from the page."""
import random

import numpy as np
from scipy.stats import betabinom, binom

from page_support import needs_node, node_json

pytestmark = needs_node

N = np.arange(1, 5001)


def thresholds(p, alpha):
    """For n = 1 to 5,000: the largest count within the panel (-1: none) and the smallest count above it (n + 1: none)."""
    w = binom.ppf(alpha, N, 1 - p).astype(int)
    w = np.where(binom.cdf(w, N, 1 - p) <= alpha, w, w - 1)
    a = binom.isf(alpha, N, 1 - p).astype(int) + 1
    a = np.where(binom.sf(a - 1, N, 1 - p) < alpha, a, a + 1)
    return w, a


def test_the_planning_numbers_and_probabilities_are_those_of_scipy(tmp_path):
    rng = random.Random(4)
    planned = [dict(share=s / 100, p=p, alpha=alpha, target=target) for s in (0, 0.5, 1, 2, 3, 4, 5, 7, 12, 15, 20, 30, 60)
               for p in (0.9, 0.95, 0.99) for alpha in ('0.025', '0.05') for target in (0.8, 0.9, 0.95)]
    more = []
    while len(more) < 400:
        n = rng.randint(5, 900)
        a = rng.randint(0, max(1, n // 5))
        m = rng.choice([0, 0, 1, 3])
        more.append(dict(n=n, a=a, m=min(m, n - a), total=n * rng.choice([2, 3, 5]), p=rng.choice([0.9, 0.95, 0.99]),
                         alpha=rng.choice(['0.025', '0.05'])))
    out = node_json('planning.js', dict(planned=planned, more=more), tmp_path)
    tables = {(p, alpha): thresholds(p, float(alpha)) for p in (0.9, 0.95, 0.99) for alpha in ('0.025', '0.05')}
    for c, got in zip(planned, out['planned']):
        w, a = tables[c['p'], c['alpha']]
        chance = binom.cdf(w, N, c['share']) if c['share'] <= 1 - c['p'] + 1e-12 else binom.sf(a - 1, N, c['share'])
        short = np.flatnonzero(chance < c['target'] - 1e-12)
        need = 1 if not len(short) else int(N[short[-1]]) + 1
        assert got == (None if need > 5000 else need), c
    assert out['planned'][planned.index(dict(share=0.03, p=0.9, alpha='0.025', target=0.9))] == 141
    for c, got in zip(more, out['more']):
        w, a = tables[c['p'], c['alpha']]
        k, s, r = c['total'] - c['n'], c['a'] + c['m'], c['total'] - 1
        within = betabinom.cdf(w[r] - s, k, s + 0.5, c['n'] - s + 0.5) if w[r] >= s else 0
        above = betabinom.sf(a[r] - 1 - c['a'], k, c['a'] + 0.5, c['n'] - c['a'] + 0.5)
        assert abs(got['within'] - within) < 1e-8 and abs(got['above'] - above) < 1e-8, c
