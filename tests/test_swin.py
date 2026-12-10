"""Sensititre SWIN exports: detection only when the table reader cannot use a file,
decoding, the two layouts, test times and the order of day and month, the latest test of an isolate, the rows set
aside, the messages of a SWIN export, and the report, the outputs and the command line for one.

The synthetic exports of tests/data/swin/ are made-up data. The public export of AMRgen (GPL-3.0) is never copied into
this repository: the test that reads it takes it from its own folder, named by the environment variable
PANEL_MIC_PUBLIC_SWIN, and is skipped when it is absent."""
import csv
import io
import json
import os
from pathlib import Path

import pytest

from panel_mic import lab_table, messages, shared, swin, table_input
from panel_mic.cli import main
from panel_mic.errors import TableValidationError
from panel_mic.lab_table import analyse_table
from panel_mic.panel_table import read_panel_table
from panel_mic.report import build_report, render_html_fragment, render_text

DATA = Path(__file__).resolve().parent / 'data' / 'swin'
EXTENDED_UTF16 = DATA / 'SWINExportFile_extended_utf16.txt'
EXTENDED_COMMA = DATA / 'swin_extended_comma_utf8.csv'
COMPACT = DATA / 'SWINExportFile_compact_utf16le_nobom.txt'
PANELS = DATA / 'testplate1_panels.csv'
#: The public AMRgen export (staph_ast_sesititre.csv, GPL-3.0), named by the environment variable PANEL_MIC_PUBLIC_SWIN
#: on a machine that has it; never part of this repository.
PUBLIC = Path(os.environ.get('PANEL_MIC_PUBLIC_SWIN', '')) if os.environ.get('PANEL_MIC_PUBLIC_SWIN') else None
GRID = {'AMPICI': [1, 2, 4, 8, 16, 32], 'TETRAC': [2, 4, 8, 16, 32]}


def record(layout, isolate, time, blocks, organism='ECOLI', plate='TESTPLATE1'):
    """One record of a SWIN export (fields as the export writes them)."""
    trip = [x for block in blocks for x in block]
    if layout == 'compact':
        return ['001', '002', isolate, 'A', organism, 'ANY', 'ANIMAL', '0', '0', time, *trip]
    row = [''] * 39
    row[0], row[1], row[6], row[7], row[9] = '1', '9001', isolate, plate, organism
    return row + [time] + trip + [''] * 6


def export(rows, sep='\t', encoding='utf-8'):
    out = io.StringIO()
    csv.writer(out, delimiter=sep, lineterminator='\r\n').writerows(rows)
    return out.getvalue().encode(encoding)


def write(tmp_path, rows, name='swin.txt', **kw):
    path = tmp_path / name
    path.write_bytes(export(rows, **kw))
    return path


def analyse(path, panel_name=None, **kw):
    details = {}
    result = analyse_table(path, {'TESTPLATE1': GRID}, iid=True, panel_name=panel_name, details=details, **kw)
    return result, details


def cells(result):
    return {(c['species'], c['drug'], c['panel']): c for c in result['cells']}


# ---------------------------------------------------------------- the synthetic exports

@pytest.mark.parametrize('path,layout,encoding,separator,panel_name', [
    (EXTENDED_UTF16, 'extended', 'utf-16-le-bom', 'tab', None),
    (EXTENDED_COMMA, 'extended', 'utf-8', 'comma', None),
    (COMPACT, 'compact', 'utf-16-le', 'tab', 'TESTPLATE1')])
def test_the_synthetic_exports_are_read(path, layout, encoding, separator, panel_name):
    details = {}
    result = analyse_table(path, read_panel_table(PANELS), iid=True, panel_name=panel_name, details=details)
    swin_input = result['input']['swin']
    assert swin_input['layout'] == layout and swin_input['encoding'] == encoding
    assert swin_input['separator'] == separator
    assert list(swin_input) == ['layout', 'encoding', 'separator', 'date_order', 'records', 'retests']
    assert details['swin']['positions']['isolate'] == ('G' if layout == 'extended' else 'C')
    by = cells(result)
    assert set(by) == {('ECOLI', d, 'TESTPLATE1') for d in ('AMPICI', 'TETRAC', 'CIPROF')}
    assert all(c['status'] == 'ANALYSED' and c['unit_selection'] == 'LATEST_TEST_TIME' for c in by.values())
    if layout == 'extended':
        # 41 rows: ISO006 retested the next day, an empty MIC (ISO004 TETRAC), a no-MIC result (ISO005 CIPROF)
        assert swin_input['records'] == 41 and swin_input['retests'] == 3 and swin_input['date_order'] is None
        tet, cip, amp = (by[('ECOLI', d, 'TESTPLATE1')] for d in ('TETRAC', 'CIPROF', 'AMPICI'))
        assert (tet['n'], tet['missing_readings'], tet['duplicates_removed'], tet['n_input_rows']) == (39, 1, 1, 41)
        assert (cip['n'], cip['missing_readings'], amp['n'], amp['missing_readings']) == (39, 1, 40, 0)
        retest = [n for n in amp['notes'] if n['kind'] == 'retest']
        assert retest == [{'kind': 'retest', 'row': 6, 'isolate': 'ISO006', 'kept_row': 41, 'kept_missing': False,
                           'reading': retest[0]['reading'], 'time': '2026-01-14 09:06:00',
                           'kept_time': '2026-01-15 10:30:00', 'message': retest[0]['message']}]
        assert retest[0]['message'] == messages.note_text(retest[0])
        assert [n['kind'] for n in tet['notes']] == ['missing', 'retest']
        assert tet['notes'][0]['time'] == '2026-01-14 09:04:00' and tet['notes'][0]['kept_time'] is None
    else:
        assert swin_input['records'] == 40 and swin_input['retests'] == 0 and swin_input['date_order'] == 'M/D'


def test_the_two_extended_exports_give_the_same_analysis():
    first, second = (analyse_table(p, read_panel_table(PANELS), iid=True) for p in (EXTENDED_UTF16, EXTENDED_COMMA))
    for a, b in zip(first['cells'], second['cells']):
        assert a == b


@pytest.mark.skipif(PUBLIC is None or not PUBLIC.is_file(),
                    reason='the public AMRgen export (GPL-3.0) is not on this machine (PANEL_MIC_PUBLIC_SWIN)')
def test_the_public_amrgen_export_is_read_from_its_own_folder():
    details = {}
    cells_read = table_input.read_long_table(PUBLIC, info=details)
    assert details['swin']['layout'] == 'extended' and details['swin']['records'] == 27
    assert sum(len(c.readings) + c.missing for c in cells_read.values()) + sum(
        c.duplicates_removed for c in cells_read.values()) == 420
    assert {c.species for c in cells_read.values()} and all(c.panel for c in cells_read.values())


# ---------------------------------------------------------------- detection and decoding

def test_letters():
    assert [swin.letters(p) for p in (1, 3, 7, 26, 27, 40, 52, 53, 702, 703)] == [
        'A', 'C', 'G', 'Z', 'AA', 'AN', 'AZ', 'BA', 'ZZ', 'AAA']


def test_decoding():
    text = 'abc\tdéf\n'
    assert swin.decode(b'\xff\xfe' + text.encode('utf-16-le')) == (text, 'utf-16-le-bom')
    assert swin.decode(b'\xfe\xff' + text.encode('utf-16-be')) == (text, 'utf-16-be-bom')
    assert swin.decode(b'\xef\xbb\xbf' + text.encode('utf-8')) == (text, 'utf-8-bom')
    long = 'ISO001\tECOLI\t2026-01-14 09:01\n'
    assert swin.decode(long.encode('utf-16-le')) == (long, 'utf-16-le')
    assert swin.decode(text.encode('utf-8')) == (text, 'utf-8')
    windows = 'Žluť'.encode('cp1250') + bytes([0x81, 0x83, 0x88, 0x90, 0x98])
    assert swin.decode(windows) == ('Žluť\x81\x83\x88\x90\x98', 'cp1250')
    assert swin.decode('ab\x00c\x00'.encode('utf-8')) == ('abc', 'utf-8')   # NUL padding removed
    assert swin.decode(b'\xff\xfe\x00\xd8') is None        # a lone surrogate after a UTF-16 mark
    assert swin.decode(b'\xfe\xffabc') is None             # an odd number of bytes
    assert swin.decode(b'\xef\xbb\xbf\xff') is None        # not UTF-8 after the mark
    assert swin.decode(b'a\x00' * 20 + b'\x01\xd8') is None   # UTF-16 without a mark: a lone surrogate
    assert swin.decode(b'a\x00' * 20 + b'b') is None         # UTF-16 without a mark: an odd number of bytes
    assert len(shared.CP1250) == 256 and shared.CP1250[0x41] == 'A' and shared.CP1250[0x8a] == 'Š'
    assert all(shared.CP1250[b] == chr(b) for b in (0x81, 0x83, 0x88, 0x90, 0x98))


def test_a_cp1250_export(tmp_path):
    rows = [record('extended', 'Łódź1', '2026-01-14 09:01', [('AMPICI', ' =       4', 'SUSC')])]
    path = tmp_path / 'swin.csv'
    path.write_bytes(export(rows, sep=',', encoding='cp1250'))
    result, details = analyse(path)
    assert result['input']['swin']['encoding'] == 'cp1250'
    assert cells(result)[('ECOLI', 'AMPICI', 'TESTPLATE1')]['n'] == 1


@pytest.mark.parametrize('text', [
    'a,b,c\n1,2,3\n',                                            # no header, no SWIN layout
    '\n\n',                                                       # nothing at all
    '"open\n',                                                   # a quote left open
    '1,9001,,2026-01-12\n',                                      # too few fields
    '\t'.join(['x'] * 9 + ['2026-01-14 09:01', 'AMPICI', '4']) + '\n',   # a block without its interpretation
    '\t'.join(['x'] * 9 + ['2026-01-14 09:01', 'NOMIC', '4', 'S']) + '\n',   # a result code where a drug is
    '\t'.join(['x'] * 9 + ['2026-01-14 09:01']) + '\n',          # a time and no block
    ' "a" x,b\n',                                                # a record that cannot be split
])
def test_files_that_are_not_swin_exports_keep_the_message_of_the_table_reader(tmp_path, text):
    path = tmp_path / 'readings.csv'
    path.write_text(text, encoding='utf-8')
    assert swin.detect(path.read_bytes()) is None
    with pytest.raises(TableValidationError) as error:
        table_input.read_long_table(path)
    assert 'Sensititre' not in str(error.value)


def test_a_table_is_never_tried_as_swin(tmp_path, monkeypatch):
    path = tmp_path / 'readings.csv'
    path.write_text('species,drug,mic\nE. coli,TET,8\n', encoding='utf-8')
    monkeypatch.setattr(swin, 'detect', lambda data: pytest.fail('tried as SWIN'))
    assert table_input.read_long_table(path)
    workbook = tmp_path / 'readings.xlsx'
    workbook.write_bytes(b'not a workbook')
    with pytest.raises(TableValidationError, match='is not an Excel workbook'):
        table_input.read_long_table(workbook)
    missing = tmp_path / 'absent.csv'
    with pytest.raises(TableValidationError, match='file not found'):
        table_input.read_long_table(missing)


def test_utf16_and_cp1250_tables_keep_their_messages(tmp_path):
    path = tmp_path / 'readings.txt'
    path.write_bytes(b'\xff\xfe' + 'species\tdrug\tmic\nE. coli\tTET\t8\n'.encode('utf-16-le'))
    with pytest.raises(TableValidationError, match='UTF-16'):
        table_input.read_long_table(path)
    path.write_bytes('species;drug;mic\nŁódź;TET;8\n'.encode('cp1250'))
    with pytest.raises(TableValidationError, match='is not UTF-8'):
        table_input.read_long_table(path)


def test_layouts_and_blocks():
    fields = ['001', '002', 'ISO1', 'A', 'ECOLI', 'ANY', 'ANIMAL', '0', '0', '1/14/26 9:01', 'AMPICI', '4', 'S']
    assert swin.layout(fields) == ('compact', 10)
    extended = [''] * 12 + ['x', '2026-01-14 09:01:00 PM', 'TETRAC', '8', 'R']
    assert swin.layout(extended) == ('extended', 14)
    assert swin.layout(['a'] * 12) is None and swin.layout(['a'] * 20) is None
    raw = ['', 'AMPICI', ' = 4', ' S ', '', '', 'TETRAC', '8', 'R']
    stripped = [f.strip() for f in raw]
    assert swin.blocks(stripped, raw, 1) == [(2, 'AMPICI', ' = 4', 'S'), (7, 'TETRAC', '8', 'R')]
    assert swin.blocks(['SUSC', '4', 'S'], ['SUSC', '4', 'S'], 1) is None
    assert swin.blocks(['1AB', '4', 'S'], ['1AB', '4', 'S'], 1) is None
    assert swin.blocks(['AMP', '4'], ['AMP', '4'], 1) is None


@pytest.mark.parametrize('mic,interpretation,expected', [
    (' =       8', 'SUSC', '=       8'), ('', 'SUSC', None), ('   ', 'NOINTP', None), (' =       -', 'SUSC', None),
    ('=', 'SUSC', None), ('-', 'SUSC', None), (' =       8', ' nomic ', None), ('NT', 'NOINTP', None),
    ('nan', '', None), ('R', 'RESIST', 'R'), ('<=    0.25', 'SUSC', '<=    0.25')])
def test_reading_text(mic, interpretation, expected):
    assert swin.reading_text(mic, interpretation) == expected


# ---------------------------------------------------------------- options, panel names and errors of an export

@pytest.mark.parametrize('kw,option', [
    ({'wide': True, 'drug_columns': ['AMPICI']}, '--wide'), ({'drug_columns': ['AMPICI']}, '--drug-column'),
    ({'unit_column': 'isolate'}, '--isolate-column'), ({'group_by': ['year']}, '--by'), ({'sheet': 'S'}, '--sheet'),
    ({'mic_column': 'MIC'}, '--mic-column'), ({'columns': {'mic': 'MIC'}}, '--column'),
    ({'columns': {'drug': 'x'}}, '--column'), ({'ignore_columns': ['x']}, '--ignore-column')])
def test_options_that_do_not_apply_to_an_export(kw, option):
    with pytest.raises(TableValidationError) as error:
        table_input.read_long_table(EXTENDED_COMMA, **kw)
    assert str(error.value) == shared.message('swin_option', option=option, file=EXTENDED_COMMA)


def test_panel_names():
    with pytest.raises(TableValidationError) as error:
        table_input.read_long_table(COMPACT)
    assert str(error.value) == shared.message('swin_panel_name_needed', file=COMPACT)
    with pytest.raises(TableValidationError) as error:
        table_input.read_long_table(EXTENDED_COMMA, panel_name='P1')
    assert str(error.value) == shared.message('swin_panel_name_extended', name='P1', file=EXTENDED_COMMA, column='H')


def test_rows_that_do_not_fit_the_first(tmp_path):
    good = record('extended', 'ISO1', '2026-01-14 09:01', [('AMPICI', '4', 'S')])
    for bad in (['a', 'b'], record('compact', 'ISO2', '1/14/26 9:01', [('AMPICI', '4', 'S')]),
                record('extended', 'ISO2', '2026-01-14 09:02', [('SUSC', '4', 'S')])):
        path = write(tmp_path, [good, [], bad], sep=',', name='swin.csv')
        with pytest.raises(ValueError) as error:
            analyse(path)
        assert str(error.value) == shared.message('swin_row', file=path, row=3, layout='extended', time='AN')
    path = tmp_path / 'quote.csv'
    path.write_bytes(export([good]) + b' "a" x\tb\r\n')
    with pytest.raises(ValueError, match='row 2: this row does not have the layout'):
        analyse(path)
    no_block = record('extended', 'ISO2', '2026-01-14 09:02', [])
    result, _ = analyse(write(tmp_path, [good, no_block], name='noblock.txt'))
    assert result['input']['swin']['records'] == 2


@pytest.mark.parametrize('time', ['2026-13-01 09:00', '2026-01-32 09:00', '2026-01-14 24:00', '2026-01-14 09:60',
                                  '2026-01-14 09:00:60', '2026-01-14 13:00 pm', '2026-01-14 0:00 am',
                                  '0/1/26 9:00', '1/0/26 9:00'])
def test_invalid_test_times(tmp_path, time):
    path = write(tmp_path, [record('extended', 'ISO1', time, [('AMPICI', '4', 'S')])])
    with pytest.raises(ValueError) as error:
        analyse(path)
    assert str(error.value) == shared.message('swin_time', file=path, row=1, time=time)


def test_the_order_of_day_and_month(tmp_path):
    rows = [record('compact', 'ISO1', '13/1/26 9:00', [('AMPICI', '4', 'S')]),
            record('compact', 'ISO2', '1/14/26 9:00', [('AMPICI', '4', 'S')])]
    path = write(tmp_path, rows)
    with pytest.raises(ValueError) as error:
        analyse(path, 'TESTPLATE1')
    assert str(error.value) == shared.message('swin_date_order', file=path, day_row=1, month_row=2)
    day_first = [record('compact', 'ISO1', '13.1.2026 9:00', [('AMPICI', '4', 'S')]),
                 record('compact', 'ISO1', '2.2.2026 9:00', [('AMPICI', '8', 'S')])]
    result, _ = analyse(write(tmp_path, day_first, name='d.txt'), 'TESTPLATE1')
    cell = cells(result)[('ECOLI', 'AMPICI', 'TESTPLATE1')]
    assert result['input']['swin']['date_order'] == 'D/M' and cell['reference']['intervals'][0]['upper'] == 8
    assert cell['notes'][0]['kind'] == 'retest' and cell['notes'][0]['row'] == 1


def test_am_pm_and_two_digit_years(tmp_path):
    rows = [record('extended', 'ISO1', '2026-01-14 12:30 AM', [('AMPICI', '4', 'S')]),
            record('extended', 'ISO1', '2026-01-14 1:00am', [('AMPICI', '8', 'S')]),
            record('extended', 'ISO2', '1/14/99 11:59 PM', [('AMPICI', '2', 'S')]),
            record('extended', 'ISO2', '1/14/2099 12:00 pm', [('AMPICI', '1', 'S')])]
    result, _ = analyse(write(tmp_path, rows))
    cell = cells(result)[('ECOLI', 'AMPICI', 'TESTPLATE1')]
    # 12:30 am is 00:30, earlier than 1:00 am; 1/14/99 is 2099-01-14 23:59, later than 2099-01-14 12:00
    assert [(n['row'], n['kept_row']) for n in cell['notes']] == [(1, 2), (4, 3)]


# ---------------------------------------------------------------- the latest test of an isolate

def test_retests(tmp_path):
    rows = [record('extended', 'A', '2026-01-14 09:00', [('AMPICI', ' =       4', 'S'), ('TETRAC', '8', 'S')]),
            record('extended', 'A', '2026-01-15 09:00', [('AMPICI', ' =       -', 'NOMIC'), ('TETRAC', '16', 'S')]),
            record('extended', 'A', '2026-01-15 09:00', [('AMPICI', '2', 'S'), ('TETRAC', '4', 'S')]),
            record('extended', '', '2026-01-15 09:00', [('AMPICI', '2', 'S')]),
            record('extended', 'B', '2026-01-15 09:00', [('AMPICI', '2', 'S')], organism=''),
            record('extended', 'C', '2026-01-16 09:00', [('AMPICI', 'nan', 'S')])]
    result, details = analyse(write(tmp_path, rows))
    amp = cells(result)[('ECOLI', 'AMPICI', 'TESTPLATE1')]
    assert [(n['kind'], n['row'], n['kept_row'], n['kept_missing'], n['reading']) for n in amp['notes']] == [
        ('retest_lost', 1, 2, True, '=       4'), ('missing', 2, None, False, None),
        ('retest_same_time', 3, 2, True, '2'), ('missing', 6, None, False, None)]
    tet = cells(result)[('ECOLI', 'TETRAC', 'TESTPLATE1')]
    assert [(n['kind'], n['row']) for n in tet['notes']] == [('retest', 1), ('retest_same_time', 3)]
    assert amp['status'] == 'REFUSED' and amp['reason'] == 'MISSING_UNIT:1'
    assert amp['problems'][0]['column'] == 'G (accession)' and amp['problems'][0]['row'] == 4
    nameless = cells(result)[('', 'AMPICI', 'TESTPLATE1')]
    assert nameless['problems'][0]['column'] == 'J (organism code)'
    assert result['input']['swin']['retests'] == 4
    for note in amp['notes'] + tet['notes']:
        assert note['message'] == messages.note_text(note)
    assert amp['notes'][0]['message'] == shared.fill(shared.REPORT_TEMPLATES['notes.retest.lost'], {
        'row': 1, 'isolate': 'A', 'reading': '=       4', 'time': '2026-01-14 09:00', 'kept': 2,
        'kept_time': '2026-01-15 09:00'})


def test_a_retest_whose_order_depends_on_day_and_month(tmp_path):
    rows = [record('extended', 'A', '1/2/26 9:00', [('AMPICI', '4', 'S')]),
            record('extended', 'A', '2/1/26 9:00', [('AMPICI', '8', 'S')]),
            record('extended', 'B', '3/4/26 9:00', [('AMPICI', '8', 'S')]),
            record('extended', 'B', '3/4/26 9:00', [('AMPICI', '4', 'S')]),
            record('extended', 'C', '2026-01-03 9:00', [('AMPICI', '2', 'S')])]
    result, _ = analyse(write(tmp_path, rows))
    amp = cells(result)[('ECOLI', 'AMPICI', 'TESTPLATE1')]
    assert result['input']['swin']['date_order'] is None
    assert amp['status'] == 'REFUSED' and amp['reason'] == 'RETEST_ORDER_UNKNOWN:1'
    unknown = [p for p in amp['problems'] if p['code'] == 'RETEST_ORDER_UNKNOWN']
    assert [p['row'] for p in unknown] == [1, 2] and unknown[0]['column'] == 'G (accession)'
    assert unknown[0]['message'] == messages.retest_order_unknown(1, 'G (accession)', 'A',
                                                                  '1/2/26 9:00 and 2/1/26 9:00')
    assert 'can be read day first or month first' in unknown[0]['message']
    # B: the same text twice, so the same time whichever the order: the first is kept
    assert [n['kind'] for n in amp['notes']] == ['retest_same_time']
    # the problems of the report: 2 rows of A, and the other 3 rows (B twice and C), although n_input_rows counts A once
    assert amp['n_input_rows'] == 4
    context = {'version': '3.1.0', 'date': '2026-12-10', 'readings': {'name': 'x', 'sha256': None, 'pasted': False},
               'confidence': .025, 'design_effect': 1, 'iid': True}
    model = build_report(result, dict(context, reader=_))
    group = next(g for g in model['problems']['groups'] if 'AMPICI' in g['title'])
    assert group['others'] == 'The other 3 rows of this group have no problem.'


# ---------------------------------------------------------------- the report and the outputs of an export

def test_the_report_of_an_export(tmp_path):
    context = {'version': '3.1.0', 'date': '2026-12-10', 'readings': {'name': 'x', 'sha256': None, 'pasted': False},
               'confidence': .025, 'design_effect': 1, 'iid': True}
    details = {}
    result = analyse_table(EXTENDED_UTF16, read_panel_table(PANELS), iid=True, details=details)
    model = build_report(result, dict(context, reader=details))
    columns = next(r for r in model['header']['rows'] if r['label'] == 'Columns')['lines'][0]
    assert columns == ('Sensititre SWIN export, extended layout (UTF-16 with byte-order mark, tab-separated): isolate '
                       'from column G, species from column J, panel from column H, test time from column AN; readings '
                       'from the groups of drug code, MIC and interpretation that follow (interpretations not used).')
    assert model['groups'][0]['rows'] == ('Rows: 41 in the export, 0 without a reading; 1 earlier test of an isolate '
                                          'replaced by a later test.')
    assert 'each isolate counted once by its accession, the latest test kept' in model['record']['lines'][0]
    text = render_text(model)
    assert 'Row 6, isolate ISO006: tested again later (row 41, 2026-01-15 10:30:00)' in ' '.join(text.split())
    compact = {}
    result = analyse_table(COMPACT, read_panel_table(PANELS), iid=True, panel_name='TESTPLATE1', details=compact)
    compact['swin']['encoding'] = 'pasted'
    model = build_report(result, dict(context, reader=compact))
    columns = next(r for r in model['header']['rows'] if r['label'] == 'Columns')['lines'][0]
    assert columns.startswith('Sensititre SWIN export, compact layout (pasted table, tab-separated): isolate from '
                              'column C, species from column E, all rows on panel TESTPLATE1, test time from column J')
    assert model['groups'][0]['rows'].endswith('0 earlier tests of an isolate replaced by a later test.')
    assert 'Columns: Sensititre SWIN export' in render_text(model)
    assert 'Sensititre SWIN export, compact layout' in render_html_fragment(model)


def test_the_command_line_on_an_export(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('SOURCE_DATE_EPOCH', '1796774400')
    code = main(['analyse', str(EXTENDED_COMMA), '--panels', str(PANELS), '--independent-isolates', '--table',
                 'out.xlsx', '--json', '--output', 'out.json'])
    assert code == 0
    data = json.loads(Path('out.json').read_text(encoding='utf-8'))
    assert data['input']['swin']['layout'] == 'extended'
    code = main(['analyse', str(COMPACT), '--panels', str(PANELS), '--panel-name', 'TESTPLATE1', '--report', 'r.html'])
    out = capsys.readouterr().out
    assert code == 0 and '--panel-name TESTPLATE1' in out and 'Sensititre SWIN export, compact layout' in ' '.join(
        out.split())
    with pytest.raises(SystemExit):
        main(['analyse', str(COMPACT), '--panels', str(PANELS)])
    assert 'Name the panel of all rows with --panel-name' in capsys.readouterr().err
    with pytest.raises(SystemExit):
        main(['analyse', str(EXTENDED_COMMA), '--panels', str(PANELS), '--column', 'mic=MIC'])
    assert capsys.readouterr().err.startswith('Panel-MIC: --column: ')
    code = main(['template', str(EXTENDED_COMMA), '--output', 'panels.csv'])
    rows = list(csv.reader(io.StringIO(Path('panels.csv').read_text(encoding='utf-8'))))
    assert code == 0 and [r[:4] for r in rows[1:]] == [['TESTPLATE1', 'AMPICI', '', '40'],
                                                        ['TESTPLATE1', 'TETRAC', '', '39'],
                                                        ['TESTPLATE1', 'CIPROF', '', '39']]
    code = main(['template', str(COMPACT), '--panel-name', 'P9'])
    assert code == 0 and 'P9,AMPICI,,40' in capsys.readouterr().out


def test_the_page_reads_the_same_constants():
    data = shared.as_json()
    assert data['SWIN'] == shared.SWIN and data['CP1250'] == shared.CP1250 and data['SWIN_LABELS'] == shared.SWIN_LABELS
    for name in ('swin_time_iso', 'swin_time_slash', 'swin_drug_code', 'swin_no_mic'):
        assert name in data['PATTERNS'] and name not in data['PATTERN_FLAGS']
    assert lab_table.analyse_table is analyse_table
