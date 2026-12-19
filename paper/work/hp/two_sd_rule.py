"""A rule that needs no table: two standard deviations around the expected count, checked against Panel-MIC (S1 Appendix).

For the percentile 100p (q = 1 - p), n isolates and design effect D (D = 1 for independent isolates), the rule places
the percentile within the panel when A + M <= floor(q n - 2 sqrt(q (1 - q) n D)) and above it when
A >= ceil(q n + 2 sqrt(q (1 - q) n D_above) + D_above), with D_above = 1 + 1.2 (D - 1) as in Panel-MIC; for MIC90 and D = 1
the first is A + M <= n/10 - 0.6 sqrt(n). A rule is more lenient than Panel-MIC where it gives a decision that Panel-MIC
does not give: a larger within threshold or a smaller above threshold.

Checks, each against the thresholds of Panel-MIC (wording._W, wording._B, alpha 0.025 per tail):
 1. D = 1, every n from 1 to 10,000, MIC90, P95 and P99: thresholds of the package and of the rule (the table for
    n <= 1,000 is written to work/hp/out/two_sd_rule.csv);
 2. D > 1: every n from 1 to 5,000 at D = 1.05 to 10 in steps of 0.05 and at 1.65, 4.22, 4.35 and 7.169, and 300,000
    random pairs (n from 1 to 5,000, D from 1.0001 to 10; seed 20261214). The conditions of the package are evaluated
    with the regularized incomplete beta function as in wording.py (scipy.special.betainc), vectorized; on 1,500 of the
    random pairs these vectorized conditions are compared with wording._W and wording._B themselves;
 3. every group of the paper (NARMS strata, CRyPTIC units with primary counting, Spanish rounds): decision of the rule
    against the decision of Panel-MIC (wording.count_decision) for MIC90, P95 and P99.
Writes work/hp/out/two_sd_rule.csv and two_sd_rule.json; stops if the rule is ever more lenient than Panel-MIC.
"""
import json
import math
import sys

import numpy as np
import pandas as pd
from scipy.special import betainc

sys.path.insert(0, './work')
from rule import PANEL_MIC_VERSION  # noqa: E402,F401  (checks the Panel-MIC version)
from panel_mic import wording as w  # noqa: E402

AL = 0.025
PS = (0.90, 0.95, 0.99)
O = './work/hp/out/'
U_OLD = dict(CIP=16, ERY=128, GEN=16, NAL=64, STR=16, TET=64)
U_NEW = dict(CIP=32, ERY=512, GEN=16, TET=64, CHL=64, ETP=4)


def W_rule(n, q, D=1.0):
    return np.maximum(np.floor(q * n - 2 * np.sqrt(q * (1 - q) * n * D) + 1e-9), -1)


def B_rule(n, q, Da=1.0):
    return np.ceil(q * n + 2 * np.sqrt(q * (1 - q) * n * Da) + Da - 1e-9)


R = dict(panel_mic_version=PANEL_MIC_VERSION, coefficient_2sqrt_q1mq={str(p): 2 * math.sqrt((1 - p) * p) for p in PS})

# 1. D = 1, n = 1 .. 10,000
tab = []
for p in PS:
    q = 1 - p
    N = np.arange(1, 10001)
    Wx = np.array([w._W(int(n), p, AL, 1) for n in N])
    Bx = np.array([w._B(int(n), p, AL, 1) for n in N])
    Wr, Br = W_rule(N, q).astype(int), B_rule(N, q).astype(int)
    feas = Bx <= N
    assert not (Wr > Wx).any() and not ((Br < Bx) & feas).any(), f'rule more lenient than Panel-MIC at p = {p}'
    res = {}
    for hi in (1000, 10000):
        m = N <= hi
        res[str(hi)] = dict(within_same=int((Wr == Wx)[m].sum()), within_of=int(m.sum()), within_max_stricter=int((Wx - Wr)[m].max()),
                            above_same=int(((Br == Bx) & feas)[m].sum()), above_of=int((feas & m).sum()),
                            above_max_stricter=int((Br - Bx)[m & feas].max()))
    res['minimum_n_within'] = dict(package=int(N[Wx >= 0].min()), rule=int(N[Wr >= 0].min()), four_p_over_q=4 * p / q,
                                   log_ratio=math.log(AL) / math.log(p))
    R[f'P{round(100 * p)}'] = res
    m = N <= 1000
    tab.append(pd.DataFrame(dict(percentile=p, n=N[m], W_package=Wx[m], W_rule=Wr[m], B_package=Bx[m], B_rule=Br[m])))
pd.concat(tab).to_csv(O + 'two_sd_rule.csv', index=False, lineterminator='\n')


# 2. D > 1
def within_ok(n, c, p, D):
    """the condition of wording._within_d for A + M = c."""
    out = np.zeros(np.broadcast(n, c, D).shape, bool)
    nn, cc, DD = np.broadcast_arrays(np.asarray(n, float), np.asarray(c, float), np.asarray(D, float))
    m = (cc >= 0) & (cc < nn)
    out[m] = betainc(cc[m] / DD[m] + 1, (nn[m] - cc[m]) / DD[m], 1 - p) >= 1 - AL
    return out


def above_ok(n, a, p, Da):
    """the condition of wording._above_d for A = a."""
    out = np.zeros(np.broadcast(n, a, Da).shape, bool)
    nn, aa, DD = np.broadcast_arrays(np.asarray(n, float), np.asarray(a, float), np.asarray(Da, float))
    m = (aa > 0) & (aa <= nn)
    out[m] = betainc(aa[m] / DD[m], (nn[m] - aa[m]) / DD[m] + 1, 1 - p) < AL
    return out


n_grid = np.arange(1, 5001)[:, None].astype(float)
D_grid = np.unique(np.r_[np.round(np.arange(1.05, 10.0001, 0.05), 2), 1.65, 4.22, 4.35, 7.169])[None, :]
rng = np.random.default_rng(20261214)
Nr, Dr = rng.integers(1, 5001, 300000).astype(float), rng.uniform(1.0001, 10, 300000)
R['design_effect'] = {}
for p in PS:
    q = 1 - p
    for label, NN, DD in (('grid', n_grid, D_grid), ('random', Nr, Dr)):
        Da = w.above_design_effect(DD) if np.ndim(DD) == 0 else 1 + w.ABOVE_SLOPE * (DD - 1)
        Wr, Br = np.broadcast_arrays(W_rule(NN, q, DD), B_rule(NN, q, Da))
        NNb = np.broadcast_to(NN, Wr.shape)
        lenW = (Wr >= 0) & ~within_ok(NNb, Wr, p, DD)
        lenB = (Br <= NNb) & ~above_ok(NNb, Br, p, Da)
        assert not lenW.any() and not lenB.any(), f'rule more lenient than Panel-MIC with D > 1 ({label}, p = {p})'
        sw = sum(within_ok(NNb, Wr + k, p, DD) for k in range(1, 11))   # steps by which the rule is stricter (monotone)
        sb = sum(above_ok(NNb, Br - k, p, Da) for k in range(1, 11))
        assert sw.max() < 10 and sb.max() < 10
        vW, vB = Wr >= 0, Br <= NNb
        R['design_effect'][f'P{round(100 * p)}_{label}'] = dict(
            cells=int(Wr.size), within_same=int(((sw == 0) & vW).sum()), within_of=int(vW.sum()), within_max_stricter=int(sw[vW].max()),
            above_same=int(((sb == 0) & vB).sum()), above_of=int(vB.sum()), above_max_stricter=int(sb[vB].max()))
bad = 0
for i in rng.choice(300000, 1500, replace=False):
    nn, DD = int(Nr[i]), float(Dr[i])
    for p in PS:
        q, Da = 1 - p, w.above_design_effect(DD)
        Wp, Bp = w._W(nn, p, AL, DD), w._B(nn, p, AL, DD)
        Wr, Br = int(W_rule(nn, q, DD)), int(B_rule(nn, q, Da))
        bad += ((Wr < 0) or bool(within_ok(nn, Wr, p, DD))) != (Wr <= Wp)
        bad += ((Br > nn) or bool(above_ok(nn, Br, p, Da))) != ((Br >= Bp) or (Br > nn))
assert bad == 0, 'vectorized conditions differ from wording._W / wording._B'
R['design_effect']['fidelity_checks'] = dict(pairs=1500, comparisons=9000, mismatches=bad)
R['design_effect']['examples_MIC90'] = [dict(n=n, D=D, W_package=w._W(n, .9, AL, D), W_rule=int(W_rule(n, .1, D)),
                                             B_package=w._B(n, .9, AL, D), B_rule=int(B_rule(n, .1, w.above_design_effect(D))))
                                        for n, D in ((100, 1.65), (170, 1.65), (400, 2.0), (767, 3.0))]

# 3. every group of the paper
Nar = pd.read_csv('./data/narms_strata_audit.csv')
Cry = pd.read_csv(O + 'cryptic_audit.csv')
Cry = Cry[(Cry.variant == 'primary') & (Cry.p == 0.9)]
S = pd.read_csv('./data/spain_histograms.csv')
sp = []
for (s_, yr, dr), g in S.groupby(['species', 'year', 'drug']):
    U = (U_OLD if yr < 2022 else U_NEW)[dr]
    A = int(g[((g.sign == '>') & (g.mic >= U)) | ((g.sign != '>') & (g.mic > U))]['count'].sum())
    M = int(g[(g.sign == '>') & (g.mic < U)]['count'].sum())
    sp.append((int(g.n.iloc[0]), A, M))
WORD = {'within the panel': 'within', 'above the panel': 'above', 'unresolved': 'unresolved'}
R['groups'] = {}
for name, rows in (('NARMS', list(zip(Nar.n, Nar.A, Nar.M))), ('CRyPTIC', list(zip(Cry.n, Cry.A, Cry.M))), ('Spain', sp)):
    for p in PS:
        q = 1 - p
        ex = np.array([WORD[w.count_decision(int(n), int(a), int(m), p, AL)[0]] for n, a, m in rows])
        ru = np.array(['within' if a + m <= W_rule(n, q) else 'above' if a >= B_rule(n, q) else 'unresolved' for n, a, m in rows])
        lenient = ((ru == 'within') & (ex != 'within')) | ((ru == 'above') & (ex != 'above'))
        assert not lenient.any(), f'rule more lenient than Panel-MIC in a group of {name}'
        R['groups'][f'{name}_P{round(100 * p)}'] = dict(groups=len(rows), same=int((ex == ru).sum()),
                                                        within_to_unresolved=int(((ex == 'within') & (ru == 'unresolved')).sum()),
                                                        above_to_unresolved=int(((ex == 'above') & (ru == 'unresolved')).sum()))
R['examples_MIC90'] = {str(n): int(W_rule(n, .1)) for n in (36, 100, 400, 900)}
json.dump(R, open(O + 'two_sd_rule.json', 'w', encoding='utf-8', newline='\n'), indent=1)
print(json.dumps(R, indent=1))
