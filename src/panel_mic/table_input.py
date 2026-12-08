"""Reading laboratory tables of MIC values for ``panel-mic analyse``.

Long format: one row per isolate and agent, with columns ``species``, ``drug``,
``mic`` and optionally ``panel``. Wide format (``wide=True``): one row per isolate and
one column per agent. Column names are matched without regard to case, and
``organism``/``antimicrobial``/``agent`` are accepted for ``species``/``drug``. The
input is a CSV file, whose delimiter (comma, semicolon or tab) is detected, or an Excel
workbook. A reading is what the laboratory system prints (``0.5``, ``<=0.25``, ``>8``,
with or without a unit); a combination agent may carry its second component after a
slash. Missing tokens (``NA``, ``ND``, ``NT``, ``-``, empty) are counted as missing
readings and are not counted in n. Rows are grouped into cells by species, drug, panel and any ``group_by``
columns. With ``unit_column``, only the first row of each unit is kept in each cell,
selected before its reading is examined. The tested concentrations come from the declared panel map.
"""
from __future__ import annotations

import csv
import math
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator

from .errors import TableValidationError as ValidationError
from .tabular import check_header, checked_row


#: Declared and printed concentrations must lie in this range (mg/L); a panel needs one or more.
MINIMUM_CONCENTRATION = 1e-6
MAXIMUM_CONCENTRATION = 1e6
MINIMUM_THRESHOLDS = 1


_READING = re.compile(
    r"^\s*(<=|=<|>=|≤|≥|<|>|=)?\s*"
    r"([0-9]*\.?[0-9]+(?:[eE][-+]?[0-9]+)?)"
    r"(?:\s*/\s*([0-9]*\.?[0-9]+))?\s*$"
)


_OPERATOR = {None: "=", "=": "=", "<=": "<=", "=<": "<=", "≤": "<=", "<": "<=",
             ">": ">", ">=": ">=", "≥": ">="}


#: Printed tokens that mean "no reading".
MISSING_TOKENS = frozenset({"", "na", "n/a", "nd", "nt", "-", "--", "\u2013", "\u2014", ".",
                            "null", "none"})


_UNIT = re.compile(r"\s*(mg/l|µg/ml|μg/ml|ug/ml|mcg/ml)\s*$", re.IGNORECASE)


#: 1,024 or 2.048: a thousands separator or a decimal mark cannot be told apart.
_AMBIGUOUS = re.compile(r"^\s*(<=|=<|>=|≤|≥|<|>|=)?\s*[1-9][0-9]{0,2}[.,][0-9]{3}\s*$")


#: Accepted column names, matched without regard to case.
_COLUMN_ALIASES = {
    "species": ("species", "organism"),
    "drug": ("drug", "antimicrobial", "agent", "antibiotic"),
    "mic": ("mic",),
    "panel": ("panel", "plate"),
}


#: Tolerance for rounded partner ratios and separation of declared concentrations.
#: Matching a MIC to a concentration uses the explicit aliases below, not this tolerance.
_LOG2_TOLERANCE = 0.1


#: The printed spellings of the standard twofold series below 0.25 mg/L used by CLSI
#: (0.12, 0.06, 0.03, 0.015, 0.008, ...) and EUCAST (0.125, 0.06, 0.03, 0.016, 0.008,
#: ...). Any other value is taken as written, and a panel on another grid must be
#: declared. This is a closed list, not a numerical neighbourhood around each well.
_PRINTED_ALIASES = {
    0.12: 0.125, 0.06: 0.0625, 0.03: 0.03125, 0.015: 0.015625, 0.016: 0.015625,
    0.008: 0.0078125, 0.004: 0.00390625, 0.002: 0.001953125,
    0.001: 0.0009765625, 0.0005: 0.00048828125,
}


QUANTILE_LABELS = {0.5: "MIC50", 0.9: "MIC90", 0.95: "P95", 0.99: "P99", 0.999: "P99.9"}

#: Column names that a --by column may not use (names of the version 1 batch table).
RESERVED_COLUMNS = frozenset({
    "species", "drug", "panel", "status", "reason", "n", "n_readings", "missing_readings",
    "duplicates_removed", "independence", "problem_rows", "concentrations",
    "concentrations_source", "filled_concentrations", "counts", "share_above_top",
    "reach", "share_above_min", "concentration_aliases", "range (mg/l)",
    "range source", "% above top", *[label.lower() for label in QUANTILE_LABELS.values()],
    *[f"{label.lower()}_{suffix}" for label in QUANTILE_LABELS.values()
      for suffix in ("above_pvalue", "inside_pvalue", "above_lowest_pvalue", "bounded",
                     "set", "range", "report_as", "isolates_needed", "point_release")],
})


def normalise_reading(text: str) -> str:
    """Strip a trailing unit and read a decimal comma as a decimal point."""
    text = _UNIT.sub("", text.strip())
    if "," in text and "." not in text:
        text = text.replace(",", ".")
    return text


def is_missing(text: str | None) -> bool:
    return text is None or text.strip().lower() in MISSING_TOKENS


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


def _sniff(handle) -> csv.Dialect | type[csv.Dialect]:
    sample = handle.read(65536)
    handle.seek(0)
    try:
        return csv.Sniffer().sniff(sample, delimiters=",;\t")
    except csv.Error:
        return csv.excel


def _cell_text(value: Any) -> str:
    """An Excel cell as the text a CSV export would hold."""
    if value is None:
        return ""
    if isinstance(value, float):
        return format(value, ".15g")
    return str(value)


def _table(path: str | Path, sheet: str | None) -> Iterator[Any]:
    """Yield the column names, then one dict per row with every value as text."""
    if Path(path).suffix.lower() in (".xlsx", ".xlsm"):
        try:
            from openpyxl import load_workbook
        except ImportError as exc:
            raise ValidationError(
                "Excel input needs openpyxl; install it with: pip install panel-mic[excel]"
            ) from exc
        workbook = formulas = None
        try:
            workbook = load_workbook(path, read_only=True, data_only=True)
            formulas = load_workbook(path, read_only=True, data_only=False)
        except Exception as exc:  # openpyxl raises several unrelated types
            if workbook is not None:
                workbook.close()
            raise ValidationError(f"Cannot read Excel input {path}: {exc}") from exc
        try:
            if sheet is not None and sheet not in workbook.sheetnames:
                raise ValidationError(f"sheet {sheet!r} not in {path}: {workbook.sheetnames}")
            selected = workbook[sheet] if sheet else workbook.worksheets[0]
            rows = selected.iter_rows(values_only=True)
            formula_rows = formulas[selected.title].iter_rows()
            header = next(rows, None)
            formula_header = next(formula_rows, ())
            if any(cell.data_type == "f" for cell in formula_header):
                raise ValidationError("table row 1 contains a formula in the header; save values")
            names = [_cell_text(v).strip() for v in (header or ())]
            check_header(names)
            yield names
            for number, (values, cells) in enumerate(zip(rows, formula_rows), start=2):
                for index, cell in enumerate(cells):
                    if cell.data_type == "f":
                        if not names[index]:
                            raise ValidationError(
                                f"table row {number} contains a formula in an unnamed column")
                        if values[index] is None:
                            raise ValidationError(
                                f"table row {number} has a formula without a cached value; "
                                "recalculate the workbook and save values before analysis")
                row = checked_row(names, [_cell_text(v) for v in values], number)
                if row is not None:
                    yield row
        finally:
            workbook.close()
            formulas.close()
        return
    if Path(path).suffix.lower() == ".xls":
        raise ValidationError("Excel .xls files are not read; save the sheet as .xlsx or CSV")
    if sheet is not None:
        raise ValidationError("--sheet applies to Excel input only")
    with open(path, newline="", encoding="utf-8-sig") as handle:
        reader = csv.reader(handle, dialect=_sniff(handle), strict=True)
        names = next(reader, [])
        check_header(names)
        yield names
        for values in reader:
            row = checked_row(names, values, reader.line_num)
            if row is not None:
                yield row


def _resolve_columns(fieldnames: list[str]) -> dict[str, str]:
    lower = {name.strip().lower(): name for name in fieldnames if name is not None}
    resolved = {}
    for canonical, aliases in _COLUMN_ALIASES.items():
        present = [alias for alias in aliases if alias in lower]
        if len(present) > 1:
            raise ValidationError(
                f"columns {', '.join(lower[a] for a in present)} all name the {canonical}; "
                "keep one of them")
        if present:
            resolved[canonical] = lower[present[0]]
    return resolved


def read_long_table(
    path: str | Path,
    wide: bool = False,
    unit_column: str | None = None,
    drug_columns: list[str] | None = None,
    group_by: list[str] | None = None,
    sheet: str | None = None,
) -> dict[tuple[str, ...], BatchCell]:
    """Group the readings of a long or wide table into cells: species x drug x panel,
    and the values of the ``group_by`` columns. With ``unit_column``, the first row per
    declared unit is selected before the MIC is inspected, including missing readings."""
    cells: dict[tuple[str, ...], BatchCell] = {}
    seen_units: set[tuple[str, ...]] = set()
    try:
        reader = _table(path, sheet)
        fieldnames = next(reader)
        columns = _resolve_columns(fieldnames)
        required = ("species",) if wide else ("species", "drug", "mic")
        missing = [c for c in required if c not in columns]
        if missing:
            raise ValidationError(
                "batch input requires columns "
                + ("species and one column per drug (--wide)" if wide
                   else "species, drug and mic")
                + "; missing: " + ", ".join(missing)
            )
        fieldnames = [f for f in fieldnames if f.strip()]  # a trailing delimiter adds ""
        by_lower = {f.strip().lower(): f for f in fieldnames}
        strata_keys = []
        for name in group_by or []:
            if name.strip().lower() not in by_lower:
                raise ValidationError(f"--by {name!r} is not a column of the input")
            if name.strip().lower() in RESERVED_COLUMNS:
                raise ValidationError(f"--by {name!r} clashes with an output column; rename it")
            strata_keys.append(by_lower[name.strip().lower()])
        unit_key = None
        if unit_column is not None:
            unit_key = by_lower.get(unit_column.strip().lower())
            if unit_key is None:
                raise ValidationError(f"--unit-column {unit_column!r} is not a column of the input")
        drug_list: list[str] = []
        if wide:
            if drug_columns:
                absent = [d for d in drug_columns if d.strip().lower() not in by_lower]
                if absent:
                    raise ValidationError("drug columns not in the input: " + ", ".join(absent))
                drug_list = [by_lower[d.strip().lower()] for d in drug_columns]
            else:
                skip = {columns.get("species"), columns.get("panel"), unit_key, *strata_keys}
                drug_list = [f for f in fieldnames if f not in skip]
            if not drug_list:
                raise ValidationError("--wide input has no drug columns")
        mic_unit_keys = [by_lower[k] for k in ('mic_unit', 'mic_units', 'concentration_unit', 'unit', 'units')
                         if k in by_lower and by_lower[k] != unit_key]
        for row in reader:
            for name in mic_unit_keys:
                u = (row.get(name) or '').strip().lower().replace('µ', 'u').replace('μ', 'u').replace(' ', '')
                if u not in {'mg/l', 'ug/ml', 'mcg/ml'}:
                    raise ValidationError(f"unsupported or missing MIC unit in {name!r}; use mg/L or ug/mL")
            species = (row.get(columns["species"]) or "").strip()
            panel = (row.get(columns["panel"]) or "").strip() if "panel" in columns else ""
            unit = (row.get(unit_key) or "").strip() if unit_key else None
            strata = tuple((row.get(k) or "").strip() for k in strata_keys)
            if wide:
                pairs = [(d.strip(), row.get(d)) for d in drug_list]
            else:
                pairs = [((row.get(columns["drug"]) or "").strip(), row.get(columns["mic"]))]
            for drug, value in pairs:
                key = (species, drug, panel, *strata)
                cell = cells.get(key)
                if cell is None:
                    cell = cells[key] = BatchCell(species, drug, panel, strata)
                if unit is not None:
                    if unit == "":
                        cell.problems["MISSING_UNIT"] += 1
                        continue
                    if (unit, *key) in seen_units:
                        cell.duplicates_removed += 1
                        continue
                    seen_units.add((unit, *key))
                if is_missing(value):
                    cell.missing += 1
                else:
                    cell.readings.append(value.strip())
    except OSError as exc:
        raise ValidationError(f"Cannot read batch input {path}: {exc}") from exc
    except csv.Error as exc:
        raise ValidationError(f"Cannot parse batch input {path}: {exc}") from exc
    except UnicodeDecodeError as exc:
        raise ValidationError(
            f"{path} is not UTF-8 text; save it as UTF-8 (in Excel: CSV UTF-8)") from exc
    return cells


def _key(name: str) -> str:
    return name.strip().casefold()


def _normalise_panels(panels: dict[str, Any] | None) -> dict[str, dict[str, Any]] | None:
    """Declared panels keyed without regard to case and surrounding spaces."""
    if panels is None:
        return None
    if not isinstance(panels, dict) or not all(isinstance(v, dict) for v in panels.values()):
        raise ValidationError(
            "--panels must map each panel name to an object of drug -> concentrations")
    out: dict[str, dict[str, Any]] = {}
    for panel, drugs in panels.items():
        entry = out.setdefault(_key(panel), {})
        for drug, values in drugs.items():
            if _key(drug) in entry:
                raise ValidationError(
                    f"--panels declares {panel}/{drug} twice (names differ only in case)")
            entry[_key(drug)] = values
    return out
