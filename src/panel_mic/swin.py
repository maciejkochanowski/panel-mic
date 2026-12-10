"""Native exports of Sensititre SWIN: a text file without a row of column names.

A file is read as a SWIN export only when the table reader cannot use it (it cannot be decoded or split into records,
or none of its first rows names the columns); every file that 3.1.0 reads as a table is read as before. The bytes are
decoded as the export may be written (UTF-16 with or without a byte-order mark, UTF-8, Windows-1250; NUL padding
removed), and the records are split by tabs or commas. The first nonblank record decides: it is a SWIN export when it
has the compact layout (a test time in field 10) or the extended layout (a test time in a field from 13 on), followed by
groups of three fields, drug code, MIC and interpretation. The accession is the isolate, the organism code the species,
the drug code the drug, and the plate code of the extended layout the panel (the compact layout needs the panel name).
An isolate tested more than once with the same drug on the same panel is counted once: the test with the latest time
is kept, chosen by its time before its reading is looked at, and the tests set aside are noted. Interpretation codes are
not used, except NOMIC, which marks a MIC that was not recorded. The positions, codes, patterns and words are those of
``shared``; the calculator page has the same functions.

The choices of this reader, which the page follows:
- The first nonblank record is found by splitting each record by its own separator (a tab when it holds one outside
  quotes, else a comma); a record is blank when every field is empty after stripping. Its separator is the separator of
  the file; the records before it are skipped. A record that cannot be split before it means: not a SWIN export.
- Every later record is split by the file's separator. A nonblank one that cannot be split, has no layout, has the
  other layout or a malformed block stops the run (swin_row). A record with a layout and no drug block is accepted and
  gives no test. Each extended record has its own time position (the first time field from 13 on).
- Order of the checks of a file: the options that do not apply (in read_long_table), then the panel name, then the
  records in row order (swin_row), then the order of day and month over all dates (swin_date_order; a date whose two
  numbers are both above 12 counts as day first and as month first), then the times in row order (swin_time; a 0 as
  day or month, an hour outside 1 to 12 with am or pm, and the rest).
- With an unknown order of day and month a time has two keys, month first and day first; the latest test is chosen
  under each, and when the two choices differ the tests of that isolate are refused (RETEST_ORDER_UNKNOWN). Equal times
  are compared by the month-first key (two times equal under one order are equal under the other).
- Tests are taken in the order of the file: a cell is made when its first test is met (kept or not); the readings of a
  cell are those of its kept tests in the order of their rows.
- The rows of the report and the records of input.swin are the nonblank records from the first nonblank one.
"""
import re

from . import messages, shared
from .errors import TableValidationError as ValidationError
from .shared import PATTERNS, SWIN, SWIN_LABELS, fill, message
from .table_input import BatchCell, _note, is_missing
from .tabular import holds, records, split

_TIME_ISO = re.compile(PATTERNS['swin_time_iso'])
_TIME_SLASH = re.compile(PATTERNS['swin_time_slash'])
_DRUG_CODE = re.compile(PATTERNS['swin_drug_code'])
_NO_MIC = re.compile(PATTERNS['swin_no_mic'])
_RESULT_CODES = frozenset(SWIN['result_codes'])
#: Byte i of a Windows-1250 text as character i of shared.CP1250 (bytes read as Latin-1, then mapped).
_CP1250 = {i: shared.CP1250[i] for i in range(256)}
#: The byte-order marks the decoding looks for, with the codec of the text after them and the key of the encoding.
_BOMS = ((b'\xff\xfe', 'utf-16-le', 'utf-16-le-bom'), (b'\xfe\xff', 'utf-16-be', 'utf-16-be-bom'),
         (b'\xef\xbb\xbf', 'utf-8', 'utf-8-bom'))
#: The largest hour written with am or pm, and the largest hour, minute, second, day and month of a valid time.
_HOURS_AMPM, _HOURS, _MINUTES, _SECONDS, _DAYS, _MONTHS = 12, 23, 59, 59, 31, 12
#: The kinds of the notes of tests set aside, in the order of the report.
RETEST_KINDS = ('retest', 'retest_lost', 'retest_same_time')
#: The two orders of day and month in a date written with slashes, and their keys in a record of the input.
MONTH_FIRST, DAY_FIRST = 'M/D', 'D/M'


def letters(position):
    """The spreadsheet column of a 1-based position: 1 A, 26 Z, 27 AA."""
    out = ''
    while position > 0:
        position, rest = divmod(position - 1, 26)
        out = chr(ord('A') + rest) + out
    return out


def decode(data):
    """(text, encoding key) of the bytes of a file, or None when they cannot be a SWIN export: a byte-order mark of
    UTF-16 or UTF-8 followed by bytes that are not that encoding, or UTF-16 without a mark that does not decode. Text
    without a mark is UTF-8 when it decodes as UTF-8, else Windows-1250 (every byte maps). NUL characters are removed."""
    try:
        for mark, codec, key in _BOMS:
            if data.startswith(mark):
                text = data[len(mark):].decode(codec)
                break
        else:
            probe = data[:SWIN['utf16_probe']]
            if (len(probe) >= SWIN['utf16_min'] and probe[1::2].count(0) > len(probe) // 3
                    and 0 not in probe[0::2]):
                text, key = data.decode('utf-16-le'), 'utf-16-le'
            else:
                try:
                    text, key = data.decode('utf-8'), 'utf-8'
                except UnicodeDecodeError:
                    text, key = data.decode('latin-1').translate(_CP1250), 'cp1250'
    except UnicodeDecodeError:
        return None
    return text.replace('\x00', ''), key


def is_time(text):
    """Whether a field (stripped) is a test time: year first, or day and month first in either order."""
    return bool(_TIME_ISO.match(text) or _TIME_SLASH.match(text))


def layout(fields):
    """(layout, position of the test time) of a record whose fields are stripped, or None: compact when field 10 is a
    time, else extended when a field from 13 on is a time (the first of them)."""
    compact, extended = SWIN['compact'], SWIN['extended']
    if len(fields) >= compact['min_fields'] and is_time(fields[compact['time'] - 1]):
        return 'compact', compact['time']
    if len(fields) >= extended['min_fields']:
        for position in range(extended['time_from'], len(fields) + 1):
            if is_time(fields[position - 1]):
                return 'extended', position
    return None


def blocks(fields, raw, start):
    """The drug blocks of a record from position ``start``: (position of the drug code, code, MIC as written,
    interpretation), or None when a block is malformed (a code that is not a drug code, or a code without its two
    fields). Empty fields between blocks are skipped."""
    out, i, size = [], start, len(fields)
    while i <= size:
        code = fields[i - 1]
        if not code:
            i += 1
            continue
        if not _DRUG_CODE.match(code) or code.upper() in _RESULT_CODES or i + 2 > size:
            return None
        out.append((i, code, raw[i], fields[i + 1]))
        i += 3
    return out


def reading_text(mic, interpretation):
    """The reading of a block: None (no reading) when the interpretation is NOMIC, or the MIC is empty, "=", "-" or
    "=  -", or a missing token; else the MIC stripped, which is read as a cell of a table. Other interpretation codes
    are not used."""
    if (interpretation.strip().upper() == SWIN['no_mic_interpretation'] or _NO_MIC.match(mic.strip())
            or is_missing(mic)):
        return None
    return mic.strip()


def _fields(record, sep, number):
    return split(record, sep, number, '')


def _blank(fields):
    return not any(field.strip() for field in fields)


def detect(data):
    """The SWIN export in the bytes of a file, or None when they are not one: decoded, split into records, and the
    first nonblank record of a SWIN layout with at least one drug block and none malformed."""
    decoded = decode(data)
    return None if decoded is None else detect_text(*decoded)


def detect_text(text, encoding):
    """As ``detect``, for a decoded text (the page passes a pasted text with the key 'pasted')."""
    try:
        lines = records(text, '')
    except ValidationError:
        return None
    for index, record in enumerate(lines):
        sep = '\t' if holds(record, '\t') else ','
        try:
            raw = _fields(record, sep, index + 1)
        except ValidationError:
            return None
        if _blank(raw):
            continue
        fields = [field.strip() for field in raw]
        found = layout(fields)
        if found is None:
            return None
        found_blocks = blocks(fields, raw, found[1] + 1)
        if not found_blocks:
            return None
        return {'lines': lines, 'encoding': encoding, 'sep': sep, 'first': index, 'layout': found[0],
                'time': found[1]}
    return None


def _parse_time(text):
    """The parts of a test time: ('iso', year, month, day, ...) or ('slash', first, second, year, ...), each followed
    by hour, minute, second (None when absent) and am or pm (None when absent)."""
    match = _TIME_ISO.match(text)
    if match:
        year, month, day, hour, minute, second, ampm = match.groups()
        return 'iso', int(month), int(day), int(year), int(hour), int(minute), second, ampm
    first, second_number, year, hour, minute, second, ampm = _TIME_SLASH.match(text).groups()
    year = int(year) + (SWIN['year_base'] if len(year) == 2 else 0)
    return 'slash', int(first), int(second_number), year, int(hour), int(minute), second, ampm


def _key(parts, order):
    """(year, month, day, hour, minute, second) of a test time, or None when it is not a valid date and time. A date
    written with slashes is month first in the order MONTH_FIRST, else day first."""
    kind, a, b, year, hour, minute, second, ampm = parts
    month, day = (b, a) if kind == 'slash' and order == DAY_FIRST else (a, b)
    second = 0 if second is None else int(second)
    if ampm is not None:
        if not 1 <= hour <= _HOURS_AMPM:
            return None
        pm = ampm.lower() == 'pm'
        hour = (0 if hour == _HOURS_AMPM else hour) + (_HOURS_AMPM if pm else 0)
    if not (1 <= month <= _MONTHS and 1 <= day <= _DAYS and hour <= _HOURS and minute <= _MINUTES
            and second <= _SECONDS):
        return None
    return year, month, day, hour, minute, second


def _date_order(parsed, file):
    """The order of day and month of the dates written with slashes: DAY_FIRST when one has a first number above 12,
    MONTH_FIRST when one has a second number above 12, None when no date tells; both stop the run."""
    day_row = next((row for row, parts in parsed if parts[0] == 'slash' and parts[1] > _MONTHS), None)
    month_row = next((row for row, parts in parsed if parts[0] == 'slash' and parts[2] > _MONTHS), None)
    if day_row is not None and month_row is not None:
        raise ValidationError(message('swin_date_order', file=file, day_row=day_row, month_row=month_row))
    return DAY_FIRST if day_row is not None else MONTH_FIRST if month_row is not None else None


def read(export, file, panel_name=None, info=None):
    """The cells of a SWIN export found by ``detect``: {(species, drug, panel): BatchCell}, as the table reader gives
    them, with the rows, readings, missing readings, problem records and notes of each. ``panel_name`` names the panel
    of every row of the compact layout (required there; an error with the extended layout, which names the plate).
    ``info`` receives what the reader found: the rows, the panel name and ``swin`` (layout, encoding, separator, date
    order, nonblank records, tests set aside, and the column letters of isolate, species, panel and test time)."""
    info = {} if info is None else info
    kind = export['layout']
    spec = SWIN[kind]
    if kind == 'compact' and panel_name is None:
        raise ValidationError(message('swin_panel_name_needed', file=file))
    if kind == 'extended' and panel_name is not None:
        raise ValidationError(message('swin_panel_name_extended', name=panel_name, file=file,
                                      column=letters(spec['panel'])))
    lines, sep = export['lines'], export['sep']
    rows, parsed = [], []
    for index in range(export['first'], len(lines)):
        number = index + 1
        try:
            raw = _fields(lines[index], sep, number)
        except ValidationError:
            raw = None
        if raw is not None and _blank(raw):
            continue
        fields = None if raw is None else [field.strip() for field in raw]
        found = None if fields is None else layout(fields)
        found_blocks = None if found is None or found[0] != kind else blocks(fields, raw, found[1] + 1)
        if found_blocks is None:
            raise ValidationError(message('swin_row', file=file, row=number,
                                          layout=shared.REPORT_TEMPLATES['swin.layout.' + kind],
                                          time=letters(export['time'])))
        time = fields[found[1] - 1]
        rows.append((number, fields, time, found_blocks))
        parsed.append((number, _parse_time(time)))
    order = _date_order(parsed, file)
    keys = []
    for (number, _, time, _), (_, parts) in zip(rows, parsed):
        both = (_key(parts, MONTH_FIRST if order is None else order), _key(parts, DAY_FIRST if order is None else order))
        if None in both:
            raise ValidationError(message('swin_time', file=file, row=number, time=time))
        keys.append(both)
    tests = []
    for (number, fields, time, found_blocks), both in zip(rows, keys):
        isolate, species = fields[spec['isolate'] - 1], fields[spec['species'] - 1]
        panel = fields[spec['panel'] - 1] if kind == 'extended' else panel_name.strip()
        for position, code, mic, interpretation in found_blocks:
            tests.append({'row': number, 'isolate': isolate, 'species': species, 'drug': code, 'panel': panel,
                          'reading': reading_text(mic, interpretation), 'time': time, 'keys': both,
                          'column': fill(SWIN_LABELS['reading'], {'letters': letters(position + 1), 'drug': code})})
    cells, retests = _cells(tests, kind)
    positions = {'isolate': letters(spec['isolate']), 'species': letters(spec['species']),
                 'panel': letters(spec['panel']) if kind == 'extended' else None, 'time': letters(export['time'])}
    info.update(rows=len(rows), header=None, title_rows=0, columns=None, unused=[], unit_column=None,
                drug_columns=[], by=[], panel_name=panel_name, wide=False,
                swin={'layout': kind, 'encoding': export['encoding'], 'separator': 'tab' if sep == '\t' else 'comma',
                      'date_order': order, 'records': len(rows), 'retests': retests, 'positions': positions})
    return cells


def _latest(group, which):
    """The test with the latest time (keys[which]); of equal times the first in the file."""
    best = group[0]
    for test in group[1:]:
        if test['keys'][which] > best['keys'][which]:
            best = test
    return best


def _cells(tests, kind):
    """The cells of the tests, in the order of the file, and the number of tests set aside as retests."""
    spec = SWIN[kind]
    isolate_label = fill(SWIN_LABELS['isolate'], {'letters': letters(spec['isolate'])})
    species_label = fill(SWIN_LABELS['species'], {'letters': letters(spec['species'])})
    groups = {}
    for test in tests:
        if test['isolate']:
            groups.setdefault((test['isolate'], test['species'], test['drug'], test['panel']), []).append(test)
    kept, unknown = {}, {}
    for key, group in groups.items():
        first, second = _latest(group, 0), _latest(group, 1)
        if first is not second:
            unknown[key] = messages.joined(test['time'] for test in group)
        else:
            kept[key] = first
    cells, retests, refused = {}, 0, set()
    for test in tests:
        key = (test['species'], test['drug'], test['panel'])
        cell = cells.get(key)
        if cell is None:
            cell = cells[key] = BatchCell(test['species'], test['drug'], test['panel'], ())
        row = test['row']
        cell.rows.append(row)
        if not test['species']:
            cell.records.append(messages.record(row, species_label, None, 'MISSING_SPECIES_OR_DRUG',
                                                messages.missing_species_or_drug(row, [species_label])))
        if not test['isolate']:
            cell.problems['MISSING_UNIT'] += 1
            cell.records.append(messages.record(row, isolate_label, None, 'MISSING_UNIT',
                                                messages.missing_unit(row, isolate_label)))
            continue
        group_key = (test['isolate'], *key)
        if group_key in unknown:
            if group_key not in refused:
                refused.add(group_key)
                cell.problems['RETEST_ORDER_UNKNOWN'] += 1
            cell.records.append(messages.record(row, isolate_label, None, 'RETEST_ORDER_UNKNOWN',
                                                messages.retest_order_unknown(row, isolate_label, test['isolate'],
                                                                              unknown[group_key])))
            continue
        chosen = kept.get(group_key, test)
        if chosen is not test:
            cell.duplicates_removed += 1
            retests += 1
            if test['keys'][0] == chosen['keys'][0]:
                kind_of_note = 'retest_same_time'
            elif chosen['reading'] is None and test['reading'] is not None:
                kind_of_note = 'retest_lost'
            else:
                kind_of_note = 'retest'
            cell.notes.append(_note(kind_of_note, row, test['isolate'], chosen['row'], chosen['reading'] is None,
                                    test['reading'], test['time'], chosen['time']))
            continue
        if test['reading'] is None:
            cell.missing += 1
            cell.notes.append(_note('missing', row, test['isolate'], None, False, None, test['time'], None))
        else:
            cell.readings.append(test['reading'])
            cell.reading_rows.append(row)
            cell.reading_columns.append(test['column'])
    return cells, retests
