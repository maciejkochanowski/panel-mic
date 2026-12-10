"""Reading laboratory tables of MIC values for ``panel-mic analyse``.

Long format: one row per isolate and agent, with columns ``species``, ``drug``,
``mic`` and optionally ``panel``. Wide format (``wide=True``): one row per isolate and
one column per agent. Column names are matched without regard to case, and
``organism``/``antimicrobial``/``agent`` are accepted for ``species``/``drug``; the column of
readings may also be named ``MIC (mg/L)``, ``MIC value``, ``result`` and the like,
and any role can be given its column explicitly. The input is delimited text (CSV, TSV or TXT;
the separator of the row of column names is used: a tab, else a semicolon, else a comma) or an
Excel workbook, read completely. The column names may stand below title rows: the first of the
first 20 rows that names the required columns is taken. A reading is what the laboratory system
prints (``0.5``, ``<=0.25``, ``>8``, with or without a unit); a combination agent may carry its
second component after a slash. Missing tokens (``NA``, ``ND``, ``NT``, ``-``, empty) are counted
as missing readings and are not counted in n. Rows are grouped into cells by species, drug, panel
and any ``group_by`` columns. With ``unit_column``, only the first row of each unit is kept in
each cell, selected before its reading is examined; the rows set aside are noted. The tested
concentrations come from the declared panel map.
"""
from __future__ import annotations

import io
import itertools
import math
import re
import zipfile
import zlib
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator

from . import messages, shared
from .errors import TableValidationError as ValidationError
from .shared import fill, message
from .tabular import check_header, checked_row, decode, records, separator, split


#: Declared and printed concentrations must lie in this range (mg/L); a panel needs one or more.
MINIMUM_CONCENTRATION, MAXIMUM_CONCENTRATION = shared.CONCENTRATION_LIMITS
MINIMUM_THRESHOLDS = 1


_READING = re.compile(shared.PATTERNS["reading"])


_OPERATOR = {None: "=", **{key: value for key, value in shared.OPERATORS.items() if key}}


#: Printed tokens that mean "no reading".
MISSING_TOKENS = frozenset(shared.MISSING_TOKENS)


_UNIT = re.compile(shared.PATTERNS["unit"], re.IGNORECASE)


#: 1,024 or 2.048: a thousands separator or a decimal mark cannot be told apart.
_AMBIGUOUS = re.compile(shared.PATTERNS["ambiguous"])


#: Accepted column names, matched without regard to case.
_COLUMN_ALIASES = {field: (("mic",) if field == "mic" else tuple(names))
                   for field, names in shared.COLUMN_ALIASES.items()}


#: Further names of the column with the readings, tried only when no column is called ``mic``. They are compared
#: after ``normalise_name``: case, underscores and runs of spaces do not matter.
MIC_ALIASES = tuple(shared.COLUMN_ALIASES["mic"][1:])
MIC_UNIT_COLUMNS = tuple(shared.UNIT_COLUMN_NAMES)
MIC_UNITS = frozenset(shared.UNITS)


def normalise_name(name: str) -> str:
    """A column name for comparison: stripped, case-folded, underscores and runs of spaces as one space."""
    return " ".join(name.replace("_", " ").split()).casefold()


#: Tolerance for rounded partner ratios and separation of declared concentrations.
#: Matching a MIC to a concentration uses the explicit aliases below, not this tolerance.
_LOG2_TOLERANCE = shared.LOG2_TOLERANCE


#: The printed spellings of the standard twofold series below 0.25 mg/L used by CLSI
#: (0.12, 0.06, 0.03, 0.015, 0.008, ...) and EUCAST (0.125, 0.06, 0.03, 0.016, 0.008,
#: ...). Any other value is taken as written, and a panel on another grid must be
#: declared. This is a closed list, not a numerical neighbourhood around each well.
_PRINTED_ALIASES = {printed: standard for printed, standard in shared.PRINTED_ALIASES}


QUANTILE_LABELS = {float(p): label for p, label in shared.QUANTILE_LABELS.items()}

#: Column names that a --by column may not use (names of the version 1 batch table).
RESERVED_COLUMNS = frozenset(shared.reserved_columns())


def normalise_reading(text: str) -> str:
    """Strip a trailing unit and read a decimal comma as a decimal point."""
    text = _UNIT.sub("", text.strip())
    if "," in text and "." not in text:
        text = text.replace(",", ".")
    return text


def is_missing(text: str | None) -> bool:
    """Whether a cell holds no reading: None, or a missing token after shared.token_key (white space stripped, inner runs
    of white space as one space, lower case)."""
    return text is None or shared.token_key(text) in MISSING_TOKENS


def _parse(text: str) -> tuple[str, float, float | None] | None:
    """(operator, concentration, second component or None) of a printed reading."""
    if _AMBIGUOUS.match(_UNIT.sub("", text.strip())):
        return None
    match = _READING.match(normalise_reading(text))
    if not match:
        return None
    value = float(match.group(2))
    if not math.isfinite(value) or not (
        MINIMUM_CONCENTRATION <= value <= MAXIMUM_CONCENTRATION
    ):
        return None
    second = None if match.group(3) is None else float(match.group(3))
    if second is not None and not second > 0:
        return None
    return _OPERATOR[match.group(1)], value, second


def _consistent_partner(pairs: list[tuple[float, float]]) -> bool:
    """The second components of a cell: all the same, or all in one ratio to the first."""
    if len(pairs) < 2:
        return True
    same = [second for _, second in pairs]
    ratio = [second / first for first, second in pairs]
    return any(max(values) / min(values) <= 2.0 ** _LOG2_TOLERANCE for values in (same, ratio))


def _declared_series(values: Any) -> list[float] | None:
    """A declared panel: one or more finite concentrations in range, strictly increasing,
    and far enough apart that a printed reading matches at most one of them. Any spacing is
    accepted: the statements need ordered concentrations, not a doubling series."""
    if isinstance(values, (str, bytes)):
        return None
    try:
        series = [float(v) for v in values]
    except (TypeError, ValueError):
        return None
    if len(series) < MINIMUM_THRESHOLDS or any(
        not math.isfinite(v)
        or not MINIMUM_CONCENTRATION <= v <= MAXIMUM_CONCENTRATION
        for v in series
    ):
        return None
    if any(math.log2(b / a) <= 2 * _LOG2_TOLERANCE for a, b in zip(series, series[1:])):
        return None
    return series


def _on_standard_grid(value: float) -> bool:
    """A power of two or one of the explicitly documented printed aliases."""
    power = 2.0 ** round(math.log2(value))
    return math.isclose(value, power, rel_tol=1e-9) or value in _PRINTED_ALIASES


def _same_concentration(value: float, concentration: float) -> bool:
    """A reading of a declared concentration: the same number, or two printings of one
    power of two on the standard twofold series (0.12 and 0.125, 0.06 and 0.0625). Any
    other value, however close, is not on the declared panel."""
    if math.isclose(value, concentration, rel_tol=1e-9):
        return True
    return (_on_standard_grid(value) and _on_standard_grid(concentration)
            and round(math.log2(value)) == round(math.log2(concentration)))


def _declared_index_of(value: float, series: list[float]) -> int | None:
    for index, concentration in enumerate(series):
        if _same_concentration(value, concentration):
            return index
    return None


def _format(value: float) -> str:
    return format(value, ".15g")


@dataclass
class BatchCell:
    species: str
    drug: str
    panel: str
    strata: tuple[str, ...] = ()
    readings: list[str] = field(default_factory=list)
    missing: int = 0
    problems: Counter = field(default_factory=Counter)
    duplicates_removed: int = 0
    #: Row number of every row of the cell (row 1 is the first record of the file), including rows without a reading
    #: and removed duplicates; ``reading_rows`` and ``reading_columns`` run parallel to ``readings``; ``records`` are
    #: the problem records found while reading (missing species, drug, stratum or unit); ``notes`` are the rows set
    #: aside without refusing the group: removed duplicates and rows without a reading.
    rows: list[int] = field(default_factory=list)
    reading_rows: list[int] = field(default_factory=list)
    reading_columns: list[str] = field(default_factory=list)
    records: list[dict] = field(default_factory=list)
    notes: list[dict] = field(default_factory=list)


def _cell_text(value: Any) -> str:
    """An Excel cell as the text a CSV export would hold."""
    if value is None:
        return ""
    if isinstance(value, float):
        return format(value, ".15g")
    return str(value)


def _text_rows(path: str | Path) -> tuple[list[tuple[int, list[str]]], Any]:
    """Every record of a delimited text with its fields split by its own separator, and the function that splits a
    data record with the separator of the header."""
    text = decode(Path(path).read_bytes(), path)
    lines = records(text, path)

    def fields(number: int, sep: str) -> list[str]:
        return split(lines[number - 1], sep, number, path)

    return [(number, lines[number - 1]) for number in range(1, len(lines) + 1)], fields


#: The parts of an Excel workbook that list its sheets, and the type of the relationship of a worksheet.
WORKBOOK_PART = "xl/workbook.xml"
WORKBOOK_RELATIONSHIPS = "xl/_rels/workbook.xml.rels"
WORKSHEET_TYPE = "/worksheet"
#: The local header of a part of a zip archive (its signature and size), and the general-purpose flags of an encrypted
#: part and of a part name in UTF-8.
_LOCAL_HEADER = b"PK\x03\x04"
_LOCAL_HEADER_SIZE = 30
_ENCRYPTED = 0x1
_UTF8_NAME = 0x800
#: The expressions with which the calculator page finds the sheets in those parts (ASCII classes, as in JavaScript).
_XML_ATTRS = "((?:[^>\"']|\"[^\"]*\"|'[^']*')*?)"
_XML_ATTRIBUTE = re.compile("([\\w:.-]+)\\s*=\\s*(?:\"([^\"]*)\"|'([^']*)')", re.ASCII)
_XML_RELATIONSHIP = re.compile("<(?:\\w+:)?Relationship\\b" + _XML_ATTRS + "/?>", re.ASCII)
_XML_SHEET = re.compile("<(?:\\w+:)?sheet\\b" + _XML_ATTRS + "/?>", re.ASCII)
_XML_REFERENCE = re.compile("&(#x[0-9a-fA-F]+|#[0-9]+|lt|gt|amp|quot|apos);")
_XML_ENTITIES = {"lt": "<", "gt": ">", "amp": "&", "quot": '"', "apos": "'"}
_LARGEST_CODE_POINT = 0x10FFFF


def _xml_unescape(text: str) -> str:
    """The text of an XML attribute value: the five named references and numeric references replaced."""
    def one(match: re.Match) -> str:
        name = match.group(1)
        if name in _XML_ENTITIES:
            return _XML_ENTITIES[name]
        code = int(name[2:], 16) if name[1] == "x" else int(name[1:])
        return chr(code) if code <= _LARGEST_CODE_POINT else match.group(0)
    return _XML_REFERENCE.sub(one, text)


def _xml_attributes(text: str) -> dict[str, str]:
    return {m.group(1): _xml_unescape(m.group(2) if m.group(2) is not None else m.group(3))
            for m in _XML_ATTRIBUTE.finditer(text)}


def _sound_part(raw: bytes, archive: zipfile.ZipFile, info: zipfile.ZipInfo) -> bool:
    """Whether a part of a workbook archive is sound, checked as the calculator page checks it: its local header
    matches the directory, its data lie in the file and unpack completely, with nothing after the end of the
    compressed data, to the size and CRC-32 the directory records. Data that cannot be unpacked raise zlib.error; a
    compression method that cannot be unpacked here raises NotImplementedError or RuntimeError (zipfile)."""
    at = info.header_offset
    name = info.orig_filename.encode("utf-8" if info.flag_bits & _UTF8_NAME else "cp437")
    header = raw[at:at + _LOCAL_HEADER_SIZE]
    if (len(header) < _LOCAL_HEADER_SIZE or header[:4] != _LOCAL_HEADER
            or int.from_bytes(header[26:28], "little") != len(name)
            or raw[at + _LOCAL_HEADER_SIZE:at + _LOCAL_HEADER_SIZE + len(name)] != name):
        return False
    start = at + _LOCAL_HEADER_SIZE + len(name) + int.from_bytes(header[28:30], "little")
    data = raw[start:start + info.compress_size]
    if len(data) < info.compress_size:
        return False
    if info.compress_type == zipfile.ZIP_DEFLATED:
        unpack = zlib.decompressobj(-zlib.MAX_WBITS)
        data = unpack.decompress(data, info.file_size + 1)
        if not unpack.eof or unpack.unused_data:
            return False
    elif info.compress_type != zipfile.ZIP_STORED:
        # bzip2 and LZMA, which zipfile unpacks (the page does not)
        try:
            data = archive.read(info)
        except (NotImplementedError, RuntimeError):
            raise
        except Exception:  # bz2, lzma and zipfile raise several unrelated types for data that cannot be unpacked
            return False
    return len(data) == info.file_size and zlib.crc32(data) == info.CRC


def workbook_sheets(path: str | Path) -> list[tuple[str, str, bool]]:
    """The worksheets an Excel workbook lists, in order, as (name, part, whether the part is in the file).

    The archive is checked and the list is read as the calculator page does it, so that both interfaces stop with the
    same words for a file that is not a workbook or is damaged, whichever part is damaged (the page cannot repeat the
    texts of openpyxl or of the zip library): an encrypted part (``password``, looked for before anything is
    unpacked); not a zip archive, a part that is not sound (``_sound_part``; every part is unpacked and checked) or no
    workbook part (``not_workbook``); a part compressed by a method that cannot be unpacked here (``compression``); no
    worksheet listed (``no_worksheet``). Chart sheets are not worksheets. Read here and refused by the page: parts
    compressed with bzip2 or LZMA, the zip64 format and an archive after other data (Excel writes none of them)."""
    raw = Path(path).read_bytes()
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            entries = {info.filename: info for info in archive.infolist()}
            if any(info.flag_bits & _ENCRYPTED for info in entries.values()):
                raise ValidationError(message("password", file=path))
            if not all(_sound_part(raw, archive, info) for info in entries.values()):
                raise ValidationError(message("not_workbook", file=path))

            def text(name: str) -> str | None:
                entry = entries.get(name)
                if entry is None:
                    return None
                return archive.read(entry).decode("utf-8-sig", "replace").removeprefix("\ufeff")
            workbook = text(WORKBOOK_PART)
            if workbook is None:
                raise ValidationError(message("not_workbook", file=path))
            relationships = text(WORKBOOK_RELATIONSHIPS) or ""
    except (zipfile.BadZipFile, zlib.error) as exc:
        # not a zip archive (or its directory is damaged), or the deflated data of a part cannot be unpacked
        raise ValidationError(message("not_workbook", file=path)) from exc
    except (NotImplementedError, RuntimeError) as exc:
        # a compression method that zipfile does not know, or whose module this Python lacks (encrypted parts were
        # refused above, so RuntimeError has no other cause here)
        raise ValidationError(message("compression", file=path)) from exc
    targets = {}
    for match in _XML_RELATIONSHIP.finditer(relationships):
        a = _xml_attributes(match.group(1))
        if "Id" in a and a.get("Type", "").endswith(WORKSHEET_TYPE):
            target = a.get("Target", "")
            targets[a["Id"]] = target[1:] if target.startswith("/") else "xl/" + target
    sheets = []
    for match in _XML_SHEET.finditer(workbook):
        a = _xml_attributes(match.group(1))
        key = a.get("r:id") or a.get("id")
        if "name" in a and key in targets:
            sheets.append((a["name"], targets[key], targets[key] in entries))
    if not sheets:
        raise ValidationError(message("no_worksheet", file=path))
    return sheets


def _chosen_sheet(path: str | Path, sheet: str | None) -> str:
    """The sheet to read: ``sheet``, else the first worksheet listed. A name that is not listed, or a listed sheet whose
    part is missing, stops with the words of the page."""
    sheets = workbook_sheets(path)
    names = [name for name, _, _ in sheets]
    if sheet is not None and sheet not in names:
        raise ValidationError(message("sheet_unknown", file=path, sheet=sheet, sheets=_listed(names)))
    chosen = names[0] if sheet is None else sheet
    if not sheets[names.index(chosen)][2]:
        raise ValidationError(message("sheet_damaged", file=path, sheet=chosen))
    return chosen


def _excel_rows(path: str | Path, sheet: str | None, info: dict) -> list[tuple[int, list[str], list[int]]]:
    """Every row of the sheet (sheet row numbers; empty rows included) as text, with the indexes of its cells that hold
    a formula without a saved value (-1 marks any formula, for the header). The whole sheet is read, whatever size the
    workbook declares. The sheet is ``sheet``, else the first worksheet the workbook lists; a file that
    is not a workbook is refused as such before openpyxl is needed."""
    chosen = _chosen_sheet(path, sheet)
    try:
        from openpyxl import load_workbook
    except ImportError as exc:
        raise ValidationError(message("excel_needs_openpyxl")) from exc
    workbook = formulas = None
    try:
        workbook = load_workbook(path, read_only=True, data_only=True)
        formulas = load_workbook(path, read_only=True, data_only=False)
    except Exception as exc:  # openpyxl raises several unrelated types
        if workbook is not None:
            workbook.close()
        raise ValidationError(message("excel_unreadable", file=path, error=exc)) from exc
    try:
        if chosen not in workbook.sheetnames:
            raise ValidationError(message("sheet_damaged", file=path, sheet=chosen))
        selected = workbook[chosen]
        info["sheet"] = selected.title
        shadow = formulas[selected.title]
        selected.reset_dimensions()
        shadow.reset_dimensions()
        out = []
        for number, (values, cells) in enumerate(zip(selected.iter_rows(min_row=1, values_only=True),
                                                     shadow.iter_rows(min_row=1)), start=1):
            flagged = [index for index, cell in enumerate(cells) if cell.data_type == "f"]
            uncached = [index for index in flagged if values[index] is None]
            out.append((number, [_cell_text(v) for v in values], flagged, uncached))
        return out
    finally:
        workbook.close()
        formulas.close()


def _candidate(line: str, number: int, path: Any) -> list[str] | None:
    """The fields of a record split by its own separator, or None when its quotes do not fit that separator (such a
    record cannot be the row of column names; a data row is split later by the separator of the header)."""
    try:
        return split(line, separator(line), number, path)
    except ValidationError:
        return None


def _fit(values: list[str], width: int, number: int, path: Any, header: int) -> list[str]:
    """A sheet row as wide as the header: missing cells at the end are empty; a value beyond the named columns is the
    error of a value in an unnamed column."""
    if len(values) > width:
        if any(v.strip() for v in values[width:]):
            raise ValidationError(message("row_unnamed", file=path, row=number, header=header))
        return values[:width]
    return values + [""] * (width - len(values))


def _table(path: str | Path, sheet: str | None, accept: Any = None, info: dict | None = None) -> Iterator[Any]:
    """Yield the column names, then (row number, dict) for every nonblank row below them, every value as text.

    The column names are in the first of the first HEADER_SEARCH_ROWS rows for which ``accept(fields)`` is true (row 1
    when ``accept`` is None or no row is accepted); the rows above it are title rows. Rows are numbered as the
    spreadsheet program numbers them (blank rows count; a quoted cell with line breaks is one row; an Excel row number
    is the sheet row). ``info`` receives: header (row number), title_rows, separator (text only), sheet (Excel only),
    rows (number of nonblank rows below the header)."""
    info = {} if info is None else info
    excel = Path(path).suffix.lower() in (".xlsx", ".xlsm")
    if Path(path).suffix.lower() == ".xls":
        raise ValidationError(message("xls_input", file=path))
    if sheet is not None and not excel:
        raise ValidationError(message("sheet_not_excel", file=path))
    if excel:
        rows = _excel_rows(path, sheet, info)
        candidates = [(number, values) for number, values, _, _ in rows[:shared.HEADER_SEARCH_ROWS]]
    else:
        lines, fields = _text_rows(path)
        candidates = [(number, _candidate(line, number, path)) for number, line in lines[:shared.HEADER_SEARCH_ROWS]]
    header = next((number for number, values in candidates
                   if accept is not None and values is not None and accept(values)), 1)
    info.update(header=header, title_rows=header - 1)
    if excel:
        names = [v.strip() for v in rows[header - 1][1]] if rows else []
        if rows and rows[header - 1][2]:
            raise ValidationError(message("header_formula", file=path, row=header))
    else:
        sep = separator(lines[header - 1][1]) if lines else shared.SEPARATORS[-1]
        info["separator"] = sep
        names = fields(header, sep) if lines else []
    check_header(names, path, header)
    yield names
    count = 0
    if excel:
        for number, values, flagged, uncached in rows[header:]:
            for index in flagged:
                if index >= len(names) or not names[index]:
                    raise ValidationError(message("row_formula_unnamed", file=path, row=number))
            if uncached:
                raise ValidationError(message("row_formula_uncached", file=path, row=number,
                                              column=names[uncached[0]]))
            row = checked_row(names, _fit(values, len(names), number, path, header), number, path, header)
            if row is not None:
                count += 1
                info["rows"] = count
                yield number, row
    else:
        for number, _ in lines[header:]:
            row = checked_row(names, fields(number, sep), number, path, header)
            if row is not None:
                count += 1
                info["rows"] = count
                yield number, row
    info["rows"] = count


def normalise_mic_header(name: str) -> str:
    """A header by the rule of MIC headers: case-folded, the characters of shared.MIC_HEADER_CHARS
    (_ ( ) [ ] , ; :) as spaces, spaces collapsed, one unit token at the end removed."""
    text = name.casefold()
    for char in shared.MIC_HEADER_CHARS:
        text = text.replace(char, " ")
    text = " ".join(text.split())
    for token in shared.UNIT_TOKENS:
        if text.endswith(" " + token):
            return text[: -len(token)].strip()
    return text


def _candidates(names: list[str], wide: bool, columns: dict, ignore: list[str]) -> dict[str, list[str]]:
    """For each role, the columns that can take it: the column named for it explicitly (``columns``), else the columns
    whose names are its aliases, leaving out the columns named by ``ignore`` and those given to another role."""
    named = [n for n in names if n.strip()]
    lower = {n.strip().lower(): n for n in named}
    out: dict[str, list[str]] = {}
    taken = set()
    for role, header in columns.items():
        found = lower.get(header.strip().lower())
        out[role] = [found] if found is not None else []
        taken.update(out[role])
    skip = {name.strip().lower() for name in ignore}
    free = [n for n in named if n.strip().lower() not in skip and n not in taken]
    for role in ("species", "drug", "panel"):
        if role not in columns:
            out[role] = [n for alias in _COLUMN_ALIASES[role] for n in free if n.strip().lower() == alias]
    if "mic" not in columns and not wide:
        exact = [n for n in free if n.strip().lower() == "mic"]
        out["mic"] = exact or [n for n in free if normalise_mic_header(n) in shared.MIC_HEADERS]
    return out


def _required(wide: bool) -> tuple[str, ...]:
    return ("species",) if wide else ("species", "drug", "mic")


def _accepts(wide: bool, columns: dict, ignore: list[str]) -> Any:
    """Whether the fields of a row name every required role: the test of the row of column names."""
    def accept(fields: list[str]) -> bool:
        found = _candidates([f.strip() for f in fields], wide, columns, ignore)
        return all(found.get(role) for role in _required(wide))
    return accept


#: A value as it is written on a command line (shared.shell_quote).
_quoted_option = shared.shell_quote

_ROLE_WORDS = {role: shared.REPORT_TEMPLATES["role." + role] for role in shared.ROLES}


def _reading_columns(names: list[str], rows: list[dict], skip: set) -> list[str]:
    """Columns that look like the readings of one drug: in the first rows, at least READING_COLUMN_SHARE of the
    nonempty cells fully match a reading (after the unit is removed), and at least one cell is nonempty."""
    out = []
    for name in names:
        if not name.strip() or name in skip:
            continue
        cells = [row.get(name, "") for row in rows]
        filled = [c for c in cells if not is_missing(c)]
        read = [c for c in filled if _READING.match(normalise_reading(c))]
        if filled and len(read) >= shared.READING_COLUMN_SHARE * len(filled):
            out.append(name)
    return out


def _listed_more(names: list[str], limit: int) -> str:
    """Names joined as "A, B and C", at most ``limit`` of them, then "and k more"."""
    if len(names) > limit:
        return message("more", list=_listed(names[:limit]), k=len(names) - limit)
    if len(names) > 1:
        return _listed(names[:-1]) + shared.MESSAGES["and"] + names[-1]
    return "".join(names)


def _resolve_columns(fieldnames: list[str], mic_column: str | None = None, wide: bool = False,
                     columns: dict | None = None, ignore: list[str] | None = None, path: Any = "",
                     rows: list[dict] | None = None, skip: set | None = None) -> dict[str, str]:
    """The column of each role, or the error that names what is missing, unknown or named twice. ``columns`` names
    columns for roles explicitly (``mic_column`` is the column of the readings); ``ignore`` names columns that take no
    role; ``rows`` (the first data rows) and ``skip`` serve the hint for a table that is wide."""
    columns = dict(columns or {})
    ignore = list(ignore or [])
    options = {role: "--column" for role in columns}
    if mic_column is not None:
        columns["mic"] = mic_column
        options["mic"] = "--mic-column"
    named = [n for n in fieldnames if n.strip()]
    found_text = _columns_found(fieldnames)
    lower = {n.strip().lower() for n in named}
    for role, header in columns.items():
        if header.strip().lower() not in lower:
            shown = header if options[role] == "--mic-column" else f"{role}={header}"
            raise ValidationError(message("column_unknown", option=options[role], name=_quoted_option(shown),
                                          file=path, found=found_text))
    for name in ignore:
        if name.strip().lower() not in lower:
            raise ValidationError(message("column_unknown", option="--ignore-column", name=_quoted_option(name),
                                          file=path, found=found_text))
    found = _candidates(fieldnames, wide, columns, ignore)
    resolved = {}
    for role in ("species", "drug", "mic", "panel"):
        present = found.get(role) or []
        if len(present) > 1:
            option = "--mic-column NAME" if role == "mic" else f"--column {role}=NAME"
            raise ValidationError(message("alias_clash", file=path, names=_listed(present), field=_ROLE_WORDS[role],
                                          option=option))
        if present:
            resolved[role] = present[0]
    missing = [role for role in _required(wide) if role not in resolved]
    if not missing:
        return resolved
    if wide:
        raise ValidationError(message("column_required.wide", file=path, found=found_text))
    if "mic" in missing:
        taken = set(resolved.values()) | (skip or set()) | set(ignore)
        looks = _reading_columns(fieldnames, rows or [], taken)
        if len(looks) > 1:
            drug_options = "".join(" " + shared.shell_option("--drug-column", n) for n in looks)
            raise ValidationError(message("column_mic_wide", file=path, columns=_listed_more(looks, shared.HINT_COLUMNS),
                                          drug_options=drug_options))
        if missing == ["mic"]:
            if looks:
                raise ValidationError(message("column_mic_one", file=path, found=found_text, column=looks[0],
                                              option=shared.shell_option("--mic-column", looks[0])))
            raise ValidationError(message("column_mic_none", file=path, found=found_text,
                                          names=_listed(shared.MIC_HEADERS)))
    if len(missing) == len(_required(wide)):
        raise ValidationError(message("column_none", file=path, rows=shared.HEADER_SEARCH_ROWS, found=found_text))
    accepted = {"species": _COLUMN_ALIASES["species"], "drug": _COLUMN_ALIASES["drug"], "mic": shared.MIC_HEADERS}
    raise ValidationError(message("column_required", file=path,
                                  fields=_listed_more([_ROLE_WORDS[m] for m in missing], len(missing)),
                                  found=found_text,
                                  names=shared.MESSAGES["parts_separator"].join(
                                      f"{_ROLE_WORDS[m]}: {_listed(accepted[m])}" for m in missing)))


def _listed(names) -> str:
    return shared.MESSAGES["list_separator"].join(names)


def _columns_found(fieldnames: list[str]) -> str:
    """The named columns of a table, for a message; 'none' if there are none."""
    return _listed(n for n in fieldnames if n.strip()) or shared.MESSAGES["none"]


def _os_reason(exc: OSError, path: Any) -> str:
    if isinstance(exc, FileNotFoundError):
        return message("file_not_found", file=path)
    if isinstance(exc, PermissionError):
        return message("file_permission", file=path)
    return message("file_unreadable", file=path, error=exc.strerror or exc)


def _note(kind: str, row: int, isolate: str | None, kept_row: int | None, kept_missing: bool,
          reading: str | None, time: str | None = None, kept_time: str | None = None) -> dict:
    """A row set aside: kind (missing, duplicate, empty_first, and for a Sensititre export retest, retest_lost,
    retest_same_time), its row, isolate, the row kept instead and whether that has no reading, its reading as written,
    the test times of the row and of the row kept (Sensititre exports; None for tables) and the text of the note."""
    note = {"kind": kind, "row": row, "isolate": isolate, "kept_row": kept_row, "kept_missing": kept_missing,
            "reading": reading, "time": time, "kept_time": kept_time}
    note["message"] = messages.note_text(note)
    return note


def _swin_export(path: str | Path, accept: Any) -> dict | None:
    """The Sensititre SWIN export in a text file that the table reader cannot use, else None: the file is
    tried as a SWIN export only when it cannot be decoded or split into records, or none of its first
    HEADER_SEARCH_ROWS rows is accepted as the row of column names, so that every table is read as before."""
    if Path(path).suffix.lower() not in shared.SWIN["suffixes"]:
        return None
    try:
        data = Path(path).read_bytes()
    except OSError:
        return None  # the table reader names the problem, in its own order
    try:
        lines = records(decode(data, path), path)
    except ValidationError:
        pass
    else:
        for number, line in enumerate(lines[:shared.HEADER_SEARCH_ROWS], start=1):
            values = _candidate(line, number, path)
            if values is not None and accept(values):
                return None
    from . import swin
    return swin.detect(data)


#: The options that do not apply to a Sensititre SWIN export, whose columns are fixed, in the order they are named.
SWIN_OPTIONS = tuple(shared.SWIN['options'])


def read_long_table(
    path: str | Path,
    wide: bool = False,
    unit_column: str | None = None,
    drug_columns: list[str] | None = None,
    group_by: list[str] | None = None,
    sheet: str | None = None,
    mic_column: str | None = None,
    columns: dict | None = None,
    ignore_columns: list[str] | None = None,
    panel_name: str | None = None,
    info: dict | None = None,
) -> dict[tuple[str, ...], BatchCell]:
    """Group the readings of a long or wide table into cells: species x drug x panel,
    and the values of the ``group_by`` columns. With ``unit_column``, the first row per
    declared unit is selected before the MIC is inspected, including missing readings.
    ``mic_column`` (or ``columns['mic']``) names the column of the readings exactly; otherwise ``mic`` or a header of
    MIC readings. ``columns`` names the column of a role (species, drug, panel, mic); ``ignore_columns`` names columns
    that take no role; ``panel_name`` is the panel of every row of a table without a panel column. ``info`` receives
    what the reader found: the row of the column names, the title rows above it, the separator or sheet, the number of
    rows, the column of each role and the columns not used."""
    cells: dict[tuple[str, ...], BatchCell] = {}
    seen_units: dict[tuple[str, ...], tuple[int, bool]] = {}
    info = {} if info is None else info
    columns = dict(columns or {})
    named_columns = bool(columns)
    for role in columns:
        if role not in shared.ROLES:
            raise ValidationError(message("column_role_unknown", text=f"{role}={columns[role]}"))
    if mic_column is not None and columns.get("mic", mic_column).strip().lower() != mic_column.strip().lower():
        raise ValidationError(message("column_role_twice", role="mic"))
    named_mic = mic_column is None and "mic" in columns
    if mic_column is None:
        mic_column = columns.pop("mic", None)
    else:
        columns.pop("mic", None)
    ignore = list(ignore_columns or [])
    try:
        if wide and mic_column is not None:
            raise ValidationError(message("mic_column_wide"))
        explicit = dict(columns, **({"mic": mic_column} if mic_column is not None else {}))
        accept = _accepts(wide, explicit, ignore)
        export = _swin_export(path, accept)
        if export is not None:
            given = (wide, drug_columns, unit_column, group_by, sheet, mic_column is not None and not named_mic,
                     named_columns, ignore)
            option = next((name for name, value in zip(SWIN_OPTIONS, given) if value), None)
            if option is not None:
                raise ValidationError(message("swin_option", option=option, file=path))
            from . import swin
            return swin.read(export, path, panel_name, info)
        reader = _table(path, sheet, accept, info)
        fieldnames = next(reader)
        named = [f for f in fieldnames if f.strip()]  # a trailing delimiter adds ""
        by_lower = {f.strip().lower(): f for f in named}
        strata_keys = []
        for name in group_by or []:
            if name.strip().lower() not in by_lower:
                raise ValidationError(message("column_unknown", option="--by", name=_quoted_option(name), file=path,
                                              found=_columns_found(fieldnames)))
            if name.strip().lower() in RESERVED_COLUMNS:
                raise ValidationError(message("group_reserved", column=_quoted_option(name)))
            strata_keys.append(by_lower[name.strip().lower()])
        unit_key = None
        if unit_column is not None:
            unit_key = by_lower.get(unit_column.strip().lower())
            if unit_key is None:
                raise ValidationError(message("column_unknown", option="--isolate-column",
                                              name=_quoted_option(unit_column), file=path,
                                              found=_columns_found(fieldnames)))
        head: list[tuple[int, dict]] = []
        try:
            resolved = _resolve_columns(fieldnames, mic_column, wide, columns, ignore, path)
        except ValidationError:
            if wide or mic_column is not None or not fieldnames:
                raise
            try:
                for item in reader:
                    head.append(item)
                    if len(head) >= shared.READING_COLUMN_ROWS:
                        break
            except ValidationError:
                pass  # a row that does not fit the column names: the missing columns are the message to give
            resolved = _resolve_columns(fieldnames, mic_column, wide, columns, ignore, path,
                                        [row for _, row in head], {unit_key, *strata_keys})
        if panel_name is not None and "panel" in resolved:
            raise ValidationError(message("panel_name_with_column", name=_quoted_option(panel_name), file=path,
                                          column=resolved["panel"]))
        drug_list: list[str] = []
        if wide:
            if drug_columns:
                absent = [d for d in drug_columns if d.strip().lower() not in by_lower]
                if absent:
                    raise ValidationError(message("column_unknown", option="--drug-column",
                                                  name=_quoted_option(absent[0]), file=path,
                                                  found=_columns_found(fieldnames)))
                drug_list = [by_lower[d.strip().lower()] for d in drug_columns]
            else:
                skip = {resolved.get("species"), resolved.get("panel"), unit_key, *strata_keys}
                drug_list = [f for f in named if f not in skip]
            if not drug_list:
                raise ValidationError(message("no_drug_columns", file=path))
        mic_unit_keys = [by_lower[k] for k in MIC_UNIT_COLUMNS
                         if k in by_lower and by_lower[k] != unit_key]
        used = {*resolved.values(), *strata_keys, *mic_unit_keys, *drug_list, unit_key}
        info.update(columns=dict(resolved), unused=[f for f in named if f not in used], unit_column=unit_key,
                    drug_columns=list(drug_list), by=list(strata_keys), panel_name=panel_name, wide=wide)
        # without an isolate column, the columns not used are watched for one that may name the isolates
        watched = [] if unit_key else list(info["unused"])
        values_seen: dict[tuple, list[int]] = {}
        filled: Counter = Counter()
        repeated: Counter = Counter()
        first_repeat: dict[str, tuple] = {}
        for number, row in itertools.chain(head, reader):
            for name in mic_unit_keys:
                u = (row.get(name) or '').strip().lower().replace('µ', 'u').replace('μ', 'u').replace(' ', '')
                if u not in MIC_UNITS:
                    raise ValidationError(message("unit_unsupported", file=path, row=number, column=name))
            species = (row.get(resolved["species"]) or "").strip()
            if "panel" in resolved:
                panel = (row.get(resolved["panel"]) or "").strip()
            else:
                panel = panel_name.strip() if panel_name is not None else ""
            unit = (row.get(unit_key) or "").strip() if unit_key else None
            strata = tuple((row.get(k) or "").strip() for k in strata_keys)
            if wide:
                pairs = [(d.strip(), row.get(d), d, d) for d in drug_list]
            else:
                pairs = [((row.get(resolved["drug"]) or "").strip(), row.get(resolved["mic"]),
                          resolved["mic"], resolved["drug"])]
            for drug, value, reading_column, drug_header in pairs:
                key = (species, drug, panel, *strata)
                cell = cells.get(key)
                if cell is None:
                    cell = cells[key] = BatchCell(species, drug, panel, strata)
                cell.rows.append(number)
                for name in watched:
                    text = (row.get(name) or "").strip()
                    if text:
                        filled[name] += 1
                        rows_of = values_seen.setdefault((name, key, text), [])
                        if rows_of:
                            repeated[name] += 1
                            first_repeat.setdefault(name, (key, text))
                        rows_of.append(number)
                empty = [c for c, v in ((resolved["species"], species), (drug_header, drug)) if not v]
                if empty:
                    cell.records.append(messages.record(number, ", ".join(empty), None, "MISSING_SPECIES_OR_DRUG",
                                                        messages.missing_species_or_drug(number, empty)))
                empty = [k for k, v in zip(strata_keys, strata) if not v]
                if empty:
                    cell.records.append(messages.record(number, ", ".join(empty), None, "MISSING_STRATUM",
                                                        messages.missing_stratum(number, empty)))
                missing = is_missing(value)
                if unit is not None:
                    if unit == "":
                        cell.problems["MISSING_UNIT"] += 1
                        cell.records.append(messages.record(number, unit_key, None, "MISSING_UNIT",
                                                            messages.missing_unit(number, unit_key)))
                        continue
                    first = seen_units.get((unit, *key))
                    if first is not None:
                        cell.duplicates_removed += 1
                        reading = None if missing else value.strip()
                        lost = first[1] and reading is not None
                        cell.notes.append(_note("empty_first" if lost else "duplicate", number, unit, first[0],
                                                first[1], reading))
                        continue
                    seen_units[(unit, *key)] = (number, missing)
                if missing:
                    cell.missing += 1
                    cell.notes.append(_note("missing", number, unit, None, False, None))
                else:
                    cell.readings.append(value.strip())
                    cell.reading_rows.append(number)
                    cell.reading_columns.append(reading_column)
        info["isolate_hints"] = _isolate_hints(watched, filled, repeated, first_repeat, values_seen, list(cells))
    except OSError as exc:
        raise ValidationError(_os_reason(exc, path)) from exc
    return cells


_ISOLATE_HEADER = re.compile(shared.PATTERNS["isolate_header"], re.I)
_ISOLATE_HEADER_CAMEL = re.compile(shared.PATTERNS["isolate_header_camel"])


def _isolate_hints(watched, filled, repeated, first_repeat, values_seen, order):
    """The columns not used that may name the isolates: a name that says so (isolate, strain, id), or a value that
    repeats within a group while at most one row in shared.ISOLATE_HINT_RATIO of the rows with a value repeats an
    earlier value of its group. Each hint: column, and the first value (in row order) that repeats within a group, the
    index of that group among the cells and every row of it with that value (value None when no value repeats)."""
    hints = []
    for name in watched:
        named = bool(_ISOLATE_HEADER.search(name) or _ISOLATE_HEADER_CAMEL.search(name))
        few = 0 < repeated[name] and repeated[name] * shared.ISOLATE_HINT_RATIO <= filled[name]
        if not (named or few):
            continue
        hint = {"column": name, "value": None, "group": None, "rows": []}
        if name in first_repeat:
            key, value = first_repeat[name]
            hint.update(value=value, group=order.index(key), rows=list(values_seen[(name, key, value)]))
        hints.append(hint)
    return hints


def _key(name: str) -> str:
    return name.strip().casefold()


def _normalise_panels(panels: dict[str, Any] | None) -> dict[str, dict[str, Any]] | None:
    """Declared panels keyed without regard to case and surrounding spaces."""
    if panels is None:
        return None
    if not isinstance(panels, dict) or not all(isinstance(v, dict) for v in panels.values()):
        raise ValidationError(message("panels_shape"))
    out: dict[str, dict[str, Any]] = {}
    for panel, drugs in panels.items():
        entry = out.setdefault(_key(panel), {})
        for drug, values in drugs.items():
            if _key(drug) in entry:
                raise ValidationError(message("panels_twice", panel=panel, drug=drug))
            entry[_key(drug)] = values
    return out
