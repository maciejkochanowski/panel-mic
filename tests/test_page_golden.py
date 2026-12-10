"""The page's report against the golden reports of the command line (tests/golden, written by
tests/golden/regenerate.py; read only here): for every case of a table of readings that the page can analyse, the
text and the HTML report of the page, with the same placeholders, are the golden files."""
import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

import panel_mic
from page_support import ROOT, needs_node, node_json
from panel_mic import shared
from panel_mic.panel_table import read_panel_table

pytestmark = needs_node

spec = importlib.util.spec_from_file_location('golden_regenerate', ROOT / 'tests' / 'golden' / 'regenerate.py')
regenerate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(regenerate)
DATE = '2026-12-09'


def options_of(argv):
    """The options of the page for the arguments of a case (the page offers MIC90, P95 and P99 only)."""
    o, i = {'iid': False}, 2
    command = {'readings': argv[1], 'panels': None, 'panel_name': None, 'columns': {}, 'mic_column': None, 'ignore': [], 'wide': False,
               'drug_columns': [], 'unit_column': None, 'by': [], 'sheet': None, 'percentiles': list(shared.DEFAULT_PERCENTILES), 'confidence': 95,
               'design_effect': 1, 'iid': False}
    while i < len(argv):
        option = argv[i]
        if option == '--independent-isolates':
            o['iid'] = command['iid'] = True
            i += 1
            continue
        value = argv[i + 1]
        if option == '--panels':
            command['panels'] = value
        elif option == '--panel-name':
            o['panelName'] = command['panel_name'] = value
        elif option == '--unit-column':
            o['unitColumn'] = command['unit_column'] = value
        elif option == '--by':
            o.setdefault('groupBy', []).append(value)
            command['by'].append(value)
        elif option == '--percentile':
            return None, None
        i += 2
    return o, command


def cases():
    out = []
    for name, (argv, with_html) in regenerate.CASES.items():
        if argv[1].endswith('.json') or not (ROOT / 'tests' / 'golden' / f'{name}.txt').exists():
            continue                                    # a JSON request: the page reads tables only
        o, command = options_of(argv)
        if o is not None:
            out.append((name, argv, with_html, o, command))
    return out


def test_the_page_writes_the_golden_reports(tmp_path):
    runs = cases()
    assert len(runs) >= 9
    assert {'missing', 'swin_extended', 'swin_compact'} <= {name for name, *_ in runs}
    inputs = []
    for name, argv, with_html, o, command in runs:
        readings, panels_path = ROOT / argv[1], ROOT / command['panels']
        # a panel declaration in JSON, or a panel table (as --panels reads it)
        panels = json.loads(panels_path.read_text(encoding='utf-8')) if panels_path.suffix == '.json' else read_panel_table(str(panels_path))
        context = {'version': panel_mic.__version__, 'date': DATE,
                   'readings': {'name': readings.name, 'sha256': hashlib.sha256(readings.read_bytes()).hexdigest(), 'pasted': False},
                   'panels': {'name': panels_path.name, 'sha256': hashlib.sha256(panels_path.read_bytes()).hexdigest(), 'pasted': False},
                   'confidence': 0.025, 'design_effect': 1, 'iid': o['iid'], 'by_names': o.get('groupBy', []),
                   'percentiles': list(shared.DEFAULT_PERCENTILES), 'declared': [[p, d] for p, drugs in panels.items() for d in drugs], 'command': command}
        inputs.append({'table': {'path': str(readings), 'file': argv[1], 'kind': 'text'}, 'panels': panels, 'options': o, 'context': context})
    outs = node_json('report.js', inputs, tmp_path)
    for (name, argv, with_html, o, command), out in zip(runs, outs):
        assert 'error' not in out, (name, out)
        golden = ROOT / 'tests' / 'golden'
        assert regenerate.placeholders(out['text'], argv) == (golden / f'{name}.txt').read_text(encoding='utf-8'), name
        if with_html:
            assert regenerate.placeholders(out['document'], argv) == (golden / f'{name}.html').read_text(encoding='utf-8'), name
