"""The reports of tests/golden/: the command line gives them byte for byte. tests/golden/regenerate.py is the only
way to change them, after the new output has been read line by line."""
import importlib.util
import os
from pathlib import Path

import pytest

GOLDEN = Path(__file__).resolve().parent / 'golden'
_spec = importlib.util.spec_from_file_location('regenerate', GOLDEN / 'regenerate.py')
regenerate = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(regenerate)


@pytest.mark.skipif(os.name == 'nt', reason='the goldens hold the line To reproduce with the paths as a POSIX system writes '
                                            'them; on Windows the report writes them with backslashes, in quotes')
@pytest.mark.parametrize('name', sorted(regenerate.CASES))
def test_reports_equal_the_goldens(name):
    text, html = regenerate.produce(name)
    assert text == (GOLDEN / f'{name}.txt').read_text(encoding='utf-8')
    if html is not None:
        assert html == (GOLDEN / f'{name}.html').read_text(encoding='utf-8')
    from panel_mic import __version__
    raw = text.replace('{VERSION}', __version__)
    assert all(len(line) <= 78 for line in raw.split('\n')) and '\t' not in text
