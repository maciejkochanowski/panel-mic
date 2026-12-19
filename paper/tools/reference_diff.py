#!/usr/bin/env python3
# Author: Maciej Kochanowski. Licence: MIT.
"""Classify every difference between the outputs of the reproducibility package with Panel-MIC 3.0.0 and with Panel-MIC 3.1.0.

    python3 tools/reference_diff.py --old DIR300 --new DIR310 --old-ref REF300 --new-ref REF310 \
        --sources SRC --out OUTDIR [--report REPORT_JSON]

DIR300 is the S2 tree as it was with Panel-MIC 3.0.0; DIR310 is a folder laid out like the tree that holds the
regenerated files (the kept scratch copy of a run, or the tree itself after the new outputs were accepted).
REF300 and REF310 hold the submitted S1_Table.xlsx to S4_Table.xlsx and S1_File.html of each version; they stand
in for a workbook or page that a folder does not hold. SRC is a folder of text sources of the manuscript and
the appendices, searched for a number that changed. REPORT_JSON, when given, is the report.json of the run that
wrote DIR310; its SHA-256 is recorded.

Compared: every output of the manifest (reproduce/expected_manifest.json of DIR300 and of this folder) that
exists in either folder, and every file that exists under work/hp/out/ of DIR310 only. Each difference gets one
category:
  unchanged            the bytes are equal (a workbook: every member equal except the times in docProps/core.xml,
                       and every cell equal);
  E1 software version  a place of the closed list VERSION_FIELDS, where 3.0.0 became 3.1.0, or one of the three
                       lines of cluster_report.md in REPORT_LINES, old and new exactly as listed;
  E2 exact p-value     a number at a key named p_above or p_inside, at any depth;
  E3 interval          a value inside an object whose n, p and alpha are 2, 0.9 and 0.01;
  E4 S1 File replaced  S1 File, old the 3.0.0 page and new the 3.1.0 page, when the rule scripts of the two pages
                       are equal line by line except the version in const THRESHOLDS, the THRESHOLDS objects are
                       equal except that key, and const TABLE2 is equal;
  E5 approved S2 definition change
                       a place of the closed lists E5_CSV, E5_JSON and E5_WORKBOOK: the outputs that follow the
                       definition of unclear readings in the CRyPTIC sensitivity analysis S2 (low-quality readings
                       at U or above U unclear);
  E6 release wheel     S1 File, old the page of the earlier 3.1.0 build and new the page of the released 3.1.0
                       (the two SHA-256 values of RELEASE_PAGES), when the rule scripts, const THRESHOLDS and
                       const TABLE2 of the two pages are equal;
  E7 approved text change
                       a text cell of the closed list E7_WORKBOOK changed from the listed old text to the listed new
                       text exactly (S1 Table, the middle dot of two formulas written as a multiplication sign);
  addition (expected)  a file of E5_ADDITIONS present only in the new folder;
  unexpected           everything else.
Floating-point values of data/narms_strata_audit.csv that agree within the relative tolerance of the driver
(1e-12) are reported as "within tolerance (platform)": on a computer whose C library has no FMA variant of
expm1 this file is not rewritten byte for byte. They are not an E category and not unexpected.

Writes OUTDIR/reference_diff_OLD_to_NEW.md and .json, OLD and NEW given with --old-label and --new-label (default
3.0.0 and 3.1.0). Exit status: 0 nothing unexpected, 1 something unexpected, 2 wrong call. Standard library only; this tool belongs to the repository and is not part of the reproducibility package.
"""
import argparse
import difflib
import hashlib
import json
import math
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from reproduce import compare, manifest, steps  # noqa: E402

OLD_VERSION, NEW_VERSION = '3.0.0', '3.1.0'
OUT = steps.OUT
SUPP = steps.SUPP
REFERENCE_FILES = manifest.REFERENCE_FILES

# E1: the places that record the Panel-MIC version (spec part 2.3), as (file, JSON pointer).
VERSION_FIELDS = [
    (OUT + 'analyse_check.json', '/panel_mic_version'),
    (OUT + 'page_check.json', '/panel_mic_version'),
    (OUT + 'panel_mic_check.json', '/panel_mic_version'),
    (OUT + 'results.json', '/panel_mic_check/panel_mic_version'),
    (OUT + 'results.json', '/calculator/panel_mic_version'),
    (OUT + 'cryptic_analysis3.json', '/panel_mic_version'),
    (OUT + 'fig_rule_schematic_facts.json', '/panel_mic'),
    (OUT + 'cluster_check_r4b.json', '/panel_mic'),
    (OUT + 'cluster_check_r4b.json', '/V10/panel_mic'),
    (OUT + 'cluster_gates.json', '/panel_mic'),
    (OUT + 'cluster_gates.json', '/G9_recorded_and_paper/V10/panel_mic'),
]
# E1: the lines of cluster_report.md that change, (line number, old line, new line), exactly.
REPORT = OUT + 'cluster_report.md'
REPORT_LINES = [
    (21,
     "| V10 | Panel-MIC R4b = R4 family b, c' = 1.2 | 5,000 random rows of `cluster_remedy2.csv.gz` (family b, "
     "c' = 1.2): B from `_B(n, p, alpha, D)` of Panel-MIC 3.0.0 with R4b, mismatches 0; D_above mismatches 0 "
     "(checked after the study) | True |",
     "| V10 | Panel-MIC R4b = R4 family b, c' = 1.2 | 5,000 random rows of `cluster_remedy2.csv.gz` (family b, "
     "c' = 1.2): B from `_B(n, p, alpha, D)` of Panel-MIC 3.1.0 with R4b, mismatches 0; D_above mismatches 0 "
     "(checked after the study) | True |"),
    (106,
     "2. `python3 work/hp/cluster_exact.py --scale full --workers 192 --wheel ./panel_mic-3.0.0-py3-none-any.whl`: "
     "the stages preflight, equal, narms, verify, mc, remedy, offgrid, summary and remedy2, in this order "
     "(`--stages` runs a selection). The preflight compares 20 scenarios with `work/hp/out/cluster_selftest_ref.csv` "
     "(written by a run with `--scale pilot`). Intermediate distributions are written to `./cluster_store/`.",
     "2. `python3 work/hp/cluster_exact.py --scale full --workers 192 --wheel ./panel_mic-3.1.0-py3-none-any.whl`: "
     "the stages preflight, equal, narms, verify, mc, remedy, offgrid, summary and remedy2, in this order "
     "(`--stages` runs a selection). The preflight compares 20 scenarios with `work/hp/out/cluster_selftest_ref.csv` "
     "(written by a run with `--scale pilot`). Intermediate distributions are written to `./cluster_store/`."),
    (112,
     "These outputs were computed with the Panel-MIC 3.0.0 wheel before the R4b correction (SHA-256 above). With the "
     "corrected wheel the scripts give the same thresholds, because they take B from `_B_at` at the D of each rule "
     "(`python3 work/hp/cluster_verify.py --stored-only work/hp/out/cluster_check_r4b.json`: 2,000 stored thresholds "
     "of `cluster_thresholds.csv.gz` and 2,000 rows of `cluster_remedy2.csv.gz`, 0 mismatches); only the recorded "
     "wheel SHA-256 differs.",
     "These outputs were computed with the Panel-MIC 3.0.0 wheel before the R4b correction (SHA-256 above). With "
     "Panel-MIC 3.1.0, the wheel of the reproducibility package, the scripts give the same thresholds, because they take B from `_B_at` "
     "at the D of each rule (`python3 work/hp/cluster_verify.py --stored-only work/hp/out/cluster_check_r4b.json`: "
     "2,000 stored thresholds of `cluster_thresholds.csv.gz` and 2,000 rows of `cluster_remedy2.csv.gz`, 0 "
     "mismatches); only the recorded Panel-MIC version and wheel SHA-256 differ."),
]
RESULTS = OUT + 'results.json'

# E5: the places that the definition of unclear readings in the CRyPTIC sensitivity analysis S2 decides, approved by
# the author on 2026-12-10 (low-quality readings at U or above U unclear; before, also those at U/2). Closed lists; a
# place may also be unchanged.
E5_PCT = ('0.9', '0.95', '0.99')
# CSV files: rows whose column variant is S2 (in both folders), these columns only.
E5_CSV = {OUT + 'cryptic_audit.csv': ('M', 'status'),
          OUT + 'cryptic_info.csv': ('M_old', 'M_new', 'old', 'new'),
          OUT + 'cryptic_prior.csv': ('M5', 'M6', 'pred', 'outcome')}
# JSON files: exact pointers, or every leaf under a pointer that ends with /.
E5_JSON = {
    OUT + 'cryptic_results.json': [f'/audit_S2/{p}/{k}' for p in E5_PCT for k in ('within', 'above', 'unresolved')],
    OUT + 'prelim.json': [f'/CRyPTIC/profile_S2_unclear/{p}/{k}' for p in E5_PCT for k in ('within', 'unresolved_offscale')]
    + ['/CRyPTIC/unclear_readings_total'],
    RESULTS: [f'/profile_cryptic_unclear/{p}/{k}' for p in E5_PCT for k in ('within', 'unresolved_offscale')]
    + ['/cryptic_unclear_readings', '/worked_examples/unclear/M_s2'],
    OUT + 'worked_examples.json': ['/unclear/M_s2'],
    OUT + 'cryptic_analysis3.json': ['/sensitivity/S2/agreement/', '/sensitivity/S2/disagreements/'],
    OUT + 'figures_plos_facts.json': [f'/Fig3/panels/1/texts/{i}' for i in (1, 3, 5)]
    + [f'/Fig3/panels/1/data/{i}/sha256' for i in (1, 3, 5)],
}
# objects whose keys may change order, and lists whose leaves may appear or disappear
E5_REORDER = {OUT + 'cryptic_results.json': [f'/audit_S2/{p}' for p in E5_PCT]}
E5_VARIABLE = {OUT + 'cryptic_analysis3.json': ['/sensitivity/S2/disagreements/']}
# S3 Table: these cells of these sheets; the worksheet members of the two sheets (and xl/sharedStrings.xml) may differ.
E5_WORKBOOK = {'S3_Table.xlsx': {'CRyPTIC_reading_quality': [f'{c}{r}' for c in 'ACDE' for r in (8, 9, 10)],
                                 'README': ['A6']}}
# E7: text cells changed on the author's decision of 2026-12-11 (the middle dot of two formulas written as a
# multiplication sign), as (old text, new text) exactly. Closed list.
E7_WORKBOOK = {'S1_Table.xlsx': {'Summary': {'E16': ('derived: 100 \u00b7 lt36 / strata', 'derived: 100 \u00d7 lt36 / strata'),
                                             'E24': ('derived: 100 \u00b7 1325 / 3677', 'derived: 100 \u00d7 1325 / 3677')}}}
# files present only in the new folder
E5_ADDITIONS = [OUT + 'cryptic_unclear_definitions.json', OUT + 'cryptic_unclear_definitions.csv']
# E6: S1 File of the earlier 3.1.0 build (wheel 2179d7b2..., sdist fa61452f...) and of the released 3.1.0 (wheel
# d87e181e..., sdist 9a20b457..., Panel-MIC commit 3ebd509), as (old SHA-256, new SHA-256).
RELEASE_PAGES = [('995db51663d94f87467910ed08525c196a5df7477554bdbf61f1fb428c4a1e16',
                  'b9b31205652bc29a62371140b663e272cb808419022ce41a4b1a7c76f4fd7fa1')]
PLATFORM_FILES = ['data/narms_strata_audit.csv']
P_KEYS = ('p_above', 'p_inside')
E3_POINT = (2, 0.9, 0.01)
FACTS = [OUT + 'fig_rule_schematic_facts.json', OUT + 'figures_plos_facts.json', OUT + 'cluster_figure_facts.json']
QUOTED_COUNTS = [OUT + 'page_check.json', OUT + 'analyse_check.json']

UNCHANGED, E1, E2, E3, E4, E5, E6, E7, ADDITION, PLATFORM, UNEXPECTED = (
    'unchanged', 'E1 software version', 'E2 exact p-value', 'E3 interval at n = 2, p = 0.9, alpha = 0.01',
    'E4 S1 File replaced', 'E5 approved S2 definition change', 'E6 release wheel', 'E7 approved text change',
    'addition (expected)', 'within tolerance (platform)', 'unexpected')
CATEGORIES = [UNCHANGED, E1, E2, E3, E4, E5, E6, E7, ADDITION, PLATFORM, UNEXPECTED]


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def pointer(path, key):
    return path + '/' + str(key).replace('~', '~0').replace('/', '~1')


def leaves(value, path=''):
    """(pointer, value) of every leaf of a JSON value, in document order."""
    if isinstance(value, dict):
        for k, v in value.items():
            yield from leaves(v, pointer(path, k))
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from leaves(v, pointer(path, i))
    else:
        yield path, value


def is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


class FileResult:
    def __init__(self, path, kind):
        self.path = path
        self.kind = kind
        self.counts = dict.fromkeys(CATEGORIES, 0)
        self.items = []                 # (category, place, old, new)
        self.first_unexpected = None
        self.notes = []

    def add(self, category, place, old, new):
        self.counts[category] += 1
        if category != UNCHANGED:
            self.items.append((category, place, old, new))
        if category == UNEXPECTED and self.first_unexpected is None:
            self.first_unexpected = f'{place}: old {short(old)}, new {short(new)}'

    def as_dict(self):
        return dict(file=self.path, kind=self.kind, counts={k: v for k, v in self.counts.items() if v},
                    first_unexpected=self.first_unexpected, notes=self.notes,
                    differences=[dict(category=c, place=p, old=o, new=n) for c, p, o, n in self.items])


def short(v, limit=160):
    s = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
    return s if len(s) <= limit else s[:limit - 3] + '...'


# ------------------------------------------------------------------ JSON
def json_parents(doc, ptr):
    """The objects that contain the leaf at ptr, innermost last."""
    out, value = [], doc
    for part in [p for p in ptr.split('/') if p][:-1]:
        part = part.replace('~1', '/').replace('~0', '~')
        value = value[int(part)] if isinstance(value, list) else value[part]
        if isinstance(value, dict):
            out.append(value)
    return out


def at_e3(doc, ptr):
    for obj in json_parents(doc, ptr):
        try:
            if (obj.get('n'), obj.get('p'), obj.get('alpha')) == E3_POINT:
                return True
        except (TypeError, AttributeError):
            continue
    return False


def in_places(ptr, places):
    return any(ptr == p or (p.endswith('/') and ptr.startswith(p)) for p in places)


def e5_json(rel, ptr):
    return in_places(ptr, E5_JSON.get(rel, ()))


def classify_json_leaf(rel, ptr, old, new, new_doc):
    last = ptr.rsplit('/', 1)[-1]
    if (rel, ptr) in VERSION_FIELDS and old == OLD_VERSION and new == NEW_VERSION:
        return E1
    if e5_json(rel, ptr):
        return E5
    if last in P_KEYS and is_number(old) and is_number(new):
        return E2
    if at_e3(new_doc, ptr):
        return E3
    return UNEXPECTED


def order_tokens(rel, ptrs):
    """The order of the leaves, with the leaves of an E5 variable list left out and the leaves of an E5 object
    whose keys may change order counted as that object."""
    out = []
    for p in ptrs:
        if in_places(p, E5_VARIABLE.get(rel, ())):
            continue
        parent = next((o for o in E5_REORDER.get(rel, ()) if p.startswith(o + '/')), None)
        token = parent or p
        if not out or out[-1] != token or parent is None:
            out.append(token)
    return out


def json_format(text, doc):
    """The json.dumps arguments that write doc as exactly this text, or None."""
    for indent in (1, None, 2, 4):
        for ascii_ in (True, False):
            for end in ('', '\n'):
                if json.dumps(doc, indent=indent, ensure_ascii=ascii_) + end == text:
                    return dict(indent=indent, ensure_ascii=ascii_), end
    return None


def compare_json(rel, old_b, new_b, fr):
    old_t, new_t = old_b.decode('utf-8'), new_b.decode('utf-8')
    old_d, new_d = json.loads(old_t), json.loads(new_t)
    old_l, new_l = dict(leaves(old_d)), dict(leaves(new_d))
    if list(old_l) != list(new_l):
        gone = [p for p in old_l if p not in new_l]
        come = [p for p in new_l if p not in old_l]
        variable = E5_VARIABLE.get(rel, ())
        for p in gone[:20] if not variable else gone:
            fr.add(E5 if in_places(p, variable) else UNEXPECTED, p, old_l[p], '(absent)')
        for p in come[:20] if not variable else come:
            fr.add(E5 if in_places(p, variable) else UNEXPECTED, p, '(absent)', new_l[p])
        if order_tokens(rel, [p for p in old_l if p in new_l]) != order_tokens(rel, [p for p in new_l if p in old_l]):
            fr.add(UNEXPECTED, '(order of keys)', 'old order', 'new order')
    version_lines = 0
    for p, ov in old_l.items():
        if p not in new_l:
            continue
        nv = new_l[p]
        if ov == nv and type(ov) is type(nv):
            continue
        cat = classify_json_leaf(rel, p, ov, nv, new_d)
        fr.add(cat, p, ov, nv)
        if cat == E1:
            version_lines += 1
    # the text of a file with E5 places: written exactly as the old file was (same json.dumps arguments), so that
    # the values compared above are its only differences
    if old_t != new_t and any(c == E5 for c, *_ in fr.items):
        fmt = json_format(old_t, old_d)
        if fmt is None or json.dumps(new_d, **fmt[0]) + fmt[1] != new_t:
            fr.add(UNEXPECTED, '(text of the file)', 'layout as before', 'other layout')
        return
    # the text: equal line by line except the lines of the E1 values (3.0.0 written as 3.1.0)
    if old_t != new_t:
        ol, nl = old_t.split('\n'), new_t.split('\n')
        bad = None
        pairs = 0
        for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, ol, nl, autojunk=False).get_opcodes():
            if tag == 'equal':
                continue
            if tag != 'replace' or i2 - i1 != j2 - j1:
                bad = f'lines {i1 + 1} to {i2}: {tag}'
                break
            for o, n in zip(ol[i1:i2], nl[j1:j2]):
                if n != o.replace(f'"{OLD_VERSION}"', f'"{NEW_VERSION}"'):
                    bad = f'line {i1 + 1}: {short(o)} -> {short(n)}'
                    break
                pairs += 1
            if bad:
                break
        if bad is None and pairs != version_lines:
            bad = f'{pairs} changed lines for {version_lines} version values'
        if bad is not None and not any(c in (E2, E3, UNEXPECTED) for c, *_ in fr.items):
            fr.add(UNEXPECTED, '(text of the file)', 'layout as before', bad)


# ------------------------------------------------------------------ CSV and text
def number(text):
    try:
        v = float(text)
    except ValueError:
        return None
    return v if math.isfinite(v) else None


def compare_csv(rel, old_b, new_b, fr):
    import csv
    import io
    o = list(csv.reader(io.StringIO(old_b.decode('utf-8'), newline='')))
    n = list(csv.reader(io.StringIO(new_b.decode('utf-8'), newline='')))
    if not o or not n or o[0] != n[0] or len(o) != len(n):
        fr.add(UNEXPECTED, '(header or number of rows)', f'{len(o)} rows', f'{len(n)} rows')
        return
    head = o[0]
    for r, (orow, nrow) in enumerate(zip(o[1:], n[1:]), start=2):
        if orow == nrow:
            continue
        if len(orow) != len(nrow):
            fr.add(UNEXPECTED, f'line {r}', orow, nrow)
            continue
        rowd = dict(zip(head, nrow))
        s2_row = rowd.get('variant') == 'S2' and dict(zip(head, orow)).get('variant') == 'S2'
        for c, (ov, nv) in enumerate(zip(orow, nrow)):
            if ov == nv:
                continue
            name = head[c] if c < len(head) else str(c + 1)
            place = f'line {r}, column {name}'
            fo, fn = number(ov), number(nv)
            if s2_row and name in E5_CSV.get(rel, ()):
                fr.add(E5, place, ov, nv)
            elif name in P_KEYS and fo is not None and fn is not None:
                fr.add(E2, place, ov, nv)
            elif (number(rowd.get('n', '')), number(rowd.get('p', '')), number(rowd.get('alpha', ''))) == E3_POINT:
                fr.add(E3, place, ov, nv)
            elif (rel in PLATFORM_FILES and fo is not None and fn is not None
                  and abs(fo - fn) <= compare.TOL_REL * max(abs(fo), abs(fn))):
                fr.add(PLATFORM, place, ov, nv)
            else:
                fr.add(UNEXPECTED, place, ov, nv)


def compare_text(rel, old_b, new_b, fr):
    ol = old_b.decode('utf-8').split('\n')
    nl = new_b.decode('utf-8').split('\n')
    listed = {i: (o, n) for i, o, n in REPORT_LINES} if rel == REPORT else {}
    if len(ol) != len(nl):
        fr.add(UNEXPECTED, '(number of lines)', len(ol), len(nl))
        return
    for i, (o, n) in enumerate(zip(ol, nl), start=1):
        if o == n:
            continue
        if listed.get(i) == (o, n):
            fr.add(E1, f'line {i}', o, n)
        else:
            fr.add(UNEXPECTED, f'line {i}', o, n)


# ------------------------------------------------------------------ workbooks and the page
def sheet_members(data):
    """{sheet name: worksheet member} of a workbook."""
    import io
    import zipfile
    import xml.etree.ElementTree as ET
    ns = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
    rel = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
    pkg = '{http://schemas.openxmlformats.org/package/2006/relationships}'
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        wb = ET.fromstring(z.read('xl/workbook.xml'))
        rels = {r.get('Id'): r.get('Target') for r in ET.fromstring(z.read('xl/_rels/workbook.xml.rels')).iter(pkg + 'Relationship')}
    out = {}
    for s in wb.iter(ns + 'sheet'):
        target = rels[s.get(rel + 'id')]
        out[s.get('name')] = target.lstrip('/') if target.startswith('/') else 'xl/' + target
    return out


def compare_workbook(old_b, new_b, fr, name=None):
    e7 = E7_WORKBOOK.get(name, {})
    allowed = {s: list(E5_WORKBOOK.get(name, {}).get(s, ())) + list(e7.get(s, {}))
               for s in set(E5_WORKBOOK.get(name, {})) | set(e7)}
    om = dict(compare.xlsx_members(old_b))
    nm = dict(compare.xlsx_members(new_b))
    e5_members = set()
    if allowed:
        sm = sheet_members(old_b)
        if sm != sheet_members(new_b):
            fr.add(UNEXPECTED, '(sheets)', sm, sheet_members(new_b))
        e5_members = {sm[s] for s in allowed if s in sm} | {'xl/sharedStrings.xml'}
    if list(om) != list(nm):
        fr.add(UNEXPECTED, '(members)', list(om), list(nm))
    for m in om:
        if m not in nm:
            continue
        a, b = om[m], nm[m]
        if m == 'docProps/core.xml':
            a, b = compare.mask_core(a), compare.mask_core(b)
        if a != b and m not in e5_members:
            fr.add(UNEXPECTED, f'member {m}', sha256(a), sha256(b))
    if not allowed:
        cells = compare.compare_xlsx_cells(new_b, old_b)
        fr.notes.append(f'{cells.values:,} cells compared, {cells.failed + cells.differing} differ')
        if cells.failed or cells.differing:
            fr.add(UNEXPECTED, 'cells', 'submitted workbook', cells.first)
        return cells
    # a workbook with E5 cells: every cell compared exactly; only the listed cells may differ
    oc, nc = compare.xlsx_cells(old_b), compare.xlsx_cells(new_b)
    if list(oc) != list(nc):
        fr.add(UNEXPECTED, '(sheets)', list(oc), list(nc))
        return None
    compared = differ = 0
    for sheet in oc:
        if oc[sheet]['properties'] != nc[sheet]['properties']:
            fr.add(UNEXPECTED, f'{sheet} properties', oc[sheet]['properties'], nc[sheet]['properties'])
        a, b = oc[sheet]['cells'], nc[sheet]['cells']
        for ref in sorted(set(a) | set(b), key=lambda r: (int(re.sub(r'\D', '', r)), len(r), r)):
            compared += 1
            if a.get(ref) == b.get(ref):
                continue
            differ += 1
            ov, nv = a.get(ref), b.get(ref)
            same_kind = ov is not None and nv is not None and ov[0] == nv[0] and ov[2:] == nv[2:]
            if ref in e7.get(sheet, {}):
                cat = E7 if same_kind and (ov[1], nv[1]) == e7[sheet][ref] else UNEXPECTED
            else:
                cat = E5 if same_kind and ref in allowed.get(sheet, ()) else UNEXPECTED
            fr.add(cat, f'{sheet}!{ref}', ov[1] if ov else '(absent)', nv[1] if nv else '(absent)')
    fr.notes.append(f'{compared:,} cells compared, {differ} differ')
    return None


RULE = re.compile(r'<script id="rule">\n(.*?)</script>', re.S)
THRESHOLDS = re.compile(r'^const THRESHOLDS = (\{.*\});$', re.M)
TABLE2 = re.compile(r'^const TABLE2 = (\{.*\});$', re.M)


def page_parts(html):
    rule = RULE.search(html)
    if not rule:
        return None
    body = rule.group(1)
    t, t2 = THRESHOLDS.search(body), TABLE2.search(body)
    return dict(rule=body.split('\n'), thresholds=json.loads(t.group(1)) if t else None,
                table2=json.loads(t2.group(1)) if t2 else None)


def compare_page(old_b, new_b, fr, old_ref, new_ref):
    checks = []
    old_page, new_page = old_ref / 'S1_File.html', new_ref / 'S1_File.html'
    is_old = old_page.is_file() and sha256(old_b) == sha256(old_page.read_bytes())
    is_new = new_page.is_file() and sha256(new_b) == sha256(new_page.read_bytes())
    checks.append(('old page is the page of the old reference folder', is_old, sha256(old_b)))
    checks.append(('new page is the page of the new reference folder', is_new, sha256(new_b)))
    po, pn = page_parts(old_b.decode('utf-8')), page_parts(new_b.decode('utf-8'))
    ok_rule = ok_thr = ok_t2 = False
    detail_rule = detail_thr = detail_t2 = 'script id="rule" not found'
    if po and pn:
        diff = [(i, a, b) for i, (a, b) in enumerate(zip(po['rule'], pn['rule']), start=1) if a != b]
        only_thr = all(a.startswith('const THRESHOLDS = ') and b.startswith('const THRESHOLDS = ') for _, a, b in diff)
        ok_rule = len(po['rule']) == len(pn['rule']) and only_thr and len(diff) == 1
        detail_rule = (f'{len(po["rule"])} and {len(pn["rule"])} lines; differing lines: '
                       + ', '.join(str(i) for i, _, _ in diff[:10]))
        if po['thresholds'] is not None and pn['thresholds'] is not None:
            a, b = dict(po['thresholds']), dict(pn['thresholds'])
            va, vb = a.pop('panel_mic_version', None), b.pop('panel_mic_version', None)
            ok_thr = a == b and (va, vb) == (OLD_VERSION, NEW_VERSION) and list(po['thresholds']) == list(pn['thresholds'])
            detail_thr = (f'panel_mic_version {va} -> {vb}; the other {len(a)} keys '
                          + ('equal' if a == b else 'differ') + f'; {sum(1 for _ in leaves(a))} values')
        ok_t2 = po['table2'] is not None and po['table2'] == pn['table2']
        detail_t2 = f'{sum(1 for _ in leaves(po["table2"] or {}))} values, ' + ('equal' if ok_t2 else 'not equal')
    if (sha256(old_b), sha256(new_b)) in RELEASE_PAGES:
        # E6: the page of the earlier 3.1.0 build replaced by the page of the released 3.1.0
        ok_rule = bool(po and pn) and po['rule'] == pn['rule']
        ok_thr = bool(po and pn) and po['thresholds'] is not None and po['thresholds'] == pn['thresholds']
        checks = checks[:2] + [
            ('the page of the earlier 3.1.0 build replaced by the page of the released 3.1.0 (RELEASE_PAGES)', True,
             f'{sha256(old_b)} -> {sha256(new_b)}'),
            ('rule script equal line by line', ok_rule, detail_rule),
            ('THRESHOLDS equal, panel_mic_version included', ok_thr,
             f'panel_mic_version {(po or {}).get("thresholds", {}).get("panel_mic_version")} -> '
             f'{(pn or {}).get("thresholds", {}).get("panel_mic_version")}'),
            ('const TABLE2 equal', ok_t2, detail_t2)]
        fr.add(E6 if all(ok for _, ok, _ in checks) else UNEXPECTED, 'S1_File.html', sha256(old_b), sha256(new_b))
        return checks, po, pn
    checks.append(('rule script equal line by line except the THRESHOLDS line', ok_rule, detail_rule))
    checks.append(('THRESHOLDS equal except panel_mic_version (3.0.0 -> 3.1.0)', ok_thr, detail_thr))
    checks.append(('const TABLE2 equal', ok_t2, detail_t2))
    if all(ok for _, ok, _ in checks):
        fr.add(E4, 'S1_File.html', sha256(old_b), sha256(new_b))
    else:
        fr.add(UNEXPECTED, 'S1_File.html', sha256(old_b), sha256(new_b))
    return checks, po, pn


# ------------------------------------------------------------------ numbers of the article
def numeric_changes(old_doc, new_doc, skip=()):
    o, n = dict(leaves(old_doc)), dict(leaves(new_doc))
    compared, changed = 0, []
    for p, ov in o.items():
        if any(p == s or p.startswith(s + '/') for s in skip) or not is_number(ov):
            continue
        compared += 1
        nv = n.get(p)
        if not (is_number(nv) and nv == ov):
            changed.append((p, ov, nv))
    return compared, changed


def written_forms(v):
    """How a number may be written in the text: as is, with thousands separators, rounded to 0 to 4 decimals."""
    forms = set()
    if isinstance(v, int) or (isinstance(v, float) and v.is_integer() and abs(v) < 1e15):
        i = int(v)
        forms |= {str(i), f'{i:,}'}
    else:
        forms.add(repr(v))
        for d in range(0, 5):
            s = f'{v:.{d}f}'
            forms |= {s, f'{float(s):,.{d}f}'}
    return {f for f in forms if f not in ('0', '-0', '0.0', '1', '1.0')} or forms


def find_in_sources(value, sources):
    hits = []
    pats = [re.compile(r'(?<![\d.,])' + re.escape(f) + r'(?![\d])') for f in written_forms(value)]
    for f in sources:
        for i, line in enumerate(f.read_text(encoding='utf-8').split('\n'), start=1):
            if any(p.search(line) for p in pats):
                hits.append(f'{f.name}:{i}')
    return hits


# ------------------------------------------------------------------ main
def load_manifest(path):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


def candidates(old_dir, new_dir):
    paths = set()
    for m in (load_manifest(old_dir / 'reproduce' / manifest.NAME), load_manifest(ROOT / 'reproduce' / manifest.NAME)):
        if m:
            paths |= set(m['files'])
    excluded = set(steps.EXCLUDED_PATHS)
    extra = []
    base = new_dir / OUT
    if base.is_dir():
        for p in sorted(base.iterdir()):
            rel = OUT + p.name
            if p.is_file() and rel not in paths:
                extra.append(rel)
    return sorted(p for p in paths if p not in excluded), extra


def locate(rel, folder, ref):
    p = folder / rel
    if p.is_file():
        return p
    if rel.startswith(SUPP) and Path(rel).name in REFERENCE_FILES:
        q = ref / Path(rel).name
        if q.is_file():
            return q
    return None


def run(a):
    old_dir, new_dir, old_ref, new_ref = (Path(x).resolve() for x in (a.old, a.new, a.old_ref, a.new_ref))
    sources = sorted(p for p in Path(a.sources).iterdir() if p.is_file())
    for d in (old_dir, new_dir, old_ref, new_ref):
        if not d.is_dir():
            raise SystemExit(f'no such folder: {d}')
    paths, extra = candidates(old_dir, new_dir)
    results, page = [], None
    for rel in paths + extra:
        po, pn = locate(rel, old_dir, old_ref), locate(rel, new_dir, new_ref)
        if po is None and pn is None:
            continue
        fr = FileResult(rel, steps._kind(rel))
        if po is None:
            if rel in steps.EXCLUDED_PATHS:
                continue
            elif rel in E5_ADDITIONS:
                fr.add(ADDITION, rel, '(absent)', 'present only in the new folder')
            else:
                fr.add(UNEXPECTED, rel, '(absent)', 'present only in the new folder')
            results.append(fr)
            continue
        if pn is None:
            fr.add(UNEXPECTED, rel, 'present', '(absent in the new folder)')
            results.append(fr)
            continue
        ob, nb = po.read_bytes(), pn.read_bytes()
        if ob == nb:
            fr.add(UNCHANGED, rel, None, None)
        elif fr.kind == 'json':
            compare_json(rel, ob, nb, fr)
        elif fr.kind == 'csv':
            compare_csv(rel, ob, nb, fr)
        elif fr.kind in ('md', 'text', 'log'):
            compare_text(rel, ob, nb, fr)
        elif fr.kind == 'xlsx':
            compare_workbook(ob, nb, fr, Path(rel).name)
            if not fr.items:
                fr.add(UNCHANGED, rel, None, None)         # bytes differ only in the times of writing
        elif fr.kind == 'html' and Path(rel).name == 'S1_File.html':
            checks, p_old, p_new = compare_page(ob, nb, fr, old_ref, new_ref)
            page = dict(checks=checks, old=p_old, new=p_new)
        else:
            fr.add(UNEXPECTED, rel, sha256(ob), sha256(nb))
        if ob == nb and Path(rel).name == 'S1_File.html':
            p_both = page_parts(ob.decode('utf-8'))
            page = dict(checks=[('the old and the new page are the same bytes', True, sha256(ob))], old=p_both, new=p_both)
        results.append(fr)
    numbers = article_numbers(results, old_dir, new_dir, old_ref, new_ref, page, sources)
    return results, page, numbers, sources


def article_numbers(results, old_dir, new_dir, old_ref, new_ref, page, sources):
    out = {}

    def load(rel, folder):
        p = folder / rel
        return json.loads(p.read_text(encoding='utf-8')) if p.is_file() else None

    def record(label, compared, changed):
        out[label] = dict(compared=compared, changed=[dict(place=p, old=o, new=n, in_sources=find_in_sources(o, sources)
                                                           if is_number(o) else [])
                                                      for p, o, n in changed])
    o, n = load(RESULTS, old_dir), load(RESULTS, new_dir)
    if o is not None and n is not None:
        c, ch = numeric_changes(o, n)
        record('(a) results.json, every numeric value', c, ch)
    total, changed = 0, []
    for name in ('S1_Table.xlsx', 'S2_Table.xlsx', 'S3_Table.xlsx', 'S4_Table.xlsx'):
        po, pn = locate(SUPP + name, old_dir, old_ref), locate(SUPP + name, new_dir, new_ref)
        if po and pn:
            co, cn = compare.xlsx_cells(po.read_bytes()), compare.xlsx_cells(pn.read_bytes())
            for sheet, d in co.items():
                for ref, cell in d['cells'].items():
                    total += 1
                    other = cn.get(sheet, {}).get('cells', {}).get(ref)
                    if other != cell:
                        changed.append((f'{name} {sheet}!{ref}', cell[1], other[1] if other else None))
    out['(b) S1 to S4 Table, every cell'] = dict(compared=total, changed=[dict(place=p, old=a, new=b, in_sources=[])
                                                                         for p, a, b in changed])
    total, changed = 0, []
    for rel in FACTS:
        a, b = load(rel, old_dir), load(rel, new_dir)
        if a is None or b is None:
            continue
        ol, nl = dict(leaves(a)), dict(leaves(b))
        for p, v in ol.items():
            if (rel, p) in VERSION_FIELDS:
                continue
            total += 1
            if nl.get(p, object()) != v:
                changed.append((f'{Path(rel).name} {p}', v, nl.get(p)))
    record('(c) facts files of the figures (Fig 1; Fig 2 to Fig 5; S1 Fig), every value except the version', total,
           changed)
    if page and page.get('old') and page.get('new'):
        a, b = dict(page['old']['thresholds'] or {}), dict(page['new']['thresholds'] or {})
        a.pop('panel_mic_version', None)
        b.pop('panel_mic_version', None)
        c1, ch1 = numeric_changes(a, b)
        c2, ch2 = numeric_changes(page['old']['table2'] or {}, page['new']['table2'] or {})
        record('(d) S1 File, THRESHOLDS and Table 2 data', c1 + c2, [(f'THRESHOLDS {p}', x, y) for p, x, y in ch1]
               + [(f'TABLE2 {p}', x, y) for p, x, y in ch2])
    total, changed = 0, []
    for rel in QUOTED_COUNTS:
        a, b = load(rel, old_dir), load(rel, new_dir)
        if a is None or b is None:
            continue
        c, ch = numeric_changes(a, b)
        total += c
        changed += [(f'{Path(rel).name} {p}', x, y) for p, x, y in ch]
    record('(e) page_check.json and analyse_check.json, every numeric value (counts quoted in S1 Appendix)', total,
           changed)
    return out


def write_reports(a, results, page, numbers, sources):
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    totals = dict.fromkeys(CATEGORIES, 0)
    for fr in results:
        for k, v in fr.counts.items():
            totals[k] += v
    old_man = load_manifest(Path(a.old) / 'reproduce' / manifest.NAME) or {}
    report_sha = sha256(Path(a.report).read_bytes()) if a.report else None

    def folder_sums(d):
        f = Path(d) / 'SHA256SUMS.txt'
        return sha256(f.read_bytes()) if f.is_file() else None
    unexpected = totals[UNEXPECTED]
    any_number_changed = any(v['changed'] for v in numbers.values())
    data = dict(
        compared=dict(old=str(a.old), new=str(a.new), old_reference=str(a.old_ref), new_reference=str(a.new_ref),
                      sources=[p.name for p in sources],
                      old_manifest_tree_sha256=old_man.get('s2_tree_sha256'),
                      old_manifest_sha256=sha256((Path(a.old) / 'reproduce' / manifest.NAME).read_bytes())
                      if (Path(a.old) / 'reproduce' / manifest.NAME).is_file() else None,
                      run_report=str(a.report) if a.report else None, run_report_sha256=report_sha,
                      old_reference_sha256sums=folder_sums(a.old_ref), new_reference_sha256sums=folder_sums(a.new_ref)),
        totals=totals, files_compared=len(results), unexpected=unexpected,
        files=[fr.as_dict() for fr in results],
        page_checks=[dict(check=c, passed=ok, detail=d) for c, ok, d in (page or {}).get('checks', [])],
        numbers_of_the_article=numbers, any_number_changed=any_number_changed)
    stem = report_stem(a)
    # the middle dot (an old text of E7) is written as an escape, in both reports
    (out / (stem + '.json')).write_text(json.dumps(data, indent=1, ensure_ascii=False).replace('\u00b7', '\\u00b7')
                                        + '\n', encoding='utf-8', newline='\n')
    L = []
    w = L.append
    w(f'# Outputs of the reproducibility package: {a.old_label} against {a.new_label}')
    w('')
    w(f'Result: {unexpected} unexpected difference{"s" if unexpected != 1 else ""}; '
      + ('no number of the article changed.' if not any_number_changed else 'NUMBERS OF THE ARTICLE CHANGED.'))
    w('')
    w('## What was compared')
    w('')
    c = data['compared']
    w(f'- Old ({a.old_label}): `{c["old"]}`; manifest SHA-256 {c["old_manifest_sha256"]}, tree digest '
      f'{c["old_manifest_tree_sha256"]}')
    w(f'- New ({a.new_label}): `{c["new"]}`')
    if c['run_report']:
        w(f'- Run report: `{c["run_report"]}`, SHA-256 {c["run_report_sha256"]}')
    w(f'- Old reference folder: `{c["old_reference"]}` (SHA256SUMS.txt {c["old_reference_sha256sums"]})')
    w(f'- New reference folder: `{c["new_reference"]}` (SHA256SUMS.txt {c["new_reference_sha256sums"]})')
    w(f'- Text sources searched for changed numbers: {", ".join(c["sources"])}')
    w(f'- Files compared: {len(results)}')
    w('')
    w('Totals: ' + '; '.join(f'{k}: {v}' for k, v in totals.items()) + '.')
    w('')
    w('## Files')
    w('')
    w('| File | ' + ' | '.join(CATEGORIES) + ' | First unexpected difference |')
    w('|---|' + '---|' * (len(CATEGORIES) + 1))
    for fr in results:
        w(f'| `{fr.path}` | ' + ' | '.join(str(fr.counts[k]) for k in CATEGORIES) + ' | '
          + (fr.first_unexpected or '').replace('|', '\\|') + ' |')
    w('')
    w('Counts are of differing values or lines ("unchanged" counts a file whose bytes are equal).')
    w('')
    w('## E1 software version, as found')
    w('')
    e1 = [(fr.path, p, o, n) for fr in results for cat, p, o, n in fr.items if cat == E1]
    if e1:
        w('| File | Place | Old | New |')
        w('|---|---|---|---|')
        for f, p, o, n in e1:
            cell = lambda v: short(v, 400).replace('|', '\\|').replace('\n', ' ')
            w(f'| `{f}` | {p} | {cell(o)} | {cell(n)} |')
    else:
        w('None.')
    w('')
    listed = len(VERSION_FIELDS) + len(REPORT_LINES)
    w(f'{len(e1)} of the {listed} listed places ({len(VERSION_FIELDS)} JSON values and {len(REPORT_LINES)} lines of '
      '`cluster_report.md`) changed as listed.' + (' Places of the list that did not change: '
                                                   + ', '.join(f'`{f}` {p}' for f, p in missing_e1(results)) + '.'
                                                   if missing_e1(results) else ''))
    w('')
    w('## E2 exact p-values and E3 the interval at n = 2, p = 0.9, alpha = 0.01')
    w('')
    for cat in (E2, E3):
        found = [(fr.path, p, o, n) for fr in results for c2, p, o, n in fr.items if c2 == cat]
        w(f'{cat}: ' + (f'{len(found)} differences.' if found else 'none (no output of the reproducibility package has such a value).'))
        for f, p, o, n in found[:50]:
            w(f'- `{f}` {p}: {short(o)} -> {short(n)}')
    w('')
    w('## E4 or E6 S1 File')
    w('')
    for chk in data['page_checks']:
        w(f'- {"passed" if chk["passed"] else "FAILED"}: {chk["check"]} ({chk["detail"]})')
    if not data['page_checks']:
        w('S1 File was not found in both folders.')
    page_cat = [c2 for fr in results for c2, p, o, n in fr.items if Path(fr.path).name == 'S1_File.html']
    w('')
    w('Category of S1 File: ' + (', '.join(page_cat) if page_cat else 'unchanged') + '.')
    w('')
    w('## E5 approved S2 definition change, as found')
    w('')
    e5 = [(fr.path, p, o, n) for fr in results for cat, p, o, n in fr.items if cat == E5]
    if e5:
        w('| File | Place | Old | New |')
        w('|---|---|---|---|')
        for f, p, o, n in e5:
            cell = lambda v: short(v, 400).replace('|', '\\|').replace('\n', ' ')
            w(f'| `{f}` | {p} | {cell(o)} | {cell(n)} |')
    else:
        w('None.')
    w('')
    per_file = {}
    for f, *_ in e5:
        per_file[f] = per_file.get(f, 0) + 1
    w('E5 differences per file: ' + ('; '.join(f'`{f}` {k}' for f, k in per_file.items()) if per_file else 'none') + '.')
    listed = [f'`{f}` {p}' for f, places in E5_JSON.items() for p in places
              if any(fr.path == f for fr in results)
              and not any(fr.path == f and c2 == E5 and in_places(q, [p]) for fr in results for c2, q, *_ in fr.items)]
    if listed:
        w('Listed JSON places that did not change: ' + ', '.join(listed) + '.')
    w('')
    w('## E7 approved text change, as found')
    w('')
    e7f = [(fr.path, p, o, n) for fr in results for cat, p, o, n in fr.items if cat == E7]
    for f, p, o, n in e7f:
        w(f'- `{f}` {p}: {o} -> {n}')
    if not e7f:
        w('None.')
    w('')
    w('## Additions')
    w('')
    adds = [fr.path for fr in results for c2, *_ in fr.items if c2 == ADDITION]
    w(('Expected additions (E5_ADDITIONS), present only in the new folder: ' + ', '.join(f'`{f}`' for f in adds) + '.')
      if adds else 'None.')
    w('')
    plat = [(fr.path, p, o, n) for fr in results for c2, p, o, n in fr.items if c2 == PLATFORM]
    if plat:
        w('## Within tolerance (platform)')
        w('')
        for f, p, o, n in plat:
            w(f'- `{f}` {p}: {o} -> {n}')
        w('')
    w('## Numbers of the article')
    w('')
    for label, v in numbers.items():
        w(f'- {label}: {v["compared"]:,} compared, {len(v["changed"])} changed.')
        for ch in v['changed'][:50]:
            w(f'  - {ch["place"]}: {short(ch["old"])} -> {short(ch["new"])}; in the text: '
              + (', '.join(ch['in_sources']) if ch['in_sources'] else 'not found'))
    w('')
    w('No number changed.' if not any_number_changed else 'Numbers changed: see the list above.')
    w('')
    if unexpected:
        w('## Unexpected differences')
        w('')
        for fr in results:
            for cat, p, o, n in fr.items:
                if cat == UNEXPECTED:
                    w(f'- `{fr.path}` {p}: old {short(o)}; new {short(n)}')
        w('')
    (out / (stem + '.md')).write_text('\n'.join(L).replace('\u00b7', 'U+00B7'), encoding='utf-8', newline='\n')
    return unexpected


def report_stem(a):
    return f'reference_diff_{a.old_label}_to_{a.new_label}'.replace(' ', '_').replace('/', '_')


def missing_e1(results):
    found = {(fr.path, p) for fr in results for c, p, *_ in fr.items if c == E1}
    want = list(VERSION_FIELDS) + [(REPORT, f'line {i}') for i, _, _ in REPORT_LINES]
    present = {fr.path for fr in results}
    return [(f, p) for f, p in want if f in present and (f, p) not in found]


def main(argv=None):
    ap = argparse.ArgumentParser(prog='python3 tools/reference_diff.py', description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--old', required=True, metavar='DIR300')
    ap.add_argument('--new', required=True, metavar='DIR310')
    ap.add_argument('--old-ref', required=True, metavar='REF300')
    ap.add_argument('--new-ref', required=True, metavar='REF310')
    ap.add_argument('--sources', required=True, metavar='SRC')
    ap.add_argument('--out', required=True, metavar='OUTDIR')
    ap.add_argument('--report', metavar='REPORT_JSON', help='report.json of the run that wrote DIR310')
    ap.add_argument('--old-label', default=OLD_VERSION, help='name of the old state in the report (default 3.0.0)')
    ap.add_argument('--new-label', default=NEW_VERSION, help='name of the new state in the report (default 3.1.0)')
    try:
        a = ap.parse_args(argv)
    except SystemExit as err:
        return 2 if err.code else 0
    try:
        results, page, numbers, sources = run(a)
    except SystemExit as err:
        print(f'reference_diff.py: {err}', file=sys.stderr)
        return 2
    unexpected = write_reports(a, results, page, numbers, sources)
    print(f'{len(results)} files compared; unexpected differences: {unexpected}; report: '
          f'{Path(a.out) / (report_stem(a) + ".md")}')
    return 1 if unexpected else 0


if __name__ == '__main__':
    sys.dont_write_bytecode = True
    sys.exit(main())
