"""request.py, cli.py and __main__.py: refusals of malformed requests and options, with exit codes and messages."""
import json
import re
import runpy
import sys
from pathlib import Path

import pytest

from panel_mic import Reference
from panel_mic.cli import explain, main
from panel_mic.errors import ValidationError
from panel_mic.request import analyze, certify_request, load_ref, percentiles, read_json, reference_from_dict

EXAMPLES = Path(__file__).resolve().parents[1] / 'examples' / 'json'
REF = {'thresholds': [1], 'counts': [36, 0], 'iid': True}


def refused(message, call, *args, **kwargs):
    with pytest.raises(ValidationError, match='^' + re.escape(message) + '$'):
        call(*args, **kwargs)


def test_reference_documents():
    refused('reference must be an object', reference_from_dict, [1])
    refused('unknown reference fields: a, z', reference_from_dict, dict(REF, z=1, a=2))
    refused('supply intervals or thresholds/counts, not both', reference_from_dict, {'intervals': [], 'counts': [1]})
    refused('reference needs thresholds and counts, or intervals', reference_from_dict, {'thresholds': [1]})
    refused('reference needs thresholds and counts, or intervals', reference_from_dict, {'counts': [1, 0]})
    r = reference_from_dict({'thresholds': [1], 'counts': [3, 1], 'label': 'L', 'unit': 'ug/mL', 'iid': True, 'metadata': {}})
    assert (r.n, r.label, r.unit, r.iid) == (4, 'L', 'ug/mL', True)
    refused('reference must be an object', load_ref, None)
    refused('supply observations or intervals, not both', load_ref, {'observations': [], 'intervals': []})
    alias = {'observations': [{'point': 1, 'count': 2}]}
    assert load_ref(alias).n == 2 and 'observations' in alias


def test_percentiles():
    assert percentiles([.9]) == (.9,) and percentiles((.5, .99)) == (.5, .99)
    refused('percentiles must be a nonempty array', percentiles, [])
    refused('percentiles must be a nonempty array', percentiles, .9)
    refused('percentiles must be a nonempty array', percentiles, '0.9')
    refused('percentiles must be distinct', percentiles, [.9, .95, .9])
    refused('p is above its permitted range', percentiles, [1])


def test_requests():
    refused('request must be an object', analyze, [REF])
    refused('unknown operation', analyze, {'operation': 'plan', 'reference': REF})
    refused('unknown operation', analyze, {'operation': 3, 'reference': REF})
    refused('parameters must be an object', analyze, {'reference': REF, 'parameters': [1]})
    refused('unknown request fields: grid, percentiles', analyze,
            {'operation': 'certify', 'reference': REF, 'grid': [1], 'percentiles': [.9], 'parameters': {'t': 1, 'p': .9}})
    refused('unknown request fields: x', analyze, {'reference': REF, 'x': 1})
    refused('analyse parameters may contain alpha and design_effect only', analyze, {'reference': REF, 'parameters': {'t': 1}})
    with pytest.raises(ValidationError, match=re.escape("got an unexpected keyword argument 'bogus'")):
        analyze({'operation': 'certify', 'reference': REF, 'parameters': {'t': 1, 'p': .9, 'bogus': 1}})
    with pytest.raises(ValidationError, match=re.escape("missing 1 required positional argument: 'p'")):
        analyze({'operation': 'certify', 'reference': REF, 'parameters': {'t': 1}})
    for op in ('analyse', 'analyze', 'report'):
        (r,) = analyze({'operation': op, 'reference': REF, 'percentiles': [.9]})
        assert (r['decision'], r['label'], r['iid'], r['software_version']) == ('within the panel', '', True, '3.1.4')
    c = analyze({'operation': 'certify', 'reference': REF, 'parameters': {'t': 1, 'p': .9}})
    assert c['minimum_n_zero_exceedances'] == 36 and c['unit'] == 'mg/L'
    assert c['scope'] == 'Fixed threshold and percentile; IID assay units and truthful observations required.'


def test_certify_request_record():
    c = certify_request(Reference([1], [36, 0], iid=True, label='x'), 1, .9, .05)
    assert (c['label'], c['iid'], c['software_version'], c['minimum_n_zero_exceedances'], c['alpha']) == ('x', True, '3.1.4', 29, .05)


def test_read_json(tmp_path):
    p = tmp_path / 'r.json'
    p.write_bytes(b'\xef\xbb\xbf{"a": 1}')
    assert read_json(p) == {'a': 1}
    p.write_text('{"a": 1, "a": 2}', encoding='utf-8')
    refused('duplicate JSON key: a', read_json, p)
    p.write_text('{"a": -Infinity}', encoding='utf-8')
    refused('nonfinite JSON constant: -Infinity', read_json, p)


def run(argv, capsys):
    try:
        code = main(argv)
    except SystemExit as exc:
        code = exc.code
    out = capsys.readouterr()
    return code, out.out, out.err


def request(tmp_path, doc, name='r.json'):
    p = tmp_path / name
    p.write_text(json.dumps(doc), encoding='utf-8')
    return str(p)


@pytest.mark.parametrize('doc,args,message', [
    ([1, 2], [], 'supply a JSON request object'),
    ({'operation': 'certify', 'reference': REF}, [], 'JSON operation conflicts with the CLI command'),
    ({'reference': [1]}, [], 'request requires a reference object'),
    ({'reference': dict(REF, iid=False)}, ['--iid'], '--independent-isolates conflicts with JSON iid=false; resolve the sampling declaration'),
    ({'reference': REF, 'percentiles': [.95]}, ['--percentile', '0.9'], '--percentile conflicts with JSON percentiles'),
    ({'reference': REF, 'parameters': {'alpha': .05}}, ['--confidence', '95'], '--confidence conflicts with JSON parameters'),
    ({'reference': REF, 'parameters': {'design_effect': 2}}, ['--design-effect', '3'], '--design-effect conflicts with JSON parameters'),
])
def test_cli_request_refusals(tmp_path, capsys, doc, args, message):
    path = request(tmp_path, doc)
    code, out, err = run(['analyse', path, *args], capsys)
    assert code == 2 and err == f'Panel-MIC: {path}: {message}\n' and out == ''


@pytest.mark.parametrize('args,option', [(['--json', '--text'], None), (['--panels', 'x.json'], '--panels'),
                                         (['--wide'], '--wide'), (['--mic-column', 'x'], '--mic-column'),
                                         (['--table', 'out.csv'], '--table')])
def test_cli_options_that_do_not_fit_a_json_request(tmp_path, capsys, args, option):
    path = request(tmp_path, {'reference': REF})
    code, out, err = run(['analyse', path, *args], capsys)
    want = ('give --json or --text, not both.' if option is None else
            f'--table needs a table of readings as input; {path} is read as a JSON request. Use --report for a '
            'printable report of a request.' if option == '--table' else
            f'{option} needs a table of readings as input; {path} is read as a JSON request.')
    assert code == 2 and err == f'Panel-MIC: {want}\n' and out == ''


def test_cli_certify_refusals(tmp_path, capsys):
    doc = {'reference': REF, 'parameters': {'t': 1, 'p': .9}}
    path = request(tmp_path, doc)
    code, _, err = run(['certify', path, '--percentile', '0.9'], capsys)
    assert code == 2 and err == f'Panel-MIC: {path}: --percentile is for analyse; set p in JSON parameters for certify\n'
    code, out, err = run(['certify', request(tmp_path, dict(doc, operation='certify'), 'c.json')], capsys)
    assert code == 0 and 'MIC90 at 1 mg/L: within the panel' in out and 'Exact 95% limits for the proportion above 1 mg/L: 0 to ' in out
    lab = tmp_path / 'lab.csv'
    lab.write_text('species,drug,mic\nE,CIP,1\n', encoding='utf-8')
    code, _, err = run(['certify', str(lab)], capsys)
    assert code == 2 and err == 'Panel-MIC: table input is for analyse; for certify give a JSON request.\n'
    code, _, err = run(['analyse', str(lab)], capsys)
    assert code == 2 and err.startswith(f'Panel-MIC: {lab} is a table of readings, so --panels is needed')


def test_cli_json_iid_and_percentiles(tmp_path, capsys):
    path = request(tmp_path, {'operation': 'analyse', 'reference': {'thresholds': [1], 'counts': [36, 0]}, 'percentiles': [.9]})
    code, out, _ = run(['analyse', path, '--iid', '--percentile', '0.9', '--design-effect', '1', '--json'], capsys)
    (r,) = json.loads(out)
    assert code == 0 and (r['iid'], r['decision'], r['design_effect']) == (True, 'within the panel', 1.0)
    code, out, _ = run(['analyse', path], capsys)
    out = ' '.join(out.split())
    assert code == 0 and 'Sample value of the 36 isolates tested: ≤1 mg/L (n = 36, A = 0, M = 0)' in out
    assert ('Next step: Declare that the isolates are independent and representative, if they are '
            '(--independent-isolates on the command line, the independence box on the page).') in out


def test_cli_certify_text_without_iid(tmp_path, capsys):
    path = request(tmp_path, {'reference': {'thresholds': [1], 'counts': [36, 0]}, 'parameters': {'t': 1, 'p': .9}})
    code, out, _ = run(['certify', path], capsys)
    lines = out.splitlines()
    assert code == 0 and lines[1] == 'MIC90 at 1 mg/L: no decision without the --iid declaration'
    assert lines[2] == 'n = 36, A = 0, M = 0' and lines[3] == 'Fewest isolates that can place MIC90 at or below a tested concentration: 36'


def test_explain_texts():
    c = {'p': .99, 'threshold': 1., 'unit': 'mg/L', 'decision': None, 'unresolved_type': None, 'n': 5, 'A': 0, 'M': 0,
         'q_bounds': None, 'minimum_n_zero_exceedances': None, 'alpha': .025}
    text = explain(c, 'certify')
    assert 'Fewest isolates that can place P99 at or below a tested concentration: not computed' in text
    assert text.endswith('Research use, not a clinical interpretation.\n')
    cells = {'cells': [{'species': 'E', 'drug': 'CIP', 'panel': 'P', 'strata': {'year': '2020'}, 'n': None, 'status': 'REFUSED',
                        'n_input_rows': 0, 'missing_readings': 0, 'duplicates_removed': 0, 'reason': 'NO_READINGS',
                        'results': []}]}
    lines = explain(cells, 'report').splitlines()
    assert 'Group 1 of 1: E, CIP, panel P, year 2020' in lines and 'Code: NO_READINGS' in [x.strip() for x in lines]
    assert lines[0].startswith('Panel-MIC 3.1.4 report') and '6 RECORD OF THE RUN' in lines


def test_cli_outputs(tmp_path, capsys):
    path = request(tmp_path, {'reference': REF, 'percentiles': [.9]})
    same = tmp_path / 'o.txt'
    lab0 = tmp_path / 'lab0.csv'
    lab0.write_text('species,drug,panel,mic\nE,CIP,P,1\n', encoding='utf-8')
    pj = tmp_path / 'pj.json'
    pj.write_text(json.dumps({'P': {'CIP': [1, 2]}}), encoding='utf-8')
    code, _, err = run(['analyse', str(lab0), '--panels', str(pj), '--output', str(same), '--table', str(same)], capsys)
    assert code == 2 and err == f'Panel-MIC: --output and --table both name {same}. Give each output its own name.\n'
    lab = tmp_path / 'lab.csv'
    lab.write_text('species,drug,panel,mic\n' + 'E,CIP,P,1\n' * 36, encoding='utf-8')
    panels = tmp_path / 'p.json'
    panels.write_text(json.dumps({'P': {'CIP': [1, 2]}}), encoding='utf-8')
    code, _, err = run(['analyse', str(lab), '--panels', str(panels), '--output', str(panels)], capsys)
    assert code == 2 and f'--output {panels} is also an input file' in err
    out, table = tmp_path / 'out.txt', tmp_path / 'missing_dir' / 't.tsv'
    code, _, err = run(['analyse', str(lab), '--panels', str(panels), '--iid', '--output', str(out), '--table', str(table)], capsys)
    assert code == 2 and err.startswith(f'Panel-MIC: the folder of --table {table} does not exist') and not out.exists()
    code, stdout, _ = run(['analyse', str(lab), '--panels', str(panels), '--iid', '--output', str(out)], capsys)
    assert code == 0 and stdout == '' and out.read_text(encoding='utf-8').startswith('Panel-MIC 3.1.4 report ')


def test_main_module_runs_the_command(tmp_path, capsys, monkeypatch):
    path = EXAMPLES / 'outcome_within_spain_2016_STR.json'
    monkeypatch.setattr(sys, 'argv', ['panel-mic', 'analyse', str(path), '--percentile', '0.9'])
    sys.modules.pop('panel_mic.__main__', None)
    with pytest.raises(SystemExit) as exc:
        runpy.run_module('panel_mic', run_name='__main__')
    assert exc.value.code == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].startswith('Panel-MIC 3.1.4 report') and '  MIC90  2 mg/L (95% interval 1 to 2 mg/L)' in lines


def test_design_effect_help_states_the_corrected_rule(capsys, monkeypatch):
    """--help describes the design effect as the rule applies it: n and A + M divided by D for 'within', n and A by
    1 + 1.2 (D - 1) for 'above' (a wide terminal keeps argparse from wrapping the line)."""
    monkeypatch.setenv('COLUMNS', '400')
    with pytest.raises(SystemExit) as exit_info:
        main(['--help'])
    assert exit_info.value.code == 0
    usage = ' '.join(capsys.readouterr().out.split())
    expected = ('--design-effect D 1 to 100 for isolates clustered by farm, flock or region (default 1): n and A + M are '
                'divided by D for within the panel, n and A by 1 + 1.2 (D - 1) for above')
    assert expected in usage and 'divide n and the counts by D' not in usage
