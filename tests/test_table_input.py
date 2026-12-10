"""Laboratory tables: formats, grouping and the named refusals of panel-mic analyse."""
import json

import pytest

from panel_mic.cli import main

PANELS = {'EU': {'CIP': [0.12, 0.25, 0.5, 1, 2, 4, 8, 16], 'ERY': [1, 2, 4, 8, 16, 32, 64, 128]}}


def run(tmp_path, capsys, name, content, *options):
    path = tmp_path/name
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content, encoding='utf-8')
    panels = tmp_path/'panels.json'
    panels.write_text(json.dumps(PANELS))
    try:
        code = main(['analyse', str(path), '--panels', str(panels), *options])
    except SystemExit as exc:
        code = exc.code
    out = capsys.readouterr()
    return code, out.out, out.err


def test_wide_table_with_strata(tmp_path, capsys):
    rows = ''.join(f'C. coli,EU,{["0.5", ">16", "2", "NA"][i % 4]},{["1", "2", ">128"][i % 3]},{2021 + i % 2}\n' for i in range(50))
    code, out, _ = run(tmp_path, capsys, 'wide.csv', 'species,panel,CIP,ERY,year\n'+rows,
                       '--wide', '--drug-column', 'CIP', '--drug-column', 'ERY', '--iid', '--by', 'year', '--json')
    cells = json.loads(out)['cells']
    assert code == 0 and len(cells) == 4
    assert {(c['drug'], c['strata']['year'], c['n'], c['missing_readings']) for c in cells} == {
        ('CIP', '2021', 25, 0), ('CIP', '2022', 13, 12), ('ERY', '2021', 25, 0), ('ERY', '2022', 25, 0)}


def test_semicolon_and_decimal_comma(tmp_path, capsys):
    rows = ''.join(f'E. coli;CIP;EU;{v}\n' for v in ['0,25', '0,5', '1', '>16', '16']*10)
    code, out, _ = run(tmp_path, capsys, 'semi.csv', 'species;drug;panel;mic\n'+rows, '--iid', '--percentile', '.9', '--json')
    cell = json.loads(out)['cells'][0]
    assert code == 0 and cell['n'] == 50
    c = cell['results'][0]
    assert (c['A'], c['M'], c['possible'], c['decision']) == (10, 0, 10, 'above the panel')


def test_excel_sheets(tmp_path, capsys):
    openpyxl = pytest.importorskip('openpyxl')
    book = openpyxl.Workbook()
    first = book.active
    first.title = 'first'
    first.append(['species', 'drug', 'panel', 'mic'])
    for v in ['0.5', '1', '>16', '16', '<=0.12']*12:
        first.append(['E. coli', 'CIP', 'EU', v])
    second = book.create_sheet('second')
    second.append(['species', 'drug', 'panel', 'mic'])
    for v in ['1', '2']*20:
        second.append(['E. coli', 'ERY', 'EU', v])
    book.save(tmp_path/'lab.xlsx')
    panels = tmp_path/'panels.json'
    panels.write_text(json.dumps(PANELS))
    assert main(['analyse', str(tmp_path/'lab.xlsx'), '--panels', str(panels), '--iid', '--sheet', 'second', '--json']) == 0
    cell = json.loads(capsys.readouterr().out)['cells'][0]
    assert (cell['drug'], cell['n'], cell['status']) == ('ERY', 40, 'ANALYSED')
    with pytest.raises(SystemExit) as exc:
        main(['analyse', str(tmp_path/'lab.xlsx'), '--panels', str(panels), '--iid', '--sheet', 'nosuch'])
    assert exc.value.code == 2 and 'has no sheet "nosuch" (sheets: first, second).' in capsys.readouterr().err


@pytest.mark.parametrize('name,content,options,message', [
    ('offpanel.csv', 'species,drug,panel,mic\nC. jejuni,CIP,EU,3\n'+'C. jejuni,CIP,EU,1\n'*40, ('--iid', '--json'), 'READING_NOT_ON_PANEL:1'),
    ('undeclared.csv', 'species,drug,panel,mic\n'+'C. jejuni,TET,EU,1\n'*40, ('--iid', '--json'), 'PANEL_NOT_DECLARED'),
    ('combo.csv', 'species,drug,panel,mic\n'+''.join(f'E. coli,CIP,EU,{v}/4\n' for v in ['0.5', '1', '2', '16']*10)+'E. coli,CIP,EU,1/8\n',
     ('--iid', '--json'), 'INCONSISTENT_OR_MISSING_SECOND_COMPONENT:1'),
])
def test_refused_cohorts_stay_in_the_output(tmp_path, capsys, name, content, options, message):
    code, out, _ = run(tmp_path, capsys, name, content, *options)
    result = json.loads(out)
    assert code == 2 and result['cohorts_invalid'] == 1
    assert result['cells'][0]['status'] == 'REFUSED' and result['cells'][0]['reason'] == message


@pytest.mark.parametrize('name,content,options,message', [
    ('unit.csv', 'species,drug,panel,mic,mic_unit\n'+'C. jejuni,CIP,EU,1,mm\n'*40, ('--iid',), ', row 2: the MIC unit in column mic_unit is missing or is not mg/L or µg/mL.'),
    ('cols.csv', 'species,panel,mic\nC. jejuni,EU,1\n', ('--iid',), 'has no column for the drug (columns found: species, panel, mic). Accepted names: drug: drug, antimicrobial'),
    ('latin1.csv', 'species,drug,panel,mic\nE. coli\xe9,CIP,EU,1\n'.encode('latin-1'), ('--iid',), 'is not UTF-8 text. In Excel use Save As'),
    ('dup.csv', 'species,drug,antimicrobial,panel,mic\nE. coli,CIP,CIP,EU,1\n', ('--iid',), 'all name the drug'),
    ('by.csv', 'species,drug,panel,mic,year\nE. coli,CIP,EU,1,2020\n', ('--iid', '--by', 'nosuch'), '--by nosuch: '),
    ('unitcol.csv', 'species,drug,panel,mic\nE. coli,CIP,EU,1\n', ('--iid', '--unit-column', 'farm'), '--isolate-column farm: '),
    ('twice.csv', 'species,drug,panel,mic,year\nE. coli,CIP,EU,1,2020\n', ('--by', 'year', '--by', 'YEAR'), 'duplicate grouping columns'),
    ('wide.csv', 'species,panel,CIP\nE. coli,EU,1\n', ('--wide',), '--wide requires explicit --drug-column'),
    ('long.csv', 'species,drug,panel,mic\nE. coli,CIP,EU,1\n', ('--drug-column', 'CIP'), '--drug-column requires --wide'),
])
def test_table_refusals_are_named(tmp_path, capsys, name, content, options, message):
    code, _, err = run(tmp_path, capsys, name, content, *options)
    assert code == 2 and message in err and 'Traceback' not in err
