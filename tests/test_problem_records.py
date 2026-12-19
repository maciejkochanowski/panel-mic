"""The problem records of refused groups (row, column, reading as written, code, message), the panel table and the
messages about a table that cannot be read: every variant, with the reason of 3.0.0 unchanged beside it."""
import json
import os
import re
import sys
from pathlib import Path

import pytest

from panel_mic import cli, messages, outputs, panel_table, shared
from panel_mic.errors import PanelMICError, ValidationError
from panel_mic.lab_table import analyse_table
from panel_mic.report import build_report

PANELS = {'P': {'CIP': [0.25, 0.5, 1, 2], 'SXT': [0.5, 1, 2, 4]}}
CONTEXT = {'version': '3.1.0', 'date': '2026-12-09', 'readings': None, 'panels': None, 'confidence': .025,
           'design_effect': 1, 'iid': True, 'by_names': [], 'reader': {'unit_column': None}}


def table(tmp_path, text, name='lab.csv'):
    path = tmp_path / name
    path.write_text(text, encoding='utf-8', newline='')
    return path


def cells(tmp_path, text, panels=PANELS, **options):
    return analyse_table(table(tmp_path, text), panels, iid=True, **options)['cells']


def test_each_unreadable_reading_is_named_with_its_row_column_and_what_to_do(tmp_path):
    text = 'species,drug,panel,MIC\n' + ''.join(f'E,CIP,P,{r}\n' for r in (
        '"1,024"', '2024-01-02', '1e9', '0.5/0', 'abc', '1', '>2')) + 'E,CIP,P,' + 'x' * 70 + '\n'
    (cell,) = cells(tmp_path, text)
    assert cell['reason'] == 'UNPARSEABLE_READING:6'   # the reason of 3.0.0, unchanged
    rows = [(p['row'], p['column'], p['reading'], p['code']) for p in cell['problems']]
    assert rows == [(2, 'MIC', '1,024', 'UNPARSEABLE_READING'), (3, 'MIC', '2024-01-02', 'UNPARSEABLE_READING'),
                    (4, 'MIC', '1e9', 'UNPARSEABLE_READING'), (5, 'MIC', '0.5/0', 'UNPARSEABLE_READING'),
                    (6, 'MIC', 'abc', 'UNPARSEABLE_READING'), (9, 'MIC', 'x' * 70, 'UNPARSEABLE_READING')]
    words = [p['message'] for p in cell['problems']]
    assert words[0] == ('Row 2, column MIC: "1,024" can be read as a thousand or as a decimal (1,024 or 1.024). Write '
                        'decimals with a point or a comma and no thousands separator.')
    assert 'looks like a date' in words[1] and 'Format the column as text' in words[1]
    assert 'is outside the concentrations Panel-MIC reads (0.000001 to 1,000,000\u00a0mg/L)' in words[2]
    assert 'second number after the slash that is not above 0' in words[3]
    assert words[4] == ('Row 6, column MIC: "abc" is not a reading. Write it as your laboratory system prints it, for '
                        'example 0.5, <=0.25 or >16, or leave the cell empty (or write NT) if there is no reading.')
    assert f'"{"x" * 60}..."' in words[5]


def test_readings_not_on_the_panel_with_and_without_a_panel_name(tmp_path):
    (cell,) = cells(tmp_path, 'species,drug,panel,mic\nE,CIP,P,3\nE,CIP,P,1\n')
    assert cell['reason'] == 'READING_NOT_ON_PANEL:1'
    assert cell['problems'][0]['message'] == (
        'Row 2, column mic: the reading "3" is not a concentration tested for CIP on panel P (0.25, 0.5, 1 and '
        '2\u00a0mg/L). This panel stops at 2\u00a0mg/L: if the isolate grew in every well, the reading is >2\u00a0mg/L. '
        'Check the plate layout; the tested concentrations come from the layout, never from the readings.')
    (cell,) = cells(tmp_path, 'species,drug,mic\nE,CIP,0.1\nE,CIP,1.5\n', panels={'': {'CIP': [1, 2]}})
    below, between = (p['message'] for p in cell['problems'])
    assert below == ('Row 2, column mic: the reading "0.1" is not a concentration tested for CIP on the panel (1 and '
                     '2\u00a0mg/L). The lowest concentration tested is 1\u00a0mg/L: if no well showed growth, the '
                     'reading is ≤1. If this plate also tested 0.1\u00a0mg/L, add 0.1 to the tested concentrations of '
                     'CIP on the panel.')
    assert between.endswith('(1 and 2\u00a0mg/L): 1.5\u00a0mg/L lies between two tested concentrations. Check the reading '
                            'against the plate, and the tested concentrations declared for CIP on the panel.')


def test_second_components_lacking_inconsistent_or_unreadable(tmp_path):
    (cell,) = cells(tmp_path, 'species,drug,panel,mic\nE,SXT,P,1/19\nE,SXT,P,2\n')
    assert cell['reason'] == 'INCONSISTENT_OR_MISSING_SECOND_COMPONENT:1'
    assert [(p['row'], p['reading']) for p in cell['problems']] == [(3, '2')]
    assert 'has no second number after a slash' in cell['problems'][0]['message']
    (cell,) = cells(tmp_path, 'species,drug,panel,mic\nE,SXT,P,1/19\nE,SXT,P,2/190\n')
    assert [(p['row'], p['message']) for p in cell['problems']] == [
        (None, shared.PROBLEM_MESSAGES['INCONSISTENT_OR_MISSING_SECOND_COMPONENT.group'])]
    (cell,) = cells(tmp_path, 'species,drug,panel,mic\nE,SXT,P,1/19\nE,SXT,P,abc\nE,SXT,P,2/38\n')
    assert cell['reason'] == 'INCONSISTENT_OR_MISSING_SECOND_COMPONENT:1, UNPARSEABLE_READING:1'
    assert [(p['row'], p['code']) for p in cell['problems']] == [(3, 'UNPARSEABLE_READING'),
                                                                (None, 'INCONSISTENT_OR_MISSING_SECOND_COMPONENT')]
    assert cell['problems'][1]['message'] == shared.PROBLEM_MESSAGES['INCONSISTENT_OR_MISSING_SECOND_COMPONENT.unread']


def test_declared_panels_that_cannot_be_used(tmp_path):
    text = 'species,drug,panel,mic\nE,CIP,P,1\n'
    for grid, reason, start in [([], 'concentrations must be nonempty, strictly increasing and distinct',
                                 'No tested concentrations are declared for CIP on panel P. Fill them in'),
                                ([2, 1], 'concentrations must be nonempty, strictly increasing and distinct',
                                 'The concentrations declared for CIP on panel P (2 and 1\u00a0mg/L) cannot be used: '
                                 'they must lie between'),
                                ('12', 'concentration must be a finite real number',
                                 'The concentrations declared for CIP on panel P (12\u00a0mg/L) cannot be used'),
                                ([1, 1.05, 2], 'INVALID_DECLARED_PANEL',
                                 'The concentrations declared for CIP on panel P (1, 1.05 and 2\u00a0mg/L) cannot be '
                                 'used: they must lie between 0.000001 and 1,000,000\u00a0mg/L')]:
        (cell,) = cells(tmp_path, text, panels={'P': {'CIP': grid}})
        assert cell['reason'] == reason and cell['problems'][0]['message'].startswith(start), cell['problems']
        assert (cell['problems'][0]['code'], cell['problems'][0]['row']) == ('INVALID_DECLARED_PANEL', None)


def test_panels_and_drugs_that_are_not_declared(tmp_path):
    text = 'species,drug,panel,mic\nE,CIP,Q,1\nE,AMP,P,1\n'
    q, amp = cells(tmp_path, text)
    assert q['reason'] == amp['reason'] == 'PANEL_NOT_DECLARED'
    assert q['problems'][0]['message'].startswith('Panel "Q" is not declared (declared: "P"). Add the concentrations')
    assert amp['problems'][0]['message'].startswith('AMP is not declared for panel "P" (declared for it: "CIP", "SXT").')
    (cell,) = cells(tmp_path, 'species,drug,mic\nE,CIP,1\n')
    assert cell['problems'][0]['message'].startswith('The readings have no panel column') and '"P"' in cell['problems'][0]['message']
    assert messages.panel_not_declared('Q', 'CIP', {}).startswith('Panel "Q" is not declared (declared: none).')
    assert '(declared for it: none)' in messages.panel_not_declared('P', 'CIP', {'P': []})


def test_rows_are_counted_as_the_spreadsheet_shows_them(tmp_path):
    """Header row 1; a blank row counts; a quoted cell with a line break is one row."""
    text = 'species,drug,panel,mic,year\r\nE,CIP,P,1,2020\r\n\r\n"E",CIP,P,abc,2020\r\n"E\r\ncoli",CIP,P,1,\r\nE,CIP,P,2,2020\r\n'
    found = cells(tmp_path, text, group_by=['year'])
    by_reason = {c['reason']: c for c in found}
    assert [p['row'] for p in by_reason['UNPARSEABLE_READING:1']['problems']] == [4]
    stratum = by_reason['MISSING_STRATUM']['problems']
    assert [(p['row'], p['column'], p['code']) for p in stratum] == [(5, 'year', 'MISSING_STRATUM')]
    assert stratum[0]['message'] == ('Row 5: column "year" is empty. Fill it in or delete the row; every row needs a '
                                     'value in each grouping column.')


def test_missing_names_units_and_readings(tmp_path):
    text = 'species,drug,panel,isolate,mic\n,CIP,P,i1,1\nE,,P,i2,1\nE,CIP,P,,1\nE,CIP,P,i3,NA\n'
    found = analyse_table(table(tmp_path, text), PANELS, unit_column='isolate', iid=True)['cells']
    species, drug, unit = found
    assert species['reason'] == drug['reason'] == 'MISSING_SPECIES_OR_DRUG'
    assert species['problems'][0]['message'].startswith('Row 2: column "species" is empty.')
    assert (drug['problems'][0]['row'], drug['problems'][0]['column']) == (3, 'drug')
    assert unit['reason'] == 'MISSING_UNIT:1'
    assert unit['problems'][0]['message'].startswith('Row 4, column isolate: the isolate column is empty, so the row')
    (cell,) = cells(tmp_path, 'species,drug,panel,mic\nE,CIP,P,NA\nE,CIP,P,\n')
    assert cell['reason'] == 'NO_READINGS' and cell['problems'][0]['message'].startswith(
        'This group has no readings: all 2 of its rows are empty or marked as missing.')


def test_two_empty_columns_are_named_together():
    assert messages.missing_species_or_drug(7, ['species', 'drug']).startswith(
        'Row 7: column "species" and "drug" are empty.')
    assert messages.missing_stratum(None, ['a', 'b', 'c']).startswith('column "a", "b" and "c" are empty.')


# ---------------------------------------------------------------- the panel table

@pytest.mark.parametrize('text,values', [('0,25 0,5 1', [0.25, 0.5, 1]), ('1;2;4 mg/L', [1, 2, 4]), ('', []),
                                         ('0.5, 1, 2', [0.5, 1, 2]), ('1e-3; 2E-3', [0.001, 0.002]),
                                         ('4 8　16', [4, 8, 16]), ('2 µg/mL; 4 μg/ml; 8 mcg/ml', [2, 4, 8])])
def test_concentrations_are_read_as_written(text, values):
    got = panel_table.parse_concentrations(text)
    assert got == values and all(type(v) is float for v in got)   # a cell has no number type: "4" is 4.0, as in JSON


def test_a_panel_table_and_the_json_panel_file_give_the_same_panel_hash(tmp_path):
    """The concentrations of a panel table are floats, as in the JSON panel files of the examples, so the same panels
    give the same panel_map_sha256 whether they are declared as a table or as JSON."""
    examples = Path(panel_table.__file__).parent / 'examples' / 'lab'
    declared = json.loads((examples / 'narms_batch_demo_panels.json').read_text(encoding='utf-8'))
    tsv = tmp_path / 'p.tsv'
    tsv.write_text('panel\tdrug\tconcentrations\n' + ''.join(
        f'{panel}\t{drug}\t{" ".join(format(x, "g") for x in values)}\n'
        for panel, drugs in declared.items() for drug, values in drugs.items()), encoding='utf-8')
    for path in (examples / 'narms_batch_demo_panels.csv', tsv):
        assert json.dumps(panel_table.read_panel_table(path), sort_keys=True) == json.dumps(declared, sort_keys=True)
    lab = examples / 'narms_batch_demo.csv'
    hashes = {analyse_table(lab, p, iid=True)['input']['panel_map_sha256']
              for p in (declared, panel_table.read_panel_table(examples / 'narms_batch_demo_panels.csv'))}
    assert len(hashes) == 1


@pytest.mark.parametrize('text,message', [
    ('4,8,16', '"4,8,16" cannot be split into concentrations'), ('1,024', '"1,024" cannot be split'),
    ('2.048', '"2.048" cannot be split'), ('1,5x', '"1,5x" cannot be split'), ('abc', '"abc" is not a concentration'),
    ('0.5 -1', '"-1" is not a concentration')])
def test_concentrations_that_cannot_be_read(text, message):
    with pytest.raises(panel_table.ConcentrationError) as exc:
        panel_table.parse_concentrations(text)
    key = 'concentration_not_number' if 'is not' in message else 'concentration_unsplittable'
    assert (exc.value.key, f'"{exc.value.token}"') == (key, message.split(' ')[0])


@pytest.mark.parametrize('text,message', [
    ('panel,drug\nP,CIP\n', ': a panel table needs the columns panel, drug and concentrations (mg/L); found: panel, drug.'),
    ('drug,antibiotic,concentrations\nCIP,CIP,1\n', ': the columns drug, antibiotic all name the drug.'),
    ('panel,drug,concentrations\nP,,1 2\n', ', row 2: the drug is empty. Name the drug or delete the row.'),
    ('panel,drug,concentrations\nP,CIP,1 abc\n', ', row 2 (panel P, drug CIP): "abc" is not a concentration.'),
    ('panel,drug,concentrations\nP,CIP,"1 4,8,16"\n', ', row 2 (panel P, drug CIP): "4,8,16" cannot be split into'),
    ('panel,drug,concentrations\nP,CIP,1\np ,cip,2\n', ': rows 2 and 3 both declare panel p, drug cip.'),
    ('panel,drug,concentrations\n', ': the panel table has no rows. Give one row for each panel and drug.'),
    (',,\n', ': a panel table needs the columns panel, drug and concentrations (mg/L); found: none.'),
    ('Panels of the plates\npanel,drug,concentrations\nP,CIP,"1,5 3"\n', None),
])
def test_panel_tables_that_cannot_be_used(tmp_path, text, message):
    path = table(tmp_path, text, 'panels.csv')
    if message is None:
        assert panel_table.read_panel_table(path) == {'P': {'CIP': [1.5, 3]}}
        return
    with pytest.raises(PanelMICError) as exc:
        panel_table.read_panel_table(path)
    assert str(exc.value).startswith(f'{path}{message}'), str(exc.value)


def test_panel_table_files_that_cannot_be_read(tmp_path):
    with pytest.raises(PanelMICError, match='file not found'):
        panel_table.read_panel_table(tmp_path / 'absent.csv')
    with pytest.raises(PanelMICError, match='absent.xlsx: file not found'):
        panel_table.read_panel_table(tmp_path / 'absent.xlsx')
    latin = tmp_path / 'latin.csv'
    latin.write_bytes('drug,concentrations\nCIP\xe9,1\n'.encode('latin-1'))
    with pytest.raises(PanelMICError, match='not UTF-8 text'):
        panel_table.read_panel_table(latin)
    broken = tmp_path / 'broken.xlsx'
    broken.write_bytes(b'not a workbook')
    with pytest.raises(PanelMICError, match=re.escape(f'{broken} is not an Excel workbook (.xlsx).')):
        panel_table.read_panel_table(broken)


def test_panel_table_workbook_sheets(tmp_path):
    openpyxl = pytest.importorskip('openpyxl')
    book = openpyxl.Workbook()
    book.active.title = 'notes'
    book.active.append(['nothing here'])
    sheet = book.create_sheet('PANELS')
    sheet.append(['plate', 'antimicrobial', 'tested concentrations (mg/L)'])
    sheet.append(['P', 'CIP', '0.25; 0.5; 1'])
    book.save(tmp_path / 'p.xlsx')
    assert panel_table.read_panel_table(tmp_path / 'p.xlsx') == {'P': {'CIP': [0.25, 0.5, 1.0]}}
    first = openpyxl.Workbook()
    first.active.append(['drug', 'concentrations'])
    first.active.append(['CIP', 4])
    first.save(tmp_path / 'q.xlsx')
    assert json.dumps(panel_table.read_panel_table(tmp_path / 'q.xlsx')) == '{"": {"CIP": [4.0]}}'


def test_panel_table_without_openpyxl(tmp_path, monkeypatch):
    openpyxl = pytest.importorskip('openpyxl')
    book = openpyxl.Workbook()
    book.active.append(['drug', 'concentrations'])
    book.save(tmp_path / 'p.xlsx')
    monkeypatch.setitem(sys.modules, 'openpyxl', None)
    with pytest.raises(PanelMICError, match='reading or writing .xlsx needs openpyxl'):
        panel_table.read_panel_table(tmp_path / 'p.xlsx')


def test_template_rows_join_names_that_differ_only_in_case(tmp_path):
    from panel_mic.table_input import read_long_table
    path = table(tmp_path, 'species,drug,panel,mic\nE,CIP,P,1\nF,cip,p ,2\nE,CIP,P,NA\nE,AMP,P,1\n')
    assert panel_table.template_rows(read_long_table(path)) == [('P', 'CIP', 2), ('P', 'AMP', 1)]


def test_template_workbook_keeps_a_name_that_looks_like_a_formula(tmp_path):
    openpyxl = pytest.importorskip('openpyxl')
    (tmp_path / 't.xlsx').write_bytes(panel_table.template_bytes([('=P', '+CIP', 3)], 'xlsx'))
    sheet = openpyxl.load_workbook(tmp_path / 't.xlsx')['Panels']
    assert [c.value for c in sheet[2]][:4] == ['=P', '+CIP', None, 3] and sheet['A2'].data_type == 's'
    assert sheet.column_dimensions['E'].width == shared.PANEL_TEMPLATE['widths'][4]


# ---------------------------------------------------------------- tables that cannot be read

def test_file_errors_name_the_file(tmp_path):
    folder = tmp_path / 'folder.csv'
    folder.mkdir()
    with pytest.raises(ValidationError) as exc:
        analyse_table(folder, PANELS)
    # Windows refuses to open a folder (PermissionError); POSIX systems open it and refuse to read it (IsADirectoryError)
    want = f'{folder} cannot be opened: permission denied.' if os.name == 'nt' else f'{folder} cannot be read ('
    assert str(exc.value).startswith(want)
    if hasattr(os, 'geteuid') and os.geteuid() != 0:
        locked = table(tmp_path, 'species,drug,panel,mic\n', 'locked.csv')
        locked.chmod(0)
        try:
            with pytest.raises(ValidationError, match='cannot be opened: permission denied'):
                analyse_table(locked, PANELS)
        finally:
            locked.chmod(0o600)


def test_wide_tables_do_not_look_for_the_column_of_readings(tmp_path):
    """3.0.0 read a wide table whose drug columns happen to have names of readings columns; so does 3.1.0."""
    path = table(tmp_path, 'species,panel,result,mic_value\nE,P,1,2\n')
    found = analyse_table(path, {'P': {'result': [1, 2], 'mic_value': [1, 2]}}, wide=True,
                          drug_columns=['result', 'mic_value'], iid=True)['cells']
    assert [(c['drug'], c['status']) for c in found] == [('result', 'ANALYSED'), ('mic_value', 'ANALYSED')]


# ---------------------------------------------------------------- the command line

def test_the_3_0_0_table_function_and_one_line_errors(tmp_path, capsys, monkeypatch):
    path = table(tmp_path, 'species,drug,panel,mic\nE,CIP,P,1\n')
    result = analyse_table(path, PANELS, iid=True)
    assert cli._table(result) == outputs.table_text(result, '\t') and cli._table(result).endswith('\r\n')

    def broken(*args):
        raise ValueError('first line\nsecond line')
    monkeypatch.setattr(cli, '_analyse', broken)
    with pytest.raises(SystemExit) as exc:
        cli.main(['analyse', str(path)])
    assert exc.value.code == 2 and capsys.readouterr().err == 'Panel-MIC: first line second line\n'


def test_source_date_epoch_that_is_not_a_date(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv('SOURCE_DATE_EPOCH', 'yesterday')
    path = tmp_path / 'r.json'
    path.write_text(json.dumps({'reference': {'thresholds': [1], 'counts': [36, 0], 'iid': True}}), encoding='utf-8')
    with pytest.raises(SystemExit) as exc:
        cli.main(['analyse', str(path)])
    assert exc.value.code == 2 and capsys.readouterr().err == (
        'Panel-MIC: the environment variable SOURCE_DATE_EPOCH is "yesterday", not a date as seconds since 1970-01-01; '
        'correct it or remove it.\n')


@pytest.mark.parametrize('name', ['t.xls', 't.XLSM'])
def test_template_refuses_old_excel_outputs(tmp_path, capsys, name):
    path = table(tmp_path, 'species,drug,panel,mic\nE,CIP,P,1\n')
    with pytest.raises(SystemExit) as exc:
        cli.main(['template', str(path), '--output', str(tmp_path / name)])
    suffix = Path(name).suffix.lower()
    assert exc.value.code == 2 and capsys.readouterr().err == (
        f'Panel-MIC: --output cannot write {suffix} files. Use .xlsx for a workbook, .csv or .tsv for text.\n')
    assert not (tmp_path / name).exists()


@pytest.mark.parametrize('text,value', [('9e-1', 0.9), ('+0.9', 0.9), ('0.90', 0.9), ('1e-1', 0.1), ('0.5%', 0.005)])
def test_percentiles_that_3_0_0_read_as_numbers(text, value):
    assert cli.percentile_value(text) == value


# ---------------------------------------------------------------- the workbook without a panel file or problems

def test_workbook_of_a_result_without_panel_file_or_problems(tmp_path):
    openpyxl = pytest.importorskip('openpyxl')
    path = table(tmp_path, 'species,drug,panel,mic\nE,CIP,P,1\n')
    result = analyse_table(path, PANELS, iid=True)
    model = build_report(result, CONTEXT)
    (tmp_path / 'r.xlsx').write_bytes(outputs.xlsx_bytes(result, model, CONTEXT))
    book = openpyxl.load_workbook(tmp_path / 'r.xlsx')
    about = book['About']
    assert about['A3'].value == 'Readings file' and about['B3'].value is None and about['B1'].value == model['title']
    problems = book['Problems']
    assert problems.max_row == 1 and problems.auto_filter.ref is None and problems.freeze_panes == 'A2'


def test_workbook_numbers_are_the_exact_doubles_and_empty_texts_are_no_cells(tmp_path):
    """p_above and p_inside are stored with the digits of Python's repr (openpyxl alone writes 16 significant digits,
    which do not always give the double back); a whole number is written without ".0"; an empty text (the panel of a
    table without a panel column) writes no cell, as the page's workbook."""
    import zipfile
    openpyxl = pytest.importorskip('openpyxl')
    assert [outputs.number_text(x) for x in (1.3468405876384052e-22, 0.21463876394293757, 32.0, 1e+16, 5e-324, 0.9)] == [
        '1.3468405876384052e-22', '0.21463876394293757', '32', '1e+16', '5e-324', '0.9']
    examples = Path(panel_table.__file__).parent / 'examples' / 'lab'
    panels = json.loads((examples / 'narms_batch_demo_panels.json').read_text(encoding='utf-8'))
    path = examples / 'narms_batch_demo.csv'
    result = analyse_table(path, panels, iid=True)
    model = build_report(result, CONTEXT)
    (tmp_path / 'r.xlsx').write_bytes(outputs.xlsx_bytes(result, model, CONTEXT))
    book = openpyxl.load_workbook(tmp_path / 'r.xlsx')
    rows = list(book['Results'].values)
    columns = rows[0]
    for row, expected in zip(rows[1:], outputs.result_rows(result)):
        for key in ('p_above', 'p_inside', 'p', 'threshold'):
            value = row[columns.index(key)]
            assert value == expected[key], (key, value, expected[key])   # the same double (a whole one reads as int)
    xml = zipfile.ZipFile(tmp_path / 'r.xlsx').read('xl/worksheets/sheet3.xml').decode()
    assert '<v>1.3468405876384052e-22</v>' in xml and '1.346840587638405e-22<' not in xml
    nopanel = table(tmp_path, 'species,drug,mic\nE,CIP,1\nE,CIP,2\n')
    result = analyse_table(nopanel, {'': PANELS['P']}, iid=True)
    (tmp_path / 'n.xlsx').write_bytes(outputs.xlsx_bytes(result, build_report(result, CONTEXT), CONTEXT))
    book = openpyxl.load_workbook(tmp_path / 'n.xlsx')
    for name in ('Report', 'Results'):
        sheet = book[name]
        header = [c.value for c in sheet[1]]
        panel = sheet.cell(row=2, column=header.index('Panel' if name == 'Report' else 'panel') + 1)
        assert panel.value is None and panel.data_type == 'n', name   # no cell, not an empty text cell
        assert not any(c.data_type == 's' and c.value in ('', None) for r in sheet.iter_rows() for c in r), name


def test_output_to_a_stream_that_cannot_be_reconfigured(tmp_path):
    import contextlib
    import io
    path = tmp_path / 'r.json'
    path.write_text(json.dumps({'reference': {'thresholds': [1], 'counts': [36, 0], 'iid': True}}), encoding='utf-8')
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        assert cli.main(['analyse', str(path), '--json', '--percentile', '0.9']) == 0
    assert [r['decision'] for r in json.loads(out.getvalue())] == ['within the panel']


def test_lost_signs_and_rows_merged_by_the_report(tmp_path):
    from panel_mic.report import _entries
    (cell,) = cells(tmp_path, 'species,drug,panel,mic\nE,CIP,P,?4\nE,CIP,P,1\n')
    assert cell['problems'][0]['message'] == ('Row 2, column mic: the reading "?4" has lost its ≤ or ≥ sign, probably '
                                              'because the file was saved as plain CSV. Save it as CSV UTF-8 and run '
                                              'again.')
    found = analyse_table(table(tmp_path, 'species,drug,panel,mic\n,CIP,P,1\n,CIP,P,2\n,CIP,P,1\n'), PANELS,
                          iid=True)['cells']
    assert _entries(found[0]['problems']) == ['Rows 2, 3 and 4: column "species" is empty. Fill it in or delete the '
                                              'row; every reading needs its species and its drug.']


def test_template_leaves_out_rows_without_a_drug(tmp_path):
    from panel_mic.table_input import read_long_table
    path = table(tmp_path, 'species,drug,panel,mic\nE,,P,1\nE,CIP,P,2\n')
    assert panel_table.template_rows(read_long_table(path)) == [('P', 'CIP', 1)]
