"""Every number in the manuscript text must come from out/results.json (directly or by a stated derivation), from
the other outputs it names (cryptic_unclear_definitions.json, cryptic_one_per_patient.json,
cryptic_audit.csv, data/narms_strata_audit.csv) or from an explicit list of context numbers (years,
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

CONTEXT = {
    'years': [1989, 1934, 1936, 1941, 1983, 1981, 2002, 2010, 2013, 2016, 2018, 2020, 2021, 2022, 2024, 2025, 2026, 2028, 2034, 2017, 2019, 2023, 2014, 2007, 1965],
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
