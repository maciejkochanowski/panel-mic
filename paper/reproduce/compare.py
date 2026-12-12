"""Comparison of a regenerated output with its stored reference.

Every comparison starts with the bytes. When the bytes differ, the content is compared: structure, text and
integers must be equal, floating-point values may differ by at most TOL_REL (relative). A file whose bytes
differ is never called "identical", with two stated exceptions in which the bytes cannot be equal by design:
a workbook (it stores the time of writing) and a file with masked provenance fields (clustered-sampling study,
full mode). The words used for a verdict are fixed: "identical", "agrees within tolerance", "differs".

Standard library only.
"""
import csv
import gzip
import hashlib
import io
import json
import math
import re
import zipfile
import xml.etree.ElementTree as ET

# Relative tolerance for floating-point values. Fixed; it is never raised to make a run pass.
TOL_REL = 1e-12

IDENTICAL = 'identical'
WITHIN = 'agrees within tolerance'
DIFFERS = 'differs'

# SHA-256 of the Panel-MIC 3.0.0 wheel with which the stored clustered-sampling outputs were computed (S2 README,
# "Panel-MIC wheel and provenance"). A full rerun uses the wheel of S2 File, whose SHA-256 differs.
STUDY_WHEEL_SHA256 = '789d00e4d5bb3e2ea72cdbb1f9ce59f129891094ee4b2dc0435dbc4f831914b6'
# Panel-MIC version that the stored outputs record with that wheel. The wheel of S2 File has version env.PANEL_MIC.
STUDY_PANEL_MIC_VERSION = '3.0.0'

# Fields of the clustered-sampling outputs that record the Panel-MIC version, the wheel and the computer used. They
# are the fields the S2 README lists as the only ones that differ in a run from zero, and they are ignored only in
# the mode that reruns the study from zero (--mode full-cluster). Nothing else is masked.
CLUSTER_MASKS = {
    # Panel-MIC version and wheel SHA-256 recorded by gate G8 (first and only provenance pair: version, wheel SHA-256)
    'work/hp/out/cluster_gates.json': {'json': ['/G8_consistency/provenance/0/0', '/G8_consistency/provenance/0/1']},
    # Panel-MIC version, wheel file name, wheel SHA-256 and platform string of the run; and the largest relative
    # difference of the preflight self-test, which measures the rounding of the computer of the run just as the
    # platform string names it. That value is not compared with the stored one; judge_selftest_residual still
    # fails the run when it exceeds its tolerance.
    'work/hp/out/cluster_checks.json': {'json': ['/provenance/panel_mic', '/provenance/wheel',
                                                 '/provenance/wheel_sha256', '/provenance/platform',
                                                 '/selftest/max_rel_diff']},
    # the same four provenance fields, copied into the summary
    'work/hp/out/cluster_summary.json': {'json': ['/provenance/panel_mic', '/provenance/wheel',
                                                  '/provenance/wheel_sha256', '/provenance/platform']},
    # SHA-256 of two files whose rows carry the version and wheel columns
    'work/hp/out/cluster_check_r4b.json': {'json': ['/cluster_thresholds.csv.gz/sha256',
                                                    '/cluster_remedy2.csv.gz/sha256']},
    # columns panel_mic_version and wheel_sha256 of the included CSV files that have them
    'work/hp/out/cluster_mc.csv': {'csv_columns': ['panel_mic_version', 'wheel_sha256']},
    'work/hp/out/cluster_boundary.csv': {'csv_columns': ['panel_mic_version', 'wheel_sha256']},
    'work/hp/out/cluster_summary.csv': {'csv_columns': ['panel_mic_version', 'wheel_sha256']},
    # the provenance line of the report (Panel-MIC version, wheel SHA-256, package versions and platform in one line)
    'work/hp/out/cluster_report.md': {'line_regex': [r'^Panel-MIC \d+\.\d+\.\d+ from `']},
}
# Columns masked in the eight outputs that are not part of S2 File (each has both columns).
EXCLUDED_MASK_COLUMNS = ['wheel_sha256', 'panel_mic_version']

# The record of the preflight self-test of the clustered-sampling study (key 'selftest' of cluster_checks.json, and
# cluster_store/check_selftest.json of a run) holds in max_rel_diff the largest relative difference between the
# values recomputed on the computer of the run and cluster_selftest_ref.csv (4.0296964629513265e-15 on the cluster of
# the study, 2.9884143064568506e-15 on other computers). Like the platform string it depends on the computer, so it
# is never compared with the stored value, in any mode; it is judged against its tolerance instead.
SELFTEST_FILE = 'work/hp/out/cluster_checks.json'
SELFTEST_POINTER = '/selftest'
SELFTEST_RESIDUAL = 'max_rel_diff'


def _finite_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def judge_selftest_residual(res, record, stored, reference):
    """Judge max_rel_diff of a self-test record against its tolerance: the smaller of TOL_REL and the tolerance the
    record itself gives (1e-10). A value above it, a value that is not a finite number of at least 0, or a record
    without a tolerance counts as a difference, so the run fails. record: the self-test record of this run; stored:
    the stored one; reference: the file the self-test compares with. Returns the note for the report, or None."""
    res.values += 1
    rel = record.get(SELFTEST_RESIDUAL) if isinstance(record, dict) else None
    tol = record.get('tolerance') if isinstance(record, dict) else None
    where = f'{SELFTEST_RESIDUAL} (largest relative difference between the values recomputed in this run and {reference})'
    if not _finite_number(tol) or tol <= 0:
        res.structural(f'{where}: the self-test record gives no tolerance')
        return None
    limit = min(TOL_REL, tol)
    if not _finite_number(rel) or rel < 0 or rel > limit:
        res.hard(where, rel, f'at most {limit:g}')
        return None
    old = stored.get(SELFTEST_RESIDUAL) if isinstance(stored, dict) else None
    return (f'the field {SELFTEST_RESIDUAL} (value {rel!r}) was checked against its tolerance ({limit:g}) and not '
            f'against the stored value ({old!r}), because it measures the rounding of the computer that ran the '
            'self-test, as the platform string names that computer')


_INT = re.compile(r'[+-]?\d+\Z')
_FLOAT = re.compile(r'[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?\Z')
_SPECIAL = {'nan', 'inf', '-inf', '+inf', 'infinity', '-infinity', '+infinity'}


class Result:
    """Outcome of one comparison."""

    def __init__(self, basis):
        self.verdict = None
        self.basis = basis              # what was compared: 'bytes', 'values', 'content', ...
        self.values = 0                 # number of values (cells, JSON leaves, lines, members) compared
        self.differing = 0              # values that are not exactly equal but agree within TOL_REL
        self.failed = 0                 # values that differ (beyond tolerance, or in text, integers or structure)
        self.max_rel = 0.0              # largest relative difference among floating-point values
        self.first = None               # description of the first difference
        self.masked = []                # masked fields, when a mask was applied
        self.notes = []

    def soft(self, where, found, expected, rel):
        self.differing += 1
        self.max_rel = max(self.max_rel, rel)
        if self.first is None:
            self.first = f'{where}: found {found!r}, expected {expected!r}, relative difference {rel:.3g}'

    def hard(self, where, found, expected, rel=None):
        self.failed += 1
        if rel is not None and rel != math.inf:
            self.max_rel = max(self.max_rel, rel)
        if self.failed == 1:
            text = f'{where}: found {_short(found)}, expected {_short(expected)}'
            if rel is not None:
                text += f', relative difference {rel:.3g}'
            self.first = text

    def structural(self, text):
        self.failed += 1
        if self.failed == 1:
            self.first = text

    def close(self, bytes_equal=False, by_design=False):
        """Set the verdict. by_design: the bytes cannot be equal (workbook, masked fields); exact agreement of
        everything compared then counts as identical."""
        if self.failed:
            self.verdict = DIFFERS
        elif bytes_equal or (by_design and self.differing == 0):
            self.verdict = IDENTICAL
        else:
            self.verdict = WITHIN
        return self

    def as_dict(self):
        d = dict(verdict=self.verdict, compared_by=self.basis, values_compared=self.values,
                 values_differing_within_tolerance=self.differing, values_differing=self.failed,
                 max_relative_difference=self.max_rel if (self.differing or self.failed) else 0.0,
                 first_difference=self.first)
        if self.masked:
            d['masked_fields'] = list(self.masked)
        if self.notes:
            d['notes'] = list(self.notes)
        return d


def _short(v, limit=120):
    s = repr(v)
    return s if len(s) <= limit else s[:limit - 3] + '...'


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, 'rb') as fh:
        for block in iter(lambda: fh.read(chunk), b''):
            h.update(block)
    return h.hexdigest()


def read_bytes(path):
    with open(path, 'rb') as fh:
        return fh.read()


# ---------------------------------------------------------------- numbers
def float_difference(found, expected):
    """(equal, relative difference) for two floats. Equal values, two NaN and equal infinities are equal.
    With an expected value of exactly zero only an exact zero agrees (relative difference infinite otherwise)."""
    if found == expected or (math.isnan(found) and math.isnan(expected)):
        return True, 0.0
    if math.isnan(found) or math.isnan(expected) or math.isinf(found) or math.isinf(expected) or expected == 0.0:
        return False, math.inf
    return False, abs(found - expected) / abs(expected)


def compare_number_text(res, where, found, expected):
    """Two cell texts that are not equal as strings. Integers must be equal as written; two decimal numbers are
    compared as floating-point values; anything else differs."""
    if _INT.match(found) or _INT.match(expected):
        res.hard(where, found, expected)
        return
    f_ok = _FLOAT.match(found) or found.lower() in _SPECIAL
    e_ok = _FLOAT.match(expected) or expected.lower() in _SPECIAL
    if not (f_ok and e_ok):
        res.hard(where, found, expected)
        return
    equal, rel = float_difference(float(found), float(expected))
    if equal:
        return                                    # same value written differently
    if rel <= TOL_REL:
        res.soft(where, found, expected, rel)
    else:
        res.hard(where, found, expected, rel)


# ---------------------------------------------------------------- JSON
def _pointer(path, key):
    return path + '/' + str(key).replace('~', '~0').replace('/', '~1')


def _json_walk(res, found, expected, path, masks):
    if path in masks:
        res.masked.append(path)
        return
    if isinstance(expected, dict):
        if not isinstance(found, dict):
            res.hard(path or '/', type(found).__name__, 'object')
            return
        for k in expected:
            if k not in found:
                res.structural(f'{_pointer(path, k)}: key missing')
        for k in found:
            if k not in expected:
                res.structural(f'{_pointer(path, k)}: key not in the reference')
        for k in expected:
            if k in found:
                _json_walk(res, found[k], expected[k], _pointer(path, k), masks)
        return
    if isinstance(expected, list):
        if not isinstance(found, list):
            res.hard(path or '/', type(found).__name__, 'array')
            return
        if len(found) != len(expected):
            res.structural(f'{path or "/"}: array of {len(found)} items, expected {len(expected)}')
            return
        for i, (f, e) in enumerate(zip(found, expected)):
            _json_walk(res, f, e, _pointer(path, i), masks)
        return
    res.values += 1
    if type(found) is not type(expected):
        res.hard(path or '/', found, expected)
    elif isinstance(expected, float):
        equal, rel = float_difference(found, expected)
        if not equal:
            (res.soft if rel <= TOL_REL else res.hard)(path or '/', found, expected, rel)
    elif found != expected:
        res.hard(path or '/', found, expected)


def compare_json_values(found, expected, masks=()):
    """Compare two parsed JSON values. Objects by key (order of keys ignored), arrays in order; strings, integers,
    booleans and null exactly; floats within TOL_REL. masks: JSON pointers whose values are not compared."""
    res = Result('values')
    _json_walk(res, found, expected, '', frozenset(masks))
    return res


def compare_json_bytes(found, expected, masks=()):
    if found == expected:
        res = Result('bytes')
        res.values = 1
        return res.close(bytes_equal=True)
    try:
        f = json.loads(found.decode('utf-8'))
        e = json.loads(expected.decode('utf-8'))
    except (UnicodeDecodeError, ValueError) as err:
        res = Result('values')
        res.structural(f'not readable as JSON: {err}')
        return res.close()
    res = compare_json_values(f, e, masks)
    if masks:
        res.basis = 'values, masked fields ignored'
    return res.close(by_design=bool(res.masked))


def json_at(value, pointer):
    """The value at a JSON pointer ('' is the whole document)."""
    for part in [p for p in pointer.split('/') if p]:
        part = part.replace('~1', '/').replace('~0', '~')
        value = value[int(part)] if isinstance(value, list) else value[part]
    return value


# ---------------------------------------------------------------- CSV
def _rows(data):
    return list(csv.reader(io.StringIO(data.decode('utf-8'), newline='')))


def compare_csv_bytes(found, expected, mask_columns=()):
    """CSV: same header, same number of rows and columns; each cell equal as text, or, for two decimal numbers,
    equal within TOL_REL. mask_columns: names of columns that are not compared."""
    if found == expected:
        res = Result('bytes')
        res.values = 1
        return res.close(bytes_equal=True)
    res = Result('values, masked columns ignored' if mask_columns else 'values')
    try:
        f, e = _rows(found), _rows(expected)
    except (UnicodeDecodeError, csv.Error) as err:
        res.structural(f'not readable as CSV: {err}')
        return res.close()
    if not e or not f:
        res.structural(f'{len(f)} rows, expected {len(e)}')
        return res.close()
    if f[0] != e[0]:
        res.structural(f'header differs: found {_short(f[0])}, expected {_short(e[0])}')
        return res.close()
    if len(f) != len(e):
        res.structural(f'{len(f) - 1} data rows, expected {len(e) - 1}')
        return res.close()
    header = e[0]
    skip = set()
    for name in mask_columns:
        if name in header:
            skip.add(header.index(name))
            res.masked.append(f'column {name}')
    exact = True
    for r, (fr, er) in enumerate(zip(f[1:], e[1:]), start=2):
        if len(fr) != len(er):
            res.structural(f'line {r}: {len(fr)} cells, expected {len(er)}')
            continue
        for c, (fv, ev) in enumerate(zip(fr, er)):
            if c in skip:
                continue
            res.values += 1
            if fv != ev:
                exact = False
                name = header[c] if c < len(header) else str(c + 1)
                compare_number_text(res, f'line {r}, column {name}', fv, ev)
    return res.close(by_design=bool(res.masked) and exact)


def compare_csv_gz_bytes(found, expected, mask_columns=()):
    """Gzip-compressed CSV: the decompressed bytes are compared (the gzip container depends on the zlib build)."""
    if found == expected:
        res = Result('bytes')
        res.values = 1
        return res.close(bytes_equal=True)
    try:
        f, e = gzip.decompress(found), gzip.decompress(expected)
    except (OSError, EOFError) as err:
        res = Result('decompressed bytes')
        res.structural(f'not readable as gzip: {err}')
        return res.close()
    if f == e:
        res = Result('decompressed bytes')
        res.values = 1
        res.notes.append('the gzip containers differ, the decompressed bytes are equal')
        return res.close()                       # the bytes of the file differ, so it is not called identical
    res = compare_csv_bytes(f, e, mask_columns)
    res.basis = 'decompressed ' + res.basis
    return res


# ---------------------------------------------------------------- text
def compare_text_bytes(found, expected, line_regex=()):
    """Text (Markdown, logs): equal after normalising line ends. line_regex: lines that match one of these
    expressions in both files are not compared."""
    if found == expected:
        res = Result('bytes')
        res.values = 1
        return res.close(bytes_equal=True)
    res = Result('lines, masked lines ignored' if line_regex else 'lines')
    try:
        f = found.decode('utf-8').replace('\r\n', '\n').split('\n')
        e = expected.decode('utf-8').replace('\r\n', '\n').split('\n')
    except UnicodeDecodeError as err:
        res.structural(f'not readable as UTF-8 text: {err}')
        return res.close()
    if len(f) != len(e):
        res.structural(f'{len(f)} lines, expected {len(e)}')
        return res.close()
    pats = [re.compile(p) for p in line_regex]
    for i, (fl, el) in enumerate(zip(f, e), start=1):
        if any(p.search(fl) and p.search(el) for p in pats):
            res.masked.append(f'line {i}')
            continue
        res.values += 1
        if fl != el:
            res.hard(f'line {i}', fl, el)
    if not res.failed and not res.masked:
        res.notes.append('the files differ only in their line ends')
    return res.close(by_design=bool(res.masked))


def compare_bytes(found, expected):
    res = Result('bytes')
    res.values = 1
    if found != expected:
        res.structural(f'bytes differ: SHA-256 {sha256_bytes(found)}, expected {sha256_bytes(expected)}; '
                       f'{len(found)} bytes, expected {len(expected)}')
    return res.close(bytes_equal=(found == expected))


def compare_sha256(found, expected_sha256, expected_bytes):
    """Bytes against a recorded SHA-256 and size (used where the reference file itself is not in S2 File)."""
    res = Result('bytes (SHA-256)')
    res.values = 1
    got = sha256_bytes(found)
    if got != expected_sha256:
        res.structural(f'SHA-256 {got}, expected {expected_sha256}; {len(found)} bytes, expected {expected_bytes}')
    return res.close(bytes_equal=(got == expected_sha256))


# ---------------------------------------------------------------- masked digest of a large CSV
def masked_csv_digest(lines, column, replace_from, replace_to):
    """SHA-256 and size of a CSV stream after replacing, in one named column, the value replace_from by replace_to.
    lines: iterable of bytes lines (with line ends). Returns (sha256, bytes, rows, replaced, problems)."""
    digest, size, rows, replaced, problems = masked_csv_digest_columns(lines, [(column, replace_from, replace_to)])
    return digest, size, rows, replaced[column], problems


def masked_csv_digest_columns(lines, replacements):
    """SHA-256 and size of a CSV stream after replacing, in each named column, one value by another.
    replacements: list of (column, replace_from, replace_to). lines: iterable of bytes lines (with line ends).
    Returns (sha256, bytes, rows, replaced, problems), where replaced maps each column to the number of rows in
    which its value was replaced. A value to replace that occurs in a row anywhere else than in its column is a
    problem; the row is then left as it is."""
    h = hashlib.sha256()
    size = rows = 0
    replaced = {column: 0 for column, _, _ in replacements}
    problems = []
    it = iter(lines)
    header = next(it, None)
    if header is None:
        return h.hexdigest(), 0, 0, replaced, ['empty file']
    h.update(header)
    size += len(header)
    names = next(csv.reader([header.decode('utf-8')]))
    todo = []
    for column, replace_from, replace_to in replacements:
        if column not in names:
            problems.append(f'no column {column}')
        else:
            todo.append((column, names.index(column), replace_from.encode('ascii'), replace_to.encode('ascii')))
    ncol = len(names)
    for line in it:
        rows += 1
        hits = [t for t in todo if t[2] in line]
        if hits:
            body = line.rstrip(b'\r\n')
            cells = body.split(b',')
            if len(cells) != ncol:                           # quoted commas: parse the line properly
                cells = [c.encode('utf-8') for c in next(csv.reader([body.decode('utf-8')]))]
            for column, idx, old, new in hits:
                if len(cells) == ncol and cells[idx] == old and line.count(old) == 1:
                    line = line.replace(old, new, 1)
                    replaced[column] += 1
                elif len(problems) < 5:
                    problems.append(f'line {rows + 1}: the value to mask is not in column {column} only')
        h.update(line)
        size += len(line)
    return h.hexdigest(), size, rows, replaced, problems


def compare_csv_streams(found_lines, expected_lines, mask_columns=()):
    """compare_csv_bytes for files too large to hold in memory: two iterables of bytes lines, read in step."""
    res = Result('values, masked columns ignored' if mask_columns else 'values')
    f_it, e_it = iter(found_lines), iter(expected_lines)
    fh, eh = next(f_it, None), next(e_it, None)
    if fh is None or eh is None or fh.rstrip(b'\r\n') != eh.rstrip(b'\r\n'):
        res.structural('header differs')
        return res.close()
    header = next(csv.reader([eh.decode('utf-8')]))
    skip = set()
    for name in mask_columns:
        if name in header:
            skip.add(header.index(name))
            res.masked.append(f'column {name}')
    exact = True
    line_no = 1
    while True:
        fl, el = next(f_it, None), next(e_it, None)
        line_no += 1
        if fl is None and el is None:
            break
        if fl is None or el is None:
            res.structural(f'line {line_no}: one file ends here, the other does not')
            break
        if fl == el:
            res.values += len(header) - len(skip)
            continue
        fr = next(csv.reader([fl.decode('utf-8').rstrip('\r\n')]))
        er = next(csv.reader([el.decode('utf-8').rstrip('\r\n')]))
        if len(fr) != len(er):
            res.structural(f'line {line_no}: {len(fr)} cells, expected {len(er)}')
            continue
        for c, (fv, ev) in enumerate(zip(fr, er)):
            if c in skip:
                continue
            res.values += 1
            if fv != ev:
                exact = False
                compare_number_text(res, f'line {line_no}, column {header[c] if c < len(header) else c + 1}', fv, ev)
    return res.close(by_design=bool(res.masked) and exact)


# ---------------------------------------------------------------- workbooks (XLSX)
_CORE = 'docProps/core.xml'
_CORE_TIME = re.compile(rb'(<dcterms:(created|modified)\b[^>]*>)[^<]*(</dcterms:\2>)')
_NS = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
_REL = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
_PKG = '{http://schemas.openxmlformats.org/package/2006/relationships}'


def mask_core(data):
    """docProps/core.xml with the values of dcterms:created and dcterms:modified (time of writing) removed."""
    return _CORE_TIME.sub(rb'\1\3', data)


def xlsx_members(data):
    """Ordered list of (member name, decompressed bytes) of a workbook given as bytes."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return [(i.filename, z.read(i)) for i in z.infolist()]


def xlsx_digest(data):
    """What the manifest records for a reference workbook: member names in order, and for each member the
    SHA-256 and size of its decompressed content (docProps/core.xml after mask_core)."""
    members = {}
    order = []
    for name, content in xlsx_members(data):
        if name == _CORE:
            content = mask_core(content)
        order.append(name)
        members[name] = dict(sha256=sha256_bytes(content), bytes=len(content))
    return dict(member_order=order, members=members)


def compare_xlsx_members(found, expected_digest):
    """Workbook against the recorded members of the reference workbook. Zip dates and compression are not
    compared; docProps/core.xml is compared without the time of writing."""
    res = Result('content of every workbook member; time of writing not compared')
    try:
        got = xlsx_digest(found)
    except (zipfile.BadZipFile, KeyError) as err:
        res.structural(f'not readable as a workbook: {err}')
        return res.close()
    if got['member_order'] != expected_digest['member_order']:
        res.structural(f'workbook members {got["member_order"]}, expected {expected_digest["member_order"]}')
    for name, exp in expected_digest['members'].items():
        if name not in got['members']:
            continue
        res.values += 1
        if got['members'][name] != exp:
            res.hard(f'member {name}', got['members'][name]['sha256'], exp['sha256'])
    res.masked.append('dcterms:created and dcterms:modified in docProps/core.xml')
    return res.close(by_design=True)


def _styles(z):
    """List of (number format, bold) for the cell formats (cellXfs) of a workbook."""
    try:
        root = ET.fromstring(z.read('xl/styles.xml'))
    except KeyError:
        return []
    fmts = {n.get('numFmtId'): n.get('formatCode') for n in root.iter(_NS + 'numFmt')}
    fonts = []
    node = root.find(_NS + 'fonts')
    for font in (node if node is not None else []):
        b = font.find(_NS + 'b')
        fonts.append(b is not None and b.get('val', '1') not in ('0', 'false'))
    out = []
    node = root.find(_NS + 'cellXfs')
    for xf in (node if node is not None else []):
        fid = xf.get('numFmtId', '0')
        font = int(xf.get('fontId', '0'))
        out.append((fmts.get(fid, 'builtin:' + fid), fonts[font] if font < len(fonts) else False))
    return out


def xlsx_cells(data):
    """Cells of a workbook: {sheet name: {'properties': {...}, 'cells': {reference: (type, value, formula,
    number format, bold)}}}, sheets in workbook order. Read with the standard library."""
    out = {}
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = set(z.namelist())
        wb = ET.fromstring(z.read('xl/workbook.xml'))
        rels = {r.get('Id'): r.get('Target') for r in ET.fromstring(z.read('xl/_rels/workbook.xml.rels')).iter(_PKG + 'Relationship')}
        shared = []
        if 'xl/sharedStrings.xml' in names:
            for si in ET.fromstring(z.read('xl/sharedStrings.xml')).iter(_NS + 'si'):
                shared.append(''.join(t.text or '' for t in si.iter(_NS + 't')))
        styles = _styles(z)
        for sheet in wb.iter(_NS + 'sheet'):
            target = rels[sheet.get(_REL + 'id')]
            target = target.lstrip('/') if target.startswith('/') else 'xl/' + target
            root = ET.fromstring(z.read(target))
            props = {}
            dim = root.find(_NS + 'dimension')
            props['dimension'] = dim.get('ref') if dim is not None else None
            pane = root.find(f'{_NS}sheetViews/{_NS}sheetView/{_NS}pane')
            props['pane'] = dict(sorted(pane.attrib.items())) if pane is not None else None
            af = root.find(_NS + 'autoFilter')
            props['auto_filter'] = af.get('ref') if af is not None else None
            cells = {}
            for c in root.iter(_NS + 'c'):
                t = c.get('t', 'n')
                v = c.find(_NS + 'v')
                f = c.find(_NS + 'f')
                if t == 'inlineStr':
                    value = ''.join(x.text or '' for x in c.iter(_NS + 't'))
                elif t == 's' and v is not None:
                    value = shared[int(v.text)]
                    t = 'inlineStr'
                else:
                    value = v.text if v is not None else None
                s = int(c.get('s', '0'))
                fmt, bold = styles[s] if s < len(styles) else ('builtin:0', False)
                cells[c.get('r')] = (t, value, f.text if f is not None else None, fmt, bold)
            out[sheet.get('name')] = dict(properties=props, cells=cells)
    return out


def compare_xlsx_cells(found, expected):
    """Cell-level comparison of two workbooks: sheet names and order, dimensions, frozen panes and filter range,
    and for every cell its type, value, formula, number format and bold. Numbers within TOL_REL."""
    res = Result('cells')
    try:
        f, e = xlsx_cells(found), xlsx_cells(expected)
    except (zipfile.BadZipFile, KeyError, ET.ParseError) as err:
        res.structural(f'not readable as a workbook: {err}')
        return res.close()
    if list(f) != list(e):
        res.structural(f'sheets {list(f)}, expected {list(e)}')
        return res.close()
    exact = True
    for name in e:
        if f[name]['properties'] != e[name]['properties']:
            res.hard(f'sheet {name}, properties', f[name]['properties'], e[name]['properties'])
        fc, ec = f[name]['cells'], e[name]['cells']
        for ref in ec:
            if ref not in fc:
                res.structural(f'sheet {name}, cell {ref}: missing')
        for ref in fc:
            if ref not in ec:
                res.structural(f'sheet {name}, cell {ref}: not in the reference')
        for ref, ev in ec.items():
            fv = fc.get(ref)
            if fv is None:
                continue
            res.values += 1
            if fv == ev:
                continue
            exact = False
            where = f'sheet {name}, cell {ref}'
            if fv[0] != ev[0] or fv[2:] != ev[2:]:
                res.hard(where + ' (type, formula or format)', fv, ev)
            elif fv[0] == 'n' and fv[1] is not None and ev[1] is not None:
                compare_number_text(res, where, fv[1], ev[1])
            else:
                res.hard(where, fv[1], ev[1])
    return res.close(by_design=exact)


def worst(verdicts):
    """The least favourable of several verdicts."""
    order = [DIFFERS, WITHIN, IDENTICAL]
    present = [v for v in order if v in verdicts]
    return present[0] if present else None
