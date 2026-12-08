"""table_input.py and tabular.py: the reading grammar, declared panels, CSV and Excel reading and every refusal,
with exact expected values and messages (the grammar and messages documented in docs/GUIDE.md)."""
import csv
import io
import json
import math
import re
import sys
import zipfile

import pytest

from panel_mic import table_input as ti
from panel_mic.errors import PanelMICError, TableValidationError
from panel_mic.tabular import check_header, checked_row


def write(tmp_path, name, text):
    path = tmp_path / name
    path.write_text(text, encoding='utf-8', newline='')
    return path


def refused(message, call, *args, **kwargs):
    with pytest.raises(TableValidationError, match='^' + re.escape(message) + '$') as info:
        call(*args, **kwargs)
    return info.value


# ---------------------------------------------------------------- the reading grammar

GRAMMAR = [
    ('0.5', ('=', 0.5, None)), ('=2', ('=', 2.0, None)), (' 2 ', ('=', 2.0, None)), ('.5', ('=', 0.5, None)),
    ('<=0.5 mg/L', ('<=', 0.5, None)), ('=<2', ('<=', 2.0, None)), ('≤0.25', ('<=', 0.25, None)),
    ('< 0.5', ('<=', 0.5, None)), ('>4', ('>', 4.0, None)), ('> 4', ('>', 4.0, None)), ('>=1e1', ('>=', 10.0, None)),
    ('≥8', ('>=', 8.0, None)), ('0,5', ('=', 0.5, None)), ('10,24', ('=', 10.24, None)),
    ('0.5µg/mL', ('=', 0.5, None)), ('0.5 μg/ml', ('=', 0.5, None)), ('2 MCG/ML', ('=', 2.0, None)),
    ('2 ug/mL', ('=', 2.0, None)), ('4/76', ('=', 4.0, 76.0)), ('4 / 76', ('=', 4.0, 76.0)), ('>8/4', ('>', 8.0, 4.0)),
    ('1e6', ('=', 1e6, None)), ('1e-6', ('=', 1e-6, None)), ('1000000', ('=', 1e6, None)),
    ('>>5', None), ('1,024', None), ('2.048', None), ('>1,024', None), ('<=4.096 mg/L', None), ('0', None),
    ('1e7', None), ('1e-7', None), ('1000001', None), ('1e999', None), ('4/0', None), ('4/0.0', None), ('1/2/3', None),
    ('5.', None), ('abc', None), ('', None), ('2 mm', None), ('=>2', None),
]


@pytest.mark.parametrize('text,expected', GRAMMAR)
def test_reading_grammar(text, expected):
    assert ti._parse(text) == expected


def test_second_component_may_overflow_to_infinity():
    """The second component is a digit string without exponent; 400 nines read as an infinite float."""
    op, value, second = ti._parse('4/' + '9' * 400)
    assert (op, value) == ('=', 4.0) and second == math.inf


def test_normalise_and_missing():
    assert ti.normalise_reading(' 0,25 mg/L ') == '0.25'
    assert ti.normalise_reading('1,5.0') == '1,5.0'
    assert ti.normalise_reading('8 UG/ML') == '8'
    for token in (None, '', '  ', 'NA', 'na', 'N/A', 'nd', 'NT', '-', '--', '–', '—', '.', 'null', 'None'):
        assert ti.is_missing(token)
    for token in ('0', '0.5', 'n', 'NaN', '---'):
        assert not ti.is_missing(token)
    assert ti.MISSING_TOKENS == frozenset({'', 'na', 'n/a', 'nd', 'nt', '-', '--', '–', '—', '.', 'null', 'none'})


def test_concentration_limits():
    assert (ti.MINIMUM_CONCENTRATION, ti.MAXIMUM_CONCENTRATION, ti.MINIMUM_THRESHOLDS) == (1e-6, 1e6, 1)


@pytest.mark.parametrize('pairs,expected', [
    ([], True), ([(1, 4)], True), ([(1, 4), (2, 4), (8, 4)], True), ([(1, 2), (2, 4), (4, 8)], True),
    ([(1, 4), (2, 8.5)], True), ([(1, 4), (1, 8)], False), ([(1, 4), (2, 4.28)], True), ([(1, 4), (2, 4.3)], False),
    ([(1, 4), (2, 5)], False),
])
def test_consistent_partner(pairs, expected):
    """All second components equal, or all in one ratio to the first, within a factor 2^0.1 = 1.0718."""
    assert ti._consistent_partner(pairs) is expected


def test_consistent_partner_includes_the_tolerance_itself():
    """4.817010845728044 and 5.162744393200823 are in the ratio fl(2^0.1) exactly (5.16.../4.81... == 2.0 ** 0.1 in
    floating point): a spread equal to the tolerance is still consistent."""
    s1, s2 = 4.817010845728044, 5.162744393200823
    assert s2 / s1 == 2.0 ** 0.1
    assert ti._consistent_partner([(1, s1), (2, s2)]) is True
    assert ti._consistent_partner([(1, s1), (2, math.nextafter(s2, 10))]) is False


@pytest.mark.parametrize('values,expected', [
    ([1, 2, 4], [1.0, 2.0, 4.0]), ((0.5,), [0.5]), ([1, 1.2], [1.0, 1.2]), ([1e-6, 1e6], [1e-6, 1e6]),
    ('124', None), (b'12', None), ([1, 'x'], None), ([1, None], None), (5, None), ([], None), ([1, math.inf], None),
    ([1, math.nan], None), ([1e-7, 1], None), ([1, 2e6], None), ([1, 1.1], None), ([1, 2, 2.2], None), ([2, 1], None),
    ([1, 2 ** 0.19], None), ([1, 2 ** 0.21], [1.0, 2 ** 0.21]),
])
def test_declared_series(values, expected):
    """Declared concentrations: finite, within [1e-6, 1e6], strictly increasing by more than 2^0.2."""
    assert ti._declared_series(values) == expected


@pytest.mark.parametrize('value,concentration,same', [
    (0.12, 0.125, True), (0.125, 0.12, True), (0.06, 0.0625, True), (0.016, 0.015625, True), (0.015, 0.016, True),
    (0.008, 0.0078125, True), (0.0005, 0.00048828125, True), (3, 3, True), (3, 3 * (1 + 1e-10), True),
    (3, 3 * (1 + 1e-8), False), (3, 4, False), (0.13, 0.125, False), (0.25, 0.5, False), (1.5, 1.4, False),
    (0.12, 0.25, False), (2, 2.0000000001, True), (6, 6, True), (6, 8, False),
])
def test_same_concentration(value, concentration, same):
    """The same number (relative 1e-9) or two printings of one power of two (the documented alias list)."""
    assert ti._same_concentration(value, concentration) is same


def test_printed_aliases_are_the_documented_spellings_of_powers_of_two():
    """The closed list of printed spellings below 0.25 mg/L (CLSI 0.12, 0.06, 0.03, 0.015; EUCAST 0.016; both
    0.008 ... 0.0005), each mapped to the power of two it prints."""
    assert set(ti._PRINTED_ALIASES) == {0.12, 0.06, 0.03, 0.015, 0.016, 0.008, 0.004, 0.002, 0.001, 0.0005}
    for printed, power in ti._PRINTED_ALIASES.items():
        assert power == 2.0 ** round(math.log2(printed)) and abs(math.log2(printed / power)) < 0.1
        assert ti._on_standard_grid(printed) and ti._same_concentration(printed, power)


def test_same_number_tolerance_is_one_part_in_a_billion():
    """math.isclose with rel_tol 1e-9: 7e-10 apart is the same number, 1.5e-9 apart is not (for powers of two and for
    values off the standard grid alike)."""
    assert ti._on_standard_grid(2 * (1 + 7e-10)) and not ti._on_standard_grid(2 * (1 + 1.5e-9))
    assert ti._on_standard_grid(0.5 * (1 - 7e-10)) and not ti._on_standard_grid(0.5 * (1 - 1.5e-9))
    assert ti._same_concentration(3, 3 * (1 + 7e-10)) and not ti._same_concentration(3, 3 * (1 + 1.5e-9))
    assert ti._same_concentration(6 * (1 - 7e-10), 6) and not ti._same_concentration(6 * (1 - 1.5e-9), 6)


def test_standard_grid_and_index():
    assert ti._on_standard_grid(0.25) and ti._on_standard_grid(1024) and ti._on_standard_grid(0.12)
    assert not ti._on_standard_grid(0.13) and not ti._on_standard_grid(3)
    series = [0.125, 0.25, 0.5, 1]
    assert ti._declared_index_of(0.12, series) == 0 and ti._declared_index_of(1, series) == 3
    assert ti._declared_index_of(2, series) is None and ti._declared_index_of(0.3, series) is None
    assert ti._format(0.1 + 0.2) == '0.3' and ti._format(0.125) == '0.125' and ti._format(1e-7) == '1e-07'


def test_cell_text():
    assert ti._cell_text(None) == '' and ti._cell_text(0.5) == '0.5' and ti._cell_text(2) == '2'
    assert ti._cell_text(0.1 + 0.2) == '0.3' and ti._cell_text('>8') == '>8' and ti._cell_text(1e-7) == '1e-07'


# ---------------------------------------------------------------- structure of the table

def test_tabular_header_and_rows():
    check_header(['species', 'drug', '', ''])
    refused('the header repeats column mic, species; keep one column per name', check_header,
            ['Species', 'mic', 'species ', 'MIC'])
    assert checked_row(['a', 'b'], ['', ' '], 3) is None
    assert checked_row(['a', '', 'b'], ['1', ' ', '2'], 3) == {'a': '1', 'b': '2'}
    refused('table row 3 has 1 fields; the header has 2', checked_row, ['a', 'b'], ['1'], 3)
    refused('table row 7 contains data in an unnamed column', checked_row, ['a', ''], ['1', 'x'], 7)


def test_csv_dialects(tmp_path):
    tab = write(tmp_path, 'tab.csv', 'species\tdrug\tmic\nE. coli\tCIP\t1\n')
    assert ti.read_long_table(tab)[('E. coli', 'CIP', '')].readings == ['1']
    # the sniffer cannot decide (inconsistent rows): the comma dialect is used
    bad = write(tmp_path, 'bad.csv', 'species,drug,panel,mic\nE. coli;CIP,EU,1;2\n')
    refused('table row 2 has 3 fields; the header has 4', ti.read_long_table, bad)
    blank = write(tmp_path, 'blank.csv', 'species,drug,mic\n\nE. coli,CIP,1\n,,\nE. coli,CIP,2\n')
    cell = ti.read_long_table(blank)[('E. coli', 'CIP', '')]
    assert cell.readings == ['1', '2'] and cell.missing == 0


def _sniff_window_file(tmp_path, name, closing_quote_index):
    """A comma table whose one odd field `C;"x"` puts its closing quote at the given character index; the rest has no
    quote. The sniffer reads it as ';'-delimited only when that quote lies inside its sample."""
    header, filler, special = 'species,drug,mic\n', 'E. coli,CIP,1\n', 'E. coli,C;"x",1\n'
    offset = special.index('"x"') + 2                  # index of the closing quote within the special row
    room = closing_quote_index - offset - len(header)
    rows, extra = divmod(room, len(filler))
    text = header + filler * (rows - 1) + 'E' * (extra + 1) + filler[1:] + special + filler * 3
    assert text[closing_quote_index] == '"' and text[closing_quote_index - 2:closing_quote_index] == '"x'
    return write(tmp_path, name, text)


def test_csv_dialect_is_sniffed_from_the_first_65536_characters(tmp_path):
    inside = _sniff_window_file(tmp_path, 'inside.csv', 65535)
    refused('batch input requires columns species, drug and mic; missing: species, drug, mic', ti.read_long_table, inside)
    outside = _sniff_window_file(tmp_path, 'outside.csv', 65536)
    cells = ti.read_long_table(outside)
    assert cells[('E. coli', 'CIP', '')].readings == ['1'] * (len(cells[('E. coli', 'CIP', '')].readings))
    assert cells[('E. coli', 'C;"x"', '')].readings == ['1']


def test_csv_delimiters_are_comma_semicolon_and_tab_only(tmp_path):
    """A table separated by another character (here 'X') is not split by it: the comma dialect is used."""
    path = write(tmp_path, 'x.csv', 'speciesXdrugXmic\nE. coliXCIPX1\nE. coliXCIPX2\n')
    refused('batch input requires columns species, drug and mic; missing: species, drug, mic', ti.read_long_table, path)


def test_csv_text_details(tmp_path):
    """UTF-8 with a byte-order mark is read (the mark is not part of the first name); a quoted field keeps its
    CRLF line break (the file is opened with newline=''); an empty file and a repeated heading are refused."""
    bom = tmp_path / 'bom.csv'
    bom.write_bytes('﻿species,drug,mic\nE. coli,CIP,1\n'.encode('utf-8'))
    assert ti.read_long_table(bom)[('E. coli', 'CIP', '')].readings == ['1']
    crlf = tmp_path / 'crlf.csv'
    crlf.write_bytes(b'species,drug,mic\r\n"E.\r\ncoli",CIP,1\r\n')
    assert list(ti.read_long_table(crlf)) == [('E.\r\ncoli', 'CIP', '')]
    empty = tmp_path / 'empty.csv'
    empty.write_bytes(b'')
    refused('batch input requires columns species, drug and mic; missing: species, drug, mic', ti.read_long_table, empty)
    refused('the header repeats column mic; keep one column per name', ti.read_long_table,
            write(tmp_path, 'dup.csv', 'species,drug,mic,MIC\nE,CIP,1,2\n'))


def test_csv_refusals(tmp_path):
    refused('Excel .xls files are not read; save the sheet as .xlsx or CSV', ti.read_long_table, tmp_path / 'old.XLS')
    path = write(tmp_path, 'a.csv', 'species,drug,mic\nE. coli,CIP,1\n')
    refused('--sheet applies to Excel input only', ti.read_long_table, path, sheet='one')
    missing = tmp_path / 'absent.csv'
    error = refused(f'Cannot read batch input {missing}: {_os_error(missing)}', ti.read_long_table, missing)
    assert isinstance(error.__cause__, OSError)
    quote = write(tmp_path, 'q.csv', 'species,drug,mic\nE. coli,"CIP,1\n')
    with pytest.raises(TableValidationError, match='^' + re.escape(f'Cannot parse batch input {quote}: ')):
        ti.read_long_table(quote)
    latin = tmp_path / 'l.csv'
    latin.write_bytes('species,drug,mic\nE. coli\xe9,CIP,1\n'.encode('latin-1'))
    refused(f'{latin} is not UTF-8 text; save it as UTF-8 (in Excel: CSV UTF-8)', ti.read_long_table, latin)


def _os_error(path):
    try:
        open(path, newline='', encoding='utf-8-sig')
    except OSError as exc:
        return str(exc)


def test_columns_and_grouping(tmp_path):
    path = write(tmp_path, 'g.csv', 'Organism,Antimicrobial,Plate,MIC,Year,Farm,status\n'
                 'E. coli,CIP,P1,1,2020,f1,x\nE. coli,CIP,P1,2,2020,f1,x\nE. coli,CIP,P1,>4,2021,f2,x\nE. coli,CIP,P1,NA,2021,,x\n')
    cells = ti.read_long_table(path, group_by=['year'], unit_column='FARM')
    assert set(cells) == {('E. coli', 'CIP', 'P1', '2020'), ('E. coli', 'CIP', 'P1', '2021')}
    one, two = cells[('E. coli', 'CIP', 'P1', '2020')], cells[('E. coli', 'CIP', 'P1', '2021')]
    assert (one.readings, one.duplicates_removed, one.strata) == (['1'], 1, ('2020',))
    assert (two.readings, two.problems, two.missing) == (['>4'], {'MISSING_UNIT': 1}, 0)
    refused("--by 'status' clashes with an output column; rename it", ti.read_long_table, path, group_by=['status'])
    refused("--by 'MIC90' clashes with an output column; rename it", ti.read_long_table,
            write(tmp_path, 'r.csv', 'species,drug,mic,MIC90\nE. coli,CIP,1,a\n'), group_by=['MIC90'])
    refused('columns species, organism all name the species; keep one of them', ti.read_long_table,
            write(tmp_path, 'd.csv', 'species,organism,drug,mic\nE,E,CIP,1\n'))
    refused('batch input requires columns species, drug and mic; missing: drug, mic', ti.read_long_table,
            write(tmp_path, 'm.csv', 'species,x\nE,1\n'))
    refused('batch input requires columns species and one column per drug (--wide); missing: species', ti.read_long_table,
            write(tmp_path, 'w.csv', 'CIP,ERY\n1,2\n'), wide=True)


def test_reserved_columns():
    """The names of the version 1 batch table, written out: 22 base columns, the five percentile labels and nine
    suffixed columns for each label."""
    base = {'species', 'drug', 'panel', 'status', 'reason', 'n', 'n_readings', 'missing_readings', 'duplicates_removed',
            'independence', 'problem_rows', 'concentrations', 'concentrations_source', 'filled_concentrations', 'counts',
            'share_above_top', 'reach', 'share_above_min', 'concentration_aliases', 'range (mg/l)', 'range source',
            '% above top'}
    labels = ('mic50', 'mic90', 'p95', 'p99', 'p99.9')
    suffixes = ('above_pvalue', 'inside_pvalue', 'above_lowest_pvalue', 'bounded', 'set', 'range', 'report_as',
                'isolates_needed', 'point_release')
    expected = base | set(labels) | {f'{label}_{suffix}' for label in labels for suffix in suffixes}
    assert ti.RESERVED_COLUMNS == expected and len(expected) == 22 + 5 + 5 * 9


@pytest.mark.parametrize('species,drug', [('Species', 'Drug'), ('ORGANISM', 'antimicrobial'), ('species', 'Agent'),
                                          ('species', 'antibiotic')])
def test_column_aliases(tmp_path, species, drug):
    path = write(tmp_path, 'a.csv', f'{species},{drug},Plate,MIC\nE. coli,CIP,P1,1\n')
    cell = ti.read_long_table(path)[('E. coli', 'CIP', 'P1')]
    assert cell.readings == ['1']


@pytest.mark.parametrize('column', ['mic_unit', 'mic_units', 'concentration_unit', 'unit', 'units', 'MIC_Unit'])
def test_every_mic_unit_column_is_checked(tmp_path, column):
    good = write(tmp_path, 'g.csv', f'species,drug,mic,{column}\nE,CIP,1,mg/L\nE,CIP,2,mcg/mL\n')
    assert ti.read_long_table(good)[('E', 'CIP', '')].readings == ['1', '2']
    bad = write(tmp_path, 'b.csv', f'species,drug,mic,{column}\nE,CIP,1,mg/L\nE,CIP,2,g/L\n')
    refused(f"unsupported or missing MIC unit in '{column}'; use mg/L or ug/mL", ti.read_long_table, bad)


def test_wide_tables(tmp_path):
    path = write(tmp_path, 'w.csv', 'species,panel,farm,year,CIP,ERY\nE. coli,P,f1,2020,1,>8\nE. coli,P,f2,2020,NA,2\n')
    cells = ti.read_long_table(path, wide=True, group_by=['year'], unit_column='farm')
    assert sorted(cells) == [('E. coli', 'CIP', 'P', '2020'), ('E. coli', 'ERY', 'P', '2020')]
    assert cells[('E. coli', 'ERY', 'P', '2020')].readings == ['>8', '2']
    assert cells[('E. coli', 'CIP', 'P', '2020')].missing == 1
    chosen = ti.read_long_table(path, wide=True, drug_columns=[' ery '])
    assert sorted(chosen) == [('E. coli', 'ERY', 'P')]
    refused('drug columns not in the input: TET, AMP', ti.read_long_table, path, wide=True, drug_columns=['TET', 'CIP', 'AMP'])
    only = write(tmp_path, 'o.csv', 'species,panel,year\nE. coli,P,2020\n')
    refused('--wide input has no drug columns', ti.read_long_table, only, wide=True, group_by=['year'])
    trailing = write(tmp_path, 't.csv', 'species,CIP,\nE. coli,1,\n')
    assert sorted(ti.read_long_table(trailing, wide=True)) == [('E. coli', 'CIP', '')]


def test_empty_species_drug_and_panel_fields_stay_empty(tmp_path):
    """An empty field is an empty name (the cell is refused later with a named reason), not a placeholder."""
    path = write(tmp_path, 'e.csv', 'species,drug,panel,mic\n,CIP,P,1\nE,,P,2\nE,CIP,,4\nE,CIP,P,8\n')
    assert sorted(ti.read_long_table(path)) == [('', 'CIP', 'P'), ('E', '', 'P'), ('E', 'CIP', ''), ('E', 'CIP', 'P')]


def test_wide_rows_count_unit_problems_for_every_drug(tmp_path):
    """With --unit-column, a row without a unit is counted as a problem in each drug's cell, and a repeated unit as a
    removed duplicate in each drug's cell."""
    path = write(tmp_path, 'w.csv', 'species,farm,CIP,ERY\nE,f1,1,2\nE,,1,2\nE,f1,4,8\nE,f2,1,2\n')
    cells = ti.read_long_table(path, wide=True, drug_columns=['CIP', 'ERY'], unit_column='farm')
    for drug, readings in (('CIP', ['1', '1']), ('ERY', ['2', '2'])):
        c = cells[('E', drug, '')]
        assert (c.readings, c.problems, c.duplicates_removed) == (readings, {'MISSING_UNIT': 1}, 1), drug


def test_long_tables_ignore_drug_columns(tmp_path):
    """drug_columns belongs to wide tables; a long table is read by its drug column alone."""
    path = write(tmp_path, 'l.csv', 'species,drug,mic,note\nE,CIP,1,x\n')
    assert list(ti.read_long_table(path, drug_columns=['nosuch'])) == [('E', 'CIP', '')]


def test_mic_unit_columns(tmp_path):
    ok = write(tmp_path, 'u.csv', 'species,drug,mic,mic_unit,units\nE,CIP,1,mg/L,µg/mL\nE,CIP,2,UG / ML,mcg/ml\nE,CIP,4,μg/ml,MG/L\n')
    assert ti.read_long_table(ok)[('E', 'CIP', '')].readings == ['1', '2', '4']
    refused("unsupported or missing MIC unit in 'units'; use mg/L or ug/mL", ti.read_long_table,
            write(tmp_path, 'v.csv', 'species,drug,mic,mic_unit,units\nE,CIP,1,mg/L,\n'))
    # a unit column named by --unit-column is the sampling unit, not a MIC unit
    sampling = write(tmp_path, 's.csv', 'species,drug,mic,unit\nE,CIP,1,farm1\nE,CIP,2,farm1\n')
    cell = ti.read_long_table(sampling, unit_column='unit')[('E', 'CIP', '')]
    assert cell.readings == ['1'] and cell.duplicates_removed == 1
    refused("--unit-column 'farm' is not a column of the input", ti.read_long_table, sampling, unit_column='farm')
    refused("--by 'year' is not a column of the input", ti.read_long_table, sampling, group_by=['year'])


def test_normalise_panels():
    assert ti._normalise_panels(None) is None
    assert ti._normalise_panels({' Plate ': {'CIP': [1, 2]}, 'other': {}}) == {'plate': {'cip': [1, 2]}, 'other': {}}
    message = '--panels must map each panel name to an object of drug -> concentrations'
    refused(message, ti._normalise_panels, [1, 2])
    refused(message, ti._normalise_panels, {'P': [1, 2]})
    refused('--panels declares P/cip twice (names differ only in case)', ti._normalise_panels, {'P': {'CIP': [1], 'cip': [2]}})
    refused(message, ti._normalise_panels, {'P': {'CIP': [1, 2]}, 'Q': [1, 2]})
    assert ti._key(' Ab C ') == 'ab c'


def test_batch_cell_defaults():
    cell = ti.BatchCell('s', 'd', 'p')
    assert (cell.strata, cell.readings, cell.missing, cell.problems, cell.duplicates_removed) == ((), [], 0, {}, 0)
    assert ti.QUANTILE_LABELS == {0.5: 'MIC50', 0.9: 'MIC90', 0.95: 'P95', 0.99: 'P99', 0.999: 'P99.9'}


# ---------------------------------------------------------------- Excel

openpyxl = pytest.importorskip('openpyxl')


def book(tmp_path, rows, name='lab.xlsx', title='MIC'):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = title
    for row in rows:
        ws.append(row)
    path = tmp_path / name
    wb.save(path)
    return path


def test_excel_macro_workbook_extension(tmp_path):
    """.xlsm is read as Excel (not as CSV text)."""
    path = book(tmp_path, [['species', 'drug', 'mic'], ['E. coli', 'CIP', 0.5]], name='lab.XLSM')
    assert ti.read_long_table(path)[('E. coli', 'CIP', '')].readings == ['0.5']


def test_excel_values_and_empty_rows(tmp_path):
    path = book(tmp_path, [['species', 'drug', 'mic'], ['E. coli', 'CIP', 0.5], [None, None, None], ['E. coli', 'CIP', '>8'],
                           ['E. coli', 'CIP', 0.1 + 0.2]])
    cell = ti.read_long_table(path)[('E. coli', 'CIP', '')]
    assert cell.readings == ['0.5', '>8', '0.3']
    assert ti.read_long_table(path, sheet='MIC')[('E. coli', 'CIP', '')].readings == ['0.5', '>8', '0.3']
    refused(f"sheet 'other' not in {path}: ['MIC']", ti.read_long_table, path, sheet='other')


def test_excel_formulas(tmp_path):
    header = book(tmp_path, [['species', '=CONCAT("dr","ug")', 'mic'], ['E', 'CIP', 1]], 'h.xlsx')
    refused('table row 1 contains a formula in the header; save values', ti.read_long_table, header)
    unnamed = book(tmp_path, [['species', 'drug', 'mic', None], ['E', 'CIP', 1, '=1+1']], 'u.xlsx')
    refused('table row 2 contains a formula in an unnamed column', ti.read_long_table, unnamed)
    uncached = book(tmp_path, [['species', 'drug', 'mic'], ['E', 'CIP', '=1+1']], 'c.xlsx')
    refused('table row 2 has a formula without a cached value; recalculate the workbook and save values before analysis',
            ti.read_long_table, uncached)
    # the same formula with a cached value (as Excel saves it) is read as its value
    cached = tmp_path / 'cached.xlsx'
    with zipfile.ZipFile(uncached) as src, zipfile.ZipFile(cached, 'w') as dst:
        for item in src.infolist():
            data = src.read(item.filename)
            if item.filename == 'xl/worksheets/sheet1.xml':
                text = data.decode('utf-8')
                assert '<f>1+1</f><v></v>' in text or '<f>1+1</f><v />' in text or '<f>1+1</f>' in text
                text = re.sub(r'<f>1\+1</f>(<v\s*/>|<v></v>)?', '<f>1+1</f><v>2</v>', text)
                data = text.encode('utf-8')
            dst.writestr(item, data)
    assert ti.read_long_table(cached)[('E', 'CIP', '')].readings == ['2']


def test_excel_unreadable_and_without_openpyxl(tmp_path, monkeypatch):
    fake = tmp_path / 'fake.xlsx'
    fake.write_bytes(b'not a zip file')
    with pytest.raises(TableValidationError, match='^' + re.escape(f'Cannot read Excel input {fake}: ')):
        ti.read_long_table(fake)
    good = book(tmp_path, [['species', 'drug', 'mic'], ['E', 'CIP', 1]], 'g.xlsx')
    real = openpyxl.load_workbook
    calls = []

    def second_fails(*args, **kwargs):
        calls.append(kwargs.get('data_only'))
        if len(calls) == 2:
            raise OSError('changed on disk')
        return real(*args, **kwargs)
    monkeypatch.setattr(openpyxl, 'load_workbook', second_fails)
    refused(f'Cannot read Excel input {good}: changed on disk', ti.read_long_table, good)
    assert calls == [True, False]
    monkeypatch.setattr(openpyxl, 'load_workbook', real)
    assert ti.read_long_table(good)[('E', 'CIP', '')].readings == ['1']
    monkeypatch.setitem(sys.modules, 'openpyxl', None)
    refused('Excel input needs openpyxl; install it with: pip install panel-mic[excel]', ti.read_long_table, good)


def test_excel_first_sheet_empty_sheet_and_structure(tmp_path):
    """Without --sheet the first sheet is read; an empty sheet has no columns; a repeated heading and data under an
    empty heading are refused with the row number."""
    wb = openpyxl.Workbook()
    first = wb.active
    first.title = 'one'
    first.append(['species', 'drug', 'mic'])
    first.append(['E', 'CIP', 1])
    second = wb.create_sheet('two')
    second.append(['species', 'drug', 'mic'])
    second.append(['E', 'ERY', 2])
    path = tmp_path / 'two.xlsx'
    wb.save(path)
    assert list(ti.read_long_table(path)) == [('E', 'CIP', '')]
    empty = openpyxl.Workbook()
    empty.save(tmp_path / 'empty.xlsx')
    refused('batch input requires columns species, drug and mic; missing: species, drug, mic', ti.read_long_table,
            tmp_path / 'empty.xlsx')
    refused('the header repeats column drug; keep one column per name', ti.read_long_table,
            book(tmp_path, [['species', 'drug', 'Drug', 'mic'], ['E', 'CIP', 'CIP', 1]], 'dup.xlsx'))
    refused('table row 3 contains data in an unnamed column', ti.read_long_table,
            book(tmp_path, [['species', 'drug', 'mic', None], ['E', 'CIP', 1, None], ['E', 'CIP', 2, 'x']], 'unnamed.xlsx'))


def test_excel_workbooks_are_closed(tmp_path, monkeypatch):
    """Both workbooks (values and formulas) are closed after reading, after a refusal inside the sheet, and the first
    one when the second cannot be opened."""
    real = openpyxl.load_workbook
    opened = []

    def spy(*args, **kwargs):
        wb = real(*args, **kwargs)
        record = {'data_only': kwargs.get('data_only'), 'closed': False}
        original_close = wb.close

        def close():
            record['closed'] = True
            original_close()
        wb.close = close
        opened.append(record)
        return wb
    monkeypatch.setattr(openpyxl, 'load_workbook', spy)
    good = book(tmp_path, [['species', 'drug', 'mic'], ['E', 'CIP', 1]], 'g.xlsx')
    ti.read_long_table(good)
    assert opened == [{'data_only': True, 'closed': True}, {'data_only': False, 'closed': True}]
    opened.clear()
    refused(f"sheet 'nosuch' not in {good}: ['MIC']", ti.read_long_table, good, sheet='nosuch')
    assert [r['closed'] for r in opened] == [True, True]
    opened.clear()

    def second_fails(*args, **kwargs):
        if opened:
            raise OSError('second open failed')
        return spy(*args, **kwargs)
    monkeypatch.setattr(openpyxl, 'load_workbook', second_fails)
    refused(f'Cannot read Excel input {good}: second open failed', ti.read_long_table, good)
    assert opened == [{'data_only': True, 'closed': True}]


def test_excel_wide_matches_csv(tmp_path):
    rows = [['species', 'panel', 'CIP', 'ERY'], ['E', 'P', 1, '>8'], ['E', 'P', None, 2]]
    xlsx = book(tmp_path, rows, 'w.xlsx')
    text = io.StringIO()
    csv.writer(text, lineterminator='\n').writerows([['' if v is None else v for v in r] for r in rows])
    path = write(tmp_path, 'w.csv', text.getvalue())
    a, b = (ti.read_long_table(p, wide=True, drug_columns=['CIP', 'ERY']) for p in (xlsx, path))
    assert a == b and a[('E', 'CIP', 'P')].missing == 1


def test_table_errors_are_panel_mic_errors():
    assert issubclass(TableValidationError, PanelMICError) and not issubclass(TableValidationError, ValueError)
    assert json.dumps(sorted(ti._COLUMN_ALIASES)) == '["drug", "mic", "panel", "species"]'
