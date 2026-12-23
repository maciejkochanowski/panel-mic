"""Side of U: how often the sample percentile and the counting rule place MIC90 on the wrong side of U (S3 Table).

Each group with no unclear readings (M = 0) is taken as a population whose share above U is its observed share,
theta = A / n_group. Its MIC90 lies at or below U when 10 A <= n_group (integer comparison) and above U otherwise. For a
new sample of n isolates from that population (n = 36, 100, 170, 300; binomial, so n can exceed n_group), the number above
U is X ~ Bin(n, theta). The sample MIC90 (rank ceil(0.9 n), the sign > kept) lies at or below U when X <= floor(n / 10).
The rule places MIC90 within the panel when X <= W(n) and above it when X >= B(n) (Panel-MIC thresholds, alpha 0.025 per
tail), and gives no decision otherwise. Per group:

    MIC90 at or below U:  sample percentile wrong P(X > floor(n/10)), rule wrong P(X >= B), no decision P(W < X < B)
    MIC90 above U:        sample percentile wrong P(X <= floor(n/10)), rule wrong P(X <= W), no decision P(W < X < B)

The table gives the mean over the groups of a programme (equal weights), in per cent, the share of samples the rule
decided correctly (100 minus the rule's errors and no decisions) and the rule's error among decided samples (mean error
divided by mean probability of a decision). The sensitivity rows keep n = 170 and leave out groups with fewer than 36 or
170 isolates. Every tail sum is checked against a direct sum of binomial probabilities over X = 0 .. n.

Groups: NARMS strata (data/narms_strata_audit.csv), CRyPTIC units (work/hp/out/cryptic_audit.csv, primary counting) and
the Spanish rounds (data/spain_histograms.csv, U by round as in prelim.py). Writes work/hp/out/side_of_u.csv and .json.
"""
import json
import sys

import numpy as np
import pandas as pd
from scipy.stats import binom

sys.path.insert(0, './work')
from rule import max_possible_for_within, min_definite_for_above, PANEL_MIC_VERSION  # noqa: E402

O = './work/hp/out/'
NS = (36, 100, 170, 300)
U_OLD = dict(CIP=16, ERY=128, GEN=16, NAL=64, STR=16, TET=64)
U_NEW = dict(CIP=32, ERY=512, GEN=16, TET=64, CHL=64, ETP=4)

N = pd.read_csv('./data/narms_strata_audit.csv')
C = pd.read_csv(O + 'cryptic_audit.csv')
C = C[(C.variant == 'primary') & (C.p == 0.9)]
S = pd.read_csv('./data/spain_histograms.csv')
srows = []
for (sp, yr, dr), g in S.groupby(['species', 'year', 'drug']):
    U = (U_OLD if yr < 2022 else U_NEW)[dr]
    A = int(g[((g.sign == '>') & (g.mic >= U)) | ((g.sign != '>') & (g.mic > U))]['count'].sum())
    M = int(g[(g.sign == '>') & (g.mic < U)]['count'].sum())
    srows.append((int(g.n.iloc[0]), A, M))
G = {'NARMS': list(zip(N.n, N.A, N.M)), 'CRyPTIC': list(zip(C.n, C.A, C.M)), 'Spain': srows}


def per_group(rows, n):
    w, b, m = max_possible_for_within(n, .9), min_definite_for_above(n, .9), n // 10
    w = -1 if w is None else w
    out = []
    for ng, a, _ in rows:
        th = a / ng
        below = 10 * a <= ng
        pmf = binom.pmf(np.arange(n + 1), n, th)
        q_wrong = binom.sf(m, n, th) if below else binom.cdf(m, n, th)
        r_wrong = binom.sf(b - 1, n, th) if below else binom.cdf(w, n, th)
        none = binom.cdf(b - 1, n, th) - binom.cdf(w, n, th)
        direct = (pmf[m + 1:].sum() if below else pmf[:m + 1].sum(), pmf[b:].sum() if below else pmf[:w + 1].sum(), pmf[w + 1:b].sum())
        assert np.allclose((q_wrong, r_wrong, none), direct, rtol=1e-9, atol=1e-12), (ng, a, n)
        out.append((q_wrong, r_wrong, none))
    return np.array(out), dict(W=int(w), B=int(b), sample_max=int(m))


rows, thresholds = [], {}
for prog, gr in G.items():
    gr = [r for r in gr if r[2] == 0]
    for n in NS:
        res, thresholds[str(n)] = per_group(gr, n)
        rows.append((prog, n, 1, len(gr), *res.mean(axis=0)))
    for lo in (36, 170):
        sub = [r for r in gr if r[0] >= lo]
        res, _ = per_group(sub, 170)
        rows.append((prog, 170, lo, len(sub), *res.mean(axis=0)))
T = pd.DataFrame(rows, columns=['programme', 'n', 'min_group_n', 'groups', 'sample_wrong', 'rule_wrong', 'no_decision'])
for c in ('sample_wrong', 'rule_wrong', 'no_decision'):
    T[c] = 100 * T[c]
T['rule_right'] = 100 - T.rule_wrong - T.no_decision
T['rule_wrong_if_decided'] = 100 * T.rule_wrong / (100 - T.no_decision)
T.to_csv(O + 'side_of_u.csv', index=False, lineterminator='\n', float_format='%.12g')
R = dict(panel_mic_version=PANEL_MIC_VERSION, thresholds_mic90=thresholds,
         groups_with_M=dict(NARMS=int((N.M > 0).sum()), CRyPTIC=int((C.M > 0).sum()), Spain=sum(r[2] > 0 for r in srows)),
         boundary_groups=dict(NARMS=int((10 * N.A == N.n).sum()), CRyPTIC=int((10 * C.A == C.n).sum()),
                              Spain=sum(10 * r[1] == r[0] for r in srows)),
         table=json.loads(T.to_json(orient='records')))
json.dump(R, open(O + 'side_of_u.json', 'w', encoding='utf-8', newline='\n'), indent=1)
pd.set_option('display.width', 200)
print(T.round(3).to_string(index=False))
