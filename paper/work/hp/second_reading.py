"""CRyPTIC: a second reading of the top wells. Trained reader against the software reading of the same plates (S7 Table).

Every CRyPTIC plate was read by a trained laboratory worker (Vizion; PRIMARY_DILUTION of UKMYC_PHENOTYPES.csv.gz) and its
image by software (AMyGDA; AMYGDA_DILUTION). DILUTION is the number of the well; the reading lies above U when its well
number is at least TOP, the well number of the readings reported as '>' (the same for every reading of a plate design and
drug); TOP - 1 is the well at U; -1 and -2 mean no reading. Population: the isolates of the plan (plate from the image
name, cryptic_load.load) and the 13 study drugs, readings with a released MIC. The final reading (DILUTION) must give the
n and A of work/hp/out/cryptic_audit.csv (primary counting) in every unit.

For the readings with both a worker and a software reading, the script counts the readings above U by both, by one, and
Cohen's kappa; the share of disagreements one well apart; and the readings whose first (worker) reading is at U or above
U. Per unit it compares the MIC90, P95 and P99 decisions of each reader alone (M = 0) with the decision when a reading on
which the two readers disagree counts as unclear (A = both above U, M = disagreements), and with a second reading of only
those readings whose first reading is at U or above U (elsewhere the worker's reading counts). Decisions: rule.py
(Panel-MIC, alpha 0.025 per tail). Writes work/hp/out/second_reading.csv (units) and second_reading.json.
"""
import json
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, './work')
sys.path.insert(0, './work/hp')
from rule import decision  # noqa: E402
from cryptic_load import load, DRUGS, D  # noqa: E402

O = './work/hp/out/'
d = load()
plate = d.loc[d.PLATE.notna()].set_index('UNIQUEID').PLATE
P = pd.read_csv(D + 'UKMYC_PHENOTYPES.csv.gz', low_memory=False,
                usecols=['UNIQUEID', 'DRUG', 'DILUTION', 'PRIMARY_DILUTION', 'AMYGDA_DILUTION', 'PHENOTYPE_QUALITY', 'MIC'])
P = P[P.UNIQUEID.isin(plate.index) & P.DRUG.isin(DRUGS)].copy()
assert not P.duplicated(['UNIQUEID', 'DRUG']).any()
rows_plan = len(P)
P['PLATE'] = P.UNIQUEID.map(plate)
P = P[P.MIC.notna()].copy()
gt = P.MIC.astype(str).str.strip().str.startswith('>')
top = P[gt].groupby(['PLATE', 'DRUG']).DILUTION.agg(['min', 'max'])
assert (top['min'] == top['max']).all(), 'readings above the top well do not share one well number'
P = P.merge(top['min'].rename('TOP').reset_index(), on=['PLATE', 'DRUG'])
P['site'] = P.UNIQUEID.str.split('.subj').str[0]

aud = pd.read_csv(O + 'cryptic_audit.csv')
aud = aud[(aud.variant == 'primary') & (aud.p == 0.9)].rename(columns={'drug': 'DRUG', 'plate': 'PLATE'})
g = P.assign(ab=(P.DILUTION >= P.TOP).astype(int)).groupby(['DRUG', 'PLATE', 'site']).agg(n=('ab', 'size'), A=('ab', 'sum')).reset_index()
c = g.merge(aud[['DRUG', 'PLATE', 'site', 'n', 'A']], on=['DRUG', 'PLATE', 'site'], how='outer', suffixes=('', '_audit'))
assert len(c) == len(aud) and ((c.n == c.n_audit) & (c.A == c.A_audit)).all(), 'final reading differs from cryptic_audit.csv'

t = P[(P.PRIMARY_DILUTION >= 1) & (P.AMYGDA_DILUTION >= 1)].copy()
t['e'] = (t.PRIMARY_DILUTION >= t.TOP).astype(int)
t['s'] = (t.AMYGDA_DILUTION >= t.TOP).astype(int)
eo, so, both = int(((t.e == 1) & (t.s == 0)).sum()), int(((t.e == 0) & (t.s == 1)).sum()), int(((t.e == 1) & (t.s == 1)).sum())
po = 1 - (eo + so) / len(t)
pe = t.e.mean() * t.s.mean() + (1 - t.e.mean()) * (1 - t.s.mean())
dis = t[t.e != t.s]
gap = (dis.PRIMARY_DILUTION - dis.AMYGDA_DILUTION).abs()
first_top = t.PRIMARY_DILUTION >= t.TOP - 1
R = dict(rows_plan_population=rows_plan, readings_with_mic=len(P), readings_both=len(t), both_above=both, worker_only=eo, software_only=so,
         kappa=(po - pe) / (1 - pe), disagreements=len(dis), disagreements_pct_of_any_above=100 * len(dis) / (both + eo + so),
         one_well_apart=int((gap == 1).sum()), quality_high_among_disagreements=int((dis.PHENOTYPE_QUALITY == 'HIGH').sum()),
         first_reading_at_or_above_U=int(first_top.sum()), first_reading_at_or_above_U_pct=100 * first_top.mean(),
         disagreements_in_first_reading_at_or_above_U=int((first_top & (t.e != t.s)).sum()),
         share_above_U=dict(worker=100 * t.e.mean(), software=100 * t.s.mean()))
t['A_both'] = ((t.e == 1) & (t.s == 1)).astype(int)
t['M_dis'] = (t.e != t.s).astype(int)
t['A_second'] = np.where(first_top, t.A_both, t.e)
t['M_second'] = ((t.e != t.s) & first_top).astype(int)
G = t.groupby(['DRUG', 'PLATE', 'site']).agg(n=('e', 'size'), A_worker=('e', 'sum'), A_software=('s', 'sum'), A_both=('A_both', 'sum'),
                                              M_disagree=('M_dis', 'sum'), A_second=('A_second', 'sum'), M_second=('M_second', 'sum')).reset_index()
for p in (0.9, 0.95, 0.99):
    k = round(100 * p)
    de = np.array([decision(a, 0, n, p) for a, n in zip(G.A_worker, G.n)])
    ds = np.array([decision(a, 0, n, p) for a, n in zip(G.A_software, G.n)])
    dm = np.array([decision(a, m, n, p) for a, m, n in zip(G.A_both, G.M_disagree, G.n)])
    d2 = np.array([decision(a, m, n, p) for a, m, n in zip(G.A_second, G.M_second, G.n)])
    G[f'worker_{k}'], G[f'software_{k}'], G[f'disagree_unclear_{k}'], G[f'second_top_{k}'] = de, ds, dm, d2
    opp = ((de == 'within') & (ds == 'above')) | ((de == 'above') & (ds == 'within'))
    R[f'P{k}'] = dict(units=len(G), worker_software_differ=int((de != ds).sum()), opposite=int(opp.sum()),
                      disagree_unclear={x: int((dm == x).sum()) for x in ('within', 'unresolved', 'above')},
                      worker={x: int((de == x).sum()) for x in ('within', 'unresolved', 'above')},
                      software={x: int((ds == x).sum()) for x in ('within', 'unresolved', 'above')},
                      worker_within_to_unresolved=int(((de == 'within') & (dm == 'unresolved')).sum()),
                      worker_above_to_unresolved=int(((de == 'above') & (dm == 'unresolved')).sum()),
                      second_top_equals_full=int((d2 == dm).sum()))
G.to_csv(O + 'second_reading.csv', index=False, lineterminator='\n')
json.dump(R, open(O + 'second_reading.json', 'w', encoding='utf-8', newline='\n'), indent=1)
print(json.dumps(R, indent=1))
