"""Supporting tables S1 to S3 (XLSX) for the PLOS ONE submission. The Summary sheets, the sheets on the comparison with
the sample MIC90 and the sheet Second_reading of S3 Table take every value from out/results.json (the column source names
the field or the derivation) and check the values the manuscript quotes."""
import sys

import pandas as pd

sys.path.insert(0, './work')
from rule import decision  # noqa: E402
from scipy.stats import beta  # noqa: E402


ABOVE_SLOPE = 1.2   # D_above = 1 + 1.2 (D - 1), the design effect of the 'above' side (Panel-MIC 3.0.0)


def dec_deff(A, M, n, p, a=0.025, deff=1.0):
    """Same as results.dec: 'within' from n and A + M divided by deff, 'above' from n and A divided by
    D_above = 1 + 1.2 (deff - 1)."""
    da = 1.0 + ABOVE_SLOPE * (deff - 1.0)                # D_above
    ne, x = n / deff, (A + M) / deff                     # 'within' side
    na, xa = n / da, A / da                              # 'above' side
    up = 1.0 if x >= ne else beta.ppf(1 - a, x + 1, ne - x)
    lo = 0.0 if xa <= 0 else beta.ppf(a, xa, na - xa + 1)
    return 'within' if up <= 1 - p else ('above' if lo > 1 - p else 'unresolved')

O = './work/hp/out/'
S = './work/hp/supp/'
# Drug names of every code in the data (NARMS abbreviations: LIN lincomycin, LZD linezolid, FLA flavomycin, FFN florfenicol).
DRUG = dict(
    # NARMS
    AMC='amoxicillin-clavulanic acid', AMI='amikacin', AMP='ampicillin', AVL='avilamycin', AXO='ceftriaxone',
    AZI='azithromycin', BAC='bacitracin', CEP='cephalothin', CHL='chloramphenicol', CIP='ciprofloxacin',
    CLI='clindamycin', COT='trimethoprim-sulfamethoxazole', DAP='daptomycin', ERY='erythromycin', FFN='florfenicol',
    FIS='sulfisoxazole', FLA='flavomycin', FOX='cefoxitin', GEN='gentamicin', KAN='kanamycin', LIN='lincomycin',
    LZD='linezolid', MER='meropenem', NAL='nalidixic acid', NIT='nitrofurantoin', PEN='penicillin',
    QDA='quinupristin-dalfopristin', SMX='sulfamethoxazole', STR='streptomycin', TEL='telithromycin',
    TET='tetracycline', TGC='tigecycline', TIO='ceftiofur', TYL='tylosin', VAN='vancomycin',
    # CRyPTIC (AMI, KAN and LZD as above)
    BDQ='bedaquiline', CFZ='clofazimine', DLM='delamanid', EMB='ethambutol', ETH='ethionamide', INH='isoniazid',
    LEV='levofloxacin', MXF='moxifloxacin', RFB='rifabutin', RIF='rifampicin',
    # Spain (CHL, CIP, ERY, GEN, NAL, STR and TET as above)
    ETP='ertapenem')
_names = list(DRUG.values())
assert len(set(_names)) == len(_names), sorted({v for v in _names if _names.count(v) > 1})   # one name, one code


from rule import cause  # noqa: E402


def decide(df):
    for p, nm in ((0.9, 'MIC90'), (0.95, 'P95'), (0.99, 'P99')):
        df[nm] = [cause(a, m, n, p) for a, m, n in zip(df.A, df.M, df.n)]
    return df


# ---- Summary sheets: every value read from out/results.json (R) or derived from it as
# stated in the column 'source'; percentages rounded with round() to the decimals the text quotes.
import json  # noqa: E402

R = json.load(open(O + 'results.json', encoding='utf-8'))
PCT = ('0.9', '0.95', '0.99')
PNAME = {'0.9': 'MIC90', '0.95': 'P95', '0.99': 'P99'}
PROGS = ('NARMS', 'Spain', 'CRyPTIC')


def write_blocks(w, sheet, blocks):
    """Blocks one under another, one empty row between them: ('title', text) is a title row, ('table', df) a header
    row with its rows, ('text', text) a row with text in column A."""
    r = 0
    for kind, x in blocks:
        if kind == 'table':
            x.to_excel(w, sheet_name=sheet, startrow=r, index=False)
            r += len(x) + 2
        else:
            if sheet not in w.sheets:
                pd.DataFrame().to_excel(w, sheet_name=sheet, index=False)
            w.sheets[sheet].cell(row=r + 1, column=1, value=x)
            r += 1 if kind == 'title' else 2


def long_block(rows, programme=True):
    cols = ['item', 'programme', 'value', 'out_of', 'source'] if programme else ['item', 'value', 'out_of', 'source']
    return pd.DataFrame([dict(zip(cols, r)) for r in rows], columns=cols)


def num(x):
    """An integral float (as in JSON) as int, else unchanged."""
    return int(x) if isinstance(x, float) and x.is_integer() else x


# ---- S1 Table: all groups
N = pd.read_csv('./data/narms_strata_audit.csv')
n1 = pd.DataFrame(dict(programme='NARMS', organism=N.taxon, drug=N.drug, source_or_laboratory=N.SOURCE, year_round_or_plate=N.YEAR.astype(str),
                       plate=N.PLATE, U_mg_L=N.U, n=N.n, A=N.A, M=N.M))
Sp = pd.read_csv('./data/spain_histograms.csv')
U_OLD = dict(CIP=16, ERY=128, GEN=16, NAL=64, STR=16, TET=64)
U_NEW = dict(CIP=32, ERY=512, GEN=16, TET=64, CHL=64, ETP=4)
rows = []
for (sp, yr, dr), g in Sp.groupby(['species', 'year', 'drug']):
    U = (U_OLD if yr < 2022 else U_NEW)[dr]
    A = int(g[((g.sign == '>') & (g.mic >= U)) | ((g.sign != '>') & (g.mic > U))]['count'].sum())
    M = int(g[(g.sign == '>') & (g.mic < U)]['count'].sum())
    rows.append(dict(programme='Spain', organism='C. ' + sp, drug=dr, source_or_laboratory='broilers', year_round_or_plate=str(yr),
                     plate='EU 2013/652' if yr < 2022 else 'EU 2020/1729', U_mg_L=U, n=int(g.n.iloc[0]), A=A, M=M))
n2 = pd.DataFrame(rows)
C = pd.read_csv(O + 'cryptic_audit.csv'); C = C[(C.variant == 'primary') & (C.p == 0.9)]
n3 = pd.DataFrame(dict(programme='CRyPTIC', organism='M. tuberculosis', drug=C.drug, source_or_laboratory=C.site, year_round_or_plate=C.plate,
                       plate=C.plate, U_mg_L=C.U, n=C.n, A=C.A, M=C.M))
T1 = decide(pd.concat([n1, n2, n3], ignore_index=True))
_unnamed = sorted(set(T1.drug) - set(DRUG))
assert not _unnamed, f'drug codes without a name: {_unnamed}'
T1.insert(3, 'drug_name', T1.drug.map(DRUG))
assert T1.drug_name.notna().all() and (T1.drug_name != '').all()
assert len(T1) == 5973
readme1 = pd.DataFrame({'column': ['programme', 'organism', 'drug', 'drug_name', 'source_or_laboratory', 'year_round_or_plate', 'plate', 'U_mg_L', 'n', 'A', 'M', 'MIC90, P95, P99'],
                        'meaning': ['data source', 'taxon', 'drug code as in the source data', 'drug name',
                                    'NARMS retail meat source; Spain host; CRyPTIC laboratory, numbered as in the release',
                                    'NARMS year; Spain monitoring round; CRyPTIC plate', 'panel or plate design', 'highest tested concentration (mg/L)',
                                    'isolates in the group', 'readings definitely above U', 'unclear readings (may lie on either side of U)',
                                    'decision for the percentile: within (percentile at or below U), above (percentile above U), or unresolved with its type (too few isolates, or readings above U); two-sided 95% exact limits']})
sum1 = []
for prog in PROGS:
    for p in PCT:
        c, s_ = R['profile'][prog][p], R['sample_vs_population'][prog][p]
        g = c['within'] + c['above'] + c['unresolved_n'] + c['unresolved_offscale']
        sum1.append(dict(programme=prog, percentile=PNAME[p], groups=g,
                         within=c['within'], within_pct=round(100 * c['within'] / g, 1),
                         above=c['above'], above_pct=round(100 * c['above'] / g, 1),
                         unresolved_too_few_isolates=c['unresolved_n'],
                         unresolved_too_few_isolates_pct=round(100 * c['unresolved_n'] / g, 1),
                         unresolved_readings_above_U=c['unresolved_offscale'],
                         unresolved_readings_above_U_pct=round(100 * c['unresolved_offscale'] / g, 1),
                         not_within_pct=round(100 * (g - c['within']) / g, 1),
                         sample_value_within=s_['sample_within'], not_confirmed=s_['not_confirmed'],
                         not_confirmed_pct=round(s_['not_confirmed_pct'], 1),
                         not_confirmed_too_few_isolates=s_['not_confirmed_too_few'],
                         not_confirmed_readings_above_U=s_['not_confirmed_readings']))
sum1 = pd.DataFrame(sum1)
gs, pn36 = R['group_sizes'], R['profile_narms_n36']
spain_lt36 = int((T1[T1.programme == 'Spain'].n < 36).sum())
nw36 = pn36['mic90']['above'] + pn36['mic90']['unresolved_offscale']
rows = [('groups with fewer than 36 isolates', 'NARMS', gs['NARMS']['lt36'], R['narms']['strata'],
         'R.group_sizes.NARMS.lt36; out_of R.narms.strata'),
        ('groups with fewer than 36 isolates, %', 'NARMS', round(100 * gs['NARMS']['lt36'] / R['narms']['strata'], 1), '',
         'derived: 100 × lt36 / strata'),
        ('groups with fewer than 36 isolates', 'Spain', spain_lt36, int((T1.programme == 'Spain').sum()),
         'derived: count of Spain rows of sheet groups with n < 36 (smallest Spanish group: '
         f"{min(R['spain']['n_by_round'].values())} isolates, R.spain.n_by_round)"),
        ('groups with fewer than 36 isolates', 'CRyPTIC', gs['CRyPTIC']['lt36'], R['cryptic']['units'],
         'R.group_sizes.CRyPTIC.lt36; out_of R.cryptic.units'),
        ('groups with at least 36 isolates', 'NARMS', pn36['groups'], R['narms']['strata'], 'R.profile_narms_n36.groups'),
        ('MIC90 within the panel, groups with at least 36 isolates', 'NARMS', pn36['mic90']['within'], pn36['groups'],
         'R.profile_narms_n36.mic90.within'),
        ('MIC90 above the panel, groups with at least 36 isolates', 'NARMS', pn36['mic90']['above'], pn36['groups'],
         'R.profile_narms_n36.mic90.above'),
        ('MIC90 unresolved (readings above U), groups with at least 36 isolates', 'NARMS', pn36['mic90']['unresolved_offscale'],
         pn36['groups'], 'R.profile_narms_n36.mic90.unresolved_offscale'),
        ('MIC90 not within the panel, groups with at least 36 isolates', 'NARMS', nw36, pn36['groups'],
         'derived: above + unresolved_offscale'),
        ('MIC90 not within the panel, groups with at least 36 isolates, %', 'NARMS', round(100 * nw36 / pn36['groups'], 1), '',
         f"derived: 100 × {nw36} / {pn36['groups']}")]
for key, item in (('combinations', 'drug-organism combinations'),
                  ('with_not_within', 'combinations with at least one group with MIC90 not within the panel'),
                  ('with_sample_within', 'combinations with at least one group with a sample MIC90 within the panel'),
                  ('with_not_confirmed', 'combinations with at least one such group whose population MIC90 was not confirmed '
                                         'within the panel')):
    for prog in PROGS:
        cb = R['combinations'][prog]
        rows.append((item, prog, cb[key], '' if key == 'combinations' else cb['combinations'], f'R.combinations[{prog}].{key}'))
sizes1 = long_block(rows)
# text check (the manuscript quotes these values)
q = sum1.set_index(['programme', 'percentile'])
assert tuple(q.loc[('NARMS', 'MIC90'), ['groups', 'within', 'within_pct', 'above', 'above_pct', 'unresolved_too_few_isolates',
                                        'unresolved_too_few_isolates_pct', 'unresolved_readings_above_U',
                                        'unresolved_readings_above_U_pct', 'not_within_pct', 'sample_value_within',
                                        'not_confirmed', 'not_confirmed_pct', 'not_confirmed_too_few_isolates',
                                        'not_confirmed_readings_above_U']]) == \
    (5731, 2525, 44.1, 1094, 19.1, 1589, 27.7, 523, 9.1, 55.9, 4118, 1593, 38.7, 1281, 312)
assert tuple(q.loc[('Spain', 'MIC90'), ['groups', 'within', 'above', 'unresolved_too_few_isolates', 'unresolved_readings_above_U',
                                        'not_within_pct']]) == (34, 19, 8, 0, 7, 44.1)
assert tuple(q.loc[('CRyPTIC', 'MIC90'), ['groups', 'within', 'above', 'unresolved_too_few_isolates', 'unresolved_readings_above_U',
                                          'not_within_pct', 'sample_value_within', 'not_confirmed']]) == (208, 140, 39, 10, 19, 32.7, 157, 17)
assert tuple(q.loc[('NARMS', 'P99'), ['within', 'within_pct', 'sample_value_within']]) == (115, 2.0, 3022)
assert tuple(q.loc[('CRyPTIC', 'P99'), ['within', 'within_pct']]) == (41, 19.7)
assert [r[2] for r in rows[:10]] == [1782, 31.1, 0, 13, 3949, 2525, 901, 523, 1424, 36.1] and rows[2][3] == 34
assert [r[2] for r in rows[10:]] == [116, 10, 13, 113, 5, 13, 111, 8, 13, 107, 3, 11]
readme1 = pd.concat([readme1, pd.DataFrame({'column': ['Summary (sheet)'], 'meaning': [
    'Summary: decisions of the top-well rule for MIC90, P95 and P99 in each programme (counts and percentages of groups), '
    'groups whose sample percentile was a value within the panel and how many of them were not confirmed within the panel '
    '(with the type of the unresolved result), group sizes, and the drug-organism combinations in which these findings '
    'occurred. Two-sided 95% exact limits.']}), pd.DataFrame({'column': [
        'not_within_pct (Summary)', 'sample_value_within (Summary)', 'not_confirmed (Summary)', 'source (Summary)'], 'meaning': [
        '% of groups whose percentile was not placed within the panel (above the panel, or unresolved of either type): '
        '100 × (groups − within) / groups',
        'groups whose sample percentile (the concentration at which the cumulative count first reaches p × n isolates; '
        'p = 0.90, 0.95, 0.99) is a value within the panel: at least ⌈p × n⌉ readings definitely at or below U, '
        'that is A + M ≤ n − ⌈p × n⌉',
        'of the groups counted in sample_value_within, those whose population percentile the top-well rule did not '
        'place within the panel; not_confirmed_pct gives them as % of sample_value_within, '
        'not_confirmed_too_few_isolates those with fewer isolates than the minimum for a decision within the panel '
        '(36, 72 and 368 for MIC90, P95 and P99), and not_confirmed_readings_above_U the others',
        'for readers who rerun the analysis: R.<key> is the key of results.json (work/hp/out/results.json in the reproducibility package) that '
        'holds it; "derived:" gives the calculation from such values or from sheet groups']})], ignore_index=True)
with pd.ExcelWriter(S + 'S1_Table.xlsx', engine='openpyxl') as w:
    readme1.to_excel(w, sheet_name='README', index=False)
    write_blocks(w, 'Summary', [('title', 'Decisions by programme and percentile'), ('table', sum1),
                                ('title', 'Group sizes and drug-organism combinations'), ('table', sizes1)])
    T1.to_excel(w, sheet_name='groups', index=False, freeze_panes=(1, 0))
    w.sheets['groups'].auto_filter.ref = w.sheets['groups'].dimensions

# ---- S2 Table: extensions and contractions
X = pd.read_csv(O + 'extensions_pooled_mic90.csv')
NE = pd.read_csv('./data/narms_extension_strata.csv')
NC = pd.read_csv(O + 'narms_contractions.csv')
CI = pd.read_csv(O + 'cryptic_info.csv')
CC = CI[(CI.variant == 'primary') & (CI.change == 'contraction')]
readme2 = pd.DataFrame({'sheet': ['panel_changes', 'extensions_MIC90', 'NARMS_extension_readings', 'NARMS_contractions', 'CRyPTIC_contractions', 'virtual_extensions', 'ceiling_check', 'ceiling_check_pooled'],
                        'content': ['the panel changes evaluated on the same isolates: 105 extension and 57 contraction groups; the isolates of each row were tested on the wider panel and read at both ceilings',
                                    '105 extension groups: MIC90 decision at the old ceiling (with the type of an unresolved result) and at the new ceiling, same isolates',
                                    'NARMS extension groups: readings above the old ceiling, recovered as numerical MICs, and above the new ceiling; MIC90, P95, P99 decisions',
                                    'NARMS contraction groups (enterococci): numerical readings lost and decisions at the old and the new ceiling',
                                    'CRyPTIC contraction groups (UKMYC5 isolates): counts and decisions at the old and the new ceiling for MIC90, P95, P99',
                                    'all groups read at a virtual ceiling c = U/2^d and at U (d = 1, 2, 3; ceilings below the lowest tested concentration of the panel are not used): counts, MIC90 decision at c (with the type of an unresolved result) and at U, share of readings above c required and observed in the added range',
                                    'virtual against physical ceilings, one row per stratum: readings above the old ceiling on the old plate and on the new plate read at the same ceiling, for drugs with an extended ceiling and for drugs with an unchanged ceiling (reference)',
                                    'pooled Mantel-Haenszel odds ratios (old plate against new plate) with Robins-Breslow-Greenland 95% limits, Breslow-Day test of homogeneity, and numbers of strata with the higher proportion on the old or on the new plate']})
import json as _json  # noqa: E402
_cc = _json.load(open(O + 'ceiling_check.json', encoding='utf-8'))
CK = pd.DataFrame([dict(programme=p_, drugs=k, **{c: v[c] for c in ('strata', 'odds_ratio', 'lo', 'hi', 'breslow_day', 'breslow_day_df', 'breslow_day_p', 'old_above', 'old_n', 'new_above', 'new_n', 'old_higher', 'new_higher')})
                   for p_, k, v in [('CRyPTIC', 'extended ceiling', _cc['CRyPTIC']['extended']), ('CRyPTIC', 'unchanged ceiling', _cc['CRyPTIC']['unchanged']),
                                    ('NARMS', 'extended ceiling', _cc['NARMS']['extended']), ('NARMS', 'extended ceiling, without nitrofurantoin', _cc['NARMS']['extended_without_NIT']),
                                    ('NARMS', 'unchanged ceiling', _cc['NARMS']['unchanged'])]])
CATS = (('within', 'within the panel'), ('fewer than 36 isolates', 'fewer than 36 isolates'),
        ('unresolved', 'unresolved, at least 36 isolates'), ('above', 'above the panel, at least 36 isolates'))
ext = []
for key, lab in CATS:
    e = R['extensions'][key]
    for d in sorted(e['by_doublings'], key=int):
        b = e['by_doublings'][d]
        ext.append(dict(category_at_old_ceiling=lab, added_dilutions=int(d), groups=b['groups'], within_after_extension=b['within'],
                        combinations=b['combos'], combinations_with_any_within=None))
    ext.append(dict(category_at_old_ceiling=lab, added_dilutions='all', groups=e['groups'], within_after_extension=e['became_within'],
                    combinations=e['combos'], combinations_with_any_within=e['combos_with_any_within']))
ext = pd.DataFrame(ext)
inh = [g for g in R['extension_groups'] if g['old'] == 'above' and g['n'] >= 36 and g['doublings'] == 3 and g['new'] == 'within']
assert len(inh) == 4 and all(g['drug'] == 'INH' and g['taxon'] == 'M. tuberculosis' for g in inh)
inh_text = (f'The {len(inh)} groups above the old ceiling that entered the panel with three added dilutions were all '
            'isoniazid in M. tuberculosis.')
nx = R['narms_extensions']
nxb = long_block([('groups', nx['strata'], '', 'R.narms_extensions.strata'),
                  ('readings', nx['readings'], '', 'R.narms_extensions.readings'),
                  ('readings above the old ceiling', nx['offscale_old'], '', 'R.narms_extensions.offscale_old'),
                  ('of these, numerical MICs on the wider panel', nx['recovered'], nx['offscale_old'], 'R.narms_extensions.recovered'),
                  ('of these, still above the new ceiling', nx['still_above'], nx['offscale_old'], 'R.narms_extensions.still_above'),
                  ('groups with at least one recovered reading', nx['strata_gaining'], nx['strata'], 'R.narms_extensions.strata_gaining')],
                 programme=False)
vex = []
for key, lab in CATS:
    for d in (1, 2, 3):
        v = R['virtual_extensions'][f'{key}|{d}']
        vex.append(dict(category_at_old_ceiling=lab, added_dilutions=d, groups=v['groups'], within_after=v['within'],
                        within_after_pct=round(v['pct_within'], 1), above_after=v['above_after'], combinations=v['combos'],
                        combinations_with_any_within=v['combos_any_within']))
vex = pd.DataFrame(vex)
vg = R['virtual_groups_used']
vex_text = f"{vg['cases']:,} comparisons from {vg['groups']:,} groups in {vg['combos']} drug-organism combinations"
shr = pd.DataFrame([dict(n=s_['n'], T_largest_A_plus_M_within=s_['T'], A_min_smallest_A_above=s_['A_min'],
                         share_required_pct=round(s_['share_required'], 1)) for s_ in R['share_required_above']])
va = R['virtual_above_plus1']
shr2 = pd.DataFrame([
    dict(item='groups above the panel, one added dilution: median share required, %', value=round(va['median_share_required'], 1),
         source='R.virtual_above_plus1.median_share_required'),
    dict(item='same groups: median share of readings above U that lay within one dilution of U, %',
         value=round(va['median_share_observed'], 1), source='R.virtual_above_plus1.median_share_observed'),
    dict(item='groups in which the observed share reached the required one', value=va['observed_ge_required'],
         source='R.virtual_above_plus1.observed_ge_required')])
nc = R['narms_contractions']
ncb = long_block([('groups', nc['strata'], '', 'R.narms_contractions.strata'),
                  ('numerical readings that became readings above U', nc['numeric_lost'], '', 'R.narms_contractions.numeric_lost'),
                  ('of these, lincomycin', nc['numeric_lost_by_drug']['LIN'], nc['numeric_lost'], 'R.narms_contractions.numeric_lost_by_drug.LIN'),
                  ('of these, nitrofurantoin', nc['numeric_lost_by_drug']['NIT'], nc['numeric_lost'],
                   'R.narms_contractions.numeric_lost_by_drug.NIT'),
                  ('of these, flavomycin', nc['numeric_lost_by_drug']['FLA'], nc['numeric_lost'], 'R.narms_contractions.numeric_lost_by_drug.FLA')],
                 programme=False)
DEC3 = ('within', 'unresolved', 'above')
nct = pd.DataFrame([dict(decision_at_old_ceiling=old, decision_at_new_ceiling=new, groups=nc['mic90'][new][old])   # outer key: new
                    for old in DEC3 for new in DEC3 if nc['mic90'][new][old]])
OLD4 = ('within', 'unresolved: too few isolates', 'unresolved: readings above U', 'above')
cc = R['cryptic_contractions']
assert all(o in OLD4 for p in PCT for new in cc[p] for o in cc[p][new]) and all(new in DEC3 for p in PCT for new in cc[p])
cct = pd.DataFrame([dict(percentile=PNAME[p], decision_at_old_ceiling=old, decision_at_new_ceiling=new, groups=cc[p][new][old])
                    for p in PCT for old in OLD4 for new in DEC3 if cc[p].get(new, {}).get(old)])
nf = R['ceiling_check']['NIT_E_faecium']
nfb = long_block([('ceiling, mg/L', num(nf['ceiling']), '', 'R.ceiling_check.NIT_E_faecium.ceiling'),
                  (f"readings above the ceiling on the old plate ({nf['old_year']})", nf['old_above'], nf['old_n'],
                   'R.ceiling_check.NIT_E_faecium.old_above, .old_n, .old_year'),
                  ('readings above the ceiling, old plate, %', round(nf['old_pct'], 1), '', 'R.ceiling_check.NIT_E_faecium.old_pct'),
                  (f"readings above the ceiling on the new plate read at that ceiling ({nf['new_year']})", nf['new_above'], nf['new_n'],
                   'R.ceiling_check.NIT_E_faecium.new_above, .new_n, .new_year'),
                  ('years between the last year on the old plate and the first year on the new plate (NARMS)',
                   ', '.join(str(y) for y in R['ceiling_check']['narms_years_apart']), '', 'R.ceiling_check.narms_years_apart')],
                 programme=False)
# text check
xa = ext.set_index(['category_at_old_ceiling', 'added_dilutions'])
assert xa.loc[('within the panel', 'all'), 'groups'] == 55 and xa.loc[('fewer than 36 isolates', 'all'), 'groups'] == 23
u = 'unresolved, at least 36 isolates'
assert tuple(xa.loc[(u, 'all'), ['groups', 'within_after_extension', 'combinations', 'combinations_with_any_within']]) == (12, 10, 8, 6)
assert tuple(xa.loc[(u, 1), ['within_after_extension', 'groups']]) == (6, 7) and tuple(xa.loc[(u, 2), ['within_after_extension', 'groups']]) == (4, 5)
a_ = 'above the panel, at least 36 isolates'
assert xa.loc[(a_, 'all'), 'groups'] == 15 and [tuple(xa.loc[(a_, d), ['within_after_extension', 'groups']]) for d in (1, 2, 3)] == [(0, 8), (0, 1), (4, 6)]
va_ = vex.set_index(['category_at_old_ceiling', 'added_dilutions'])
assert tuple(va_.loc[(u, 1), ['within_after', 'groups', 'within_after_pct', 'combinations_with_any_within', 'combinations']]) == (203, 580, 35.0, 43, 76)
assert tuple(va_.loc[(a_, 1), ['within_after', 'groups', 'within_after_pct', 'combinations_with_any_within', 'combinations']]) == (41, 1158, 3.5, 14, 66)
assert [va_.loc[(c_, d), 'within_after_pct'] for d in (2, 3) for c_ in (u, a_)] == [56.4, 21.3, 60.7, 48.7]
assert vex_text == '17,565 comparisons from 5,973 groups in 132 drug-organism combinations'
assert list(shr.share_required_pct) == [100.0, 100.0, 76.5, 65.4, 54.8, 44.6, 32.5] and list(shr.n) == [36, 50, 100, 170, 300, 500, 1000]
assert list(shr2.value) == [86.3, 8.0, 41]
assert list(ncb.value) == [33, 898, 691, 182, 25]
assert [tuple(r) for r in nct.itertuples(index=False)] == [('within', 'within', 9), ('within', 'unresolved', 1), ('within', 'above', 2),
                                                          ('unresolved', 'unresolved', 2), ('unresolved', 'above', 5), ('above', 'above', 14)]
assert [tuple(r) for r in cct[cct.percentile == 'MIC90'].itertuples(index=False)] == [('MIC90', 'within', 'within', 24)]
assert [tuple(r)[1:] for r in cct[cct.percentile == 'P99'].itertuples(index=False)][:2] == [('within', 'within', 11), ('within', 'unresolved', 1)]
assert list(nfb.value) == [64, 100, 33.1, 0, '1, 2'] and list(nfb.out_of) == ['', 302, '', 188, '']
readme2 = pd.concat([readme2, pd.DataFrame({'sheet': ['Summary'], 'content': [
    'Summary: counts behind the statements of the main text, with related counts: real extensions by category at the old ceiling and by number of '
    'added dilutions; NARMS readings recovered by extensions; virtual extensions by category and number of added dilutions; '
    'the share of readings above U that must lie within one added dilution; NARMS and CRyPTIC contractions; nitrofurantoin in '
    'E. faecium in the comparison of virtual and physical ceilings.']})], ignore_index=True)
PC = pd.DataFrame([dict(programme=c['programme'], organisms=', '.join(c['taxa']), drug=c['drug'], drug_name=DRUG[c['drug']], U_old=c['U_old'],
                        U_new=c['U_new'], dilutions_added=c['dilutions'],
                        isolates_of=c['tested'] if isinstance(c['tested'], str) else ', '.join(map(str, c['tested'])), groups=c['groups'])
                   for c in R['panel_changes']['rows']])
assert len(PC) == 19 and PC[PC.dilutions_added > 0].groups.sum() == 105 and PC[PC.dilutions_added < 0].groups.sum() == 57
data2 = {'panel_changes': PC,
         'extensions_MIC90': X.rename(columns=dict(prog='programme', taxon='organism', unit='source_round_or_laboratory', doublings='dilutions_added', old='decision_at_old_ceiling', new='decision_at_new_ceiling')),
         'NARMS_extension_readings': NE.drop(columns=['old', 'new']).rename(columns=dict(uo='U_old', un='U_new', taxon='organism')),
         'NARMS_contractions': NC.rename(columns=dict(uo='U_old', un='U_new', taxon='organism', old='old_plate', new='new_plate')),
         'CRyPTIC_contractions': CC.drop(columns=['variant', 'change']).assign(p=lambda d: d.p.map({0.9: 'MIC90', 0.95: 'P95', 0.99: 'P99'})).rename(columns=dict(site='laboratory', p='percentile', old='decision_at_old_ceiling', new='decision_at_new_ceiling')),
         'virtual_extensions': pd.read_csv(O + 'virtual_extensions.csv').rename(columns=dict(prog='programme', unit='group', U='U_mg_L', d='dilutions_below_U', c='virtual_ceiling_mg_L', old='decision_at_virtual_ceiling', new='decision_at_U')),
         'ceiling_check': pd.read_csv(O + 'ceiling_check_strata.csv'),
         'ceiling_check_pooled': CK}
# Column dictionary of every sheet (several columns may share one entry); concentrations in mg/L.
LAB = 'CRyPTIC laboratory, numbered as in the release'
DECS = 'MIC90, P95 and P99 decisions (within, above or unresolved) at the old and at the new ceiling'
cols2 = pd.DataFrame([dict(sheet=s_, column=c_, meaning=m_) for s_, c_, m_ in [
    ('Summary', 'category_at_old_ceiling', 'MIC90 decision at the old ceiling (real extensions) or at the virtual ceiling (virtual extensions)'),
    ('Summary', 'added_dilutions', 'doubling dilutions added above the old ceiling; "all": all numbers of added dilutions together'),
    ('Summary', 'groups', 'number of groups'),
    ('Summary', 'within_after_extension', 'of these groups, those with MIC90 within the panel at the new ceiling'),
    ('Summary', 'combinations', 'drug-organism combinations of these groups'),
    ('Summary', 'combinations_with_any_within', 'of these combinations, those with at least one group within the panel after the '
                                                 'extension (real extensions: rows "all" only)'),
    ('Summary', 'item, value, out_of', 'a quantity, its value and, where given, the number it is out of'),
    ('Summary', 'source', 'for readers who rerun the analysis: the key R.<key> of results.json (work/hp/out/results.json in the reproducibility package) that holds the value'),
    ('Summary', 'within_after, within_after_pct, above_after', 'groups with MIC90 within the panel at U, their % of groups, '
                                                               'and groups with MIC90 above the panel at U'),
    ('Summary', 'n', 'isolates'),
    ('Summary', 'T_largest_A_plus_M_within', 'largest A + M that places MIC90 within the panel for n'),
    ('Summary', 'A_min_smallest_A_above', 'smallest A that places MIC90 above the panel for n'),
    ('Summary', 'share_required_pct', 'smallest share, in %, of the readings above U that must lie within one added dilution '
                                      'for MIC90 to enter the panel: 100 × (A_min − T) / A_min'),
    ('Summary', 'decision_at_old_ceiling, decision_at_new_ceiling', 'decisions of the same isolates at the old and the new ceiling'),
    ('Summary', 'percentile', 'MIC90, P95 or P99'),
    ('panel_changes', 'programme, organisms', 'programme and the taxa tested'),
    ('panel_changes', 'drug, drug_name', 'drug code and name'),
    ('panel_changes', 'U_old, U_new', 'ceiling (highest tested concentration) before and after the change, mg/L'),
    ('panel_changes', 'dilutions_added', 'doubling dilutions added (positive) or removed (negative)'),
    ('panel_changes', 'isolates_of', 'year, round or plate design of the isolates read at both ceilings: for extensions the new '
                                     'panel (NARMS, first year on the new plate), for contractions the old one (NARMS, last year on the old plate)'),
    ('panel_changes', 'groups', 'groups: taxon and meat source in NARMS, species and round in Spain, laboratory in CRyPTIC'),
    ('extensions_MIC90', 'programme, organism, drug', 'programme, organism and drug code'),
    ('extensions_MIC90', 'source_round_or_laboratory', 'NARMS retail meat source; Spain monitoring round; ' + LAB),
    ('extensions_MIC90', 'dilutions_added', 'doubling dilutions added by the extension'),
    ('extensions_MIC90', 'decision_at_old_ceiling', 'MIC90 decision at the old ceiling, with the type of an unresolved result'),
    ('extensions_MIC90', 'decision_at_new_ceiling', 'MIC90 decision at the new ceiling'),
    ('extensions_MIC90', 'n', 'isolates, the same at both ceilings: NARMS first year on the new plate, Spain 2022 or 2024 '
                              'round, CRyPTIC UKMYC6 isolates'),
    ('NARMS_extension_readings', 'drug', 'drug code'),
    ('NARMS_extension_readings', 'U_old, U_new', 'ceiling (highest tested concentration) of the old and of the new plate, mg/L'),
    ('NARMS_extension_readings', 'organism, source', 'organism and retail meat source'),
    ('NARMS_extension_readings', 'old_year, new_year', 'last year on the old plate and first year on the new plate; the '
                                                       'isolates are those of new_year'),
    ('NARMS_extension_readings', 'n', 'isolates'),
    ('NARMS_extension_readings', 'above_old, above_new', 'readings above U_old and above U_new'),
    ('NARMS_extension_readings', 'recovered', 'above_old − above_new: readings above the old ceiling with a numerical MIC on the wider panel'),
    ('NARMS_extension_readings', 'mic90_old, mic90_new, p95_old, p95_new, p99_old, p99_new', DECS),
    ('NARMS_contractions', 'old_plate, new_plate', 'codes of the old plate and of the new plate, which has the lower ceiling'),
    ('NARMS_contractions', 'drug', 'drug code'),
    ('NARMS_contractions', 'U_old, U_new', 'ceiling of the old plate and the lower ceiling of the new plate, mg/L'),
    ('NARMS_contractions', 'organism, source', 'organism and retail meat source'),
    ('NARMS_contractions', 'year', 'last year on the old plate; its isolates are read at both ceilings'),
    ('NARMS_contractions', 'n', 'isolates'),
    ('NARMS_contractions', 'A_old, A_new', 'readings above U_old and above U_new'),
    ('NARMS_contractions', 'numeric_lost', 'numerical readings above U_new, which become readings above U at the new ceiling'),
    ('NARMS_contractions', 'mic90_old, mic90_new, p95_old, p95_new, p99_old, p99_new', DECS),
    ('CRyPTIC_contractions', 'drug', 'drug code'),
    ('CRyPTIC_contractions', 'laboratory', LAB),
    ('CRyPTIC_contractions', 'n', 'UKMYC5 isolates of the laboratory'),
    ('CRyPTIC_contractions', 'U_old, U_new', 'ceiling on UKMYC5 and the lower ceiling on UKMYC6, mg/L'),
    ('CRyPTIC_contractions', 'A_old, M_old, A_new, M_new', 'readings above the ceiling and unclear readings at it, at U_old (A_old, M_old) '
                                                                 'and at U_new (A_new, M_new)'),
    ('CRyPTIC_contractions', 'percentile', 'MIC90, P95 or P99'),
    ('CRyPTIC_contractions', 'decision_at_old_ceiling', 'decision at the old ceiling, with the type of an unresolved result'),
    ('CRyPTIC_contractions', 'decision_at_new_ceiling', 'decision at the new ceiling'),
    ('virtual_extensions', 'programme, organism, drug', 'programme, organism and drug code'),
    ('virtual_extensions', 'group', 'NARMS meat source, year and plate; Spain round; CRyPTIC laboratory (numbered as in the release) and plate'),
    ('virtual_extensions', 'U_mg_L', 'highest tested concentration of the group, mg/L'),
    ('virtual_extensions', 'dilutions_below_U', 'doubling dilutions between the virtual ceiling and U (1, 2 or 3)'),
    ('virtual_extensions', 'virtual_ceiling_mg_L', 'virtual ceiling U/2^d, mg/L'),
    ('virtual_extensions', 'n', 'isolates'),
    ('virtual_extensions', 'A_old, M_old', 'readings above the virtual ceiling and unclear readings at it'),
    ('virtual_extensions', 'A_new, M_new', 'readings above U and unclear readings at U'),
    ('virtual_extensions', 'decision_at_virtual_ceiling', 'MIC90 decision at the virtual ceiling, with the type of an unresolved result'),
    ('virtual_extensions', 'decision_at_U', 'MIC90 decision at U'),
    ('virtual_extensions', 'share_required', 'fraction (0 to 1) of the A_old + M_old readings that must read at or below U for '
                                             'MIC90 to be within the panel at U: (A_old + M_old − T) / (A_old + M_old), T the '
                                             'largest A + M within the panel for n, at least 0; 1 when no count places MIC90 '
                                             'within the panel for n or when A_old + M_old = 0'),
    ('virtual_extensions', 'share_observed', 'fraction (0 to 1) of the A_old + M_old readings that read at or below U: '
                                             '(A_old + M_old − A_new − M_new) / (A_old + M_old); empty when A_old + M_old = 0'),
    ('ceiling_check', 'programme, ceiling', 'programme; extended (ceiling raised on the new plate) or unchanged (reference)'),
    ('ceiling_check', 'drug, organism', 'drug code and organism'),
    ('ceiling_check', 'stratum', LAB + '; NARMS meat source, last year on the old plate to first year on the new plate'),
    ('ceiling_check', 'ceiling_mg_L', 'ceiling of the old plate, at which both plates are read, mg/L'),
    ('ceiling_check', 'old_plate, new_plate', 'plate designs (CRyPTIC) or plate codes (NARMS)'),
    ('ceiling_check', 'old_above, old_n', 'readings above the ceiling, and all readings, on the old plate'),
    ('ceiling_check', 'new_above, new_n', 'the same on the new plate, read at that ceiling'),
    ('ceiling_check_pooled', 'programme, drugs', 'programme and the strata pooled: drugs with an extended ceiling, drugs with an '
                                                 'unchanged ceiling, or extended without nitrofurantoin'),
    ('ceiling_check_pooled', 'strata', 'strata in the pooled estimate (at least one reading above and one at or below the ceiling)'),
    ('ceiling_check_pooled', 'odds_ratio, lo, hi', 'Mantel-Haenszel odds ratio of a reading above the ceiling, old plate against '
                                                   'new plate, with Robins-Breslow-Greenland 95% limits'),
    ('ceiling_check_pooled', 'breslow_day, breslow_day_df, breslow_day_p', 'Breslow-Day test of homogeneity of the odds ratios: '
                                                                           'statistic, degrees of freedom, P value'),
    ('ceiling_check_pooled', 'old_above, old_n, new_above, new_n', 'readings above the ceiling and all readings on the old and on '
                                                                   'the new plate, summed over these strata'),
    ('ceiling_check_pooled', 'old_higher, new_higher', 'strata with the higher proportion above the ceiling on the old plate, '
                                                       'or on the new plate')]])
_blocks = (ext, nxb, vex, shr, shr2, ncb, nct, cct, nfb)
for s_, df_ in [('Summary', None)] + list(data2.items()):
    listed = [c for x in cols2[cols2.sheet == s_].column for c in x.split(', ')]
    shown = list(dict.fromkeys(c for b in _blocks for c in b.columns)) if df_ is None else list(df_.columns)
    assert sorted(listed) == sorted(shown) and len(listed) == len(set(listed)), (s_, listed, shown)   # every column, once
with pd.ExcelWriter(S + 'S2_Table.xlsx', engine='openpyxl') as w:
    write_blocks(w, 'README', [('table', readme2), ('title', 'Columns of each sheet (concentrations in mg/L)'), ('table', cols2)])
    write_blocks(w, 'Summary', [
        ('title', 'Real panel extensions, MIC90: decisions at the old and the new ceiling (same isolates)'), ('table', ext),
        ('text', inh_text),
        ('title', 'NARMS extensions: readings above the old ceiling'), ('table', nxb),
        ('title', 'Virtual extensions, MIC90: all groups read at U/2^d and at U'), ('table', vex), ('text', vex_text),
        ('title', 'Share of readings above U that must lie within one added dilution for MIC90 to enter the panel'),
        ('table', shr), ('table', shr2),
        ('title', 'NARMS contractions (enterococci), MIC90'), ('table', ncb), ('table', nct),
        ('title', 'CRyPTIC contractions (bedaquiline, clofazimine, delamanid; UKMYC5 isolates)'), ('table', cct),
        ('title', 'Virtual against physical ceilings: nitrofurantoin in E. faecium (NARMS)'), ('table', nfb)])
    for name, df_ in data2.items():
        df_.to_excel(w, sheet_name=name, index=False)

# ---- S3 Table, sensitivity analyses (MIC90)
import json  # noqa: E402
DE = json.load(open(O + 'design_effect.json', encoding='utf-8'))
DG = pd.read_csv(O + 'design_effect_groups.csv')
sens = []
for r in DG.itertuples():
    sens.append(dict(programme='NARMS', drug=r.drug, group=f'{r.taxon}|{r.SOURCE}|{r.YEAR}|{r.PLATE}', n=r.n, A=r.A, M=r.M,
                     design_effect=round(r.deff_estimate, 3), primary=dec_deff(r.A, r.M, r.n, 0.9),
                     with_design_effect=dec_deff(r.A, r.M, r.n, 0.9, deff=r.deff_estimate),
                     with_upper95_design_effect=dec_deff(r.A, r.M, r.n, 0.9, deff=r.deff_upper95),
                     alpha_5pct_per_tail=dec_deff(r.A, r.M, r.n, 0.9, a=0.05)))
for r in C.itertuples():
    sens.append(dict(programme='CRyPTIC', drug=r.drug, group=f'{r.site}|{r.plate}', n=r.n, A=r.A, M=r.M,
                     design_effect=round(DE['estimate']['deff_median'], 3), primary=dec_deff(r.A, r.M, r.n, 0.9),
                     with_design_effect=dec_deff(r.A, r.M, r.n, 0.9, deff=DE['estimate']['deff_median']),
                     with_upper95_design_effect=dec_deff(r.A, r.M, r.n, 0.9, deff=DE['estimate']['deff_p90']),
                     alpha_5pct_per_tail=dec_deff(r.A, r.M, r.n, 0.9, a=0.05)))
S3 = pd.DataFrame(sens)
A = pd.read_csv(O + 'cryptic_audit.csv')
summ = []
for v, lab in (('primary', 'all released readings'), ('S1', 'high-quality readings only'), ('S2', 'low-quality readings at U or >U counted as unclear')):
    for p in (0.9, 0.95, 0.99):
        c = A[(A.variant == v) & (A.p == p)].status.value_counts()
        summ.append(dict(analysis=lab, percentile=p, within=int(c.get('within', 0)), above=int(c.get('above', 0)), unresolved=int(c.get('unresolved', 0))))
chg = []
for name in ('NARMS', 'CRyPTIC'):
    s_ = S3[S3.programme == name]
    for col in ('with_design_effect', 'with_upper95_design_effect', 'alpha_5pct_per_tail'):
        chg.append(dict(programme=name, variant=col, groups=len(s_), changed=int((s_[col] != s_.primary).sum()),
                        within_above_reversals=int(sum({a, b} == {'within', 'above'} for a, b in zip(s_.primary, s_[col])))))
note = pd.DataFrame({'note': [
    f"NARMS: per-group design effect 1 + (sum n_i^2 / n - 1) * rho, rho = {DE['rho']:.4f} (intra-state correlation), upper95 uses rho = {DE['rho_upper95']:.4f}.",
    f"CRyPTIC: no information on clustering within laboratories; 'with_design_effect' uses the NARMS median {DE['estimate']['deff_median']:.2f} and 'with_upper95_design_effect' the NARMS 90th percentile {DE['estimate']['deff_p90']:.2f}.",
    'Decisions use n and the counts divided by the design effect; within from A + M divided by D, above from A divided by D_above = 1 + 1.2 (D - 1).',
    'MIC90_changes, column within_above_reversals: always 0, because a design effect can only make a decision unresolved (S1 Appendix); kept as a check of the code.',
    'CRyPTIC_reading_quality: numbers of CRyPTIC groups with each decision (unresolved of either type) for MIC90, P95 and P99 '
    '(column percentile: 0.9, 0.95, 0.99), with all released readings (the primary analysis) and in the two '
    'sensitivity analyses of S2 Appendix: high-quality readings only, and low-quality readings at U or above U counted '
    'as unclear.',
    f"MIC90_by_group: MIC90 decision of every NARMS and CRyPTIC group (group: taxon, meat source, year and plate in NARMS, "
    f"laboratory and plate in CRyPTIC) without a design effect (primary), with the design effect of column design_effect "
    f"(with_design_effect), with a larger design effect (with_upper95_design_effect) and at the 90% level, 5% in each tail "
    f"(alpha_5pct_per_tail). design_effect is the group's own design effect at rho = {DE['rho']:.4f} in NARMS and the NARMS "
    f"median {DE['estimate']['deff_median']:.2f} in CRyPTIC; with_upper95_design_effect uses, in NARMS, the group's design "
    f"effect at the upper 95% bound of rho ({DE['rho_upper95']:.4f}) and, in CRyPTIC, the NARMS 90th-percentile design "
    f"effect {DE['estimate']['deff_p90']:.2f}. Spain is not included: the design-effect analysis covers NARMS (design "
    f"effects estimated per group) and CRyPTIC (NARMS design effects applied), and no design effect was applied to the "
    f"Spanish groups.",
    'critical_design_effect: every group with its MIC90 decision and, for within and above decisions, the largest design effect at which the decision still holds.',
    'NARMS_frequency_intervals: share of groups with MIC90 not within the panel, and share of groups with the sample MIC90 within the panel whose population MIC90 was not confirmed there; 95% percentile intervals from 100,000 resamples of drug-organism combinations and of isolate sets (taxon, meat source and year).']})
_rb = json.load(open(O + 'robustness_bounds.json', encoding='utf-8'))
FI = pd.DataFrame([dict(resampling_unit=lab_, units=v['units'], resamples=v['resamples'], finding=f_, percent=v[k]['pct'], lower95=v[k]['lo'], upper95=v[k]['hi'])
                   for lab_, v in (('drug-organism combination', _rb['narms_intervals']['by_combination']), ('isolate set (taxon, meat source, year)', _rb['narms_intervals']['by_isolate_set']))
                   for k, f_ in (('not_within', 'MIC90 not within the panel'), ('not_confirmed', 'sample MIC90 within the panel, population MIC90 not confirmed'))])
D_, E_, U_ = R['design_effect'], R['design_effect']['estimate'], R['design_effect']['upper95']
de1 = pd.DataFrame([
    dict(item='intra-state correlation ρ', estimate=round(D_['rho'], 4), upper_95_bound_of_rho=round(D_['rho_upper95'], 4),
         source='R.design_effect.rho, .rho_upper95'),
    dict(item='design effect, median', estimate=round(E_['deff_median'], 2), upper_95_bound_of_rho=round(U_['deff_median'], 2),
         source='R.design_effect.estimate.deff_median, .upper95.deff_median'),
    dict(item='design effect, 90th percentile', estimate=round(E_['deff_p90'], 2), upper_95_bound_of_rho=round(U_['deff_p90'], 2),
         source='R.design_effect.estimate.deff_p90, .upper95.deff_p90'),
    dict(item='design effect, maximum', estimate=round(E_['deff_max'], 2), upper_95_bound_of_rho=round(U_['deff_max'], 2),
         source='R.design_effect.estimate.deff_max, .upper95.deff_max'),
    dict(item='MIC90 decisions made unresolved', estimate=E_['changed'], upper_95_bound_of_rho=U_['changed'],
         source='R.design_effect.estimate.changed, .upper95.changed'),
    dict(item=f"same, % of {D_['groups_total']:,} groups", estimate=round(E_['changed_pct'], 1), upper_95_bound_of_rho=round(U_['changed_pct'], 1),
         source='R.design_effect.estimate.changed_pct, .upper95.changed_pct'),
    dict(item='of these, decisions within the panel', estimate=E_['within_lost'], upper_95_bound_of_rho=U_['within_lost'],
         source='R.design_effect.estimate.within_lost, .upper95.within_lost'),
    dict(item='of these, decisions above the panel', estimate=E_['above_lost'], upper_95_bound_of_rho=U_['above_lost'],
         source='R.design_effect.estimate.above_lost, .upper95.above_lost'),
    dict(item='reversals between within and above', estimate=E_['reversals'], upper_95_bound_of_rho=U_['reversals'],
         source='R.design_effect.estimate.reversals, .upper95.reversals'),
    dict(item='groups informative for ρ', estimate=D_['groups_informative'], upper_95_bound_of_rho='',
         source=f"R.design_effect.groups_informative (of .groups_total {D_['groups_total']})"),
    dict(item='states', estimate=D_['states'], upper_95_bound_of_rho='', source='R.design_effect.states'),
    dict(item='median states per group', estimate=num(D_['median_states_per_group']), upper_95_bound_of_rho='',
         source='R.design_effect.median_states_per_group')])
RC = R['robustness']['CRyPTIC']
de2 = pd.DataFrame([dict(design_effect_used=lab, design_effect=round(RC[k]['deff'], 2), decisions_made_unresolved=RC[k]['to_unresolved'],
                         pct_of_208=round(100 * RC[k]['to_unresolved'] / RC['groups'], 1), reversals=RC[k]['reversals'])
                    for k, lab in (('deff_narms_median', 'NARMS median'), ('deff_narms_p90', 'NARMS 90th percentile'))])
cde = pd.DataFrame([dict(programme=prog, decision=dec, decisions=R['critical_design_effect'][prog][dec]['decisions'],
                         median_critical_design_effect=round(R['critical_design_effect'][prog][dec]['median'], 2))
                    for prog in PROGS for dec in ('within', 'above')])
lv = []
for prog in PROGS:
    c, s_ = R['profile'][prog]['0.9'], R['sample_vs_population'][prog]['0.9']
    g = c['within'] + c['above'] + c['unresolved_n'] + c['unresolved_offscale']
    lv.append(dict(programme=prog, level='95%', within=c['within'], above=c['above'], unresolved_too_few_isolates=c['unresolved_n'],
                   unresolved_readings_above_U=c['unresolved_offscale'], not_within_pct=round(100 * (g - c['within']) / g, 1),
                   sample_value_within=s_['sample_within'], not_confirmed=s_['not_confirmed'],
                   not_confirmed_pct=round(s_['not_confirmed_pct'], 1), decisions_changed_from_95=None, decisions_changed_pct=None))
    L_ = R['level90_mic90'][prog]
    rb = R['robustness'].get(prog)       # no entry for Spain: the two cells stay empty (README)
    lv.append(dict(programme=prog, level='90%', within=L_['within'], above=L_['above'], unresolved_too_few_isolates=L_['too_few'],
                   unresolved_readings_above_U=L_['readings_above'], not_within_pct=round(L_['not_within_pct'], 1),
                   sample_value_within=L_['sample_vs_population']['sample_within'], not_confirmed=L_['sample_vs_population']['not_confirmed'],
                   not_confirmed_pct=round(L_['sample_vs_population']['not_confirmed_pct'], 1),
                   decisions_changed_from_95=rb['alpha0.05_changed'] if rb else None,
                   decisions_changed_pct=round(100 * rb['alpha0.05_changed'] / rb['groups'], 1) if rb else None))
lv = pd.DataFrame(lv)
rows = []
for lev, key in (('95% level', 'min_n'), ('90% level', 'min_n_90')):
    for p in PCT:
        rows.append((f'minimum isolates for {PNAME[p]} within the panel, {lev}', '', R[key][p], '', f"R.{key}['{p}']"))
rows += [('fewest isolates at which one reading above or unclear at U still allows MIC90 within the panel, 95% level', '',
          R['one_reading_min_n']['0.025'], '', "R.one_reading_min_n['0.025']"),
         ('same, 90% level', '', R['one_reading_min_n']['0.05'], '', "R.one_reading_min_n['0.05']")]
sg, m39 = R['narms_small_groups'], R['m39_30to35']
assert sg['n30to35'] == m39['groups']
rows += [('groups with fewer than 29 isolates', 'NARMS', sg['lt29'], R['narms']['strata'], 'R.narms_small_groups.lt29'),
         ('same, %', 'NARMS', round(sg['lt29_pct'], 1), '', 'R.narms_small_groups.lt29_pct'),
         ('of these, groups with 10 to 28 isolates', 'NARMS', sg['n10to28'], sg['lt29'], 'R.narms_small_groups.n10to28'),
         ('groups with 30 to 35 isolates', 'NARMS', sg['n30to35'], '', 'R.narms_small_groups.n30to35 (= R.m39_30to35.groups)'),
         ('of these, with at least one reading above or unclear at U (not within the panel at either level)', 'NARMS',
          sg['n30to35_any_top'], sg['n30to35'], 'R.narms_small_groups.n30to35_any_top'),
         ('of these, with none (within the panel at the 90% level only)', 'NARMS', m39['zero_offscale'], sg['n30to35'],
          'R.m39_30to35.zero_offscale')]
mins = long_block(rows)
# text check
assert [tuple(r) for r in de1[['estimate', 'upper_95_bound_of_rho']].itertuples(index=False)] == [
    (0.0296, 0.0321), (1.6, 1.65), (3.58, 3.8), (4.12, 4.38), (496, 527), (8.7, 9.2), (404, 430), (92, 97), (0, 0), (2926, ''),
    (22, ''), (4, '')]
assert [tuple(r)[1:4] for r in de2.itertuples(index=False)] == [(1.6, 5, 2.4), (3.58, 35, 16.8)]
assert [tuple(r)[2:] for r in cde.itertuples(index=False)] == [(2525, 4.35), (1094, 9.6), (19, 4.86), (8, 13.43), (140, 12.88), (39, 25.0)]
l_ = lv.set_index(['programme', 'level'])
assert tuple(l_.loc[('NARMS', '95%'), ['not_within_pct', 'sample_value_within', 'not_confirmed', 'not_confirmed_pct']]) == (55.9, 4118, 1593, 38.7)
assert tuple(l_.loc[('NARMS', '90%'), ['within', 'above', 'unresolved_too_few_isolates', 'unresolved_readings_above_U', 'not_within_pct',
                                       'sample_value_within', 'not_confirmed', 'not_confirmed_pct', 'decisions_changed_from_95',
                                       'decisions_changed_pct']]) == (2655, 1159, 1461, 456, 53.7, 4118, 1463, 35.5, 195, 3.4)
assert tuple(l_.loc[('CRyPTIC', '90%'), ['decisions_changed_from_95', 'decisions_changed_pct']]) == (2, 1.0)
assert [r[2] for r in rows] == [36, 72, 368, 29, 59, 299, 54, 46, 1672, 29.2, 863, 96, 34, 62]
note = pd.concat([note, pd.DataFrame({'note': [
    'Sensitivity: results behind the statements of the main text, with related counts: design effects and the decisions they make unresolved '
    '(NARMS, and the NARMS design effects applied to CRyPTIC), median critical design effects, MIC90 decisions at the 90% level '
    'against the 95% level (including groups whose sample MIC90 was within the panel but whose population MIC90 was not '
    'confirmed), minimum numbers of isolates at both levels and the NARMS groups too small for either.',
    'Sensitivity, block "MIC90 at the 95% and the 90% level": the cells decisions_changed_from_95 and decisions_changed_pct are '
    'empty for Spain; results.json records the number of decisions changed by the 90% level for NARMS and CRyPTIC only.']})],
    ignore_index=True)
ER_ = R['expected_resistance']
ER_tab = pd.DataFrame([dict(exclusion='none (all NARMS groups)', excluded_taxon_drug='', groups_excluded=0,
                            groups_left=ER_['all_groups']['groups'], not_within_pct=round(ER_['all_groups']['not_within_pct'], 2),
                            above_pct=round(ER_['all_groups']['above_pct'], 2))]
                      + [dict(exclusion=k_, excluded_taxon_drug='; '.join(f"{t_}: {' '.join(v_)}" for t_, v_ in ER_[k_]['excluded'].items()),
                              groups_excluded=ER_[k_]['groups_excluded'], groups_left=ER_[k_]['groups_left'],
                              not_within_pct=round(ER_[k_]['not_within_pct'], 2), above_pct=round(ER_[k_]['above_pct'], 2))
                         for k_ in ER_ if k_ != 'all_groups'])
note = pd.concat([note, pd.DataFrame({'note': [
    'expected_resistance: MIC90 decisions of the NARMS groups left after leaving out drugs to which the organism is expected '
    'to be resistant: lincomycin and quinupristin-dalfopristin in E. faecalis, and every drug of a class that EUCAST Expected '
    'Resistant Phenotypes v1.2 (January 2023) marks R for E. faecalis (rule 4.7: macrolides, clindamycin, quinupristin-'
    'dalfopristin, aminoglycosides), E. faecium (rule 4.9: macrolides, aminoglycosides) and Enterobacterales (Table 1: '
    'macrolides). NARMS codes: ERY erythromycin, TYL tylosin, LIN lincomycin, QDA quinupristin-dalfopristin, GEN gentamicin, '
    'KAN kanamycin, STR streptomycin, AZI azithromycin. E. hirae has no row in the EUCAST tables. not_within_pct and '
    'above_pct: percent of the groups left with MIC90 not within the panel and above the panel.']})], ignore_index=True)
# ---- S3 Table, comparison with the sample MIC90 (sample_mic90.py, side_of_u.py, decision_probabilities.py)
SM = pd.DataFrame(R['sample_mic90']['table'])
sm = SM.rename(columns=dict(n='n_isolates_per_sample', populations='set_of_populations', count='populations',
                            sample_wrong='sample_MIC90_wrong_pct', sample_wrong_side='sample_MIC90_on_wrong_side_of_U_pct',
                            replaced_wrong='sample_MIC90_wrong_with_gtU_stored_as_U_pct', within='counts_place_MIC90_within_pct',
                            wrong_after_within='sample_MIC90_wrong_among_those_pct', interval_missed='interval_misses_population_MIC90_pct',
                            interval_right_alone='interval_is_population_MIC90_alone_pct', interval_two_or_more='interval_two_or_more_categories_pct',
                            interval_wrong_alone='interval_is_single_wrong_category_pct'))
sm = sm[['programme', 'n_isolates_per_sample', 'set_of_populations', 'populations', 'sample_MIC90_wrong_pct',
         'sample_MIC90_on_wrong_side_of_U_pct', 'sample_MIC90_wrong_with_gtU_stored_as_U_pct', 'counts_place_MIC90_within_pct',
         'sample_MIC90_wrong_among_those_pct', 'interval_misses_population_MIC90_pct', 'interval_is_population_MIC90_alone_pct',
         'interval_two_or_more_categories_pct', 'interval_is_single_wrong_category_pct']]
_p = [c for c in sm.columns if c.endswith('_pct')]
sm[_p] = sm[_p].astype(float).round(2)
sm = sm.sort_values(['set_of_populations', 'programme', 'n_isolates_per_sample'],
                    key=lambda c: c.map({v: i for i, v in enumerate(SM.populations.unique())}) if c.name == 'set_of_populations'
                    else c.map({'NARMS': 0, 'CRyPTIC': 1}) if c.name == 'programme' else c)
# text check
a_ = SM[SM.populations == 'all'].set_index(['programme', 'n'])
rng = lambda x, d=0: (round(float(x.min()), d), round(float(x.max()), d))
assert rng(a_.sample_wrong) == (6, 28) and rng(a_.replaced_wrong) == (33, 48)
assert (round(a_.sample_wrong['NARMS', 100]), round(a_.sample_wrong['CRyPTIC', 100])) == (9, 19)
assert rng(100 * (1 - a_.sample_wrong_side / a_.sample_wrong)) == (69, 80)
assert rng(a_.wrong_after_within['NARMS']) == (5, 12) and rng(a_.wrong_after_within['CRyPTIC']) == (12, 26)
assert round(a_.interval_missed.max(), 2) == 0.70 and round(a_.interval_wrong_alone.max(), 2) == 0.28
assert rng(a_.interval_right_alone) == (21, 74) and rng(a_.interval_two_or_more) == (26, 78)
assert round((100 * a_.interval_wrong_alone / (a_.interval_wrong_alone + a_.interval_right_alone)).max(), 1) == 1.3
assert (round(a_.interval_right_alone['NARMS', 36]), round(a_.interval_right_alone['NARMS', 300])) == (48, 74)
_ab = SM[SM.populations == 'MIC90 above U'].set_index(['programme', 'n'])['count']
assert [round(100 * _ab[g, 100] / a_['count'][g, 100]) for g in ('NARMS', 'CRyPTIC')] == [28, 25] or \
       [round(100 * _ab[g, 100] / a_['count'][g, 100], 1) for g in ('NARMS', 'CRyPTIC')] == [28.1, 24.5]
assert rng(SM[SM.populations == 'at least 100 isolates'].sample_wrong) == (7, 31)
assert rng(SM[SM.populations == 'at least 100 isolates, no boundary'].sample_wrong) == (5, 30)
su = pd.DataFrame(R['side_of_u']['table'])
_su = su[su.min_group_n == 1]
assert rng(_su.sample_wrong, 1) == (1.4, 7.2) and round(_su.rule_wrong.max(), 2) == 0.20 and rng(_su.no_decision) == (8, 36)
su = su.rename(columns=dict(n='n_isolates_per_sample', min_group_n='smallest_group_kept', groups='populations',
                            sample_wrong='sample_MIC90_wrong_side_pct', rule_wrong='rule_wrong_side_pct',
                            no_decision='rule_no_decision_pct', rule_right='rule_right_side_pct',
                            rule_wrong_if_decided='rule_wrong_side_among_decisions_pct'))
dp = pd.DataFrame(R['decision_probabilities'])
_dp = dp.set_index(['n', 'theta_pct'])
assert [round(_dp.loc[k_, c], 1) for k_ in ((100, 12), (300, 12)) for c in ('sample_within', 'within')] == [33.4, 0.5, 16.4, 0.1]
assert [round(_dp.loc[k_, 'within']) for k_ in ((100, 5), (300, 5))] == [44, 88]
assert [tuple(_dp.loc[(n_, 5), ['sample_max', 'W']]) for n_ in (100, 300)] == [(10, 4), (30, 19)]
dp = dp[['n', 'theta_pct', 'sample_max', 'sample_within', 'W', 'B', 'within', 'no_decision', 'above', 'wrong']].rename(columns=dict(
    n='n_isolates', theta_pct='true_share_above_U_pct', sample_max='most_readings_above_U_with_sample_MIC90_within',
    sample_within='sample_MIC90_within_pct', W='most_readings_above_U_for_within', B='fewest_readings_above_U_for_above',
    within='rule_within_pct', no_decision='rule_no_decision_pct', above='rule_above_pct', wrong='rule_wrong_side_pct'))

# ---- S3 Table, planning (planning.py)
pl = pd.DataFrame(R['planning']['needed'])
plan_ = pl.pivot(index=['percentile', 'share_above_U_pct'], columns='probability_pct', values='isolates').reset_index()
plan_.columns = ['percentile', 'share_above_U_pct', 'isolates_80pct', 'isolates_90pct']
plan_.insert(2, 'lies', ['at or below U' if s_ <= {'MIC90': 10, 'P95': 5, 'P99': 1}[q_] else 'above U' for q_, s_ in zip(plan_.percentile, plan_.share_above_U_pct)])
more_ = pd.DataFrame(R['planning']['more']).rename(columns=dict(n='n_isolates', A='readings_above_U', total='isolates_in_total'))
more_[['within_pct', 'above_pct', 'unresolved_pct']] = more_[['within_pct', 'above_pct', 'unresolved_pct']].round(1)
cal_ = pd.DataFrame(R['planning']['calibration'])
cal_[['calculated_pct', 'observed_pct']] = cal_[['calculated_pct', 'observed_pct']].round(1)
two_ = pd.DataFrame([dict(first_sample='1 to 35 isolates' if 'below' in k_ else '36 to 500 isolates', decision=k_.split(', ')[1].split()[0] + ' the panel',
                          total='fixed before the added isolates are tested' if k_.endswith('fixed') else 'chosen after the first counts',
                          largest_error_pct=round(v_, 1)) for k_, v_ in R['planning']['two_rounds_pct'].items()])

# ---- S3 Table, second reading of the top wells, CRyPTIC (second_reading.py)
sr = R['second_reading']
summ7 = long_block([
    ('MICs (13 drugs, isolates with a plate image)', sr['readings_with_mic'], '', 'R.second_reading.readings_with_mic'),
    ('MICs with both a Vizion and an AMyGDA reading', sr['readings_both'], sr['readings_with_mic'], 'R.second_reading.readings_both'),
    ('above U by both readings', sr['both_above'], sr['readings_both'], 'R.second_reading.both_above'),
    ('above U by the Vizion reading only', sr['worker_only'], sr['readings_both'], 'R.second_reading.worker_only'),
    ('above U by the AMyGDA reading only', sr['software_only'], sr['readings_both'], 'R.second_reading.software_only'),
    ("Cohen's kappa (above U or not)", round(sr['kappa'], 3), '', 'R.second_reading.kappa'),
    ('disagreements, % of MICs that either reading puts above U', round(sr['disagreements_pct_of_any_above'], 1), '',
     'R.second_reading.disagreements_pct_of_any_above'),
    ('disagreements one well apart', sr['one_well_apart'], sr['disagreements'], 'R.second_reading.one_well_apart'),
    ('disagreements labelled HIGH quality', sr['quality_high_among_disagreements'], sr['disagreements'],
     'R.second_reading.quality_high_among_disagreements'),
    ('MICs with a Vizion reading at U or above U', sr['first_reading_at_or_above_U'], sr['readings_both'],
     'R.second_reading.first_reading_at_or_above_U'),
    ('disagreements among them', sr['disagreements_in_first_reading_at_or_above_U'], sr['disagreements'],
     'R.second_reading.disagreements_in_first_reading_at_or_above_U')], programme=False)
dec7 = pd.DataFrame([dict(percentile=f'P{k}' if k != 90 else 'MIC90', groups=v['units'], Vizion_and_AMyGDA_decisions_differ=v['worker_software_differ'],
                          opposite_decisions=v['opposite'], disagreements_unclear_within=v['disagree_unclear']['within'],
                          disagreements_unclear_unresolved=v['disagree_unclear']['unresolved'], disagreements_unclear_above=v['disagree_unclear']['above'],
                          Vizion_within_becomes_unresolved=v['worker_within_to_unresolved'], Vizion_above_becomes_unresolved=v['worker_above_to_unresolved'],
                          second_reading_of_top_wells_gives_full_result=v['second_top_equals_full'])
                     for k, v in ((90, sr['P90']), (95, sr['P95']), (99, sr['P99']))])
units7 = pd.read_csv(O + 'second_reading.csv')
units7 = units7.rename(columns={c: c.replace('worker', 'Vizion').replace('software', 'AMyGDA') for c in units7.columns})

sheets3 = pd.DataFrame([dict(sheet=a, content=b) for a, b in [
    ('Sample_MIC90', 'comparison with the sample MIC90 (Fig 6): every observed NARMS and CRyPTIC histogram is a population, and samples of n '
                     'isolates are evaluated exactly from binomial probabilities; five sets of populations (all; MIC90 at or below U; MIC90 '
                     'above U; at least 100 isolates; at least 100 isolates without populations whose cumulative share reaches 0.90 within '
                     'one isolate of a dilution boundary)'),
    ('Side_of_U', 'the same for the side of U only, with the Spanish groups; groups without unclear readings'),
    ('Decision_probabilities', 'independent isolates, no unclear readings: probability that the sample MIC90 lies within the panel and '
                               'probabilities of the three decisions of the rule at a stated true share of the population above U (Fig 4C '
                               'uses 170 isolates)'),
    ('Planned_isolates', 'number of independent isolates for a new study (Table 2): the fewest from which every larger number up to 5,000 places '
                         'the percentile on its side of U with a probability of at least 80% or 90%, by the true share of the population above U'),
    ('More_isolates', 'unresolved groups of 20 to 500 isolates without unclear readings: probability of each decision on MIC90 when 2, 3 or 5 times '
                      'as many isolates have been tested in total (S1 Appendix, section 9)'),
    ('More_isolates_check', 'the same probabilities against the observed groups of at least 100 isolates taken as populations, by class of the '
                            'calculated probability of a decision, and the largest error of a decision on MIC90 when an unresolved group is tested '
                            'once more (S1 Appendix, section 9)'),
    ('Second_reading', 'readings of the top wells on the CRyPTIC plates by a laboratory scientist (Vizion) and by the AMyGDA software; a '
                       'reading is above U when its well is the well of the readings reported as >; and the MIC90, P95 and P99 decisions of '
                       'the 208 groups from each reading, with disagreements counted as unclear, and with only the MICs first read at U or above U read again'),
    ('Second_reading_groups', 'one row per laboratory, plate and drug: n, readings above U by Vizion, by AMyGDA, by both, disagreements, and '
                              'the counts and decisions of each way of counting'),
    ('Sensitivity', 'summary of the sensitivity analyses quoted in the text'),
    ('MIC90_changes, CRyPTIC_reading_quality, MIC90_by_group, critical_design_effect, NARMS_frequency_intervals, expected_resistance',
     'described in the notes below')]])
cols3 = pd.DataFrame([dict(sheet=a, column=b, meaning=c) for a, b, c in [
    ('Sample_MIC90', 'populations', 'number of observed histograms (groups) treated as populations; results are averaged over them with equal weight'),
    ('Sample_MIC90', 'sample_MIC90_wrong_pct', '% of samples whose sample MIC90 (rank ceil(0.9 n), the sign > kept) is another category than the population MIC90'),
    ('Sample_MIC90', 'sample_MIC90_on_wrong_side_of_U_pct', '% of samples in which it also lies on the other side of U'),
    ('Sample_MIC90', 'sample_MIC90_wrong_with_gtU_stored_as_U_pct', 'the same error when a reading >U is stored as the number U; always 100 when the population MIC90 lies above U'),
    ('Sample_MIC90', 'counts_place_MIC90_within_pct', '% of samples in which the counts place MIC90 within the panel'),
    ('Sample_MIC90', 'sample_MIC90_wrong_among_those_pct', '% of these samples whose sample MIC90 is another category than the population MIC90; when the '
                                                           'population MIC90 lies above U, such samples are the wrong decisions themselves'),
    ('Sample_MIC90', 'interval_misses_population_MIC90_pct', '% of samples whose 95% interval does not hold the population MIC90'),
    ('Sample_MIC90', 'interval_is_population_MIC90_alone_pct, interval_two_or_more_categories_pct, interval_is_single_wrong_category_pct',
     '% of samples whose interval is the population MIC90 alone, covers two or more categories, or is one wrong category; the three add up to 100'),
    ('Side_of_U', 'smallest_group_kept', '1: every group without unclear readings; 36 or 170: groups with fewer isolates left out, 170 isolates per sample'),
    ('Side_of_U', 'sample_MIC90_wrong_side_pct', '% of samples in which the sample MIC90 lies on the other side of U than the population MIC90'),
    ('Side_of_U', 'rule_wrong_side_pct, rule_no_decision_pct, rule_right_side_pct', '% of samples in which the rule places MIC90 on the wrong side of U, gives no decision, or places it on the right side'),
    ('Side_of_U', 'rule_wrong_side_among_decisions_pct', "the rule's errors as a share of the samples it decides"),
    ('Decision_probabilities', 'true_share_above_U_pct', 'true share of the population above U; the population MIC90 lies at or below U when it is at most 10%'),
    ('Decision_probabilities', 'most_readings_above_U_with_sample_MIC90_within, sample_MIC90_within_pct', 'largest number of readings above U with which the sample MIC90 still lies within the panel, and the probability of such a sample'),
    ('Decision_probabilities', 'most_readings_above_U_for_within, fewest_readings_above_U_for_above', 'the values of Table 1'),
    ('Decision_probabilities', 'rule_within_pct, rule_no_decision_pct, rule_above_pct', 'probability (%) of each decision of the rule'),
    ('Decision_probabilities', 'rule_wrong_side_pct', 'probability (%) of a decision on the wrong side of U'),
    ('Planned_isolates', 'lies', 'side of U on which the population percentile lies at that share'),
    ('Planned_isolates', 'isolates_80pct, isolates_90pct', 'number of isolates for a probability of at least 80% or 90%'),
    ('More_isolates', 'within_pct, above_pct, unresolved_pct', 'probability (%) that the whole group is placed within the panel, above it, or remains unresolved; '
                                                              'beta-binomial distribution of the added readings above U (Jeffreys prior)'),
    ('More_isolates_check', 'calculated_pct, observed_pct', 'mean calculated probability of a decision, and percentage of the samples from the observed groups that reached one')]])
with pd.ExcelWriter(S + 'S3_Table.xlsx', engine='openpyxl') as w:
    write_blocks(w, 'README', [('title', 'Sheets'), ('table', sheets3), ('title', 'Columns of the first sheets (percentages of samples unless stated)'),
                               ('table', cols3), ('title', 'Notes on the sensitivity analyses'), ('table', note)])
    sm.to_excel(w, sheet_name='Sample_MIC90', index=False)
    su.to_excel(w, sheet_name='Side_of_U', index=False)
    dp.to_excel(w, sheet_name='Decision_probabilities', index=False)
    plan_.to_excel(w, sheet_name='Planned_isolates', index=False)
    more_.to_excel(w, sheet_name='More_isolates', index=False)
    write_blocks(w, 'More_isolates_check', [('title', 'Calculated and observed probability of a decision (first samples of 50, 100 and 170 isolates, totals of 2, 3 and 5 times that number)'),
                                            ('table', cal_), ('title', 'Largest error of the final decision on MIC90 when an unresolved group is tested once more (totals up to 5 times the first number, at least 180)'), ('table', two_)])
    write_blocks(w, 'Second_reading', [('title', 'Readings'), ('table', summ7), ('title', 'Decisions of the 208 groups'), ('table', dec7)])
    units7.to_excel(w, sheet_name='Second_reading_groups', index=False)
    write_blocks(w, 'Sensitivity', [
        ('title', 'Design effects for clustering by state (NARMS, MIC90)'), ('table', de1),
        ('title', f"NARMS design effects applied to CRyPTIC ({RC['groups']} groups)"), ('table', de2),
        ('title', 'Critical design effect: median over decisions'), ('table', cde),
        ('title', 'MIC90 at the 95% and the 90% level (2.5% or 5% in each tail)'), ('table', lv),
        ('title', 'Minimum numbers of isolates and small groups (MIC90)'), ('table', mins)])
    pd.DataFrame(chg).to_excel(w, sheet_name='MIC90_changes', index=False)
    pd.DataFrame(summ).to_excel(w, sheet_name='CRyPTIC_reading_quality', index=False)
    S3.to_excel(w, sheet_name='MIC90_by_group', index=False)
    pd.read_csv(O + 'critical_deff_groups.csv').drop(columns=['sample_within', 'not_within', 'not_confirmed', 'combination']).to_excel(w, sheet_name='critical_design_effect', index=False)
    FI.to_excel(w, sheet_name='NARMS_frequency_intervals', index=False)
    ER_tab.to_excel(w, sheet_name='expected_resistance', index=False)

print(pd.DataFrame(chg).to_string(index=False))
print(T1.groupby('programme').MIC90.value_counts().unstack().to_string())

# ---- the three workbooks in a readable form: laboratories by number, parts of a group separated by commas, at most five
# significant digits for computed percentages and shares (values with up to seven digits, such as concentrations, are kept)
import re  # noqa: E402
import openpyxl  # noqa: E402
HEAD = dict(DRUG='drug', PLATE='plate', site='laboratory')
for f in ('S1_Table.xlsx', 'S2_Table.xlsx', 'S3_Table.xlsx'):
    wb = openpyxl.load_workbook(S + f)
    for ws in wb:
        for row in ws.iter_rows():
            for c in row:
                v = c.value
                if isinstance(v, str) and ws.title != 'README' and not v.startswith(('R.', 'derived')):
                    v = re.sub(r'\bsite\.0*(\d+)', r'laboratory \1', v).replace('->', ' to ')
                    c.value = HEAD.get(v, v.replace('|', ', '))
                elif isinstance(v, float) and len(repr(v).lstrip('-0.').replace('.', '')) > 7:
                    c.value = float(f'{v:.5g}')
    wb.save(S + f)
