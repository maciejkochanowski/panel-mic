"""Biological patterns for docs/fixed_concentration.md: what the counts show when the population is
split by year, serovar, host or species. Every decision is made at the ECOFF of Commission Implementing Decision (EU)
2020/1729 (Annex, Tables 2 to 4), and only in groups whose plates all test that concentration.

a. Salmonella from retail chicken, ciprofloxacin, 2002 to 2019: MIC90 for all serovars, S. Infantis and the others.
b. Salmonella from all retail meats, 2016 to 2019 pooled: MIC90 for the nine commonest serovars and every drug whose
   ECOFF lies within the tested range.
c. E. coli, gentamicin, 2002 to 2019: MIC90 by retail source and year, the most consistent of the source differences
   in a scan of all taxa, drugs and years (also written here, scan_sources).
d. Campylobacter, erythromycin: P95 of C. jejuni and C. coli, NARMS retail chicken and the Spanish broiler rounds.

Decisions come from Panel-MIC 3.1.3, and each is recomputed with the separate implementation work/micstats.py: the
script stops at the first disagreement. The NARMS population is rebuilt as in s5_applications.py and must give the
isolates and groups of the manuscript. Reads data/narms_fda_long.csv.gz, data/narms_plate_registry.csv and
data/spain_histograms.csv; writes work/hp/out/s5_bio_results.json and the CSV files s5_bio_a_infantis,
s5_bio_b_serovars, s5_bio_c_hosts, s5_bio_d_species and s5_bio_scan_sources.

    python3 work/hp/s5_biology.py
"""
import itertools
import json
import math
import os
import sys
from functools import lru_cache

import numpy as np
import pandas as pd

OUT = 'work/hp/out'
sys.dont_write_bytecode = True
sys.path.insert(0, './work')
import micstats  # noqa: E402
import panel_mic  # noqa: E402
from rule import PANEL_MIC_VERSION  # noqa: E402,F401  (checks the Panel-MIC version)
from panel_mic import Reference, certify  # noqa: E402

PAPER = '.'
os.makedirs(OUT, exist_ok=True)
ALPHA = 0.025
WORDS = {'within the panel': 'within', 'above the panel': 'above', 'unresolved': 'unresolved'}
ECOFF = {
    'Salmonella': dict(AMI=4, AMP=8, CTX=0.5, CAZ=2, CHL=16, CIP=0.06, GEN=2, MER=0.125, NAL=8, TET=8),
    'E. coli': dict(AMI=8, AMP=8, CTX=0.25, CAZ=0.5, CHL=16, CIP=0.06, COL=2, GEN=2, MER=0.125, NAL=8, SMX=64, TET=8),
    'C. jejuni': dict(CHL=16, CIP=0.5, ERY=4, GEN=2, TET=1),
    'C. coli': dict(CHL=16, CIP=0.5, ERY=8, GEN=2, TET=2),
    'E. faecalis': dict(AMP=4, CHL=32, CIP=4, DAP=4, ERY=4, GEN=64, LZD=4, TET=4, TGC=0.25, VAN=4),
    'E. faecium': dict(AMP=4, CHL=32, CIP=4, DAP=8, ERY=4, GEN=32, LZD=4, TET=4, TGC=0.25, VAN=4),
}
R = {'panel_mic_version': panel_mic.__version__}


@lru_cache(maxsize=None)
def decide(A, M, n, p):
    """'within', 'above', 'unresolved: too few isolates' or 'unresolved: readings above U' for counts at c."""
    A, M, n = int(A), int(M), int(n)
    rows = [dict(lower=None, upper=1.0, count=n - A - M), dict(lower=None, upper=None, count=M),
            dict(lower=1.0, upper=None, count=A)]
    c = certify(Reference.from_intervals([r for r in rows if r['count'] > 0], iid=True), 1.0, p, alpha=ALPHA)
    assert (c['n'], c['A'], c['M']) == (n, A, M)
    d = WORDS[c['decision']]
    assert d == micstats.decision(A, M, n, p, ALPHA), ('implementations disagree', A, M, n, p)
    return d if c['unresolved_type'] is None else 'unresolved: ' + c['unresolved_type']


def k2(v):
    """Index of a concentration on the twofold scale (0.06 and 0.0625 are the same dilution)."""
    return int(round(math.log2(float(v))))


def side(sign, v, ck):
    """Position of a reading relative to the concentration with index ck: 'above', 'below' (at or below) or 'unclear'."""
    vk = k2(v)
    if sign == '>':
        return 'above' if vk >= ck else 'unclear'
    if sign == '=':
        return 'above' if vk > ck else 'below'
    return 'below' if vk <= ck else 'unclear'          # '<='


def counts(g, ck):
    s = [side(a, b, ck) for a, b in zip(g.sign, g.micv)]
    return len(s), s.count('above'), s.count('unclear')


def in_range(g, e):
    """True when every plate of the group tests the ECOFF."""
    return bool(((g.L.map(k2) <= k2(e)) & (g.U.map(k2) >= k2(e))).all())


def record(g, e, p, **keys):
    n, A, M = counts(g, k2(e))
    return dict(**keys, ecoff=e, n=n, A=A, M=M, share=A / n, decision=decide(A, M, n, p))


# ------------------------------------------------------------------ NARMS analysis population (as s5_applications.py)
df = pd.read_csv(os.path.join(PAPER, 'data', 'narms_fda_long.csv.gz'), dtype=str)
reg = pd.read_csv(os.path.join(PAPER, 'data', 'narms_plate_registry.csv'))
reg['U'] = reg['U'].astype(float)
reg['L'] = reg['L'].astype(float)
df = df[df.PLATE.notna()].copy()
df['PLATE'] = df.PLATE.replace({'CVM3AGPF': 'CMV3AGPF'})   # variant spelling, read as in the manuscript
df = df[~df.drug.isin(['CIP2', 'SUF'])]
key = set(zip(reg.plate, reg.drug))
df = df[[k in key for k in zip(df.PLATE, df.drug)]]


def taxon(g, s):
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
tx['taxon'] = [taxon(g, s) for g, s in zip(tx.GENUS_NAME, tx.SPECIES)]
df = df.merge(tx, on=['GENUS_NAME', 'SPECIES'], how='left')
df['micv'] = pd.to_numeric(df.mic, errors='coerce')
df = df[df.taxon.notna() & df.SOURCE.notna() & df.micv.notna() & df.sign.isin(['=', '<=', '>'])]
df = df[df.ISOLATE_ID.notna() & (df.ISOLATE_ID.str.strip() != '')]
meta = df[['ISOLATE_ID', 'taxon', 'SOURCE', 'YEAR', 'STATE']].drop_duplicates()
cnt = meta.groupby('ISOLATE_ID').size()
df = df[df.ISOLATE_ID.isin(cnt[cnt == 1].index)]
df = df.drop_duplicates(['ISOLATE_ID', 'drug', 'PLATE', 'sign', 'micv'])
k = df.groupby(['ISOLATE_ID', 'drug']).size()
df = df.set_index(['ISOLATE_ID', 'drug']).loc[k[k == 1].index].reset_index()
df = df.merge(reg[['plate', 'drug', 'L', 'U']], left_on=['PLATE', 'drug'], right_on=['plate', 'drug'])
df['YEAR'] = df.YEAR.astype(int)
assert df.ISOLATE_ID.nunique() == 57853 and df.groupby(['PLATE', 'drug', 'taxon', 'SOURCE', 'YEAR']).ngroups == 5731
YEARS = [y for y in range(2002, 2020) if y != 2015]          # 2015 records carry no plate code

# ------------------------------------------------------------------ a. emergence of S. Infantis
sal = df[df.taxon == 'Salmonella']
g0 = sal[(sal.drug == 'CIP') & (sal.SOURCE == 'Retail Chickens')]
rows = []
for y in YEARS:
    gy = g0[g0.YEAR == y]
    assert in_range(gy, ECOFF['Salmonella']['CIP'])
    for lab, gg in (('All serovars', gy), ('Infantis', gy[gy.SEROTYPE == 'Infantis']),
                    ('Other serovars', gy[gy.SEROTYPE != 'Infantis'])):
        if not gg.empty:                                  # no Infantis isolate in some early years
            rows.append(record(gg, ECOFF['Salmonella']['CIP'], 0.90, row=lab, year=y))
A_ = pd.DataFrame(rows)
A_.to_csv(os.path.join(OUT, 's5_bio_a_infantis.csv'), index=False, lineterminator='\n')
piv = A_.pivot(index='row', columns='year', values='decision')
first = lambda r: next((y for y in YEARS if piv.loc[r].get(y) == 'above'), None)   # noqa: E731
a_all = A_[A_.row == 'All serovars'].set_index('year')
a_inf = A_[A_.row == 'Infantis'].set_index('year')
R['a'] = dict(first_above_all=first('All serovars'), first_above_infantis=first('Infantis'),
              other_within_years=int((piv.loc['Other serovars'] == 'within').sum()), years=len(YEARS),
              inf_share_of_above={str(y): [int(a_inf.loc[y, 'A']), int(a_all.loc[y, 'A'])] for y in (2018, 2019)},
              all_2019=dict(n=int(a_all.loc[2019, 'n']), A=int(a_all.loc[2019, 'A'])),
              inf_2016=dict(n=int(a_inf.loc[2016, 'n']), A=int(a_inf.loc[2016, 'A'])),
              infantis_isolates={str(y): int(a_inf.loc[y, 'n']) if y in a_inf.index else 0 for y in YEARS})

# ------------------------------------------------------------------ b. serovar fingerprints, 2016 to 2019
s2 = sal[sal.YEAR >= 2016]
top = s2.drop_duplicates('ISOLATE_ID').SEROTYPE.value_counts()
top = list(top.index[:9])
rows = []
for sv in top:
    for drug, e in ECOFF['Salmonella'].items():
        g = s2[(s2.SEROTYPE == sv) & (s2.drug == drug)]
        if g.empty or not in_range(g, e):
            continue
        rows.append(record(g, e, 0.90, serovar=sv, drug=drug))
B_ = pd.DataFrame(rows)
drugs_b = sorted(B_.drug.unique())
assert (B_.groupby('serovar').drug.nunique() == len(drugs_b)).all()       # every serovar has every drug
B_.to_csv(os.path.join(OUT, 's5_bio_b_serovars.csv'), index=False, lineterminator='\n')
nb = B_.groupby('serovar').n.max()
R['b'] = dict(serovars=top, drugs=drugs_b, cells=int(len(B_)),
              isolates={sv: int(nb[sv]) for sv in top},
              above_per_serovar={sv: int((B_[B_.serovar == sv].decision == 'above').sum()) for sv in top},
              within_per_serovar={sv: int((B_[B_.serovar == sv].decision == 'within').sum()) for sv in top},
              above_drugs={sv: sorted(B_[(B_.serovar == sv) & (B_.decision == 'above')].drug) for sv in top},
              mer_within=int((B_[B_.drug == 'MER'].decision == 'within').sum()))


# ------------------------------------------------------------------ c. host differences
def scan_sources():
    """Pairs of retail sources with MIC90 decisions on opposite sides of the ECOFF in the same taxon, drug and year."""
    out = []
    for (tx_, drug, y), g in df.groupby(['taxon', 'drug', 'YEAR']):
        e = ECOFF.get(tx_, {}).get(drug)
        if e is None:
            continue
        dec = {src: record(gs, e, 0.90)['decision'] for src, gs in g.groupby('SOURCE') if in_range(gs, e)}
        for a, b in itertools.combinations(sorted(dec), 2):
            if {dec[a], dec[b]} == {'within', 'above'}:
                hi, lo = (a, b) if dec[a] == 'above' else (b, a)
                out.append(dict(taxon=tx_, drug=drug, year=int(y), higher=hi, lower=lo))
    return pd.DataFrame(out)


SC = scan_sources()
SC.to_csv(os.path.join(OUT, 's5_bio_scan_sources.csv'), index=False, lineterminator='\n')
cons = SC.groupby(['taxon', 'drug']).year.nunique().sort_values(ascending=False)
R['scan'] = dict(disjoint_pairs=int(len(SC)), most_consistent=[cons.index[0][0], cons.index[0][1]],
                 years_most_consistent=int(cons.iloc[0]))
assert tuple(cons.index[0]) == ('E. coli', 'GEN')
HOSTS = ['Retail Chickens', 'Retail Ground Turkey', 'Retail Ground Beef', 'Retail Pork Chops']
gc = df[(df.taxon == 'E. coli') & (df.drug == 'GEN')]
rows = []
for src in HOSTS:
    for y in YEARS:
        g = gc[(gc.SOURCE == src) & (gc.YEAR == y)]
        if g.empty:
            continue
        assert in_range(g, ECOFF['E. coli']['GEN'])
        rows.append(record(g, ECOFF['E. coli']['GEN'], 0.90, source=src, year=y))
C_ = pd.DataFrame(rows)
C_.to_csv(os.path.join(OUT, 's5_bio_c_hosts.csv'), index=False, lineterminator='\n')
R['c'] = {src: dict(years=int((C_.source == src).sum()),
                    above=int(((C_.source == src) & (C_.decision == 'above')).sum()),
                    within=int(((C_.source == src) & (C_.decision == 'within')).sum()),
                    share_min=round(100 * C_[C_.source == src].share.min()),
                    share_max=round(100 * C_[C_.source == src].share.max())) for src in HOSTS}

# ------------------------------------------------------------------ d. species: erythromycin in Campylobacter, P95
rows = []
for tx_ in ('C. jejuni', 'C. coli'):
    e = ECOFF[tx_]['ERY']
    g = df[(df.taxon == tx_) & (df.drug == 'ERY') & (df.SOURCE == 'Retail Chickens')]
    for y, gy in g.groupby('YEAR'):
        if in_range(gy, e):
            rows.append(record(gy, e, 0.95, programme='NARMS', species=tx_, year=int(y)))
S = pd.read_csv(os.path.join(PAPER, 'data', 'spain_histograms.csv'))
for (sp, y), g in S[S.drug == 'ERY'].groupby(['species', 'year']):
    tx_ = 'C. ' + sp
    e = ECOFF[tx_]['ERY']
    lo = g[g.sign == '<='].mic.min() if (g.sign == '<=').any() else g.mic.min()
    assert k2(lo) <= k2(e) and not ((g.sign == '>') & (g.mic.map(k2) < k2(e))).any()
    sd = [side(a, b, k2(e)) for a, b in zip(g.sign, g.mic)]
    n = int(g['count'].sum())
    A = int(sum(c for s_, c in zip(sd, g['count']) if s_ == 'above'))
    M = int(sum(c for s_, c in zip(sd, g['count']) if s_ == 'unclear'))
    rows.append(dict(programme='Spain', species=tx_, year=int(y), ecoff=e, n=n, A=A, M=M, share=A / n,
                     decision=decide(A, M, n, 0.95)))
D_ = pd.DataFrame(rows)
D_.to_csv(os.path.join(OUT, 's5_bio_d_species.csv'), index=False, lineterminator='\n')
R['d'] = {f'{p} {s}': dict(rounds=int(((D_.programme == p) & (D_.species == s)).sum()),
                           above=int(((D_.programme == p) & (D_.species == s) & (D_.decision == 'above')).sum()),
                           within=int(((D_.programme == p) & (D_.species == s) & (D_.decision == 'within')).sum()))
          for p in ('NARMS', 'Spain') for s in ('C. jejuni', 'C. coli')}
yrs_both = sorted(set(D_[(D_.programme == 'NARMS') & (D_.species == 'C. jejuni')].year)
                  & set(D_[(D_.programme == 'NARMS') & (D_.species == 'C. coli')].year))
R['d']['narms_years_both'] = len(yrs_both)
R['decisions'] = int(len(A_) + len(B_) + len(C_) + len(D_))
R['decisions_checked'] = int(decide.cache_info().currsize)
json.dump(R, open(os.path.join(OUT, 's5_bio_results.json'), 'w', encoding='utf-8', newline='\n'), indent=1)
print(json.dumps(R, indent=1))
