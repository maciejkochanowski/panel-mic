"""The page's analyseReadings against analyse_table of the package: the same tables, panels and options give the same
groups, results, problem records (row, column, reading, code and words), notes, advice and exact tail probabilities,
and the same table files as the command line.

Tables are written here from a seeded generator (tests/page_cases.py); the expected values come from the package, run in
this process, never from stored files. Both read the file by the same name, so the messages that name it are compared
word for word."""
import csv
import io
import json
import random

import pytest

from page_cases import make_case, table_text
from page_support import needs_node, node_json
from panel_mic.errors import PanelMICError, ValidationError
from panel_mic.lab_table import analyse_table

pytestmark = needs_node

#: keys the page does not compute: the reference object and the lower and upper bounds of the share
NOT_ON_PAGE = {'q_bounds', 'reference'}
PY_EXCEPTIONS = (ValidationError, PanelMICError)
CELL_KEYS = ('species', 'drug', 'panel', 'strata', 'n', 'n_input_rows', 'missing_readings', 'duplicates_removed', 'iid_declared',
             'unit_selection', 'status', 'reason', 'problems', 'notes', 'missing_worst_case')


def options_of(case):
    o = case['options']
    return dict(wide=o.get('wide', False), unit_column=o.get('unitColumn'), drug_columns=o.get('drugColumns'), group_by=o.get('groupBy'), iid=o['iid'],
                ps=tuple(o.get('ps', (0.9, 0.95, 0.99))), alpha=float(o['alpha']), design_effect=o['designEffect'],
                columns=o.get('columns'), ignore_columns=o.get('ignoreColumns'), panel_name=o.get('panelName'), mic_column=o.get('micColumn'))


def python_result(path, case):
    details = {}
    try:
        result = analyse_table(str(path), case['panels'], details=details, **options_of(case))
    except PY_EXCEPTIONS as exc:
        return {'error': str(exc)}
    # what the reader found that the report uses besides the result: the columns not used, the possible isolate columns
    return dict(json.loads(json.dumps(result)), reader={'unused': details['unused'], 'isolate_hints': details['isolate_hints']})


def compare(py, js, where):
    """Everything the page computes equals the package, text for text."""
    if 'error' in py:
        assert js.get('error') == py['error'], (where, py['error'], js.get('error'))
        return
    assert 'error' not in js, (where, js)
    res = js['result']
    for key in ('schema_version', 'status', 'cohorts_invalid', 'scope'):
        assert py[key] == res[key], (where, key)
    assert py['input']['title_rows'] == res['input']['title_rows'], where
    assert py['input']['swin'] == res['input']['swin'], where
    if 'reader' in py:      # python_result keeps what the reader found; other callers compare the result only
        assert py['reader'] == {'unused': js['unused'], 'isolate_hints': js['isolate_hints']}, (where, py['reader'], js['unused'], js['isolate_hints'])
    assert len(py['cells']) == len(res['cells']), where
    for a, b in zip(py['cells'], res['cells']):
        for key in CELL_KEYS:
            assert a[key] == b[key], (where, a['species'], a['drug'], key, a[key], b[key])
        assert (a['grid'] or None) == (b['grid'] or None), where
        assert len(a['results']) == len(b['results']), where
        for r, s in zip(a['results'], b['results']):
            for key in r:
                if key not in NOT_ON_PAGE:
                    assert r[key] == s[key], (where, r['quantile'], key, r[key], s[key])


def run_cases(tmp_path, cases):
    inputs, pys = [], []
    for k, case in enumerate(cases):
        path = tmp_path / f'case{k}.csv'
        path.write_text(table_text(case), encoding='utf-8', newline='')
        inputs.append({'table': {'path': str(path), 'kind': 'text'}, 'panels': case['panels'], 'options': case['options']})
        pys.append(python_result(path, case))
    outs = node_json('analyse.js', inputs, tmp_path)
    for k, (py, js) in enumerate(zip(pys, outs)):
        compare(py, js, f'case {k}')
    return pys, outs


def test_generated_tables(tmp_path):
    rng = random.Random(8)
    pys, outs = run_cases(tmp_path, [make_case(rng) for _ in range(300)])
    analysed = [c for p in pys if 'error' not in p for c in p['cells'] if c['status'] != 'REFUSED']
    refused = [c for p in pys if 'error' not in p for c in p['cells'] if c['status'] == 'REFUSED']
    decisions = {r['decision'] for c in analysed for r in c['results']}
    types = {r['unresolved_type'] for c in analysed for r in c['results']}
    # the generator reaches every decision, every unresolved type, refusals and whole-table errors
    assert {'within the panel', 'above the panel', 'unresolved', None} <= decisions
    assert {'too few isolates', 'readings above U'} <= types
    assert len(analysed) > 300 and len(refused) > 20
    assert sum('error' in p for p in pys) >= 3
    assert sum(1 for c in analysed if c['results'][0]['design_effect'] != 1) > 50
    assert sum(1 for c in analysed for r in c['results'] if r['advice'] and r['advice']['projection']) > 5
    assert sum(1 for c in analysed + refused for n in c['notes'] if n['kind'] == 'duplicate') > 20


def test_columns_not_used_are_watched_for_isolates_as_in_the_package(tmp_path):
    """Generated tables with one to three more columns that no role uses: names that say isolate, strain or id (also in
    camel case) or do not, values drawn from pools of 2 to 400 so that some repeat within a group on few rows and some on
    most, some cells empty. The columns not used and the possible isolate columns (with the first value that repeats, its
    group and rows) are the package's."""
    rng = random.Random(23)
    names = ['Isolate ID', 'strain', 'SampleID', 'sampleId', 'Name', 'Farm', 'Programme', 'lab id', 'width', 'Grid', 'ID', 'isolateNo', 'Kid']
    cases = []
    for _ in range(200):
        case = make_case(rng, mess=rng.choice([0, 0.5, 1.5]))
        extra = [n for n in rng.sample(names, rng.randint(1, 3)) if n.lower() not in {h.lower() for h in case['header']}]
        pools = {n: rng.choice([2, 5, 40, 400]) for n in extra}
        case['header'] = case['header'] + extra
        case['rows'] = [row + ['' if rng.random() < 0.1 else f'v{rng.randrange(pools[n])}' for n in extra] for row in case['rows']]
        cases.append(case)
    pys, outs = run_cases(tmp_path, cases)
    hints = [h for p in pys if 'error' not in p for h in p['reader']['isolate_hints']]
    assert len(hints) > 60 and sum(h['value'] is not None for h in hints) > 30 and sum(h['value'] is None for h in hints) > 10


def test_generated_tables_clean(tmp_path):
    """Tables without problems: every group is analysed, with every decision and interval."""
    rng = random.Random(77)
    pys, outs = run_cases(tmp_path, [make_case(rng, mess=0) for _ in range(150)])
    cells = [c for p in pys if 'error' not in p for c in p['cells']]
    assert sum(c['status'] != 'REFUSED' for c in cells) > 300
    intervals = {(r['interval_lower'], r['interval_upper']) for c in cells for r in c['results'] if c['status'] == 'ANALYSED'}
    assert len(intervals) > 10


def test_problem_records_are_the_same_rows_columns_readings_codes_and_words(tmp_path):
    rng = random.Random(99)
    pys, outs = run_cases(tmp_path, [make_case(rng, mess=2.5) for _ in range(250)])
    seen = {p['code'] for py in pys if 'error' not in py for c in py['cells'] for p in c['problems']}
    assert {'UNPARSEABLE_READING', 'READING_NOT_ON_PANEL', 'PANEL_NOT_DECLARED', 'INVALID_DECLARED_PANEL', 'MISSING_SPECIES_OR_DRUG', 'MISSING_STRATUM',
            'MISSING_UNIT', 'INVALID_SECOND_COMPONENT'} <= seen, seen
    kinds = {n['kind'] for py in pys if 'error' not in py for c in py['cells'] for n in c['notes']}
    assert {'duplicate', 'missing', 'empty_first'} <= kinds, kinds


def test_title_rows_options_and_hints(tmp_path):
    """Title rows above the names, --column, --ignore-column, --panel-name and the --wide hint: the same tables, the
    same groups or the same message."""
    rng = random.Random(4)
    cases = []
    for k in range(60):
        case = make_case(rng, mess=0.3)
        header, rows = case['header'], case['rows']
        if k % 6 == 0:
            case['rows'] = [header] + rows
            case['header'] = ['Export of ' + str(k)] + [''] * (len(header) - 1)          # a title row
        elif k % 6 == 1 and 'species' in header:
            case['header'] = ['Organism name' if h == 'species' else h for h in header]
            case['options']['columns'] = {'species': 'Organism name'}
        elif k % 6 == 2:
            case['header'] = header + ['Programme']
            case['rows'] = [r + ['NARMS'] for r in rows]
            case['options']['ignoreColumns'] = ['Programme']
        elif k % 6 == 3 and 'panel' in header:
            i = header.index('panel')
            case['header'] = header[:i] + header[i + 1:]
            case['rows'] = [r[:i] + r[i + 1:] for r in rows]
            case['panels'] = {'P1': next(iter(case['panels'].values()), {})}
            case['options']['panelName'] = 'P1'
        elif k % 6 == 4 and case['options']['wide']:
            case['options'] = {key: v for key, v in case['options'].items() if key not in ('wide', 'drugColumns')}   # the hint for --wide
        cases.append(case)
    pys, outs = run_cases(tmp_path, cases)
    assert sum('error' in p for p in pys) >= 3
    assert sum(1 for p in pys if 'error' not in p and p['input']['title_rows']) >= 5



@pytest.mark.parametrize('bad_row', [3, 8, 250])
def test_the_wide_hint_reads_the_rows_before_a_row_that_cannot_be_read(tmp_path, bad_row):
    """A table with no column of readings but columns that look like the readings of one drug, and a row that cannot
    be read (too many fields in a text file; a formula without a saved value in a workbook): the hint is built from the
    rows before that row and is the message, as on the command line, wherever the row lies."""
    from openpyxl import Workbook
    rows = [['species', 'isolate', 'TET', 'CIP']] + [['Salmonella', f'i{k}', ['4', '>32', '8'][k % 3], ['0.5', '1'][k % 2]] for k in range(300)]
    text_rows = [list(r) for r in rows]
    text_rows[bad_row] = text_rows[bad_row] + ['extra']
    text = tmp_path / f'hint{bad_row}.csv'
    text.write_text('\n'.join(','.join(r) for r in text_rows) + '\n', encoding='utf-8')
    book = Workbook()
    for r in rows:
        book.active.append(r)
    book.active.cell(row=bad_row + 1, column=3, value='=>4')        # a text starting with = is written as a formula
    workbook = tmp_path / f'hint{bad_row}.xlsx'
    book.save(workbook)
    panels = {'P': {'TET': [4, 8, 16, 32], 'CIP': [0.5, 1, 2]}}
    options = {'iid': True, 'alpha': '0.025', 'designEffect': 1}
    inputs = [{'table': {'path': str(path), 'kind': kind}, 'panels': panels, 'options': options} for path, kind in ((text, 'text'), (workbook, 'xlsx'))]
    outs = node_json('analyse.js', inputs, tmp_path)
    for (path, _), js in zip(((text, 'text'), (workbook, 'xlsx')), outs):
        py = python_result(path, {'panels': panels, 'options': options})
        assert 'error' in py and js.get('error') == py['error'], (path, py, js)
        assert '--wide --drug-column TET --drug-column CIP' in py['error'], py['error']

def test_advice_and_exact_tail_probabilities_equal_the_package(tmp_path):
    rng = random.Random(12)
    pys, outs = run_cases(tmp_path, [make_case(rng, mess=0.3) for _ in range(200)])
    advised = exact = 0
    for py in pys:
        if 'error' not in py:
            for c in py['cells']:
                for r in c['results']:
                    advised += r['advice'] is not None
                    exact += r['p_above'] is not None
    assert advised > 200 and exact > 100


def test_csv_and_tsv_text_are_the_files_of_the_command(tmp_path):
    """The page's CSV and TSV text are the bytes the command line writes with --table x.csv and --table x.tsv."""
    from panel_mic.cli import main
    rng = random.Random(8)
    inputs, files = [], []
    for k in range(40):
        case = make_case(rng, mess=0.4)
        path = tmp_path / f'f{k}.csv'
        path.write_text(table_text(case), encoding='utf-8', newline='')
        panels = tmp_path / f'p{k}.json'
        panels.write_text(json.dumps(case['panels']), encoding='utf-8')
        o = case['options']
        argv = ['analyse', str(path), '--panels', str(panels), '--design-effect', str(float(o['designEffect'])), '--confidence', '95' if o['alpha'] == '0.025' else '90']
        if o['iid']:
            argv.append('--independent-isolates')
        if o['wide']:
            argv += ['--wide'] + [x for d in o['drugColumns'] for x in ('--drug-column', d)]
        if o.get('unitColumn'):
            argv += ['--unit-column', o['unitColumn']]
        for g in o.get('groupBy', []):
            argv += ['--by', g]
        for p in o.get('ps', []):
            argv += ['--percentile', str(p)]
        ok = True
        for ext in ('tsv', 'csv'):
            target = tmp_path / f'out{k}.{ext}'
            try:
                code = main(argv + ['--table', str(target)])
            except SystemExit as exc:          # the command line stops with exit status 2 on a refused input
                code = exc.code
            ok = ok and code in (0, 2) and target.exists()
        if ok:
            inputs.append({'table': {'path': str(path), 'kind': 'text'}, 'panels': case['panels'], 'options': o})
            files.append((tmp_path / f'out{k}.tsv', tmp_path / f'out{k}.csv'))
    outs = node_json('analyse.js', inputs, tmp_path)
    assert len(files) > 15
    for (tsv, csv_file), out in zip(files, outs):
        assert out['tsvText'] == tsv.read_bytes().decode('utf-8')
        assert out['csvText'] == csv_file.read_bytes().decode('utf-8')


def test_panel_tables_read_like_the_package(tmp_path):
    from panel_mic.panel_table import read_panel_table
    texts = ['panel,drug,concentrations (mg/L)\nEU,TET,0.25; 0.5; 1; 2\nEU,CIP,"0,25 0,5 1 2 4"\nUS,TET,1;2;4;8 mg/L\n',
             'panel;drug;concentrations\nEU;TET;0,25 0,5 1\n', 'drug\tconcentrations\nTET\t0.5 1 2 4\nCIP\t\n',
             'panel,drug,concentrations\nEU,TET,1,024\n', 'panel,drug,concentrations\nEU,TET,4,8,16\n', 'panel,drug,concentrations\nEU,TET,abc\n',
             'panel,drug,concentrations\nEU,TET,1 2\neu,tet,4 8\n', 'panel,drug\nEU,TET\n', 'panel,drug,concentrations\n',
             'Panels of 2026\npanel;drug;tested concentrations (mg/L)\nEU;TET;4 8 16 32\n', 'panel,drug,concentrations\nEU,,1 2\n']
    cases, files = [], []
    for k, text in enumerate(texts):
        path = tmp_path / f'pt{k}.csv'
        path.write_text(text, encoding='utf-8')
        cases.append({'path': str(path), 'kind': 'text'})
        files.append(path)
    outs = node_json('paneltable.js', cases, tmp_path)
    for path, out in zip(files, outs):
        try:
            want = read_panel_table(str(path))
        except PY_EXCEPTIONS as exc:
            assert out.get('error') == str(exc), path
            continue
        assert out.get('panels') == want, path


def test_example_of_the_page_equals_the_demo(tmp_path):
    """"Try the example" (title row, semicolons, decimal commas, MIC (mg/L), an unused column) gives the results of the
    NARMS demo table."""
    import panel_mic
    from pathlib import Path
    from panel_mic import shared
    folder = Path(panel_mic.__file__).parent / 'examples'
    if not (folder / shared.PAGE_EXAMPLE['readings']).exists():
        pytest.skip('the package has no example files')
    panels = json.loads((folder / shared.PAGE_EXAMPLE['panels']).read_text(encoding='utf-8'))
    demo = folder / 'lab' / 'narms_batch_demo.csv'
    path = str(folder / shared.PAGE_EXAMPLE['readings'])
    outs = node_json('analyse.js', [{'table': {'path': path, 'kind': 'text'}, 'panels': panels, 'options': {'iid': True}}], tmp_path)
    want = analyse_table(str(demo), panels, iid=True)
    got = outs[0]['result']
    assert got['input']['title_rows'] == 1
    for a, b in zip(want['cells'], got['cells']):
        assert [r['report_as'] for r in a['results']] == [r['report_as'] for r in b['results']]
        assert [r['next_step'] for r in a['results']] == [r['next_step'] for r in b['results']]
        assert (a['n'], a['species'], a['drug'], a['panel']) == (b['n'], b['species'], b['drug'], b['panel'])


def test_a_group_above_the_page_limit_is_refused_with_its_reason(tmp_path):
    """A group of more than 5,000 isolates is not analysed on the page (OUTSIDE_PAGE_DOMAIN, refused on the
    page only); the other groups are."""
    from panel_mic import shared
    rows = ['species,drug,panel,mic'] + ['S,TET,P,4'] * 5001 + ['S,CIP,P,1'] * 40
    path = tmp_path / 'big.csv'
    path.write_text('\n'.join(rows) + '\n', encoding='utf-8')
    # the page passes the command of "To reproduce" with the options, for a message that names it
    command = 'panel-mic analyse big.csv --panels panels.xlsx --independent-isolates'
    out = node_json('analyse.js', [{'table': {'path': str(path), 'kind': 'text'}, 'panels': {'P': {'TET': [1, 2, 4, 8], 'CIP': [1, 2, 4]}},
                                    'options': {'iid': True, 'command': command}}], tmp_path)[0]
    big, small = out['result']['cells']
    assert big['status'] == 'REFUSED' and big['problems'][0]['code'] == 'OUTSIDE_PAGE_DOMAIN'
    want = shared.fill(shared.PROBLEM_MESSAGES['OUTSIDE_PAGE_DOMAIN.n'], {'n': 5001, 'limit': 5000, 'command': command})
    assert big['problems'][0]['message'] == want
    assert big['reason'] == shared.message('n_limit_reason', limit=5000)
    assert small['status'] == 'ANALYSED'


def option_case(header, rows, options, panels=None):
    base = {'wide': False, 'iid': True, 'alpha': '0.025', 'designEffect': 1}
    return {'header': header, 'rows': rows, 'delimiter': ',', 'panels': panels or {'EU': {'TET': [1, 2, 4, 8], 'CIP': [0.25, 0.5, 1]}},
            'options': dict(base, **options)}


def test_column_options_and_their_messages(tmp_path):
    """Every message about the columns and the options that name them: the same message in the page and
    in the package, or the same groups."""
    long_rows = [['S', 'TET', 'EU', '4', 'i1', 'farm A'], ['S', 'CIP', 'EU', '0.5', 'i1', 'farm A'], ['S', 'TET', 'EU', '>8', 'i2', 'farm B']]
    long = ['species', 'drug', 'panel', 'mic', 'isolate', 'farm']
    wide_rows = [['S', 'EU', '4', '0.5', 'i1'], ['S', 'EU', '>8', '1', 'i2'], ['S', 'EU', '2', '<=0.25', 'i3']]
    wide = ['species', 'panel', 'TET', 'CIP', 'isolate']
    cases = [
        option_case(long, long_rows, {'columns': {'species': 'Nope'}}),
        option_case(long, long_rows, {'micColumn': 'Nope'}),
        option_case(long, long_rows, {'ignoreColumns': ['Nope']}),
        option_case(long, long_rows, {'columns': {'colour': 'farm'}}),
        option_case(long, long_rows, {'columns': {'mic': 'mic'}, 'micColumn': 'farm'}),
        option_case(long, long_rows, {'columns': {'mic': 'MIC'}, 'micColumn': 'mic'}),
        option_case(long, long_rows, {'groupBy': ['Nope']}),
        option_case(long, long_rows, {'unitColumn': 'Nope'}),
        option_case(long, long_rows, {'unitColumn': 'isolate', 'groupBy': ['farm']}),
        option_case(long, long_rows, {'ignoreColumns': ['mic']}),
        option_case(long, long_rows, {'ignoreColumns': ['species', 'drug', 'mic']}),
        option_case(long, long_rows, {'ignoreColumns': ['drug']}),
        option_case(long, long_rows, {'panelName': 'EU'}),
        option_case(['species', 'organism', 'drug', 'mic'], [['S', 'S', 'TET', '4']], {}),
        option_case(['species', 'drug', 'MIC (mg/L)', 'mic_value'], [['S', 'TET', '4', '4']], {}),
        option_case(['species', 'drug', 'Result'], [['S', 'TET', '4']], {}),
        option_case(['species', 'drug', 'Result'], [['S', 'TET', 'abc']], {}),
        option_case(['a', 'b', 'c'], [['S', 'TET', '4']], {}),
        option_case(['species', 'b', 'mic'], [['S', 'TET', '4']], {}),
        option_case(wide, wide_rows, {'wide': True, 'drugColumns': ['TET', 'CIP'], 'unitColumn': 'isolate'}),
        option_case(wide, wide_rows, {'wide': True, 'drugColumns': ['TET', 'Nope']}),
        option_case(wide, wide_rows, {'wide': True, 'drugColumns': ['TET'], 'micColumn': 'CIP'}),
        option_case(wide, wide_rows, {'wide': True}),
        option_case(wide, wide_rows, {}),
        option_case(['isolate', 'panel', 'TET', 'CIP'], wide_rows, {'wide': True, 'drugColumns': ['TET']}),
        option_case(['species', 'drug', 'mic'], [], {}),
        option_case(['species', 'drug', 'mic'], [['S', 'TET', '4', 'extra']], {}),
    ]
    pys, outs = run_cases(tmp_path, cases)
    assert sum('error' in p for p in pys) >= 18
    assert sum('error' not in p for p in pys) >= 4
