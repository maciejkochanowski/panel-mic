"""Independent rebuild of the NARMS analysis population from the long FDA file."""
import sys
import pandas as pd, numpy as np
sys.path.insert(0, './work')
from rule import decision  # noqa: E402

df = pd.read_csv('./data/narms_fda_long.csv.gz', dtype=str)
# The FDA file spells plate CMV3AGPF as CVM3AGPF in 2013 and 2017 (enterococci); same plate, same tested ranges (S2 Appendix).
print('readings with plate code CVM3AGPF, read as CMV3AGPF:', int((df.PLATE == 'CVM3AGPF').sum()))
df['PLATE'] = df.PLATE.replace('CVM3AGPF', 'CMV3AGPF')
reg = pd.read_csv('./data/narms_plate_registry.csv')
reg['U'] = reg['U'].astype(float); reg['L'] = reg['L'].astype(float)
steps = [('raw MIC measurements', len(df))]

df = df[df.PLATE.notna()]
steps.append(('plate code present', len(df)))
df = df[~df.drug.isin(['CIP2', 'SUF'])]
steps.append(('excluding derived drug codes', len(df)))
key = set(zip(reg.plate, reg.drug))
df = df[[k in key for k in zip(df.PLATE, df.drug)]]
steps.append(('plate code and drug in registry', len(df)))


def taxon(r):
    g, s = r.GENUS_NAME, r.SPECIES
    if g == 'Salmonella':
        return 'Salmonella'
    if g == 'Escherichia' and s == 'coli':
        return 'E. coli'
    if g == 'Enterococcus' and s in ('faecalis', 'faecium', 'hirae'):
        return 'E. ' + s
    if g == 'Campylobacter' and s in ('jejuni', 'coli'):
        return 'C. ' + s
    return None

tx = df[['GENUS_NAME', 'SPECIES']].drop_duplicates()
tx['taxon'] = tx.apply(taxon, axis=1)
df = df.merge(tx, on=['GENUS_NAME', 'SPECIES'], how='left')
df['micv'] = pd.to_numeric(df.mic, errors='coerce')
df = df[df.taxon.notna() & df.SOURCE.notna() & df.micv.notna() & df.sign.isin(['=', '<=', '>'])]
steps.append(('specified taxon, source and usable signed MIC', len(df)))
df = df[df.ISOLATE_ID.notna() & (df.ISOLATE_ID.str.strip() != '')]
steps.append(('nonempty isolate ID', len(df)))
meta = df[['ISOLATE_ID', 'taxon', 'SOURCE', 'YEAR', 'STATE']].drop_duplicates()
cnt = meta.groupby('ISOLATE_ID').size()
good = cnt[cnt == 1].index
df = df[df.ISOLATE_ID.isin(good)]
steps.append(('unique taxon/source/year/state per ID', len(df)))
df = df.drop_duplicates(['ISOLATE_ID', 'drug', 'PLATE', 'sign', 'micv'])
steps.append(('identical readings collapsed', len(df)))
k = df.groupby(['ISOLATE_ID', 'drug']).size()
ok = k[k == 1].index
df = df.set_index(['ISOLATE_ID', 'drug']).loc[ok].reset_index()
steps.append(('one reading per ID-drug', len(df)))
# physical upper-limit check
df = df.merge(reg[['plate', 'drug', 'L', 'U']], left_on=['PLATE', 'drug'], right_on=['plate', 'drug'])
bad = (df.sign == '=') & (df.micv > df.U) | ((df.sign == '>') & (df.micv > df.U))
print('readings with numeric label above documented maximum:', int(bad.sum()))
# physical lower-limit check: readings with a numeric label below the documented minimum L of their plate. They are
# kept: each is unambiguous relative to U ('<=v' and '=v' lie at or below U; '>v' with v < U is unclear, M).
low = df.micv < df.L
print('readings with numeric label below documented minimum:', int(low.sum()))
steps.append(('final', len(df)))
for s, n in steps:
    print(f'{s:50s} {n:>10,}')
print('unique IDs', df.ISOLATE_ID.nunique())
df['YEAR'] = df.YEAR.astype(int)
df.to_parquet('./data/narms_clean.parquet')

# readings below the documented minimum (S2 Appendix): where they lie, how they count at U, and the effect of
# excluding them on the decisions of their groups (MIC90, P95, P99; alpha 0.025 and 0.05 per tail)
keys = ['PLATE', 'drug', 'taxon', 'SOURCE', 'YEAR']
df['A'] = ((df.sign == '>') & (df.micv >= df.U)) | ((df.sign != '>') & (df.micv > df.U))  # as in narms_audit.py
df['M'] = (df.sign == '>') & (df.micv < df.U)
lo = df[low]
at_or_below = int(((lo.sign != '>') & (lo.micv <= lo.U)).sum())
print(f'below L: {len(lo)} readings, {len(lo[["PLATE", "drug"]].drop_duplicates())} plate-drug combinations, '
      f'{len(lo[keys].drop_duplicates())} groups; {at_or_below} at or below U, {int(lo.M.sum())} unclear (M), '
      f'{int(lo.A.sum())} above U')
for (pl, dr), g in lo.groupby(['PLATE', 'drug']):
    lab = (g.sign + g.micv.map('{:g}'.format)).value_counts().to_dict()
    print(f'  {pl} {dr} (L {g.L.iloc[0]:g}, U {g.U.iloc[0]:g}): {len(g)} readings {lab}, years {sorted(int(y) for y in g.YEAR.unique())}')
aff = df.merge(lo[keys].drop_duplicates(), on=keys)
changed, total = [], 0
for k, g in aff.groupby(keys):
    keep = g[~(g.micv < g.L)]
    for p in (0.9, 0.95, 0.99):
        for a in (0.025, 0.05):
            d0 = decision(int(g.A.sum()), int(g.M.sum()), len(g), p, a)
            d1 = decision(int(keep.A.sum()), int(keep.M.sum()), len(keep), p, a)
            total += 1
            if d0 != d1:
                changed.append((k, p, a, d0, d1))
print(f'excluding them changes {len(changed)} of {total} decisions, in {len({c[0] for c in changed})} groups:')
for k, p, a, d0, d1 in changed:
    print(f'  {" ".join(map(str, k))} p {p} alpha {a}: {d0} -> {d1}')
