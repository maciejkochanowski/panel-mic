"""docs/GUIDE.md: its commands run and print what it shows, and its tables name the real columns, options and reasons."""
import os
import re
import shlex
import shutil
from pathlib import Path

import pytest

from panel_mic import lab_table, table_input
from panel_mic.cli import main

ROOT = Path(__file__).resolve().parents[1]
GUIDE = (ROOT/'docs'/'GUIDE.md').read_text(encoding='utf-8')
BLOCKS = re.findall(r'^```(\w*)\n(.*?)^```', GUIDE, flags=re.S | re.M)
RUNS = [(code, BLOCKS[i + 1][1] if i + 1 < len(BLOCKS) and BLOCKS[i + 1][0] == 'text' else None)
        for i, (lang, code) in enumerate(BLOCKS) if lang == 'sh']


def section(title):
    return re.search(rf'^#+ {re.escape(title)}\n(.*?)(?=^#|\Z)', GUIDE, flags=re.S | re.M).group(1)


def first_cells(text):
    return [row.split('|')[1].strip() for row in text.splitlines() if row.startswith('| ') and not row.startswith('|---')][1:]


@pytest.fixture
def folder(tmp_path, monkeypatch):
    shutil.copytree(ROOT/'examples', tmp_path/'examples')
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('SOURCE_DATE_EPOCH', '1796774400')   # the reports shown in the guide are dated 9 December 2026
    return tmp_path


@pytest.mark.parametrize('code,shown', RUNS)
def test_commands_print_what_the_guide_shows(code, shown, folder, capsys):
    """A shown output is the whole output, its first lines when it ends with '...', or, when it also starts with
    '...', lines that appear together somewhere in the output. The guide shows the outputs of a POSIX system: on
    Windows a listed path is compared with / for \\, and a report (its line To reproduce writes the paths with
    backslashes, in quotes) is not compared."""
    if os.name == 'nt' and shown is not None and 'To reproduce:' in shown:
        pytest.skip('the report of the guide holds the line To reproduce as a POSIX system writes it')
    for line in code.strip().splitlines():
        assert line.startswith('panel-mic ')
        assert main(shlex.split(line)[1:]) == 0
    if shown is not None:
        out, want = capsys.readouterr().out.splitlines(), shown.rstrip('\n').splitlines()
        if os.name == 'nt':
            out = [line.replace('\\', '/') for line in out]
        head, tail = want[0] == '...', want[-1] == '...'
        want = want[head:len(want) - tail]
        if head:
            assert any(out[k:k + len(want)] == want for k in range(len(out) - len(want) + 1)), want
        else:
            assert (out[:len(want)] if tail else out) == want


def test_results_table_columns(folder):
    assert main(['analyse', 'examples/lab/narms_batch_demo.csv', '--panels', 'examples/lab/narms_batch_demo_panels.json',
                 '--iid', '--table', 'results.tsv']) == 0
    header = (folder/'results.tsv').read_text(encoding='utf-8').splitlines()[0].split('\t')
    documented = [name.strip('`') for cell in first_cells(section('Columns of the results table')) for name in cell.split(', ')]
    assert sorted(documented) == sorted(header)


def test_refusal_reasons():
    source = ''.join(Path(module.__file__).read_text(encoding='utf-8') for module in (lab_table, table_input))
    raised = set(re.findall(r"(?:ValidationError\(|issues\[|problems\[)['\"]([A-Z_]+)['\"]", source))
    documented = {cell.strip('`') for cell in first_cells(section('When a group is refused')) if re.fullmatch(r'`[A-Z_]+`', cell)}
    assert documented == raised


def test_options_exist(capsys):
    with pytest.raises(SystemExit):
        main(['--help'])
    usage = capsys.readouterr().out
    for option in set(re.findall(r'`(--[a-z-]+)', GUIDE)):
        assert option in usage, option


def test_images_and_links():
    for image in re.findall(r'!\[[^\]]*\]\(([^)]+)\)', GUIDE):
        assert (ROOT/'docs'/image).is_file(), image
    slugs = {re.sub(r'[^\w\- ]', '', h.lower()).replace(' ', '-') for h in re.findall(r'^#+ (.+)$', GUIDE, flags=re.M)}
    for anchor in re.findall(r'\]\(#([^)]+)\)', GUIDE):
        assert anchor in slugs, anchor
    for page in re.findall(r'\]\(([A-Z]+\.md)\)', GUIDE):
        assert (ROOT/'docs'/page).is_file(), page
