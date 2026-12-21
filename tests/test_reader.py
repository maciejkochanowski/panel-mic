"""The reader of delimited text and workbooks: records, the separator of the row of column names,
quoted fields, title rows above the column names, the columns of each role, the hint for a table that is wide, the
whole sheet of a workbook whatever size it declares, and the rows set aside (notes)."""
import re
import runpy
import sys

import pytest

from panel_mic import cli, tabular, table_input as ti
from panel_mic.errors import TableValidationError


def write(tmp_path, name, text):
    path = tmp_path / name
    path.write_text(text, encoding='utf-8', newline='')
    return path


def test_records_and_fields():
    assert tabular.records('a,b\r\nc,"d\ne"\rf', 'x') == ['a,b', 'c,"d\ne"', 'f']
    assert tabular.records('', 'x') == [] and tabular.records('a\n\nb\n', 'x') == ['a', '', 'b']
    assert tabular.split('"a ""q"" b",c', ',', 1, 'x') == ['a "q" b', 'c']
    assert tabular.split('"a" ,b, "c"', ',', 1, 'x') == ['a', 'b', 'c']
    assert tabular.split('x"y,z"w,v', ',', 1, 'x') == ['x"y,z"w', 'v']
    assert tabular.split('a,', ',', 1, 'x') == ['a', '']
    assert [tabular.separator(r) for r in ('a\tb;c', 'a;b,c', 'a,b', '"a;b",c', 'ab')] == ['\t', ';', ',', ',', ',']
    with pytest.raises(TableValidationError, match=r'^x, row 3: a double quote is not closed'):
        tabular.records('a\nb\n"c\n', 'x')


def test_title_rows_above_the_column_names(tmp_path):
    path = write(tmp_path, 't.csv', 'Export of 9 December;;\n\nSpecies;Drug;MIC (mg/L)\nE;CIP;0,5\nE;CIP;\n')
    info = {}
    cells = ti.read_long_table(path, info=info)
    cell = cells[('E', 'CIP', '')]
    assert cell.readings == ['0,5'] and cell.reading_rows == [4] and cell.notes == [
        {'kind': 'missing', 'row': 5, 'isolate': None, 'kept_row': None, 'kept_missing': False, 'reading': None,
         'time': None, 'kept_time': None, 'message': 'Row 5: no reading, not counted in n.'}]
    assert (info['header'], info['title_rows'], info['separator'], info['rows']) == (3, 2, ';', 2)
    assert info['columns'] == {'species': 'Species', 'drug': 'Drug', 'mic': 'MIC (mg/L)'} and info['unused'] == []
    late = write(tmp_path, 'late.csv', 'x\n' * 20 + 'species,drug,mic\nE,CIP,1\n')
    with pytest.raises(TableValidationError, match='none of the first 20 rows names the columns'):
        ti.read_long_table(late)


def test_mic_headers_with_units(tmp_path):
    for header in ('MIC (µg/mL)', 'MIC mg/L', 'mic_mg_l', 'MIC [mcg ml]', 'Result', 'MIC value', 'mic result (mg/l)',
                   '"MIC, mg/L"', 'MIC: mg/L', '"MIC; µg/mL"', '"MIC value, mg/L"'):
        path = write(tmp_path, 'h.csv', f'species,drug,{header}\nE,CIP,1\n')
        assert ti.read_long_table(path)[('E', 'CIP', '')].readings == ['1'], header
    tab = write(tmp_path, 'tab.csv', 'Species\tAntibiotic\tPlate\tMIC, mg/L\nE\tCIP\tP\t0,5\n')
    info = {}
    assert ti.read_long_table(tab, info=info)[('E', 'CIP', 'P')].readings == ['0,5']
    assert (info['separator'], info['columns']['mic']) == ('\t', 'MIC, mg/L')
    assert ti.normalise_mic_header('MIC, mg/L') == 'mic' and ti.normalise_mic_header('MIC, comment') == 'mic comment'
    both = write(tmp_path, 'b.csv', 'species,drug,mic,result\nE,CIP,1,2\n')
    assert ti.read_long_table(both)[('E', 'CIP', '')].readings == ['1']
    two = write(tmp_path, 'two.csv', 'species,drug,MIC mg/L,result\nE,CIP,1,2\n')
    with pytest.raises(TableValidationError, match=r'the columns MIC mg/L, result all name the MIC readings\. Keep one '
                                                   r'of them, or name the right one with --mic-column NAME\.$'):
        ti.read_long_table(two)


def test_the_options_of_the_columns(tmp_path):
    path = write(tmp_path, 'c.csv', 'a,b,c\nE,CIP,1\n')
    cells = ti.read_long_table(path, columns={'species': 'A', 'drug': 'b', 'mic': 'C'})
    assert cells[('E', 'CIP', '')].readings == ['1']
    with pytest.raises(TableValidationError, match=r'^--column colour=x: write ROLE=NAME'):
        ti.read_long_table(path, columns={'colour': 'x'})
    with pytest.raises(TableValidationError, match=r'^--column gives the role mic twice'):
        ti.read_long_table(path, columns={'mic': 'c'}, mic_column='b')
    assert list(ti.read_long_table(path, columns={'species': 'a', 'drug': 'b', 'mic': 'c'}, mic_column=' C')) == [
        ('E', 'CIP', '')]
    with pytest.raises(TableValidationError, match=r'^--mic-column is for a table with one reading per row'):
        ti.read_long_table(path, wide=True, mic_column='c')
    ignored = write(tmp_path, 'i.csv', 'species,drug,mic,panel\nE,CIP,1,P\n')
    assert list(ti.read_long_table(ignored, ignore_columns=['panel'], panel_name='Q')) == [('E', 'CIP', 'Q')]


def test_hint_for_tables_with_one_column_per_drug(tmp_path):
    names = [f'D{k}' for k in range(10)]
    path = write(tmp_path, 'w.csv', 'species,' + ','.join(names) + '\n' + ('E,' + ','.join(['8'] * 10) + '\n') * 250)
    with pytest.raises(TableValidationError) as exc:
        ti.read_long_table(path)
    assert 'the columns D0, D1, D2, D3, D4, D5, D6, D7 and 2 more each look like the readings of one drug' in str(exc.value)
    one = write(tmp_path, 'o.csv', 'species,drug,Ergebnis\nE,CIP,>8\nE,CIP,NA\n')
    with pytest.raises(TableValidationError, match=r'The column Ergebnis looks like the readings: name it with '
                                                   r'--mic-column Ergebnis\.$'):
        ti.read_long_table(one)
    none = write(tmp_path, 'n.csv', 'species,drug,note\nE,CIP,red\n')
    with pytest.raises(TableValidationError, match=r'has no column of MIC readings \(columns found: species, drug, '
                                                   r'note\)\. Accepted names: mic, mic value, mic result, result\.'):
        ti.read_long_table(none)


def test_whole_sheet_whatever_size_it_declares(tmp_path):
    openpyxl = pytest.importorskip('openpyxl')
    from openpyxl.styles import Font
    import zipfile
    wb = openpyxl.Workbook()
    ws = wb.active
    for row in (['species', 'drug', 'mic'], ['E', 'CIP', 1], ['E', 'CIP', 2], ['E', 'CIP', 4]):
        ws.append(row)
    ws['E2'].font = Font(bold=True)
    path = tmp_path / 'd.xlsx'
    wb.save(path)
    stale = tmp_path / 'stale.xlsx'
    with zipfile.ZipFile(path) as src, zipfile.ZipFile(stale, 'w') as dst:
        for item in src.infolist():
            data = src.read(item.filename)
            if item.filename == 'xl/worksheets/sheet1.xml':
                data = re.sub(rb'<dimension ref="[^"]*"\s*/>', b'<dimension ref="A1"/>', data)
            dst.writestr(item, data)
    for workbook in (path, stale):
        assert ti.read_long_table(workbook)[('E', 'CIP', '')].readings == ['1', '2', '4']


def test_the_command_line_module_runs_as_a_script(monkeypatch, capsys):
    monkeypatch.setattr(sys, 'argv', ['panel-mic', '--version'])
    sys.modules.pop('panel_mic.cli', None)
    with pytest.raises(SystemExit) as exc:
        runpy.run_module('panel_mic.cli', run_name='__main__')
    assert exc.value.code == 0 and capsys.readouterr().out == 'panel-mic 3.1.3\n'


def test_the_parser_reports_errors_in_the_words_of_the_command_line():
    with pytest.raises(cli._ArgumentProblem, match='^unknown option --x'):
        cli._parser().error('unrecognized arguments: --x')
