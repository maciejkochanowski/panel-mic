"""The expected-outputs manifest (reproduce/expected_manifest.json): load, check and build.

The manifest records, for every file of the analysis tree of the reproducibility package, its SHA-256 and size; for every output
the rerun compares, how it is compared and which table, figure or number source it belongs to; for S1 to S7
Table and S1 File, which are not stored in the reproducibility package, the content of the submitted files; and the checksums of
the files that are fetched (the three raw CRyPTIC files and the eight large outputs of the clustered-sampling
study). It is written by this module from the files themselves, never by hand:

    python3 -m reproduce.manifest --reference-dir DIR [--cluster-originals DIR] [--check-against MANIFEST.txt]

run from the folder paper/, where DIR holds the submitted S1_Table.xlsx to S7_Table.xlsx and S1_File.html.

Standard library only.
"""
import argparse
import gzip
import hashlib
import json
import re
import sys
from pathlib import Path, PureWindowsPath

from . import compare, steps

SCHEMA = 1
NAME = 'expected_manifest.json'
ROOT_FILES = ['LICENSE', 'requirements_analysis.txt', 'requirements_cluster.txt', 'requirements_page.txt', steps.WHEEL,
              steps.SDIST]
TREE_DIRS = ['data', 'work']
REFERENCE_FILES = ['S1_Table.xlsx', 'S2_Table.xlsx', 'S3_Table.xlsx', 'S4_Table.xlsx', 'S5_Table.xlsx', 'S6_Table.xlsx',
                   'S7_Table.xlsx', 'S1_File.html']
# How a kind of file is compared with its reference (reproduce/compare.py).
COMPARE = {'html': 'bytes (SHA-256 of the submitted file)',
           'xlsx': 'content of every workbook member, time of writing left out, and every cell against the submitted workbook'}
# Files a run leaves in the tree; a tree that holds any of them is not the tree as shipped.
NOT_PRISTINE = [re.compile(p) for p in (r'(^|/)__pycache__/', r'\.pyc$', r'^data/cryptic/', r'^data/spain_pdf/',
                                        r'^data/narms_clean\.parquet$', r'^data/narms_combo_audit\.csv$',
                                        r'^data/narms_benchmark\.csv$', r'^work/hp/fig/.', r'^work/hp/supp/.',
                                        r'^work/hp/out/cluster_(equal|monotonicity)\.csv$',
                                        r'^work/hp/out/cluster_\w+\.csv\.gz$')]


def s2_root():
    """The folder paper/: the folder that holds reproduce.py and the package reproduce/."""
    return Path(__file__).resolve().parent.parent


def manifest_path(root=None):
    return (root or s2_root()) / 'reproduce' / NAME


def load(root=None):
    with open(manifest_path(root), encoding='utf-8') as fh:
        m = json.load(fh)
    if m.get('schema') != SCHEMA:
        raise ValueError(f'{NAME}: schema {m.get("schema")!r}, expected {SCHEMA}')
    return m


def tree_files(root):
    """Relative paths (with /) of the files of the analysis tree found under root, sorted."""
    root = Path(root)
    found = [n for n in ROOT_FILES if (root / n).is_file()]
    for d in TREE_DIRS:
        base = root / d
        if base.is_dir():
            found += [p.relative_to(root).as_posix() for p in base.rglob('*') if p.is_file()]
    return sorted(found)


def tree_digest(tree):
    """One SHA-256 for a tree section of the manifest (path, SHA-256 and size of every file, sorted by path)."""
    lines = ''.join(f'{v["sha256"]}  {v["bytes"]}  {k}\n' for k, v in sorted(tree.items()))
    return hashlib.sha256(lines.encode('utf-8')).hexdigest()


def verify_tree(root, manifest):
    """Compare the analysis tree under root with the manifest. Returns a list of (path, problem)."""
    problems = []
    root = Path(root)
    for rel, exp in manifest['s2_tree'].items():
        p = root / rel
        if not p.is_file():
            problems.append((rel, 'missing'))
            continue
        size = p.stat().st_size
        if size != exp['bytes']:
            problems.append((rel, f'{size} bytes, expected {exp["bytes"]}'))
            continue
        got = compare.sha256_file(p)
        if got != exp['sha256']:
            problems.append((rel, f'SHA-256 {got}, expected {exp["sha256"]}'))
    return problems


def with_lf(data):
    """The bytes with every CRLF pair written as LF."""
    return data.replace(b'\r\n', b'\n')


def line_ends_converted(root, manifest, paths):
    """Of the given files of the analysis tree, those that hold the recorded content with CRLF line ends where the
    recorded file has LF: with LF put back, the size and the SHA-256 are the recorded ones. Git on Windows writes
    text files this way at checkout when core.autocrlf is on. Any other change of a file is not covered: it stays
    a problem of verify_tree. Returns the sorted list of these paths."""
    found = []
    root = Path(root)
    for rel in paths:
        exp, p = manifest['s2_tree'].get(rel), root / rel
        if exp is None or not p.is_file() or p.stat().st_size <= exp['bytes']:
            continue
        data = with_lf(compare.read_bytes(p))
        if len(data) == exp['bytes'] and compare.sha256_bytes(data) == exp['sha256']:
            found.append(rel)
    return sorted(found)


# ---------------------------------------------------------------- build
def _entry(path):
    return dict(sha256=compare.sha256_file(path), bytes=Path(path).stat().st_size)


def _external_from_readme(text):
    """The raw CRyPTIC files as the S2 README gives them: address, size and SHA-256."""
    out = {}
    pat = re.compile(r'`(?P<name>[\w.\-]+)` \((?P<url>https://ftp\.ebi\.ac\.uk/\S+?); (?P<bytes>[\d,]+) bytes; '
                     r'SHA-256 (?P<sha>[0-9a-f]{64})\)')
    for m in pat.finditer(text):
        out[m['name']] = dict(url=m['url'], sha256=m['sha'], bytes=int(m['bytes'].replace(',', '')),
                              path='data/cryptic/' + m['name'])
    return out


def _excluded_from_readme(text):
    """The eight outputs of the clustered-sampling study that are not included, as the S2 README lists them."""
    out = {}
    pat = re.compile(r'^\| `(?P<name>cluster_[\w.]+)` \| (?P<bytes>[\d,]+) \| (?P<sha>[0-9a-f]{64}) \| (?P<by>.+?) \|\s*$',
                     re.M)
    for m in pat.finditer(text):
        out[m['name']] = dict(sha256=m['sha'], bytes=int(m['bytes'].replace(',', '')), written_by=m['by'])
    return out


def _uncompressed(path):
    h = hashlib.sha256()
    size = 0
    opener = gzip.open if str(path).endswith('.gz') else open
    with opener(path, 'rb') as fh:
        for block in iter(lambda: fh.read(1 << 20), b''):
            h.update(block)
            size += len(block)
    return h.hexdigest(), size


def _recorded_hashes(path):
    """Every (SHA-256, file name) pair found in a checksum list such as MANIFEST.txt or SHA256SUMS.txt."""
    out = {}
    for line in Path(path).read_text(encoding='utf-8').splitlines():
        m = re.search(r'\b([0-9a-f]{64})\b', line)
        if not m:
            continue
        for word in line.replace('*', ' ').split():
            if '.' in word and not re.fullmatch(r'[0-9a-f]{64}', word):
                # the file name after the last / or \ (a list written on Windows may be read on Linux)
                out.setdefault(PureWindowsPath(word).name, set()).add(m.group(1))
    return out


def build(root, reference_dir, cluster_originals=None, check_against=None):
    """Build the manifest from the tree as shipped (root), the five submitted reference files and, when given,
    the eight original outputs of the clustered-sampling study."""
    root = Path(root)
    files = tree_files(root)
    dirty = [f for f in files if any(p.search(f) for p in NOT_PRISTINE)]
    if dirty:
        raise SystemExit('the tree is not as shipped; remove these files first:\n  ' + '\n  '.join(dirty))
    tree = {f: _entry(root / f) for f in files}

    compared = {}
    by_source = {}
    for step in steps.all_steps():
        for out in step.writes:
            if out.path in compared or out.path in steps.EXCLUDED_PATHS:
                continue
            rec = dict(kind=out.kind, compare=COMPARE.get(out.kind, 'bytes, then values'), step=step.id,
                       source=out.sources)
            if out.path in tree:
                rec.update(sha256=tree[out.path]['sha256'], bytes=tree[out.path]['bytes'], reference='the reproducibility package')
            compared[out.path] = rec
            for s in out.sources:
                by_source.setdefault(s, []).append(out.path)

    reference_dir = Path(reference_dir)
    recorded = _recorded_hashes(check_against) if check_against else None
    workbooks = {}
    for name in REFERENCE_FILES:
        p = reference_dir / name
        if not p.is_file():
            raise SystemExit(f'reference file missing: {name}')
        rec = _entry(p)
        if recorded is not None and rec['sha256'] not in recorded.get(name, ()):
            raise SystemExit(f'{name}: SHA-256 {rec["sha256"]} is not the one recorded in {Path(check_against).name}')
        path = steps.SUPP + name
        compared[path].update(sha256=rec['sha256'], bytes=rec['bytes'], reference='submitted file ' + name)
        if name.endswith('.xlsx'):
            workbooks[path] = dict(reference_file=name, **rec, **compare.xlsx_digest(p.read_bytes()))
    missing = [p for p, r in compared.items() if 'sha256' not in r]
    if missing:
        raise SystemExit('compared outputs without a reference: ' + ', '.join(missing))

    readme = (root / 'README.md').read_text(encoding='utf-8')
    external = _external_from_readme(readme)
    excluded = _excluded_from_readme(readme)
    if sorted(external) != sorted(Path(p).name for p in steps.RAW_CRYPTIC + [steps.CRYPTIC_METHODS]):
        raise SystemExit(f'README.md: the three raw CRyPTIC files were not found as expected ({sorted(external)})')
    if sorted(excluded) != sorted(steps.EXCLUDED_CLUSTER):
        raise SystemExit(f'README.md: the table of the eight outputs not included was not found as expected ({sorted(excluded)})')
    if cluster_originals:
        for name, rec in excluded.items():
            p = Path(cluster_originals) / name
            got = _entry(p)
            if (got['sha256'], got['bytes']) != (rec['sha256'], rec['bytes']):
                raise SystemExit(f'{p}: SHA-256 or size differs from the README')
            rec['sha256_uncompressed'], rec['bytes_uncompressed'] = _uncompressed(p)

    return dict(
        schema=SCHEMA,
        written_by='python3 -m reproduce.manifest',
        tolerance_relative=compare.TOL_REL,
        s2_tree_sha256=tree_digest(tree),
        s2_tree=tree,
        files=dict(sorted(compared.items())),
        outputs_by_source=by_source,
        workbooks=workbooks,
        external=external,
        excluded_cluster=excluded,
    )


def write(manifest, path):
    text = json.dumps(manifest, indent=1, ensure_ascii=False) + '\n'
    with open(path, 'w', encoding='utf-8', newline='\n') as fh:
        fh.write(text)
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def main(argv=None):
    ap = argparse.ArgumentParser(prog='python3 -m reproduce.manifest', description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--s2', default=str(s2_root()), help='the folder paper/ as shipped (default: this folder)')
    ap.add_argument('--reference-dir', required=True, help='folder with the submitted S1 to S7 Table and S1 File')
    ap.add_argument('--cluster-originals', help='folder with the eight original outputs of the clustered-sampling '
                                                'study; adds the checksums of their decompressed content')
    ap.add_argument('--check-against', help='checksum list (MANIFEST.txt or SHA256SUMS.txt) in which the five '
                                            'reference files must be recorded with the same SHA-256')
    ap.add_argument('--out', help='where to write the manifest (default: reproduce/expected_manifest.json)')
    ap.add_argument('--check', action='store_true', help='do not write; report whether the existing manifest is up to date')
    a = ap.parse_args(argv)
    m = build(a.s2, a.reference_dir, a.cluster_originals, a.check_against)
    out = Path(a.out) if a.out else manifest_path(Path(a.s2))
    if a.check:
        same = out.is_file() and json.loads(out.read_text(encoding='utf-8')) == m
        print('manifest is up to date' if same else 'manifest differs from the files')
        return 0 if same else 1
    digest = write(m, out)
    print(f'{out.name}: {len(m["s2_tree"])} files of the analysis tree, {len(m["files"])} compared outputs, '
          f'SHA-256 {digest}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
