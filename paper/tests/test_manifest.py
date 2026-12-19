import json
import os
import shutil

import pytest

from reproduce import compare, fetch, manifest, report, steps

ROOT = manifest.s2_root()


@pytest.fixture(scope='module')
def shipped():
    return manifest.load(ROOT)


# ---------------------------------------------------------------- the shipped manifest
def test_manifest_loads_and_has_the_fixed_tolerance(shipped):
    assert shipped['schema'] == manifest.SCHEMA
    assert shipped['tolerance_relative'] == compare.TOL_REL


def test_tree_digest_is_the_digest_of_the_listed_files(shipped):
    assert manifest.tree_digest(shipped['s2_tree']) == shipped['s2_tree_sha256']


def test_files_of_this_folder_match_the_manifest(shipped):
    problems = manifest.verify_tree(ROOT, shipped)
    # A checkout that wrote CRLF for LF (Git on Windows with core.autocrlf on) changes the bytes of the text files;
    # such a file must hold the recorded bytes once LF is put back. Nothing else may differ.
    converted = manifest.line_ends_converted(ROOT, shipped, [rel for rel, what in problems])
    assert [p for p in problems if p[0] not in converted] == []
    if os.linesep == '\n':
        assert converted == [], 'stored files with CRLF line ends on a system that writes LF'


def test_every_compared_output_has_a_reference(shipped):
    for step in steps.all_steps():
        for out in step.writes:
            if out.path in steps.EXCLUDED_PATHS:
                assert out.path.rsplit('/', 1)[1] in shipped['excluded_cluster']
                continue
            rec = shipped['files'][out.path]
            assert len(rec['sha256']) == 64 and rec['bytes'] > 0
            assert rec['kind'] == out.kind
            if out.path.startswith(steps.SUPP):
                assert out.path not in shipped['s2_tree']          # S1 to S7 Table and S1 File are not in the reproducibility package
            else:
                assert shipped['s2_tree'][out.path]['sha256'] == rec['sha256']


def test_workbooks_are_recorded_by_member(shipped):
    assert sorted(shipped['workbooks']) == [steps.SUPP + f'S{i}_Table.xlsx' for i in range(1, 8)]
    for path, rec in shipped['workbooks'].items():
        assert rec['sha256'] == shipped['files'][path]['sha256']
        assert 'docProps/core.xml' in rec['members'] and rec['member_order'][0]
        assert set(rec['member_order']) == set(rec['members'])


def test_external_files(shipped):
    ext = shipped['external']
    assert sorted(v['path'] for v in ext.values()) == sorted(steps.RAW_CRYPTIC + [steps.CRYPTIC_METHODS])
    for rec in ext.values():
        assert rec['url'].startswith('https://ftp.ebi.ac.uk/pub/databases/cryptic/') and len(rec['sha256']) == 64


def test_excluded_cluster_outputs(shipped):
    exc = shipped['excluded_cluster']
    assert sorted(exc) == sorted(steps.EXCLUDED_CLUSTER)
    for name, rec in exc.items():
        assert rec['bytes'] > 1_000_000 and len(rec['sha256']) == 64
        if not name.endswith('.gz') and 'sha256_uncompressed' in rec:
            assert rec['sha256_uncompressed'] == rec['sha256']


def test_readme_parsers_on_this_readme(shipped):
    text = (ROOT / 'README.md').read_text(encoding='utf-8')
    external = manifest._external_from_readme(text)
    assert {k: (v['sha256'], v['bytes']) for k, v in external.items()} == \
        {k: (v['sha256'], v['bytes']) for k, v in shipped['external'].items()}
    excluded = manifest._excluded_from_readme(text)
    assert {k: (v['sha256'], v['bytes']) for k, v in excluded.items()} == \
        {k: (v['sha256'], v['bytes']) for k, v in shipped['excluded_cluster'].items()}


def test_readme_parsers_on_examples():
    line = ('`x.csv` (https://ftp.ebi.ac.uk/pub/x.csv; 1,234 bytes; SHA-256 ' + 'a' * 64 + ')')
    assert manifest._external_from_readme(line)['x.csv'] == dict(
        url='https://ftp.ebi.ac.uk/pub/x.csv', sha256='a' * 64, bytes=1234, path='data/cryptic/x.csv')
    row = '| `cluster_equal.csv` | 18,677,066 | ' + 'b' * 64 + ' | stage equal (`cluster_exact.py`) |\n'
    assert manifest._excluded_from_readme(row)['cluster_equal.csv']['bytes'] == 18677066


# ---------------------------------------------------------------- checking a tree
def small_tree(tmp_path):
    (tmp_path / 'data').mkdir()
    (tmp_path / 'work').mkdir()
    (tmp_path / 'data' / 'a.csv').write_bytes(b'k,v\n1,2\n')
    (tmp_path / 'work' / 'b.py').write_bytes(b'print(1)\n')
    (tmp_path / 'LICENSE').write_bytes(b'MIT\n')
    files = manifest.tree_files(tmp_path)
    return dict(s2_tree={f: manifest._entry(tmp_path / f) for f in files})


def test_tree_files_lists_the_analysis_tree_only(tmp_path):
    small_tree(tmp_path)
    (tmp_path / 'README.md').write_text('x')
    (tmp_path / 'reproduce').mkdir()
    (tmp_path / 'reproduce' / 'x.py').write_text('x')
    assert manifest.tree_files(tmp_path) == ['LICENSE', 'data/a.csv', 'work/b.py']


def test_verify_tree_names_an_altered_file(tmp_path):
    m = small_tree(tmp_path)
    assert manifest.verify_tree(tmp_path, m) == []
    (tmp_path / 'data' / 'a.csv').write_bytes(b'k,v\n1,3\n')            # same size, other content
    problems = manifest.verify_tree(tmp_path, m)
    assert [p[0] for p in problems] == ['data/a.csv'] and 'SHA-256' in problems[0][1]
    (tmp_path / 'data' / 'a.csv').write_bytes(b'k,v\n1,22\n')           # other size
    assert 'bytes' in manifest.verify_tree(tmp_path, m)[0][1]
    (tmp_path / 'work' / 'b.py').unlink()
    assert ('work/b.py', 'missing') in manifest.verify_tree(tmp_path, m)


def test_tree_digest_changes_with_any_entry():
    tree = {'a': dict(sha256='0' * 64, bytes=1), 'b': dict(sha256='1' * 64, bytes=2)}
    base = manifest.tree_digest(tree)
    assert manifest.tree_digest(dict(reversed(list(tree.items())))) == base       # order of the dict does not matter
    tree['b'] = dict(sha256='1' * 64, bytes=3)
    assert manifest.tree_digest(tree) != base


def test_build_refuses_a_tree_that_is_not_as_shipped(tmp_path):
    small_tree(tmp_path)
    (tmp_path / 'data' / 'narms_clean.parquet').write_bytes(b'x')
    with pytest.raises(SystemExit) as err:
        manifest.build(tmp_path, tmp_path)
    assert 'data/narms_clean.parquet' in str(err.value)


def test_recorded_hashes(tmp_path):
    p = tmp_path / 'MANIFEST.txt'
    p.write_text('a' * 64 + '  S1_Table.xlsx\nS1_File.html  57,573  ' + 'b' * 64 + '\nno hash here\n')
    got = manifest._recorded_hashes(p)
    assert got['S1_Table.xlsx'] == {'a' * 64} and got['S1_File.html'] == {'b' * 64}


# ---------------------------------------------------------------- the step table
def test_step_ids_are_unique_within_a_mode():
    for mode in ('standard', 'cluster-stored', 'full-cluster'):
        ids = [s.id for s in steps.table(mode)]
        assert len(ids) == len(set(ids)) and ids == sorted(ids)


def test_every_script_of_the_step_table_is_in_s2_file(shipped):
    for step in steps.all_steps():
        assert step.script in shipped['s2_tree'], step.script


def test_inputs_are_raw_files_or_written_by_an_earlier_step(shipped):
    external = set(steps.RAW_CRYPTIC + [steps.CRYPTIC_METHODS]) | set(steps.SPAIN_TEXTS) | set(steps.EXCLUDED_PATHS)
    for mode in ('standard', 'full-cluster'):
        written = set()
        for step in steps.table(mode):
            for rel in step.reads:
                assert rel in written or rel in shipped['s2_tree'] or rel in external, (step.label, rel)
            written |= set(step.outputs()) | set(step.extra)


def test_no_step_reads_a_stored_output_that_a_later_step_of_the_run_writes():
    table = steps.table('standard')
    position = {s.id: i for i, s in enumerate(table)}
    made = steps.producers([s for s in table if s.name != 'cluster_study'])
    for step in table:
        for rel in step.reads:
            if rel in made and made[rel].id != step.id:
                assert position[made[rel].id] < position[step.id], (step.label, rel)


def test_standard_mode_never_runs_the_study_itself():
    names = [s.name for s in steps.table('standard')]
    assert 'cluster_exact' not in names and names.count('cluster_preflight') == 1
    preflight = steps.PREFLIGHT
    assert preflight.args[:2] == ['--stages', 'preflight']


def test_printed_checks_match_the_lines_the_scripts_print():
    import re
    lines = {'narms_recount': 'strata only in one of the two: 0 | strata with different n/A/M: 0',
             'guarantees': 'violations 0', 'equivalence': 'mismatches 0', 'spain_check': 'mismatches: 0',
             'check_numbers': 'numbers checked: 412; not traced: 0', 's5_check': 'failed checks: 0',
             'efsa_check': 'rows that differ from the workbooks: 0'}
    for step in steps.MAIN:
        for e in step.expects:
            m = re.match(e.regex, lines[step.name])
            assert m and m.groups() == e.expected
            bad = re.match(e.regex, lines[step.name][:-1] + '3')
            assert bad and bad.groups() != e.expected


# ---------------------------------------------------------------- files that are fetched
def test_fetch_check_and_obtain_use_size_and_sha256(tmp_path):
    good = tmp_path / 'good'
    good.mkdir()
    (good / 'f.bin').write_bytes(b'content')
    exp = dict(bytes=7, sha256=compare.sha256_bytes(b'content'))
    assert fetch.check(good / 'f.bin', **{'expected_bytes': 7, 'expected_sha256': exp['sha256']}) == 'ok'
    assert fetch.check(tmp_path / 'none', 7, exp['sha256']) == 'absent'
    assert 'bytes' in fetch.check(good / 'f.bin', 8, exp['sha256'])
    assert 'SHA-256' in fetch.check(good / 'f.bin', 7, '0' * 64)
    assert fetch.obtain('f.bin', exp, [None, good])['status'] == 'ok'
    assert fetch.obtain('f.bin', exp, [tmp_path / 'empty'])['status'] == 'absent'
    bad = tmp_path / 'bad'
    bad.mkdir()
    (bad / 'f.bin').write_bytes(b'c0ntent')
    got = fetch.obtain('f.bin', exp, [bad, good])
    assert got['status'] == 'wrong' and (bad / 'f.bin').read_bytes() == b'c0ntent'      # never overwritten


def test_fetch_addresses():
    url = 'https://ftp.ebi.ac.uk/pub/databases/cryptic/x.csv'
    assert fetch.addresses(url) == [url, 'http://ftp.ebi.ac.uk/pub/databases/cryptic/x.csv']
    assert fetch.addresses('https://github.com/x') == ['https://github.com/x']
    assert fetch.release_url('a.csv') == f'{fetch.RELEASE_REPOSITORY}/releases/download/{fetch.RELEASE_TAG}/a.csv'


# ---------------------------------------------------------------- report helpers
def test_scrubber_replaces_longest_path_first():
    scrub = report.Scrubber([('/srv/u/work', '<workdir>'), ('/srv/u/work/S2_File', '<workdir>/S2_File'), ('/srv/u', '<home>')])
    assert scrub('open /srv/u/work/S2_File/data/a.csv and /srv/u/x') == 'open <workdir>/S2_File/data/a.csv and <home>/x'


def test_verdict_text_never_hides_items_that_were_not_rerun():
    I, W, D = compare.IDENTICAL, compare.WITHIN, compare.DIFFERS
    assert report._verdict_text([I, I], []) == I
    assert report._verdict_text([I, W], []) == W
    assert report._verdict_text([I, D, W], []) == D
    assert report._verdict_text(['not rerun'], ['manuscript not supplied']) == 'not rerun (manuscript not supplied)'
    assert report._verdict_text([I, 'not rerun'], ['x']) == 'identical; 1 of 2 not rerun (x)'
    assert report._verdict_text([I, 'failed'], []) == 'identical; 1 of 2 failed'


def test_duration():
    assert report.duration(4.24) == '4.2 s'
    assert report.duration(65) == '1 min 05 s'
    assert report.duration(3 * 3600 + 120) == '3 h 02 min'


def test_line_ends_converted_recognises_only_the_recorded_content(tmp_path):
    m = small_tree(tmp_path)
    assert manifest.with_lf(b'a\r\nb\nc\r\n') == b'a\nb\nc\n'
    assert manifest.line_ends_converted(tmp_path, m, list(m['s2_tree'])) == []
    (tmp_path / 'data' / 'a.csv').write_bytes(b'k,v\r\n1,2\r\n')        # the recorded file with CRLF
    (tmp_path / 'work' / 'b.py').write_bytes(b'print(2)\r\n')           # another file with CRLF
    problems = manifest.verify_tree(tmp_path, m)
    assert [p[0] for p in problems] == ['data/a.csv', 'work/b.py']       # the byte check itself is unchanged
    assert manifest.line_ends_converted(tmp_path, m, [p[0] for p in problems]) == ['data/a.csv']
    (tmp_path / 'data' / 'a.csv').write_bytes(b'k,v\r\n1,2\n')           # only some line ends converted
    assert manifest.line_ends_converted(tmp_path, m, ['data/a.csv']) == ['data/a.csv']
    (tmp_path / 'data' / 'a.csv').write_bytes(b'k,v\r1,2\r')             # CR alone is another change
    assert manifest.line_ends_converted(tmp_path, m, ['data/a.csv']) == []
    (tmp_path / 'LICENSE').unlink()
    assert manifest.line_ends_converted(tmp_path, m, ['LICENSE', 'no/such/file']) == []
