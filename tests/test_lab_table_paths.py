"""lab_table.py: counting A and M from raw readings on a declared panel, the named refusals and the output record,
checked against hand-counted intervals and exact expected reasons (the reason codes listed in docs/GUIDE.md)."""
import hashlib
import json
import re

import pytest
from scipy.stats import binom

from panel_mic import Reference, report
from panel_mic._version import __version__
from panel_mic.errors import ValidationError
from panel_mic.lab_table import _reference, analyse_table
from panel_mic.table_input import BatchCell
from exact_oracles import exact_thresholds


def write(tmp_path, text, name='lab.csv'):
    path = tmp_path / name
    path.write_text(text, encoding='utf-8', newline='')
    return path


def cell(readings, panel='P', drug='CIP', species='E. coli', strata=(), missing=0, problems=None):
    c = BatchCell(species, drug, panel, tuple(strata), list(readings), missing)
    if problems:
        c.problems.update(problems)
    return c


PANEL = {'p': {'cip': [0.125, 0.25, 0.5, 1, 2]}}


def reason(c, declared=PANEL, iid=True):
    with pytest.raises(ValidationError) as info:
        _reference(c, declared, iid)
    return str(info.value)


def test_readings_become_truthful_panel_intervals():
    """'=' on the first concentration: (0, c]; '=' elsewhere: (previous, c]; '<=' and '<': (0, c]; '>': (c, open);
    '>=': [c, open). Counts are grouped by identical intervals; printed aliases are recorded."""
    readings = ['0.12', '0.25', '0.25', '<=0.5', '<0.5', '>2', '>=2', '2', '1 mg/L']
    ref, series = _reference(cell(readings, missing=3), PANEL, True)
    assert series == [0.125, 0.25, 0.5, 1.0, 2.0]
    rows = {(r['lower'], r['upper'], r['lower_closed']): r['count'] for r in ref['intervals']}
    assert rows == {(0.0, 0.125, False): 1, (0.125, 0.25, False): 2, (0.0, 0.5, False): 2, (2.0, None, False): 1,
                    (2.0, None, True): 1, (1.0, 2.0, False): 1, (0.5, 1.0, False): 1}
    assert ref['iid'] is True and ref['unit'] == 'mg/L' and ref['label'] == 'E. coli | CIP | P'
    assert ref['metadata'] == {'original_n': 9, 'missing_readings': 3, 'concentration_aliases': {'0.12': '0.125'},
                               'observation_scheme': 'TRUTHFUL_PANEL_INTERVALS', 'concentrations_source': 'DECLARED'}
    r = Reference.from_intervals(ref['intervals'], iid=True)
    # at U = 2: '>2' is definitely above, '>=2' may equal 2 (A = 1, A + M = 2); at 0.5 the four readings above
    assert r.tail_counts(2.0) == (1, 2)
    assert r.tail_counts(0.5) == (4, 4)


def test_strata_and_labels():
    ref, _ = _reference(cell(['1'], strata=('2020', 'farm')), PANEL, False)
    assert ref['label'] == 'E. coli | CIP | P | 2020 | farm' and ref['iid'] is False


@pytest.mark.parametrize('c,expected', [
    (cell(['1'], species=''), 'MISSING_SPECIES_OR_DRUG'),
    (cell(['1'], drug=''), 'MISSING_SPECIES_OR_DRUG'),
    (cell(['1'], strata=('2020', '')), 'MISSING_STRATUM'),
    (cell(['1'], problems={'MISSING_UNIT': 2, 'A_PROBLEM': 1}), 'A_PROBLEM:1, MISSING_UNIT:2'),
    (cell(['1'], panel='Q'), 'PANEL_NOT_DECLARED'),
    (cell(['1'], drug='ERY'), 'PANEL_NOT_DECLARED'),
    (cell([]), 'NO_READINGS'),
    (cell(['>>5', '1,024', '1']), 'UNPARSEABLE_READING:2'),
    (cell(['4/' + '9' * 400]), 'INVALID_SECOND_COMPONENT:1'),
    (cell(['4/' + '9' * 400, '2/' + '9' * 400]), 'INVALID_SECOND_COMPONENT:2'),
    (cell(['4/' + '9' * 400, '1/4']), 'INCONSISTENT_OR_MISSING_SECOND_COMPONENT:1, INVALID_SECOND_COMPONENT:1'),
    (cell(['3', '0.3', '1']), 'READING_NOT_ON_PANEL:2'),
    (cell(['1/2', '2/4', '1']), 'INCONSISTENT_OR_MISSING_SECOND_COMPONENT:1'),
    (cell(['1/2', '2/8']), 'INCONSISTENT_OR_MISSING_SECOND_COMPONENT:1'),
    (cell(['>>5', '3', '1/2', '1']), 'INCONSISTENT_OR_MISSING_SECOND_COMPONENT:1, READING_NOT_ON_PANEL:1, UNPARSEABLE_READING:1'),
])
def test_refusal_reasons(c, expected):
    assert reason(c) == expected


def test_consistent_second_components_are_accepted():
    ref, _ = _reference(cell(['1/2', '2/4', '0.5/1']), PANEL, True)
    assert ref['metadata']['original_n'] == 3
    ref, _ = _reference(cell(['1/4', '2/4']), PANEL, True)
    assert sum(r['count'] for r in ref['intervals']) == 2


@pytest.mark.parametrize('values,expected', [
    ([1, 1.1], 'INVALID_DECLARED_PANEL'), ([1e-7, 1], 'INVALID_DECLARED_PANEL'), ([1, 2e6], 'INVALID_DECLARED_PANEL'),
    ([True, 2], 'concentration must be a finite real number'), ('12', 'concentration must be a finite real number'),
    ([2, 1], 'concentrations must be nonempty, strictly increasing and distinct'),
    ([], 'concentrations must be nonempty, strictly increasing and distinct'), (5, 'concentrations must be a sequence'),
])
def test_declared_panel_refusals(values, expected):
    assert reason(cell(['1']), {'p': {'cip': values}}) == expected


def test_analyse_table_record(tmp_path):
    """The complete record for a small table: one analysed cell and one refused cell."""
    text = ('species,drug,panel,mic\n' + 'E. coli,CIP,P,0.25\n' * 37 + 'E. coli,CIP,P,>2\n' * 4
            + 'E. coli,CIP,P,NA\nE. coli,ERY,P,1\n')
    path = write(tmp_path, text)
    panels = {'P': {'CIP': [0.125, 0.25, 0.5, 1, 2], 'ERY': [1, 1.1]}}
    out = analyse_table(path, panels, iid=True, ps=[.9], alpha=.05)
    assert {k: out[k] for k in ('schema_version', 'software_version', 'status', 'cohorts_invalid')} == {
        'schema_version': 'panel_mic.table/v3', 'software_version': __version__, 'status': 'COMPLETED_WITH_ERRORS',
        'cohorts_invalid': 1}
    assert out['input'] == {'filename': 'lab.csv', 'sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
                            'panel_map_sha256': hashlib.sha256(json.dumps(panels, sort_keys=True).encode()).hexdigest(),
                            'unit_column': None, 'sheet': None, 'wide': False, 'drug_columns': None, 'group_by': [],
                            'mic_unit': 'mg/L (ug/mL equivalent)', 'title_rows': 0, 'swin': None}
    assert out['scope'] == ('Each group and percentile is tested separately, without correction for multiple testing. '
                            'Independence is a user declaration.')
    cip, ery = out['cells']
    assert {k: cip[k] for k in ('species', 'drug', 'panel', 'strata', 'n', 'n_input_rows', 'missing_readings',
                                'duplicates_removed', 'iid_declared', 'unit_selection', 'status', 'reason')} == {
        'species': 'E. coli', 'drug': 'CIP', 'panel': 'P', 'strata': {}, 'n': 41, 'n_input_rows': 42, 'missing_readings': 1,
        'duplicates_removed': 0, 'iid_declared': True, 'unit_selection': 'NONE', 'status': 'ANALYSED', 'reason': None}
    assert cip['grid'] == [0.125, 0.25, 0.5, 1.0, 2.0]
    (r,) = cip['results']
    expected = report(Reference.from_intervals(cip['reference']['intervals'], iid=True), .9, alpha=.05, grid=cip['grid'])
    assert {k: r[k] for k in expected} == expected
    # W(41) = 0 and B(41) = 8 at p = 0.9, alpha = 0.05 (exact binomial tails), so 4 readings above 2 leave it open; at
    # the unchanged share 4/41 the 5,000 isolates of the page limit would give 488 readings above, and P(X <= 488) for
    # Bin(5000, 0.1) is about 0.29, far above 0.05: no number of isolates up to 5,000 places it within
    assert exact_thresholds(41, 0.1, .05) == (0, 8) and binom.cdf(488, 5000, 0.1) > .2
    assert (r['A'], r['M'], r['decision'], r['unresolved_type'], r['label'], r['iid']) == \
        (4, 0, 'unresolved', 'readings above U', 'E. coli | CIP | P', True)
    assert r['next_step'].endswith('At an unchanged share of 9.8%, more than 5,000 isolates would be needed, '
                                   'so a wider panel is the practical route')
    assert (ery['status'], ery['reason'], ery['results'], ery['n'], ery['reference'], ery['grid']) == \
        ('REFUSED', 'INVALID_DECLARED_PANEL', [], None, None, None)


def test_analyse_table_without_iid_and_with_units(tmp_path):
    path = write(tmp_path, 'species,drug,panel,isolate,mic\n' + ''.join(f'E. coli,CIP,P,i{i % 38},1\n' for i in range(40)))
    out = analyse_table(path, {'P': {'CIP': [1, 2]}}, unit_column='isolate', ps=[.9])
    (c,) = out['cells']
    assert (out['status'], out['cohorts_invalid'], c['status'], c['unit_selection'], c['n'], c['duplicates_removed'],
            c['n_input_rows'], c['iid_declared']) == ('COMPLETED', 0, 'IID_NOT_DECLARED', 'FIRST_ROW_BEFORE_MIC', 38, 2, 40, False)
    assert c['results'][0]['decision'] is None and c['results'][0]['A'] == 0
    out = analyse_table(path, {'P': {'CIP': [1, 2]}}, unit_column='isolate', ps=[.9], iid=True, design_effect=2)
    r = out['cells'][0]['results'][0]
    assert (r['design_effect'], r['effective_n'], r['decision']) == (2.0, 19.0, 'unresolved')


def test_input_rows_count_every_row_of_a_cell(tmp_path):
    """n_input_rows = readings + missing + duplicates removed + rows with a problem (here a missing unit)."""
    path = write(tmp_path, 'species,drug,panel,farm,mic\n' + 'E. coli,CIP,P,f1,1\nE. coli,CIP,P,f1,2\nE. coli,CIP,P,,1\n'
                 'E. coli,CIP,P,,4\nE. coli,CIP,P,f2,NA\nE. coli,CIP,P,f3,2\n')
    (c,) = analyse_table(path, {'P': {'CIP': [1, 2, 4]}}, unit_column='farm', ps=[.9], iid=True)['cells']
    assert (c['n_input_rows'], c['missing_readings'], c['duplicates_removed'], c['status'], c['reason']) == \
        (6, 1, 1, 'REFUSED', 'MISSING_UNIT:2')


def test_panel_map_hash_is_order_free_and_json_strict(tmp_path):
    """The panel map is hashed as JSON with sorted keys (the same map in another key order has the same hash), and a
    map that is not valid JSON (a NaN concentration) is refused when the record is written."""
    path = write(tmp_path, 'species,drug,panel,mic\nE. coli,CIP,P,1\n')
    a = {'P': {'ERY': [1, 2], 'CIP': [1, 2]}, 'A': {'CIP': [1, 2]}}
    b = {'A': {'CIP': [1, 2]}, 'P': {'CIP': [1, 2], 'ERY': [1, 2]}}
    expected = hashlib.sha256(b'{"A": {"CIP": [1, 2]}, "P": {"CIP": [1, 2], "ERY": [1, 2]}}').hexdigest()
    assert analyse_table(path, a)['input']['panel_map_sha256'] == expected == analyse_table(path, b)['input']['panel_map_sha256']
    with pytest.raises(ValueError, match='^' + re.escape('Out of range float values are not JSON compliant')):
        analyse_table(path, {'P': {'CIP': [1, float('nan')]}})


def test_wide_table_reads_only_the_declared_drug_columns(tmp_path):
    """Other columns of a wide table (here a free-text note) are not drugs."""
    path = write(tmp_path, 'species,panel,note,CIP\n' + 'E. coli,P,checked,1\n' * 3)
    out = analyse_table(path, {'P': {'CIP': [1, 2]}}, wide=True, drug_columns=['CIP'], ps=[.9])
    assert [(c['drug'], c['n'], c['status']) for c in out['cells']] == [('CIP', 3, 'IID_NOT_DECLARED')]
    assert out['input']['drug_columns'] == ['CIP'] and out['input']['wide'] is True


def test_analyse_table_strata(tmp_path):
    path = write(tmp_path, 'species,drug,panel,year,mic\n' + 'E. coli,CIP,P,2020,1\n' * 3 + 'E. coli,CIP,P,,1\n')
    out = analyse_table(path, {'P': {'CIP': [1, 2]}}, group_by=['year'], ps=[.9], iid=True)
    cells = {c['strata']['year']: c for c in out['cells']}
    assert cells['2020']['n'] == 3 and cells['2020']['status'] == 'ANALYSED'
    assert cells['']['status'] == 'REFUSED' and cells['']['reason'] == 'MISSING_STRATUM'
    assert out['input']['group_by'] == ['year']


@pytest.mark.parametrize('kwargs,message', [
    ({'iid': 1}, 'iid must be Boolean'),
    ({'ps': []}, 'percentiles must be a nonempty array'),
    ({'ps': [.9, .9]}, 'percentiles must be distinct'),
    ({'design_effect': 0.5}, 'design_effect must be between 1 and 100'),
    ({'panels': None}, 'a declared panel map is required; do not infer physical limits from observed MICs'),
    ({'wide': True}, '--wide requires explicit --drug-column declarations'),
    ({'drug_columns': ['CIP']}, '--drug-column requires --wide'),
    ({'group_by': ['year', ' YEAR ']}, 'duplicate grouping columns'),
    ({'wide': True, 'drug_columns': ['CIP', 'cip']}, 'duplicate drug columns'),
    ({'panels': {'P': [1]}}, '--panels must map each panel name to an object of drug -> concentrations'),
    ({'group_by': ['nosuch']}, '--by nosuch: {path} has no such column (columns found: species, drug, panel, year, mic).'),
])
def test_analyse_table_refusals(tmp_path, kwargs, message):
    path = write(tmp_path, 'species,drug,panel,year,mic\nE. coli,CIP,P,2020,1\n')
    args = dict(panels={'P': {'CIP': [1, 2]}})
    args.update(kwargs)
    panels = args.pop('panels')
    with pytest.raises(ValidationError, match='^' + re.escape(message.replace('{path}', str(path))) + '$'):
        analyse_table(path, panels, **args)


def test_analyse_table_empty_and_missing_only(tmp_path):
    empty = write(tmp_path, 'species,drug,panel,mic\n', 'empty.csv')
    with pytest.raises(ValidationError, match='^' + re.escape(f'{empty}: the table has no rows of readings.') + '$'):
        analyse_table(empty, {'P': {'CIP': [1, 2]}})
    only_missing = write(tmp_path, 'species,drug,panel,mic\nE. coli,CIP,P,NA\nE. coli,CIP,P,\n', 'm.csv')
    (c,) = analyse_table(only_missing, {'P': {'CIP': [1, 2]}}, iid=True)['cells']
    assert (c['status'], c['reason'], c['missing_readings'], c['n_input_rows']) == ('REFUSED', 'NO_READINGS', 2, 2)


def test_overflowing_counts_are_refused_not_raised(tmp_path, monkeypatch):
    """An OverflowError inside the analysis of one cell refuses that cell with its message."""
    import panel_mic.lab_table as lab

    def overflow(request):
        raise OverflowError('too large')
    monkeypatch.setattr(lab, 'analyze', overflow)
    path = write(tmp_path, 'species,drug,panel,mic\nE. coli,CIP,P,1\n')
    (c,) = analyse_table(path, {'P': {'CIP': [1, 2]}}, iid=True)['cells']
    assert (c['status'], c['reason']) == ('REFUSED', 'too large')
