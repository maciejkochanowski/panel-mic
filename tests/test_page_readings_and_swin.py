"""The calculator page reads the written readings (the tokens of missing readings, spreadsheet errors and
interpretations, the operator =>), checks the rows without a reading and reads Sensititre SWIN exports as the package
does, from the same shared data.

Each test runs the page's functions in Node (tests/page/readings_and_swin.js, tests/page/analyse.js) and compares them with the
package's functions on the same inputs: the token comparison and the reading of every written form of the self-test's
notation cases and their variants; the worst-case decision of every count on a grid around the thresholds; the line
about the rows without a reading for every combination of outcomes; the decoding, detection, records and test times of
SWIN exports; the analysis of the three synthetic SWIN exports and of generated ones (encodings, layouts, retests,
rows without a reading, whole-file errors and the options that do not apply); the page's limit n + k; and the stored
thresholds of the page against the R reference file of the package."""
import csv
import io
import json
import os
import random
from importlib import resources
from pathlib import Path

import pytest

from page_cases import NEW_MISSING, NEW_OPERATOR, NEW_REFUSED, SWIN_GRID, make_swin
from page_support import PAGE, ROOT, needs_node, node_json
from panel_mic import lab_table, report, shared, swin, table_input, wording
from panel_mic.errors import PanelMICError, ValidationError
from panel_mic.shared import fill

pytestmark = needs_node

SWIN_DATA = ROOT / 'tests' / 'data' / 'swin'
#: the public AMRgen export (staph_ast_sesititre.csv, GPL-3.0), never copied into this repository: read where it lies,
#: named by the environment variable PANEL_MIC_PUBLIC_SWIN; the tests that use it are skipped without it
PUBLIC_SWIN = Path(os.environ.get('PANEL_MIC_PUBLIC_SWIN') or '/nonexistent/staph_ast_sesititre.csv')
TESTPLATE1 = {'TESTPLATE1': {'AMPICI': [1, 2, 4, 8, 16, 32], 'TETRAC': [2, 4, 8, 16, 32],
                             'CIPROF': [0.015, 0.03, 0.06, 0.12, 0.25, 0.5, 1, 2, 4, 8]}}


# ---------- the written readings: tokens and the operator => ----------

def notation_cases():
    """The written readings of the self-test's reference file (src/panel_mic/reference/reading_notation.csv), in the
    context of a table, or a list of the same kind when the file is not there yet."""
    try:
        text = (resources.files('panel_mic') / 'reference' / 'reading_notation.csv').read_text(encoding='utf-8')
    except (FileNotFoundError, OSError):
        return ['0.5', '<=0.25', '=<0.25', '=>16', '=> 16', '>=1,024', '=>1,024', 'nan', 'NaN', 'not tested', 'n.t.', '#N/A', 'R']
    return [json.loads(row['text']) for row in csv.DictReader(io.StringIO(text)) if row['context'] == 'table']


def written_forms():
    """Every notation case, the new tokens, and each of them with white space around and inside (every white space
    character of TRIM_CHARS), in three cases."""
    base = notation_cases() + NEW_MISSING + NEW_REFUSED + [op + v for op in NEW_OPERATOR for v in ('16', '0.25', '1,024', '4/76', ' 2 ')]
    forms = list(base)
    for k, text in enumerate(base):
        ws = shared.TRIM_CHARS[k % len(shared.TRIM_CHARS)]
        forms += [ws + text + ws, text.upper(), text.lower(), text.replace(' ', ws + ws), text.replace('.', ws + '.', 1)]
    return list(dict.fromkeys(forms))


def python_reading(text):
    parsed = table_input._parse(text)
    missing = table_input.is_missing(text)
    return {'key': shared.token_key(text), 'missing': missing, 'parsed': None if parsed is None else list(parsed),
            'why': lab_table._why_unparseable(text) if not missing and parsed is None else None}


def test_written_readings_are_read_as_the_package_reads_them(tmp_path):
    forms = written_forms()
    page = node_json('readings_and_swin.js', {'tokens': forms}, tmp_path)['tokens']
    assert len(page) == len(forms) > 400
    differ = [(t, python_reading(t), p) for t, p in zip(forms, page) if python_reading(t) != p]
    assert not differ, differ[:5]
    outcome = {t: p for t, p in zip(forms, page)}
    assert outcome['=>16']['parsed'] == ['>=', 16, None] and outcome['=> 16']['parsed'] == ['>=', 16, None]
    assert outcome['=>1,024']['why'] == 'ambiguous'
    for t in ('nan', 'NaN', 'not tested', 'NOT  TESTED', 'not\ttested', 'n.t.', 'N.T.'):
        assert outcome[t]['missing'], t
    for t in ('#N/A', '#n/a', '#DIV/0!'):
        assert outcome[t]['why'] == 'excel_error', t
    for t in ('R', 's', 'SDD', 'Resistant'):
        assert outcome[t]['why'] == 'interpretation', t
    for t in ('N.T', 'n. t.', '> =16', '= >16'):
        assert not outcome[t]['missing'] and outcome[t]['parsed'] is None and outcome[t]['why'] == 'text', t


# ---------- the worst case of the rows without a reading ----------

def decision_grid(rng):
    """Counts around the thresholds of every percentile, level and design effect of the page: n up to 5,000, A + M at the
    within threshold and one above it, A at the above threshold and one below it, and random counts."""
    out = []
    for p in (0.9, 0.95, 0.99):
        for alpha in (0.025, 0.05):
            for d in (1, 1.65, 3.69, 7.5):
                for n in sorted({1, 2, 5, 29, 30, 35, 36, 59, 72, 299, 368, 1000, 4999, 5000} | {rng.randint(1, 5000) for _ in range(8)}):
                    w, b = wording._W(n, p, alpha, d), wording._B(n, p, alpha, d)
                    for a, m in {(min(n, max(0, w)), 0), (0, max(0, w)), (0, min(n, w + 1)), (max(0, min(n, b - 1)), 0), (min(n, b), 0),
                                 (max(0, min(n, b - 1)), min(n - max(0, min(n, b - 1)), 3)), (rng.randint(0, n), 0)}:
                        if a + m <= n:
                            out.append([n, a, m, p, str(alpha), d])
    return out


def test_the_worst_case_decision_is_that_of_the_package(tmp_path):
    rng = random.Random(17)
    grid = decision_grid(rng)
    page = node_json('readings_and_swin.js', {'decisions': grid}, tmp_path)['decisions']
    assert len(page) == len(grid) > 2000
    differ = []
    for (n, a, m, p, alpha, d), got in zip(grid, page):
        want = list(wording.count_decision(n, a, m, p, float(alpha), d))
        if got != want:
            differ.append(((n, a, m, p, alpha, d), want, got))
    assert not differ, differ[:5]
    kinds = {tuple(x) for x in page}
    assert {('within the panel', None), ('above the panel', None), ('unresolved', 'too few isolates'), ('unresolved', 'readings above U')} <= kinds


OUTCOMES = ('stays_within', 'stays_above', 'could_change', 'unresolved', 'no_decision')


def test_the_line_about_missing_readings_is_that_of_the_report(tmp_path):
    """Every combination of outcomes of one to three percentiles (in any order of the results) gives the line of
    report.missing_line and the workbook text of report.missing_row_text."""
    names = {0.9: 'MIC90', 0.95: 'P95', 0.99: 'P99'}
    checks = []
    rng = random.Random(3)
    for size in (1, 2, 3):
        for _ in range(60):
            ps = rng.sample([0.9, 0.95, 0.99], size)
            k = rng.choice([1, 2, 17, 1234])
            results = [{'quantile': names[p], 'p': p, 'decision': None, 'worst_case_decision': None,
                        'worst_case_unresolved_type': None, 'outcome': rng.choice(OUTCOMES), 'change': None} for p in ps]
            for r in results:
                if r['outcome'] == 'could_change':
                    x = rng.randint(0, 40)
                    r['change'] = {'direction': rng.choice(['above', 'at_or_below']), 'c': rng.randint(1, k), 'k': k,
                                   'n': 40, 'U': rng.choice([0.25, 2.0, 32.0, 1024.0]), 'unit': 'mg/L',
                                   'share': {'numerator': x, 'denominator': 40,
                                             'text': shared.fill(shared.REPORT_TEMPLATES['missing.share'], {'share': x / 40})}}
            checks.append({'k': k, 'n': 40 + k, 'A': 3, 'M': 1 + k, 'results': results})
    page = node_json('readings_and_swin.js', {'lines': checks}, tmp_path)['lines']
    for check, got in zip(checks, page):
        assert got['line'] == report.missing_line(check), check
        assert got['rows'] == [report.missing_row_text(check, r['quantile']) for r in check['results']], check
    assert any(' and ' in got['line'] and ': ' in got['line'] for got in page)


def test_the_count_that_changes_a_decision_is_that_of_the_package(tmp_path):
    """The page's worst case of the rows without a reading (worstCase) equals lab_table.missing_worst_case over a grid
    of n, k, A and M, percentiles, confidence and design effects: outcomes, the count c, the share and the line, for
    decisions within and above the panel that reading them could change."""
    cases, want = [], []
    for d in (1, 1.65):
        for p in (0.9, 0.95, 0.99):
            for alpha in ('0.025', '0.05'):
                for n in (5, 13, 20, 36, 60, 150):
                    for k in (1, 3, 10):
                        for a in sorted({0, 1, n // 10, n // 5, n // 3} & set(range(n + 1))):
                            for m in (0, 2):
                                main = wording.count_decision(n, a, m, p, float(alpha), d)[0]
                                results = [{'quantile': wording.name(p), 'p': p, 'n': n, 'A': a, 'M': m, 'decision': main,
                                            'threshold': 2.0, 'unit': 'mg/L'}]
                                cases.append([k, results, alpha, d])
                                want.append(lab_table.missing_worst_case({'missing_readings': k, 'status': 'ANALYSED',
                                                                          'results': results}, float(alpha), d))
    page = node_json('readings_and_swin.js', {'worst': cases}, tmp_path)['worst']
    assert len(page) == len(want) > 1000
    differ = [(c, w, g) for c, w, g in zip(cases, want, page) if g != w]
    assert not differ, differ[:3]
    directions = {r['change']['direction'] for w in want for r in w['results'] if r['change']}
    assert directions == {'above', 'at_or_below'}


def table_with_missing(path, groups):
    """A long table: groups of (species, n readings as written, k rows without a reading); readings on 1 to 32 mg/L."""
    rows = [['species', 'drug', 'panel', 'mic']]
    for species, readings, k in groups:
        rows += [[species, 'TET', 'P', r] for r in readings] + [[species, 'TET', 'P', rng_missing(i)] for i in range(k)]
    out = io.StringIO()
    csv.writer(out, lineterminator='\n').writerows(rows)
    path.write_text(out.getvalue(), encoding='utf-8')


def rng_missing(i):
    return ['', 'NA', 'nan', 'not tested', 'n.t.', 'NT', '-'][i % 7]


def test_the_page_limit_counts_the_rows_without_a_reading(tmp_path):
    """The page analyses a group when n + k <= 5,000 (k rows without a reading): a group of 4,990 readings with 10 rows without a
    reading is analysed with its worst case, with 11 it is refused on the page with OUTSIDE_PAGE_DOMAIN.missing (the
    command line analyses both); a group of 5,001 readings keeps its own message."""
    path = tmp_path / 'large.csv'
    table_with_missing(path, [('S1', ['4'] * 4990, 10), ('S2', ['4'] * 4990, 11), ('S3', ['4'] * 5001, 0)])
    panels = {'P': {'TET': [1, 2, 4, 8, 16, 32]}}
    command = 'panel-mic analyse large.csv --panels panels.json --independent-isolates'
    js = node_json('analyse.js', [{'table': {'path': str(path), 'kind': 'text'}, 'panels': panels, 'options': {'iid': True, 'command': command}}], tmp_path)[0]['result']
    py = lab_table.analyse_table(str(path), panels, iid=True)
    s1, s2, s3 = js['cells']
    assert s1['status'] == 'ANALYSED' and s1['missing_worst_case'] == json.loads(json.dumps(py['cells'][0]['missing_worst_case']))
    assert s2['status'] == 'REFUSED' and s2['missing_worst_case'] is None
    assert s2['problems'][0]['code'] == 'OUTSIDE_PAGE_DOMAIN'
    assert s2['problems'][0]['message'] == shared.fill(shared.PROBLEM_MESSAGES['OUTSIDE_PAGE_DOMAIN.missing'], {'n': 4990, 'k': 11, 'limit': 5000, 'command': command})
    assert s3['problems'][0]['message'] == shared.fill(shared.PROBLEM_MESSAGES['OUTSIDE_PAGE_DOMAIN.n'], {'n': 5001, 'limit': 5000, 'command': command})
    assert py['cells'][1]['status'] == 'ANALYSED' and py['cells'][1]['missing_worst_case'] is not None



def test_a_group_refused_by_the_page_limit_is_shown_in_every_output(tmp_path):
    """A group refused on the page because n > 5,000 or n + k > 5,000 keeps its declared panel: its row in the table
    for the report, the text (also brief), the HTML and the workbook are written, with the words of a refused group,
    next to an analysed group."""
    path = tmp_path / 'limit.csv'
    table_with_missing(path, [('S1', ['4'] * 4990, 11), ('S2', ['4'] * 5001, 0), ('S3', ['4'] * 30 + ['8'] * 10, 2)])
    context = {'version': shared.VERSION, 'date': '2026-12-09', 'readings': {'name': 'limit.csv', 'sha256': None, 'pasted': False},
               'panels': {'name': 'panels.json', 'sha256': None, 'pasted': False}, 'confidence': 0.025, 'design_effect': 1, 'iid': True,
               'declared': [['P', 'TET']], 'percentiles': [0.9, 0.95, 0.99], 'by_names': []}
    command = 'panel-mic analyse limit.csv --panels panels.json --independent-isolates'
    got = node_json('readings_and_swin.js', {'reports': [{'path': str(path), 'panels': {'P': {'TET': [1, 2, 4, 8, 16, 32]}},
                                                           'options': {'iid': True, 'command': command}, 'context': context}]}, tmp_path)['reports'][0]
    assert 'error' not in got, got
    rows = got['model']['summary']['lead_rows']
    assert [r['kind'] for r in rows] == ['refused', 'refused', 'within']
    text = ' '.join(got['text'].replace(shared.NB, ' ').split())
    for row in rows[:2]:
        assert f"{row['number']} {row['name']} (" in text and row['tested'] in text
    assert shared.REPORT_TEMPLATES['value.not_analysed'] in text and shared.REPORT_TEMPLATES['decision.refused'] in text
    for message in (fill(shared.PROBLEM_MESSAGES['OUTSIDE_PAGE_DOMAIN.missing'], {'n': 4990, 'k': 11, 'limit': 5000, 'command': command}),
                    fill(shared.PROBLEM_MESSAGES['OUTSIDE_PAGE_DOMAIN.n'], {'n': 5001, 'limit': 5000, 'command': command})):
        assert ' '.join(message.replace(shared.NB, ' ').split()) in text
    assert got['brief'] and got['html'] and got['document'] and got['lead'] and got['paste'] and got['xlsx']
    assert fill(shared.REPORT_TEMPLATES['missing.head'], {'k': 2}) in text      # the analysed group has its line

# ---------- Sensititre SWIN exports ----------

def swin_files():
    """The synthetic exports of the repository (made-up data) with their panel declaration and options."""
    out = []
    for name in ('SWINExportFile_extended_utf16.txt', 'swin_extended_comma_utf8.csv', 'SWINExportFile_compact_utf16le_nobom.txt'):
        options = {'panelName': 'TESTPLATE1'} if 'compact' in name else {}
        out.append((SWIN_DATA / name, options))
    return out


def test_swin_decoding_is_that_of_the_package(tmp_path):
    """The bytes of every encoding SWIN writes, with and without a byte-order mark, NUL padding, and bytes that cannot
    be one (a mark followed by bytes that are not that encoding)."""
    text = '1\t9001\t\t2026-01-12\t\t\tŁÓDŹ-1\tTESTPLATE1\t\tECOLI\tC\tANIMAL\t2026-01-14 09:01:00\tAMPICI\t<=       1\tSUSC\r\n'
    samples = {
        'utf8.txt': text.encode('utf-8'), 'utf8bom.txt': b'\xef\xbb\xbf' + text.encode('utf-8'),
        'utf16le.txt': b'\xff\xfe' + text.encode('utf-16-le'), 'utf16be.txt': b'\xfe\xff' + text.encode('utf-16-be'),
        'utf16nobom.txt': text.encode('utf-16-le'), 'cp1250.txt': text.encode('cp1250') + bytes(range(0x80, 0x100)),
        'nul.txt': text.replace('\t\t', '\t\x00\t').encode('utf-16-le'), 'odd.txt': b'\xff\xfe' + text.encode('utf-16-le') + b'A',
        'badbom8.txt': b'\xef\xbb\xbf\xff\xfe', 'short.txt': text.encode('utf-16-le')[:10], 'empty.txt': b'',
        'surrogate.txt': b'\xff\xfe\x00\xd8A\x00',
    }
    paths = []
    for name, data in samples.items():
        (tmp_path / name).write_bytes(data)
        paths.append(str(tmp_path / name))
    paths += [str(p) for p, _ in swin_files()]
    page = node_json('readings_and_swin.js', {'decode': paths}, tmp_path)['decode']
    for path, got in zip(paths, page):
        want = swin.decode(Path(path).read_bytes())
        assert got == (None if want is None else {'text': want[0], 'encoding': want[1]}), path
    assert {g['encoding'] for g in page if g} == set(shared.SWIN['encodings'])


def test_swin_records_and_times_are_those_of_the_package(tmp_path):
    """Detection, layout, the first record, the drug blocks, the order of day and month and the keys of the test times
    of generated exports, and the whole-file errors (a row that does not fit, a time that is no date, two date orders)."""
    rng = random.Random(41)
    cases = []
    for k in range(120):
        data, suffix, *_ = make_swin(rng, mess=2.0 if k % 3 else 0.5)
        path = tmp_path / f'detect{k}{suffix}'
        path.write_bytes(data)
        cases.append(path)
    page = node_json('readings_and_swin.js', {'detect': [{'path': str(p)} for p in cases]}, tmp_path)['detect']
    seen = set()
    for path, got in zip(cases, page):
        exp = swin.detect(path.read_bytes())
        assert (exp is None) == (got is None), path
        if exp is None:
            continue
        assert [got[k] for k in ('encoding', 'sep', 'first', 'layout', 'time')] == [exp[k] for k in ('encoding', 'sep', 'first', 'layout', 'time')]
        try:
            info = {}
            swin.read(exp, 'file', 'PLATE' if exp['layout'] == 'compact' else None, info)
        except PanelMICError as error:
            assert got['read'] == {'error': str(error)}, path
            seen.add('error')
            continue
        assert got['read']['order'] == info['swin']['date_order'] and len(got['read']['rows']) == info['swin']['records'], path
        seen.add(info['swin']['date_order'])
    assert {None, 'M/D', 'D/M', 'error'} <= seen, seen


def result_of(path, panels, options):
    """analyse_table as the command line calls it for these page options; the error message when the input is refused."""
    o = options
    try:
        result = lab_table.analyse_table(str(path), panels, iid=o.get('iid', False), ps=tuple(o.get('ps', (0.9, 0.95, 0.99))),
                                         alpha=float(o.get('alpha', '0.025')), design_effect=o.get('designEffect', 1),
                                         panel_name=o.get('panelName'), wide=o.get('wide', False), drug_columns=o.get('drugColumns'),
                                         unit_column=o.get('unitColumn'), group_by=o.get('groupBy'), mic_column=o.get('micColumn'),
                                         columns=o.get('columns'), ignore_columns=o.get('ignoreColumns'), sheet=o.get('sheet'))
    except (ValidationError, PanelMICError) as exc:
        return {'error': str(exc)}
    return json.loads(json.dumps(result))


CELL_KEYS = ('species', 'drug', 'panel', 'strata', 'n', 'n_input_rows', 'missing_readings', 'duplicates_removed', 'iid_declared',
             'unit_selection', 'status', 'reason', 'problems', 'notes', 'grid', 'missing_worst_case')
NOT_ON_PAGE = {'q_bounds', 'reference'}


def compare(py, js, where):
    if 'error' in py:
        assert js.get('error') == py['error'], (where, py['error'], js)
        return 'refused'
    assert 'error' not in js, (where, js['error'])
    res = js['result']
    for key in ('status', 'cohorts_invalid', 'scope'):
        assert py[key] == res[key], (where, key)
    for key in ('filename', 'unit_column', 'wide', 'drug_columns', 'group_by', 'title_rows', 'swin'):
        assert py['input'][key] == res['input'][key], (where, key, py['input'][key], res['input'][key])
    assert len(py['cells']) == len(res['cells']), where
    for a, b in zip(py['cells'], res['cells']):
        for key in CELL_KEYS:
            assert a[key] == b[key], (where, a['species'], a['drug'], key, a[key], b[key])
        for r, s in zip(a['results'], b['results']):
            for key in r:
                if key not in NOT_ON_PAGE:
                    assert r[key] == s[key], (where, r['quantile'], key, r[key], s[key])
    return 'analysed'


def run(tmp_path, runs):
    """runs: (path, panels, options) -> the outcome of each, after comparing the page with the package."""
    inputs = [{'table': {'path': str(path), 'kind': 'text'}, 'panels': panels, 'options': options} for path, panels, options in runs]
    page = node_json('analyse.js', inputs, tmp_path)
    return [compare(result_of(path, panels, options), js, str(path)) for (path, panels, options), js in zip(runs, page)]


def test_the_synthetic_swin_exports_are_analysed_as_by_the_package(tmp_path):
    runs = []
    for path, extra in swin_files():
        for o in ({'iid': True}, {'iid': False}, {'iid': True, 'ps': [0.9]}, {'iid': True, 'alpha': '0.05', 'designEffect': 1.65}):
            runs.append((path, TESTPLATE1, dict(o, **extra)))
    assert run(tmp_path, runs) == ['analysed'] * len(runs)


@pytest.mark.parametrize('option, value', [('wide', True), ('drugColumns', ['AMPICI']), ('unitColumn', 'x'), ('groupBy', ['x']), ('sheet', 'S'),
                                           ('micColumn', 'x'), ('columns', {'species': 'x'}), ('columns', {'mic': 'x'}), ('ignoreColumns', ['x']),
                                           ('panelName', 'TESTPLATE1')])
def test_the_options_a_swin_export_does_not_take_stop_with_the_words_of_the_package(tmp_path, option, value):
    """Every option that does not apply to a SWIN export, and --panel-name with the extended layout, stop the run with
    the package's message; the compact layout without --panel-name too."""
    o = {'iid': True, option: value}
    if option == 'wide':
        o['drugColumns'] = ['AMPICI']
    runs = [(SWIN_DATA / 'swin_extended_comma_utf8.csv', TESTPLATE1, o), (SWIN_DATA / 'SWINExportFile_compact_utf16le_nobom.txt', TESTPLATE1, {'iid': True})]
    assert run(tmp_path, runs) == ['refused', 'refused']


@pytest.mark.parametrize('seed, mess', [(201, 0.0), (202, 1.0), (203, 2.5)])
def test_generated_swin_exports_are_analysed_as_by_the_package(tmp_path, seed, mess):
    """80 generated exports per seed: six encodings, both layouts, tab or comma, retests, rows without an accession,
    readings that cannot be read, the new tokens and the operator =>, and whole-file errors."""
    rng = random.Random(seed)
    runs = []
    for k in range(80):
        data, suffix, panels, options, _ = make_swin(rng, mess)
        path = tmp_path / f'swin{k}{suffix}'
        path.write_bytes(data)
        runs.append((path, panels, options))
    outcomes = run(tmp_path, runs)
    assert outcomes.count('analysed') >= 40, outcomes


def test_a_retest_whose_date_order_is_unknown_refuses_the_group(tmp_path):
    """Two tests of one isolate on 3/4/26 and 1/5/26 (each 12 or less, so the file does not tell the order of day and
    month, and the order changes which test is the latest): the group is refused with RETEST_ORDER_UNKNOWN naming its
    rows; a retest the order does not change keeps the later test."""
    lines = []
    for k, (acc, time, mic) in enumerate([('ISO1', '3/4/26 9:00', ' =       4'), ('ISO2', '3/4/26 9:00', ' =       2'), ('ISO1', '1/5/26 9:00', '>      32'),
                                          ('ISO3', '1/2/26 9:00', ' =       8'), ('ISO3', '2/3/26 9:00', ' =      16')]):
        lines.append('\t'.join(['001', '002', acc, 'A', 'ECOLI', 'ANY', 'ANIMAL', '0', '0', time, 'AMPICI', mic, 'SUSC']))
    path = tmp_path / 'order.txt'
    path.write_bytes(('\r\n'.join(lines) + '\r\n').encode('utf-16'))
    runs = [(path, {'P': {'AMPICI': SWIN_GRID['AMPICI']}}, {'iid': True, 'panelName': 'P'})]
    assert run(tmp_path, runs) == ['analysed']
    js = node_json('analyse.js', [{'table': {'path': str(path), 'kind': 'text'}, 'panels': runs[0][1], 'options': runs[0][2]}], tmp_path)[0]['result']
    cell = js['cells'][0]
    assert cell['status'] == 'REFUSED' and cell['reason'] == 'RETEST_ORDER_UNKNOWN:1'
    assert [p['row'] for p in cell['problems']] == [1, 3]
    assert [n['kind'] for n in cell['notes']] == ['retest']


def test_a_pasted_swin_export_is_read_as_its_file(tmp_path):
    """A SWIN export pasted on the page (its text) gives the cells, results and notes of the same text in a UTF-8 file;
    the Columns line names it as pasted."""
    runs = []
    for path, extra in swin_files():
        text = swin.decode(path.read_bytes())[0]
        (tmp_path / (path.stem + '.txt')).write_text(text, encoding='utf-8', newline='')
        runs.append((tmp_path / (path.stem + '.txt'), text, dict({'iid': True}, **extra)))
    page = node_json('readings_and_swin.js', {'pasted': [{'text': text, 'panels': TESTPLATE1, 'options': o} for _, text, o in runs]}, tmp_path)['pasted']
    for (path, text, o), got in zip(runs, page):
        py = result_of(path, TESTPLATE1, o)
        assert py['input']['swin']['encoding'] == 'utf-8' and got['result']['input']['swin']['encoding'] == 'pasted'
        assert dict(py['input']['swin'], encoding='pasted') == got['result']['input']['swin']
        for a, b in zip(py['cells'], got['result']['cells']):
            assert all(a[key] == b[key] for key in CELL_KEYS), (path, a['drug'])
            assert [{k: v for k, v in r.items() if k not in NOT_ON_PAGE} for r in a['results']] == b['results']
        assert shared.REPORT_TEMPLATES['source.pasted'] in got['columns']


@pytest.mark.skipif(not PUBLIC_SWIN.is_file(), reason='the public Sensititre export (GPL-3.0) is not on this machine (PANEL_MIC_PUBLIC_SWIN)')
def test_the_public_sensititre_export_is_analysed_as_by_the_package(tmp_path):
    """The real export of AMRverse/AMRgen (GPL-3.0), read where it lies and never copied into the repository; its plate
    is declared here with one made-up doubling series for every drug (the test compares the two interfaces only)."""
    drugs = sorted({cell[1] for cell in swin.read(swin.detect(PUBLIC_SWIN.read_bytes()), 'public')})
    series = [0.008, 0.015, 0.03, 0.06, 0.125, 0.25, 0.5, 1, 2, 4, 8, 16, 32, 64, 128, 256, 512]
    panels = {'PLATE1': {d: series for d in drugs}}
    assert run(tmp_path, [(PUBLIC_SWIN, panels, {'iid': True}), (PUBLIC_SWIN, panels, {'iid': False, 'ps': [0.9]})]) == ['analysed'] * 2


# ---------- the stored thresholds against the R reference ----------

def stored_thresholds():
    import re
    data = json.loads(re.search(r'const THRESHOLDS = (\{.*?\});', PAGE.read_text(encoding='utf-8')).group(1))
    out = {}
    for key, s in data['series'].items():
        within, above, vw, vb = [], [], s['w_start'], s['b_start']
        w_steps, b_steps = list(s['w_steps']), list(s['b_steps'])
        for n in range(1, data['n_max'] + 1):
            while w_steps and w_steps[0] == n:
                vw += 1
                w_steps.pop(0)
            while b_steps and b_steps[0] == n:
                vb += 1
                b_steps.pop(0)
            within.append(vw)
            above.append(vb)
        out[key] = (within, above)
    return out


def test_the_stored_thresholds_are_those_of_the_r_reference():
    """Every threshold the page stores (n 1 to 5,000; MIC90, P95, P99; alpha 0.025 and 0.05) equals the value of
    src/panel_mic/reference/r_thresholds.csv, computed in R outside Panel-MIC (no value: -1 within, n + 1 above)."""
    try:
        text = (resources.files('panel_mic') / 'reference' / shared.SELFTEST['thresholds']['file']).read_text(encoding='utf-8')
    except (FileNotFoundError, OSError):
        pytest.fail('the reference file of the package is missing')
    stored = stored_thresholds()
    rows = list(csv.DictReader(io.StringIO(text)))
    assert len(rows) == 30000
    differ = []
    for row in rows:
        within, above = stored[f"{float(row['p'])}|{float(row['alpha'])}"]
        n = int(row['n'])
        if (within[n - 1], above[n - 1]) != (int(row['within']), int(row['above'])):
            differ.append((row, within[n - 1], above[n - 1]))
    assert not differ, differ[:5]
