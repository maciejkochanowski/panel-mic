"""The section "From readings" of the calculator page in a real browser (headless Chromium through Playwright): the four
steps, the report shown, nothing sent, nothing stored, every cell text escaped. Skipped when Playwright or a browser is
not installed (the other page tests run the same scripts in Node)."""
import json
import re
from pathlib import Path

import pytest

from page_support import PAGE

playwright = pytest.importorskip('playwright.sync_api')

CHROME = '/usr/bin/google-chrome'
EVIL = ['<img src=x onerror="window.__evil=1">', '"><script>window.__evil=2</script>', "a'b&c", '<b>bold</b>']


@pytest.fixture(scope='module')
def browser():
    with playwright.sync_playwright() as p:
        try:
            b = p.chromium.launch(executable_path=CHROME, args=['--no-sandbox'])
        except Exception as exc:   # no usable browser on this machine
            pytest.skip(f'no browser: {exc}')
        yield b
        b.close()


@pytest.fixture
def page(browser):
    pg = browser.new_page(viewport={'width': 1200, 'height': 900})
    pg.problems, pg.requests = [], []
    pg.on('console', lambda m: pg.problems.append(m.text) if m.type == 'error' else None)
    pg.on('pageerror', lambda e: pg.problems.append(str(e)))
    pg.on('request', lambda r: pg.requests.append(r.url))
    pg.goto(PAGE.resolve().as_uri())
    yield pg
    pg.close()


def bar(pg):
    return [pg.inner_text(f'#bar{k} span') for k in range(1, 5)]


def test_the_example_gives_the_report(page):
    shared = json.loads(page.inner_text('#shared'))
    texts = shared['PAGE_TEMPLATES']
    assert bar(page) == [texts['steps.now'], texts['steps.todo'], texts['steps.todo'], texts['steps.todo']]
    page.click('#tryexample')
    page.wait_for_selector('#reportsheet .pm-report')
    status = page.inner_text('#status1')
    assert 'narms_excel_export.csv' in status and 'Semicolons' in status
    assert page.locator('#concentrations input').count() == 3
    assert [page.input_value(f'#concentrations tbody tr:nth-child({k}) input') for k in (1, 2, 3)] == ['4 8 16 32', '0.015 0.03 0.06 0.125 0.25 0.5 1 2', '1 2 4 8 16 32']
    assert page.locator('#printreport').is_enabled() and page.locator('#savexlsx').is_enabled()
    # without the declaration there is no decision; after it, the decisions
    report = page.inner_text('#reportsheet')
    assert shared['REPORT_TEMPLATES']['decision.no_decision.table'] in report    # no decision before the declaration
    page.check('#iid')
    page.wait_for_selector('#bar4 span:text-is(' + json.dumps(texts['steps.done']) + ')')
    assert shared['REPORT_TEMPLATES']['decisions.title'] in page.inner_text('#reportsheet')
    assert bar(page) == [texts['steps.done']] * 4
    assert not page.problems, page.problems
    assert all(url.startswith('file:') for url in page.requests), page.requests
    assert '#' not in page.url or 'Salmonella' not in page.url


def test_role_menus_follow_and_the_report_follows_the_menus(page):
    page.click('#tryexample')
    page.wait_for_selector('#reportsheet .pm-report')
    menus = page.locator('#preview select')
    roles = [menus.nth(k).input_value() for k in range(menus.count())]
    assert roles == ['unused', 'species', 'drug', 'panel', 'mic']
    # the names of the roles, the menus' labels and the headings of steps 2 and 3 are the package's page texts
    texts = json.loads(page.inner_text('#shared'))['PAGE_TEMPLATES']
    names = [texts['role.' + role] for role in ('species', 'drug', 'panel', 'mic', 'isolate', 'by', 'drugcol', 'unused')]
    assert [o.strip() for o in menus.nth(1).locator('option').all_inner_texts()] == names
    assert menus.nth(1).get_attribute('aria-label') == texts['role.menu'].replace('{name}', 'Species')
    assert page.locator('#forms th').all_inner_texts() == [texts['forms.col.' + k] for k in ('written', 'read_as', 'readings')]
    assert page.locator('#groupsfound th').all_inner_texts() == [texts['groups.col.' + k] for k in ('group', 'readings')]
    assert page.locator('#concentrations th').all_inner_texts() == [texts['concentrations.col.' + k] for k in ('panel', 'drug', 'readings', 'tested', 'u', 'check')]
    assert page.locator('#concentrations input').first.get_attribute('aria-label') == texts['concentrations.input'].replace('{drug}', 'TET').replace('{panel}', 'CMV4AGNF')
    menus.nth(3).select_option('unused')           # no panel column: one panel for all rows
    page.wait_for_timeout(400)
    assert page.is_visible('#panelnamebox')
    menus.nth(1).select_option('drug')             # two drug columns: the species role is gone
    page.wait_for_timeout(400)
    assert [menus.nth(k).input_value() for k in range(menus.count())][1:3] == ['drug', 'unused']
    assert page.inner_text('#status2')
    assert not page.problems, page.problems


def test_every_cell_text_is_escaped(page, tmp_path):
    import csv
    path = tmp_path / 'evil.csv'
    with open(path, 'w', encoding='utf-8', newline='') as handle:
        writer = csv.writer(handle, delimiter=';')
        writer.writerow(['species', 'drug', 'panel', 'mic'])
        writer.writerows([EVIL[k % 4], EVIL[(k + 1) % 4], EVIL[(k + 2) % 4], EVIL[(k + 3) % 4] if k % 5 == 0 else '4'] for k in range(30))
    page.set_input_files('#fileinput', str(path))
    page.wait_for_selector('#concentrations input')
    for k in range(page.locator('#concentrations input').count()):
        page.locator('#concentrations input').nth(k).fill('1 2 4')
    page.check('#iid')
    page.wait_for_selector('#reportsheet .pm-report')
    page.wait_for_timeout(500)
    assert page.evaluate('window.__evil') is None
    assert page.locator('main img').count() == 0
    assert page.locator('#from-readings script').count() == 0
    assert page.locator('#from-readings b').filter(has_text=re.compile('^bold$')).count() == 0
    text = page.inner_text('#from-readings')
    assert '<img src=x' in text and '<b>bold</b>' in text
    assert not page.problems, page.problems


def test_a_pasted_table_never_goes_into_the_address(page):
    page.click('#pasteopen')
    page.fill('#pastetext', 'species\tdrug\tmic\nSalmonella\tTET\t>32\nSalmonella\tTET\t4\n')
    page.wait_for_selector('#concentrations input')
    page.fill('#concentrations input', '4 8 16 32')
    page.wait_for_selector('#reportsheet .pm-report')
    assert 'Salmonella' not in page.url and 'TET' not in page.url
    assert page.is_visible('#savepasted')
    assert 'line' in page.inner_text('#status1').lower()
    assert not page.problems, page.problems


def test_print_shows_the_report_alone(page):
    page.click('#tryexample')
    page.wait_for_selector('#reportsheet .pm-report')
    page.evaluate("window.print = () => {}")
    page.click('#printreport')
    assert page.locator('#printroot .pm-report').count() == 1
    page.emulate_media(media='print')
    assert not page.is_visible('main')
    assert page.is_visible('#printroot .pm-report')


def test_design_effect_takes_two_decimals(page):
    page.click('#tryexample')
    page.wait_for_selector('#reportsheet .pm-report')
    shared = json.loads(page.inner_text('#shared'))
    page.fill('#rdeff', '1.655')
    page.wait_for_timeout(400)
    assert page.inner_text('#status4') == shared['MESSAGES']['deff_format']
    page.fill('#rdeff', '1,65')
    page.wait_for_timeout(400)
    assert not page.is_visible('#status4')
    page.wait_for_selector('#reportsheet .pm-report')
    assert re.search(r'1\.65', page.inner_text('#reportsheet'))


def command_line_report(tmp_path, monkeypatch, args, name):
    """The report the command line writes for the same files (run in a copy of the example folder, files named as on the
    page); the date is today's, as on the page."""
    import shutil
    import panel_mic
    from panel_mic.cli import main
    folder = tmp_path / 'lab'
    shutil.copytree(Path(panel_mic.__file__).parent / 'examples' / 'lab', folder)
    monkeypatch.chdir(folder)
    monkeypatch.delenv('SOURCE_DATE_EPOCH', raising=False)
    try:
        main(['analyse', *args, '--report', name, '--output', 'report.txt'])
    except SystemExit:
        pass
    return (folder / name).read_text(encoding='utf-8'), (folder / 'report.txt').read_text(encoding='utf-8')


def test_the_example_saves_the_report_of_the_command_line(page, tmp_path, monkeypatch):
    """End to end: "Try the example", the declaration, "Save the report (HTML)" and the text of the report are the bytes
    of panel-mic analyse with --report and --output for the same files."""
    page.click('#tryexample')
    page.check('#iid')
    page.wait_for_selector('#bar4 span:text-is("' + json.loads(page.inner_text('#shared'))['PAGE_TEMPLATES']['steps.done'] + '")')
    page.click('#reportbuttons details summary')
    with page.expect_download() as info:
        page.click('#savehtml')
    saved = Path(info.value.path()).read_text(encoding='utf-8')
    text = page.evaluate('reportText(R.model)')
    html, txt = command_line_report(tmp_path, monkeypatch, ['narms_excel_export.csv', '--panels', 'narms_batch_demo_panels.json', '--independent-isolates'], 'r.html')
    assert info.value.suggested_filename == 'narms_excel_export-panel-mic-report.html'
    assert saved == html
    assert text == txt
    with page.expect_download() as info:
        page.click('#savexlsx')
    assert info.value.suggested_filename.endswith('.xlsx')


def test_the_example_saves_the_tables_of_the_command_line(page, tmp_path, monkeypatch):
    """End to end: "Results as Excel workbook" and "Results as CSV" of the example are the files of panel-mic analyse
    with --table results.xlsx and --table results.csv for the same files (the workbook cell by cell, with its frozen
    rows, filters, widths and document properties; the CSV byte for byte)."""
    import shutil
    import panel_mic
    from panel_mic.cli import main
    from page_support import cells_of, workbook_properties
    page.click('#tryexample')
    page.check('#iid')
    page.wait_for_selector('#bar4 span:text-is("' + done_word(page) + '")')
    with page.expect_download() as info:
        page.click('#savexlsx')
    book = Path(info.value.path()).read_bytes()
    assert info.value.suggested_filename == 'narms_excel_export-panel-mic-results.xlsx'
    page.click('#reportbuttons details summary')
    with page.expect_download() as info:
        page.click('#savecsv')
    saved_csv = Path(info.value.path()).read_bytes()
    assert info.value.suggested_filename == 'narms_excel_export-panel-mic-results.csv'
    folder = tmp_path / 'lab'
    shutil.copytree(Path(panel_mic.__file__).parent / 'examples' / 'lab', folder)
    monkeypatch.chdir(folder)
    monkeypatch.delenv('SOURCE_DATE_EPOCH', raising=False)
    args = ['analyse', 'narms_excel_export.csv', '--panels', 'narms_batch_demo_panels.json', '--independent-isolates', '--output', 'r.txt']
    assert main(args + ['--table', 'results.xlsx']) == 0
    assert main(args[:-1] + ['r2.txt', '--table', 'results.csv']) == 0
    want = (folder / 'results.xlsx').read_bytes()
    assert cells_of(book) == cells_of(want)
    assert workbook_properties(book) == workbook_properties(want)
    assert saved_csv == (folder / 'results.csv').read_bytes()
    assert not saved_csv.startswith(b'\xef\xbb\xbf')
    assert not page.problems, page.problems


def test_the_typed_concentrations_are_saved_as_the_panel_table_that_to_reproduce_names(page, tmp_path, monkeypatch):
    """Concentrations changed in step 3: "To reproduce" names the panel table of reproduce.typed, the first save button
    writes that file (the second the same table in the other format), and the command line run with it and the same
    readings writes the results the page writes."""
    import shutil
    import panel_mic
    from panel_mic.cli import main
    from panel_mic.panel_table import read_panel_table
    shared = json.loads(page.inner_text('#shared'))
    typed_name = shared['REPORT_TEMPLATES']['reproduce.typed']
    stem, ext = typed_name.rsplit('.', 1)
    page.click('#tryexample')
    page.wait_for_selector('#reportsheet .pm-report')
    page.locator('#concentrations input').nth(0).fill('2 4 8 16 32')
    page.check('#iid')
    page.wait_for_selector('#bar4 span:text-is("' + done_word(page) + '")')
    page.wait_for_timeout(400)
    buttons = page.locator('#step3 .buttons button')
    ids = [buttons.nth(k).get_attribute('id') for k in range(buttons.count())]
    assert ids[1] == ('savepanelsxlsx' if ext == 'xlsx' else 'savepanelscsv')
    assert '--panels ' + typed_name in page.evaluate('reportText(R.model)')
    saved = {}
    for button in ('savepanelscsv', 'savepanelsxlsx'):
        with page.expect_download() as info:
            page.click('#' + button)
        saved[info.value.suggested_filename] = Path(info.value.path()).read_bytes()
    assert sorted(saved) == [stem + '.csv', stem + '.xlsx']
    page.click('#reportbuttons details summary')
    with page.expect_download() as info:
        page.click('#savecsv')
    results = Path(info.value.path()).read_bytes()
    folder = tmp_path / 'lab'
    shutil.copytree(Path(panel_mic.__file__).parent / 'examples' / 'lab', folder)
    for name, data in saved.items():
        (folder / name).write_bytes(data)
    monkeypatch.chdir(folder)
    declared = read_panel_table(str(folder / typed_name))
    assert declared == read_panel_table(str(folder / (stem + ('.csv' if ext == 'xlsx' else '.xlsx'))))
    assert declared['CMV4AGNF']['TET'] == [2.0, 4.0, 8.0, 16.0, 32.0]
    assert main(['analyse', 'narms_excel_export.csv', '--panels', typed_name, '--independent-isolates', '--output', 'r.txt', '--table', 'results.csv']) == 0
    assert results == (folder / 'results.csv').read_bytes()
    assert not page.problems, page.problems


def test_pairs_without_concentrations_wait_and_the_report_is_that_of_the_command_line(page, tmp_path, monkeypatch):
    """Two of the three pairs of the example emptied in step 3: one status line for each, naming the pair as the report
    does (record.pair); the group with concentrations is analysed, and the report is the one the command line writes
    for the panel table the page saves (the same table with two empty concentration cells)."""
    from panel_mic.shared import PAGE_TEMPLATES, REPORT_TEMPLATES, fill
    page.click('#tryexample')
    page.wait_for_selector('#reportsheet .pm-report')
    for k in (1, 2):
        page.locator('#concentrations input').nth(k).fill('')
    page.check('#iid')
    page.wait_for_timeout(700)
    lines = page.locator('#status5 p').all_inner_texts()
    assert lines == [fill(PAGE_TEMPLATES['panels.waiting'], {'what': fill(REPORT_TEMPLATES['record.pair'], {'drug': drug, 'panel': 'CMV4AGNF'})})
                     for drug in ('CIP', 'AMP')]
    text = page.evaluate('reportText(R.model)')
    typed_name = REPORT_TEMPLATES['reproduce.typed']
    assert '--panels ' + typed_name in text
    with page.expect_download() as info:
        page.click('#savepanels' + typed_name.rsplit('.', 1)[1])
    import shutil
    import panel_mic
    from panel_mic.cli import main
    folder = tmp_path / 'lab'
    shutil.copytree(Path(panel_mic.__file__).parent / 'examples' / 'lab', folder)
    (folder / typed_name).write_bytes(Path(info.value.path()).read_bytes())
    monkeypatch.chdir(folder)
    monkeypatch.delenv('SOURCE_DATE_EPOCH', raising=False)
    # two groups refused for want of concentrations: exit status 2, as for any refused group
    assert main(['analyse', 'narms_excel_export.csv', '--panels', typed_name, '--independent-isolates', '--output', 'r.txt']) == 2
    # the same report apart from the Panels line of the header: "typed on the page" there, the file and its SHA-256 here
    tested = REPORT_TEMPLATES['label.tested']
    without_panels = lambda report: re.sub(r'\nPanels: .*?\n(?=' + re.escape(tested) + ')', '\n', report, flags=re.S)
    cli = (folder / 'r.txt').read_text(encoding='utf-8')
    assert without_panels(text) == without_panels(cli) and without_panels(cli) != cli
    assert '2 refused' in text
    assert not page.problems, page.problems


def pdf_pages(data):
    return len(re.findall(rb'/Type\s*/Page[^s]', data))


def test_print_has_the_pages_of_the_report_file(browser, page, tmp_path, monkeypatch):
    """Print or save as PDF prints the report alone, on as many A4 pages as the --report file (the number of pages itself
    follows from the report's CSS, panel_mic.shared.CSS)."""
    page.click('#tryexample')
    page.check('#iid')
    page.wait_for_selector('#bar4 span:text-is("' + json.loads(page.inner_text('#shared'))['PAGE_TEMPLATES']['steps.done'] + '")')
    page.evaluate('window.print = () => {}')
    page.click('#printreport')
    printed = page.pdf(prefer_css_page_size=True)
    html, _ = command_line_report(tmp_path, monkeypatch, ['narms_excel_export.csv', '--panels', 'narms_batch_demo_panels.json', '--independent-isolates'], 'r.html')
    other = browser.new_page()
    other.goto((tmp_path / 'lab' / 'r.html').resolve().as_uri())
    alone = other.pdf(prefer_css_page_size=True)
    other.close()
    assert pdf_pages(printed) == pdf_pages(alone) > 0


def test_a_large_table_is_analysed_within_ten_seconds(page, tmp_path):
    """300 groups and 50,000 readings, from the file to the report shown, in under 10 s."""
    import random
    import time
    rng = random.Random(3)
    drugs = [f'D{k}' for k in range(30)]
    species = [f'Species {k}' for k in range(10)]
    series = ['1', '2', '4', '8', '16', '32']
    lines = ['species;drug;panel;mic']
    for _ in range(50000):
        lines.append(f'{rng.choice(species)};{rng.choice(drugs)};P1;{rng.choice(series + [">32", "<=1"])}')
    path = tmp_path / 'large.csv'
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    panels = tmp_path / 'panels.csv'
    panels.write_text('panel,drug,concentrations\n' + ''.join(f'P1,{d},1 2 4 8 16 32\n' for d in drugs), encoding='utf-8')
    start = time.monotonic()
    page.set_input_files('#fileinput', str(path))
    page.wait_for_selector('#concentrations input')
    page.set_input_files('#panelinput', str(panels))
    page.check('#iid')
    page.wait_for_selector('#bar4 span:text-is("' + json.loads(page.inner_text('#shared'))['PAGE_TEMPLATES']['steps.done'] + '")', timeout=60000)
    elapsed = time.monotonic() - start
    assert page.locator('#reportsheet article.pm-group').count() == 300
    assert elapsed < 10, elapsed


def done_word(page):
    return json.loads(page.inner_text('#shared'))['PAGE_TEMPLATES']['steps.done']


def test_a_wide_table_with_an_isolate_column_gives_the_report_of_the_command_line(page, tmp_path, monkeypatch):
    """Readings of one drug are preset for a table with one column per drug; the isolate column is chosen in its
    menu; the panel table is opened from a file. The report text is that of the same command line."""
    import panel_mic
    lab = Path(panel_mic.__file__).parent / 'examples' / 'lab'
    page.set_input_files('#fileinput', str(lab / 'wide_readings.csv'))
    page.wait_for_selector('#preview select')
    menus = page.locator('#preview select')
    roles = [menus.nth(k).input_value() for k in range(menus.count())]
    assert roles == ['unused', 'species', 'panel', 'drugcol', 'drugcol']
    menus.nth(0).select_option('isolate')
    page.set_input_files('#panelinput', str(lab / 'narms_batch_demo_panels.csv'))
    page.wait_for_selector('#status3:not([hidden])')
    texts = json.loads(page.inner_text('#shared'))['PAGE_TEMPLATES']
    assert page.inner_text('#status3') == texts['panels.loaded'].replace('{name}', 'narms_batch_demo_panels.csv')
    page.check('#iid')
    page.wait_for_selector('#bar4 span:text-is("' + done_word(page) + '")')
    text = page.evaluate('reportText(R.model)')
    _, txt = command_line_report(tmp_path, monkeypatch, ['wide_readings.csv', '--panels', 'narms_batch_demo_panels.csv', '--wide', '--drug-column', 'TET',
                                                         '--drug-column', 'CIP', '--isolate-column', 'isolate', '--independent-isolates'], 'w.html')
    assert text == txt


def test_a_workbook_with_a_panels_sheet_fills_the_concentrations(page, tmp_path, monkeypatch):
    """A readings workbook with a sheet Panels: step 3 is filled from it and the report is that of --panels with the
    same workbook; the sheet menu offers both sheets."""
    openpyxl = pytest.importorskip('openpyxl')
    book = openpyxl.Workbook()
    ws = book.active
    ws.title = 'Readings'
    ws.append(['Organism', 'Antibiotic', 'Plate', 'MIC (µg/mL)'])
    for k in range(40):
        ws.append(['Salmonella', 'TET', 'P1', ['4', '8', '>32', '<=4'][k % 4]])
    panels = book.create_sheet('Panels')
    panels.append(['panel', 'drug', 'concentrations (mg/L)'])
    panels.append(['P1', 'TET', '4 8 16 32'])
    path = tmp_path / 'book.xlsx'
    book.save(path)
    page.set_input_files('#fileinput', str(path))
    page.wait_for_selector('#concentrations input')
    assert page.is_visible('#sheetbox')
    assert page.input_value('#concentrations input') == '4 8 16 32'
    texts = json.loads(page.inner_text('#shared'))['PAGE_TEMPLATES']
    assert page.inner_text('#status3') == texts['panels.loaded'].replace('{name}', 'book.xlsx')
    page.check('#iid')
    page.wait_for_selector('#bar4 span:text-is("' + done_word(page) + '")')
    text = page.evaluate('reportText(R.model)')
    import shutil
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv('SOURCE_DATE_EPOCH', raising=False)
    from panel_mic.cli import main
    try:
        main(['analyse', 'book.xlsx', '--panels', 'book.xlsx', '--independent-isolates', '--output', 'b.txt'])
    except SystemExit:
        pass
    assert text == (tmp_path / 'b.txt').read_text(encoding='utf-8')


def test_the_counts_sections_give_the_value_the_rank_recipe_and_the_short_action(page):
    """Counts of one group (n = 161, A = 6, M = 0, U = 16): the within cell names the top of the panel, the report cell
    the ranks of the sample MIC90 and its interval (145th, 137th, 153rd), the next step the short action of the report
    with the full sentence under it; counts of many groups: the example groups with their short actions."""
    shared = json.loads(page.inner_text('#shared'))
    page.fill('#n', '161')
    page.fill('#a', '6')
    page.fill('#m', '0')
    page.fill('#u', '16')
    page.wait_for_timeout(200)
    text = page.inner_text('#single')
    assert '145th' in text and '137th' in text and '153rd' in text
    assert 'None needed: report >16' in text
    assert shared['REPORT_TEMPLATES']['pct.label.full'] + ': no panel can place P99 within it with fewer than 368 isolates' in text
    assert page.locator('#single .sw.within').count() == 1
    page.click('#example')
    many = page.inner_text('#many')
    assert 'Re-read or retest the 50 isolates with unclear readings' in many
    assert 'Test at least 3 more isolates' in many
    assert page.locator('#many i').count() == 5          # species in italics
    assert page.is_enabled('#download') and page.is_enabled('#copytsv')
    svg = page.inner_html('#map2')
    assert '#2f4b7c' not in svg and '#d2d8e3' in svg
    assert not page.problems, page.problems


def catch_clipboard(page):
    """Keep what the copy buttons put on the clipboard (window.__copied) instead of writing to the clipboard."""
    assert page.evaluate('!!(navigator.clipboard && window.isSecureContext)')
    page.evaluate('window.__copied = []; navigator.clipboard.writeText = (t) => { window.__copied.push(t); return Promise.resolve(); }')


def copied(page, button):
    page.click('#' + button)
    page.wait_for_function('() => window.__copied.length > 0')
    return page.evaluate('window.__copied.pop()')


def test_the_copy_buttons_work_for_a_group_above_the_page_limit(page, tmp_path):
    """A group of 5,001 isolates is refused on the page with its reason; the report, the saved HTML report and the three
    copy buttons still work, and "Copy the text to paste" gives one line per paragraph and per result, without
    indentation."""
    rows = ['species,panel,drug,mic'] + ['E. coli,P1,TET,1'] * 5001 + ['E. coli,P1,CIP,' + m for m in ['0.25', '0.5', '1', '>16'] * 12]
    (tmp_path / 'big.csv').write_text('\n'.join(rows) + '\n', encoding='utf-8')
    (tmp_path / 'big_panels.json').write_text(json.dumps({'P1': {'TET': [0.25, 0.5, 1, 2, 4, 8, 16], 'CIP': [0.25, 0.5, 1, 2, 4, 8, 16]}}), encoding='utf-8')
    page.set_input_files('#fileinput', str(tmp_path / 'big.csv'))
    page.wait_for_selector('#concentrations input')
    page.set_input_files('#panelinput', str(tmp_path / 'big_panels.json'))
    page.check('#iid')
    page.wait_for_selector('#bar4 span:text-is("' + done_word(page) + '")')
    shared = json.loads(page.inner_text('#shared'))
    assert shared['REPORT_TEMPLATES']['decision.refused'] in page.inner_text('#reportsheet')
    catch_clipboard(page)
    page.click('#reportbuttons details summary')
    assert copied(page, 'copytext') == page.evaluate('reportText(R.model)')
    assert copied(page, 'copylead').count('\r\n') == 3
    paste = copied(page, 'copypaste')
    assert paste == page.evaluate('pasteText(R.model)')
    lines = paste.split('\n')
    labels = [shared['REPORT_TEMPLATES'][k] + ':' for k in ('paste.methods.label', 'paste.references.label', 'paste.results.label')]
    assert lines[0] == labels[0] and labels[2] in lines and not any(line.startswith(' ') for line in lines)
    assert len(lines[1]) > 78 and len([line for line in lines[lines.index(labels[2]) + 1:] if line]) == page.evaluate('R.model.paste.lines.length') >= 3
    with page.expect_download() as info:
        page.click('#savehtml')
    assert Path(info.value.path()).read_text(encoding='utf-8') == page.evaluate('reportDocument(R.model)')
    assert not page.problems, page.problems


def test_a_json_panel_file_is_read_as_on_the_command_line(page, tmp_path, monkeypatch):
    """A JSON panel file with a key given twice, saved as UTF-16 or holding NaN is refused with the message of the
    command line; the same file without the fault fills step 3."""
    import panel_mic
    from panel_mic.cli import main
    from panel_mic.shared import CLI_MESSAGES, fill
    lab = Path(panel_mic.__file__).parent / 'examples' / 'lab'
    good = (lab / 'narms_batch_demo_panels.json').read_text(encoding='utf-8')
    files = {'twice.json': ('{"CMV4AGNF": {"TET": [1, 2]}, ' + good.strip()[1:]).encode('utf-8'), 'utf16.json': good.encode('utf-16'),
             'nan.json': good.replace('32', 'NaN', 1).encode('utf-8'), 'good.json': good.encode('utf-8')}
    for name, data in files.items():
        (tmp_path / name).write_bytes(data)
    page.set_input_files('#fileinput', str(lab / 'narms_batch_demo.csv'))
    page.wait_for_selector('#concentrations input')
    import contextlib
    import io
    monkeypatch.chdir(tmp_path)
    said = {}
    for name in ('twice.json', 'utf16.json', 'nan.json'):
        before = page.inner_text('#status3')
        page.set_input_files('#panelinput', str(tmp_path / name))
        page.wait_for_function('(b) => !document.getElementById("status3").hidden && document.getElementById("status3").innerText !== b', arg=before)
        err = io.StringIO()
        with contextlib.redirect_stderr(err), pytest.raises(SystemExit) as stop:
            main(['analyse', str(lab / 'narms_batch_demo.csv'), '--panels', name])
        assert stop.value.code == 2
        said[name] = page.inner_text('#status3')
        assert err.getvalue() == fill(CLI_MESSAGES['prefix'], {'message': said[name]}) + '\n', name
    assert said['twice.json'].endswith('duplicate JSON key: CMV4AGNF') and said['nan.json'].endswith('nonfinite JSON constant: NaN')
    page.set_input_files('#panelinput', str(tmp_path / 'good.json'))
    page.wait_for_function('() => document.querySelector("#concentrations input").value !== ""')
    assert page.input_value('#concentrations input') == '4 8 16 32'
    assert not page.problems, page.problems


def test_control_characters_give_the_reports_of_the_command_line(page, tmp_path, monkeypatch):
    """Characters XML cannot hold, in a reading, a species and an isolate: the page's report text and saved HTML report
    are the bytes of --output and --report (both write U+FFFD for them)."""
    lines = ['species,panel,drug,mic,isolate'] + [f'E.\x01coli,P1,TET,{m},iso\x0c{k}' for k, m in enumerate(['0.5', '1', '8\x00', '2', '>16'] * 8)]
    (tmp_path / 'ctl.csv').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    (tmp_path / 'ctl_panels.json').write_text(json.dumps({'P1': {'TET': [0.25, 0.5, 1, 2, 4, 8, 16]}}), encoding='utf-8')
    page.set_input_files('#fileinput', str(tmp_path / 'ctl.csv'))
    page.wait_for_selector('#preview select')
    page.locator('#preview select').nth(4).select_option('isolate')
    page.set_input_files('#panelinput', str(tmp_path / 'ctl_panels.json'))
    page.check('#iid')
    page.wait_for_selector('#bar4 span:text-is("' + done_word(page) + '")')
    page.click('#reportbuttons details summary')
    with page.expect_download() as info:
        page.click('#savehtml')
    saved = Path(info.value.path()).read_text(encoding='utf-8')
    text = page.evaluate('reportText(R.model)')
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv('SOURCE_DATE_EPOCH', raising=False)
    from panel_mic.cli import main
    main(['analyse', 'ctl.csv', '--panels', 'ctl_panels.json', '--isolate-column', 'isolate', '--independent-isolates', '--report', 'c.html', '--output', 'c.txt'])
    assert saved == (tmp_path / 'c.html').read_text(encoding='utf-8')
    assert text == (tmp_path / 'c.txt').read_text(encoding='utf-8')
    assert '�' in text and not re.search('[\x00-\x08\x0b\x0c\x0e-\x1f]', text + saved)
    assert not page.problems, page.problems


def test_the_status_lines_say_what_was_read_and_whether_isolates_are_counted_once(page):
    """A pasted table with a title line says "Line 1 is a title."; with a reading that cannot be read, the line of the
    groups does not say that all were read and says how many cannot be read; without an isolate column it says that each
    row counts as an isolate and the report's notes name the column that may hold the isolates; with that column set to
    Isolate in its menu, the first row of each isolate is counted and the note is gone."""
    shared = json.loads(page.inner_text('#shared'))
    texts, report = shared['PAGE_TEMPLATES'], shared['REPORT_TEMPLATES']
    rows = [f'Salmonella\tTET\t{m}\tS{k % 9}' for k, m in enumerate(['4', '8', '16', '>32', '4', '8', 'abc', '4', '8', '16'])]
    page.click('#pasteopen')
    page.fill('#pastetext', 'Export of 1 June\n' + 'species\tdrug\tmic\tisolate\n' + '\n'.join(rows) + '\n')
    page.wait_for_selector('#concentrations input')
    page.fill('#concentrations input', '4 8 16 32')
    page.wait_for_selector('#reportsheet .pm-report')
    assert texts['status.title_line.one'] in page.inner_text('#status1')
    status = page.inner_text('#groupstatus')
    unread = texts['groups.status.unread'].replace('{readings:int}', '10').replace('{g:int}', '1').replace('{group_w}', report['group.one'])
    assert unread in status and texts['groups.status'].split(';')[1].strip() not in status
    assert texts['groups.status.bad'].replace('{k:int}', '1').replace('{reading_w}', texts['reading.one']) in status
    assert texts['groups.status.no_isolate'] in status and texts['groups.status.isolate'] not in status
    note = report['notes.isolate'].replace('{column}', 'isolate').replace('{option}', '--isolate-column isolate')
    assert note in ' '.join(page.evaluate('reportText(R.model)').split())
    page.locator('#preview select').nth(3).select_option('isolate')
    page.wait_for_timeout(600)
    status = page.inner_text('#groupstatus')
    assert texts['groups.status.isolate'] in status and texts['groups.status.no_isolate'] not in status
    assert note not in ' '.join(page.evaluate('reportText(R.model)').split())


# ---------- Sensititre SWIN exports and rows without a reading ----------

SWIN_DATA = Path(__file__).resolve().parent / 'data' / 'swin'


def command_line_swin(tmp_path, monkeypatch, args, name):
    """The report and the text the command line writes for a SWIN export of tests/data/swin (run in a copy of the folder,
    today's date as on the page)."""
    import shutil
    from panel_mic.cli import main
    folder = tmp_path / 'swin'
    shutil.copytree(SWIN_DATA, folder)
    monkeypatch.chdir(folder)
    monkeypatch.delenv('SOURCE_DATE_EPOCH', raising=False)
    try:
        main(['analyse', *args, '--report', name, '--output', 'report.txt'])
    except SystemExit:
        pass
    return (folder / name).read_text(encoding='utf-8'), (folder / 'report.txt').read_text(encoding='utf-8')


def test_a_swin_export_gives_the_report_of_the_command_line(page, tmp_path, monkeypatch):
    """A Sensititre SWIN export in UTF-16 (extended layout): step 1 names it, step 2 has no column menus and shows the
    Columns line of the report, step 3 has a row per plate and drug code, filled from the panel table; the report, with
    its line about the rows without a reading and the replaced test, and "Save the report (HTML)" are those of the
    command line."""
    shared = json.loads(page.inner_text('#shared'))
    page.set_input_files('#fileinput', str(SWIN_DATA / 'SWINExportFile_extended_utf16.txt'))
    page.wait_for_selector('#concentrations input')
    status = page.inner_text('#status1')
    from panel_mic.shared import fill
    assert status == fill(shared['PAGE_TEMPLATES']['status.swin'], {'layout': shared['REPORT_TEMPLATES']['swin.layout.extended'], 'records': 41,
                                                                   'encoding': shared['SWIN']['encodings']['utf-16-le-bom']})
    assert page.locator('#preview select').count() == 0
    assert page.inner_text('#status2').startswith('Sensititre SWIN export, extended layout')
    assert not page.is_visible('#panelnamebox')
    assert page.locator('#concentrations input').count() == 3
    page.set_input_files('#panelinput', str(SWIN_DATA / 'testplate1_panels.csv'))
    page.check('#iid')
    page.wait_for_selector('#bar4 span:text-is("' + done_word(page) + '")')
    page.click('#reportbuttons details summary')
    with page.expect_download() as info:
        page.click('#savehtml')
    saved = Path(info.value.path()).read_text(encoding='utf-8')
    text = page.evaluate('reportText(R.model)')
    html, txt = command_line_swin(tmp_path, monkeypatch, ['SWINExportFile_extended_utf16.txt', '--panels', 'testplate1_panels.csv', '--independent-isolates'], 'r.html')
    assert text == txt and saved == html
    assert fill(shared['REPORT_TEMPLATES']['missing.head'], {'k': 1}) in text
    assert 'tested again later' in text
    assert not page.problems, page.problems


def test_a_compact_swin_export_waits_for_the_panel_name(page, tmp_path, monkeypatch):
    """The compact layout does not name the plate: step 3 asks for the panel of all rows and nothing is analysed until
    it is typed; then the report equals that of the command line with --panel-name."""
    shared = json.loads(page.inner_text('#shared'))
    page.set_input_files('#fileinput', str(SWIN_DATA / 'SWINExportFile_compact_utf16le_nobom.txt'))
    page.wait_for_selector('#status3swin:not([hidden])')
    assert page.inner_text('#status3swin') == shared['PAGE_TEMPLATES']['panels.swin_compact']
    assert page.is_visible('#panelnamebox')
    assert page.locator('#concentrations input').count() == 0
    page.fill('#panelname', 'TESTPLATE1')
    page.wait_for_selector('#concentrations input')
    assert not page.is_visible('#status3swin')
    page.set_input_files('#panelinput', str(SWIN_DATA / 'testplate1_panels.csv'))
    page.check('#iid')
    page.wait_for_selector('#bar4 span:text-is("' + done_word(page) + '")')
    text = page.evaluate('reportText(R.model)')
    _, txt = command_line_swin(tmp_path, monkeypatch, ['SWINExportFile_compact_utf16le_nobom.txt', '--panels', 'testplate1_panels.csv', '--panel-name', 'TESTPLATE1',
                                                       '--independent-isolates'], 'c.html')
    assert text == txt
    assert '--panel-name TESTPLATE1' in text
    assert not page.problems, page.problems


def test_a_table_with_rows_without_a_reading_shows_their_line(page, tmp_path, monkeypatch):
    """A table with rows written nan, not tested and n.t. (missing readings) and =>32 (read as >=32):
    the report shows the line about the rows without a reading and is that of the command line."""
    lines = ['species;drug;panel;mic'] + [f'Salmonella;TET;P1;{v}' for v in ['4'] * 50 + ['8'] * 30 + ['>32'] * 2 + ['=>32', 'nan', 'not tested', 'n.t.', 'NaN']]
    path = tmp_path / 'missing.csv'
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    panels = tmp_path / 'panels.csv'
    panels.write_text('panel,drug,concentrations\nP1,TET,4 8 16 32\n', encoding='utf-8')
    page.set_input_files('#fileinput', str(path))
    page.wait_for_selector('#concentrations input')
    page.set_input_files('#panelinput', str(panels))
    page.check('#iid')
    page.wait_for_selector('#bar4 span:text-is("' + done_word(page) + '")')
    text = page.evaluate('reportText(R.model)')
    assert 'Missing readings: 4, not counted in n.' in text
    from panel_mic.cli import main
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv('SOURCE_DATE_EPOCH', raising=False)
    assert main(['analyse', 'missing.csv', '--panels', 'panels.csv', '--independent-isolates', '--output', 'm.txt']) == 0
    assert text == (tmp_path / 'm.txt').read_text(encoding='utf-8')
    assert not page.problems, page.problems
