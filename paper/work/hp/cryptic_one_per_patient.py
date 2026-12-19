"""CRyPTIC: one isolate per patient (S3 Appendix).

The rule assumes independent isolates, and some CRyPTIC patients contributed more than one isolate. The isolate
identifier UNIQUEID reads site.XX.subj.<patient>.lab.<laboratory>.iso.<number>, so the patient is the site together
with subj. In every group of the primary analysis (drug, plate design, laboratory), a patient with several isolates
is kept once. Which isolate is kept can matter, so two results are given:
 - first isolate: the isolate of the patient that comes first in the sorted UNIQUEID;
 - every choice: n is the number of patients whichever isolate is kept, and the count above U lies between A_min (a
   patient counts above U only if all of its isolates are above U) and A_max (if any of them is). The decision is
   monotone in the count above U at fixed n and M = 0, so a decision that is the same at A_min and at A_max is the
   same for every choice of isolates.
Readings above U are counted as in the primary analysis (cryptic_analysis.long_table and counts, variant 'primary'),
and the decisions are those of rule.py (Panel-MIC, alpha 0.025 per tail) for MIC90, P95 and P99.

Checks; any failure stops the script:
 - the two raw CRyPTIC files have their recorded SHA-256 checksums;
 - every UNIQUEID of the population of the plan has the form above;
 - n, A and the decision of every group and percentile with all isolates equal work/hp/out/cryptic_audit.csv
   (primary counting).
Writes work/hp/out/cryptic_one_per_patient.json (summary) and cryptic_one_per_patient.csv (one row per group and
percentile)."""
import hashlib
import json
import sys

import pandas as pd

sys.path.insert(0, './work')
sys.path.insert(0, './work/hp')
from rule import decision  # noqa: E402
from cryptic_load import load, DRUGS, D  # noqa: E402
from cryptic_analysis import long_table, counts, U5, U6, PS  # noqa: E402

O = './work/hp/out/'
INPUTS = [('CRyPTIC_reuse_table_20240917.csv', 'f785ae87f2bfb7f39f08d2ca2618a1925a290c39bfdfd5a535995b1827541c1b'),
          ('cryptic-index_20231027.json', '08d72d7c70f9ee778cd98621b87ca60b6f4947d006a5020541c02b8c37f71845')]
for name, digest in INPUTS:
    with open(D + name, 'rb') as fh:
        assert hashlib.sha256(fh.read()).hexdigest() == digest, f'{name}: SHA-256 differs from the recorded one'

d = load()
d = d[d.PLATE.notna()].copy()
parts = d.UNIQUEID.str.extract(r'^(site\.\d+)\.subj\.([^.]+)\.lab\.([^.]+)\.iso\.(\d+)$')
assert parts.notna().all().all(), 'a UNIQUEID is not of the form site.XX.subj.S.lab.L.iso.N'
d['patient'] = parts[0] + '|' + parts[1]
per_patient = d.groupby('patient').size()

# long_table keeps no identifier; it is added here in the row order of long_table (drug by drug, rows in file order)
L = long_table(d)
ids = [u for g in DRUGS for u in d.loc[d[g + '_MIC'].notna(), 'UNIQUEID']]
assert len(ids) == len(L)
L['UNIQUEID'] = ids
L['patient'] = L.UNIQUEID.map(d.set_index('UNIQUEID').patient)
L['U'] = [(U5 if pl == 'UKMYC5' else U6)[g] for pl, g in zip(L.plate, L.drug)]
L['above'] = (L['sign'] == '>') | ((L['sign'] == '=') & (L.mic > L.U + 1e-9))

aud = pd.read_csv(O + 'cryptic_audit.csv')
aud = aud[aud.variant == 'primary'].set_index(['drug', 'plate', 'site', 'p'])
rows = []
for (g, pl, site), sub in L.groupby(['drug', 'plate', 'site']):
    n_all, a_all, _ = counts(sub, sub.U.iloc[0], 'primary')
    assert a_all == int(sub.above.sum())
    first = sub.sort_values('UNIQUEID').drop_duplicates('patient')
    pat = sub.groupby('patient').above.agg(['all', 'any', 'size'])
    a_first, a_min, a_max = int(first.above.sum()), int(pat['all'].sum()), int(pat['any'].sum())
    for p in PS:
        ref = aud.loc[(g, pl, site, p)]
        dec_all = decision(a_all, 0, n_all, p)
        assert (int(ref.n), int(ref.A), ref.status) == (n_all, a_all, dec_all), f'{g} {pl} {site} {p}: differs from cryptic_audit.csv'
        rows.append(dict(drug=g, plate=pl, site=site, p=p, n=n_all, A=a_all, patients=len(pat),
                         patients_with_several=int((pat['size'] > 1).sum()), A_first=a_first, A_min=a_min, A_max=a_max,
                         decision=dec_all, decision_first=decision(a_first, 0, len(pat), p),
                         decision_A_min=decision(a_min, 0, len(pat), p), decision_A_max=decision(a_max, 0, len(pat), p)))
T = pd.DataFrame(rows)
assert len(T) == len(aud), 'groups differ from cryptic_audit.csv'
T.to_csv(O + 'cryptic_one_per_patient.csv', index=False, lineterminator='\n')

R = dict(isolates=len(d), patients=len(per_patient), patients_with_several=int((per_patient > 1).sum()),
         isolates_of_patients_with_several=int(per_patient[per_patient > 1].sum()),
         most_isolates_of_one_patient=int(per_patient.max()), groups=len(T) // len(PS),
         readings=len(L), readings_first_isolate=int(len(L.drop_duplicates(['drug', 'plate', 'site', 'patient']))))
for p in PS:
    t = T[T.p == p]
    ch = t[t.decision_first != t.decision]
    R[f'P{round(100 * p)}'] = dict(
        groups=len(t), groups_with_a_patient_of_several_isolates=int((t.patients_with_several > 0).sum()),
        changed_first_isolate=len(ch),
        changes_first_isolate={f'{a}->{b}': int(c) for (a, b), c in ch.groupby(['decision', 'decision_first']).size().items()},
        same_for_every_choice=int((t.decision_A_min == t.decision_A_max).sum()),
        can_change_with_the_choice=int(((t.decision_A_min != t.decision) | (t.decision_A_max != t.decision)).sum()))
json.dump(R, open(O + 'cryptic_one_per_patient.json', 'w', encoding='utf-8', newline='\n'), indent=1)
print(json.dumps(R, indent=1))
