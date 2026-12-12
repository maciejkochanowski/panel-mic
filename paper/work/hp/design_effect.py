"""Design effect from clustering of NARMS isolates by state, estimated from the data.

Outcome per isolate: reading above or unclear at U (A + M). Within each group (drug, taxon, source, year, plate)
isolates are clustered by state. Pearson X^2 of the state counts satisfies E[X^2] ~ (k - 1)(1 + (n0 - 1) rho),
with n0 = (n - sum n_i^2 / n) / (k - 1), so the pooled moment estimator of the intra-state correlation is
rho = sum(X^2 - df) / sum(df (n0 - 1)). The design effect of the group count is 1 + (sum n_i^2 / n - 1) rho.
A 95% upper bound for rho comes from 2,000 bootstrap resamples of groups. MIC90 decisions are then recomputed
with each group's own design effect D, as Panel-MIC does: 'within' from n and A + M divided by D, 'above' from n and A
divided by the larger D_above = 1 + 1.2 (D - 1) (under clustered sampling every excess error of dividing by D alone was
a false 'above'; 1.2 is the smallest slope on a 0.1 grid that kept every evaluated exact error at or below alpha).
"""
import json
import sys

import numpy as np
import pandas as pd
from scipy.stats import beta

sys.path.insert(0, './work')
from rule import decision  # noqa: E402

O = './work/hp/out/'
df = pd.read_parquet('./data/narms_clean.parquet', columns=['PLATE', 'drug', 'taxon', 'SOURCE', 'YEAR', 'STATE', 'sign', 'micv', 'U'])
df['y'] = (((df.sign == '>') & (df.micv >= df.U)) | ((df.sign == '=') & (df.micv > df.U)) | ((df.sign == '>') & (df.micv < df.U))).astype(int)
keys = ['PLATE', 'drug', 'taxon', 'SOURCE', 'YEAR']
st = df.groupby(keys + ['STATE']).y.agg(['size', 'sum']).reset_index()

rows = []
for k, g in st.groupby(keys):
    ni, yi = g['size'].to_numpy(float), g['sum'].to_numpy(float)
    n, y, kk = ni.sum(), yi.sum(), len(ni)
    m_tilde = (ni ** 2).sum() / n
    rec = dict(zip(keys, k), n=int(n), y=int(y), states=kk, m_tilde=m_tilde, X2=np.nan, df=0, n0=np.nan)
    if kk >= 2 and 0 < y < n:
        p = y / n
        rec['X2'] = float((((yi - ni * p) ** 2) / (ni * p * (1 - p))).sum())
        rec['df'] = kk - 1
        rec['n0'] = (n - (ni ** 2).sum() / n) / (kk - 1)
    rows.append(rec)
G = pd.DataFrame(rows)
I = G[G.df > 0].reset_index(drop=True)


def rho_hat(D):
    return float((D.X2 - D.df).sum() / (D.df * (D.n0 - 1)).sum())


rho = rho_hat(I)
rng = np.random.default_rng(20261202)
boot = np.array([rho_hat(I.iloc[rng.integers(0, len(I), len(I))]) for _ in range(2000)])
rho_hi = float(np.quantile(boot, 0.975))
by_taxon = {t: rho_hat(d) for t, d in I.groupby('taxon')}


ABOVE_SLOPE = 1.2   # D_above = 1 + 1.2 (D - 1), the design effect of the 'above' side (Panel-MIC 3.0.0)


def dec_deff(A, M, n, deff, p=0.9, a=0.025):
    """Decision with design effect deff: 'within' from n and A + M divided by deff, 'above' from n and A divided by
    D_above = 1 + 1.2 (deff - 1); deff = 1 is the exact rule."""
    da = 1.0 + ABOVE_SLOPE * (deff - 1.0)                # D_above
    ne, x = n / deff, (A + M) / deff                     # 'within' side
    na, xa = n / da, A / da                              # 'above' side
    up = 1.0 if x >= ne else beta.ppf(1 - a, x + 1, ne - x)
    lo = 0.0 if xa <= 0 else beta.ppf(a, xa, na - xa + 1)
    return 'within' if up <= 1 - p else ('above' if lo > 1 - p else 'unresolved')


N = pd.read_csv('./data/narms_strata_audit.csv')
N = N.merge(G[keys + ['m_tilde']], on=keys, how='left')
assert N.m_tilde.notna().all()
base = [decision(a, m, n, 0.9) for a, m, n in zip(N.A, N.M, N.n)]
res = dict(groups_informative=int(len(I)), groups_total=int(len(G)), states=int(df.STATE.nunique()),
           median_states_per_group=float(G.states.median()), rho=rho, rho_upper95=rho_hi, rho_by_taxon=by_taxon,
           above_slope=ABOVE_SLOPE)
for lab, r in (('estimate', max(rho, 0.0)), ('upper95', max(rho_hi, 0.0))):
    deff = 1 + (N.m_tilde - 1) * r
    new = [dec_deff(a, m, n, d) for a, m, n, d in zip(N.A, N.M, N.n, deff)]
    changed = sum(b != x for b, x in zip(base, new))
    rev = sum({b, x} == {'within', 'above'} for b, x in zip(base, new))
    res[lab] = dict(deff_median=float(deff.median()), deff_p90=float(deff.quantile(0.9)), deff_max=float(deff.max()),
                    changed=int(changed), changed_pct=float(100 * changed / len(N)), reversals=int(rev),
                    within_lost=int(sum(b == 'within' and x != 'within' for b, x in zip(base, new))),
                    above_lost=int(sum(b == 'above' and x != 'above' for b, x in zip(base, new))))
N['deff_estimate'] = 1 + (N.m_tilde - 1) * max(rho, 0.0)
N['deff_upper95'] = 1 + (N.m_tilde - 1) * max(rho_hi, 0.0)
N['MIC90_primary'] = base
N['MIC90_deff_estimate'] = [dec_deff(a, m, n, d) for a, m, n, d in zip(N.A, N.M, N.n, N.deff_estimate)]
N['MIC90_deff_upper95'] = [dec_deff(a, m, n, d) for a, m, n, d in zip(N.A, N.M, N.n, N.deff_upper95)]
N[keys + ['n', 'A', 'M', 'm_tilde', 'deff_estimate', 'deff_upper95', 'MIC90_primary', 'MIC90_deff_estimate', 'MIC90_deff_upper95']].to_csv(
    O + 'design_effect_groups.csv', index=False, lineterminator='\n')
json.dump(res, open(O + 'design_effect.json', 'w', encoding='utf-8', newline='\n'), indent=1)
print(json.dumps(res, indent=1))
