"""Check of virtual against physical ceilings.

Proportion of readings above the old ceiling on the old plate (where that ceiling was physical) compared with the
proportion on the new plate read at the same ceiling. The two plates were used on different isolates, so drugs whose
ceiling did not change are the reference. Odds ratios (old plate versus new plate) are pooled by the Mantel-Haenszel
method with Robins-Breslow-Greenland limits; homogeneity is tested with the Breslow-Day statistic.
"""
import json
import math

import numpy as np
import pandas as pd
from scipy.stats import chi2, norm

O = './work/hp/out/'


def mh(tabs):
    """tabs: list of (a, b, c, d) = old plate above / not above, new plate above / not above."""
    T = np.array([t for t in tabs if (t[0] + t[2]) > 0 and (t[1] + t[3]) > 0], float)
    a, b, c, d = T.T
    n = a + b + c + d
    Rk, Sk, Pk, Qk = a * d / n, b * c / n, (a + d) / n, (b + c) / n
    Rs, Ss = Rk.sum(), Sk.sum()
    if Rs == 0 or Ss == 0:
        return dict(strata=int(len(T)), odds_ratio=None, lo=None, hi=None, breslow_day_p=None,
                    old_above=int(a.sum()), old_n=int((a + b).sum()), new_above=int(c.sum()), new_n=int((c + d).sum()))
    psi = Rs / Ss
    var = (Pk * Rk).sum() / (2 * Rs ** 2) + (Pk * Sk + Qk * Rk).sum() / (2 * Rs * Ss) + (Qk * Sk).sum() / (2 * Ss ** 2)
    z = norm.ppf(0.975)
    lo, hi = math.exp(math.log(psi) - z * math.sqrt(var)), math.exp(math.log(psi) + z * math.sqrt(var))
    # Breslow-Day: expected a under the common odds ratio
    r1, r2, c1 = a + b, c + d, a + c
    qa, qb, qc = 1 - psi, r2 - c1 + psi * (r1 + c1), -psi * r1 * c1
    if abs(qa) < 1e-12:
        e = -qc / qb
    else:
        disc = np.sqrt(qb ** 2 - 4 * qa * qc)
        e1, e2 = (-qb + disc) / (2 * qa), (-qb - disc) / (2 * qa)
        lo_ok, hi_ok = np.maximum(0, c1 - r2), np.minimum(r1, c1)
        e = np.where((e1 >= lo_ok - 1e-9) & (e1 <= hi_ok + 1e-9), e1, e2)
    v = 1 / (1 / e + 1 / (r1 - e) + 1 / (c1 - e) + 1 / (r2 - c1 + e))
    bd = float((((a - e) ** 2) / v).sum())
    return dict(strata=int(len(T)), odds_ratio=float(psi), lo=float(lo), hi=float(hi),
                breslow_day=bd, breslow_day_df=int(len(T) - 1), breslow_day_p=float(chi2.sf(bd, len(T) - 1)),
                old_above=int(a.sum()), old_n=int(r1.sum()), new_above=int(c.sum()), new_n=int(r2.sum()))


rows = []
# ---- CRyPTIC: UKMYC5 versus UKMYC6, same laboratories
au = pd.read_csv(O + 'cryptic_audit.csv'); au = au[(au.variant == 'primary') & (au.p == 0.9)]
info = pd.read_csv(O + 'cryptic_info.csv'); info = info[(info.variant == 'primary') & (info.p == 0.9) & (info.change == 'extension')]
u5 = au[au.plate == 'UKMYC5'].set_index(['drug', 'site']); u6 = au[au.plate == 'UKMYC6'].set_index(['drug', 'site'])
EXT, UNCH = ['AMI', 'EMB', 'INH', 'LZD', 'RIF'], ['ETH', 'KAN', 'LEV', 'MXF', 'RFB']
for kind, drugs in (('extended', EXT), ('unchanged', UNCH)):
    for d in drugs:
        for s in u5.loc[d].index:
            if (d, s) not in u6.index:
                continue
            a5, n5, U5 = int(u5.loc[(d, s), 'A']), int(u5.loc[(d, s), 'n']), float(u5.loc[(d, s), 'U'])
            if kind == 'extended':
                q = info[(info.drug == d) & (info.site == s)]
                if q.empty:
                    continue
                assert float(q.U_old.iloc[0]) == U5
                a6, n6 = int(q.A_old.iloc[0]), int(q.n.iloc[0])
            else:
                assert float(u6.loc[(d, s), 'U']) == U5
                a6, n6 = int(u6.loc[(d, s), 'A']), int(u6.loc[(d, s), 'n'])
            rows.append(dict(programme='CRyPTIC', ceiling=kind, drug=d, organism='M. tuberculosis', stratum=s, ceiling_mg_L=U5,
                             old_plate='UKMYC5', new_plate='UKMYC6', old_above=a5, old_n=n5, new_above=a6, new_n=n6))

# ---- NARMS: last year on the old plate versus first year on the new plate
E = pd.read_csv('./data/narms_extension_strata_pre.csv')
for r in E.itertuples():
    rows.append(dict(programme='NARMS', ceiling='extended', drug=r.drug, organism=r.taxon, stratum=f'{r.source}|{r.old_year}->{r.new_year}',
                     ceiling_mg_L=r.uo, old_plate=r.old, new_plate=r.new, old_above=int(r.pre_A), old_n=int(r.pre_n),
                     new_above=int(r.above_old), new_n=int(r.n)))
df = pd.read_parquet('./data/narms_clean.parquet', columns=['PLATE', 'drug', 'taxon', 'SOURCE', 'YEAR', 'sign', 'micv', 'U'])
df['above'] = ((df.sign == '>') & (df.micv >= df.U)) | ((df.sign == '=') & (df.micv > df.U))
seen = set()
for (old, new, oy, ny), g in E.groupby(['old', 'new', 'old_year', 'new_year']):
    a, b = df[(df.PLATE == old) & (df.YEAR == oy)], df[(df.PLATE == new) & (df.YEAR == ny)]
    ua, ub = a.groupby('drug').U.first(), b.groupby('drug').U.first()
    same = [d for d in ua.index.intersection(ub.index) if ua[d] == ub[d]]
    for tx, src in g[['taxon', 'source']].drop_duplicates().itertuples(index=False):
        for d in same:
            key = (old, new, d, tx, src)
            if key in seen:
                continue
            seen.add(key)
            x, y = a[(a.drug == d) & (a.taxon == tx) & (a.SOURCE == src)], b[(b.drug == d) & (b.taxon == tx) & (b.SOURCE == src)]
            if len(x) and len(y):
                rows.append(dict(programme='NARMS', ceiling='unchanged', drug=d, organism=tx, stratum=f'{src}|{oy}->{ny}', ceiling_mg_L=float(ua[d]),
                                 old_plate=old, new_plate=new, old_above=int(x.above.sum()), old_n=len(x), new_above=int(y.above.sum()), new_n=len(y)))
T = pd.DataFrame(rows)
T.to_csv(O + 'ceiling_check_strata.csv', index=False, lineterminator='\n')


def pooled(t):
    out = mh([(r.old_above, r.old_n - r.old_above, r.new_above, r.new_n - r.new_above) for r in t.itertuples()])
    diff = t.old_above / t.old_n - t.new_above / t.new_n      # stratum-level comparison, not affected by heterogeneity
    out['old_higher'], out['new_higher'] = int((diff > 0).sum()), int((diff < 0).sum())
    return out


R = {}
for prog in ('CRyPTIC', 'NARMS'):
    R[prog] = {k: pooled(T[(T.programme == prog) & (T.ceiling == k)]) for k in ('extended', 'unchanged')}
ne = T[(T.programme == 'NARMS') & (T.ceiling == 'extended')]
R['NARMS']['extended_without_NIT'] = pooled(ne[ne.drug != 'NIT'])
R['NARMS']['extended_by_drug'] = {d: pooled(g) for d, g in ne.groupby('drug')}
nf = ne[(ne.drug == 'NIT') & (ne.organism == 'E. faecium')]
R['NARMS']['NIT_E_faecium'] = dict(old_above=int(nf.old_above.sum()), old_n=int(nf.old_n.sum()), new_above=int(nf.new_above.sum()), new_n=int(nf.new_n.sum()),
                                   old_pct=float(100 * nf.old_above.sum() / nf.old_n.sum()), ceiling=float(nf.ceiling_mg_L.iloc[0]),
                                   old_year=int(E[E.drug == 'NIT'].old_year.iloc[0]), new_year=int(E[E.drug == 'NIT'].new_year.iloc[0]))
R['NARMS']['years_apart'] = sorted(int(v) for v in (E.new_year - E.old_year).unique())
json.dump(R, open(O + 'ceiling_check.json', 'w', encoding='utf-8', newline='\n'), indent=1)
print(json.dumps(R, indent=1))
