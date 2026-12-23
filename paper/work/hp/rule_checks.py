"""The statements of S1 Appendix about the rule, computed and checked.

The top-well rule at a concentration c, for a population percentile p and an error alpha in each tail, is
    within   when P(X <= A + M) <= alpha for X ~ Binomial(n, 1 - p),
    above    when A > 0 and P(X >= A) < alpha,
and unresolved otherwise (docs/METHOD.md of the package). This script derives from those two conditions, and
checks exhaustively, the statements that S1 Appendix makes:

1. the threshold pair W(n), the largest A + M that still decides within, and B(n), the smallest A that decides
   above, and their agreement with the Clopper-Pearson limits;
2. the fewest isolates, ceil(ln alpha / ln p), by brute force;
3. the equivalence with the distribution-free interval for a percentile (Thompson 1936): within exactly when
   X(H) <= c and above exactly when X(L) > c;
4. the three properties fixed by arithmetic, for n = 1 to 1,000;
5. the rule of thumb A + M <= n(1-p) - k sqrt(n) and A >= n(1-p) + k sqrt(n) + 1, with the smallest k that is
   never less strict than the exact rule, for MIC90, P95 and P99, and the same constants with n and the counts
   divided by the design effect;
6. the design effect: continuity at D = 1, monotonicity, and that raising D can only make a decision unresolved;
7. Hoeffding's statement used in the text: among cluster configurations with the same weighted mean, the lower
   tail of the pooled count is largest when the clusters are homogeneous;
8. the error budget that the discreteness of the counts leaves unspent.

Reads nothing but the Panel-MIC package it checks against. Writes work/hp/out/rule_checks.json.
"""
import itertools
import json
import math

import numpy as np
from scipy.stats import beta, binom

import panel_mic
from panel_mic import Reference, certify

NMAX = 1000
PS = (0.90, 0.95, 0.99)
ALPHAS = (0.025, 0.05)
NAME = {0.90: 'MIC90', 0.95: 'P95', 0.99: 'P99'}
R = {'panel_mic_version': panel_mic.__version__, 'n_max': NMAX,
     'percentiles': {NAME[p]: p for p in PS}, 'alphas': list(ALPHAS)}


def thresholds(n, p, alpha):
    """W(n), the largest A + M that decides within, and B(n), the smallest A that decides above (n + 1 if none)."""
    k = np.arange(n + 1)
    within = binom.cdf(k, n, 1 - p) <= alpha
    W = int(k[within].max()) if within.any() else -1
    above = binom.sf(k - 1, n, 1 - p) < alpha
    above[0] = False                                   # A = 0 never decides above
    B = int(k[above].min()) if above.any() else n + 1
    return W, B


# ---------------------------------------------------------------- 1 and 2: thresholds and the fewest isolates
TH = {(p, a): [thresholds(n, p, a) for n in range(NMAX + 1)] for p in PS for a in ALPHAS}
R['n_min'] = {}
for p in PS:
    for a in ALPHAS:
        brute = next(n for n in range(1, NMAX + 1) if TH[(p, a)][n][0] >= 0)
        closed = math.ceil(math.log(a) / math.log(p))
        assert brute == closed, (p, a, brute, closed)
        R['n_min'][f'{NAME[p]} alpha={a}'] = brute
assert [R['n_min'][f'{NAME[p]} alpha=0.025'] for p in PS] == [36, 72, 368]
assert [R['n_min'][f'{NAME[p]} alpha=0.05'] for p in PS] == [29, 59, 299]

# ---------------------------------------------------------------- Clopper-Pearson form of the same thresholds
cp_bad = 0
for p in PS:
    for a in ALPHAS:
        for n in range(1, NMAX + 1):
            W, B = TH[(p, a)][n]
            if 0 <= W < n:
                up = 1.0 if W == n else beta.ppf(1 - a, W + 1, n - W)
                nxt = 1.0 if W + 1 == n else beta.ppf(1 - a, W + 2, n - W - 1)
                cp_bad += int(not (up <= 1 - p < nxt))
            if 1 <= B <= n:
                lo = beta.ppf(a, B, n - B + 1)
                prv = 0.0 if B == 1 else beta.ppf(a, B - 1, n - B + 2)
                cp_bad += int(not (lo > 1 - p >= prv))
R['clopper_pearson_mismatches'] = cp_bad

# ---------------------------------------------------------------- 3: the distribution-free interval
iv_bad = 0
iv_examples = []
for p in PS:
    for a in ALPHAS:
        for n in range(1, NMAX + 1):
            W, B = TH[(p, a)][n]
            H = int(binom.ppf(1 - a, n, p)) + 1
            L = int(binom.ppf(a, n, p))
            if (n - H) != W or (n - L + 1) != B:
                iv_bad += 1
                if len(iv_examples) < 12:
                    iv_examples.append(dict(p=p, alpha=a, n=n, W=W, B=B, H=H, L=L))
R['interval_mismatches'] = iv_bad
R['interval_examples'] = iv_examples
R['interval_cases'] = len(PS) * len(ALPHAS) * NMAX * 2

# ---------------------------------------------------------------- 4: the three properties fixed by arithmetic
viol = {'upper limit not monotone': 0, 'lower limit not monotone': 0, 'zero count decides below the minimum': 0,
        'zero count fails at the minimum': 0}
for a in ALPHAS:
    for n in range(1, NMAX + 1):
        x = np.arange(n + 1)
        up = np.where(x == n, 1.0, beta.ppf(1 - a, x + 1, n - x))
        lo = np.where(x == 0, 0.0, beta.ppf(a, np.maximum(x, 1), n - x + 1))
        viol['upper limit not monotone'] += int((np.diff(up) < 0).sum())
        viol['lower limit not monotone'] += int((np.diff(lo) < 0).sum())
        for p in PS:
            nmin = R['n_min'][f'{NAME[p]} alpha={a}']
            if n < nmin:
                viol['zero count decides below the minimum'] += int(up[0] <= 1 - p)
            else:
                viol['zero count fails at the minimum'] += int(up[0] > 1 - p)
R['arithmetic_violations'] = viol
R['arithmetic_cases'] = len(ALPHAS) * sum(2 * n + len(PS) for n in range(1, NMAX + 1))

# ---------------------------------------------------------------- 5: the rule of thumb
def thumb_k(p, a, grid=np.arange(0.05, 3.001, 0.05)):
    """Smallest k on the grid for which the rule of thumb is never less strict than the exact rule."""
    ns = np.arange(1, NMAX + 1)
    W = np.array([TH[(p, a)][n][0] for n in ns], dtype=float)
    B = np.array([TH[(p, a)][n][1] for n in ns], dtype=float)
    for k in grid:
        tw = np.floor(ns * (1 - p) - k * np.sqrt(ns))
        tb = np.ceil(ns * (1 - p) + k * np.sqrt(ns) + 1)
        if np.all(tw <= W) and np.all(tb >= B):
            return float(round(k, 2))
    return None


def thumb_less_strict(p, a, D, k):
    """Counts (n = 1 to NMAX) at which the rule of thumb on n / D and the counts / D (within) or on n / D' and A / D'
    (above) decides but the exact limits for these effective numbers do not."""
    Dp = 1 + 1.2 * (D - 1)
    bad = 0
    for n in range(1, NMAX + 1):
        x = np.arange(n + 1)
        up = np.where(x == n, 1.0, beta.ppf(1 - a, x / D + 1, np.maximum(n - x, 1e-9) / D))
        lo = np.where(x == 0, 0.0, beta.ppf(a, np.maximum(x, 1) / Dp, (n - x) / Dp + 1))
        tw = x / D <= n / D * (1 - p) - k * math.sqrt(n / D)
        tb = x / Dp >= n / Dp * (1 - p) + k * math.sqrt(n / Dp) + 1
        bad += int((tw & (up > 1 - p)).sum() + (tb & (lo <= 1 - p)).sum())
    return bad


R['thumb_k'] = {f'{NAME[p]} alpha={a}': thumb_k(p, a) for p in PS for a in ALPHAS}
assert R['thumb_k']['MIC90 alpha=0.025'] <= 0.6, R['thumb_k']
R['thumb_less_strict_with_design_effect'] = {f'{NAME[p]} D={D}': thumb_less_strict(p, 0.025, D, R['thumb_k'][f'{NAME[p]} alpha=0.025'])
                                             for p in PS for D in (1.5, 2.0, 3.0, 4.0)}
assert not any(R['thumb_less_strict_with_design_effect'].values())

# how much the rule of thumb gives away, at the default setting
cost = {}
for p in PS:
    W = np.array([TH[(p, 0.025)][n][0] for n in range(1, NMAX + 1)], dtype=float)
    B = np.array([TH[(p, 0.025)][n][1] for n in range(1, NMAX + 1)], dtype=float)
    ns = np.arange(1, NMAX + 1)
    k = R['thumb_k'][f'{NAME[p]} alpha=0.025']
    tw = np.floor(ns * (1 - p) - k * np.sqrt(ns))
    tb = np.ceil(ns * (1 - p) + k * np.sqrt(ns) + 1)
    cost[NAME[p]] = dict(within_same=int((tw == W).sum()), within_stricter=int((tw < W).sum()),
                         above_same=int((tb == B).sum()), above_stricter=int((tb > B).sum()),
                         max_gap_within=int((W - tw).max()), max_gap_above=int((tb - B).max()))
R['thumb_cost'] = cost

# ---------------------------------------------------------------- 6: the design effect
def dec_D(n, A, M, p, a, D):
    """within, above or unresolved under a design effect D, by the corrected conditions of docs/METHOD.md."""
    Dp = 1 + 1.2 * (D - 1)
    if beta.cdf(1 - p, (A + M) / D + 1, max(n - A - M, 1e-12) / D) >= 1 - a:
        return 'within'
    if A > 0 and beta.cdf(1 - p, A / Dp, (n - A) / Dp + 1) < a:
        return 'above'
    return 'unresolved'


rev = flip = 0
for n in (40, 60, 100, 170, 300, 500):
    for A in range(0, n + 1, max(1, n // 12)):
        for M in (0, 1, 3):
            if A + M > n:
                continue
            seq = [dec_D(n, A, M, 0.90, 0.025, D) for D in (1.0, 1.25, 1.5, 2.0, 3.0, 5.0)]
            for d0, d1 in zip(seq, seq[1:]):
                if d0 != d1:
                    rev += int(d1 != 'unresolved')          # may only become unresolved
                    flip += int({d0, d1} == {'within', 'above'})
R['design_effect'] = dict(reversals=rev, within_above_flips=flip,
                          d_prime_at_100=round(1 + 1.2 * 99, 1),
                          continuous_at_1=all(dec_D(n, A, 0, 0.90, 0.025, 1.0) ==
                                              ('within' if A <= TH[(0.90, 0.025)][n][0] else
                                               'above' if A >= TH[(0.90, 0.025)][n][1] else 'unresolved')
                                              for n in (40, 100, 170, 500) for A in range(0, 40)))
assert R['design_effect']['continuous_at_1'] and flip == 0 and rev == 0

# ---------------------------------------------------------------- 7: Hoeffding, clusters with the same mean
def pb_tail(sizes, thetas, k):
    """P(X <= k) for X the pooled count of independent clusters, by exact convolution."""
    d = np.array([1.0])
    for m, th in zip(sizes, thetas):
        d = np.convolve(d, binom.pmf(np.arange(m + 1), m, th))
    return float(d[:k + 1].sum())


structures, hoef_bad, hoef_cases, near, near_excess = [], 0, 0, 0, 0
for sizes in ([10] * 4, [20] * 3, [5, 10, 20], [2, 4, 8, 16], [30, 15, 10, 5], [25, 25], [40, 40, 40],
              [100, 50, 20, 10]):
    n = sum(sizes)
    for tbar in (0.02, 0.05, 0.10, 0.15, 0.20):
        for spread in (0.25, 0.5, 0.9):
            base = np.linspace(tbar * (1 - spread), tbar * (1 + spread), len(sizes))
            thetas = base * (tbar * n / float(np.dot(sizes, base)))     # keep the weighted mean
            if thetas.max() > 1:
                continue
            structures.append((tuple(sizes), tbar, spread))
            dh = np.array([1.0])
            for m, th in zip(sizes, thetas):
                dh = np.convolve(dh, binom.pmf(np.arange(m + 1), m, th))
            d0 = binom.pmf(np.arange(n + 1), n, tbar)
            mu = n * tbar
            for k in range(n + 1):
                if k <= mu - 1:                                          # lower tail, Hoeffding (1956), Theorem 4
                    hoef_cases += 1
                    hoef_bad += int(dh[:k + 1].sum() > d0[:k + 1].sum() + 1e-12)
                elif k >= mu + 1:                                        # upper tail, by symmetry
                    hoef_cases += 1
                    hoef_bad += int(dh[k:].sum() > d0[k:].sum() + 1e-12)
                else:
                    near += 1
                    near_excess += int(dh[:k + 1].sum() > d0[:k + 1].sum() + 1e-12)
# every threshold of the rule lies in the range where the theorem holds
outside = []
for p in PS:
    for a in ALPHAS:
        for n in range(1, NMAX + 1):
            W, B = TH[(p, a)][n]
            if W >= 0 and W > n * (1 - p) - 1:
                outside.append(('within', p, a, n))
            if B <= n and B < n * (1 - p) + 1:
                outside.append(('above', p, a, n))
assert all(side == 'above' and p == 0.99 for side, p, _, _ in outside)      # the only exception, kept in the text
R['hoeffding'] = dict(structures=len(structures), cases=hoef_cases, violations=hoef_bad,
                      near_mean_cases=near, near_mean_heterogeneous_larger=near_excess,
                      thresholds_checked=len(PS) * len(ALPHAS) * NMAX * 2,
                      thresholds_outside_range=len(outside),
                      exception=dict(side='above', percentile='P99',
                                     n_max=max(n for *_, n in outside) if outside else 0))

# ---------------------------------------------------------------- 8: the unspent error budget
spent = []
for p in PS:
    W = np.array([TH[(p, 0.025)][n][0] for n in range(1, NMAX + 1)])
    ok = W >= 0
    ns = np.arange(1, NMAX + 1)[ok]
    e = binom.cdf(W[ok], ns, 1 - p)
    spent.append((NAME[p], float(e.max()), float(e.mean()), int(ns[e.argmax()]), int(ns[0])))
R['error_budget'] = {nm: dict(largest_spent=mx, mean_spent=mn, n_at_largest=nl, n_from=n0, alpha=0.025)
                     for nm, mx, mn, nl, n0 in spent}

# ---------------------------------------------------------------- the package agrees with these thresholds
pkg_bad = 0
pkg_examples = []
for p in PS:
    for n in (36, 50, 72, 100, 170, 368, 500):
        W, B = TH[(p, 0.025)][n]
        for A, M in ((max(W, 0), 0), (max(W, 0) + 1, 0), (min(B, n), 0), (max(B - 1, 0), 0)):
            if A > n:
                continue
            rows = [dict(lower=None, upper=1.0, count=n - A - M), dict(lower=1.0, upper=None, count=A)]
            c = certify(Reference.from_intervals([r for r in rows if r['count'] > 0], iid=True), 1.0, p, alpha=0.025)
            want = 'within the panel' if A + M <= W else 'above the panel' if A >= B else 'unresolved'
            if c['decision'] != want:
                pkg_bad += 1
                if len(pkg_examples) < 12:
                    pkg_examples.append(dict(p=p, n=n, A=A, M=M, W=W, B=B, got=c['decision'], want=want))
R['package_mismatches'] = pkg_bad
R['package_examples'] = pkg_examples
with open('./work/hp/out/rule_checks.json', 'w', encoding='utf-8', newline='\n') as fh:
    json.dump(R, fh, indent=1)
    fh.write('\n')
print(json.dumps(R, indent=1))
print('CHECKS package', pkg_bad, '| clopper', cp_bad, '| interval', iv_bad,
      '| arithmetic', sum(viol.values()), '| hoeffding', hoef_bad)
assert pkg_bad == 0 and cp_bad == 0 and iv_bad == 0 and sum(viol.values()) == 0 and hoef_bad == 0, R
