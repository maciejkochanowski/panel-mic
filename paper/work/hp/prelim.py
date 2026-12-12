"""Preliminary calculations: do the data carry the four rules? Reads existing results; writes out/prelim.json."""
import json
import sys

import numpy as np
import pandas as pd
from scipy.stats import binom

sys.path.insert(0, './work')
sys.path.insert(0, './work/hp')
from rule import decision, cause as mcause  # noqa: E402

OUT = {}
PS = [0.90, 0.95, 0.99]


def cause(A, M, n, p):
    c = mcause(A, M, n, p)
    return {'unresolved: too few isolates': 'unresolved_n', 'unresolved: readings above U': 'unresolved_offscale'}.get(c, c)


def profile(rows):
    """rows: iterable of (n, A, M) -> {p: counts by cause}."""
    rows = list(rows)
    res = {}
    for p in PS:
        c = pd.Series([cause(A, M, n, p) for n, A, M in rows]).value_counts()
        res[str(p)] = {k: int(c.get(k, 0)) for k in ['within', 'above', 'unresolved_n', 'unresolved_offscale']}
    return res


# --- NARMS (retail meat, USA)
N = pd.read_csv('./data/narms_strata_audit.csv')
OUT['NARMS'] = dict(groups=len(N), median_n=float(N.n.median()), years=[int(N.YEAR.min()), int(N.YEAR.max())],
                    taxa=int(N.taxon.nunique()), drugs=int(N.drug.nunique()),
                    profile=profile(zip(N.n, N.A, N.M)))
m39 = N[(N.n >= 30) & (N.n < 36)]
OUT['NARMS']['m39_30to35'] = dict(groups=len(m39), zero_offscale=int(((m39.A + m39.M) == 0).sum()))

# --- Spain (EU harmonised, Campylobacter)
U_OLD = dict(CIP=16, ERY=128, GEN=16, NAL=64, STR=16, TET=64)
U_NEW = dict(CIP=32, ERY=512, GEN=16, TET=64, CHL=64, ETP=4)
S = pd.read_csv('./data/spain_histograms.csv')
srows = []
for (sp, yr, dr), g in S.groupby(['species', 'year', 'drug']):
    U = (U_OLD if yr < 2022 else U_NEW)[dr]
    A = int(g[((g.sign == '>') & (g.mic >= U)) | ((g.sign != '>') & (g.mic > U))]['count'].sum())
    M = int(g[(g.sign == '>') & (g.mic < U)]['count'].sum())
    srows.append((int(g.n.iloc[0]), A, M))
OUT['Spain'] = dict(groups=len(srows), median_n=float(np.median([r[0] for r in srows])), profile=profile(srows))

# --- CRyPTIC (M. tuberculosis, human clinical)
C = pd.read_csv('./work/hp/out/cryptic_audit.csv')
c0 = C[(C.variant == 'primary') & (C.p == 0.9)]
c2 = C[(C.variant == 'S2') & (C.p == 0.9)]
OUT['CRyPTIC'] = dict(groups=len(c0), median_n=float(c0.n.median()), profile=profile(zip(c0.n, c0.A, c0.M)),
                      profile_S2_unclear=profile(zip(c2.n, c2.A, c2.M)),
                      unclear_readings_total=int(c2.M.sum()))

# --- Comparison with shortcuts on CRyPTIC histograms (same code path as bench_n.py)
from cryptic_load import load  # noqa: E402
from cryptic_analysis import long_table  # noqa: E402
L = long_table(load())
L['sord'] = L['sign'].map({'<=': 0, '=': 1, '>': 2})
hist = []
for _, g in L.groupby(['drug', 'plate', 'site']):
    h = g.groupby(['mic', 'sord', 'sign']).size().rename('cnt').reset_index().sort_values(['mic', 'sord'])
    top = h['sign'].iloc[-1] == '>'
    # for an off-scale top category '>v': index of the category '=v' (None if the histogram has none)
    eq = np.flatnonzero((h['sign'] == '=').to_numpy() & (h.mic == h.mic.iloc[-1]).to_numpy()) if top else []
    hist.append(((h.cnt / h.cnt.sum()).to_numpy(), top, int(eq[0]) if len(eq) else None))
bench = []
for n in [36, 100, 170, 300]:
    r = int(np.ceil(0.9 * n - 1e-12))
    Lr = int(binom.ppf(0.025, n, .9)); Hr = int(binom.ppf(0.975, n, .9)) + 1
    nb = np.arange(0, Lr)
    sw, cw, iw, ic, ms = [], [], [], [], []
    for pr, top, eq in hist:
        F = np.cumsum(pr); F[-1] = 1.0; Fm = np.concatenate([[0], F[:-1]])
        t = int(np.searchsorted(F, 0.9 - 1e-12))
        p = np.diff(np.concatenate([[0], binom.sf(r - 1, n, F)]))
        s = 1 - p[t]; sw.append(s)
        if top:
            if t == len(pr) - 1:
                cw.append(1.0)  # population category off-scale: the report is always wrong
            else:
                # '>U replaced by U': a sample percentile in the off-scale category '>v' is reported as v, which is
                # the population category only if that category is '=v'; without a category '=v' the report is wrong
                cw.append(1 - (p[t] + p[-1] if t == eq else p[t]))
        else:
            cw.append(s)
        q = np.clip(np.where(Fm < 1, pr / np.where(Fm < 1, 1 - Fm, 1), 0), 0, 1)
        pb = binom.pmf(nb[None, :], n, Fm[:, None])
        tail = binom.sf(Hr - nb[None, :] - 1, n - nb[None, :], q[:, None])
        both = (pb * tail).sum(axis=1)
        ic.append(both[t]); iw.append(both.sum() - both[t])
        ms.append(binom.cdf(Lr - 1, n, F[t]) + binom.sf(Hr - 1, n, Fm[t]))
    bench.append(dict(n=n, signed_wrong=100 * np.mean(sw), clipped_wrong=100 * np.mean(cw),
                      rule_wrong_single=100 * np.mean(iw), rule_correct_single=100 * np.mean(ic),
                      rule_miss_any=100 * np.mean(ms)))
OUT['benchmark_CRyPTIC'] = bench
OUT['benchmark_NARMS'] = pd.read_csv('./data/benchmark_by_n.csv').to_dict('records')

# --- Panel extensions, pooled by drug-species combination
# categories at the old ceiling: within; fewer than 36 isolates (cannot enter the panel at any ceiling);
# unresolved with at least 36 isolates; above with at least 36 isolates
def r4(old, n):
    if old == 'within':
        return 'within'
    if n < 36:
        return 'fewer than 36 isolates'
    return 'above' if old == 'above' else 'unresolved'


E = pd.read_csv('./work/hp/out/extensions_pooled_mic90.csv')
E['combo'] = E.drug + ' ' + E.taxon
E['cat'] = [r4(o, n) for o, n in zip(E.old, E.n)]
OUT['extensions'] = {}
for cat in ['above', 'unresolved', 'fewer than 36 isolates', 'within']:
    x = E[E.cat == cat]
    OUT['extensions'][cat] = dict(groups=len(x), combos=int(x.combo.nunique()),
                                  became_within=int((x.new == 'within').sum()),
                                  combos_with_any_within=int(x[x.new == 'within'].combo.nunique()),
                                  by_doublings={int(k): dict(groups=len(v), within=int((v.new == 'within').sum()),
                                                             combos=int(v.combo.nunique()))
                                                for k, v in x.groupby('doublings')})

json.dump(OUT, open('./work/hp/out/prelim.json', 'w', encoding='utf-8', newline='\n'), indent=1, default=float)
print(json.dumps(OUT, indent=1, default=float))
