"""Check `panel-mic analyse` against the paper.

(1) NARMS: the isolate-level readings of the 5,347 groups are written as a laboratory table and read by Panel-MIC
(panel_mic.lab_table.analyse_table, the reader behind `panel-mic analyse`), with each plate's panel declared from
the plate registry. n, A, M and the decisions for MIC90, P95 and P99 at both confidence levels are compared with
the paper's counts (data/narms_strata_audit.csv) and with the separate implementation (micstats.py). The sample
MIC90 and its 95% interval are compared with micstats.py for every group whose readings are all definite.
(2) Spain: the same for the 34 histograms, with each reading written out as one row.
(3) Table 4: the five example requests shipped with Panel-MIC (read from its source archive) give the reporting
phrases of Table 4, and their counts are those of the data.
(4) The calculator page (S1 File): its reporting phrase and next step, run in Node (check_words.js), equal those of
Panel-MIC for the count triples of page_check.py at the three percentiles and both confidence levels.
(5) Design effect: the MIC90 decisions of Panel-MIC with a design effect equal those of the robustness analysis
(design_effect.py, out/design_effect_groups.csv) for every NARMS group at both design effects; the page's
thresholds for seven design effects, from 1.2 to 100, equal those of Panel-MIC for every n of the page
(check_deff.js), and so do its reporting phrases and next steps for random groups (check_words.js). With a design
effect D the 'within' side uses n/D and (A + M)/D, the 'above' side n/D_above and A/D_above, D_above = 1 + 1.2 (D - 1).
Writes out/analyse_check.json."""
import json
import math
import random
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

import pandas as pd

sys.path.insert(0, './work')
import rule  # noqa: E402,F401  (checks the Panel-MIC version)
import micstats  # noqa: E402
import panel_mic  # noqa: E402
from panel_mic import Reference, certify  # noqa: E402
from panel_mic.lab_table import analyse_table  # noqa: E402
from panel_mic.request import analyze  # noqa: E402
from panel_mic.wording import words  # noqa: E402

H = './work/hp/'
PS, LEVELS = (0.9, 0.95, 0.99), (0.025, 0.05)
NAME = {0.9: 'MIC90', 0.95: 'P95', 0.99: 'P99'}
WORD = {'within the panel': 'within', 'above the panel': 'above', 'unresolved': 'unresolved'}
tmp = Path(tempfile.mkdtemp())
res = {'panel_mic_version': panel_mic.__version__}


def powers(lo, hi):
    return [2.0 ** k for k in range(round(math.log2(lo)), round(math.log2(hi)) + 1)]


def text(sign, v):
    return ('' if sign == '=' else sign) + format(v, 'g')


def compare(cells, expected, label, al):
    """cells: analyse_table output at alpha al; expected: key -> (n, A, M)."""
    diffs = 0
    got = {}
    for c in cells:
        assert c['status'] == 'ANALYSED', (c['species'], c['drug'], c['panel'], c['reason'])
        key = (c['panel'], c['drug'], c['species'], *c['strata'].values())
        got[key] = c
    assert set(got) == set(expected), label
    decisions = 0
    for key, (n, a, m) in expected.items():
        c = got[key]
        r0 = c['results'][0]
        if (c['n'], r0['A'], r0['M']) != (n, a, m):
            diffs += 1
            continue
        for r in c['results']:
            decisions += 1
            if WORD[r['decision']] != micstats.decision(a, m, n, r['p'], al):
                diffs += 1
    return got, decisions, diffs


# ---------------- (1) NARMS
df = pd.read_parquet('./data/narms_clean.parquet')
reg = pd.read_csv('./data/narms_plate_registry.csv')
low = df.groupby(['PLATE', 'drug']).micv.min()
panels, extended = {}, 0
for r in reg.itertuples():
    lo = r.L
    if (r.plate, r.drug) in low.index and low[(r.plate, r.drug)] < r.L:
        lo = low[(r.plate, r.drug)]
        extended += 1
    panels.setdefault(r.plate, {})[r.drug] = powers(lo, r.U)
pd.DataFrame(dict(species=df.taxon, drug=df.drug, panel=df.PLATE, SOURCE=df.SOURCE, YEAR=df.YEAR.astype(str),
                  isolate=df.ISOLATE_ID, mic=[text(s, v) for s, v in zip(df.sign, df.micv)])).to_csv(tmp/'narms.csv', index=False, lineterminator='\n')
S = pd.read_csv('./data/narms_strata_audit.csv')
expected = {(r.PLATE, r.drug, r.taxon, r.SOURCE, str(r.YEAR)): (int(r.n), int(r.A), int(r.M)) for r in S.itertuples()}
narms = {}
for al in LEVELS:
    out = analyse_table(tmp/'narms.csv', panels, unit_column='isolate', group_by=['SOURCE', 'YEAR'], iid=True, ps=PS, alpha=al)
    got, dec, diffs = compare(out['cells'], expected, 'NARMS', al)
    narms[al] = dict(groups=len(got), decisions_compared=dec, differences=diffs)
    if al == 0.025:
        g025 = got
# the paper's own MIC90, P95 and P99 columns (95%)
paper_diffs = sum(WORD[r['decision']] != getattr(row, NAME[r['p']])
                  for row in S.itertuples() for r in g025[(row.PLATE, row.drug, row.taxon, row.SOURCE, str(row.YEAR))]['results'])
# sample MIC90 and 95% interval against micstats, groups whose readings are all definite (M = 0, grid not extended)
hist = df.groupby(['PLATE', 'drug', 'taxon', 'SOURCE', 'YEAR', 'sign', 'micv']).size().rename('cnt').reset_index()
sample_compared = sample_diffs = 0
for key, h in hist.groupby(['PLATE', 'drug', 'taxon', 'SOURCE', 'YEAR']):
    c = g025[(key[0], key[1], key[2], key[3], str(key[4]))]
    g = panels[key[0]][key[1]]
    if c['results'][0]['M'] or min(h.micv) < g[0] - 1e-12 or ((h.sign == '<=') & (h.micv > g[0] * 1.05)).any():
        continue  # a reading that may lie in several panel intervals: covered by the unit tests
    cats = list(zip(h.sign, h.micv, h.cnt))
    cell = lambda cat: None if cat[0] == 'open' else (len(g) if cat[0] == '>' else 0 if cat[0] == '<=' else
                                                       next(j for j, x in enumerate(g) if math.isclose(x, cat[1], rel_tol=0.05)))
    lab = lambda j: None if j is None else f'≤{g[0]:g}' if j == 0 else f'>{g[-1]:g}' if j == len(g) else f'{g[j]:g}'
    s = micstats.sample_percentile(cats, 0.9)
    _, _, lo, hi = micstats.rank_set(cats, 0.9)
    r = c['results'][0]
    sample_compared += 1
    if (r['sample'], r['interval_lower'], r['interval_upper']) != (lab(cell(s)), lab(cell(lo)), lab(cell(hi))):
        sample_diffs += 1
narms[0.025].update(paper_column_differences=int(paper_diffs), panels_extended_below_registry_L=extended,
                    sample_and_interval_groups_compared=sample_compared, sample_and_interval_differences=sample_diffs)
res['narms'] = narms

# ---------------- (2) Spain
Sp = pd.read_csv('./data/spain_histograms.csv')
U_OLD = dict(CIP=16, ERY=128, GEN=16, NAL=64, STR=16, TET=64)
U_NEW = dict(CIP=32, ERY=512, GEN=16, TET=64, CHL=64, ETP=4)
rows, panels, expected = [], {}, {}
for (sp, yr, dr), g in Sp.groupby(['species', 'year', 'drug']):
    U = (U_OLD if yr < 2022 else U_NEW)[dr]
    A = int(g[((g.sign == '>') & (g.mic >= U)) | ((g.sign != '>') & (g.mic > U))]['count'].sum())
    M = int(g[(g.sign == '>') & (g.mic < U)]['count'].sum())
    expected[(str(yr), dr, 'C. ' + sp)] = (int(g.n.iloc[0]), A, M)
    panels.setdefault(str(yr), {})[dr] = powers(g.mic.min(), U)
    for s, v, k in zip(g.sign, g.mic, g['count']):
        rows += [dict(species='C. ' + sp, drug=dr, panel=str(yr), mic=text(s, v))] * int(k)
pd.DataFrame(rows).to_csv(tmp/'spain.csv', index=False, lineterminator='\n')
spain = {}
for al in LEVELS:
    out = analyse_table(tmp/'spain.csv', panels, iid=True, ps=PS, alpha=al)
    got, dec, diffs = compare(out['cells'], expected, 'Spain', al)
    spain[al] = dict(groups=len(got), decisions_compared=dec, differences=diffs)
res['spain'] = spain

# ---------------- (3) Table 4
W = json.load(open(H + 'out/worked_examples.json', encoding='utf-8'))
num = lambda v: format(float(v), 'g')
table4 = {
    'within': f"{W['within']['sample']} mg/L (95% interval {W['within']['lo']} to {W['within']['hi']} mg/L)",
    'above': f">{num(W['above']['U'])} mg/L",
    'unresolved_above_U': f"not determined: {W['unresolved_above_U']['A']} of {W['unresolved_above_U']['n']} readings above {num(W['unresolved_above_U']['U'])} mg/L",
    'too_few': f"{W['too_few']['sample']} mg/L for the {W['too_few']['n']} isolates tested; population MIC90 not determined (36 isolates needed)",
    'unclear': 'within only after the unclear readings are resolved',
}
files = {'within': 'table4_within_spain_2016_STR.json', 'above': 'table4_above_spain_2016_NAL.json',
         'unresolved_above_U': 'table4_readings_above_U_spain_2016_CIP.json',
         'too_few': 'table4_too_few_narms_2007_CHL.json', 'unclear': 'table4_unclear_cryptic_ETH.json'}
SDIST = tarfile.open('./panel_mic-%s.tar.gz' % panel_mic.__version__)
t4 = {}
for k, f in files.items():
    req = json.loads(SDIST.extractfile('panel_mic-%s/examples/json/%s' % (panel_mic.__version__, f)).read())
    (r,) = analyze(req)
    t4[k] = dict(panel_mic=r['report_as'], table4=table4[k], equal=r['report_as'] == table4[k],
                 counts=[r['n'], r['A'], r['M']] == [W[k]['n'], W[k]['A'], W[k].get('M_s2', W[k]['M'])])
    if k in ('within', 'above', 'unresolved_above_U'):  # the example counts are the Spanish 2016 histogram on the declared panel
        h = Sp[(Sp.species == 'jejuni') & (Sp.year == 2016) & (Sp.drug == f.split('_')[-1][:3])]
        th = req['reference']['thresholds']
        cnt = [0] * (len(th) + 1)
        for s, v, c in zip(h.sign, h.mic, h['count']):
            cnt[len(th) if s == '>' else next(j for j, x in enumerate(th) if math.isclose(v, x))] += int(c)
        t4[k]['counts_from_data'] = cnt == req['reference']['counts']
    if k == 'too_few':
        g = df[(df.PLATE == 'CMV2AGPF') & (df.drug == 'CHL') & (df.taxon == 'E. faecium') & (df.SOURCE == 'Retail Pork Chops') & (df.YEAR == 2007)]
        th = req['reference']['thresholds']
        cnt = [0] * (len(th) + 1)
        for s, v in zip(g.sign, g.micv):
            cnt[len(th) if s == '>' else next(j for j, x in enumerate(th) if math.isclose(v, x))] += 1
        t4[k]['counts_from_data'] = cnt == req['reference']['counts']
res['table4'] = t4

# ---------------- (4) the page's phrases
groups = sorted({v for v in expected.values()} | set(S[['n', 'A', 'M']].itertuples(index=False, name=None)))
C = pd.read_csv(H + 'out/cryptic_audit.csv')
C = C[(C.variant == 'primary') & (C.p == 0.9)]
triples = set(groups) | {(int(n), int(a), int(m)) for n, a, m in zip(C.n, C.A, C.M)}
for n in range(1, 61):
    for a in range(n + 1):
        for m in range(n - a + 1):
            triples.add((n, a, m))
rng = random.Random(20261205)
for _ in range(1500):
    n = rng.randint(61, 5000)
    a = rng.randint(0, n // 5)
    triples.add((n, a, rng.randint(0, min(n - a, n // 20))))
cases = [(n, a, m, p, al, '8') for (n, a, m) in sorted(triples) for p in PS for al in LEVELS]
(tmp/'cases.json').write_text(json.dumps(cases), encoding='utf-8', newline='\n')
subprocess.run(['node', H + 'check_words.js', H + 'supp/S1_File.html', str(tmp/'cases.json'), str(tmp/'words.json')],
               capture_output=True, text=True, check=True, encoding='utf-8')
page = json.load(open(tmp/'words.json', encoding='utf-8'))
assert page['version'] == panel_mic.__version__
diffs = 0
for (n, a, m, p, al, u), ans in zip(cases, page['answers']):
    rows_ = [x for x in ({'lower': None, 'upper': 1., 'count': n - a - m}, {'lower': None, 'upper': None, 'count': m},
                         {'lower': 1., 'upper': None, 'count': a}) if x['count']]
    c = certify(Reference.from_intervals(rows_, iid=True), 1., p, alpha=al)
    if ans != [c['decision'], c['unresolved_type'], *words(n, a, m, p, al, u + ' mg/L', c['decision'], c['unresolved_type'])]:
        diffs += 1
res['page_phrases'] = dict(count_triples=len(triples), cases_compared=len(cases), differences=diffs)

# the thresholds behind the numbers of the next steps, for every n of the page
import re  # noqa: E402
from panel_mic.integrated import epsilon  # noqa: E402
from panel_mic.wording import _within, _above  # noqa: E402
T = json.loads(re.search(r'const THRESHOLDS = (\{.*?\});', open(H + 'supp/S1_File.html', encoding='utf-8').read()).group(1))
tdiffs = 0
for key, s in T['series'].items():
    p, al = map(float, key.split('|'))
    vw, vb, iw, ib = s['w_start'], s['b_start'], 0, 0
    for n in range(1, T['n_max'] + 1):
        while iw < len(s['w_steps']) and s['w_steps'][iw] == n:
            vw += 1; iw += 1
        while ib < len(s['b_steps']) and s['b_steps'][ib] == n:
            vb += 1; ib += 1
        tdiffs += (_within(n, epsilon(p), al), _above(n, epsilon(p), al)) != (vw, vb)
res['page_phrases'].update(thresholds_compared=2 * T['n_max'] * len(T['series']), threshold_differences=tdiffs)

# (5) design effect
from panel_mic.wording import decide, _W, _B  # noqa: E402
D = pd.read_csv(H + 'out/design_effect_groups.csv')
ddiffs = 0
for col in ('estimate', 'upper95'):
    for n, a, m, d, dec in zip(D.n, D.A, D.M, D['deff_' + col], D['MIC90_deff_' + col]):
        ddiffs += WORD[decide(int(n), int(a), int(m), 0.9, 0.025, float(d))[0]] != dec
DS = (1.2, 1.65, 2, 3.69, 7.5, 25, 100)
subprocess.run(['node', H + 'check_deff.js', H + 'supp/S1_File.html', str(tmp/'deff.json'), *map(str, DS)],
               capture_output=True, text=True, check=True, encoding='utf-8')
J = json.load(open(tmp/'deff.json', encoding='utf-8'))
assert J['version'] == panel_mic.__version__
tdiffs = 0
for key, v in J['tables'].items():
    p, al, d = map(float, key.split('|'))
    for n in range(1, J['n_max'] + 1):
        tdiffs += (_W(n, p, al, d), _B(n, p, al, d)) != (v['within'][n - 1], v['above'][n - 1])
rng = random.Random(20261206)
dcases = []
for _ in range(4000):
    n = rng.randint(1, 200) if rng.random() < 0.5 else rng.randint(201, 5000)
    a = rng.randint(0, n // 4)
    dcases.append((n, a, rng.randint(0, min(n - a, n // 20)), rng.choice(PS), rng.choice(LEVELS), '8', rng.choice(DS)))
(tmp/'dcases.json').write_text(json.dumps(dcases), encoding='utf-8', newline='\n')
subprocess.run(['node', H + 'check_words.js', H + 'supp/S1_File.html', str(tmp/'dcases.json'), str(tmp/'dwords.json')],
               capture_output=True, text=True, check=True, encoding='utf-8')
wdiffs = 0
for (n, a, m, p, al, u, d), ans in zip(dcases, json.load(open(tmp/'dwords.json', encoding='utf-8'))['answers']):
    dec, kind = decide(n, a, m, p, al, d)
    wdiffs += ans != [dec, kind, *words(n, a, m, p, al, u + ' mg/L', dec, kind, None, d)]
res['design_effect'] = dict(narms_mic90_decisions=2 * len(D), differences_from_robustness_analysis=ddiffs,
                            page_design_effects=list(DS), page_thresholds_compared=2 * J['n_max'] * len(J['tables']),
                            page_threshold_differences=tdiffs, page_phrase_cases=len(dcases), page_phrase_differences=wdiffs)

json.dump(res, open(H + 'out/analyse_check.json', 'w', encoding='utf-8', newline='\n'), indent=1, default=str)
print(json.dumps(res, indent=1, default=str))
