"""The files that ``panel-mic analyse`` writes besides the report: the results table as TSV, CSV or XLSX.

The TSV is the table of 3.0.0 byte for byte (apart from the version value): one row per group and percentile, the
columns of ``shared.RESULT_COLUMNS``, UTF-8 without byte-order mark, CRLF line ends. The CSV has the same rows with
commas (for software; characters that XML cannot hold are replaced, as in the workbook). The workbook has the sheets
Report (the result of each group and percentile in the words of the report), Distributions (the readings per tested
concentration, as surveillance programmes publish them), Results (the columns of the TSV, numbers as numbers),
Problems (every problem row and every row set aside) and About (the run, the decisions, the work list, the methods
sentence and the terms). Every text cell is a string cell, so a text that starts with = + - or @ stays a text. Every
cell is in Arial, as in the page's workbook.
"""
import csv
import datetime
import io
import json

from . import report as _report, shared
from ._version import __version__
from .messages import note_text
from .shared import REPORT_TEMPLATES as T, SHEET_NAMES, XLSX_COLUMNS, fill, sanitise

COLUMNS = [name for name, _ in shared.RESULT_COLUMNS]
_TYPES = dict(shared.RESULT_COLUMNS)
_RESULT_KEYS = COLUMNS[11:-1]
_CELL_KEYS = COLUMNS[:10]
#: The fill of a decision cell (the fill of the article's decision map).
_FILLS = {'within': shared.FIGURE['fill']['within'], 'above': shared.FIGURE['fill']['above']}
#: The font of every cell of a workbook written here: Arial, 11 points (bold for headers), as the page writes them.
FONT = {'name': 'Arial', 'sz': 11}


def workbook():
    """A new openpyxl workbook whose only font is Arial: the Normal style and the default cell font, so that
    xl/styles.xml names no other font (openpyxl's own default is Calibri, the theme font)."""
    from openpyxl import Workbook
    from openpyxl.styles import Font
    from openpyxl.utils.indexed_list import IndexedList
    book = Workbook()
    plain = Font(**FONT)
    book._fonts = IndexedList([plain])
    book._named_styles['Normal'].font = plain
    return book


def bold_font():
    """The Arial font of a header cell."""
    from openpyxl.styles import Font
    return Font(bold=True, **FONT)


def result_rows(result):
    """One dict per group and percentile (one per refused group), with the columns of the results table."""
    rows = []
    for cell in result['cells']:
        base = {k: cell[k] for k in _CELL_KEYS}
        base['strata'] = json.dumps(cell['strata'], ensure_ascii=False, sort_keys=True)
        for r in cell['results'] or [None]:
            r = r or {}
            rows.append(dict(base, **{k: r.get(k) for k in _RESULT_KEYS}, software_version=__version__))
    return rows


def table_text(result, delimiter):
    """The results table as text: delimiter '\\t' (TSV, as in 3.0.0) or ',' (CSV, sanitised)."""
    handle = io.StringIO(newline='')
    writer = csv.DictWriter(handle, fieldnames=COLUMNS, delimiter=delimiter)
    writer.writeheader()
    writer.writerows(result_rows(result))
    text = handle.getvalue()
    return sanitise(text) if delimiter == ',' else text


def number_text(value):
    """The text of a number cell: the shortest digits that give back the same double (Python's repr), without the
    ".0" of a whole number, as a spreadsheet program writes it (32.0 as 32, so it reads back as the integer 32).
    openpyxl would write 16 significant digits, which do not always give the double back (1.3468405876384052e-22 would
    be stored as 1.346840587638405e-22)."""
    text = repr(value)
    return text[:-2] if text.endswith('.0') else text


def line_ends_lf(text):
    """Every CR LF or lone CR of a text as LF. Without lxml openpyxl writes a CR as it is, which every reader takes as
    LF (XML end-of-line handling); with lxml it writes &#13;, which readers keep as a CR. Writing LF gives the same
    cells either way, and the same cells as the workbooks of the page."""
    return text.replace('\r\n', '\n').replace('\r', '\n')


def cell_text(text):
    """A text as a workbook cell holds it: the characters XML cannot hold replaced (sanitise), line ends as LF."""
    return line_ends_lf(sanitise(text))


def _put(sheet, row, column, value, bold=False, wrap=False, fill_colour=None):
    """Write one cell. An empty text writes no cell at all, as an empty value in the results table is an empty cell."""
    from openpyxl.styles import Alignment, PatternFill
    if value == '':
        return
    cell = sheet.cell(row=row, column=column)
    if isinstance(value, str):
        cell.value = cell_text(value)
        cell.data_type = 's'  # a text that starts with = + - or @ stays a text
    elif isinstance(value, float):
        cell.value = number_text(value)
        cell.data_type = 'n'  # a number cell holding the exact double
    else:
        cell.value = value
    if bold:
        cell.font = bold_font()
    if wrap:
        cell.alignment = Alignment(wrap_text=True, vertical='top')
    if fill_colour:
        cell.fill = PatternFill('solid', fgColor=fill_colour.lstrip('#').upper())


def _finish(sheet, widths, header_row=1):
    """Column widths, the header frozen, and a filter on the header when the sheet has rows below it."""
    from openpyxl.utils import get_column_letter
    last = sheet.max_row
    for index, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = width
    sheet.freeze_panes = f'A{header_row + 1}'
    if last > header_row:
        sheet.auto_filter.ref = f'A{header_row}:{get_column_letter(len(widths))}{last}'


def _expand(items, by, values=None):
    """Header names: '{by}' becomes the names of the grouping columns; other names are filled with the values."""
    out = []
    for item in items:
        out += list(by) if item == '{by}' else [fill(item, values or {})]
    return out


def _widths(items, by, by_width=12):
    out = []
    for item in items:
        out += [by_width] * len(by) if item == '{by}' else [item]
    return out


def _header(sheet, row, names):
    for column, name in enumerate(names, start=1):
        _put(sheet, row, column, name, bold=True)


def _pairs(result, model):
    """(group model, cell, results in ascending order of the percentile) for every group."""
    return [(g, cell, sorted(cell['results'], key=lambda r: r['p'])) for g, cell in zip(model['groups'], result['cells'])]


def _lead(g, cell, by):
    return [g['number'], cell['species'], cell['drug'], cell['panel']] + [cell['strata'].get(k, '') for k in by]


def _value(r, kind, g):
    if kind == 'within':
        return r['sample'] if r['sample'] is not None else T['value.within_no_sample']
    if kind == 'above':
        return '>' + format(g['grid'][-1], 'g')
    return T['value.no_decision' if kind == 'no_decision' else 'value.not_determined']


def _report_sheet(sheet, result, model, by):
    _header(sheet, 1, _expand(XLSX_COLUMNS['report'], by, values={'level': model['level']}))
    row = 2
    for g, cell, results in _pairs(result, model):
        lead = _lead(g, cell, by)
        tested = T['join.comma'].join(format(x, 'g') for x in g['grid']) if g['grid'] else None
        u = g['grid'][-1] if g['grid'] else None
        if g['refused']:
            first = cell['problems'][0]['message'] if cell['problems'] else cell['reason']
            lines = [(None, None, None, None, T['value.not_analysed'], None, T['decision.refused'], None,
                      T['next.refused'], None, first, _report.paste_line(g, None)['text'], None)]
        else:
            lines = []
            check = cell.get('missing_worst_case')
            for r in results:
                kind = _report.decision_kind(r)
                decision = T['decision.no_decision.table' if kind == 'no_decision' else 'decision.' + kind]
                interval = _report.interval_text(r['interval_lower'], r['interval_upper']) if kind == 'within' else None
                missing = _report.missing_row_text(check, r['quantile']) if check else None
                lines.append((r['n'], r['A'], r['M'], r['quantile'], _value(r, kind, g), interval, decision, kind,
                              _report.short_next(r, kind, g['u']), r['report_as'], r['next_step'],
                              _report.paste_line(g, r)['text'], missing))
        for n, a, m, q, value, interval, decision, kind, nxt, report_as, full, line, missing in lines:
            values = lead + [n, a, m, tested, u, q, value, interval, decision, nxt, report_as, full, line, missing]
            for column, item in enumerate(values, start=1):
                if item is not None:
                    _put(sheet, row, column, item, wrap=column > len(lead) + 9 or column == len(lead) + 5,
                         fill_colour=_FILLS.get(kind) if column == len(lead) + 9 else None)
            row += 1
    _finish(sheet, _widths(XLSX_COLUMNS['report_widths'], by))


def _distributions_sheet(sheet, result, model, by):
    concentrations = sorted({x for g in model['groups'] if g['dist'] for x in g['grid']})
    first = next(((g, cell) for g, cell, _ in _pairs(result, model) if g['dist'] is not None), None)
    _put(sheet, 1, 1, T['sheet.lowest_note.none'] if first is None else
         fill(T['sheet.lowest_note'], {'low': format(first[0]['grid'][0], 'g'), 'drug': first[1]['drug']}))
    header = []
    for item in XLSX_COLUMNS['distributions']:
        if item == '{by}':
            header += by
        elif item == '{tested}':
            header += [format(c, 'g') for c in concentrations]
        else:
            header.append(item)
    _header(sheet, 2, header)
    row = 3
    for g, cell, _ in _pairs(result, model):
        if g['dist'] is None:
            continue
        dist = g['dist']
        values = _lead(g, cell, by) + [g['n'], g['grid'][-1]]
        for column, item in enumerate(values, start=1):
            _put(sheet, row, column, item)
        start = len(values) + 1
        for j, c in enumerate(g['grid']):
            _put(sheet, row, start + concentrations.index(c), dist['exact'][j])
        tail = start + len(concentrations)
        for offset, item in enumerate((dist['A'], dist['M'], sum(c for _, _, c in dist['pooled']))):
            _put(sheet, row, tail + offset, item)
        row += 1
    _finish(sheet, [5, 18, 12, 12] + [12] * len(by) + [7, 9] + [8] * len(concentrations) + [11, 14, 18], header_row=2)


def _results_sheet(sheet, result):
    _header(sheet, 1, COLUMNS)
    for number, row in enumerate(result_rows(result), start=2):
        for column, name in enumerate(COLUMNS, start=1):
            value = row[name]
            if value is None:
                continue
            _put(sheet, number, column, value if _TYPES[name] in ('int', 'float') else str(value))
    _finish(sheet, [max(12, min(40, len(n) + 4)) for n in COLUMNS])


def _note_text(note):
    """The text of a note (messages.note_text, which also gives the note's "message")."""
    return note_text(note)


def _problems_sheet(sheet, result, model, by):
    header = _expand(XLSX_COLUMNS['problems'], by)
    _header(sheet, 1, header)
    row = 2
    for g, cell, _ in _pairs(result, model):
        entries = [(p['row'], p['column'], p['reading'], p['message'], p['code']) for p in cell['problems']]
        entries += [(n['row'], None, n['reading'], _note_text(n), n['kind']) for n in cell.get('notes') or []]
        for entry in entries:
            for column, item in enumerate(_lead(g, cell, by) + list(entry), start=1):
                if item is not None:
                    _put(sheet, row, column, item, wrap=column == len(header) - 1)
            row += 1
    _finish(sheet, _widths(XLSX_COLUMNS['problems_widths'], by))


def _about_sheet(sheet, model, context):
    readings, panels = context.get('readings') or {}, context.get('panels') or {}
    header = {row['label']: row['lines'] for row in model['header']['rows']}
    values = [model['title'], model['date_text'], readings.get('name'), readings.get('sha256'),
              panels.get('name') if not panels.get('pasted') else T['panels.typed'], panels.get('sha256'),
              model['level'], context.get('design_effect', 1), T['join.comma'].join(model['ps']),
              header[T['label.isolates']][0], len(model['groups']), sum(g['refused'] for g in model['groups']),
              header.get(T['label.reproduce'], [None])[0]]
    row = 1
    for label, value in zip(XLSX_COLUMNS['about_rows'], values):
        _put(sheet, row, 1, label, bold=True)
        if value is not None:
            _put(sheet, row, 2, value, wrap=True)
        row += 1
    s = model['summary']
    if s['decisions']:
        row += 1
        _put(sheet, row, 1, XLSX_COLUMNS['about_decisions'], bold=True)
        row += 1
        _header(sheet, row, [T['decisions.col.percentile']] + [T['decisions.col.' + k] for k in (
            'within', 'above', 'too_few', 'above_u', 'refused')])
        for line in s['decisions']:
            row += 1
            for column, item in enumerate(line, start=1):
                _put(sheet, row, column, item)
        row += 1
    row += 1
    _put(sheet, row, 1, s['work']['title'], bold=True)
    if s['work']['none']:
        _put(sheet, row, 2, s['work']['none'], wrap=True)
    for remedy in s['work']['groups']:
        row += 1
        _put(sheet, row, 1, remedy['title'], bold=True)
        for item in remedy['items']:
            _put(sheet, row, 2, item['text'], wrap=True)
            row += 1
        row -= 1
    row += 2
    paste = model['paste']
    _put(sheet, row, 1, XLSX_COLUMNS['about_methods'], bold=True)
    for text in [paste['methods'] or paste['none']] + (paste['refs'] or []):
        _put(sheet, row, 2, text, wrap=True)
        row += 1
    row += 1
    _put(sheet, row, 1, XLSX_COLUMNS['about_terms'], bold=True)
    row += 1
    for term, text in model['terms']:
        _put(sheet, row, 1, term, bold=True)
        _put(sheet, row, 2, text, wrap=True)
        row += 1
    row += 1
    _put(sheet, row, 1, XLSX_COLUMNS['about_note'], bold=True)
    _put(sheet, row, 2, model['note'], wrap=True)
    sheet.column_dimensions['A'].width = 30
    sheet.column_dimensions['B'].width = 100
    for letter in 'CDEF':
        sheet.column_dimensions[letter].width = 16


def xlsx_bytes(result, model, context):
    """The workbook as bytes (needs openpyxl): Report, Distributions, Results, Problems and About; the document dates
    are the report date."""
    book = workbook()
    sheets = [book.active] + [book.create_sheet() for _ in SHEET_NAMES[1:]]
    for sheet, name in zip(sheets, SHEET_NAMES):
        sheet.title = name
    by = list(context.get('by_names') or [])
    _report_sheet(sheets[0], result, model, by)
    _distributions_sheet(sheets[1], result, model, by)
    _results_sheet(sheets[2], result)
    _problems_sheet(sheets[3], result, model, by)
    _about_sheet(sheets[4], model, context)
    when = datetime.datetime.fromisoformat(model['date'])
    book.properties.created = book.properties.modified = when
    book.properties.creator = fill(T['version.line'], {'version': model['version']})
    return _saved(book)


def _saved(book):
    """The workbook as bytes, keeping its document dates (Workbook.save would set the modification date to now)."""
    from zipfile import ZIP_DEFLATED, ZipFile
    from openpyxl.writer.excel import ExcelWriter
    buffer = io.BytesIO()
    ExcelWriter(book, ZipFile(buffer, 'w', ZIP_DEFLATED, allowZip64=True)).save()
    return buffer.getvalue()
