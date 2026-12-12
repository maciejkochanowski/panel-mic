"""Panel extensions, all groups: virtual extensions by re-censoring the same isolates at a lower ceiling.

For each group and d = 1, 2, 3 doublings, the readings are read at c = U / 2**d (the 'old' ceiling) and at U (the
'new' ceiling), exactly as for the real extensions. Classification at a ceiling c:
  '>v'  : above if v >= c, else unclear;   '=v' : above if v > c, else at or below;
  '<=v' : at or below if v <= c, else unclear.
Pseudo-ceilings below the lowest tested concentration of the panel are not used: for NARMS the lowest
concentration of the drug on the plate (L of the plate register, data/narms_plate_registry.csv), for Spain the lowest
concentration of the EU panel of the drug in the period (Decision 2013/652/EU up to 2020, Decision (EU) 2020/1729
from 2022), for CRyPTIC the lowest printed well of the drug on the plate.
Also computed: the share of readings above c that must fall into the added range for MIC90 to enter the panel
(required) and the share that did (observed).
"""
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, './work')
from rule import decision, max_possible_for_within, cause as mcause  # noqa: E402

O = './work/hp/out/'
EPS = 1e-9


def counts(sign, v, cnt, c):
    """A (definitely above c), M (unclear at c) from arrays of sign, value, count."""
    above = ((sign == '>') & (v >= c - EPS)) | ((sign == '=') & (v > c + EPS))
    unclear = ((sign == '>') & (v < c - EPS)) | ((sign == '<=') & (v > c + EPS))
    return int(cnt[above].sum()), int(cnt[unclear].sum())


def cause(A, M, n):
    return mcause(A, M, n, 0.9)


rows = []


def run(prog, organism, drug, unit, U, low, sign, v, cnt):
    """low: lowest tested concentration of the panel (the same for every group read on that panel)."""
    sign, v, cnt = np.asarray(sign), np.asarray(v, float), np.asarray(cnt, int)
    n = int(cnt.sum())
    for d in (1, 2, 3):
        c = U / 2 ** d
        if c < low - EPS:
            continue
        A0, M0 = counts(sign, v, cnt, c)
        A1, M1 = counts(sign, v, cnt, U)
        old, new = cause(A0, M0, n), decision(A1, M1, n, 0.9)
        T = max_possible_for_within(n, 0.9)
        req = 1.0 if T is None or A0 + M0 == 0 else max(0.0, (A0 + M0 - T) / (A0 + M0))
        obs = (A0 + M0 - A1 - M1) / (A0 + M0) if A0 + M0 else np.nan
        rows.append(dict(prog=prog, organism=organism, drug=drug, unit=unit, U=U, d=d, c=c, n=n, A_old=A0, M_old=M0,
                         A_new=A1, M_new=M1, old=old, new=new, share_required=req, share_observed=obs))


# NARMS
df = pd.read_parquet('./data/narms_clean.parquet')
for (pl, dr, tx, src, yr), g in df.groupby(['PLATE', 'drug', 'taxon', 'SOURCE', 'YEAR']):
    h = g.groupby(['sign', 'micv']).size().reset_index(name='cnt')
    run('NARMS', tx, dr, f'{src}|{yr}|{pl}', float(g.U.iloc[0]), float(g.L.iloc[0]), h.sign, h.micv, h.cnt)
# Spain
S = pd.read_csv('./data/spain_histograms.csv')
U_OLD = dict(CIP=16, ERY=128, GEN=16, NAL=64, STR=16, TET=64)
U_NEW = dict(CIP=32, ERY=512, GEN=16, TET=64, CHL=64, ETP=4)
# lowest concentrations of the EU panels: Decision 2013/652/EU, Table 2, and Decision (EU) 2020/1729, Table 3
# (their 0.12 mg/L is the 0.125 well); checked against the '<=' labels of the histograms of each drug and period
L_OLD = dict(CIP=0.125, ERY=1, GEN=0.125, NAL=1, STR=0.25, TET=0.5)
L_NEW = dict(CIP=0.125, ERY=1, GEN=0.25, TET=0.5, CHL=2, ETP=0.125)
le = S[S.sign == '<=']
le = le.groupby([le.year >= 2022, le.drug]).mic.min()
assert le.loc[False].to_dict() == L_OLD and le.loc[True].to_dict() == L_NEW, le
assert all(m >= (L_OLD if y < 2022 else L_NEW)[d] - EPS for y, d, m in zip(S.year, S.drug, S.mic))
for (sp, yr, dr), g in S.groupby(['species', 'year', 'drug']):
    run('Spain', 'C. ' + sp, dr, str(yr), float((U_OLD if yr < 2022 else U_NEW)[dr]), float((L_OLD if yr < 2022 else L_NEW)[dr]),
        g.sign, g.mic, g['count'])
# CRyPTIC (primary readings)
from cryptic_load import load  # noqa: E402
from cryptic_analysis import long_table, U5, U6  # noqa: E402
L = long_table(load())
# lowest printed well of each drug on each plate: the '<=' label of the raw data, one value per drug and plate
le = L[L['sign'] == '<='].groupby(['drug', 'plate']).mic
assert (le.nunique() == 1).all()
LOW = le.min()
assert (L.mic.to_numpy() >= LOW.loc[list(zip(L.drug, L.plate))].to_numpy() - EPS).all()
for (dr, pl, site), g in L.groupby(['drug', 'plate', 'site']):
    h = g.groupby(['sign', 'mic']).size().reset_index(name='cnt')
    run('CRyPTIC', 'M. tuberculosis', dr, f'{site}|{pl}', float((U5 if pl == 'UKMYC5' else U6)[dr]), float(LOW[(dr, pl)]),
        h.sign, h.mic, h.cnt)

V = pd.DataFrame(rows)
V.to_csv(O + 'virtual_extensions.csv', index=False, lineterminator='\n')
inf = V[V.old.isin(['above', 'unresolved: readings above U'])].copy()
inf['combo'] = inf.organism + ' ' + inf.drug
for old in ('unresolved: readings above U', 'above'):
    for d in (1, 2, 3):
        x = inf[(inf.old == old) & (inf.d == d)]
        cw = x.groupby('combo').apply(lambda g: (g.new == 'within').any(), include_groups=False)
        print(f'{old:30s} +{d}: groups {len(x):5d} within {int((x.new == "within").sum()):5d} '
              f'({100 * (x.new == "within").mean():5.1f}%) combos {x.combo.nunique():3d} combos_any_within {int(cw.sum()):3d}')
