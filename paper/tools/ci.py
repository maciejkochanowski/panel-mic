#!/usr/bin/env python3
# Author: Maciej Kochanowski. Licence: MIT.
"""Helpers for the workflow .github/workflows/reproduce.yml.

    python3 tools/ci.py cryptic-cache-key
        prints the cache key of the three raw CRyPTIC files: the word "cryptic" and their
        SHA-256 values as recorded in reproduce/expected_manifest.json

    python3 tools/ci.py check-wheel
        compares size and SHA-256 of the Panel-MIC wheel with reproduce/expected_manifest.json;
        exit status 1 when they differ, so that no other wheel is installed

    python3 tools/ci.py check-python VERSION
        prints the version of the interpreter that runs this file; exit status 1 when it is not
        exactly VERSION (for example 3.13.18), so that no other release stands in for it

The first two read the values from the manifest of the driver, so they are written in one place only.
This file belongs to the repository and is not part of the reproducibility package. Standard library only.
"""
import hashlib
import json
import platform
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WHEEL = 'panel_mic-3.1.2-py3-none-any.whl'


def manifest():
    with open(ROOT / 'reproduce' / 'expected_manifest.json', encoding='utf-8') as fh:
        return json.load(fh)


def cryptic_cache_key():
    external = manifest()['external']
    if len(external) != 3:
        raise SystemExit(f'expected three raw CRyPTIC files in the manifest, found {len(external)}')
    print('cryptic-' + '-'.join(external[name]['sha256'] for name in sorted(external)))
    return 0


def check_wheel():
    rec = manifest()['s2_tree'][WHEEL]
    data = (ROOT / WHEEL).read_bytes()
    got = hashlib.sha256(data).hexdigest()
    if len(data) != rec['bytes'] or got != rec['sha256']:
        print(f'{WHEEL}: {len(data)} bytes, SHA-256 {got}; the manifest records {rec["bytes"]} bytes, '
              f'SHA-256 {rec["sha256"]}', file=sys.stderr)
        return 1
    print(f'{WHEEL}: {len(data)} bytes, SHA-256 {got}, as recorded in the manifest')
    return 0


def check_python(want):
    got = platform.python_version()
    if got != want:
        print(f'Python {got} runs this file; {want} was asked for', file=sys.stderr)
        return 1
    print(f'Python {got}, as asked for')
    return 0


# name: (function, number of arguments)
COMMANDS = {
    'cryptic-cache-key': (cryptic_cache_key, 0),
    'check-wheel': (check_wheel, 0),
    'check-python': (check_python, 1),
}

if __name__ == '__main__':
    sys.dont_write_bytecode = True
    # One line end on every system: the shell of the workflow reads the key with $( ), which removes "\n" only.
    sys.stdout.reconfigure(newline='\n')
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS or len(sys.argv) - 2 != COMMANDS[sys.argv[1]][1]:
        print(__doc__, file=sys.stderr)
        sys.exit(2)
    sys.exit(COMMANDS[sys.argv[1]][0](*sys.argv[2:]))
