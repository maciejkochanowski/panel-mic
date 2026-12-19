"""SOURCE_MANIFEST.json is current: it equals what tools/make_source_manifest.py writes from the working copy.

The manifest does not hold its own hash, so regenerating it never changes it again; this test file is listed like
any other file. The check needs a git checkout with the files as git stores them: it is skipped without git (an sdist
or a copy without .git) and where git converts line ends on checkout (core.autocrlf true, usual on Windows)."""
import importlib.util
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from panel_mic import __version__

ROOT = Path(__file__).resolve().parents[1]


def tool():
    spec = importlib.util.spec_from_file_location('make_source_manifest', ROOT / 'tools' / 'make_source_manifest.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def git_checkout():
    if shutil.which('git') is None or not (ROOT / '.git').exists():
        return False
    autocrlf = subprocess.run(['git', 'config', '--get', 'core.autocrlf'], cwd=ROOT, capture_output=True, text=True)
    return autocrlf.stdout.strip().lower() != 'true'


@pytest.mark.skipif(not git_checkout(), reason='needs a git checkout without line-end conversion')
def test_the_source_manifest_is_current():
    make = tool()
    text = make.manifest()
    assert (ROOT / 'SOURCE_MANIFEST.json').read_text(encoding='utf-8') == text, (
        'SOURCE_MANIFEST.json is not current: run python tools/make_source_manifest.py')
    doc = json.loads(text)
    assert list(doc) == ['version', 'scope', 'sha256'] and doc['version'] == __version__
    names = set(doc['sha256'])
    assert {'tools/make_source_manifest.py', 'tests/test_source_manifest.py', 'src/panel_mic/shared.py',
            'docs/index.html'} <= names
    assert 'SOURCE_MANIFEST.json' not in names
    assert not any(n.startswith('docker/') or n == '.github/workflows/docker.yml' or '__pycache__' in n for n in names)
    assert not any(n.startswith('paper/') or n == '.github/workflows/reproduce.yml' for n in names)
