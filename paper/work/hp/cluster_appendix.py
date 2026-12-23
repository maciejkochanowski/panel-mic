"""Every number of docs/clustered_sampling_study.md, from the outputs of the clustered-sampling study and the NARMS and
CRyPTIC data.

Run from the folder paper/ after work/narms_prep.py, with the eight outputs of the study that are not included (README)
in work/hp/out/ and the raw CRyPTIC files in data/cryptic/. Writes cluster_store/cluster_appendix.json.

    python3 work/hp/cluster_appendix.py
"""
import json
import sys
import pathlib

import numpy as np
import pandas as pd

PAPER = pathlib.Path('.')
OUT = PAPER / 'cluster_store'
OUT.mkdir(parents=True, exist_ok=True)
O = PAPER / 'work/hp/out'
S = PAPER / 'cluster_store'

R = {}


def j(p):
    return json.loads(pathlib.Path(p).read_text())


# ----------------------------------------------------------------- 1. intra-state correlation
de = j(O / 'design_effect.json')
R['correlation'] = dict(
    rho=de['rho'], rho_upper95=de['rho_upper95'], states=de['states'],
    groups_informative=de['groups_informative'], groups_total=de['groups_total'],
    median_states_per_group=de['median_states_per_group'], rho_by_taxon=de['rho_by_taxon'])

# Drug classes. No class map exists in the repository, so this one is assigned here from the
# drug codes and recorded in full; it is the only part of S4 that is a judgement rather than a
# computation. TGC (tigecycline) is put with the tetracyclines as a tetracycline derivative.
CLASS = {
    'AMI': 'aminoglycosides', 'GEN': 'aminoglycosides', 'KAN': 'aminoglycosides', 'STR': 'aminoglycosides',
    'AMC': 'penicillins', 'AMP': 'penicillins', 'PEN': 'penicillins',
    'AXO': 'cephalosporins', 'CEP': 'cephalosporins', 'FOX': 'cephalosporins', 'TIO': 'cephalosporins',
    'MER': 'carbapenems',
    'CHL': 'phenicols', 'FFN': 'phenicols',
    'CIP': 'quinolones', 'NAL': 'quinolones',
    'AZI': 'macrolides', 'ERY': 'macrolides', 'TYL': 'macrolides',
    'TEL': 'ketolides',
    'CLI': 'lincosamides', 'LIN': 'lincosamides',
    'COT': 'folate-pathway inhibitors', 'FIS': 'folate-pathway inhibitors', 'SMX': 'folate-pathway inhibitors',
    'TET': 'tetracyclines', 'TGC': 'tetracyclines',
    'VAN': 'glycopeptides', 'DAP': 'lipopeptides', 'LZD': 'oxazolidinones', 'NIT': 'nitrofurans',
    'QDA': 'streptogramins', 'BAC': 'polypeptides', 'AVL': 'orthosomycins', 'FLA': 'phosphoglycolipids',
}

KEYS = ['PLATE', 'drug', 'taxon', 'SOURCE', 'YEAR']
df = pd.read_parquet(PAPER / 'data/narms_clean.parquet',
                     columns=KEYS + ['STATE', 'sign', 'micv', 'U'])
df['y'] = (((df.sign == '>') & (df.micv >= df.U)) | ((df.sign == '=') & (df.micv > df.U))
           | ((df.sign == '>') & (df.micv < df.U))).astype(int)
st = df.groupby(KEYS + ['STATE']).y.agg(['size', 'sum']).reset_index()

rows = []
for k, g in st.groupby(KEYS):
    ni, yi = g['size'].to_numpy(float), g['sum'].to_numpy(float)
    n, y, kk = ni.sum(), yi.sum(), len(ni)
    rec = dict(zip(KEYS, k), n=int(n), y=int(y), clusters=kk,
               m_tilde=(ni ** 2).sum() / n, X2=np.nan, dfree=0, n0=np.nan)
    if kk >= 2 and 0 < y < n:
        p = y / n
        rec['X2'] = float((((yi - ni * p) ** 2) / (ni * p * (1 - p))).sum())
        rec['dfree'] = kk - 1
        rec['n0'] = (n - (ni ** 2).sum() / n) / (kk - 1)
    rows.append(rec)
G = pd.DataFrame(rows)
I = G[G.dfree > 0].reset_index(drop=True)


def rho_hat(D):
    """Pooled moment estimator: sum(X2 - df) / sum(df (n0 - 1))."""
    den = (D.dfree * (D.n0 - 1)).sum()
    return float((D.X2 - D.dfree).sum() / den) if den > 0 else float('nan')


rho_all = rho_hat(I)
assert abs(rho_all - de['rho']) < 1e-12, (rho_all, de['rho'])
assert len(I) == de['groups_informative'] and len(G) == de['groups_total']

I = I.assign(klass=I.drug.map(CLASS))
assert I.klass.notna().all(), sorted(set(I.drug[I.klass.isna()]))
by_class = {}
for c, d in I.groupby('klass'):
    by_class[c] = dict(rho=rho_hat(d), groups=int(len(d)), drugs=sorted(d.drug.unique()),
                       isolates=int(d.n.sum()))
R['correlation']['rho_by_class'] = by_class
R['correlation']['class_map'] = CLASS
big = {c: v for c, v in by_class.items() if v['groups'] >= 50}
R['correlation']['class_range_ge50'] = dict(
    n_classes=len(big), lo=min(v['rho'] for v in big.values()), hi=max(v['rho'] for v in big.values()),
    lo_class=min(big, key=lambda c: big[c]['rho']), hi_class=max(big, key=lambda c: big[c]['rho']))
R['correlation']['taxon_range'] = dict(
    lo=min(de['rho_by_taxon'].values()), hi=max(de['rho_by_taxon'].values()),
    lo_taxon=min(de['rho_by_taxon'], key=de['rho_by_taxon'].get),
    hi_taxon=max(de['rho_by_taxon'], key=de['rho_by_taxon'].get))

# ----------------------------------------------------------------- 1b. decisions with each stratum's own correlation
# One pooled correlation is applied to every group. To see what that choice does, the MIC90 decisions are
# recomputed with the correlation of the group's own taxon, and of its own drug class, exactly as design_effect.py
# recomputes them with the pooled value (negative estimates set to 0, the pooled value where a stratum has none).
sys.path.insert(0, str(PAPER / 'work'))
from rule import decision                      # noqa: E402
from scipy.stats import beta as _beta          # noqa: E402

SLOPE = 1.2


def dec_deff(A, M, n, deff, p=0.9, a=0.025):
    da = 1.0 + SLOPE * (deff - 1.0)
    ne, x = n / deff, (A + M) / deff
    na, xa = n / da, A / da
    up = 1.0 if x >= ne else _beta.ppf(1 - a, x + 1, ne - x)
    lo = 0.0 if xa <= 0 else _beta.ppf(a, xa, na - xa + 1)
    return 'within' if up <= 1 - p else ('above' if lo > 1 - p else 'unresolved')


N = pd.read_csv(PAPER / 'data/narms_strata_audit.csv').merge(G[KEYS + ['m_tilde']], on=KEYS, how='left')
assert N.m_tilde.notna().all() and len(N) == de['groups_total']
base = [decision(a, m, n, 0.9) for a, m, n in zip(N.A, N.M, N.n)]


def recompute(rho_row):
    deff = 1 + (N.m_tilde - 1) * rho_row.clip(lower=0.0)
    new = [dec_deff(a, m, n, d) for a, m, n, d in zip(N.A, N.M, N.n, deff)]
    return dict(changed=int(sum(b != x for b, x in zip(base, new))),
                within_lost=int(sum(b == 'within' and x != 'within' for b, x in zip(base, new))),
                above_lost=int(sum(b == 'above' and x != 'above' for b, x in zip(base, new))),
                reversals=int(sum({b, x} == {'within', 'above'} for b, x in zip(base, new))),
                deff_max=float(deff.max()))


rho_tax = N.taxon.map(de['rho_by_taxon']).fillna(rho_all)
rho_cls = N.drug.map(CLASS).map({c: v['rho'] for c, v in by_class.items()}).fillna(rho_all)
R['strata_decisions'] = dict(
    pooled=recompute(pd.Series(rho_all, index=N.index)),
    by_taxon=recompute(rho_tax), by_class=recompute(rho_cls),
    taxa_without_rho=sorted(set(N.taxon) - set(de['rho_by_taxon'])))
assert R['strata_decisions']['pooled']['changed'] == de['estimate']['changed']

# ----------------------------------------------------------------- 2. CRyPTIC laboratories
# The same estimator with laboratories in place of states: one group per drug and plate of the
# primary analysis, clusters are the contributing CRyPTIC laboratories, outcome a reading above
# or unclear at the top of the panel.
au = pd.read_csv(O / 'cryptic_audit.csv')
au = au[(au.variant == 'primary') & (au.percentile == 0.90)] if 'percentile' in au.columns else au[au.variant == 'primary']
au = au.drop_duplicates(['drug', 'plate', 'site'])
crows = []
for (drug, plate), g in au.groupby(['drug', 'plate']):
    ni = g.n.to_numpy(float)
    yi = (g.A + g.M).to_numpy(float)
    n, y, kk = ni.sum(), yi.sum(), len(ni)
    rec = dict(drug=drug, plate=plate, n=int(n), y=int(y), clusters=kk,
               m_tilde=(ni ** 2).sum() / n, X2=np.nan, dfree=0, n0=np.nan)
    if kk >= 2 and 0 < y < n:
        p = y / n
        rec['X2'] = float((((yi - ni * p) ** 2) / (ni * p * (1 - p))).sum())
        rec['dfree'] = kk - 1
        rec['n0'] = (n - (ni ** 2).sum() / n) / (kk - 1)
    crows.append(rec)
C = pd.DataFrame(crows)
CI = C[C.dfree > 0].reset_index(drop=True)
rho_lab = rho_hat(CI)
rng = np.random.default_rng(20261217)
bl = np.array([rho_hat(CI.iloc[rng.integers(0, len(CI), len(CI))]) for _ in range(2000)])
rho_lab_hi = float(np.quantile(bl, 0.975))
# design effect of a consortium-wide statement, from each group's own cluster sizes
d_lab = 1 + (CI.m_tilde - 1) * max(rho_lab, 0.0)
R['cryptic_labs'] = dict(
    laboratories=int(au.site.nunique()), groups_total=int(len(C)), groups_informative=int(len(CI)),
    isolates=int(C.n.sum()), median_labs_per_group=float(C.clusters.median()),
    rho=rho_lab, rho_upper95=rho_lab_hi,
    deff_median=float(d_lab.median()), deff_max=float(d_lab.max()),
    m_tilde_median=float(CI.m_tilde.median()), m_tilde_max=float(CI.m_tilde.max()),
    bootstrap=2000, seed=20261217)

# ----------------------------------------------------------------- 3. design effects, decisions
R['design_effects'] = dict(estimate=de['estimate'], upper95=de['upper95'], above_slope=de['above_slope'])

# ----------------------------------------------------------------- 4. models and grids
eq = pd.read_csv(O / 'cluster_equal.csv')
na = pd.read_csv(O / 'cluster_narms.csv.gz')
R['grids'] = dict(
    equal_rows=int(len(eq)), equal_variants=sorted(eq.variant.astype(str).unique()),
    equal_models=sorted(int(x) for x in eq.model.unique()),
    equal_k=[int(eq.k.min()), int(eq.k.max())], equal_m=[int(eq.m.min()), int(eq.m.max())],
    equal_n=[int(eq.n.min()), int(eq.n.max())],
    rho_grid=sorted(float(x) for x in eq.rho.unique()), p_grid=sorted(float(x) for x in eq.p.unique()),
    alpha_grid=sorted(float(x) for x in eq.alpha.unique()),
    narms_rows=int(len(na)), narms_groups=int(na.gid.nunique()),
    narms_variants=sorted(na.variant.astype(str).unique()))

# ----------------------------------------------------------------- 5. verification gates
_CC = j(O / 'cluster_checks.json') if (O / 'cluster_checks.json').exists() else {}


def gate(n):
    f = S / f'check_{n}.json'
    return j(f) if f.exists() else _CC[n]


R['gates'] = {n: gate(n) for n in ['V0', 'V1', 'V2', 'V3', 'V4', 'V5', 'V6', 'V7', 'V8', 'V9', 'bound', 'selftest']}
R['gates_source'] = 'cluster_store' if (S / 'check_V0.json').exists() else 'cluster_checks.json'
R['gates_all_passed'] = _CC.get('all_gates_passed')
R['gates']['V1'] = {k: v for k, v in R['gates']['V1'].items() if not isinstance(v, list)}
R['gates']['V5'] = {k: v for k, v in R['gates']['V5'].items() if not isinstance(v, list)}
R['gates']['V8'] = {k: v for k, v in R['gates']['V8'].items() if not isinstance(v, (list, dict))}


def err_summary(D, label):
    """Rows where an exact error exceeds alpha, by side and model."""
    out = dict(label=label, rows=int(len(D)))
    for side in ['within', 'above']:
        r = D[f'ratio_{side}']
        out[side] = dict(max_ratio=float(r.max()), exceed=int((r > 1).sum()),
                         exceed_model1=int(((r > 1) & (D.model == 1)).sum()),
                         exceed_model2=int(((r > 1) & (D.model == 2)).sum()),
                         max_model1=float(r[D.model == 1].max()), max_model2=float(r[D.model == 2].max()))
    return out


vt = str(eq.variant.iloc[0])
true_lab = 'true' if 'true' in set(eq.variant.astype(str)) else vt
R['error_design_effect_alone'] = dict(
    equal=err_summary(eq[eq.variant.astype(str) == true_lab], 'equal grid, D alone'),
    narms=err_summary(na[na.variant.astype(str) == true_lab], 'NARMS structures, D alone'))

# ----------------------------------------------------------------- 6. remedies and the factor 1.2
rem = j(O / 'cluster_remedy.json')
rem2 = j(O / 'cluster_remedy2.json')

# R1 (Korn-Graubard degrees of freedom), R2 (minimum number of clusters), R1 + R2, R3 (c D on both sides)
keep = ['remedy', 'parameter', 'scenarios', 'violations', 'max_ratio', 'no_decision',
        'violations_model1', 'violations_model2', 'restores']
R['remedies_123'] = dict(
    trigger={k: v for k, v in rem['trigger'].items() if k != 'region'},
    trigger_region=rem['trigger']['region'],
    assessment=[{k: a.get(k) for k in keep} for a in rem['assessment']],
    r3_smallest_c=rem['r3_smallest_c'], r3_smallest_c_subsets=rem['r3_smallest_c_subsets'],
    least_costly=rem['least_costly'], restoring=rem['restoring'])

# R4: W unchanged, B from an inflated design effect. Family a: c D (not continuous at D = 1).
# Family b: 1 + c (D - 1) (continuous at D = 1, so a group with no clustering keeps the exact rule).
R['remedy_4'] = dict(definition=rem2['definition'], smallest=rem2['smallest'],
                     threshold_recheck=rem2['threshold_recheck'], paper_effects=rem2['paper_effects'])

r2 = pd.read_csv(O / 'cluster_remedy2.csv.gz')
fam = {}
for f, d in r2.groupby('family'):
    rows_f = []
    for c, dd in d.groupby('parameter'):
        rows_f.append(dict(parameter=float(c), rows=int(len(dd)),
                           max_ratio_within=float(dd.ratio_within.max()),
                           max_ratio_above=float(dd.ratio_above.max()),
                           exceed=int(((dd.ratio_within > 1) | (dd.ratio_above > 1)).sum())))
    rows_f.sort(key=lambda r: r['parameter'])
    ok = [r['parameter'] for r in rows_f if r['exceed'] == 0]
    fam[str(f)] = dict(by_parameter=rows_f, smallest_restoring=min(ok) if ok else None)
R['remedy_families'] = fam
R['remedy2_rows'] = int(len(r2))

# the exceedances all sit at one confidence level and only on the 'above' side: record where
t = eq[eq.variant.astype(str) == 'true']
R['error_design_effect_alone']['equal']['by_alpha'] = {
    str(a): int((t[t.alpha == a].ratio_above > 1).sum()) for a in sorted(t.alpha.unique())}
R['error_design_effect_alone']['equal']['exceed_with_D_in_1_100'] = int(
    ((t.ratio_above > 1) & t.D_in_1_100).sum())
tn = na[na.variant.astype(str) == 'true']
R['error_design_effect_alone']['narms']['by_alpha'] = {
    str(a): int((tn[tn.alpha == a].ratio_above > 1).sum()) for a in sorted(tn.alpha.unique())}

# ----------------------------------------------------------------- 6b. the shipped rule is the evaluated one
# Panel-MIC's 'above' threshold against the stored threshold of family b with c' = 1.2, on the same random
# rows the repository's gate V10 uses. The gate compares the two design effects for exact equality, which the
# order of the floating-point operations does not give, so the agreement is reported here to a tolerance.
import panel_mic                                                   # noqa: E402
from panel_mic.wording import ABOVE_SLOPE, _B, above_design_effect  # noqa: E402

Xb = pd.read_csv(O / 'cluster_remedy2.csv.gz', usecols=['family', 'parameter', 'n', 'p', 'alpha', 'D', 'D_for_B', 'B'],
                 float_precision='round_trip')
Xb = Xb[(Xb.family == 'b') & (Xb.parameter == ABOVE_SLOPE)]
Sb = Xb.sample(n=5000, random_state=20261207)
B_ship = np.array([int(_B(int(n), float(p), float(a), float(d)))
                   for n, p, a, d in zip(Sb.n, Sb.p, Sb.alpha, Sb.D)])
d_ship = np.array([above_design_effect(float(d)) for d in Sb.D])
d_store = Sb.D_for_B.to_numpy(float)
ulps = np.abs(d_ship - d_store) / np.spacing(np.abs(d_store))
R['shipped_rule'] = dict(
    panel_mic=panel_mic.__version__, above_slope=float(ABOVE_SLOPE),
    rows_family_b=int(len(Xb)), sampled=int(len(Sb)),
    threshold_mismatches=int((Sb.B.to_numpy() != B_ship).sum()),
    design_effect_exact_mismatches=int((d_ship != d_store).sum()),
    design_effect_max_ulps=float(ulps.max()),
    design_effect_max_relative=float((np.abs(d_ship - d_store) / np.abs(d_store)).max()),
    D_max=float(Sb.D.max()), n_max=int(Sb.n.max()))

# ----------------------------------------------------------------- 7. critical design effects
R['critical_design_effects'] = j(O / 'robustness_bounds.json')

# ----------------------------------------------------------------- 8. scope
R['scope'] = dict(
    equal_cases=int(len(eq)), narms_cases=int(len(na)),
    remedy_cases=int(len(r2)),
    narms_structures=int(na.gid.nunique()),
    pmf_checks=int(R['gates']['V6']['cases']),
    monotonicity_comparisons=int(R['gates']['V7']['comparisons']),
    thresholds=int(R['gates']['V4']['thresholds']))

(OUT / 'cluster_appendix.json').write_text(json.dumps(R, indent=1, default=float))
print('rho all', rho_all)
print('rho by class (>=50 groups):', json.dumps(R['correlation']['class_range_ge50'], indent=1))
print('cryptic labs:', json.dumps(R['cryptic_labs'], indent=1))
print('D alone:', json.dumps(R['error_design_effect_alone'], indent=1))
print('families:', json.dumps({k: v['smallest_restoring'] for k, v in fam.items()}))
print('wrote', OUT / 'cluster_appendix.json')
