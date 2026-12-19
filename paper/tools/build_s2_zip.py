#!/usr/bin/env python3
# Author: Maciej Kochanowski. Licence: MIT.
"""Rebuild S2_File.zip from the previous archive and this folder.

    python3 tools/build_s2_zip.py --old PREVIOUS/S2_File.zip --out NEW/S2_File.zip

Every entry of the previous archive is copied as it is stored there: the local
header, the compressed bytes and the record of the central directory are taken
over unchanged (names, dates, attributes, CRC and order stay the same; only the
position of the entry in the file is updated). There are two exceptions, both
closed lists below. The entries in REPLACED (README.md and the files that changed
with the move to Panel-MIC 3.1.0 and with the definition of unclear readings of
the CRyPTIC sensitivity analysis S2) are replaced at their position by the file of
this folder; they keep their attributes and get the time NEW_ENTRY_TIME. The
entries in REMOVED (the Panel-MIC 3.0.0 wheel and source archive) are left out.
The files that are new in the reproducibility package are appended after the old entries in sorted
order.

Which files are new is decided by the rule in ARCHIVE_RULE below, not by a list
of names. Files that belong to the repository only (REPOSITORY_ONLY) and files
that a run leaves behind (LEFT_BY_RUNS) are never packed. A file that fits none
of the three rules stops the build, so nothing is packed or left out silently.

The build also stops when a file of this folder differs from the bytes stored
for it in the previous archive and is not in REPLACED, when an old entry is
missing from this folder and is not in REMOVED, and when an entry of REMOVED is
still in this folder; the files are listed.

The same inputs give the same archive: new entries carry one fixed time
(NEW_ENTRY_TIME, or --timestamp), fixed attributes and are compressed with
zlib level 6. Before anything is written the tool checks that the zlib of this
Python reproduces the compressed bytes of the old entries; when it does, the
new entries are compressed exactly as the previous archive was.

After writing, the new archive is checked: old entries unchanged except those in
REPLACED (record of the central directory, local header and compressed bytes),
the entries in REMOVED absent, order and number of
entries, python3 -m zipfile -t, unzip -t, the tree recorded in
reproduce/expected_manifest.json, and an extraction that is compared file by
file with this folder. The archive gets its final name only when every check
has passed. NEW/S2_File.zip.sha256 is written next to it.

This tool belongs to the repository and is not part of the reproducibility package.
Standard library only. Exit status: 0 built and checked, 1 refused or a check
failed, 2 wrong call.
"""
import argparse
import fnmatch
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

PREFIX = 'S2_File/'                       # every entry name starts with this folder

# The archive this tool starts from (the S2_File.zip of the submission folder of 9 December 2026).
OLD_SHA256 = 'cd40363a9a26a88fc47f9b9f6b0bcc5529f5df55a3971df486624961c09c6034'

# Old entries whose content is taken from this folder instead of the previous archive: README.md and every
# old entry whose bytes changed with the move to Panel-MIC 3.1.0 (code, and the stored outputs that record the
# Panel-MIC version) or with the definition of unclear readings of the CRyPTIC sensitivity analysis S2 (low-quality
# readings at U or above U; code, and the stored outputs that follow it). A closed list.
REPLACED = (
    'README.md',
    'work/rule.py',
    'work/hp/build_page.py',
    'work/hp/cluster_exact.py',
    'work/hp/cluster_grid.py',
    'work/hp/cluster_gates.py',
    'work/hp/cluster_report.py',
    'work/hp/cryptic_analysis3.py',
    'work/hp/check_numbers.py',
    'work/hp/cryptic_analysis.py',
    'work/hp/worked_examples.py',
    'work/hp/make_supp.py',
    'work/hp/out/analyse_check.json',
    'work/hp/out/page_check.json',
    'work/hp/out/panel_mic_check.json',
    'work/hp/out/results.json',
    'work/hp/out/cryptic_analysis3.json',
    'work/hp/out/fig_rule_schematic_facts.json',
    'work/hp/out/cluster_check_r4b.json',
    'work/hp/out/cluster_gates.json',
    'work/hp/out/cluster_report.md',
    'work/hp/out/cryptic_audit.csv',
    'work/hp/out/cryptic_info.csv',
    'work/hp/out/cryptic_prior.csv',
    'work/hp/out/cryptic_results.json',
    'work/hp/out/prelim.json',
    'work/hp/out/worked_examples.json',
    'work/hp/out/figures_plos_facts.json',
)

# Old entries that are left out of the new archive (Panel-MIC 3.0.0, replaced by 3.1.0). A closed list.
REMOVED = (
    'panel_mic-3.0.0-py3-none-any.whl',
    'panel_mic-3.0.0.tar.gz',
)

# Files of this folder that are new in the reproducibility package.
ARCHIVE_RULE = (
    'panel_mic-3.1.0-py3-none-any.whl',
    'panel_mic-3.1.0.tar.gz',
    'reproduce.py',
    'reproduce/**',
    'tests/**',
    'requirements_analysis.lock.txt',
    'requirements_cluster.lock.txt',
    'requirements_page.txt',
    'requirements_page.lock.txt',
    'Dockerfile',
    '.dockerignore',
    'work/hp/cryptic_unclear_definitions.py',
    'work/hp/out/cryptic_unclear_definitions.json',
    'work/hp/out/cryptic_unclear_definitions.csv',
)

# Files that exist for the repository only.
REPOSITORY_ONLY = (
    '.git/**',
    '.github/**',
    'tools/**',
    'CITATION.cff',
    '.gitignore',
    '.gitattributes',
    'S2_File.zip',
    'S2_File.zip.sha256',
)

# What runs, tests, editors and operating systems leave behind, and inputs a user may have put
# into the folder (the same items as in .gitignore).
LEFT_BY_RUNS = (
    '**/__pycache__/**',
    '**/*.pyc',
    '**/*.pyo',
    '**/.pytest_cache/**',
    '**/.mypy_cache/**',
    '**/.ruff_cache/**',
    'reproduce_report/**',
    'reproduce_report_*/**',
    'reports/**',
    'workdir/**',
    'scratch/**',
    '_work/**',
    'cluster_store/**',
    'cluster_assets/**',
    'dist/**',
    '.venv/**',
    'venv/**',
    'venv-*/**',
    '.venv-*/**',
    'data/cryptic/**',
    'cryptic_raw/**',
    'data/spain_pdf/**',
    'data/narms_clean.parquet',
    'data/narms_combo_audit.csv',
    'data/narms_benchmark.csv',
    'work/hp/out/cluster_equal.csv',
    'work/hp/out/cluster_narms.csv.gz',
    'work/hp/out/cluster_pmfchecks.csv.gz',
    'work/hp/out/cluster_monotonicity.csv',
    'work/hp/out/cluster_remedy.csv.gz',
    'work/hp/out/cluster_offgrid.csv.gz',
    'work/hp/out/cluster_thresholds.csv.gz',
    'work/hp/out/cluster_remedy2.csv.gz',
    'work/hp/supp/**',
    'work/hp/fig/**',
    '.idea/**',
    '.vscode/**',
    '**/*.swp',
    '**/*.swo',
    '**/*~',
    '**/.DS_Store',
    '**/Thumbs.db',
    '**/desktop.ini',
)

# Time written into the replaced entries and into every new entry (local time fields of the ZIP format,
# seconds must be even): the date of the final build. One constant, so that two builds of the same files
# are the same bytes.
NEW_ENTRY_TIME = (2026, 12, 11, 12, 0, 0)

# Conventions of the previous archive, used for the new entries.
MADE_BY_FILE = (20, 3)                    # version 2.0, system 3 (Unix)
MADE_BY_DIR = (30, 3)
NEEDED_FILE = 20
NEEDED_DIR = 10
ATTR_FILE = 0o100644 << 16                # regular file, rw-r--r--
ATTR_DIR = (0o40755 << 16) | 0x10         # folder, rwxr-xr-x, with the MS-DOS folder bit
DEFLATE_LEVEL = 6

SIG_LOCAL = b'PK\x03\x04'
SIG_CENTRAL = b'PK\x01\x02'
SIG_END = b'PK\x05\x06'
FMT_LOCAL = '<4s5H3L2H'                   # 30 bytes
FMT_CENTRAL = '<4s4B4H3L5H2L'             # 46 bytes
FMT_END = '<4s4H2LH'                      # 22 bytes


class Refused(Exception):
    """The build cannot go on; the message says why."""


# ------------------------------------------------------------------ reading the previous archive
class Entry:
    """One entry of an archive: the record of the central directory and where its bytes are."""
    __slots__ = ('name', 'made_ver', 'made_sys', 'needed', 'flags', 'method', 'mtime', 'mdate', 'crc',
                 'csize', 'usize', 'disk', 'iattr', 'eattr', 'offset', 'central_raw', 'local_raw', 'data')

    @property
    def is_dir(self):
        return self.name.endswith('/')

    @property
    def rel(self):
        return self.name[len(PREFIX):]

    def content(self):
        if self.method == 0:
            raw = self.data
        elif self.method == 8:
            try:
                raw = zlib.decompress(self.data, -15)
            except zlib.error as err:
                raise Refused(f'{self.name}: the compressed bytes cannot be read ({err})')
        else:
            raise Refused(f'{self.name}: compression method {self.method} is not handled')
        if len(raw) != self.usize or (zlib.crc32(raw) & 0xFFFFFFFF) != self.crc:
            raise Refused(f'{self.name}: stored size or CRC does not match the content')
        return raw


def read_archive(blob, label):
    """Parse an archive by hand. Returns (entries in the order of the central directory, archive comment)."""
    end = blob.rfind(SIG_END)
    if end < 0 or end + 22 > len(blob):
        raise Refused(f'{label}: no end record, not a ZIP archive')
    _, disk, cd_disk, n_here, n_all, cd_size, cd_off, comment_len = struct.unpack(FMT_END, blob[end:end + 22])
    if disk or cd_disk or n_here != n_all:
        raise Refused(f'{label}: archive in several parts is not handled')
    if n_all == 0xFFFF or cd_size == 0xFFFFFFFF or cd_off == 0xFFFFFFFF:
        raise Refused(f'{label}: ZIP64 archive is not handled')
    if end + 22 + comment_len != len(blob) or cd_off + cd_size != end:
        raise Refused(f'{label}: unexpected bytes around the central directory')
    comment = blob[end + 22:]
    entries, pos = [], cd_off
    for _ in range(n_all):
        fixed = blob[pos:pos + 46]
        if len(fixed) != 46 or fixed[:4] != SIG_CENTRAL:
            raise Refused(f'{label}: damaged central directory at byte {pos}')
        e = Entry()
        (_, e.made_ver, e.made_sys, needed_lo, needed_hi, e.flags, e.method, e.mtime, e.mdate, e.crc, e.csize,
         e.usize, name_len, extra_len, com_len, e.disk, e.iattr, e.eattr, e.offset) = struct.unpack(FMT_CENTRAL, fixed)
        e.needed = needed_lo | (needed_hi << 8)
        total = 46 + name_len + extra_len + com_len
        e.central_raw = blob[pos:pos + total]
        raw_name = blob[pos + 46:pos + 46 + name_len]
        try:
            e.name = raw_name.decode('ascii')
        except UnicodeDecodeError:
            raise Refused(f'{label}: entry name with characters outside ASCII: {raw_name!r}')
        if e.flags & 0x0001 or e.flags & 0x0008:
            raise Refused(f'{label}: {e.name}: encrypted entries and data descriptors are not handled')
        if 0xFFFFFFFF in (e.csize, e.usize, e.offset):
            raise Refused(f'{label}: {e.name}: ZIP64 entry is not handled')
        head = blob[e.offset:e.offset + 30]
        if len(head) != 30 or head[:4] != SIG_LOCAL:
            raise Refused(f'{label}: {e.name}: no local header at byte {e.offset}')
        (_, l_needed, l_flags, l_method, l_mtime, l_mdate, l_crc, l_csize, l_usize, l_name_len,
         l_extra_len) = struct.unpack(FMT_LOCAL, head)
        l_name = blob[e.offset + 30:e.offset + 30 + l_name_len]
        if (l_needed, l_flags, l_method, l_mtime, l_mdate, l_crc, l_csize, l_usize, l_name) != \
                (e.needed, e.flags, e.method, e.mtime, e.mdate, e.crc, e.csize, e.usize, raw_name):
            raise Refused(f'{label}: {e.name}: local header and central directory disagree')
        start = e.offset + 30 + l_name_len + l_extra_len
        e.data = blob[start:start + e.csize]
        if len(e.data) != e.csize:
            raise Refused(f'{label}: {e.name}: entry runs past the end of the file')
        e.local_raw = blob[e.offset:start + e.csize]
        entries.append(e)
        pos += total
    if pos != end:
        raise Refused(f'{label}: the central directory has another length than recorded')
    names = [e.name for e in entries]
    if len(set(names)) != len(names):
        raise Refused(f'{label}: an entry name occurs twice')
    for n in names:
        if not n.startswith(PREFIX) or '\\' in n or '/../' in '/' + n or n.startswith('/'):
            raise Refused(f'{label}: unexpected entry name {n!r} (every name must start with {PREFIX})')
    return entries, comment


# ------------------------------------------------------------------ the folder
def matches(rel, patterns):
    """Path rules, matched part by part (a * never crosses a /):
    'a/b' the file a/b; 'a/**' everything below the folder a; '**/n' a file named n at any depth;
    '**/n/**' everything below a folder named n at any depth."""
    parts = rel.split('/')
    for pat in patterns:
        if pat.startswith('**/') and pat.endswith('/**'):
            if any(fnmatch.fnmatchcase(p, pat[3:-3]) for p in parts[:-1]):
                return True
        elif pat.endswith('/**'):
            base = pat[:-3].split('/')
            if len(parts) > len(base) and all(fnmatch.fnmatchcase(p, b) for p, b in zip(parts, base)):
                return True
        elif pat.startswith('**/'):
            if fnmatch.fnmatchcase(parts[-1], pat[3:]):
                return True
        else:
            want = pat.split('/')
            if len(parts) == len(want) and all(fnmatch.fnmatchcase(p, w) for p, w in zip(parts, want)):
                return True
    return False


def scan_tree(tree):
    """Relative POSIX paths of every file below the folder; links are refused."""
    files, links = [], []
    for base, dirs, names in os.walk(tree):
        dirs.sort()
        for d in list(dirs):
            if os.path.islink(os.path.join(base, d)):
                links.append(os.path.relpath(os.path.join(base, d), tree).replace(os.sep, '/'))
                dirs.remove(d)
        for n in sorted(names):
            full = os.path.join(base, n)
            rel = os.path.relpath(full, tree).replace(os.sep, '/')
            if os.path.islink(full) or not os.path.isfile(full):
                links.append(rel)
            else:
                files.append(rel)
    return sorted(files), sorted(links)


def classify(files, old_files):
    """Sort the files of the folder into: old entries, new entries, repository only, left by runs, unknown."""
    groups = dict(old=[], new=[], repository=[], left=[], unknown=[])
    for rel in files:
        if matches(rel, LEFT_BY_RUNS):
            groups['left'].append(rel)
        elif rel in old_files:
            groups['old'].append(rel)
        elif matches(rel, REPOSITORY_ONLY):
            groups['repository'].append(rel)
        elif matches(rel, ARCHIVE_RULE):
            groups['new'].append(rel)
        else:
            groups['unknown'].append(rel)
    return groups


# ------------------------------------------------------------------ writing
def dos_time(t):
    y, mo, d, h, mi, s = t
    if not (1980 <= y <= 2107 and 1 <= mo <= 12 and 1 <= d <= 31 and 0 <= h < 24 and 0 <= mi < 60 and 0 <= s < 60):
        raise Refused(f'time {t} cannot be stored in a ZIP archive')
    if s % 2:
        raise Refused(f'time {t}: the ZIP format stores even seconds only')
    return (h << 11) | (mi << 5) | (s // 2), ((y - 1980) << 9) | (mo << 5) | d


def deflate(raw):
    c = zlib.compressobj(DEFLATE_LEVEL, zlib.DEFLATED, -15)
    return c.compress(raw) + c.flush()


def make_entry(name, raw, when, like=None):
    """A new entry. `like` is the old entry it replaces (its attributes are kept); None for an added entry."""
    e = Entry()
    e.name = name
    e.mtime, e.mdate = dos_time(when)
    e.flags, e.disk = 0, 0
    if name.endswith('/'):
        (e.made_ver, e.made_sys), e.needed, e.method, e.eattr, e.iattr = MADE_BY_DIR, NEEDED_DIR, 0, ATTR_DIR, 0
        e.data, e.crc, e.csize, e.usize = b'', 0, 0, 0
    else:
        if like is None:
            (e.made_ver, e.made_sys), e.needed, e.eattr, e.iattr = MADE_BY_FILE, NEEDED_FILE, ATTR_FILE, 0
        else:
            e.made_ver, e.made_sys, e.needed, e.eattr, e.iattr = like.made_ver, like.made_sys, like.needed, like.eattr, like.iattr
        e.method = 8
        e.data = deflate(raw)
        e.crc, e.csize, e.usize = zlib.crc32(raw) & 0xFFFFFFFF, len(e.data), len(raw)
    bname = name.encode('ascii')
    e.local_raw = struct.pack(FMT_LOCAL, SIG_LOCAL, e.needed, e.flags, e.method, e.mtime, e.mdate, e.crc, e.csize,
                              e.usize, len(bname), 0) + bname + e.data
    e.central_raw = struct.pack(FMT_CENTRAL, SIG_CENTRAL, e.made_ver, e.made_sys, e.needed & 0xFF, e.needed >> 8,
                                e.flags, e.method, e.mtime, e.mdate, e.crc, e.csize, e.usize, len(bname), 0, 0,
                                e.disk, e.iattr, e.eattr, 0) + bname
    return e


def assemble(entries, comment):
    """Bytes of an archive that holds the entries in this order."""
    body, central, pos = [], [], 0
    for e in entries:
        body.append(e.local_raw)
        central.append(e.central_raw[:42] + struct.pack('<L', pos) + e.central_raw[46:])
        pos += len(e.local_raw)
    cd = b''.join(central)
    if len(entries) >= 0xFFFF or pos >= 0xFFFFFFFF or len(cd) >= 0xFFFFFFFF:
        raise Refused('the archive would need the ZIP64 format, which this tool does not write')
    tail = struct.pack(FMT_END, SIG_END, 0, 0, len(entries), len(entries), len(cd), pos, len(comment)) + comment
    return b''.join(body) + cd + tail


# ------------------------------------------------------------------ plan
def plan(old_blob, tree, when, say):
    """Decide the content of the new archive. Returns (entries, comment, summary dict)."""
    old, comment = read_archive(old_blob, 'previous archive')
    old_by_rel = {e.rel: e for e in old}
    old_files = {e.rel for e in old if not e.is_dir}
    files, links = scan_tree(tree)
    never = LEFT_BY_RUNS + REPOSITORY_ONLY
    links = [x for x in links if not matches(x, never) and not matches(x + '/x', never)]
    if links:
        raise Refused('links and special files are not packed; remove them from the folder:\n  ' + '\n  '.join(links))
    g = classify(files, old_files)
    for rel in g['new'] + g['old']:
        try:
            rel.encode('ascii')
        except UnicodeEncodeError:
            raise Refused(f'file name with characters outside ASCII: {rel!r}')

    # zlib of this Python against the compressed bytes of the previous archive
    deflated = [e for e in old if e.method == 8]
    same = sum(1 for e in deflated if deflate(e.content()) == e.data)
    say(f'zlib {zlib.ZLIB_RUNTIME_VERSION}, level {DEFLATE_LEVEL}: reproduces the compressed bytes of {same} of '
        f'{len(deflated)} old entries')

    # every old file must be in the folder with the archived bytes (REPLACED excepted), or be in REMOVED and
    # absent from the folder
    missing, changed, replaced, still_there = [], [], {}, []
    unknown_removed = [rel for rel in REMOVED if rel not in old_files]
    if unknown_removed:
        raise Refused('entries of REMOVED that are not files of the previous archive: ' + ', '.join(unknown_removed))
    for e in old:
        if e.is_dir:
            if (tree / e.rel).is_file():
                changed.append(f'{e.rel} is a folder in the archive and a file in the folder')
            continue
        p = tree / e.rel
        if e.rel in REMOVED:
            if p.exists():
                still_there.append(e.rel)
            continue
        if e.rel in g['left']:
            raise Refused(f'{e.rel} is an entry of the previous archive and also matches a rule for files left by runs')
        if not p.is_file():
            missing.append(e.rel)
            continue
        disk = p.read_bytes()
        if disk == e.content():
            continue
        if e.rel in REPLACED:
            replaced[e.rel] = disk
        else:
            changed.append(f'{e.rel}: {len(disk):,} bytes, SHA-256 {hashlib.sha256(disk).hexdigest()} in the folder; '
                           f'{e.usize:,} bytes, SHA-256 {hashlib.sha256(e.content()).hexdigest()} in the archive')
    problems = []
    if still_there:
        problems.append('entries of REMOVED that are still in the folder:\n  ' + '\n  '.join(still_there))
    if missing:
        problems.append('files of the previous archive that are missing in the folder and not in REMOVED:\n  '
                        + '\n  '.join(missing))
    if changed:
        problems.append('files that differ from the bytes stored in the previous archive:\n  ' + '\n  '.join(changed))
    if g['unknown']:
        problems.append('files that fit no rule (ARCHIVE_RULE, REPOSITORY_ONLY, LEFT_BY_RUNS); remove them or '
                        'extend a rule in tools/build_s2_zip.py:\n  ' + '\n  '.join(g['unknown']))
    if problems:
        raise Refused('\n'.join(problems))

    entries = []
    for e in old:
        if e.rel in REMOVED:
            continue
        if e.rel in replaced:
            entries.append(make_entry(e.name, replaced[e.rel], when, like=e))
        else:
            entries.append(e)
    known_dirs = {e.name for e in old if e.is_dir}
    added = {}
    for rel in g['new']:
        parts = rel.split('/')
        for i in range(1, len(parts)):
            d = PREFIX + '/'.join(parts[:i]) + '/'
            if d not in known_dirs:
                added[d] = None
        added[PREFIX + rel] = (tree / rel).read_bytes()
    for name in sorted(added):
        entries.append(make_entry(name, added[name] or b'', when))
    summary = dict(old=old, comment=comment, groups=g, replaced=sorted(replaced), added=sorted(added),
                   removed=[e.rel for e in old if e.rel in REMOVED],
                   zlib_same=same, zlib_all=len(deflated), old_by_rel=old_by_rel)
    return entries, comment, summary


# ------------------------------------------------------------------ checks of the written archive
def run_tool(argv):
    try:
        r = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace')
    except OSError as err:
        return None, str(err)
    return r.returncode, r.stdout.strip()


def check_archive(path, old_blob, tree, summary, say, need_unzip=True):
    """All checks of a written archive. Returns the list of failures (empty when every check passed)."""
    failures = []

    def check(ok, text, detail=''):
        say(f'  {"ok    " if ok else "FAILED"}  {text}' + (f': {detail}' if detail and not ok else ''))
        if not ok:
            failures.append(text + (f': {detail}' if detail else ''))

    blob = Path(path).read_bytes()
    try:
        new, comment = read_archive(blob, 'new archive')
    except Refused as err:
        check(False, 'the new archive can be parsed', str(err))
        return failures
    old, old_comment = summary['old'], summary['comment']
    new_by_name = {e.name: e for e in new}

    # 1. old entries unchanged, except REPLACED; REMOVED absent
    removed = set(summary['removed'])
    gone = [e.name for e in old if e.rel in removed and e.name in new_by_name]
    check(not gone, f'the {len(removed)} entries of REMOVED are not in the new archive', '; '.join(gone))
    old = [e for e in old if e.rel not in removed]
    bad = []
    for e in old:
        n = new_by_name.get(e.name)
        if n is None:
            bad.append(f'{e.name} missing')
        elif e.rel in summary['replaced']:
            continue
        elif (n.central_raw[:42] + n.central_raw[46:] != e.central_raw[:42] + e.central_raw[46:]
              or n.local_raw != e.local_raw or n.crc != e.crc or n.data != e.data):
            bad.append(f'{e.name} changed')
    kept = len(old) - len(summary['replaced'])
    check(not bad, f'{kept} old entries have the same record, local header, CRC and compressed bytes as before', '; '.join(bad))

    # 2. order, number, names
    names = [e.name for e in new]
    check(names[:len(old)] == [e.name for e in old], 'the old entries keep their order')
    tail = names[len(old):]
    check(tail == sorted(tail) and tail == summary['added'], f'{len(tail)} new entries follow in sorted order')
    expected = len(old) + len(summary['added'])
    check(len(new) == expected, f'number of entries is {expected} ({len(old)} old and {len(summary["added"])} new)',
          f'found {len(new)}')
    check(comment == old_comment, 'the archive comment is unchanged')

    # 3. replaced entries hold the file of the folder
    for rel in summary['replaced']:
        n = new_by_name.get(PREFIX + rel)
        ok = n is not None and n.content() == (tree / rel).read_bytes()
        check(ok, f'{rel} is the file of the folder')

    # 4. the standard tools read the archive
    code, out = run_tool([sys.executable, '-m', 'zipfile', '-t', str(path)])
    check(code == 0, 'python3 -m zipfile -t', out[-300:] if out else '')
    unzip = shutil.which('unzip')
    if unzip:
        code, out = run_tool([unzip, '-tq', str(path)])
        check(code == 0, 'unzip -t', out[-300:] if out else '')
    elif need_unzip:
        check(False, 'unzip -t', 'unzip was not found on PATH (use --no-unzip to build without this check)')
    else:
        say('  not run  unzip -t (unzip was not found on PATH)')

    # 5. the tree recorded in the manifest of the driver is the tree in the archive
    man = tree / 'reproduce' / 'expected_manifest.json'
    if PREFIX + 'reproduce/expected_manifest.json' in new_by_name:
        try:
            listed = json.loads(new_by_name[PREFIX + 'reproduce/expected_manifest.json'].content().decode('utf-8'))['s2_tree']
            bad = []
            for rel, rec in sorted(listed.items()):
                n = new_by_name.get(PREFIX + rel)
                if n is None:
                    bad.append(f'{rel} not in the archive')
                else:
                    raw = n.content()
                    if len(raw) != rec['bytes'] or hashlib.sha256(raw).hexdigest() != rec['sha256']:
                        bad.append(f'{rel} has other content than the manifest records')
            check(not bad, f'the {len(listed)} files recorded in reproduce/expected_manifest.json are in the archive '
                           'with the recorded size and SHA-256', '; '.join(bad))
        except (KeyError, ValueError, TypeError) as err:
            check(False, 'reproduce/expected_manifest.json can be read', repr(err))
    else:
        say(f'  not run  manifest check ({man.name} is not in the archive)')

    # 6. extraction compared with the folder, file by file
    with tempfile.TemporaryDirectory(prefix='s2zip_check_') as tmp:
        with zipfile.ZipFile(path) as z:
            z.extractall(tmp)
        root = Path(tmp) / PREFIX.rstrip('/')
        extracted, _ = scan_tree(root)
        other = [p.name for p in Path(tmp).iterdir() if p.name != PREFIX.rstrip('/')]
        bad = [f'unexpected top-level entry {o}' for o in other]
        for rel in extracted:
            p = tree / rel
            if not p.is_file():
                bad.append(f'{rel} is in the archive and not in the folder')
            elif p.read_bytes() != (root / rel).read_bytes():
                bad.append(f'{rel} differs from the folder')
        g = summary['groups']
        should = set(g['old']) | set(g['new'])
        for rel in sorted(should - set(extracted)):
            bad.append(f'{rel} is in the folder and not in the archive')
        for rel in sorted(set(extracted) - should):
            bad.append(f'{rel} is in the archive and matches no rule')
        dirs = sorted(e.rel for e in new if e.is_dir and e.rel)
        for d in dirs:
            if not (root / d).is_dir():
                bad.append(f'folder {d} was not extracted')
        check(not bad, f'extraction: {len(extracted)} files, each equal to the file of the folder; '
                       'every file the rules select is in the archive', '; '.join(bad[:20]))
    return failures


# ------------------------------------------------------------------ command line
def parse_time(text):
    try:
        date, clock = text.replace(' ', 'T').split('T')
        y, mo, d = (int(x) for x in date.split('-'))
        h, mi, s = (int(x) for x in clock.split(':'))
    except ValueError:
        raise argparse.ArgumentTypeError('expected YYYY-MM-DDTHH:MM:SS')
    return (y, mo, d, h, mi, s)


def main(argv=None):
    here = Path(__file__).resolve().parent.parent
    ap = argparse.ArgumentParser(prog='python3 tools/build_s2_zip.py', description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--old', required=True, metavar='ZIP', help='the previous S2_File.zip')
    ap.add_argument('--out', metavar='ZIP', help='the archive to write (must be outside the folder that is packed)')
    ap.add_argument('--tree', metavar='DIR', default=str(here), help='the folder to pack (default: the folder above tools/)')
    ap.add_argument('--old-sha256', metavar='HEX', default=OLD_SHA256,
                    help='SHA-256 the previous archive must have (default: the archive of the submission folder)')
    ap.add_argument('--timestamp', metavar='YYYY-MM-DDTHH:MM:SS', type=parse_time, default=NEW_ENTRY_TIME,
                    help='time written into README.md and the new entries (default: %s)' % '%04d-%02d-%02dT%02d:%02d:%02d' % NEW_ENTRY_TIME)
    ap.add_argument('--list', action='store_true', help='print what would be packed and what is left out; write nothing')
    ap.add_argument('--record-in-tree', action='store_true',
                    help='also write S2_File.zip.sha256 into the packed folder (the driver prints it in its report)')
    ap.add_argument('--allow-other-zlib', action='store_true',
                    help='build even when the zlib of this Python does not reproduce the compressed bytes of the old entries')
    ap.add_argument('--no-unzip', action='store_true', help='build when unzip is not installed (the check is then not run)')
    a = ap.parse_args(argv)
    if not a.list and not a.out:
        ap.error('--out is required (or use --list)')

    say = print
    tree = Path(a.tree).resolve()
    try:
        if not tree.is_dir():
            raise Refused(f'no such folder: {tree}')
        old_path = Path(a.old)
        if not old_path.is_file():
            raise Refused(f'no such file: {old_path}')
        old_blob = old_path.read_bytes()
        old_sha = hashlib.sha256(old_blob).hexdigest()
        say(f'previous archive: {len(old_blob):,} bytes, SHA-256 {old_sha}')
        if old_sha != a.old_sha256.lower():
            raise Refused(f'the previous archive is not the expected one (expected SHA-256 {a.old_sha256})')
        entries, comment, summary = plan(old_blob, tree, a.timestamp, say)
        g = summary['groups']
        say(f'previous archive: {len(summary["old"])} entries '
            f'({sum(1 for e in summary["old"] if e.is_dir)} folders, {sum(1 for e in summary["old"] if not e.is_dir)} files)')
        say(f'copied unchanged: {len(summary["old"]) - len(summary["replaced"]) - len(summary["removed"])} entries')
        for rel in summary['removed']:
            say(f'removed: {rel}')
        for rel in summary['replaced']:
            o = summary['old_by_rel'][rel]
            n = next(e for e in entries if e.name == PREFIX + rel)
            say(f'replaced: {rel} ({o.usize:,} bytes before, {n.usize:,} bytes now)')
        for rel in REPLACED:
            if rel not in summary['replaced']:
                say(f'not replaced: {rel} (the file of the folder is the file of the previous archive)')
        say(f'new entries: {len(summary["added"])}')
        for name in summary['added']:
            e = next(x for x in entries if x.name == name)
            say(f'  {name}' + ('' if e.is_dir else f'  {e.usize:,} bytes'))
        say(f'repository only, not packed: {len(g["repository"])}')
        for rel in g['repository'][:40]:
            say(f'  {rel}')
        if len(g['repository']) > 40:
            say(f'  ... and {len(g["repository"]) - 40} more')
        say(f'left by runs or supplied inputs, not packed: {len(g["left"])}')
        for rel in g['left'][:40]:
            say(f'  {rel}')
        if len(g['left']) > 40:
            say(f'  ... and {len(g["left"]) - 40} more')
        if a.list:
            return 0
        if summary['zlib_same'] != summary['zlib_all'] and not a.allow_other_zlib:
            raise Refused('the zlib of this Python does not reproduce the compressed bytes of the old entries, so the new '
                          'entries would be compressed differently than on the computer that wrote the previous archive '
                          '(--allow-other-zlib builds anyway)')

        out = Path(a.out).resolve()
        if out == tree or tree in out.parents:
            raise Refused(f'--out must be outside the packed folder ({tree})')
        if out.resolve() == old_path.resolve():
            raise Refused('--out is the previous archive')
        out.parent.mkdir(parents=True, exist_ok=True)
        blob = assemble(entries, comment)
        tmp = out.with_name(out.name + '.part')
        tmp.write_bytes(blob)
        say('checks of the new archive:')
        try:
            failures = check_archive(tmp, old_blob, tree, summary, say, need_unzip=not a.no_unzip)
        except Refused as err:
            failures = [str(err)]
            say(f'  FAILED  {err}')
        except BaseException:
            tmp.unlink()
            raise
        if failures:
            tmp.unlink()
            raise Refused(f'{len(failures)} check(s) failed; no archive was written')
        os.replace(tmp, out)
        sha = hashlib.sha256(blob).hexdigest()
        line = f'{sha}  {out.name}\n'
        out.with_name(out.name + '.sha256').write_text(line, encoding='ascii', newline='\n')
        say(f'written: {out}')
        say(f'entries: {len(entries)}')
        say(f'bytes:   {len(blob)}')
        say(f'SHA-256: {sha}')
        say(f'written: {out.with_name(out.name + ".sha256")}')
        if a.record_in_tree:
            (tree / 'S2_File.zip.sha256').write_text(line, encoding='ascii', newline='\n')
            say(f'written: {tree / "S2_File.zip.sha256"}')
        return 0
    except Refused as err:
        print(f'build_s2_zip.py: refused: {err}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.dont_write_bytecode = True
    sys.exit(main())
