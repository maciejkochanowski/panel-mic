"""Unit tests of the comparison rules for files as Windows writes them: CRLF line ends and paths with
backslashes. They run on every system and run no analysis script.

A file whose bytes differ from the reference only in the line ends is never "identical": its values are
compared, and the verdict is "agrees within tolerance" with no differing value.

Author: Maciej Kochanowski. Licence: MIT (see LICENSE).
"""
import gzip
import json
from pathlib import PurePosixPath, PureWindowsPath

import pytest

from reproduce import compare, manifest, report, steps
from reproduce.compare import DIFFERS, IDENTICAL, WITHIN
from reproduce.run import Runner

LF = b'plate,drug,n,pv\nA,LIN,263,0.0029570825609107148\nB,ERY,12,0.5\n'
CRLF = LF.replace(b'\n', b'\r\n')


# ---------------------------------------------------------------- CSV
def test_csv_crlf_against_lf_agrees_and_is_not_identical():
    res = compare.compare_csv_bytes(CRLF, LF)
    assert res.verdict == WITHIN
    assert (res.values, res.differing, res.failed) == (8, 0, 0)
    assert res.first is None


def test_csv_crlf_on_both_sides_is_identical():
    assert compare.compare_csv_bytes(CRLF, CRLF).verdict == IDENTICAL


def test_csv_crlf_with_a_value_within_tolerance():
    found = CRLF.replace(b'0.0029570825609107148', b'0.0029570825609107096')
    res = compare.compare_csv_bytes(found, LF)
    assert res.verdict == WITHIN and (res.differing, res.failed) == (1, 0)
    assert res.first.startswith('line 2, column pv')
    assert res.max_rel == pytest.approx(1.76e-15, rel=0.01)


@pytest.mark.parametrize('old, new', [(b'263', b'264'), (b'LIN', b'LZD'), (b'0.5', b'0.500000001')])
def test_csv_crlf_with_another_value_differs(old, new):
    res = compare.compare_csv_bytes(CRLF.replace(old, new), LF)
    assert res.verdict == DIFFERS and res.failed == 1


def test_csv_crlf_with_a_missing_row_differs():
    res = compare.compare_csv_bytes(b'\r\n'.join(CRLF.split(b'\r\n')[:2]) + b'\r\n', LF)
    assert res.verdict == DIFFERS and 'data rows' in res.first


def test_csv_crlf_inside_a_quoted_cell_is_content_not_a_line_end():
    a = b'k,text\r\n1,"two\r\nlines"\r\n'
    b = b'k,text\n1,"two\nlines"\n'
    assert compare.compare_csv_bytes(a, b).verdict == DIFFERS          # the cell itself differs
    assert compare.compare_csv_bytes(a, b'k,text\n1,"two\r\nlines"\n').verdict == WITHIN


def test_csv_gz_crlf_against_lf():
    res = compare.compare_csv_gz_bytes(gzip.compress(CRLF), gzip.compress(LF))
    assert res.verdict == WITHIN and (res.differing, res.failed) == (0, 0)
    res = compare.compare_csv_gz_bytes(gzip.compress(CRLF.replace(b'263', b'264')), gzip.compress(LF))
    assert res.verdict == DIFFERS


def test_csv_streams_crlf_against_lf():
    res = compare.compare_csv_streams(CRLF.splitlines(keepends=True), LF.splitlines(keepends=True))
    assert res.verdict == WITHIN and (res.values, res.differing, res.failed) == (8, 0, 0)
    bad = CRLF.replace(b'263', b'264')
    res = compare.compare_csv_streams(bad.splitlines(keepends=True), LF.splitlines(keepends=True))
    assert res.verdict == DIFFERS and res.first.startswith('line 2, column n')


def test_csv_masked_column_with_crlf():
    lf = b'k,wheel_sha256,v\n1,aaa,0.5\n'
    crlf = b'k,wheel_sha256,v\r\n1,bbb,0.5\r\n'
    res = compare.compare_csv_bytes(crlf, lf, ['wheel_sha256'])
    assert res.verdict == IDENTICAL and res.masked == ['column wheel_sha256']      # by design: a masked file
    res = compare.compare_csv_bytes(crlf.replace(b'0.5', b'0.6'), lf, ['wheel_sha256'])
    assert res.verdict == DIFFERS


def test_masked_digest_keeps_crlf_line_ends():
    old, new = 'a' * 64, 'b' * 64
    original = f'k,wheel_sha256\r\n1,{new}\r\n2,{new}\r\n'.encode()
    rerun = original.replace(new.encode(), old.encode())
    digest, size, rows, replaced, problems = compare.masked_csv_digest(rerun.splitlines(keepends=True),
                                                                       'wheel_sha256', old, new)
    assert (digest, size, rows, replaced, problems) == (compare.sha256_bytes(original), len(original), 2, 2, [])


# ---------------------------------------------------------------- JSON and text
def test_json_crlf_and_other_layout_agrees_and_is_not_identical():
    value = {'a': [1, 2.5, 'x'], 'b': {'c': None, 'd': True}}
    lf = json.dumps(value, indent=1).encode()
    crlf = json.dumps(value, indent=2).replace('\n', '\r\n').encode()
    res = compare.compare_json_bytes(crlf, lf)
    assert res.verdict == WITHIN and (res.values, res.differing, res.failed) == (5, 0, 0)
    value['a'][0] = 2
    res = compare.compare_json_bytes(json.dumps(value, indent=2).replace('\n', '\r\n').encode(), lf)
    assert res.verdict == DIFFERS and res.first.startswith('/a/0')


def test_text_crlf_against_lf():
    lf = b'# Report\n\nline two\n'
    res = compare.compare_text_bytes(lf.replace(b'\n', b'\r\n'), lf)
    assert res.verdict == WITHIN and res.failed == 0
    assert res.notes == ['the files differ only in their line ends']
    res = compare.compare_text_bytes(b'# Report\r\n\r\nline 2\r\n', lf)
    assert res.verdict == DIFFERS and res.first.startswith('line 3')


def test_text_masked_line_with_crlf():
    lf = b'Panel-MIC 3.0.0 from `x.whl` (SHA-256 aaa)\nresult 1\n'
    crlf = b'Panel-MIC 3.0.0 from `x.whl` (SHA-256 bbb)\r\nresult 1\r\n'
    res = compare.compare_text_bytes(crlf, lf, [r'^Panel-MIC 3\.0\.0 from `'])
    assert res.verdict == IDENTICAL and res.masked == ['line 1']
    res = compare.compare_text_bytes(crlf.replace(b'result 1', b'result 2'), lf, [r'^Panel-MIC 3\.0\.0 from `'])
    assert res.verdict == DIFFERS


PRINTED = ('strata only in one of the two: 0 | strata with different n/A/M: 0\nviolations 0\nmismatches 0\n'
           'mismatches: 0\nnumbers checked: 412; not traced: 0\nfailed checks: 0\nrows that differ from the workbooks: 0\n')


def test_printed_checks_give_the_same_verdict_for_crlf_and_lf():
    """Line ends in what a script printed do not change how its printed check is read."""
    seen = 0
    for step in steps.all_steps():
        for e in step.expects:
            a = Runner.compare_printed(None, step, e, PRINTED)
            b = Runner.compare_printed(None, step, e, PRINTED.replace('\n', '\r\n'))
            assert a['verdict'] == b['verdict'] == IDENTICAL, (step.name, a, b)
            assert a['printed'] == b['printed']
            seen += 1
    assert seen == 7


def test_printed_check_with_a_mismatch_differs_also_with_crlf():
    step = next(s for s in steps.all_steps() if s.name == 'guarantees')
    res = Runner.compare_printed(None, step, step.expects[0], 'start\r\nviolations 2\r\n')
    assert res['verdict'] == DIFFERS and res['printed'] == 'violations 2'


# ---------------------------------------------------------------- paths with backslashes
WIN = [(r'C:\Users\me\AppData\Local\Temp\reproduce_ab12\S2_File', '<workdir>/S2_File'),
       (r'C:\Users\me\AppData\Local\Temp\reproduce_ab12', '<workdir>'),
       (r'C:\Users\me', '<home>'), (r'D:\a\panel-mic-paper\panel-mic-paper', '<S2>')]


def test_scrubber_windows_paths_as_written_by_the_system():
    scrub = report.Scrubber(WIN, sep='\\')
    text = r'reading C:\Users\me\AppData\Local\Temp\reproduce_ab12\S2_File\data\a.csv and C:\Users\me\x.txt'
    assert scrub(text) == r'reading <workdir>/S2_File\data\a.csv and <home>\x.txt'


def test_scrubber_windows_paths_with_forward_slashes():
    scrub = report.Scrubber(WIN, sep='\\')
    assert scrub('file D:/a/panel-mic-paper/panel-mic-paper/work/rule.py') == 'file <S2>/work/rule.py'


def test_scrubber_windows_paths_inside_json_text():
    scrub = report.Scrubber(WIN, sep='\\')
    text = json.dumps({'wheel': r'C:\Users\me\AppData\Local\Temp\reproduce_ab12\S2_File\panel_mic.whl'})
    assert 'Users' not in scrub(text) and '<workdir>/S2_File' in scrub(text)
    assert json.loads(scrub(text))['wheel'] == r'<workdir>/S2_File\panel_mic.whl'


def test_scrubber_leaves_no_part_of_a_windows_folder():
    scrub = report.Scrubber(WIN, sep='\\')
    text = '\n'.join([p for p, _ in WIN] + [p.replace('\\', '/') for p, _ in WIN] + [p.replace('\\', '\\\\') for p, _ in WIN])
    out = scrub(text)
    assert not any(part in out for part in ('Users', 'reproduce_ab12', 'AppData', 'D:', 'C:', 'panel-mic-paper'))
    assert sorted(set(out.split('\n'))) == ['<S2>', '<home>', '<workdir>', '<workdir>/S2_File']


def test_scrubber_posix_separator_does_not_touch_backslashes():
    scrub = report.Scrubber([('/srv/u/work', '<workdir>')], sep='/')
    assert scrub(r'/srv/u/work/a\b') == r'<workdir>/a\b'


def test_a_windows_path_in_a_cell_is_compared_as_text():
    a = b'file,n\nC:\\Users\\me\\out\\a.csv,1\n'
    assert compare.compare_csv_bytes(a.replace(b'\n', b'\r\n'), a).verdict == WITHIN
    res = compare.compare_csv_bytes(a.replace(b'\\', b'/'), a)
    assert res.verdict == DIFFERS and res.first.startswith('line 2, column file')
    j = json.dumps({'path': 'C:\\Users\\me\\a.csv'}).encode()
    assert compare.compare_json_bytes(j.replace(b': ', b':'), j).verdict == WITHIN
    assert compare.compare_json_bytes(json.dumps({'path': 'C:/Users/me/a.csv'}).encode(), j).verdict == DIFFERS


def test_paths_of_the_step_table_and_manifest_are_written_with_forward_slashes():
    """Every relative path the driver uses names the same file on Windows and elsewhere."""
    m = manifest.load()
    paths = set(m['s2_tree']) | set(m['files']) | set(m['workbooks']) | {v['path'] for v in m['external'].values()}
    for s in steps.all_steps():
        paths |= {s.script} | set(s.reads) | set(s.refs) | set(s.outputs()) | set(s.extra) | set(s.saved)
        paths |= {e[0] for e in s.embedded} | {e[1] for e in s.embedded}
    assert len(paths) > 120
    for rel in paths:
        assert '\\' not in rel and not rel.startswith('/') and ':' not in rel, rel
        assert PureWindowsPath(rel).parts == PurePosixPath(rel).parts, rel
        assert PureWindowsPath(rel).as_posix() == rel, rel


def test_tree_files_are_listed_with_forward_slashes(tmp_path):
    (tmp_path / 'work' / 'hp' / 'out').mkdir(parents=True)
    (tmp_path / 'work' / 'hp' / 'out' / 'a.json').write_text('{}', encoding='utf-8')
    (tmp_path / 'data').mkdir()
    (tmp_path / 'data' / 'b.csv').write_text('x\n', encoding='utf-8')
    (tmp_path / 'LICENSE').write_text('MIT\n', encoding='utf-8')
    assert manifest.tree_files(tmp_path) == ['LICENSE', 'data/b.csv', 'work/hp/out/a.json']


def test_checksum_list_written_on_windows(tmp_path):
    sha = 'ab' * 32
    p = tmp_path / 'MANIFEST.txt'
    p.write_bytes(f'{sha} *supplementary\\S1_Table.xlsx\r\n{sha}  other/S1_File.html\r\n'.encode())
    assert manifest._recorded_hashes(p) == {'S1_Table.xlsx': {sha}, 'S1_File.html': {sha}}
