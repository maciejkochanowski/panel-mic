"""The printed report: the --report file printed to A4 by headless Chrome. Page 1 holds the header, the
summary, the MIC90 table, the overview and the work list; the page counts of the examples are pinned (at most). The
calculator page prints with the same CSS (panel_mic.shared.CSS), so these counts hold for it too. No word is printed
over another.

Skipped when no Chrome or Chromium is installed; the text of page 1 and the positions of the words are checked only
when pdftotext is installed, and the narrow screen only when playwright is installed."""
import html
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

import panel_mic
from panel_mic.cli import main

CHROME = next((path for path in (shutil.which(name) for name in ('google-chrome', 'google-chrome-stable', 'chromium',
                                                                  'chromium-browser')) if path), None)
pytestmark = pytest.mark.skipif(CHROME is None, reason='no Chrome or Chromium to print with')
EXAMPLES = Path(panel_mic.__file__).parent / 'examples'
PANELS = ['--panels', 'lab/narms_batch_demo_panels.csv']
PAGE_ONE = ['Panel-MIC report', '1 Summary', 'MIC90 for the report', 'Where the population MIC90 can lie', 'Work list']


@pytest.fixture
def folder(tmp_path, monkeypatch):
    work = tmp_path / 'examples'
    shutil.copytree(EXAMPLES, work)
    monkeypatch.chdir(work)
    monkeypatch.setenv('SOURCE_DATE_EPOCH', '1796774400')
    return work


def printed(folder, args):
    """The --report file of ``panel-mic analyse args`` printed to PDF: (number of pages, text of page 1 or None)."""
    report = folder / 'report.html'
    if report.exists():
        report.unlink()
    assert main(['analyse', *args, '--report', str(report)]) == 0
    pdf = folder / 'report.pdf'
    subprocess.run([CHROME, '--headless', '--disable-gpu', '--no-sandbox', '--no-pdf-header-footer',
                    f'--user-data-dir={folder / "profile"}', f'--print-to-pdf={pdf}', report.resolve().as_uri()],
                   capture_output=True, timeout=120, check=False)
    data = pdf.read_bytes()
    pages = len(re.findall(rb'/Type\s*/Page[^s]', data))
    first = None
    if shutil.which('pdftotext'):
        first = subprocess.run(['pdftotext', '-f', '1', '-l', '1', '-layout', str(pdf), '-'], capture_output=True,
                               text=True, encoding='utf-8', check=True).stdout
    return pages, first


def page_one_is_complete(first):
    if first is not None:
        missing = [text for text in PAGE_ONE if text not in first]
        assert not missing, missing


WORD = re.compile(r'<word xMin="([0-9.]+)" yMin="([0-9.]+)" xMax="([0-9.]+)" yMax="([0-9.]+)">(.*?)</word>')


def overlapping_words(folder):
    """Words of the last printed report (report.pdf) that lie over another word of the same page: pairs whose boxes
    overlap by more than a third of the smaller box, across and down, as (page, word, word). Empty without pdftotext."""
    if not shutil.which('pdftotext'):
        return []
    boxes = subprocess.run(['pdftotext', '-bbox', str(folder / 'report.pdf'), '-'], capture_output=True, text=True, encoding='utf-8',
                           check=True).stdout
    found = []
    for number, page in enumerate(boxes.split('<page ')[1:], start=1):
        words = sorted((float(x0), float(y0), float(x1), float(y1), html.unescape(text))
                       for x0, y0, x1, y1, text in WORD.findall(page))
        for i, one in enumerate(words):
            for other in words[i + 1:]:
                if other[0] >= one[2]:
                    break
                across = min(one[2], other[2]) - max(one[0], other[0])
                down = min(one[3], other[3]) - max(one[1], other[1])
                if (across > min(one[2] - one[0], other[2] - other[0]) / 3
                        and down > min(one[3] - one[1], other[3] - other[1]) / 3):
                    found.append((number, one[4], other[4]))
    return found


@pytest.mark.parametrize('args, most', [
    (['lab/narms_batch_demo.csv', *PANELS, '--independent-isolates'], 3),
    (['lab/narms_batch_demo.csv', '--panels', 'lab/narms_batch_demo_panels.json', '--independent-isolates',
      '--confidence', '90'], 3),
    (['lab/narms_excel_export.csv', *PANELS, '--independent-isolates'], 3),
    (['lab/narms_batch_demo.csv', *PANELS, '--independent-isolates', '--percentile', '0.9'], 3),
    (['lab/ambiguous_readings.csv', '--panels', 'lab/ambiguous_panels.csv', '--isolate-column', 'isolate',
      '--by', 'source', '--independent-isolates'], 3),
    (['json/outcome_too_few_narms_2007_CHL.json'], 2),
    (['json/outcome_unclear_cryptic_ETH.json'], 2),
])
def test_examples_print_on_few_pages_with_page_one_complete(folder, args, most):
    pages, first = printed(folder, args)
    assert 0 < pages <= most, pages
    page_one_is_complete(first)
    assert not overlapping_words(folder)


def outcome_groups(folder, labels=False):
    """The five example groups of the article (the examples json/outcome_*.json) as one table of readings, with their
    panels: 1,283 readings. With ``labels`` each group is named as its request is (species "Example", the drug the
    label of the request, for example "M. tuberculosis, ethionamide, UKMYC6, laboratory 10 (low-quality readings at
    or above U counted as unclear)", panel T4), so the names are long and wrap in the tables."""
    rows, panels = ['species,drug,panel,mic'], {}
    groups = [('within_spain_2016_STR', 'Campylobacter jejuni', 'STR'),
              ('above_spain_2016_NAL', 'Campylobacter jejuni', 'NAL'),
              ('readings_above_U_spain_2016_CIP', 'Campylobacter jejuni', 'CIP'),
              ('too_few_narms_2007_CHL', 'Enterococcus faecium', 'CHL'),
              ('unclear_cryptic_ETH', 'Mycobacterium tuberculosis', 'ETH')]
    if labels:
        groups = groups[1:4] + groups[4:] + groups[:1]
    for name, species, drug in groups:
        request = json.loads((folder / 'json' / f'outcome_{name}.json').read_text(encoding='utf-8'))
        reference = request['reference']
        if labels:
            species, drug = 'Example', '"' + reference['label'] + '"'
        if 'thresholds' in reference:
            grid, counts = reference['thresholds'], reference['counts']
            readings = ([f'<={grid[0]:g}'] * counts[0] + [f'{grid[j]:g}' for j in range(1, len(grid)) for _ in
                                                           range(counts[j])] + [f'>{grid[-1]:g}'] * counts[-1])
        else:
            grid = request['grid']
            readings = []
            for interval in reference['intervals']:
                if interval.get('lower') is None:
                    readings += [f'<={interval["upper"]:g}'] * interval['count']
                else:
                    sign = '>=' if interval.get('lower_closed') else '>'
                    readings += [f'{sign}{interval["lower"]:g}'] * interval['count']
        panels[drug.strip('"')] = [float(x) for x in grid]
        rows += [f'{species},{drug},{"T4" if labels else "P"},{reading}' for reading in readings]
    (folder / 't4.csv').write_text('\n'.join(rows) + '\n', encoding='utf-8')
    (folder / 't4_panels.json').write_text(json.dumps({'T4' if labels else 'P': panels}), encoding='utf-8')
    return ['t4.csv', '--panels', 't4_panels.json', '--independent-isolates']


def test_the_five_groups_of_table_4_print_on_four_pages(folder):
    """The five example groups, MIC90 only, on at most 4 pages; with three percentiles page 1 still ends with
    the work list."""
    args = outcome_groups(folder)
    pages, first = printed(folder, [*args, '--percentile', '0.9'])
    assert 0 < pages <= 4, pages
    page_one_is_complete(first)
    pages, first = printed(folder, args)
    assert pages <= 5
    page_one_is_complete(first)
    assert not overlapping_words(folder)


def test_the_five_groups_of_table_4_with_long_names_keep_page_one_complete(folder):
    """The same five groups named by their request labels (up to 117 characters, so a name wraps over several lines of
    the MIC90 table): MIC90 only, at most 4 pages and page 1 ends with the work list."""
    args = outcome_groups(folder, labels=True)
    pages, first = printed(folder, [*args, '--percentile', '0.9'])
    assert 0 < pages <= 4, pages
    page_one_is_complete(first)


def test_a_group_whose_table_breaks_across_pages_is_not_printed_over(folder):
    """When a group's percentile table goes on to the next page, the group grows by the space left on the first page.
    Chrome does not lengthen a stretched grid item for a table row or block that may not be split and moves to the
    next page, so the next group or section 3 was printed over the last lines of the table (the ambiguous example of
    the guide, the wide example and the five example groups with their long names); every item of a group is now aligned
    at the start of its grid area."""
    cases = [['lab/ambiguous_readings.csv', '--panels', 'lab/ambiguous_panels.csv', '--isolate-column', 'isolate',
              '--by', 'source', '--independent-isolates'],
             ['lab/wide_readings.csv', *PANELS, '--wide', '--drug-column', 'TET', '--drug-column', 'CIP',
              '--isolate-column', 'isolate', '--independent-isolates'],
             outcome_groups(folder, labels=True)]
    for args in cases:
        pages, _ = printed(folder, args)
        assert pages > 1
        assert not overlapping_words(folder), args


def test_on_a_narrow_screen_only_the_tables_scroll_sideways(folder):
    """At 390 px the report itself never scrolls sideways: each table scrolls in its own box."""
    sync_api = pytest.importorskip('playwright.sync_api')
    report = folder / 'narrow.html'
    for args in (['lab/narms_batch_demo.csv', *PANELS, '--independent-isolates'],
                 ['json/outcome_unclear_cryptic_ETH.json'], ['json/outcome_within_spain_2016_STR.json']):
        if report.exists():
            report.unlink()
        assert main(['analyse', *args, '--report', str(report)]) == 0
        with sync_api.sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path=CHROME, args=['--no-sandbox'])
            page = browser.new_page(viewport={'width': 390, 'height': 800})
            page.goto(report.resolve().as_uri())
            widths = page.evaluate('[document.documentElement.scrollWidth, document.documentElement.clientWidth]')
            boxes = page.evaluate("[...document.querySelectorAll('table.pm-t, table.pm-ov')].map((t) => "
                                  "getComputedStyle(t).overflowX)")
            page.set_viewport_size({'width': 1200, 'height': 800})
            wide = page.evaluate("[...document.querySelectorAll('table.pm-t, table.pm-ov')].map((t) => "
                                 "getComputedStyle(t).display)")
            browser.close()
        assert widths[0] == widths[1] == 390, (args, widths)
        assert set(boxes) == {'auto'} and set(wide) == {'table'}


def test_page_one_holds_the_summary_of_five_groups(folder):
    """Five groups with three percentiles, unresolved for several reasons (too few isolates, readings above U, unclear
    readings): the work list still ends page 1."""
    rows = (folder / 'lab' / 'narms_batch_demo.csv').read_text(encoding='utf-8').splitlines()
    rows += [f'Escherichia,TET,CMV4AGNF,{v}' for v in ['<=4'] * 40 + ['8'] * 10 + ['>32'] * 4 + ['>=32'] * 6]
    rows += [f'Campylobacter jejuni,CIP,CMV4AGNF,{v}' for v in ['<=0.015'] * 95 + ['0.06'] * 10 + ['>2'] * 15]
    (folder / 'five.csv').write_text('\n'.join(rows) + '\n', encoding='utf-8')
    pages, first = printed(folder, ['five.csv', *PANELS, '--independent-isolates'])
    assert pages <= 5
    page_one_is_complete(first)
    assert not overlapping_words(folder)
