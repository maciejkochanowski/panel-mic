"""Numbers of isolates for planning (Table 2, S3 Table, S1 Appendix section 9).

(1) isolates_needed: for a true share theta of the population above U and a wanted probability, the fewest isolates from
    which every larger number up to N_MAX places the percentile on its side of U with at least that probability. With
    X ~ Bin(n, theta), the rule places the percentile within the panel with probability P(X <= W(n)) and above it with
    P(X >= B(n)). Counts are whole numbers, so this probability moves up and down as n grows, and a single n that reaches
    the wanted value can be followed by larger n that do not.
(2) more_isolates: an unresolved group has n isolates, A of them above U. For N isolates in total, the number X of
    readings above U among the N - n added isolates has a beta-binomial distribution with parameters A + 0.5 and
    n - A + 0.5 (Jeffreys prior). The probabilities of the decisions within and above are P(A + X <= W(N)) and
    P(A + X >= B(N)). The prior enters these probabilities only, not the decisions.
(3) calibration: every group of at least 100 isolates (NARMS, CRyPTIC) is a population with the share of its readings
    above or unclear at U. For first samples of 50, 100 and 170 isolates that are unresolved for MIC90 and totals of 2, 3
    and 5 times that number, the probability of (2) is compared with the exact probability at the true share, both
    weighted by the probability of the first sample.
(4) two_rounds: error of the final decision on MIC90 at theta = 0.10 when an unresolved group is tested once more after
    isolates have been added, for first samples of 1 to 500 isolates and totals up to 5 times that number (at least 180).
    fixed: the total is set in advance, largest error over the totals. chosen: the total is chosen after the first counts,
    each time the one with the largest error.
Every threshold is computed with Panel-MIC and compared with work/micstats.py for n up to 400. Writes
out/planning_isolates.csv, out/planning_more_isolates.csv and out/planning.json.
"""
import json
import sys
from functools import lru_cache

import numpy as np
import pandas as pd
from scipy.stats import betabinom, binom

sys.path.insert(0, './work')
import micstats  # noqa: E402
import rule  # noqa: E402,F401  (checks the Panel-MIC version)
from panel_mic.numerics import binomial_cutoff, excess_tail_significant  # noqa: E402

O = './work/hp/out/'
N_MAX = 5000
ALPHA = 0.025
NAMES = {0.9: 'MIC90', 0.95: 'P95', 0.99: 'P99'}


@lru_cache(maxsize=None)
def W(n, p):
    """Largest A + M that places the percentile within the panel, -1 if none does."""
    w = binomial_cutoff(n, round(1 - p, 12), ALPHA)
    return -1 if w is None else w


@lru_cache(maxsize=None)
def B(n, p):
    """Smallest A that places the percentile above the panel, n + 1 if none does."""
    a = max(W(n, p) + 1, 0, int(n * (1 - p)))
    while a <= n and not excess_tail_significant(a, n, round(1 - p, 12), ALPHA):
        a += 1
    return a


for p in NAMES:
    for n in range(1, 401):
        w, b = micstats.max_possible_for_within(n, p), micstats.min_definite_for_above(n, p)
        assert (-1 if w is None else w, n + 1 if b is None else b) == (W(n, p), B(n, p)), (n, p)

# ---- (1) isolates needed
sizes = np.arange(1, N_MAX + 1)
SHARES = {0.9: (0, 1, 2, 3, 4, 5, 6, 7, 14, 15, 16, 18, 20, 25, 30), 0.95: (0, 1, 2, 3, 4, 7, 8, 10, 12, 15, 20, 25, 30),
          0.99: (0, 0.1, 0.2, 0.3, 0.5, 2, 2.5, 3, 5)}
rows = []
for p, name in NAMES.items():
    w = np.array([W(int(n), p) for n in sizes])
    b = np.array([B(int(n), p) for n in sizes])
    for share in SHARES[p]:
        th = share / 100
        side = 'within' if th <= 1 - p else 'above'
        pr = np.where(w >= 0, binom.cdf(w, sizes, th), 0.0) if side == 'within' else binom.sf(b - 1, sizes, th)
        for target in (80, 90):
            short = np.nonzero(pr < target / 100 - 1e-12)[0]
            need = 1 if len(short) == 0 else int(sizes[short[-1]]) + 1
            rows.append(dict(percentile=name, share_above_U_pct=share, side=side, probability_pct=target,
                             isolates=need if need <= N_MAX else None))
T = pd.DataFrame(rows).astype({'isolates': 'Int64'})
T.to_csv(O + 'planning_isolates.csv', index=False, lineterminator='\n')


# ---- (2) more isolates for an unresolved group
def chances(n, a, m, N, p):
    """Probabilities of the decisions within and above with N isolates in total (added readings are never unclear)."""
    k, w, b = N - n, W(N, p), B(N, p)
    within = betabinom.cdf(w - a - m, k, a + m + 0.5, n - a - m + 0.5) if w >= a + m else 0.0
    above = betabinom.cdf(k - (b - a), k, n - a + 0.5, a + 0.5)  # the upper tail as a sum; SciPy's sf is 1 - cdf
    return float(within), float(above)


rows = []
for n in (20, 30, 36, 50, 100, 150, 200, 300, 500):
    for a in range(max(W(n, 0.9) + 1, 0), B(n, 0.9)):
        for f in (2, 3, 5):
            within, above = chances(n, a, 0, f * n, 0.9)
            rows.append(dict(n=n, A=a, total=f * n, within_pct=100 * within, above_pct=100 * above,
                             unresolved_pct=100 * (1 - within - above)))
E = pd.DataFrame(rows)
E.to_csv(O + 'planning_more_isolates.csv', index=False, lineterminator='\n', float_format='%.10g')

# ---- (3) comparison with the observed groups
D = pd.read_csv('./data/narms_strata_audit.csv')
C = pd.read_csv(O + 'cryptic_audit.csv')
C = C[(C.variant == 'primary') & (C.p == 0.9)]
EDGES = (0, 0.1, 0.25, 0.5, 0.75, 1)
calibration = []
for prog, g in (('NARMS', D), ('CRyPTIC', C)):
    g = g[g.n >= 100]
    th = ((g.A + g.M) / g.n).to_numpy()
    r = []
    for n in (50, 100, 170):
        for f in (2, 3, 5):
            N = f * n
            for a in range(W(n, 0.9) + 1, B(n, 0.9)):
                first = binom.pmf(a, n, th)
                within, above = chances(n, a, 0, N, 0.9)
                true = binom.cdf(W(N, 0.9) - a, N - n, th) + binom.sf(B(N, 0.9) - 1 - a, N - n, th)
                r.append((within + above, first.sum(), (first * true).sum()))
    r = np.array(r)
    for lo, hi in zip(EDGES, EDGES[1:]):
        k = (r[:, 0] > lo if lo else r[:, 0] >= 0) & (r[:, 0] <= hi)
        calibration.append(dict(programme=prog, populations=len(th), chance_from_pct=100 * lo, chance_to_pct=100 * hi,
                                calculated_pct=100 * (r[k, 0] * r[k, 1]).sum() / r[k, 1].sum(),
                                observed_pct=100 * r[k, 2].sum() / r[k, 1].sum()))

# ---- (4) error of a second decision on the same group
th = 0.10
two = []
for n in range(1, 501):
    total = np.arange(n + 1, max(180, 5 * n) + 1)
    a = np.arange(n + 1)
    first = binom.pmf(a, n, th)
    w, b = W(n, 0.9), B(n, 0.9)
    un = np.arange(w + 1, b)
    wN = np.array([W(int(N), 0.9) for N in total])
    bN = np.array([B(int(N), 0.9) for N in total])
    e = {'within': (first[:w + 1].sum(), np.array([binom.cdf(wN - x, total - n, th) for x in un])),
         'above': (first[b:].sum(), np.array([binom.sf(bN - 1 - x, total - n, th) for x in un]))}
    for side, (now, later) in e.items():
        two.append(dict(n=n, side=side, fixed=now + (first[un][:, None] * later).sum(0).max(),
                        chosen=now + (first[un] * later.max(1)).sum()))
two = pd.DataFrame(two)
small = two.n < 36
R = {'needed': T.astype(object).where(T.notna(), None).to_dict(orient='records'), 'more': E.to_dict(orient='records'),
     'calibration': calibration,
     'calibration_largest_difference_points': max(abs(c['calculated_pct'] - c['observed_pct']) for c in calibration),
     'two_rounds_pct': {f'{k} {side} {how}': 100 * float(two[s & (two.side == side)][how].max())
                        for k, s in (('n below 36,', small), ('n from 36,', ~small)) for side in ('within', 'above')
                        for how in ('fixed', 'chosen')}}
json.dump(R, open(O + 'planning.json', 'w', encoding='utf-8', newline='\n'), indent=1)
print(T.pivot(index=['percentile', 'share_above_U_pct'], columns='probability_pct', values='isolates').to_string())
print(E[E.n == 100].round(1).to_string(index=False))
print(pd.DataFrame(calibration).round(1).to_string(index=False))
print(json.dumps(R['two_rounds_pct'], indent=1), R['calibration_largest_difference_points'])
