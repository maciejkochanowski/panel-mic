import sys, pandas as pd, numpy as np
sys.path.insert(0, './work')
from rule import decision
from micstats import cp_lower, cp_upper

df = pd.read_parquet('./data/narms_clean.parquet')
reg = pd.read_csv('./data/narms_plate_registry.csv')
U = {(r.plate, r.drug): float(r.U) for r in reg.itertuples()}
SEQ = [['CMV7CNCD', 'CMV1AGNF', 'CMV2AGNF', 'CMV3AGNF', 'CMV4AGNF', 'CMV5AGNF'],
       ['CMV5ACDC', 'CMV1AGPF', 'CMV2AGPF', 'CMV3AGPF', 'CMV4AGP'],
       ['CAMPY', 'CAMPY2']]
years = df.groupby('PLATE').YEAR.agg(['min', 'max'])
print(years)


def A_at(sub, u):
    """definite exceedances at ceiling u in readings sub."""
    return int((((sub.sign == '>') & (sub.micv >= u)) | ((sub.sign != '>') & (sub.micv > u))).sum())

rows = []
comps = []
for seq in SEQ:
    for old, new in zip(seq[:-1], seq[1:]):
        drugs = sorted(set(d for p, d in U if p == old) & set(d for p, d in U if p == new))
        oy_all = df[df.PLATE == old].YEAR; ny_all = df[df.PLATE == new].YEAR
        old_year = oy_all[oy_all < ny_all.min()].max() if len(oy_all[oy_all < ny_all.min()]) else None
        new_year = ny_all[ny_all > oy_all.max()].min() if len(ny_all[ny_all > oy_all.max()]) else None
        for d in drugs:
            uo, un = U[(old, d)], U[(new, d)]
            kind = 'up' if un > uo else ('down' if un < uo else 'same')
            comps.append((old, new, d, uo, un, kind, old_year, new_year))
            if kind != 'up' or new_year is None or old_year is None:
                continue
            pre = df[(df.PLATE == old) & (df.YEAR == old_year) & (df.drug == d)]
            post = df[(df.PLATE == new) & (df.YEAR == new_year) & (df.drug == d)]
            for (tx, src), g in post.groupby(['taxon', 'SOURCE']):
                if len(pre[(pre.taxon == tx) & (pre.SOURCE == src)]) == 0:
                    continue
                n = len(g)
                a_old = A_at(g, uo); a_new = A_at(g, un)
                rows.append(dict(old=old, new=new, drug=d, uo=uo, un=un, taxon=tx, source=src,
                                 old_year=old_year, new_year=new_year, n=n, above_old=a_old,
                                 above_new=a_new, recovered=a_old - a_new,
                                 mic90_old=decision(a_old, 0, n, .9), mic90_new=decision(a_new, 0, n, .9),
                                 p95_old=decision(a_old, 0, n, .95), p95_new=decision(a_new, 0, n, .95),
                                 p99_old=decision(a_old, 0, n, .99), p99_new=decision(a_new, 0, n, .99)))
C = pd.DataFrame(comps, columns=['old', 'new', 'drug', 'uo', 'un', 'kind', 'old_year', 'new_year'])
print(C.kind.value_counts())
print(C[C.kind != 'same'])
R = pd.DataFrame(rows)
R.to_csv('./data/narms_extension_strata.csv', index=False, lineterminator='\n')
print('\nstrata', len(R), 'readings', R.n.sum(), 'off-scale old', R.above_old.sum(), 'recovered', R.recovered.sum())
print('strata gaining', (R.recovered > 0).sum())
for p in ['mic90', 'p95', 'p99']:
    print(p, 'within old', (R[p + '_old'] == 'within').sum(), '-> new', (R[p + '_new'] == 'within').sum())
g = R.groupby('drug').agg(uo=('uo', 'first'), un=('un', 'first'), n=('n', 'sum'), rec=('recovered', 'sum'),
                          off=('above_old', 'sum'), gain=('recovered', lambda s: (s > 0).sum()), k=('n', 'size'),
                          w_old=('mic90_old', lambda s: (s == 'within').sum()),
                          w_new=('mic90_new', lambda s: (s == 'within').sum()))
print(g)
ch = R[(R.mic90_old != R.mic90_new)]
print(ch[['drug', 'taxon', 'source', 'n', 'above_old', 'above_new', 'recovered', 'mic90_old', 'mic90_new']])
gain = R[R.recovered > 0]
print('gaining strata with unchanged MIC90 status', (gain.mic90_old == gain.mic90_new).sum(), 'of', len(gain))
fx = R[(R.drug == 'FOX') & (R.taxon == 'E. coli') & (R.source == 'Retail Chickens')]
print(fx[['n', 'above_old', 'above_new', 'recovered']])
r = fx.iloc[0]
print('FOX recovered %.2f%% (%.2f-%.2f)' % (100*r.recovered/r.n, 100*cp_lower(r.recovered, r.n), 100*cp_upper(r.recovered, r.n)))
