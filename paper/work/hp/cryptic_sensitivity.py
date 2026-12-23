"""CRyPTIC: the 1,221 isolates without a plate image, and the effect of missing readings (S2 Appendix).

Population of the plan. The plan (ANALYSIS_PLAN_CRyPTIC.md) takes the plate design from the plate image file name in
the sample index (cryptic-index_20231027.json) and excludes the 1,221 isolates without a plate image. The phenotype
table (UKMYC_PHENOTYPES.csv.gz) records the plate design (PLATEDESIGN) of every isolate, these 1,221 included. The
script checks that PLATEDESIGN equals the plate of the image name for every included isolate, then counts every
site x plate x drug unit twice: in the population of the plan, and in all isolates with the plate design of
PLATEDESIGN. A reading is above U when it is '>' or a numeric value above the ceiling of its plate (as
cryptic_recount.py). n and A of the population of the plan must equal work/hp/out/cryptic_audit.csv (primary counting)
in every unit. Decisions are those of rule.py (Panel-MIC, alpha 0.025 per tail) for MIC90, P95 and P99.

Missing readings. A reading is missing when the MIC column of the drug is empty for an isolate of the unit (k readings
of n + k possible). Were all k missing readings at or below U, the unit would have n + k isolates and A above U; were
all above U, n + k and A + k. The decision is monotone in the count above U at fixed n, so a missing reading can change
the decision of a unit only if one of these two extremes changes it; the script counts these units (exact worst case).

Writes work/hp/out/cryptic_sensitivity.csv (one row per unit of either population, with n, A, k and the decisions) and
work/hp/out/cryptic_sensitivity.json (summary).
"""
import json
import sys

import pandas as pd

sys.path.insert(0, './work')
sys.path.insert(0, './work/hp')
from rule import decision  # noqa: E402
from cryptic_load import load, DRUGS, D  # noqa: E402

CEIL = {'UKMYC5': dict(AMI=8, BDQ=2, CFZ=4, DLM=1, EMB=8, ETH=8, INH=1.6, KAN=16, LEV=8, LZD=2, MXF=4, RIF=4, RFB=2),
        'UKMYC6': dict(AMI=16, BDQ=1, CFZ=2, DLM=0.5, EMB=32, ETH=8, INH=12.8, KAN=16, LEV=8, LZD=4, MXF=4, RIF=8, RFB=2)}
PS = (0.9, 0.95, 0.99)
O = './work/hp/out/'

d = load()
P = pd.read_csv(D + 'UKMYC_PHENOTYPES.csv.gz', usecols=['UNIQUEID', 'PLATEDESIGN'], low_memory=False)
pdes = P.dropna().drop_duplicates().groupby('UNIQUEID').PLATEDESIGN.agg(lambda s: '|'.join(sorted(set(s.astype(str)))))
d['PLATEDESIGN'] = d.UNIQUEID.map(pdes)
d['site'] = d.UNIQUEID.str.split('.subj').str[0]
inc, exc = d[d.PLATE.notna()], d[d.PLATE.isna()]
assert (inc.PLATE == inc.PLATEDESIGN).all(), 'PLATEDESIGN differs from the plate of the image name'
assert exc.PLATEDESIGN.isin(['UKMYC5', 'UKMYC6']).all(), 'an excluded isolate has no single plate design'


def units(plate_col):
    rows = []
    for (pl, site), g in d[d[plate_col].isin(['UKMYC5', 'UKMYC6'])].groupby([plate_col, 'site']):
        for dr in DRUGS:
            s = g[dr + '_MIC']
            obs = s.dropna().astype(str).str.strip()
            gt, le = obs.str.startswith('>'), obs.str.startswith('<=')
            val = pd.to_numeric(obs.str.replace('<=', '', regex=False).str.replace('>', '', regex=False))
            A = int((gt | (~le & (val > CEIL[pl][dr] + 1e-9))).sum())
            if len(obs):
                rows.append(dict(drug=dr, plate=pl, site=site, n=len(obs), A=A, k=int(s.isna().sum())))
    return pd.DataFrame(rows)


def worst(u, p):
    """Units whose decision some assignment of the missing readings changes."""
    return [r.k > 0 and (decision(r.A, 0, r.n + r.k, p) != decision(r.A, 0, r.n, p)
                         or decision(r.A + r.k, 0, r.n + r.k, p) != decision(r.A, 0, r.n, p)) for r in u.itertuples()]


plan, full = units('PLATE'), units('PLATEDESIGN')
aud = pd.read_csv(O + 'cryptic_audit.csv')
aud = aud[(aud.variant == 'primary') & (aud.p == 0.9)]
chk = plan.merge(aud[['drug', 'plate', 'site', 'n', 'A']], on=['drug', 'plate', 'site'], how='outer', suffixes=('', '_audit'))
assert len(chk) == len(aud) == len(plan) and ((chk.n == chk.n_audit) & (chk.A == chk.A_audit)).all(), 'plan population differs from cryptic_audit.csv'

for u in (plan, full):
    for p in PS:
        u[f'decision_{round(100 * p)}'] = [decision(r.A, 0, r.n, p) for r in u.itertuples()]
        u[f'missing_can_change_{round(100 * p)}'] = worst(u, p)
U = plan.merge(full, on=['drug', 'plate', 'site'], how='outer', suffixes=('_plan', '_all'))
U.to_csv(O + 'cryptic_sensitivity.csv', index=False, lineterminator='\n')

both = U[U.n_plan.notna()]
R = dict(excluded_isolates=len(exc), excluded_by_plate=exc.PLATEDESIGN.value_counts().to_dict(),
         excluded_by_site=exc.site.value_counts().to_dict(),
         excluded_mic_readings=int(exc[[g + '_MIC' for g in DRUGS]].notna().sum().sum()),
         included_isolates=len(inc), platedesign_agrees_with_image=len(inc),
         plan=dict(units=len(plan), readings=int(plan.n.sum()), missing=int(plan.k.sum()), possible=int(plan.n.sum() + plan.k.sum()),
                   missing_pct=100 * plan.k.sum() / (plan.n.sum() + plan.k.sum())),
         all=dict(isolates=int(d.PLATEDESIGN.isin(['UKMYC5', 'UKMYC6']).sum()), units=len(full), readings=int(full.n.sum()),
                  missing=int(full.k.sum())),
         new_units=dict(count=int(U.n_plan.isna().sum()), sites=sorted(U[U.n_plan.isna()].site.unique()),
                        plates=U[U.n_plan.isna()].plate.value_counts().to_dict(), max_n=int(U[U.n_plan.isna()].n_all.max())))
for p in PS:
    k = round(100 * p)
    a, b = both[f'decision_{k}_plan'], both[f'decision_{k}_all']
    R[f'P{k}'] = dict(changed_existing=int((a != b).sum()),
                      changes={f'{x}->{y}': int(c) for (x, y), c in pd.Series(list(zip(a[a != b], b[a != b]))).value_counts().items()},
                      missing_can_change_plan=int(plan[f'missing_can_change_{k}'].sum()),
                      missing_can_change_all=int(full[f'missing_can_change_{k}'].sum()))
json.dump(R, open(O + 'cryptic_sensitivity.json', 'w', encoding='utf-8', newline='\n'), indent=1)
print(json.dumps(R, indent=1))
