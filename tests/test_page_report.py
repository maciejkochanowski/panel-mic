"""The report of the page against the report of the command line: for the same table, panel declaration, options and
date, the page's report model (reportModel) equals build_report's as JSON, and its text, HTML fragment and HTML document
(reportText, reportHTML, reportDocument) are byte-identical to render_text, render_html_fragment and
render_html_document. The context is built as the command line builds it (panel_mic.cli._analyse); the page takes what
its reader found from its own reader, so the Columns line, title rows and row counts are compared too.

Inputs: the example tables of the package and tables written here from a seeded generator (tests/page_cases.py)."""
import hashlib
import json
import random
import re
from pathlib import Path

import pytest

import panel_mic
from page_cases import make_case, table_text
from page_support import ROOT, cells_of, needs_node, node_json
from panel_mic import shared
from panel_mic.errors import PanelMICError, ValidationError
from panel_mic.lab_table import analyse_table
from panel_mic.report import build_report, render_html_document, render_html_fragment, render_text, reproduce_line

pytestmark = needs_node

DATE = '2026-12-09'
EXAMPLES = Path(panel_mic.__file__).parent / 'examples'
if not EXAMPLES.is_dir():
    EXAMPLES = ROOT / 'examples'


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run_python(folder, name, panels_name, panels, o, monkeypatch):
    """The model and the three outputs of the command line for this run (files named as given, from their folder)."""
    monkeypatch.chdir(folder)
    details = {}
    columns = dict(o.get('columns') or {})
    mic_column = o.get('micColumn', columns.pop('mic', None))
    ps = list(o.get('ps', shared.DEFAULT_PERCENTILES))
    alpha = float(o.get('alpha', '0.025'))
    deff = o.get('designEffect', 1)
    try:
        result = analyse_table(name, panels, wide=o.get('wide', False), unit_column=o.get('unitColumn'), drug_columns=o.get('drugColumns'),
                               group_by=o.get('groupBy'), iid=o.get('iid', False), ps=ps, alpha=alpha, design_effect=deff, mic_column=mic_column,
                               columns=columns or None, ignore_columns=o.get('ignoreColumns'), panel_name=o.get('panelName'), details=details)
    except (ValidationError, PanelMICError) as exc:
        return None, {'error': str(exc)}
    command = {'readings': name, 'panels': panels_name, 'panel_name': o.get('panelName'), 'columns': columns, 'mic_column': mic_column,
               'ignore': o.get('ignoreColumns') or [], 'wide': o.get('wide', False), 'drug_columns': o.get('drugColumns') or [],
               'unit_column': o.get('unitColumn'), 'by': o.get('groupBy') or [], 'sheet': None, 'percentiles': ps,
               'confidence': 90 if alpha == .05 else 95, 'design_effect': deff, 'iid': o.get('iid', False)}
    context = {'version': panel_mic.__version__, 'date': DATE, 'readings': {'name': name, 'sha256': result['input']['sha256'], 'pasted': False},
               'panels': {'name': panels_name, 'sha256': sha(Path(folder) / panels_name), 'pasted': False}, 'confidence': alpha,
               'design_effect': deff, 'iid': o.get('iid', False), 'by_names': o.get('groupBy') or [], 'percentiles': ps,
               'reader': details, 'declared': [[p, d] for p, drugs in panels.items() for d in drugs], 'command': command}
    model = build_report(result, context)
    page_context = {k: v for k, v in context.items() if k != 'reader'}
    return page_context, {'model': json.loads(json.dumps(model)), 'text': render_text(model), 'brief': render_text(model, brief=True),
                          'html': render_html_fragment(model), 'document': render_html_document(model)}


def first_difference(a, b, path=''):
    """The path and the two values of the first difference of two JSON values."""
    if isinstance(a, dict) and isinstance(b, dict):
        for key in list(a) + [k for k in b if k not in a]:
            if a.get(key, '<absent>') != b.get(key, '<absent>'):
                return first_difference(a.get(key, '<absent>'), b.get(key, '<absent>'), f'{path}.{key}')
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        for k, (x, y) in enumerate(zip(a, b)):
            if x != y:
                return first_difference(x, y, f'{path}[{k}]')
    return path, a, b


def compare(py, js, where):
    if 'error' in py:
        assert js.get('error') == py['error'], (where, py['error'], js.get('error'))
        return
    assert 'error' not in js, (where, js['error'])
    assert js['model'] == py['model'], (where, first_difference(py['model'], js['model']))
    for key in ('text', 'brief', 'html', 'document'):
        assert js[key] == py[key], (where, key)


def run_all(tmp_path, monkeypatch, runs):
    """runs: [(folder, file name, panels file name, panels, options)]"""
    inputs, pys = [], []
    for folder, name, panels_name, panels, o in runs:
        context, py = run_python(folder, name, panels_name, panels, o, monkeypatch)
        pys.append(py)
        inputs.append({'table': {'path': str(Path(folder) / name), 'file': name, 'kind': 'xlsx' if name.endswith('.xlsx') else 'text'}, 'panels': panels,
                       'options': o, 'context': context or {}})
    outs = node_json('report.js', inputs, tmp_path)
    for k, (py, js) in enumerate(zip(pys, outs)):
        compare(py, js, f'run {k}: {runs[k][1]} {runs[k][4]}')
    return pys, outs


def example_runs():
    lab = EXAMPLES / 'lab'
    narms = json.loads((lab / 'narms_batch_demo_panels.json').read_text(encoding='utf-8'))
    ambiguous = json.loads((lab / 'ambiguous_panels.json').read_text(encoding='utf-8'))
    runs = []
    for o in ({'iid': True}, {'iid': False}, {'iid': True, 'ps': [0.9]}, {'iid': True, 'designEffect': 1.65}, {'iid': True, 'alpha': '0.05', 'ps': [0.95, 0.99]}):
        runs.append((lab, 'narms_batch_demo.csv', 'narms_batch_demo_panels.json', narms, o))
        if (lab / 'narms_excel_export.csv').exists():
            runs.append((lab, 'narms_excel_export.csv', 'narms_batch_demo_panels.json', narms, o))
    runs.append((lab, 'ambiguous_readings.csv', 'ambiguous_panels.json', ambiguous, {'iid': True, 'unitColumn': 'isolate', 'groupBy': ['source']}))
    runs.append((lab, 'ambiguous_readings.csv', 'ambiguous_panels.json', ambiguous, {'iid': True}))
    return runs


def test_the_examples_give_the_report_of_the_command_line(tmp_path, monkeypatch):
    pys, outs = run_all(tmp_path, monkeypatch, example_runs())
    assert all('error' not in p for p in pys)
    rows = {row['label']: row['lines'] for row in pys[0]['model']['header']['rows']}
    reproduce = rows[shared.REPORT_TEMPLATES['label.reproduce']][0]
    assert reproduce == 'panel-mic analyse narms_batch_demo.csv --panels narms_batch_demo_panels.json --independent-isolates'


def generated_runs(tmp_path, seed, count, mess):
    rng = random.Random(seed)
    runs = []
    for k in range(count):
        case = make_case(rng, mess=mess)
        name, panels_name = f'g{seed}_{k}.csv', f'g{seed}_{k}.json'
        (tmp_path / name).write_text(table_text(case), encoding='utf-8', newline='')
        (tmp_path / panels_name).write_text(json.dumps(case['panels']), encoding='utf-8')
        runs.append((tmp_path, name, panels_name, case['panels'], case['options']))
    return runs


@pytest.mark.parametrize('seed, mess', [(31, 0.0), (32, 0.4), (33, 1.0), (34, 2.0)])
def test_generated_tables_give_the_report_of_the_command_line(tmp_path, monkeypatch, seed, mess):
    pys, outs = run_all(tmp_path, monkeypatch, generated_runs(tmp_path, seed, 60, mess))
    assert sum('error' not in p for p in pys) > 40


def test_the_report_holds_no_script_and_no_colour_but_the_decision_fills(tmp_path, monkeypatch):
    pys, outs = run_all(tmp_path, monkeypatch, example_runs()[:2])
    doc = outs[0]['document']
    assert '<script' not in doc and 'http-equiv="Content-Security-Policy"' in doc
    colours = {c.lower() for c in re.findall(r'#[0-9a-fA-F]{3,6}\b', doc)}
    assert colours <= {'#000', '#fff', '#ffffff', '#404040', '#8c8c8c', '#d2d8e3', '#e2e2e2'}, colours
    for bad in ('\u00b7', '\u2022', '\u22c5', '\u2219'):
        assert bad not in doc


def test_the_workbook_has_the_cells_of_the_command_line(tmp_path, monkeypatch):
    """Results as Excel workbook: the five sheets of --table results.xlsx, cell by cell."""
    import base64
    from panel_mic.outputs import xlsx_bytes
    runs = example_runs() + generated_runs(tmp_path, 41, 25, 0.8)
    inputs, wanted = [], []
    for folder, name, panels_name, panels, o in runs:
        context, py = run_python(folder, name, panels_name, panels, o, monkeypatch)
        if context is None:
            continue
        details = {}
        result = analyse_table(name, panels, wide=o.get('wide', False), unit_column=o.get('unitColumn'), drug_columns=o.get('drugColumns'),
                               group_by=o.get('groupBy'), iid=o.get('iid', False), ps=list(o.get('ps', shared.DEFAULT_PERCENTILES)),
                               alpha=float(o.get('alpha', '0.025')), design_effect=o.get('designEffect', 1), details=details)
        full = dict(context, reader=details)
        wanted.append(cells_of(xlsx_bytes(result, build_report(result, full), full)))
        inputs.append({'table': {'path': str(Path(folder) / name), 'file': name, 'kind': 'text'}, 'panels': panels, 'options': o, 'context': context, 'xlsx': True})
    outs = node_json('report.js', inputs, tmp_path)
    assert len(outs) > 20
    for want, out in zip(wanted, outs):
        got = cells_of(base64.b64decode(out['xlsx']))
        assert got[0] == want[0] == shared.SHEET_NAMES
        for title in want[0]:
            assert got[1][title] == want[1][title], title


def test_the_workbook_writes_an_empty_text_as_the_command_line(tmp_path, monkeypatch):
    """A table without a panel column has the panel '' in every group, on the sheets Report, Distributions and Results.
    The page writes these cells as outputs.xlsx_bytes does (outputs._put writes no cell for an empty text); cells_of
    also counts a cell without a value that the file holds with a type or a style, so a written empty cell differs from
    no cell."""
    import base64
    from panel_mic.outputs import xlsx_bytes
    rows = ['species,drug,source,mic'] + [f'Salmonella,TET,{s},{m}' for s, m in
                                          [('farm', '<=4'), ('farm', '8'), ('farm', '>32'), ('shop', '16'), ('shop', '4'), ('shop', '<=4')]]
    (tmp_path / 'nopanel.csv').write_text('\r\n'.join(rows) + '\r\n', encoding='utf-8', newline='')
    panels = {'': {'TET': [4, 8, 16, 32]}}
    (tmp_path / 'nopanel.json').write_text(json.dumps(panels), encoding='utf-8')
    o = {'iid': True, 'groupBy': ['source']}
    context, py = run_python(tmp_path, 'nopanel.csv', 'nopanel.json', panels, o, monkeypatch)
    details = {}
    result = analyse_table('nopanel.csv', panels, iid=True, group_by=['source'], details=details)
    full = dict(context, reader=details)
    want = cells_of(xlsx_bytes(result, build_report(result, full), full))
    out = node_json('report.js', [{'table': {'path': str(tmp_path / 'nopanel.csv'), 'file': 'nopanel.csv', 'kind': 'text'}, 'panels': panels,
                                   'options': o, 'context': context, 'xlsx': True}], tmp_path)
    got = cells_of(base64.b64decode(out[0]['xlsx']))
    assert [cell['panel'] for cell in result['cells']] == ['', '']
    for title in want[0]:
        assert got[1][title] == want[1][title], title


def test_svg_coordinates_are_integers(tmp_path, monkeypatch):
    pys, outs = run_all(tmp_path, monkeypatch, example_runs())
    for out in outs:
        for svg in re.findall(r'<svg class="pm-(?:fig|ovfig)".*?</svg>', out['html'], re.S):
            for name, value in re.findall(r'\s(x|y|x1|x2|y1|y2|width|height|w|h)="([^"]*)"', svg):
                assert re.fullmatch(r'-?\d+', value), (name, value)


def section_five(text):
    """The words of section 5 (Text to paste) of a text report."""
    T = shared.REPORT_TEMPLATES
    lines = text.split('\n')
    start = lines.index(T['section.paste.text']) + 1
    end = next(k for k in range(start, len(lines)) if lines[k].startswith('=' * 10))
    return ' '.join(' '.join(lines[start:end]).split())


def test_the_text_to_paste_has_one_line_per_paragraph_and_per_result(tmp_path, monkeypatch):
    """"Copy the text to paste" puts each paragraph (Methods, each reference) and each result on one line without
    indentation, so that a word processor makes each line one paragraph; its words are those of section 5 of the text
    report, which wraps them at 78 columns."""
    from panel_mic.report import wrap
    T = shared.REPORT_TEMPLATES
    runs = example_runs() + generated_runs(tmp_path, 35, 20, 1.0)
    pys, outs = run_all(tmp_path, monkeypatch, runs)
    one = lambda text: wrap(text, '', '', 10 ** 9)[0]
    seen = 0
    for py, out in zip(pys, outs):
        if 'error' in py:
            continue
        p = py['model']['paste']
        if p['methods']:
            want = [T['paste.methods.label'] + ':', one(p['methods'])]
            if p['refs']:
                want += [T['paste.references.label'] + ':'] + [one(r) for r in p['refs']]
            want += [T['paste.results.label'] + ':'] + [one(x['text']) for x in p['lines']]
            seen += 1
        else:
            want = [one(p['none'])]
        assert out['paste'] == '\n'.join(want) + '\n'
        assert not any(line.startswith(' ') for line in out['paste'].split('\n'))
        assert ' '.join(out['paste'].split()) == section_five(py['text'])
    assert seen >= 10


def test_a_group_above_the_page_limit_gives_every_output(tmp_path, monkeypatch):
    """A group of more than 5,000 isolates is refused on the page (OUTSIDE_PAGE_DOMAIN) after its panel was matched, so
    the refused row keeps its tested range. Every output of the page is made for it (text, brief text, HTML fragment
    and document, the table for a spreadsheet, the text to paste, the workbook), and the renderers of the package give
    the same text and HTML for the page's model."""
    import base64
    rows = ['species,panel,drug,mic'] + ['E. coli,P1,TET,1'] * 5001 + ['E. coli,P1,CIP,' + m for m in ['0.25', '0.5', '>16'] * 15]
    (tmp_path / 'big.csv').write_text('\n'.join(rows) + '\n', encoding='utf-8')
    panels = {'P1': {'TET': [0.25, 0.5, 1, 2, 4, 8, 16], 'CIP': [0.25, 0.5, 1, 2, 4, 8, 16]}}
    command = {'readings': 'big.csv', 'panels': 'p.json', 'panel_name': None, 'columns': {}, 'mic_column': None, 'ignore': [], 'wide': False,
               'drug_columns': [], 'unit_column': None, 'by': [], 'sheet': None, 'percentiles': [0.9, 0.95, 0.99], 'confidence': 95,
               'design_effect': 1, 'iid': True}
    context = {'version': panel_mic.__version__, 'date': DATE, 'readings': {'name': 'big.csv', 'sha256': None, 'pasted': False},
               'panels': {'name': 'p.json', 'sha256': None, 'pasted': False}, 'confidence': 0.025, 'design_effect': 1, 'iid': True,
               'by_names': [], 'percentiles': [0.9, 0.95, 0.99], 'declared': [['P1', 'TET'], ['P1', 'CIP']], 'command': command}
    # the page passes the "To reproduce" line of the run to the reader, for the message of the page limit
    line = reproduce_line(command)
    out = node_json('report.js', [{'table': {'path': str(tmp_path / 'big.csv'), 'file': 'big.csv', 'kind': 'text'}, 'panels': panels,
                                   'options': {'iid': True, 'alpha': '0.025', 'designEffect': 1, 'command': line}, 'context': context,
                                   'xlsx': True}], tmp_path)[0]
    model = out['model']
    big = model['summary']['lead_rows'][0]
    assert big['kind'] == 'refused' and big['tested'] and big['n'] is None
    limit = shared.fill(shared.PROBLEM_MESSAGES['OUTSIDE_PAGE_DOMAIN.n'], {'n': 5001, 'limit': 5000, 'command': line})
    assert limit in model['problems']['groups'][0]['messages'] and line == 'panel-mic analyse big.csv --panels p.json --independent-isolates'
    head = shared.fill(shared.REPORT_TEMPLATES['lead.text.head.refused'], {'number': 1, 'name': big['name'], 'tested': big['tested']}).replace(shared.NB, ' ')
    assert head in out['text']
    assert out['text'] == render_text(model) and out['brief'] == render_text(model, brief=True)
    assert out['html'] == render_html_fragment(model) and out['document'] == render_html_document(model)
    assert out['lead'].count('\r\n') == 3 and out['paste'].endswith('\n')
    assert cells_of(base64.b64decode(out['xlsx']))[0] == shared.SHEET_NAMES


#: Characters for the values of the "To reproduce" line: those a value may hold without quotes, white space, both quotes,
#: backslashes, the characters a POSIX shell reads inside double quotes, other shell characters, letters beyond ASCII and
#: U+0000.
QUOTE_ALPHABET = shared.SHELL_SAFE + ' "\'\\$`!%&|;()<>*?~#\t\u00e9\U0001F600\x00'


def test_values_of_the_reproduce_line_are_written_as_the_command_line_writes_them(tmp_path):
    """shellQuote, shellOption and the "To reproduce" line of the page equal shared.shell_quote, shared.shell_option and
    report.reproduce_line: plain and empty values, spaces, both quotes, a backslash alone, doubled, at the end and before
    a quote, $ ` ! and other shell characters, values and file names that start with -, and every option of the line."""
    rng = random.Random(41)
    values = ['', '-', '--x', '-x y', 'a b', 'a"b', "a'b", 'a\\', 'a\\"b', 'a\\\\b', '\\\\', '$HOME', '`x`', 'x!', '50%',
              'C:\\data\\t.csv', 'naïve', 'MIC (mg/L)', 'species=Organism name']
    values += [''.join(rng.choice(QUOTE_ALPHABET) for _ in range(rng.randint(0, 9))) for _ in range(800)]
    options = [(rng.choice(['--panels', '--by', '--mic-column', '--column', '--sheet']), v) for v in values]

    def pick():
        return rng.choice(values)

    commands = []
    for _ in range(300):
        commands.append({'readings': pick(), 'panels': pick(), 'panel_name': rng.choice([None, pick()]),
                         'columns': {role: pick() for role in ('species', 'drug', 'panel') if rng.random() < 0.3},
                         'mic_column': rng.choice([None, pick()]), 'ignore': [pick() for _ in range(rng.randint(0, 2))],
                         'wide': rng.random() < 0.2, 'drug_columns': [pick() for _ in range(rng.randint(0, 2))],
                         'unit_column': rng.choice([None, pick()]), 'by': [pick() for _ in range(rng.randint(0, 2))],
                         'sheet': rng.choice([None, pick()]), 'percentiles': rng.choice([[0.9, 0.95, 0.99], [0.9], [0.95, 0.99]]),
                         'confidence': rng.choice([95, 90]), 'design_effect': rng.choice([1, 1.65]), 'iid': rng.random() < 0.5})
    out = node_json('quote.js', {'values': values, 'options': options, 'commands': commands}, tmp_path)
    assert out['quote'] == [shared.shell_quote(v) for v in values]
    assert out['option'] == [shared.shell_option(o, v) for o, v in options]
    assert out['lines'] == [reproduce_line(c) for c in commands]
    assert {"'", '"'} <= {q[0] for q in out['quote'] if q} and any(line.startswith('panel-mic analyse ./-') for line in out['lines'])


def write_rows(path, header, rows):
    import csv
    import io
    handle = io.StringIO(newline='')
    csv.writer(handle, lineterminator='\n').writerows([header] + rows)
    path.write_text(handle.getvalue(), encoding='utf-8', newline='')


def test_columns_that_may_name_the_isolates_give_the_notes_of_the_command_line(tmp_path, monkeypatch):
    """Without an isolate column, a column not used that may name the isolates (its name says isolate, strain or id, or
    one of its values repeats within a group while few rows repeat) gives the note of the command line, with the first
    value that repeats, its group and its rows (more rows than are listed, a value with markup and U+0000, names that
    Python's case rules match, a wide table, a split by a column); a column that repeats on most rows, or a table with an
    isolate column, gives none. Model, text and HTML equal the package's."""
    panels = {'P1': {'TET': [0.5, 1, 2, 4, 8, 16], 'CIP': [0.5, 1, 2, 4, 8, 16]}}
    (tmp_path / 'p.json').write_text(json.dumps(panels), encoding='utf-8')
    mics = ['0.5', '1', '2', '4', '8', '16', '>16', '1', '2', '0.5']
    base = ['species', 'panel', 'drug', 'mic']

    def long_rows(extra, k=40):
        return [['E. coli', 'P1', 'TET' if i % 2 else 'CIP', mics[i % len(mics)]] + extra(i) for i in range(k)]

    cases = {
        # the name says isolate; one value 14 times in one group (more rows than are listed)
        'isolate_id': (base + ['Isolate ID'], long_rows(lambda i: ['R7' if i % 2 and i < 28 else f'X{i}']), {}),
        # camel case, no repeat
        'camel': (base + ['SampleID'], long_rows(lambda i: [f'S{i}']), {}),
        # a repeat in one group of 40 rows: by the share of rows that repeat
        'ratio': (base + ['Name'], long_rows(lambda i: ['N1' if i in (3, 33) else f'N{i}']), {}),
        # repeats on most rows: not an isolate column
        'farm': (base + ['Farm'], long_rows(lambda i: [f'F{i % 3}']), {}),
        # names that Python's case rules match (U+0130, U+0131, U+017F, U+212A) or do not (width, grid)
        'unicode': (base + ['\u0130solate', 'Sample \u0131d', '\u017ftrain', 'width', 'grid', 'k\u212aid'], long_rows(lambda i: [f'a{i}', f'b{i}', f'c{i}', f'd{i}', f'e{i}', f'f{i}']), {}),
        # a value with markup and U+0000 that repeats
        'markup': (base + ['strain'], long_rows(lambda i: ['<b>&\x00' if i in (1, 5) else f'v{i}']), {}),
        # an isolate column is chosen: nothing is watched
        'chosen': (base + ['isolate', 'strain'], long_rows(lambda i: [f'I{i}', 'S1' if i in (1, 3) else f'S{i}']), {'unitColumn': 'isolate'}),
        # split by a column: the group of the repeat is named with its stratum
        'split': (base + ['source', 'Isolate'], long_rows(lambda i: ['farm' if i % 4 < 2 else 'retail', 'Z' if i in (2, 6) else f'Z{i}']), {'groupBy': ['source']}),
    }
    wide_header = ['species', 'panel', 'strain', 'TET', 'CIP']
    wide_rows = [['E. coli', 'P1', 'W1' if i in (0, 4) else f'W{i}', mics[i % 10], mics[(i + 3) % 10]] for i in range(30)]
    runs = []
    for name, (header, rows, o) in cases.items():
        write_rows(tmp_path / f'{name}.csv', header, rows)
        runs.append((tmp_path, f'{name}.csv', 'p.json', panels, dict({'iid': True}, **o)))
    write_rows(tmp_path / 'wide.csv', wide_header, wide_rows)
    runs.append((tmp_path, 'wide.csv', 'p.json', panels, {'iid': True, 'wide': True, 'drugColumns': ['TET', 'CIP']}))
    pys, outs = run_all(tmp_path, monkeypatch, runs)
    notes = {run[1]: [item['text'] for item in py['model']['notes']['isolate']] for run, py in zip(runs, pys)}
    fill = shared.fill
    assert notes['farm.csv'] == [] and notes['chosen.csv'] == []
    hinted = [item.split(' ', 1)[0] for item in notes['unicode.csv']]
    assert hinted == ['\u0130solate', 'Sample', '\u017ftrain']
    assert all(len(notes[k]) == 1 for k in ('isolate_id.csv', 'camel.csv', 'ratio.csv', 'markup.csv', 'split.csv', 'wide.csv'))
    assert notes['camel.csv'][0] == fill(shared.REPORT_TEMPLATES['notes.isolate'], {'column': 'SampleID', 'option': '--isolate-column SampleID'})
    listed = shared.REPORT_TEMPLATES['join.comma'].join(str(i + 2) for i in range(1, 21, 2))
    assert fill(shared.REPORT_TEMPLATES['rows.more'], {'list': listed, 'k': 4}) in notes['isolate_id.csv'][0]
    assert all('--isolate-column "Isolate ID"' in n for n in notes['isolate_id.csv'])
    assert '&lt;b&gt;&amp;' in outs[[r[1] for r in runs].index('markup.csv')]['html']


def strings_of(value):
    """Every text in a JSON value."""
    if isinstance(value, str):
        return [value]
    items = value.values() if isinstance(value, dict) else value if isinstance(value, list) else []
    return [t for item in items for t in strings_of(item)]


def template_pattern(template):
    """A pattern that finds the template filled: a number for {x:int} and {x:pct1}, a text without spaces for {u} (its
    space is a no-break space), any text for the other values."""
    out = []
    for part in re.split(r'(\{[^}]*\})', template):
        if part.startswith('{') and part.endswith('}'):
            out.append('[0-9,.]+%?' if part.endswith((':int}', ':pct1}')) else '[^ ]+' if part == '{u}' else '.+?')
        else:
            out.append(re.escape(part))
    return re.compile(''.join(out))


def test_the_new_words_of_the_review_reach_the_page(tmp_path, monkeypatch):
    """Groups of 1 to 62 isolates with 0 to 7 readings above U and some unclear at U, in one table: every result kind
    the review reworded (too few isolates with and without a share above U to project, the work list by share, readings
    above U whose sample value lies within the panel, unclear readings) is in the report of the command line, and the
    page's report and workbook equal it."""
    import base64
    from panel_mic.outputs import xlsx_bytes
    rng = random.Random(7)
    rows, k = [], 0
    for n in [1, 2, 3] + list(range(6, 66, 4)):
        for a in range(0, min(n, 7) + 1):
            k += 1
            m = rng.choice([0, 0, 1, 2])
            low = [rng.choice(['0.5', '1', '2', '4', '8', '16']) for _ in range(max(0, n - a - m))]
            rows += [[f'Group {k:03d}', 'P1', 'TET', x] for x in low + ['>16'] * a + ['>8'] * m]
    write_rows(tmp_path / 'kinds.csv', ['species', 'panel', 'drug', 'mic'], rows)
    panels = {'P1': {'TET': [0.5, 1, 2, 4, 8, 16]}}
    (tmp_path / 'p.json').write_text(json.dumps(panels), encoding='utf-8')
    runs = [(tmp_path, 'kinds.csv', 'p.json', panels, {'iid': True}), (tmp_path, 'kinds.csv', 'p.json', panels, {'iid': True, 'ps': [0.95]})]
    pys, outs = run_all(tmp_path, monkeypatch, runs)
    texts = [t for py in pys for t in strings_of(py['model'])]
    for key in ('meaning.too_few.above', 'meaning.too_few.no_above', 'next.too_few.projection', 'work.isolates.projection',
                'work.isolates.extra', 'work.isolates.share', 'work.isolates.share.m', 'group.dont.above_u.sample', 'group.dont.above_u'):
        found = template_pattern(shared.REPORT_TEMPLATES[key])
        assert any(found.search(t) for t in texts), key
    context, _ = run_python(tmp_path, 'kinds.csv', 'p.json', panels, {'iid': True}, monkeypatch)
    details = {}
    result = analyse_table('kinds.csv', panels, iid=True, details=details)
    full = dict(context, reader=details)
    want = cells_of(xlsx_bytes(result, build_report(result, full), full))
    got = cells_of(base64.b64decode(node_json('report.js', [{'table': {'path': str(tmp_path / 'kinds.csv'), 'file': 'kinds.csv', 'kind': 'text'},
                                                             'panels': panels, 'options': {'iid': True}, 'context': context, 'xlsx': True}], tmp_path)[0]['xlsx']))
    assert got == want
    note = want[1][shared.SHEET_NAMES[1]][0]['A1'][0]
    assert note == shared.fill(shared.REPORT_TEMPLATES['sheet.lowest_note'], {'low': '0.5', 'drug': 'TET'}) and '{' not in note
