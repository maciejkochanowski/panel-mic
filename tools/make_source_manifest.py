"""Write SOURCE_MANIFEST.json: the SHA-256 of every file of the source release; never edit it by hand.

Run from a git checkout of the repository, after every other change (any later edit makes the manifest stale):
    python tools/make_source_manifest.py            writes SOURCE_MANIFEST.json
    python tools/make_source_manifest.py --check    exits 1 when SOURCE_MANIFEST.json differs from what it would write

The files are those git knows of in the working copy (tracked, and new files not ignored), as they are on disk, with
these left out: SOURCE_MANIFEST.json itself (it cannot hold its own hash), the Docker image (docker/ and
.github/workflows/docker.yml, which build an image from the release and are not part of it, as in 3.0.0), the
reproducibility package of the article (paper/ and .github/workflows/reproduce.yml, which live on the branch paper and
are archived on their own), and caches and build output (EXCLUDED_PARTS, EXCLUDED_SUFFIXES). The version is that of src/panel_mic/_version.py. The
file is JSON with two-space indentation, the paths in sorted order, and a final line break.
"""
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / 'SOURCE_MANIFEST.json'
SCOPE = 'local source release, not public repository receipt'
#: Paths (relative, with /) left out: the manifest itself, the Docker image and the reproducibility package.
EXCLUDED_FILES = {'SOURCE_MANIFEST.json', '.github/workflows/docker.yml', '.github/workflows/reproduce.yml'}
EXCLUDED_FOLDERS = ('docker/', 'paper/')
#: Folder names and file suffixes of caches and build output, left out wherever they are.
EXCLUDED_PARTS = {'__pycache__', '.pytest_cache', 'htmlcov', 'build', 'dist', '.git'}
EXCLUDED_SUFFIXES = ('.pyc', '.egg-info')


def version():
    """The version of src/panel_mic/_version.py."""
    text = (ROOT / 'src' / 'panel_mic' / '_version.py').read_text(encoding='utf-8')
    return re.search(r'__version__ = "([^"]+)"', text).group(1)


def files():
    """The paths of the source release, relative to the repository root, sorted."""
    listed = subprocess.run(['git', 'ls-files', '--cached', '--others', '--exclude-standard', '-z'], cwd=ROOT,
                            check=True, capture_output=True).stdout.decode('utf-8').split('\0')
    out = []
    for name in listed:
        parts = name.split('/')
        if (not name or name in EXCLUDED_FILES or name.startswith(EXCLUDED_FOLDERS)
                or any(p in EXCLUDED_PARTS or p.endswith(EXCLUDED_SUFFIXES) for p in parts)
                or parts[-1].startswith('.coverage') or not (ROOT / name).is_file()):
            continue
        out.append(name)
    return sorted(set(out))


def manifest():
    """The manifest as the text of SOURCE_MANIFEST.json."""
    sha = {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in files()}
    return json.dumps({'version': version(), 'scope': SCOPE, 'sha256': sha}, indent=2) + '\n'


def main(argv):
    text = manifest()
    if argv[1:] == ['--check']:
        same = MANIFEST.is_file() and MANIFEST.read_text(encoding='utf-8') == text
        print('SOURCE_MANIFEST.json is ' + ('current.' if same else 'NOT current: run tools/make_source_manifest.py.'))
        return 0 if same else 1
    MANIFEST.write_text(text, encoding='utf-8', newline='\n')
    print(f'wrote SOURCE_MANIFEST.json ({len(json.loads(text)["sha256"])} files)')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
