"""Rows without a reading, counted as unclear readings at U, the least favourable case for both decisions; the
missing tokens nan, not tested and n.t.; the messages of spreadsheet errors and interpretations; the operator =>; and no
word starting "certif" in the code but certify and certification."""
import io
import itertools
import random
import re
from pathlib import Path

import pytest

from panel_mic import lab_table, messages, outputs, shared, table_input
from panel_mic.integrated import n_zero
from panel_mic.lab_table import analyse_table, missing_worst_case
from panel_mic.models import Reference
from panel_mic.report import build_report, missing_line, render_html_fragment, render_text
from panel_mic.wording import _B, _W, count_decision, decide, report

ROOT = Path(__file__).resolve().parents[1]
PANELS = {'P': {'TET': [4, 8, 16, 32], 'CIP': [0.25, 0.5, 1, 2]}}
CONTEXT = {'version': '3.1.0', 'date': '2026-12-10', 'readings': {'name': 'lab.csv', 'sha256': None, 'pasted': False},
           'confidence': .025, 'design_effect': 1, 'iid': True}


def table(tmp_path, rows, name='lab.csv'):
    path = tmp_path / name
    path.write_text('species,drug,panel,mic\n' + ''.join(f'E. coli,{d},P,{m}\n' for d, m in rows), encoding='utf-8')
    return path


def cell(result, drug='TET'):
    return next(c for c in result['cells'] if c['drug'] == drug)


# ---------------------------------------------------------------- count_decision

def test_count_decision_is_the_decision_of_report():
    rng = random.Random(6)
    for _ in range(400):
        n = rng.randint(1, 400)
        a = rng.randint(0, n)
        m = rng.randint(0, n - a)
        p, alpha = rng.choice([0.5, 0.9, 0.95, 0.99]), rng.choice([0.025, 0.05])
        # n - a - m readings at or below U = 2, m unclear at U (above 1, no upper bound), a above U
        ref = Reference.from_intervals([x for x in ({'lower': 0, 'upper': 2, 'count': n - a - m},
                                                    {'lower': 1, 'upper': None, 'count': m},
                                                    {'lower': 2, 'upper': None, 'count': a}) if x['count']],
                                       iid=True)
        r = report(ref, p, alpha, grid=[1, 2])
        assert (r['n'], r['A'], r['M']) == (n, a, m)
        assert count_decision(n, a, m, p, alpha) == (r['decision'], r['unresolved_type'])
        d = rng.choice([1.65, 2.0, 3.69])
        assert count_decision(n, a, m, p, alpha, d) == decide(n, a, m, p, alpha, d)


def test_count_decision_raises_on_inconsistent_counts(monkeypatch):
    from panel_mic import wording
    monkeypatch.setattr(wording, 'excess_tail_significant', lambda *a: True)
    monkeypatch.setattr(wording, 'binomial_cutoff', lambda *a: 10)
    with pytest.raises(ArithmeticError, match='inconsistent count decisions'):
        count_decision(30, 0, 0, 0.9, 0.025)


def test_count_decision_types():
    assert count_decision(30, 0, 0, 0.9, 0.025) == ('unresolved', 'too few isolates')   # n0 of MIC90 is 36
    assert n_zero(0.9, 0.025) == 36
    assert count_decision(36, 0, 0, 0.9, 0.025) == ('within the panel', None)
    assert count_decision(30, 8, 0, 0.9, 0.025) == ('above the panel', None)            # B(30) = 8
    assert count_decision(100, 0, 4, 0.9, 0.025) == ('within the panel', None)          # W(100) = 4
    assert count_decision(100, 5, 0, 0.9, 0.025) == ('unresolved', 'readings above U')


# ---------------------------------------------------------------- the worst case of the rows without a reading

def test_the_worst_case_holds_for_every_way_the_missing_rows_could_read():
    """A decision that holds at (n + k, A, M + k) holds for every reading of any of the k isolates (j of them read: a'
    above U, m' unclear, the rest at or below U), because within needs few readings at or above U and above needs many
    above U, and both get harder as n grows; and "could change" is exact, because the worst case is itself one way the
    k isolates can read."""
    rng = random.Random(17)
    for d in (1, 1.65, 3.69):
        for _ in range(250 if d == 1 else 60):
            n = rng.randint(1, 70)
            a = rng.randint(0, n)
            m = rng.randint(0, n - a)
            k = rng.randint(1, 6)
            p, alpha = rng.choice([0.9, 0.95, 0.99]), rng.choice([0.025, 0.05])
            main = count_decision(n, a, m, p, alpha, d)[0]
            row = {'missing_readings': k, 'status': 'ANALYSED',
                   'results': [{'quantile': 'Q', 'p': p, 'n': n, 'A': a, 'M': m, 'decision': main, 'threshold': 1.0,
                                'unit': 'mg/L'}]}
            check = missing_worst_case(row, alpha, d)
            outcome = check['results'][0]['outcome']
            completions = {count_decision(n + j, a + x, m + y, p, alpha, d)[0]
                           for j in range(k + 1) for x in range(j + 1) for y in range(j - x + 1)}
            if outcome == 'stays_within':
                assert completions == {'within the panel'}
            elif outcome == 'stays_above':
                assert completions == {'above the panel'}
            elif outcome == 'could_change':
                assert main != 'unresolved' and completions != {main}
                assert count_decision(n + k, a, m + k, p, alpha, d)[0] == 'unresolved'
            else:
                assert outcome == 'unresolved' and main == 'unresolved'
                assert check['results'][0]['worst_case_decision'] == 'unresolved'


@pytest.mark.parametrize('d', [1, 1.65, 3.69])
def test_the_count_that_changes_a_decision(d):
    """Over a grid of n, k, A and M, for every percentile and confidence and both directions: a decision that reading
    the k rows could change holds while fewer than c of them read against it, whichever way those c - 1 read, and no
    longer holds from c on (within: against is above or unclear at U; above: against is at or below U, unclear
    included); the share is that of the n isolates read; and every c from 1 to k occurs."""
    sizes = (1, 2, 3, 5, 8, 13, 20, 30, 36, 45, 60, 90, 150, 250)
    seen = {'above': set(), 'at_or_below': set()}
    for p in (0.9, 0.95, 0.99):
        for alpha in (0.025, 0.05):
            for n in sizes:
                for k in (1, 2, 4, 7):
                    for a in sorted({0, 1, 2, 3, n // 10, n // 5, n // 3, n // 2, n} & set(range(n + 1))):
                        for m in sorted({0, 1, 2, 4} & set(range(n - a + 1))):
                            main = count_decision(n, a, m, p, alpha, d)[0]
                            if main == 'unresolved':
                                continue
                            row = {'missing_readings': k, 'status': 'ANALYSED',
                                   'results': [{'quantile': 'Q', 'p': p, 'n': n, 'A': a, 'M': m, 'decision': main,
                                                'threshold': 2.0, 'unit': 'mg/L'}]}
                            r = missing_worst_case(row, alpha, d)['results'][0]
                            if r['outcome'] != 'could_change':
                                assert r['change'] is None
                                continue
                            change = r['change']
                            c = change['c']
                            assert 1 <= c <= k and (change['k'], change['n'], change['U']) == (k, n, 2.0)
                            if main == 'within the panel':
                                assert change['direction'] == 'above'
                                assert c == _W(n + k, p, alpha, d) - (a + m) + 1
                                assert (change['share']['numerator'], change['share']['denominator']) == (a + m, n)
                                # j of the k against: x above U and j - x unclear; the other k - j at or below U
                                held = {j: {count_decision(n + k, a + x, m + j - x, p, alpha, d)[0]
                                            for x in range(j + 1)} for j in range(k + 1)}
                            else:
                                assert change['direction'] == 'at_or_below'
                                assert c == a + k - _B(n + k, p, alpha, d) + 1
                                assert (change['share']['numerator'], change['share']['denominator']) == (n - a, n)
                                # j of the k against: y unclear at U and j - y at or below; the other k - j above U
                                held = {j: {count_decision(n + k, a + k - j, m + y, p, alpha, d)[0]
                                            for y in range(j + 1)} for j in range(k + 1)}
                            assert all(held[j] == {main} for j in range(c)), (n, k, a, m, p, alpha, c)
                            assert all(main not in held[j] for j in range(c, k + 1)), (n, k, a, m, p, alpha, c)
                            assert change['share']['text'] == shared.percent_one_decimal(
                                change['share']['numerator'] / n)
                            seen[change['direction']].add(c)
    assert seen['above'] and seen['at_or_below']
    if d == 1:
        assert seen['above'] >= {1, 2, 3, 4} and seen['at_or_below'] >= {1, 2, 4}


def test_a_count_that_does_not_recompute_is_refused(monkeypatch):
    row = {'missing_readings': 4, 'status': 'ANALYSED',
           'results': [{'quantile': 'MIC90', 'p': 0.9, 'n': 100, 'A': 4, 'M': 0, 'decision': 'within the panel',
                        'threshold': 32.0, 'unit': 'mg/L'}]}
    assert missing_worst_case(row, .025, 1)['results'][0]['change']['c'] == 1
    monkeypatch.setattr(lab_table, '_W', lambda *a: 5)
    with pytest.raises(ArithmeticError, match='does not hold on recomputation'):
        missing_worst_case(row, .025, 1)


def test_the_line_of_a_decision_above_the_panel_that_could_change():
    row = {'missing_readings': 10, 'status': 'ANALYSED',
           'results': [{'quantile': 'MIC90', 'p': 0.9, 'n': 20, 'A': 6, 'M': 0, 'decision': 'above the panel',
                        'threshold': 2.0, 'unit': 'mg/L'}]}
    check = missing_worst_case(row, .025, 1)
    assert (_B(20, 0.9, .025, 1), _B(30, 0.9, .025, 1)) == (6, 8)   # c = A + k - B(n + k) + 1 = 6 + 10 - 8 + 1
    assert check['results'][0]['change'] == {'direction': 'at_or_below', 'c': 9, 'k': 10, 'n': 20, 'U': 2.0,
                                             'unit': 'mg/L',
                                             'share': {'numerator': 14, 'denominator': 20, 'text': '70.0%'}}
    assert check['line'] == ('Missing readings: 10, not counted in n. The decision changes only if at least 9 of the '
                             '10 read at or below 2\xa0mg/L; of the 20 isolates read, 70.0% did.')


def test_lemma_2_on_the_tables():
    """W(N + 1) <= W(N) + 1 and B(N) <= B(N + 1) for the thresholds the decisions use: one more isolate raises the
    largest count within the panel by at most one and never lowers the smallest count above it."""
    for p in (0.9, 0.95, 0.99):
        for alpha in (0.025, 0.05):
            for d in (1, 1.65, 3.69):
                top = 600 if d == 1 else 150
                w = [_W(n, p, alpha, d) for n in range(1, top + 1)]
                b = [_B(n, p, alpha, d) for n in range(1, top + 1)]
                assert all(w[i + 1] <= w[i] + 1 and b[i] <= b[i + 1] for i in range(top - 1)), (p, alpha, d)


def test_the_cell_key_and_its_line(tmp_path):
    rows = [('TET', '8')] * 96 + [('TET', '>32')] * 4 + [('TET', 'NA')] * 4
    rows += [('CIP', '0.5')] * 22 + [('CIP', '>2')] * 8 + [('CIP', 'not tested')] * 5
    result = analyse_table(table(tmp_path, rows), PANELS, iid=True, ps=(0.99, 0.9, 0.95))
    tet, cip = cell(result), cell(result, 'CIP')
    check = tet['missing_worst_case']
    assert list(check) == ['k', 'n', 'A', 'M', 'results', 'line']
    assert (check['k'], check['n'], check['A'], check['M']) == (4, 104, 4, 4)
    assert [r['quantile'] for r in check['results']] == ['P99', 'MIC90', 'P95']
    assert list(check['results'][0]) == ['quantile', 'p', 'decision', 'worst_case_decision',
                                         'worst_case_unresolved_type', 'outcome', 'change']
    outcomes = {r['quantile']: r['outcome'] for r in check['results']}
    assert outcomes['MIC90'] == 'could_change'                       # W(100) = 4 = A; W(104) = 4 < A + M + k = 8
    mic90 = next(r for r in check['results'] if r['quantile'] == 'MIC90')
    assert mic90['change'] == {'direction': 'above', 'c': 1, 'k': 4, 'n': 100, 'U': 32, 'unit': 'mg/L',
                               'share': {'numerator': 4, 'denominator': 100, 'text': '4.0%'}}
    assert all(r['change'] is None for r in check['results'] if r['outcome'] != 'could_change')
    assert check['line'] == missing_line(check)
    head = 'Missing readings: 4, not counted in n.'
    assert check['line'].startswith(head + ' MIC90')
    cip_check = cip['missing_worst_case']
    assert {r['outcome'] for r in cip_check['results'] if r['quantile'] == 'MIC90'} == {'stays_above'}
    assert all(c['missing_worst_case'] is None for c in result['cells'] if c['missing_readings'] == 0)


def test_the_line_merges_percentiles_with_the_same_sentence():
    def change(direction, c):
        return {'direction': direction, 'c': c, 'k': 3, 'n': 40, 'U': 32.0, 'unit': 'mg/L',
                'share': {'numerator': 3, 'denominator': 40, 'text': '7.5%'}}

    def check(*outcomes):
        names = ['MIC90', 'P95', 'P99']
        return {'k': 3, 'results': [{'quantile': q, 'p': p, 'outcome': o if isinstance(o, str) else 'could_change',
                                     'change': None if isinstance(o, str) else change(*o)}
                                    for q, p, o in zip(names, (0.9, 0.95, 0.99), outcomes)]}
    within = ('Whatever they read, the decision stays within the panel. The value to report and its interval can '
              'still change when they are read.')
    assert missing_line(check('stays_within', 'stays_within', 'stays_within')) == (
        'Missing readings: 3, not counted in n. ' + within)
    assert missing_line(check('unresolved', 'stays_above', 'no_decision')) == (
        'Missing readings: 3, not counted in n. MIC90 and P99: Reading them adds them to n. P95: Whatever they read, '
        'the decision stays above the panel.')
    assert missing_line(check(('above', 2), ('above', 2), 'stays_above')) == (
        'Missing readings: 3, not counted in n. MIC90 and P95: The decision changes only if at least 2 of the 3 read '
        'above 32\xa0mg/L; of the 40 isolates read, 7.5% did. P99: Whatever they read, the decision stays above the '
        'panel.')
    assert missing_line(check(('above', 1), ('above', 2), ('at_or_below', 3))) == (
        'Missing readings: 3, not counted in n. MIC90: The decision changes only if at least 1 of the 3 read above '
        '32\xa0mg/L; of the 40 isolates read, 7.5% did. P95: The decision changes only if at least 2 of the 3 read '
        'above 32\xa0mg/L; of the 40 isolates read, 7.5% did. P99: The decision changes only if at least 3 of the 3 '
        'read at or below 32\xa0mg/L; of the 40 isolates read, 7.5% did.')


def test_no_decision_refused_and_disagreeing_groups(tmp_path):
    rows = [('TET', '8')] * 40 + [('TET', '')] * 2 + [('CIP', 'abc'), ('CIP', 'NA')]
    result = analyse_table(table(tmp_path, rows), PANELS, iid=False)
    check = cell(result)['missing_worst_case']
    assert [r['outcome'] for r in check['results']] == ['no_decision'] * 3
    assert all(r['worst_case_decision'] is None and r['worst_case_unresolved_type'] is None for r in check['results'])
    assert check['line'] == 'Missing readings: 2, not counted in n. Reading them adds them to n.'
    assert cell(result, 'CIP')['status'] == 'REFUSED' and cell(result, 'CIP')['missing_worst_case'] is None
    row = {'missing_readings': 1, 'status': 'ANALYSED',
           'results': [{'n': 5, 'A': 0, 'M': 0}, {'n': 5, 'A': 1, 'M': 0}]}
    with pytest.raises(ArithmeticError):
        missing_worst_case(row, .025, 1)


def test_the_report_shows_the_line_the_term_and_the_work(tmp_path):
    rows = [('TET', '8')] * 96 + [('TET', '>32')] * 4 + [('TET', 'NA')] * 4 + [('CIP', '0.5')] * 40
    path = table(tmp_path, rows)
    result = analyse_table(path, PANELS, iid=True)
    model = build_report(result, CONTEXT)
    group = model['groups'][0]
    assert group['missing_line'] == cell(result)['missing_worst_case']['line']
    assert model['groups'][1]['missing_line'] is None
    text = render_text(model)
    flat = ' '.join(text.split())
    assert ' '.join(group['rows'].replace('\xa0', ' ').split()) + ' Missing readings: 4' in flat
    html = render_html_fragment(model)
    assert f'<p>{shared.escape_html(group["rows"])}</p><p>{shared.escape_html(group["missing_line"])}</p>' in html
    assert ['missing readings', shared.TERMS[4][1]] in model['terms']
    assert [t for t, _ in model['terms']][:5] == ['U', 'n', 'A', 'M', 'missing readings']
    work = model['summary']['work']['groups']
    assert work[0]['title'] == 'Read the missing readings'
    assert work[0]['items'][0]['text'] == ('1 E. coli, TET, MIC90: read or retest the 4 isolates without a reading '
                                           'before reporting')
    workbook = openpyxl().load_workbook(io.BytesIO(outputs.xlsx_bytes(result, model, CONTEXT)))
    sheet = workbook['Report']
    header = [c.value for c in sheet[1]]
    assert header[-1] == 'Missing readings'
    column = header.index('Missing readings') + 1
    values = [sheet.cell(row=r, column=column).value for r in range(2, sheet.max_row + 1)]
    assert values[0] == ('Missing readings: 4, not counted in n. The decision changes only if at least 1 of the 4 '
                         'read above 32\xa0mg/L; of the 100 isolates read, 4.0% did.')
    assert values[3:] == [None, None, None]
    clean = build_report(analyse_table(table(tmp_path, rows[:100], 'clean.csv'), PANELS, iid=True), CONTEXT)
    assert 'missing readings' not in [t for t, _ in clean['terms']]
    assert all(g['title'] != 'Read the missing readings' for g in clean['summary']['work']['groups'])


def openpyxl():
    return pytest.importorskip('openpyxl')


def test_a_request_has_no_cells_and_no_line():
    from panel_mic.request import analyze
    doc = {'reference': {'thresholds': [1, 2], 'counts': [30, 0, 0], 'iid': True}}
    results = analyze(doc)
    assert all('missing_worst_case' not in r for r in results)
    model = build_report(results, dict(CONTEXT, request=doc))
    assert model['groups'][0]['missing_line'] is None


# ---------------------------------------------------------------- missing tokens, spreadsheet errors, interpretations

@pytest.mark.parametrize('text,missing', [
    ('nan', True), ('NaN', True), (' NAN ', True), ('not tested', True), ('Not  Tested', True), ('not\ttested', True),
    ('n.t.', True), ('N.T.', True), ('N.T', False), ('n. t.', False), ('', True), (None, True), ('NA', True),
    ('#N/A', False), ('R', False), ('0.5', False), ('nan nan', False)])
def test_missing_tokens(text, missing):
    assert table_input.is_missing(text) is missing


def test_token_key():
    assert shared.token_key('  Not  \t Tested　') == 'not tested'
    assert shared.TOKEN_RULE == 'strip; each run of white space inside as one space; lower case'
    assert set(shared.MISSING_TOKENS) - {'nan', 'not tested', 'n.t.'} == {
        '', 'na', 'n/a', 'nd', 'nt', '-', '--', '–', '—', '.', 'null', 'none'}
    assert shared.EXCEL_ERRORS == sorted(shared.EXCEL_ERRORS) and len(shared.EXCEL_ERRORS) == 9
    assert shared.INTERPRETATION_TOKENS == ['i', 'intermediate', 'ns', 'r', 'resistant', 's', 'sdd', 'susceptible']


@pytest.mark.parametrize('text,why', [
    ('#N/A', 'excel_error'), (' #div/0! ', 'excel_error'), ('#SPILL!', 'excel_error'), ('R', 'interpretation'),
    ('susceptible', 'interpretation'), ('SDD', 'interpretation'), ('1,024', 'ambiguous'), ('2016-01-04', 'date'),
    ('?4', 'lost_sign'), ('abc', 'text'), ('SUSC', 'text'), ('1e9', 'range'), ('4/0', 'second')])
def test_why_a_reading_cannot_be_read(text, why):
    assert lab_table._why_unparseable(text) == why


def test_the_messages_of_spreadsheet_errors_and_interpretations(tmp_path):
    rows = [('TET', '8')] * 30 + [('TET', '#N/A'), ('TET', 'R'), ('CIP', 'nan'), ('CIP', 'n.t.'), ('CIP', '0.5')]
    result = analyse_table(table(tmp_path, rows), PANELS, iid=True)
    tet = cell(result)
    assert tet['status'] == 'REFUSED' and tet['reason'] == 'UNPARSEABLE_READING:2'
    assert [p['message'] for p in tet['problems']] == [
        messages.unparseable(32, 'mic', '#N/A', 'excel_error'), messages.unparseable(33, 'mic', 'R', 'interpretation')]
    assert tet['problems'][0]['message'] == ('Row 32, column mic: "#N/A" is a spreadsheet formula error, not a reading. '
                                             'Replace it with the reading as your laboratory system printed it, or '
                                             'leave the cell empty if there is no reading.')
    assert tet['problems'][1]['message'] == ('Row 33, column mic: "R" is an interpretation (S, I or R), not an MIC '
                                             'reading. Export the MIC values from your laboratory system, for example '
                                             '0.5, <=0.25 or >16, and run again.')
    cip = cell(result, 'CIP')
    assert (cip['status'], cip['n'], cip['missing_readings']) == ('ANALYSED', 1, 2)


# ---------------------------------------------------------------- the operator =>

def test_the_patterns_differ_from_3_0_0_only_by_the_operator():
    old = {'reading': r'^\s*(<=|=<|>=|≤|≥|<|>|=)?\s*([0-9]*\.?[0-9]+(?:[eE][-+]?[0-9]+)?)(?:\s*/\s*([0-9]*\.?[0-9]+))?\s*$',
           'ambiguous': r'^\s*(<=|=<|>=|≤|≥|<|>|=)?\s*[1-9][0-9]{0,2}[.,][0-9]{3}\s*$'}
    for name, pattern in old.items():
        assert shared.PATTERNS[name] == pattern.replace('=<|', '=<|=>|')
    assert shared.OPERATORS['=>'] == '>=' and table_input._OPERATOR['=>'] == '>='


@pytest.mark.parametrize('text,parsed', [
    ('=>16', ('>=', 16.0, None)), ('=> 16', ('>=', 16.0, None)), (' =>16 mg/L', ('>=', 16.0, None)),
    ('=>2/38', ('>=', 2.0, 38.0)), ('=>0,5', ('>=', 0.5, None)), ('> =16', None), ('= >16', None),
    ('=>1,024', None)])
def test_the_operator_reads_as_at_or_above(text, parsed):
    assert table_input._parse(text) == parsed


def test_a_reading_with_the_operator_in_a_table(tmp_path):
    rows = [('TET', '8')] * 34 + [('TET', '=>32')]
    tet = cell(analyse_table(table(tmp_path, rows), PANELS, iid=True))
    assert tet['status'] == 'ANALYSED' and tet['results'][0]['M'] == 1 and tet['results'][0]['A'] == 0


# ---------------------------------------------------------------- the forbidden words

def test_no_forbidden_word_in_the_code_tests_tools_or_workflows():
    words = re.compile('certif' + '(?:icate|ied)', re.IGNORECASE)
    found = []
    for folder in ('src', 'tests', 'tools', '.github'):
        for path in (ROOT / folder).rglob('*'):
            if path.is_file() and '__pycache__' not in path.parts and path.suffix not in ('.xlsx', '.png', '.pyc'):
                text = path.read_bytes().decode('utf-8', 'replace')
                if path.name.startswith('SWINExportFile_'):
                    text = path.read_bytes().decode('utf-16', 'replace')
                found += [f'{path.relative_to(ROOT)}: {m.group(0)}' for m in words.finditer(text)]
    for path in (ROOT / 'pyproject.toml', ROOT / 'MANIFEST.in'):
        found += [f'{path.name}: {m.group(0)}' for m in words.finditer(path.read_text(encoding='utf-8'))]
    assert found == []
    from panel_mic import request
    assert hasattr(request, 'certify_request') and not hasattr(request, 'certif' + 'ied')


# ---------------------------------------------------------------- a group refused after its panel was read

def test_a_group_refused_after_its_panel_was_read_keeps_its_tested_range(tmp_path, monkeypatch):
    from panel_mic.errors import ValidationError

    def refuse(doc):
        raise ValidationError('cannot be analysed')
    monkeypatch.setattr(lab_table, 'analyze', refuse)
    result = analyse_table(table(tmp_path, [('TET', '8')] * 40), PANELS, iid=True)
    assert cell(result)['status'] == 'REFUSED' and cell(result)['grid'] == [4, 8, 16, 32]
    text = render_text(build_report(result, CONTEXT))
    assert '  1  E. coli, TET, panel P (tested 4 to 32 mg/L)'.replace(' ', ' ') in text
    assert shared.PAGE_TEMPLATES['status.swin'] == 'Sensititre SWIN export, {layout} layout, {encoding}: {records:int} rows.'
    assert 'groups.status.latest' in shared.PAGE_TEMPLATES and 'panels.swin_compact' in shared.PAGE_TEMPLATES
