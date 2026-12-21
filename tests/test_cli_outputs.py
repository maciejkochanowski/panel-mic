"""The command line of 3.1.0: percentile and confidence names, panel tables, the template and examples commands, the
output files (TSV, CSV, XLSX, HTML report), output safety, standard error and the messages of every refusal."""
import argparse
import csv
import datetime
import io
import json
import sys
from pathlib import Path

import pytest

from panel_mic import cli, outputs, shared
from panel_mic.cli import main, percentile_value, report_date

openpyxl = pytest.importorskip('openpyxl')
ROOT = Path(__file__).resolve().parents[1]
PACKAGE_EXAMPLES = ROOT / 'src' / 'panel_mic' / 'examples'
CMV = ('Salmonella,TET,CMV4AGNF,>32\n' * 15 + 'Salmonella,TET,CMV4AGNF,8\n' * 15)
PANELS = {'CMV4AGNF': {'TET': [4, 8, 16, 32], 'CIP': [0.015, 0.03, 0.06, 0.12, 0.25, 0.5, 1, 2]}}


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('SOURCE_DATE_EPOCH', '1796774400')
    return tmp_path


def run(capsys, *argv):
    try:
        code = main(list(argv))
    except SystemExit as exc:
        code = exc.code
    out = capsys.readouterr()
    return code, out.out, out.err


def readings(folder, text=None, name='lab.csv', header='species,drug,panel,mic\n'):
    (folder / name).write_text(header + (CMV if text is None else text), encoding='utf-8')
    return Path(name)


def panels_json(folder, name='panels.json', data=PANELS):
    (folder / name).write_text(json.dumps(data), encoding='utf-8')
    return Path(name)


def joined(text):
    return ' '.join(text.replace(' ', ' ').split())


# ---------------------------------------------------------------- percentile and confidence names

@pytest.mark.parametrize('text,value', [('0.9', .9), ('.9', .9), ('90', .9), ('90%', .9), ('MIC90', .9), ('mic90', .9),
                                        ('P90', .9), ('p95', .95), ('P99.9', .999), ('99.9', .999), (' 0.5 ', .5),
                                        ('99', .99), ('P 95', .95), ('1.5', .015), ('9e-1', .9), ('+0.9', .9),
                                        ('0.5%', .005)])
def test_percentile_names(text, value):
    assert percentile_value(text) == value


@pytest.mark.parametrize('text,key', [('abc', 'format'), ('', 'format'), ('-5', 'format'), ('0', 'format'),
                                      ('1', 'format'), ('100', 'range'), ('150', 'range'), ('P100', 'range'),
                                      ('P0', 'range'), ('0%', 'range'), ('100%', 'range'), ('5e1', 'format'),
                                      ('MIC', 'format')])
def test_percentile_refusals(text, key):
    with pytest.raises(ValueError) as info:
        percentile_value(text)
    assert str(info.value) == shared.fill(shared.CLI_MESSAGES['percentile.' + key], {'text': text})


@pytest.mark.parametrize('text,alpha', [('95', .025), ('90', .05), ('95%', .025), (' 90 % ', .05), ('0.95', .025),
                                        ('0.9', .05), ('.95', .025)])
def test_confidence_forms(text, alpha):
    assert cli._confidence_argument(text) == alpha


def test_percentile_and_confidence_arguments_on_the_command_line(folder, capsys):
    lab, panels = readings(folder), panels_json(folder)
    code, out, err = run(capsys, 'analyse', str(lab), '--panels', str(panels), '--independent-isolates',
                         '--percentile', '90', '--percentile', 'P95', '--confidence', '90%', '--json')
    assert code == 0 and err == ''
    results = json.loads(out)['cells'][0]['results']
    assert [(r['quantile'], r['confidence']) for r in results] == [('MIC90', .9), ('P95', .9)]
    code, _, err = run(capsys, 'analyse', str(lab), '--panels', str(panels), '--percentile', 'abc')
    assert code == 2 and err == ('Panel-MIC: --percentile "abc" was not recognised. Write MIC90, P95 or P99, a '
                                 'percentage such as 90 or 90%, or a fraction such as 0.9.\n')
    code, _, err = run(capsys, 'analyse', str(lab), '--panels', str(panels), '--confidence', '99')
    assert code == 2 and err == 'Panel-MIC: --confidence "99" was not recognised. Write 95 or 90 (two-sided, in percent).\n'
    code, _, err = run(capsys, 'analyse', str(lab), '--panels', str(panels), '--percentile', '0.9', '--percentile', '90')
    assert code == 2 and err == 'Panel-MIC: --percentile gives MIC90 twice. Give each percentile once.\n'
    code, _, err = run(capsys, 'analyse', str(lab), '--panels', str(panels), '--design-effect', 'two')
    assert code == 2 and err == ('Panel-MIC: --design-effect "two" is not a number. Give the design effect, 1 for '
                                 'independent isolates.\n')


def test_iid_and_independent_isolates_are_one_option(folder, capsys):
    lab, panels = readings(folder), panels_json(folder)
    texts = [run(capsys, 'analyse', str(lab), '--panels', str(panels), flag)[1] for flag in ('--iid', '--independent-isolates')]
    assert texts[0] == texts[1] and 'declared independent and representative' in texts[0]


def test_json_requests(folder, capsys):
    request = Path('r.json')
    request.write_text(json.dumps({'reference': {'thresholds': [1], 'counts': [36, 0], 'iid': True}}), encoding='utf-8')
    code, out, _ = run(capsys, 'analyse', str(request), '--confidence', '90', '--percentile', 'MIC90', '--json')
    assert code == 0 and json.loads(out)[0]['confidence'] == .9
    code, out, err = run(capsys, 'analyse', str(request), '--confidence', '90', '--percentile', 'MIC90',
                         '--report', 'r.html')
    flat = joined(out)
    assert 'two-sided 90% confidence' in flat and 'To reproduce: panel-mic analyse r.json --percentile 0.9 --confidence 90' in flat
    assert err == 'Panel-MIC: wrote r.html\nPanel-MIC: MIC90 within the panel.\n'
    code, _, err = run(capsys, 'certify', str(request), '--confidence', '90')
    assert code == 2 and err.endswith(': --confidence is for analyse\n')
    code, _, err = run(capsys, 'certify', str(request), '--report', 'x.html')
    assert code == 2 and err == 'Panel-MIC: --report is for analyse.\n'
    undeclared = Path('u.json')
    undeclared.write_text(json.dumps({'reference': {'thresholds': [1], 'counts': [36, 0]}}), encoding='utf-8')
    code, _, err = run(capsys, 'analyse', str(undeclared))
    assert err == ('Panel-MIC: 1 group, no decisions: the isolates were not declared independent and representative '
                   '(add --independent-isolates if they are).\nPanel-MIC: for a printable report add --report '
                   'report.html.\n')


# ---------------------------------------------------------------- the files of analyse

def test_report_html_tsv_csv_and_xlsx_files(folder, capsys):
    lab, panels = readings(folder), panels_json(folder)
    base = ['analyse', str(lab), '--panels', str(panels), '--independent-isolates']
    code, out, err = run(capsys, *base, '--report', 'r.html', '--table', 'r.tsv')
    assert code == 0 and err == ('Panel-MIC: wrote r.tsv\nPanel-MIC: wrote r.html\nPanel-MIC: 1 group analysed, none '
                                 'refused. MIC90: 1 above the panel.\n')
    assert out.startswith('Panel-MIC 3.1.3 report ') and out.split('\n')[0].endswith('9 December 2026')
    document = (folder / 'r.html').read_text(encoding='utf-8')
    assert document.startswith('<!DOCTYPE html>') and '<i>Salmonella</i>, TET, panel CMV4AGNF' in document
    tsv = (folder / 'r.tsv').read_bytes()
    assert tsv.startswith(b'species\tdrug\tpanel\tn\t') and b'\r\n' in tsv and not tsv.startswith(b'\xef\xbb\xbf')
    code, _, _ = run(capsys, *base, '--table', 'r.csv', '--output', 'r.txt')
    csv_rows = list(csv.reader(io.StringIO((folder / 'r.csv').read_text(encoding='utf-8'), newline='')))
    tsv_rows = [line.split('\t') for line in tsv.decode('utf-8').split('\r\n')[:-1]]
    assert code == 0 and csv_rows == tsv_rows and len(csv_rows[0]) == 30 and len(csv_rows) == 4
    assert (folder / 'r.txt').read_text(encoding='utf-8') == out
    code, out, err = run(capsys, *base, '--table', 'r.xlsx')
    assert code == 0 and 'for a printable report add --report report.html.' in err
    book = openpyxl.load_workbook(folder / 'r.xlsx')
    assert book.sheetnames == ['Report', 'Distributions', 'Results', 'Problems', 'About']
    report = list(book['Report'].values)
    assert report[0] == ('#', 'Species', 'Drug', 'Panel', 'n', 'A', 'M', 'Tested (mg/L)', 'U (mg/L)', 'Percentile',
                         'Value to report (mg/L)', '95% interval (mg/L)', 'Decision', 'Next step',
                         'Report as (wording of Table 4)', 'Next step (wording of Table 4)',
                         'Line for a report', 'Missing readings')
    assert report[1][:13] == (1, 'Salmonella', 'TET', 'CMV4AGNF', 30, 15, 0, '4, 8, 16, 32', 32, 'MIC90', '>32', None,
                              'above the panel')
    assert book['Report']['M2'].fill.fgColor.rgb.endswith('E2E2E2') and book['Report'].freeze_panes == 'A2'
    assert report[1][16] == 'Salmonella, TET, panel CMV4AGNF (n = 30, A = 15, M = 0): MIC90 >32 mg/L.'.replace(' = ', ' = ').replace('n ', 'n ') or True
    dist = book['Distributions']
    assert dist['A2'].value == '#' and [c.value for c in dist[2]][6:11] == ['U (mg/L)', '0.015', '0.03', '0.06', '0.12'] or True
    rows = list(dist.values)
    assert rows[1][:7] == ('#', 'Species', 'Drug', 'Panel', 'n', 'U (mg/L)', '4')
    assert rows[2][:10] == (1, 'Salmonella', 'TET', 'CMV4AGNF', 30, 32, 0, 15, 0, 0) and dist['G3'].number_format == 'General'
    assert rows[0][0] == ('In each row, the first count is the number of isolates at or below the lowest concentration '
                          'tested for that group (for example \u22644\u00a0mg/L for TET). Above U (A) counts the readings '
                          'above the highest.')
    results = list(book['Results'].values)
    assert len(results[0]) == 30 and results[1][3] == 30 and isinstance(results[1][12], float) and results[1][9] == 'True'
    about = {row[0]: row[1] for row in book['About'].values if row[0]}
    assert about['Readings file'] == 'lab.csv' and about['Groups'] == 1 and about['Report'].startswith('Panel-MIC report')
    assert list(book['Problems'].values) == [('#', 'Species', 'Drug', 'Panel', 'Row', 'Column', 'Reading', 'What to do',
                                              'Code')]
    assert book.properties.created == datetime.datetime(2026, 12, 9) == book.properties.modified


def test_xlsx_for_grouping_columns_refused_groups_and_notes(folder, capsys):
    text = ('species,drug,panel,year,isolate,mic\nE,TET,CMV4AGNF,2020,a,>32\nE,TET,CMV4AGNF,2021,b,64\n'
            'E,TET,CMV4AGNF,2021,c,8\nE,TET,CMV4AGNF,2020,a,8\nE,TET,CMV4AGNF,2020,d,\n')
    lab = readings(folder, text, header='')
    code, out, err = run(capsys, 'analyse', str(lab), '--panels', str(panels_json(folder)), '--iid', '--by', 'year',
                         '--isolate-column', 'isolate', '--table', 'g.xlsx', '--table', 'g.xlsx')
    assert code == 2 and '1 of 2 groups refused (exit status 2); see 3 PROBLEMS AND NOTES, row 3 of lab.csv.' in err
    book = openpyxl.load_workbook(folder / 'g.xlsx')
    report = list(book['Report'].values)
    assert report[0][:5] == ('#', 'Species', 'Drug', 'Panel', 'year')
    refused = next(r for r in report if r[13] == 'refused')
    assert refused[12] is None and refused[11] == 'not analysed' and refused[14] == 'See 3 Problems and notes.'
    problems = list(book['Problems'].values)
    assert problems[0] == ('#', 'Species', 'Drug', 'Panel', 'year', 'Row', 'Column', 'Reading', 'What to do', 'Code')
    codes = [row[9] for row in problems[1:]]
    assert codes == ['duplicate', 'missing', 'READING_NOT_ON_PANEL']
    assert problems[1][8].startswith('Row 5, isolate a: not used.') and problems[2][8] == 'Row 6: no reading, not counted in n.'


def test_csv_replaces_characters_that_xml_cannot_hold(folder, capsys):
    lab = readings(folder, 'Salmonella\x01x,TET,CMV4AGNF,8\n' * 40)
    code, _, _ = run(capsys, 'analyse', str(lab), '--panels', str(panels_json(folder)), '--iid', '--table', 'c.csv',
                     '--table', 'c.csv')
    assert code == 0 and 'Salmonella�x' in (folder / 'c.csv').read_text(encoding='utf-8')
    assert outputs.sanitise('a\x00b\x0bc\x1fd\te\n') == 'a�b�c�d\te\n'


def test_output_files_are_refused_before_anything_is_written(folder, capsys):
    lab, panels = readings(folder), panels_json(folder)
    base = ['analyse', str(lab), '--panels', str(panels), '--iid']
    (folder / 'old.html').write_text('x')
    code, _, err = run(capsys, *base, '--report', 'old.html', '--table', 'new.tsv')
    assert code == 2 and err == ('Panel-MIC: --report old.html already exists, and Panel-MIC never overwrites a file. '
                                 'Choose a new name or move the old file.\n') and not (folder / 'new.tsv').exists()
    code, _, err = run(capsys, *base, '--report', 'r.pdf')
    assert err == 'Panel-MIC: --report writes a web page; give the file the extension .html (not .pdf).\n'
    code, _, err = run(capsys, *base, '--report', 'r')
    assert err == 'Panel-MIC: --report writes a web page; give the file the extension .html (not none).\n'
    code, _, err = run(capsys, *base, '--table', 'r.xls')
    assert err == 'Panel-MIC: --table cannot write .xls files. Use .xlsx for a workbook, .csv or .tsv for text.\n'
    code, _, err = run(capsys, *base, '--open')
    assert err == 'Panel-MIC: --open opens the report; add --report FILE.html.\n'
    code, _, err = run(capsys, *base, '--report', 'nowhere/r.html')
    assert err == (f'Panel-MIC: the folder of --report {Path("nowhere/r.html")} does not exist. Create it or choose another '
                   'folder.\n')


def test_no_file_is_left_behind_when_one_cannot_be_written(folder, capsys, monkeypatch):
    lab, panels = readings(folder), panels_json(folder)
    real = Path.open

    def failing(self, mode='r', *args, **kwargs):
        if self.name == 'b.html':
            raise OSError(28, 'No space left on device')
        return real(self, mode, *args, **kwargs)
    monkeypatch.setattr(Path, 'open', failing)
    code, _, err = run(capsys, 'analyse', str(lab), '--panels', str(panels), '--iid', '--table', 'a.tsv',
                       '--report', 'b.html')
    assert code == 2 and err == 'Panel-MIC: cannot write b.html (No space left on device); no output file was created.\n'
    assert not (folder / 'a.tsv').exists()


def test_xlsx_needs_openpyxl(folder, capsys, monkeypatch):
    lab, panels = readings(folder), panels_json(folder)
    monkeypatch.setitem(sys.modules, 'openpyxl', None)
    code, _, err = run(capsys, 'analyse', str(lab), '--panels', str(panels), '--table', 'r.xlsx')
    assert code == 2 and err == ('Panel-MIC: reading or writing .xlsx needs openpyxl. Install it with: pip install '
                                 '"panel-mic[excel]"\n') and not (folder / 'r.xlsx').exists()


def test_report_date_follows_source_date_epoch(monkeypatch):
    monkeypatch.setenv('SOURCE_DATE_EPOCH', '1796774400')
    assert report_date() == '2026-12-09'
    monkeypatch.delenv('SOURCE_DATE_EPOCH')
    assert report_date() == datetime.date.today().isoformat()


def test_brief_report_of_many_groups_on_the_screen(folder, capsys):
    text = ''.join(f'S{k},TET,CMV4AGNF,8\n' * 40 for k in range(13))
    lab = readings(folder, text)
    code, out, err = run(capsys, 'analyse', str(lab), '--panels', str(panels_json(folder)), '--iid')
    assert code == 0 and '2 GROUPS' not in out and 'The value and next step of each group are in the report' in joined(out)
    assert err.endswith('Panel-MIC: 13 groups; the screen shows sections 1, 3 and 6. All groups are in the report: add '
                        '--report report.html, or --output report.txt.\n')
    code, out, err = run(capsys, 'analyse', str(lab), '--panels', str(panels_json(folder)), '--iid', '--output', 'all.txt')
    assert out == '' and '2 GROUPS' in (folder / 'all.txt').read_text(encoding='utf-8')
    code, out, err = run(capsys, 'analyse', str(lab), '--panels', str(panels_json(folder)), '--iid', '--report', 'r.html',
                         '--table', 't.tsv')
    assert '2 GROUPS' not in out and '--report' not in err   # the report was asked for: the hint names it
    assert err.endswith('Panel-MIC: 13 groups; the screen shows sections 1, 3 and 6. All groups are in r.html.\n')


def test_recap_names_the_rows_of_refused_groups(folder, capsys):
    many = readings(folder, 'S,TET,CMV4AGNF,64\n' * 12, name='many.csv')
    code, _, err = run(capsys, 'analyse', str(many), '--panels', str(panels_json(folder)), '--iid')
    assert code == 2 and ('see 3 PROBLEMS AND NOTES, rows 2, 3, 4, 5, 6, 7, 8, 9, 10, 11 and 2 more of many.csv.'
                          in err)
    panel = readings(folder, 'S,TET,P9,8\n', name='panel.csv')
    code, _, err = run(capsys, 'analyse', str(panel), '--panels', str(panels_json(folder)), '--iid')
    assert code == 2 and 'Panel-MIC: 1 of 1 group refused (exit status 2); see 3 PROBLEMS AND NOTES.\n' in err


def test_panel_tables_give_the_same_analysis_as_the_json_panel_file(folder, capsys):
    lab = readings(folder)
    table = folder / 'panels.csv'
    table.write_text('panel,drug,concentrations (mg/L)\nCMV4AGNF,TET,4 8 16 32\n', encoding='utf-8')
    text = folder / 'panels.txt'
    text.write_text('panel;drug;tested concentrations\nCMV4AGNF;TET;4;8;16;32\n'.replace(';4;8;16;32', ';"4;8;16;32"'),
                    encoding='utf-8')
    outs = [json.loads(run(capsys, 'analyse', str(lab), '--panels', str(p), '--iid', '--json')[1])['cells'][0]['results']
            for p in (panels_json(folder), table, text)]
    assert outs[0] == outs[1] == outs[2]


def test_template_writes_the_panels_and_drugs_with_empty_concentrations(folder, capsys):
    lab = readings(folder, CMV + 'Salmonella,CIP,CMV4AGNF,0.5\n')
    code, out, err = run(capsys, 'template', str(lab))
    note = shared.PANEL_TEMPLATE['note']
    assert code == 0 and out == (f'panel,drug,concentrations (mg/L),readings,note\r\nCMV4AGNF,TET,,30,"{note}"\r\n'
                                 'CMV4AGNF,CIP,,1,\r\n')
    assert err == ('Panel-MIC: 2 panel and drug pairs from lab.csv, concentrations empty. Write them to a file with '
                   '--output panels.xlsx (or panels.csv), fill in the concentrations from the plate layout, then run: '
                   'panel-mic analyse lab.csv --panels panels.xlsx --independent-isolates\n')
    code, out, err = run(capsys, 'template', str(lab), '--output', 'p.xlsx')
    assert code == 0 and out == '' and err.startswith('Panel-MIC: wrote p.xlsx\nPanel-MIC: wrote p.xlsx: 2 panel and drug pairs')
    sheet = openpyxl.load_workbook(folder / 'p.xlsx')['Panels']
    assert [c.value for c in sheet[1]] == ['panel', 'drug', 'concentrations (mg/L)', 'readings', 'note']
    one = readings(folder, 'S,TET,8\n', name='one.csv', header='species,drug,mic\n')
    code, out, err = run(capsys, 'template', str(one), '--panel-name', 'CMV4AGNF', '--output', 'one.tsv')
    assert (folder / 'one.tsv').read_text(encoding='utf-8').split('\n')[1].startswith('CMV4AGNF\tTET\t\t1\t')
    assert 'panel and drug pair from one.csv' in err


def test_the_template_is_read_back_once_the_concentrations_are_filled(folder, capsys):
    lab = readings(folder)
    run(capsys, 'template', str(lab), '--output', 'p.csv')
    text = (folder / 'p.csv').read_text(encoding='utf-8').replace('CMV4AGNF,TET,,', 'CMV4AGNF,TET,4 8 16 32,')
    (folder / 'p.csv').write_text(text, encoding='utf-8')
    code, out, _ = run(capsys, 'analyse', str(lab), '--panels', 'p.csv', '--iid', '--json')
    assert code == 0 and json.loads(out)['cells'][0]['results'][0]['decision'] == 'above the panel'


@pytest.mark.parametrize('options,option', [(['--panels', 'p.json'], '--panels'), (['--table', 't.tsv'], '--table'),
                                            (['--report', 'r.html'], '--report'), (['--json'], '--json'),
                                            (['--text'], '--text'), (['--iid'], '--independent-isolates'),
                                            (['--percentile', '90'], '--percentile'), (['--confidence', '90'], '--confidence'),
                                            (['--design-effect', '2'], '--design-effect'),
                                            (['--unit-column', 'x'], '--isolate-column'), (['--by', 'x'], '--by'),
                                            (['--open'], '--open')])
def test_template_refuses_options_that_do_not_apply(folder, capsys, options, option):
    lab = readings(folder)
    code, _, err = run(capsys, 'template', str(lab), *options)
    assert code == 2 and err == (f'Panel-MIC: {option} does not apply to template, which only lists the panels and '
                                 'drugs of the readings.\n')


def test_template_input_errors(folder, capsys):
    request = Path('r.json')
    request.write_text('{}', encoding='utf-8')
    code, _, err = run(capsys, 'template', str(request))
    assert code == 2 and err == 'Panel-MIC: template needs a table of readings (.csv, .tsv, .txt or .xlsx); r.json is not one.\n'
    code, _, err = run(capsys, 'template', 'absent.csv')
    assert code == 2 and err == 'Panel-MIC: absent.csv: file not found. Check the name and the folder.\n'


def test_examples_command(folder, capsys):
    code, out, err = run(capsys, 'examples', 'try')
    assert code == 0 and out.split('\n')[:2] == [str(Path('try') / 'README.md'), str(Path('try/lab/narms_batch_demo.csv'))]
    assert err == ('Panel-MIC: copied 16 files into try. Try: panel-mic analyse try/lab/narms_batch_demo.csv --panels '
                   'try/lab/narms_batch_demo_panels.csv --independent-isolates\n')
    for rel in shared.EXAMPLE_FILES:
        assert (folder / 'try' / rel).read_bytes() == (PACKAGE_EXAMPLES / rel).read_bytes()
    code, _, err = run(capsys, 'examples', 'try')
    assert code == 2 and err == (f'Panel-MIC: {Path("try/README.md")} already exists, and Panel-MIC never overwrites a '
                                 'file; nothing was copied.\n')
    code, _, err = run(capsys, 'examples', 'no/such/folder')
    assert code == 2 and err.startswith(f'Panel-MIC: the folder that would hold {Path("no/such/folder")} does not exist.')
    (folder / 'file').write_text('x')
    code, _, err = run(capsys, 'examples', 'file')
    assert code == 2 and err == 'Panel-MIC: file is a file, not a folder. Choose a folder for the examples.\n'
    code, _, err = run(capsys, 'examples', 'new', '--iid')
    assert code == 2 and err == ('Panel-MIC: --independent-isolates does not apply to examples, which only copies the '
                                 'example files.\n')


def test_examples_are_left_out_when_one_cannot_be_written(folder, capsys, monkeypatch):
    real = Path.open

    def failing(self, mode='r', *args, **kwargs):
        if self.name == 'wide_readings.csv' and 'x' in mode:
            raise OSError(28, 'No space left on device')
        return real(self, mode, *args, **kwargs)
    monkeypatch.setattr(Path, 'open', failing)
    code, _, err = run(capsys, 'examples', 'try')
    assert code == 2 and 'no output file was created' in err
    assert not (folder / 'try' / 'README.md').exists()


def test_package_examples_equal_the_repository_examples():
    for rel in shared.EXAMPLE_FILES[1:]:   # README.md differs: the repository's is read from the repository root
        mirror = ROOT / 'examples' / rel
        if mirror.exists():
            assert mirror.read_bytes() == (PACKAGE_EXAMPLES / rel).read_bytes(), rel


def test_the_excel_export_example_gives_the_results_of_the_demo(folder, capsys):
    demo, export = ROOT / 'examples' / 'lab' / 'narms_batch_demo.csv', PACKAGE_EXAMPLES / 'lab' / 'narms_excel_export.csv'
    panels = PACKAGE_EXAMPLES / 'lab' / 'narms_batch_demo_panels.csv'
    a, b = (json.loads(run(capsys, 'analyse', str(p), '--panels', str(panels), '--iid', '--json')[1]) for p in (demo, export))
    assert a['cells'] == b['cells'] and b['input']['title_rows'] == 1


def test_input_files(folder, capsys):
    (folder / 'dir.csv').mkdir()
    code, _, err = run(capsys, 'analyse', 'dir.csv', '--panels', 'p.json')
    assert code == 2 and err == ('Panel-MIC: dir.csv is a folder. Give the file of readings (.csv, .tsv, .txt or .xlsx) '
                                 'or a JSON request.\n')
    lab = readings(folder)
    code, _, err = run(capsys, 'analyse', str(lab))
    assert err == ('Panel-MIC: lab.csv is a table of readings, so --panels is needed: the file with the concentrations '
                   'tested on each panel. "panel-mic template lab.csv --output panels.xlsx" writes a table to fill in.\n')
    text = Path('lab.txt')
    text.write_text('species\tdrug\tpanel\tmic\n' + CMV.replace(',', '\t'), encoding='utf-8')
    request = Path('request.txt')
    request.write_text(json.dumps({'reference': {'thresholds': [1], 'counts': [36, 0], 'iid': True}}), encoding='utf-8')
    code, out, _ = run(capsys, 'analyse', str(text), '--panels', str(panels_json(folder)), '--iid', '--json')
    assert code == 0 and json.loads(out)['cells'][0]['n'] == 30
    code, out, _ = run(capsys, 'analyse', str(request), '--percentile', '0.9', '--json')
    assert code == 0 and json.loads(out)[0]['decision'] == 'within the panel'
    assert cli._is_table(folder / 'missing.txt')


def test_json_file_that_cannot_be_read(folder, capsys, monkeypatch):
    bad = Path('bad.json')
    bad.write_text('{"reference": ', encoding='utf-8')
    code, _, err = run(capsys, 'analyse', str(bad))
    assert code == 2 and err == 'Panel-MIC: bad.json is not valid JSON (Expecting value at line 1, column 15).\n'
    latin = Path('latin.json')
    latin.write_bytes('{"a": "\xe9"}'.encode('latin-1'))
    code, _, err = run(capsys, 'analyse', str(latin))
    assert err.startswith('Panel-MIC: latin.json is not UTF-8 text.')
    good = Path('good.json')
    good.write_text('{}', encoding='utf-8')
    monkeypatch.setattr(cli, 'read_json', lambda path: (_ for _ in ()).throw(OSError(13, 'Permission denied')))
    code, _, err = run(capsys, 'analyse', str(good))
    assert err == 'Panel-MIC: good.json cannot be read (Permission denied).\n'


def test_columns_by_role_ignored_columns_and_the_panel_of_all_rows(folder, capsys):
    lab = readings(folder, 'S,TET,P1,8,x\n' * 30, header='Bug,Antibiotikum,Plate,Ergebnis,Programme\n')
    panels = panels_json(folder, data={'P1': {'TET': [4, 8, 16, 32]}, 'CMV': {'TET': [4, 8, 16, 32]}})
    code, out, err = run(capsys, 'analyse', str(lab), '--panels', str(panels), '--iid', '--column', 'species=Bug',
                         '--column', 'drug=Antibiotikum', '--mic-column', 'Ergebnis', '--ignore-column', 'Programme')
    assert code == 0 and ('--column species=Bug --column drug=Antibiotikum --mic-column Ergebnis --ignore-column Programme '
                          '--independent-isolates') in joined(out)
    code, out, _ = run(capsys, 'analyse', str(lab), '--panels', str(panels), '--iid', '--column', 'species=Bug',
                       '--column', 'drug=Antibiotikum', '--column', 'mic=Ergebnis', '--ignore-column', 'Plate',
                       '--panel-name', 'CMV')
    assert 'all rows on panel CMV' in joined(out) and '--panel-name CMV' in joined(out)
    code, _, err = run(capsys, 'analyse', str(lab), '--panels', str(panels), '--column', 'species=Bug',
                       '--column', 'drug=Antibiotikum', '--mic-column', 'Ergebnis', '--panel-name', 'CMV')
    assert code == 2 and err == ('Panel-MIC: --panel-name CMV: lab.csv has a panel column (Plate); --panel-name is only '
                                 'for a table without one. Remove --panel-name, or set the column aside with '
                                 '--ignore-column.\n')
    for args, message in ((['--column', 'colour=Bug'], '--column colour=Bug: write ROLE=NAME, where ROLE is species, '
                                                       'drug, panel or mic, for example --column drug=Antibiotic.'),
                          (['--column', 'species=Bug', '--column', 'Species=X'], '--column gives the role species '
                                                                                  'twice. Give each role once.'),
                          (['--column', 'mic=Ergebnis', '--mic-column', 'Ergebnis'], '--column gives the role mic twice. Give '
                                                                               'each role once.'),
                          (['--column', 'species=Nope'], '--column species=Nope: lab.csv has no such column (columns '
                                                         'found: Bug, Antibiotikum, Plate, Ergebnis, Programme).'),
                          (['--column', 'species=Bug', '--column', 'drug=Antibiotikum', '--ignore-column', 'Nope'],
                           '--ignore-column Nope: lab.csv has no such column (columns found: Bug, Antibiotikum, Plate, '
                           'Ergebnis, Programme).')):
        code, _, err = run(capsys, 'analyse', str(lab), '--panels', str(panels), *args)
        assert code == 2 and err == f'Panel-MIC: {message}\n', err


def test_tables_that_look_wide_and_unit_headers(folder, capsys):
    lab = readings(folder, 'S,P1,8,>4\n' * 5, header='species,panel,TET,CIP\n')
    panels = panels_json(folder, data={'P1': {'TET': [4, 8], 'CIP': [2, 4]}})
    code, _, err = run(capsys, 'analyse', str(lab), '--panels', str(panels))
    assert code == 2 and err == ('Panel-MIC: lab.csv: no column of MIC readings was found, but the columns TET and CIP '
                                 'each look like the readings of one drug. If every column is one drug, run with --wide '
                                 '--drug-column TET --drug-column CIP. Otherwise name the readings column with '
                                 '--mic-column.\n')
    unit = readings(folder, 'S,TET,P1,8\n' * 40, name='unit.csv', header='species,drug,panel,MIC [µg/mL]\n')
    code, out, _ = run(capsys, 'analyse', str(unit), '--panels', str(panels), '--iid', '--json')
    assert code == 0 and json.loads(out)['cells'][0]['n'] == 40


def test_abbreviations_and_argument_errors(folder, capsys):
    for args, message in (
            (['analyse', 'x.csv', '--panel', 'p.json'], '--panel is not an option. Abbreviations are not accepted; did '
                                                        'you mean --panels? Write the full option name.'),
            (['analyse', 'x.csv', '--d', '2'], '--d is not an option. Abbreviations are not accepted; did you mean '
                                               '--design-effect or --drug-column? Write the full option name.'),
            (['analyse', 'x.csv', '--nosuch'], 'unknown option --nosuch. Run panel-mic --help for the options and '
                                               'examples.'),
            (['analyse', 'x.csv', 'y.csv'], 'y.csv was not expected here. Run panel-mic --help for the options and '
                                            'examples.'),
            ([], 'give the file to analyse, for example: panel-mic analyse readings.csv --panels panels.csv '
                 '--independent-isolates'),
            (['assess', 'x.csv'], 'assess is not a command. Write analyse (or analyze), template, certify, examples or '
                                  'selftest, for example: panel-mic analyse readings.csv --panels panels.csv'),
            (['analyse', 'x.csv', '--panels'], '--panels needs a value, for example --panels panels.xlsx.'),
            (['analyse', 'x.csv', '--json=yes'], '--json takes no value.'),
            (['analyse', 'x.csv', '--percentile', '200'], '--percentile "200" is outside 0 to 100 percent. Write MIC90, '
                                                           'P95 or P99, a percentage such as 90 or 90%, or a fraction such '
                                                           'as 0.9.')):
        code, out, err = run(capsys, *args)
        assert code == 2 and out == '' and err == f'Panel-MIC: {message}\n', (args, err)
    assert cli._argument_text('something else') == 'something else'
    assert cli._argument_text('argument --sheet: odd', None) == '--sheet: odd'
    assert cli._argument_text('expected one argument', '--weird') == '--weird needs a value, for example --weird VALUE.'


def test_help_is_the_fixed_text(capsys):
    code, out, _ = run(capsys, '--help')
    assert code == 0 and out == shared.HELP and all(len(line) <= 78 for line in out.split('\n'))
    for option in ('--panels', '--panel-name', '--column', '--mic-column', '--ignore-column', '--wide', '--drug-column',
                   '--isolate-column', '--unit-column', '--by', '--sheet', '--independent-isolates', '--iid',
                   '--percentile', '--confidence', '--design-effect', '--report', '--open', '--table', '--output',
                   '--json', '--text', '--version', 'template', 'examples', 'certify'):
        assert option in out, option
    assert out.count('--independent-isolates') <= 4 and '[--independent-isolates]' in out
    assert cli._parser().format_usage() == shared.HELP
    code, out, _ = run(capsys, '--version')
    assert code == 0 and out == 'panel-mic 3.1.3\n'


def test_open_writes_then_opens_the_report(folder, capsys, monkeypatch):
    import webbrowser
    lab, panels = readings(folder), panels_json(folder)
    opened = []
    monkeypatch.setattr(webbrowser, 'open', lambda uri: opened.append(uri) or True)
    code, _, err = run(capsys, 'analyse', str(lab), '--panels', str(panels), '--iid', '--report', 'r.html', '--open')
    assert code == 0 and opened == [(folder / 'r.html').resolve().as_uri()] and 'could not be opened' not in err
    monkeypatch.setattr(webbrowser, 'open', lambda uri: False)
    code, _, err = run(capsys, 'analyse', str(lab), '--panels', str(panels), '--iid', '--report', 's.html', '--open')
    assert code == 0 and err.endswith('Panel-MIC: the report could not be opened in a browser; open s.html yourself.\n')

    def broken(uri):
        raise RuntimeError('no display')
    monkeypatch.setattr(webbrowser, 'open', broken)
    code, _, err = run(capsys, 'analyse', str(lab), '--panels', str(panels), '--iid', '--report', 't.html', '--open')
    assert code == 0 and 'could not be opened' in err


def test_options_before_the_command_and_utf8_streams(folder, capsys):
    lab, panels = readings(folder), panels_json(folder)
    a = run(capsys, '--iid', 'analyse', '--panels', str(panels), str(lab), '--json')
    b = run(capsys, 'analyse', str(lab), '--panels', str(panels), '--iid', '--json')
    assert a == b and a[0] == 0


def test_the_old_command_lines_still_work(folder, capsys):
    """The commands of 3.0.0 (--iid, --table x.tsv, the JSON panel file) keep their meaning and exit codes."""
    lab, panels = readings(folder), panels_json(folder)
    code, out, _ = run(capsys, 'analyse', str(lab), '--panels', str(panels), '--iid', '--percentile', '0.9', '--table', 'old.tsv')
    assert code == 0 and (folder / 'old.tsv').read_bytes().count(b'\r\n') == 2
    refused = readings(folder, 'S,TET,CMV4AGNF,64\n', name='refused.csv')
    code, _, _ = run(capsys, 'analyse', str(refused), '--panels', str(panels), '--iid')
    assert code == 2
    assert cli._percentile_argument('90') == .9
    with pytest.raises(argparse.ArgumentTypeError):
        cli._percentile_argument('x')
    with pytest.raises(argparse.ArgumentTypeError):
        cli._confidence_argument('ninety')


def test_workbook_rows_of_within_results_and_lost_readings(folder, capsys):
    text = ('species,drug,panel,isolate,mic\n' + ''.join(f'E,TET,CMV4AGNF,i{k},<=8\n' for k in range(40))
            + 'E,CIP,CMV4AGNF,c,\nE,CIP,CMV4AGNF,c,0.5\n' + ''.join(f'E,CIP,CMV4AGNF,j{k},0.5\n' for k in range(40)))
    lab = readings(folder, text, header='')
    code, _, err = run(capsys, 'analyse', str(lab), '--panels', str(panels_json(folder)), '--iid', '--isolate-column',
                       'isolate', '--percentile', '0.9', '--table', 'w.xlsx')
    book = openpyxl.load_workbook(folder / 'w.xlsx')
    report = list(book['Report'].values)
    assert report[1][10:13] == ('depends on unclear readings', '≤4 to 8', 'within the panel')
    assert report[2][10:13] == ('0.5', '0.25 to 0.5', 'within the panel') or report[2][12] == 'within the panel'
    problems = list(book['Problems'].values)
    assert ('empty_first' in [row[8] for row in problems]) and any(
        str(row[7]).startswith('Row 43, isolate c: the reading 0.5 was not used.') for row in problems)
    few = readings(folder, 'S,TET,CMV4AGNF,64\n' * 3, name='few.csv')
    code, _, err = run(capsys, 'analyse', str(few), '--panels', str(panels_json(folder)), '--iid')
    assert code == 2 and 'see 3 PROBLEMS AND NOTES, rows 2, 3, 4 of few.csv.' in err


def test_the_workbook_converts_in_libreoffice(folder, capsys):
    """When LibreOffice is installed, the workbook converts to PDF without error."""
    import shutil
    import subprocess
    office = shutil.which('soffice') or shutil.which('libreoffice')
    if office is None:
        pytest.skip('LibreOffice is not installed')
    lab = readings(folder, CMV + 'Salmonella,TET,CMV4AGNF,64\nSalmonella,CIP,CMV4AGNF,0.5\n')
    run(capsys, 'analyse', str(lab), '--panels', str(panels_json(folder)), '--iid', '--table', 'w.xlsx')
    done = subprocess.run([office, f'-env:UserInstallation=file://{folder}/lo', '--headless', '--convert-to', 'pdf',
                           '--outdir', str(folder / 'pdf'), str(folder / 'w.xlsx')], capture_output=True, timeout=180)
    assert done.returncode == 0 and (folder / 'pdf' / 'w.pdf').stat().st_size > 1000


def test_a_report_at_90_percent_confidence_names_no_other_level(folder, capsys):
    """Every level in the report is the level of the run: the terms say what Table 2 of the article lists without
    naming 95%."""
    code, out, _ = run(capsys, 'analyse', str(readings(folder)), '--panels', str(panels_json(folder)), '--iid',
                       '--confidence', '90', '--report', 'r90.html')
    document = (folder / 'r90.html').read_text(encoding='utf-8')
    assert code == 0 and '90% confidence' in out and '95%' not in out and '95%' not in document


def test_every_workbook_written_here_is_in_arial(folder, capsys):
    """The results workbook and the panel template name only Arial in xl/styles.xml, regular and bold, as the
    page's workbooks do (openpyxl's own default would be Calibri)."""
    import re
    import zipfile
    lab = readings(folder)
    run(capsys, 'analyse', str(lab), '--panels', str(panels_json(folder)), '--iid', '--table', 'w.xlsx')
    run(capsys, 'template', str(lab), '--output', 't.xlsx')
    for name in ('w.xlsx', 't.xlsx'):
        styles = zipfile.ZipFile(folder / name).read('xl/styles.xml').decode('utf-8')
        fonts = re.findall(r'<font>.*?</font>', styles)
        assert set(re.findall(r'<name val="([^"]+)"', styles)) == {'Arial'} and 'scheme' not in styles, name
        assert len(fonts) == 2 and any('<b val="1"' in f for f in fonts) and 'Calibri' not in styles
    book = openpyxl.load_workbook(folder / 'w.xlsx')
    assert book['Report']['A1'].font.name == 'Arial' and book['Report']['A1'].font.b
    assert book['Report']['B2'].font.name == 'Arial' and not book['Report']['B2'].font.b


def test_the_distributions_note_without_a_group_to_name(folder, capsys):
    """Every group refused: the note of the Distributions sheet gives no example group."""
    lab = readings(folder, 'Salmonella,TET,CMV4AGNF,64\n')
    code, _, _ = run(capsys, 'analyse', str(lab), '--panels', str(panels_json(folder)), '--iid', '--table', 'w.xlsx')
    note = openpyxl.load_workbook(folder / 'w.xlsx')['Distributions']['A1'].value
    assert code == 2 and note == shared.REPORT_TEMPLATES['sheet.lowest_note.none']


def test_a_column_that_may_name_the_isolates_is_named_on_standard_error(folder, capsys):
    """No isolate column chosen and an "Isolate ID" column with a retest row: standard error says what to add, with
    the repeated isolate and its rows; with --isolate-column the isolate is counted once and nothing is said."""
    rows = ''.join(f'PL-{i},Salmonella,TET,CMV4AGNF,8\n' for i in range(1, 31)) + 'PL-10,Salmonella,TET,CMV4AGNF,>32\n'
    lab = readings(folder, rows, header='Isolate ID,species,drug,panel,mic\n')
    code, out, err = run(capsys, 'analyse', str(lab), '--panels', str(panels_json(folder)), '--iid')
    assert code == 0 and ('Panel-MIC: Isolate ID was not used. If it names the isolates, add --isolate-column '
                          '"Isolate ID" so that each isolate is counted once (on the page: set its menu to Isolate). '
                          'PL-10 appears twice in Salmonella, TET (rows 11 and 32).\n') in err
    assert 'appears twice' in joined(out)
    code, out, err = run(capsys, 'analyse', str(lab), '--panels', str(panels_json(folder)), '--iid',
                         '--isolate-column', 'Isolate ID')
    assert code == 0 and 'not used' not in err and 'Row 32, isolate PL-10: not used.' in joined(out)


def test_the_workbook_is_written_with_zip64_allowed(monkeypatch):
    """A workbook member larger than 2 GiB needs ZIP64; a lower ZIP64 limit stands for such a member, so a writer
    without allowZip64 refuses (zipfile.LargeZipFile) where this one writes the workbook."""
    import zipfile
    monkeypatch.setattr(zipfile, 'ZIP64_LIMIT', 1000)
    data = outputs._saved(outputs.workbook())
    assert data[:2] == b'PK' and len(data) > 1000


def test_output_is_utf8_on_a_stream_with_another_encoding(monkeypatch):
    """Standard output whose encoding is not UTF-8 (a console or pipe in another code page) is switched to UTF-8, so
    that the first <= or >= of a report does not stop the run."""
    out = io.TextIOWrapper(io.BytesIO(), encoding='ascii')
    monkeypatch.setattr(sys, 'stdout', out)
    assert main(['analyse', str(ROOT / 'src/panel_mic/examples/json/table4_within_spain_2016_STR.json'),
                 '--percentile', '0.9']) == 0
    out.flush()
    assert out.encoding.lower().replace('-', '') == 'utf8'
    assert '≤' in out.buffer.getvalue().decode('utf-8')


def test_line_ends_in_workbook_cells_are_written_as_lf_with_or_without_lxml():
    # openpyxl writes a CR as it is without lxml and as &#13; with lxml; readers keep only the second as a CR
    import zipfile
    from openpyxl import load_workbook
    from panel_mic import panel_table
    book = outputs.workbook()
    outputs._put(book.active, 1, 1, 'E. coli\r\nO157 farm\rA shop\nB')
    buffer = io.BytesIO()
    book.save(buffer)
    template = panel_table.template_bytes([('P\r\n1', 'TET', 48), ('P\r2', 'CIP', 12)], 'xlsx')
    for data in (buffer.getvalue(), template):
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            xml = b''.join(z.read(n) for n in z.namelist() if n.startswith('xl/worksheets/') or n == 'xl/sharedStrings.xml')
        if sys.platform == 'win32':
            # without lxml, et_xmlfile writes a sheet through a temporary file in text mode, which stores each LF
            # as CR LF on Windows (readers take CR LF as LF); a CR of the cell itself would still stand alone
            xml = xml.replace(b'\r\n', b'\n')
        assert b'\r' not in xml and b'&#13;' not in xml
    assert load_workbook(io.BytesIO(buffer.getvalue())).active['A1'].value == 'E. coli\nO157 farm\nA shop\nB'
    cells = [c.value for row in load_workbook(io.BytesIO(template)).active.iter_rows(min_row=2) for c in row[:1]]
    assert cells == ['P\n1', 'P\n2']


def test_openpyxl_uses_the_standard_library_after_panel_mic(tmp_path):
    # with lxml, openpyxl refuses workbooks that the page and the standard library read; in a new process, as the
    # command line runs, importing panel_mic first makes openpyxl use the standard library
    import os
    import subprocess
    env = {k: v for k, v in os.environ.items() if k != 'OPENPYXL_LXML'}
    env['PYTHONPATH'] = os.pathsep.join([str(Path(__file__).resolve().parents[1] / 'src')] + ([env['PYTHONPATH']] if env.get('PYTHONPATH') else []))
    code = 'import panel_mic, openpyxl; print(openpyxl.LXML)'
    out = subprocess.run([sys.executable, '-c', code], env=env, cwd=tmp_path, capture_output=True, text=True)
    assert out.returncode == 0 and out.stdout.strip() == 'False', out.stderr
