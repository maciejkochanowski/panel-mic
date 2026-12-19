"""The command line and the page give the same files: for the same file of
readings, panel declaration, options and date, `panel-mic analyse` (run here as a command, in this process) writes the
text report (standard output and --output), the HTML report (--report, figures included), the results as CSV, TSV and
an Excel workbook (--table), and the page, given the same two files, gives the same bytes (the workbook: the same cells,
types, formats, frozen rows, filters, widths and document properties), or the same message when the input is refused.

The page reads both files and hashes them itself (tests/page/identity.js); the rest of the report's context is the one
the command line built for the run. Inputs: every table of readings among the package examples, and a corpus of more
than 500 tables written here from a seeded generator (tests/page_cases.py) with title rows, renamed and extra columns,
tables without a panel column, workbooks, panel tables as CSV and as workbooks, every option of the command line that
the page can set, and refused groups and refused tables."""
import base64
import collections
import contextlib
import csv
import io
import json
import os
import random
import re
from pathlib import Path

import pytest

from page_cases import SERIES, json_panel_files, make_case, make_swin
from page_support import cells_of, needs_node, node_json, workbook_properties
from panel_mic import cli, shared
from panel_mic.report import BRIEF_GROUPS

pytestmark = needs_node

EPOCH = '1796774400'   # 2026-12-09 00:00 UTC, the date of the reports
PERCENTILE_FORMS = {0.9: ['0.9', '90', 'MIC90', 'P90', '90%'], 0.95: ['0.95', '95', 'P95', '95%'], 0.99: ['0.99', '99', 'P99', 'mic99']}
CONFIDENCE_FORMS = ['90', '90%', '0.9']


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


# ---------- the corpus ----------

def cell_value(text):
    """A value of a workbook cell as a spreadsheet would hold it: whole and decimal numbers as numbers, the rest as text."""
    if re.fullmatch(r'-?[0-9]{1,9}', text):
        return int(text)
    if re.fullmatch(r'-?[0-9]*\.[0-9]+', text):
        return float(text)
    return text if text != '' else None


def write_workbook(path, sheets):
    """sheets: [(title, rows of text)]"""
    from openpyxl import Workbook
    book = Workbook()
    book.remove(book.active)
    for title, rows in sheets:
        sheet = book.create_sheet(title)
        for r, row in enumerate(rows, 1):
            for c, text in enumerate(row, 1):
                value = cell_value(text)
                if value is not None:
                    sheet.cell(row=r, column=c, value=value)
    book.save(path)


def delimited(rows, delimiter, line_end, bom):
    out = io.StringIO(newline='')
    csv.writer(out, delimiter=delimiter, lineterminator=line_end).writerows(rows)
    return ('\ufeff' if bom else '') + out.getvalue()


def panel_rows(panels):
    return [['panel', 'drug', 'concentrations (mg/L)']] + [[p, d, ' '.join(f'{v:g}' for v in values)] for p, drugs in panels.items() for d, values in drugs.items()]


def varied(case, k, rng):
    """One of the forms a laboratory table takes, on top of the generated table: title rows above the names, a renamed
    species column named with --column, a second species column set aside with --ignore-column, an unused column, no
    panel column (--panel-name), a MIC column with its unit, or a table of one column per drug without --wide."""
    header, rows, o = case['header'], case['rows'], case['options']
    form = k % 9
    if form == 1:
        titles = [['Export of run ' + str(k)] + [''] * (len(header) - 1)] + ([[''] * len(header)] if rng.random() < 0.5 else [])
        case['titles'] = titles
    elif form == 2 and 'species' in header:
        case['header'] = ['Organism name' if h == 'species' else h for h in header]
        o['columns'] = {'species': 'Organism name'}
    elif form == 3 and 'species' in header:
        i = header.index('species')
        case['header'] = header + ['organism']
        case['rows'] = [r + [r[i] if i < len(r) else ''] for r in rows]
        o['ignoreColumns'] = ['organism']
    elif form == 4:
        case['header'] = ['Programme'] + header
        case['rows'] = [['NARMS'] + r for r in rows]
    elif form == 5 and 'panel' in header:
        i = header.index('panel')
        case['header'] = header[:i] + header[i + 1:]
        case['rows'] = [r[:i] + r[i + 1:] for r in rows]
        case['panels'] = {'P1': next(iter(case['panels'].values()), {})}
        o['panelName'] = 'P1'
    elif form == 6 and 'mic' in header:
        case['header'] = [rng.choice(['MIC (mg/L)', 'MIC mg/L', 'MIC (µg/mL)', 'Result']) if h == 'mic' else h for h in header]
    elif form == 7 and o['wide'] and rng.random() < 0.5:
        case['options'] = {key: v for key, v in o.items() if key not in ('wide', 'drugColumns')}     # the --wide hint
    return case


def argv_of(name, panels_name, o, rng):
    """The command line for these page options (spelled in the forms the command line accepts)."""
    argv = ['analyse', name, '--panels', panels_name]
    if o.get('wide'):
        argv.append('--wide')
        for d in o['drugColumns']:
            argv += ['--drug-column', d]
    if o.get('unitColumn'):
        argv += [rng.choice(['--isolate-column', '--unit-column']), o['unitColumn']]
    for g in o.get('groupBy') or []:
        argv += ['--by', g]
    for role, header in (o.get('columns') or {}).items():
        argv += ['--column', f'{role}={header}']
    if o.get('micColumn'):
        argv += ['--mic-column', o['micColumn']]
    for h in o.get('ignoreColumns') or []:
        argv += ['--ignore-column', h]
    if o.get('panelName') is not None:
        argv += ['--panel-name', o['panelName']]
    for p in o.get('ps') or []:
        argv += ['--percentile', rng.choice(PERCENTILE_FORMS[p])]
    if o['alpha'] == '0.05':
        argv += ['--confidence', rng.choice(CONFIDENCE_FORMS)]
    elif rng.random() < 0.2:
        argv += ['--confidence', '95']
    if o['designEffect'] != 1 or rng.random() < 0.1:
        argv += ['--design-effect', str(o['designEffect'])]
    if o['iid']:
        argv.append(rng.choice(['--independent-isolates', '--independent-isolates', '--iid']))
    return argv


def decision_case(rng, missing=None):
    """A clean laboratory table in which the groups are large enough to reach every decision: readings spread over the
    panel, some above U (>U), some unclear at U (>=U, or >x with x below U), some pooled (<=x with x above the lowest
    concentration), rows without a reading and repeated isolates; one or two panels, up to three drugs, a year column.
    missing: shares of rows without a reading to choose from per group, else 1% of the rows."""
    panels, groups = {}, []
    names = rng.sample(['CMV4AGNF', 'EUVSEC', 'P3'], rng.randint(1, 2))
    drugs = rng.sample(['TET', 'CIP', 'AMP', 'STR', 'NAL'], rng.randint(1, 3))
    for panel in names:
        panels[panel] = {drug: rng.choice(SERIES) for drug in drugs}
    use_isolate, use_year = rng.random() < 0.4, rng.random() < 0.3
    header = ['species', 'panel', 'drug', 'MIC (mg/L)' if rng.random() < 0.3 else 'mic'] + (['isolate'] if use_isolate else []) + (['year'] if use_year else [])
    rows = []
    for species in rng.sample(['Salmonella enterica', 'E. coli', 'Campylobacter jejuni'], rng.randint(1, 2)):
        for panel in names:
            for drug in drugs:
                g = panels[panel][drug]
                n = rng.choice([20, 36, 50, 61, 100, 161, 300, 600, 1200])
                above, unclear, pooled = rng.choice([0, 0, 0.01, 0.03, 0.06, 0.1, 0.25]), rng.choice([0, 0, 0.005, 0.02, 0.06]), rng.choice([0, 0, 0.05, 0.4])
                lost = 0.01 if missing is None else rng.choice(missing)
                centre = rng.randrange(len(g))
                for i in range(n):
                    r = rng.random()
                    if r < above:
                        reading = '>' + f'{g[-1]:g}'
                    elif r < above + unclear:
                        reading = rng.choice(['>=', '≥']) + f'{g[-1]:g}' if rng.random() < 0.6 else '>' + f'{g[-2]:g}'
                    elif r < above + unclear + pooled:
                        reading = rng.choice(['<=', '≤', '<']) + f'{g[min(len(g) - 2, 1 + rng.randrange(2))]:g}'
                    elif r < above + unclear + pooled + lost:
                        reading = rng.choice(['', 'NA'] if missing is None else ['', 'NA', 'nan', 'not tested', 'n.t.', 'NT', 'N/A'])
                    else:
                        j = min(len(g) - 1, max(0, round(rng.gauss(centre, 1.2))))
                        reading = (rng.choice(['<=', '≤']) if j == 0 else '') + f'{g[j]:g}'
                    row = [species, panel, drug, reading]
                    if use_isolate:
                        row.append(f'{species[:2]}{i if rng.random() > 0.02 else max(0, i - 1)}')
                    if use_year:
                        row.append(rng.choice(['2016', '2017']))
                    rows.append(row)
    options = dict(wide=False, iid=rng.random() < 0.9, alpha=rng.choice(['0.025', '0.025', '0.05']), designEffect=rng.choice([1, 1, 1, 1.65, 2, 3.69]))
    if use_isolate:
        options['unitColumn'] = 'isolate'
    if use_year:
        options['groupBy'] = ['year']
    if rng.random() < 0.3:
        options['ps'] = sorted(rng.sample([0.9, 0.95, 0.99], rng.randint(1, 3)))
    return dict(header=header, rows=rows, delimiter=rng.choice([',', ';', '\t']), panels=panels, options=options)


def corpus(folder, seed, count, mess, missing=None):
    """count runs: (folder, file of readings and its kind, panel declaration and its kind, page options, arguments).
    mess None: the clean tables of decision_case (with missing, its shares of rows without a reading), else the tables
    of page_cases.make_case with this much mess."""
    rng = random.Random(seed)
    runs = []
    for k in range(count):
        case = varied(decision_case(rng, missing) if mess is None else make_case(rng, mess=mess), k, rng)
        stem = f's{seed}_{k}'
        table = [case['header']] + case['rows']
        table = case.get('titles', []) + table
        workbook = rng.random() < 0.12
        declaration = rng.choices(['json', 'csv', 'xlsx', 'sheet'], weights=[55, 25, 10, 10 if workbook else 0])[0]
        if workbook:
            name = stem + rng.choice(['.xlsx', '.xlsx', '.xlsm'])
            sheets = [(rng.choice(['Readings', 'Sheet1', 'MIC export']), table)]
            if declaration == 'sheet':
                sheets.append((rng.choice(['Panels', 'panels']), panel_rows(case['panels'])))
            write_workbook(folder / name, sheets)
            kind = 'xlsx'
        else:
            ext = {'\t': rng.choice(['.tsv', '.txt', '.csv']), ';': rng.choice(['.csv', '.txt']), ',': rng.choice(['.csv', '.csv', '.txt'])}[case['delimiter']]
            name = stem + ext
            text = delimited(table, case['delimiter'], rng.choice(['\r\n', '\n']), rng.random() < 0.2)
            (folder / name).write_bytes(text.encode('utf-8'))
            kind = 'text'
        if declaration == 'sheet':
            panels_name, panels_kind = name, 'xlsx'
        elif declaration == 'json':
            panels_name, panels_kind = stem + '_panels.json', 'json'
            (folder / panels_name).write_text(json.dumps(case['panels']), encoding='utf-8')
        elif declaration == 'csv':
            panels_name, panels_kind = stem + '_panels.csv', 'text'
            (folder / panels_name).write_bytes(delimited(panel_rows(case['panels']), ',', '\r\n', False).encode('utf-8'))
        else:
            panels_name, panels_kind = stem + '_panels.xlsx', 'xlsx'
            write_workbook(folder / panels_name, [('Panels', panel_rows(case['panels']))])
        o = case['options']
        runs.append((folder, name, kind, panels_name, panels_kind, o, argv_of(name, panels_name, o, rng)))
    return runs


# ---------- the command line ----------

def command(argv, captured):
    """Run panel-mic with argv in this process: (exit status, standard output, standard error)."""
    out, err = io.StringIO(), io.StringIO()
    del captured[:]
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = cli.main(argv)
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue()


def command_line_files(runs, monkeypatch):
    """For each run: the files and outputs of three runs of the command line (report and CSV; text and workbook; TSV)."""
    captured = []
    build = cli.build_report

    def recording(result, context):
        model = build(result, context)
        captured.append((context, model))
        return model

    monkeypatch.setattr(cli, 'build_report', recording)
    monkeypatch.setenv('SOURCE_DATE_EPOCH', EPOCH)
    out = []
    for k, (folder, name, kind, panels_name, panels_kind, o, argv) in enumerate(runs):
        monkeypatch.chdir(folder)
        stem = f'{Path(name).stem}.out{k}'
        code, stdout, stderr = command(argv + ['--report', stem + '.html', '--table', stem + '.csv'], captured)
        got = {'argv': argv, 'code': code, 'stdout': stdout, 'stderr': stderr}
        if captured:
            context, model = captured[-1]
            got['context'] = {k: v for k, v in context.items() if k != 'reader'}
            got['model'] = json.loads(json.dumps(model))
            got['document'] = (folder / (stem + '.html')).read_bytes().decode('utf-8')
            got['csv'] = (folder / (stem + '.csv')).read_bytes().decode('utf-8')
            code2, stdout2, _ = command(argv + ['--output', stem + '.txt', '--table', stem + '.xlsx'], captured)
            code3, stdout3, _ = command(argv + ['--table', stem + '.tsv', '--output', stem + '.2.txt'], captured)
            assert code2 == code3 == code and stdout2 == stdout3 == '', argv
            got['text'] = (folder / (stem + '.txt')).read_bytes().decode('utf-8')
            got['xlsx'] = (folder / (stem + '.xlsx')).read_bytes()
            got['tsv'] = (folder / (stem + '.tsv')).read_bytes().decode('utf-8')
        out.append(got)
    return out


def page_files(runs, cli_out, tmp_path):
    inputs = []
    for (folder, name, kind, panels_name, panels_kind, o, argv), got in zip(runs, cli_out):
        inputs.append({'table': {'path': str(folder / name), 'file': name, 'kind': kind},
                       'panels': {'path': str(folder / panels_name), 'file': panels_name, 'kind': panels_kind},
                       'options': o, 'context': got.get('context') or {'readings': {}, 'panels': {}}})
    return node_json('identity.js', inputs, tmp_path)


def line_ends_as_one(book):
    """The cells of a workbook (cells_of) with every run of line ends in a text as one. On Windows openpyxl writes a
    sheet through et_xmlfile, which opens its temporary file in text mode: a line end in a cell is stored as CR LF, and
    a CR LF (a line end kept in a reading that cannot be read) as CR CR LF, which XML reads as two line ends."""
    names, sheets = book
    return names, {title: ({k: (re.sub(r'\n+', '\n', v[0]) if isinstance(v[0], str) else v[0], *v[1:]) for k, v in cells.items()},
                           *rest) for title, (cells, *rest) in sheets.items()}


def differences(got, js):
    """What differs between the files of the command line and the outputs of the page for one run: a list of
    (output, detail), empty when everything is the same; and whether the run was analysed or refused."""
    if 'crash' in js:
        return [('page', js['crash'])], 'crash'
    if 'model' not in got:
        # the whole input was refused: one line on standard error, nothing written, and the page says the same
        if got['code'] != 2 or got['stdout'] or 'error' not in js:
            return [('refusal', (got['code'], got['stderr'], js.get('error')))], 'refused'
        line = shared.fill(shared.CLI_MESSAGES['prefix'], {'message': ' '.join(js['error'].splitlines())}) + '\n'
        return ([] if got['stderr'] == line else [('message', (got['stderr'], line))]), 'refused'
    if 'error' in js:
        return [('page refused', js['error'])], 'analysed'
    out = []
    if js['model'] != got['model']:
        out.append(('model', first_difference(got['model'], js['model'])))
    for key in ('text', 'document', 'csv', 'tsv'):
        if js[key] != got[key]:
            out.append((key, None))
    if got['stdout'] != (js['brief'] if js['groups'] > BRIEF_GROUPS else js['text']):
        out.append(('stdout', None))
    page_book = base64.b64decode(js['xlsx'])
    want, have = cells_of(got['xlsx']), cells_of(page_book)
    if os.name == 'nt':
        want, have = line_ends_as_one(want), line_ends_as_one(have)
    if not have[0] == want[0] == shared.SHEET_NAMES:
        out.append(('xlsx sheets', (want[0], have[0])))
    else:
        out += [('xlsx ' + title, None) for title in want[0] if have[1][title] != want[1][title]]
    if workbook_properties(page_book) != workbook_properties(got['xlsx']):
        out.append(('xlsx properties', (workbook_properties(got['xlsx']), workbook_properties(page_book))))
    if got['code'] != (2 if js['invalid'] else 0):
        out.append(('exit status', (got['code'], js['invalid'])))
    return out, 'analysed'


def check(runs, tmp_path, monkeypatch):
    cli_out = command_line_files(runs, monkeypatch)
    page_out = page_files(runs, cli_out, tmp_path)
    assert len(page_out) == len(runs)
    outcomes, failed = [], []
    for got, js in zip(cli_out, page_out):
        diff, outcome = differences(got, js)
        outcomes.append(outcome)
        if diff:
            failed.append((' '.join(got['argv']), diff))
    assert not failed, f'{len(failed)} of {len(runs)} runs differ; the first: ' + repr(failed[:5])[:6000]
    return outcomes, cli_out


# ---------- the tests ----------

def test_the_package_examples_give_the_same_files(tmp_path, monkeypatch):
    """Every table of readings among the package examples (copied by `panel-mic examples`), with the commands of their
    README and the settings the page offers."""
    folder = tmp_path / 'examples'
    code, _, err = command(['examples', str(folder)], [])
    assert code == 0, err
    lab = folder / 'lab'
    narms = ('narms_batch_demo_panels.json', 'json'), ('narms_batch_demo_panels.csv', 'text')
    runs = []
    settings = [{'iid': True}, {'iid': False}, {'iid': True, 'ps': [0.9]}, {'iid': True, 'designEffect': 1.65},
                {'iid': True, 'alpha': '0.05', 'ps': [0.95, 0.99]}]
    rng = random.Random(5)
    for name in ('narms_batch_demo.csv', 'narms_excel_export.csv'):
        for panels_name, panels_kind in narms:
            for s in settings:
                o = dict({'alpha': '0.025', 'designEffect': 1}, **s)
                runs.append((lab, name, 'text', panels_name, panels_kind, o, argv_of(name, panels_name, o, rng)))
    wide = {'wide': True, 'drugColumns': ['TET', 'CIP'], 'unitColumn': 'isolate'}
    ambiguous = {'unitColumn': 'isolate', 'groupBy': ['source']}
    for panels_name, panels_kind in narms:
        for s in settings[:2]:
            o = dict({'alpha': '0.025', 'designEffect': 1}, **wide, **s)
            runs.append((lab, 'wide_readings.csv', 'text', panels_name, panels_kind, o, argv_of('wide_readings.csv', panels_name, o, rng)))
    for panels_name, panels_kind in (('ambiguous_panels.json', 'json'), ('ambiguous_panels.csv', 'text')):
        for extra in (ambiguous, {}):
            for s in settings[:2]:
                o = dict({'alpha': '0.025', 'designEffect': 1}, **extra, **s)
                runs.append((lab, 'ambiguous_readings.csv', 'text', panels_name, panels_kind, o, argv_of('ambiguous_readings.csv', panels_name, o, rng)))
    tables = {p.name for p in lab.iterdir() if p.suffix == '.csv' and not p.stem.endswith('_panels')}
    assert tables == {r[1] for r in runs}, tables          # every table of readings of the package is here
    outcomes, cli_out = check(runs, tmp_path, monkeypatch)
    assert outcomes.count('analysed') == len(runs)
    reproduce = cli_out[0]['model']['header']['rows']
    assert any('panel-mic analyse narms_batch_demo.csv --panels narms_batch_demo_panels.json' in line for row in reproduce for line in row['lines'])


@pytest.mark.parametrize('seed, mess', [(101, 0.0), (102, 0.3), (103, 0.8), (104, 1.5)])
def test_generated_tables_give_the_same_files(tmp_path, monkeypatch, seed, mess):
    """135 generated tables per seed, 540 in all, from clean to messy: refused readings, groups and tables."""
    runs = corpus(tmp_path, seed, 135, mess)
    outcomes, cli_out = check(runs, tmp_path, monkeypatch)
    models = [got['model'] for got in cli_out if 'model' in got]
    assert outcomes.count('analysed') > 90 and outcomes.count('refused') >= 10
    assert sum(len(m['groups']) > BRIEF_GROUPS for m in models) >= 10        # standard output in brief
    assert sum(g['refused'] for m in models for g in m['groups']) > 200
    assert sum(1 for (_, name, kind, *rest) in runs if kind == 'xlsx') >= 8


def test_tables_that_reach_every_decision_give_the_same_files(tmp_path, monkeypatch):
    """160 clean tables of large groups: every decision and unresolved type, unclear and pooled readings, interval
    ends open and closed, design effects, both confidence levels."""
    runs = corpus(tmp_path, 105, 160, None)
    outcomes, cli_out = check(runs, tmp_path, monkeypatch)
    assert outcomes.count('analysed') > 150
    kinds = collections.Counter(b['kind'] for got in cli_out if 'model' in got for g in got['model']['groups'] for b in g['blocks'])
    assert all(kinds[k] >= 20 for k in ('within', 'above', 'too_few', 'above_u', 'unclear', 'no_decision')), kinds


# ---------- inputs the generated corpus does not hold ----------

GRID = '0.25 0.5 1 2 4 8 16'.split()


def readings_csv(folder, name, rows, header=('species', 'panel', 'drug', 'mic')):
    (folder / name).write_bytes(delimited([list(header)] + rows, ',', '\n', False).encode('utf-8'))


def test_json_panel_files_are_read_as_the_command_line_reads_them(tmp_path, monkeypatch):
    """A JSON panel file opened on the page is read with the command line's rules: UTF-8 with or without a byte order
    mark (else the message of not_utf8, also for UTF-16), line ends as Python reads text, Python's JSON grammar with
    json's messages, lines and columns, and a key given twice in one object, NaN or Infinity refused with the package's
    words (`{"P1": ..., "P1": ...}` is refused, not read as its last value)."""
    readings_csv(tmp_path, 'readings.csv', [['E. coli', 'P1', 'TET', m] for m in ['0.5', '1', '2', '>16', '<=0.25'] * 8])
    o = {'alpha': '0.025', 'designEffect': 1, 'iid': True, 'wide': False}
    runs, kinds = [], {}
    for k, data in json_panel_files().items():
        name = f'{k}_panels.json'
        (tmp_path / name).write_bytes(data)
        runs.append((tmp_path, 'readings.csv', 'text', name, 'json', o, ['analyse', 'readings.csv', '--panels', name, '--independent-isolates']))
        kinds[name] = k
    outcomes, cli_out = check(runs, tmp_path, monkeypatch)
    got = {kinds[run[3]]: (outcome, out['stderr']) for run, outcome, out in zip(runs, outcomes, cli_out)}
    analysed = {'plain', 'bom', 'crlf', 'cr', 'escapes', 'nested_space'}
    assert {k for k, (outcome, _) in got.items() if outcome == 'analysed'} == analysed, got
    assert 'duplicate JSON key: P1' in got['duplicate'][1] and 'duplicate JSON key: TET' in got['duplicate_inner'][1]
    assert 'duplicate JSON key: CIP' in got['duplicate_inner_first'][1] and 'NaN' in got['constant_before_duplicate'][1]
    assert 'line 3, column 15' in got['line_three'][1] and 'line 1, column 11' in got['astral_column'][1]
    assert shared.fill(shared.MESSAGES['not_utf8'], {'file': 'utf16_panels.json'}) in got['utf16'][1]


def test_control_characters_give_the_same_files(tmp_path, monkeypatch):
    """Characters that XML cannot hold (U+0000 to U+0008, U+000B, U+000C, U+000E to U+001F) in readings, names, isolates
    and the values of a --by column are U+FFFD in every report and table of both, so the text report, the HTML report,
    the CSV and the workbook of the page are those of the command line."""
    runs = []
    o = {'alpha': '0.025', 'designEffect': 1, 'iid': True, 'wide': False}
    panels = {'P1': {'TET': [0.25, 0.5, 1, 2, 4, 8, 16]}, 'P\x0b2': {'TE\x1fT': [1, 2, 4]}}
    (tmp_path / 'ctl_panels.json').write_text(json.dumps(panels), encoding='utf-8')
    cases = {
        'reading': [['E. coli', 'P1', 'TET', m] for m in ['0.5', '1', '8\x00', '2', '>16', '\x01'] * 7],
        'names': [['E.\x01coli', 'P\x0b2', 'TE\x1fT', m] for m in ['1', '2', '>4', '\x084'] * 10],
        'isolates': [['E. coli', 'P1', 'TET', m, f'iso\x0c{k % 30}'] for k, m in enumerate(['0.5', '1', '2', '16'] * 10)],
        'by': [['E. coli', 'P1', 'TET', m, f'farm\x1e{k % 2}', f'iso{k}'] for k, m in enumerate(['0.5', '1', '2', '>16'] * 12)],
    }
    headers = {'isolates': ('species', 'panel', 'drug', 'mic', 'isolate'), 'by': ('species', 'panel', 'drug', 'mic', 'source', 'isolate')}
    for k, rows in cases.items():
        name = f'ctl_{k}.csv'
        readings_csv(tmp_path, name, rows, headers.get(k, ('species', 'panel', 'drug', 'mic')))
        opts = dict(o)
        argv = ['analyse', name, '--panels', 'ctl_panels.json', '--independent-isolates']
        if k in headers:
            opts['unitColumn'] = 'isolate'
            argv += ['--isolate-column', 'isolate']
        if k == 'by':
            opts['groupBy'] = ['source']
            argv += ['--by', 'source']
        runs.append((tmp_path, name, 'text', 'ctl_panels.json', 'json', opts, argv))
    outcomes, cli_out = check(runs, tmp_path, monkeypatch)
    assert outcomes == ['analysed'] * len(runs)
    for out in cli_out:
        assert not re.search('[\x00-\x08\x0b\x0c\x0e-\x1f]', out['text'] + out['document'] + out['csv'])
    assert sum('�' in out['text'] and '�' in out['document'] for out in cli_out) == len(runs)


def test_line_ends_in_workbook_cells_are_read_as_the_command_line_reads_them(tmp_path, monkeypatch):
    """openpyxl (and pandas through it) writes a cell 'E. coli\\r\\nO157' with the CR as it is; an XML parser reads it as
    LF (XML end-of-line handling), and so does the page. Species, isolates, --by values and panel names with CRLF, CR
    and LF, in the readings and in a sheet Panels, give the files of the command line."""
    from openpyxl import Workbook
    book = Workbook()
    sheet = book.active
    sheet.title = 'Readings'
    sheet.append(['species', 'panel', 'drug', 'mic', 'source', 'isolate'])
    for k in range(48):
        species = ['E. coli\r\nO157', 'E. coli\rO26', 'E. coli\nO103'][k % 3]
        sheet.append([species, 'P\r\n1', 'TET', ['0.5', '1', '2', '>16'][k % 4], ['farm\r\nA', 'shop\rB'][k % 2], f'iso\r\n{k % 40}'])
    panels = book.create_sheet('Panels')
    panels.append(['panel', 'drug', 'concentrations (mg/L)'])
    panels.append(['P\r\n1', 'TET', ' '.join(GRID)])
    book.save(tmp_path / 'lines.xlsx')
    (tmp_path / 'lines_panels.json').write_text(json.dumps({'P\n1': {'TET': [float(g) for g in GRID]}}), encoding='utf-8')
    o = {'alpha': '0.025', 'designEffect': 1, 'iid': True, 'wide': False, 'unitColumn': 'isolate', 'groupBy': ['source']}
    argv = ['--independent-isolates', '--isolate-column', 'isolate', '--by', 'source']
    runs = [(tmp_path, 'lines.xlsx', 'xlsx', 'lines.xlsx', 'xlsx', o, ['analyse', 'lines.xlsx', '--panels', 'lines.xlsx'] + argv),
            (tmp_path, 'lines.xlsx', 'xlsx', 'lines_panels.json', 'json', o, ['analyse', 'lines.xlsx', '--panels', 'lines_panels.json'] + argv)]
    outcomes, cli_out = check(runs, tmp_path, monkeypatch)
    assert outcomes == ['analysed', 'analysed']
    names = [g['name'] for g in cli_out[0]['model']['groups']]
    assert len(names) == 6 and not any('\r' in n for n in names) and any('\n' in n for n in names)


# ---------- rows without a reading and Sensititre SWIN exports ----------

def test_rows_without_a_reading_give_the_same_files(tmp_path, monkeypatch):
    """120 clean tables of large groups with up to 40% of rows without a reading (written in the old and the new
    forms): the line about them in the text, HTML and workbook of every outcome (stays within, stays above, could
    change, unresolved, no decision), the work list remedy and the term."""
    runs = corpus(tmp_path, 106, 120, None, missing=[0, 0.002, 0.01, 0.03, 0.1, 0.4])
    outcomes, cli_out = check(runs, tmp_path, monkeypatch)
    assert outcomes.count('analysed') > 110
    lines = [g['missing_line'] for got in cli_out if 'model' in got for g in got['model']['groups'] if g.get('missing_line')]
    found = collections.Counter(sentence for line in lines for sentence in OUTCOME_SENTENCES if sentence in line)
    assert all(found[x] >= 5 for x in OUTCOME_SENTENCES), found
    assert any(shared.REPORT_TEMPLATES['work.missing'] in got['text'] for got in cli_out if 'text' in got)


#: the fixed sentences of the outcomes, and for could change the fixed start of its sentences (both directions)
OUTCOME_SENTENCES = [shared.REPORT_TEMPLATES[k] for k in ('missing.stays_within', 'missing.stays_above', 'missing.unresolved')] + [
    shared.REPORT_TEMPLATES['missing.could_change.within'].split('{')[0]]
SWIN_DATA = Path(__file__).resolve().parent / 'data' / 'swin'
#: the public AMRgen export (staph_ast_sesititre.csv, GPL-3.0), never copied into this repository: read where it lies,
#: named by the environment variable PANEL_MIC_PUBLIC_SWIN; the tests that use it are skipped without it
PUBLIC_SWIN = Path(os.environ.get('PANEL_MIC_PUBLIC_SWIN') or '/nonexistent/staph_ast_sesititre.csv')


def test_the_synthetic_swin_exports_give_the_same_files(tmp_path, monkeypatch):
    """The three synthetic Sensititre SWIN exports of tests/data/swin (extended layout in UTF-16 with tabs and in UTF-8
    with commas, compact layout in UTF-16 without a byte-order mark, with --panel-name), with their panel table and the
    settings the page offers: the same report, text, HTML, CSV, TSV and workbook."""
    import shutil
    folder = tmp_path / 'swin'
    shutil.copytree(SWIN_DATA, folder)
    rng = random.Random(7)
    runs = []
    settings = [{'iid': True}, {'iid': False}, {'iid': True, 'ps': [0.9]}, {'iid': True, 'designEffect': 1.65}, {'iid': True, 'alpha': '0.05', 'ps': [0.95, 0.99]}]
    for name in ('SWINExportFile_extended_utf16.txt', 'swin_extended_comma_utf8.csv', 'SWINExportFile_compact_utf16le_nobom.txt'):
        for s in settings:
            o = dict({'alpha': '0.025', 'designEffect': 1}, **s, **({'panelName': 'TESTPLATE1'} if 'compact' in name else {}))
            runs.append((folder, name, 'text', 'testplate1_panels.csv', 'text', o, argv_of(name, 'testplate1_panels.csv', o, rng)))
    outcomes, cli_out = check(runs, tmp_path, monkeypatch)
    assert outcomes == ['analysed'] * len(runs)
    text = ' '.join(cli_out[0]['text'].split())          # the text report is wrapped at 78 columns
    assert 'Sensititre SWIN export, extended layout' in text and shared.REPORT_TEMPLATES['record.unit.swin'] in text


@pytest.mark.parametrize('seed, mess', [(301, 0.0), (302, 1.0), (303, 2.5)])
def test_generated_swin_exports_give_the_same_files(tmp_path, monkeypatch, seed, mess):
    """60 generated SWIN exports per seed (page_cases.make_swin): six encodings, both layouts, tab or comma, NUL
    padding, retests, rows without an accession or a reading, readings that cannot be read; whole-file errors give the
    same message."""
    rng = random.Random(seed)
    runs = []
    for k in range(60):
        data, suffix, panels, o, _ = make_swin(rng, mess)
        name = f'export{seed}_{k}{suffix}'
        (tmp_path / name).write_bytes(data)
        panels_name = f'export{seed}_{k}_panels.json'
        (tmp_path / panels_name).write_text(json.dumps(panels), encoding='utf-8')
        runs.append((tmp_path, name, 'text', panels_name, 'json', o, argv_of(name, panels_name, o, rng)))
    outcomes, _ = check(runs, tmp_path, monkeypatch)
    assert outcomes.count('analysed') >= 30, outcomes


@pytest.mark.skipif(not PUBLIC_SWIN.is_file(), reason='the public Sensititre export (GPL-3.0) is not on this machine (PANEL_MIC_PUBLIC_SWIN)')
def test_the_public_sensititre_export_gives_the_same_files(tmp_path, monkeypatch):
    """The real export of AMRverse/AMRgen (GPL-3.0), read where it lies (never copied into the repository): its plate
    declared with one made-up doubling series for every drug, as both interfaces compare."""
    from panel_mic import swin
    drugs = sorted({cell[1] for cell in swin.read(swin.detect(PUBLIC_SWIN.read_bytes()), 'public')})
    series = [0.008, 0.015, 0.03, 0.06, 0.125, 0.25, 0.5, 1, 2, 4, 8, 16, 32, 64, 128, 256, 512]
    (tmp_path / 'plate1.json').write_text(json.dumps({'PLATE1': {d: series for d in drugs}}), encoding='utf-8')
    rng = random.Random(9)
    runs = []
    for s in ({'iid': True}, {'iid': False, 'ps': [0.9]}):
        o = dict({'alpha': '0.025', 'designEffect': 1}, **s)
        # the export is named by its absolute path; the command line runs in tmp_path and writes its files there
        runs.append((tmp_path, str(PUBLIC_SWIN), 'text', 'plate1.json', 'json', o, argv_of(str(PUBLIC_SWIN), 'plate1.json', o, rng)))
    outcomes, _ = check(runs, tmp_path, monkeypatch)
    assert outcomes == ['analysed', 'analysed']
