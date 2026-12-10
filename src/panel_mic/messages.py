"""The problem records: what is wrong with a row or a group of a table, and what to do about it.

Every record of ``problems`` in the output of ``analyse_table`` has the form
``{"row", "column", "reading", "code", "message"}``: the row number as the spreadsheet program shows it, the column
header, the reading as written, the code word of the refusal reason and a message that names the row, the column and
the reading and says what to do. A problem of the whole group has no row. The words of the messages are templates in
``shared.PROBLEM_MESSAGES``; this module chooses the template and fills it (the page makes the same choices). A
message about a row starts with its ``where`` prefix ("Row 3, column MIC: "); the report shows several rows with the
same problem, column and reading as one entry, the prefix naming all their rows (``where_rows``).
"""
import re

from .shared import NB, PATTERNS, PROBLEM_MESSAGES as T, REPORT_TEMPLATES, SHOWN_LENGTH, fill

#: Excel turns a reading such as 1/2 or 4/76 into a date; the text of such a cell looks like this. Matched with
#: fullmatch, as the page's RegExp matches it (Python's $ would also match before a final line break).
DATE_LIKE = re.compile(PATTERNS['iso_datetime'])
#: A reading whose sign was lost when the file was saved in a legacy code page.
LOST_SIGN = re.compile(PATTERNS['lost_sign'])

#: Longest reading or name shown in full in a message.
SHOWN = SHOWN_LENGTH

#: Codes whose row messages name the row only ("Row 3: column species is empty"): the column is in the message.
ROW_ONLY = ('MISSING_SPECIES_OR_DRUG', 'MISSING_STRATUM')


def record(row, column, reading, code, message):
    return {'row': row, 'column': column, 'reading': reading, 'code': code, 'message': message}


def shown(text):
    """A reading or name as written, shortened if it is absurdly long."""
    return text if len(text) <= SHOWN else fill(T['shortened'], {'text': text[:SHOWN]})


def where(row, column=None):
    """The prefix of a row message: "Row N, column C: " ("Row N: " without a column); nothing for a group record."""
    if row is None:
        return ''
    if column is None:
        return fill(T['where.row.only'], {'row': row})
    return fill(T['where.row'], {'row': row, 'column': column})


def joined(items, last='and'):
    """Items as "A, B and C" (or "A, B or C")."""
    items = list(items)
    if len(items) <= 1:
        return ''.join(items)
    return T['list_separator'].join(items[:-1]) + T[last] + items[-1]


def where_rows(rows, column, more=0):
    """The prefix of an entry that stands for several rows: "Rows 3, 7 and 12, column C: "; ``more`` rows beyond those
    listed are counted ("Rows 3, 7, 12 and 214 more")."""
    listed = [f'{row:,}' for row in rows]
    text = (T['list_separator'].join(listed) + T['and'] + f'{more:,} more') if more else joined(listed)
    if column is None:
        return fill(T['where.rows.only'], {'list': text})
    return fill(T['where.rows'], {'list': text, 'column': column})


def _quoted(names):
    return [fill(T['quoted'], {'text': name}) for name in names]


def _g(value):
    return format(value, 'g')


def _concentrations(values):
    """Concentrations as the panel declaration gives them ("4, 8, 16 and 32"); anything else as it is."""
    if isinstance(values, (list, tuple)) and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in values):
        return joined(_g(v) for v in values)
    return str(values)


def _panel_text(panel):
    return fill(T['panel_text.named'], {'panel': shown(panel)}) if panel else T['panel_text.unnamed']


def _empty_columns(code, row, columns):
    one = len(columns) == 1
    return fill(T[code], {'where': where(row), 'columns': joined(_quoted(columns)), 'is_are': T['is' if one else 'are'],
                          'it_them': T['it' if one else 'them']})


def missing_species_or_drug(row, columns):
    return _empty_columns('MISSING_SPECIES_OR_DRUG', row, columns)


def missing_stratum(row, columns):
    return _empty_columns('MISSING_STRATUM', row, columns)


def missing_unit(row, column):
    return fill(T['MISSING_UNIT'], {'where': where(row, column)})


def counted(code, count):
    """A problem of a group known only by its count (a group not read from a table)."""
    return fill(T['COUNTED'], {'code': code, 'count': count})


def unparseable(row, column, reading, why):
    """why: 'excel_error' (a spreadsheet formula error such as #N/A), 'interpretation' (S, I or R instead of a MIC),
    'ambiguous', 'range', 'second', 'date', 'lost_sign' or 'text'."""
    return fill(T['UNPARSEABLE_READING.' + why], {'where': where(row, column), 'reading': shown(reading)})


def not_on_panel(row, column, reading, panel, drug, grid, value):
    """A reading that is not a declared concentration; the variant follows its value: above the top of the panel,
    below its lowest concentration, or between two of them."""
    kind = 'above' if value > grid[-1] else 'below' if value < grid[0] else 'between'
    return fill(T['READING_NOT_ON_PANEL.' + kind], {
        'where': where(row, column), 'reading': shown(reading), 'drug': shown(drug), 'panel_text': _panel_text(panel),
        'grid': _concentrations(grid), 'u': _g(grid[-1]) + NB + 'mg/L', 'low': _g(grid[0]), 'value': _g(value)})


def invalid_second(row, column, reading):
    return fill(T['INVALID_SECOND_COMPONENT'], {'where': where(row, column), 'reading': shown(reading)})


def missing_second(row, column, reading):
    return fill(T['INCONSISTENT_OR_MISSING_SECOND_COMPONENT.row'], {'where': where(row, column),
                                                                    'reading': shown(reading)})


def inconsistent_second(consistent=False):
    """The group record: the second components disagree ('group'), or they agree and only readings that could not be
    read lack one ('unread')."""
    return T['INCONSISTENT_OR_MISSING_SECOND_COMPONENT.' + ('unread' if consistent else 'group')]


def panel_not_declared(panel, drug, declared):
    """declared: the panel declaration as written, {panel name: [drug names]}; panel '' means no panel name."""
    names = T['list_separator'].join(_quoted(declared)) if declared else T['none']
    found = [drugs for p, drugs in declared.items() if p.strip().casefold() == panel.strip().casefold()]
    if not found:
        if panel == '':
            return fill(T['PANEL_NOT_DECLARED.nopanel'], {'panels': names, 'drug': shown(drug)})
        return fill(T['PANEL_NOT_DECLARED.panel'], {'panel': shown(panel), 'panels': names, 'drug': shown(drug)})
    listed = T['list_separator'].join(_quoted(found[0])) if found[0] else T['none']
    return fill(T['PANEL_NOT_DECLARED.drug'], {'drug': shown(drug), 'panel': shown(panel), 'drugs': listed})


def invalid_declared_panel(panel, drug, values):
    """The declared concentrations cannot be used; an empty list is named as such."""
    if isinstance(values, (list, tuple)) and not values:
        return fill(T['INVALID_DECLARED_PANEL.empty'], {'drug': shown(drug), 'panel_text': _panel_text(panel)})
    return fill(T['INVALID_DECLARED_PANEL'], {'drug': shown(drug), 'panel_text': _panel_text(panel),
                                              'grid': _concentrations(values)})


def retest_order_unknown(row, column, isolate, times):
    """A test of an isolate tested more than once whose latest test depends on the order of day and month (a Sensititre
    SWIN export); times: the test times of the isolate as written, joined."""
    return fill(T['RETEST_ORDER_UNKNOWN'], {'where': where(row, column), 'isolate': shown(isolate), 'times': times})


def note_text(note):
    """The text of a note about a row set aside (its "message"): a row without a reading, a repeated row of an
    isolate, or a test of a Sensititre export replaced by a later test of the same isolate."""
    values = {'row': note['row'], 'isolate': note['isolate'], 'kept': note['kept_row'], 'reading': note['reading'],
              'time': note.get('time'), 'kept_time': note.get('kept_time')}
    kind = note['kind']
    if kind == 'missing':
        return fill(REPORT_TEMPLATES['notes.missing'], {'rows': fill(REPORT_TEMPLATES['rows.one'], values)})
    key = {'duplicate': 'notes.duplicate', 'empty_first': 'notes.duplicate.lost', 'retest': 'notes.retest',
           'retest_lost': 'notes.retest.lost', 'retest_same_time': 'notes.retest.same_time'}[kind]
    return fill(REPORT_TEMPLATES[key], values)


def no_readings(rows):
    return fill(T['NO_READINGS'], {'rows': rows})


def analysis_refused(reason):
    return fill(T['NOT_ANALYSED'], {'reason': reason})
