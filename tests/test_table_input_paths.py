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


NAMES = {'species': 'species: species, organism', 'drug': 'drug: drug, antimicrobial, agent, antibiotic',
         'mic': 'MIC readings: mic, mic value, mic result, result'}
WORDS = {'species': 'species', 'drug': 'drug', 'mic': 'MIC readings'}


def required(missing, found, wide=False):
    """The refusal for columns that are not in the table: what is missing, what the file has, what to do ({f} stands
    for the file)."""
    if wide:
        return ('{f} has no column for the species (columns found: ' + found + '). With --wide the table needs a '
                'species column and one column per drug.')
    if len(missing) == 3:
        return ('{f}: none of the first 20 rows names the columns Panel-MIC needs (row 1 holds: ' + found + '). The row '
                'of column names needs a species, a drug and an MIC column; name a column that is not recognised with '
                '--column ROLE=NAME.')
    if missing == ['mic']:
        return ('{f} has no column of MIC readings (columns found: ' + found + '). Accepted names: mic, mic value, mic '
                'result, result. Name the column with --mic-column NAME.')
    words = [WORDS[m] for m in missing]
    fields = ', '.join(words[:-1]) + ' and ' + words[-1] if len(words) > 1 else words[0]
    return ('{f} has no column for the ' + fields + ' (columns found: ' + found + '). Accepted names: '
            + '; '.join(NAMES[m] for m in missing) + '. Name the column with --column ROLE=NAME.')


def refused(message, call, *args, **kwargs):
    """The refusal has exactly this message; {f} in it stands for the file given to the call."""
    if '{f}' in message:
        message = message.replace('{f}', str(args[0]))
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
    ('5.', None), ('abc', None), ('', None), ('2 mm', None), ('=>2', ('>=', 2.0, None)), ('= >2', None), ('> =2', None),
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
    for token in (None, '', '  ', 'NA', 'na', 'N/A', 'nd', 'NT', '-', '--', '–', '—', '.', 'null', 'None', 'NaN',
                  'not tested', ' Not  tested ', 'n.t.'):
        assert ti.is_missing(token)
    for token in ('0', '0.5', 'n', '---', 'N.T', 'n. t.', '#N/A'):
        assert not ti.is_missing(token)
    assert ti.MISSING_TOKENS == frozenset({'', 'na', 'n/a', 'nd', 'nt', '-', '--', '–', '—', '.', 'null', 'none', 'nan',
                                           'not tested', 'n.t.'})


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
    check_header(['species', 'drug', '', ''], 'f.csv', 1)
    refused('f.csv: row 2 names the column mic, species more than once. Keep one column for each name.', check_header,
            ['Species', 'mic', 'species ', 'MIC'], 'f.csv', 2)
    assert checked_row(['a', 'b'], ['', ' '], 3, 'f.csv', 1) is None
    assert checked_row(['a', '', 'b'], ['1', ' ', '2'], 3, 'f.csv', 1) == {'a': '1', 'b': '2'}
    refused('f.csv, row 3: 1 fields, but row 1 names 2 columns. Check the quotes and separators of row 3.', checked_row,
            ['a', 'b'], ['1'], 3, 'f.csv', 1)
    refused('f.csv, row 7: a value stands in a column that has no name in row 2. Name the column or delete the value.',
            checked_row, ['a', ''], ['1', 'x'], 7, 'f.csv', 2)


def test_csv_dialects(tmp_path):
    tab = write(tmp_path, 'tab.csv', 'species\tdrug\tmic\nE. coli\tCIP\t1\n')
    assert ti.read_long_table(tab)[('E. coli', 'CIP', '')].readings == ['1']
    # the separator is that of the row of column names (commas): the second row has 3 fields
    bad = write(tmp_path, 'bad.csv', 'species,drug,panel,mic\nE. coli;CIP,EU,1;2\n')
    refused('{f}, row 2: 3 fields, but row 1 names 4 columns. Check the quotes and separators of row 2.',
            ti.read_long_table, bad)
    blank = write(tmp_path, 'blank.csv', 'species,drug,mic\n\nE. coli,CIP,1\n,,\nE. coli,CIP,2\n')
    cell = ti.read_long_table(blank)[('E. coli', 'CIP', '')]
    assert cell.readings == ['1', '2'] and cell.missing == 0


def test_the_separator_is_that_of_the_row_of_column_names(tmp_path):
    """Tab if the row of column names holds one outside quotes, else semicolon, else comma: a tab file
    whose header says "MIC, mg/L" is read with tabs and that column is the MIC column (the comma before the unit counts
    as a space), and a semicolon in a quoted name does not count."""
    tab = write(tmp_path, 't.csv', 'species\tdrug\tMIC, mg/L\nE. coli\tCIP\t1,5\n')
    assert ti.read_long_table(tab, mic_column='MIC, mg/L')[('E. coli', 'CIP', '')].readings == ['1,5']
    assert ti.read_long_table(tab)[('E. coli', 'CIP', '')].readings == ['1,5']
    other = write(tmp_path, 'o.csv', 'species\tdrug\tMIC, comment\nE. coli\tCIP\t1,5\n')
    refused('{f} has no column of MIC readings (columns found: species, drug, MIC, comment). The column MIC, comment '
            'looks like the readings: name it with --mic-column "MIC, comment".', ti.read_long_table, other)
    quoted = write(tmp_path, 'q.csv', '"spe;cies",drug,mic,species\nx,CIP,1,E. coli\n')
    assert ti.read_long_table(quoted)[('E. coli', 'CIP', '')].readings == ['1']
    spaced = write(tmp_path, 's.csv', 'species,drug,mic\nE. coli,CIP, "8"\n')
    assert ti.read_long_table(spaced)[('E. coli', 'CIP', '')].readings == ['8']


def test_csv_delimiters_are_comma_semicolon_and_tab_only(tmp_path):
    """A table separated by another character (here 'X') is not split by it: the comma dialect is used."""
    path = write(tmp_path, 'x.csv', 'speciesXdrugXmic\nE. coliXCIPX1\nE. coliXCIPX2\n')
    refused(required(['species', 'drug', 'mic'], 'speciesXdrugXmic'), ti.read_long_table, path)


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
    refused(required(['species', 'drug', 'mic'], 'none'), ti.read_long_table, empty)
    refused('{f}: row 1 names the column mic more than once. Keep one column for each name.', ti.read_long_table,
            write(tmp_path, 'dup.csv', 'species,drug,mic,MIC\nE,CIP,1,2\n'))


def test_csv_refusals(tmp_path):
    refused('{f} is an old Excel file (.xls). Save it as .xlsx, or as "CSV UTF-8", and run again.', ti.read_long_table,
            tmp_path / 'old.XLS')
    path = write(tmp_path, 'a.csv', 'species,drug,mic\nE. coli,CIP,1\n')
    refused('--sheet applies to an Excel workbook (.xlsx); {f} is not one.', ti.read_long_table, path, sheet='one')
    missing = tmp_path / 'absent.csv'
    error = refused('{f}: file not found. Check the name and the folder.', ti.read_long_table, missing)
    assert isinstance(error.__cause__, OSError)
    quote = write(tmp_path, 'q.csv', 'species,drug,mic\nE. coli,"CIP,1\n')
    unpaired = ('{f}, row 2: a double quote is not closed, or text follows a closing quote. Put a cell that holds '
                'quotes, separators or line breaks in double quotes, with each quote inside written twice.')
    refused(unpaired, ti.read_long_table, quote)
    after = write(tmp_path, 'a2.csv', 'species,drug,mic\nE. coli,"CIP"x,1\n')
    refused(unpaired, ti.read_long_table, after)
    latin = tmp_path / 'l.csv'
    latin.write_bytes('species,drug,mic\nE. coli\xe9,CIP,1\n'.encode('latin-1'))
    refused('{f} is not UTF-8 text. In Excel use Save As, "CSV UTF-8 (Comma delimited)", and run again.',
            ti.read_long_table, latin)
    utf16 = tmp_path / 'u.csv'
    utf16.write_bytes('species\tdrug\tmic\n'.encode('utf-16'))
    refused('{f} is saved as UTF-16 text (Excel "Unicode Text"). Save it again as "CSV UTF-8" or "Text (Tab '
            'delimited)", or paste the cells.', ti.read_long_table, utf16)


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
    refused('--by status: the name clashes with a column of the results table. Rename the column.', ti.read_long_table,
            path, group_by=['status'])
    refused('--by MIC90: the name clashes with a column of the results table. Rename the column.', ti.read_long_table,
            write(tmp_path, 'r.csv', 'species,drug,mic,MIC90\nE. coli,CIP,1,a\n'), group_by=['MIC90'])
    refused('{f}: the columns species, organism all name the species. Keep one of them, or name the right one with '
            '--column species=NAME.', ti.read_long_table, write(tmp_path, 'd.csv', 'species,organism,drug,mic\nE,E,CIP,1\n'))
    refused(required(['drug', 'mic'], 'species, x'), ti.read_long_table,
            write(tmp_path, 'm.csv', 'species,x\nE,1\n'))
    refused(required(['species'], 'CIP, ERY', wide=True), ti.read_long_table,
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
    refused('{f}, row 3: the MIC unit in column ' + column + ' is missing or is not mg/L or µg/mL. Convert the readings '
            'to mg/L.', ti.read_long_table, bad)


def test_wide_tables(tmp_path):
    path = write(tmp_path, 'w.csv', 'species,panel,farm,year,CIP,ERY\nE. coli,P,f1,2020,1,>8\nE. coli,P,f2,2020,NA,2\n')
    cells = ti.read_long_table(path, wide=True, group_by=['year'], unit_column='farm')
    assert sorted(cells) == [('E. coli', 'CIP', 'P', '2020'), ('E. coli', 'ERY', 'P', '2020')]
    assert cells[('E. coli', 'ERY', 'P', '2020')].readings == ['>8', '2']
    assert cells[('E. coli', 'CIP', 'P', '2020')].missing == 1
    chosen = ti.read_long_table(path, wide=True, drug_columns=[' ery '])
    assert sorted(chosen) == [('E. coli', 'ERY', 'P')]
    refused('--drug-column TET: {f} has no such column (columns found: species, panel, farm, year, CIP, ERY).',
            ti.read_long_table, path, wide=True, drug_columns=['TET', 'CIP', 'AMP'])
    only = write(tmp_path, 'o.csv', 'species,panel,year\nE. coli,P,2020\n')
    refused('{f}: --wide found no column of readings of a drug. Name them with --drug-column.', ti.read_long_table,
            only, wide=True, group_by=['year'])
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
    refused('{f}, row 2: the MIC unit in column units is missing or is not mg/L or µg/mL. Convert the readings to mg/L.',
            ti.read_long_table, write(tmp_path, 'v.csv', 'species,drug,mic,mic_unit,units\nE,CIP,1,mg/L,\n'))
    # a unit column named by --unit-column is the sampling unit, not a MIC unit
    sampling = write(tmp_path, 's.csv', 'species,drug,mic,unit\nE,CIP,1,farm1\nE,CIP,2,farm1\n')
    cell = ti.read_long_table(sampling, unit_column='unit')[('E', 'CIP', '')]
    assert cell.readings == ['1'] and cell.duplicates_removed == 1
    refused('--isolate-column farm: {f} has no such column (columns found: species, drug, mic, unit).',
            ti.read_long_table, sampling, unit_column='farm')
    refused('--by year: {f} has no such column (columns found: species, drug, mic, unit).', ti.read_long_table,
            sampling, group_by=['year'])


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
    refused('{f} has no sheet "other" (sheets: MIC).', ti.read_long_table, path, sheet='other')


def test_excel_formulas(tmp_path):
    header = book(tmp_path, [['species', '=CONCAT("dr","ug")', 'mic'], ['E', 'CIP', 1]], 'h.xlsx')
    refused('{f}, row 1: the column names hold a formula. Write the names as text.', ti.read_long_table, header)
    unnamed = book(tmp_path, [['species', 'drug', 'mic', None], ['E', 'CIP', 1, '=1+1']], 'u.xlsx')
    refused('{f}, row 2: a formula stands in a column without a name. Delete it or name the column.',
            ti.read_long_table, unnamed)
    beyond = book(tmp_path, [['species', 'drug', 'mic'], ['E', 'CIP', 1, '=1+1']], 'b.xlsx')
    refused('{f}, row 2: a formula stands in a column without a name. Delete it or name the column.',
            ti.read_long_table, beyond)
    uncached = book(tmp_path, [['species', 'drug', 'mic'], ['E', 'CIP', '=1+1']], 'c.xlsx')
    refused('{f}, row 2, column mic: a formula without a saved value. Open the file in Excel, save it, and run again.',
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
    refused('{f} is not an Excel workbook (.xlsx). Save the sheet as .xlsx or as "CSV UTF-8".', ti.read_long_table, fake)
    good = book(tmp_path, [['species', 'drug', 'mic'], ['E', 'CIP', 1]], 'g.xlsx')
    real = openpyxl.load_workbook
    calls = []

    def second_fails(*args, **kwargs):
        calls.append(kwargs.get('data_only'))
        if len(calls) == 2:
            raise OSError('changed on disk')
        return real(*args, **kwargs)
    monkeypatch.setattr(openpyxl, 'load_workbook', second_fails)
    refused('{f} cannot be read as an Excel workbook (changed on disk). Save it again as .xlsx or as "CSV UTF-8".',
            ti.read_long_table, good)
    assert calls == [True, False]
    monkeypatch.setattr(openpyxl, 'load_workbook', real)
    assert ti.read_long_table(good)[('E', 'CIP', '')].readings == ['1']
    monkeypatch.setitem(sys.modules, 'openpyxl', None)
    refused('reading or writing .xlsx needs openpyxl. Install it with: pip install "panel-mic[excel]"',
            ti.read_long_table, good)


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
    refused(required(['species', 'drug', 'mic'], 'none'), ti.read_long_table,
            tmp_path / 'empty.xlsx')
    refused('{f}: row 1 names the column drug more than once. Keep one column for each name.', ti.read_long_table,
            book(tmp_path, [['species', 'drug', 'Drug', 'mic'], ['E', 'CIP', 'CIP', 1]], 'dup.xlsx'))
    refused('{f}, row 3: a value stands in a column that has no name in row 1. Name the column or delete the value.',
            ti.read_long_table,
            book(tmp_path, [['species', 'drug', 'mic', None], ['E', 'CIP', 1, None], ['E', 'CIP', 2, 'x']], 'unnamed.xlsx'))
    refused('{f}, row 2: a value stands in a column that has no name in row 1. Name the column or delete the value.',
            ti.read_long_table, book(tmp_path, [['species', 'drug', 'mic'], ['E', 'CIP', 1, 'x']], 'wider.xlsx'))


WORKSHEET = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet'
CHARTSHEET = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships/chartsheet'
NOT_WORKBOOK = '{f} is not an Excel workbook (.xlsx). Save the sheet as .xlsx or as "CSV UTF-8".'


def parts_of(path):
    with zipfile.ZipFile(path) as z:
        return {name: z.read(name) for name in z.namelist()}


def archive(tmp_path, name, parts):
    """A zip archive with these parts (text or bytes), compressed as Excel compresses them."""
    path = tmp_path / name
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        for part, data in parts.items():
            z.writestr(part, data)
    return path


def central_flag(path, part, bit):
    """Set a bit of the general-purpose flags of ``part`` in the central directory (bit 0: the part is encrypted)."""
    data = bytearray(path.read_bytes())
    at = data.find(b'PK\x01\x02')
    while at >= 0:
        length = int.from_bytes(data[at + 28:at + 30], 'little')
        if data[at + 46:at + 46 + length] == part.encode():
            data[at + 8] |= bit
        at = data.find(b'PK\x01\x02', at + 4)
    path.write_bytes(bytes(data))


def spoil_data(path, part):
    """Replace the compressed data of ``part`` by bytes that are no deflate stream (a reserved block type)."""
    data = bytearray(path.read_bytes())
    with zipfile.ZipFile(path) as z:
        info = z.getinfo(part)
    at = info.header_offset + 30 + int.from_bytes(data[info.header_offset + 26:info.header_offset + 28], 'little') \
        + int.from_bytes(data[info.header_offset + 28:info.header_offset + 30], 'little')
    data[at:at + info.compress_size] = b'\x07' * info.compress_size
    path.write_bytes(bytes(data))


def workbook_xml(sheets):
    return ('<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>' + sheets
            + '</sheets></workbook>')


def relationships_xml(*items):
    return ('<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            + ''.join(f'<Relationship Id="{i}" Type="{t}" Target="{target}"/>' for i, t, target in items)
            + '</Relationships>')


def test_damaged_workbooks_give_the_words_of_the_page(tmp_path, monkeypatch, capsys):
    """A file that is not an Excel workbook, or a damaged one, stops with the words of the calculator page (which reads
    the archive itself and cannot give the texts of openpyxl): the readings, a panel table and the command line."""
    from panel_mic import cli, panel_table, shared
    text = write(tmp_path, 'bad.xlsx', 'species,drug,mic\nE,CIP,1\n')
    noise = tmp_path / 'noise.xlsx'
    noise.write_bytes(bytes(range(256)) * 3)
    empty = tmp_path / 'empty.xlsx'
    empty.write_bytes(b'')
    good = book(tmp_path, [['species', 'drug', 'mic'], ['E', 'CIP', 1]], 'good.xlsx')
    parts = parts_of(good)
    truncated = tmp_path / 'truncated.xlsx'
    truncated.write_bytes(good.read_bytes()[:len(good.read_bytes()) // 2])
    other_zip = archive(tmp_path, 'other.xlsx', {'word/document.xml': '<w/>'})
    for path in (text, noise, empty, truncated, other_zip):
        refused(NOT_WORKBOOK, ti.read_long_table, path)
        refused(NOT_WORKBOOK, panel_table.read_panel_table, path)
    no_sheet = archive(tmp_path, 'nosheet.xlsx', {k: v for k, v in parts.items() if k != 'xl/worksheets/sheet1.xml'})
    refused('{f} is damaged: the sheet MIC is missing. Save it again, or as "CSV UTF-8".', ti.read_long_table, no_sheet)
    for name, changed in (('norels.xlsx', {'xl/_rels/workbook.xml.rels': None}),
                          ('nolist.xlsx', {'xl/workbook.xml': parts['xl/workbook.xml'].replace(b'<sheet ', b'<sheetX ')}),
                          ('cut.xlsx', {'xl/workbook.xml': parts['xl/workbook.xml'][:parts['xl/workbook.xml'].find(b'<sheets>')]})):
        spoiled = {k: v for k, v in {**parts, **changed}.items() if v is not None}
        refused('{f} has no worksheet.', ti.read_long_table, archive(tmp_path, name, spoiled))
    locked = archive(tmp_path, 'locked.xlsx', parts)
    central_flag(locked, 'xl/workbook.xml', 1)
    refused('{f} is password protected. Save an unprotected copy as .xlsx or as "CSV UTF-8".', ti.read_long_table, locked)
    # a sound archive that the page reads (it reads the styles with its own expressions) but openpyxl cannot open: the
    # reason of openpyxl
    styles = archive(tmp_path, 'styles.xlsx', {**parts, 'xl/styles.xml': '<styleSheet'})
    with pytest.raises(TableValidationError, match='^' + re.escape(f'{styles} cannot be read as an Excel workbook (')):
        ti.read_long_table(styles)
    garbled = archive(tmp_path, 'garbled.xlsx', parts)
    spoil_data(garbled, 'xl/workbook.xml')
    refused(NOT_WORKBOOK, ti.read_long_table, garbled)
    refused(NOT_WORKBOOK, panel_table.read_panel_table, garbled)
    # the command line says what the page says, with the file as given
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit) as info:
        cli.main(['analyse', 'bad.xlsx', '--panels', 'bad.xlsx'])
    assert info.value.code == 2
    assert capsys.readouterr().err == 'Panel-MIC: ' + shared.message('not_workbook', file='bad.xlsx') + '\n'


def damage(path, part, how):
    """The archive at ``path`` with ``part`` damaged in one way (the local header at its offset, the directory entry
    of the same name): its CRC-32 changed in both headers ('crc') or in the directory only ('crc_directory'); its data
    replaced by bytes that are no deflate stream ('data') or their second half zeroed ('cut'); its compressed size one
    byte short ('short'), four bytes long, so that the next header follows the stream ('long'), or beyond the end of
    the file ('beyond'); its size one byte more ('size_up') or less ('size_down'); its name in the local header
    ('name') or the signature of the local header ('magic') changed; its offset at the end of the file ('offset');
    marked encrypted ('lock'); its compression method 9, which zipfile does not unpack ('method')."""
    data = bytearray(path.read_bytes())
    with zipfile.ZipFile(path) as z:
        info = z.getinfo(part)
    local = info.header_offset
    start = local + 30 + int.from_bytes(data[local + 26:local + 28], 'little') \
        + int.from_bytes(data[local + 28:local + 30], 'little')

    def directory(offset, width, change):
        at = data.find(b'PK\x01\x02')
        while at >= 0:
            length = int.from_bytes(data[at + 28:at + 30], 'little')
            if data[at + 46:at + 46 + length] == part.encode():
                value = int.from_bytes(data[at + offset:at + offset + width], 'little')
                data[at + offset:at + offset + width] = change(value).to_bytes(width, 'little')
            at = data.find(b'PK\x01\x02', at + 4)
    if how in ('crc', 'crc_directory'):
        directory(16, 4, lambda v: v ^ 0xFF)
        if how == 'crc':
            data[local + 14] ^= 0xFF
    elif how == 'data':
        data[start:start + info.compress_size] = b'\x07' * info.compress_size
    elif how == 'cut':
        half = info.compress_size // 2
        data[start + half:start + info.compress_size] = bytes(info.compress_size - half)
    else:
        offset, width, change = {'short': (20, 4, lambda v: v - 1), 'long': (20, 4, lambda v: v + 4),
                                 'beyond': (20, 4, lambda v: v + len(data)), 'size_up': (24, 4, lambda v: v + 1),
                                 'size_down': (24, 4, lambda v: v - 1), 'offset': (42, 4, lambda v: len(data) - 10),
                                 'lock': (8, 2, lambda v: v | 1), 'method': (10, 2, lambda v: 9),
                                 'name': (None, 0, None), 'magic': (None, 0, None)}[how]
        if offset is not None:
            directory(offset, width, change)
        if how == 'name':
            data[local + 30] ^= 0x20
        elif how == 'magic':
            data[local] ^= 0x01
        elif how == 'method':
            data[local + 8:local + 10] = (9).to_bytes(2, 'little')
    path.write_bytes(bytes(data))
    return path


DAMAGES = ('crc', 'crc_directory', 'data', 'cut', 'short', 'long', 'beyond', 'size_up', 'size_down', 'offset', 'name',
           'magic')


def test_a_damaged_part_stops_the_reading_with_the_words_of_the_page(tmp_path, monkeypatch, capsys):
    """Every part of a workbook is checked as the calculator page checks it before the sheet is read, whichever part it
    is (also one that openpyxl never opens, such as docProps/app.xml): a part whose header, data, compressed size,
    size or CRC-32 is not the one recorded stops with not_workbook, an encrypted part with password, a compression
    method that cannot be unpacked with compression; the readings, a panel table and the command line alike. Parts
    compressed with bzip2 or LZMA, or stored, are read (when sound)."""
    from panel_mic import cli, panel_table, shared
    rows = [['species', 'drug', 'panel', 'concentrations', 'mic'], ['E', 'CIP', 'P', '1 2', 1]]
    parts = parts_of(book(tmp_path, rows, 'good.xlsx'))
    password = '{f} is password protected. Save an unprotected copy as .xlsx or as "CSV UTF-8".'
    compression = '{f} uses a compression method that cannot be read here. Save the sheet as .xlsx or as "CSV UTF-8".'
    assert shared.MESSAGES['compression'] == compression.replace('{f}', '{file}')
    checked = 0
    for k, part in enumerate(sorted(parts)):
        for how, words in [(how, NOT_WORKBOOK) for how in DAMAGES] + [('lock', password), ('method', compression)]:
            path = damage(archive(tmp_path, f'{how}{k}.xlsx', parts), part, how)
            refused(words, ti.read_long_table, path)
            refused(words, panel_table.read_panel_table, path)
            checked += 1
    assert checked == 14 * len(parts)

    def stored_as(name, method):
        path = tmp_path / name
        with zipfile.ZipFile(path, 'w', method) as z:
            for part, data in parts.items():
                z.writestr(part, data)
        return path
    expected = ti.read_long_table(tmp_path / 'good.xlsx')
    for method in (zipfile.ZIP_STORED, zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA):
        path = stored_as(f'method{method}.xlsx', method)
        assert ti.read_long_table(path) == expected
        assert panel_table.read_panel_table(path) == {'P': {'CIP': [1, 2]}}
    # stored data longer than the size recorded; bzip2 data that cannot be unpacked, or whose CRC-32 is wrong
    refused(NOT_WORKBOOK, ti.read_long_table, damage(stored_as('stored_long.xlsx', zipfile.ZIP_STORED),
                                                     'xl/workbook.xml', 'long'))
    for how in ('data', 'crc'):
        refused(NOT_WORKBOOK, ti.read_long_table, damage(stored_as(f'bzip2_{how}.xlsx', zipfile.ZIP_BZIP2),
                                                         'xl/worksheets/sheet1.xml', how))
    # bzip2 parts where Python lacks its module: a method that cannot be unpacked here
    bzip2 = stored_as('bzip2.xlsx', zipfile.ZIP_BZIP2)
    monkeypatch.setattr(zipfile, 'bz2', None)
    refused(compression, ti.read_long_table, bzip2)
    monkeypatch.undo()
    # the command line says what the page says, with the file as given
    monkeypatch.chdir(tmp_path)
    for name, key in (('crc_directory2.xlsx', 'not_workbook'), ('lock2.xlsx', 'password'),
                      ('method2.xlsx', 'compression')):
        with pytest.raises(SystemExit) as info:
            cli.main(['analyse', name, '--panels', 'good.xlsx'])
        assert info.value.code == 2
        assert capsys.readouterr().err == 'Panel-MIC: ' + shared.message(key, file=name) + '\n'


def test_the_sheets_of_a_workbook_are_found_as_the_page_finds_them(tmp_path):
    """Worksheets in the order the workbook lists them, chart sheets left out, a target relative to xl/ or absolute,
    the relationship as r:id or id, names with XML references; the first worksheet is read when no sheet is named."""
    rels = relationships_xml(('rId1', CHARTSHEET, 'chartsheets/sheet1.xml'), ('rId2', WORKSHEET, 'worksheets/a.xml'),
                             ('rId3', WORKSHEET, '/xl/worksheets/b.xml'),
                             ('rId4', 'http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles',
                              'styles.xml'))
    sheets = ('<sheet name="Chart" sheetId="1" r:id="rId1"/><sheet name=\'A &amp; B&#x21;&#33;\' sheetId="2" r:id="rId2"/>'
              '<sheet name="Second" sheetId="3" id="rId3" /><sheet sheetId="4" r:id="rId3"/>'
              '<sheet name="Lost" sheetId="5" r:id="rId9"/>')
    path = archive(tmp_path, 'listed.xlsx', {'xl/workbook.xml': '\ufeff' + workbook_xml(sheets),
                                             'xl/_rels/workbook.xml.rels': rels, 'xl/worksheets/a.xml': '<worksheet/>'})
    assert ti.workbook_sheets(path) == [('A & B!!', 'xl/worksheets/a.xml', True),
                                        ('Second', 'xl/worksheets/b.xml', False)]
    assert ti._xml_unescape('&lt;&gt;&quot;&apos;&#65;&#x42;&#1114112;&#x110000;&nbsp;') == '<>"\'AB&#1114112;&#x110000;&nbsp;'
    refused('{f} is damaged: the sheet Second is missing. Save it again, or as "CSV UTF-8".', ti.read_long_table, path,
            sheet='Second')
    refused('{f} has no sheet "Chart" (sheets: A & B!!, Second).', ti.read_long_table, path, sheet='Chart')
    # a real workbook whose first sheet is a chart sheet: its first worksheet is read
    good = book(tmp_path, [['species', 'drug', 'mic'], ['E', 'CIP', 1]], 'good.xlsx')
    parts = parts_of(good)
    parts['xl/workbook.xml'] = parts['xl/workbook.xml'].replace(b'<sheets>', b'<sheets><sheet name="Chart" sheetId="9" r:id="rId9"/>')
    parts['xl/_rels/workbook.xml.rels'] = parts['xl/_rels/workbook.xml.rels'].replace(
        b'</Relationships>', f'<Relationship Type="{CHARTSHEET}" Target="chartsheets/sheet1.xml" Id="rId9"/></Relationships>'.encode())
    chart_first = archive(tmp_path, 'chartfirst.xlsx', parts)
    assert ti.read_long_table(chart_first)[('E', 'CIP', '')].readings == ['1']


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
    refused('{f} has no sheet "nosuch" (sheets: MIC).', ti.read_long_table, good, sheet='nosuch')
    assert opened == []     # a sheet that the workbook does not list is refused before openpyxl opens it

    def renamed(*args, **kwargs):
        wb = spy(*args, **kwargs)
        wb.worksheets[0].title = 'Other'
        return wb
    monkeypatch.setattr(openpyxl, 'load_workbook', renamed)
    refused('{f} is damaged: the sheet MIC is missing. Save it again, or as "CSV UTF-8".', ti.read_long_table, good)
    assert [r['closed'] for r in opened] == [True, True]
    opened.clear()

    def second_fails(*args, **kwargs):
        if opened:
            raise OSError('second open failed')
        return spy(*args, **kwargs)
    monkeypatch.setattr(openpyxl, 'load_workbook', second_fails)
    refused('{f} cannot be read as an Excel workbook (second open failed). Save it again as .xlsx or as "CSV UTF-8".',
            ti.read_long_table, good)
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
