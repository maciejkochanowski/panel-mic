"""The tested concentrations of each panel and drug as a table (CSV, TSV or XLSX), and the template of that table.

One row per panel and drug with the concentrations tested, in mg/L, separated by semicolons or spaces. The result of
``read_panel_table`` is the same dictionary a JSON panel file gives, ``{panel: {drug: [concentrations]}}``, with every
concentration a float (4.0, not 4), so matching and validation are the same as for a JSON file with the same
concentrations. The hash of the panel map (panel_map_sha256) is that of the map as read: a panel table gives the hash
of a JSON file that writes its concentrations with a decimal point (``[4.0, 8.0]``, as narms_batch_demo_panels.json
does); a JSON file that writes whole numbers (``[4, 8]``, as ambiguous_panels.json does) keeps the hash it had in
3.0.0, which differs. The concentrations are never taken from the readings: ``template_rows`` lists the panels and
drugs found in the readings and leaves the concentrations empty.
The header names, the template, the token patterns and the messages are those of ``shared``.
"""
import csv
import io
import re
from pathlib import Path

from . import shared
from .errors import TableValidationError as ValidationError
from .shared import message
from .table_input import _columns_found, _key, _listed, _os_reason, _table, normalise_name, workbook_sheets

#: Accepted column names, compared after ``normalise_name``.
PANEL_ALIASES = tuple(shared.PANEL_TABLE_ALIASES['panel'])
DRUG_ALIASES = tuple(shared.PANEL_TABLE_ALIASES['drug'])
CONCENTRATION_ALIASES = tuple(shared.PANEL_TABLE_ALIASES['concentrations'])

#: Columns of the template, the text of its note column, the name of its sheet (also the sheet read from an Excel
#: panel table) and the widths of its columns in a workbook.
TEMPLATE_COLUMNS = tuple(shared.PANEL_TEMPLATE['columns'])
TEMPLATE_NOTE = shared.PANEL_TEMPLATE['note']
SHEET = shared.PANEL_TEMPLATE['sheet']
TEMPLATE_WIDTHS = tuple(shared.PANEL_TEMPLATE['widths'])

_PATTERN = shared.PATTERNS
_UNIT_WORDS = re.compile(_PATTERN['unit_words'], re.IGNORECASE)
_SEPARATORS = re.compile(_PATTERN['concentration_separators'])
_NUMBER = re.compile(_PATTERN['concentration_token'])
_AMBIGUOUS = re.compile(_PATTERN['concentration_ambiguous'])
_DECIMAL_COMMA = re.compile(_PATTERN['decimal_comma'])


class ConcentrationError(ValueError):
    """A token of a concentrations cell that cannot be read: key is 'concentration_unsplittable' or
    'concentration_not_number' (MESSAGES), token the token as written."""

    def __init__(self, key, token):
        super().__init__(token)
        self.key, self.token = key, token


def parse_concentrations(text):
    """The list of numbers in a concentrations cell, in the order written; ConcentrationError if a token cannot be
    read. Unit words are removed; the separators are semicolons and white space; a trailing comma of a token is
    dropped; a comma between digits is a decimal comma; a token with two commas or of the form 1,024 or 2.048 cannot
    be split. Every value is a float: a table cell has no number type, so "4" is read as 4.0, and the table gives the
    panel_map_sha256 of a JSON panel file that writes 4.0 (not of one that writes 4)."""
    tokens = [t.rstrip(',') for t in _SEPARATORS.split(_UNIT_WORDS.sub(' ', text)) if t.rstrip(',')]
    values = []
    for token in tokens:
        if token.count(',') >= 2 or _AMBIGUOUS.fullmatch(token) or (',' in token and not _DECIMAL_COMMA.fullmatch(token)):
            raise ConcentrationError('concentration_unsplittable', token)
        token = token.replace(',', '.')
        if not _NUMBER.fullmatch(token):
            raise ConcentrationError('concentration_not_number', token)
        values.append(float(token))
    return values


def _found(names):
    """Column names of the table mapped to 'panel', 'drug' and 'concentrations' (each a list of the columns)."""
    return {field: [n for n in names if n.strip() and normalise_name(n) in aliases]
            for field, aliases in (('panel', PANEL_ALIASES), ('drug', DRUG_ALIASES),
                                   ('concentrations', CONCENTRATION_ALIASES))}


def _accept(fields):
    found = _found([f.strip() for f in fields])
    return bool(found['drug'] and found['concentrations'])


def _columns(names, path):
    """Column names of the table mapped to 'panel', 'drug' and 'concentrations' (panel may be absent)."""
    found = {}
    for field, present in _found(names).items():
        if len(present) > 1:
            raise ValidationError(message('panel_alias_clash', file=path, names=_listed(present), field=field))
        if present:
            found[field] = present[0]
    if 'drug' not in found or 'concentrations' not in found:
        raise ValidationError(message('panel_columns_missing', file=path, found=_columns_found(names)))
    return found


def _workbook_sheet(path):
    """The sheet named Panels (any case) of an Excel panel table, else None (the first worksheet is read). The sheets
    are those the workbook lists, found as the calculator page finds them."""
    return next((name for name, _, _ in workbook_sheets(path) if name.casefold() == SHEET.casefold()), None)


def read_panel_table(path, sheet=None):
    """The panel table at ``path`` as ``{panel: {drug: [concentrations]}}``. A table without a panel column, or with
    an empty panel cell, declares the panel with the empty name. Excel: the sheet ``sheet``, else the sheet named
    Panels, else the first sheet. The column names may stand below title rows. The same panel and drug (compared
    without regard to case) may be declared once."""
    declared = {}
    first_row = {}
    try:
        if Path(path).suffix.lower() in ('.xlsx', '.xlsm') and sheet is None:
            sheet = _workbook_sheet(path)
        reader = _table(path, sheet, _accept)
        columns = _columns(next(reader), path)
        for number, row in reader:
            panel = row.get(columns.get('panel'), '').strip()
            drug = row[columns['drug']].strip()
            if not drug:
                raise ValidationError(message('panel_drug_empty', file=path, row=number))
            try:
                values = parse_concentrations(row[columns['concentrations']])
            except ConcentrationError as exc:
                raise ValidationError(message(exc.key, file=path, row=number, panel=panel, drug=drug,
                                              token=exc.token)) from exc
            key = (_key(panel), _key(drug))
            if key in first_row:
                raise ValidationError(message('panel_duplicate', file=path, first=first_row[key], second=number,
                                              panel=panel, drug=drug))
            first_row[key] = number
            declared.setdefault(panel, {})[drug] = values
    except OSError as exc:
        raise ValidationError(_os_reason(exc, path)) from exc
    if not declared:
        raise ValidationError(message('panel_no_rows', file=path))
    return declared


def template_rows(cells):
    """(panel, drug, readings) for each panel and drug of the cells of a readings table, in the order first seen, with
    the names as first written; names that differ only in case or surrounding spaces are one panel or drug, as in the
    analysis. readings = readings seen (missing ones are not counted). Drugs without a name are left out."""
    seen = {}
    for cell in cells.values():
        if cell.drug:
            key = (_key(cell.panel), _key(cell.drug))
            panel, drug, count = seen.get(key, (cell.panel, cell.drug, 0))
            seen[key] = (panel, drug, count + len(cell.readings))
    return list(seen.values())


def template_bytes(rows, kind):
    """The template as bytes: kind 'csv', 'tsv' (UTF-8, no byte-order mark, CRLF) or 'xlsx'. The concentrations
    column is empty; the note (what to type, and that U never comes from the readings) stands in the first row."""
    table = [list(TEMPLATE_COLUMNS)] + [[panel, drug, '', count, TEMPLATE_NOTE if index == 0 else '']
                                        for index, (panel, drug, count) in enumerate(rows)]
    if kind == 'xlsx':
        from openpyxl.utils import get_column_letter
        from .outputs import bold_font, line_ends_lf, workbook as arial_workbook
        workbook = arial_workbook()
        sheet = workbook.active
        sheet.title = SHEET
        for line in table:
            sheet.append([line_ends_lf(v) if isinstance(v, str) else v for v in line])
        for cell in sheet[1]:
            cell.font = bold_font()
        for index, width in enumerate(TEMPLATE_WIDTHS, start=1):
            sheet.column_dimensions[get_column_letter(index)].width = width
        for row in sheet.iter_rows(min_row=2):
            for cell in row:
                if isinstance(cell.value, str):
                    cell.data_type = 's'  # a name that starts with = + - or @ stays a text
        buffer = io.BytesIO()
        workbook.save(buffer)
        return buffer.getvalue()
    handle = io.StringIO(newline='')
    csv.writer(handle, delimiter=',' if kind == 'csv' else '\t').writerows(table)
    return handle.getvalue().encode('utf-8')
