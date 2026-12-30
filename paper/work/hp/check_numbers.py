"""Every number in the manuscript text must come from out/results.json (directly or by a stated derivation), from
the other outputs it names (cryptic_unclear_definitions.json, cryptic_one_per_patient.json,
cryptic_audit.csv, data/narms_strata_audit.csv, s5_results.json, s5_bio_results.json, s5_bio_a_infantis.csv, s5_narms_changes.csv,
s5_efsa_groups.csv) or from an explicit list of context numbers (years,
concentrations, software versions, definitions).
Usage: python check_numbers.py Manuscript.tex (or .docx) -> lists numbers that are in neither set; exit code 1 if any."""
import csv
import json
import os
import re
import subprocess
import sys

sys.stdout.reconfigure(encoding='utf-8')                  # the same output bytes under every locale
HP = os.path.dirname(os.path.abspath(__file__))           # work/hp
R = json.load(open(os.path.join(HP, 'out', 'results.json'), encoding='utf-8'))
allowed = {}


def add(v, why):
    for x in {v, round(v, 2), round(v, 1), round(v)} if isinstance(v, float) else {v}:
        allowed.setdefault(float(x), why)


def walk(o, path=''):
    if isinstance(o, dict):
        for k, v in o.items():
            walk(v, f'{path}.{k}')
    elif isinstance(o, list):
        for i, v in enumerate(o):
            walk(v, f'{path}[{i}]')
    elif isinstance(o, (int, float)) and not isinstance(o, bool):
        add(float(o) if isinstance(o, float) else o, 'results' + path)


walk(R)
pct = lambda a, b: 100 * a / b
# derived quantities used in the text
for prog, P in R['profile'].items():
    for p, c in P.items():
        tot = sum(c.values())
        for k, v in c.items():
            add(pct(v, tot), f'{prog} {p} {k} %')
        add(pct(tot - c['within'], tot), f'{prog} {p} not within %')
        add(c['unresolved_n'] + c['unresolved_offscale'], f'{prog} {p} unresolved total')
b36 = R['profile_narms_n36']
add(b36['mic90']['above'] + b36['mic90']['unresolved_offscale'], 'NARMS n>=36 not within')
add(pct(b36['mic90']['above'] + b36['mic90']['unresolved_offscale'], b36['groups']), 'NARMS n>=36 not within %')
add(pct(R['group_sizes']['NARMS']['lt36'], R['narms']['strata']), 'NARMS n<36 %')
for prog, rb in R['robustness'].items():
    for k in ('deff_narms_median', 'deff_narms_p90'):
        if k in rb:
            add(pct(rb[k]['to_unresolved'], rb['groups']), f'{prog} {k} %')
    add(pct(rb['alpha0.05_changed'], rb['groups']), f'{prog} alpha %')
add(36 - R['worked_examples']['too_few']['n'], 'worked example: isolates still needed')
add(4, 'median states per NARMS group (design_effect.median_states_per_group)')
for k in ('rho', 'rho_upper95'):
    allowed.setdefault(round(R['design_effect'][k], 3), 'design effect ' + k)
for prog in ('NARMS', 'CRyPTIC'):
    for r in R['benchmark'][prog]:
        for k, v in r.items():
            add(v, f'benchmark {prog} {k}')
ex = R['extensions']
add(sum(ex[k]['groups'] for k in ex), 'extension groups total')
bd = ex['above']['by_doublings']
add(bd['1']['groups'] + bd['2']['groups'], 'real above groups with one or two added dilutions')
add(R['narms_contractions']['mic90']['within']['within'] + R['narms_contractions']['mic90']['above']['within'] + R['narms_contractions']['mic90']['unresolved']['within'], 'NARMS contraction within at old')
add(R['narms_contractions']['mic90']['above']['unresolved'] + R['narms_contractions']['mic90']['unresolved']['unresolved'], 'NARMS contraction unresolved at old')
add(R['narms_contractions']['mic90']['above']['within'] + R['narms_contractions']['mic90']['unresolved']['within'], 'NARMS contraction: MIC90 decisions within the panel lost (outer key new, inner key old)')
cc = R['cryptic_contractions']['0.99']
add(sum(v.get('within', 0) for v in cc.values()), 'CRyPTIC P99 within at old ceiling')
add(sum(sum(v.values()) for v in R['cryptic_contractions']['0.9'].values()), 'CRyPTIC contraction groups')
add(R['cryptic']['rows'] - R['cryptic']['with_plate'], 'CRyPTIC isolates without plate')
add(R['cryptic']['rows'] + 2, 'published CRyPTIC isolates (compendium title)')
add(abs(R['cryptic']['gate']['per_drug_total_minus_published']), 'CRyPTIC per-drug total difference')
add(R['narms']['readings'], 'NARMS readings')
add(R['min_n_90']['0.9'] - 1, 'largest n below the 90% minimum (range 10 to 28)')
add(0.001, 'P-value bound for the Breslow-Day tests (results.ceiling_check.breslow_day_p_max is below it)')
assert R['ceiling_check']['breslow_day_p_max'] < 0.001
add(R['narms_small_groups']['n30to35'] - R['narms_small_groups']['n30to35_any_top'], 'NARMS 30-35 isolates without readings at the top well')

# numbers from the other outputs of the reproducibility package that the manuscript quotes
O = os.path.join(HP, 'out')
UD = json.load(open(os.path.join(O, 'cryptic_unclear_definitions.json'), encoding='utf-8'))['summaries']['plan']
add(UD['readings_unclear'], 'CRyPTIC unclear readings, definition of the analysis plan (cryptic_unclear_definitions.json)')
for p in ('MIC90', 'P99'):
    add(UD['groups'][p]['within'], f'CRyPTIC {p} within the panel, definition of the analysis plan (cryptic_unclear_definitions.json)')
cs = R['cryptic_sensitivity']
for p in ('P90', 'P95', 'P99'):
    add(cs['plan']['units'] - cs[p]['missing_can_change_plan'], f'CRyPTIC {p} decisions that hold wherever the missing readings lie')
OPP = json.load(open(os.path.join(O, 'cryptic_one_per_patient.json'), encoding='utf-8'))
for p in ('P90', 'P95', 'P99'):
    add(OPP[p]['changed_first_isolate'], f'CRyPTIC {p} decisions changed by one isolate per patient (cryptic_one_per_patient.json)')
# decisions in groups of at least 36 isolates
for prog, name in (('NARMS', 'narms'), ('Spain', 'spain'), ('CRyPTIC', 'cryptic')):
    c = R['profile'][prog]['0.9']
    big_n = sum(c.values()) - R['group_sizes'][prog]['lt36'] if prog != 'Spain' else sum(c.values())
    dec = (b36['mic90']['within'] + b36['mic90']['above']) if prog == 'NARMS' else None
    add(big_n, f'{prog}: groups with at least 36 isolates')
    if dec:
        add(dec, f'{prog}: MIC90 decided in groups with at least 36 isolates')
        add(pct(dec, big_n), f'{prog}: the same, %')
with open(os.path.join(O, 'cryptic_audit.csv'), encoding='utf-8', newline='') as fh:
    big = [r for r in csv.DictReader(fh) if r['variant'] == 'primary' and float(r['p']) == 0.9 and int(r['n']) >= 36]
add(sum(r['status'] != 'unresolved' for r in big), 'CRyPTIC: MIC90 decided in groups with at least 36 isolates')
add(pct(sum(r['status'] != 'unresolved' for r in big), len(big)), 'CRyPTIC: the same, %')
# comparison with the sample MIC90 (results.sample_mic90): shares derived from two entries
SM = {(r['programme'], r['n'], r['populations']): r for r in R['sample_mic90']['table']}
for (prog, n, pops), r in SM.items():
    if pops == 'all':
        add(100 * (1 - r['sample_wrong_side'] / r['sample_wrong']), f'{prog} {n}: errors of the sample MIC90 on the right side of U, %')
        add(pct(r['interval_wrong_alone'], r['interval_wrong_alone'] + r['interval_right_alone']), f'{prog} {n}: wrong among single categories, %')
        add(pct(SM[(prog, n, 'MIC90 above U')]['count'], r['count']), f'{prog}: histograms with MIC90 above U, %')
c = R['profile']['NARMS']['0.9']
add(sum(c.values()) - c['within'], 'NARMS: MIC90 not placed within the panel')
# conclusive NARMS decisions that hold at a design effect of 2 and of 3 (critical_deff_groups.csv)
with open(os.path.join(O, 'critical_deff_groups.csv'), encoding='utf-8', newline='') as fh:
    crit = [float(r['critical_design_effect']) for r in csv.DictReader(fh) if r['programme'] == 'NARMS' and r['MIC90'] in ('within', 'above')]
add(len(crit), 'NARMS: conclusive MIC90 decisions')
for D in (2, 3):
    add(sum(v >= D for v in crit), f'NARMS: conclusive decisions that hold at a design effect of {D}')
    add(pct(sum(v >= D for v in crit), len(crit)), f'NARMS: the same at {D}, %')
sr = R['second_reading']
add(sr['both_above'] + sr['worker_only'] + sr['software_only'], 'CRyPTIC: MICs above U by either reading')
for k, v in R['expected_resistance'].items():
    if k != 'all_groups':
        add(round(v['groups_left'] * v['not_within_pct'] / 100), f'NARMS without {k}: MIC90 not placed within the panel')
# the NARMS group of the Results (data/narms_strata_audit.csv)
with open(os.path.join(HP, '..', '..', 'data', 'narms_strata_audit.csv'), encoding='utf-8', newline='') as fh:
    ex = [r for r in csv.DictReader(fh) if (r['taxon'], r['drug'], r['SOURCE'], r['YEAR'], r['PLATE']) ==
          ('Salmonella', 'COT', 'Retail Chickens', '2019', 'CMV4AGNF')]
assert len(ex) == 1
add(int(ex[0]['n']), 'Results: Salmonella, trimethoprim-sulfamethoxazole, retail chicken 2019, isolates')
add(int(ex[0]['A']), 'Results: the same group, readings above U')
add(pct(int(ex[0]['A']), int(ex[0]['n'])), 'Results: the same group, % above U')
# sample MIC90 within the panel, not confirmed although the group was large enough: by the readings above U, or by
# the unclear readings alone (results.sample_vs_population)
for prog, P in R['sample_vs_population'].items():
    for p, s_ in P.items():
        add(s_['not_confirmed_readings'] - s_['not_confirmed_unclear_only'], f'{prog} {p}: not confirmed because of readings above U')
        add(s_['not_confirmed_unclear_only'], f'{prog} {p}: not confirmed because of the unclear readings alone')
# example of clustering in the Discussion and S1 Appendix: 1020 isolates in 2, 6 or 30 clusters at the NARMS estimate of rho
add(1020, 'clustering example: isolates')
for k in (2, 6, 30):
    m = 1020 // k
    add(m, f'clustering example: {k} clusters of {m} isolates')
    add(round(1020 / (1 + (m - 1) * R['design_effect']['rho'])), f'clustering example: independent isolates that {k} clusters of {m} are worth')
# planning (results.planning): probability that the first counts and more isolates give a decision, and 100 less it
for r in R['planning']['more']:
    if r['n'] == 100:
        add(100 - r['unresolved_pct'], f"100 isolates, {r['A']} above U, {r['total']} in total: decision, %")
add(R['planning']['calibration_largest_difference_points'], 'planning: largest difference between calculated and observed probabilities')
# real extensions named in Results (results.extension_groups)
eg = R['extension_groups']
big = [g for g in eg if g['n'] >= 36]
add(len([g for g in eg if g['prog'] == 'Spain' and g['drug'] == 'CIP' and g['new'] == 'within']), 'Spanish ciprofloxacin groups within the panel after the extension')
add(len([g for g in big if g['drug'] == 'RIF' and g['old'] == 'above' and g['new'] == 'above']), 'rifampicin groups (36 or more isolates) above the panel at both ceilings')
add(len([g for g in big if g['drug'] == 'INH' and g['old'] == 'above']), 'isoniazid groups (36 or more isolates) above the old ceiling')
add(len([g for g in big if g['drug'] == 'INH' and g['old'] == 'above' and g['new'] == 'within']), 'isoniazid groups that entered the panel')
add(min(g['n'] for g in eg if g['prog'] == 'Spain'), 'smallest Spanish group (isolates per round)')

# decisions at the ECOFF (Fig 7 and the section "The same counts at an ECOFF"): s5_results.json, s5_bio_results.json and
# s5_narms_changes.csv, written by s5_applications.py and s5_biology.py
S5 = json.load(open(os.path.join(O, 's5_results.json'), encoding='utf-8'))
SB = json.load(open(os.path.join(O, 's5_bio_results.json'), encoding='utf-8'))
add(SB['a']['inf_2016']['n'], 'ECOFF: S. Infantis from retail chicken in 2016, isolates')
add(SB['a']['inf_2016']['A'], 'ECOFF: the same group, isolates above the ECOFF of ciprofloxacin')
with open(os.path.join(O, 's5_bio_a_infantis.csv'), encoding='utf-8', newline='') as fh:
    all16 = next(r for r in csv.DictReader(fh) if r['row'] == 'All serovars' and r['year'] == '2016')
add(int(all16['n']), 'ECOFF: Salmonella from retail chicken in 2016, isolates of all serovars')
add(int(all16['A']), 'ECOFF: the same group, isolates above the ECOFF of ciprofloxacin')
add(SB['a']['years'], 'ECOFF: years with NARMS readings (2002 to 2019 without 2015)')
assert SB['a']['other_within_years'] == SB['a']['years']       # "in all 17 years"
add(SB['a']['first_above_all'] - SB['a']['first_above_infantis'], 'ECOFF: years by which Infantis preceded all serovars')
for v in SB['a']['inf_share_of_above']['2019']:
    add(v, 'ECOFF: isolates above the ECOFF in 2019, Infantis and all serovars')
add(SB['b']['above_per_serovar']['Infantis'], 'ECOFF: drugs for which Infantis lay above the ECOFF')
add(len(SB['b']['drugs']), 'ECOFF: drugs compared between serovars')
add(len(SB['b']['serovars']), 'ECOFF: serovars compared')
for v in (min(SB['b']['isolates'].values()), max(SB['b']['isolates'].values())):
    add(v, 'ECOFF: isolates of the serovars compared, smallest and largest number')
assert all(v['above'] == v['years'] for k, v in SB['c'].items() if k in ('Retail Chickens', 'Retail Ground Turkey'))
assert all(v['within'] == v['years'] for k, v in SB['c'].items() if k in ('Retail Ground Beef', 'Retail Pork Chops'))
jej = [v for k, v in SB['d'].items() if k.endswith('C. jejuni')]
col = [v for k, v in SB['d'].items() if k.endswith('C. coli')]
assert all(v['within'] == v['rounds'] for v in jej)             # "in all 17 rounds"
add(sum(v['rounds'] for v in jej), 'ECOFF: rounds of C. jejuni, all with P95 at or below the ECOFF of erythromycin')
add(sum(v['above'] for v in col), 'ECOFF: rounds of C. coli with P95 above the ECOFF of erythromycin')
add(sum(v['rounds'] for v in col), 'ECOFF: rounds of C. coli')
add(SB['decisions'], 'ECOFF: decisions shown in Fig 7')
add(S5['tl_series'], 'ECOFF: NARMS series read at a common concentration')
add(S5['tl_mic90_changes'], 'ECOFF: changes of the MIC90 decision between consecutive decided years')
add(S5['tl_mic90_changes_confirmed'], 'ECOFF: changes confirmed by the next decided year')
with open(os.path.join(O, 's5_narms_changes.csv'), encoding='utf-8', newline='') as fh:
    chg = [r for r in csv.DictReader(fh) if r['percentile'] == 'mic90' and r['confirmed'] == 'True']
assert len(chg) == S5['tl_mic90_changes_confirmed']
assert not any(r['plate_change'] == 'True' for r in chg if r['to'] == 'above')    # "both rises on an unchanged plate"
add(sum(r['to'] == 'above' for r in chg), 'ECOFF: confirmed rises of MIC90')
add(sum(r['to'] == 'within' for r in chg), 'ECOFF: confirmed falls of MIC90')
add(sum(r['to'] == 'within' and r['plate_change'] == 'True' for r in chg), 'ECOFF: confirmed falls that came with a new plate design')
EF = S5['efsa']
add(EF['groups'], 'EU tables for 2018: groups')
add(EF['n_ge_368'], 'EU tables for 2018: groups with at least 368 isolates')
ec, sa = EF['by_organism']['E. coli'], EF['by_organism']['Salmonella']
for v in (ec['groups'], ec['mic90']['within'], ec['mic90']['above']):
    add(v, 'EU tables for 2018: indicator E. coli, groups and MIC90 decisions at the ECOFF')
for v in (sa['groups'], sa['mic90']['unresolved: too few isolates'], sa['median_n']):
    add(v, 'EU tables for 2018: Salmonella, groups, groups with too few isolates and median isolates')
with open(os.path.join(O, 's5_efsa_groups.csv'), encoding='utf-8', newline='') as fh:
    sal_n = [int(r['n']) for r in csv.DictReader(fh) if r['organism'] == 'Salmonella']
assert len(sal_n) == sa['groups'] and 2 * sum(v < 36 for v in sal_n) > len(sal_n)   # "more than half ... smaller than this minimum"

# exact binomial probabilities quoted in the Discussion
from math import comb


def cdf(k, n, q):
    """P(X <= k) for X binomial(n, q)."""
    return sum(comb(n, i) * q ** i * (1 - q) ** (n - i) for i in range(k + 1))


# label criterion: the sample MIC90 lies at or below a breakpoint when at most 10% of the isolates read above it
add(300 // 10, 'label criterion: readings above the breakpoint that the sample MIC90 of 300 isolates allows')
assert abs(cdf(10, 100, 0.12) - 1 / 3) < 0.005              # "a third of samples of 100 isolates"
add(round(100 * cdf(30, 300, 0.12)), 'label criterion: 12% above the breakpoint, samples of 300 that meet it, %')
# S. Infantis in 2016: the probability of its count, or a higher one, if 10% of the population lay above the ECOFF
add(round(100 * (1 - cdf(SB['a']['inf_2016']['A'] - 1, SB['a']['inf_2016']['n'], 0.10)), 1),
    'ECOFF: 5 or more of 12 isolates above it if 10% of the population is, %')
# lot quality assurance sampling: 44 isolates, decision number 5 (thresholds 5% and 20%), population with 10% resistant
for v in (44, 20):
    add(v, 'LQAS plan: isolates and upper threshold (%)')
add(round(100 * (1 - cdf(4, 44, 0.10))), 'LQAS plan: a population with 10% resistant classified as high, %')
w44 = max(k for k in range(-1, 45) if k < 0 or cdf(k, 44, 0.10) <= 0.025)
b44 = min(k for k in range(0, 46) if 1 - cdf(k - 1, 44, 0.10) <= 0.025)
add(round(100 * (cdf(b44 - 1, 44, 0.10) - (cdf(w44, 44, 0.10) if w44 >= 0 else 0))), 'the rule on 44 isolates, 10% above c: unresolved, %')
# examples of small groups: 29 isolates, too few for MIC90, and 37, enough only without a reading above U
assert 0.9 ** 29 > 0.025 >= 0.9 ** 37 and cdf(1, 37, 0.10) > 0.025
for v in (29, 37):
    add(v, 'examples of small groups, isolates')

CONTEXT = {
    'years': [2015, 1989, 1934, 1936, 1941, 1983, 1981, 2002, 2010, 2013, 2016, 2018, 2020, 2021, 2022, 2024, 2025, 2026, 2028, 2034, 2017, 2019, 2023, 2014, 2007, 1965],
    'percentile orders and definitions': [90, 95, 99, 0.9, 0.90, 0.95, 0.99, 50, 10, 2.5, 5, 0.025, 1, 2, 3, 4, 6, 7, 8, 3, 50],
    'ceilings and concentrations (mg/L, from the plate designs)': [4, 8, 16, 32, 64, 128, 512],
    'software versions': [3.13, 18, 1.18, 2.5, 3.0, 3.1, 3.11, 2.2, 2.1, 5.5, 6.2],
    'figure, table, rule and appendix numbers': [1, 2, 3, 4],
    'definitions in the text': [2000, 97.5, 1.5, 256, 96, 1000, 170, 30, 36, 72, 368, 0, 12, 13, 1652, 652, 1729, 2028, 2034, 24, 100, 9, 289, 12289],
    'author address and ORCID': [57, 24100, 100, 0, 2, 9982, 3028],
}
for k, vs in CONTEXT.items():
    for v in vs:
        allowed.setdefault(float(v), k)

source = sys.argv[1]
body = open(source, encoding='utf-8').read().split(r'\begin{thebibliography}')[0] + r'\end{document}' if source.endswith('.tex') else None
if body is not None:  # pandoc drops a number at the start of a table cell after a >{...} column prefix
    body = re.sub(r'>\{\\(?:raggedright|centering)\\arraybackslash\}', '', body)
txt = subprocess.run([os.environ.get('PANDOC', 'pandoc')] + ([source] if body is None else ['-f', 'latex']) + ['-t', 'plain', '--wrap=none'], capture_output=True, text=True,
                     encoding='utf-8', input=body).stdout                  # pandoc writes UTF-8 whatever the locale
txt = txt.split('\nReferences\n')[0]                      # reference list excluded
txt = re.sub(r'\[[0-9,–\-]+\]', ' ', txt)                 # citation numbers
txt = re.sub(r'(?<=\d),(?=\d{3}\b)', '', txt)             # thousands separators
txt = txt.replace('0002-9982-3028', '').replace('24-100', '')
bad = []
assert txt.strip(), 'pandoc gave no text'
for m in re.finditer(r'(?<![A-Za-z0-9.])\d+(?:\.\d+)?', txt):
    v = float(m.group(0))
    if v not in allowed:
        bad.append((m.group(0), txt[max(0, m.start() - 60):m.end() + 30].replace('\n', ' ')))
for b in bad:
    print('NOT TRACED', b[0], '|', b[1])
print(f'numbers checked: {len(re.findall(r"(?<![A-Za-z0-9.])[0-9]+(?:[.][0-9]+)?", txt))}; not traced: {len(bad)}')
sys.exit(1 if bad else 0)
