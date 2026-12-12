"""Helpers for the tests of the calculator page: run the page's pure scripts in Node and compare with the package."""
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PAGE_DIR = ROOT / 'tests' / 'page'
#: the page under test; PANEL_MIC_PAGE points the tests at another copy (a development build)
PAGE = Path(os.environ.get('PANEL_MIC_PAGE', ROOT / 'docs' / 'index.html'))
#: docs/index.html of the tag v3.0.0, kept so that the comparisons with 3.0.0 also run outside a git checkout (the sdist)
PAGE_3_0_0 = ROOT / 'tests' / 'data' / 'index_3_0_0.html'

NODE = shutil.which('node')
needs_node = pytest.mark.skipif(NODE is None, reason='Node.js is required to run the page scripts')


def run_node(script, *args, timeout=900):
    """Run tests/page/SCRIPT with the page and return its standard output."""
    run = subprocess.run([NODE, str(PAGE_DIR / script), str(PAGE), *map(str, args)], capture_output=True, text=True, encoding='utf-8',
                         timeout=timeout)
    assert run.returncode == 0, run.stderr[-3000:]
    return run.stdout


def node_json(script, payload, tmp_path):
    """Write payload as JSON, run the script on it, return the parsed result."""
    path = Path(tmp_path) / (script + '.input.json')
    path.write_text(json.dumps(payload), encoding='utf-8')
    return json.loads(run_node(script, path))


def cells_of(data):
    """Every sheet of a workbook as openpyxl reads it: values, types, number formats, bold, fills, wrapping, frozen rows,
    filter and column widths. Returns the sheet names and {sheet: (cells, frozen, filter, widths)}. A cell without a value
    counts when the file holds it with a type or a style (openpyxl writes a cell set to '' as an empty string cell, which
    it reads back as None with data type inlineStr); only cells that are absent, or present with neither, are left out."""
    import io
    from openpyxl import load_workbook
    book = load_workbook(io.BytesIO(data))
    out = {}
    for sheet in book.worksheets:
        cells = {}
        for row in sheet.iter_rows():
            for c in row:
                if c.value is None and c.data_type == 'n' and not c.has_style:
                    continue
                cells[c.coordinate] = (c.value, c.data_type, c.number_format, bool(c.font.b), c.fill.fgColor.rgb if c.fill.fill_type == 'solid' else None,
                                       bool(c.alignment.wrap_text))
        widths = {k: v.width for k, v in sheet.column_dimensions.items() if v.customWidth}
        out[sheet.title] = (cells, sheet.freeze_panes, sheet.auto_filter.ref, widths)
    return list(out), out


def workbook_properties(data):
    """The document properties a reader sees: creator and the dates created and modified."""
    import io
    from openpyxl import load_workbook
    props = load_workbook(io.BytesIO(data)).properties
    return props.creator, props.created, props.modified
