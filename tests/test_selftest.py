"""panel-mic selftest: the installation against reference files made
outside Panel-MIC (thresholds from R's qbeta; written readings from an oracle that imports nothing from Panel-MIC), the
installed files against the installation record, the dated record, the command line, and the generated documents."""
import hashlib
import importlib.util
import json
import subprocess
import sys
from importlib import metadata
from pathlib import Path

import pytest

from panel_mic import __version__, selftest, shared
from panel_mic.cli import main

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = ROOT / 'src' / 'panel_mic' / 'reference'
DATE = '2026-12-09'
EPOCH = '1796774400'
HEADER = '"p","alpha","n","within","above"\n'
NOTATION_HEADER = 'case,context,text,interpretation,outcome,operator,value,second,why\n'


def tool(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'tools' / f'{name}.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope='module')
def result():
    """One real run of the self-test of this installation (about half a minute)."""
    return selftest.run(DATE)


# ---------------------------------------------------------------- the real run

def test_the_installation_passes(result):
    assert result['result'] == 'PASS'
    t, n, f = result['thresholds'], result['notation'], result['files']
    assert (t['rows'], t['values'], t['differences'], t['state']) == (30000, 60000, [], 'same')
    assert (len(n['cases']), n['differences'], n['state']) == (130, [], 'same')
    assert t['sha256'] == shared.SELFTEST['thresholds']['sha256']
    assert n['sha256'] == shared.SELFTEST['notation']['sha256']
    assert f['differences'] == [] and f['compared'] is bool(selftest.installation())


def test_the_record(result):
    lines = result['text'].split('\n')
    assert result['text'].endswith('\n') and '\r' not in result['text']
    files = len(result['files']['files'])
    installed = 'wheel' if result['files']['compared'] else 'editable'
    files_text = f'0 of {files} differ' if installed == 'wheel' else f'{files} listed, not compared'
    assert lines[:11] == [
        'Panel-MIC self-test record', f'Date: {DATE}', f'Panel-MIC: version {__version__}',
        f'Python: {result["python"]} ({result["implementation"]})',
        f'Operating system: {result["system"]} {result["release"]} ({result["machine"]})',
        shared.SELFTEST_TEMPLATES['installed.' + installed], 'Result: PASS',
        f'Thresholds: 0 of 60,000 differ. Reading notation: 0 of 130 differ. Installed files: {files_text}.',
        "It supports your laboratory's own validation of the software; it is not a certification.", '',
        '1 Decision thresholds']
    assert lines[11] == ('Reference file: r_thresholds.csv, SHA-256 '
                         'ec4f84df1eb8e4576338d9f831a053e2ab694092b6394546c86fe8735bd83656; the file shipped with this '
                         'version')
    assert lines[12] == ('Made outside Panel-MIC with R version 4.2.3 (2023-03-15), base qbeta by the script '
                         'cp_thresholds.R (SHA-256 c47d9bf5fe36d71a136a9b059036a7e3dcd183c2cd80f022b6ad8d0bcc8177e3).')
    assert lines[13].startswith('Compared: 30,000 rows (n 1 to 5,000; MIC90, P95 and P99; two-sided 95% and 90%), '
                                '60,000 thresholds')
    assert lines[14:20] == ['Differences: 0', '', '2 Reading notation', lines[17], lines[18], 'Differences: 0']
    assert lines[18].startswith('Compared: 130 written readings')
    listed = [line for line in lines if line.endswith(('  panel_mic/swin.py', '  panel_mic/reference/r_thresholds.csv'))]
    sha = hashlib.sha256((REFERENCE / 'r_thresholds.csv').read_bytes()).hexdigest()
    assert f'{sha}  panel_mic/reference/r_thresholds.csv' in listed
    paths = [line.split('  ', 1)[1] for line in lines[lines.index('3 Installed files') + 2:] if line]
    assert paths == sorted(paths) and all(p.startswith('panel_mic/') for p in paths)
    assert not any('__pycache__' in p or p.endswith('.pyc') for p in paths)


def test_every_case_of_the_reference_is_read_as_the_reference_says(result):
    for case in result['notation']['cases']:
        assert case['mine'] == case['ref'], case
    reading = next(c for c in result['notation']['cases'] if c['text'] == '=>2/38')
    assert selftest.outcome_text(reading['mine']) == 'MIC ≥2/38 mg/L'
    assert selftest.outcome_text(('reading', '=', '0.5', '', '')) == 'MIC 0.5 mg/L'
    assert selftest.outcome_text(('missing', '', '', '', '')) == 'no reading (not counted in n)'
    assert selftest.outcome_text(('refused', '', '', '', 'excel_error')) == 'not read: a spreadsheet formula error'


# ---------------------------------------------------------------- failures, with small reference files

def test_differences_in_the_thresholds():
    from panel_mic.wording import _B, _W
    w40, b40, w50, b50 = _W(40, .9, .025, 1), _B(40, .9, .025, 1), _W(50, .9, .025, 1), _B(50, .9, .025, 1)
    data = (HEADER + f'0.9,0.025,1,-1,2\n0.9,0.025,40,{w40 + 1},{b40}\n0.9,0.025,50,{w50},{b50 + 1}\n'
            f'0.9,0.025,30,-1,31\n0.95,0.05,100,{_W(100, .95, .05, 1)},{_B(100, .95, .05, 1)}\n').encode()
    check = selftest.check_thresholds(data)
    assert check['state'] == 'different' and check['rows'] == 5 and check['values'] == 10
    assert [(d['n'], d['which'], d['mine'], d['ref']) for d in check['differences']] == [
        (40, 'within', w40, w40 + 1), (50, 'above', b50, b50 + 1), (30, 'above', 8, 31)]
    result = selftest.run(DATE, thresholds=data, notation=(REFERENCE / 'reading_notation.csv').read_bytes(),
                          files={'compared': False, 'files': [], 'differences': []})
    lines = result['text'].split('\n')
    assert result['result'] == 'FAIL' and lines[6] == 'Result: FAIL'
    assert lines[7].startswith('Thresholds: 3 of 10 differ. Reading notation: 0 of 130 differ.')
    assert lines[11] == (f'Reference file: r_thresholds.csv, SHA-256 {hashlib.sha256(data).hexdigest()}; DIFFERENT '
                         'from the file shipped with this version (SHA-256 '
                         'ec4f84df1eb8e4576338d9f831a053e2ab694092b6394546c86fe8735bd83656)')
    assert lines[15:18] == [
        f'MIC90, two-sided 95%, n = 40: the largest A + M within the panel is {w40} here and {w40 + 1} in the '
        'reference.',
        f'MIC90, two-sided 95%, n = 50: the smallest A above the panel is {b50} here and {b50 + 1} in the reference.',
        'MIC90, two-sided 95%, n = 30: the smallest A above the panel is 8 here and 31 in the reference.']


@pytest.mark.parametrize('data', [None, b'\xff\xfe', b'p,alpha\n', HEADER.encode() + b'0.9,0.025,1,-1\n',
                                  HEADER.encode() + b'0.9,0.025,one,-1,2\n', b'', b'"p\n',
                                  b'"' + b'x' * 200000 + b'"\n'])
def test_a_threshold_file_that_is_missing_or_unreadable(data, monkeypatch):
    check = selftest.check_thresholds(data)
    assert check['state'] == 'missing' and check['rows'] == 0 and check['differences'] == []
    expected = shared.SELFTEST['thresholds']['sha256']
    assert check['sha256'] == (expected if data is None else hashlib.sha256(data).hexdigest())
    monkeypatch.setattr(selftest, 'reference_bytes', lambda name: data)   # both reference files as these bytes
    result = selftest.run(DATE, files={'compared': False, 'files': [], 'differences': []})
    assert result['result'] == 'FAIL' and result['text'].count('MISSING or unreadable') == 2


def test_differences_in_the_notation():
    rows = [NOTATION_HEADER] + [f'{k},table,"""{k}""",null,reading,=,1.0,,\n' for k in range(1, 26)]
    rows.append('26,swin,"""R""","""RESIST""",missing,,,,\n')
    check = selftest.check_notation(''.join(rows).encode())
    assert check['state'] == 'different' and len(check['cases']) == 26 and len(check['differences']) == 25
    first = check['differences'][0]
    assert first['mine'] == ('reading', '=', '1.0', '', '') == first['ref'] or first['case'] == 2
    lines = selftest.record_text(dict(selftest.run(DATE, thresholds=(HEADER + '0.9,0.025,1,-1,2\n').encode(),
                                                   notation=''.join(rows).encode(),
                                                   files={'compared': False, 'files': [], 'differences': []}))).split(
        '\n')
    start = lines.index('2 Reading notation')
    assert lines[start + 3] == 'Differences: 25'
    assert lines[start + 4] == 'Case 2 (table), "2": read here as MIC 2 mg/L; the reference says MIC 1 mg/L.'
    assert lines[start + 24] == 'and 5 more.'
    last = selftest.check_notation((NOTATION_HEADER + '1,swin,"""R""","""RESIST""",missing,,,,\n').encode())
    text = selftest.record_text(selftest.run(DATE, thresholds=(HEADER + '0.9,0.025,1,-1,2\n').encode(),
                                             notation=(NOTATION_HEADER + '1,swin,"""R""","""RESIST""",missing,,,,\n'
                                                       ).encode(), files={'compared': False, 'files': [],
                                                                          'differences': []}))
    assert last['differences'][0]['mine'] == ('refused', '', '', '', 'interpretation')
    assert ('Case 1 (Sensititre export), "R": read here as not read: an interpretation (S, I or R), not an MIC; the '
            'reference says no reading (not counted in n).') in text


@pytest.mark.parametrize('row', ['1,table,"""a""",null,maybe,,,,\n', '1,table,not json,null,missing,,,,\n',
                                 '1,table,"""a""",null,refused,,,,unknown\n', 'x,table,"""a""",null,missing,,,,\n',
                                 '1,table,"""a""",null,reading,!,1.0,,\n'])
def test_a_notation_file_that_cannot_be_read(row):
    check = selftest.check_notation((NOTATION_HEADER + row).encode())
    assert check['state'] == 'missing' and check['cases'] == [] and check['differences'] == []


def test_more_than_twenty_threshold_differences():
    data = (HEADER + ''.join(f'0.9,0.025,{n},5,{n + 1}\n' for n in range(1, 31))).encode()
    text = selftest.run(DATE, thresholds=data, notation=(REFERENCE / 'reading_notation.csv').read_bytes(),
                        files={'compared': False, 'files': [], 'differences': []})['text']
    lines = text.split('\n')
    k = len(selftest.check_thresholds(data)['differences'])
    assert k > 30 and lines.index(f'and {k - 20} more.') == lines.index(f'Differences: {k}') + 21


def test_worker_processes_give_the_differences_of_one_process(monkeypatch):
    rows = selftest._rows((REFERENCE / 'r_thresholds.csv').read_bytes(), selftest.THRESHOLD_HEADER)[:2400]
    values = [(float(p), float(a), int(n), int(w) + (int(n) % 400 == 0), int(b)) for p, a, n, w, b in rows]
    alone = selftest.threshold_differences(values)
    assert [d['n'] for d in alone] == [400, 800, 1200, 1600, 2000, 2400]
    assert selftest._differences(values, workers=3) == alone
    assert selftest._differences(values[:999], workers=8) == selftest.threshold_differences(values[:999])

    def refused(**kw):
        raise OSError('no processes here')
    monkeypatch.setattr(selftest, 'ProcessPoolExecutor', refused)
    assert selftest._differences(values, workers=3) == alone


# ---------------------------------------------------------------- the installed files

class FakeHash:
    def __init__(self, mode, value):
        self.mode, self.value = mode, value


class FakeFile:
    def __init__(self, path, mode=None, digest=None):
        self.path = path
        self.hash = None if mode is None else FakeHash(mode, digest)

    def as_posix(self):
        return self.path


class FakeDistribution:
    def __init__(self, files, folder):
        self.files, self.folder = files, folder

    def locate_file(self, path):
        return self.folder


def record_hash(path):
    import base64
    return base64.urlsafe_b64encode(hashlib.sha256(path.read_bytes()).digest()).rstrip(b'=').decode()


def test_a_wheel_installation_is_compared_file_by_file(monkeypatch):
    folder = Path(selftest.__file__).resolve().parent
    files = selftest._listed(folder)
    entries = [FakeFile(name, 'sha256', record_hash(path)) for name, path in files.items()]
    entries[0] = FakeFile(entries[0].path, 'sha256', record_hash(folder / 'shared.py'))   # changed
    entries[1] = FakeFile(entries[1].path, 'md5', entries[1].hash.value)                    # not a SHA-256
    del entries[2]                                                                           # not in the record
    entries += [FakeFile('panel_mic/gone.py', 'sha256', 'AAAA'), FakeFile('panel_mic/no_hash.py'),
                FakeFile('panel_mic-3.1.0.dist-info/RECORD')]
    dist = FakeDistribution(entries, folder)
    monkeypatch.setattr(metadata, 'distribution', lambda name: dist)
    found = selftest.installation()
    assert found[0] is dist and 'panel_mic/no_hash.py' not in [e.as_posix() for e in found[1]]
    check = selftest.check_files()
    names = list(files)
    assert check['compared'] and len(check['files']) == len(files)
    assert sorted(check['differences']) == sorted([
        f'{names[0]}: SHA-256 {hashlib.sha256(files[names[0]].read_bytes()).hexdigest()} here, '
        f'{hashlib.sha256((folder / "shared.py").read_bytes()).hexdigest()} in the installation record.',
        f'{names[1]}: SHA-256 {hashlib.sha256(files[names[1]].read_bytes()).hexdigest()} here, '
        f'{selftest._hex(entries[1].hash.value)} in the installation record.',
        f'{names[2]}: not in the installation record.', 'panel_mic/gone.py: missing.'])
    text = selftest.record_text(selftest.run(DATE, thresholds=(HEADER + '0.9,0.025,1,-1,2\n').encode(),
                                             notation=b'', files=check))
    assert 'Installed files: compared with the installation record written by pip' in text
    assert f'by path; compared with the installation record: 4 differ' in text
    assert f'Installed files: 4 of {len(files)} differ.' in text


def test_installations_without_a_record_of_this_package(monkeypatch, tmp_path):
    folder = Path(selftest.__file__).resolve().parent

    def absent(name):
        raise metadata.PackageNotFoundError(name)
    monkeypatch.setattr(metadata, 'distribution', absent)
    assert selftest.installation() is None and not selftest.check_files()['compared']
    monkeypatch.setattr(metadata, 'distribution', lambda name: FakeDistribution(None, folder))
    assert selftest.installation() is None
    elsewhere = FakeDistribution([FakeFile('panel_mic/x.py', 'sha256', 'AAAA')], tmp_path)
    monkeypatch.setattr(metadata, 'distribution', lambda name: elsewhere)
    assert selftest.installation() is None


def test_the_reference_files_of_the_package():
    assert selftest.reference_bytes('absent.csv') is None
    for name, key in (('r_thresholds.csv', 'thresholds'), ('reading_notation.csv', 'notation')):
        data = selftest.reference_bytes(name)
        assert hashlib.sha256(data).hexdigest() == shared.SELFTEST[key]['sha256']
    script = (REFERENCE / 'cp_thresholds.R').read_bytes()
    assert hashlib.sha256(script).hexdigest() == shared.SELFTEST['thresholds']['script_sha256']


# ---------------------------------------------------------------- the command line

@pytest.fixture
def folder(tmp_path, monkeypatch, result):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('SOURCE_DATE_EPOCH', EPOCH)
    monkeypatch.setattr(selftest, 'run', lambda date: dict(result, date=date))
    return tmp_path


def run(capsys, *argv):
    try:
        code = main(list(argv))
    except SystemExit as exc:
        code = exc.code
    out = capsys.readouterr()
    return code, out.out, out.err


def test_the_command_writes_the_dated_record(folder, capsys, result):
    code, out, err = run(capsys, 'selftest')
    name = f'panel-mic-selftest-{__version__}-{DATE}.txt'
    assert code == 0 and (folder / name).read_text(encoding='utf-8') == result['text']
    assert out == '\n'.join(result['text'].split('\n')[:9]) + '\n'
    assert err.splitlines() == [shared.STDERR['selftest.running'], f'Panel-MIC: wrote {name}']
    code, out, err = run(capsys, 'selftest')
    assert code == 2 and out == '' and err == (f'Panel-MIC: {name} already exists, and Panel-MIC never overwrites a '
                                               'file. Move the old record, or name another file with --output FILE.\n')
    code, out, err = run(capsys, '--output', 'mine.txt', 'selftest')
    assert code == 0 and (folder / 'mine.txt').is_file()
    code, out, err = run(capsys, 'selftest', '--output', 'mine.txt')
    assert code == 2 and 'already exists' in err
    code, out, err = run(capsys, 'selftest', '--output', 'nofolder/x.txt')
    assert code == 2 and 'does not exist' in err


def test_a_failing_self_test_exits_with_1(folder, capsys, monkeypatch, result):
    monkeypatch.setattr(selftest, 'run', lambda date: dict(result, result='FAIL', text='Result: FAIL\n'))
    code, out, err = run(capsys, 'selftest', '--output', 'record.txt')
    assert code == 1 and (folder / 'record.txt').read_text(encoding='utf-8') == 'Result: FAIL\n'


@pytest.mark.parametrize('argv,message', [
    (['selftest', 'readings.csv'], 'selftest takes no file (readings.csv). Run panel-mic selftest, or panel-mic '
                                   'selftest --output FILE.'),
    (['selftest', '--independent-isolates'], '--independent-isolates does not apply to selftest. Run panel-mic '
                                             'selftest, or panel-mic selftest --output FILE.'),
    (['selftest', '--design-effect', '0'], '--design-effect does not apply to selftest.'),
    (['selftest', '--open'], '--open does not apply to selftest.'),
    (['selftest', '--table', 'x.xlsx'], '--table does not apply to selftest.'),
    (['analyse'], shared.CLI_MESSAGES['argument.missing']),
    (['analyse', '--bogus'], shared.CLI_MESSAGES['argument.missing']),
    (['template'], shared.CLI_MESSAGES['argument.missing'])])
def test_command_lines_that_cannot_run(folder, capsys, argv, message):
    code, out, err = run(capsys, *argv)
    assert code == 2 and out == '' and err.startswith('Panel-MIC: ' + message)
    assert not list(folder.iterdir())


def test_the_help_names_the_command():
    lines = shared.HELP.split('\n')
    assert '       panel-mic selftest [--output FILE]' in lines
    at = lines.index('  selftest              compare this installation with reference values made')
    assert lines[at + 1] == '                        outside Panel-MIC and write a dated record'
    assert all(len(line) <= 78 for line in lines)


# ---------------------------------------------------------------- the tools that make the reference and the documents

def test_the_notation_reference_comes_from_an_oracle_that_imports_nothing_of_panel_mic():
    source = (ROOT / 'tools' / 'make_notation_cases.py').read_text(encoding='utf-8')
    imports = [line for line in source.split('\n') if line.startswith(('import ', 'from '))]
    assert imports == ['import csv', 'import hashlib', 'import io', 'import json', 'import sys',
                       'from pathlib import Path']
    oracle = tool('make_notation_cases')
    assert oracle.table().encode('utf-8') == (REFERENCE / 'reading_notation.csv').read_bytes()
    done = subprocess.run([sys.executable, '-I', str(ROOT / 'tools' / 'make_notation_cases.py'), '--check'],
                          capture_output=True, text=True, encoding='utf-8')
    assert done.returncode == 0 and done.stdout.startswith('same as')


def test_the_generated_documents_are_current(result):
    maker = tool('make_validation')
    validation, readings = maker.documents(result)
    def fixed(text):
        # the end of the paragraph on installed files depends on the installation of this run (editable or from a wheel)
        return [line.split(' is found. ')[0] if line.startswith('Installed files. ') else line for line in maker._compared(text)]

    for path, text in ((ROOT / 'docs' / 'VALIDATION.md', validation), (ROOT / 'docs' / 'READINGS.md', readings)):
        assert fixed(path.read_text(encoding='utf-8')) == fixed(text), path.name
    assert '| "=>2/38" | MIC ≥2/38 mg/L |' in readings
    assert '| "␣=␣␣␣␣␣␣␣8", interpretation SUSC | MIC 8 mg/L |' in readings
    assert '| (empty cell), interpretation NOMIC | no reading (not counted in n) |' in readings
    assert '| "nan", interpretation (empty) | no reading (not counted in n) |' in readings
    assert '| "[no-break space]0.5[no-break space]" | MIC 0.5 mg/L |' in readings
    assert '| "not[tab]tested" | no reading (not counted in n) |' in readings
    assert "It supports your laboratory's own validation of the software; it is not a certification." in validation
    for text in (validation, readings):
        assert '/home/' not in text and '`0' not in text


def test_the_documents_refuse_a_forbidden_word(result):
    maker = tool('make_validation')
    bad = dict(result, version='certif' + 'ied')
    with pytest.raises(ValueError, match='forbidden'):
        maker.documents(bad)


def test_reference_rows_with_cr_line_ends():
    """A reference file whose lines end in CR alone (an old Mac editor) gives the same rows as with CR LF or LF: the
    CSV reader gets the text with its line ends untouched (newline='')."""
    data = selftest.reference_bytes(shared.SELFTEST['notation']['file'])
    lf = data.replace(b'\r\n', b'\n')
    rows = selftest._rows(lf, selftest.NOTATION_HEADER)
    assert rows is not None and len(rows) == 130
    assert selftest._rows(lf.replace(b'\n', b'\r'), selftest.NOTATION_HEADER) == rows
    assert selftest._rows(lf.replace(b'\n', b'\r\n'), selftest.NOTATION_HEADER) == rows
