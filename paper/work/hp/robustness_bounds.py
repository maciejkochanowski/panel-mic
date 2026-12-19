"""Bounds that do not depend on the estimated clustering, and intervals for the frequencies of the main findings.

1. Critical design effect of every MIC90 decision: the largest design effect D at which a 'within' or 'above'
   decision still holds (same computation as results.dec): 'within' from n and A + M divided by D, 'above' from n
   and A divided by D_above = 1 + 1.2 (D - 1), as in Panel-MIC.
2. Property check: the upper limit (n and the count divided by D) never decreases and the lower limit (n and the
   count divided by D_above) never increases as D grows, and the limits always enclose the observed proportion.
   Hence a decision can only become unresolved, never move between 'within' and 'above'.
   Checked for n = 1 to 1,000, every count, and for every group of the three programmes.
3. NARMS frequencies with 95% intervals from resampling drug-organism combinations (100,000 resamples), and the
   number of drug-organism combinations in which each finding occurs (all programmes).
"""
import json
import math

import numpy as np
import pandas as pd
from scipy.stats import beta

O = './work/hp/out/'
P90, ALPHA = 0.9, 0.025
DEFFS = np.array([1, 1.05, 1.2, 1.5, 1.65, 2, 2.5, 3, 3.69, 4.22, 5, 7, 10, 20, 50])
ABOVE_SLOPE = 1.2   # D_above = 1 + 1.2 (D - 1), the design effect of the 'above' side (Panel-MIC 3.0.0)
DEFFS_ABOVE = 1.0 + ABOVE_SLOPE * (DEFFS - 1.0)


def dec(A, M, n, p=P90, a=ALPHA, deff=1.0):
    da = 1.0 + ABOVE_SLOPE * (deff - 1.0)                # D_above
    ne, x = n / deff, (A + M) / deff                     # 'within' side
    na, xa = n / da, A / da                              # 'above' side
    up = 1.0 if x >= ne else beta.ppf(1 - a, x + 1, ne - x)
    lo = 0.0 if xa <= 0 else beta.ppf(a, xa, na - xa + 1)
    return 'within' if up <= 1 - p else ('above' if lo > 1 - p else 'unresolved')


def critical(A, M, n):
    d0 = dec(A, M, n)
    if d0 == 'unresolved':
        return d0, np.nan
    lo, hi = 1.0, 2.0
    while dec(A, M, n, deff=hi) == d0 and hi < 1e6:
        lo, hi = hi, hi * 2
    for _ in range(60):
        mid = (lo + hi) / 2
        if dec(A, M, n, deff=mid) == d0:
            lo = mid
        else:
            hi = mid
    return d0, lo


# ---- groups of the three programmes
N = pd.read_csv('./data/narms_strata_audit.csv')
S = pd.read_csv('./data/spain_histograms.csv')
Sg = S.groupby(['species', 'year', 'drug']).apply(
    lambda g: pd.Series(dict(n=int(g.n.iloc[0]), A=int(g.loc[g.sign == '>', 'count'].sum()), M=0))).reset_index()
C = pd.read_csv(O + 'cryptic_audit.csv')
C = C[(C.variant == 'primary') & (C.p == P90)].reset_index(drop=True)
G = pd.concat([
    pd.DataFrame(dict(programme='NARMS', organism=N.taxon, drug=N.drug, group=N.SOURCE + '|' + N.YEAR.astype(str) + '|' + N.PLATE,
                      isolate_set=N.taxon + '|' + N.SOURCE + '|' + N.YEAR.astype(str), n=N.n, A=N.A, M=N.M)),
    pd.DataFrame(dict(programme='Spain', organism='C. ' + Sg.species, drug=Sg.drug, group=Sg.year.astype(str),
                      isolate_set='C. ' + Sg.species + '|' + Sg.year.astype(str), n=Sg.n, A=Sg.A, M=Sg.M)),
    pd.DataFrame(dict(programme='CRyPTIC', organism='M. tuberculosis', drug=C.drug, group=C.site + '|' + C.plate,
                      isolate_set=C.site + '|' + C.plate, n=C.n, A=C.A, M=C.M)),
], ignore_index=True)
assert len(G) == 5973          # 5,731 NARMS strata, 34 Spanish groups, 208 CRyPTIC units
r = [critical(int(a), int(m), int(n)) for a, m, n in zip(G.A, G.M, G.n)]
G['MIC90'] = [x[0] for x in r]
G['critical_design_effect'] = [x[1] for x in r]
G['sample_within'] = (G.A + G.M) <= G.n - np.ceil(G.n * P90 - 1e-12).astype(int)
G['not_within'] = G.MIC90 != 'within'
G['not_confirmed'] = G.sample_within & G.not_within
G['combination'] = G.organism + ' ' + G.drug
G.drop(columns=['isolate_set']).to_csv(O + 'critical_deff_groups.csv', index=False, lineterminator='\n')

DE = json.load(open(O + 'design_effect.json', encoding='utf-8'))
dmax = DE['estimate']['deff_max']
R = {'critical': {}}
for prog, g in G.groupby('programme'):
    o = {}
    for k in ('within', 'above'):
        c = g.loc[g.MIC90 == k, 'critical_design_effect']
        o[k] = dict(decisions=int(len(c)), median=float(c.median()), q25=float(c.quantile(0.25)),
                    above_narms_max=int((c > dmax).sum()), above_narms_max_pct=float(100 * (c > dmax).mean()))
    R['critical'][prog] = o
R['narms_deff_max'] = dmax

# ---- property check
viol = dict(upper_decreases=0, lower_increases=0, limit_wrong_side=0, cases=0)
for n in range(1, 1001):
    x = np.arange(0, n + 1)[:, None]
    ne, xe = n / DEFFS[None, :], x / DEFFS[None, :]                    # 'within' side: D
    na, xa = n / DEFFS_ABOVE[None, :], x / DEFFS_ABOVE[None, :]        # 'above' side: D_above
    up = np.where(xe >= ne, 1.0, beta.ppf(1 - ALPHA, xe + 1, np.maximum(ne - xe, 1e-300)))
    lo = np.where(xa <= 0, 0.0, beta.ppf(ALPHA, np.maximum(xa, 1e-300), na - xa + 1))
    viol['cases'] += int(up.size)
    viol['upper_decreases'] += int((np.diff(up, axis=1) < -1e-12).sum())
    viol['lower_increases'] += int((np.diff(lo, axis=1) > 1e-12).sum())
    viol['limit_wrong_side'] += int((up < x / n - 1e-12).sum() + (lo > x / n + 1e-12).sum())
grp = dict(groups=len(G), reversals=0, regained=0)
for a, m, n in zip(G.A, G.M, G.n):
    s = [dec(int(a), int(m), int(n), deff=d) for d in DEFFS]
    grp['reversals'] += int('within' in s and 'above' in s)
    grp['regained'] += int(any(s[j] == 'unresolved' and s[j + 1] != 'unresolved' for j in range(len(s) - 1)))
R['property_check'] = dict(grid=viol, groups=grp, design_effects=[float(d) for d in DEFFS], above_slope=ABOVE_SLOPE, n_max=1000)
assert sum(v for k, v in viol.items() if k != 'cases') == 0 and grp['reversals'] == 0 and grp['regained'] == 0

# ---- frequencies: combinations and resampling
comb = {}
for prog, g in G.groupby('programme'):
    a = g.groupby('combination').agg(groups=('n', 'size'), nw=('not_within', 'sum'), sw=('sample_within', 'sum'), nc=('not_confirmed', 'sum'))
    comb[prog] = dict(combinations=int(len(a)), with_not_within=int((a.nw > 0).sum()), with_not_confirmed=int((a.nc > 0).sum()),
                      with_sample_within=int((a.sw > 0).sum()))
R['combinations'] = comb


def boot(g, unit, seed=20261202, B=100000, chunk=10000):
    a = g.groupby(unit).agg(groups=('n', 'size'), nw=('not_within', 'sum'), sw=('sample_within', 'sum'), nc=('not_confirmed', 'sum')).to_numpy(float)
    rng = np.random.default_rng(seed)
    out = np.empty((B, 2))
    for b in range(0, B, chunk):
        s = a[rng.integers(0, len(a), (chunk, len(a)))].sum(1)
        out[b:b + chunk, 0], out[b:b + chunk, 1] = 100 * s[:, 1] / s[:, 0], 100 * s[:, 3] / s[:, 2]
    tot = a.sum(0)
    return dict(units=int(len(a)), resamples=B,
                not_within=dict(pct=float(100 * tot[1] / tot[0]), lo=float(np.percentile(out[:, 0], 2.5)), hi=float(np.percentile(out[:, 0], 97.5))),
                not_confirmed=dict(pct=float(100 * tot[3] / tot[2]), lo=float(np.percentile(out[:, 1], 2.5)), hi=float(np.percentile(out[:, 1], 97.5))))


gn = G[G.programme == 'NARMS']
R['narms_intervals'] = dict(by_combination=boot(gn, 'combination'), by_isolate_set=boot(gn.assign(isolate_set=N.taxon + '|' + N.SOURCE + '|' + N.YEAR.astype(str)), 'isolate_set'))
json.dump(R, open(O + 'robustness_bounds.json', 'w', encoding='utf-8', newline='\n'), indent=1)
print(json.dumps(R, indent=1))
