"""docs/fixed_concentration.md: what the counts show when the concentration c is fixed in advance.

1. NARMS 2002 to 2020: for each series (drug, taxon, retail source), the decision for MIC90 and P95 in each year at c,
   the highest concentration tested on every plate that the series used, and the years in which a series moved
   between "at or below c" and "above c".
2. Decisions at the ECOFF of Commission Implementing Decision (EU) 2020/1729 (Annex, Tables 2 to 4) for the NARMS groups
   and Spanish rounds whose tested range contains it.
3. EFSA 2018: decisions at the ECOFF for each country, matrix and drug, from the counts tested and resistant.
4. Planning: the exact probability that n isolates give a decision, for true shares above c of 0.2 to 2 times 1 - p.

Decisions come from Panel-MIC 3.1.3, and every decision is recomputed with the separate implementation
work/micstats.py: the script stops at the first disagreement. Reads data/narms_fda_long.csv.gz,
data/narms_plate_registry.csv, data/spain_histograms.csv and data/efsa_2018_occres_clean.csv; writes
work/hp/out/s5_results.json and the CSV files s5_narms_timeline, s5_narms_changes, s5_ecoff_groups, s5_efsa_groups and
s5_planning.

    python3 work/hp/s5_applications.py
"""
import json
import math
import os
import sys
from functools import lru_cache

import numpy as np
import pandas as pd
from scipy.stats import binom

EFSA_CSV, OUT = 'data/efsa_2018_occres_clean.csv', 'work/hp/out'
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


# ------------------------------------------------------------------ NARMS analysis population (as narms_prep.py)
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
R['narms_isolates'] = int(df.ISOLATE_ID.nunique())
R['narms_groups'] = int(df.groupby(['PLATE', 'drug', 'taxon', 'SOURCE', 'YEAR']).ngroups)
print('NARMS:', R['narms_isolates'], 'isolates,', R['narms_groups'], 'groups')

# ------------------------------------------------------------------ 1. NARMS timelines at a fixed concentration
rows = []
for (drug, tax, src), g in df.groupby(['drug', 'taxon', 'SOURCE']):
    plates = reg[(reg.drug == drug) & reg.plate.isin(g.PLATE.unique())]
    ck, lk = min(k2(u) for u in plates.U), max(k2(v) for v in plates.L)
    if ck < lk:
        continue                                        # no concentration tested on every plate of the series
    c = float(2.0 ** ck)
    for year, gy in g.groupby('YEAR'):
        n, A, M = counts(gy, ck)
        rows.append(dict(drug=drug, taxon=tax, source=src, year=int(year), c=c, n=n, A=A, M=M,
                         plates='+'.join(sorted(gy.PLATE.unique())), mic90=decide(A, M, n, 0.90),
                         p95=decide(A, M, n, 0.95)))
TL = pd.DataFrame(rows)
TL.to_csv(os.path.join(OUT, 's5_narms_timeline.csv'), index=False, lineterminator='\n')


def changes(series, col):
    """Changes between consecutive years whose decision is 'within' or 'above'. A change is confirmed when the next
    decided year keeps the new decision."""
    d = series[series[col].isin(['within', 'above'])].sort_values('year')
    yrs, dec, pl = d.year.tolist(), d[col].tolist(), d.plates.tolist()
    out = []
    for i in range(1, len(dec)):
        if dec[i] != dec[i - 1]:
            confirmed = i + 1 < len(dec) and dec[i + 1] == dec[i]
            out.append(dict(from_year=yrs[i - 1], year=yrs[i], to=dec[i], confirmed=confirmed,
                            plates_before=pl[i - 1], plates_after=pl[i], plate_change=pl[i - 1] != pl[i]))
    return out


CH = []
for (drug, tax, src), s in TL.groupby(['drug', 'taxon', 'source']):
    for col in ('mic90', 'p95'):
        for ch in changes(s, col):
            CH.append(dict(drug=drug, taxon=tax, source=src, percentile=col, c=s.c.iloc[0], **ch))
CH = pd.DataFrame(CH)
CH.to_csv(os.path.join(OUT, 's5_narms_changes.csv'), index=False, lineterminator='\n')
ser = TL.groupby(['drug', 'taxon', 'source'])
R['tl_series'] = int(ser.ngroups)
R['tl_series_years'] = int(len(TL))
R['tl_year_range'] = [int(TL.year.min()), int(TL.year.max())]
for col in ('mic90', 'p95'):
    vc = TL[col].value_counts()
    R[f'tl_{col}_decisions'] = {k_: int(v) for k_, v in vc.items()}
    c = CH[CH.percentile == col] if len(CH) else CH
    R[f'tl_{col}_changes'] = int(len(c))
    R[f'tl_{col}_changes_confirmed'] = int(c.confirmed.sum()) if len(c) else 0
    R[f'tl_{col}_series_with_change'] = int(c[['drug', 'taxon', 'source']].drop_duplicates().shape[0]) if len(c) else 0
    R[f'tl_{col}_up_confirmed'] = int(((c.to == 'above') & c.confirmed).sum()) if len(c) else 0
    R[f'tl_{col}_down_confirmed'] = int(((c.to == 'within') & c.confirmed).sum()) if len(c) else 0
    R[f'tl_{col}_confirmed_with_plate_change'] = int((c.confirmed & c.plate_change).sum()) if len(c) else 0
print('timelines:', R['tl_series'], 'series,', R['tl_series_years'], 'series-years; MIC90 changes',
      R['tl_mic90_changes'], 'confirmed', R['tl_mic90_changes_confirmed'])

# ------------------------------------------------------------------ 2. decisions at the ECOFF
# Commission Implementing Decision (EU) 2020/1729, Annex: Table 2 (Salmonella, indicator E. coli), Table 3 (C. jejuni,
# C. coli), Table 4 (E. faecalis, E. faecium); "EUCAST thresholds for resistance": a value is non-wild type above it.
ECOFF = {
    'Salmonella': dict(AMI=4, AMP=8, CTX=0.5, CAZ=2, CHL=16, CIP=0.06, GEN=2, MER=0.125, NAL=8, TET=8),
    'E. coli': dict(AMI=8, AMP=8, CTX=0.25, CAZ=0.5, CHL=16, CIP=0.06, COL=2, GEN=2, MER=0.125, NAL=8, SMX=64,
                    TET=8),
    'C. jejuni': dict(CHL=16, CIP=0.5, ERY=4, GEN=2, TET=1),
    'C. coli': dict(CHL=16, CIP=0.5, ERY=8, GEN=2, TET=2),
    'E. faecalis': dict(AMP=4, CHL=32, CIP=4, DAP=4, ERY=4, GEN=64, LZD=4, TET=4, TGC=0.25, VAN=4),
    'E. faecium': dict(AMP=4, CHL=32, CIP=4, DAP=8, ERY=4, GEN=32, LZD=4, TET=4, TGC=0.25, VAN=4),
}
EC = []
for (plate, drug, tax, src, year), g in df.groupby(['PLATE', 'drug', 'taxon', 'SOURCE', 'YEAR']):
    e = ECOFF.get(tax, {}).get(drug)
    if e is None:
        continue
    ck = k2(e)
    if not (k2(g.L.iloc[0]) <= ck <= k2(g.U.iloc[0])):
        continue                                        # ECOFF outside the tested range of the plate
    n, A, M = counts(g, ck)
    EC.append(dict(programme='NARMS', taxon=tax, drug=drug, group=f'{src}|{year}|{plate}', ecoff=e, n=n, A=A, M=M,
                   mic90=decide(A, M, n, 0.90), p95=decide(A, M, n, 0.95), p99=decide(A, M, n, 0.99)))
S = pd.read_csv(os.path.join(PAPER, 'data', 'spain_histograms.csv'))
for (sp, year, drug), g in S.groupby(['species', 'year', 'drug']):
    tax = 'C. ' + sp
    e = ECOFF.get(tax, {}).get(drug)
    if e is None:
        continue
    lo = g[g.sign == '<='].mic.min() if (g.sign == '<=').any() else g.mic.min()
    hi = g[g.sign == '>'].mic.max() if (g.sign == '>').any() else g.mic.max()
    ck = k2(e)
    if ck < k2(lo) or ((g.sign == '>').any() and ck > k2(hi)):
        continue                                        # ECOFF below the lowest or above the highest tested value
    side_ = [side(a, b, ck) for a, b in zip(g.sign, g.mic)]
    n = int(g['count'].sum())
    assert n == int(g.n.iloc[0])
    A = int(sum(c for s_, c in zip(side_, g['count']) if s_ == 'above'))
    M = int(sum(c for s_, c in zip(side_, g['count']) if s_ == 'unclear'))
    EC.append(dict(programme='Spain', taxon=tax, drug=drug, group=str(year), ecoff=e, n=n, A=A, M=M,
                   mic90=decide(A, M, n, 0.90), p95=decide(A, M, n, 0.95), p99=decide(A, M, n, 0.99)))
EC = pd.DataFrame(EC)
EC.to_csv(os.path.join(OUT, 's5_ecoff_groups.csv'), index=False, lineterminator='\n')
R['ecoff'] = {}
for prog, g in EC.groupby('programme'):
    R['ecoff'][prog] = dict(groups=int(len(g)), drug_taxon=int(g[['taxon', 'drug']].drop_duplicates().shape[0]),
                            mic90={k_: int(v) for k_, v in g.mic90.value_counts().items()},
                            p95={k_: int(v) for k_, v in g.p95.value_counts().items()},
                            p99={k_: int(v) for k_, v in g.p99.value_counts().items()})
print('ECOFF:', {k_: v['groups'] for k_, v in R['ecoff'].items()})

# ------------------------------------------------------------------ 3. EFSA 2018 at the ECOFF
E = pd.read_csv(EFSA_CSV)
E = E[(E.programme == 'AMR MON') & E.sheet.isin(['Occ Res', 'Occ Res_mand.', 'Occ Res_not mand.'])]
E = E[(E.file != 'E.coli') | (E.agent == 'Escherichia coli, non-pathogenic, unspecified')]
E = E[(E.file != 'Campylobacter') | E.agent.isin(['Campylobacter jejuni', 'Campylobacter coli'])]
assert not (E.agent == 'Total').any() or set(E[E.agent == 'Total'].file) <= {'Salmonella'}
keys_s = ['country', 'matrix', 'matrix_det', 'drug']
sal_sum = E[(E.file == 'Salmonella') & (E.agent != 'Total')].groupby(keys_s, as_index=False)[['Ntest', 'nres']].sum()
sal_tot = E[(E.file == 'Salmonella') & (E.agent == 'Total')].groupby(keys_s, as_index=False)[['Ntest', 'nres']].sum()
R['efsa_salmonella_total_rows'] = int(len(sal_tot))
if len(sal_tot):                                       # where a total row exists it must equal the sum of serovars
    both = sal_sum.merge(sal_tot, on=keys_s, suffixes=('', '_tot'))
    R['efsa_salmonella_total_mismatch'] = int(((both.Ntest != both.Ntest_tot) | (both.nres != both.nres_tot)).sum())
    sal = pd.concat([sal_tot, sal_sum.merge(sal_tot[keys_s], on=keys_s, how='left', indicator=True)
                     .query('_merge == "left_only"').drop(columns='_merge')], ignore_index=True)
else:
    sal = sal_sum
oth = E[E.file != 'Salmonella']
sal['organism'] = 'Salmonella'
oth = oth.assign(organism=oth.agent.map({'Escherichia coli, non-pathogenic, unspecified': 'E. coli',
                                         'Campylobacter jejuni': 'C. jejuni', 'Campylobacter coli': 'C. coli'}))
EF = pd.concat([sal, oth[['country', 'matrix', 'matrix_det', 'drug', 'Ntest', 'nres', 'organism']]], ignore_index=True)
EF = EF[EF.Ntest > 0].copy()
EF['n'] = EF.Ntest.round().astype(int)
EF['A'] = EF.nres.round().astype(int)
assert ((EF.Ntest - EF.n).abs() < 1e-9).all() and ((EF.nres - EF.A).abs() < 1e-9).all() and (EF.A <= EF.n).all()
for col, p in (('mic90', 0.90), ('p95', 0.95), ('p99', 0.99)):
    EF[col] = [decide(a, 0, n, p) for a, n in zip(EF.A, EF.n)]
EF.to_csv(os.path.join(OUT, 's5_efsa_groups.csv'), index=False, lineterminator='\n')
R['efsa'] = dict(groups=int(len(EF)), countries=int(EF.country.nunique()), median_n=float(EF.n.median()),
                 n_ge_368=int((EF.n >= 368).sum()), n_ge_36=int((EF.n >= 36).sum()))
R['efsa']['by_organism'] = {}
for org, g in EF.groupby('organism'):
    R['efsa']['by_organism'][org] = dict(
        groups=int(len(g)), countries=int(g.country.nunique()), median_n=float(g.n.median()),
        mic90={k_: int(v) for k_, v in g.mic90.value_counts().items()},
        p95={k_: int(v) for k_, v in g.p95.value_counts().items()},
        p99={k_: int(v) for k_, v in g.p99.value_counts().items()})
print('EFSA:', R['efsa']['groups'], 'groups in', R['efsa']['countries'], 'countries')

# what 170 isolates can establish (the sample size of the EU scheme)
R['n170'] = {str(p): dict(w=micstats.max_possible_for_within(170, p, ALPHA),
                          b=micstats.min_definite_for_above(170, p, ALPHA)) for p in (0.90, 0.95, 0.99)}
for p, v in R['n170'].items():                            # the same thresholds from Panel-MIC
    p = float(p)
    if v['w'] is not None:
        assert decide(v['w'], 0, 170, p) == 'within' and not decide(v['w'] + 1, 0, 170, p) == 'within'
    assert decide(v['b'], 0, 170, p) == 'above' and decide(v['b'] - 1, 0, 170, p) != 'above'
R['min_n_within'] = {str(p): int(micstats.n_min(p, ALPHA)) for p in (0.90, 0.95, 0.99)}

# ------------------------------------------------------------------ 4. planning curves
NS = np.arange(20, 1001)
FACT = [0.2, 0.5, 0.8, 1.2, 2.0]
PL = []
for p in (0.90, 0.95, 0.99):
    w = [micstats.max_possible_for_within(int(n), p, ALPHA) for n in NS]
    b = [micstats.min_definite_for_above(int(n), p, ALPHA) for n in NS]
    for f in FACT:
        th = f * (1 - p)
        for n, wn, bn in zip(NS, w, b):
            if th < 1 - p:
                pr = 0.0 if wn is None else float(binom.cdf(wn, n, th))
            else:
                pr = 0.0 if bn is None else float(binom.sf(bn - 1, n, th))
            PL.append(dict(p=p, factor=f, share=th, n=int(n), w=wn, b=bn, prob_decision=pr))
PL = pd.DataFrame(PL)
PL.to_csv(os.path.join(OUT, 's5_planning.csv'), index=False, lineterminator='\n')
for n_chk in (36, 100, 170, 368):                         # spot checks of the thresholds against Panel-MIC
    for p in (0.90, 0.95, 0.99):
        r = PL[(PL.p == p) & (PL.n == n_chk)].iloc[0]
        if not pd.isna(r.w):
            assert decide(int(r.w), 0, n_chk, p) == 'within'
        assert decide(int(r.b), 0, n_chk, p) == 'above'
R['planning'] = {}
for (p, f), g in PL.groupby(['p', 'factor']):
    g = g.sort_values('n')
    hit = {str(q): (int(g[g.prob_decision >= q].n.iloc[0]) if (g.prob_decision >= q).any() else None)
           for q in (0.5, 0.8, 0.9)}
    R['planning'][f'{p}|{f}'] = dict(share=float(f * (1 - p)), n_for_prob=hit,
                                     prob_at_170=float(g[g.n == 170].prob_decision.iloc[0]))
R['decisions_checked'] = int(decide.cache_info().currsize)
json.dump(R, open(os.path.join(OUT, 's5_results.json'), 'w', encoding='utf-8', newline='\n'), indent=1, default=lambda o: None if o is None else str(o))
print('every decision agreed with micstats.py:', R['decisions_checked'], 'distinct count combinations')
