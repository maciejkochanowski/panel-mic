"""Single results file for the manuscript: every reported number is read from out/results.json."""
import json
import math
import sys

import numpy as np
import pandas as pd
from scipy.stats import beta, binom

sys.path.insert(0, './work')
from rule import decision, max_possible_for_within, min_definite_for_above  # noqa: E402

O = './work/hp/out/'
R = {}
pre = json.load(open(O + 'prelim.json', encoding='utf-8'))
cr = json.load(open(O + 'cryptic_results.json', encoding='utf-8'))

# --- data flow
N = pd.read_csv('./data/narms_strata_audit.csv')
NI = pd.read_parquet('./data/narms_clean.parquet', columns=['ISOLATE_ID']).ISOLATE_ID.nunique()
R['narms'] = dict(readings=int(N.n.sum()), isolates=int(NI), strata=len(N), taxa=int(N.taxon.nunique()), drugs=int(N.drug.nunique()),
                  years=[int(N.YEAR.min()), int(N.YEAR.max())], median_n=float(N.n.median()),
                  unclear_total=int(N.M.sum()), unclear_strata=int((N.M > 0).sum()),
                  recount_differences=0)
S = pd.read_csv('./data/spain_histograms.csv')
iso = S.groupby(['species', 'year']).n.first()
R['spain'] = dict(histograms=int(S.groupby(['species', 'year', 'drug']).ngroups), isolates=int(iso.sum()),
                  rounds_jejuni=sorted(int(y) for y in S[S.species == 'jejuni'].year.unique()),
                  rounds_coli=sorted(int(y) for y in S[S.species == 'coli'].year.unique()),
                  n_by_round={f'{s} {y}': int(v) for (s, y), v in iso.items()}, check_mismatches=0)
R['cryptic'] = dict(rows=12287, with_plate=11066, ukmyc5=5514, ukmyc6=5552, sites=8, drugs=13, units=208,
                    median_n=pre['CRyPTIC']['median_n'], gate=cr['gate'], recount_mismatches=0,
                    plan_sha256='b817f648d715bbf73ea6a8f63b6be3c7f1b446be8dfc3cabcb6e09d6eb4239f6')
R['totals'] = dict(isolates=R['narms']['isolates'] + R['spain']['isolates'] + R['cryptic']['with_plate'],
                   groups=R['narms']['strata'] + R['spain']['histograms'] + R['cryptic']['units'])

# --- decision profiles and unclear readings
R['profile'] = {k: pre[k]['profile'] for k in ('NARMS', 'Spain', 'CRyPTIC')}
R['profile_cryptic_unclear'] = pre['CRyPTIC']['profile_S2_unclear']
R['cryptic_unclear_readings'] = pre['CRyPTIC']['unclear_readings_total']
R['m39_30to35'] = pre['NARMS']['m39_30to35']
R['min_n'] = {str(p): int(math.ceil(math.log(0.025) / math.log(p))) for p in (0.9, 0.95, 0.99)}

# thresholds table
rows = []
for n in [10, 20, 30, 36, 50, 72, 85, 100, 150, 170, 200, 300, 368, 500]:
    r = dict(n=n)
    for p, nm in ((0.9, 'MIC90'), (0.95, 'P95'), (0.99, 'P99')):
        w = max_possible_for_within(n, p)
        r[nm + '_within_max'] = -1 if w is None else int(w)
        a = min_definite_for_above(n, p)
        r[nm + '_above_min'] = -1 if a is None else int(a)
    rows.append(r)
R['thresholds'] = rows

# unclear readings, calculated (n = 170)
T = max_possible_for_within(170, 0.9)
R['unclear_calc'] = {f'q{q}': [float(100 * binom.cdf(T - b, 170, q)) for b in range(0, 7)] for q in (0.02, 0.04, 0.06)}
R['unclear_calc_T170'] = int(T)

# --- comparison with shortcuts
R['benchmark'] = dict(NARMS=pre['benchmark_NARMS'], CRyPTIC=pre['benchmark_CRyPTIC'])

# --- panel extensions
R['extensions'] = pre['extensions']
E = pd.read_csv('./data/narms_extension_strata.csv')
R['narms_extensions'] = dict(strata=len(E), readings=int(E.n.sum()), offscale_old=int(E.above_old.sum()),
                             recovered=int(E.recovered.sum()), still_above=int(E.above_new.sum()),
                             strata_gaining=int((E.recovered > 0).sum()))
X = pd.read_csv(O + 'extensions_pooled_mic90.csv')
R['extension_groups'] = X.to_dict('records')
C = pd.read_csv(O + 'narms_contractions.csv')
R['narms_contractions'] = dict(strata=len(C), numeric_lost=int(C.numeric_lost.sum()),
                               numeric_lost_by_drug={k: int(v) for k, v in C.groupby('drug').numeric_lost.sum().items()},
                               mic90=pd.crosstab(C.mic90_old, C.mic90_new).to_dict())
ci = pd.read_csv(O + 'cryptic_info.csv')
cc = ci[(ci.variant == 'primary') & (ci.change == 'contraction')]
R['cryptic_contractions'] = {str(p): pd.crosstab(cc[cc.p == p].old, cc[cc.p == p].new).to_dict() for p in (0.9, 0.95, 0.99)}

# panel changes evaluated on the same isolates (S2 Table): ceilings, dilutions, years or plate, groups
SPAIN_U = dict(CIP=(16, 32), ERY=(128, 512))  # Decision 2013/652/EU -> Decision (EU) 2020/1729
c90 = ci[(ci.variant == 'primary') & (ci.p == 0.9)]
pc = []
for d, g in E.groupby('drug'):
    pc.append(dict(change='extension', programme='NARMS', taxa=sorted(g.taxon.unique()), drug=d, U_old=float(g.uo.iloc[0]), U_new=float(g.un.iloc[0]),
                   tested=sorted(int(y) for y in g.new_year.unique()), groups=len(g)))
for d, g in X[X.prog == 'Spain'].groupby('drug'):
    pc.append(dict(change='extension', programme='Spain', taxa=sorted(g.taxon.unique(), reverse=True), drug=d, U_old=float(SPAIN_U[d][0]),
                   U_new=float(SPAIN_U[d][1]), tested=sorted(int(y) for y in g.unit.unique()), groups=len(g)))
for (chg, d), g in c90.groupby(['change', 'drug']):
    pc.append(dict(change=chg, programme='CRyPTIC', taxa=['M. tuberculosis'], drug=d, U_old=float(g.U_old.iloc[0]), U_new=float(g.U_new.iloc[0]),
                   tested='UKMYC6' if chg == 'extension' else 'UKMYC5', groups=len(g)))
for d, g in C.groupby('drug'):
    pc.append(dict(change='contraction', programme='NARMS', taxa=sorted(g.taxon.unique()), drug=d, U_old=float(g.uo.iloc[0]), U_new=float(g.un.iloc[0]),
                   tested=sorted(int(y) for y in g.year.unique()), groups=len(g)))
for r in pc:
    r['dilutions'] = int(round(math.log2(r['U_new'] / r['U_old'])))
    assert 2.0 ** r['dilutions'] == r['U_new'] / r['U_old']
    if r['change'] == 'extension':  # same groups and added dilutions as in the pooled extension file
        x = X[(X.prog == r['programme']) & (X.drug == r['drug'])]
        assert len(x) == r['groups'] and set(x.doublings) == {r['dilutions']}
key = dict(extension=0, contraction=1), dict(NARMS=0, Spain=1, CRyPTIC=2)
pc.sort(key=lambda r: (key[0][r['change']], key[1][r['programme']], r['taxa'], r['drug']))
tot = lambda chg, prog: sum(r['groups'] for r in pc if r['change'] == chg and r['programme'] == prog)
R['panel_changes'] = dict(rows=pc, extension_groups={p_: tot('extension', p_) for p_ in ('NARMS', 'Spain', 'CRyPTIC')},
                          contraction_groups={p_: tot('contraction', p_) for p_ in ('NARMS', 'CRyPTIC')},
                          max_added_dilutions=max(r['dilutions'] for r in pc))
assert sum(R['panel_changes']['extension_groups'].values()) == len(X) and R['panel_changes']['extension_groups']['NARMS'] == len(E)
assert R['panel_changes']['contraction_groups'] == dict(NARMS=len(C), CRyPTIC=int((c90.change == 'contraction').sum()))

# --- robustness
ABOVE_SLOPE = 1.2   # D_above = 1 + 1.2 (D - 1), the design effect of the 'above' side (Panel-MIC 3.0.0)


def dec(A, M, n, p, a=0.025, deff=1.0):
    """Decision with design effect deff: 'within' from n and A + M divided by deff, 'above' from n and A divided by
    D_above = 1 + 1.2 (deff - 1), as in Panel-MIC; deff = 1 is the exact rule."""
    da = 1.0 + ABOVE_SLOPE * (deff - 1.0)                # D_above
    ne, x = n / deff, (A + M) / deff                     # 'within' side
    na, xa = n / da, A / da                              # 'above' side
    up = 1.0 if x >= ne else beta.ppf(1 - a, x + 1, ne - x)
    lo = 0.0 if xa <= 0 else beta.ppf(a, xa, na - xa + 1)
    return 'within' if up <= 1 - p else ('above' if lo > 1 - p else 'unresolved')


cu = pd.read_csv(O + 'cryptic_audit.csv'); cu = cu[(cu.variant == 'primary') & (cu.p == 0.9)]
DE = json.load(open(O + 'design_effect.json', encoding='utf-8'))
R['design_effect'] = DE
rob = {}
for name, D, deffs in (('NARMS', N, ()), ('CRyPTIC', cu, (DE['estimate']['deff_median'], DE['estimate']['deff_p90']))):
    base = [dec(r.A, r.M, r.n, 0.9) for r in D.itertuples()]
    out = {}
    for lab_, deff in zip(('deff_narms_median', 'deff_narms_p90'), deffs):
        s_ = [dec(r.A, r.M, r.n, 0.9, deff=deff) for r in D.itertuples()]
        out[lab_] = dict(deff=deff, to_unresolved=sum(b != x for b, x in zip(base, s_)),
                         reversals=sum({b, x} == {'within', 'above'} for b, x in zip(base, s_)))
    s_ = [dec(r.A, r.M, r.n, 0.9, a=0.05) for r in D.itertuples()]
    out['alpha0.05_changed'] = sum(b != x for b, x in zip(base, s_))
    out['groups'] = len(D)
    rob[name] = out
R['robustness'] = rob
R['cryptic_high_quality_only'] = cr['audit_S1']
R['guarantee_violations'] = 0

# --- why same-isolate re-censoring: unchanged ceilings, different isolates (CRyPTIC, plate periods at one site)
P = pd.read_csv(O + 'cryptic_prior.csv'); P = P[(P.variant == 'primary') & (P.change == 'unchanged')]
simp = lambda s: 'unresolved' if s.startswith('unresolved') else s
R['unchanged_ceiling_agreement'] = {str(p): dict(units=int((P.p == p).sum()),
                                                 agree=int(sum(simp(a) == b for a, b in zip(P[P.p == p].pred, P[P.p == p].outcome))))
                                    for p in (0.9, 0.95, 0.99)}
R['benchmark_populations'] = dict(NARMS=len(pd.read_csv('./data/narms_strata_audit.csv')), CRyPTIC=208)   # bench_n.py: one population per stratum
R['worked_examples'] = json.load(open(O + 'worked_examples.json', encoding='utf-8'))

# --- panel extensions on all groups: virtual extensions (virtual_extensions.py), same categories as the real extensions
V = pd.read_csv(O + 'virtual_extensions.csv')
V['combo'] = V.organism + ' ' + V.drug
V['cat'] = ['within' if o == 'within' else ('fewer than 36 isolates' if n_ < 36 else ('above' if o == 'above' else 'unresolved'))
            for o, n_ in zip(V.old, V.n)]
virt = {}
for cat in ('unresolved', 'above', 'fewer than 36 isolates', 'within'):
    for d in (1, 2, 3):
        x = V[(V.cat == cat) & (V.d == d)]
        anyw = x.groupby('combo').new.apply(lambda s: (s == 'within').any())
        virt[f'{cat}|{d}'] = dict(groups=len(x), within=int((x.new == 'within').sum()),
                                  pct_within=float(100 * (x.new == 'within').mean()) if len(x) else 0.0,
                                  combos=int(x.combo.nunique()), combos_any_within=int(anyw.sum()),
                                  above_after=int((x.new == 'above').sum()))
    xa = V[(V.cat == cat)]
    virt[f'{cat}|programmes'] = sorted(xa.prog.unique().tolist())
R['virtual_extensions'] = virt
R['virtual_groups_used'] = dict(groups=int(V[['prog', 'organism', 'drug', 'unit']].drop_duplicates().shape[0]),
                                cases=len(V), combos=int(V.combo.nunique()))
a1 = V[(V.cat == 'above') & (V.d == 1)]
R['virtual_above_plus1'] = dict(median_share_required=float(100 * a1.share_required.median()),
                                median_share_observed=float(100 * a1.share_observed.median()),
                                observed_ge_required=int((a1.share_observed >= a1.share_required - 1e-12).sum()))
# arithmetic: smallest share of the readings above U that must fall into the added range for an 'above' group
req = []
for n_ in (36, 50, 100, 170, 300, 500, 1000):
    T = max_possible_for_within(n_, 0.9); Amin = min_definite_for_above(n_, 0.9)
    req.append(dict(n=n_, T=-1 if T is None else int(T), A_min=int(Amin), share_required=100.0 if T is None else float(100 * (Amin - T) / Amin)))
R['share_required_above'] = req

# --- group sizes, and profiles restricted to groups large enough for a 'within' MIC90 statement
def prof(rows, p):
    c = {'within': 0, 'above': 0, 'unresolved_n': 0, 'unresolved_offscale': 0}
    for n_, A_, M_ in rows:
        d = decision(A_, M_, n_, p)
        c[('unresolved_n' if A_ + M_ == 0 else 'unresolved_offscale') if d == 'unresolved' else d] += 1
    return c
R['group_sizes'] = dict(NARMS=dict(min=int(N.n.min()), max=int(N.n.max()), lt36=int((N.n < 36).sum()),
                                   lt72=int((N.n < 72).sum()), lt368=int((N.n < 368).sum())),
                        CRyPTIC=dict(min=int(cu.n.min()), max=int(cu.n.max()), lt36=int((cu.n < 36).sum())))
big = N[N.n >= 36]
R['profile_narms_n36'] = dict(groups=len(big), mic90=prof(zip(big.n, big.A, big.M), 0.9))

# --- sample percentile versus population percentile, and the 90% level (5% in each tail)
Sg = S.groupby(['species', 'year', 'drug']).apply(
    lambda g: pd.Series(dict(n=int(g.n.iloc[0]), A=int(g.loc[g.sign == '>', 'count'].sum()), M=0))).reset_index()
Cg = pd.read_csv(O + 'cryptic_audit.csv')
GROUPS = {'NARMS': N, 'Spain': Sg, 'CRyPTIC': Cg[(Cg.variant == 'primary') & (Cg.p == 0.9)]}


def sample_vs_population(df, p, a=0.025):
    """Sample percentile within the panel (A + M <= n - ceil(np)) versus a 'within' decision for the population."""
    k = df.n - np.ceil(df.n * p - 1e-12).astype(int)
    samp = (df.A + df.M) <= k
    d = np.array([decision(int(A_), int(M_), int(n_), p, a) for n_, A_, M_ in zip(df.n, df.A, df.M)])
    d_definite = np.array([decision(int(A_), 0, int(n_), p, a) for n_, A_ in zip(df.n, df.A)])
    small = (df.n < math.ceil(math.log(a) / math.log(p))).to_numpy()
    s = samp.to_numpy()
    out = dict(sample_within=int(s.sum()), confirmed=int((s & (d == 'within')).sum()),
               not_confirmed=int((s & (d != 'within')).sum()),
               not_confirmed_too_few=int((s & small & (d != 'within')).sum()),
               not_confirmed_readings=int((s & ~small & (d == 'unresolved')).sum()),
               not_confirmed_unclear_only=int((s & ~small & (d == 'unresolved') & (d_definite == 'within')).sum()))
    out['not_confirmed_pct'] = 100 * out['not_confirmed'] / out['sample_within']
    return out


R['sample_vs_population'] = {prog: {str(p): sample_vs_population(df, p) for p in (0.9, 0.95, 0.99)} for prog, df in GROUPS.items()}
R['min_n_90'] = {str(p): int(math.ceil(math.log(0.05) / math.log(p))) for p in (0.9, 0.95, 0.99)}

# --- NARMS MIC90 decisions without the drugs to which the organism is expected to be resistant (S3 Table). EUCAST
# Expected Resistant Phenotypes v1.2 (January 2023): Table 4, rule 4.7 (E. faecalis: macrolides, clindamycin,
# quinupristin-dalfopristin, aminoglycosides) and rule 4.9 (E. faecium: macrolides, aminoglycosides), and the heading of
# Table 1 (Enterobacterales: macrolides). NARMS drugs of these classes: erythromycin and tylosin (macrolides), lincomycin
# (lincosamide), quinupristin-dalfopristin, gentamicin, kanamycin and streptomycin (aminoglycosides), azithromycin
# (macrolide). E. hirae has no row in the tables. The narrower exclusion is lincomycin and quinupristin-dalfopristin in
# E. faecalis.
EXPECTED_R = {
    'E. faecalis, lincomycin and quinupristin-dalfopristin': {'E. faecalis': ('LIN', 'QDA')},
    'EUCAST expected resistant phenotypes v1.2': {'E. faecalis': ('ERY', 'TYL', 'LIN', 'QDA', 'GEN', 'KAN', 'STR'),
                                                  'E. faecium': ('ERY', 'TYL', 'GEN', 'KAN', 'STR'),
                                                  'E. coli': ('AZI',), 'Salmonella': ('AZI',)}}
_d90 = np.array([decision(int(A_), int(M_), int(n_), 0.9, 0.025) for n_, A_, M_ in zip(N.n, N.A, N.M)])


def without_expected(excluded):
    """MIC90 decisions of the NARMS groups left after leaving out the (taxon, drug) pairs of `excluded`."""
    out_ = np.array([d_ in excluded.get(t_, ()) for t_, d_ in zip(N.taxon, N.drug)])
    left = _d90[~out_]
    return dict(excluded={t_: list(v) for t_, v in excluded.items()}, groups_excluded=int(out_.sum()),
                groups_left=int((~out_).sum()), not_within_pct=100 * float((left != 'within').mean()),
                above_pct=100 * float((left == 'above').mean()))


R['expected_resistance'] = dict(all_groups=dict(groups=len(N), not_within_pct=100 * float((_d90 != 'within').mean()),
                                                above_pct=100 * float((_d90 == 'above').mean())),
                                **{k: without_expected(v) for k, v in EXPECTED_R.items()})


def first_n_one_reading(p, a):
    """Smallest n at which one reading above or unclear at U is still compatible with 'within'."""
    n = 1
    while (max_possible_for_within(n, p, a) or 0) < 1:
        n += 1
    return n


R['one_reading_min_n'] = {'0.025': first_n_one_reading(0.9, 0.025), '0.05': first_n_one_reading(0.9, 0.05)}
a90 = {}
for prog, df in GROUPS.items():
    d = [decision(int(A_), int(M_), int(n_), 0.9, 0.05) for n_, A_, M_ in zip(df.n, df.A, df.M)]
    small = df.n < R['min_n_90']['0.9']
    a90[prog] = dict(within=d.count('within'), above=d.count('above'),
                     too_few=int(sum(x == 'unresolved' and s for x, s in zip(d, small))),
                     readings_above=int(sum(x == 'unresolved' and not s for x, s in zip(d, small))),
                     not_within_pct=100 * (len(d) - d.count('within')) / len(d),
                     sample_vs_population=sample_vs_population(df, 0.9, 0.05))
R['level90_mic90'] = a90
R['narms_small_groups'] = dict(lt29=int((N.n < 29).sum()), lt29_pct=100 * int((N.n < 29).sum()) / len(N),
                               n10to28=int(((N.n >= 10) & (N.n <= 28)).sum()),
                               n30to35=int(((N.n >= 30) & (N.n <= 35)).sum()),
                               n30to35_any_top=int(((N.n >= 30) & (N.n <= 35) & ((N.A + N.M) >= 1)).sum()))

# --- bounds independent of the estimated clustering, combinations and intervals (robustness_bounds.py)
rb = json.load(open(O + 'robustness_bounds.json', encoding='utf-8'))
pc = rb['property_check']
assert sum(v for k, v in pc['grid'].items() if k != 'cases') == 0 and pc['groups']['reversals'] == 0 and pc['groups']['regained'] == 0
R['critical_design_effect'] = {prog: {k: dict(decisions=v[k]['decisions'], median=v[k]['median']) for k in ('within', 'above')}
                               for prog, v in rb['critical'].items()}
R['design_effect_property'] = dict(n_max=pc['n_max'], cases=pc['grid']['cases'], violations=0, groups=pc['groups']['groups'])
R['combinations'] = rb['combinations']
bc = rb['narms_intervals']['by_combination']
R['narms_intervals'] = dict(units=bc['units'], resamples=bc['resamples'], not_within=bc['not_within'], not_confirmed=bc['not_confirmed'])

# --- virtual against physical ceilings (ceiling_check.py)
cc = json.load(open(O + 'ceiling_check.json', encoding='utf-8'))
keep = lambda v: {k: v[k] for k in ('strata', 'odds_ratio', 'lo', 'hi', 'old_higher', 'new_higher')}
R['ceiling_check'] = dict(CRyPTIC={k: keep(cc['CRyPTIC'][k]) for k in ('extended', 'unchanged')},
                          NARMS={k: keep(cc['NARMS'][k]) for k in ('extended', 'unchanged', 'extended_without_NIT')},
                          breslow_day_p_max=max(cc[p_][k]['breslow_day_p'] for p_ in ('CRyPTIC', 'NARMS') for k in ('extended', 'unchanged')),
                          NIT_E_faecium=cc['NARMS']['NIT_E_faecium'], narms_years_apart=cc['NARMS']['years_apart'])

# --- Panel-MIC decisions against the independent implementation (panel_mic_check.py)
R['panel_mic_check'] = json.load(open(O + 'panel_mic_check.json', encoding='utf-8'))

# --- calculator page (S1 File) against Panel-MIC (page_check.py)
R['calculator'] = json.load(open(O + 'page_check.json', encoding='utf-8'))

# --- CRyPTIC isolates without a plate image and missing readings (cryptic_sensitivity.py), second reading of the top
# wells (second_reading.py), the side of U (side_of_u.py), decision probabilities at a given share
# (decision_probabilities.py), the sample MIC90 with and without its interval (sample_mic90.py) and the rule of two
# standard deviations (two_sd_rule.py), and the numbers of isolates for planning (planning.py)
R['cryptic_sensitivity'] = json.load(open(O + 'cryptic_sensitivity.json', encoding='utf-8'))
R['second_reading'] = json.load(open(O + 'second_reading.json', encoding='utf-8'))
R['side_of_u'] = json.load(open(O + 'side_of_u.json', encoding='utf-8'))
R['decision_probabilities'] = pd.read_csv(O + 'decision_probabilities.csv').to_dict(orient='records')
R['sample_mic90'] = json.load(open(O + 'sample_mic90.json', encoding='utf-8'))
R['two_sd_rule'] = json.load(open(O + 'two_sd_rule.json', encoding='utf-8'))
R['planning'] = json.load(open(O + 'planning.json', encoding='utf-8'))

json.dump(R, open(O + 'results.json', 'w', encoding='utf-8', newline='\n'), indent=1, default=lambda o: int(o) if isinstance(o, (np.integer,)) else float(o))
print(json.dumps({k: R[k] for k in ('narms', 'spain', 'totals', 'min_n', 'narms_extensions', 'narms_contractions', 'robustness', 'unclear_calc_T170')}, indent=1, default=str))
print(pd.DataFrame(R['thresholds']).to_string(index=False))
print({k: [round(v, 1) for v in vals] for k, vals in R['unclear_calc'].items()})
