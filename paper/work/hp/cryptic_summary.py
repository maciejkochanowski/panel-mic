"""Summary of the CRyPTIC gate and audits (out/cryptic_results.json), read by results.py.

Written whole from zero: the gate (cryptic_gate.py), the audits (out/cryptic_audit.csv), the change of the decisions
at the extended or contracted ceiling (out/cryptic_info.csv), the prior predictions (out/cryptic_prior.csv), the
guarantees check (guarantees.py, run on import) and the independent recount (out/recount.json, written by
cryptic_recount.py, which must run first). An existing out/cryptic_results.json must agree exactly."""
import json
import os

import pandas as pd

from cryptic_gate import t as GATE  # gate table computed on import
from cryptic_load import load
from guarantees import bad as GUARANTEE_VIOLATIONS  # exhaustive check run on import

O = './work/hp/out/'
CHANGES = ('extension', 'contraction')
PS = (0.9, 0.95, 0.99)
OLD = ('within', 'unresolved: readings above U', 'above', 'unresolved: too few isolates')
A = pd.read_csv(O + 'cryptic_audit.csv')
d = load()
res = dict(
    gate=dict(per_drug_total_minus_published=int(GATE.d_total.unique()[0]) if GATE.d_total.nunique() == 1 else GATE.d_total.tolist(),
              high_quality_diff_range=[int(GATE.d_high.min()), int(GATE.d_high.max())],
              resistant_exact={r.drug: int(r.R) for r in GATE.itertuples() if pd.notna(r.pub_R) and r.R == r.pub_R}),
    n_isolates_with_plate=int(d.PLATE.notna().sum()),
    n_units_per_plate=int(A[(A.variant == 'primary') & (A.p == 0.9)].groupby('plate').size().iloc[0]),
)
for v in ('primary', 'S1', 'S2'):
    res['audit_' + v] = {str(p): A[(A.variant == v) & (A.p == p)].status.value_counts().to_dict() for p in PS}

# decisions at the old ceiling against those at the new ceiling, same isolates (primary readings)
I = pd.read_csv(O + 'cryptic_info.csv')
I = I[I.variant == 'primary']
assert set(I.change) <= set(CHANGES) and set(I.p) <= set(PS) and set(I.old) <= set(OLD)
info = {}
for chg in CHANGES:
    for p in PS:
        for old in OLD:
            g = I[(I.change == chg) & (I.p == p) & (I.old == old)]
            if len(g):
                info[f'{chg}|{p}|{old}'] = g.new.value_counts().to_dict()
assert sum(sum(v.values()) for v in info.values()) == len(I)
res['info_primary'] = info

# prior predictions for UKMYC6 from UKMYC5 (MIC90): a predicted 'unresolved: ...' agrees with 'unresolved'
P = pd.read_csv(O + 'cryptic_prior.csv')
P = P[(P.variant == 'primary') & (P.p == 0.9)].copy()
P['agree'] = [a.split(':')[0] == b for a, b in zip(P.pred, P.outcome)]
shift = (P.share6_above_U5 - P.share5_above_U5).abs()
res['prior_primary_mic90'] = dict(
    agree=int(P.agree.sum()), units=len(P),
    by_change={k: dict(sum=int(g.agree.sum()), count=len(g)) for k, g in P.groupby('change')},
    exploratory_stable_le2pp=dict(sum=int(P[shift <= 0.02].agree.sum()), count=int((shift <= 0.02).sum())),
    exploratory_shift_gt5pp=dict(sum=int(P[shift > 0.05].agree.sum()), count=int((shift > 0.05).sum())))

# independent checks
res['guarantees_violations_n1_1000'] = int(GUARANTEE_VIOLATIONS)
M = A[(A.variant == 'primary') & (A.p == 0.9)]
mine = {f'{r.drug}|{r.plate}|{r.site}': [int(r.n), int(r.A)] for r in M.itertuples()}
recount = json.load(open(O + 'recount.json', encoding='utf-8'))
res['independent_recount_mismatches'] = len(set(mine) ^ set(recount)) + sum(mine[k] != recount[k] for k in mine if k in recount)

if os.path.exists(O + 'cryptic_results.json'):  # earlier run: must agree exactly
    old = json.load(open(O + 'cryptic_results.json', encoding='utf-8'))
    assert sorted(old) == sorted(res), (sorted(old), sorted(res))
    for k in res:
        assert json.dumps(old[k], sort_keys=True) == json.dumps(res[k], sort_keys=True), k
json.dump(res, open(O + 'cryptic_results.json', 'w', encoding='utf-8', newline='\n'), indent=1)
print('cryptic_results.json written:', sorted(res))
