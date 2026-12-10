"""Workbooks: the same generated tables saved as .xlsx give the same results in the page and in the package."""
import json
import random
import re

import pytest

from page_cases import make_case
from page_support import needs_node, node_json
from panel_mic.errors import PanelMICError, ValidationError
from panel_mic.lab_table import analyse_table
from test_page_parity import compare, options_of

pytestmark = needs_node


def excel_value(v):
    """What Excel stores for a typed cell: numbers as numbers, anything else as text."""
    v = v.lstrip('=')   # a cell that starts with = is a formula in a sheet
    if re.fullmatch(r'[1-9][0-9]{0,8}', v):
        return int(v)
    if re.fullmatch(r'[0-9]+\.[0-9]+', v):
        return float(v)
    return v


def test_workbooks_give_the_same_results(tmp_path):
    openpyxl = pytest.importorskip('openpyxl')
    rng = random.Random(41)
    inputs, pys = [], []
    for k in range(120):
        case = make_case(rng, mess=0.6)
        if len({len(r) for r in [case['header'], *case['rows']]}) > 1:
            continue    # a ragged row: a text table can hold it, a sheet cannot
        book = openpyxl.Workbook()
        ws = book.active
        ws.append(case['header'])
        for row in case['rows']:
            ws.append([excel_value(v) for v in row])
        path = tmp_path / f'book{k}.xlsx'
        book.save(path)
        o = case['options']
        try:
            result = analyse_table(str(path), case['panels'], **options_of(case))
            pys.append(json.loads(json.dumps(result)))
        except (ValidationError, PanelMICError) as exc:
            pys.append({'error': str(exc)})
        inputs.append({'table': {'path': str(path), 'kind': 'xlsx'}, 'panels': case['panels'], 'options': o})
    outs = node_json('analyse.js', inputs, tmp_path)
    assert len(inputs) > 40
    for k, (py, js) in enumerate(zip(pys, outs)):
        compare(py, js, f'workbook {k}')
    assert sum('error' not in p for p in pys) > 25


def test_the_panel_tables_the_page_saves_are_the_template_with_the_concentrations(tmp_path):
    """Step 3 saves its table in the layout of `panel-mic template` (the same columns, note, sheet, widths, CSV rules),
    with the concentrations as typed; without them the files are byte for byte (CSV) and cell for cell (workbook) the
    template of the command line, and the command line reads them back as the declaration typed on the page."""
    import base64
    import csv
    import io
    pytest.importorskip('openpyxl')
    from page_support import cells_of
    from panel_mic.panel_table import TEMPLATE_COLUMNS, TEMPLATE_NOTE, read_panel_table, template_bytes
    rows = [['CMV4AGNF', 'TET', '4 8 16 32', 30], ['CMV4AGNF', 'CIP', '0.015 0.03 0.06 0.125 0.25 0.5 1 2', 1255],
            ['', 'AMP', '1 2 4 8 16 32', 7], ['=P1', '+drug', '0.5 1', 1], ['a,"b";c', 'two\nlines', '1 2', 2]]
    blank = [[panel, drug, '', count] for panel, drug, _, count in rows]
    filled, empty = node_json('panelsave.js', [{'rows': rows, 'date': '2026-12-09'}, {'rows': blank, 'date': '2026-12-09'}], tmp_path)
    template = [(panel, drug, count) for panel, drug, _, count in rows]
    assert empty['csv'] == template_bytes(template, 'csv').decode('utf-8')
    assert cells_of(base64.b64decode(empty['xlsx'])) == cells_of(template_bytes(template, 'xlsx'))
    handle = io.StringIO(newline='')
    csv.writer(handle).writerows([list(TEMPLATE_COLUMNS)] + [[*row, TEMPLATE_NOTE if k == 0 else ''] for k, row in enumerate(rows)])
    assert filled['csv'] == handle.getvalue()
    declared = {}
    for panel, drug, conc, _ in rows:
        declared.setdefault(panel, {})[drug] = [float(x) for x in conc.split()]
    (tmp_path / 'panels.csv').write_text(filled['csv'], encoding='utf-8', newline='')
    (tmp_path / 'panels.xlsx').write_bytes(base64.b64decode(filled['xlsx']))
    assert read_panel_table(str(tmp_path / 'panels.csv')) == declared
    assert read_panel_table(str(tmp_path / 'panels.xlsx')) == declared
