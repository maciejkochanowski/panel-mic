"""shared.py: the one place of the data the package and the page share. It is deterministic and JSON-serialisable, holds
every listed name, keeps the 3.0.0 rules (the modules that re-export them behave as before), and its patterns are in the
syntax common to Python re and JavaScript RegExp. ``pattern_fixture`` writes the patterns and a probe list with the
matches of Python, for the page's tests, at test time."""
import json
import re

import pytest

from panel_mic import messages, models, panel_table, request, shared, table_input, wording

#: The names that shared.py must define, and the keys the page reads.
LISTED = ['version', 'TRIM_CHARS', 'COLUMN_ALIASES', 'MIC_ALIAS_NORMALISATION', 'MISSING_TOKENS', 'PATTERNS',
          'PATTERN_FLAGS', 'OPERATORS', 'UNITS', 'UNIT_COLUMN_NAMES', 'CONCENTRATION_LIMITS', 'LOG2_TOLERANCE',
          'PRINTED_ALIASES', 'NAME_KEY_RULE', 'PANEL_TABLE_ALIASES', 'PANEL_TEMPLATE', 'PERCENTILE_NAMES', 'NMAX',
          'ABOVE_SLOPE', 'DEFAULT_PERCENTILES', 'RESULT_COLUMNS', 'MESSAGES', 'PROBLEM_MESSAGES', 'REPORT_TEMPLATES', 'CSS',
          'DOCUMENT_HEAD', 'DOCUMENT_TAIL', 'SHEET_NAMES', 'XLSX_COLUMNS', 'SCOPE', 'NOTE', 'CSP', 'QUANTILE_LABELS',
          'RESERVED_COLUMNS', 'PERCENTILE_NAME_OTHER', 'LABEL_SEPARATOR', 'SHOWN_LENGTH', 'ISOLATE_HINT_RATIO',
          'SHELL_SAFE', 'SHELL_SINGLE']

#: The patterns of 3.0.0 (table_input.py of v3.0.0), character for character.
PATTERNS_3_0_0 = {
    'reading': r"^\s*(<=|=<|>=|≤|≥|<|>|=)?\s*([0-9]*\.?[0-9]+(?:[eE][-+]?[0-9]+)?)(?:\s*/\s*([0-9]*\.?[0-9]+))?\s*$",
    'ambiguous': r"^\s*(<=|=<|>=|≤|≥|<|>|=)?\s*[1-9][0-9]{0,2}[.,][0-9]{3}\s*$",
    'unit': r"\s*(mg/l|µg/ml|μg/ml|ug/ml|mcg/ml)\s*$",
}

#: Texts on which every pattern is tried: readings as laboratories print them, spreadsheet dates, numbers with
#: separators, units in several spellings and white space of several kinds.
PROBES = ['Isolate ID', 'SampleID', 'sample_id', 'Acid', 'Strain no.', 'isolateId', 'ID\n', '0.5', '<=0.25', '=<0.25', '≤0.25', '>8', '>=8', '≥8', '<1', '=2', ' 0.5 ', ' 0.5 ', '0.5 mg/L',
          '0.5mg/l', '2 µg/mL', '2 μg/mL', '2 ug/ml', '2 mcg/ml', '2 MG/L', '4/76', '4 / 76', '0.5/9.5', '1,024', '2.048',
          '1.024', '12,500', '0,25', '1,5', '1e-3', '1E3', '.5', '5.', '0', '-1', '+1', 'abc', '', ' ', '2024-01-02',
          '2024-01-02 03:04:05', '2024-1-2', '1/2', '٣', '３', '1 2', '0.25; 0.5; 1', '0,25 0,5 1', '4,8,16', 'NA', '>',
          '<=', '0.5\n', '\t2\t', '8　', '1.0e+06', '1e6', '1e7', '0.000001', '2  mg/L', 'mg/L', '2016-12-09\n',
          '2016-12-09 10:11:12\n', '1,024\n', '2 mg/L\n', '?0.5\n', 'Salmonella enterica\n']


def python_match(name, probe):
    """Python's match of a pattern as the package uses it: fullmatch for a token pattern and for a pattern anchored at
    both ends without white space before its $ (iso_datetime), search for the other anchored patterns."""
    source = shared.PATTERNS[name]
    compiled = re.compile(source, re.IGNORECASE if 'i' in shared.PATTERN_FLAGS.get(name, '') else 0)
    whole = not (source.startswith('^') or source.endswith('$')) or (
        source.startswith('^') and source.endswith('$') and not source.endswith(r'\s*$'))
    return compiled.fullmatch(probe) if whole else compiled.search(probe)


def python_matches():
    """For each pattern and probe: does Python match it (as the package does) and with which groups."""
    out = {}
    for name in shared.PATTERNS:
        out[name] = [None if m is None else [m.group(0), *m.groups()] for m in (python_match(name, p) for p in PROBES)]
    return out


def test_python_matches_the_patterns_as_javascript_does():
    """JavaScript's $ (no m flag) is Python's \\Z; Python's $ also matches before a final line break. Every pattern,
    matched as the package matches it, gives what the same pattern with JavaScript's $ gives, on every probe
    (several end with a line break)."""
    for name, source in shared.PATTERNS.items():
        flags = re.IGNORECASE if 'i' in shared.PATTERN_FLAGS.get(name, '') else 0
        script = re.compile(source[:-1] + r'\Z' if source.endswith('$') else source, flags)
        anchored = source.startswith('^') or source.endswith('$')
        for probe in PROBES:
            ours = python_match(name, probe)
            theirs = script.search(probe) if anchored else re.compile('^(?:' + source + r')\Z', flags).search(probe)
            assert (ours and ours.group(0, *range(1, (ours.re.groups or 0) + 1))) == (
                theirs and theirs.group(0, *range(1, (theirs.re.groups or 0) + 1))), (name, probe)
    assert messages.DATE_LIKE.fullmatch('2016-12-09') and not messages.DATE_LIKE.fullmatch('2016-12-09\n')


def pattern_fixture(path):
    """Write the patterns, their flags, the white space of \\s, the probes and Python's matches as JSON (for the page's
    tests, which run the same patterns as JavaScript RegExp)."""
    data = {'PATTERNS': shared.PATTERNS, 'PATTERN_FLAGS': shared.PATTERN_FLAGS, 'TRIM_CHARS': shared.TRIM_CHARS,
            'probes': PROBES, 'python': python_matches()}
    path.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
    return data


def test_as_json_is_deterministic_serialisable_and_complete():
    first, second = shared.as_json(), shared.as_json()
    assert first == second and json.loads(json.dumps(first)) == first
    assert set(LISTED) <= set(first), set(LISTED) - set(first)
    assert first['version'] == shared.VERSION == __import__('panel_mic').__version__
    assert shared.serialise() == json.dumps(first, sort_keys=True, ensure_ascii=False, separators=(',', ':'))
    assert shared.serialise() == shared.serialise()
    assert all(isinstance(v, str) for v in first['MESSAGES'].values())  # the page reads one flat object of texts


def test_white_space_is_what_python_strips():
    every = ''.join(chr(c) for c in range(0x110000) if chr(c).isspace())
    assert shared.TRIM_CHARS == every
    assert all(re.fullmatch(r'\s', c) for c in shared.TRIM_CHARS)


def test_the_modules_keep_the_3_0_0_rules():
    """The re-exported names are the shared data, and they equal the 3.0.0 values."""
    # the one difference from 3.0.0: the operator => (read as >=) in the reading and ambiguous patterns
    assert table_input._READING.pattern == shared.PATTERNS['reading'] == PATTERNS_3_0_0['reading'].replace('=<|', '=<|=>|')
    assert table_input._AMBIGUOUS.pattern == shared.PATTERNS['ambiguous'] == PATTERNS_3_0_0['ambiguous'].replace(
        '=<|', '=<|=>|')
    assert table_input._UNIT.pattern == shared.PATTERNS['unit'] == PATTERNS_3_0_0['unit']
    assert table_input._UNIT.flags & re.IGNORECASE and not table_input._READING.flags & re.IGNORECASE
    assert table_input._OPERATOR == {None: '=', '=': '=', '<=': '<=', '=<': '<=', '≤': '<=', '<': '<=', '>': '>',
                                     '>=': '>=', '=>': '>=', '≥': '>='}
    # nan, not tested and n.t. are missing tokens since 3.1.0
    assert table_input.MISSING_TOKENS == frozenset({'', 'na', 'n/a', 'nd', 'nt', '-', '--', '–', '—', '.',
                                                     'null', 'none', 'nan', 'not tested', 'n.t.'})
    assert table_input._PRINTED_ALIASES == {0.12: 0.125, 0.06: 0.0625, 0.03: 0.03125, 0.015: 0.015625,
                                            0.016: 0.015625, 0.008: 0.0078125, 0.004: 0.00390625, 0.002: 0.001953125,
                                            0.001: 0.0009765625, 0.0005: 0.00048828125}
    assert (table_input.MINIMUM_CONCENTRATION, table_input.MAXIMUM_CONCENTRATION) == (1e-6, 1e6)
    assert table_input._LOG2_TOLERANCE == 0.1
    assert table_input.QUANTILE_LABELS == {0.5: 'MIC50', 0.9: 'MIC90', 0.95: 'P95', 0.99: 'P99', 0.999: 'P99.9'}
    labels = ['mic50', 'mic90', 'p95', 'p99', 'p99.9']
    suffixes = ('above_pvalue', 'inside_pvalue', 'above_lowest_pvalue', 'bounded', 'set', 'range', 'report_as',
                'isolates_needed', 'point_release')
    assert table_input.RESERVED_COLUMNS == frozenset({
        'species', 'drug', 'panel', 'status', 'reason', 'n', 'n_readings', 'missing_readings', 'duplicates_removed',
        'independence', 'problem_rows', 'concentrations', 'concentrations_source', 'filled_concentrations', 'counts',
        'share_above_top', 'reach', 'share_above_min', 'concentration_aliases', 'range (mg/l)', 'range source',
        '% above top', *labels, *[f'{label}_{suffix}' for label in labels for suffix in suffixes]})
    assert table_input._COLUMN_ALIASES == {'species': ('species', 'organism'),
                                           'drug': ('drug', 'antimicrobial', 'agent', 'antibiotic'),
                                           'mic': ('mic',), 'panel': ('panel', 'plate')}
    assert table_input.MIC_UNIT_COLUMNS == ('mic_unit', 'mic_units', 'concentration_unit', 'unit', 'units')
    assert table_input.MIC_UNITS == frozenset({'mg/l', 'ug/ml', 'mcg/ml'})
    assert (wording.NMAX, wording.ABOVE_SLOPE) == (shared.NMAX, shared.ABOVE_SLOPE) == (5000, 1.2)
    assert wording.NAMES == {0.5: 'MIC50', 0.9: 'MIC90', 0.95: 'P95', 0.99: 'P99'}
    assert [wording.name(p) for p in (0.9, 0.975, 0.8, 0.999)] == ['MIC90', 'P97.5', 'P80', 'P99.9']
    assert request.DEFAULT_PERCENTILES == (0.9, 0.95, 0.99)
    assert panel_table.PANEL_ALIASES == ('panel', 'plate') and panel_table.SHEET == 'Panels'
    assert messages.SHOWN == shared.SHOWN_LENGTH == 60


def test_the_value_messages_are_those_of_3_0_0():
    for call, text in [(lambda: models.real(True, 'p'), 'p must be a finite real number'),
                       (lambda: models.real(0, 'p', minimum=0, open_min=True), 'p is below its permitted range'),
                       (lambda: models.real(1, 'p', maximum=1, open_max=True), 'p is above its permitted range'),
                       (lambda: models.grid(5), 'concentrations must be a sequence'),
                       (lambda: models.grid([2, 1]), 'concentrations must be nonempty, strictly increasing and distinct'),
                       (lambda: request.percentiles([]), 'percentiles must be a nonempty array'),
                       (lambda: request.percentiles([.9, .9]), 'percentiles must be distinct'),
                       (lambda: wording.check_design_effect(101), 'design_effect must be between 1 and 100')]:
        with pytest.raises(ValueError) as exc:
            call()
        assert str(exc.value) == text


def test_patterns_are_written_in_the_syntax_python_and_javascript_share():
    for name, source in shared.PATTERNS.items():
        re.compile(source)
        assert not re.search(r'\(\?[<P=!#a-zA-Z]|\\[AZdDwWbB]|\\[pP]\{', source), name   # no lookarounds, named groups,
        # inline flags, \A, \Z, \d, \w or \b (Unicode classes differ between the two)
        classes = re.findall(r'\[[^\]]*\]', source)
        assert not any('\\s' in c for c in classes), name   # \s is replaced by a class on the page, so never inside one
    assert set(shared.PATTERN_FLAGS.values()) <= {'i'} and set(shared.PATTERN_FLAGS) <= set(shared.PATTERNS)


def test_probe_fixture_for_the_page(tmp_path):
    data = pattern_fixture(tmp_path / 'patterns.json')
    assert json.loads((tmp_path / 'patterns.json').read_text(encoding='utf-8')) == data
    reading = dict(zip(PROBES, data['python']['reading']))
    assert reading['≤0.25'] == ['≤0.25', '≤', '0.25', None] and reading['4 / 76'] == ['4 / 76', None, '4', '76']
    assert reading['abc'] is None and reading['３'] is None   # a full-width digit is not a digit of a reading
    assert dict(zip(PROBES, data['python']['iso_datetime']))['2024-01-02 03:04:05'] is not None
    assert dict(zip(PROBES, data['python']['unit']))['2 MG/L'] == [' MG/L', 'MG/L']
    assert dict(zip(PROBES, data['python']['concentration_ambiguous']))['12,500'] == ['12,500']


def test_templates_and_formatters():
    assert shared.fill('{{a}} {n:int} {x:pct1} {u:g} {e:g4} {t} {h:html}',
                       {'n': 1255, 'x': 0.12345, 'u': 0.0009765625, 'e': 97.5757, 't': 'x', 'h': '<a & "b">\''}) == (
        '{a} 1,255 12.3% 0.000976562 97.58 x &lt;a &amp; &quot;b&quot;&gt;&#39;')
    for share in (0.0005, 0.00125, 0.0625, 0.12345, 0.5, 1 / 3):
        assert shared.percent_one_decimal(share) == wording._pct(share)
    assert shared.message('in_file', file='a.csv', message='x') == 'a.csv: x'
    assert shared.reserved_columns() == set(table_input.RESERVED_COLUMNS)


#: The roles of the column menus of the page (the four roles of the command line and four of the page).
PAGE_ROLES = ['species', 'drug', 'panel', 'mic', 'isolate', 'by', 'drugcol', 'unused']


def test_the_page_texts_of_from_readings_are_here():
    """Every text of the section From readings is a key of PAGE_TEMPLATES, so the page types none of them: the
    headings, help lines and labels of the four steps, the role names of the column menus and the headings of the
    tables of steps 2 and 3. They are plain text (the page escapes them); the sentence on the other roles names them
    through the role keys."""
    texts = shared.PAGE_TEMPLATES
    keys = ['readings.title', 'readings.intro', 'step1.title', 'step1.drop', 'step1.or', 'step1.help', 'step1.paste',
            'step1.sheet', 'button.open_file', 'button.paste', 'button.example', 'step2.title', 'step2.help',
            'step2.roles', 'role.menu', 'forms.title', 'forms.col.written', 'forms.col.read_as', 'forms.col.readings',
            'groups.title', 'groups.col.group', 'groups.col.readings', 'step3.title', 'step3.help',
            'concentrations.col.panel', 'concentrations.col.drug', 'concentrations.col.readings',
            'concentrations.col.tested', 'concentrations.col.u', 'concentrations.col.check', 'concentrations.input',
            'concentrations.input.nopanel', 'button.open_panels', 'button.save_panels_csv', 'button.save_panels_xlsx',
            'step3.hint', 'step4.title', 'step4.label', 'step4.help', 'settings.confidence', 'settings.level.95',
            'settings.level.90', 'settings.deff', 'settings.percentiles', 'settings.deff.help', 'report.title',
            'report.note', 'panels.loaded'] + [f'role.{role}' for role in PAGE_ROLES]
    assert not [k for k in keys if k not in texts]
    assert not [k for k in keys if '<' in texts[k].replace('<=', '') or '&' in texts[k]]
    roles = {role: texts[f'role.{role}'] for role in PAGE_ROLES}
    assert len(set(roles.values())) == len(roles)
    assert shared.fill(texts['step2.roles'], roles) == (
        'Other roles in the menus: Isolate (counts each isolate once), Split groups by (for example source or year), '
        'Readings of one drug (a table with one column per drug).')
    assert shared.fill(texts['concentrations.input'], {'drug': 'CIP', 'panel': 'P1'}) == 'Tested concentrations of CIP on panel P1'
    assert shared.as_json()['PAGE_TEMPLATES'] == texts


def test_the_status_of_step_1_is_made_of_whole_sentences():
    """The separator and decimal fragments of the step-1 status are sentences (a capital letter after a full stop,
    never after a semicolon), and the title-row line does not say again where the column names are."""
    texts = shared.PAGE_TEMPLATES
    seps = [texts['sep.semicolon'], texts['sep.comma'], texts['sep.tab'],
            shared.fill(texts['sep.sheet'], {'sheet': 'data', 'sheets': 2})]
    for key in ('status.read.file', 'status.read.example', 'status.read.pasted'):
        for separator in seps:
            for decimal in (texts['decimal.comma'], texts['decimal.none']):
                line = shared.fill(texts[key], {'name': 'x.csv', 'rows': 90, 'columns': 5, 'separator': separator,
                                                'decimal': decimal, 'header': 2, 'first': 3, 'last': 92})
                assert not re.search(r';\s*[A-Z]', line), line
                assert not re.search(r'[a-z0-9)]\s+[A-Z]', line.replace('Excel', 'excel')), line
                assert line.count('column names are in') == 1
    assert shared.fill(texts['status.read.example'], {
        'name': 'narms_excel_export.csv', 'rows': 90, 'columns': 5, 'separator': texts['sep.semicolon'],
        'decimal': texts['decimal.comma'], 'header': 2, 'first': 3, 'last': 92}) == (
        'Read narms_excel_export.csv (the example): 90 rows of readings and 5 columns. Semicolons separate the columns. '
        'Decimal commas are read as decimal points (0,25 is 0.25). The column names are in row 2; the readings are in '
        'rows 3 to 92. The file stays in this browser.')
    assert shared.fill(texts['status.title_row.one'], {'header': 2}) == 'Row 1 is a title.'
    assert shared.fill(texts['status.title_row.many'], {'header': 4, 'last': 3}) == 'Rows 1 to 3 are titles.'
    assert shared.fill(texts['status.title_line.one'], {'header': 2}) == 'Line 1 is a title.'
    assert shared.fill(texts['status.title_line.many'], {'header': 4, 'last': 3}) == 'Lines 1 to 3 are titles.'


def test_the_groups_status_of_step_2_names_the_isolate_column_in_every_case():
    """The sentence about the isolate column is its own text, so the page adds it whether or not readings are
    missing or unreadable; the count sentence never says "all were read" next to readings that cannot be read."""
    texts = shared.PAGE_TEMPLATES
    values = {'readings': 81, 'g': 1, 'group_w': 'group', 'k': 1, 'cell_w': 'cell', 'reading_w': 'reading'}
    assert shared.fill(texts['groups.status'], values) == '81 readings in 1 group; all were read and none is empty.'
    assert shared.fill(texts['groups.status.unread'], values) == '81 readings in 1 group; none is empty.'
    assert texts['groups.status.no_isolate'] == ('There is no isolate ID column, so each row counts as a separate '
                                                 'isolate: if an isolate appears twice, set its ID column to Isolate.')
    assert texts['groups.status.isolate'] == 'The first row of each isolate is counted.'
    assert 'groups.status.unit' not in texts and 'isolate' not in texts['groups.status.missing']


def test_the_limit_of_the_page_names_the_command_that_analyses_the_group():
    command = 'panel-mic analyse big.csv --panels panels.xlsx --independent-isolates'
    assert shared.fill(shared.PROBLEM_MESSAGES['OUTSIDE_PAGE_DOMAIN.n'], {'n': 5001, 'limit': 5000, 'command': command}) == (
        'This group has 5,001 isolates; the page analyses up to 5,000 per group. Analyse the table on the command '
        'line: ' + command)
    assert shared.message('n_limit_reason', limit=5000) == 'n above 5,000: analyse this group with the panel-mic command'


def test_one_sanitiser_for_reports_workbooks_and_csv():
    from panel_mic import outputs
    assert outputs.sanitise is shared.sanitise
    assert shared.sanitise(''.join(map(chr, range(32))) + 'a\x7f') == (
        '\ufffd' * 9 + '\t\n' + '\ufffd' * 2 + '\r' + '\ufffd' * 18 + 'a\x7f')


def test_the_terms_hold_at_every_confidence_level_and_design_effect():
    """The check term names the counts of the rule at the settings of the run and says what Table 2 of the article
    lists without naming a confidence level, so a report at 90% holds no "95%"; within the panel says, as its meaning
    does, that the panel can locate the percentile."""
    terms = dict(shared.TERMS)
    assert terms['check'].startswith('The counts of the counting rule for this number of isolates, at the confidence '
                                     'level and design effect in Settings:')
    assert 'Table 2 of the article lists them for its confidence level and a design effect of 1' in terms['check']
    assert not any('95' in term or '95' in text for term, text in shared.TERMS)   # the level is {level}
    assert 'so the panel can locate it' in terms['within the panel']
    assert 'so the panel can locate it' in shared.REPORT_TEMPLATES['meaning.within.one']
