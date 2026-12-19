"""Reporting phrases and next steps: Table 4 of the article, the calculator page, and the sample percentile
with its distribution-free interval."""
import json
import math
import random
from pathlib import Path

import pytest
from scipy.stats import binom

from panel_mic import Reference, certify, report
from panel_mic.request import analyze, DEFAULT_PERCENTILES
from panel_mic.wording import words, sample_and_interval

EXAMPLES = Path(__file__).resolve().parents[1]/'examples'/'json'

# Table 4 of the article: reporting phrase and, where the article words it the same way, the next step.
TABLE4 = {
    'table4_within_spain_2016_STR.json': ('within the panel', None, '2 mg/L (95% interval 1 to 2 mg/L)', 'none'),
    'table4_above_spain_2016_NAL.json': ('above the panel', None, '>64 mg/L', 'a panel reaching higher places MIC90 within it if at least '
                                         '111 of the 119 readings above 64 mg/L read at or below its highest concentration'),
    'table4_readings_above_U_spain_2016_CIP.json': ('unresolved', 'readings above U', 'not determined: 19 of 161 readings above 16 mg/L', None),
    'table4_too_few_narms_2007_CHL.json': ('unresolved', 'too few isolates',
                                           '8 mg/L for the 33 isolates tested; population MIC90 not determined (36 isolates needed)',
                                           'test at least 3 more isolates (enough only if all of them read at or below U); a wider panel cannot help'),
    'table4_unclear_cryptic_ETH.json': ('unresolved', 'readings above U', 'within only after the unclear readings are resolved', None),
}


@pytest.mark.parametrize('name', sorted(TABLE4))
def test_table4_examples(name):
    (r,) = analyze(json.loads((EXAMPLES/name).read_text(encoding='utf-8')))
    decision, kind, report_as, step = TABLE4[name]
    assert (r['decision'], r['unresolved_type'], r['report_as']) == (decision, kind, report_as)
    if step is not None:
        assert r['next_step'] == step
    if 'unclear' in name:
        assert r['next_step'].startswith('re-read or retest the 50 isolates with unclear readings')


# Phrases of the calculator page (S1 File), recorded by running its script in Node: n, A, M, p, alpha, U.
PAGE = [
    ((200, 15, 3, .9, .025, '8'), ('not determined: 15 of 200 readings above 8 mg/L',
     'more isolates or a wider panel. A panel reaching higher places MIC90 within it if at least 7 of the 18 readings above or '
     'unclear at 8 mg/L read at or below its highest concentration. At an unchanged share of 9.0% above or unclear at 8 mg/L, '
     '3,668 isolates or more would place it within the panel')),
    ((3000, 40, 5, .99, .025, '1'), ('not determined: 40 of 3,000 readings above 1 mg/L',
     'more isolates or a wider panel. A panel reaching higher places P99 within it if at least 26 of the 45 readings above or '
     'unclear at 1 mg/L read at or below its highest concentration. At an unchanged share of 1.5% above or unclear at 1 mg/L '
     '(limit 1%), more isolates would not place it within the panel, and with 1.3% definitely above 1 mg/L, 4,500 isolates or '
     'more would show it lies above')),
    ((50, 4, 1, .9, .05, '2'), ('not determined: 4 of 50 readings above 2 mg/L',
     'more isolates or a wider panel. A panel reaching higher places MIC90 within it if at least 4 of the 5 readings above or '
     'unclear at 2 mg/L read at or below its highest concentration. At an unchanged share of 10.0% above or unclear at 2 mg/L '
     '(limit 10%), more isolates would not place it within the panel')),
    ((161, 6, 0, .9, .025, '16'), ('the sample MIC90 with its 95% interval', 'none')),
]


@pytest.mark.parametrize('case,expected', PAGE)
def test_page_phrases(case, expected):
    n, a, m, p, alpha, u = case
    rows = [r for r in ({'lower': None, 'upper': 1., 'count': n - a - m}, {'lower': None, 'upper': None, 'count': m},
                        {'lower': 1., 'upper': None, 'count': a}) if r['count']]
    c = certify(Reference.from_intervals(rows, iid=True), 1., p, alpha=alpha)
    assert words(n, a, m, p, alpha, u + ' mg/L', c['decision'], c['unresolved_type']) == expected


def _paper_interval(cells, p, alpha):
    """The article's construction: categories in rank order, X(ceil(np)), X(L) and X(H)."""
    ranked = sorted(c for c, k in cells for _ in range(k))
    n = len(ranked)
    L, H = int(binom.ppf(alpha, n, p)), int(binom.ppf(1 - alpha, n, p)) + 1
    return ranked[math.ceil(n * p - 1e-12) - 1], ranked[L - 1] if L >= 1 else None, ranked[H - 1] if H <= n else None


def test_sample_and_interval_follow_the_article():
    rng = random.Random(7)
    g = (0.25, 0.5, 1., 2., 4., 8.)
    label = lambda j: None if j is None else f'≤{g[0]:g}' if j == 0 else f'>{g[-1]:g}' if j == len(g) else f'{g[j]:g}'
    for _ in range(400):
        counts = [rng.choice([0, 0, 1, 3, 10, 40]) for _ in range(len(g) + 1)]
        if sum(counts) == 0:
            continue
        p, alpha = rng.choice([.9, .95, .99]), rng.choice([.025, .05])
        expected = tuple(map(label, _paper_interval(list(enumerate(counts)), p, alpha)))
        assert sample_and_interval(Reference(g, counts, iid=True), g, p, alpha) == expected


def test_unclear_readings_bound_the_interval_on_both_sides():
    g = (1., 2., 4.)
    rows = [{'lower': None, 'upper': 1., 'count': 31}, {'lower': 2., 'upper': 4., 'count': 8}, {'lower': 1., 'upper': None, 'count': 1}]
    sample, lo, hi = sample_and_interval(Reference.from_intervals(rows, iid=True), g, .9)
    # n = 40, L = 32, rank 36, H = 40. The >1 reading may lie at 2, at 4 or above 4: X(L) takes its lowest
    # position (2), X(H) its highest (>4), and the sample MIC90 is 4 either way.
    assert (sample, lo, hi) == ('4', '2', '>4')


def test_defaults_are_the_article_percentiles():
    assert DEFAULT_PERCENTILES == (.9, .95, .99)
    z = analyze({'reference': {'thresholds': [1, 2], 'counts': [40, 0, 0], 'iid': True}})
    assert [r['quantile'] for r in z] == ['MIC90', 'P95', 'P99']


def test_missing_cells_are_not_unclear_readings(tmp_path, capsys):
    from panel_mic.cli import main
    p = tmp_path/'lab.csv'
    p.write_text('species,drug,panel,mic\n' + 'E. coli,TET,P,2\n'*40 + 'E. coli,TET,P,\n'*5)
    d = tmp_path/'panels.json'
    d.write_text(json.dumps({'P': {'TET': [1, 2, 4, 8]}}))
    assert main(['analyse', str(p), '--panels', str(d), '--iid', '--percentile', '.9', '--json']) == 0
    cell = json.loads(capsys.readouterr().out)['cells'][0]
    r = cell['results'][0]
    assert (cell['n'], cell['missing_readings'], r['A'], r['M'], r['decision']) == (40, 5, 0, 0, 'within the panel')
    assert r['report_as'] == '2 mg/L (95% interval 2 to 2 mg/L)'


def test_group_line_names_strata(tmp_path, capsys):
    from panel_mic.cli import main
    p = tmp_path/'lab.csv'
    p.write_text('species,drug,panel,year,mic\n' + 'E. coli,TET,P,2020,2\n'*36)
    d = tmp_path/'panels.json'
    d.write_text(json.dumps({'P': {'TET': [1, 2, 4]}}))
    assert main(['analyse', str(p), '--panels', str(d), '--iid', '--by', 'year']) == 0
    text = capsys.readouterr().out
    assert 'E. coli, TET, panel P, year 2020' in text and '{}' not in text


def test_no_report_without_iid():
    r = report(Reference([1., 2.], [40, 0, 0]), .9)
    assert r['decision'] is None and r['report_as'] is None and r['next_step'] is None and r['sample'] == '≤1'
