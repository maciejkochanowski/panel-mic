"""The panel-mic command: analyse, certify, template, examples and selftest.

Every command line of 3.0.0 keeps its meaning, its output keys and its exit codes (0 when every group was analysed, 2
for a refused group or an error). Options may stand before or after the command; abbreviations of options are not
accepted (an abbreviation of a 3.0.0 option stops with a message that names the full option). ``--help`` prints the
fixed text ``shared.HELP``. Errors are one line on standard error, "Panel-MIC: " and what to do. Standard output
carries only the report (or the JSON, or the panel table of ``template``); standard error carries, after it, the files
written, a one-line recap and hints.
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

from . import outputs, panel_table, shared
from ._version import __version__
from .errors import ValidationError, PanelMICError
from .lab_table import analyse_table
from .report import build_report, decision_kind, render_html_document, render_text, BRIEF_GROUPS
from .request import analyze, read_json, DEFAULT_PERCENTILES
from .shared import CLI_MESSAGES as C, NOTE, STDERR as E, fill
from .table_input import read_long_table
from .wording import name

PUBLIC = {'analyse': 'report', 'analyze': 'report', 'certify': 'certify', 'template': 'template',
          'examples': 'examples', 'selftest': 'selftest'}
#: Extensions read as tables; .txt is a table unless its first character (after white space) is { or [.
TABLE_SUFFIXES = ('.csv', '.tsv', '.txt', '.xlsx', '.xlsm', '.xls')
CONFIDENCE_ALPHA = {90: .05, 95: .025}

_PERCENTILE_TEXT = re.compile(r'(mic|p)?\s*([0-9]*\.?[0-9]+)\s*(%?)', re.IGNORECASE)


def _say(key, **values):
    return fill(C[key], values)


class _ArgumentProblem(Exception):
    """An argument the parser cannot use; the text is the whole message."""


def percentile_value(text):
    """A percentile written as 0.9, .9, 90, 90%, MIC90 or P95 (a percent when it has a prefix or a percent sign, or
    when a bare number lies between 1 and 100), as the fraction the rule uses; ValueError if it is not one. Any number
    between 0 and 1 that 3.0.0 accepted (it read the option as a float, so also 9e-1 or +0.9) is taken as it was."""
    try:
        fraction = float(text)
    except ValueError:
        fraction = None
    if fraction is not None and 0 < fraction < 1:
        return fraction
    match = _PERCENTILE_TEXT.fullmatch(text.strip())
    if match is None:
        raise ValueError(_say('percentile.format', text=text))
    number = Decimal(match.group(2))
    if not (match.group(1) or match.group(3)) and not 1 < number < 100:
        raise ValueError(_say('percentile.format' if number in (0, 1) else 'percentile.range', text=text))
    if not 0 < number < 100:
        raise ValueError(_say('percentile.range', text=text))
    return float(number / 100)


def _percentile_argument(text):
    try:
        return percentile_value(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from None


def _confidence_argument(text):
    """The two-sided confidence 95 or 90 (also 95%, 90%, 0.95, 0.9) as alpha, the error probability of each tail."""
    value = text.strip()
    value = value[:-1].strip() if value.endswith('%') else value
    try:
        number = Decimal(value)
    except InvalidOperation:
        number = None
    if number is not None and number < 1:
        number *= 100
    if number not in (Decimal(90), Decimal(95)):
        raise argparse.ArgumentTypeError(_say('confidence', text=text))
    return CONFIDENCE_ALPHA[int(number)]


def _design_effect_argument(text):
    try:
        return float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(_say('design_effect.format', text=text)) from None


def _request(doc, operation, iid, ps, deff=None, alpha=None):
    if not isinstance(doc, dict):
        raise ValidationError('supply a JSON request object')
    doc = dict(doc)
    existing = doc.get('operation')
    if existing is not None and PUBLIC.get(existing, existing) != operation:
        raise ValidationError('JSON operation conflicts with the CLI command')
    doc['operation'] = operation
    if not isinstance(doc.get('reference'), dict):
        raise ValidationError('request requires a reference object')
    doc['reference'] = dict(doc['reference'])
    if iid:
        if doc['reference'].get('iid', True) is not True:
            raise ValidationError('--independent-isolates conflicts with JSON iid=false; resolve the sampling declaration')
        doc['reference']['iid'] = True
    if ps:
        if operation != 'report':
            raise ValidationError('--percentile is for analyse; set p in JSON parameters for certify')
        if 'percentiles' in doc and tuple(doc['percentiles']) != tuple(ps):
            raise ValidationError('--percentile conflicts with JSON percentiles')
        doc['percentiles'] = ps
    for option, key, value in (('--design-effect', 'design_effect', deff), ('--confidence', 'alpha', alpha)):
        if value is not None:
            if operation != 'report':
                raise ValidationError(f'{option} is for analyse')
            args = dict(doc.get('parameters') or {})
            if key in args and args[key] != value:
                raise ValidationError(f'{option} conflicts with JSON parameters')
            args[key] = value
            doc['parameters'] = args
    return doc


def _counts(c):
    return f"n = {c['n']}, A = {c['A']}, M = {c['M']}"


def _decision(c):
    return c['decision'] + (f" ({c['unresolved_type']})" if c['unresolved_type'] else '')


def _certify_text(c):
    lines = [f"{name(c['p'])} at {c['threshold']:g} {c['unit']}: {_decision(c) if c['decision'] else 'no decision without the --iid declaration'}",
             _counts(c)]
    if c['q_bounds'] is not None:
        lo, hi = c['q_bounds']
        lines.append(f"Exact {1 - 2 * c['alpha']:.0%} limits for the proportion above {c['threshold']:g} {c['unit']}: {lo:.4g} to {hi:.4g}")
    n0 = c['minimum_n_zero_exceedances']
    lines.append(f"Fewest isolates that can place {name(c['p'])} at or below a tested concentration: {n0 if n0 is not None else 'not computed'}")
    return lines


def report_date():
    """Today's local date, or the UTC date of SOURCE_DATE_EPOCH when that is set."""
    epoch = os.environ.get('SOURCE_DATE_EPOCH')
    if epoch is None:
        return datetime.date.today().isoformat()
    try:
        return datetime.datetime.fromtimestamp(int(epoch), datetime.timezone.utc).date().isoformat()
    except (ValueError, OverflowError, OSError) as exc:
        raise ValidationError(_say('date', epoch=epoch)) from exc


def explain(result, operation, context=None):
    """The text output: the report for analyse, the 3.0.0 lines for certify."""
    if operation == 'report':
        return render_text(build_report(result, context or {'version': __version__, 'date': report_date()}))
    lines = [f'Panel-MIC {__version__}'] + _certify_text(result) + [NOTE]
    return '\n'.join(lines) + '\n'


def _table(result):
    """The results table as TSV text, as written by --table x.tsv (the 3.0.0 table)."""
    return outputs.table_text(result, '\t')


def _sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _file_check(path):
    if path.is_dir():
        raise ValidationError(shared.message('file_folder', file=path))
    if not path.is_file():
        raise ValidationError(shared.message('file_not_found', file=path))


def _is_table(path):
    """Whether a file is read as a table (else as JSON): by extension; a .txt file by its first character."""
    suffix = path.suffix.lower()
    if suffix != '.txt':
        return suffix in TABLE_SUFFIXES
    try:
        head = path.read_bytes()[:4096].decode('utf-8-sig', errors='replace').lstrip()
    except OSError:
        return True
    return not head.startswith(('{', '['))


def _json_file(path):
    try:
        return read_json(path)
    except json.JSONDecodeError as exc:
        raise ValidationError(shared.message('file_json', file=path, message=exc.msg, line=exc.lineno,
                                             column=exc.colno)) from exc
    except UnicodeDecodeError as exc:
        raise ValidationError(shared.message('not_utf8', file=path)) from exc
    except OSError as exc:
        raise ValidationError(shared.message('file_unreadable', file=path, error=exc.strerror or exc)) from exc
    except ValidationError as exc:
        raise ValidationError(_say('request.conflict', file=path, message=exc)) from exc


def _targets(a, inputs):
    """The output files named on the command line, checked before anything is created."""
    named = [(option, path) for option, path in (('--output', a.output), ('--table', a.table), ('--report', a.report))
             if path is not None]
    seen = {}
    for option, path in named:
        key = path.resolve()
        if key in seen:
            raise ValidationError(_say('output.same', option=seen[key], other=option, file=path))
        seen[key] = option
        if key in inputs:
            raise ValidationError(_say('output.input', option=option, file=path))
        if path.exists():
            raise ValidationError(_say('output.exists', option=option, file=path))
        if not path.resolve().parent.is_dir():
            raise ValidationError(_say('output.folder', option=option, file=path))
    return named


def _table_kind(path, option='--table', default='tsv'):
    """csv, tsv or xlsx by the extension of an output table; any other extension gives the default."""
    suffix = path.suffix.lower()
    if suffix in ('.xlsm', '.xls'):
        raise ValidationError(_say('table.extension', option=option, extension=suffix))
    return {'.csv': 'csv', '.tsv': 'tsv', '.xlsx': 'xlsx'}.get(suffix, default)


def _need_openpyxl():
    try:
        import openpyxl  # noqa: F401
    except ImportError as exc:
        raise ValidationError(shared.message('excel_needs_openpyxl')) from exc


def _write_all(files):
    """Create every file or none: exclusive creation, and the files already created are removed on failure."""
    created = []
    try:
        for path, data in files:
            with path.open('xb') as handle:
                created.append(path)
                handle.write(data)
    except OSError as exc:
        for done in created:
            done.unlink(missing_ok=True)
        raise ValidationError(_say('output.write', file=path, reason=exc.strerror or exc)) from exc


def _utf8(stream):
    if hasattr(stream, 'reconfigure'):
        stream.reconfigure(encoding='utf-8')


def _stderr(lines):
    """Lines on standard error, after standard output is flushed."""
    sys.stdout.flush()
    for line in lines:
        print(line, file=sys.stderr)


class _Parser(argparse.ArgumentParser):
    """The parser of panel-mic: fixed help text, no abbreviations, errors as one line."""

    def format_help(self):
        return shared.HELP

    def format_usage(self):
        return shared.HELP

    def error(self, message):
        raise _ArgumentProblem(_argument_text(message))


def _argument_text(message, option=None):
    """The message of an argument the parser refused, in the words of the command line."""
    if option is None:
        match = re.match(r'argument ([^:]+): (.*)', message, re.S)
        if match:
            option, message = match.group(1), match.group(2)
    if message.startswith('unrecognized arguments: '):
        token = message.split(': ', 1)[1].split(' ')[0]
        return _say('argument.unknown' if token.startswith('-') else 'argument.extra', option=token, text=token)
    if message.startswith('the following arguments are required'):
        return C['argument.missing']
    if message.startswith('invalid choice'):
        found = re.search(r"invalid choice: '?([^' ]*)'?", message)
        return _say('argument.command', text=found.group(1) if found else message)
    if 'expected one argument' in message:
        first = (option or '').split('/')[0]
        return _say('argument.value', option=first, example=shared.OPTION_EXAMPLES.get(first, first + ' VALUE'))
    if 'ignored explicit argument' in message:
        return _say('argument.flag', option=(option or '').split('/')[0])
    if option is None or message.startswith('--'):
        return message
    return _say('argument.other', option=option.split('/')[0], message=message)


def _parser():
    parser = _Parser(prog='panel-mic', allow_abbrev=False, exit_on_error=False, add_help=True)
    parser.add_argument('--version', action='version', version=f'panel-mic {__version__}')
    parser.add_argument('operation', choices=list(PUBLIC))
    parser.add_argument('input', type=Path, nargs='?')
    parser.add_argument('--output', type=Path)
    parser.add_argument('--json', action='store_true')
    parser.add_argument('--text', action='store_true')
    parser.add_argument('--independent-isolates', '--iid', dest='iid', action='store_true')
    parser.add_argument('--percentile', type=_percentile_argument, action='append')
    parser.add_argument('--confidence', type=_confidence_argument)
    parser.add_argument('--design-effect', type=_design_effect_argument, metavar='D')
    parser.add_argument('--panels', type=Path)
    parser.add_argument('--panel-name')
    parser.add_argument('--column', action='append')
    parser.add_argument('--mic-column')
    parser.add_argument('--ignore-column', action='append')
    parser.add_argument('--wide', action='store_true')
    parser.add_argument('--drug-column', action='append')
    parser.add_argument('--unit-column', '--isolate-column', dest='unit_column')
    parser.add_argument('--by', action='append')
    parser.add_argument('--sheet')
    parser.add_argument('--table', type=Path)
    parser.add_argument('--report', type=Path)
    parser.add_argument('--open', action='store_true')
    return parser


def _abbreviations(parser, argv):
    """Refuse an option written as the abbreviation of a 3.0.0 option, before the parser sees it."""
    known = set(parser._option_string_actions)
    for token in argv:
        if not token.startswith('--') or token == '--':
            continue
        option = token.split('=', 1)[0]
        if option in known:
            continue
        candidates = [o for o in shared.OPTIONS_3_0_0 if o.startswith(option)]
        if candidates:
            text = (shared.MESSAGES['list_separator'].join(candidates[:-1]) + shared.MESSAGES['or'] + candidates[-1]
                    if len(candidates) > 1 else candidates[0])
            raise _ArgumentProblem(_say('argument.abbrev', token=option, candidates=text))


def _columns(values):
    """--column ROLE=NAME options as {role: header}."""
    out = {}
    for text in values or []:
        role, sep, header = text.partition('=')
        role = role.strip().casefold()
        if not sep or role not in shared.ROLES or not header.strip():
            raise ValidationError(shared.message('column_role_unknown', text=text))
        if role in out:
            raise ValidationError(shared.message('column_role_twice', role=role))
        out[role] = header.strip()
    return out


def _unused(a, options):
    """The first option given that the command does not use."""
    for option, value in options:
        if value:
            return option
    return None


def _template(a):
    unused = _unused(a, (('--panels', a.panels), ('--table', a.table), ('--report', a.report), ('--json', a.json),
                         ('--text', a.text), ('--independent-isolates', a.iid), ('--percentile', a.percentile),
                         ('--confidence', a.confidence), ('--design-effect', a.design_effect),
                         ('--isolate-column', a.unit_column), ('--by', a.by), ('--open', a.open)))
    if unused:
        raise ValidationError(_say('template.option', option=unused))
    _file_check(a.input)
    if not _is_table(a.input):
        raise ValidationError(_say('template.input', file=a.input))
    _targets(a, {a.input.resolve()})
    kind = _table_kind(a.output, '--output', 'csv') if a.output else 'csv'
    if kind == 'xlsx':
        _need_openpyxl()
    columns = _columns(a.column)
    cells = read_long_table(a.input, wide=a.wide, drug_columns=a.drug_column, sheet=a.sheet, mic_column=a.mic_column,
                            columns=columns, ignore_columns=a.ignore_column, panel_name=a.panel_name)
    rows = panel_table.template_rows(cells)
    data = panel_table.template_bytes(rows, kind)
    pair_w = shared.REPORT_TEMPLATES['pair.one' if len(rows) == 1 else 'pair.many']
    if a.output:
        _write_all([(a.output, data)])
        command = fill(E['template.command'], {'file': a.input, 'panels': a.output})
        _stderr([fill(E['wrote'], {'file': a.output}),
                 fill(E['template.wrote'], {'output': a.output, 'k': len(rows), 'pair_w': pair_w, 'file': a.input,
                                            'command': command})])
    else:
        sys.stdout.write(data.decode('utf-8'))
        command = fill(E['template.command'], {'file': a.input, 'panels': 'panels.xlsx'})
        _stderr([fill(E['template'], {'k': len(rows), 'pair_w': pair_w, 'file': a.input, 'command': command})])
    return 0


def _examples(a):
    """Copy the example files (package data) into a folder; never overwrite a file."""
    unused = _unused(a, ((option, getattr(a, attr)) for option, attr in (
        ('--output', 'output'), ('--json', 'json'), ('--text', 'text'), ('--independent-isolates', 'iid'),
        ('--percentile', 'percentile'), ('--confidence', 'confidence'), ('--design-effect', 'design_effect'),
        ('--panels', 'panels'), ('--panel-name', 'panel_name'), ('--column', 'column'), ('--mic-column', 'mic_column'),
        ('--ignore-column', 'ignore_column'), ('--wide', 'wide'), ('--drug-column', 'drug_column'),
        ('--isolate-column', 'unit_column'), ('--by', 'by'), ('--sheet', 'sheet'), ('--table', 'table'),
        ('--report', 'report'), ('--open', 'open'))))
    if unused:
        raise ValidationError(_say('examples.option', option=unused))
    folder = a.input
    if folder.exists() and not folder.is_dir():
        raise ValidationError(_say('examples.not_folder', folder=folder))
    if not folder.resolve().parent.is_dir():
        raise ValidationError(_say('examples.parent', folder=folder))
    from importlib.resources import files
    source = files('panel_mic') / 'examples'
    targets = [(source.joinpath(*rel.split('/')), folder.joinpath(*rel.split('/'))) for rel in shared.EXAMPLE_FILES]
    for _, target in targets:
        if target.exists():
            raise ValidationError(_say('examples.exists', file=target))
    created = []
    try:
        for origin, target in targets:
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open('xb') as handle:
                created.append(target)
                handle.write(origin.read_bytes())
    except OSError as exc:
        for done in created:
            done.unlink(missing_ok=True)
        raise ValidationError(_say('output.write', file=target, reason=exc.strerror or exc)) from exc
    sys.stdout.write(''.join(f'{target}\n' for _, target in targets))
    command = fill(E['examples.command'], {'folder': folder.as_posix()})
    _stderr([fill(E['examples.copied'], {'k': len(targets), 'folder': folder, 'command': command})])
    return 0


#: The options that do not apply to selftest, in the order they are named.
SELFTEST_UNUSED = (('--json', 'json'), ('--text', 'text'), ('--independent-isolates', 'iid'),
                   ('--percentile', 'percentile'), ('--confidence', 'confidence'), ('--design-effect', 'design_effect'),
                   ('--panels', 'panels'), ('--panel-name', 'panel_name'), ('--column', 'column'),
                   ('--mic-column', 'mic_column'), ('--ignore-column', 'ignore_column'), ('--wide', 'wide'),
                   ('--drug-column', 'drug_column'), ('--isolate-column', 'unit_column'), ('--by', 'by'),
                   ('--sheet', 'sheet'), ('--table', 'table'), ('--report', 'report'), ('--open', 'open'))


def _selftest(a):
    """Compare this installation with the reference values made outside Panel-MIC and write the dated record (never
    over an existing file): exit status 0 when it passes, 1 when it fails (the record is written), 2 when it cannot
    run."""
    if a.input is not None:
        raise ValidationError(_say('selftest.input', text=a.input))
    option = next((option for option, attr in SELFTEST_UNUSED
                   if getattr(a, attr) is not None and getattr(a, attr) is not False), None)
    if option:
        raise ValidationError(_say('selftest.option', option=option))
    date = report_date()
    if a.output is not None:
        _targets(a, set())
        target = a.output
    else:
        target = Path(fill(shared.SELFTEST['record_name'], {'version': __version__, 'date': date}))
        if target.exists():
            raise ValidationError(_say('selftest.exists', file=target))
    from . import selftest
    _stderr([E['selftest.running']])
    result = selftest.run(date)
    _write_all([(target, result['text'].encode('utf-8'))])
    sys.stdout.write(''.join(line + '\n' for line in result['text'].split('\n')[:SELFTEST_HEAD_LINES]))
    _stderr([fill(E['wrote'], {'file': target})])
    return 0 if result['result'] == 'PASS' else 1


#: The lines of the record shown on standard output: from its title through the sentence on validation.
SELFTEST_HEAD_LINES = 9


def _panels_of(path):
    """The panel declaration of --panels: a JSON file, or a panel table (by extension; .txt by its content)."""
    return panel_table.read_panel_table(path) if _is_table(path) else _json_file(path)


def _declared(panels):
    """The panel and drug pairs of a declaration (one that analyse_table accepted), as written."""
    return [[p, d] for p, drugs in panels.items() for d in drugs]


def _recap(model, result, a, is_table):
    """The recap on standard error: refused groups, or no decisions, or the decisions of the lead percentile."""
    groups = model['groups']
    ng = len(groups)
    group_w = shared.REPORT_TEMPLATES['group.one' if ng == 1 else 'group.many']
    refused = [cell for cell in result['cells'] if cell['status'] == 'REFUSED'] if is_table else []
    if refused:
        rows = sorted({p['row'] for cell in refused for p in cell['problems'] if p['row'] is not None})
        if len(rows) == 1:
            where = fill(E['recap.where.one'], {'row': rows[0], 'file': a.input})
        elif rows:
            listed = [f'{r:,}' for r in rows[:shared.LISTED_ROWS]]
            text = shared.MESSAGES['list_separator'].join(listed)
            if len(rows) > len(listed):
                text = fill(shared.MESSAGES['more'], {'list': text, 'k': len(rows) - len(listed)})
            where = fill(E['recap.where.many'], {'rows': text, 'file': a.input})
        else:
            where = ''
        return fill(E['recap.refused'], {'refused': len(refused), 'groups': ng, 'group_w': group_w, 'where': where})
    if not model['iid']:
        return fill(E['recap.no_iid'], {'groups': ng, 'group_w': group_w})
    lead = model['lead']
    kinds = []
    for cell in (result['cells'] if is_table else [{'results': result}]):
        r = next((x for x in cell['results'] if x['quantile'] == lead), None)
        kinds.append(decision_kind(r))
    if not is_table:
        return fill(E['recap.request'], {'lead': lead, 'decision': E['recap.kind.' + kinds[0]]})
    counts = [fill(E['recap.counts'], {'count': kinds.count(k), 'words': E['recap.kind.' + k]})
              for k in ('within', 'above', 'too_few', 'above_u', 'unclear') if k in kinds]
    return fill(E['recap'], {'groups': ng, 'group_w': group_w, 'lead': lead,
                             'counts': shared.MESSAGES['list_separator'].join(counts)})


def _analyse(a, operation):
    is_table = _is_table(a.input) if a.input.is_file() else a.input.suffix.lower() in TABLE_SUFFIXES
    _file_check(a.input)
    if a.json and a.text:
        raise ValidationError(C['json_text'])
    if a.open and not a.report:
        raise ValidationError(C['open.report'])
    given_columns = _columns(a.column)
    if a.mic_column is not None and 'mic' in given_columns:
        raise ValidationError(shared.message('column_role_twice', role='mic'))
    columns = {role: header for role, header in given_columns.items() if role != 'mic'}
    if is_table:
        if operation != 'report':
            raise ValidationError(C['table.input'])
        if not a.panels:
            raise ValidationError(_say('panels.missing', file=a.input))
        _file_check(a.panels)
    else:
        if a.table:
            raise ValidationError(_say('table.json', file=a.input))
        option = _unused(a, (('--panels', a.panels), ('--panel-name', a.panel_name), ('--column', a.column),
                             ('--mic-column', a.mic_column), ('--ignore-column', a.ignore_column), ('--wide', a.wide),
                             ('--drug-column', a.drug_column), ('--isolate-column', a.unit_column), ('--by', a.by),
                             ('--sheet', a.sheet)))
        if option:
            raise ValidationError(_say('json.option', option=option, file=a.input))
        if a.report and operation != 'report':
            raise ValidationError(C['report.analyse'])
    if a.report and a.report.suffix.lower() not in ('.html', '.htm'):
        raise ValidationError(_say('report.extension', extension=a.report.suffix or 'none'))
    table_kind = _table_kind(a.table) if a.table else None
    ps = a.percentile or []
    if len(set(ps)) != len(ps):
        twice = next(p for p in ps if ps.count(p) > 1)
        raise ValidationError(_say('percentile.twice', name=name(twice)))
    inputs = {x.resolve() for x in (a.input, a.panels) if x is not None}
    named = _targets(a, inputs)
    if table_kind == 'xlsx':
        _need_openpyxl()
    deff = 1 if a.design_effect is None else a.design_effect
    context = {'version': __version__, 'date': report_date()}
    if is_table:
        panels = _panels_of(a.panels)
        alpha = .025 if a.confidence is None else a.confidence
        details = {}
        percentiles = a.percentile or DEFAULT_PERCENTILES
        mic_column = a.mic_column if a.mic_column is not None else given_columns.get('mic')
        result = analyse_table(a.input, panels, wide=a.wide, unit_column=a.unit_column, drug_columns=a.drug_column,
                               group_by=a.by, sheet=a.sheet, iid=a.iid, ps=percentiles, alpha=alpha,
                               design_effect=deff, mic_column=a.mic_column, columns=given_columns,
                               ignore_columns=a.ignore_column, panel_name=a.panel_name, details=details)
        command = {'readings': str(a.input), 'panels': str(a.panels), 'panel_name': a.panel_name, 'columns': columns,
                   'mic_column': mic_column, 'ignore': a.ignore_column or [], 'wide': a.wide,
                   'drug_columns': a.drug_column or [], 'unit_column': a.unit_column, 'by': a.by or [],
                   'sheet': a.sheet, 'percentiles': list(percentiles), 'confidence': 90 if alpha == .05 else 95,
                   'design_effect': deff, 'iid': a.iid}
        context.update(readings={'name': a.input.name, 'sha256': result['input']['sha256'], 'pasted': False},
                       panels={'name': a.panels.name, 'sha256': _sha256(a.panels), 'pasted': False}, confidence=alpha,
                       design_effect=deff, iid=a.iid, by_names=a.by or [], percentiles=list(percentiles),
                       reader=details, declared=_declared(panels), command=command)
    else:
        request = _json_file(a.input)
        try:
            doc = _request(request, operation, a.iid, a.percentile, a.design_effect, a.confidence)
            result = analyze(doc)
        except ValidationError as exc:
            raise ValidationError(_say('request.conflict', file=a.input, message=exc)) from exc
        args = doc.get('parameters') or {}
        iid = bool(doc['reference'].get('iid', False))
        alpha = args.get('alpha', .025)
        percentiles = doc.get('percentiles') or DEFAULT_PERCENTILES
        command = {'readings': str(a.input), 'percentiles': list(percentiles) if operation == 'report' else None,
                   'confidence': 90 if alpha == .05 else 95, 'design_effect': args.get('design_effect', 1), 'iid': iid}
        context.update(readings={'name': a.input.name, 'sha256': _sha256(a.input), 'pasted': False}, panels=None,
                       confidence=alpha, design_effect=args.get('design_effect', 1), iid=iid, by_names=[],
                       request=doc, command=command)
    model = build_report(result, context) if operation == 'report' and (
        not a.json or a.report or table_kind == 'xlsx') else None
    brief = False
    if a.json:
        payload = json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False) + '\n'
    elif model is not None:
        brief = not a.output and len(model['groups']) > BRIEF_GROUPS
        payload = render_text(model)
    else:
        payload = explain(result, operation, context)
    files = []
    for option, path in named:
        if option == '--output':
            files.append((path, payload.encode('utf-8')))
        elif option == '--table':
            if table_kind == 'xlsx':
                files.append((path, outputs.xlsx_bytes(result, model, context)))
            else:
                files.append((path, outputs.table_text(result, ',' if table_kind == 'csv' else '\t').encode('utf-8')))
        else:
            files.append((path, render_html_document(model).encode('utf-8')))
    _write_all(files)
    if not a.output:
        sys.stdout.write(render_text(model, brief=True) if brief else payload)
    lines = [fill(E['wrote'], {'file': path}) for path, _ in files]
    if model is not None and not a.json:
        lines.append(_recap(model, result, a, is_table))
        lines += [fill(E['isolate'], {'text': item['text']}) for item in (model['notes'] or {}).get('isolate', [])]
        hints = ([E['hint.report']] if not a.report else []) + ([E['hint.table']] if is_table and not a.table else [])
        if hints:
            lines.append(fill(E['hint'], {'hints': '; '.join(hints)}))
        if brief:
            groups = len(model['groups'])
            lines.append(fill(E['brief.written'], {'groups': groups, 'file': a.report}) if a.report else
                         fill(E['brief'], {'groups': groups}))
    if a.open:
        import webbrowser
        try:
            opened = webbrowser.open(a.report.resolve().as_uri())
        except Exception:  # a browser that cannot be started must not change the result
            opened = False
        if not opened:
            lines.append(fill(E['open.failed'], {'file': a.report}))
    _stderr(lines)
    return 2 if isinstance(result, dict) and result.get('cohorts_invalid', 0) else 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    _utf8(sys.stdout)
    _utf8(sys.stderr)
    parser = _parser()
    try:
        _abbreviations(parser, argv)
        a, extra = parser.parse_known_intermixed_args(argv)
        if a.input is None and a.operation != 'selftest':
            raise _ArgumentProblem(C['argument.missing'])
        if extra:
            parser.error('unrecognized arguments: ' + ' '.join(extra))
    except argparse.ArgumentError as exc:
        _stderr([fill(C['prefix'], {'message': _argument_text(exc.message, exc.argument_name)})])
        raise SystemExit(2) from None
    except _ArgumentProblem as exc:
        _stderr([fill(C['prefix'], {'message': str(exc)})])
        raise SystemExit(2) from None
    operation = PUBLIC[a.operation]
    try:
        if operation == 'selftest':
            return _selftest(a)
        if operation == 'template':
            return _template(a)
        if operation == 'examples':
            return _examples(a)
        return _analyse(a, operation)
    except (OSError, ValueError, TypeError, OverflowError, PanelMICError) as exc:
        _stderr([fill(C['prefix'], {'message': ' '.join(str(exc).splitlines())})])
        raise SystemExit(2) from None


if __name__ == '__main__':
    sys.exit(main())
