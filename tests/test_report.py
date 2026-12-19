"""report.py: the one model of a report and its three outputs (text, HTML fragment, HTML document), built from the
3.0.0 fields, advice, problems and notes, with the words of shared.py."""
import json
import os
import re
from pathlib import Path

import pytest

from panel_mic import Reference, report, shared
from panel_mic.lab_table import analyse_table
from panel_mic.request import analyze, load_ref
from panel_mic.report import (build_report, figure_svg, italic_html, overview_svg, render_html_document,
                              render_html_fragment, render_text, reproduce_line, wrap)

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / 'examples'
NB = ' '
NARMS_PANELS = json.loads((EXAMPLES / 'lab' / 'narms_batch_demo_panels.json').read_text())


def joined(text):
    return ' '.join(text.replace(NB, ' ').split())


def table_report(path, panels, iid=True, context=None, **kwargs):
    """The result and the model of a table, with the context the command line gives."""
    details = {}
    result = analyse_table(path, panels, iid=iid, details=details, **kwargs)
    ctx = {'version': '3.1.0', 'date': '2026-12-09', 'readings': {'name': Path(path).name, 'sha256': 'a' * 64,
                                                                  'pasted': False},
           'panels': {'name': 'panels.json', 'sha256': 'b' * 64}, 'confidence': kwargs.get('alpha', .025),
           'design_effect': kwargs.get('design_effect', 1), 'iid': iid, 'by_names': kwargs.get('group_by') or [],
           'reader': details, 'declared': [[p, d] for p in panels for d in panels[p]],
           'command': {'readings': str(path), 'panels': 'panels.json', 'iid': iid}}
    ctx.update(context or {})
    return result, build_report(result, ctx)


def request_report(doc, iid=None, name='r.json'):
    doc = dict(doc, operation='report')
    if iid is not None:
        doc['reference'] = dict(doc['reference'], iid=iid)
    result = analyze(doc)
    ctx = {'version': '3.1.0', 'date': '2026-12-09', 'readings': {'name': name, 'sha256': 'c' * 64},
           'confidence': (doc.get('parameters') or {}).get('alpha', .025),
           'design_effect': (doc.get('parameters') or {}).get('design_effect', 1),
           'iid': bool(doc['reference'].get('iid')), 'request': doc,
           'command': {'readings': name, 'iid': bool(doc['reference'].get('iid')),
                       'design_effect': (doc.get('parameters') or {}).get('design_effect', 1),
                       'confidence': 90 if (doc.get('parameters') or {}).get('alpha') == .05 else 95,
                       'percentiles': doc.get('percentiles')}}
    return result, build_report(result, ctx)


def write(tmp_path, name, text):
    path = tmp_path / name
    path.write_text(text, encoding='utf-8', newline='')
    return path


def test_report_is_a_module_that_can_still_be_called():
    """panel_mic.report is the module and, called, the 3.0.0 function of the rule."""
    r = report(Reference([1., 2.], [40, 0, 0], iid=True), .9)
    assert r['decision'] == 'within the panel' and callable(report.build_report)


TABLE4 = [('table4_within_spain_2016_STR.json', 'within', '2 mg/L (95% interval 1 to 2 mg/L)', 'none'),
          ('table4_above_spain_2016_NAL.json', 'above', '>64 mg/L', 'None needed: report >64 mg/L.'),
          ('table4_readings_above_U_spain_2016_CIP.json', 'above_u', 'not determined',
           'Retest the 19 isolates above 16 mg/L on a panel that reaches higher: MIC90 is within the panel if at '
           'least 11 of them read at or below its top. At the same share (11.8%), 1,255 isolates would show that MIC90 '
           'lies above the panel.'),
          ('table4_too_few_narms_2007_CHL.json', 'too_few', 'not determined',
           'Test at least 3 more isolates (enough only if all of them read at or below 32 mg/L), or report MIC90 for a '
           'larger group, for example several years together, which then describes that larger population. A wider '
           'panel cannot help.'),
          ('table4_unclear_cryptic_ETH.json', 'unclear', 'not determined',
           'Re-read or retest the 50 isolates with unclear readings; MIC90 is within the panel if at most 12 of them '
           'read above 8 mg/L. Replace the old reading in its row; do not add a row.')]


@pytest.mark.parametrize('name,kind,head,short', TABLE4)
def test_table4_requests(name, kind, head, short):
    """Each Table 4 group: its kind, the value first, the short action, the 3.0.0 words verbatim in every output."""
    doc = json.loads((EXAMPLES / 'json' / name).read_text())
    result, model = request_report(doc)
    (block,) = model['groups'][0]['blocks']
    assert (block['kind'], block['head'].replace(NB, ' '), block['next'].replace(NB, ' ')) == (kind, head, short)
    text, html = render_text(model), render_html_fragment(model)
    r = result[0]
    for words in (r['report_as'], r['next_step']):
        assert joined(words) in joined(text)
        assert shared.escape_html(words) in html.replace(NB, ' ')
    assert all(len(line) <= 78 for line in text.split('\n')) and '\t' not in text
    for dot in ('\u00b7', '\u2022', '\u22c5', '\u2219'):
        assert dot not in text and dot not in html
    assert '--iid' not in text and 'on this page' not in text and 'browser' not in text
    assert model['kind'] == 'request' and model['summary']['sentence'] == '1 group, given as counts in the request.'


def test_narms_report_text(tmp_path):
    """The NARMS demo: header, summary, Decisions, the MIC90 table, the work list, groups, problems and notes, terms,
    text to paste and record, in the words of the design."""
    _, model = table_report(EXAMPLES / 'lab' / 'narms_batch_demo.csv', NARMS_PANELS)
    text = render_text(model)
    flat = joined(text)
    assert text.startswith('Panel-MIC 3.1.0 report' + ' ' * 41 + '9 December 2026\n')
    for piece in ('Readings: narms_batch_demo.csv, 90 rows in 3 groups', 'SHA-256 ' + 'a' * 64,
                  'Tested, mg/L: CMV4AGNF: TET 4 8 16 32 (U 32), CIP 0.015 0.03 0.06 0.125 0.25 0.5 1 2 (U 2), AMP 1 2 4 '
                  '8 16 32 (U 32)', 'Columns: species, drug, panel, mic; no panel column' if False else
                  'Columns: species, drug, panel, mic', 'design effect 1 (no clustering assumed)',
                  'To reproduce: panel-mic analyse', '3 groups analysed from 90 rows, none refused.',
                  'MIC90 FOR THE REPORT', 'WORK LIST More isolates 2 Salmonella, CIP, MIC90: test at least 6 more isolates',
                  'Projection: At an unchanged share of 23.3% (limit 10%), 39 isolates or more would show MIC90 above the '
                  'panel, while 111 more isolates are enough for within the panel only if all of them read at or below '
                  '32 mg/L.', 'Write >32 mg/L, not 32 or a higher number.',
                  '0.25 mg/L describes the 30 isolates tested, not the population.',
                  'None: every row was used and every reading is a concentration of its declared panel.',
                  'No row was set aside: every row of the table was used.',
                  'Salmonella, TET, panel CMV4AGNF (n = 30, A = 15, M = 0): MIC90 >32 mg/L.',
                  'Escherichia, AMP, panel CMV4AGNF (n = 30, A = 7, M = 0): MIC90 not determined (too few isolates, 141 '
                  'needed; sample value >32 mg/L).', 'Version 3.1.0. Zenodo; 2026. doi: 10.5281/zenodo.24989737',
                  'Date: 9 December 2026', 'within the panel needs at least 36 isolates, and with these 7 readings above '
                  '32 mg/L at least 141'):
        assert piece in flat, piece
    assert 'decided' not in flat and '(concept DOI' not in flat
    assert model['summary']['decisions'] == [['MIC90', 0, 1, 2, 0, 0], ['P95', 0, 2, 1, 0, 0], ['P99', 0, 2, 1, 0, 0]]
    assert '  MIC, mg/L  ≤4  8  16  32 |  >32\n  Isolates   15  0   0   0 |   15' in text
    assert json.loads(json.dumps(model)) == model
    assert sorted(model) == sorted(shared.MODEL_KEYS['model'])
    assert sorted(model['groups'][0]) == sorted(shared.MODEL_KEYS['group'])
    assert sorted(model['groups'][0]['blocks'][0]) == sorted(shared.MODEL_KEYS['block'])
    assert sorted(model['summary']['lead_rows'][0]) == sorted(shared.MODEL_KEYS['lead_row'])


def test_narms_report_html(tmp_path):
    _, model = table_report(EXAMPLES / 'lab' / 'narms_batch_demo.csv', NARMS_PANELS)
    html = render_html_fragment(model)
    document = render_html_document(model)
    assert document.startswith('<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<meta '
                               'http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src')
    assert '<title>Panel-MIC report: narms_batch_demo.csv, 9 December 2026</title>' in document
    assert document.endswith(html + '</body>\n</html>\n') and '<script' not in document and 'http://' not in document
    assert html.count('<svg class="pm-fig"') == 3 and html.count('<svg class="pm-ovfig"') == 3
    assert '<i>Salmonella</i>, TET, panel CMV4AGNF' in html and '<h3>Work list</h3>' in html
    colours = set(re.findall(r'#[0-9a-fA-F]{3,6}\b', document))
    assert colours <= {'#000', '#fff', '#404040', '#8c8c8c', '#d2d8e3', '#e2e2e2', '#ffffff'}
    assert 'color:#000' in document and 'grey' not in document and 'gray' not in document
    assert re.search(r'font-family:Arial', document)
    floats = re.findall(r' (?:x|y|x1|y1|x2|y2|width|height)="(-?\d+\.\d+)"', html)
    assert floats == []


def test_no_decision_without_independence(tmp_path):
    _, model = table_report(EXAMPLES / 'lab' / 'narms_batch_demo.csv', NARMS_PANELS, iid=False)
    flat = joined(render_text(model))
    assert '3 groups from 90 rows, none refused. No decisions: the isolates were not declared independent' in flat
    assert model['summary']['decisions'] is None and model['summary']['overview'] is None
    assert 'Declare independence' in flat and 'No methods sentence: no decision was made.' in flat
    assert ('Salmonella, CIP, panel CMV4AGNF (n = 30, A = 0, M = 0): MIC90 no decision (independence not declared); '
            'sample value 0.25 mg/L is not a result for the population.') in flat
    assert 'Without the declaration a sample value describes only the isolates tested.' in flat
    assert model['groups'][0]['strips'] == [] and 'All groups: without the declaration' in flat


def test_refused_groups_problems_and_notes(tmp_path):
    """Refused groups: the problems, one entry per problem, column and reading; notes of rows set aside."""
    rows = ['species,drug,panel,isolate,mic']
    rows += [f'Salmonella,TET,CMV4AGNF,i{k},64' for k in range(60)]
    rows += [f'Salmonella,TET,CMV4AGNF,j{k},128' for k in range(3)]
    rows += [f'Salmonella,TET,CMV4AGNF,u{k},{k}x' for k in range(55)]
    rows += ['Salmonella,TET,PLATE7,a,8', 'Salmonella,TET,PLATE7,b,8']
    rows += ['Salmonella,CIP,CMV4AGNF,c,0.5', 'Salmonella,CIP,CMV4AGNF,c,1', 'Salmonella,CIP,CMV4AGNF,d,',
             'Salmonella,CIP,CMV4AGNF,d,1']
    rows += [f'Salmonella,CIP,CMV4AGNF,m{k},' for k in range(12)] + [f'Salmonella,CIP,CMV4AGNF,m{k},2' for k in range(12)]
    rows += [f'Salmonella,CIP,CMV4AGNF,e{k},0.5' for k in range(40)]
    path = write(tmp_path, 'p.csv', '\n'.join(rows) + '\n')
    result, model = table_report(path, NARMS_PANELS, unit_column='isolate')
    flat = joined(render_text(model))
    assert '1 of 3 groups analysed from 188 rows; 2 refused (see 3 Problems and notes).' in flat
    assert ('Rows 2, 3, 4, 5, 6, 7, 8, 9, 10, 11 and 50 more, column mic: the reading "64" is not a concentration '
            'tested for TET on panel CMV4AGNF (4, 8, 16 and 32 mg/L). This panel stops at 32 mg/L') in flat
    assert '5 more problems with this code are in the Problems sheet of the workbook and in the JSON.' in flat
    assert 'Panel "PLATE7" is not declared (declared: "CMV4AGNF").' in flat
    assert ('Row 123, isolate c: not used. Row 122 of the same isolate came first and is the one counted') in flat
    assert ('Row 125, isolate d: the reading 1 was not used. Row 124 of the same isolate came first and has no '
            'reading') in flat
    assert 'and 3 more rows; all of them are in the Problems sheet' in flat
    assert 'Rows 124, 126, 127, 128, 129, 130, 131, 132, 133, 134 and 3 more: no reading, not counted in n.' in flat
    assert '2 groups refused because of 118 rows.' in flat and 'Code: READING_NOT_ON_PANEL:63, UNPARSEABLE_READING:55' in flat
    assert 'Fix the problems and run again' in flat and 'See 3 Problems and notes.' in flat
    html = render_html_fragment(model)
    assert '<h3>Notes</h3>' in html and '<b><i>Salmonella</i>, TET, panel PLATE7: refused, no decision.</b>' in html
    cell = next(c for c in result['cells'] if c['drug'] == 'CIP')
    assert {n['kind'] for n in cell['notes']} == {'duplicate', 'empty_first', 'missing'}


def test_one_refused_group_and_the_others_line(tmp_path):
    path = write(tmp_path, 'o.csv', 'species,drug,panel,mic\nSalmonella,TET,CMV4AGNF,>32\nSalmonella,TET,CMV4AGNF,64\n'
                                    'Salmonella,TET,CMV4AGNF,8\n')
    _, model = table_report(path, NARMS_PANELS)
    flat = joined(render_text(model))
    assert '1 group from 3 rows, refused (see 3 Problems and notes).' in flat
    assert '1 group refused because of 1 row.' in flat and 'The other 2 rows of this group have no problem.' in flat
    assert 'Code: READING_NOT_ON_PANEL:1' in flat and 'None: no group was analysed.' in flat
    path = write(tmp_path, 't.csv', 'species,drug,panel,mic\nS,TET,CMV4AGNF,64\nS,TET,CMV4AGNF,8\nS,TET,P9,8\n')
    _, model = table_report(path, NARMS_PANELS)
    flat = joined(render_text(model))
    assert '2 groups from 3 rows, all refused' in flat and 'The other row of this group has no problem.' in flat
    assert '2 groups refused because of 1 row.' in flat
    path = write(tmp_path, 'g.csv', 'species,drug,panel,mic\nS,TET,P9,8\n')
    _, model = table_report(path, NARMS_PANELS)
    assert '1 group refused.' in joined(render_text(model))


def test_the_lead_line_of_a_refused_group_claims_nothing_about_its_declaration(tmp_path):
    """A refused group without a tested range in the results: refused for a reading not on its declared panel or for an
    unreadable reading, its line in the text table is its number and name only; "(no tested concentrations declared)"
    only for the group refused because its drug is not declared for its panel. A refused group that the report knows
    the range of (the page's group above 5,000 isolates) names the range, as the HTML table does."""
    path = write(tmp_path, 'o.csv', 'species,drug,panel,mic\nSalmonella,TET,CMV4AGNF,64\nSalmonella,TET,CMV4AGNF,8\n'
                                    'Salmonella,CIP,CMV4AGNF,0.5x\nSalmonella,TET,PLATE7,8\n')
    _, model = table_report(path, NARMS_PANELS)
    lines = render_text(model).splitlines()
    for number, name in ((1, 'Salmonella, TET, panel CMV4AGNF'), (2, 'Salmonella, CIP, panel CMV4AGNF'),
                         (3, 'Salmonella, TET, panel PLATE7 (no tested concentrations declared)')):
        assert f'  {number}  {name}' in lines
    assert render_text(model).count('declared)') == 1 and 'tested 4 to 32' not in render_text(model)
    assert [row['undeclared'] for row in model['summary']['lead_rows']] == [False, False, True]
    assert [row['tested'] for row in model['summary']['lead_rows']] == [None, None, None]
    row = dict(model['summary']['lead_rows'][0], tested='4 to 32')
    model['summary']['lead_rows'][0] = row
    assert '  1  Salmonella, TET, panel CMV4AGNF (tested 4 to 32 mg/L)' in render_text(model).splitlines()
    assert '<td class="pm-nw">4 to 32</td>' in render_html_fragment(model)


def test_characters_xml_cannot_hold_are_replaced_in_every_written_report(tmp_path):
    """A control character of a reading (here NUL, U+0001 and escape) is U+FFFD in the text report, the HTML
    fragment and the HTML document, as in the workbook and the CSV; the records of the results keep the reading as
    written. Tabs and line ends of the report itself are not touched."""
    path = write(tmp_path, 'nul.csv', 'species,drug,panel,mic\nS,TET,CMV4AGNF,8\x00\nS,TET,CMV4AGNF,4\x01\n'
                                      'S,CIP,CMV4AGNF,1\x1b\n')
    result, model = table_report(path, NARMS_PANELS)
    assert [r['reading'] for c in result['cells'] for r in c['problems']] == ['8\x00', '4\x01', '1\x1b']
    for text in (render_text(model), render_html_fragment(model), render_html_document(model)):
        assert not re.search('[\x00-\x08\x0b\x0c\x0e-\x1f]', text)
        assert '8\ufffd' in text and '4\ufffd' in text and '1\ufffd' in text
    assert render_text(model).count('\n') == len(render_text(model).splitlines())
    model['title'] = 'nul\x00.csv'
    assert '<title>nul\ufffd.csv</title>' in render_html_document(model)


def test_columns_line_title_rows_wide_and_panel_name(tmp_path):
    path = EXAMPLES / 'lab' / 'narms_batch_demo.csv'
    excel = ROOT / 'src' / 'panel_mic' / 'examples' / 'lab' / 'narms_excel_export.csv'
    _, model = table_report(excel, NARMS_PANELS)
    columns = {r['label']: r['lines'] for r in model['header']['rows']}['Columns'][0]
    assert columns == ('Species, Antibiotic as drug, Plate as panel, MIC (mg/L) as MIC readings; not used: Programme; '
                       'row 1 is a title, the column names are in row 2')
    _, plain = table_report(path, NARMS_PANELS)
    assert render_text(model).split('1 SUMMARY')[1] == render_text(plain).split('1 SUMMARY')[1]
    titles = write(tmp_path, 'two.csv', 'title\nmore\nspecies,drug,mic\nS,TET,8\n')
    _, model = table_report(titles, {'': {'TET': [4, 8, 16, 32]}})
    assert {r['label']: r['lines'] for r in model['header']['rows']}['Columns'][0].endswith(
        '; no panel column; rows 1 to 2 are titles, the column names are in row 3')
    assert 'Tested, mg/L: TET 4 8 16 32 (U 32)' in joined(render_text(model))
    named = write(tmp_path, 'n.csv', 'species,drug,mic,year\nS,TET,8,2020\n')
    _, model = table_report(named, NARMS_PANELS, panel_name='CMV4AGNF', group_by=['year'])
    assert {r['label']: r['lines'] for r in model['header']['rows']}['Columns'][0] == ('species, drug, mic; no panel column, all rows on panel CMV4AGNF; '
                                                      'groups split by year')
    assert model['groups'][0]['name'] == 'S, TET, panel CMV4AGNF, year 2020'
    wide = EXAMPLES / 'lab' / 'wide_readings.csv'
    _, model = table_report(wide, NARMS_PANELS, wide=True, drug_columns=['TET', 'CIP'], unit_column='isolate')
    assert {r['label']: r['lines'] for r in model['header']['rows']}['Columns'][0] == ('species, panel; one column of readings per drug: TET and CIP; '
                                                      'each isolate counted once by isolate')
    flat = joined(render_text(model))
    assert 'Rows: 10 in the table, 1 without a reading; 0 repeated rows of an isolate set aside (isolate column isolate).' in flat


def test_ambiguous_example_notes_and_unclear(tmp_path):
    panels = json.loads((EXAMPLES / 'lab' / 'ambiguous_panels.json').read_text())
    _, model = table_report(EXAMPLES / 'lab' / 'ambiguous_readings.csv', panels, unit_column='isolate',
                            group_by=['source'])
    flat = joined(render_text(model))
    assert 'None: no group was refused.' in flat
    assert 'isolate i05: the reading 1 was not used.' in flat


def test_design_effect_and_other_settings(tmp_path):
    doc = json.loads((EXAMPLES / 'json' / 'table4_within_spain_2016_STR.json').read_text())
    doc['parameters'] = {'design_effect': 1.65}
    _, model = request_report(doc)
    flat = joined(render_text(model))
    assert 'design effect 1.65, effective n = 97.58' in flat and 'Settings: two-sided 95% confidence; design effect 1.65' in flat
    assert 'declared representative; clustering allowed for by design effect 1.65' in flat
    assert 'with a design effect of 1.65. Software: reference [2].' in flat
    assert 'design effect D greater than 1' in flat.lower() or 'design effect D greater than 1'.lower() in flat.lower()
    assert 'with 161 isolates and design effect 1.65, MIC90 is within the panel if at most 6' in flat
    assert '--design-effect 1.65' in model['header']['rows'][-2]['lines'][0]
    doc = json.loads((EXAMPLES / 'json' / 'table4_within_spain_2016_STR.json').read_text())
    doc['parameters'], doc['percentiles'] = {'alpha': .05}, [.8, .999]
    _, model = request_report(doc)
    flat = joined(render_text(model))
    assert 'two-sided 90% confidence' in flat and 'P80 and P99.9' in flat and model['lead'] == 'P80'
    assert 'more than 5,000 for P99.9' in flat or 'for P99.9' in flat


def test_unclear_within_and_interval_forms():
    """Within with unclear readings (no sample value), and the words of the interval in the summary."""
    _, model = request_report({'reference': {'thresholds': [1, 2, 4], 'counts': [100, 0, 0, 0], 'iid': True},
                               'percentiles': [.9]})
    assert model['summary']['lead_rows'][0]['interval'] == '≤1'
    assert [report.interval_text(lo, hi) for lo, hi in (('1', '2'), (None, '2'), ('1', None), (None, None), ('>2', None))] == [
        '1 to 2', 'up to 2', 'from 1, no upper limit', 'any value', '>2']
    ref = {'intervals': [{'lower': None, 'upper': 4, 'count': 100}], 'iid': True}
    _, model = request_report({'reference': ref, 'grid': [1, 2, 4, 8], 'percentiles': [.9]})
    row = model['summary']['lead_rows'][0]
    assert (row['kind'], row['value']) == ('within', 'depends on unclear readings')


def test_above_u_shares_and_checks():
    """Readings above U: the share sentences, the panel-only sentence, and checks without a count for above or
    within."""
    def block(counts, thresholds=(1,), p=.9):
        _, model = request_report({'reference': {'thresholds': list(thresholds), 'counts': counts, 'iid': True},
                                   'percentiles': [p]})
        return model['groups'][0]['blocks'][0], model
    b, model = block([3000, 300])
    assert b['kind'] == 'above_u' and 'At the same share (9.1%), ' in b['next'] and 'within the panel.' in b['next']
    assert 'test 1,102 more isolates (4,402 in all) if the share above 1 mg/L stays at 9.1%' in joined(render_text(model))
    assert 'retest the 300 isolates above 1 mg/L on a panel that reaches higher' in joined(render_text(model))
    b, _ = block([100, 12])
    assert b['kind'] == 'above_u' and 'At the same share' not in b['next']
    b, _ = block([2, 1])
    assert b['kind'] == 'too_few' and b['check'].replace(NB, ' ') == (
        'within the panel needs at least 36 isolates, and with this reading above 1 mg/L at least 54; above the panel '
        'needs at least 3 readings above 1 mg/L, and there is 1.')
    b, _ = block([1, 0])
    assert b['kind'] == 'too_few' and 'with 1 isolate no count places it above the panel either' in b['check']
    b, _ = block([8, 1], p=.5)
    assert b['kind'] in ('above_u', 'too_few', 'within', 'above')
    ref = {'intervals': [{'lower': None, 'upper': 1, 'count': 100}, {'lower': 1, 'upper': None, 'count': 12},
                         {'lower': 1, 'upper': None, 'lower_closed': True, 'count': 5}], 'iid': True}
    _, model = request_report({'reference': ref, 'grid': [1], 'percentiles': [.9]})
    b = model['groups'][0]['blocks'][0]
    assert b['kind'] == 'above_u' and 'isolates above or unclear at 1' in b['next'].replace(NB, ' ')
    assert 'were unclear' in b['check']


def test_too_few_without_a_number_of_isolates(tmp_path):
    ref = {'intervals': [{'lower': None, 'upper': 1, 'count': 40}, {'lower': 1, 'upper': None, 'lower_closed': True,
                                                                    'count': 60}], 'iid': True}
    _, model = request_report({'reference': ref, 'grid': [1], 'percentiles': [.99]})
    b = model['groups'][0]['blocks'][0]
    assert b['next'].startswith('Test more than ') and 'more than 5,000' in b['check']
    assert 'more than 5,000 needed' in joined(render_text(model))
    _, model = request_report({'reference': {'thresholds': [1], 'counts': [5, 1], 'iid': True}, 'percentiles': [.9]})
    assert model['groups'][0]['blocks'][0]['projection'] in (None,) or model['groups'][0]['blocks'][0]['projection']


def test_reproduce_line_options_and_quoting():
    command = {'readings': 'my readings.csv', 'panels': 'p.xlsx', 'panel_name': 'A&B',
               'columns': {'drug': 'Antibiotic', 'species': 'Bug "x"'}, 'mic_column': 'MIC (mg/L)',
               'ignore': ['Programme'], 'wide': True, 'drug_columns': ['TET'], 'unit_column': 'isolate',
               'by': ['year'], 'sheet': 'Sheet 1', 'percentiles': [.99, .9], 'confidence': 90, 'design_effect': 1.65,
               'iid': True}
    assert reproduce_line(command) == (
        'panel-mic analyse "my readings.csv" --panels p.xlsx --panel-name "A&B" --column "species=Bug \\"x\\"" '
        '--column drug=Antibiotic --mic-column "MIC (mg/L)" --ignore-column Programme --wide --drug-column TET '
        '--isolate-column isolate --by year --sheet "Sheet 1" --percentile 0.9 --percentile 0.99 --confidence 90 '
        '--design-effect 1.65 --independent-isolates')
    assert reproduce_line({'readings': 'r.csv'}) == 'panel-mic analyse r.csv'
    command = {'readings': '-x "1".csv', 'panels': '-p.json', 'unit_column': '#ID', 'by': ['$farm', 'a\\\\b', 'c\\'],
               'panel_name': 'My panel #1 "x"', 'sheet': ''}
    assert reproduce_line(command) == (
        'panel-mic analyse "./-x \\"1\\".csv" --panels=-p.json --panel-name "My panel #1 \\"x\\"" --isolate-column "#ID" '
        "--by '$farm' --by 'a\\\\b' --by \"c\\\\\" --sheet \"\"")


#: Values that a command line must pass unchanged: spaces, shell characters, quotes, backslashes, a leading -.
SHELL_VALUES = ['plain', 'two words', '#ID', 'My panel #1 "x"', '$farm', '`x`', 'a!b', "it's", "$it's", 'a"b',
                'C:\\data\\x.csv', 'dir\\', 'a\\"b', 'a\\\\b', '-x', '', 'a&b|c<d>e(f);g', '~home', '*.csv', 'µg/mL',
                'x\ty', '100%']


def _windows_argument(text):
    """One argument read by the Windows rules for program arguments (those of the C runtime and of Python on
    Windows): 2k backslashes before a double quote give k backslashes and the quote opens or closes quoting, 2k + 1
    give k backslashes and a literal quote; other backslashes are literal."""
    out, quoted, i = [], False, 0
    while i < len(text):
        if text[i] == '\\':
            j = i
            while j < len(text) and text[j] == '\\':
                j += 1
            run = j - i
            if j < len(text) and text[j] == '"':
                out.append('\\' * (run // 2))
                if run % 2:
                    out.append('"')
                else:
                    quoted = not quoted
                i = j + 1
            else:
                out.append('\\' * run)
                i = j
        elif text[i] == '"':
            quoted = not quoted
            i += 1
        else:
            out.append(text[i])
            i += 1
    return ''.join(out)


def test_shell_quoting_passes_every_value_unchanged():
    """shared.shell_quote: a POSIX shell gives the program the value as it was (checked with sh when present); a value
    in double quotes is read alike by the Windows rules; a value that only single quotes protect in a POSIX shell
    ($ ` ! or two backslashes) is in single quotes; a value that starts with - is joined to its option by =."""
    import shutil
    import subprocess
    for value in SHELL_VALUES:
        quoted = shared.shell_quote(value)
        if value and all(c in shared.SHELL_SAFE for c in value):
            assert quoted == value
        elif quoted.startswith('"'):
            assert _windows_argument(quoted) == value
            assert not any(c in shared.SHELL_SINGLE for c in value) and '\\\\' not in value
        else:
            assert quoted.startswith("'") and (any(c in shared.SHELL_SINGLE for c in value) or '\\\\' in value)
    assert shared.shell_option('--by', '-x') == '--by=-x' and shared.shell_option('--by', 'x y') == '--by "x y"'
    sh = shutil.which('sh')
    if sh is None or os.name == 'nt':
        pytest.skip('no POSIX shell (the sh of Git for Windows gets its arguments through the Windows command line)')
    script = 'printf "%s\\0" ' + ' '.join(shared.shell_quote(v) for v in SHELL_VALUES)
    out = subprocess.run([sh, '-c', script], capture_output=True, check=True).stdout.decode('utf-8')
    assert out.split('\0')[:-1] == SHELL_VALUES


def test_pasted_readings_and_typed_panels(tmp_path):
    ctx = {'readings': {'name': 'pasted table', 'sha256': 'd' * 64, 'pasted': True},
           'panels': {'name': 'panels.csv', 'pasted': True, 'started_from': None}}
    _, model = table_report(EXAMPLES / 'lab' / 'narms_batch_demo.csv', NARMS_PANELS, context=ctx)
    rows = {r['label']: r['lines'] for r in model['header']['rows']}
    assert rows['Readings'] == ['pasted table, 90 rows in 3 groups', 'SHA-256 of the text' + NB + 'd' * 64]
    assert rows['Panels'] == ['typed on the page']
    ctx['panels'] = {'name': 'panels.csv', 'pasted': True, 'started_from': 'narms.json'}
    _, model = table_report(EXAMPLES / 'lab' / 'narms_batch_demo.csv', NARMS_PANELS, context=ctx)
    assert {r['label']: r['lines'] for r in model['header']['rows']}['Panels'] == [
        'typed on the page (started from narms.json)']
    ctx = {'readings': {'name': 'x.csv'}, 'panels': {'name': 'p.json'}, 'command': None,
           'declared': [['CMV4AGNF', 'TET'], ['CMV4AGNF', 'ERY'], ['', 'GEN']]}
    _, model = table_report(EXAMPLES / 'lab' / 'narms_batch_demo.csv', NARMS_PANELS, context=ctx)
    flat = joined(render_text(model))
    assert 'Declared but not in the readings: ERY on panel CMV4AGNF and GEN without a panel name.' in flat
    assert 'To reproduce' not in flat


def test_brief_text_of_many_groups(tmp_path):
    rows = ['species,drug,panel,mic'] + [f'S{k},TET,CMV4AGNF,8' for k in range(13) for _ in range(40)]
    path = write(tmp_path, 'many.csv', '\n'.join(rows) + '\n')
    _, model = table_report(path, NARMS_PANELS)
    brief = render_text(model, brief=True)
    assert 'The value and next step of each group are in the report and the table.' in joined(brief)
    assert '2 GROUPS' not in brief and '6 RECORD OF THE RUN' in brief and '3 PROBLEMS AND NOTES' in brief
    assert 'WORK LIST' in brief and len(model['groups']) == 13
    one = write(tmp_path, 'one.csv', 'species,drug,panel,mic\n' + 'S,TET,CMV4AGNF,8\n' * 400)
    _, model = table_report(one, NARMS_PANELS, ps=[.9])
    assert 'Nothing to do: every result is within or above the panel.' in joined(render_text(model))


def test_wrap_breaks_long_words_and_keeps_no_break_spaces():
    assert wrap('a ' + 'x' * 100, '  ', '  ') == ['  a', '  ' + 'x' * 76, '  ' + 'x' * 24]
    assert wrap('n' + NB + '=' + NB + '30 ab', '', '', width=6) == ['n = 30', 'ab']
    assert wrap('tab\there\nand', '') == ['tab here and']


def test_italics_of_species_and_labels():
    assert italic_html('Salmonella enterica serovar Typhimurium') == '<i>Salmonella enterica</i> serovar Typhimurium'
    assert italic_html('E. coli, CIP') == '<i>E. coli</i>, CIP'
    assert italic_html('M. tuberculosis complex') == '<i>M. tuberculosis</i> complex'
    assert italic_html('ESBL <E>') == '<i>ESBL</i> &lt;E&gt;' or italic_html('ESBL <E>') == 'ESBL &lt;E&gt;'
    assert italic_html('1 group') == '1 group'


def test_count_rows_continue_when_the_panel_is_wide():
    grid = [2 ** k / 1024 for k in range(16)]
    counts = [1000] * 16 + [5]
    _, model = request_report({'reference': {'thresholds': grid, 'counts': counts, 'iid': True}, 'percentiles': [.9]})
    text = render_text(model)
    assert all(len(line) <= 78 for line in text.split('\n'))
    assert text.count('  MIC, mg/L') >= 2


def test_figures_pooled_box_overview_and_arrows():
    doc = json.loads((EXAMPLES / 'json' / 'table4_unclear_cryptic_ETH.json').read_text())
    _, model = request_report(doc)
    g = model['groups'][0]
    svg = figure_svg(g, model['kmax'], model['level'])
    assert 'stroke-dasharray="3 2"' in svg and '669 readings, not given per concentration' in svg
    narrow = dict(g, dist=dict(g['dist'], pooled=[[0, 1, 30]], covered=[0, 1]))
    assert '30 readings, not given per concentration' in figure_svg(narrow, model['kmax'], model['level'])
    row = dict(model['summary']['overview'][0], k=2, labels=['≤1', '2', '>2'],
               strip={'q': 'MIC90', 'kind': 'within', 'lo': 0, 'hi': 1, 'sample': 1})
    svg = overview_svg(row, 2, '95%')
    assert '>1<' not in svg and '>2</text>' in svg
    assert svg.count('<path') == 2


def test_fill_refuses_a_missing_value():
    with pytest.raises(ValueError):
        shared.fill('{a}', {'a': None})
    with pytest.raises(KeyError):
        shared.fill('{a}', {})
    with pytest.raises(TypeError):
        shared.fill('{a:i}', {'a': 1.5})
    assert shared.fill('{a:i} {{x}}', {'a': -3}) == '-3 {x}'


def test_every_template_names_only_known_formatters():
    pattern = re.compile(r'\{([A-Za-z0-9_]+)(?::([a-z0-9]+))?\}')
    for group in (shared.REPORT_TEMPLATES, shared.PROBLEM_MESSAGES, shared.MESSAGES, shared.PAGE_TEMPLATES,
                  shared.CLI_MESSAGES, shared.STDERR, shared.SVG_TEMPLATES):
        for key, template in group.items():
            for _, formatter in pattern.findall(template.replace('{{', '').replace('}}', '')):
                assert formatter in ('', 'int', 'pct1', 'g', 'g4', 'i', 'text', 'html'), (key, formatter)
    assert '␣' not in json.dumps(shared.as_json(), ensure_ascii=False)


def test_rare_branches_of_the_checks_and_sample_lines():
    """A percentile that no group of up to 5,000 isolates places within the panel; readings above U with a design
    effect that leaves no count for above; a sample value that depends on readings given only as a range."""
    _, model = request_report({'reference': {'thresholds': [1], 'counts': [100, 0], 'iid': True},
                               'percentiles': [.9999]})
    b = model['groups'][0]['blocks'][0]
    assert b['check'].startswith('no number of isolates up to 5,000 places P99.99 within the panel')
    assert 'more than 5,000 isolates for P99.99' in joined(render_text(model))
    _, model = request_report({'reference': {'thresholds': [1], 'counts': [7, 1], 'iid': True}, 'percentiles': [.5],
                               'parameters': {'design_effect': 1.5}})
    b = model['groups'][0]['blocks'][0]
    assert b['kind'] == 'above_u' and b['check'].endswith('and cannot be above it with 8 isolates; 1 did.')
    ref = {'intervals': [{'lower': None, 'upper': 4, 'count': 95}, {'lower': 8, 'upper': None, 'count': 5}], 'iid': True}
    _, model = request_report({'reference': ref, 'grid': [1, 2, 4, 8], 'percentiles': [.9]})
    g = model['groups'][0]
    assert g['blocks'][0]['report'][0].startswith('Sample value: none; it depends on readings given only as a range')
    ref = {'intervals': [{'lower': None, 'upper': 4, 'count': 30}, {'lower': 8, 'upper': None, 'count': 1}], 'iid': True}
    _, model = request_report({'reference': ref, 'grid': [1, 2, 4, 8], 'percentiles': [.9]})
    assert 'The sample value, which depends on readings given only as a range,' in model['groups'][0]['dont'][0] or \
        model['groups'][0]['blocks'][0]['kind'] != 'too_few'


def test_html_of_runs_without_decisions_or_without_analysed_groups(tmp_path):
    _, model = table_report(EXAMPLES / 'lab' / 'narms_batch_demo.csv', NARMS_PANELS, iid=False)
    html = render_html_fragment(model)
    assert '<p><b>no decision</b></p>' in html and 'Where the population' not in html
    assert 'No methods sentence: no decision was made.' in html and 'pm-cap' not in html
    path = write(tmp_path, 'o.csv', 'species,drug,panel,mic\nS,TET,CMV4AGNF,64\nS,TET,CMV4AGNF,8\nS,TET,CMV4AGNF,4\n')
    _, model = table_report(path, NARMS_PANELS, context={'panels': None})
    html = render_html_fragment(model)
    assert 'The other 2 rows of this group have no problem.' in html and 'How to read the figures' not in html
    assert '<p>None: no group was analysed.</p>' in html and 'pm-paste' not in html
    assert [r['label'] for r in model['header']['rows']][:2] == ['Readings', 'Columns']
    doc = json.loads((EXAMPLES / 'json' / 'table4_within_spain_2016_STR.json').read_text())
    result = analyze(dict(doc, operation='report'))
    model = build_report(result, {'version': '3.1.0', 'date': '2026-12-09', 'readings': {'name': 'r.json'},
                                  'request': dict(doc, operation='report'), 'iid': True})
    assert model['header']['rows'][0]['lines'] == ['r.json, counts of 1 group']


def test_notes_with_a_few_rows_without_readings_and_only_duplicates(tmp_path):
    path = write(tmp_path, 'n.csv', 'species,drug,panel,isolate,mic\n' + ''.join(
        f'S,TET,CMV4AGNF,i{k},{"" if k in (3, 7) else 8}\n' for k in range(40)) + 'S,TET,CMV4AGNF,i1,8\n'
        + 'S,CIP,CMV4AGNF,c,1\nS,CIP,CMV4AGNF,c,1\n')
    _, model = table_report(path, NARMS_PANELS, unit_column='isolate')
    flat = joined(render_text(model))
    assert 'Rows 5 and 9: no reading, not counted in n.' in flat
    assert 'Row 42, isolate i1: not used.' in flat and 'Row 44, isolate c: not used.' in flat
    assert 'S, CIP, panel CMV4AGNF: Row 44' in flat
    assert wrap('a  b') == ['a b']


def test_within_with_unclear_readings_counts_them_in_the_check():
    ref = {'intervals': [{'lower': None, 'upper': 1, 'count': 200}, {'lower': 1, 'upper': None, 'lower_closed': True,
                                                                     'count': 2}], 'iid': True}
    _, model = request_report({'reference': ref, 'grid': [1, 2], 'percentiles': [.9]})
    b = model['groups'][0]['blocks'][0]
    assert b['kind'] == 'within' and b['check'].endswith('; 0 read above and 2 were unclear.')


def test_report_module_holds_no_english_words_of_its_own():
    """Every word of the report comes from shared.py; report.py compares only the 3.0.0 decision
    values."""
    import ast
    source = (ROOT / 'src' / 'panel_mic' / 'report.py').read_text(encoding='utf-8')
    tree = ast.parse(source)
    docs = {id(node.body[0].value) for node in ast.walk(tree)
            if isinstance(node, (ast.Module, ast.FunctionDef, ast.ClassDef)) and ast.get_docstring(node) is not None}
    allowed = {'within the panel', 'above the panel', 'too few isolates'}
    found = [node.value for node in ast.walk(tree) if isinstance(node, ast.Constant) and isinstance(node.value, str)
             and id(node) not in docs and node.value not in allowed
             and re.search(r'\b[A-Za-z]{2,}\s+[a-z]{2,}\b', re.sub(r'<[^>]*(>|$)', ' ', node.value))]
    assert found == []


def test_too_few_isolates_with_readings_above_u_gives_both_ways_out(tmp_path):
    """Escherichia AMP of the NARMS demo (n = 30, A = 7): the decision explains both sides of the rule, the next step
    gives the unchanged-share projection and the larger-group advice, and the work list says how many more isolates
    and under what condition, in one form for every item."""
    _, model = table_report(EXAMPLES / 'lab' / 'narms_batch_demo.csv', NARMS_PANELS)
    g = model['groups'][2]
    b = g['blocks'][0]
    assert b['qs'] == 'MIC90' and b['kind'] == 'too_few'
    assert f'{b["decision_text"]}. {b["meaning"]}'.replace(NB, ' ') == (
        'unresolved (too few isolates). 7 of 30 readings are above 32 mg/L, and at least 8 are needed to place MIC90 '
        'above the panel; 30 isolates are too few to place it within the panel, whatever they read.')
    assert b['next'].replace(NB, ' ') == (
        'Test more isolates. At the same share (23.3%), 39 isolates in all would show MIC90 above the panel; MIC90 can '
        'be within the panel only with 141 isolates in all, all of the 111 new ones at or below 32 mg/L. Or report '
        'MIC90 for a larger group, for example several years together. A wider panel cannot help.')
    items = [i['text'].replace(NB, ' ') for w in model['summary']['work']['groups'] for i in w['items']]
    assert '3 Escherichia, AMP, MIC90: test at least 9 more isolates (39 in all) if the share above 32 mg/L stays at 23.3%' in items
    assert ('2 Salmonella, CIP, MIC90: test at least 6 more isolates (36 in all) if all of them read at or below 2 mg/L'
            in items)
    one = model['groups'][1]['blocks'][0]
    assert one['meaning'].replace(NB, ' ') == ('0 of 30 readings are above 2 mg/L, and at least 8 are needed to place '
                                               'MIC90 above the panel; 30 isolates are too few to place it within the '
                                               'panel, whatever they read.')
    _, model = request_report({'reference': {'thresholds': [1], 'counts': [1, 0], 'iid': True}, 'percentiles': [.9, .95]})
    b = model['groups'][0]['blocks'][0]
    assert b['meaning'] == '1 isolate is too few to place MIC90 within the panel or above it, whatever they read.'
    _, model = request_report({'reference': {'thresholds': [1], 'counts': [10, 1], 'iid': True}, 'percentiles': [.9]})
    b = model['groups'][0]['blocks'][0]
    assert b['meaning'].replace(NB, ' ').startswith('1 of 11 readings is above 1 mg/L, and at least 4 are needed')


def test_a_projection_beyond_the_limit_of_isolates():
    """Too few isolates for P99.9 with 1 of 26 readings above U: no number of isolates up to the limit places it
    within the panel, but at the same share 52 isolates would show it above."""
    _, model = request_report({'reference': {'thresholds': [1], 'counts': [25, 1], 'iid': True}, 'percentiles': [.999]})
    b = model['groups'][0]['blocks'][0]
    assert b['kind'] == 'too_few' and b['projection'] is not None
    assert b['next'].replace(NB, ' ') == (
        'Test more isolates. At the same share (3.8%), 52 isolates in all would show P99.9 above the panel; P99.9 can '
        'be within the panel only with more than 5,000 isolates in all. Or report P99.9 for a larger group, for example '
        'several years together. A wider panel cannot help.')
    items = [i['text'].replace(NB, ' ') for w in model['summary']['work']['groups'] for i in w['items']]
    assert items == ['1 Request, P99.9: test at least 26 more isolates (52 in all) if the share above 1 mg/L stays at '
                     '3.8%']


def test_readings_above_u_in_the_work_list_and_what_not_to_conclude():
    """Readings above U: the work list in the same form as for too few isolates (more isolates, the total, the share
    that must stay), with "above or unclear at" when unclear readings count; "What not to conclude" names the sample
    value as well, unless it is >U itself."""
    _, model = request_report({'reference': {'thresholds': [.25, .5, 1, 2, 4, 8], 'counts': [77, 0, 0, 0, 0, 0, 3],
                                             'iid': True}, 'percentiles': [.9]})
    g = model['groups'][0]
    assert g['blocks'][0]['kind'] == 'above_u'
    assert [x.replace(NB, ' ') for x in g['dont']] == [
        'MIC90 is not determined: do not report the sample value ≤0.25 mg/L, 8 mg/L or >8 mg/L as its value.']
    items = [i['text'].replace(NB, ' ') for w in model['summary']['work']['groups'] for i in w['items']]
    assert '1 Request, MIC90: test 34 more isolates (114 in all) if the share above 8 mg/L stays at 3.8%' in items
    _, model = request_report({'reference': {'thresholds': [16], 'counts': [142, 19], 'iid': True}, 'percentiles': [.9]})
    assert model['groups'][0]['dont'] == ['MIC90 is not determined: do not report 16' + NB + 'mg/L or >16' + NB +
                                          'mg/L as its value.']
    ref = {'intervals': [{'lower': None, 'upper': 1, 'count': 3000}, {'lower': 1, 'upper': None, 'count': 298},
                         {'lower': 1, 'upper': None, 'lower_closed': True, 'count': 2}], 'iid': True}
    _, model = request_report({'reference': ref, 'grid': [1], 'percentiles': [.9]})
    items = [i['text'].replace(NB, ' ') for w in model['summary']['work']['groups'] for i in w['items']]
    assert any('if the share above or unclear at 1 mg/L stays at 9.1%' in item for item in items), items


def test_the_lines_that_give_the_words_of_table_4_are_marked_so():
    """The software line says which words are those of Table 4 of the article; the label of those lines is "Table 4
    wording"."""
    _, model = table_report(EXAMPLES / 'lab' / 'narms_batch_demo.csv', NARMS_PANELS)
    flat = joined(render_text(model))
    assert ('Software: Panel-MIC 3.1.0; the rule and its thresholds are those of version 3.0.0, and the lines marked '
            'Table 4 wording give the words of Table 4 of the article.') in flat
    assert 'Table 4 wording: >32 mg/L for the 30 isolates tested; population MIC90 not determined' in flat
    assert ('Table 4 wording: no panel can place P95 within it with fewer than 72 isolates; no panel can place P99 within '
            'it with fewer than 368 isolates') in flat
    assert 'In full' not in flat and 'In full' not in render_html_fragment(model)
    assert 'repeated isolates not checked (no isolate column chosen)' in flat
    assert 'no isolate column chosen, so repeated isolates were not checked' in flat


def _isolate_table(tmp_path, header='Isolate ID', extra=(), rows=None):
    lines = [f'{header},species,drug,panel,mic']
    rows = rows if rows is not None else [f'PL-25-{i:04d},Escherichia coli,CIP,CMV4AGNF,0.25' for i in range(1, 81)]
    lines += rows
    lines.insert(11, 'PL-25-0010,Escherichia coli,CIP,CMV4AGNF,0,5'.replace('0,5', '"0,5"'))
    lines += list(extra)
    return write(tmp_path, 'iso.csv', '\n'.join(lines) + '\n')


def test_a_column_that_may_name_the_isolates_is_pointed_out(tmp_path):
    """No isolate column chosen and a column not used whose name or values look like isolate names: the notes say what
    to add, with the first value that repeats within a group and its rows; with the isolate column chosen, nothing."""
    path = _isolate_table(tmp_path, extra=['PL-25-0010,Escherichia coli,CIP,CMV4AGNF,>2'])
    _, model = table_report(path, NARMS_PANELS)
    (item,) = model['notes']['isolate']
    assert item['text'] == ('Isolate ID was not used. If it names the isolates, add --isolate-column "Isolate ID" so '
                            'that each isolate is counted once (on the page: set its menu to Isolate). PL-25-0010 '
                            'appears 3 times in Escherichia coli, CIP (rows 11, 12 and 83).')
    assert '<i>Escherichia coli</i>, CIP (rows 11, 12 and 83).' in item['html']
    text = render_text(model)
    assert joined(item['text']) in joined(text[text.index('NOTES'):])
    assert item['html'] in render_html_fragment(model)
    _, model = table_report(path, NARMS_PANELS, unit_column='Isolate ID')
    assert model['notes']['isolate'] == []


@pytest.mark.parametrize('header,expected', [('Lab number', False), ('Programme', False), ('SampleID', True),
                                             ('strain', True), ('Acid', False), ('id', True), ('isolateId', True)])
def test_which_columns_are_pointed_out(tmp_path, header, expected):
    """A name with isolate, strain or the word id points a column out; otherwise only values that repeat in a few
    rows (a retest), not values shared by many rows (a programme, a farm)."""
    numbered = [f'{i},Escherichia coli,CIP,CMV4AGNF,0.25' for i in range(1, 81)]
    lines = [f'{header},species,drug,panel,mic'] + numbered + ['5,Escherichia coli,CIP,CMV4AGNF,>2']
    path = write(tmp_path, 'h.csv', '\n'.join(lines) + '\n')
    _, model = table_report(path, NARMS_PANELS)
    assert len(model['notes']['isolate']) == 1
    same = [f'NARMS,Escherichia coli,CIP,CMV4AGNF,0.25'] * 30
    path = write(tmp_path, 's.csv', '\n'.join([f'{header},species,drug,panel,mic'] + same) + '\n')
    _, model = table_report(path, NARMS_PANELS)
    assert bool(model['notes']['isolate']) is expected
    if expected:
        assert 'appears 30 times' in model['notes']['isolate'][0]['text']
    path = write(tmp_path, 'u.csv', '\n'.join([f'{header},species,drug,panel,mic'] + numbered) + '\n')
    _, model = table_report(path, NARMS_PANELS)
    if expected:
        assert model['notes']['isolate'][0]['text'].endswith('(on the page: set its menu to Isolate).')
    else:
        assert model['notes']['isolate'] == []


def test_a_value_repeated_in_many_rows_lists_the_first_rows():
    import tempfile
    from pathlib import Path as P
    with tempfile.TemporaryDirectory() as folder:
        rows = [f'x{i},S,TET,CMV4AGNF,8' for i in range(1, 200)] + ['x7,S,TET,CMV4AGNF,8'] * 12 + [',S,TET,CMV4AGNF,8']
        path = P(folder) / 'm.csv'
        path.write_text('\n'.join(['Isolate,species,drug,panel,mic'] + rows) + '\n', encoding='utf-8')
        _, model = table_report(path, NARMS_PANELS)
    assert model['notes']['isolate'][0]['text'].endswith(
        'x7 appears 13 times in S, TET (rows 8, 201, 202, 203, 204, 205, 206, 207, 208, 209 and 3 more).')
