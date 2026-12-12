"""NARMS ceiling contractions: last pre-change round re-counted at the new, lower ceiling (same isolates)."""
import sys
import pandas as pd
sys.path.insert(0, './work')
from rule import decision  # noqa: E402

df = pd.read_parquet('./data/narms_clean.parquet')
reg = pd.read_csv('./data/narms_plate_registry.csv')
U = {(r.plate, r.drug): float(r.U) for r in reg.itertuples()}
SEQ = [['CMV7CNCD', 'CMV1AGNF', 'CMV2AGNF', 'CMV3AGNF', 'CMV4AGNF', 'CMV5AGNF'],
       ['CMV5ACDC', 'CMV1AGPF', 'CMV2AGPF', 'CMV3AGPF', 'CMV4AGP'], ['CAMPY', 'CAMPY2']]


def A_at(sub, u):
    return int((((sub.sign == '>') & (sub.micv >= u)) | ((sub.sign != '>') & (sub.micv > u))).sum())


rows = []
for seq in SEQ:
    for old, new in zip(seq[:-1], seq[1:]):
        oy, ny = df[df.PLATE == old].YEAR, df[df.PLATE == new].YEAR
        old_year = oy[oy < ny.min()].max() if (oy < ny.min()).any() else None
        new_year = ny[ny > oy.max()].min() if (ny > oy.max()).any() else None
        for d in sorted(set(x for p, x in U if p == old) & set(x for p, x in U if p == new)):
            uo, un = U[(old, d)], U[(new, d)]
            if not un < uo or old_year is None or new_year is None:
                continue
            pre = df[(df.PLATE == old) & (df.YEAR == old_year) & (df.drug == d)]
            post = df[(df.PLATE == new) & (df.YEAR == new_year) & (df.drug == d)]
            for (tx, src), g in pre.groupby(['taxon', 'SOURCE']):
                if len(post[(post.taxon == tx) & (post.SOURCE == src)]) == 0:
                    continue
                n, ao, an = len(g), A_at(g, uo), A_at(g, un)
                lost = int(((g.sign == '=') & (g.micv > un)).sum())
                rec = dict(old=old, new=new, drug=d, uo=uo, un=un, taxon=tx, source=src, year=int(old_year), n=n,
                           A_old=ao, A_new=an, numeric_lost=lost)
                for name, p in (('mic90', .9), ('p95', .95), ('p99', .99)):
                    rec[name + '_old'], rec[name + '_new'] = decision(ao, 0, n, p), decision(an, 0, n, p)
                    assert not (rec[name + '_old'] == 'above' and rec[name + '_new'] != 'above')
                rows.append(rec)
R = pd.DataFrame(rows)
R.to_csv('./work/hp/out/narms_contractions.csv', index=False, lineterminator='\n')
print('strata', len(R), 'drugs', sorted(R.drug.unique()), 'numeric values lost', R.numeric_lost.sum(),
      R.groupby('drug').numeric_lost.sum().to_dict())
print(pd.crosstab(R.mic90_old, R.mic90_new))
print(R[R.mic90_old != R.mic90_new][['drug', 'taxon', 'source', 'n', 'A_old', 'A_new', 'mic90_old', 'mic90_new']])
