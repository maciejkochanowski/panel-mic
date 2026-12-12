"""Panel extensions: pool the MIC90 extension groups of the three programmes (same isolates at the old and the new ceiling)."""
import math
import sys

import pandas as pd

sys.path.insert(0, './work')
from rule import decision, cause as mcause  # noqa: E402

O = './work/hp/out/'
cause = lambda A, M, n: mcause(A, M, n, 0.9)


rows = []
# NARMS: first year on the new plate, read at the old ceiling (narms_transitions.py)
E = pd.read_csv('./data/narms_extension_strata.csv')
for r in E.itertuples():
    rows.append(dict(prog='NARMS', taxon=r.taxon, drug=r.drug, unit=r.source, doublings=round(math.log2(r.un / r.uo)),
                     old=cause(r.above_old, 0, r.n), new=decision(r.above_new, 0, r.n, 0.9), n=r.n))
# Spain: 2022 and 2024 rounds on the revised EU panel, read at the pre-2021 ceiling
S = pd.read_csv('./data/spain_histograms.csv')
UO, UN = dict(CIP=16, ERY=128), dict(CIP=32, ERY=512)
for (sp, yr, dr), g in S[(S.year >= 2022) & S.drug.isin(['CIP', 'ERY'])].groupby(['species', 'year', 'drug']):
    n = int(g.n.iloc[0])
    above = lambda u: int(g[((g.sign == '>') & (g.mic >= u)) | ((g.sign != '>') & (g.mic > u))]['count'].sum())
    rows.append(dict(prog='Spain', taxon='C. ' + sp, drug=dr, unit=str(yr), doublings=round(math.log2(UN[dr] / UO[dr])),
                     old=cause(above(UO[dr]), 0, n), new=decision(above(UN[dr]), 0, n, 0.9), n=n))
# CRyPTIC: UKMYC6 groups of the five extension drugs (cryptic_analysis.py, analysis 2, primary)
I = pd.read_csv(O + 'cryptic_info.csv')
I = I[(I.variant == 'primary') & (I.change == 'extension') & (I.p == 0.9)]
for r in I.itertuples():
    rows.append(dict(prog='CRyPTIC', taxon='M. tuberculosis', drug=r.drug, unit=r.site, doublings=round(math.log2(r.U_new / r.U_old)),
                     old=cause(r.A_old, r.M_old, r.n), new=r.new, n=r.n))
X = pd.DataFrame(rows)
X.to_csv(O + 'extensions_pooled_mic90.csv', index=False, lineterminator='\n')
print(len(X), X.groupby('prog').size().to_dict())
