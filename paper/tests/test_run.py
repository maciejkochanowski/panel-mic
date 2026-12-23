"""Unit tests of the run logic that does not need the analysis: the exit status (0, 1, 3, 130), the remark
about the Python version of the full cluster mode, the platform facts of the report header and the report text
of an incomplete run. They run no analysis script and use no network.

Author: Maciej Kochanowski. Licence: MIT (see LICENSE).
"""
import json
import sys
from pathlib import Path

import pytest

from reproduce import compare, env, fetch, manifest, report, steps
from reproduce import run as run_mod
from reproduce.run import DOWNLOAD_FAILED, EXIT_INCOMPLETE, Runner

ROOT = manifest.s2_root()

ENV_INFO = dict(python='3.13.18', implementation='CPython', platform='Linux-6.8.0-x86_64-with-glibc2.41',
                system='Linux', machine='x86_64', libc=['glibc', '2.41'], compiler='GCC 14.2.0',
                expm1_check=env.EXPM1_FMA, packages={}, longdouble_mantissa_bits=63, nodejs_wheel=None,
                fonts={'Arial': None, 'Liberation Sans': 'LiberationSans-Regular.ttf'})


def bare(mode='standard', argv=()):
    """A Runner with the attributes the tested methods read, without examining an environment."""
    r = object.__new__(Runner)
    r.args = run_mod.parse_args(['--mode', mode] + list(argv))
    r.mode = mode
    r.s2 = ROOT
    r.manifest = manifest.load(ROOT)
    r.steps = steps.table(mode)
    r.records, r.inputs, r.tree_problems, r.notes, r.download_failures = {}, [], {}, [], []
    r.line_ends, r.pins, r.cluster_reason = [], None, None
    r.interrupted = False
    r.want_assets = bool(r.args.cluster_assets or r.args.fetch_assets)
    r.cluster_pins = None
    r.said = []
    r.say = lambda text='': r.said.append(text)
    return r


def record(status='ok', reason=None, verdicts=()):
    return dict(status=status, reason=reason, items=[dict(verdict=v) for v in verdicts])


# ---------------------------------------------------------------- exit status
def test_exit_status_zero_when_nothing_differs():
    r = bare()
    r.records = {'01': record(verdicts=[compare.IDENTICAL, compare.WITHIN]),
                 '29': record('not rerun', 'data/spain_pdf not in the reproducibility package')}
    assert r.incomplete() == [] and r.exit_code() == 0


def test_exit_status_three_when_a_needed_download_failed():
    r = bare()
    r.records = {'01': record(verdicts=[compare.IDENTICAL]), '05': record('not rerun', DOWNLOAD_FAILED),
                 '07': record('not rerun', DOWNLOAD_FAILED)}
    assert r.incomplete() == ['05', '07']
    assert r.exit_code() == EXIT_INCOMPLETE == 3


@pytest.mark.parametrize('other', [record(verdicts=[compare.DIFFERS]), record('failed', 'exit status 1')])
def test_exit_status_one_takes_precedence_over_three(other):
    r = bare()
    r.records = {'05': record('not rerun', DOWNLOAD_FAILED), '02': other}
    assert r.incomplete() == ['05'] and r.exit_code() == 1


def test_exit_status_one_for_a_wrong_input_or_a_changed_stored_file():
    r = bare()
    r.records = {'05': record('not rerun', DOWNLOAD_FAILED)}
    r.inputs = [dict(status='wrong')]
    assert r.exit_code() == 1
    r.inputs, r.tree_problems = [], {'data/x.csv': 'SHA-256 differs'}
    assert r.exit_code() == 1


def test_exit_status_zero_when_the_files_are_absent_offline():
    r = bare(argv=['--offline'])
    r.records = {'05': record('not rerun', 'CRyPTIC raw files absent, offline'),
                 '33': record('not rerun', 'the eight outputs not included in the reproducibility package were not supplied')}
    assert r.incomplete() == [] and r.exit_code() == 0


def test_exit_status_130_after_an_interruption():
    r = bare()
    r.records = {'05': record('not rerun', DOWNLOAD_FAILED), '02': record(verdicts=[compare.DIFFERS])}
    r.interrupted = True
    assert r.exit_code() == 130


# ---------------------------------------------------------------- a download that fails
def _prepare(r, tmp_path, monkeypatch, status):
    calls = []

    def obtain(name, expected, folders, download_to=None, url=None, log=print):
        calls.append((name, download_to, url))
        if download_to is None:
            return dict(name=name, status='absent', path=None, source=None, detail='not present')
        return dict(name=name, status=status, path=None, source=None, detail='no connection')
    monkeypatch.setattr(fetch, 'obtain', obtain)
    r.workdir = tmp_path
    r.run = tmp_path / 'S2_File'
    r.prepare_inputs()
    return calls


def test_failed_download_of_the_raw_files_is_recorded(tmp_path, monkeypatch):
    r = bare()
    calls = _prepare(r, tmp_path, monkeypatch, 'failed')
    assert len(calls) == 3 and all(c[1] is not None and c[2].startswith('https://ftp.ebi.ac.uk/') for c in calls)
    assert r.raw_reason == r.methods_reason == DOWNLOAD_FAILED == 'download failed'
    assert sorted(d['file'] for d in r.download_failures) == sorted(steps.RAW_CRYPTIC + [steps.CRYPTIC_METHODS])
    assert all(i['status'] == 'failed' for i in r.inputs)
    step = next(s for s in r.steps if s.name == 'cryptic_analysis')
    assert r.unmet(step) == DOWNLOAD_FAILED
    step = next(s for s in r.steps if s.name == 'cryptic_unclear_definitions')
    assert r.unmet(step) == DOWNLOAD_FAILED


def test_offline_makes_no_download_and_no_failure(tmp_path, monkeypatch):
    r = bare(argv=['--offline', '--fetch-assets'])
    calls = _prepare(r, tmp_path, monkeypatch, 'failed')
    assert len(calls) == 11 and all(c[1] is None for c in calls)          # nothing may be downloaded
    assert r.download_failures == []
    assert r.raw_reason == 'CRyPTIC raw files absent, offline'
    assert r.methods_reason == 'UKMYC_PHENOTYPES.csv.gz absent, offline'
    assert r.assets_reason != DOWNLOAD_FAILED


def test_failed_download_of_the_release_assets_is_recorded(tmp_path, monkeypatch):
    r = bare('cluster-stored', ['--fetch-assets'])
    calls = _prepare(r, tmp_path, monkeypatch, 'failed')
    assert len(calls) == 8 and all(c[2].startswith(fetch.RELEASE_REPOSITORY) for c in calls)
    assert r.assets_reason == DOWNLOAD_FAILED and len(r.download_failures) == 8


# ---------------------------------------------------------------- the third raw CRyPTIC file
CRYPTIC_STEPS = ['05', '06', '07', '08', '09', '10', '13', '21a', '21b', '21f', '31', '31a', '31b']


def _with_third_file(tmp_path, monkeypatch, third, argv=()):
    """prepare_inputs with the two older raw files supplied and the third file handled by the real fetch.obtain
    in tmp_path/cryptic (third: None absent, else the bytes put there)."""
    folder = tmp_path / 'cryptic'
    folder.mkdir()
    name = Path(steps.CRYPTIC_METHODS).name
    if third is not None:
        (folder / name).write_bytes(third)
    real = fetch.obtain
    calls = []

    def obtain(n, expected, folders, download_to=None, url=None, log=print):
        calls.append((n, download_to))
        if n == name:
            return real(n, expected, folders, download_to, url, log)
        return dict(name=n, status='ok', path=folder / n, source='found', detail='size and SHA-256 verified')
    monkeypatch.setattr(fetch, 'obtain', obtain)
    monkeypatch.setattr(fetch, 'download', lambda *a, **k: pytest.fail('nothing may be downloaded'))
    r = bare(argv=['--cryptic-dir', str(folder)] + list(argv))
    r.workdir = tmp_path
    r.run = tmp_path / 'S2_File'
    r.prepare_inputs()
    return r, folder / name, calls


def _raw_only_steps(r):
    return [s for s in r.steps if s.needs and set(s.needs) <= {'raw', 'methods'}]


def test_a_missing_third_file_leaves_only_steps_21a_21b_31a_not_rerun(tmp_path, monkeypatch):
    r, path, calls = _with_third_file(tmp_path, monkeypatch, None, ['--offline'])
    assert [s.id for s in _raw_only_steps(r)] == CRYPTIC_STEPS
    assert r.raw_reason is None and r.methods_reason == 'UKMYC_PHENOTYPES.csv.gz absent, offline'
    reasons = {s.id: r.unmet(s) for s in _raw_only_steps(r)}
    for sid in ('21a', '21b', '31a'):
        assert reasons.pop(sid) == 'UKMYC_PHENOTYPES.csv.gz absent, offline'
    assert set(reasons.values()) == {None}                     # every other CRyPTIC step still runs
    assert r.download_failures == [] and len(calls) == 3
    r.records = {sid: record('not rerun', r.methods_reason) for sid in ('21a', '21b', '31a')}
    r.records['07'] = record(verdicts=[compare.IDENTICAL])
    assert r.incomplete() == [] and r.exit_code() == 0          # offline: as for any absent file


def test_a_wrong_third_file_is_reported_and_never_overwritten(tmp_path, monkeypatch):
    content = b'one byte changed\n'
    r, path, calls = _with_third_file(tmp_path, monkeypatch, content)
    assert r.raw_reason is None
    assert r.methods_reason == 'UKMYC_PHENOTYPES.csv.gz is present with other content than recorded'
    rec = next(i for i in r.inputs if i['file'] == steps.CRYPTIC_METHODS)
    assert rec['status'] == 'wrong'
    assert path.read_bytes() == content                        # left as it is
    reasons = {s.id: r.unmet(s) for s in _raw_only_steps(r)}
    assert [reasons.pop(sid) for sid in ('21a', '21b', '31a')] == [r.methods_reason] * 3 and set(reasons.values()) == {None}
    r.records = {sid: record('not rerun', r.methods_reason) for sid in ('21a', '21b', '31a')}
    assert r.exit_code() == 1                                  # a file with other content than recorded


def test_list_steps_shows_step_31a_after_step_31():
    import io
    buf = io.StringIO()
    run_mod.list_steps(buf)
    text = buf.getvalue()
    assert '\n31a  cryptic_unclear_definitions   (README step 6;' in text
    assert text.index('\n31  cryptic_analysis3') < text.index('\n31a  cryptic_unclear_definitions') < text.index('\n32  ')
    assert 'reads: ' + ', '.join(steps.RAW_CRYPTIC + [steps.CRYPTIC_METHODS, steps.OUT + 'cryptic_audit.csv']) in text
    ids = [s.id for s in steps.table('standard')]
    assert ids[ids.index('31') + 1] == '31a' and ids.count('31a') == 1
    assert ids[ids.index('31a') + 1] == '31b' and ids.count('31b') == 1
    assert '\n31b  cryptic_one_per_patient   (README step 6;' in text


# ---------------------------------------------------------------- the interpreter that builds S1 File
def test_s1_file_is_built_with_the_page_environment_of_python_3_13_18():
    assert env.pins(ROOT / 'requirements_page.txt') == ('3.13.18', {'numpy': '2.5.5', 'scipy': '1.18.1'})
    step = next(s for s in steps.table('standard') if s.name == 'build_page')
    assert step.env == 'page' and step.needs == ['page_env'] and step.outputs() == [steps.S1_FILE]
    assert [s.name for s in steps.all_steps() if s.env == 'page'] == ['build_page']
    r = bare(argv=['--page-python', '/opt/page-python/bin/python3'])
    assert r.args.page_python == '/opt/page-python/bin/python3'
    r.page_reason = 'the environment of requirements_page.txt is not available (scipy not installed; see --page-python)'
    assert r.unmet(step) == r.page_reason
    r.page_reason = None
    assert r.unmet(step) is None


def test_another_python_for_the_page_is_stated_before_the_first_step():
    r = bare()
    r.page_pins = env.against_pins(dict(ENV_INFO, python='3.12.13'), ROOT / 'requirements_page.txt', 'page')
    r.announce()
    assert any('build_page.py runs with Python 3.12.13; S1 File is built with Python 3.13.18' in n for n in r.notes)
    r = bare()
    r.page_pins = env.against_pins(dict(ENV_INFO, python='3.13.18'), ROOT / 'requirements_page.txt', 'page')
    r.announce()
    assert not any('build_page.py' in n for n in r.notes)


def test_download_remark_says_whether_a_selected_step_needs_the_files():
    r = bare()
    r.download_failures = [dict(file=steps.CRYPTIC_TABLE, detail='no connection')]
    r.records = {'05': record('not rerun', DOWNLOAD_FAILED)}
    r.announce()
    assert 'incomplete (exit status 3' in r.notes[0] and r.said[0].startswith('NOTE: Download failed')
    r = bare()
    r.download_failures = [dict(file=steps.CRYPTIC_TABLE, detail='no connection')]
    r.records = {'05': record('not rerun', 'not selected (--only or --skip)')}
    r.announce()
    assert 'No selected step needs these files' in r.notes[0]


# ---------------------------------------------------------------- Python version of the full cluster mode
def _pins(found):
    info = dict(ENV_INFO, python=found)
    return env.against_pins(info, ROOT / 'requirements_cluster.txt', 'cluster')


def test_cluster_requirements_pin_python_3_13_18():
    assert _pins('3.13.18')['python_pinned'] == '3.13.18'


def test_full_cluster_mode_with_another_python_says_so_before_the_first_stage():
    r = bare('full-cluster')
    r.cluster_pins = _pins('3.13.13')
    r.announce()
    assert len(r.notes) == 1 and len(r.said) == 1
    note = r.notes[0]
    assert 'Python 3.13.13' in note and 'Python 3.13.18' in note and '/provenance/python' in note
    assert 'work/hp/out/cluster_checks.json' in note and 'work/hp/out/cluster_summary.json' in note
    assert '"differs"' in note and 'The run continues and no comparison is changed' in note


def test_full_cluster_mode_with_the_pinned_python_says_nothing():
    r = bare('full-cluster')
    r.cluster_pins = _pins('3.13.18')
    r.announce()
    assert r.notes == [] and r.said == []


def test_other_modes_state_the_python_of_the_cluster_environment_plainly():
    for mode in ('standard', 'cluster-stored'):
        r = bare(mode)
        r.cluster_pins = _pins('3.13.13')
        r.announce()
        assert len(r.notes) == 1
        assert 'Python 3.13.13' in r.notes[0] and 'names Python 3.13.18' in r.notes[0]
        assert 'compared as usual' in r.notes[0] and '"differs"' not in r.notes[0]
        r = bare(mode)
        r.cluster_pins = _pins('3.13.18')
        r.announce()
        assert r.notes == []
        r = bare(mode)                                     # no usable cluster environment: its steps are not rerun
        r.cluster_pins, r.cluster_reason = _pins('3.13.13'), 'the environment of requirements_cluster.txt is not available'
        r.announce()
        assert r.notes == []


def test_another_patch_version_of_the_analysis_python_is_stated_plainly():
    r = bare()
    r.pins = env.against_pins(dict(ENV_INFO, python='3.13.17'), ROOT / 'requirements_analysis.txt', 'analysis')
    r.announce()
    assert r.notes == ['This run uses Python 3.13.17; the environment of the paper is Python 3.13.18 '
                       '(`requirements_analysis.txt`). The run continues and every output is compared as usual; '
                       'the section "Environment" compares the package versions with the pinned ones.']
    assert r.said == ['NOTE: ' + r.notes[0].replace('`', '')]
    assert r.exit_code() == 0                              # a remark, not a failure
    r = bare()
    r.pins = env.against_pins(dict(ENV_INFO), ROOT / 'requirements_analysis.txt', 'analysis')
    r.announce()
    assert r.notes == []


def test_the_python_version_is_not_masked():
    for path in run_mod.PYTHON_RECORDED_IN:
        assert '/provenance/python' not in compare.CLUSTER_MASKS[path]['json']
        stored = json.loads((ROOT / path).read_text(encoding='utf-8'))
        assert stored['provenance']['python'] == '3.13.18'


# ---------------------------------------------------------------- platform facts
X86 = ('processor\t: 0\nvendor_id\t: GenuineIntel\nflags\t\t: fpu vme sse sse2 ssse3 fma cx16 sse4_1 sse4_2 avx '
       'f16c avx2 bmi2\nbugs\t\t:\n')


def test_cpu_flags_from_cpuinfo():
    assert {'fma', 'avx2'} <= env.cpu_flags(X86)
    old = env.cpu_flags(X86.replace(' fma', '').replace(' avx2', ''))
    assert 'fma' not in old and 'avx2' not in old and 'avx' in old
    assert env.cpu_flags('processor\t: 0\nFeatures\t: fp asimd evtstrm\n') is None        # ARM has no flags line
    assert env.cpu_flags('') is None


def test_processor_features_on_this_system(tmp_path):
    p = tmp_path / 'cpuinfo'
    p.write_text(X86, encoding='utf-8')
    got = env.processor_features(p)
    if sys.platform.startswith('linux'):
        assert got == dict(fma=True, avx2=True, source='/proc/cpuinfo')
        p.write_text(X86.replace(' fma', ''), encoding='utf-8')
        assert env.processor_features(p)['fma'] is False
        assert env.processor_features(tmp_path / 'none') == dict(fma=None, avx2=None, source=None)
    else:
        assert got == dict(fma=None, avx2=None, source=None)                # not determined outside Linux


def test_c_library_from_the_probe():
    assert env.c_library(dict(libc=['glibc', '2.41'])) == ('glibc', '2.41')
    assert env.c_library(dict(libc=['', ''])) == (None, None)
    assert env.c_library({}) == (None, None)


def test_probe_reports_c_library_and_check_value():
    info = env.probe(sys.executable)
    assert 'error' not in info
    assert isinstance(info['libc'], list) and len(info['libc']) == 2
    assert info['compiler'] and info['machine']
    assert float.fromhex(info['expm1_check']) == pytest.approx(-0.0955, abs=1e-4)
    assert float.fromhex(env.EXPM1_FMA) != float.fromhex(env.EXPM1_GENERIC)
    assert abs(float.fromhex(env.EXPM1_FMA) - float.fromhex(env.EXPM1_GENERIC)) == pytest.approx(2.0 ** -56)


# ---------------------------------------------------------------- report of an incomplete run
def incomplete_run(processor):
    r = bare()
    r.env_info = dict(ENV_INFO)
    r.pins = env.against_pins(r.env_info, ROOT / 'requirements_analysis.txt', 'analysis')
    r.processor = processor
    r.cluster_reason, r.cluster_info, r.node, r.pandoc = 'not available in this test', r.env_info, None, None
    r.started = run_mod.utc_now()
    for s in r.steps:
        reason = DOWNLOAD_FAILED if 'raw' in s.needs else 'not selected (--only or --skip)'
        r.records[s.id] = r.skip_record(s, reason)
    for rel in steps.RAW_CRYPTIC:
        exp = r.manifest['external'][Path(rel).name]
        r.inputs.append(dict(file=rel, status='failed', detail='no connection', source='no connection',
                             sha256=exp['sha256'], bytes=exp['bytes']))
        r.download_failures.append(dict(file=rel, detail='no connection'))
    r.announce()
    return r


def test_report_of_an_incomplete_run():
    r = incomplete_run(dict(fma=True, avx2=True, source='/proc/cpuinfo'))
    code = r.exit_code()
    assert code == 3
    d = report.build(r, [], None, code)
    assert d['schema'] == 1 and d['exit_status'] == 3 and d['incomplete'] is True
    assert d['steps_not_rerun_download_failed'] == [s.id for s in r.steps if 'raw' in s.needs]
    assert len(d['steps_not_rerun_download_failed']) == 13
    assert [f['file'] for f in d['download_failures']] == steps.RAW_CRYPTIC
    assert d['totals'][compare.IDENTICAL] == d['totals'][compare.WITHIN] == d['totals'][compare.DIFFERS] == 0
    assert d['totals']['not rerun'] == d['totals']['items'] > 0                 # nothing is counted as agreeing
    facts = d['platform_facts']
    assert (facts['c_library'], facts['c_library_version'], facts['python'], facts['architecture']) == \
        ('glibc', '2.41', '3.13.18', 'x86_64')
    assert facts['processor_reports_fma'] is True and facts['processor_reports_avx2'] is True
    assert facts['expm1_check']['found'] == env.EXPM1_FMA
    json.dumps(d)                                                               # everything can be written as JSON

    md = report.markdown(d)
    lines = md.splitlines()
    assert lines[2].startswith('Exit status: 3 (incomplete: a download that the run needed failed')
    assert lines[-1].startswith('Exit status: 3 (incomplete')
    assert '- C library: glibc 2.41; Python 3.13.18; architecture x86_64' in lines
    assert '- Processor reports FMA: yes; AVX2: yes (flags of /proc/cpuinfo)' in lines
    assert 'not rerun (download failed)' in md
    assert 'This run is incomplete: 13 steps (05, 06, 07, 08, 09, 10, 13, 21a, 21b, 21f, 31, 31a, 31b)' in md
    assert any(line.startswith('Note: Download failed for `data/cryptic/') for line in lines)
    assert '\u00b7' not in md and 'reproduced' not in md


def test_report_says_not_determined_where_the_processor_is_not_read():
    r = incomplete_run(dict(fma=None, avx2=None, source=None))
    r.env_info.update(libc=['', ''], compiler='MSC v.1942 64 bit (AMD64)', machine='AMD64')
    md = report.markdown(report.build(r, [], None, r.exit_code()))
    assert '- C library: not determined (Python built with MSC v.1942 64 bit (AMD64)); Python 3.13.18; architecture AMD64' in md
    assert '- Processor reports FMA: not determined; AVX2: not determined (read from /proc/cpuinfo on Linux only)' in md


def test_exit_text():
    assert report.exit_text(dict(exit_status=0)).startswith('no compared output differs')
    assert report.exit_text(dict(exit_status=1)) == 'at least one output differs or one step failed'
    assert report.exit_text(dict(exit_status=3)).startswith('incomplete: a download')
    assert report.exit_text(dict(exit_status=130, interrupted=True)) == 'the run was interrupted'


# ---------------------------------------------------------------- interpreter given on the command line
def test_interpreter_path_is_absolute_and_keeps_links(tmp_path, monkeypatch):
    real = tmp_path / 'base' / 'python3'
    real.parent.mkdir()
    real.write_text('', encoding='utf-8')
    link = tmp_path / 'venv' / 'bin' / 'python'
    link.parent.mkdir(parents=True)
    try:
        link.symlink_to(real)
    except (OSError, NotImplementedError):
        pytest.skip('links cannot be made here')
    monkeypatch.chdir(tmp_path)
    got = run_mod.interpreter_path('venv/bin/python')
    assert got.is_absolute() and got == tmp_path / 'venv' / 'bin' / 'python'       # not the base interpreter
    assert run_mod.interpreter_path(str(link)) == link


def test_interpreter_path_looks_up_a_bare_command_name():
    name = Path(sys.executable).name
    got = run_mod.interpreter_path(name)
    assert got.is_absolute() and got.name == name
    assert run_mod.interpreter_path('no-such-interpreter-here').is_absolute()


# ---------------------------------------------------------------- stored files with converted line ends
def crlf(data):
    return data.replace(b'\n', b'\r\n')


def converted_tree(tmp_path):
    """A small copy of the folder paper/ as a checkout with line-end conversion leaves it, and its manifest."""
    s2 = tmp_path / 'S2'
    (s2 / 'data').mkdir(parents=True)
    (s2 / 'work').mkdir()
    recorded = {'data/a.csv': b'k,v\n1,2\n', 'work/b.py': b'print(1)\n', 'LICENSE': b'MIT\n',
                'data/c.csv.gz': bytes(range(256))}
    for rel, data in recorded.items():
        (s2 / rel).write_bytes(data)
    m = dict(s2_tree={rel: manifest._entry(s2 / rel) for rel in recorded})
    for rel in ('data/a.csv', 'work/b.py'):
        (s2 / rel).write_bytes(crlf(recorded[rel]))
    return s2, m, recorded


def test_converted_line_ends_are_named_and_are_not_a_changed_file(tmp_path):
    s2, m, recorded = converted_tree(tmp_path)
    r = bare()
    r.s2, r.manifest = s2, m
    r.check_reference_tree()
    assert r.line_ends == ['data/a.csv', 'work/b.py'] and r.tree_problems == {}
    assert len(r.notes) == 1 and r.notes[0].startswith('2 stored text files of the folder paper/ have CRLF line ends')
    assert 'core.autocrlf' in r.notes[0] and 'No comparison is changed' in r.notes[0]
    assert any('CRLF' in line for line in r.said) and not any('DIFFERS FROM THE MANIFEST' in line for line in r.said)
    assert r.exit_code() == 0
    for rel, data in recorded.items():                     # the references are the recorded bytes
        assert r.stored_bytes(rel) == data
        assert compare.sha256_bytes(r.stored_bytes(rel)) == m['s2_tree'][rel]['sha256']
    assert (s2 / 'data' / 'a.csv').read_bytes() == crlf(recorded['data/a.csv'])       # the folder is only read


def test_the_scratch_copy_gets_the_recorded_bytes(tmp_path):
    s2, m, recorded = converted_tree(tmp_path)
    r = bare()
    r.s2, r.manifest = s2, m
    r.check_reference_tree()
    r.workdir, r.run, r.raw_paths, r.asset_paths = tmp_path / 'w', tmp_path / 'w' / 'S2_File', {}, {}
    r.copy_tree()
    for rel, data in recorded.items():
        assert (r.run / rel).read_bytes() == data
    assert manifest.verify_tree(r.run, m) == []


def test_a_changed_file_with_crlf_stays_a_changed_file(tmp_path):
    s2, m, recorded = converted_tree(tmp_path)
    (s2 / 'data' / 'a.csv').write_bytes(b'k,v\r\n1,3\r\n')             # other content, CRLF line ends
    (s2 / 'LICENSE').write_bytes(b'MIT\n\n')                           # other content, LF line ends
    r = bare()
    r.s2, r.manifest = s2, m
    r.check_reference_tree()
    assert r.line_ends == ['work/b.py']
    assert sorted(r.tree_problems) == ['LICENSE', 'data/a.csv']
    assert sum('DIFFERS FROM THE MANIFEST' in line for line in r.said) == 2
    assert r.exit_code() == 1
    assert r.stored_bytes('data/a.csv') == b'k,v\r\n1,3\r\n'           # a changed file is never rewritten


def test_this_folder_holds_the_recorded_files():
    r = bare()
    r.check_reference_tree()
    assert r.tree_problems == {}
    assert len(r.notes) == (1 if r.line_ends else 0)       # a remark only after a checkout that converted line ends
    assert r.said[0] == 'checking the stored files of the reproducibility package against the manifest' and len(r.said) == 1 + len(r.notes)
    for rel in r.line_ends[:3] + ['LICENSE']:
        assert compare.sha256_bytes(r.stored_bytes(rel)) == r.manifest['s2_tree'][rel]['sha256']


def test_outputs_are_compared_with_the_recorded_bytes_of_a_converted_reference(tmp_path):
    step = next(s for s in steps.table('standard') if s.name == 'narms_transitions')
    out = next(o for o in step.writes if o.path == steps.EXT_STRATA)
    recorded = manifest.with_lf((ROOT / out.path).read_bytes())
    assert compare.sha256_bytes(recorded) == manifest.load(ROOT)['s2_tree'][out.path]['sha256']
    s2, run = tmp_path / 'S2', tmp_path / 'run'
    for base in (s2, run):
        (base / out.path).parent.mkdir(parents=True)
    (s2 / out.path).write_bytes(crlf(recorded))                         # the folder after a converting checkout
    r = bare()
    r.s2, r.run = s2, run
    r.line_ends = manifest.line_ends_converted(s2, r.manifest, [out.path])
    assert r.line_ends == [out.path]

    (run / out.path).write_bytes(recorded)                              # a rerun that writes the recorded bytes
    assert r.compare_output(step, out, False)['verdict'] == compare.IDENTICAL
    (run / out.path).write_bytes(crlf(recorded))                        # a rerun that writes CRLF, as on Windows
    got = r.compare_output(step, out, False)
    assert got['verdict'] == compare.WITHIN and got['max_relative_difference'] == 0
    changed = recorded.replace(b'2003', b'2093', 1)
    assert changed != recorded
    (run / out.path).write_bytes(changed)                               # a rerun with another value
    assert r.compare_output(step, out, False)['verdict'] == compare.DIFFERS


def test_report_names_the_converted_files(tmp_path):
    r = incomplete_run(dict(fma=True, avx2=True, source='/proc/cpuinfo'))
    r.line_ends = ['data/a.csv', 'work/b.py']
    d = report.build(r, [], None, r.exit_code())
    assert d['reference_tree']['line_ends_converted'] == ['data/a.csv', 'work/b.py']
    assert d['reference_tree']['problems'] == []
    md = report.markdown(d)
    assert '## Stored files with converted line ends' in md and f'2 of the {len(r.manifest["s2_tree"])} stored files' in md
    assert '## Stored files that do not match the manifest' not in md
    r.line_ends = []
    assert 'converted line ends' not in report.markdown(report.build(r, [], None, r.exit_code()))


# ---------------------------------------------------------------- Panel-MIC 3.1.3: full rerun
def test_excluded_output_of_a_full_rerun_has_both_columns_set_back(tmp_path, monkeypatch):
    # the mechanism, for stored outputs computed with another wheel (the earlier 3.0.0 build of the Helios run)
    monkeypatch.setattr(compare, 'STUDY_WHEEL_SHA256', '789d00e4d5bb3e2ea72cdbb1f9ce59f129891094ee4b2dc0435dbc4f831914b6')
    monkeypatch.setattr(compare, 'STUDY_PANEL_MIC_VERSION', '3.0.0')
    r = bare('full-cluster')
    s2_wheel = r.manifest['s2_tree'][steps.WHEEL]['sha256']
    study = compare.STUDY_WHEEL_SHA256
    original = f'n,W,B,panel_mic_version,wheel_sha256\n1,-1,2,3.0.0,{study}\n2,0,3,3.0.0,{study}\n'.encode()
    rerun = original.replace(study.encode(), s2_wheel.encode()).replace(b'3.0.0', env.PANEL_MIC.encode())
    assert env.PANEL_MIC == '3.1.3' and rerun != original
    name = 'cluster_equal.csv'
    r.manifest = dict(r.manifest, excluded_cluster={name: dict(sha256=compare.sha256_bytes(original),
                                                               bytes=len(original))})
    step = next(s for s in r.steps if s.name == 'cluster_exact')
    out = next(o for o in step.writes if o.path == steps.OUT + name)
    p = tmp_path / name
    p.write_bytes(rerun)
    got = r.compare_excluded(step, out, p)
    assert got['verdict'] == compare.IDENTICAL
    assert got['masked_fields'] == ['column wheel_sha256 (2 of 2 rows)', 'column panel_mic_version (2 of 2 rows)']
    p.write_bytes(rerun.replace(b'2,0,3,', b'2,0,4,'))                    # another value differs
    assert r.compare_excluded(step, out, p)['verdict'] == compare.DIFFERS


def test_full_cluster_report_names_both_wheels_and_the_masked_fields(monkeypatch):
    r = incomplete_run(dict(fma=True, avx2=True, source='/proc/cpuinfo'))
    d = report.build(r, [], None, r.exit_code())
    assert d['s2_wheel'] == dict(file=steps.WHEEL, panel_mic='3.1.3',
                                 sha256=r.manifest['s2_tree'][steps.WHEEL]['sha256'])
    d['mode'] = 'full-cluster'
    md = report.markdown(d)
    if d['s2_wheel']['sha256'] == compare.STUDY_WHEEL_SHA256:                 # the stored outputs: wheel of the reproducibility package
        assert ('The stored outputs were computed with the wheel of the reproducibility package, Panel-MIC 3.1.3 (SHA-256 '
                f'{compare.STUDY_WHEEL_SHA256}), so of the fields that record the Panel-MIC version, the wheel and '
                'the computer only those of the computer can differ. Exactly these fields were not compared:') in md
    # stored outputs computed with another wheel (the earlier 3.0.0 build of the Helios run)
    monkeypatch.setattr(compare, 'STUDY_WHEEL_SHA256', '789d00e4d5bb3e2ea72cdbb1f9ce59f129891094ee4b2dc0435dbc4f831914b6')
    monkeypatch.setattr(compare, 'STUDY_PANEL_MIC_VERSION', '3.0.0')
    md = report.markdown(d)
    assert ('The stored outputs were computed with an earlier build of the Panel-MIC 3.0.0 wheel (SHA-256 '
            f'{compare.STUDY_WHEEL_SHA256}); the wheel of the reproducibility package is Panel-MIC 3.1.3 (SHA-256 '
            f'{d["s2_wheel"]["sha256"]}), which gives the same thresholds, so only the fields that record the '
            'Panel-MIC version, the wheel and the computer cannot be equal. Exactly these fields were not '
            'compared:') in md
    assert '- `work/hp/out/cluster_mc.csv`: column panel_mic_version; column wheel_sha256' in md
    assert '- the eight outputs that are not part of the reproducibility package: columns wheel_sha256 and panel_mic_version' in md


# ---------------------------------------------------------------- max_rel_diff of the preflight self-test
# stored: the computer of the run of the study (Helios); other: the Colab runtime of the earlier run
STORED_RESIDUAL, OTHER_RESIDUAL = 4.0296964629513265e-15, 2.9884143064568506e-15


def selftest_run(tmp_path, mode='standard', **changes):
    """A Runner whose scratch copy holds the self-test record of a rerun: the stored one with changes."""
    r = bare(mode)
    r.run = tmp_path / 'run'
    stored = json.loads((ROOT / compare.SELFTEST_FILE).read_text(encoding='utf-8'))
    assert stored['selftest']['max_rel_diff'] == STORED_RESIDUAL and stored['selftest']['tolerance'] == 1e-10
    return r, stored, dict(stored['selftest'], **changes)


def embedded_selftest(r, record):
    step = steps.PREFLIGHT
    written, stored, pointer, measured = next(e for e in step.embedded if e[0] == 'cluster_store/check_selftest.json')
    p = r.run / written
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(record), encoding='utf-8')
    return r.compare_embedded(step, written, stored, pointer, measured)


def test_selftest_is_identical_when_only_max_rel_diff_differs(tmp_path):
    r, _, record = selftest_run(tmp_path, max_rel_diff=OTHER_RESIDUAL)
    got = embedded_selftest(r, record)
    assert got['verdict'] == compare.IDENTICAL
    assert got['values_compared'] == 5 and got['values_differing_within_tolerance'] == 0 and got['values_differing'] == 0
    assert got['max_relative_difference'] == 0.0 and got['first_difference'] is None
    assert got['notes'] == [f'the field max_rel_diff (value {OTHER_RESIDUAL!r}) was checked against its tolerance (1e-12) and '
                            f'not against the stored value ({STORED_RESIDUAL!r}), because it measures the rounding of '
                            'the computer that ran the self-test, as the platform string names that computer']
    r.records = {'32': dict(status='ok', reason=None, items=[got])}
    assert r.exit_code() == 0
    r2, _, same = selftest_run(tmp_path)                                  # the value of the original computer
    assert embedded_selftest(r2, same)['verdict'] == compare.IDENTICAL


def test_report_states_in_one_line_why_max_rel_diff_was_not_compared(tmp_path):
    r, _, record = selftest_run(tmp_path, max_rel_diff=OTHER_RESIDUAL)
    item = embedded_selftest(r, record)
    r = incomplete_run(dict(fma=True, avx2=True, source='/proc/cpuinfo'))
    rec = r.skip_record(steps.PREFLIGHT, 'x')
    rec.update(status='ok', reason=None, evidence=steps.FROM_RAW, items=[item])
    r.records['32'] = rec
    md = report.markdown(report.build(r, [], None, r.exit_code()))
    lines = [line for line in md.splitlines() if line.startswith('- `cluster_store/check_selftest.json` (step 32)')]
    assert lines == ['- `cluster_store/check_selftest.json` (step 32): identical. The field max_rel_diff (value '
                     f'{OTHER_RESIDUAL!r}) was checked against its tolerance (1e-12) and not against the stored value '
                     f'({STORED_RESIDUAL!r}), because it measures the rounding of the computer that ran the self-test, '
                     'as the platform string names that computer.']


@pytest.mark.parametrize('value', [2e-12, 5e-11, 1e-9, float('nan'), float('inf'), -1e-15, '3e-15', True, None])
def test_selftest_fails_when_max_rel_diff_is_above_its_tolerance_or_not_a_number(tmp_path, value):
    r, _, record = selftest_run(tmp_path, max_rel_diff=value)
    got = embedded_selftest(r, record)
    assert got['verdict'] == compare.DIFFERS and got['values_differing'] == 1
    assert got['first_difference'].startswith('max_rel_diff (largest relative difference between the values '
                                              'recomputed in this run and work/hp/out/cluster_selftest_ref.csv)')
    assert 'notes' not in got
    r.records = {'32': dict(status='ok', reason=None, items=[got])}
    assert r.exit_code() == 1


def test_selftest_at_its_tolerance_passes(tmp_path):
    r, _, record = selftest_run(tmp_path, max_rel_diff=compare.TOL_REL)
    assert embedded_selftest(r, record)['verdict'] == compare.IDENTICAL


@pytest.mark.parametrize('field,value', [('passed', False), ('rows', 159), ('thresholds_identical', False),
                                         ('tolerance', 1e-9)])
def test_other_selftest_fields_are_still_compared_exactly(tmp_path, field, value):
    r, _, record = selftest_run(tmp_path, max_rel_diff=OTHER_RESIDUAL, **{field: value})
    got = embedded_selftest(r, record)
    assert got['verdict'] == compare.DIFFERS and got['first_difference'].startswith('/' + field)


def test_selftest_without_a_tolerance_fails(tmp_path):
    r, _, record = selftest_run(tmp_path, max_rel_diff=OTHER_RESIDUAL)
    del record['tolerance']
    assert embedded_selftest(r, record)['verdict'] == compare.DIFFERS


def full_cluster_checks(r, new):
    step = next(s for s in r.steps if s.name == 'cluster_exact')
    out = next(o for o in step.writes if o.path == compare.SELFTEST_FILE)
    p = r.run / out.path
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(new, indent=1), encoding='utf-8')
    return step, out


def test_full_cluster_masks_max_rel_diff_and_still_judges_it(tmp_path):
    r, stored, record = selftest_run(tmp_path, 'full-cluster', max_rel_diff=OTHER_RESIDUAL)
    prov = dict(stored['provenance'], panel_mic=env.PANEL_MIC, wheel=steps.WHEEL, platform='Linux-6.8.0-x86_64-with-glibc2.41',
                wheel_sha256=r.manifest['s2_tree'][steps.WHEEL]['sha256'])
    new = dict(stored, provenance=prov, selftest=record)
    step, out = full_cluster_checks(r, new)
    got = r.compare_output(step, out, True)
    assert got['verdict'] == compare.IDENTICAL
    assert '/selftest/max_rel_diff' in got['masked_fields'] and '/provenance/platform' in got['masked_fields']
    assert any(n.startswith(f'the field max_rel_diff (value {OTHER_RESIDUAL!r}) was checked against its tolerance (1e-12)')
               for n in got['notes'])
    # the same file without the masks of the full mode: max_rel_diff is then a value within tolerance
    assert r.compare_output(step, out, False)['verdict'] == compare.DIFFERS          # the provenance differs
    for value in (2e-12, 1e-9, float('nan')):
        new = dict(stored, provenance=prov, selftest=dict(record, max_rel_diff=value))
        full_cluster_checks(r, new)
        got = r.compare_output(step, out, True)
        assert got['verdict'] == compare.DIFFERS and got['values_differing'] == 1
        assert got['first_difference'].startswith('max_rel_diff (largest relative difference')
    new = dict(stored, provenance=prov, selftest=dict(record, passed=False))
    full_cluster_checks(r, new)
    assert r.compare_output(step, out, True)['verdict'] == compare.DIFFERS
    full_cluster_checks(r, dict(stored, provenance=prov, selftest='missing'))
    assert r.compare_output(step, out, True)['verdict'] == compare.DIFFERS


def test_full_cluster_report_says_max_rel_diff_is_checked_against_its_tolerance():
    r = incomplete_run(dict(fma=True, avx2=True, source='/proc/cpuinfo'))
    d = report.build(r, [], None, r.exit_code())
    d['mode'] = 'full-cluster'
    md = report.markdown(d)
    assert ('- `work/hp/out/cluster_checks.json`: value at /provenance/panel_mic; value at /provenance/wheel; value at '
            '/provenance/wheel_sha256; value at /provenance/platform; value at /selftest/max_rel_diff (the largest '
            'relative difference of the self-test depends on the computer and is checked against its tolerance '
            'instead)') in md
    assert '- `work/hp/out/cluster_summary.json`: value at /provenance/panel_mic; value at /provenance/wheel; value at ' \
           '/provenance/wheel_sha256; value at /provenance/platform\n' in md


def test_report_names_the_build_of_the_c_library_not_its_version_alone():
    r = incomplete_run(dict(fma=True, avx2=True, source='/proc/cpuinfo'))
    md = report.markdown(report.build(r, [], None, r.exit_code()))
    assert 'the build of the C library and the processor decide the result, not the version number of the library' in md
    assert 'AlmaLinux 9.9 build of glibc 2.34 (2.34-290.el9_9) returned -0x1.8726ff57ab5dfp-4' in md
    assert 'the builds 2.34-125.el9_5.8 and 2.28 (RHEL 8) returned -0x1.8726ff57ab5e0p-4' in md


def test_the_steps_run_without_pythonpath_or_pythonsafepath(tmp_path, monkeypatch):
    # the analysis scripts import the modules next to them, which PYTHONSAFEPATH keeps off sys.path
    monkeypatch.setenv('PYTHONSAFEPATH', '1')
    monkeypatch.setenv('PYTHONPATH', str(tmp_path))
    e = env.child_environment(tmp_path, [])
    assert 'PYTHONSAFEPATH' not in e and 'PYTHONPATH' not in e


def test_the_driver_starts_with_pythonsafepath_from_another_folder(tmp_path):
    import os
    import subprocess
    e = dict(os.environ, PYTHONSAFEPATH='1')
    e.pop('PYTHONPATH', None)
    p = subprocess.run([sys.executable, str(ROOT / 'reproduce.py'), '--version'], cwd=tmp_path, env=e,
                       capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    assert p.stdout.strip() == run_mod.__version__
