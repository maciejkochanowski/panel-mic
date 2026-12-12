"""Upper-tail audit on documented plate ceilings + reporting-rule benchmark."""
import sys, numpy as np, pandas as pd
from scipy.stats import binom
sys.path.insert(0, './work')
from rule import decision
from micstats import cp_lower, cp_upper

df = pd.read_parquet('./data/narms_clean.parquet')
df['A'] = (((df.sign == '>') & (df.micv >= df.U)) | ((df.sign != '>') & (df.micv > df.U))).astype(int)
df['M'] = ((df.sign == '>') & (df.micv < df.U)).astype(int)
print('ambiguous (> below documented U) readings:', df.M.sum())
keys = ['PLATE', 'drug', 'taxon', 'SOURCE', 'YEAR']
S = df.groupby(keys).agg(n=('A', 'size'), A=('A', 'sum'), M=('M', 'sum'), U=('U', 'first')).reset_index()
print('strata', len(S), 'measurements', S.n.sum())
P = {'MIC90': .9, 'P95': .95, 'P99': .99}
for name, p in P.items():
    S[name] = [decision(a, m, n, p) for a, m, n in zip(S.A, S.M, S.n)]
    S['pv_' + name] = [binom.sf(a - 1, n, 1 - p) for a, n in zip(S.A, S.n)]  # H0 q<=1-p
summ = {name: S[name].value_counts().to_dict() for name in P}
print(pd.DataFrame(summ).T)
print('median n', S.n.median(), 'max n', S.n.max())

z = S[(S.A + S.M) == 0]
print('strata with zero off-scale', len(z), 'of which n<36:', (z.n < 36).sum(), '%.1f%%' % (100*(z.n < 36).mean()))
nz = S[(S.A + S.M) > 0]
print('strata with >=1 off-scale', len(nz), 'still MIC90 within:', (nz.MIC90 == 'within').sum())

# combination level: taxon-drug-source, Bonferroni within combo, BY across combos x 3 percentiles
C = S.groupby(['taxon', 'drug', 'SOURCE'])
recs = []
for k, g in C:
    m = len(g)
    for name in P:
        recs.append((k, name, min(1.0, g['pv_' + name].min() * m), m))
R = pd.DataFrame(recs, columns=['combo', 'pct', 'p_adj', 'strata'])
from statsmodels.stats.multitest import multipletests
R['by'] = multipletests(R.p_adj, alpha=0.025, method='fdr_by')[0]
ncomb = R.combo.nunique()
print('combinations', ncomb)
print(R.groupby('pct').by.sum())
S.to_csv('./data/narms_strata_audit.csv', index=False, lineterminator='\n')
R.to_csv('./data/narms_combo_audit.csv', index=False, lineterminator='\n')
# examples by drug: tetracycline across taxa/sources at MIC90
pos = R[R.by]
pos_tbl = pos.assign(taxon=pos.combo.str[0], drug=pos.combo.str[1], src=pos.combo.str[2])
print(pos_tbl.groupby(['pct', 'drug']).size().unstack(0).fillna(0).astype(int).sort_values('MIC90', ascending=False).head(20))
print('combos by drug for TET MIC90', pos_tbl[(pos_tbl.drug == 'TET') & (pos_tbl.pct == 'MIC90')][['taxon', 'src']].values.tolist())


# ---- reporting-rule benchmark at n=100 using each stratum histogram as reference population ----
def cats(g):
    """ordered categories with probabilities, censor-aware; returns list of (label, prob)."""
    order = g.sort_values(['micv', 'sord'])
    lab = order.sign + order.micv.astype(str)
    return lab.tolist(), (order.cnt / order.cnt.sum()).to_numpy()

df['sord'] = df.sign.map({'<=': 0, '=': 1, '>': 2})
H = df.groupby(keys + ['sign', 'micv', 'sord']).size().rename('cnt').reset_index()
n = 100; r = 90
L = int(binom.ppf(0.025, n, .9)); Hr = int(binom.ppf(0.975, n, .9)) + 1
res = []
for k, g in H.groupby(keys):
    labs, pr = cats(g)
    F = np.cumsum(pr); F[-1] = 1.0
    t = int(np.searchsorted(F, 0.9 - 1e-12))  # true category index
    Fm = np.concatenate([[0], F[:-1]])
    # P(X_(r) <= c) = P(Bin(n,F_c) >= r)
    cdf_r = binom.sf(r - 1, n, F)
    p_r = np.diff(np.concatenate([[0], cdf_r]))
    signed_wrong = 1 - p_r[t]
    top_off = labs[-1].startswith('>')
    if top_off:
        # clipped ('>U replaced by U'): can never report the off-scale category
        if t == len(labs) - 1:
            clip_wrong = 1.0  # true category is the off-scale one
        else:
            # a sample percentile in the off-scale category '>v' is reported as v, which is the true category only
            # if that category is '=v'; without a category '=v' the report is wrong
            clip_wrong = 1 - (p_r[t] + p_r[-1] if labs[t] == '=' + labs[-1][1:] else p_r[t])
    else:
        clip_wrong = signed_wrong
    # classical rank set [X_(L), X_(H)] : single correct, single wrong, exclusion
    sc = sw = 0.0
    for c in range(len(labs)):
        # P(N_<c < L and N_<=c >= Hr) via trinomial
        a = Fm[c]; b = pr[c]
        tot = 0.0
        for nb in range(0, L):  # number below category c
            pb = binom.pmf(nb, n, a)
            if pb < 1e-15: continue
            rem = n - nb
            q = b / (1 - a) if a < 1 else 0
            need = Hr - nb
            tot += pb * binom.sf(need - 1, rem, q)
        if c == t: sc = tot
        else: sw += tot
    excl = binom.sf(L - 1, n, F[t]) * 0  # placeholder
    # exclusion: X_(L) > true or X_(H) < true
    p_low_above = 1 - binom.sf(L - 1, n, F[t])          # X_(L) > c_t  <=> N_<=t < L
    p_high_below = binom.sf(Hr - 1, n, Fm[t]) if t > 0 else 0.0  # X_(H) < c_t <=> N_<t >= H
    res.append((signed_wrong, clip_wrong, sc, sw, p_low_above + p_high_below, top_off, top_off and t == len(labs) - 1))
B = pd.DataFrame(res, columns=['signed_wrong', 'clip_wrong', 'set_single_correct', 'set_single_wrong',
                               'set_exclude', 'has_offscale_cat', 'true_offscale'])
print('\nBenchmark n=100, MIC90, equal weight over', len(B), 'reference histograms')
print(B.mean())
print('histograms whose true MIC90 is off-scale:', B.true_offscale.sum())
print(B[B.true_offscale].mean())
B.to_csv('./data/narms_benchmark.csv', index=False, lineterminator='\n')
