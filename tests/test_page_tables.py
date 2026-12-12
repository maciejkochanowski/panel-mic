"""Reading tables in the page's script against the package's reader (tabular.py and table_input._table): the same
records, separators, fields, quote errors, row numbers, title rows, workbook cells and messages. One rule for delimited
text in both; workbooks are read completely whatever size they declare. All files are written
here, at test time."""
import csv
import datetime
import io
import random
import zipfile
from pathlib import Path

import pytest

from page_support import needs_node, node_json
from panel_mic.errors import PanelMICError, ValidationError
from panel_mic import table_input
from panel_mic.panel_table import _accept as panel_accept

pytestmark = needs_node


def python_table(path, accept=None, sheet=None):
    """The package's reading of a table (names, rows, row of the names, title rows, separator), or its message."""
    info = {}
    acceptor = {'long': table_input._accepts(False, {}, []), 'panels': panel_accept, None: None}[accept]
    try:
        reader = table_input._table(str(path), sheet, acceptor, info)
        names = next(reader)
        rows = [{'number': number, 'values': list(row.values())} for number, row in reader]
    except (ValidationError, PanelMICError) as exc:
        return {'error': str(exc)}
    return {'names': names, 'rows': rows, 'header': info['header'], 'title_rows': info['title_rows'], 'separator': info.get('separator')}


def page_rows(got, names):
    """The page keeps every column of a row; the package keeps the named ones (a dict): compare those."""
    keep = [i for i, n in enumerate(names) if n.strip()]
    return [{'number': r['number'], 'values': [r['values'][i] for i in keep]} for r in got['rows']]


def compare_tables(cases, tmp_path):
    out = node_json('tables.js', cases, tmp_path)
    checked = errors = 0
    for case, got in zip(cases, out):
        want = python_table(case['path'], case.get('accept'), case.get('sheet'))
        if 'error' in want:
            assert got.get('error') == want['error'], (case, want['error'], got)
            errors += 1
            continue
        assert 'error' not in got, (case, got['error'])
        assert got['names'] == want['names'], case
        assert page_rows(got, got['names']) == want['rows'], case
        for key in ('header', 'title_rows', 'separator'):
            if case['kind'] == 'text' or key != 'separator':
                assert got[key] == want[key], (case, key)
        checked += 1
    return checked, errors


def write(tmp_path, name, data):
    path = tmp_path / name
    path.write_bytes(data if isinstance(data, bytes) else data.encode('utf-8'))
    return str(path)


WORDS = ['Salmonella', 'E. coli', 'tet', 'a,b', 'say "hi"', 'two\nlines', 'x;y', 'tab\there', '', ' padded ', '0,25', '>16', '<=0.5', 'ß', 'µg/mL',
         '1\r\n2', 'MIC, mg/L']


def test_text_tables_read_like_the_package(tmp_path):
    rng = random.Random(11)
    cases = []
    for delimiter in (',', ';', '\t'):
        for terminator in ('\r\n', '\n', '\r'):
            for bom in ('', '﻿'):
                for k in range(14):
                    width = rng.randint(1, 5)
                    names = [rng.choice(['species', 'drug', 'mic', 'panel', 'Plate', 'MIC, mg/L', 'n' + str(i)]) + str(i) for i in range(width)]
                    rows = [[rng.choice(WORDS) for _ in range(width)] for _ in range(rng.randint(0, 8))]
                    if rng.random() < 0.5 and rows:
                        rows.insert(rng.randrange(len(rows)), [''] * width)
                    if rng.random() < 0.2 and rows:
                        rows[rng.randrange(len(rows))].append('extra')            # a row with one field too many
                    out = io.StringIO(newline='')
                    writer = csv.writer(out, delimiter=delimiter, lineterminator=terminator)
                    if k % 5 == 0:
                        writer.writerow(['Export of ' + str(k)] + [''] * (width - 1))   # a title row
                    writer.writerow(names)
                    writer.writerows(rows)
                    text = out.getvalue()
                    if k % 3 == 0 and text.endswith(terminator):
                        text = text[:-len(terminator)]
                    cases.append({'path': write(tmp_path, f't{len(cases)}.txt', bom + text), 'kind': 'text', 'accept': rng.choice([None, 'long', 'panels'])})
    checked, errors = compare_tables(cases, tmp_path)
    assert checked > 150 and errors > 10


@pytest.mark.parametrize('text', ['a,b\n"x,1\n', 'a,b\n"x"y,1\n', 'a,b\n1,"2"3\n', 'a,"b\n', 'species\tMIC, mg/L\tdrug\nS\t4\tTET\n',
                                  'species;drug;mic\nS;TET\n', 'species,drug,mic\nS,TET, "8"\n', 'species,drug,mic\nS,TET,"8" \n', 'species,drug,mic\nS,TET,8"x\n',
                                  'species,drug,mic\nS,"TE""T",4\n', '', 'a,b\n', 'a;b\n\n\n1;2\n', 'a,a\n1,2\n', 'A,a\n1,2\n'])
def test_quotes_separators_and_shapes(tmp_path, text):
    """The critic's three cases (a tab file with "MIC, mg/L", a semicolon file with a short row, a space before a
    quote) and the quote errors read as in the package."""
    compare_tables([{'path': write(tmp_path, 'q.txt', text), 'kind': 'text', 'accept': 'long'}], tmp_path)


def test_encodings(tmp_path):
    cases = [{'path': write(tmp_path, 'u16.csv', 'species,drug,mic\n'.encode('utf-16')), 'kind': 'text'},
             {'path': write(tmp_path, 'latin.csv', 'species,drug,mic\nS\xe9,T,4\n'.encode('latin-1')), 'kind': 'text'},
             {'path': write(tmp_path, 'bom.csv', '﻿species,drug,mic\nS,T,4\n'.encode('utf-8')), 'kind': 'text'}]
    out = node_json('tables.js', cases, tmp_path)
    for case, got in zip(cases, out):
        try:
            table_input.decode(open(case['path'], 'rb').read(), case['path'])
            assert 'error' not in got
        except (ValidationError, PanelMICError) as exc:
            assert got['error'] == str(exc)


# ---------------------------------------------------------------- workbooks

def test_workbooks_read_like_the_package(tmp_path):
    openpyxl = pytest.importorskip('openpyxl')
    rng = random.Random(5)
    cases = []
    for k in range(25):
        book = openpyxl.Workbook()
        ws = book.active
        ws.title = rng.choice(['Data', 'Sheet1', 'A & B', 'ß'])
        if k % 5 == 0:
            ws.append(['Export'])
        ws.append(['species', 'drug', 'mic', 'panel', 'when', 'flag', 'note'])
        for _ in range(rng.randint(0, 40)):
            if rng.random() < 0.15:
                ws.append([])
                continue
            ws.append([rng.choice(['E. coli', 'Salmonella', None]), rng.choice(['TET', 'CIP']),
                       rng.choice([0.5, 1, 2, 4, 16, '>16', '<=0.25', '0,5', 0.1 + 0.2, 1e-5, 123456789012, 2 ** 70, 1e21, 0.0009765625, True, False, '1\n2', 'a & <b> "c"', ' padded ', None, '']),
                       rng.choice(['EU', 'US']), datetime.datetime(2020, 1, 2, 3, 4, 5) if rng.random() < 0.3 else rng.choice([datetime.date(2021, 12, 31), None]),
                       rng.choice([None, 'x']), rng.choice([None, 'note ü'])])
        if k % 7 == 0:
            ws.cell(row=ws.max_row + 2, column=9, value='beyond')      # a value under no name
        if k % 4 == 0:
            book.create_sheet('Second').append(['species', 'drug', 'mic'])
            book['Second'].append(['S', 'D', 5])
        path = tmp_path / f'w{k}.xlsx'
        book.save(path)
        cases.append({'path': str(path), 'kind': 'xlsx', 'accept': 'long' if k % 2 else None})
        if k % 4 == 0:
            cases.append({'path': str(path), 'kind': 'xlsx', 'sheet': 'Second'})
    checked, errors = compare_tables(cases, tmp_path)
    assert checked > 15


def rewrite_dimension(path, ref):
    """The workbook with the <dimension> of its first sheet changed to ref (None: removed)."""
    src = zipfile.ZipFile(path)
    data = {n: src.read(n) for n in src.namelist()}
    src.close()
    name = 'xl/worksheets/sheet1.xml'
    xml = data[name].decode('utf-8')
    import re
    xml = re.sub(r'<dimension ref="[^"]*"/>', '' if ref is None else f'<dimension ref="{ref}"/>', xml)
    data[name] = xml.encode('utf-8')
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as out:
        for n, b in data.items():
            out.writestr(n, b)


@pytest.mark.parametrize('ref', ['A1', 'A1:B2', None])
def test_a_wrong_sheet_size_drops_no_row(tmp_path, ref):
    """A stale or missing <dimension> does not shorten the table (3.0.0 dropped rows here)."""
    openpyxl = pytest.importorskip('openpyxl')
    book = openpyxl.Workbook()
    ws = book.active
    ws.append(['species', 'drug', 'mic'])
    for k in range(30):
        ws.append(['S', 'TET', 2 ** (k % 5)])
    for suffix in ('.xlsx', '.xlsm'):
        path = tmp_path / ('d' + suffix)
        book.save(path)
        rewrite_dimension(path, ref)
        checked, errors = compare_tables([{'path': str(path), 'kind': 'xlsx', 'accept': 'long'}], tmp_path)
        assert checked == 1
        got = node_json('tables.js', [{'path': str(path), 'kind': 'xlsx'}], tmp_path)[0]
        assert len(got['rows']) == 30


def test_workbook_cells_formulas_and_damage_read_like_the_package(tmp_path):
    """Times, durations, dates of the 1904 system, inline strings, formulas without a stored result (in the names, in a
    named column, beyond the names), a sheet that does not exist and files that are not workbooks."""
    openpyxl = pytest.importorskip('openpyxl')
    cases = []

    def save(name, fill, epoch1904=False):
        book = openpyxl.Workbook()
        if epoch1904:
            book.epoch = openpyxl.utils.datetime.CALENDAR_MAC_1904
        fill(book.active)
        path = tmp_path / name
        book.save(path)
        return str(path)

    def times(ws):
        ws.append(['species', 'drug', 'mic', 'when', 'took'])
        for k, v in enumerate([datetime.time(13, 5, 7), datetime.timedelta(hours=30, minutes=2), datetime.timedelta(seconds=-90),
                               datetime.datetime(1900, 1, 1), datetime.datetime(1900, 3, 1, 12), datetime.date(2024, 2, 29)]):
            ws.append(['S', 'TET', 4, v, v])
            ws.cell(row=k + 2, column=5).number_format = '[h]:mm:ss'
        ws.append(['S', 'TET', 4, 0.5, 1.25])
        ws.cell(row=ws.max_row, column=4).number_format = 'hh:mm'
        ws.cell(row=ws.max_row, column=5).number_format = 'mm/dd/yyyy'

    def formula_header(ws):
        ws.append(['species', '=1+1', 'mic'])
        ws.append(['S', 'TET', 4])

    def formula_named(ws):
        ws.append(['species', 'drug', 'mic'])
        ws.append(['S', 'TET', '=2*2'])

    def formula_unnamed(ws):
        ws.append(['species', 'drug', 'mic'])
        ws.append(['S', 'TET', 4, '=2*2'])

    for name, fill, epoch in (('times.xlsx', times, False), ('mac.xlsx', times, True), ('fh.xlsx', formula_header, False),
                              ('fn.xlsx', formula_named, False), ('fu.xlsx', formula_unnamed, False)):
        cases.append({'path': save(name, fill, epoch), 'kind': 'xlsx'})
    cases.append({'path': cases[0]['path'], 'kind': 'xlsx', 'sheet': 'Nope'})
    checked, errors = compare_tables(cases, tmp_path)
    assert checked >= 2 and errors >= 4


def zip_parts(path):
    with zipfile.ZipFile(path) as z:
        return {name: z.read(name) for name in z.namelist()}


def zip_of(path, parts):
    """A zip archive with these parts, compressed as Excel compresses them."""
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        for part, data in parts.items():
            z.writestr(part, data)
    return str(path)


def encrypted(path, part):
    """The archive with the encryption flag (bit 0 of the general-purpose flags) set on ``part`` in its central directory."""
    data = bytearray(Path(path).read_bytes())
    at = data.find(b'PK\x01\x02')
    while at >= 0:
        length = int.from_bytes(data[at + 28:at + 30], 'little')
        if data[at + 46:at + 46 + length] == part.encode():
            data[at + 8] |= 1
        at = data.find(b'PK\x01\x02', at + 4)
    Path(path).write_bytes(bytes(data))
    return str(path)


def damaged_workbooks(tmp_path):
    """Files named .xlsx that are not workbooks, and workbooks with a part missing, cut or locked: (path, sheet)."""
    openpyxl = pytest.importorskip('openpyxl')
    good = tmp_path / 'good.xlsx'
    book = openpyxl.Workbook()
    book.active.title = 'MIC'
    for row in (['species', 'drug', 'panel', 'concentrations', 'mic'], ['E', 'CIP', 'P', '1 2', 1]):
        book.active.append(row)
    book.save(good)
    parts = zip_parts(good)
    workbook, rels = parts['xl/workbook.xml'], parts['xl/_rels/workbook.xml.rels']
    chart = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships/chartsheet'
    chart_first = dict(parts, **{
        'xl/workbook.xml': workbook.replace(b'<sheets>', b'<sheets><sheet name="Chart" sheetId="9" r:id="rId9"/>'),
        'xl/_rels/workbook.xml.rels': rels.replace(b'</Relationships>', f'<Relationship Type="{chart}" Target="chartsheets/sheet1.xml" Id="rId9"/></Relationships>'.encode())})
    noise = tmp_path / 'noise.xlsx'
    noise.write_bytes(bytes(range(256)) * 3)
    cases = [write(tmp_path, 'text.xlsx', 'species,drug,mic\nS,TET,4\n'), write(tmp_path, 'empty.xlsx', b''), str(noise),
             write(tmp_path, 'truncated.xlsx', good.read_bytes()[:len(good.read_bytes()) // 2]),
             zip_of(tmp_path / 'nobook.xlsx', {'hello.txt': 'not a workbook'}),
             zip_of(tmp_path / 'document.xlsx', {'word/document.xml': '<w/>'}),
             zip_of(tmp_path / 'nosheet.xlsx', {k: v for k, v in parts.items() if k != 'xl/worksheets/sheet1.xml'}),
             zip_of(tmp_path / 'norels.xlsx', {k: v for k, v in parts.items() if k != 'xl/_rels/workbook.xml.rels'}),
             zip_of(tmp_path / 'nolist.xlsx', dict(parts, **{'xl/workbook.xml': workbook.replace(b'<sheet ', b'<sheetX ')})),
             zip_of(tmp_path / 'cut.xlsx', dict(parts, **{'xl/workbook.xml': workbook[:workbook.find(b'<sheets>')]})),
             encrypted(zip_of(tmp_path / 'locked.xlsx', parts), 'xl/workbook.xml')]
    return [(path, None) for path in cases] + [(zip_of(tmp_path / 'chartfirst.xlsx', chart_first), None),
                                               (zip_of(tmp_path / 'chartnamed.xlsx', chart_first), 'Chart'),
                                               (str(good), 'Nope')]


def test_damaged_workbooks_give_the_words_of_the_command_line(tmp_path):
    """A file named .xlsx that is not a workbook, or a damaged workbook: the page (which reads the archive itself) and
    the package give the same message, for a table of readings and for a panel table; a workbook whose first sheet is
    a chart sheet is read from its first worksheet by both."""
    from panel_mic.panel_table import read_panel_table
    from panel_mic.shared import message
    cases = damaged_workbooks(tmp_path)
    tables = node_json('tables.js', [{'path': p, 'kind': 'xlsx', 'sheet': sheet} for p, sheet in cases], tmp_path)
    panels = node_json('paneltable.js', [{'path': p, 'kind': 'xlsx', 'sheet': sheet} for p, sheet in cases], tmp_path)
    read = 0
    for (path, sheet), table, panel in zip(cases, tables, panels):
        want = python_table(path, None, sheet)
        if 'error' in want:
            assert table.get('error') == want['error'], (path, sheet, table)
        else:
            assert table['names'] == want['names'] and page_rows(table, table['names']) == want['rows'], path
            read += 1
        try:
            declared = read_panel_table(path, sheet=sheet)
        except (ValidationError, PanelMICError) as exc:
            assert panel.get('error') == str(exc), (path, sheet, panel)
        else:
            assert panel.get('panels') == declared, path
    assert read == 1
    for path, _ in cases[:6]:
        assert python_table(path)['error'] == message('not_workbook', file=path)


def spoiled_part(path, part, how):
    """The archive with ``part`` damaged: its CRC-32 changed in the directory and the local header ('crc'), its
    compressed data replaced by bytes that are no deflate stream ('data'), or the second half of them zeroed ('cut')."""
    data = bytearray(Path(path).read_bytes())
    with zipfile.ZipFile(path) as z:
        info = z.getinfo(part)
    local = info.header_offset
    start = local + 30 + int.from_bytes(data[local + 26:local + 28], 'little') + int.from_bytes(data[local + 28:local + 30], 'little')
    if how == 'crc':
        data[local + 14] ^= 0xff
        at = data.find(b'PK\x01\x02')
        while at >= 0:
            length = int.from_bytes(data[at + 28:at + 30], 'little')
            if data[at + 46:at + 46 + length] == part.encode():
                data[at + 16] ^= 0xff
            at = data.find(b'PK\x01\x02', at + 4)
    elif how == 'data':
        data[start:start + info.compress_size] = b'\x07' * info.compress_size
    else:
        half = info.compress_size // 2
        data[start + half:start + info.compress_size] = bytes(info.compress_size - half)
    Path(path).write_bytes(bytes(data))
    return str(path)


def test_a_damaged_part_of_a_workbook_stops_the_page_as_a_damaged_archive(tmp_path):
    """Every part of a workbook is unpacked and checked against its size and CRC-32 before the sheet is read (as
    Python's zipfile.testzip checks them): a part that cannot be unpacked or whose CRC-32 is wrong stops the reading
    with not_workbook, whichever part it is, and an encrypted part with password; the page never stops without a
    message. A good workbook stored without compression is read."""
    openpyxl = pytest.importorskip('openpyxl')
    from panel_mic.shared import message
    good = tmp_path / 'good.xlsx'
    book = openpyxl.Workbook()
    book.active.append(['species', 'drug', 'mic'])
    book.active.append(['E', 'CIP', 1])
    book.save(good)
    parts = zip_parts(good)
    cases, wanted = [], []
    for k, part in enumerate(sorted(parts)):
        for how in ('crc', 'data', 'cut'):
            cases.append(spoiled_part(zip_of(tmp_path / f'{how}{k}.xlsx', parts), part, how))
            wanted.append(message('not_workbook', file=cases[-1]))
        cases.append(encrypted(zip_of(tmp_path / f'locked{k}.xlsx', parts), part))
        wanted.append(message('password', file=cases[-1]))
    stored = tmp_path / 'stored.xlsx'
    with zipfile.ZipFile(stored, 'w', zipfile.ZIP_STORED) as z:
        for part, data in parts.items():
            z.writestr(part, data)
    out = node_json('tables.js', [{'path': p, 'kind': 'xlsx'} for p in [*cases, str(stored)]], tmp_path)
    assert [got.get('error') for got in out[:-1]] == wanted
    assert out[-1]['names'] == ['species', 'drug', 'mic'] and out[-1]['rows'] == [{'number': 2, 'values': ['E', 'CIP', '1']}]


def test_every_damage_of_a_part_gives_the_words_of_the_command_line(tmp_path):
    """Each part of a workbook damaged in each way the package's tests use (tests/test_table_input_paths.py: CRC-32,
    data, cut data, compressed size short, long or beyond the file, size up or down, offset, local name, local
    signature, encrypted, compression method 9), read as readings and as a panel table: the page gives the package's
    message for every one. With the compressed size four bytes long the stream is followed by the next header, which
    Chrome refuses and Node's DecompressionStream ignores; the page checks it itself, so the answer does not depend on
    the engine."""
    pytest.importorskip('openpyxl')
    from panel_mic.panel_table import read_panel_table
    from test_table_input_paths import DAMAGES, archive, book, damage, parts_of
    rows = [['species', 'drug', 'panel', 'concentrations', 'mic'], ['E', 'CIP', 'P', '1 2', 1]]
    parts = parts_of(book(tmp_path, rows, 'good.xlsx'))
    cases = [str(damage(archive(tmp_path, f'{how}{k}.xlsx', parts), part, how))
             for k, part in enumerate(sorted(parts)) for how in (*DAMAGES, 'lock', 'method')]
    tables = node_json('tables.js', [{'path': p, 'kind': 'xlsx'} for p in cases], tmp_path)
    panels = node_json('paneltable.js', [{'path': p, 'kind': 'xlsx'} for p in cases], tmp_path)
    refused = 0
    for path, table, panel in zip(cases, tables, panels):
        want = python_table(path)
        assert 'error' in want, path
        assert table.get('error') == want['error'], (path, table)
        with pytest.raises((ValidationError, PanelMICError)) as info:
            read_panel_table(path)
        assert panel.get('error') == str(info.value), (path, panel)
        refused += 1
    assert refused == 14 * len(parts)


def test_json_panel_files_read_like_the_command_line(tmp_path, monkeypatch):
    """The page reads a JSON panel file as `--panels FILE.json` does (cli._json_file): the same value, or the same
    message for a file that is not UTF-8 (UTF-16 included), is not JSON (json's words, line and column in characters),
    gives a key twice in one object or holds NaN or Infinity."""
    from page_cases import json_panel_files
    from panel_mic import cli
    monkeypatch.chdir(tmp_path)
    cases, wanted = [], []
    for k, data in json_panel_files().items():
        name = f'{k}.json'
        (tmp_path / name).write_bytes(data)
        try:
            wanted.append({'value': cli._json_file(Path(name))})
        except ValidationError as exc:
            wanted.append({'error': str(exc)})
        cases.append({'path': str(tmp_path / name), 'file': name})
    out = node_json('json.js', cases, tmp_path)
    for case, want, got in zip(cases, wanted, out):
        assert got == want, (case['file'], want, got)
    assert sum('value' in w for w in wanted) == 8 and len(wanted) >= 44


def test_line_ends_in_workbook_text_read_like_the_package(tmp_path):
    """XML end-of-line handling: a CR or CRLF written as it is in a cell (as openpyxl writes 'E. coli\\r\\nO157') is read
    as LF, one written as &#13; stays a CR; a tab or line end written in an attribute value (a sheet name) is a space."""
    openpyxl = pytest.importorskip('openpyxl')
    book = openpyxl.Workbook()
    ws = book.active
    ws.title = 'Data'
    ws.append(['species', 'drug\r\nname', 'mic', 'panel', 'note'])
    for k in range(12):
        ws.append([['E. coli\r\nO157', 'E. coli\rO26', 'E. coli\nO103', 'Salmonella'][k % 4], 'TET', ['1', '2', '>16'][k % 3], 'P\r1', 'a\r\n\r\nb'])
    path = tmp_path / 'lines.xlsx'
    book.save(path)
    parts = zip_parts(path)
    # openpyxl writes LF as the platform writes a line end in text (CR LF on Windows, so CR CR LF for CR LF); the
    # cells are written here as openpyxl writes them on Linux and macOS
    plain = parts['xl/worksheets/sheet1.xml'].replace(b'\r\r\n', b'\r\n')
    path = zip_of(tmp_path / 'lines_plain.xlsx', dict(parts, **{'xl/worksheets/sheet1.xml': plain}))
    sheet = plain.replace(b'a\r\n\r\nb', b'a&#13;&#10;b', 1)
    kept = zip_of(tmp_path / 'kept.xlsx', dict(parts, **{'xl/worksheets/sheet1.xml': sheet}))
    cases = [{'path': str(path), 'kind': 'xlsx', 'accept': 'long'}, {'path': str(path), 'kind': 'xlsx'}, {'path': kept, 'kind': 'xlsx', 'accept': 'long'}]
    checked, errors = compare_tables(cases, tmp_path)
    assert checked == 3
    out = node_json('tables.js', cases[2:3], tmp_path)[0]
    values = [v for r in out['rows'] for v in r['values']]
    assert 'E. coli\nO157' in values and 'E. coli\nO26' in values and 'P\n1' in values and 'a\r\nb' in values and 'a\n\nb' in values
    # the sheet names as openpyxl reads them (the package lists the sheets with its own reader, which keeps such a name
    # as written and then stops: "the sheet ... is missing")
    workbook = parts['xl/workbook.xml'].replace(b'name="Data"', b'name="Da\tt\r\na"')
    named = zip_of(tmp_path / 'named.xlsx', dict(parts, **{'xl/workbook.xml': workbook}))
    got = node_json('tables.js', [{'path': named, 'kind': 'xlsx', 'accept': 'long'}], tmp_path)[0]
    assert got['sheetNames'] == openpyxl.load_workbook(named).sheetnames == ['Da t a']
    assert out['names'][1] == 'drug\nname'
