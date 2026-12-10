"""``panel-mic selftest``: this installation compared with reference values made outside Panel-MIC.

Three checks, each written into a dated record:
1. Decision thresholds: for n = 1 to 5,000, MIC90, P95 and P99 and two-sided 95% and 90% confidence, the largest
   A + M within the panel and the smallest A above it, as computed in R with base qbeta (reference/r_thresholds.csv,
   made by reference/cp_thresholds.R), against the exact computation of this installation: the counting rule's own
   functions (numerics.binomial_cutoff and numerics.excess_tail_significant, on both sides of each threshold) and the
   thresholds of the words of the report (wording._W and wording._B).
2. Reading notation: written readings (reference/reading_notation.csv, made by tools/make_notation_cases.py, which has
   its own implementation of the notation rules and imports nothing from Panel-MIC), each read as this installation
   reads a cell of a table or of a Sensititre SWIN export.
3. Installed files: after an installation from a wheel, every file of panel_mic against the SHA-256 that pip wrote
   into the installation record; an editable installation has no such record, so its files are listed, not compared.
The record supports a laboratory's own validation of the software; it is not a certification.
"""
import base64
import csv
import hashlib
import io
import json
import os
import platform
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from importlib import metadata, resources
from pathlib import Path

from . import lab_table, shared, swin, table_input
from ._version import __version__
from .integrated import epsilon
from .numerics import binomial_cutoff, excess_tail_significant
from .report import level_text
from .shared import READING_OUTCOMES, READING_SIGNS, SELFTEST, SELFTEST_TEMPLATES as S, fill
from .wording import _B, _W, name

PACKAGE = 'panel_mic'
DISTRIBUTION = 'panel-mic'
#: Header of the reference files.
THRESHOLD_HEADER = ['p', 'alpha', 'n', 'within', 'above']
NOTATION_HEADER = ['case', 'context', 'text', 'interpretation', 'outcome', 'operator', 'value', 'second', 'why']
#: Files and folders under the package folder that are not part of an installation (made by Python when it runs).
SKIPPED_FOLDER, SKIPPED_SUFFIX = '__pycache__', '.pyc'


def reference_bytes(name):
    """The bytes of a reference file of this installation (panel_mic/reference/), or None when it is missing."""
    try:
        return (resources.files(PACKAGE) / 'reference' / name).read_bytes()
    except OSError:
        return None


def _rows(data, header):
    """The rows below the header of a reference file (UTF-8 CSV), or None when it cannot be read as such."""
    if data is None:
        return None
    try:
        rows = list(csv.reader(io.StringIO(data.decode('utf-8'), newline='')))
    except (UnicodeDecodeError, csv.Error):
        return None
    if not rows or rows[0] != header or any(len(row) != len(header) for row in rows[1:]):
        return None
    return rows[1:]


def _state(data, rows, expected):
    """same, different or missing (missing or unreadable), and the SHA-256 to show."""
    if rows is None:
        return 'missing', expected if data is None else hashlib.sha256(data).hexdigest()
    sha = hashlib.sha256(data).hexdigest()
    return ('same' if sha == expected else 'different'), sha


def threshold_differences(values):
    """The thresholds of reference rows (p, alpha, n, within, above) that this installation does not reproduce: one
    difference {p, alpha, n, which, mine, ref} per threshold, in the order of the rows. Within: binomial_cutoff and _W
    must both equal the reference; above: the reference count must be significant and the one below it not (or, when
    it is n + 1, n must not be significant), and _B must equal it."""
    differences = []
    for p, alpha, n, within, above in values:
        eps = epsilon(p)
        cutoff = binomial_cutoff(n, eps, alpha)
        mine_within = _W(n, p, alpha, 1)
        if (-1 if cutoff is None else cutoff) != within or mine_within != within:
            differences.append({'p': p, 'alpha': alpha, 'n': n, 'which': 'within', 'mine': mine_within, 'ref': within})
        if above <= n:
            sides = (excess_tail_significant(above, n, eps, alpha)
                     and (above == 1 or not excess_tail_significant(above - 1, n, eps, alpha)))
        else:
            sides = above == n + 1 and not excess_tail_significant(n, n, eps, alpha)
        mine_above = _B(n, p, alpha, 1)
        if not sides or mine_above != above:
            differences.append({'p': p, 'alpha': alpha, 'n': n, 'which': 'above', 'mine': mine_above, 'ref': above})
    return differences


#: The threshold rows are checked in parts by several processes when the computer has several processors: at most
#: WORKERS of them, each with at least ROWS_PER_WORKER rows. The parts are contiguous and their differences are put
#: together in the order of the rows, so the result is the same whatever the number of processes.
WORKERS, ROWS_PER_WORKER = 8, 1000


def _differences(values, workers=None):
    """threshold_differences of the rows, computed in parts by worker processes when there are enough rows and
    processors; in this process when there are not, or when processes cannot be started here."""
    workers = min(WORKERS, os.cpu_count() or 1) if workers is None else workers
    workers = max(1, min(workers, len(values) // ROWS_PER_WORKER))
    if workers == 1:
        return threshold_differences(values)
    size = -(-len(values) // workers)
    parts = [values[i:i + size] for i in range(0, len(values), size)]
    try:
        with ProcessPoolExecutor(max_workers=len(parts)) as pool:
            found = list(pool.map(threshold_differences, parts))
    except (OSError, NotImplementedError, BrokenProcessPool):
        return threshold_differences(values)
    return [difference for part in found for difference in part]


def check_thresholds(data, workers=None):
    """The threshold check of the reference file: rows compared, values compared and the differences, each
    {p, alpha, n, which, mine, ref}. A row whose numbers cannot be read makes the file unreadable. ``workers``: the
    number of processes (None: as many as the computer has, up to WORKERS)."""
    expected = SELFTEST['thresholds']['sha256']
    rows = _rows(data, THRESHOLD_HEADER)
    try:
        values = [(float(p), float(alpha), int(n), int(within), int(above)) for p, alpha, n, within, above in rows or []]
    except ValueError:
        rows, values = None, []
    state, sha = _state(data, rows, expected)
    return {'file': SELFTEST['thresholds']['file'], 'sha256': sha, 'state': state, 'rows': len(values),
            'values': 2 * len(values), 'differences': _differences(values, workers)}


def read_notation(context, text, interpretation):
    """How this installation reads a written reading: (outcome, operator, value, second, why) with outcome reading,
    missing or refused, value and second as Python repr ('' when absent) and why the reason of a refusal. Context
    'table' is a cell of a table; 'swin' a MIC field of a Sensititre SWIN export with its interpretation code."""
    if context == 'swin':
        text = swin.reading_text(text, interpretation)
    if table_input.is_missing(text):
        return 'missing', '', '', '', ''
    parsed = table_input._parse(text)
    if parsed is None:
        return 'refused', '', '', '', lab_table._why_unparseable(text)
    op, value, second = parsed
    return 'reading', op, repr(value), '' if second is None else repr(second), ''


def outcome_text(outcome):
    """An outcome in words (READING_OUTCOMES)."""
    kind, op, value, second, why = outcome
    if kind == 'missing':
        return READING_OUTCOMES['missing']
    if kind == 'refused':
        return READING_OUTCOMES['refused.' + why]
    values = {'op': READING_SIGNS[op], 'value': format(float(value), 'g')}
    if second:
        return fill(READING_OUTCOMES['reading.second'], dict(values, second=format(float(second), 'g')))
    return fill(READING_OUTCOMES['reading'], values)


def check_notation(data):
    """The notation check of the reference file: every case with this installation's outcome and the reference's,
    and the cases that differ. A case that cannot be read makes the file unreadable."""
    expected = SELFTEST['notation']['sha256']
    rows = _rows(data, NOTATION_HEADER)
    cases = []
    try:
        for row in rows or []:
            text, interpretation = json.loads(row[2]), json.loads(row[3])
            ref = tuple(row[4:])
            outcome_text(ref)  # a reference outcome that cannot be put in words makes the file unreadable
            cases.append({'case': int(row[0]), 'context': row[1], 'text': text, 'interpretation': interpretation,
                          'ref': ref, 'mine': read_notation(row[1], text, interpretation)})
    except (ValueError, TypeError, AttributeError, KeyError):
        rows, cases = None, []
    state, sha = _state(data, rows, expected)
    return {'file': SELFTEST['notation']['file'], 'sha256': sha, 'state': state, 'cases': cases,
            'differences': [case for case in cases if case['mine'] != case['ref']]}


def _hex(record_hash):
    """The hex digits of a hash as pip writes it into RECORD (urlsafe base64 without padding)."""
    return base64.urlsafe_b64decode(record_hash + '=' * (-len(record_hash) % 4)).hex()


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _listed(folder):
    """The files under the package folder by path (panel_mic/..., POSIX, code point order), without Python's caches."""
    out = {}
    for path in folder.rglob('*'):
        relative = path.relative_to(folder)
        if path.is_file() and SKIPPED_FOLDER not in relative.parts and path.suffix != SKIPPED_SUFFIX:
            out[f'{PACKAGE}/{relative.as_posix()}'] = path
    return dict(sorted(out.items()))


def installation():
    """The distribution of this installation with its record of the package's files, or None for an editable (or
    source) installation: a wheel installation lists the files of panel_mic with their SHA-256, and its package folder
    is the one Python imports."""
    try:
        dist = metadata.distribution(DISTRIBUTION)
    except metadata.PackageNotFoundError:
        return None
    entries = [f for f in dist.files or [] if f.as_posix().startswith(PACKAGE + '/') and f.hash is not None]
    if not entries or Path(dist.locate_file(PACKAGE)).resolve() != Path(__file__).resolve().parent:
        return None
    return dist, entries


def check_files(found=None):
    """The installed files: every file under the package folder with its SHA-256 and, for a wheel installation, the
    differences from its record (changed, missing, not in the record)."""
    folder = Path(__file__).resolve().parent
    files = _listed(folder)
    found = installation() if found is None else found
    listed = [(_sha(path), name) for name, path in files.items()]
    if not found:
        return {'compared': False, 'files': listed, 'differences': []}
    dist, entries = found
    recorded = {entry.as_posix(): entry for entry in entries}
    differences = []
    for path in sorted(set(recorded) | set(files)):
        if path not in recorded:
            differences.append(fill(S['files.extra'], {'path': path}))
        elif path not in files:
            differences.append(fill(S['files.missing'], {'path': path}))
        else:
            expected, got = _hex(recorded[path].hash.value), _sha(files[path])
            if recorded[path].hash.mode != 'sha256' or expected != got:
                differences.append(fill(S['files.changed'], {'path': path, 'got': got, 'expected': expected}))
    return {'compared': True, 'files': listed, 'differences': differences}


def run(date, thresholds=None, notation=None, files=None):
    """The self-test of this installation on the date (ISO): a dict with the result ('PASS' or 'FAIL'), the three
    checks and the text of the record. The reference files are those of this installation unless their bytes are
    given; ``files`` may give the result of check_files."""
    t = check_thresholds(reference_bytes(SELFTEST['thresholds']['file']) if thresholds is None else thresholds)
    n = check_notation(reference_bytes(SELFTEST['notation']['file']) if notation is None else notation)
    f = check_files() if files is None else files
    passed = (t['state'] == 'same' and not t['differences'] and n['state'] == 'same' and not n['differences']
              and not f['differences'])
    result = {'result': 'PASS' if passed else 'FAIL', 'date': date, 'version': __version__,
              'python': platform.python_version(), 'implementation': platform.python_implementation(),
              'system': platform.system(), 'release': platform.release(), 'machine': platform.machine(),
              'thresholds': t, 'notation': n, 'files': f}
    result['text'] = record_text(result)
    return result


def _reference_lines(check, expected):
    state = (S['state.same'] if check['state'] == 'same' else S['state.missing'] if check['state'] == 'missing'
             else fill(S['state.different'], {'expected': expected}))
    return [fill(S['reference'], {'file': check['file'], 'sha': check['sha256'], 'state': state})]


def _shown(lines):
    """At most SELFTEST['shown_differences'] lines, then how many more."""
    limit = SELFTEST['shown_differences']
    return lines[:limit] + ([fill(S['more'], {'k': len(lines) - limit})] if len(lines) > limit else [])


def record_text(result):
    """The self-test record (UTF-8, LF line ends, ending with a line end): the run and its result, the sentence on
    validation, then the three checks with their differences and the SHA-256 of every installed file."""
    t, n, f = result['thresholds'], result['notation'], result['files']
    files_text = fill(S['files.compared' if f['compared'] else 'files.listed'],
                      {'f_diff': len(f['differences']), 'f_files': len(f['files'])})
    lines = [S['title'], fill(S['date'], result), fill(S['version'], result), fill(S['python'], result),
             fill(S['system'], result), S['installed.wheel' if f['compared'] else 'installed.editable'],
             S['result.pass' if result['result'] == 'PASS' else 'result.fail'],
             fill(S['counts'], {'t_diff': len(t['differences']), 't_values': t['values'],
                                'n_diff': len(n['differences']), 'n_cases': len(n['cases']), 'files_text': files_text}),
             S['sentence'], '', S['thresholds.title']]
    spec = SELFTEST['thresholds']
    lines += _reference_lines(t, spec['sha256'])
    lines.append(fill(S['made'], {'made_with': spec['made_with'], 'script': spec['script'],
                                  'script_sha': spec['script_sha256']}))
    lines.append(fill(S['thresholds.compared'], {'rows': t['rows'], 'values': t['values']}))
    lines.append(fill(S['differences'], {'k': len(t['differences'])}))
    lines += _shown([fill(S['thresholds.diff'], {'q': name(d['p']), 'level': level_text(d['alpha']), 'n': d['n'],
                                                 'which': S['which.' + d['which']], 'mine': d['mine'],
                                                 'ref': d['ref']}) for d in t['differences']])
    lines += ['', S['notation.title']]
    lines += _reference_lines(n, SELFTEST['notation']['sha256'])
    lines.append(fill(S['notation.compared'], {'cases': len(n['cases'])}))
    lines.append(fill(S['differences'], {'k': len(n['differences'])}))
    lines += _shown([fill(S['notation.diff'], {'case': d['case'], 'context': S['context.' + d['context']],
                                               'text': json.dumps(d['text'])[1:-1], 'mine': outcome_text(d['mine']),
                                               'ref': outcome_text(d['ref'])}) for d in n['differences']])
    lines += ['', S['files.title']]
    state = (fill(S['files.state.compared'], {'k': len(f['differences'])}) if f['compared'] else
             S['files.state.listed'])
    lines.append(fill(S['files.head'], {'files': len(f['files']), 'files_state': state}))
    lines += [fill(S['files.line'], {'sha': sha, 'path': path}) for sha, path in f['files']]
    lines += f['differences']
    return '\n'.join(lines) + '\n'
