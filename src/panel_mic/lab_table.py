"""Laboratory tables: one reference per species, drug, panel and stratum, analysed with the top-well rule.

An empty or missing reading is not a reading: it is left out of n and counted separately.
Invalid cohorts remain visible in the output with named reasons, and each refused group carries ``problems``: one
record per offending row (row number, column, reading as written, code, message) or one record for the whole group.
"""
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
from ._version import __version__
from .errors import ValidationError, PanelMICError
from .request import analyze, percentiles, DEFAULT_PERCENTILES
from .models import grid as validate_grid
from .report import missing_line
from .wording import _B, _W, check_design_effect, count_decision
from . import messages, shared
from .shared import message
from . import table_input as old

#: Column named in a message when a cell was not built from a table (no header is known): the name ``mic``.
DEFAULT_READING_COLUMN = shared.COLUMN_ALIASES['mic'][0]
#: Written readings that are not readings but have their own message: spreadsheet formula errors and interpretations.
EXCEL_ERRORS = frozenset(shared.EXCEL_ERRORS)
INTERPRETATION_TOKENS = frozenset(shared.INTERPRETATION_TOKENS)
#: The outcome of reading the rows without a reading of a group, by the decision and its worst case.
STAYS = {'within the panel': 'stays_within', 'above the panel': 'stays_above'}


def missing_worst_case(row, alpha, design_effect):
    """What reading the k rows without a reading of an analysed group could do to its decisions, or None
    when there are none. Counting them as readings unclear at U, (n + k, A, M + k), is the least favourable case for
    both decisions: a decision that holds there holds whatever they read. Per result: the decision, the worst-case
    decision and its type, the outcome stays_within, stays_above, could_change, unresolved (the decision is
    unresolved; the worst case is recorded) or no_decision (independence not declared), and ``change``: for
    could_change the numbers of missing_change, else None. ``line`` is the line of the report."""
    k = row['missing_readings']
    if not k or row['status'] == 'REFUSED':
        return None
    results = row['results']
    n, a, m = results[0]['n'], results[0]['A'], results[0]['M']
    if any((r['n'], r['A'], r['M']) != (n, a, m) for r in results):
        raise ArithmeticError('the results of one group disagree in n, A or M')
    out = []
    for r in results:
        decision, kind, outcome, change = r['decision'], None, 'no_decision', None
        worst = None
        if decision is not None:
            worst, kind = count_decision(n + k, a, m + k, r['p'], alpha, design_effect)
            if decision == 'unresolved':
                outcome = 'unresolved'
            elif worst == decision:
                outcome = STAYS[decision]
            else:
                outcome = 'could_change'
                change = missing_change(decision, n, a, m, k, r['p'], alpha, design_effect, r['threshold'], r['unit'])
        out.append({'quantile': r['quantile'], 'p': r['p'], 'decision': decision, 'worst_case_decision': worst,
                    'worst_case_unresolved_type': kind, 'outcome': outcome, 'change': change})
    check = {'k': k, 'n': n + k, 'A': a, 'M': m + k, 'results': out}
    check['line'] = missing_line(check)
    return check


def missing_change(decision, n, a, m, k, p, alpha, d, u, unit):
    """How many of the k isolates without a reading must read against a decision ('within the panel' or 'above the
    panel') that reading them could change, with n isolates read, a of them above U and m unclear at U:
    {direction, c, k, n, U, unit, share}. Within: c of the k read above U (unclear counts as above), c = W(n + k) -
    (A + M) + 1, share (A + M)/n, direction 'above'. Above: c of the k read at or below U (unclear counts as at or
    below), c = A + k - B(n + k) + 1, share (n - A)/n, direction 'at_or_below'. ``share`` is the exact fraction
    {numerator, denominator} and its text in the report. c is checked by recomputing the decision: it holds with
    c - 1 of the k against it and changes with c."""
    if decision == 'within the panel':
        direction, c, x = 'above', _W(n + k, p, alpha, d) - (a + m) + 1, a + m
        held = [count_decision(n + k, a, m + j, p, alpha, d)[0] for j in (c - 1, c)]
    else:
        direction, c, x = 'at_or_below', a + k - _B(n + k, p, alpha, d) + 1, n - a
        held = [count_decision(n + k, a + k - j, m + j, p, alpha, d)[0] for j in (c - 1, c)]
    if not 1 <= c <= k or held[0] != decision or held[1] == decision:
        raise ArithmeticError('the count that changes the decision does not hold on recomputation')
    return {'direction': direction, 'c': c, 'k': k, 'n': n, 'U': u, 'unit': unit,
            'share': {'numerator': x, 'denominator': n, 'text': shared.fill(shared.REPORT_TEMPLATES['missing.share'],
                                                                            {'share': x / n})}}


def _from_cell(cell, code, text):
    """The records of a cell with this code found while reading; one record for the whole group if there are none."""
    found = [r for r in cell.records if r['code'] == code]
    return found or [messages.record(None, None, None, code, text)]


def _why_unparseable(text):
    """Why a reading cannot be read, in this order: 'excel_error' (a spreadsheet formula error such as #N/A),
    'interpretation' (S, I or R instead of a MIC), 'ambiguous', 'date', 'lost_sign', then 'text', 'range' or
    'second'."""
    key = shared.token_key(text)
    if key in EXCEL_ERRORS:
        return 'excel_error'
    if key in INTERPRETATION_TOKENS:
        return 'interpretation'
    if old._AMBIGUOUS.match(old._UNIT.sub('', text.strip())):
        return 'ambiguous'
    if messages.DATE_LIKE.fullmatch(text.strip()):
        return 'date'
    if messages.LOST_SIGN.match(text.strip()):
        return 'lost_sign'
    match = old._READING.match(old.normalise_reading(text))
    if match is None:
        return 'text'
    value = float(match.group(2))
    if not math.isfinite(value) or not old.MINIMUM_CONCENTRATION <= value <= old.MAXIMUM_CONCENTRATION:
        return 'range'
    return 'second'


def _position(cell, index):
    """Row and column header of a reading; None for a cell that was not read from a table."""
    row = cell.reading_rows[index] if index < len(cell.reading_rows) else None
    column = cell.reading_columns[index] if index < len(cell.reading_columns) else None
    return row, column


def _reference(cell, declared, iid, problems=None, names=None):
    """The reference of one cell and its declared series, or ValidationError with the 3.0.0 reason. The problem
    records that explain the reason are appended to ``problems``; ``names`` is the panel map as written
    ({panel: [drugs]}), used to say what is declared."""
    sink = [] if problems is None else problems

    def refuse(error, records):
        sink.extend(records)
        raise error

    if not cell.species or not cell.drug:
        empty = [c for c, v in (('species', cell.species), ('drug', cell.drug)) if not v]
        refuse(ValidationError('MISSING_SPECIES_OR_DRUG'), _from_cell(
            cell, 'MISSING_SPECIES_OR_DRUG', messages.missing_species_or_drug(None, empty)))
    if any(not v for v in cell.strata):
        refuse(ValidationError('MISSING_STRATUM'), _from_cell(
            cell, 'MISSING_STRATUM', messages.missing_stratum(None, [shared.PROBLEM_MESSAGES['MISSING_STRATUM.column']])))
    if cell.problems:
        records = []
        for code in sorted(cell.problems):
            records.extend(_from_cell(cell, code, messages.counted(code, cell.problems[code])))
        refuse(ValidationError(', '.join(f'{k}:{v}' for k, v in sorted(cell.problems.items()))), records)
    panel = declared.get(old._key(cell.panel), {})
    if old._key(cell.drug) not in panel:
        refuse(ValidationError('PANEL_NOT_DECLARED'), [messages.record(
            None, None, None, 'PANEL_NOT_DECLARED', messages.panel_not_declared(cell.panel, cell.drug, names or {}))])
    raw = panel[old._key(cell.drug)]
    # Validate first without float coercion: booleans, malformed values and duplicates fail.
    try:
        validate_grid(raw)
    except ValidationError as exc:
        refuse(exc, [messages.record(None, None, None, 'INVALID_DECLARED_PANEL',
                                     messages.invalid_declared_panel(cell.panel, cell.drug, raw))])
    series = old._declared_series(raw)
    if series is None:
        refuse(ValidationError('INVALID_DECLARED_PANEL'), [messages.record(
            None, None, None, 'INVALID_DECLARED_PANEL', messages.invalid_declared_panel(cell.panel, cell.drug, raw))])
    observations = Counter()
    partners = [];with_partner = 0;aliases = {};issues = Counter();records = [];lacking = []
    for index, value in enumerate(cell.readings):
        row, column = _position(cell, index)
        shown_column = column or DEFAULT_READING_COLUMN
        parsed = old._parse(value)
        if parsed is None:
            issues['UNPARSEABLE_READING'] += 1
            records.append(messages.record(row, column, value, 'UNPARSEABLE_READING', messages.unparseable(
                row, shown_column, value, _why_unparseable(value))))
            continue
        op, v, partner = parsed
        if partner is not None:
            if not 0 < partner < float('inf'):
                issues['INVALID_SECOND_COMPONENT'] += 1
                records.append(messages.record(row, column, value, 'INVALID_SECOND_COMPONENT',
                                               messages.invalid_second(row, shown_column, value)))
                continue
            partners.append((v, partner));with_partner += 1
        else:
            lacking.append((row, column, value))
        i = old._declared_index_of(v, series)
        if i is None:
            issues['READING_NOT_ON_PANEL'] += 1
            records.append(messages.record(row, column, value, 'READING_NOT_ON_PANEL', messages.not_on_panel(
                row, shown_column, value, cell.panel, cell.drug, series, v)))
            continue
        c = series[i]
        if v != c:aliases[old._format(v)] = old._format(c)
        # As in v1, a numerical panel reading denotes the tested interval.
        # Signed results retain their literal bound; '<' is conservatively closed.
        if op == '=':lo, hi, closed = (series[i - 1] if i else 0.), c, False
        elif op in ('<=', '<'):lo, hi, closed = 0., c, False
        else:lo, hi, closed = c, None, op == '>='
        observations[(lo, hi, closed)] += 1
    consistent = old._consistent_partner(partners)
    if partners and (with_partner != len(cell.readings) or not consistent):
        issues['INCONSISTENT_OR_MISSING_SECOND_COMPONENT'] += 1
        if lacking:
            # one record per reading that was read but has no second component
            records.extend(messages.record(row, column, value, 'INCONSISTENT_OR_MISSING_SECOND_COMPONENT',
                                           messages.missing_second(row, column or DEFAULT_READING_COLUMN, value))
                           for row, column, value in lacking)
        else:
            # the second components disagree, or only readings that could not be read lack one
            records.append(messages.record(None, None, None, 'INCONSISTENT_OR_MISSING_SECOND_COMPONENT',
                                           messages.inconsistent_second(consistent)))
    if issues:
        refuse(ValidationError(', '.join(f'{k}:{v}' for k, v in sorted(issues.items()))), records)
    n = len(cell.readings)
    if n < 1:
        refuse(ValidationError('NO_READINGS'), [messages.record(None, None, None, 'NO_READINGS', messages.no_readings(
            len(cell.rows) or cell.missing))])
    rows = [dict(lower=lo, upper=hi, count=count, lower_closed=closed)
            for (lo, hi, closed), count in observations.items()]
    ref = {'intervals': rows, 'iid': iid, 'unit': 'mg/L',
           'label': shared.LABEL_SEPARATOR.join((cell.species, cell.drug, cell.panel, *cell.strata)),
           'metadata': {'original_n': n, 'missing_readings': cell.missing, 'concentration_aliases': aliases,
                        'observation_scheme': 'TRUTHFUL_PANEL_INTERVALS', 'concentrations_source': 'DECLARED'}}
    return ref, series


def analyse_table(path, panels, *, wide=False, unit_column=None, drug_columns=None, group_by=None,
                  sheet=None, iid=False, ps=DEFAULT_PERCENTILES, alpha=.025, design_effect=1, mic_column=None,
                  columns=None, ignore_columns=None, panel_name=None, details=None):
    """Return every species/drug/panel/stratum, including refused cells. Each cell has ``problems``, the records that
    explain a refusal (an empty list for a group that was analysed), ``notes``, the rows set aside (removed
    duplicates, rows without a reading, tests of a Sensititre export replaced by a later test), and
    ``missing_worst_case``, what reading the rows without a reading could do to the decisions (None when there are
    none or the group was refused). ``mic_column`` names the column of the readings of a long table when it is
    not recognised; ``columns`` names the column of any role (species, drug, panel, mic); ``ignore_columns`` names
    columns that take no role; ``panel_name`` is the panel of every row of a table without a panel column.
    ``details``, a dict, receives what the reader found (the row of the column names, title rows, separator or sheet,
    number of rows, the column of each role and the columns not used)."""
    if type(iid) is not bool:raise ValidationError(message('iid_boolean'))
    ps = percentiles(ps)
    design_effect = check_design_effect(design_effect)
    if panels is None:raise ValidationError(message('panels_required'))
    if wide and not drug_columns:raise ValidationError(message('wide_needs_columns'))
    if not wide and drug_columns:raise ValidationError(message('columns_need_wide'))
    if group_by and len(set(x.strip().casefold() for x in group_by)) != len(group_by):raise ValidationError(message('duplicate_grouping'))
    if drug_columns and len(set(x.strip().casefold() for x in drug_columns)) != len(drug_columns):raise ValidationError(message('duplicate_drug'))
    try:
        declared = old._normalise_panels(panels)
        info = {} if details is None else details
        cells = old.read_long_table(path, wide=wide, unit_column=unit_column, drug_columns=drug_columns,
                                    group_by=group_by, sheet=sheet, mic_column=mic_column, columns=columns,
                                    ignore_columns=ignore_columns, panel_name=panel_name, info=info)
    except PanelMICError as exc:
        raise ValidationError(str(exc)) from exc
    if not cells:raise ValidationError(message('no_rows', file=path))
    swin = info.get('swin')
    names = {panel: list(drugs) for panel, drugs in panels.items()}
    out = []
    for cell in cells.values():
        row = {'species': cell.species, 'drug': cell.drug, 'panel': cell.panel,
               'strata': dict(zip(group_by or [], cell.strata)), 'n': None,
               'n_input_rows': len(cell.readings) + cell.missing + cell.duplicates_removed + sum(cell.problems.values()),
               'missing_readings': cell.missing, 'duplicates_removed': cell.duplicates_removed,
               'iid_declared': iid, 'unit_selection': ('LATEST_TEST_TIME' if swin else
                                                       'FIRST_ROW_BEFORE_MIC' if unit_column else 'NONE'),
               'reference': None, 'grid': None, 'results': [], 'status': 'REFUSED', 'reason': None, 'problems': [],
               'notes': [dict(n) for n in sorted(cell.notes, key=lambda n: n['row'])]}
        found = []
        try:
            ref, g = _reference(cell, declared, iid, found, names)
            row.update(n=ref['metadata']['original_n'], reference=ref, grid=g)
            row['results'] = analyze({'operation': 'report', 'reference': ref, 'grid': g,
                                      'percentiles': ps, 'parameters': {'alpha': alpha, 'design_effect': design_effect}})
            row['status'] = 'ANALYSED' if iid else 'IID_NOT_DECLARED'
        except (ValidationError, PanelMICError, OverflowError) as exc:
            row['reason'] = str(exc)
            row['problems'] = found or [messages.record(None, None, None, 'NOT_ANALYSED', messages.analysis_refused(exc))]
        row['missing_worst_case'] = missing_worst_case(row, alpha, design_effect)
        out.append(row)
    refused = sum(r['status'] == 'REFUSED' for r in out)
    return {'schema_version': 'panel_mic.table/v3', 'software_version': __version__,
            'status': 'COMPLETED_WITH_ERRORS' if refused else 'COMPLETED', 'cohorts_invalid': refused,
            'input': {'filename': Path(path).name, 'sha256': hashlib.sha256(Path(path).read_bytes()).hexdigest(),
                      'panel_map_sha256': hashlib.sha256(json.dumps(panels, sort_keys=True, allow_nan=False).encode()).hexdigest(),
                      'unit_column': unit_column, 'sheet': sheet, 'wide': wide, 'drug_columns': drug_columns,
                      'group_by': group_by or [], 'mic_unit': 'mg/L (ug/mL equivalent)',
                      'title_rows': info.get('title_rows', 0),
                      'swin': None if swin is None else {k: v for k, v in swin.items() if k != 'positions'}},
            'scope': shared.SCOPE,
            'cells': out}
