"""The counting rule: decisions, the types of an unresolved result and the minimum numbers of isolates."""
import pytest
from panel_mic import Reference, certify, n_zero


def test_signed_readings_and_uncertainty():
    r = Reference.from_intervals([{'lower': 64., 'upper': None, 'count': 8}, {'point': 4., 'count': 1}], iid=True)
    c = certify(r, 64., .9)
    assert c['A'] == c['possible'] == 8 and c['M'] == 0 and c['verdict'] == 'ABOVE'
    a = Reference.from_intervals([{'lower': None, 'upper': None, 'count': 3}, {'point': 1., 'count': 997}], iid=True)
    c = certify(a, 1., .99)
    assert c['A'] == 0 and c['M'] == 3 and c['possible'] == 3
    assert certify(Reference([1.], [36, 0]), 1., .9)['verdict'] == 'IID_NOT_DECLARED'


@pytest.mark.parametrize('p,nmin', [(.9, 36), (.95, 72), (.99, 368), (.999, 3688)])
def test_minimum(p, nmin):
    assert n_zero(p) == nmin
    assert certify(Reference([1.], [nmin - 1, 0], iid=True), 1., p)['verdict'] == 'UNDECIDED'
    assert certify(Reference([1.], [nmin, 0], iid=True), 1., p)['verdict'] == 'INSIDE'


def test_decision_words_and_unresolved_types():
    c = certify(Reference([16.], [36, 0], iid=True), 16., .9)
    assert (c['verdict'], c['decision'], c['unresolved_type']) == ('INSIDE', 'within the panel', None)
    c = certify(Reference([16.], [35, 0], iid=True), 16., .9)
    assert (c['verdict'], c['decision'], c['unresolved_type']) == ('UNDECIDED', 'unresolved', 'too few isolates')
    c = certify(Reference([16.], [142, 19], iid=True), 16., .9)
    assert (c['decision'], c['unresolved_type']) == ('unresolved', 'readings above U')
    assert (c['A'], c['M'], c['possible']) == (19, 0, 19)
    c = certify(Reference([64.], [42, 119], iid=True), 64., .9)
    assert (c['verdict'], c['decision'], c['unresolved_type']) == ('ABOVE', 'above the panel', None)
    assert certify(Reference([1.], [36, 0]), 1., .9)['decision'] is None


def test_unclear_readings_are_reported_as_M_and_counted_against_within():
    rows = [{'lower': None, 'upper': 8., 'count': 161}, {'lower': None, 'upper': None, 'count': 4},
            {'lower': 8., 'upper': None, 'count': 5}]
    c = certify(Reference.from_intervals(rows, iid=True), 8., .9)
    assert (c['n'], c['A'], c['M'], c['possible']) == (170, 5, 4, 9) and c['decision'] == 'within the panel'
    rows[1]['count'] = 5
    c = certify(Reference.from_intervals(rows, iid=True), 8., .9)
    assert (c['n'], c['A'], c['M'], c['possible']) == (171, 5, 5, 10) and c['unresolved_type'] == 'readings above U'


def test_certify_command(capsys):
    from pathlib import Path
    from panel_mic.cli import main
    path = Path(__file__).resolve().parents[1]/'examples'/'json'/'certify_bdq.json'
    assert main(['certify', str(path)]) == 0
    out = capsys.readouterr().out
    assert 'P99 at 1 mg/L: within the panel' in out and 'n = 392, A = 0, M = 0' in out
    assert 'Fewest isolates that can place P99 at or below a tested concentration: 368' in out
