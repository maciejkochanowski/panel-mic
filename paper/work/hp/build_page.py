"""Build the top-well rule calculator page (one self-contained HTML file) from Panel-MIC.

The page does no statistics of its own. For n = 1 to N_MAX, both confidence levels and the three
percentiles it stores two thresholds computed here with Panel-MIC: the largest A + M that places the
percentile within the panel and the smallest A that places it above. Each threshold is checked against
panel_mic.certify on both sides, for every n. The values of Table 1 of the article are found separately,
by stepping through the counts with certify, and the page checks its stored thresholds against them
whenever it opens. ARTICLE_TEXTS updates the texts of Panel-MIC 3.1.3 that name items of an earlier version of the
article. Usage: python build_page.py OUTPUT.html
"""
import base64
import json
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import panel_mic
from panel_mic import Reference, certify, n_zero
from panel_mic.numerics import binomial_cutoff, excess_tail_significant

N_MAX = 5000
# The next step at an unchanged share checks numbers of isolates above N_MAX until no larger number can change the
# decision (wording._isolates_at_share); for groups of up to N_MAX isolates this stays below 3 N_MAX.
N_EXT = 3 * N_MAX
PERCENTILES = (0.9, 0.95, 0.99)
LEVELS = (0.025, 0.05)  # error per direction: two-sided 95% and 90%
TABLE2_N = (10, 20, 30, 36, 50, 72, 85, 100, 150, 170, 200, 300, 368, 500)


def decision(n, above, p, alpha):
    """Panel-MIC verdict for n isolates of which `above` read above the threshold."""
    return certify(Reference([1.0], [n - above, above], iid=True), 1.0, p, alpha=alpha)['verdict']


def series(key):
    p, alpha = key
    eps = round(1 - p, 12)
    within, above = [], []
    for n in range(1, N_MAX + 1):
        w = binomial_cutoff(n, eps, alpha)
        w = -1 if w is None else w
        # the decision of Panel-MIC on both sides of each threshold
        if w >= 0:
            assert decision(n, w, p, alpha) == 'INSIDE', (key, n, w)
        if w + 1 <= n:
            assert decision(n, w + 1, p, alpha) != 'INSIDE', (key, n, w)
        b = next((a for a in range(max(w + 1, 0), n + 1) if excess_tail_significant(a, n, eps, alpha)), n + 1)
        if b <= n:
            assert decision(n, b, p, alpha) == 'ABOVE', (key, n, b)
        if b - 1 >= 0:
            assert decision(n, min(b - 1, n), p, alpha) != 'ABOVE', (key, n, b)
        assert w < b
        within.append(w)
        above.append(b)
    for n in range(N_MAX + 1, N_EXT + 1):  # the same primitives as wording._W and wording._B at D = 1
        w = binomial_cutoff(n, eps, alpha)
        w = -1 if w is None else w
        within.append(w)
        above.append(next((a for a in range(max(w + 1, 0), n + 1) if excess_tail_significant(a, n, eps, alpha)), n + 1))
    for values in (within, above):
        assert all(y - x >= 0 for x, y in zip(values, values[1:]))
    n0 = n_zero(p, alpha)
    assert n0 == next(n for n, w in enumerate(within, 1) if w >= 0)

    def steps(values):
        out = []
        for n in range(2, N_EXT + 1):
            out += [n] * (values[n - 1] - values[n - 2])
        return out
    return f'{p}|{alpha}', dict(n0=n0, w_start=within[0], w_steps=steps(within), b_start=above[0], b_steps=steps(above))


def table2():
    """Table 1 of the article (two-sided 95%), found by stepping through the counts with certify."""
    out = {}
    for p in PERCENTILES:
        rows = []
        for n in TABLE2_N:
            w = -1
            while w + 1 <= n and decision(n, w + 1, p, 0.025) == 'INSIDE':
                w += 1
            b = 0
            while b <= n and decision(n, b, p, 0.025) != 'ABOVE':
                b += 1
            rows.append([n, w, b])  # w = -1: no count gives within; b = n + 1: no count gives above
        out[str(p)] = rows
    return out



def shared_data():
    """The data the page shares with the command line: panel_mic.shared (one source for rules, patterns and wording)."""
    from panel_mic import shared
    return shared.as_json()


def example_data(folder=None):
    """The example of "Try the example" (panel_mic.shared.PAGE_EXAMPLE, package data of panel_mic, the files of "panel-mic
    examples"), embedded as JSON: the readings file as base64, so the page hashes the bytes the command line hashes, and
    the panel declaration as text."""
    folder = Path(panel_mic.__file__).parent / 'examples' if folder is None else Path(folder)
    files = shared_data()['PAGE_EXAMPLE']
    readings = (folder / files['readings']).read_bytes()
    panels = (folder / files['panels']).read_text(encoding='utf-8')
    return json.dumps({'name': Path(files['readings']).name, 'base64': base64.b64encode(readings).decode('ascii'),
                       'panels_name': Path(files['panels']).name, 'panels_text': panels},
                      ensure_ascii=False).replace('</', '<\\/')


def json_reader():
    """For the page's reader of JSON panel files, what the command line's reader (cli._json_file, request.read_json:
    Python's json module) says of a faulty file, taken from json and from the package when the page is built: json's
    message for each fault of the text; where a comma before } or ] is reported (Python 3.13 names it at the comma, None
    here when this Python reports the } or ] as a missing name or value); and the package's messages for a key given
    twice in one object and for NaN, Infinity and -Infinity."""
    import tempfile
    from panel_mic.errors import ValidationError
    from panel_mic.request import read_json

    def fault(doc):
        try:
            json.loads(doc)
        except json.JSONDecodeError as exc:
            return exc.msg, exc.pos
        raise AssertionError(doc)

    def refused(doc):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'panels.json'
            path.write_text(doc, encoding='utf-8')
            try:
                read_json(path)
            except ValidationError as exc:
                return str(exc)
        raise AssertionError(doc)

    faults = {'value': '', 'name': '{1}', 'colon': '{"a" 1}', 'comma': '[1 2]', 'extra': '1 2', 'unterminated': '"a',
              'control': '"\x01"', 'escape': '"\\x"', 'unicode': '"\\u12"', 'bom': '﻿1'}
    out = {key: fault(doc)[0] for key, doc in faults.items()}
    message, pos = fault('{"a":1,}')
    out['comma_object'] = message if pos == 6 else None
    message, pos = fault('[1,]')
    out['comma_array'] = message if pos == 2 else None
    out['duplicate'] = refused('{"\\u0001": 0, "\\u0001": 0}').replace('\x01', '{key}')
    out['constant'] = {name: refused(f'[{name}]') for name in ('NaN', 'Infinity', '-Infinity')}
    return json.dumps(out, sort_keys=True, ensure_ascii=False, separators=(',', ':')).replace('</', '<\\/')


#: The page texts of the TEMPLATE that hold placeholders, with the keys of the page texts that fill them.
PAGE_VALUES = {'step2.roles': {'isolate': 'role.isolate', 'by': 'role.by', 'drugcol': 'role.drugcol'}}


def page_texts(template):
    """The page's own texts in the TEMPLATE (__PAGE[key]__) from panel_mic.shared.PAGE_TEMPLATES, filled (PAGE_VALUES;
    a placeholder without a value stops the build) and escaped for HTML."""
    from panel_mic.shared import escape_html, fill
    texts = shared_data()['PAGE_TEMPLATES']

    def one(match):
        key = match.group(1)
        values = {name: texts[other] for name, other in PAGE_VALUES.get(key, {}).items()}
        return escape_html(fill(texts[key], values))
    return re.sub(r'__PAGE\[([A-Za-z0-9_.]+)\]__', one, template)


#: Characters that are written as JSON escapes in the embedded data, so that the page file holds none of them: the
#: middle dot and the bullets (the Windows-1250 decoding table of shared.CP1250 holds two of them).
ESCAPED = ('\u00b7', '\u2022', '\u22c5', '\u2219')


def embedded_json(data):
    """The data as embedded in the page: JSON (sorted keys, no spaces), '</' written '<\\/' and ESCAPED as \\uXXXX;
    JSON.parse gives the data unchanged."""
    text = json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(',', ':')).replace('</', '<\\/')
    for char in ESCAPED:
        text = text.replace(char, f'\\u{ord(char):04x}')
    return text


#: Texts of Panel-MIC 3.1.3 (panel_mic.shared) that name items of an earlier version of the article, and their number.
ARTICLE_TEXTS = [
    ('(triangle, as in Fig 1 of reference [1])', '(triangle, as in Fig 2 of reference [1])', 1),
    ('the counts of a JSON request (Table 4 of the article)', 'the counts of a JSON request (a group of Fig 2 of the article)', 1),
    ('by the exact counting rule of reference [1]', 'by the top-well rule of reference [1]', 1),
    ('The top-well rule cuts errors in placing the MIC90 of a bacterial population from 6–48% of samples to under 1%',
     'A rule for deciding whether the MIC90 of a bacterial population lies within the dilution panel', 1),
    ('the lines marked Table 4 wording give the words of Table 4 of the article',
     'the lines marked Full wording give the report and the next step in full', 1),
    ('"pct.label.full":"Table 4 wording"', '"pct.label.full":"Full wording"', 1),
    ('The counts of the counting rule for this number', 'The counts of the top-well rule for this number', 1),
    ('Table 2 of the article lists them for its confidence level', 'Table 1 of the article lists them for its confidence level', 1),
    ('(wording of Table 4)', '(full wording)', 2),
]


def article_texts(text):
    for old, new, count in ARTICLE_TEXTS:
        assert text.count(old) == count, (text.count(old), old)
        text = text.replace(old, new)
    return text


def render(table, check, examples=None):
    return (page_texts(TEMPLATE).replace('__THRESHOLDS__', json.dumps(table, separators=(',', ':')))
            .replace('__TABLE2__', json.dumps(check, separators=(',', ':')))
            .replace('__SHARED__', article_texts(embedded_json(shared_data())))
            .replace('__REPORT_CSS__', shared_data()['CSS'])
            .replace('__EXAMPLE__', example_data(examples)).replace('__JSON_READER__', json_reader())
            .replace('__VERSION__', table['panel_mic_version']).replace('__NMAX__', f"{table['n_max']:,}"))


def main(out):
    keys = [(p, a) for a in LEVELS for p in PERCENTILES]
    with ProcessPoolExecutor(len(keys)) as pool:
        data = dict(pool.map(series, keys))
    table = dict(n_max=N_MAX, n_ext=N_EXT, panel_mic_version=panel_mic.__version__, series=data)
    html = render(table, table2())
    Path(out).write_text(html, encoding='utf-8', newline='\n')
    print(out, len(html), 'bytes')


TEMPLATE = r'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; connect-src 'none'; form-action 'none'; base-uri 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Top-well rule calculator: can MIC90, P95 and P99 be placed within the dilution panel?</title>
<style>
:root { --ink:#000; --muted:#000; --line:#000; --soft:#fff; --within:#d2d8e3; --above:#e2e2e2; }
* { box-sizing: border-box; }
html { -webkit-text-size-adjust: 100%; }
body { margin: 0; font-family: Arial, "Liberation Sans", Helvetica, sans-serif; color: #000; background: #fff; line-height: 1.45; font-size: 15px; }
main { max-width: 1060px; margin: 0 auto; padding: 22px 18px 48px; }
a { color: #000; }
h1 { font-size: 25px; line-height: 1.22; margin: 0 0 10px; }
h2 { font-size: 20px; margin: 40px 0 8px; padding-top: 16px; border-top: 1.5px solid #000; }
section#from-readings > h2 { border-top: 0; margin-top: 22px; padding-top: 0; }
h3 { font-size: 16px; margin: 14px 0 6px; }
p { margin: 6px 0; }
.lead { font-size: 15.5px; max-width: 920px; }
.muted { color: #000; font-size: 13.5px; }
.hint { font-size: 14px; }
.warn { border: 1px solid #000; color: #000; padding: 8px 10px; margin: 10px 0; display: none; }
nav.top { display: flex; flex-wrap: wrap; gap: 6px 22px; margin: 14px 0 0; padding: 9px 0; border-top: 1px solid #000; border-bottom: 1px solid #000; }
nav.top a { text-decoration: none; }
nav.top a:hover { text-decoration: underline; }
ol.bar { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 8px; list-style: none; padding: 0; margin: 14px 0 6px; }
ol.bar li { border: 1.5px solid #000; padding: 6px 9px; font-size: 14px; }
ol.bar li.now { border-width: 3px; padding: 4.5px 7.5px; }
ol.bar li span { display: block; }
.step { display: grid; grid-template-columns: 44px minmax(0, 1fr); gap: 0 14px; padding: 16px 0 18px; border-top: 1px solid #000; }
.stepnum { font-size: 30px; font-weight: bold; line-height: 1; }
.step h3 { margin-top: 0; }
.drop { border: 1.5px dashed #000; padding: 14px 16px; display: flex; flex-wrap: wrap; align-items: center; gap: 10px 14px; }
.drop.over { border-style: solid; border-width: 3px; padding: 12.5px 14.5px; }
.drop p { margin: 0; }
.grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 10px 14px; margin: 12px 0; }
label, .label { display: block; font-size: 14px; color: #000; margin-bottom: 3px; font-weight: bold; }
label.inline { display: inline-block; font-weight: normal; margin-right: 14px; }
label.inline input { width: auto; }
.check { display: flex; gap: 10px; align-items: flex-start; margin: 4px 0 10px; max-width: 920px; }
.check input { width: 18px; height: 18px; flex: none; margin: 2px 0 0; accent-color: #000; }
.check label { font-weight: normal; font-size: 15px; }
.settings { display: flex; flex-wrap: wrap; gap: 12px 34px; align-items: flex-end; margin: 10px 0 2px; }
.settings input#rdeff { width: 90px; }
input, select, textarea { font: inherit; width: 100%; padding: 5px 8px; border: 1.5px solid #000; border-radius: 0; background: #fff; color: #000; }
input[type=checkbox] { width: auto; accent-color: #000; }
input:focus, select:focus, textarea:focus, button:focus, summary:focus { outline: 2px solid #000; outline-offset: 2px; }
textarea { min-height: 140px; font-family: Arial, "Liberation Sans", Helvetica, sans-serif; font-size: 14px; }
button { font: inherit; font-size: 14.5px; padding: 6px 13px; border: 1.5px solid #000; border-radius: 0; background: #fff; color: #000; cursor: pointer; margin: 6px 8px 0 0; }
button.main { font-weight: bold; }
button.big { font-size: 16px; padding: 9px 16px; }
button:disabled { cursor: default; border-style: dashed; }
details.more { display: inline-block; vertical-align: top; margin: 6px 8px 0 0; }
details.more summary { cursor: pointer; border: 1.5px solid #000; padding: 6px 13px; list-style-position: inside; }
.buttons { display: flex; flex-wrap: wrap; align-items: flex-start; margin: 4px 0 10px; }
.note { font-size: 13px; color: #000; margin-left: 4px; }
.status { border-left: 3px solid #000; padding: 2px 0 2px 12px; margin: 12px 0 4px; }
.status p { margin: 2px 0; }
table { border-collapse: collapse; width: 100%; margin: 10px 0; font-size: 14px; }
th, td { border-bottom: 1px solid #000; padding: 6px 8px; text-align: left; vertical-align: top; }
th { background: #fff; font-weight: bold; border-bottom-width: 1.5px; }
td.num, th.num { text-align: right; white-space: nowrap; }
table.preview td, table.preview th { border: 1px solid #000; padding: 5px 8px; }
table.preview td.rn, table.preview th.rn { text-align: right; width: 44px; font-weight: normal; }
table.preview .unused { text-decoration: line-through; }
table.preview tr.roles td { padding: 4px 6px; border-bottom: 1.5px solid #000; }
table.preview select { min-width: 140px; padding: 3px 6px; font-size: 14px; }
table.preview tr.title td { font-style: italic; }
table.ui input { min-width: 220px; }
.two { display: grid; grid-template-columns: minmax(0, 1.1fr) minmax(0, 0.9fr); gap: 0 30px; align-items: start; }
.badge { display: inline-block; padding: 1px 7px; font-weight: bold; white-space: nowrap; }
.sw { display: inline-block; width: 5mm; height: 2.2mm; border: 1px solid #000; vertical-align: 0.2mm; margin-right: 6px; }
.sw.within { background: var(--within); }
.sw.above { background: var(--above); }
.sw.unres { background: #fff; border-width: 1.5px; }
.b-within, .b-above, .b-unresolved { background: #fff; }
.type { display: block; font-size: 13px; color: #000; font-weight: normal; margin-top: 2px; white-space: normal; }
.full { border-left: 2px solid #000; padding-left: 8px; margin-top: 5px; font-size: 13.5px; }
.recipe { border-left: 2px solid #000; padding-left: 8px; margin-top: 6px; font-size: 13.5px; }
.error { color: #000; }
p.error { border: 1px solid #000; padding: 8px 10px; }
td.error { font-weight: bold; }
.scroll { overflow-x: auto; }
.nw { white-space: nowrap; }
code { font-family: Arial, "Liberation Sans", Helvetica, sans-serif; font-size: 14px; font-weight: bold; }
.sheet { border: 1.5px solid #000; padding: 24px 28px 28px; background: #fff; margin: 8px 0; overflow-x: auto; }
.sheet.waiting { padding: 12px 14px; }
.maps { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 6px 14px; margin: 8px 0 2px; }
.maps svg { width: 100%; height: auto; display: block; }
.maphead { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: 6px 14px; margin-top: 16px; }
.maphead h3 { margin: 0; }
.maphead label { display: inline; margin: 0 6px 0 0; }
.maphead select { width: auto; padding: 3px 6px; font-size: 13px; }
.summary td, .summary th { text-align: right; }
.summary td:first-child, .summary th:first-child { text-align: left; }
.pm-print-root { display: none; }
@media (max-width: 760px) {
  .maps, .two, ol.bar { grid-template-columns: minmax(0, 1fr); }
  .step { grid-template-columns: 30px minmax(0, 1fr); }
  table.cards thead { display: none; }
  table.cards tr { display: block; border-bottom: 1px solid #000; padding: 6px 0; }
  table.cards td { display: block; border: 0; padding: 3px 4px; text-align: left; }
  table.cards td[data-label]::before { content: attr(data-label) ': '; font-weight: bold; color: #000; font-size: 13px; }
  table.cards td.num { text-align: left; }
}
@media print {
  button, .noprint, textarea, .maphead select, .maphead label, details.more { display: none !important; }
  h2 { break-after: avoid; }
  .maps, table { break-inside: avoid; }
  body { font-size: 12px; }
  body.printing-report > *:not(.pm-print-root) { display: none !important; }
  body.printing-report > .pm-print-root { display: block; }
}
</style>
<style id="report-css">
__REPORT_CSS__</style>
</head>
<body>
<main>
<h1>Can MIC90, P95 and P99 be placed within the dilution panel?</h1>
<p class="lead">__PAGE[page.lead]__ If you already have the counts n, A and M of a group, use the counts sections below. The <a href="https://github.com/maciejkochanowski/panel-mic/blob/main/docs/GUIDE.md">user guide</a> explains each step.</p>
<nav class="top noprint"><a href="#from-readings">__PAGE[readings.title]__</a><a href="#counts-one">Counts of one group</a><a href="#counts-many">Counts of many groups</a><a href="#planning">Number of isolates</a><a href="#thresholds-section">Thresholds</a><a href="#method">Method</a></nav>
<div id="selfcheck-warning" class="warn" role="alert">The stored thresholds of this copy do not reproduce Table 1 of the article. Do not use this copy.</div>
<noscript><p class="error">This page needs JavaScript to be enabled.</p></noscript>

<section id="from-readings">
<h2>__PAGE[readings.title]__</h2>
<p>__PAGE[readings.intro]__</p>
<ol class="bar noprint" id="rbar" aria-label="Steps">
  <li id="bar1"><b>__PAGE[steps.1]__</b> <span>__PAGE[steps.now]__</span></li>
  <li id="bar2"><b>__PAGE[steps.2]__</b> <span>__PAGE[steps.todo]__</span></li>
  <li id="bar3"><b>__PAGE[steps.3]__</b> <span>__PAGE[steps.todo]__</span></li>
  <li id="bar4"><b>__PAGE[steps.4]__</b> <span>__PAGE[steps.todo]__</span></li>
</ol>

<div class="step" id="step1"><div class="stepnum">1</div><div>
<h3>__PAGE[step1.title]__</h3>
<div class="drop" id="drop"><p><b>__PAGE[step1.drop]__</b> __PAGE[step1.or]__</p><button type="button" class="main" id="openfile">__PAGE[button.open_file]__</button><button type="button" id="pasteopen">__PAGE[button.paste]__</button><button type="button" id="tryexample">__PAGE[button.example]__</button>
<input type="file" id="fileinput" accept=".csv,.tsv,.txt,.xlsx,.xlsm,text/csv,text/plain" hidden></div>
<p class="hint">__PAGE[step1.help]__</p>
<div id="pastebox" hidden><label for="pastetext">__PAGE[step1.paste]__</label><textarea id="pastetext" spellcheck="false"></textarea><button type="button" id="savepasted" hidden>__PAGE[button.save_pasted]__</button></div>
<div id="sheetbox" hidden><label for="sheetmenu">__PAGE[step1.sheet]__</label><select id="sheetmenu"></select></div>
<div class="status" id="status1" hidden aria-live="polite"></div>
</div></div>

<div class="step" id="step2"><div class="stepnum">2</div><div>
<h3>__PAGE[step2.title]__</h3>
<p>__PAGE[step2.help]__</p>
<div class="scroll"><table class="preview" id="preview"></table></div>
<p class="hint">__PAGE[step2.roles]__</p>
<div class="status" id="status2" hidden aria-live="polite"></div>
<div class="two"><div><h3>__PAGE[forms.title]__</h3><div class="scroll"><table class="ui" id="forms"></table></div></div>
<div><h3>__PAGE[groups.title]__</h3><div class="scroll"><table class="ui" id="groupsfound"></table></div><div class="status" id="groupstatus" hidden></div></div></div>
</div></div>

<div class="step" id="step3"><div class="stepnum">3</div><div>
<h3>__PAGE[step3.title]__</h3>
<p>__PAGE[step3.help]__</p>
<div id="panelnamebox" hidden><label for="panelname">__PAGE[panel.all_rows]__</label><input id="panelname" spellcheck="false"></div>
<div class="status" id="status3swin" hidden aria-live="polite"></div>
<div class="status" id="status3" hidden aria-live="polite"></div>
<div class="scroll"><table class="ui" id="concentrations"></table></div>
<div class="buttons"><button type="button" id="openpanels">__PAGE[button.open_panels]__</button><button type="button" id="savepanelscsv">__PAGE[button.save_panels_csv]__</button><button type="button" id="savepanelsxlsx">__PAGE[button.save_panels_xlsx]__</button>
<input type="file" id="panelinput" accept=".csv,.tsv,.txt,.xlsx,.xlsm,.json,text/csv,text/plain,application/json" hidden></div>
<p class="hint" id="panelhint">__PAGE[step3.hint]__</p>
</div></div>

<div class="step" id="step4"><div class="stepnum">4</div><div>
<h3>__PAGE[step4.title]__</h3>
<div class="check"><input type="checkbox" id="iid"><label for="iid"><b>__PAGE[step4.label]__</b> __PAGE[step4.help]__</label></div>
<div class="settings">
<div><label for="rlevel">__PAGE[settings.confidence]__</label><select id="rlevel"><option value="0.025">__PAGE[settings.level.95]__</option><option value="0.05">__PAGE[settings.level.90]__</option></select></div>
<div><label for="rdeff">__PAGE[settings.deff]__</label><input id="rdeff" inputmode="decimal" value="1"></div>
<div><span class="label" id="pctlabel">__PAGE[settings.percentiles]__</span><span role="group" aria-labelledby="pctlabel"><label class="inline"><input type="checkbox" id="p90" checked> MIC90</label><label class="inline"><input type="checkbox" id="p95" checked> P95</label><label class="inline"><input type="checkbox" id="p99" checked> P99</label></span></div>
</div>
<p class="hint">__PAGE[settings.deff.help]__</p>
<div class="status" id="status4" hidden aria-live="polite"></div>
</div></div>

<div id="reportarea">
<h3 class="reporthead">__PAGE[report.title]__</h3>
<div class="buttons noprint" id="reportbuttons"><button type="button" class="main big" id="printreport" disabled>__PAGE[button.print]__</button><button type="button" class="main big" id="savexlsx" disabled>__PAGE[button.xlsx]__</button>
<details class="more"><summary>__PAGE[button.more]__</summary><div class="buttons"><button type="button" id="savehtml" disabled>__PAGE[button.html]__</button><button type="button" id="savecsv" disabled>__PAGE[button.csv]__</button><button type="button" id="copylead" disabled>__PAGE[button.copy_lead]__</button><button type="button" id="copypaste" disabled>__PAGE[button.copy_paste]__</button><button type="button" id="copytext" disabled>__PAGE[button.copy_text]__</button></div></details>
<span id="copied3" class="note" aria-live="polite"></span></div>
<p class="hint">__PAGE[report.note]__</p>
<div class="status" id="status5" hidden aria-live="polite"></div>
<div class="sheet" id="reportsheet"></div>
</div>
</section>

<section id="counts-one">
<h2>Counts of one group</h2>
<p>If you already have the counts of a group, enter them. <b>n</b>: isolates tested, each isolate once, without missing readings. <b>A</b>: readings above U, growth in every well (written &gt;U). <b>M</b>: readings unclear at U, which may lie on either side of it (a skipped or trailing top well, &ge;U, or &gt;x with x below U). If an instrument reports the top of its range as &ge;X, U is the dilution just below X and such a reading counts in A. <b>U</b>: the highest concentration tested, from the plate layout. Count isolates from the same animal, flock or batch once. If isolates still cluster by farm, flock or region, enter the design effect D (1 for independent isolates): n and A + M are then divided by D for &ldquo;within&rdquo;, and n and A by the larger D<sub>above</sub> = 1 + 1.2 (D &minus; 1) for &ldquo;above&rdquo;. Each group is drawn on the decision map of Fig 3 of the article.</p>
<div class="grid">
  <div><label for="g">Group (optional)</label><input id="g" value="C. jejuni ciprofloxacin, Spain 2016"></div>
  <div><label for="n">Isolates tested, n</label><input id="n" inputmode="numeric" value="161"></div>
  <div><label for="a">Readings above U, A</label><input id="a" inputmode="numeric" value="19"></div>
  <div><label for="m">Unclear at U, M</label><input id="m" inputmode="numeric" value="0"></div>
  <div><label for="u">U, mg/L (optional)</label><input id="u" inputmode="decimal" value="16"></div>
  <div><label for="level">Confidence, two-sided</label><select id="level"><option value="0.025">95% (default)</option><option value="0.05">90%</option></select></div>
  <div><label for="d">Design effect, D</label><input id="d" inputmode="decimal" value="1"></div>
</div>
<div id="single" class="scroll" aria-live="polite"></div>
<div class="maphead"><h3>Decision map</h3><span class="noprint"><label for="zoom1">y-axis</label><select id="zoom1"><option value="50">0 to 50% (as in Fig 3)</option><option value="15">0 to 15%</option></select></span></div>
<div id="map1" class="maps"></div>
<p class="muted">Axes and boundaries as in Fig 3 of the article: isolates in the group (log scale) against readings above U or unclear. The zone marked within (filled as in Fig 3): the percentile lies within the panel; the zone marked above (grey): above it; white: unresolved. The dotted line marks the fewest isolates that can place the percentile within the panel. The black dot is this group. With unclear readings, a line runs down to an open circle at the share definitely above U, and the percentile is within the panel only if the black dot lies in the within zone and above it only if the open circle lies in the above zone. A dashed line shows where the same share would lead with more isolates. With a design effect D above 1, the boundary of the within zone is that for n/D effective isolates and the boundary of the above zone that for n/D<sub>above</sub> effective isolates, D<sub>above</sub> = 1 + 1.2 (D &minus; 1), both drawn against the isolates tested.</p>
<div class="noprint"><button id="copylink">Copy link to this result</button><button id="print">Print</button><span id="copied1" class="note"></span></div>
</section>

<section id="counts-many">
<h2>Counts of many groups</h2>
<p>Paste one group per line: <code>group, n, A, M</code>, optionally followed by <code>U</code> in mg/L. Commas, semicolons or tabs separate the columns; with semicolons or tabs, U may have a decimal comma. A header line is optional; with a header naming the columns (group, n, A, M, U), they may come in any order, so a block copied from a spreadsheet works as it is.</p>
<textarea id="batch" spellcheck="false"></textarea>
<div class="grid" style="grid-template-columns: repeat(2, minmax(150px, 220px));"><div><label for="level2">Confidence, two-sided</label><select id="level2"><option value="0.025">95% (default)</option><option value="0.05">90%</option></select></div><div><label for="d2">Design effect, D (all groups)</label><input id="d2" inputmode="decimal" value="1"></div></div>
<div class="noprint"><button id="run">Decide</button><button id="example">Load the five groups of Fig 2</button><button id="copytsv" disabled>Copy table for Excel</button><button id="download" disabled>Download CSV</button><span id="copied2" class="note"></span></div>
<div id="manysum" class="scroll"></div>
<div id="many" class="scroll"></div>
<div id="map2wrap" style="display:none">
<div class="maphead"><h3>Decision map of these groups</h3><span class="noprint"><label for="zoom2">y-axis</label><select id="zoom2"><option value="50">0 to 50% (as in Fig 3)</option><option value="15">0 to 15%</option></select></span></div>
<div id="map2" class="maps"></div>
<p class="muted">Each dot is one group, placed as in Fig 3. Hover over a dot for its name and decision.</p>
</div>
</section>

<section id="planning">
<h2>Number of isolates for a new study</h2>
<p>Enter the share of the population that you expect to read above U, for example from earlier years or from a similar population. The table gives the fewest isolates from which every larger number, up to __NMAX__, places the percentile on its side of U with at least the chosen probability. Table 2 of the article lists selected shares. Fix the number before testing and apply the rule once, when all isolates have been tested.</p>
<div class="grid">
  <div><label for="ps">Expected share above U, %</label><input id="ps" inputmode="decimal" value="3"></div>
  <div><label for="pt">Probability of the decision</label><select id="pt"><option value="0.8">80%</option><option value="0.9" selected>90%</option><option value="0.95">95%</option></select></div>
  <div><label for="pl">Confidence, two-sided</label><select id="pl"><option value="0.025">95% (default)</option><option value="0.05">90%</option></select></div>
</div>
<div id="plan" class="scroll" aria-live="polite"></div>
</section>

<section id="thresholds-section">
<h2>Thresholds</h2>
<p>For every n from 1 to __NMAX__, the largest A + M that places each percentile within the panel and the smallest A that places it above, at both confidence levels. Table 1 of the article lists selected rows.</p>
<button id="thresholds" class="noprint">Download thresholds (CSV)</button>

</section>

<section id="method">
<h2>Method</h2>
<p>The share of the population with an MIC above U has exact Clopper-Pearson limits. The percentile lies within the panel when the upper limit computed from A + M is at most 1 &minus; p, and above the panel when the lower limit computed from A exceeds 1 &minus; p; otherwise it is unresolved. Unclear readings therefore count against whichever conclusion is tested. An unresolved result has one of two types: <i>too few isolates</i>, when n is below the smallest number at which any count can place the percentile within the panel (36 for MIC90, 72 for P95 and 368 for P99 at two-sided 95%; 29, 59 and 299 at 90%), and <i>readings above U</i> otherwise. The rule assumes independent isolates sampled from the population described. With a design effect D, n and A + M are divided by D for the upper limit, and n and A by the larger D<sub>above</sub> = 1 + 1.2 (D &minus; 1) for the lower limit (under clustered sampling every excess error of dividing by D alone was a false &ldquo;above&rdquo;), and the same limits are computed from the regularized incomplete beta function, which gives the Clopper-Pearson limits at whole counts; the numbers of isolates in the next steps remain isolates to test. The downloadable thresholds are for D = 1.</p>
<p>The reporting phrases and next steps follow Fig 2 and the six steps of the article. The numbers they add come from the same thresholds: the fewest extra isolates for a group with too few (if all of them read at or below U), how many unclear readings may turn out above U while the percentile stays within the panel, how many readings above or unclear at U must read at or below the highest concentration of a panel reaching higher, and the number of isolates from which a share of readings like the present one would place the percentile within or above the panel. The last assumes that the share stays as it is.</p>
<p>The table of probabilities under an unresolved group takes the variation of new isolates into account. The number of added isolates that read above U has a beta-binomial distribution with parameters A + 0.5 and n &minus; A + 0.5 (Jeffreys prior), and added readings are taken as never unclear. The prior enters these probabilities only, not the decisions. The numbers of isolates for a new study come from binomial probabilities at the share entered. All of these figures are for independent isolates (D = 1).</p>
<p>The error of 2.5% in each direction holds for one decision on a group. If an unresolved group is tested again together with added isolates, the error of the final decision on MIC90 is at most 5.1%, for totals of up to five times the first number of isolates, or up to 180 where that is more.</p>
<p class="muted">Thresholds computed with Panel-MIC __VERSION__ and checked against its decision on both sides of every threshold, for every n from 1 to __NMAX__. <span id="selfcheck"></span> For tables of raw MIC readings, Panel-MIC counts A and M itself and words the report and the next step in the same way, with the sample value and its interval (source code and this page: <a href="https://github.com/maciejkochanowski/panel-mic">github.com/maciejkochanowski/panel-mic</a>). Reference: Kochanowski M, Żmudzki J. A rule for deciding whether the MIC90 of a bacterial population lies within the dilution panel.</p>
</section>
</main>
<div class="pm-print-root" id="printroot"></div>
<script id="rule">
const THRESHOLDS = __THRESHOLDS__;
const TABLE2 = __TABLE2__;
const PERCENTILES = [[0.9, 'MIC90'], [0.95, 'P95'], [0.99, 'P99']];
const NMAX = THRESHOLDS.n_max, NEXT = THRESHOLDS.n_ext;  // thresholds are kept up to NEXT for isolatesAtShare
const TABLES = {};
for (const [key, s] of Object.entries(THRESHOLDS.series)) {
  const w = new Int32Array(NEXT + 1), b = new Int32Array(NEXT + 1);
  let vw = s.w_start, vb = s.b_start, iw = 0, ib = 0;
  for (let n = 1; n <= NEXT; n++) {
    while (iw < s.w_steps.length && s.w_steps[iw] === n) { vw++; iw++; }
    while (ib < s.b_steps.length && s.b_steps[ib] === n) { vb++; ib++; }
    w[n] = vw; b[n] = vb;
  }
  TABLES[key] = { n0: s.n0, within: w, above: b };
}
// Design effect D > 1: n and A + M are divided by D for 'within', n and A by D_above = 1 + 1.2 (D - 1) for 'above',
// and the Clopper-Pearson limits for non-integer counts come from the regularized incomplete beta function I_x(a, b)
// (Lanczos log-gamma, Lentz continued fraction).
const LANCZOS = [0.99999999999980993, 676.5203681218851, -1259.1392167224028, 771.32342877765313, -176.61502916214059,
                 12.507343278686905, -0.13857109526572012, 9.9843695780195716e-6, 1.5056327351493116e-7];
function lgamma(x) {
  if (x < 0.5) return lgamma(x + 1) - Math.log(x);
  x -= 1;
  let s = LANCZOS[0];
  for (let i = 1; i < 9; i++) s += LANCZOS[i] / (x + i);
  const t = x + 7.5;
  return 0.5 * Math.log(2 * Math.PI) + (x + 0.5) * Math.log(t) - t + Math.log(s);
}
function betacf(x, a, b) {
  const tiny = 1e-300, qab = a + b, qap = a + 1, qam = a - 1;
  let c = 1, d = 1 - qab * x / qap;
  if (Math.abs(d) < tiny) d = tiny;
  d = 1 / d;
  let h = d;
  for (let m = 1; m <= 100000; m++) {
    const m2 = 2 * m;
    let aa = m * (b - m) * x / ((qam + m2) * (a + m2));
    d = 1 + aa * d; if (Math.abs(d) < tiny) d = tiny; c = 1 + aa / c; if (Math.abs(c) < tiny) c = tiny; d = 1 / d; h *= d * c;
    aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2));
    d = 1 + aa * d; if (Math.abs(d) < tiny) d = tiny; c = 1 + aa / c; if (Math.abs(c) < tiny) c = tiny; d = 1 / d;
    const del = d * c;
    h *= del;
    if (Math.abs(del - 1) < 1e-15) break;
  }
  return h;
}
function ibeta(x, a, b) {
  const front = Math.exp(lgamma(a + b) - lgamma(a) - lgamma(b) + a * Math.log(x) + b * Math.log1p(-x));
  return x < (a + 1) / (a + b + 2) ? front * betacf(x, a, b) / a : 1 - front * betacf(1 - x, b, a) / b;
}
// Thresholds for a design effect d, for every n up to NEXT; both grow with n, so each is found by stepping up.
const DTABLES = new Map();
function table(p, alpha, d) {
  if (d === 1) return TABLES[p + '|' + alpha];
  const key = p + '|' + alpha + '|' + d;
  if (!DTABLES.has(key)) {
    const al = Number(alpha), x = 1 - p, da = 1 + 1.2 * (d - 1), w = new Int32Array(NEXT + 1), b = new Int32Array(NEXT + 1);
    let vw = -1, vb = 1, n0 = null;
    for (let n = 1; n <= NEXT; n++) {
      while (vw + 1 < n && ibeta(x, (vw + 1) / d + 1, (n - vw - 1) / d) >= 1 - al) vw++;
      while (vb <= n && !(ibeta(x, vb / da, (n - vb) / da + 1) < al)) vb++;
      w[n] = vw; b[n] = vb;
      if (n0 === null && vw >= 0) n0 = n;
    }
    DTABLES.set(key, { n0: n0 === null ? NMAX + 1 : n0, within: w, above: b });
  }
  return DTABLES.get(key);
}
function thresholds(n, p, alpha, d = 1) {
  const t = table(p, alpha, d);
  const w = t.within[n], b = t.above[n];
  return { within: w >= 0 ? w : null, above: b <= n ? b : null, n0: t.n0 };
}
function checkCounts(n, a, m) {
  for (const v of [n, a, m]) if (!Number.isInteger(v) || v < 0) return 'n, A and M must be whole numbers, 0 or more';
  if (n < 1) return 'n must be at least 1';
  if (n > NMAX) return 'n above ' + NMAX.toLocaleString('en-GB') + ': use Panel-MIC';
  if (a + m > n) return 'A + M cannot exceed n';
  return null;
}
function decide(n, a, m, p, alpha, d = 1) {
  const t = thresholds(n, p, alpha, d);
  let decision, type = null;
  if (t.above !== null && a >= t.above) decision = 'above the panel';
  else if (t.within !== null && a + m <= t.within) decision = 'within the panel';
  else { decision = 'unresolved'; type = n < t.n0 ? 'too few isolates' : 'readings above U'; }
  return { decision, type, within: t.within, above: t.above, n0: t.n0 };
}
// Fewest isolates (at least n) for which c readings above or unclear could place the percentile within.
function isolatesForWithin(n, c, p, alpha, d = 1) {
  const w = table(p, alpha, d).within;
  for (let k = n; k <= NMAX; k++) if (w[k] >= c) return k;
  return null;
}
// Kullback-Leibler divergence of Bernoulli(r) from Bernoulli(q), 0 < r < 1.
function kl(r, q) { return r * Math.log(r / q) + (1 - r) * Math.log1p((q - r) / (1 - q)); }
// True if a share num/n of readings gives the decision at k isolates and at every larger number, as wording._settled:
// the Chernoff bound of the beta tail behind the threshold is below alpha at k and falls as k grows.
function settled(n, num, p, alpha, side, d, k) {
  const q = 1 - p, bound = Math.log(1 / Number(alpha)) + 1e-9;
  if (side === 'within') { const r = (num * k / n + 1 + d) / (k + d); return r < q && (k + d) / d * kl(r, q) > bound; }
  const da = 1 + 1.2 * (d - 1), r = (num * k / n - 1) / (k + da);
  return r > q && (k + da) / da * kl(r, q) > bound;
}
// Fewest isolates N, beyond n and up to NMAX, such that a share num/n of N or more readings would give the decision
// (within: the count rounded up is at most the within threshold; above: the count rounded down reaches the above
// threshold); null if no N up to NMAX does. As wording._isolates_at_share: above NMAX, the end of each run of equal
// rounded counts at which the decision can fail is checked until settled shows that no larger N can fail.
function isolatesAtShare(n, num, p, alpha, side, d = 1) {
  const t = table(p, alpha, d);
  const holds = (k) => {
    if (k > NEXT) throw new Error('isolatesAtShare needs thresholds beyond ' + NEXT);
    return side === 'within' ? Math.floor((num * k + n - 1) / n) <= t.within[k]
                             : t.above[k] <= k && Math.floor((num * k) / n) >= t.above[k];
  };
  let first = null;
  for (let k = NMAX; k > n; k--) {
    if (!holds(k)) break;
    first = k;
  }
  if (first === null) return null;
  const rest = n - num;
  if ((side === 'within') === (num <= rest)) {  // ceil(x N / n) runs: the decision can fail only at the start of a run
    const x = side === 'within' ? num : rest;
    if (x === 0) return first;
    let k = Math.floor(Math.floor((x * NMAX + n - 1) / n) * n / x) + 1;
    while (!settled(n, num, p, alpha, side, d, k)) {
      if (!holds(k)) return null;
      k = Math.floor(Math.floor((x * k + n - 1) / n) * n / x) + 1;
    }
  } else {  // floor(x N / n) runs: the decision can fail only at the end of a run
    const x = side === 'above' ? num : rest;
    let k = NMAX + 1;
    while (!settled(n, num, p, alpha, side, d, k)) {
      const end = Math.floor(((Math.floor(x * k / n) + 1) * n - 1) / x);
      if (!holds(end)) return null;
      k = end + 1;
    }
  }
  return first;
}
function advice(n, a, m, p, alpha, d = 1) {
  const r = decide(n, a, m, p, alpha, d);
  r.reread = null; r.extra = null; r.wider = null; r.share = null; r.shareWithin = null; r.shareAbove = null;
  if (r.type === 'too few isolates') {
    r.extra = isolatesForWithin(n, a + m, p, alpha, d);
  } else if (r.type === 'readings above U') {
    if (m > 0 && a <= r.within) r.reread = r.within - a;
    else {
      r.wider = a + m - r.within;  // readings above or unclear at U that must read at or below the top of a wider panel
      const L = Math.round(1 / (1 - p));  // the share limit 1 - p is 1/L
      r.share = (a + m) / n;
      r.shareBelowLimit = (a + m) * L < n;
      if (r.shareBelowLimit) r.shareWithin = isolatesAtShare(n, a + m, p, alpha, 'within', d);
      else if (a * L > n) r.shareAbove = isolatesAtShare(n, a, p, alpha, 'above', d);
    }
  }
  return r;
}
// ---- planning, for independent isolates (work/hp/planning.py) ----
// P(X <= k) for X ~ Bin(n, t)
function binomCdf(k, n, t) { return k < 0 ? 0 : k >= n || t <= 0 ? 1 : t >= 1 ? 0 : 1 - ibeta(t, k + 1, n - k); }
// probability that n isolates place the percentile on its side of U when the share t of the population lies above U
function chanceAtShare(n, t, p, alpha) {
  const T = TABLES[p + '|' + alpha];
  return t <= 1 - p + 1e-12 ? binomCdf(T.within[n], n, t) : 1 - binomCdf(T.above[n] - 1, n, t);
}
// fewest isolates from which every larger number up to NMAX gives the decision with at least the probability target
function isolatesPlanned(t, p, alpha, target) {
  let need = null;
  for (let n = NMAX; n >= 1 && chanceAtShare(n, t, p, alpha) >= target - 1e-12; n--) need = n;
  return need;
}
// P(X <= k) for X ~ beta-binomial(m, a, b)
function betaBinomCdf(k, m, a, b) {
  if (k < 0) return 0;
  if (k >= m) return 1;
  const c = lgamma(m + 1) + lgamma(a + b) - lgamma(a) - lgamma(b) - lgamma(m + a + b);
  let s = 0;
  for (let j = 0; j <= k; j++) s += Math.exp(c - lgamma(j + 1) - lgamma(m - j + 1) + lgamma(j + a) + lgamma(m - j + b));
  return Math.min(1, s);
}
// probabilities of the decisions within and above with N isolates in total, for a group of n with A above and M unclear
function chancesWithMore(n, a, m, N, p, alpha) {
  const T = TABLES[p + '|' + alpha], k = N - n;
  return { within: betaBinomCdf(T.within[N] - a - m, k, a + m + 0.5, n - a - m + 0.5),
           above: 1 - betaBinomCdf(T.above[N] - 1 - a, k, a + 0.5, n - a + 0.5) };
}
function selfCheck() {
  for (const [p] of PERCENTILES) for (const [n, w, b] of TABLE2[String(p)]) {
    const t = thresholds(n, p, '0.025');
    if ((t.within === null ? -1 : t.within) !== w || (t.above === null ? n + 1 : t.above) !== b) return false;
  }
  return true;
}
</script>
<script id="shared" type="application/json">__SHARED__</script>
<script>const SHARED = JSON.parse(document.getElementById('shared').textContent);</script>
<script id="example-data" type="application/json">__EXAMPLE__</script>
<script id="readings">
// Tables of raw MIC readings, in the browser. Pure functions: no access to the page, nothing is sent or stored.
// They reproduce the Python package (tabular.py, table_input.py, lab_table.py, messages.py, panel_table.py, wording.py)
// for the same table, panels and options; tests/page and tests/test_page_*.py compare the two on the examples and on
// generated tables. Every rule, pattern and word comes from SHARED (panel_mic.shared, embedded by tools/build_page.py).

// ---------- Python number and text conventions ----------
class PanelMICError extends Error { constructor(message) { super(message); this.name = 'PanelMICError'; } }
const charClass = (chars) => '[' + Array.from(chars, (c) => '\\u' + c.charCodeAt(0).toString(16).padStart(4, '0')).join('') + ']';
const WS = charClass(SHARED.TRIM_CHARS);
const RE_LEAD = new RegExp('^' + WS + '+'), RE_TRAIL = new RegExp(WS + '+$'), RE_WS_RUN = new RegExp(WS + '+', 'g');
// str.strip(): the white space of Python (SHARED.TRIM_CHARS)
const pyStrip = (s) => String(s).replace(RE_LEAD, '').replace(RE_TRAIL, '');
// str.casefold for the characters that differ from lower case in practice
const casefold = (s) => String(s).toLowerCase().replace(/ß/g, 'ss').replace(/ς/g, 'σ').replace(/ſ/g, 's').replace(/µ/g, 'μ');
const pyKey = (s) => casefold(pyStrip(s));
const pyLower = (s) => pyStrip(s).toLowerCase();
const codeLength = (s) => Array.from(String(s)).length;
// Python repr of a string (single quotes unless the text holds one and no double quote)
const pyStr = (s) => { const q = s.includes("'") && !s.includes('"') ? '"' : "'"; return q + s.replace(/\\/g, '\\\\').replace(new RegExp(q, 'g'), '\\' + q).replace(/\n/g, '\\n').replace(/\r/g, '\\r').replace(/\t/g, '\\t') + q; };
// str(list of str) as Python prints it
const pyList = (items) => '[' + items.map(pyStr).join(', ') + ']';

// Python format(x, 'g') for prec = 6, '.4g' for prec = 4 and '.15g' for prec = 15: the exact binary value rounded half to even.
function fmtG(x, prec) {
  if (prec === undefined) prec = 6;
  if (Number.isNaN(x)) return 'nan';
  if (x === Infinity) return 'inf';
  if (x === -Infinity) return '-inf';
  if (x === 0) return Object.is(x, -0) ? '-0' : '0';
  const neg = x < 0;
  if (neg) x = -x;
  const view = new DataView(new ArrayBuffer(8));
  view.setFloat64(0, x);
  const bits = view.getBigUint64(0), ex = Number((bits >> 52n) & 0x7ffn), frac = bits & 0xfffffffffffffn;
  const m = ex === 0 ? frac : frac | (1n << 52n), e = ex === 0 ? -1074 : ex - 1075;   // x = m 2^e
  const pow10 = (k) => 10n ** BigInt(k);
  const atLeast = (k) => {   // x >= 10^k, in exact integers
    let lhs = m, rhs = 1n;
    if (e >= 0) lhs <<= BigInt(e); else rhs <<= BigInt(-e);
    if (k >= 0) rhs *= pow10(k); else lhs *= pow10(-k);
    return lhs >= rhs;
  };
  let X = Math.floor(Math.log10(x));
  while (!atLeast(X)) X--;
  while (atLeast(X + 1)) X++;
  const s = X - prec + 1;
  let num = m, den = 1n;
  if (e >= 0) num <<= BigInt(e); else den <<= BigInt(-e);
  if (s >= 0) den *= pow10(s); else num *= pow10(-s);
  let q = num / den;
  const twice = 2n * (num % den);
  if (twice > den || (twice === den && (q & 1n) === 1n)) q += 1n;
  if (q === pow10(prec)) { q = pow10(prec - 1); X++; }
  const digits = q.toString(), strip = (t) => t.replace(/0+$/, '');
  let out;
  if (X < -4 || X >= prec) {
    const rest = strip(digits.slice(1));
    out = digits[0] + (rest ? '.' + rest : '') + 'e' + (X < 0 ? '-' : '+') + String(Math.abs(X)).padStart(2, '0');
  } else if (X >= 0) {
    const rest = strip(digits.slice(X + 1));
    out = digits.slice(0, X + 1) + (rest ? '.' + rest : '');
  } else {
    out = '0.' + '0'.repeat(-X - 1) + strip(digits);
  }
  return (neg ? '-' : '') + out;
}
// Python repr(float): the shortest digits that read back, with Python's choice of notation
function pyRepr(x) {
  if (Number.isNaN(x)) return 'nan';
  if (!Number.isFinite(x)) return x < 0 ? '-inf' : 'inf';
  if (x === 0) return Object.is(x, -0) ? '-0.0' : '0.0';
  const [mant, ex] = Math.abs(x).toExponential().split('e'), exp = Number(ex), digs = mant.replace('.', '');
  let out;
  if (exp < -4 || exp >= 16) out = digs[0] + (digs.length > 1 ? '.' + digs.slice(1) : '') + 'e' + (exp < 0 ? '-' : '+') + String(Math.abs(exp)).padStart(2, '0');
  else if (exp >= 0) out = digs.length > exp + 1 ? digs.slice(0, exp + 1) + '.' + digs.slice(exp + 1) : digs.padEnd(exp + 1, '0') + '.0';
  else out = '0.' + '0'.repeat(-exp - 1) + digs;
  return (x < 0 ? '-' : '') + out;
}
// Python round(): half to even
const pyRound = (x) => { const f = Math.floor(x), d = x - f; return d < 0.5 ? f : d > 0.5 ? f + 1 : (f % 2 === 0 ? f : f + 1); };
// integer division and remainder as Python's // and % (floor)
const floorDiv = (a, b) => Math.floor(a / b);

// ---------- shared data, templates and messages ----------
// SHARED is the data of the Python package (panel_mic.shared), embedded in the page by tools/build_page.py.
const MESSAGES = SHARED.MESSAGES;
// f'{v:,}' of an integer
const intText = (v) => { if (!Number.isInteger(v) && typeof v !== 'bigint') throw new Error('not an integer: ' + v); return String(v).replace(/\B(?=(\d{3})+(?!\d))/g, ','); };
const textOf = (v) => (typeof v === 'number' ? (Number.isInteger(v) && !Object.is(v, -0) && Math.abs(v) < 1e16 ? String(v) : pyRepr(v)) : typeof v === 'boolean' ? (v ? 'True' : 'False') : String(v));
const escapeHtml = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
const FORMATTERS = {
  int: intText,
  pct1: (v) => (100 * v).toFixed(1) + '%',
  g: (v) => fmtG(Number(v), 6),
  g4: (v) => fmtG(Number(v), 4),
  i: (v) => { if (!Number.isInteger(v)) throw new Error('not an integer: ' + v); return String(v); },
  text: textOf,
  html: (v) => escapeHtml(textOf(v)),
};
// shared.fill: {name} or {name:formatter}; {{ and }} are literal braces; a missing value is an error
function fill(template, values) {
  return template.replace(/\{\{|\}\}|\{([A-Za-z0-9_]+)(?::([a-z0-9]+))?\}/g, (all, name, format) => {
    if (all === '{{') return '{';
    if (all === '}}') return '}';
    const v = values[name];
    if (v === undefined || v === null) throw new Error('template value missing: ' + name);
    const f = FORMATTERS[format || 'text'];
    if (!f) throw new Error('unknown formatter: ' + format);
    return f(v);
  });
}
const message = (key, values) => { if (MESSAGES[key] === undefined) throw new Error('no message ' + key); return fill(MESSAGES[key], values || {}); };
const fail = (key, values) => new PanelMICError(message(key, values));
const inFile = (file, text) => message('in_file', { file, message: text });
// the patterns of SHARED: \s is the white space of Python (TRIM_CHARS); whole-token patterns are matched in full
const pattern = (name, extra) => new RegExp(SHARED.PATTERNS[name].replace(/\\s/g, WS), (SHARED.PATTERN_FLAGS[name] || '') + (extra || ''));
const wholePattern = (name) => new RegExp('^(?:' + SHARED.PATTERNS[name].replace(/\\s/g, WS) + ')$', SHARED.PATTERN_FLAGS[name] || '');
const listed = (names) => names.join(MESSAGES.list_separator);

// ---------- reading a table from text (tabular.py: one rule for the command line and the page) ----------
// Records: a double quote toggles "inside quotes"; a record ends at LF, CRLF or CR outside quotes. The row number of a
// record is its position (title rows and blank records count). Each record is split with its own separator: tab if it
// holds a tab outside quotes, else semicolon if it holds one, else comma; the table uses the separator of its header.
// file: the file as named in the messages (the page: its name, or the label of a pasted table).
function decodeText(bytes, file) {
  if (bytes.length >= 2 && ((bytes[0] === 0xff && bytes[1] === 0xfe) || (bytes[0] === 0xfe && bytes[1] === 0xff))) throw fail('utf16', { file });
  let text;
  try { text = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(bytes); } catch (e) { throw fail('not_utf8', { file }); }
  return text.charCodeAt(0) === 0xFEFF ? text.slice(1) : text;
}
function textRecords(text, file) {
  const out = [];
  let start = 0, inside = false, opened = 0;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (c === '"') { inside = !inside; if (inside) opened = out.length + 1; }
    else if (!inside && (c === '\n' || c === '\r')) {
      out.push(text.slice(start, i));
      if (c === '\r' && text[i + 1] === '\n') i++;
      start = i + 1;
    }
  }
  if (inside) throw fail('quote_unpaired', { file, row: opened });
  if (start < text.length) out.push(text.slice(start));
  return out;
}
function holds(record, c) {
  let inside = false;
  for (const ch of record) { if (ch === '"') inside = !inside; else if (ch === c && !inside) return true; }
  return false;
}
function separatorOf(record) {
  const seps = SHARED.SEPARATORS;
  for (const s of seps.slice(0, -1)) if (holds(record, s)) return s;
  return seps[seps.length - 1];
}
// the fields of a record, as written (a quoted field without its quotes); text after a closing quote other than spaces
// and the separator is an error naming the row
function splitRecord(record, sep, number, file) {
  const fields = [], n = record.length;
  let i = 0;
  for (;;) {
    let j = i, k;
    while (j < n && record[j] === ' ') j++;
    if (j < n && record[j] === '"') {
      const parts = [];
      k = j + 1;
      for (;;) {
        const q = record.indexOf('"', k);
        if (q + 1 < n && record[q + 1] === '"') { parts.push(record.slice(k, q + 1)); k = q + 2; continue; }
        parts.push(q < 0 ? record.slice(k, n - 1) : record.slice(k, q));
        k = q + 1;
        break;
      }
      while (k < n && record[k] === ' ') k++;
      if (k < n && record[k] !== sep) throw fail('quote_unpaired', { file, row: number });
      fields.push(parts.join(''));
    } else {
      let inside = false;
      k = i;
      while (k < n && (inside || record[k] !== sep)) { if (record[k] === '"') inside = !inside; k++; }
      fields.push(record.slice(i, k));
    }
    if (k >= n) return fields;
    i = k + 1;
  }
}
// a text table: its records (row i + 1 is record i), split when the header is known
function readText(text, file) {
  return { kind: 'text', file, records: textRecords(text, file) };
}
// a file of readings in delimited text, as table_input reads it: its records, or the error of its decoding or records,
// raised when the table is read unless the text is a Sensititre SWIN export (swinOf); bytes: the file, or null for a
// pasted text (then text is the text as pasted)
function textSource(file, bytes, text) {
  const pasted = bytes === null, source = { kind: 'text', file, records: null, error: null, bytes, text: pasted ? text : null, pasted, swin: pasted || swinCandidate(file) };
  try { source.records = textRecords(pasted ? text : decodeText(bytes, file), file); } catch (e) { if (!(e instanceof PanelMICError)) throw e; source.error = e; }
  return source;
}

// ---------- the header row and the shape of the table ----------
function checkHeader(names, file, header) {
  const seen = new Map();
  for (const name of names) if (pyStrip(name)) { const k = pyKey(name); seen.set(k, (seen.get(k) || 0) + 1); }
  const repeated = [...seen].filter(([, c]) => c > 1).map(([k]) => k).sort(compareCodePoints);
  if (repeated.length) throw fail('header_repeats', { file, header, names: repeated.join(MESSAGES.list_separator) });
}
function checkedRow(names, values, number, file, header) {
  if (!values.some((v) => pyStrip(v))) return null;
  if (values.length !== names.length) throw fail('row_fields', { file, row: number, got: values.length, want: names.length, header });
  if (values.some((v, i) => pyStrip(v) && !pyStrip(names[i]))) throw fail('row_unnamed', { file, row: number, header });
  return values;
}
// a sheet row as wide as the header: missing cells at the end are empty; a value beyond the named columns is an error
function fitRow(values, width, number, file, header) {
  if (values.length > width) {
    if (values.slice(width).some((v) => pyStrip(v))) throw fail('row_unnamed', { file, row: number, header });
    return values.slice(0, width);
  }
  return values.concat(Array(width - values.length).fill(''));
}
// a record whose quotes do not fit its own separator cannot be the row of the names (table_input._candidate)
function headerCandidate(record, number, file) {
  try { return splitRecord(record, separatorOf(record), number, file); } catch (e) { if (e instanceof PanelMICError) return null; throw e; }
}
// table_input._table: the column names are in the first of the first HEADER_SEARCH_ROWS rows for which accept(fields)
// is true (row 1 when accept is null or no row is accepted); the rows above it are title rows. The result: names, the
// nonblank rows below them ({number, values}), header (its row number), title_rows, separator (text) or sheet (Excel).
function tableWithHeader(table, accept) {
  if (table.error) throw table.error;
  const file = table.file, excel = table.kind === 'xlsx', recs = table.records;
  const candidates = recs.slice(0, SHARED.HEADER_SEARCH_ROWS).map((r, k) => [k + 1, excel ? r.values : headerCandidate(r, k + 1, file)]);
  const found = candidates.find(([, values]) => accept && values !== null && accept(values));
  const header = found ? found[0] : 1;
  const out = { names: [], rows: [], header, titleRows: header - 1, separator: null, sheet: excel ? table.sheet : null, sheetNames: excel ? table.sheetNames : null, file };
  let names;
  if (excel) {
    names = recs.length ? recs[header - 1].values.map(pyStrip) : [];
    if (recs.length && recs[header - 1].flagged.length) throw fail('header_formula', { file, row: header });
  } else {
    out.separator = recs.length ? separatorOf(recs[header - 1]) : SHARED.SEPARATORS[SHARED.SEPARATORS.length - 1];
    names = recs.length ? splitRecord(recs[header - 1], out.separator, header, file) : [];
  }
  checkHeader(names, file, header);
  out.names = names;
  // the rows are read as the command line reads them, one after the other: a row that cannot be read ends the rows
  // with its error, raised by whoever reaches it, so that an earlier error of another kind comes first
  for (let k = header; k < recs.length; k++) {
    const number = k + 1;
    try {
      let values;
      if (excel) {
        const r = recs[k];
        for (const index of r.flagged) if (index >= names.length || !names[index]) throw fail('row_formula_unnamed', { file, row: number });
        if (r.uncached.length) throw fail('row_formula_uncached', { file, row: number, column: names[r.uncached[0]] });
        values = fitRow(r.values, names.length, number, file, header);
      } else values = splitRecord(recs[k], out.separator, number, file);
      const row = checkedRow(names, values, number, file, header);
      if (row !== null) out.rows.push({ number, values: row });
    } catch (e) {
      if (!(e instanceof PanelMICError)) throw e;
      out.rows.push({ number, error: e });
      break;
    }
  }
  return out;
}
const compareCodePoints = (x, y) => { const a = [...x], b = [...y]; for (let i = 0; i < Math.min(a.length, b.length); i++) { const d = a[i].codePointAt(0) - b[i].codePointAt(0); if (d) return d; } return a.length - b.length; };

// ---------- reading an .xlsx workbook (zip and XML with browser built-ins only) ----------
function xmlUnescape(s) {
  return s.replace(/&(#x[0-9a-fA-F]+|#[0-9]+|lt|gt|amp|quot|apos);/g, (all, t) => {
    if (t === 'lt') return '<'; if (t === 'gt') return '>'; if (t === 'amp') return '&'; if (t === 'quot') return '"'; if (t === 'apos') return "'";
    const code = t[1] === 'x' ? parseInt(t.slice(2), 16) : parseInt(t.slice(1), 10);
    return code >= 0 && code <= 0x10ffff ? String.fromCodePoint(code) : all;
  });
}
async function inflateRaw(bytes, file) {
  if (typeof DecompressionStream === 'undefined') throw fail('xlsx_needs_decompression', { file });
  const stream = new DecompressionStream('deflate-raw'), writer = stream.writable.getWriter(), reader = stream.readable.getReader();
  const writing = writer.write(bytes).then(() => writer.close());
  writing.catch(() => {});   // data that cannot be unpacked make the reader fail too, which the caller sees
  const chunks = [];
  let total = 0;
  for (;;) { const { done, value } = await reader.read(); if (done) break; chunks.push(value); total += value.length; }
  await writing;
  const out = new Uint8Array(total);
  let at = 0;
  for (const c of chunks) { out.set(c, at); at += c.length; }
  return out;
}
function zipDirectory(bytes, file) {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  let end = -1;
  for (let i = bytes.length - 22; i >= Math.max(0, bytes.length - 22 - 65535); i--) if (view.getUint32(i, true) === 0x06054b50) { end = i; break; }
  if (end < 0) throw fail('not_workbook', { file });
  const count = view.getUint16(end + 10, true), size = view.getUint32(end + 12, true), start = view.getUint32(end + 16, true);
  if (count === 0xffff || size === 0xffffffff || start === 0xffffffff) throw fail('zip64', { file });
  const files = new Map();
  let at = start;
  const decoder = new TextDecoder('utf-8');
  for (let k = 0; k < count; k++) {
    if (at + 46 > bytes.length || view.getUint32(at, true) !== 0x02014b50) throw fail('not_workbook', { file });
    const flags = view.getUint16(at + 8, true), method = view.getUint16(at + 10, true), crc = view.getUint32(at + 16, true), csize = view.getUint32(at + 20, true), usize = view.getUint32(at + 24, true);
    const nameLength = view.getUint16(at + 28, true), extraLength = view.getUint16(at + 30, true), commentLength = view.getUint16(at + 32, true), offset = view.getUint32(at + 42, true);
    const nameBytes = bytes.subarray(at + 46, at + 46 + nameLength), name = decoder.decode(nameBytes);
    files.set(name, { flags, method, crc, csize, usize, offset, nameBytes, data: null });
    at += 46 + nameLength + extraLength + commentLength;
  }
  return files;
}
// True when the deflate stream ends before the last byte of the data, so that bytes follow it. The last byte of a
// deflate stream holds at least the last bit of its last block, so without that byte a stream that fills the data
// cannot be unpacked, while one followed by other bytes still can. Chrome's DecompressionStream refuses data after the
// stream itself, Node's ignores them; with this check every engine gives the answer of the command line.
async function bytesAfterStream(raw, file) {
  if (raw.length === 0) return false;
  try { await inflateRaw(raw.subarray(0, raw.length - 1), file); } catch (e) { if (e instanceof PanelMICError) throw e; return false; }
  return true;
}
// Every part of the archive is unpacked and checked before the workbook is read, as table_input.workbook_sheets checks
// them: an encrypted part stops with password; a part whose local header does not match the directory, whose data
// cannot be unpacked completely, are followed by other bytes, or whose size or CRC-32 is not the one recorded stops
// with not_workbook (a damaged archive).
async function zipCheck(bytes, files, file) {
  for (const entry of files.values()) if (entry.flags & 1) throw fail('password', { file });
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  for (const entry of files.values()) {
    const local = entry.offset, nameLength = entry.nameBytes.length;
    if (local + 30 > bytes.length || view.getUint32(local, true) !== 0x04034b50 || view.getUint16(local + 26, true) !== nameLength
        || !entry.nameBytes.every((b, i) => bytes[local + 30 + i] === b)) throw fail('not_workbook', { file });
    const from = local + 30 + nameLength + view.getUint16(local + 28, true);
    if (from + entry.csize > bytes.length) throw fail('not_workbook', { file });
    const raw = bytes.subarray(from, from + entry.csize);
    let data;
    if (entry.method === 0) data = raw;
    else if (entry.method === 8) {
      try { data = await inflateRaw(raw, file); } catch (e) { if (e instanceof PanelMICError) throw e; throw fail('not_workbook', { file }); }
      if (await bytesAfterStream(raw, file)) throw fail('not_workbook', { file });
    } else throw fail('compression', { file });
    if (data.length !== entry.usize || crc32(data) !== entry.crc) throw fail('not_workbook', { file });
    entry.data = data;
  }
}
function zipFile(files, name) {
  const entry = files.get(name);
  return entry ? entry.data : null;
}
const XML_ATTRIBUTE = /([\w:.-]+)\s*=\s*(?:"([^"]*)"|'([^']*)')/g;
const XML_ATTRS = '((?:[^>"\']|"[^"]*"|\'[^\']*\')*?)';
function xmlAttributes(text) {
  const out = {};
  XML_ATTRIBUTE.lastIndex = 0;
  // attribute-value normalisation (XML 1.0, 3.3.3): a tab or line end written in the value is a space; one written as a
  // character reference stays
  for (let m; (m = XML_ATTRIBUTE.exec(text));) out[m[1]] = xmlUnescape((m[2] !== undefined ? m[2] : m[3]).replace(/[\t\n\r]/g, ' '));
  return out;
}
function xmlTexts(inner) {   // the text of every <t> element, without phonetic runs
  let out = '';
  const clean = inner.replace(/<(?:\w+:)?rPh\b[\s\S]*?<\/(?:\w+:)?rPh>/g, '');
  const re = new RegExp('<(?:\\w+:)?t\\b' + XML_ATTRS + '(?:/>|>([\\s\\S]*?)</(?:\\w+:)?t>)', 'g');
  for (let m; (m = re.exec(clean));) out += m[2] === undefined ? '' : xmlUnescape(m[2]);
  return out;
}
const BUILTIN_DATE_FORMATS = new Set([14, 15, 16, 17, 18, 19, 20, 21, 22, 45, 46, 47]);
// openpyxl: is_date_format and is_timedelta_format
function formatKind(code) {
  const first = code.split(';')[0];
  const stripped = first.replace(/".*?"|\[(?!hh?\]|mm?\]|ss?\])[^\]]*\]/g, '');
  if (!/(^|[^_\\])[dmhysDMHYS]/.test(stripped)) return 'number';
  return /\[hh?\](:mm(:ss(\.0*)?)?)?|\[mm?\](:ss(\.0*)?)?|\[ss?\](\.0*)?/i.test(first) ? 'duration' : 'date';
}
const pad = (v, k) => String(v).padStart(k, '0');
const clock = (ms) => pad(Math.floor(ms / 3600000), 2) + ':' + pad(Math.floor(ms / 60000) % 60, 2) + ':' + pad(Math.floor(ms / 1000) % 60, 2) + (ms % 1000 ? '.' + pad(ms % 1000, 3) + '000' : '');
// the text openpyxl gives for a number in a date, time or duration cell (str of datetime, time or timedelta)
function excelDate(value, kind, epoch1904) {
  if (kind === 'duration') {
    let micro = pyRound(value * 86400e6);
    if (micro % 1000) micro = pyRound(micro / 1000) * 1000;
    // str(datetime.timedelta): the days may be negative, the time of day never is ("-1 day, 23:58:30")
    const days = Math.floor(micro / 86400e6), rest = micro - days * 86400e6;
    const sec = Math.floor(rest / 1e6), us = rest % 1e6;
    const body = Math.floor(sec / 3600) + ':' + pad(Math.floor(sec / 60) % 60, 2) + ':' + pad(sec % 60, 2) + (us ? '.' + pad(us, 6) : '');
    return (days ? days + (Math.abs(days) === 1 ? ' day, ' : ' days, ') : '') + body;
  }
  const day = Math.floor(value), ms = pyRound((value - day) * 86400 * 1000);
  const dayShift = Math.floor(ms / 86400000), msOfDay = ms - dayShift * 86400000;
  if (value >= 0 && value < 1 && dayShift === 0) return clock(msOfDay);
  const base = epoch1904 ? Date.UTC(1904, 0, 1) : Date.UTC(1899, 11, 30);
  const days = day + dayShift + (value > 0 && value < 60 && !epoch1904 ? 1 : 0);
  const when = new Date(base + days * 86400000);
  const year = when.getUTCFullYear();
  if (!(year >= 1 && year <= 9999)) return '#VALUE!';
  return pad(year, 4) + '-' + pad(when.getUTCMonth() + 1, 2) + '-' + pad(when.getUTCDate(), 2) + ' ' + clock(msOfDay);
}
function columnIndex(ref) {
  const letters = /^[A-Za-z]+/.exec(ref);
  if (!letters) return null;
  let c = 0;
  for (const ch of letters[0].toUpperCase()) c = c * 26 + ch.charCodeAt(0) - 64;
  return c;
}
// The sheets of a workbook and the records of one of them (every row from row 1, as the sheet numbers it). The stored
// size of the sheet (<dimension>) is ignored: every cell of sheetData is read.
async function readXlsx(arrayBuffer, sheetName, file) {
  const bytes = arrayBuffer instanceof Uint8Array ? arrayBuffer : new Uint8Array(arrayBuffer);
  const decoder = new TextDecoder('utf-8');
  const files = zipDirectory(bytes, file);
  await zipCheck(bytes, files, file);
  // XML end-of-line handling (XML 1.0, 2.11), as every XML parser does before reading: CRLF and a lone CR become LF; a CR
  // written as &#13; stays a CR
  const read = async (name) => { const raw = zipFile(files, name); return raw === null ? null : decoder.decode(raw).replace(/^﻿/, '').replace(/\r\n?/g, '\n'); };
  const workbook = await read('xl/workbook.xml');
  if (workbook === null) throw fail('not_workbook', { file });
  const rels = (await read('xl/_rels/workbook.xml.rels')) || '';
  const targets = new Map();
  for (const m of rels.matchAll(new RegExp('<(?:\\w+:)?Relationship\\b' + XML_ATTRS + '/?>', 'g'))) {
    const a = xmlAttributes(m[1]);
    if (a.Id !== undefined && /\/worksheet$/.test(a.Type || '')) targets.set(a.Id, a.Target.startsWith('/') ? a.Target.slice(1) : 'xl/' + a.Target);
  }
  const sheets = [];
  for (const m of workbook.matchAll(new RegExp('<(?:\\w+:)?sheet\\b' + XML_ATTRS + '/?>', 'g'))) {
    const a = xmlAttributes(m[1]), id = a['r:id'] || a.id;
    if (a.name !== undefined && targets.has(id)) sheets.push({ name: a.name, path: targets.get(id) });
  }
  const sheetNames = sheets.map((s) => s.name);
  if (!sheets.length) throw fail('no_worksheet', { file });
  if (sheetName !== undefined && sheetName !== null && !sheetNames.includes(sheetName))
    throw fail('sheet_unknown', { file, sheet: sheetName, sheets: sheetNames.join(MESSAGES.list_separator) });
  const chosen = sheetName !== undefined && sheetName !== null ? sheets[sheetNames.indexOf(sheetName)] : sheets[0];
  const epoch1904 = /<(?:\w+:)?workbookPr\b[^>]*\bdate1904\s*=\s*["'](?:1|true)["']/i.test(workbook);
  const strings = [];
  const sst = await read('xl/sharedStrings.xml');
  if (sst !== null) for (const m of sst.matchAll(/<(?:\w+:)?si\b(?:[^>"']|"[^"]*"|'[^']*')*?(?:\/>|>([\s\S]*?)<\/(?:\w+:)?si>)/g)) strings.push(m[1] === undefined ? '' : xmlTexts(m[1]).replace(/x005F_/g, ''));
  const formats = new Map(), styleKinds = [];
  const styles = await read('xl/styles.xml');
  if (styles !== null) {
    for (const m of styles.matchAll(new RegExp('<(?:\\w+:)?numFmt\\b' + XML_ATTRS + '/?>', 'g'))) { const a = xmlAttributes(m[1]); if (a.numFmtId !== undefined) formats.set(Number(a.numFmtId), a.formatCode || ''); }
    const xfs = /<(?:\w+:)?cellXfs\b[^>]*>([\s\S]*?)<\/(?:\w+:)?cellXfs>/.exec(styles);
    if (xfs) for (const m of xfs[1].matchAll(new RegExp('<(?:\\w+:)?xf\\b' + XML_ATTRS + '(?:/>|>)', 'g'))) {
      const id = Number(xmlAttributes(m[1]).numFmtId || 0);
      styleKinds.push(formats.has(id) ? formatKind(formats.get(id)) : id === 46 ? 'duration' : BUILTIN_DATE_FORMATS.has(id) ? 'date' : 'number');
    }
  }
  const xml = await read(chosen.path);
  if (xml === null) throw fail('sheet_damaged', { file, sheet: chosen.name });
  const grid = new Map();   // row number -> cells {value, formula}
  let lastRow = 0, rowCounter = 0, width = 0;
  const rowRe = new RegExp('<(?:\\w+:)?row\\b' + XML_ATTRS + '(?:/>|>([\\s\\S]*?)</(?:\\w+:)?row>)', 'g');
  const cellRe = new RegExp('<(?:\\w+:)?c\\b' + XML_ATTRS + '(?:/>|>([\\s\\S]*?)</(?:\\w+:)?c>)', 'g');
  for (const rm of xml.matchAll(rowRe)) {
    const ra = xmlAttributes(rm[1]);
    rowCounter = ra.r ? Number(ra.r) : rowCounter + 1;
    const cells = [];
    let colCounter = 0;
    if (rm[2] !== undefined) for (const cm of rm[2].matchAll(cellRe)) {
      const a = xmlAttributes(cm[1]), inner = cm[2] === undefined ? '' : cm[2];
      const col = a.r ? columnIndex(a.r) : colCounter + 1;
      colCounter = col;
      const type = a.t || 'n', formula = new RegExp('<(?:\\w+:)?f\\b').test(inner);
      const vm = new RegExp('<(?:\\w+:)?v\\b' + XML_ATTRS + '(?:/>|>([\\s\\S]*?)</(?:\\w+:)?v>)').exec(inner);
      let raw = vm && vm[2] !== undefined ? xmlUnescape(vm[2]) : null;
      if (raw === '') raw = null;
      let value = null;
      if (type === 'inlineStr') {
        const is = new RegExp('<(?:\\w+:)?is\\b' + XML_ATTRS + '(?:/>|>([\\s\\S]*?)</(?:\\w+:)?is>)').exec(inner);
        if (is) value = is[2] === undefined ? '' : xmlTexts(is[2]);
      } else if (raw !== null) {
        if (type === 'n') {
          const kind = styleKinds[Number(a.s || 0)] || 'number';
          const number = /[.eE]/.test(raw) ? Number(raw) : null;
          if (kind !== 'number') value = excelDate(number !== null ? number : Number(raw), kind, epoch1904);
          else value = number !== null ? fmtG(number, 15) : (/^[-+]?\d+$/.test(raw) ? BigInt(raw.replace(/^\+/, '')).toString() : raw);
        } else if (type === 's') value = strings[Number(raw)] === undefined ? '' : strings[Number(raw)];
        else if (type === 'b') value = Number(raw) ? 'True' : 'False';
        else if (type === 'd') value = raw.replace('T', ' ').replace(/Z$/, '');
        else value = raw;
      }
      cells[col - 1] = { value, formula };
      if (col > width) width = col;
    }
    grid.set(rowCounter, cells);
    if (rowCounter > lastRow) lastRow = rowCounter;
  }
  // every row from row 1 (openpyxl after reset_dimensions: a row is as long as its last cell, an empty row is empty)
  const records = [];
  for (let number = 1; number <= lastRow; number++) {
    const cells = grid.get(number) || [], length = cells.length;
    const values = Array.from({ length }, (_, k) => (cells[k] && cells[k].value !== null ? cells[k].value : ''));
    const flagged = [], uncached = [];
    for (let k = 0; k < length; k++) if (cells[k] && cells[k].formula) { flagged.push(k); if (cells[k].value === null) uncached.push(k); }
    records.push({ number, values, flagged, uncached });
  }
  return { kind: 'xlsx', file, records, sheetNames, sheet: chosen.name };
}

// ---------- readings (table_input.py) ----------
const MINIMUM_CONCENTRATION = SHARED.CONCENTRATION_LIMITS[0], MAXIMUM_CONCENTRATION = SHARED.CONCENTRATION_LIMITS[1], LOG2_TOLERANCE = SHARED.LOG2_TOLERANCE;
const READING = pattern('reading'), AMBIGUOUS = pattern('ambiguous'), UNIT = pattern('unit'), DATE_LIKE = pattern('iso_datetime'), LOST_SIGN = pattern('lost_sign');
const OPERATOR = SHARED.OPERATORS;
const MISSING_TOKENS = new Set(SHARED.MISSING_TOKENS);
const PRINTED_ALIASES = new Map(SHARED.PRINTED_ALIASES);
const MIC_UNITS = new Set(SHARED.UNITS);
const MIC_UNIT_COLUMNS = SHARED.UNIT_COLUMN_NAMES;
const RESERVED_COLUMNS = new Set(SHARED.RESERVED_COLUMNS);
const COLUMN_ALIASES = SHARED.COLUMN_ALIASES;
const DEFAULT_PERCENTILES = SHARED.DEFAULT_PERCENTILES;
const EXCEL_ERRORS = new Set(SHARED.EXCEL_ERRORS), INTERPRETATION_TOKENS = new Set(SHARED.INTERPRETATION_TOKENS);
const unitStripped = (text) => pyStrip(text).replace(UNIT, '');
function normaliseReading(text) {
  text = unitStripped(text);
  return text.includes(',') && !text.includes('.') ? text.replace(/,/g, '.') : text;
}
// shared.token_key (SHARED.TOKEN_RULE): stripped, each run of white space inside as one space, lower case
const tokenKey = (text) => pyStrip(text).replace(RE_WS_RUN, ' ').toLowerCase();
const isMissing = (text) => text === null || text === undefined || MISSING_TOKENS.has(tokenKey(text));
// [operator, concentration, second component or null], or null
function parseReading(text) {
  if (AMBIGUOUS.test(unitStripped(text))) return null;
  const m = READING.exec(normaliseReading(text));
  if (!m) return null;
  const value = Number(m[2]);
  if (!Number.isFinite(value) || !(MINIMUM_CONCENTRATION <= value && value <= MAXIMUM_CONCENTRATION)) return null;
  const second = m[3] === undefined ? null : Number(m[3]);
  if (second !== null && !(second > 0)) return null;
  return [OPERATOR[m[1] === undefined ? '' : m[1]], value, second];
}
// why a reading cannot be read: 'excel_error', 'interpretation', 'ambiguous', 'date', 'lost_sign', 'range', 'second' or
// 'text' (lab_table._why_unparseable)
function whyUnreadable(text) {
  const key = tokenKey(text);
  if (EXCEL_ERRORS.has(key)) return 'excel_error';
  if (INTERPRETATION_TOKENS.has(key)) return 'interpretation';
  if (AMBIGUOUS.test(unitStripped(text))) return 'ambiguous';
  if (DATE_LIKE.test(pyStrip(text))) return 'date';
  if (LOST_SIGN.test(pyStrip(text))) return 'lost_sign';
  const m = READING.exec(normaliseReading(text));
  if (!m) return 'text';
  const value = Number(m[2]);
  if (!Number.isFinite(value) || !(MINIMUM_CONCENTRATION <= value && value <= MAXIMUM_CONCENTRATION)) return 'range';
  return 'second';
}
const isClose = (a, b) => Math.abs(a - b) <= 1e-9 * Math.max(Math.abs(a), Math.abs(b));
const onStandardGrid = (value) => isClose(value, 2 ** pyRound(Math.log2(value))) || PRINTED_ALIASES.has(value);
function sameConcentration(value, concentration) {
  if (isClose(value, concentration)) return true;
  return onStandardGrid(value) && onStandardGrid(concentration) && pyRound(Math.log2(value)) === pyRound(Math.log2(concentration));
}
function consistentPartner(pairs) {
  if (pairs.length < 2) return true;
  const spread = (values) => Math.max(...values) / Math.min(...values);
  return [pairs.map(([, s]) => s), pairs.map(([f, s]) => s / f)].some((values) => spread(values) <= Math.pow(2, LOG2_TOLERANCE));
}
// a declared panel: concentrations in range, strictly increasing and far enough apart
function declaredSeries(values) {
  if (!Array.isArray(values) || !values.length || values.some((v) => typeof v !== 'number' || !Number.isFinite(v) || !(MINIMUM_CONCENTRATION <= v && v <= MAXIMUM_CONCENTRATION))) return null;
  for (let i = 1; i < values.length; i++) if (Math.log2(values[i] / values[i - 1]) <= 2 * LOG2_TOLERANCE) return null;
  return values.slice();
}
// models.grid: the checks of a declared list of concentrations, with the same messages
function validateGrid(values) {
  if (!Array.isArray(values)) throw new PanelMICError(message('grid_sequence'));
  for (const v of values) {
    if (typeof v !== 'number' || !Number.isFinite(v)) throw fail('value_real', { name: 'concentration' });
    if (v <= 0) throw fail('value_below', { name: 'concentration' });
  }
  if (!values.length || values.some((v, i) => i > 0 && values[i - 1] >= v)) throw fail('grid_order', {});
  return values;
}
// ---------- a JSON panel file, read as the command line reads it (cli._json_file: request.read_json) ----------
// UTF-8 with or without a byte order mark, line ends as Python reads text (CRLF and CR become LF), the grammar of
// Python's json module with its messages and their places (line and column in characters), and a key given twice in
// one object or NaN, Infinity or -Infinity refused with the words of the package. JSON_READER holds those words, taken
// from json and from the package when the page is built.
const JSON_READER = __JSON_READER__;
class JsonProblem { constructor(key, pos, text) { this.key = key; this.pos = pos; this.text = text; } }
function parseJson(text) {
  const n = text.length, NUMBER = /-?(?:0|[1-9]\d*)(\.\d+)?([eE][-+]?\d+)?/y;
  const ESCAPES = new Map([['"', '"'], ['\\', '\\'], ['/', '/'], ['b', '\b'], ['f', '\f'], ['n', '\n'], ['r', '\r'], ['t', '\t']]);
  const space = (i) => { while (i < n && ' \t\n\r'.includes(text[i])) i++; return i; };
  const fault = (key, pos) => new JsonProblem(key, pos, null);
  function string(begin) {   // begin: the opening quote; returns [text, the place after the closing quote]
    let out = '', i = begin + 1;
    for (;;) {
      let j = i;
      while (j < n && text[j] !== '"' && text[j] !== '\\') { if (text.charCodeAt(j) <= 0x1f) throw fault('control', j); j++; }
      out += text.slice(i, j);
      if (j >= n || (text[j] === '\\' && j + 1 >= n)) throw fault('unterminated', begin);
      if (text[j] === '"') return [out, j + 1];
      const c = text[j + 1];
      if (c === 'u') {
        const hex = text.slice(j + 2, j + 6);
        if (j + 6 >= n || !/^[0-9a-fA-F]{4}$/.test(hex)) throw fault('unicode', j + 1);
        out += String.fromCharCode(parseInt(hex, 16));
        i = j + 6;
      } else if (ESCAPES.has(c)) { out += ESCAPES.get(c); i = j + 2; }
      else throw fault('escape', j);
    }
  }
  function value(i) {         // returns [value, the place after it]
    if (i >= n) throw fault('value', i);
    const c = text[i];
    if (c === '"') return string(i);
    if (c === '{') return object(i + 1);
    if (c === '[') return array(i + 1);
    for (const [word, v] of [['null', null], ['true', true], ['false', false]]) if (text.startsWith(word, i)) return [v, i + word.length];
    for (const word of ['NaN', 'Infinity', '-Infinity']) if (text.startsWith(word, i)) throw new JsonProblem(null, null, JSON_READER.constant[word]);
    NUMBER.lastIndex = i;
    const m = NUMBER.exec(text);
    if (!m) throw fault('value', i);
    return [Number(m[0]), i + m[0].length];
  }
  // the members of an object or an array: item(i) reads one and returns the place after it
  function members(i, close, item, trailing) {
    i = space(i);
    if (text[i] === close) return i + 1;
    for (;;) {
      i = space(item(i));
      if (text[i] === close) return i + 1;
      if (text[i] !== ',') throw fault('comma', i);
      const comma = i;
      i = space(i + 1);
      if (text[i] === close && JSON_READER[trailing] !== null) throw fault(trailing, comma);
    }
  }
  function object(i) {
    const pairs = [];
    const end = members(i, '}', (k) => {
      if (text[k] !== '"') throw fault('name', k);
      const [key, after] = string(k);
      k = space(after);
      if (text[k] !== ':') throw fault('colon', k);
      const [v, next] = value(space(k + 1));
      pairs.push([key, v]);
      return next;
    }, 'comma_object');
    // the pairs as the hook of the command line takes them when the object closes: a key given twice is refused
    const out = {}, seen = new Set();
    for (const [key, v] of pairs) {
      if (seen.has(key)) throw new JsonProblem(null, null, fill(JSON_READER.duplicate, { key }));
      seen.add(key);
      Object.defineProperty(out, key, { value: v, enumerable: true, writable: true, configurable: true });
    }
    return [out, end];
  }
  function array(i) {
    const out = [];
    const end = members(i, ']', (k) => { const [v, next] = value(k); out.push(v); return next; }, 'comma_array');
    return [out, end];
  }
  if (text.startsWith('﻿')) throw fault('bom', 0);
  const [v, end] = value(space(0));
  const rest = space(end);
  if (rest !== n) throw fault('extra', rest);
  return v;
}
// the panel declaration of a JSON file (bytes), or the message of the command line for it
function readJsonFile(bytes, file) {
  let text;
  try { text = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(bytes); } catch (e) { throw fail('not_utf8', { file }); }
  text = (text.charCodeAt(0) === 0xfeff ? text.slice(1) : text).replace(/\r\n?/g, '\n');
  try { return parseJson(text); } catch (e) {
    if (!(e instanceof JsonProblem)) throw e;
    if (e.text !== null) throw new PanelMICError(fill(SHARED.CLI_MESSAGES['request.conflict'], { file, message: e.text }));
    const before = Array.from(text.slice(0, e.pos)), last = before.lastIndexOf('\n');
    throw fail('file_json', { file, message: JSON_READER[e.key], line: before.filter((c) => c === '\n').length + 1, column: before.length - last });
  }
}
function normalisePanels(panels) {
  if (panels === null || panels === undefined || typeof panels !== 'object' || Array.isArray(panels) || !Object.values(panels).every((v) => v !== null && typeof v === 'object' && !Array.isArray(v)))
    throw fail('panels_shape', {});
  const out = new Map();
  for (const [panel, drugs] of Object.entries(panels)) {
    if (!out.has(pyKey(panel))) out.set(pyKey(panel), new Map());
    const entry = out.get(pyKey(panel));
    for (const [drug, values] of Object.entries(drugs)) {
      if (entry.has(pyKey(drug))) throw fail('panels_twice', { panel, drug });
      entry.set(pyKey(drug), values);
    }
  }
  return out;
}

// ---------- the columns of a table ----------
// A column name for comparison: stripped, case-folded, underscores and runs of spaces as one space.
const pySplit = (s) => String(s).split(RE_WS_RUN).filter((w) => w !== '');
const normaliseName = (name) => casefold(pySplit(String(name).replace(/_/g, ' ')).join(' '));
// a header by the rule of MIC headers: case-folded, _ ( ) [ ] as spaces, spaces collapsed, one unit token at the end removed
function normaliseMicHeader(name) {
  let text = casefold(name);
  for (const c of SHARED.MIC_HEADER_CHARS) text = text.split(c).join(' ');
  text = pySplit(text).join(' ');
  for (const token of SHARED.UNIT_TOKENS) if (text.endsWith(' ' + token)) return pyStrip(text.slice(0, text.length - token.length));
  return text;
}
const REQUIRED = (wide) => (wide ? ['species'] : ['species', 'drug', 'mic']);
// for each role, the columns that can take it: the column named for it explicitly, else the columns whose names are its
// aliases, leaving out the columns named by ignore and those given to another role (table_input._candidates)
function candidates(names, wide, columns, ignore) {
  const named = names.filter((n) => pyStrip(n));
  const lower = new Map(named.map((n) => [pyLower(n), n]));
  const out = {}, taken = new Set();
  for (const [role, header] of Object.entries(columns)) {
    const found = lower.get(pyLower(header));
    out[role] = found !== undefined ? [found] : [];
    for (const f of out[role]) taken.add(f);
  }
  const skip = new Set(ignore.map(pyLower));
  const free = named.filter((n) => !skip.has(pyLower(n)) && !taken.has(n));
  for (const role of ['species', 'drug', 'panel'])
    if (!(role in columns)) out[role] = COLUMN_ALIASES[role].flatMap((alias) => free.filter((n) => pyLower(n) === alias));
  if (!('mic' in columns) && !wide) {
    const exact = free.filter((n) => pyLower(n) === 'mic');
    out.mic = exact.length ? exact : free.filter((n) => SHARED.MIC_HEADERS.includes(normaliseMicHeader(n)));
  }
  return out;
}
// whether the fields of a row name every required role: the test of the row of column names
const accepts = (wide, columns, ignore) => (fields) => { const found = candidates(fields.map(pyStrip), wide, columns, ignore); return REQUIRED(wide).every((role) => found[role] && found[role].length); };
// shared.shell_quote: a value as it is written on a command line, so that the program receives it unchanged: as it is
// when it is not empty and every character is in SHELL_SAFE; in single quotes (' written '\'') when it holds a character
// of SHELL_SINGLE or two backslashes in a row; else in double quotes, a double quote written \" and a backslash doubled
// when it stands before a double quote or at the end
function shellQuote(value) {
  const text = textOf(value);
  if (text && [...text].every((c) => SHARED.SHELL_SAFE.includes(c))) return text;
  if ([...text].some((c) => SHARED.SHELL_SINGLE.includes(c)) || text.includes('\\\\')) return "'" + text.split("'").join("'\\''") + "'";
  return '"' + text.replace(/"|\\(?="|$)/g, (c) => '\\' + c) + '"';
}
// shared.shell_option: "--option value", or "--option=value" when the value starts with -
const shellOption = (option, value) => { const text = textOf(value); return option + (text.startsWith('-') ? '=' : ' ') + shellQuote(text); };
// the names of the options of the command line, as the "To reproduce" templates of the report hold them
const OPTION = Object.fromEntries(['panels', 'panel_name', 'column', 'mic_column', 'ignore', 'drug_column', 'isolate_column', 'by', 'sheet']
  .map((key) => [key, SHARED.REPORT_TEMPLATES['reproduce.' + key]]));
const ROLE_WORDS = Object.fromEntries(SHARED.ROLES.map((role) => [role, SHARED.REPORT_TEMPLATES['role.' + role]]));
// columns that look like the readings of one drug: in the first rows, at least READING_COLUMN_SHARE of the nonempty
// cells are readings (after the unit is removed), and at least one cell is nonempty
function readingColumns(names, rows, skip) {
  const out = [];
  for (const name of names) {
    if (!pyStrip(name) || skip.has(name)) continue;
    const cells = rows.map((row) => (name in row ? row[name] : ''));
    const filled = cells.filter((c) => !isMissing(c)), read = filled.filter((c) => READING.test(normaliseReading(c)));
    if (filled.length && read.length >= SHARED.READING_COLUMN_SHARE * filled.length) out.push(name);
  }
  return out;
}
function listedMore(names, limit) {
  if (names.length > limit) return message('more', { list: listed(names.slice(0, limit)), k: names.length - limit });
  if (names.length > 1) return listed(names.slice(0, -1)) + MESSAGES.and + names[names.length - 1];
  return names.join('');
}
const columnsFound = (names) => listed(names.filter((n) => pyStrip(n))) || MESSAGES.none;
// the column of each role, or the error that names what is missing, unknown or named twice (table_input._resolve_columns)
function resolveColumns(fieldnames, micColumn, wide, columns, ignore, file, rows, skip) {
  columns = Object.assign({}, columns || {});
  ignore = (ignore || []).slice();
  const options = {};
  for (const role of Object.keys(columns)) options[role] = OPTION.column;
  if (micColumn !== null && micColumn !== undefined) { columns.mic = micColumn; options.mic = OPTION.mic_column; }
  const named = fieldnames.filter((n) => pyStrip(n)), foundText = columnsFound(fieldnames), lower = new Set(named.map(pyLower));
  for (const [role, header] of Object.entries(columns))
    if (!lower.has(pyLower(header))) throw fail('column_unknown', { option: options[role], name: shellQuote(options[role] === OPTION.mic_column ? header : role + '=' + header), file, found: foundText });
  for (const name of ignore) if (!lower.has(pyLower(name))) throw fail('column_unknown', { option: OPTION.ignore, name: shellQuote(name), file, found: foundText });
  const found = candidates(fieldnames, wide, columns, ignore), resolved = {};
  for (const role of ['species', 'drug', 'mic', 'panel']) {
    const present = found[role] || [];
    if (present.length > 1) throw fail('alias_clash', { file, names: listed(present), field: ROLE_WORDS[role], option: role === 'mic' ? OPTION.mic_column + ' NAME' : OPTION.column + ' ' + role + '=NAME' });
    if (present.length) resolved[role] = present[0];
  }
  const missing = REQUIRED(wide).filter((role) => !(role in resolved));
  if (!missing.length) return resolved;
  if (wide) throw fail('column_required.wide', { file, found: foundText });
  if (missing.includes('mic')) {
    const taken = new Set([...Object.values(resolved), ...(skip || []), ...ignore]);
    const looks = readingColumns(fieldnames, rows || [], taken);
    if (looks.length > 1) throw fail('column_mic_wide', { file, columns: listedMore(looks, SHARED.HINT_COLUMNS), drug_options: looks.map((n) => ' ' + shellOption(OPTION.drug_column, n)).join('') });
    if (missing.length === 1) {
      if (looks.length) throw fail('column_mic_one', { file, found: foundText, column: looks[0], option: shellOption(OPTION.mic_column, looks[0]) });
      throw fail('column_mic_none', { file, found: foundText, names: listed(SHARED.MIC_HEADERS) });
    }
  }
  if (missing.length === REQUIRED(wide).length) throw fail('column_none', { file, rows: SHARED.HEADER_SEARCH_ROWS, found: foundText });
  const accepted = { species: COLUMN_ALIASES.species, drug: COLUMN_ALIASES.drug, mic: SHARED.MIC_HEADERS };
  throw fail('column_required', { file, fields: listedMore(missing.map((m) => ROLE_WORDS[m]), missing.length), found: foundText,
    names: missing.map((m) => ROLE_WORDS[m] + ': ' + listed(accepted[m])).join(MESSAGES.parts_separator) });
}

// ---------- the readings of each group (table_input.read_long_table) ----------
// source: a table of readText or readXlsx (its header is found here). o: wide, unitColumn, drugColumns, groupBy,
// micColumn, columns ({role: header}), ignoreColumns, panelName. info receives what the reader found.
function readCells(source, o, info) {
  const { wide = false, drugColumns = null, groupBy = null } = o;
  const panelName = o.panelName === undefined ? null : o.panelName;
  const unitColumn = o.unitColumn === undefined ? null : o.unitColumn, file = source.file;
  info = info || {};
  const cells = new Map(), seenUnits = new Map();
  const columns = Object.assign({}, o.columns || {});
  for (const role of Object.keys(columns)) if (!SHARED.ROLES.includes(role)) throw fail('column_role_unknown', { text: role + '=' + columns[role] });
  let micColumn = o.micColumn === undefined ? null : o.micColumn;
  if (micColumn !== null && 'mic' in columns && pyLower(columns.mic) !== pyLower(micColumn)) throw fail('column_role_twice', { role: 'mic' });
  if (micColumn === null && 'mic' in columns) micColumn = columns.mic;
  delete columns.mic;
  const ignore = (o.ignoreColumns || []).slice();
  if (wide && micColumn !== null) throw fail('mic_column_wide', {});
  const explicit = Object.assign({}, columns, micColumn !== null ? { mic: micColumn } : {});
  const accept = accepts(wide, explicit, ignore), exp = swinOf(source, accept);
  if (exp !== null) {
    swinOptions(o, file);
    return swinRead(exp, file, panelName, info);
  }
  const table = tableWithHeader(source, accept);
  Object.assign(info, { header: table.header, title_rows: table.titleRows, separator: table.separator, sheet: table.sheet, rows: table.rows.filter((r) => !r.error).length });
  const fieldnames = table.names, named = fieldnames.filter((f) => pyStrip(f));
  const byLower = new Map(named.map((f) => [pyLower(f), f]));
  const strataKeys = [];
  for (const name of groupBy || []) {
    if (!byLower.has(pyLower(name))) throw fail('column_unknown', { option: OPTION.by, name: shellQuote(name), file, found: columnsFound(fieldnames) });
    if (RESERVED_COLUMNS.has(pyLower(name))) throw fail('group_reserved', { column: shellQuote(name) });
    strataKeys.push(byLower.get(pyLower(name)));
  }
  let unitKey = null;
  if (unitColumn !== null) {
    unitKey = byLower.has(pyLower(unitColumn)) ? byLower.get(pyLower(unitColumn)) : null;
    if (unitKey === null) throw fail('column_unknown', { option: OPTION.isolate_column, name: shellQuote(unitColumn), file, found: columnsFound(fieldnames) });
  }
  const index = new Map(); fieldnames.forEach((n, i) => { if (pyStrip(n)) index.set(n, i); });
  const asDict = (row) => { const d = {}; index.forEach((i, n) => { d[n] = row.values[i]; }); return d; };
  let resolved;
  try { resolved = resolveColumns(fieldnames, micColumn, wide, columns, ignore, file); } catch (e) {
    if (!(e instanceof PanelMICError) || wide || micColumn !== null || !fieldnames.length) throw e;
    // the first rows for the hint: those before a row that cannot be read (its error is not the message to give here:
    // the missing columns are, as the command line gives them)
    const head = [];
    for (const row of table.rows.slice(0, SHARED.READING_COLUMN_ROWS)) { if (row.error) break; head.push(row); }
    resolved = resolveColumns(fieldnames, micColumn, wide, columns, ignore, file, head.map(asDict), new Set([unitKey, ...strataKeys]));
  }
  if (panelName !== null && 'panel' in resolved) throw fail('panel_name_with_column', { name: shellQuote(panelName), file, column: resolved.panel });
  let drugList = [];
  if (wide) {
    if (drugColumns && drugColumns.length) {
      const absent = drugColumns.filter((d) => !byLower.has(pyLower(d)));
      if (absent.length) throw fail('column_unknown', { option: OPTION.drug_column, name: shellQuote(absent[0]), file, found: columnsFound(fieldnames) });
      drugList = drugColumns.map((d) => byLower.get(pyLower(d)));
    } else {
      const skip = new Set([resolved.species, resolved.panel, unitKey, ...strataKeys]);
      drugList = named.filter((f) => !skip.has(f));
    }
    if (!drugList.length) throw fail('no_drug_columns', { file });
  }
  const unitKeys = MIC_UNIT_COLUMNS.filter((k) => byLower.has(k) && byLower.get(k) !== unitKey).map((k) => byLower.get(k));
  const used = new Set([...Object.values(resolved), ...strataKeys, ...unitKeys, ...drugList, unitKey]);
  Object.assign(info, { columns: Object.assign({}, resolved), unused: named.filter((f) => !used.has(f)), unit_column: unitKey, drug_columns: drugList.slice(), by: strataKeys.slice(), panel_name: panelName, wide });
  // without an isolate column, the columns not used are watched for one that may name the isolates
  const watched = unitKey ? [] : info.unused.slice(), valuesSeen = new Map(), filled = new Map(), repeated = new Map(), firstRepeat = new Map();
  for (const raw of table.rows) {
    if (raw.error) throw raw.error;
    const number = raw.number, get = (name) => (name === null || name === undefined || !index.has(name) ? undefined : raw.values[index.get(name)]);
    for (const name of unitKeys) {
      const u = pyLower(get(name) || '').replace(/µ/g, 'u').replace(/μ/g, 'u').replace(/ /g, '');
      if (!MIC_UNITS.has(u)) throw fail('unit_unsupported', { file, row: number, column: name });
    }
    const species = pyStrip(get(resolved.species) || '');
    const panel = 'panel' in resolved ? pyStrip(get(resolved.panel) || '') : panelName !== null ? pyStrip(panelName) : '';
    const unit = unitKey ? pyStrip(get(unitKey) || '') : null;
    const strata = strataKeys.map((k) => pyStrip(get(k) || ''));
    const pairs = wide ? drugList.map((d) => [pyStrip(d), get(d), d, d]) : [[pyStrip(get(resolved.drug) || ''), get(resolved.mic), resolved.mic, resolved.drug]];
    for (const [drug, value, readingColumn, drugHeader] of pairs) {
      const key = JSON.stringify([species, drug, panel, ...strata]);
      let cell = cells.get(key);
      if (!cell) {
        cell = { species, drug, panel, strata, readings: [], readingRows: [], readingColumns: [], rows: [], missing: 0, problems: new Map(), duplicatesRemoved: 0, records: [], notes: [] };
        cells.set(key, cell);
      }
      cell.rows.push(number);
      for (const name of watched) {
        const text = pyStrip(get(name) || '');
        if (!text) continue;
        filled.set(name, (filled.get(name) || 0) + 1);
        const seenKey = JSON.stringify([name, key, text]);
        if (!valuesSeen.has(seenKey)) valuesSeen.set(seenKey, []);
        const rowsOf = valuesSeen.get(seenKey);
        if (rowsOf.length) {
          repeated.set(name, (repeated.get(name) || 0) + 1);
          if (!firstRepeat.has(name)) firstRepeat.set(name, [key, text]);
        }
        rowsOf.push(number);
      }
      let empty = [[resolved.species, species], [drugHeader, drug]].filter(([, v]) => !v).map(([c]) => c);
      if (empty.length) cell.records.push(problemRecord(number, empty.join(', '), null, 'MISSING_SPECIES_OR_DRUG', missingSpeciesOrDrug(number, empty)));
      empty = strataKeys.filter((k, i) => !strata[i]);
      if (empty.length) cell.records.push(problemRecord(number, empty.join(', '), null, 'MISSING_STRATUM', missingStratum(number, empty)));
      const missing = isMissing(value);
      if (unit !== null) {
        if (unit === '') {
          cell.problems.set('MISSING_UNIT', (cell.problems.get('MISSING_UNIT') || 0) + 1);
          cell.records.push(problemRecord(number, unitKey, null, 'MISSING_UNIT', missingUnit(number, unitKey)));
          continue;
        }
        const seen = JSON.stringify([unit, species, drug, panel, ...strata]);
        if (seenUnits.has(seen)) {
          const [firstRow, firstMissing] = seenUnits.get(seen), reading = missing ? null : pyStrip(value);
          cell.duplicatesRemoved++;
          cell.notes.push(note(firstMissing && reading !== null ? 'empty_first' : 'duplicate', number, unit, firstRow, firstMissing, reading));
          continue;
        }
        seenUnits.set(seen, [number, missing]);
      }
      if (missing) { cell.missing++; cell.notes.push(note('missing', number, unit, null, false, null)); }
      else { cell.readings.push(pyStrip(value)); cell.readingRows.push(number); cell.readingColumns.push(readingColumn); }
    }
  }
  info.isolate_hints = isolateHints(watched, filled, repeated, firstRepeat, valuesSeen, [...cells.keys()]);
  return cells;
}
// table_input._isolate_hints: the columns not used that may name the isolates: a name that says so, or a value that
// repeats within a group while at most one row in ISOLATE_HINT_RATIO of the rows with a value repeats an earlier value of
// its group. Each hint: column, the first value (in row order) that repeats within a group, the index of that group
// among the cells and every row of it with that value (value null when no value repeats).
// Python's re with its flag i also takes U+017F for s and U+212A for k, as the flag u does here, and U+0130 and U+0131 for
// i, which no JavaScript flag does: those two are written i before the name is matched.
function isolateHints(watched, filled, repeated, firstRepeat, valuesSeen, order) {
  const header = pattern('isolate_header', 'u'), camel = pattern('isolate_header_camel'), hints = [];
  for (const name of watched) {
    const k = repeated.get(name) || 0;
    if (!(header.test(name.replace(/[\u0130\u0131]/g, 'i')) || camel.test(name) || (k > 0 && k * SHARED.ISOLATE_HINT_RATIO <= (filled.get(name) || 0)))) continue;
    const hint = { column: name, value: null, group: null, rows: [] };
    if (firstRepeat.has(name)) {
      const [key, value] = firstRepeat.get(name);
      Object.assign(hint, { value, group: order.indexOf(key), rows: valuesSeen.get(JSON.stringify([name, key, value])).slice() });
    }
    hints.push(hint);
  }
  return hints;
}
// a row set aside (a repeated row, a row without a reading, a test replaced by a later one), with the times of a
// Sensititre test and of the test kept instead (null for a table) and its text
function note(kind, row, isolate, keptRow, keptMissing, reading, time, keptTime) {
  const out = { kind, row, isolate, kept_row: keptRow, kept_missing: keptMissing, reading, time: time === undefined ? null : time, kept_time: keptTime === undefined ? null : keptTime };
  out.message = noteText(out);
  return out;
}

// ---------- Sensititre SWIN exports (swin.py) ----------
// A text that the table reader cannot use (it cannot be decoded or split into records, or none of its first
// HEADER_SEARCH_ROWS rows is accepted as the row of column names) is tried as a headerless Sensititre SWIN export, as
// swin.py does it, function for function. Positions, patterns, result codes, encodings, labels and messages come from
// SHARED (SWIN, PATTERNS, CP1250, SWIN_LABELS, MESSAGES, PROBLEM_MESSAGES, REPORT_TEMPLATES).
const SWIN = SHARED.SWIN;
const SWIN_TIME_ISO = pattern('swin_time_iso'), SWIN_TIME_SLASH = pattern('swin_time_slash'), SWIN_DRUG_CODE = pattern('swin_drug_code'), SWIN_NO_MIC = pattern('swin_no_mic');
const SWIN_RESULT_CODES = new Set(SWIN.result_codes);
// the largest hour written with am or pm, the hours of a day, minutes and seconds, days of a month, months of a year
const SWIN_HOURS_AMPM = 12, SWIN_HOURS = 23, SWIN_MINUTES = 59, SWIN_DAYS = 31, SWIN_MONTHS = 12;
const SWIN_MONTH_FIRST = 'M/D', SWIN_DAY_FIRST = 'D/M';
// the options that do not apply to a SWIN export, in the order they are named, with the key of the page's options
const SWIN_OPTIONS = SWIN.options.map((name, i) => [name, ['wide', 'drugColumns', 'unitColumn', 'groupBy', 'sheet', 'micColumn', 'columns', 'ignoreColumns'][i]]);
// swin.letters: the spreadsheet column of a 1-based position (1 A, 26 Z, 27 AA)
const letters = (position) => columnLetters(position - 1);
// whether a file may be a SWIN export: Path(file).suffix.lower() in SWIN.suffixes (a pasted text always may)
function swinCandidate(file) {
  const base = String(file).split('/').pop(), i = base.lastIndexOf('.');
  return SWIN.suffixes.includes(i > 0 && i < base.length - 1 ? base.slice(i).toLowerCase() : '');
}
// swin.decode: {text, encoding} of the bytes of a file, or null when they cannot be a SWIN export; NUL removed
function swinDecode(bytes) {
  const strict = (label, from) => new TextDecoder(label, { fatal: true, ignoreBOM: true }).decode(bytes.subarray(from));
  const starts = (mark) => mark.every((b, i) => bytes[i] === b);
  let text, key;
  try {
    if (starts([0xff, 0xfe])) [text, key] = [strict('utf-16le', 2), 'utf-16-le-bom'];
    else if (starts([0xfe, 0xff])) [text, key] = [strict('utf-16be', 2), 'utf-16-be-bom'];
    else if (starts([0xef, 0xbb, 0xbf])) [text, key] = [strict('utf-8', 3), 'utf-8-bom'];
    else {
      const probe = bytes.subarray(0, SWIN.utf16_probe);
      let odd = 0, even = 0;
      for (let i = 0; i < probe.length; i++) if (probe[i] === 0) { if (i % 2) odd++; else even++; }
      if (probe.length >= SWIN.utf16_min && odd > Math.floor(probe.length / 3) && !even) [text, key] = [strict('utf-16le', 0), 'utf-16-le'];
      else {
        try { [text, key] = [strict('utf-8', 0), 'utf-8']; } catch (e) { [text, key] = [Array.from(bytes, (b) => SHARED.CP1250[b]).join(''), 'cp1250']; }
      }
    }
  } catch (e) { return null; }
  return { text: text.replace(/\u0000/g, ''), encoding: key };
}
// swin.is_time, swin.layout: compact when field 10 is a time, else extended when a field from 13 on is (the first)
const swinIsTime = (text) => SWIN_TIME_ISO.test(text) || SWIN_TIME_SLASH.test(text);
function swinLayout(fields) {
  const compact = SWIN.compact, extended = SWIN.extended;
  if (fields.length >= compact.min_fields && swinIsTime(fields[compact.time - 1])) return ['compact', compact.time];
  if (fields.length >= extended.min_fields) for (let position = extended.time_from; position <= fields.length; position++) if (swinIsTime(fields[position - 1])) return ['extended', position];
  return null;
}
// swin.blocks: [position of the drug code, code, MIC as written, interpretation] from position start, or null when a
// block is malformed; empty fields between blocks are skipped
function swinBlocks(fields, raw, start) {
  const out = [], size = fields.length;
  let i = start;
  while (i <= size) {
    const code = fields[i - 1];
    if (!code) { i++; continue; }
    if (!SWIN_DRUG_CODE.test(code) || SWIN_RESULT_CODES.has(code.toUpperCase()) || i + 2 > size) return null;
    out.push([i, code, raw[i], fields[i + 1]]);
    i += 3;
  }
  return out;
}
// swin.reading_text: no reading (null) when the interpretation is NOMIC, or the MIC is empty, "=", "-" or "=  -", or a
// missing token; else the MIC stripped, read as a cell of a table
function swinReadingText(mic, interpretation) {
  if (pyStrip(interpretation).toUpperCase() === SWIN.no_mic_interpretation || SWIN_NO_MIC.test(pyStrip(mic)) || isMissing(mic)) return null;
  return pyStrip(mic);
}
const swinFields = (record, sep, number) => splitRecord(record, sep, number, '');
const swinBlank = (fields) => !fields.some((f) => pyStrip(f));
// swin.detect_text: the SWIN export of a decoded text, or null
function swinDetect(text, encoding) {
  let lines;
  try { lines = textRecords(text, ''); } catch (e) { if (e instanceof PanelMICError) return null; throw e; }
  for (let index = 0; index < lines.length; index++) {
    const sep = holds(lines[index], '\t') ? '\t' : ',';
    let raw;
    try { raw = swinFields(lines[index], sep, index + 1); } catch (e) { if (e instanceof PanelMICError) return null; throw e; }
    if (swinBlank(raw)) continue;
    const fields = raw.map(pyStrip), found = swinLayout(fields);
    if (found === null) return null;
    const blocks = swinBlocks(fields, raw, found[1] + 1);
    if (!blocks || !blocks.length) return null;
    return { lines, encoding, sep, first: index, layout: found[0], time: found[1] };
  }
  return null;
}
// swin._parse_time: [kind, a, b, year, hour, minute, second (null when absent), am or pm (null when absent)]; a, b are
// month and day of a date written year first, the two numbers of a date written with slashes
function swinParseTime(text) {
  const iso = SWIN_TIME_ISO.exec(text);
  const opt = (v) => (v === undefined ? null : v);
  if (iso) return ['iso', Number(iso[2]), Number(iso[3]), Number(iso[1]), Number(iso[4]), Number(iso[5]), opt(iso[6]), opt(iso[7])];
  const m = SWIN_TIME_SLASH.exec(text);
  return ['slash', Number(m[1]), Number(m[2]), Number(m[3]) + (m[3].length === 2 ? SWIN.year_base : 0), Number(m[4]), Number(m[5]), opt(m[6]), opt(m[7])];
}
// swin._key: [year, month, day, hour, minute, second] of a test time, or null when it is not a valid date and time
function swinKey(parts, order) {
  let [kind, a, b, year, hour, minute, second, ampm] = parts;
  const [month, day] = kind === 'slash' && order === SWIN_DAY_FIRST ? [b, a] : [a, b];
  second = second === null ? 0 : Number(second);
  if (ampm !== null) {
    if (!(hour >= 1 && hour <= SWIN_HOURS_AMPM)) return null;
    hour = (hour === SWIN_HOURS_AMPM ? 0 : hour) + (ampm.toLowerCase() === 'pm' ? SWIN_HOURS_AMPM : 0);
  }
  if (!(month >= 1 && month <= SWIN_MONTHS && day >= 1 && day <= SWIN_DAYS && hour <= SWIN_HOURS && minute <= SWIN_MINUTES && second <= SWIN_MINUTES)) return null;
  return [year, month, day, hour, minute, second];
}
const swinLater = (x, y) => { for (let i = 0; i < 6; i++) if (x[i] !== y[i]) return x[i] > y[i]; return false; };
const swinSame = (x, y) => x.every((v, i) => v === y[i]);
// swin._date_order: D/M when a date written with slashes has a first number above 12, M/D when one has a second number
// above 12, null when none tells; both stop the run
function swinDateOrder(parsed, file) {
  const dayRow = parsed.find(([, p]) => p[0] === 'slash' && p[1] > SWIN_MONTHS), monthRow = parsed.find(([, p]) => p[0] === 'slash' && p[2] > SWIN_MONTHS);
  if (dayRow && monthRow) throw fail('swin_date_order', { file, day_row: dayRow[0], month_row: monthRow[0] });
  return dayRow ? SWIN_DAY_FIRST : monthRow ? SWIN_MONTH_FIRST : null;
}
// swin.read: the cells of a SWIN export (table_input.read_long_table for a SWIN export), with info as the reader gives
// it; panelName names the panel of every row of the compact layout (required there, an error with the extended layout)
function swinRead(exp, file, panelName, info) {
  const kind = exp.layout, at = SWIN[kind];
  if (kind === 'compact' && panelName === null) throw fail('swin_panel_name_needed', { file });
  if (kind === 'extended' && panelName !== null) throw fail('swin_panel_name_extended', { name: panelName, file, column: letters(at.panel) });
  const { rows, order } = swinRows(exp, file);
  const tests = [];
  for (const [number, fields, time, blocks, keys] of rows) {
    const isolate = fields[at.isolate - 1], species = fields[at.species - 1], panel = kind === 'extended' ? fields[at.panel - 1] : pyStrip(panelName);
    for (const [position, code, mic, interpretation] of blocks)
      tests.push({ row: number, isolate, species, drug: code, panel, reading: swinReadingText(mic, interpretation), time, keys,
        column: fill(SHARED.SWIN_LABELS.reading, { letters: letters(position + 1), drug: code }) });
  }
  const [cells, retests] = swinCells(tests, kind);
  const positions = { isolate: letters(at.isolate), species: letters(at.species), panel: kind === 'extended' ? letters(at.panel) : null, time: letters(exp.time) };
  Object.assign(info, { rows: rows.length, header: null, title_rows: 0, columns: null, unused: [], unit_column: null, drug_columns: [], by: [], panel_name: panelName, wide: false,
    swin: { layout: kind, encoding: exp.encoding, separator: exp.sep === '\t' ? 'tab' : 'comma', date_order: order, records: rows.length, retests, positions } });
  return cells;
}
// the nonblank records of a SWIN export from its first: [row, fields stripped, time as written, blocks, [key month
// first, key day first]] (one key twice when the order is known), and the order of day and month; the records that do
// not have the layout of the first (swin_row), the order of the dates (swin_date_order) and the times (swin_time) stop
function swinRows(exp, file) {
  const kind = exp.layout, rows = [], parsed = [];
  for (let index = exp.first; index < exp.lines.length; index++) {
    const number = index + 1;
    let raw = null;
    try { raw = swinFields(exp.lines[index], exp.sep, number); } catch (e) { if (!(e instanceof PanelMICError)) throw e; }
    if (raw !== null && swinBlank(raw)) continue;
    const fields = raw === null ? null : raw.map(pyStrip), found = fields === null ? null : swinLayout(fields);
    const blocks = found === null || found[0] !== kind ? null : swinBlocks(fields, raw, found[1] + 1);
    if (blocks === null) throw fail('swin_row', { file, row: number, layout: SHARED.REPORT_TEMPLATES['swin.layout.' + kind], time: letters(exp.time) });
    const time = fields[found[1] - 1];
    rows.push([number, fields, time, blocks]);
    parsed.push([number, swinParseTime(time)]);
  }
  const order = swinDateOrder(parsed, file);
  rows.forEach((row, i) => {
    const parts = parsed[i][1], both = [swinKey(parts, order === null ? SWIN_MONTH_FIRST : order), swinKey(parts, order === null ? SWIN_DAY_FIRST : order)];
    if (both.includes(null)) throw fail('swin_time', { file, row: row[0], time: row[2] });
    row.push(both);
  });
  return { rows, order };
}
// swin._latest: the test with the latest time (keys[which]); of equal times the first in the file
const swinLatest = (group, which) => group.slice(1).reduce((best, t) => (swinLater(t.keys[which], best.keys[which]) ? t : best), group[0]);
// swin._cells: the cells of the tests, in the order of the file, and the number of tests set aside as retests
function swinCells(tests, kind) {
  const at = SWIN[kind];
  const isolateLabel = fill(SHARED.SWIN_LABELS.isolate, { letters: letters(at.isolate) }), speciesLabel = fill(SHARED.SWIN_LABELS.species, { letters: letters(at.species) });
  const groups = new Map();
  for (const t of tests) if (t.isolate) {
    const key = JSON.stringify([t.isolate, t.species, t.drug, t.panel]);
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(t);
  }
  const kept = new Map(), unknown = new Map();
  for (const [key, group] of groups) {
    const first = swinLatest(group, 0), second = swinLatest(group, 1);
    if (first !== second) unknown.set(key, joined(group.map((t) => t.time)));
    else kept.set(key, first);
  }
  const cells = new Map(), refused = new Set();
  let retests = 0;
  for (const t of tests) {
    const key = JSON.stringify([t.species, t.drug, t.panel]);
    let cell = cells.get(key);
    if (!cell) { cell = { species: t.species, drug: t.drug, panel: t.panel, strata: [], readings: [], readingRows: [], readingColumns: [], rows: [], missing: 0, problems: new Map(), duplicatesRemoved: 0, records: [], notes: [] }; cells.set(key, cell); }
    const row = t.row, bump = (code) => cell.problems.set(code, (cell.problems.get(code) || 0) + 1);
    cell.rows.push(row);
    if (!t.species) cell.records.push(problemRecord(row, speciesLabel, null, 'MISSING_SPECIES_OR_DRUG', missingSpeciesOrDrug(row, [speciesLabel])));
    if (!t.isolate) { bump('MISSING_UNIT'); cell.records.push(problemRecord(row, isolateLabel, null, 'MISSING_UNIT', missingUnit(row, isolateLabel))); continue; }
    const groupKey = JSON.stringify([t.isolate, t.species, t.drug, t.panel]);
    if (unknown.has(groupKey)) {
      if (!refused.has(groupKey)) { refused.add(groupKey); bump('RETEST_ORDER_UNKNOWN'); }
      cell.records.push(problemRecord(row, isolateLabel, null, 'RETEST_ORDER_UNKNOWN', fill(PROBLEMS.RETEST_ORDER_UNKNOWN, { where: where(row, isolateLabel), isolate: shown(t.isolate), times: unknown.get(groupKey) })));
      continue;
    }
    const chosen = kept.has(groupKey) ? kept.get(groupKey) : t;
    if (chosen !== t) {
      cell.duplicatesRemoved++;
      retests++;
      const kindOfNote = swinSame(t.keys[0], chosen.keys[0]) ? 'retest_same_time' : chosen.reading === null && t.reading !== null ? 'retest_lost' : 'retest';
      cell.notes.push(note(kindOfNote, row, t.isolate, chosen.row, chosen.reading === null, t.reading, t.time, chosen.time));
      continue;
    }
    if (t.reading === null) { cell.missing++; cell.notes.push(note('missing', row, t.isolate, null, false, null, t.time, null)); }
    else { cell.readings.push(t.reading); cell.readingRows.push(row); cell.readingColumns.push(t.column); }
  }
  return [cells, retests];
}
// table_input._swin_export: the SWIN export of a text source that the table reader cannot use, else null; a text that
// the table reader can use is never tried, so every table is read as before
function swinOf(source, accept) {
  if (source.kind !== 'text' || !source.swin) return null;
  if (!source.error && source.records.slice(0, SHARED.HEADER_SEARCH_ROWS).some((r, k) => { const v = headerCandidate(r, k + 1, source.file); return v !== null && accept(v); })) return null;
  if (source.export === undefined) {
    const decoded = source.pasted ? { text: source.text.replace(/\u0000/g, ''), encoding: 'pasted' } : swinDecode(source.bytes);
    source.export = decoded === null ? null : swinDetect(decoded.text, decoded.encoding);
  }
  return source.export;
}
// the options given that do not apply to a SWIN export stop the run, the first in the order of SWIN_OPTIONS
function swinOptions(o, file) {
  const given = { wide: !!o.wide, drugColumns: o.drugColumns && o.drugColumns.length, unitColumn: !!o.unitColumn, groupBy: o.groupBy && o.groupBy.length, sheet: !!o.sheet,
    micColumn: o.micColumn !== undefined && o.micColumn !== null, columns: Object.keys(o.columns || {}).length, ignoreColumns: o.ignoreColumns && o.ignoreColumns.length };
  const found = SWIN_OPTIONS.find(([, key]) => given[key]);
  if (found) throw fail('swin_option', { option: found[0], file });
}
// input.swin of the results: the reader's swin without the column positions
const swinInput = (s) => ({ layout: s.layout, encoding: s.encoding, separator: s.separator, date_order: s.date_order, records: s.records, retests: s.retests });

// ---------- problems in plain words (messages.py: one record per offending row, or one for the whole group) ----------
// A pasted table names its rows as lines of the pasted table (WHERE.lines); a file as the spreadsheet program numbers them.
const PROBLEMS = SHARED.PROBLEM_MESSAGES;
const WHERE = { lines: false };
const problemRecord = (row, column, reading, code, text) => ({ row, column, reading, code, message: text });
const shown = (text) => (codeLength(text) <= SHARED.SHOWN_LENGTH ? text : fill(PROBLEMS.shortened, { text: Array.from(text).slice(0, SHARED.SHOWN_LENGTH).join('') }));
function where(row, column) {
  if (row === null || row === undefined) return '';
  const kind = WHERE.lines ? 'where.line' : 'where.row';
  if (column === null || column === undefined) return fill(PROBLEMS[kind + '.only'], { row });
  return fill(PROBLEMS[kind], { row, column });
}
function joined(items, last) {
  items = Array.from(items);
  if (items.length <= 1) return items.join('');
  return items.slice(0, -1).join(PROBLEMS.list_separator) + PROBLEMS[last || 'and'] + items[items.length - 1];
}
// the prefix of an entry that stands for several rows: "Rows 3, 7 and 12, column C: " (more: rows beyond those listed)
function whereRows(rows, column, more) {
  const list = rows.map((r) => intText(r));
  const text = more ? list.join(PROBLEMS.list_separator) + PROBLEMS.and + intText(more) + ' more' : joined(list);
  if (column === null || column === undefined) return fill(PROBLEMS['where.rows.only'], { list: text });
  return fill(PROBLEMS['where.rows'], { list: text, column });
}
const quotedNames = (names) => names.map((name) => fill(PROBLEMS.quoted, { text: name }));
const isNumberList = (values) => Array.isArray(values) && values.every((v) => typeof v === 'number');
const concentrationsText = (values) => (isNumberList(values) ? joined(values.map((v) => fmtG(v, 6))) : pyText(values));
const panelText = (panel) => (panel ? fill(PROBLEMS['panel_text.named'], { panel: shown(panel) }) : PROBLEMS['panel_text.unnamed']);
function emptyColumns(code, row, columns) {
  const one = columns.length === 1;
  return fill(PROBLEMS[code], { where: where(row), columns: joined(quotedNames(columns)), is_are: PROBLEMS[one ? 'is' : 'are'], it_them: PROBLEMS[one ? 'it' : 'them'] });
}
const missingSpeciesOrDrug = (row, columns) => emptyColumns('MISSING_SPECIES_OR_DRUG', row, columns);
const missingStratum = (row, columns) => emptyColumns('MISSING_STRATUM', row, columns);
const missingUnit = (row, column) => fill(PROBLEMS.MISSING_UNIT, { where: where(row, column) });
const counted = (code, count) => fill(PROBLEMS.COUNTED, { code, count });
const unparseable = (row, column, reading, why) => fill(PROBLEMS['UNPARSEABLE_READING.' + why], { where: where(row, column), reading: shown(reading) });
function notOnPanel(row, column, reading, panel, drug, grid, value) {
  const kind = value > grid[grid.length - 1] ? 'above' : value < grid[0] ? 'below' : 'between';
  return fill(PROBLEMS['READING_NOT_ON_PANEL.' + kind], { where: where(row, column), reading: shown(reading), drug: shown(drug), panel_text: panelText(panel),
    grid: concentrationsText(grid), u: fmtG(grid[grid.length - 1], 6) + SHARED.NB + 'mg/L', low: fmtG(grid[0], 6), value: fmtG(value, 6) });
}
const invalidSecond = (row, column, reading) => fill(PROBLEMS.INVALID_SECOND_COMPONENT, { where: where(row, column), reading: shown(reading) });
const missingSecond = (row, column, reading) => fill(PROBLEMS['INCONSISTENT_OR_MISSING_SECOND_COMPONENT.row'], { where: where(row, column), reading: shown(reading) });
const inconsistentSecond = (consistent) => PROBLEMS['INCONSISTENT_OR_MISSING_SECOND_COMPONENT.' + (consistent ? 'unread' : 'group')];
// declared: the panel declaration as written, [[panel name, [drug names]], ...]; panel '' means no panel name
function panelNotDeclared(panel, drug, declared) {
  const names = declared.length ? quotedNames(declared.map(([p]) => p)).join(PROBLEMS.list_separator) : PROBLEMS.none;
  const found = declared.filter(([p]) => pyKey(p) === pyKey(panel)).map(([, drugs]) => drugs);
  if (!found.length) {
    if (panel === '') return fill(PROBLEMS['PANEL_NOT_DECLARED.nopanel'], { panels: names, drug: shown(drug) });
    return fill(PROBLEMS['PANEL_NOT_DECLARED.panel'], { panel: shown(panel), panels: names, drug: shown(drug) });
  }
  const list = found[0].length ? quotedNames(found[0]).join(PROBLEMS.list_separator) : PROBLEMS.none;
  return fill(PROBLEMS['PANEL_NOT_DECLARED.drug'], { drug: shown(drug), panel: shown(panel), drugs: list });
}
function invalidDeclaredPanel(panel, drug, values) {
  if (Array.isArray(values) && !values.length) return fill(PROBLEMS['INVALID_DECLARED_PANEL.empty'], { drug: shown(drug), panel_text: panelText(panel) });
  return fill(PROBLEMS.INVALID_DECLARED_PANEL, { drug: shown(drug), panel_text: panelText(panel), grid: concentrationsText(values) });
}
const noReadings = (rows) => fill(PROBLEMS.NO_READINGS, { rows });
const analysisRefused = (reason) => fill(PROBLEMS.NOT_ANALYSED, { reason });
// str() of a value of a panel declaration as Python prints it (a list of numbers, a text)
function pyText(v) {
  if (Array.isArray(v)) return '[' + v.map((x) => (typeof x === 'string' ? pyStr(x) : pyText(x))).join(', ') + ']';
  if (v === null || v === undefined) return 'None';
  return textOf(v);
}

// models.Reference of one cell, counted against the declared concentrations (lab_table._reference)
function referenceFor(cell, declared, names, sink) {
  const refuse = (reason, records) => { sink.push(...records); throw new PanelMICError(reason); };
  const fromCell = (code, text) => { const found = cell.records.filter((r) => r.code === code); return found.length ? found : [problemRecord(null, null, null, code, text)]; };
  if (!cell.species || !cell.drug) {
    const empty = [['species', cell.species], ['drug', cell.drug]].filter(([, v]) => !v).map(([c]) => c);
    refuse('MISSING_SPECIES_OR_DRUG', fromCell('MISSING_SPECIES_OR_DRUG', missingSpeciesOrDrug(null, empty)));
  }
  if (cell.strata.some((v) => !v)) refuse('MISSING_STRATUM', fromCell('MISSING_STRATUM', missingStratum(null, [PROBLEMS['MISSING_STRATUM.column']])));
  if (cell.problems.size) {
    const codes = [...cell.problems.keys()].sort(), records = [];
    for (const code of codes) records.push(...fromCell(code, counted(code, cell.problems.get(code))));
    refuse(codes.map((k) => k + ':' + cell.problems.get(k)).join(', '), records);
  }
  const panel = declared.get(pyKey(cell.panel)) || new Map();
  if (!panel.has(pyKey(cell.drug))) refuse('PANEL_NOT_DECLARED', [problemRecord(null, null, null, 'PANEL_NOT_DECLARED', panelNotDeclared(cell.panel, cell.drug, names))]);
  const raw = panel.get(pyKey(cell.drug));
  try { validateGrid(raw); } catch (e) {
    if (!(e instanceof PanelMICError)) throw e;
    refuse(e.message, [problemRecord(null, null, null, 'INVALID_DECLARED_PANEL', invalidDeclaredPanel(cell.panel, cell.drug, raw))]);
  }
  const series = declaredSeries(raw);
  if (series === null) refuse('INVALID_DECLARED_PANEL', [problemRecord(null, null, null, 'INVALID_DECLARED_PANEL', invalidDeclaredPanel(cell.panel, cell.drug, raw))]);
  const intervals = [], partners = [], issues = new Map(), records = [], lacking = [];
  let withPartner = 0;
  const bump = (code) => issues.set(code, (issues.get(code) || 0) + 1);
  cell.readings.forEach((value, k) => {
    const row = k < cell.readingRows.length ? cell.readingRows[k] : null, column = k < cell.readingColumns.length ? cell.readingColumns[k] : null;
    const shownColumn = column || COLUMN_ALIASES.mic[0];
    const parsed = parseReading(value);
    if (parsed === null) { bump('UNPARSEABLE_READING'); records.push(problemRecord(row, column, value, 'UNPARSEABLE_READING', unparseable(row, shownColumn, value, whyUnreadable(value)))); return; }
    const [op, v, partner] = parsed;
    if (partner !== null) {
      if (!(partner > 0 && partner < Infinity)) { bump('INVALID_SECOND_COMPONENT'); records.push(problemRecord(row, column, value, 'INVALID_SECOND_COMPONENT', invalidSecond(row, shownColumn, value))); return; }
      partners.push([v, partner]); withPartner++;
    } else lacking.push([row, column, value]);
    const i = series.findIndex((c) => sameConcentration(v, c));
    if (i < 0) { bump('READING_NOT_ON_PANEL'); records.push(problemRecord(row, column, value, 'READING_NOT_ON_PANEL', notOnPanel(row, shownColumn, value, cell.panel, cell.drug, series, v))); return; }
    const c = series[i];
    if (op === '=') intervals.push({ lower: i ? series[i - 1] : 0, upper: c, closed: false });
    else if (op === '<=' || op === '<') intervals.push({ lower: 0, upper: c, closed: false });
    else intervals.push({ lower: c, upper: Infinity, closed: op === '>=' });
  });
  const consistent = consistentPartner(partners);
  if (partners.length && (withPartner !== cell.readings.length || !consistent)) {
    bump('INCONSISTENT_OR_MISSING_SECOND_COMPONENT');
    if (lacking.length) for (const [row, column, value] of lacking) records.push(problemRecord(row, column, value, 'INCONSISTENT_OR_MISSING_SECOND_COMPONENT', missingSecond(row, column || COLUMN_ALIASES.mic[0], value)));
    else records.push(problemRecord(null, null, null, 'INCONSISTENT_OR_MISSING_SECOND_COMPONENT', inconsistentSecond(consistent)));
  }
  if (issues.size) refuse([...issues.keys()].sort().map((k) => k + ':' + issues.get(k)).join(', '), records);
  if (cell.readings.length < 1) refuse('NO_READINGS', [problemRecord(null, null, null, 'NO_READINGS', noReadings(cell.rows.length || cell.missing))]);
  return { intervals, series };
}
// ---------- exact tail probabilities (integers only) and their correctly rounded doubles ----------
const bitLength = (x) => (x === 0n ? 0 : x.toString(2).length);
// float(Fraction(N, D)): the nearest double, ties to even, subnormals included
function ratToDouble(N, D) {
  if (N === 0n) return 0;
  const e = bitLength(N) - bitLength(D);
  const E = (e >= 0 ? N >= (D << BigInt(e)) : (N << BigInt(-e)) >= D) ? e : e - 1;   // 2^E <= N/D < 2^(E+1)
  const Q = Math.max(E - 52, -1074);                                                  // the spacing of doubles there is 2^Q
  let num = N, den = D;
  if (Q <= 0) num <<= BigInt(-Q); else den <<= BigInt(Q);
  let q = num / den;
  const twice = 2n * (num % den);
  if (twice > den || (twice === den && (q & 1n) === 1n)) q += 1n;
  return Number(q) * 2 ** Q;
}
// p as written (a decimal string such as "0.9") -> eps = 1 - p as a reduced fraction [u, v]
function epsilonFraction(pText) {
  const m = /^(\d+)(?:\.(\d+))?(?:[eE]([-+]?\d+))?$/.exec(String(pText));
  if (!m) throw fail('percentile_decimal', { p: pText });
  const frac = m[2] || '', exp = m[3] ? Number(m[3]) : 0;
  let P = BigInt(m[1] + frac), scale = 10n ** BigInt(frac.length);
  if (exp >= 0) P *= 10n ** BigInt(exp); else scale *= 10n ** BigInt(-exp);
  let u = scale - P, v = scale;
  const gcd = (a, b) => { while (b) [a, b] = [b, a % b]; return a; };
  const g = gcd(u, v);
  return [u / g, v / g];
}
// P(X >= above) and P(X <= possible) for X ~ Binomial(n, 1 - p), exactly, as the nearest doubles
function exactTails(n, above, possible, pText) {
  const [u, v] = epsilonFraction(pText), w = v - u, total = v ** BigInt(n);
  let term = w ** BigInt(n), sum = 0n, belowAbove = 0n, upToPossible = null;   // term_k = C(n,k) u^k w^(n-k)
  const last = Math.max(above - 1, possible);
  for (let k = 0; k <= last && k <= n; k++) {
    sum += term;
    if (k === above - 1) belowAbove = sum;
    if (k === possible) upToPossible = sum;
    term = term * BigInt(n - k) * u / (BigInt(k + 1) * w);
  }
  if (possible >= n) upToPossible = total;
  return [above <= 0 ? 1 : ratToDouble(total - belowAbove, total), ratToDouble(upToPossible, total)];
}

// ---------- SHA-256 in plain JavaScript ----------
const SHA_K = new Uint32Array([
  0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5, 0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
  0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da, 0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
  0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85, 0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
  0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3, 0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2]);
function sha256Hex(bytes) {
  const len = bytes.length, padded = new Uint8Array(((len + 9 + 63) >> 6) << 6);
  padded.set(bytes);
  padded[len] = 0x80;
  const view = new DataView(padded.buffer);
  view.setUint32(padded.length - 8, Math.floor(len / 0x20000000), false);
  view.setUint32(padded.length - 4, (len << 3) >>> 0, false);
  const h = new Uint32Array([0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19]);
  const w = new Uint32Array(64);
  const rotr = (x, k) => (x >>> k) | (x << (32 - k));
  for (let at = 0; at < padded.length; at += 64) {
    for (let t = 0; t < 16; t++) w[t] = view.getUint32(at + 4 * t, false);
    for (let t = 16; t < 64; t++) {
      const s0 = rotr(w[t - 15], 7) ^ rotr(w[t - 15], 18) ^ (w[t - 15] >>> 3), s1 = rotr(w[t - 2], 17) ^ rotr(w[t - 2], 19) ^ (w[t - 2] >>> 10);
      w[t] = (w[t - 16] + s0 + w[t - 7] + s1) | 0;
    }
    let [a, b, c, d, e, f, g, hh] = h;
    for (let t = 0; t < 64; t++) {
      const t1 = (hh + (rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25)) + ((e & f) ^ (~e & g)) + SHA_K[t] + w[t]) | 0;
      const t2 = ((rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22)) + ((a & b) ^ (a & c) ^ (b & c))) | 0;
      hh = g; g = f; f = e; e = (d + t1) | 0; d = c; c = b; b = a; a = (t1 + t2) | 0;
    }
    h[0] += a; h[1] += b; h[2] += c; h[3] += d; h[4] += e; h[5] += f; h[6] += g; h[7] += hh;
  }
  return Array.from(h, (x) => x.toString(16).padStart(8, '0')).join('');
}


// ---------- the sample percentile and its interval ----------
// ceil(n p) in exact arithmetic, p as its decimal text
function exactRank(n, pText) {
  const m = /^(\d+)(?:\.(\d+))?(?:[eE]([-+]?\d+))?$/.exec(pText);
  const frac = m[2] || '', exp = m[3] ? Number(m[3]) : 0;
  let num = BigInt(m[1] + frac), den = 10n ** BigInt(frac.length);
  if (exp >= 0) num *= 10n ** BigInt(exp); else den *= 10n ** BigInt(-exp);
  return Number((BigInt(n) * num + den - 1n) / den);
}
const cellOf = (value, g) => { const j = g.findIndex((c) => value <= c); return j < 0 ? g.length : j; };
const cellLabel = (j, g) => (j === 0 ? '≤' + fmtG(g[0], 6) : j === g.length ? '>' + fmtG(g[g.length - 1], 6) : fmtG(g[j], 6));
// the lowest and the highest panel interval each reading can occupy (wording._spans)
function spans(intervals, g) {
  const low = [], high = [];
  for (const r of intervals) {
    low.push(r.lower === 0 ? 0 : r.closed ? cellOf(r.lower, g) : (() => { const j = g.findIndex((c) => c > r.lower); return j < 0 ? g.length : j; })());
    high.push(r.upper === Infinity ? g.length : cellOf(r.upper, g));
  }
  return [low, high];
}
const kth = (sorted, k) => sorted[Math.min(Math.max(k, 1), sorted.length) - 1];
const quantileName = (p) => (SHARED.PERCENTILE_NAMES[String(p)] !== undefined ? SHARED.PERCENTILE_NAMES[String(p)] : fill(SHARED.PERCENTILE_NAME_OTHER, { percent: 100 * p }));
// Sample percentile label, and the interval from the thresholds: X(H) is the lowest concentration at which the percentile is
// within, X(L) lies above the highest concentration at which it is above (equal to the binomial ranks of the article).
function sampleAndInterval(intervals, g, p, t) {
  const [lowRaw, highRaw] = spans(intervals, g), n = intervals.length;
  const low = lowRaw.slice().sort((x, y) => x - y), high = highRaw.slice().sort((x, y) => x - y);
  const rank = exactRank(n, String(p));
  const sLow = kth(low, rank), sHigh = kth(high, rank);
  const w = t.within === null ? -1 : t.within;
  let lo = null, hi = null;
  if (t.above !== null) {
    let top = -1;
    for (let j = 0; j < g.length; j++) if (low.filter((c) => c > j).length >= t.above) top = j;
    lo = cellLabel(top + 1, g);
  }
  if (w >= 0) {
    let j = 0;
    while (j < g.length && high.filter((c) => c > j).length > w) j++;
    hi = cellLabel(j, g);
  }
  return { sample: sLow === sHigh ? cellLabel(sLow, g) : null, lo, hi };
}
// the numbers of the next steps, as wording.advice (with the projection of a too-few result at an unchanged share)
function adviceRecord(r, n, a, p, alpha, d) {
  const tooFew = r.type === 'too few isolates', unresolved = r.type === 'readings above U' && r.reread === null;
  const out = {
    n_min: r.n0 <= NMAX ? r.n0 : null, need: tooFew ? r.extra : null, extra: tooFew && r.extra !== null ? r.extra - n : null, limit: NMAX,
    within_max: r.within === null ? -1 : r.within, above_min: r.above, reread: r.reread, wider: unresolved ? r.wider : null,
    share: unresolved ? r.share : null, share_below_limit: unresolved ? r.shareBelowLimit : null,
    share_within: unresolved ? r.shareWithin : null, share_above: unresolved ? r.shareAbove : null, projection: null,
  };
  if (tooFew && a > 0 && a * Math.round(1 / (1 - p)) > n) {
    const k = isolatesAtShare(n, a, p, alpha, 'above', d);
    if (k !== null) out.projection = { share: a / n, above: k };
  }
  return out;
}
const VERDICT = { 'within the panel': 'INSIDE', 'above the panel': 'ABOVE', unresolved: 'UNDECIDED' };
// wording.count_decision: the decision and unresolved type that a group with these counts gets, from the page's tables of
// the rule block (within if A + M <= w(n), above if A >= b(n); too few isolates while w(n) < 0)
function countDecision(n, a, m, p, alpha, d) {
  const t = table(Number(p), String(alpha), d === undefined ? 1 : d), w = t.within[n], b = t.above[n];
  const inside = a + m <= w, above = a >= b;
  if (inside && above) throw new Error('inconsistent count decisions');
  if (above) return [VERDICT_WORDS.above, null];
  if (inside) return [VERDICT_WORDS.within, null];
  return [VERDICT_WORDS.unresolved, w < 0 ? UNRESOLVED_TYPES.too_few : UNRESOLVED_TYPES.above_u];
}
const VERDICT_WORDS = { within: 'within the panel', above: 'above the panel', unresolved: 'unresolved' };
const UNRESOLVED_TYPES = { too_few: 'too few isolates', above_u: 'readings above U' };
// missing_worst_case of a group with k > 0 rows without a reading (lab_table.missing_worst_case): every result
// again with (n + k, A, M + k), the least favourable reading of the k isolates for both decisions, and its outcome
function worstCase(k, results, alpha, d) {
  const r0 = results[0], n = r0.n, a = r0.A, m = r0.M;
  for (const r of results) if (r.n !== n || r.A !== a || r.M !== m) throw new Error('the results of a group differ in n, A or M');
  const check = { k, n: n + k, A: a, M: m + k, results: [] };
  for (const r of results) {
    const out = { quantile: r.quantile, p: r.p, decision: r.decision, worst_case_decision: null, worst_case_unresolved_type: null, outcome: 'no_decision', change: null };
    if (r.decision !== null) {
      [out.worst_case_decision, out.worst_case_unresolved_type] = countDecision(n + k, a, m + k, r.p, alpha, d);
      out.outcome = r.decision === VERDICT_WORDS.unresolved ? 'unresolved' : r.decision === out.worst_case_decision ? (r.decision === VERDICT_WORDS.within ? 'stays_within' : 'stays_above') : 'could_change';
      if (out.outcome === 'could_change') out.change = missingChange(r.decision, n, a, m, k, r.p, alpha, d, r.threshold, r.unit);
    }
    check.results.push(out);
  }
  check.line = missingLine(check);
  return check;
}
// lab_table.missing_change: how many of the k must read against a decision that reading them could change (within:
// above U, c = W(n + k) - (A + M) + 1; above: at or below U, c = A + k - B(n + k) + 1), checked by recomputation
function missingChange(decision, n, a, m, k, p, alpha, d, u, unit) {
  const t = table(Number(p), String(alpha), d === undefined ? 1 : d), within = decision === VERDICT_WORDS.within;
  const c = within ? t.within[n + k] - (a + m) + 1 : a + k - t.above[n + k] + 1, x = within ? a + m : n - a;
  const held = [c - 1, c].map((j) => (within ? countDecision(n + k, a, m + j, p, alpha, d) : countDecision(n + k, a + k - j, m + j, p, alpha, d))[0]);
  if (c < 1 || c > k || held[0] !== decision || held[1] === decision) throw new Error('the count that changes the decision does not hold on recomputation');
  return { direction: within ? 'above' : 'at_or_below', c, k, n, U: u, unit, share: { numerator: x, denominator: n, text: tpl('missing.share', { share: x / n }) } };
}
function resultsFor(ref, ps, alpha, d, iid, label) {
  const g = ref.series, top = g[g.length - 1], n = ref.intervals.length;
  let a = 0, possible = 0;
  for (const r of ref.intervals) { if (r.lower > top || (r.lower === top && !r.closed)) a++; if (r.upper > top) possible++; }
  const m = possible - a, version = SHARED.version, unit = 'mg/L';
  return ps.map((p) => {
    const nm = quantileName(p);
    const out = { quantile: nm, p, confidence: 1 - 2 * Number(alpha), threshold: top, unit, n, A: a, M: m, possible, design_effect: d, effective_n: n / d,
      decision: null, unresolved_type: null, verdict: 'IID_NOT_DECLARED', sample: null, interval_lower: null, interval_upper: null, report_as: null, next_step: null,
      advice: null, p_above: null, p_inside: null, label, iid, software_version: version };
    const t = thresholds(n, p, alpha, d);
    const s = sampleAndInterval(ref.intervals, g, p, t);
    out.sample = s.sample;
    if (iid) {
      const w = words(n, a, m, p, nm, alpha, fmtG(top, 6), d, { sample: s.sample === null ? null : s.sample + ' ' + unit, lo: s.lo, hi: s.hi, unit });
      out.decision = w.decision; out.unresolved_type = w.type; out.verdict = VERDICT[w.decision];
      out.interval_lower = s.lo; out.interval_upper = s.hi; out.report_as = w.report; out.next_step = w.next;
      out.advice = adviceRecord(w, n, a, p, alpha, d);
      if (d === 1) [out.p_above, out.p_inside] = exactTails(n, a, possible, String(p));
    }
    return out;
  });
}

// ---------- analyse a table (lab_table.analyse_table) ----------
// source: a table of readText or readXlsx (the header is found here). options: wide, drugColumns, unitColumn, groupBy,
// micColumn, columns, ignoreColumns, panelName, iid, ps, alpha ('0.025' or '0.05'), designEffect, sha256, details (an
// object that receives what the reader found). The file named in the messages is source.file.
function analyseReadings(source, panels, options) {
  const o = options || {};
  const wide = !!o.wide, iid = o.iid === undefined ? false : o.iid, alpha = o.alpha === undefined ? '0.025' : String(o.alpha);
  if (typeof iid !== 'boolean') throw fail('iid_boolean', {});
  const ps = o.ps === undefined ? DEFAULT_PERCENTILES : o.ps;
  if (!Array.isArray(ps) || !ps.length) throw fail('percentiles_empty', {});
  for (const p of ps) {
    if (typeof p !== 'number' || !Number.isFinite(p)) throw fail('value_real', { name: 'p' });
    if (p <= 0) throw fail('value_below', { name: 'p' });
    if (p >= 1) throw fail('value_above', { name: 'p' });
  }
  if (new Set(ps).size !== ps.length) throw fail('percentiles_distinct', {});
  if (!ps.every((p) => PERCENTILES.some(([q]) => q === p))) throw fail('percentiles_domain', {});
  const d = o.designEffect === undefined || o.designEffect === null ? 1 : Number(o.designEffect);
  if (!Number.isFinite(d)) throw fail('value_real', { name: 'design_effect' });
  if (!(d >= 1 && d <= 100)) throw fail('deff_range', {});
  if (alpha !== '0.025' && alpha !== '0.05') throw fail('alpha_domain', {});
  if (panels === null || panels === undefined) throw fail('panels_required', {});
  const drugColumns = o.drugColumns && o.drugColumns.length ? o.drugColumns : null, groupBy = o.groupBy && o.groupBy.length ? o.groupBy : null;
  if (wide && !drugColumns) throw fail('wide_needs_columns', {});
  if (!wide && drugColumns) throw fail('columns_need_wide', {});
  if (groupBy && new Set(groupBy.map(pyKey)).size !== groupBy.length) throw fail('duplicate_grouping', {});
  if (drugColumns && new Set(drugColumns.map(pyKey)).size !== drugColumns.length) throw fail('duplicate_drug', {});
  const unitColumn = o.unitColumn === undefined || o.unitColumn === '' ? null : o.unitColumn;
  const declared = normalisePanels(panels), info = o.details || {};
  const cells = readCells(source, { wide, unitColumn, drugColumns, groupBy, micColumn: o.micColumn, columns: o.columns, ignoreColumns: o.ignoreColumns, panelName: o.panelName, sheet: o.sheet }, info);
  if (!cells.size) throw fail('no_rows', { file: source.file });
  const names = Object.entries(panels).map(([p, drugs]) => [p, Object.keys(drugs)]);
  const out = [];
  for (const cell of cells.values()) {
    const row = { species: cell.species, drug: cell.drug, panel: cell.panel, strata: Object.fromEntries((groupBy || []).map((k, i) => [k, cell.strata[i]])), n: null,
      n_input_rows: cell.readings.length + cell.missing + cell.duplicatesRemoved + [...cell.problems.values()].reduce((s, x) => s + x, 0),
      missing_readings: cell.missing, duplicates_removed: cell.duplicatesRemoved,
      iid_declared: iid, unit_selection: info.swin ? 'LATEST_TEST_TIME' : unitColumn ? 'FIRST_ROW_BEFORE_MIC' : 'NONE', grid: null, results: [], missing_worst_case: null, status: 'REFUSED', reason: null, problems: [],
      notes: cell.notes.slice().sort((x, y) => x.row - y.row) };
    const found = [];
    try {
      const ref = referenceFor(cell, declared, names, found);
      row.n = ref.intervals.length;
      row.grid = ref.series;
      row.intervals = ref.intervals;
      // the page's domain: n + k <= NMAX, k the rows without a reading (the worst case needs the thresholds at n + k);
      // o.command: the command line run of this table ("To reproduce"), for the template that names it
      if (row.n > NMAX || row.n + cell.missing > NMAX) {
        const text = row.n > NMAX ? fill(PROBLEMS['OUTSIDE_PAGE_DOMAIN.n'], { n: row.n, limit: NMAX, command: o.command }) : fill(PROBLEMS['OUTSIDE_PAGE_DOMAIN.missing'], { n: row.n, k: cell.missing, limit: NMAX, command: o.command });
        found.push(problemRecord(null, null, null, 'OUTSIDE_PAGE_DOMAIN', text));
        throw fail('n_limit_reason', { limit: NMAX });
      }
      row.results = resultsFor(ref, ps, alpha, d, iid, [cell.species, cell.drug, cell.panel, ...cell.strata].join(SHARED.LABEL_SEPARATOR));
      row.missing_worst_case = cell.missing ? worstCase(cell.missing, row.results, alpha, d) : null;
      row.status = iid ? 'ANALYSED' : 'IID_NOT_DECLARED';
    } catch (e) {
      if (!(e instanceof PanelMICError)) throw e;
      row.reason = e.message;
      row.problems = found.length ? found : [problemRecord(null, null, null, 'NOT_ANALYSED', analysisRefused(e.message))];
    }
    out.push(row);
  }
  const refused = out.filter((r) => r.status === 'REFUSED').length;
  return { schema_version: 'panel_mic.table/v3', software_version: SHARED.version, status: refused ? 'COMPLETED_WITH_ERRORS' : 'COMPLETED', cohorts_invalid: refused,
    input: { filename: String(source.file).split(/[\\/]/).pop(), sha256: o.sha256 === undefined ? null : o.sha256, panel_map_sha256: null, unit_column: unitColumn, sheet: source.sheet === undefined ? null : source.sheet, wide,
      drug_columns: drugColumns, group_by: groupBy || [], mic_unit: 'mg/L (ug/mL equivalent)', title_rows: info.title_rows || 0, swin: info.swin ? swinInput(info.swin) : null },
    scope: SHARED.SCOPE, cells: out };
}

// ---------- panel declarations (panel_table.py) ----------
const CONCENTRATION_UNITS = pattern('unit_words', 'g'), CONCENTRATION_SEPARATORS = pattern('concentration_separators', 'g');
const NUMBER_TOKEN = wholePattern('concentration_token'), AMBIGUOUS_TOKEN = wholePattern('concentration_ambiguous'),
  DECIMAL_COMMA_TOKEN = wholePattern('decimal_comma');
// a token of a concentrations cell that cannot be read: key concentration_unsplittable or concentration_not_number
class ConcentrationError extends Error { constructor(key, token) { super(token); this.name = 'ConcentrationError'; this.key = key; this.token = token; } }
// "0.25; 0.5; 1" or "0,25 0,5 1 mg/L": concentrations in the order written; an empty cell gives an empty list
function parseConcentrations(text) {
  const tokens = String(text).replace(CONCENTRATION_UNITS, ' ').split(CONCENTRATION_SEPARATORS).map((t) => t.replace(/,+$/, '')).filter((t) => t !== '');
  return tokens.map((token) => {
    if ((token.match(/,/g) || []).length >= 2 || AMBIGUOUS_TOKEN.test(token) || (token.includes(',') && !DECIMAL_COMMA_TOKEN.test(token)))
      throw new ConcentrationError('concentration_unsplittable', token);
    const t = token.replace(/,/g, '.');
    if (!NUMBER_TOKEN.test(t)) throw new ConcentrationError('concentration_not_number', t);
    return Number(t);
  });
}
const PANEL_COLUMNS = SHARED.PANEL_TABLE_ALIASES;
const panelFound = (names) => Object.fromEntries(['panel', 'drug', 'concentrations'].map((field) => [field, names.filter((n) => pyStrip(n) && PANEL_COLUMNS[field].includes(normaliseName(n)))]));
const panelAccept = (fields) => { const found = panelFound(fields.map(pyStrip)); return !!(found.drug.length && found.concentrations.length); };
function panelColumns(names, file) {
  const found = {};
  for (const [field, present] of Object.entries(panelFound(names))) {
    if (present.length > 1) throw fail('panel_alias_clash', { file, names: listed(present), field });
    if (present.length) found[field] = present[0];
  }
  if (!('drug' in found) || !('concentrations' in found)) throw fail('panel_columns_missing', { file, found: columnsFound(names) });
  return found;
}
// panels from a table (a source of readText or readXlsx) with the columns panel (optional), drug and concentrations:
// {panel: {drug: [numbers]}}; the column names may stand below title rows
function panelsFromTable(source) {
  const file = source.file, table = tableWithHeader(source, panelAccept);
  const columns = panelColumns(table.names, file), index = new Map(table.names.map((n, i) => [n, i]));
  const panels = {}, firstRow = new Map();
  for (const raw of table.rows) {
    if (raw.error) throw raw.error;
    const get = (name) => (name === undefined ? '' : raw.values[index.get(name)]);
    const panel = pyStrip(get(columns.panel) || ''), drug = pyStrip(get(columns.drug));
    if (!drug) throw fail('panel_drug_empty', { file, row: raw.number });
    let list;
    try { list = parseConcentrations(get(columns.concentrations)); } catch (e) {
      if (!(e instanceof ConcentrationError)) throw e;
      throw fail(e.key, { file, row: raw.number, panel, drug, token: e.token });
    }
    const key = JSON.stringify([pyKey(panel), pyKey(drug)]);
    if (firstRow.has(key)) throw fail('panel_duplicate', { file, first: firstRow.get(key), second: raw.number, panel, drug });
    firstRow.set(key, raw.number);
    if (!(panel in panels)) panels[panel] = {};
    panels[panel][drug] = list;
  }
  if (!firstRow.size) throw fail('panel_no_rows', { file });
  return panels;
}
function parsePanelTable(text, file) { return panelsFromTable(readText(text, file)); }
// a table of text with record 1 as its header (the tests read tables this way)
function parseTable(text, file) { return tableWithHeader(readText(text, file === undefined ? 'table' : file), null); }
// the panel table of the page as panel_table.template_bytes writes it: [[panel, drug, concentrations, readings], ...];
// the note stands in the first row
function panelTableRows(rows) {
  const t = SHARED.PANEL_TEMPLATE;
  return [t.columns.slice()].concat(rows.map(([panel, drug, conc, count], k) => [panel, drug, conc, count, k === 0 ? t.note : '']));
}
function panelsCsvText(rows) {
  const field = (v) => { v = String(v); return /[",\r\n]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v; };
  return panelTableRows(rows).map((line) => line.map(field).join(',') + '\r\n').join('');
}
function panelsXlsx(rows, date) {
  const t = SHARED.PANEL_TEMPLATE, lines = panelTableRows(rows);
  return xlsxBytes([{ name: t.sheet, widths: t.widths, rows: [lines[0].map((v) => ({ v, bold: true })), ...lines.slice(1)] }], date);
}

// ---------- the results as a table (the TSV and CSV of the command line) ----------
const CSV_COLUMNS = SHARED.RESULT_COLUMNS.map(([name]) => name);
const FLOAT_COLUMNS = new Set(SHARED.RESULT_COLUMNS.filter(([, type]) => type === 'float').map(([name]) => name));
const NUMERIC_RESULT_COLUMNS = new Set(SHARED.RESULT_COLUMNS.filter(([, type]) => type === 'int' || type === 'float').map(([name]) => name));
// json.dumps(strata, ensure_ascii=False, sort_keys=True)
function sortedStrata(strata) {
  const keys = Object.keys(strata).sort((x, y) => { const a = [...x], b = [...y]; for (let i = 0; i < Math.min(a.length, b.length); i++) { const d = a[i].codePointAt(0) - b[i].codePointAt(0); if (d) return d; } return a.length - b.length; });
  return '{' + keys.map((k) => JSON.stringify(k) + ': ' + JSON.stringify(strata[k])).join(', ') + '}';
}
// one row per group and percentile (one per refused group): the values of the columns, as outputs.result_rows gives
// them (null where Python has None)
function resultsRows(result) {
  const rows = [];
  for (const cell of result.cells) {
    const base = { species: cell.species, drug: cell.drug, panel: cell.panel, n: cell.n, n_input_rows: cell.n_input_rows, missing_readings: cell.missing_readings,
      duplicates_removed: cell.duplicates_removed, status: cell.status, reason: cell.reason, iid_declared: cell.iid_declared, strata: sortedStrata(cell.strata) };
    for (const r of cell.results.length ? cell.results : [{}]) {
      const row = Object.assign({}, base, r, { software_version: result.software_version });
      rows.push(CSV_COLUMNS.map((k) => (row[k] === undefined ? null : row[k])));
    }
  }
  return rows;
}
// the text of a value in the TSV of the panel-mic command
const resultText = (key, v) => (v === null || v === undefined ? '' : typeof v === 'boolean' ? (v ? 'True' : 'False') : FLOAT_COLUMNS.has(key) ? pyRepr(v) : String(v));
// one row per group and percentile; the text of every value as the TSV of the panel-mic command
function resultsCsvLines(result) {
  return [CSV_COLUMNS.slice()].concat(resultsRows(result).map((row) => row.map((v, i) => resultText(CSV_COLUMNS[i], v))));
}
// XML-illegal characters in a cell (U+0000 to U+0008, U+000B, U+000C, U+000E to U+001F) become U+FFFD, in CSV and workbooks
const sanitise = (s) => String(s).replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f]/g, '�');
// the table as text, with Python's csv rules (minimal quoting, CRLF line ends, no byte order mark); the CSV is sanitised,
// the TSV keeps every character, as in 3.0.0 (outputs.table_text)
function resultsTableText(result, delimiter) {
  const field = (v) => (/["\r\n]/.test(v) || v.includes(delimiter) ? '"' + v.replace(/"/g, '""') + '"' : v);
  const clean = delimiter === ',' ? sanitise : String;
  return resultsCsvLines(result).map((line) => line.map((v) => field(clean(v))).join(delimiter) + '\r\n').join('');
}
function resultsCsvText(result) { return resultsTableText(result, ','); }
function resultsTsvText(result) { return resultsTableText(result, '\t'); }
// ---------- writing an .xlsx workbook (stored zip entries, inline strings; no library) ----------
const CRC_TABLE = (() => { const t = new Uint32Array(256); for (let n = 0; n < 256; n++) { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; t[n] = c >>> 0; } return t; })();
function crc32(bytes) {
  let c = 0xffffffff;
  for (let i = 0; i < bytes.length; i++) c = CRC_TABLE[(c ^ bytes[i]) & 0xff] ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
}
// entries: [[name, Uint8Array], ...] -> a zip with stored (uncompressed) entries
function zipStore(entries) {
  const enc = new TextEncoder(), parts = [], central = [];
  let offset = 0;
  for (const [name, data] of entries) {
    const nameBytes = enc.encode(name), crc = crc32(data);
    const local = new DataView(new ArrayBuffer(30));
    local.setUint32(0, 0x04034b50, true); local.setUint16(4, 20, true); local.setUint16(6, 0x0800, true); local.setUint16(8, 0, true);
    local.setUint16(10, 0, true); local.setUint16(12, 0x21, true);   // 1980-01-01 00:00:00
    local.setUint32(14, crc, true); local.setUint32(18, data.length, true); local.setUint32(22, data.length, true); local.setUint16(26, nameBytes.length, true);
    parts.push(new Uint8Array(local.buffer), nameBytes, data);
    const head = new DataView(new ArrayBuffer(46));
    head.setUint32(0, 0x02014b50, true); head.setUint16(4, 20, true); head.setUint16(6, 20, true); head.setUint16(8, 0x0800, true); head.setUint16(10, 0, true);
    head.setUint16(12, 0, true); head.setUint16(14, 0x21, true); head.setUint32(16, crc, true); head.setUint32(20, data.length, true); head.setUint32(24, data.length, true);
    head.setUint16(28, nameBytes.length, true); head.setUint32(42, offset, true);
    central.push(new Uint8Array(head.buffer), nameBytes);
    offset += 30 + nameBytes.length + data.length;
  }
  const centralSize = central.reduce((s, x) => s + x.length, 0), end = new DataView(new ArrayBuffer(22));
  end.setUint32(0, 0x06054b50, true); end.setUint16(8, entries.length, true); end.setUint16(10, entries.length, true);
  end.setUint32(12, centralSize, true); end.setUint32(16, offset, true);
  const all = [...parts, ...central, new Uint8Array(end.buffer)], out = new Uint8Array(all.reduce((s, x) => s + x.length, 0));
  let at = 0;
  for (const x of all) { out.set(x, at); at += x.length; }
  return out;
}
// the text of a number cell as outputs.number_text writes it: the shortest digits that give back the same double
// (Python's repr) without the ".0" of a whole number; for a whole number this is also openpyxl's '%.16g' of an int
const numberText = (x) => { const t = pyRepr(x); return t.endsWith('.0') ? t.slice(0, -2) : t; };
const xmlEscape = (s) => sanitise(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);
const columnLetters = (k) => { let s = ''; for (k += 1; k > 0; k = Math.floor((k - 1) / 26)) s = String.fromCharCode(65 + (k - 1) % 26) + s; return s; };
// A cell: null (no cell), a number (a number cell), a string (a text cell; '' is an empty text cell, as openpyxl writes
// a cell set to ''; sheetOf().put, as outputs._put, writes no cell for ''), or {v, bold, fill, fmt, wrap} with v a
// number or a string. sheets: [{name, rows: [[cell]] (rows and cells may be missing), widths: [number] (by column),
// freeze: the first row below the frozen rows, filter: the range of the filter}]. Every text is a string cell; numbers
// are written as outputs.number_text writes them (numberText). date: the date of the report (the document properties).
function xlsxBytes(sheets, date, creator) {
  const enc = new TextEncoder(), entries = [], styles = [{ bold: false, fill: null, fmt: null, wrap: false }], styleIndex = new Map(), fills = ['none', 'gray125'], formats = [];
  styleIndex.set(JSON.stringify(styles[0]), 0);
  const styleOf = (c) => {
    const s = { bold: !!c.bold, fill: c.fill || null, fmt: c.fmt || null, wrap: !!c.wrap };
    const key = JSON.stringify(s);
    if (!styleIndex.has(key)) {
      if (s.fill && !fills.includes(s.fill)) fills.push(s.fill);
      if (s.fmt && !formats.includes(s.fmt)) formats.push(s.fmt);
      styleIndex.set(key, styles.length); styles.push(s);
    }
    return styleIndex.get(key);
  };
  const sheetXml = (sh) => {
    const width = Math.max(1, ...sh.rows.map((r) => (r ? r.length : 0))), last = columnLetters(width - 1) + Math.max(1, sh.rows.length);
    const cellXml = (cell, c, r) => {
      if (cell === null || cell === undefined) return '';
      const spec = typeof cell === 'object' ? cell : { v: cell };
      if (spec.v === null || spec.v === undefined) return '';
      const s = styleOf(spec), ref = columnLetters(c) + r, sAttr = s ? ' s="' + s + '"' : '';
      if (typeof spec.v === 'number') return '<c r="' + ref + '"' + sAttr + '><v>' + numberText(spec.v) + '</v></c>';
      // an empty text as openpyxl writes a cell set to '' (sheet.append of panel_table.template_bytes): a string cell
      // without content, read back as None with data type inlineStr
      if (spec.v === '') return '<c r="' + ref + '"' + sAttr + ' t="inlineStr"/>';
      return '<c r="' + ref + '"' + sAttr + ' t="inlineStr"><is><t xml:space="preserve">' + xmlEscape(spec.v) + '</t></is></c>';
    };
    const rowXml = (values, r) => { const cells = values ? Array.from(values, (v, c) => cellXml(v, c, r)).join('') : ''; return cells ? '<row r="' + r + '">' + cells + '</row>' : ''; };
    return '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">' +
      '<dimension ref="A1:' + last + '"/>' +
      (sh.freeze ? '<sheetViews><sheetView workbookViewId="0"><pane ySplit="' + (sh.freeze - 1) + '" topLeftCell="A' + sh.freeze + '" activePane="bottomLeft" state="frozen"/><selection pane="bottomLeft" activeCell="A' + sh.freeze + '" sqref="A' + sh.freeze + '"/></sheetView></sheetViews>'
        : '<sheetViews><sheetView workbookViewId="0"/></sheetViews>') +
      '<sheetFormatPr defaultRowHeight="15"/>' +
      (sh.widths && sh.widths.some((w) => w !== undefined) ? '<cols>' + sh.widths.map((w, c) => (w === undefined ? '' : '<col min="' + (c + 1) + '" max="' + (c + 1) + '" width="' + w + '" customWidth="1"/>')).join('') + '</cols>' : '') +
      '<sheetData>' + Array.from(sh.rows, (row, k) => rowXml(row, k + 1)).join('') + '</sheetData>' +
      (sh.filter ? '<autoFilter ref="' + sh.filter + '"/>' : '') + '</worksheet>';
  };
  const sheetTexts = sheets.map(sheetXml);   // first, so that the styles are known
  const add = (name, text) => entries.push([name, enc.encode(text)]);
  add('[Content_Types].xml', '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>' +
    sheets.map((s, k) => '<Override PartName="/xl/worksheets/sheet' + (k + 1) + '.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>').join('') +
    '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/><Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/></Types>');
  add('_rels/.rels', '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/></Relationships>');
  const stamp = (date || '1980-01-01') + 'T00:00:00Z';
  add('docProps/core.xml', '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">' + (creator ? '<dc:creator>' + xmlEscape(creator) + '</dc:creator>' : '') + '<dcterms:created xsi:type="dcterms:W3CDTF">' + stamp + '</dcterms:created><dcterms:modified xsi:type="dcterms:W3CDTF">' + stamp + '</dcterms:modified></cp:coreProperties>');
  add('xl/workbook.xml', '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>' +
    sheets.map((s, k) => '<sheet name="' + xmlEscape(s.name) + '" sheetId="' + (k + 1) + '" r:id="rId' + (k + 1) + '"/>').join('') + '</sheets></workbook>');
  add('xl/_rels/workbook.xml.rels', '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' +
    sheets.map((s, k) => '<Relationship Id="rId' + (k + 1) + '" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet' + (k + 1) + '.xml"/>').join('') +
    '<Relationship Id="rId' + (sheets.length + 1) + '" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>');
  const fillXml = (f) => (f === 'none' || f === 'gray125' ? '<fill><patternFill patternType="' + f + '"/></fill>' : '<fill><patternFill patternType="solid"><fgColor rgb="00' + f.slice(1).toUpperCase() + '"/><bgColor rgb="00' + f.slice(1).toUpperCase() + '"/></patternFill></fill>');
  const xfXml = (s) => '<xf numFmtId="' + (s.fmt ? 164 + formats.indexOf(s.fmt) : 0) + '" fontId="' + (s.bold ? 1 : 0) + '" fillId="' + (s.fill ? fills.indexOf(s.fill) : 0) + '" borderId="0" xfId="0"' +
    (s.fmt ? ' applyNumberFormat="1"' : '') + (s.bold ? ' applyFont="1"' : '') + (s.fill ? ' applyFill="1"' : '') + (s.wrap ? ' applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>' : '/>');
  add('xl/styles.xml', '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">' +
    (formats.length ? '<numFmts count="' + formats.length + '">' + formats.map((f, k) => '<numFmt numFmtId="' + (164 + k) + '" formatCode="' + xmlEscape(f) + '"/>').join('') + '</numFmts>' : '') +
    '<fonts count="2"><font><sz val="11"/><name val="Arial"/></font><font><b/><sz val="11"/><name val="Arial"/></font></fonts>' +
    '<fills count="' + fills.length + '">' + fills.map(fillXml).join('') + '</fills><borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>' +
    '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="' + styles.length + '">' + styles.map(xfXml).join('') + '</cellXfs>' +
    '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>');
  sheets.forEach((s, k) => add('xl/worksheets/sheet' + (k + 1) + '.xml', sheetTexts[k]));
  return zipStore(entries);
}

// ---------- the results workbook (outputs.xlsx_bytes): Report, Distributions, Results, Problems, About ----------
const X = SHARED.XLSX_COLUMNS, XFILLS = { within: SHARED.FIGURE.fill.within, above: SHARED.FIGURE.fill.above };
// a sheet being written: put(row, column, value, style) as openpyxl's sheet.cell (rows and columns from 1)
function sheetOf(name) {
  const sh = { name, rows: [], widths: [], freeze: null, filter: null, maxRow: 0 };
  sh.put = (row, column, value, style) => {
    if (value === '') return;   // as outputs._put: an empty text writes no cell at all
    if (!sh.rows[row - 1]) sh.rows[row - 1] = [];
    sh.rows[row - 1][column - 1] = Object.assign({ v: typeof value === 'string' ? sanitise(value) : value }, style || {});
    sh.maxRow = Math.max(sh.maxRow, row);
  };
  return sh;
}
// widths, the rows above headerRow + 1 frozen, a filter on the header when the sheet has rows below it
function finishSheet(sh, widths, headerRow) {
  headerRow = headerRow || 1;
  sh.widths = widths.slice();
  sh.freeze = headerRow + 1;
  if (sh.maxRow > headerRow) sh.filter = 'A' + headerRow + ':' + columnLetters(widths.length - 1) + sh.maxRow;
}
const expandHeader = (items, by, values) => items.flatMap((item) => (item === '{by}' ? by.slice() : [fill(item, values || {})]));
const expandWidths = (items, by) => items.flatMap((item) => (item === '{by}' ? by.map(() => 12) : [item]));
const putHeader = (sh, row, names) => names.forEach((name, i) => sh.put(row, i + 1, name, { bold: true }));
const sheetPairs = (result, model) => model.groups.map((g, i) => [g, result.cells[i], result.cells[i].results.slice().sort((x, y) => x.p - y.p)]);
const leadCells = (g, cell, by) => [g.number, cell.species, cell.drug, cell.panel, ...by.map((k) => (k in cell.strata ? cell.strata[k] : ''))];
function valueToReport(r, kind, g) {
  if (kind === 'within') return r.sample !== null ? r.sample : T['value.within_no_sample'];
  if (kind === 'above') return '>' + fmtG(g.grid[g.grid.length - 1], 6);
  return T[kind === 'no_decision' ? 'value.no_decision' : 'value.not_determined'];
}
function reportSheet(result, model, by) {
  const sh = sheetOf(SHARED.SHEET_NAMES[0]);
  putHeader(sh, 1, expandHeader(X.report, by, { level: model.level }));
  let row = 2;
  for (const [g, cell, results] of sheetPairs(result, model)) {
    const lead = leadCells(g, cell, by);
    const tested = g.grid ? g.grid.map((x) => fmtG(x, 6)).join(T['join.comma']) : null, u = g.grid ? g.grid[g.grid.length - 1] : null;
    let lines;
    if (g.refused) {
      const first = cell.problems.length ? cell.problems[0].message : cell.reason;
      lines = [[null, null, null, null, T['value.not_analysed'], null, T['decision.refused'], null, T['next.refused'], null, first, pasteLine(g, null).text, null]];
    } else lines = results.map((r) => {
      const kind = decisionKind(r), decision = T[kind === 'no_decision' ? 'decision.no_decision.table' : 'decision.' + kind];
      const interval = kind === 'within' ? intervalText(r.interval_lower, r.interval_upper) : null;
      // the column Missing readings: the line of the group for this percentile
      const check = cell.missing_worst_case, worst = check ? check.results.find((w) => w.quantile === r.quantile) : null;
      return [r.n, r.A, r.M, r.quantile, valueToReport(r, kind, g), interval, decision, kind, shortNext(r, kind, g.u), r.report_as, r.next_step, pasteLine(g, r).text,
        worst ? missingRowText(check, worst) : null];
    });
    for (const [n, a, m, q, value, interval, decision, kind, nxt, reportAs, full, line, missing] of lines) {
      const values = lead.concat([n, a, m, tested, u, q, value, interval, decision, nxt, reportAs, full, line, missing]);
      values.forEach((item, i) => {
        const column = i + 1;
        if (item !== null && item !== undefined) sh.put(row, column, item, { wrap: column > lead.length + 9 || column === lead.length + 5, fill: column === lead.length + 9 ? XFILLS[kind] || null : null });
      });
      row++;
    }
  }
  finishSheet(sh, expandWidths(X.report_widths, by));
  return sh;
}
function distributionsSheet(result, model, by) {
  const sh = sheetOf(SHARED.SHEET_NAMES[1]);
  const concentrations = [...new Set(model.groups.filter((g) => g.dist).flatMap((g) => g.grid))].sort((x, y) => x - y);
  const first = sheetPairs(result, model).find(([g]) => g.dist !== null);
  sh.put(1, 1, first === undefined ? T['sheet.lowest_note.none'] : fill(T['sheet.lowest_note'], { low: fmtG(first[0].grid[0], 6), drug: first[1].drug }));
  const header = X.distributions.flatMap((item) => (item === '{by}' ? by.slice() : item === '{tested}' ? concentrations.map((c) => fmtG(c, 6)) : [item]));
  putHeader(sh, 2, header);
  let row = 3;
  for (const [g, cell] of sheetPairs(result, model)) {
    if (g.dist === null) continue;
    const dist = g.dist, values = leadCells(g, cell, by).concat([g.n, g.grid[g.grid.length - 1]]);
    values.forEach((item, i) => sh.put(row, i + 1, item));
    const start = values.length + 1;
    g.grid.forEach((c, j) => sh.put(row, start + concentrations.indexOf(c), dist.exact[j]));
    const tail = start + concentrations.length;
    [dist.A, dist.M, dist.pooled.reduce((s, [, , c]) => s + c, 0)].forEach((item, offset) => sh.put(row, tail + offset, item));
    row++;
  }
  finishSheet(sh, [5, 18, 12, 12, ...by.map(() => 12), 7, 9, ...concentrations.map(() => 8), 11, 14, 18], 2);
  return sh;
}
function resultsSheet(result) {
  const sh = sheetOf(SHARED.SHEET_NAMES[2]), header = CSV_COLUMNS;
  putHeader(sh, 1, header);
  // as outputs._results_sheet: no cell for None, numbers as numbers, every other value as its text (an empty text, such
  // as the panel of a table without a panel column, is an empty string cell)
  resultsRows(result).forEach((row, k) => row.forEach((v, i) => {
    if (v !== null) sh.put(k + 2, i + 1, NUMERIC_RESULT_COLUMNS.has(header[i]) ? v : resultText(header[i], v));
  }));
  finishSheet(sh, header.map((n) => Math.max(12, Math.min(40, n.length + 4))));
  return sh;
}
// the text of one row set aside (messages.note_text)
function noteText(note) {
  const T = SHARED.REPORT_TEMPLATES, v = { row: note.row, isolate: note.isolate, kept: note.kept_row, reading: note.reading, time: note.time, kept_time: note.kept_time };
  if (note.kind === 'missing') return fill(T['notes.missing'], { rows: fill(T['rows.one'], { row: note.row }) });
  if (note.kind === 'empty_first') return fill(T['notes.duplicate.lost'], v);
  if (note.kind === 'retest') return fill(T['notes.retest'], v);
  if (note.kind === 'retest_lost') return fill(T['notes.retest.lost'], v);
  if (note.kind === 'retest_same_time') return fill(T['notes.retest.same_time'], v);
  return fill(T['notes.duplicate'], v);
}
function problemsSheet(result, model, by) {
  const sh = sheetOf(SHARED.SHEET_NAMES[3]), header = expandHeader(X.problems, by);
  putHeader(sh, 1, header);
  let row = 2;
  for (const [g, cell] of sheetPairs(result, model)) {
    const entries = cell.problems.map((p) => [p.row, p.column, p.reading, p.message, p.code]).concat((cell.notes || []).map((n) => [n.row, null, n.reading, n.message, n.kind]));
    for (const entry of entries) {
      leadCells(g, cell, by).concat(entry).forEach((item, i) => { if (item !== null && item !== undefined) sh.put(row, i + 1, item, { wrap: i + 1 === header.length - 1 }); });
      row++;
    }
  }
  finishSheet(sh, expandWidths(X.problems_widths, by));
  return sh;
}
function aboutSheet(model, context) {
  const sh = sheetOf(SHARED.SHEET_NAMES[4]), readings = context.readings || {}, panels = context.panels || {};
  const header = new Map(model.header.rows.map((r) => [r.label, r.lines]));
  const values = [model.title, model.date_text, readings.name, readings.sha256, !panels.pasted ? panels.name : T['panels.typed'], panels.sha256, model.level,
    context.design_effect === undefined ? 1 : context.design_effect, model.ps.join(T['join.comma']), header.get(T['label.isolates'])[0], model.groups.length,
    model.groups.filter((g) => g.refused).length, header.has(T['label.reproduce']) ? header.get(T['label.reproduce'])[0] : null];
  let row = 1;
  X.about_rows.forEach((label, i) => {
    sh.put(row, 1, label, { bold: true });
    if (values[i] !== null && values[i] !== undefined) sh.put(row, 2, values[i], { wrap: true });
    row++;
  });
  const s = model.summary;
  if (s.decisions) {
    row++;
    sh.put(row, 1, X.about_decisions, { bold: true });
    row++;
    putHeader(sh, row, [T['decisions.col.percentile'], ...['within', 'above', 'too_few', 'above_u', 'refused'].map((k) => T['decisions.col.' + k])]);
    for (const line of s.decisions) { row++; line.forEach((item, i) => sh.put(row, i + 1, item)); }
    row++;
  }
  row++;
  sh.put(row, 1, s.work.title, { bold: true });
  if (s.work.none) sh.put(row, 2, s.work.none, { wrap: true });
  for (const remedy of s.work.groups) {
    row++;
    sh.put(row, 1, remedy.title, { bold: true });
    for (const item of remedy.items) { sh.put(row, 2, item.text, { wrap: true }); row++; }
    row--;
  }
  row += 2;
  const paste = model.paste;
  sh.put(row, 1, X.about_methods, { bold: true });
  for (const text of [paste.methods || paste.none].concat(paste.refs || [])) { sh.put(row, 2, text, { wrap: true }); row++; }
  row++;
  sh.put(row, 1, X.about_terms, { bold: true });
  row++;
  for (const [term, text] of model.terms) { sh.put(row, 1, term, { bold: true }); sh.put(row, 2, text, { wrap: true }); row++; }
  row++;
  sh.put(row, 1, X.about_note, { bold: true });
  sh.put(row, 2, model.note, { wrap: true });
  sh.widths = [30, 100, 16, 16, 16, 16];
  return sh;
}
// the results workbook of the page: the cells, number formats, fills, frozen rows, filters and document properties of
// outputs.xlsx_bytes
function resultsXlsx(result, model, context) {
  const by = (context.by_names || []).slice();
  return xlsxBytes([reportSheet(result, model, by), distributionsSheet(result, model, by), resultsSheet(result), problemsSheet(result, model, by), aboutSheet(model, context)], model.date,
    fill(T['version.line'], { version: model.version }));
}
</script>
<script id="report">
// The report: one model, three outputs (text, HTML fragment, HTML document), as report.py of the package builds and lays
// it out, from the same templates (SHARED.REPORT_TEMPLATES, TERMS, SVG_TEMPLATES, FIGURE, CSS, DOCUMENT_HEAD). Pure
// functions: for the same result and context, reportText, reportHTML and reportDocument give the bytes of render_text,
// render_html_fragment and render_html_document (tests/test_page_report.py compares them).
const T = SHARED.REPORT_TEMPLATES, SVG = SHARED.SVG_TEMPLATES, F = SHARED.FIGURE, NB = SHARED.NB;
const DONT_ORDER = ['above', 'too_few', 'unclear', 'above_u', 'within', 'no_decision'], DONT_POINTS = 3;
const SWATCH = { within: 'within', above: 'above', too_few: 'unresolved', above_u: 'unresolved', unclear: 'unresolved' };
const WIDTH = 78, RULE = '='.repeat(WIDTH), THIN = '-'.repeat(WIDTH), BRIEF_GROUPS = 12;
const BINOMIAL = pattern('binomial'), ROMAN = new Set(SHARED.ROMAN_WORDS);
const escH = escapeHtml;

// ---------- small helpers ----------
const tpl = (key, values) => { if (T[key] === undefined) throw new Error('no report template ' + key); return fill(T[key], values || {}); };
const plural = (word, count) => T[word + (count === 1 ? '.one' : '.many')];
function joinWords(items, last) {
  items = Array.from(items);
  if (items.length <= 1) return items.join('');
  return items.slice(0, -1).join(T['join.comma']) + T[last || 'join.and'] + items[items.length - 1];
}
// the line about the rows without a reading of a group (report.missing_line): the sentence of each outcome,
// one for all percentiles, or one per set of percentiles with the same sentence
function missingSentence(r) {
  const outcome = r.outcome, c = r.change;
  if (outcome === 'stays_within') return T['missing.stays_within'] + T['join.space'] + T['missing.stays_within.value'];
  if (outcome === 'stays_above') return T['missing.stays_above'];
  if (outcome === 'could_change') return tpl(c.direction === 'above' ? 'missing.could_change.within' : 'missing.could_change.above', { c: c.c, k: c.k, n: c.n, u: uText([c.U], c.unit), share: c.share.text });
  return T['missing.unresolved'];
}
function missingLine(check) {
  const sentences = new Map();
  for (const r of check.results.slice().sort((x, y) => x.p - y.p)) {
    const s = missingSentence(r);
    if (!sentences.has(s)) sentences.set(s, []);
    sentences.get(s).push(r.quantile);
  }
  const head = tpl('missing.head', { k: check.k });
  if (sentences.size === 1) return head + T['join.space'] + [...sentences.keys()][0];
  return head + T['join.space'] + [...sentences].map(([text, qs]) => tpl('missing.for', { qs: joinWords(qs), text })).join(T['join.space']);
}
// the text of the column Missing readings of the Report sheet for one result (report.missing_row_text)
const missingRowText = (check, r) => tpl('missing.head', { k: check.k }) + T['join.space'] + missingSentence(r);
const g6 = (x) => fmtG(x, 6);
const cp = (s) => Array.from(String(s));
const ljust = (s, w) => s + ' '.repeat(Math.max(0, w - codeLength(s)));
const rjust = (s, w) => ' '.repeat(Math.max(0, w - codeLength(s))) + s;
const rstripSpaces = (s) => s.replace(/ +$/, '');
function dateText(iso) {
  const [year, month, day] = iso.split('-').map(Number);
  return tpl('date', { day, month: SHARED.MONTHS[month - 1], year });
}
const levelOf = (alpha) => tpl('level', { percent: 100 * (1 - 2 * alpha) });
// HTML of a species or label with its leading binomial in italics (the first word when it is a capitalised word or an
// abbreviated genus, and the all-lower-case words after it up to a word of ROMAN_WORDS)
function italicHtml(text) {
  const m = BINOMIAL.exec(text);
  if (!m) return escH(text);
  const words = [m[1]];
  for (const word of m[2].split(' ').slice(1)) { if (ROMAN.has(word)) break; words.push(word); }
  const head = words.join(' ');
  return '<i>' + escH(head) + '</i>' + escH(text.slice(head.length));
}
function decisionKind(r) {
  if (r.decision === null) return 'no_decision';
  if (r.decision === 'within the panel') return 'within';
  if (r.decision === 'above the panel') return 'above';
  if (r.unresolved_type === 'too few isolates') return 'too_few';
  return r.advice && r.advice.reread !== null && r.advice.reread !== undefined ? 'unclear' : 'above_u';
}
function groupName(cell) {
  if (cell.label !== undefined && cell.label !== null) return cell.label;
  const parts = [cell.species, cell.drug];
  if (cell.panel) parts.push(tpl('group.panel', { panel: cell.panel }));
  for (const [k, v] of Object.entries(cell.strata)) parts.push(tpl('group.stratum', { name: k, value: v }));
  return parts.join(T['group.separator']);
}
const nameHtmlOf = (cell, text) => (cell.label !== undefined && cell.label !== null ? italicHtml(text) : italicHtml(cell.species) + escH(text.slice(cell.species.length)));
function shortName(cell) {
  if (cell.label !== undefined && cell.label !== null) return cell.label;
  const parts = [cell.species, cell.drug];
  for (const [k, v] of Object.entries(cell.strata)) parts.push(tpl('group.stratum', { name: k, value: v }));
  return parts.join(T['group.separator']);
}
// one option of the "To reproduce" line, with a space before it (shellOption of the readings block)
const optionText = (key, value) => ' ' + shellOption(T[key], value);
// the "To reproduce" line from the options of a run; it never names --report, --table or --open. Every value is written
// so that a POSIX shell and Windows pass it unchanged (shellQuote); a value that starts with - is joined to its option by
// =, and a readings file whose name starts with - is written as ./name
function reproduceLine(command) {
  const o = [], given = (v) => v !== null && v !== undefined;
  if (command.panels) o.push(optionText('reproduce.panels', command.panels));
  if (given(command.panel_name)) o.push(optionText('reproduce.panel_name', command.panel_name));
  for (const role of ['species', 'drug', 'panel']) {
    const header = (command.columns || {})[role];
    if (given(header)) o.push(optionText('reproduce.column', tpl('reproduce.column.value', { role, header })));
  }
  if (given(command.mic_column)) o.push(optionText('reproduce.mic_column', command.mic_column));
  for (const name of command.ignore || []) o.push(optionText('reproduce.ignore', name));
  if (command.wide) o.push(T['reproduce.wide']);
  for (const name of command.drug_columns || []) o.push(optionText('reproduce.drug_column', name));
  if (given(command.unit_column)) o.push(optionText('reproduce.isolate_column', command.unit_column));
  for (const name of command.by || []) o.push(optionText('reproduce.by', name));
  if (given(command.sheet)) o.push(optionText('reproduce.sheet', command.sheet));
  const ps = (command.percentiles && command.percentiles.length ? command.percentiles : SHARED.DEFAULT_PERCENTILES).slice().sort((x, y) => x - y);
  const defaults = SHARED.DEFAULT_PERCENTILES.slice().sort((x, y) => x - y);
  if (ps.length !== defaults.length || ps.some((p, i) => p !== defaults[i])) for (const p of ps) o.push(tpl('reproduce.percentile', { v: p }));
  if (command.confidence === 90) o.push(T['reproduce.confidence']);
  if ((command.design_effect === undefined ? 1 : command.design_effect) !== 1) o.push(tpl('reproduce.design_effect', { v: command.design_effect }));
  if (command.iid) o.push(T['reproduce.iid']);
  let readings = textOf(command.readings);
  if (readings.startsWith('-')) readings = tpl('reproduce.here', { name: readings });
  return tpl('reproduce.line', { readings: shellQuote(readings), options: o.join('') });
}
// the fewest isolates at which a group can be within the panel (advice.n_min), null up to NMAX
function nMin(p, alpha, d) { const t = table(p, String(alpha), d); return t.n0 <= NMAX ? t.n0 : null; }

// ---------- the distribution of a group ----------
// readings per panel cell (0: at or below the lowest concentration, k: above U): exact counts, A, M with the lowest cell
// an unclear reading may occupy, and the readings given only as a range below U (lowest and highest cell, count)
function distribution(intervals, grid) {
  const k = grid.length, [low, high] = spans(intervals, grid);
  const exact = Array(k + 1).fill(0), pooled = new Map();
  let m = 0, mLow = null;
  low.forEach((lo, i) => {
    const hi = high[i];
    if (lo === hi) exact[lo]++;
    else if (hi === k) { m++; mLow = mLow === null ? lo : Math.min(mLow, lo); }
    else { const key = lo + ',' + hi; pooled.set(key, (pooled.get(key) || 0) + 1); }
  });
  const spansList = [...pooled].map(([key, c]) => [...key.split(',').map(Number), c]).sort((x, y) => x[0] - y[0] || x[1] - y[1]);
  const covered = [...new Set(spansList.flatMap(([lo, hi]) => Array.from({ length: hi - lo + 1 }, (_, i) => lo + i)))].sort((x, y) => x - y);
  return { labels: Array.from({ length: k + 1 }, (_, j) => cellLabel(j, grid)), exact: exact.slice(0, k), A: exact[k], M: m, m_low: mLow, pooled: spansList, covered };
}

// ---------- one percentile block ----------
const uText = (grid, unit) => tpl('u', { u: grid[grid.length - 1], unit });
function intervalText(lo, hi) {
  if (lo !== null && lo.startsWith('>')) return lo;
  if (lo === null && hi === null) return T['interval.open_both'];
  if (lo === null) return tpl('interval.up_to', { hi });
  if (hi === null) return tpl('interval.open_above', { lo });
  return lo === hi ? tpl('interval.single', { lo }) : tpl('interval.both', { lo, hi });
}
const xText = (a, m, u) => { const x = a + m; return tpl((m ? 'next.x.m.' : 'next.x.') + (x === 1 ? 'one' : 'many'), { x, u }); };
// the short action: a sentence built from the advice numbers (never by parsing next_step); within: "none" of 3.0.0
function shortNext(r, kind, u) {
  const adv = r.advice, q = r.quantile;
  if (kind === 'within') return r.next_step;
  if (kind === 'above') return tpl('next.above', { u });
  if (kind === 'no_decision') return T['next.no_decision'];
  if (kind === 'too_few') {
    const projection = adv.projection;
    if (projection !== null && projection !== undefined) {
      const values = { share: projection.share, k: projection.above, q };
      return adv.extra === null ? tpl('next.too_few.projection.more', Object.assign({ limit: adv.limit }, values))
        : tpl('next.too_few.projection', Object.assign({ need: adv.need, extra: adv.extra, u }, values));
    }
    return adv.extra === null ? tpl('next.too_few.more', { n_limit: adv.limit - r.n, q }) : tpl('next.too_few', { extra: adv.extra, u, q });
  }
  if (kind === 'unclear') return tpl('next.unclear', { m: r.M, q, r: adv.reread, u });
  let text = tpl('next.above_u.panel', { x_text: xText(r.A, r.M, u), q, wider: adv.wider });
  if (adv.share_within !== null) text += tpl('next.above_u.share_within', { share: adv.share, k: adv.share_within, q });
  else if (adv.share_above !== null) text += tpl('next.above_u.share_above', { share: adv.share, k: adv.share_above, q });
  return text;
}
// two sentences are the same after case, a final full stop and white space are set aside
const sentenceKey = (s) => casefold(pySplit(String(s).split(NB).join(' ')).join(' ').replace(/\.+$/, ''));
const sameSentence = (a, b) => sentenceKey(a) === sentenceKey(b);
function checkText(rs, kind, n, u, d) {
  const a = rs[0].A, m = rs[0].M;
  const design = d !== 1 ? tpl('check.design', { d }) : '';
  const lead = tpl('check.with', { n, isolate_w: plural('isolate', n), design });
  if (kind === 'within' || kind === 'above') {
    const parts = rs.map((r, i) => tpl('check.' + kind + '.' + (i === 0 ? 'first' : 'next'), { q: r.quantile, u, w: r.advice.within_max, b: r.advice.above_min }));
    const x = kind === 'within' ? a + m : a;
    let did = x === 0 ? T['check.did.none'] : tpl('check.did', { x });
    if (kind === 'within' && m) did = tpl('check.did.m', { a, m, were_was: plural('was', m) });
    return lead + joinWords(parts) + did;
  }
  const r = rs[0], adv = r.advice;
  if (kind === 'too_few') {
    let above;
    if (adv.above_min === null) above = tpl('check.too_few.no_above', { n, isolate_w: plural('isolate', n) });
    else {
      const there = a === 0 ? T['there.none'] : a === 1 ? T['there.one'] : tpl('there.many', { a });
      above = tpl('check.too_few.above', { b: adv.above_min, u, there });
    }
    if (adv.n_min === null) return tpl('check.too_few.no_within', { limit: adv.limit, q: r.quantile, above });
    let need = '';
    const x = a + m;
    if (x > 0 && adv.need !== adv.n_min) {
      const suffix = (m ? '.m' : '') + (x === 1 ? '.one' : '');
      need = adv.need === null ? tpl('check.too_few.need.more' + suffix, { x, u, limit: adv.limit }) : tpl('check.too_few.need' + suffix, { x, u, need: adv.need });
    }
    return tpl('check.too_few', { n_min: adv.n_min, need, above });
  }
  const values = { q: r.quantile, u, w: adv.within_max, b: adv.above_min, n };
  const body = fill(T[adv.above_min !== null ? 'check.both' : 'check.both.no_above'], values);
  const did = m ? tpl('check.did.m', { a, m, were_was: plural('was', m) }) : tpl('check.did', { x: a });
  return lead + body + did;
}
function meaningText(rs, kind, n, u, level) {
  const qs = joinWords(rs.map((r) => r.quantile)), many = rs.length > 1 ? 'many' : 'one';
  if (kind === 'too_few') {
    const values = { n, isolate_w: plural('isolate', n), is_are: plural('is', n), qs }, a = rs[0].A, b = rs[0].advice.above_min;
    if (b === null || b === undefined) return tpl('meaning.too_few.no_above', values);
    return tpl('meaning.too_few.above', Object.assign({ a, is_are_a: plural('is', a), b, is_are_b: plural('is', b), u, it: T['it.' + many] }, values));
  }
  if (kind === 'unclear') {
    const m = rs[0].M, mText = m === 1 ? T['meaning.unclear.m.one'] : tpl('meaning.unclear.m.many', { m });
    return tpl('meaning.unclear.' + many, { qs, m_text: mText, u });
  }
  if (kind === 'above_u') return tpl('meaning.above_u.' + (rs[0].M ? 'm.' : '') + many, { qs, u });
  return tpl('meaning.' + kind + '.' + many, { qs, u, level });
}
function sampleLine(r, dist, unit) {
  const values = { n: r.n, a: r.A, m: r.M, q: r.quantile, unit, isolate_w: plural('isolate', r.n) };
  if (r.sample !== null) return tpl('sample.label', Object.assign({ sample: r.sample }, values));
  if (r.M || dist === null) return tpl('sample.none', values);
  return tpl('sample.none.pooled', values);
}
function projectionText(r, kind, u) {
  const adv = r.advice;
  if (kind !== 'too_few' || !adv.projection) return null;
  const values = { share: adv.projection.share, share_limit: pyRound(100 * (1 - r.p)), k: adv.projection.above, q: r.quantile, u, extra: adv.extra === null ? 0 : adv.extra };
  return fill(T[adv.extra !== null ? 'projection.too_few' : 'projection.too_few.short'], values);
}
const blockKey = (r) => { const kind = decisionKind(r); return JSON.stringify([kind, r.report_as, kind === 'above' ? null : r.next_step, kind === 'no_decision' ? r.sample : null]); };
// percentile blocks of a group: percentiles with the same kind, report_as and next_step (and, without a decision, the
// same sample value) are one block, in ascending order of the percentile; above the panel next_step is left out, and
// the block gives the next_step of each percentile
function blocksOf(results, n, u, d, dist, unit, level) {
  const order = [], merged = new Map();
  for (const r of results) { const key = blockKey(r); if (!merged.has(key)) { merged.set(key, []); order.push(key); } merged.get(key).push(r); }
  return order.map((key) => {
    const rs = merged.get(key), r = rs[0], kind = decisionKind(r);
    const block = { qs: joinWords(rs.map((x) => x.quantile)), kind, quantiles: rs.map((x) => x.quantile), head: null, report: [], decision: null, decision_text: null,
      meaning: null, check: null, projection: null, next: shortNext(r, kind, u), full: null };
    if (kind === 'within' || kind === 'above') block.head = r.report_as;
    else {
      block.head = T[kind === 'no_decision' ? 'value.no_decision' : 'value.not_determined'];
      block.report.push(sampleLine(r, dist, unit));
      if (kind !== 'no_decision') block.report.push(tpl('field', { label: T['pct.label.full'], text: r.report_as }));
    }
    if (kind !== 'no_decision') {
      Object.assign(block, { decision: T['decision.' + kind], decision_text: T['decision.text.' + kind], meaning: meaningText(rs, kind, n, u, level),
        check: checkText(rs, kind, n, u, d), projection: projectionText(r, kind, u) });
      const full = [...new Set(rs.map((x) => x.next_step))].join('; ');
      if (!sameSentence(block.next, full)) block.full = full;
    }
    block._sample = r.sample; block._M = r.M;
    return block;
  });
}
function dontOf(blocks, n, u, grid, level, dist, unit) {
  const first = new Map();
  for (const b of blocks) if (!first.has(b.kind)) first.set(b.kind, b);
  const points = [];
  for (const kind of DONT_ORDER) {
    if (!first.has(kind) || points.length === DONT_POINTS) continue;
    const b = first.get(kind), values = { q: b.qs, u, u_plain: g6(grid[grid.length - 1]), n, level };
    if (kind === 'too_few') values.sample_text = b._sample !== null ? tpl('group.dont.sample', { sample: b._sample, unit }) : T[b._M ? 'group.dont.sample.none' : 'group.dont.sample.pooled'];
    if (kind === 'unclear') values.m = b._M;
    let key = 'group.dont.' + kind;
    if (kind === 'above_u' && b._sample !== null && b._sample !== '>' + values.u_plain) { key += '.sample'; Object.assign(values, { sample: b._sample, unit }); }
    points.push(fill(T[key], values));
  }
  return points;
}

// ---------- the model (report.build_report; a table result) ----------
// context: version, date (ISO), readings {name, sha256, pasted}, panels {name, sha256, pasted, started_from} or null,
// confidence (alpha), design_effect, iid, by_names, percentiles, reader (what the reader found), declared ([panel, drug]
// pairs of the declaration as written), command (the options of the "To reproduce" line)
function reportModel(result, context) {
  const cells = result.cells, kind = 'table';
  const alpha = context.confidence === undefined ? 0.025 : context.confidence, d = context.design_effect === undefined ? 1 : context.design_effect, iid = !!context.iid;
  const level = levelOf(alpha);
  const byP = new Map();
  for (const c of cells) for (const r of c.results) byP.set(r.p, r.quantile);
  let ps = [...byP].sort((x, y) => x[0] - y[0]);
  if (!ps.length) ps = (context.percentiles && context.percentiles.length ? context.percentiles : SHARED.DEFAULT_PERCENTILES).slice().sort((x, y) => x - y).map((p) => [p, quantileName(p)]);
  const names = ps.map(([, q]) => q);
  const lead = names.includes(SHARED.LEAD_PERCENTILE) ? SHARED.LEAD_PERCENTILE : names[0];
  const qsAll = joinWords(names), reader = context.reader || {}, ng = cells.length;
  const rows = reader.rows !== undefined ? reader.rows : cells.reduce((s, c) => s + c.n_input_rows, 0);
  const model = { version: context.version, date: context.date, date_text: dateText(context.date), kind, lead, level, iid, ps: names };
  const groups = [];
  cells.forEach((cell, index) => {
    const number = index + 1, results = cell.results.slice().sort((x, y) => x.p - y.p), name = groupName(cell), grid = cell.grid;
    const unit = results.length ? results[0].unit : 'mg/L', u = grid ? uText(grid, unit) : null;
    const g = { number, name, name_html: nameHtmlOf(cell, name), short: shortName(cell), refused: cell.status === 'REFUSED', grid: grid ? grid.slice() : null, u, tested: null,
      n: cell.n, counts: null, panel_line: null, rows: null, missing_line: null, refused_line: null, dist: null, figure_notes: [], strips: [], blocks: [], dont: [] };
    g.short_html = nameHtmlOf(cell, g.short);
    if (grid) {
      g.tested = grid.length === 1 ? g6(grid[0]) : tpl('tested.range', { low: g6(grid[0]), high: g6(grid[grid.length - 1]) });
      const list = joinWords(grid.map(g6));
      g.panel_line = cell.panel ? tpl('panel.named', { panel: cell.panel, drug: cell.drug, list, u }) : tpl('panel.unnamed', { list, u });
    }
    const dups = cell.duplicates_removed;
    g.rows = reader.swin ? tpl('rows.swin', { rows: cell.n_input_rows, missing: cell.missing_readings, dups, test_w: plural('test', dups) })
      : reader.unit_column ? tpl('rows.unit', { rows: cell.n_input_rows, missing: cell.missing_readings, dups, row_w: plural('row', dups), column: reader.unit_column })
      : tpl('rows.nounit', { rows: cell.n_input_rows, missing: cell.missing_readings });
    if (g.refused) g.refused_line = T['refused.line'];
    g.missing_line = cell.missing_worst_case ? cell.missing_worst_case.line : null;
    if (results.length) {
      const r0 = results[0], n = r0.n, a = r0.A, m = r0.M;
      const values = { n, a, m, u, isolate_w: plural('isolate', n) };
      g.counts = d !== 1 ? tpl('counts.design', Object.assign({ d, ne: r0.effective_n }, values)) : fill(T.counts, values);
      if (cell.intervals && grid) {
        const dist = g.dist = distribution(cell.intervals, grid);
        if (dist.M) {
          const cellsText = joinWords(dist.labels.slice(dist.m_low), 'join.or');
          g.figure_notes.push(dist.M === 1 ? tpl('dist.unclear.one', { cells: cellsText }) : tpl('dist.unclear.many', { m: dist.M, cells: cellsText }));
        }
        for (const [lo, hi, count] of dist.pooled)
          g.figure_notes.push(lo === 0 ? tpl('dist.pooled.low', { count, hi: dist.labels[hi] }) : tpl('dist.pooled.range', { count, lo: dist.labels[lo], hi: dist.labels[hi] }));
        for (const r of results) if (r.decision !== null)
          g.strips.push({ q: r.quantile, kind: decisionKind(r), lo: r.interval_lower === null ? null : dist.labels.indexOf(r.interval_lower),
            hi: r.interval_upper === null ? null : dist.labels.indexOf(r.interval_upper), sample: r.sample === null ? null : dist.labels.indexOf(r.sample) });
      }
      g.blocks = blocksOf(results, n, u, d, g.dist, unit, level);
      g.dont = dontOf(g.blocks, n, u, grid, level, g.dist, unit);
      for (const b of g.blocks) { delete b._sample; delete b._M; }
    }
    groups.push([g, cell, results]);
  });
  model.groups = groups.map(([g]) => g);
  model.kmax = Math.max(1, ...model.groups.filter((g) => g.grid).map((g) => g.grid.length));
  // header
  const readings = context.readings || {}, panels = context.panels, header = [];
  const lines = [tpl(readings.pasted ? 'readings.pasted' : 'readings.file', { name: readings.name || '', rows, row_w: plural('row', rows), groups: ng, group_w: plural('group', ng) })];
  if (readings.sha256) lines.push(tpl(readings.pasted ? 'sha.text' : 'sha.file', { sha: readings.sha256 }));
  header.push({ label: T['label.readings'], lines });
  if (panels) {
    let plines;
    if (panels.pasted) plines = [panels.started_from ? tpl('panels.edited', { name: panels.started_from }) : T['panels.typed']];
    else { plines = [tpl('panels.file', { name: panels.name })]; if (panels.sha256) plines.push(tpl('sha.file', { sha: panels.sha256 })); }
    header.push({ label: T['label.panels'], lines: plines });
  }
  const tested = testedLines(groups);
  if (tested.length) header.push({ label: T['label.tested'], lines: tested });
  if ((reader.columns !== undefined && reader.columns !== null) || reader.swin) header.push({ label: T['label.columns'], lines: [columnsLine(reader)] });
  const design = d !== 1 ? tpl('settings.d', { d }) : T['settings.d1'];
  header.push({ label: T['label.settings'], lines: [tpl('settings', { level, design, qs: qsAll })] });
  header.push({ label: T['label.isolates'], lines: [!iid ? T['isolates.not_declared'] : d !== 1 ? tpl('isolates.declared.design', { d }) : T['isolates.declared']] });
  if (context.command) header.push({ label: T['label.reproduce'], lines: [reproduceLine(context.command)] });
  header.push({ label: T['label.software'], lines: [tpl('software', { version: context.version })] });
  model.header = { subtitle: tpl('subtitle.' + (names.length === 1 ? 'one' : 'many'), { qs: qsAll }), rows: header };
  model.title = tpl('document.title', { name: readings.name || '', date: model.date_text });
  model.summary = summaryOf(model, groups, iid, rows, lead, names, level);
  model.problems = problemsOf(groups);
  model.notes = notesOf(groups, reader);
  model.terms = termsOf(ps, lead, level, alpha, d, model.groups.some((g) => g.missing_line !== null));
  model.paste = pasteOf(groups, iid, names, level, d, context.version);
  model.record = { lines: recordOf(reader, context, groups) };
  model.note = SHARED.NOTE;
  return model;
}
function testedLines(groups) {
  const panels = new Map(), seen = new Set();
  for (const [g, cell] of groups) {
    const key = JSON.stringify([pyKey(cell.panel), pyKey(cell.drug)]);
    if (g.grid && !seen.has(key)) {
      seen.add(key);
      if (!panels.has(cell.panel)) panels.set(cell.panel, []);
      panels.get(cell.panel).push(tpl('tested.drug', { drug: cell.drug, list: g.grid.map(g6).join(T['join.space']), u: g6(g.grid[g.grid.length - 1]) }));
    }
  }
  return [...panels].map(([p, d]) => (p ? tpl('tested.line', { panel: p, drugs: d.join(T['join.comma']) }) : tpl('tested.line.nopanel', { drugs: d.join(T['join.comma']) })));
}
const normalisedRole = (name) => casefold(pySplit(String(name).replace(/_/g, ' ')).join(' '));
function columnsLine(reader) {
  if (reader.swin) return swinColumnsLine(reader);
  const columns = reader.columns, parts = [];
  for (const role of SHARED.ROLES) {
    const header = columns[role];
    if (header !== undefined && header !== null) parts.push(normalisedRole(header) === role ? header : tpl('columns.as', { header, role: T['role.' + role] }));
  }
  let text = parts.join(T['join.comma']);
  if (reader.wide) text += tpl('columns.wide', { names: joinWords(reader.drug_columns || []) });
  if (!('panel' in columns)) text += reader.panel_name !== null && reader.panel_name !== undefined ? tpl('columns.panel_name', { name: reader.panel_name }) : T['columns.nopanel'];
  if (reader.by && reader.by.length) text += tpl('columns.split', { names: joinWords(reader.by) });
  if (reader.unit_column) text += tpl('columns.unit', { name: reader.unit_column });
  if (reader.unused && reader.unused.length) text += tpl('columns.unused', { names: joinWords(reader.unused) });
  const title = reader.title_rows || 0;
  if (title) text += title === 1 ? tpl('columns.title_rows.one', { header: title + 1 }) : tpl('columns.title_rows.many', { last: title, header: title + 1 });
  return text;
}
// the Columns line of a Sensititre SWIN export: layout, encoding, separator and the columns of the first row
function swinColumnsLine(reader) {
  const s = reader.swin, at = s.positions;
  const values = { encoding: s.encoding === 'pasted' ? T['source.pasted'] : SHARED.SWIN.encodings[s.encoding], separator: T['separator.' + s.separator], isolate: at.isolate, species: at.species, time: at.time };
  return s.layout === 'extended' ? tpl('columns.swin.extended', Object.assign(values, { panel: at.panel })) : tpl('columns.swin.compact', Object.assign(values, { name: reader.panel_name }));
}
const leadResult = (results, lead) => results.find((r) => r.quantile === lead) || (results.length ? results[0] : null);
function summaryOf(model, groups, iid, rows, lead, names, level) {
  const ng = groups.length, refused = groups.filter(([g]) => g.refused).length, analysed = ng - refused;
  let sentence;
  if (refused === ng) sentence = ng === 1 ? tpl('summary.all_refused.one', { rows, row_w: plural('row', rows) }) : tpl('summary.all_refused.many', { groups: ng, rows, row_w: plural('row', rows) });
  else if (refused) sentence = tpl('summary.some_refused', { analysed, groups: ng, rows, row_w: plural('row', rows), refused });
  else sentence = tpl(!iid ? 'summary.no_iid' : 'summary.all', { groups: ng, group_w: plural('group', ng), rows, row_w: plural('row', rows) });
  const summary = { sentence, decisions: null, lead_rows: [], overview: null, work: null, dont: analysed && !iid ? [T['dont.no_iid']] : [] };
  if (iid && ng > 1 && analysed) {
    summary.decisions = names.map((q) => {
      const counts = {};
      for (const [, , results] of groups) for (const r of results) if (r.quantile === q) { const k = decisionKind(r); counts[k] = (counts[k] || 0) + 1; }
      const c = (k) => counts[k] || 0;
      return [q, c('within'), c('above'), c('too_few'), c('above_u') + c('unclear'), refused];
    });
  }
  const overview = [];
  for (const [g, cell, results] of groups) {
    const row = { number: g.number, name: g.name, name_html: g.name_html, tested: g.tested, undeclared: cell.reason === 'PANEL_NOT_DECLARED', n: null, A: null, M: null, kind: 'refused', value: T['value.not_analysed'], sample: null,
      interval: null, decision: T['decision.refused'], next: T['next.refused'], value_text: T['value.not_analysed'] };
    if (!g.refused) {
      const r = leadResult(results, lead), k = decisionKind(r);
      Object.assign(row, { n: r.n, A: r.A, M: r.M, kind: k, decision: T['decision.' + k], next: shortNext(r, k, g.u) });
      if (k === 'no_decision') Object.assign(row, { decision: T['decision.no_decision.table'], next: T['next.no_decision.short'] });
      if (k === 'within') {
        row.value = r.sample !== null ? r.sample : T['value.within_no_sample'];
        row.interval = intervalText(r.interval_lower, r.interval_upper);
        row.value_text = r.report_as;
      } else if (k === 'above') {
        row.value = '>' + g6(g.grid[g.grid.length - 1]);
        row.value_text = r.report_as;
      } else {
        row.value = row.value_text = T[k === 'no_decision' ? 'value.no_decision' : 'value.not_determined'];
        row.sample = r.sample !== null ? tpl('value.sample.short', { q: r.quantile, sample: r.sample, n: r.n }) : tpl('value.sample.none', { n: r.n });
      }
      if (k !== 'no_decision' && g.dist !== null) {
        const strip = g.strips.find((s) => s.q === r.quantile);
        overview.push({ number: g.number, short: g.short, short_html: g.short_html, k: g.grid.length, labels: g.dist.labels, strip, kind: k, decision: T['decision.' + k],
          interval: intervalText(r.interval_lower, r.interval_upper) });
      }
    }
    summary.lead_rows.push(row);
  }
  summary.overview = iid && overview.length ? overview : null;
  summary.work = workOf(groups);
  return summary;
}
function workOf(groups) {
  const keys = ['missing', 'isolates', 'panel', 'reread', 'declare', 'fix'], remedies = Object.fromEntries(keys.map((k) => [k, []]));
  for (const [g, cell, results] of groups) {
    if (g.refused) { remedies.fix.push(['group', g, null, T['work.fix.item']]); continue; }
    const per = Object.fromEntries(keys.map((k) => [k, []]));
    const check = cell.missing_worst_case;
    if (check) for (const w of check.results.slice().sort((x, y) => x.p - y.p)) if (w.outcome === 'could_change') per.missing.push([w.quantile, tpl('work.missing.item', { k: check.k })]);
    for (const r of results) {
      const k = decisionKind(r), adv = r.advice;
      if (k === 'too_few') {
        const projection = adv.projection;
        let text;
        if (projection !== null && projection !== undefined) text = tpl('work.isolates.projection', { more: projection.above - r.n, k: projection.above, u: g.u, share: projection.share });
        else if (adv.extra !== null) text = tpl('work.isolates.extra', { extra: adv.extra, need: adv.need, u: g.u });
        else text = tpl('work.isolates.more', { n_limit: adv.limit - r.n });
        per.isolates.push([r.quantile, text]);
      } else if (k === 'above_u') {
        per.panel.push([r.quantile, tpl('work.panel.retest', { x_text: xText(r.A, r.M, g.u) })]);
        const [key, total, share] = adv.share_within !== null ? [r.M ? 'work.isolates.share.m' : 'work.isolates.share', adv.share_within, adv.share]
          : ['work.isolates.share', adv.share_above, r.A / r.n];
        if (total !== null) per.isolates.push([r.quantile, tpl(key, { more: total - r.n, k: total, u: g.u, share })]);
      } else if (k === 'unclear') per.reread.push([r.quantile, tpl('work.reread.item', { m: r.M })]);
      else if (k === 'no_decision') per.declare.push([r.quantile, T['work.declare.item']]);
    }
    for (const key of keys) {
      const merged = new Map();
      for (const [q, text] of per[key]) { if (!merged.has(text)) merged.set(text, []); merged.get(text).push(q); }
      for (const [text, qs] of merged) remedies[key].push(['item', g, joinWords(qs), text]);
    }
  }
  const out = [];
  for (const key of keys) {
    if (!remedies[key].length) continue;
    const lines = remedies[key].map(([form, g, qs, text]) => {
      if (form === 'group') return { text: tpl('work.item.group', { number: g.number, name: g.short, text }), html: escH(tpl('work.item.group', { number: g.number, name: '\u0000', text })).replace('\u0000', g.short_html) };
      return { text: tpl('work.item', { number: g.number, name: g.short, qs, text }), html: escH(tpl('work.item', { number: g.number, name: '\u0000', qs, text })).replace('\u0000', g.short_html) };
    });
    out.push({ title: T['work.' + key], items: lines });
  }
  return { title: T['work.title'], groups: out, none: out.length ? null : T['work.none'] };
}
// problem records as entries: rows with the same code, column and reading are one entry; at most SHOWN_PROBLEMS entries
// per code, then the number of further problems with that code
const ROW_ONLY = ['MISSING_SPECIES_OR_DRUG', 'MISSING_STRATUM'];
function entriesOf(records) {
  const order = [], grouped = new Map();
  records.forEach((rec, i) => {
    const key = rec.row !== null ? JSON.stringify([rec.code, rec.column, rec.reading]) : 'record ' + i;
    if (!grouped.has(key)) { grouped.set(key, []); order.push(key); }
    grouped.get(key).push(rec);
  });
  const out = [], shownCount = new Map(), hidden = new Map();
  for (const key of order) {
    const recs = grouped.get(key), code = recs[0].code;
    if ((shownCount.get(code) || 0) >= SHARED.SHOWN_PROBLEMS) { hidden.set(code, (hidden.get(code) || 0) + recs.length); continue; }
    shownCount.set(code, (shownCount.get(code) || 0) + 1);
    let text = recs[0].message;
    if (recs.length > 1) {
      const column = ROW_ONLY.includes(code) ? null : recs[0].column, prefix = where(recs[0].row, column);
      const body = text.startsWith(prefix) ? text.slice(prefix.length) : text;
      const rows = recs.map((x) => x.row), shownRows = rows.slice(0, SHARED.LISTED_ROWS);
      text = whereRows(shownRows, column, rows.length - shownRows.length) + body;
    }
    out.push(text);
  }
  for (const [, k] of hidden) out.push(tpl('problems.more', { k }));
  return out;
}
function problemsOf(groups) {
  const refused = groups.filter(([g]) => g.refused);
  const problems = { none: null, count: null, groups: [] };
  if (!refused.length) {
    problems.none = T[groups.some(([, cell]) => cell.notes && cell.notes.length) ? 'problems.none.notes' : 'problems.none.table'];
    return problems;
  }
  const k = refused.length;
  const rowProblems = new Set(refused.flatMap(([g, cell]) => cell.problems.filter((p) => p.row !== null).map((p) => g.number + ':' + p.row))).size;
  problems.count = rowProblems ? tpl('problems.count', { refused: k, group_w: plural('group', k), rows: rowProblems, row_w: plural('row', rowProblems) })
    : tpl('problems.count.group', { refused: k, group_w: plural('group', k) });
  for (const [g, cell] of refused) {
    const bad = new Set(cell.problems.filter((p) => p.row !== null).map((p) => p.row)).size;
    let others = null;
    if (bad) { const rest = groupRows(cell) - bad; if (rest > 0) others = rest === 1 ? T['problems.others.one'] : tpl('problems.others.many', { k: rest }); }
    problems.groups.push({ title: tpl('problems.group', { name: g.name }), title_html: escH(tpl('problems.group', { name: '\u0000' })).replace('\u0000', g.name_html),
      messages: entriesOf(cell.problems), others, code: tpl('problems.code', { code: cell.reason }) });
  }
  return problems;
}
function rowsText(rows) {
  const listedRows = rows.slice(0, SHARED.LISTED_ROWS).map((r) => intText(r));
  if (rows.length === 1) return tpl('rows.one', { row: rows[0] });
  if (rows.length > SHARED.LISTED_ROWS) return tpl('rows.many', { list: tpl('rows.more', { list: listedRows.join(T['join.comma']), k: rows.length - listedRows.length }) });
  return tpl('rows.many', { list: joinWords(listedRows) });
}
// report._group_rows: the rows of a group; n_input_rows counts an isolate refused with RETEST_ORDER_UNKNOWN once (one
// problem per isolate, as the reason "RETEST_ORDER_UNKNOWN:k" says), each of its rows has a record and is counted here
function groupRows(cell) {
  const retests = new Set((cell.problems || []).filter((p) => p.code === 'RETEST_ORDER_UNKNOWN').map((p) => p.row));
  if (!retests.size) return cell.n_input_rows;
  const counts = new Map(cell.reason.split(', ').map((part) => part.split(':')));
  return cell.n_input_rows - Number(counts.get('RETEST_ORDER_UNKNOWN')) + retests.size;
}
// a column not used that may name the isolates (the reader's isolate_hints): what to add so that each isolate is counted
// once, and the first value that repeats within a group, with its rows
function isolateNotes(reader, groups) {
  const out = [];
  for (const hint of reader.isolate_hints || []) {
    let text = tpl('notes.isolate', { column: hint.column, option: shellOption(T['reproduce.isolate_column'], hint.column) }), html = escH(text);
    if (hint.value !== null) {
      const g = groups[hint.group][0], rows = hint.rows, listedRows = rows.slice(0, SHARED.LISTED_ROWS).map((r) => intText(r));
      const values = { value: hint.value, rows: tpl('notes.isolate.rows', { list: rows.length === listedRows.length ? joinWords(listedRows) : tpl('rows.more', { list: listedRows.join(T['join.comma']), k: rows.length - listedRows.length }) }),
        times: rows.length === 2 ? T['notes.isolate.twice'] : tpl('notes.isolate.times', { k: rows.length }) };
      text += tpl('notes.isolate.repeat', Object.assign({ group: g.short }, values));
      // every U+0000 is replaced, as str.replace does (a value of the column may hold one)
      html += escH(tpl('notes.isolate.repeat', Object.assign({ group: '\u0000' }, values))).split('\u0000').join(g.short_html);
    }
    out.push({ text, html });
  }
  return out;
}
// the kinds of rows set aside that are listed one per row, in this order (the rows without a reading follow in one line)
const NOTE_KINDS = ['duplicate', 'empty_first', 'retest', 'retest_lost', 'retest_same_time'];
function notesOf(groups, reader) {
  const out = [];
  for (const [g, cell] of groups) {
    const notes = cell.notes || [];
    if (!notes.length) continue;
    const lines = [];
    for (const kind of NOTE_KINDS) {
      const items = notes.filter((n) => n.kind === kind);
      for (const n of items.slice(0, SHARED.LISTED_ROWS)) lines.push(noteText(n));
      if (items.length > SHARED.LISTED_ROWS) lines.push(tpl('notes.more', { k: items.length - SHARED.LISTED_ROWS }));
    }
    const missing = notes.filter((n) => n.kind === 'missing').map((n) => n.row);
    if (missing.length) lines.push(tpl('notes.missing', { rows: rowsText(missing) }));
    out.push({ title: tpl('notes.group', { name: g.name }), title_html: escH(tpl('notes.group', { name: '\u0000' })).replace('\u0000', g.name_html), lines });
  }
  return { none: out.length ? null : T['notes.none'], groups: out, isolate: isolateNotes(reader, groups) };
}
function termsOf(ps, lead, level, alpha, d, missing) {
  const mins = ps.map(([p, q], i) => {
    const n = nMin(p, alpha, d), key = (i === 0 ? 'minimum.first' : 'minimum.next') + (n === null ? '.none' : '');
    return tpl(key, { n: n !== null ? n : 0, q, limit: NMAX });
  });
  const leadP = ps.find(([, q]) => q === lead)[0];
  const values = { level, share: tpl('share.limit', { share: 100 * (1 - leadP) }), lead, minimums: joinWords(mins), design: d !== 1 ? tpl('terms.design.more', { d }) : '' };
  return SHARED.TERMS.filter(([term]) => !(SHARED.TERMS_WITH_DESIGN_EFFECT.includes(term) && d === 1) && !(SHARED.TERMS_WITH_MISSING.includes(term) && !missing))
    .map(([term, text]) => [fill(term, values), fill(text, values)]);
}
function pasteOf(groups, iid, names, level, d, version) {
  const analysed = groups.filter(([g]) => !g.refused);
  const paste = { methods: null, refs: null, lines: [], none: null };
  if (!analysed.length) { paste.none = T['paste.none']; return paste; }
  if (iid) {
    const who = d !== 1 ? tpl('paste.methods.design', { d }) : T['paste.methods.iid'];
    paste.methods = tpl('paste.methods', { qs: joinWords(names), was_were: plural('was', names.length), level, who });
    paste.refs = [T['paste.ref1'], tpl('paste.ref2', { version })];
  } else paste.methods = T['paste.methods.none'];
  for (const [g, , results] of groups) {
    if (g.refused) { paste.lines.push(pasteLine(g, null)); continue; }
    for (const r of results) paste.lines.push(pasteLine(g, r));
  }
  return paste;
}
function pasteLine(g, r) {
  if (r === null) return { text: tpl('paste.line.refused', { name: g.name }), html: escH(tpl('paste.line.refused', { name: '\u0000' })).replace('\u0000', g.name_html) };
  const k = decisionKind(r), values = { n: r.n, a: r.A, m: r.M, q: r.quantile, unit: r.unit };
  let template;
  if (k === 'no_decision') {
    values.sample_text = r.sample !== null ? tpl('paste.sample', { sample: r.sample, unit: r.unit }) : T['paste.sample.none'];
    template = T['paste.line.no_decision'];
  } else {
    let phrase;
    if (k === 'within' || k === 'above') phrase = tpl('phrase.' + k, { q: r.quantile, report_as: r.report_as });
    else if (k === 'too_few') {
      const adv = r.advice, need = adv.need !== null ? tpl('phrase.need', { n: adv.need }) : tpl('phrase.need.more', { n: adv.limit });
      const sample = r.sample !== null ? tpl('phrase.too_few.sample', { sample: r.sample, unit: r.unit }) : '';
      phrase = tpl('phrase.too_few', { q: r.quantile, need, sample });
    } else if (k === 'above_u') phrase = tpl('phrase.above_u', { q: r.quantile, a: r.A, n: r.n, u: g.u });
    else phrase = tpl('phrase.unclear', { q: r.quantile, m: r.M });
    values.phrase = phrase;
    template = T['paste.line'];
  }
  return { text: fill(template, Object.assign({}, values, { name: g.name })), html: escH(fill(template, Object.assign({}, values, { name: '\u0000' }))).replace('\u0000', g.name_html) };
}
function recordOf(reader, context, groups) {
  const lines = [];
  const by = reader.by && reader.by.length ? tpl('record.grouping.by', { names: joinWords(reader.by) }) : '';
  const unit = reader.swin ? T['record.unit.swin'] : reader.unit_column ? tpl('record.unit.yes', { name: reader.unit_column }) : T['record.unit.no'];
  lines.push(tpl('record.grouping', { by, unit }));
  const used = new Set(groups.map(([, cell]) => JSON.stringify([pyKey(cell.panel), pyKey(cell.drug)])));
  const unused = (context.declared || []).filter(([p, dr]) => !used.has(JSON.stringify([pyKey(p), pyKey(dr)])));
  if (unused.length) lines.push(tpl('record.declared_unused', { pairs: joinWords(unused.map(([p, dr]) => (p ? tpl('record.pair', { drug: dr, panel: p }) : tpl('record.pair.nopanel', { drug: dr })))) }));
  lines.push(tpl('record.date', { date: dateText(context.date) }));
  return lines;
}

// ---------- figures (integer geometry) ----------
const ceilDiv = (a, b) => -Math.floor(-a / b);
function niceTop(ymax) {
  for (let base = 1; ; base *= 10) for (const step of [base, 2 * base, 5 * base]) if (ceilDiv(ymax, step) <= F.MAX_STEPS) return [step, ceilDiv(ymax, step) * step];
}
const svg = (key, values) => fill(SVG[key], values);
const svgText = (x, y, text, size, anchor) => svg('text', { x, y, text, size, anchor: anchor || 'middle' });
function stripSvg(out, strip, left, slot, y, k, right) {
  const lo = strip.lo, hi = strip.hi, h = F.BOX_H;
  const xa = lo === null ? left + 2 : left + lo * slot + 2, xb = hi === null ? right - 2 : left + (hi + 1) * slot - 2;
  out.push(svg('rect', { x: xa, y, w: xb - xa, h, fill: F.fill[strip.kind] }));
  const mid = y + floorDiv(h, 2);
  if (lo === null || lo === 0) out.push(svg('triangle', { x1: xa, y1: y, x2: xa - F.ARROW, y2: mid, x3: xa, y3: y + h }));
  if (hi === null || hi === k) out.push(svg('triangle', { x1: xb, y1: y, x2: xb + F.ARROW, y2: mid, x3: xb, y3: y + h }));
  if (strip.sample !== null) {
    const cx = left + strip.sample * slot + floorDiv(slot, 2);
    out.push(svg('triangle', { x1: cx - F.TRI_W, y1: y + h + F.TRI_H, x2: cx + F.TRI_W, y2: y + h + F.TRI_H, x3: cx, y3: y + h }));
  }
}
function figureSvg(group, kmax, level) {
  const dist = group.dist, labels = dist.labels, exact = dist.exact, a = dist.A, m = dist.M, k = labels.length - 1;
  const s = Math.min(F.S, floorDiv(F.AVAIL, kmax)), xU = F.LEFT + kmax * s, x0 = xU - k * s, x1 = xU + s, width = x1 + F.GUTTER;
  const topY = F.TOP, base = F.TOP + F.H;
  const ymax = Math.max(...exact, ...dist.pooled.map(([, , c]) => c), a + m, 1);
  const [step, top] = niceTop(ceilDiv(ymax * 11, 10));
  const bar = (count) => (count === 0 ? 0 : Math.max(1, floorDiv(count * F.H, top)));
  const strips = group.strips, yStrips = base + F.STRIP_GAP;
  const height = strips.length ? yStrips + F.PITCH * strips.length : base + F.EMPTY_BOTTOM;
  const size = F.size, small = F.size_small;
  const qs = joinWords(strips.map((x) => x.q)) || group.blocks[0].qs;
  const out = [svg('open', { cls: 'pm-fig', w: width, h: height, font: F.font, label: tpl('fig.aria', { name: group.name, level, qs }) })];
  const rowY = topY - F.COUNT_ROW;
  out.push(svgText(x0 - F.LABEL_GAP, rowY, T['fig.axis.isolates'], size, 'end'));
  for (let j = 0; j < k; j++) if (!(exact[j] === 0 && dist.covered.includes(j))) out.push(svgText(x0 + j * s + floorDiv(s, 2), rowY, intText(exact[j]), size));
  if (m) out.push(svgText(xU + 5, rowY, tpl('fig.am', { a, m }), size, 'start'));
  else out.push(svgText(xU + floorDiv(s, 2), rowY, intText(a), size));
  out.push(svgText(xU, F.U_LABEL_Y, tpl('fig.u', { u: group.u }), size));
  out.push(svg('rect', { x: x0, y: topY, w: x1 - x0, h: F.H, fill: 'none' }));
  for (let v = 0; v <= top; v += step) {
    const y = base - floorDiv(v * F.H, top);
    out.push(svg('line', { x1: x0 - F.TICK, y1: y, x2: x0, y2: y, sw: '1' }));
    out.push(svgText(x0 - F.TICK_LABEL_DX, y + 4, intText(v), small, 'end'));
  }
  for (const [lo, hi, count] of dist.pooled) {
    const xa = x0 + lo * s + F.POOLED_INSET, xb = x0 + (hi + 1) * s - F.POOLED_INSET, h = bar(count);
    out.push(svg('rect.pooled', { x: xa, y: base - h, w: xb - xa, h }));
    const label = tpl('fig.pooled.label', { c: count });
    if (xb - xa >= F.POOLED_TEXT_MIN) out.push(svgText(floorDiv(xa + xb, 2), base - floorDiv(h, 2) + 4, label, small));
    else out.push(svgText(floorDiv(xa + xb, 2), base - h - 4, label, small));
  }
  const inset = F.BAR_INSET;
  for (let j = 0; j < k; j++) {
    if (exact[j]) { const h = bar(exact[j]); out.push(svg('rect', { x: x0 + j * s + inset, y: base - h, w: s - 2 * inset, h, fill: '#fff' })); }
    out.push(svgText(x0 + j * s + floorDiv(s, 2), base + F.AXIS_LABEL_DY, labels[j], size));
  }
  const hA = bar(a), hAM = bar(a + m);
  if (a) out.push(svg('rect', { x: xU + inset, y: base - hA, w: s - 2 * inset, h: hA, fill: F.dark }));
  if (m) out.push(svg('rect', { x: xU + inset, y: base - hAM, w: s - 2 * inset, h: hAM - hA, fill: 'url(#pm-hatch)' }));
  out.push(svgText(xU + floorDiv(s, 2), base + F.AXIS_LABEL_DY, labels[k], size));
  out.push(svgText(x0 - F.LABEL_GAP, base + F.AXIS_LABEL_DY, T['fig.axis.unit'], size, 'end'));
  out.push(svg('line.u', { x1: xU, y1: F.U_LINE_TOP, x2: xU, y2: height - 2 }));
  strips.forEach((strip, i) => {
    const y = yStrips + F.PITCH * i;
    out.push(svgText(x0 - F.LABEL_GAP - F.ARROW, y + 9, strip.q, size, 'end'));
    stripSvg(out, strip, x0, s, y, k, x1);
  });
  out.push(SVG.close);
  return out.join('');
}
function overviewSvg(row, kmax, level) {
  const k = row.k, s = Math.min(F.S2, floorDiv(F.AVAIL, kmax)), xU = F.X02 + kmax * s, x0 = xU - k * s, x1 = xU + s;
  const width = x1 + F.OV_GUTTER, height = F.OV_H;
  const out = [svg('open', { cls: 'pm-ovfig', w: width, h: height, font: F.font, label: tpl('overview.aria', { level, q: row.strip.q, name: row.short }) })];
  const lineY = F.OV_LINE_Y;
  out.push(svg('line', { x1: x0, y1: lineY, x2: xU, y2: lineY, sw: '0.8' }));
  for (let j = 0; j < k; j++) { const cx = x0 + j * s + floorDiv(s, 2); out.push(svg('line', { x1: cx, y1: lineY - F.OV_TICK, x2: cx, y2: lineY + F.OV_TICK, sw: '0.8' })); }
  stripSvg(out, row.strip, x0, s, F.OV_BOX_Y, k, x1);
  const labels = row.labels;
  if (k > 2) out.push(svgText(x0 + 1, F.OV_LABEL_Y, labels[0].replace(/≤/g, ''), F.size_overview, 'start'));
  out.push(svgText(xU - 2, F.OV_LABEL_Y, labels[k - 1], F.size_overview, 'end'));
  out.push(svg('line.u', { x1: xU, y1: 0, x2: xU, y2: height }));
  out.push(SVG.close);
  return out.join('');
}

// ---------- text ----------
const cutWord = (word, width) => { const c = cp(word), out = []; for (let i = 0; i < c.length; i += width) out.push(c.slice(i, i + width).join('')); return out; };
// greedy wrapping on plain spaces; the no-break space joins words and becomes a space afterwards; a word longer than
// the line is broken; lengths in code points
function wrap(text, first, rest, width) {
  first = first === undefined ? '' : first; rest = rest === undefined || rest === null ? first : rest; width = width === undefined ? WIDTH : width;
  text = text.replace(/\r\n/g, ' ').replace(/[\r\n\t]/g, ' ');
  const lines = [];
  let cur = first, empty = true;
  for (const word of text.split(' ')) {
    if (word === '') continue;
    let cand = cur + (empty ? '' : ' ') + word;
    if (codeLength(cand) > width && !empty) { lines.push(cur); cur = rest; empty = true; cand = cur + word; }
    if (codeLength(cand) > width) {
      const pieces = cutWord(word, width - codeLength(cur));
      for (const piece of pieces.slice(0, -1)) lines.push(cur + piece);
      cand = cur + pieces[pieces.length - 1];
    }
    cur = cand; empty = false;
  }
  lines.push(cur);
  return lines.map((line) => rstripSpaces(line.split(NB).join(' ')));
}
const fieldText = (label, text, indent, hang) => wrap(tpl('field', { label, text }), ' '.repeat(indent === undefined ? 4 : indent), ' '.repeat(hang === undefined ? 6 : hang));
// how many words of each heading of the text Decisions table stand on each of its lines (the last line takes the rest)
const HEAD_WORDS = [[1, 2], [1, 2], [1, 2, 1], [1, 1, 2], [1]];
function headLines(text, shape) {
  const words = text.split(' '), out = [];
  let i = 0;
  for (const count of shape.slice(0, -1)) { out.push(words.slice(i, i + count).join(' ')); i += count; }
  return out.concat([words.slice(i).join(' ')]);
}
function decisionsText(rows) {
  const keys = ['decisions.col.within', 'decisions.col.above', 'decisions.col.too_few', 'decisions.col.above_u', 'decisions.col.refused'];
  const heads = keys.map((key, i) => headLines(T[key], HEAD_WORDS[i])), widths = [11, 11, 13, 13, 7], first = 17;
  const depth = Math.max(...heads.map((h) => h.length)), out = [];
  for (let i = 0; i < depth; i++) {
    let line = ' '.repeat(first);
    heads.forEach((h, c) => { const j = i - (depth - h.length); line += ljust(j >= 0 ? h[j] : '', widths[c]); });
    out.push(rstripSpaces(line));
  }
  for (const r of rows) {
    let line = ljust('  ' + r[0], first);
    r.slice(1).forEach((v, c) => { line += ljust(intText(v), widths[c]); });
    out.push(rstripSpaces(line));
  }
  return out;
}
function countRows(dist) {
  const labels = dist.labels, exact = dist.exact, k = labels.length - 1;
  const cols = [];
  for (let j = 0; j < k; j++) cols.push([labels[j], exact[j] === 0 && dist.covered.includes(j) ? '' : intText(exact[j])]);
  cols.push(['|', '|'], [labels[k], intText(dist.A)]);
  if (dist.M) cols.push([T['dist.label.unclear'], intText(dist.M)]);
  const head = [T['dist.label.mic'], T['dist.label.isolates']], lw = Math.max(...head.map(codeLength));
  const flush = (chunk) => {
    let a = '  ' + ljust(head[0], lw), b = '  ' + ljust(head[1], lw);
    for (const [lab, val] of chunk) {
      const w = Math.max(codeLength(lab), codeLength(val));
      a += lab === '|' ? ' |' : '  ' + rjust(lab, w);
      b += lab === '|' ? ' |' : '  ' + rjust(val, w);
    }
    return [rstripSpaces(a), rstripSpaces(b)];
  };
  let lines = [], chunk = [], width = 2 + lw;
  for (const [lab, val] of cols) {
    const add = lab === '|' ? 2 : 2 + Math.max(codeLength(lab), codeLength(val));
    if (width + add > WIDTH && chunk.length) { lines = lines.concat(flush(chunk)); chunk = []; width = 2 + lw; }
    chunk.push([lab, val]); width += add;
  }
  return lines.concat(flush(chunk));
}
// report.render_text: the report as plain text (LF line ends, at most 78 columns, no tabs, a line end at the end; a
// character XML cannot hold is U+FFFD, as in the workbook)
function reportText(model, brief) {
  let out = [];
  const left = tpl('title.text', { version: model.version });
  out.push(left + ' '.repeat(Math.max(1, WIDTH - codeLength(left) - codeLength(model.date_text))) + model.date_text);
  for (const row of model.header.rows) {
    out = out.concat(wrap(tpl('field', { label: row.label, text: row.lines[0] }), '', '  '));
    for (const line of row.lines.slice(1)) out = out.concat(wrap(line, '  ', '  '));
  }
  const s = model.summary;
  out.push('', RULE, T['section.summary.text']);
  out = out.concat(wrap(s.sentence));
  if (s.decisions) out = out.concat(['', T['decisions.title.text']], decisionsText(s.decisions));
  out.push('', T['lead.title.text'].replace('{Q}', model.lead.toUpperCase()));
  if (brief) out = out.concat(wrap(T['lead.brief']));
  else {
    for (const row of s.lead_rows) {
      let head;
      if (!row.tested) head = tpl(row.undeclared ? 'lead.text.head.undeclared' : 'lead.text.head.name', { number: row.number, name: row.name });
      else if (row.kind === 'refused') head = tpl('lead.text.head.refused', { number: row.number, name: row.name, tested: row.tested });
      else head = tpl('lead.text.head', { number: row.number, name: row.name, n: row.n, a: row.A, m: row.M, tested: row.tested });
      out = out.concat(wrap(head, '  ', '     '));
      const value = row.value_text;
      if (codeLength(value) <= 36) out.push(rstripSpaces(('     ' + ljust(value, 38) + row.decision).split(NB).join(' ')));
      else { out = out.concat(wrap(value, '     ', '     ')); out.push('     ' + row.decision); }
      if (row.sample) out = out.concat(wrap(row.sample, '     ', '     '));
      if (['too_few', 'above_u', 'unclear', 'no_decision', 'refused'].includes(row.kind)) out = out.concat(wrap(tpl('lead.text.next', { next: row.next }), '     ', '     '));
    }
    if (model.iid && s.lead_rows.some((r) => r.kind !== 'refused')) out = out.concat(wrap(tpl('lead.caption', { q: model.lead, level: model.level })));
  }
  out = out.concat(workText(s.work));
  for (const line of s.dont) out = out.concat([''], wrap(line));
  if (!brief) {
    out.push('', RULE, T['section.groups.text']);
    for (const g of model.groups) out = out.concat(groupText(g, model.groups.length));
  }
  out = out.concat(['', RULE, T['section.problems.text']], problemsText(model));
  if (!brief) {
    out.push('', RULE, T['section.terms.text']);
    for (const [term, text] of model.terms) {
      if (codeLength(term) <= 3) out = out.concat(wrap(text, ljust(term, 5), '     '));
      else { out.push(term); out = out.concat(wrap(text, '     ', '     ')); }
    }
    out = out.concat(['', RULE, T['section.paste.text']], pasteTextLines(model.paste));
  }
  out.push('', RULE, T['section.record.text']);
  for (const line of model.record.lines) out = out.concat(wrap(line, '', '  '));
  out = out.concat(['', THIN], wrap(model.note));
  return sanitise(out.join('\n') + '\n');
}
function workText(work) {
  let out = ['', T['work.title.text']];
  if (work.none) return out.concat(wrap(work.none));
  for (const remedy of work.groups) {
    out.push(remedy.title);
    for (const item of remedy.items) out = out.concat(wrap(item.text, '  ', '    '));
  }
  return out;
}
function groupText(g, ng) {
  let out = [THIN].concat(wrap(tpl('group.title.text', { number: g.number, groups: ng, name: g.name }), '', '  '));
  if (g.refused) return out.concat(wrap(g.refused_line), wrap(g.rows));
  out = out.concat(wrap(g.counts));
  if (g.panel_line) out = out.concat(wrap(g.panel_line));
  out = out.concat(wrap(g.rows));
  if (g.missing_line !== null) out = out.concat(wrap(g.missing_line));
  if (g.dist) {
    out = out.concat([''], countRows(g.dist));
    for (const note of g.figure_notes) out = out.concat(wrap(note, '  ', '  '));
  }
  out.push('');
  for (const b of g.blocks) {
    out = out.concat(wrap(b.qs + NB + NB + b.head, '  ', '    '));
    for (const line of b.report) out = out.concat(wrap(line, '    ', '      '));
    if (b.decision) {
      out = out.concat(fieldText(T['pct.label.decision'], b.decision_text + '. ' + b.meaning));
      out = out.concat(fieldText(T['pct.label.check'], b.check));
    }
    if (b.projection) out = out.concat(fieldText(T['pct.label.projection'], b.projection));
    out = out.concat(fieldText(T['pct.label.next'], b.next));
    if (b.full) out = out.concat(fieldText(T['pct.label.full'], b.full));
  }
  if (g.dont.length) {
    out.push('  ' + T['group.dont.title']);
    for (const point of g.dont) out = out.concat(wrap(point, '    ', '      '));
  }
  return out;
}
function problemsText(model) {
  const p = model.problems, notes = model.notes;
  let out = [T['problems.title.text']];
  if (p.none) out = out.concat(wrap(p.none));
  else {
    out = out.concat(wrap(p.count));
    for (const pg of p.groups) {
      out = out.concat([''], wrap(pg.title));
      for (const msg of pg.messages) out = out.concat(wrap(msg, '  ', '  '));
      if (pg.others) out = out.concat(wrap(pg.others, '  ', '  '));
      out = out.concat(wrap(pg.code, '  ', '  '));
    }
  }
  if (notes !== null) {
    out.push('', T['notes.title.text']);
    for (const item of notes.isolate) out = out.concat(wrap(item.text));
    if (notes.none) out = out.concat(wrap(notes.none));
    for (const ng of notes.groups) {
      out = out.concat(wrap(ng.title));
      for (const line of ng.lines) out = out.concat(wrap(line, '  ', '  '));
    }
  }
  return out;
}
function pasteTextLines(paste) {
  let out = [];
  if (paste.methods) { out.push(T['paste.methods.label'] + ':'); out = out.concat(wrap(paste.methods, '  ', '  ')); }
  if (paste.refs) { out.push(T['paste.references.label'] + ':'); for (const ref of paste.refs) out = out.concat(wrap(ref, '  ', '      ')); }
  if (paste.lines.length) { out.push(T['paste.results.label'] + ':'); for (const line of paste.lines) out = out.concat(wrap(line.text, '  ', '    ')); }
  if (paste.none) out = out.concat(wrap(paste.none));
  return out;
}

// ---------- HTML ----------
const swatchHtml = (kind) => (kind in SWATCH ? '<span class="pm-sw pm-sw-' + SWATCH[kind] + '"></span>' : '');
function decisionCell(kind, text) {
  const i = text.indexOf(': ');
  if (i >= 0) return '<span class="pm-nw">' + swatchHtml(kind) + escH(text.slice(0, i) + ':') + '</span><br><span class="pm-nw">' + escH(text.slice(i + 2)) + '</span>';
  return '<span class="pm-nw">' + swatchHtml(kind) + escH(text) + '</span>';
}
// report.render_html_fragment: the markup the page shows and the file of --report wraps
function reportHTML(model) {
  const o = ['<div class="pm-report">', SVG.hatch, '<header>'];
  o.push('<div class="pm-titlerow"><h1>' + escH(T.title) + '</h1><p class="pm-date">' + escH(model.date_text) + '<br>' + escH(tpl('version.line', { version: model.version })) + '</p></div>');
  o.push('<p class="pm-sub">' + escH(model.header.subtitle) + '</p><table class="pm-meta">');
  for (const row of model.header.rows) {
    const extra = row.lines.slice(1).map((line) => '<br><span class="pm-hash">' + escH(line) + '</span>').join('');
    o.push('<tr><th scope="row">' + escH(row.label) + '</th><td>' + escH(row.lines[0]) + extra + '</td></tr>');
  }
  o.push('</table></header>');
  const s = model.summary, lead = model.lead, level = model.level;
  o.push('<section><h2>' + escH(T['section.summary']) + '</h2><p class="pm-sentence">' + escH(s.sentence) + '</p>');
  if (s.decisions) {
    o.push('<h3>' + escH(T['decisions.title']) + '</h3><table class="pm-t"><thead><tr><th>' + escH(T['decisions.col.percentile']) + '</th>');
    for (const key of ['within', 'above', 'too_few', 'above_u', 'refused']) o.push('<th class="numh">' + escH(T['decisions.col.' + key]) + '</th>');
    o.push('</tr></thead><tbody>');
    for (const r of s.decisions) o.push('<tr><td><b>' + escH(r[0]) + '</b></td>' + r.slice(1).map((v) => '<td class="num">' + intText(v) + '</td>').join('') + '</tr>');
    o.push('</tbody></table>');
  }
  o.push('<h3>' + escH(tpl('lead.title', { q: lead })) + '</h3><table class="pm-t pm-lead"><colgroup>' + ['num', 'group', 'tested', 'n', 'a', 'm', 'value', 'interval'].map((c) => '<col class="pm-l-' + c + '">').join('') + '<col></colgroup><thead><tr>');
  for (const [key, cls] of [['lead.col.number', 'numh'], ['lead.col.group', ''], ['lead.col.tested', ''], ['lead.col.n', 'numh'], ['lead.col.a', 'numh'], ['lead.col.m', 'numh'], ['lead.col.value', ''], ['lead.col.interval', ''], ['lead.col.decision', '']])
    o.push('<th' + (cls ? ' class="' + cls + '"' : '') + '>' + escH(tpl(key, { q: lead, level })) + '</th>');
  o.push('</tr></thead>');
  const num = (v) => (v === null || v === undefined ? '' : intText(v));
  for (const r of s.lead_rows) {
    let value = '<p class="pm-val">' + escH(r.value) + '</p>';
    if (r.sample) value += '<p class="pm-small">' + escH(r.sample) + '</p>';
    const sub = ['too_few', 'above_u', 'unclear', 'no_decision', 'refused'].includes(r.kind);
    o.push('<tbody><tr' + (sub ? ' class="pm-has-next"' : '') + '><td class="num">' + r.number + '</td><td>' + r.name_html + '</td><td class="pm-nw">' + escH(r.tested || '') + '</td><td class="num">' + num(r.n) +
      '</td><td class="num">' + num(r.A) + '</td><td class="num">' + num(r.M) + '</td><td>' + value + '</td><td class="pm-nw">' + escH(r.interval || '') + '</td><td>' + decisionCell(r.kind, r.decision) + '</td></tr>');
    if (sub) o.push('<tr class="pm-next"><td></td><td colspan="8">' + escH(tpl('field', { label: T['lead.col.next'], text: r.next })) + '</td></tr>');
    o.push('</tbody>');
  }
  o.push('</table>');
  if (model.iid && s.lead_rows.some((r) => r.kind !== 'refused')) o.push('<p class="pm-cap">' + escH(tpl('lead.caption', { q: lead, level })) + '</p>');
  if (s.overview) {
    o.push('<h3>' + escH(tpl('overview.title', { q: lead })) + '</h3><table class="pm-ov"><thead><tr><th class="num">' + escH(T['lead.col.number']) + '</th><th>' + escH(T['lead.col.group']) + '</th><th>' +
      escH(tpl('overview.col.where', { level })) + '</th><th>' + escH(T['lead.col.decision']) + '</th><th>' + escH(tpl('overview.col.interval', { level })) + '</th></tr></thead><tbody>');
    for (const r of s.overview) o.push('<tr><td class="num">' + r.number + '</td><td>' + r.short_html + '</td><td class="pm-strip">' + overviewSvg(r, model.kmax, level) + '</td><td>' + decisionCell(r.kind, r.decision) + '</td><td>' + escH(r.interval) + '</td></tr>');
    o.push('</tbody></table>');
    o.push('<p class="pm-cap">' + escH(tpl('overview.caption', { q: lead, level })) + '</p>');
  }
  const work = s.work;
  o.push('<div class="pm-work"><h3>' + escH(work.title) + '</h3>');
  if (work.none) o.push('<p>' + escH(work.none) + '</p>');
  for (const remedy of work.groups) o.push('<h4>' + escH(remedy.title) + '</h4><ul>' + remedy.items.map((i) => '<li>' + i.html + '</li>').join('') + '</ul>');
  o.push('</div>');
  for (const line of s.dont) o.push('<p>' + escH(line) + '</p>');
  o.push('</section>');
  o.push('<section><h2>' + escH(T['section.groups']) + '</h2>');
  if (model.groups.some((g) => g.dist)) {
    const pooled = model.groups.some((g) => g.dist && g.dist.pooled.length);
    o.push('<p><b>' + escH(T['groups.legend.title']) + '</b></p><div class="pm-key">');
    for (const [glyph, text] of SHARED.FIGURE_KEY) if (glyph !== 'pooled' || pooled) o.push('<div>' + SVG['key.' + glyph] + '<span>' + escH(text) + '</span></div>');
    o.push('</div>');
  }
  for (const g of model.groups) o.push(...groupHtml(g, model.kmax, level));
  o.push('</section>');
  o.push(...problemsHtml(model));
  o.push('<section><h2>' + escH(T['section.terms']) + '</h2><dl class="pm-terms">');
  for (const [term, text] of model.terms) o.push('<dt>' + escH(term) + '</dt><dd>' + escH(text) + '</dd>');
  o.push('</dl></section>');
  const pa = model.paste;
  o.push('<section><h2>' + escH(T['section.paste']) + '</h2>');
  if (pa.methods) {
    o.push('<div class="pm-paste"><p class="pm-label">' + escH(T['paste.methods.label']) + '</p><p>' + escH(pa.methods) + '</p>');
    if (pa.refs) { o.push('<p class="pm-label">' + escH(T['paste.references.label']) + '</p>'); for (const x of pa.refs) o.push('<p>' + escH(x) + '</p>'); }
    o.push('<p class="pm-label">' + escH(T['paste.results.label']) + '</p>');
    for (const x of pa.lines) o.push('<p>' + x.html + '</p>');
    o.push('</div>');
  } else o.push('<p>' + escH(pa.none) + '</p>');
  o.push('</section>');
  o.push('<section class="pm-rec"><h2>' + escH(T['section.record']) + '</h2>');
  for (const line of model.record.lines) o.push('<p>' + escH(line) + '</p>');
  o.push('<p class="pm-note">' + escH(model.note) + '</p></section></div>');
  return sanitise(o.join('\n') + '\n');
}
function groupHtml(g, kmax, level) {
  const title = escH(tpl('group.title', { number: g.number, name: '\u0000' })).replace('\u0000', g.name_html);
  const o = ['<article class="pm-group"><h3>' + title + '</h3>'];
  if (g.refused) { o.push('<p>' + escH(g.refused_line) + '</p><p>' + escH(g.rows) + '</p></article>'); return o; }
  let text = [g.counts, g.panel_line, g.rows].concat(g.missing_line !== null ? [g.missing_line] : []).map((x) => '<p>' + escH(x) + '</p>').join('');
  if (g.figure_notes.length) text += '<p class="pm-figcap">' + escH(g.figure_notes.join(' ')) + '</p>';
  o.push('<div class="pm-gtop">' + figureSvg(g, kmax, level) + '<div>' + text + '</div></div>');
  o.push('<table class="pm-t pm-pct"><colgroup><col class="pm-c-q"><col class="pm-c-r"><col><col class="pm-c-n"></colgroup><thead><tr>' +
    ['pct.col.percentile', 'pct.col.report', 'pct.col.decision', 'pct.col.next'].map((k) => '<th>' + escH(T[k]) + '</th>').join('') + '</tr></thead>');
  for (const b of g.blocks) {
    const report = '<p class="pm-val">' + escH(b.head) + '</p>' + b.report.map((x) => '<p>' + escH(x) + '</p>').join('');
    let decision;
    if (b.decision === null) decision = '<p><b>' + escH(T['decision.no_decision']) + '</b></p>';
    else {
      decision = '<p>' + swatchHtml(b.kind) + '<b>' + escH(b.decision) + '</b></p><p>' + escH(b.meaning) + '</p><p>' + escH(tpl('field', { label: T['pct.label.check'], text: b.check })) + '</p>';
      if (b.projection) decision += '<p>' + escH(tpl('field', { label: T['pct.label.projection'], text: b.projection })) + '</p>';
    }
    o.push('<tbody><tr' + (b.full ? ' class="pm-has-next"' : '') + '><td>' + escH(b.qs) + '</td><td>' + report + '</td><td>' + decision + '</td><td><p><b>' + escH(b.next) + '</b></p></td></tr>');
    if (b.full) o.push('<tr class="pm-next"><td></td><td colspan="3"><p class="pm-full">' + escH(tpl('field', { label: T['pct.label.full'], text: b.full })) + '</p></td></tr>');
    o.push('</tbody>');
  }
  o.push('</table>');
  o.push('<div class="pm-dont"><p>' + escH(T['group.dont.title']) + '</p><ul>' + g.dont.map((x) => '<li>' + escH(x) + '</li>').join('') + '</ul></div></article>');
  return o;
}
function problemsHtml(model) {
  const p = model.problems, notes = model.notes;
  const o = ['<section><h2>' + escH(T['section.problems']) + '</h2><h3>' + escH(T['problems.title']) + '</h3>'];
  if (p.none) o.push('<p>' + escH(p.none) + '</p>');
  else {
    o.push('<p>' + escH(p.count) + '</p>');
    for (const pg of p.groups) {
      o.push('<p><b>' + pg.title_html + '</b></p>');
      for (const m of pg.messages) o.push('<p class="pm-msg">' + escH(m) + '</p>');
      if (pg.others) o.push('<p class="pm-msg">' + escH(pg.others) + '</p>');
      o.push('<p class="pm-msg">' + escH(pg.code) + '</p>');
    }
  }
  if (notes !== null) {
    o.push('<h3>' + escH(T['notes.title']) + '</h3>');
    for (const item of notes.isolate) o.push('<p>' + item.html + '</p>');
    if (notes.none) o.push('<p>' + escH(notes.none) + '</p>');
    for (const ng of notes.groups) { o.push('<p><b>' + ng.title_html + '</b></p>'); for (const line of ng.lines) o.push('<p class="pm-msg">' + escH(line) + '</p>'); }
  }
  o.push('</section>');
  return o;
}
// report.render_html_document: one self-contained file (no script), the same bytes as --report writes
function reportDocument(model) { return sanitise(fill(SHARED.DOCUMENT_HEAD, { title: model.title, css: SHARED.CSS })) + reportHTML(model) + SHARED.DOCUMENT_TAIL; }
// for the clipboard: the table of the lead percentile for a spreadsheet (tab-separated), and the text to paste (section 5)
// with each paragraph and each result on one line, without indentation, so that a word processor takes each as one
// paragraph (the text report wraps them at 78 columns); a character XML cannot hold is U+FFFD, as in the reports
function leadTableText(model) {
  const s = model.summary, head = ['lead.col.number', 'lead.col.group', 'lead.col.tested', 'lead.col.n', 'lead.col.a', 'lead.col.m', 'lead.col.value', 'lead.col.interval', 'lead.col.decision', 'lead.col.next']
    .map((k) => tpl(k, { q: model.lead, level: model.level }));
  const cell = (v) => (v === null || v === undefined ? '' : String(v).split(NB).join(' ').replace(/[\t\r\n]/g, ' '));
  return sanitise([head].concat(s.lead_rows.map((r) => [r.number, r.name, r.tested, r.n, r.A, r.M, r.value_text, r.interval, r.decision, r.next].map(cell))).map((line) => line.join('\t')).join('\r\n') + '\r\n');
}
function pasteText(model) {
  const p = model.paste, line = (text) => wrap(text, '', '', Infinity)[0];
  if (!p.methods) return sanitise(line(p.none) + '\n');
  let out = [T['paste.methods.label'] + ':', line(p.methods)];
  if (p.refs && p.refs.length) out = out.concat([T['paste.references.label'] + ':'], p.refs.map(line));
  out = out.concat([T['paste.results.label'] + ':'], p.lines.map((x) => line(x.text)));
  return sanitise(out.join('\n') + '\n');
}
</script>
<script>
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
// whole numbers, also with spaces as thousands separators (as copied from a spreadsheet)
const int = (s) => { const t = String(s).trim(); return /^\d+$/.test(t) || /^\d{1,3}([ \u00a0\u202f]\d{3})+$/.test(t) ? Number(t.replace(/\D/g, '')) : NaN; };
// a concentration in mg/L: decimal comma and a trailing unit are accepted; '' when empty, NaN when not a positive number
const conc = (s) => { const t = String(s).trim().replace(/\s*(mg\/l|[µμu]g\/ml)$/i, '').replace(',', '.'); return t === '' ? '' : /^\d*\.?\d+$/.test(t) && Number(t) > 0 ? String(Number(t)) : NaN; };
// the design effect: 1 when empty; decimal comma accepted; NaN unless from 1 to 100
const deff = (s) => { const t = String(s).trim().replace(',', '.'); return t === '' ? 1 : /^\d*\.?\d+$/.test(t) && Number(t) >= 1 && Number(t) <= 100 ? Number(t) : NaN; };
const deffProblem = 'the design effect D must be a number from 1 to 100';
const big = (x) => Number(x).toLocaleString('en-GB');
const pct = (x) => (100 * x).toFixed(1) + '%';
const levelText = (alpha) => alpha === '0.025' ? 'two-sided 95%' : 'two-sided 90%';
const levelShort = (alpha) => alpha === '0.025' ? '95%' : '90%';
const limitText = (p) => Math.round(100 * (1 - p)) + '%';
const concText = (u) => (u === '' || u === null || u === undefined) ? 'U' : u + ' mg/L';
const label = (r) => r.decision + (r.type ? ' (' + r.type + ')' : '');
const badge = (r) => '<span class="nw">' + swatch(r) + esc(r.decision) + (r.type ? ':</span><br><span class="nw">' + esc(r.type) : '') + '</span>';

// Reporting phrase and next step, worded as in Panel-MIC.
function words(n, a, m, p, name, alpha, u, d = 1, values = null) {
  const r = advice(n, a, m, p, alpha, d), U = concText(u);
  // values (from the readings): the sample percentile and the ends of its interval as labels, with the unit
  if (r.decision === 'within the panel') {
    if (values === null) r.report = 'the sample ' + name + ' with its ' + levelShort(alpha) + ' interval';
    else {
      const span = values.lo != null ? values.lo + ' to ' + values.hi : 'up to ' + values.hi;
      r.report = values.sample != null ? values.sample + ' (' + levelShort(alpha) + ' interval ' + span + ' ' + values.unit + ')'
        : levelShort(alpha) + ' interval ' + span + ' ' + values.unit + ' (the sample ' + name + ' depends on the unclear readings)';
    }
    r.next = 'none';
  }
  else if (r.decision === 'above the panel') {
    r.report = '>' + U;
    // no count places the percentile within the panel at this n (within null), whatever a wider panel shows
    if (r.within === null) r.next = r.n0 <= NMAX ? 'no panel can place ' + name + ' within it with fewer than ' + big(r.n0) + ' isolates'
                                                 : 'no panel can place ' + name + ' within it with ' + big(NMAX) + ' isolates or fewer';
    else r.next = 'a panel reaching higher places ' + name + ' within it if at least ' + big(a + m - r.within) + ' of the ' + big(a + m) +
                  ' readings ' + (m > 0 ? 'above or unclear at ' : 'above ') + U + ' read at or below its highest concentration';
  }
  else if (r.type === 'too few isolates') {
    const need = r.extra === null ? 'more than ' + big(NMAX) : big(r.extra);
    r.report = (values === null || values.sample == null ? 'the sample ' + name : values.sample) + ' for the ' + big(n) + ' isolates tested; population ' + name + ' not determined (' + need + ' isolates needed)';
    r.next = (r.extra === null ? 'test more than ' + big(NMAX - n) + ' more isolates'
      : 'test at least ' + big(r.extra - n) + ' more isolates (enough only if all of them read at or below U)') + '; a wider panel cannot help';
  } else if (r.reread !== null) {
    r.report = 'within only after the unclear readings are resolved';
    r.next = 're-read or retest the ' + big(m) + ' isolates with unclear readings; ' + name + ' is within the panel if at most ' + big(r.reread) + ' of them read above ' + U;
  } else {
    r.report = 'not determined: ' + big(a) + ' of ' + big(n) + ' readings above ' + U;
    // the share that decides within is (A + M)/n; the share that decides above is A/n
    const share = pct(r.share) + (m > 0 ? ' above or unclear at ' + U : '');
    r.next = 'more isolates or a wider panel. A panel reaching higher places ' + name + ' within it if at least ' + big(r.wider) + ' of the ' + big(a + m) +
             ' readings ' + (m > 0 ? 'above or unclear at ' : 'above ') + U + ' read at or below its highest concentration. ';
    if (r.shareBelowLimit) r.next += r.shareWithin === null
      ? 'At an unchanged share of ' + share + ', more than ' + big(NMAX) + ' isolates would be needed, so a wider panel is the practical route'
      : 'At an unchanged share of ' + share + ', ' + big(r.shareWithin) + ' isolates or more would place it within the panel';
    else {
      r.next += 'At an unchanged share of ' + share + ' (limit ' + limitText(p) + '), more isolates would not place it within the panel';
      if (r.shareAbove !== null) r.next += ', and ' + (m > 0 ? 'with ' + pct(a / n) + ' definitely above ' + U + ', ' : '') + big(r.shareAbove) + ' isolates or more would show it lies above';
    }
  }
  return r;
}

// ---------- decision map (as Fig 3) ----------
const GRID = (() => { const s = new Set(); const l0 = Math.log10(2), l1 = Math.log10(NMAX);
  for (let i = 0; i <= 480; i++) s.add(Math.round(10 ** (l0 + (l1 - l0) * i / 480)));
  return [...s].sort((x, y) => x - y); })();
function mapSVG(p, name, alpha, ymax, groups, opts) {
  const W = 320, H = 268, ml = 44, mr = 10, mt = 36, mb = 40, pw = W - ml - mr, ph = H - mt - mb;
  const l0 = Math.log10(2), l1 = Math.log10(NMAX);
  const X = (n) => ml + (Math.log10(Math.min(Math.max(n, 2), NMAX)) - l0) / (l1 - l0) * pw;
  const Y = (v) => mt + ph - Math.min(Math.max(v, 0), ymax) / ymax * ph;
  const f = (v) => v.toFixed(1);
  const t = table(p, alpha, opts.d);
  const grid = [...new Set([...GRID, Math.min(t.n0, NMAX)])].sort((x, y) => x - y);
  let wl = '', af = '', al = '', wf = '';
  const wpts = grid.filter((n) => t.within[n] >= 0).map((n) => [n, 100 * t.within[n] / n]);
  const apts = grid.filter((n) => t.above[n] <= n).map((n) => [n, 100 * t.above[n] / n]);
  const step = (pts) => pts.map(([n, v], i) => (i ? 'H' + f(X(n)) + 'V' + f(Y(v)) : 'M' + f(X(n)) + ' ' + f(Y(v)))).join('') + 'H' + f(X(NMAX));
  if (wpts.length) { wl = step(wpts); wf = 'M' + f(X(wpts[0][0])) + ' ' + f(Y(0)) + 'V' + f(Y(wpts[0][1])) + wl.slice(wl.indexOf('H')) + 'V' + f(Y(0)) + 'Z'; }
  if (apts.length) { al = step(apts); af = 'M' + f(X(apts[0][0])) + ' ' + f(Y(ymax)) + 'V' + f(Y(apts[0][1])) + al.slice(al.indexOf('H')) + 'V' + f(Y(ymax)) + 'Z'; }
  let s = '<svg viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="' + esc(opts.title) + '" font-family="Arial, Helvetica, sans-serif" font-size="11">';
  s += '<defs><clipPath id="c' + opts.id + '"><rect x="' + ml + '" y="' + mt + '" width="' + pw + '" height="' + ph + '"/></clipPath></defs>';
  s += '<g clip-path="url(#c' + opts.id + ')">';
  if (af) s += '<path d="' + af + '" fill="#e2e2e2"/>';
  if (wf) s += '<path d="' + wf + '" fill="#d2d8e3"/>';
  if (al) s += '<path d="' + al + '" fill="none" stroke="#000" stroke-width="1"/>';
  if (wl) s += '<path d="' + wl + '" fill="none" stroke="#000" stroke-width="1"/>';
  s += '</g>';
  // axes and ticks
  s += '<rect x="' + ml + '" y="' + mt + '" width="' + pw + '" height="' + ph + '" fill="none" stroke="#000" stroke-width="0.9"/>';
  for (let e = 0; e <= 4; e++) for (let k = 1; k <= 9; k++) {
    const n = k * 10 ** e; if (n < 2 || n > NMAX) continue;
    const major = k === 1, x = f(X(n));
    s += '<line x1="' + x + '" x2="' + x + '" y1="' + (mt + ph) + '" y2="' + (mt + ph - (major ? 5 : 2.8)) + '" stroke="#000" stroke-width="0.8"/>';
    if (major) s += '<text x="' + x + '" y="' + (mt + ph + 14) + '" text-anchor="middle">' + big(n) + '</text>';
  }
  const ystep = ymax > 20 ? 10 : 5;
  for (let v = 0; v <= ymax + 1e-9; v += ystep) {
    s += '<line x1="' + ml + '" x2="' + (ml + 5) + '" y1="' + f(Y(v)) + '" y2="' + f(Y(v)) + '" stroke="#000" stroke-width="0.8"/>';
    s += '<text x="' + (ml - 5) + '" y="' + f(Y(v) + 3.8) + '" text-anchor="end">' + v + '</text>';
  }
  if (t.n0 <= NMAX) {
    s += '<line x1="' + f(X(t.n0)) + '" x2="' + f(X(t.n0)) + '" y1="' + mt + '" y2="' + (mt + ph) + '" stroke="#000" stroke-width="0.8" stroke-dasharray="1.2 2.2"/>';
    s += '<text x="' + f(X(t.n0)) + '" y="' + (mt - 4) + '" text-anchor="middle" font-size="10">' + big(t.n0) + '</text>';
  }
  s += '<text x="' + (ml + pw / 2) + '" y="' + (H - 6) + '" text-anchor="middle">Isolates in group (n)</text>';
  s += '<text transform="translate(12 ' + (mt + ph / 2) + ') rotate(-90)" text-anchor="middle">Readings above U or unclear (%)</text>';
  s += '<text x="' + (ml + pw / 2) + '" y="15" text-anchor="middle" font-size="12.5" font-weight="bold">' + esc(opts.heading) + '</text>';
  if (opts.zones) {
    s += '<text x="' + (ml + 6) + '" y="' + (mt + 14) + '" font-size="10" fill="#000">above</text>';
    s += '<text x="' + (ml + 6) + '" y="' + f(mt + ph * 0.62) + '" font-size="10" fill="#000">unresolved</text>';
    s += '<text x="' + (ml + pw - 5) + '" y="' + (mt + ph - 5) + '" font-size="10" fill="#000" text-anchor="end">within</text>';
  }
  // groups
  for (const g of groups) {
    const x = f(X(g.n)), top = 100 * (g.a + g.m) / g.n, low = 100 * g.a / g.n;
    const tip = '<title>' + esc((g.group ? g.group + ': ' : '') + 'n = ' + g.n + ', A = ' + g.a + ', M = ' + g.m + '; ' + name + ' ' + label(g.r)) + '</title>';
    if (opts.single) {
      if (g.r.shareWithin || g.r.shareAbove) {
        // within: the share above or unclear (A + M); above: the share definitely above (A)
        const target = g.r.shareWithin || g.r.shareAbove, yy = f(Y(g.r.shareWithin ? top : low));
        s += '<line x1="' + x + '" x2="' + f(X(target)) + '" y1="' + yy + '" y2="' + yy + '" stroke="#000" stroke-width="1.4" stroke-dasharray="4 3"/>';
        s += '<circle cx="' + f(X(target)) + '" cy="' + yy + '" r="3" fill="#fff" stroke="#000" stroke-width="1.4"/>';
        // a white box behind the label keeps boundary lines from showing between its words
        const tx = Math.min(X(target), ml + pw - 4), atEnd = X(target) > ml + pw - 30, tw = 5.6 * ('n = ' + big(target)).length + 4;
        s += '<rect x="' + f(atEnd ? tx - tw + 2 : tx - tw / 2) + '" y="' + f(Number(yy) - 17) + '" width="' + f(tw) + '" height="13" fill="#fff"/>';
        s += '<text x="' + f(tx) + '" y="' + f(Number(yy) - 7) + '" text-anchor="' + (atEnd ? 'end' : 'middle') +
             '" font-size="10" fill="#000" stroke="#fff" stroke-width="3" paint-order="stroke">n = ' + big(target) + '</text>';
      }
      if (g.m > 0) s += '<line x1="' + x + '" x2="' + x + '" y1="' + f(Y(low)) + '" y2="' + f(Y(top)) + '" stroke="#000" stroke-width="1.6"/>';
      if (g.m > 0) s += '<circle cx="' + x + '" cy="' + f(Y(low)) + '" r="3" fill="#fff" stroke="#000" stroke-width="1.3">' + tip + '</circle>';
      s += '<circle cx="' + x + '" cy="' + f(Y(top)) + '" r="4.6" fill="#000" stroke="#fff" stroke-width="1.4">' + tip + '</circle>';
    } else {
      s += '<circle cx="' + x + '" cy="' + f(Y(top)) + '" r="3.1" fill="#000" fill-opacity="0.78" stroke="#fff" stroke-width="0.6">' + tip + '</circle>';
    }
  }
  return s + '</svg>';
}
function drawMaps(el, groups, alpha, ymax, single, idbase, d) {
  el.innerHTML = PERCENTILES.map(([p, name], i) => {
    const gs = groups.map((g) => ({ ...g, r: g.results[i] }));
    const heading = single ? name + ': ' + label(gs[0].r) : name;
    return '<div>' + mapSVG(p, name, alpha, ymax, gs, { id: idbase + i, heading, title: 'Decision map for ' + name, zones: i === 0, single, d }) + '</div>';
  }).join('');
}

// ---------- readings user interface ----------
// The section "From readings": four steps (file, columns, concentrations, independence and settings) and the report.
// Everything is read and computed here; nothing is sent or stored, and the readings never go into the address bar.
const PAGE_TEXT = SHARED.PAGE_TEMPLATES, REPORT_TEXT = SHARED.REPORT_TEMPLATES;
const reportText_ = (key, values) => fill(REPORT_TEXT[key], values || {});
const pageText = (key, values) => { if (PAGE_TEXT[key] === undefined) throw new Error('no page text ' + key); return fill(PAGE_TEXT[key], values || {}); };
// the roles of the column menus, in menu order, with their names (PAGE_TEMPLATES role.*)
const ROLES = ['species', 'drug', 'panel', 'mic', 'isolate', 'by', 'drugcol', 'unused'].map((role) => [role, pageText('role.' + role)]);
const SINGLE_ROLES = new Set(['species', 'drug', 'panel', 'mic', 'isolate']);
const DEBOUNCE_MS = 250, PREVIEW_ROWS = 5, MAX_FORMS = 12;
const R = { source: null, raw: null, headed: null, swin: null, auto: [], roles: [], cells: null, pairs: [], conc: new Map(), loaded: null, edited: false,
  result: null, model: null, timer: null, error: null, version: 0 };

// ---------- small DOM helpers: every text goes in through textContent ----------
function el(tag, attrs, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === 'class') node.className = v; else if (k === 'text') node.textContent = v; else node.setAttribute(k, v === true ? '' : v);
  }
  for (const c of children) if (c !== null && c !== undefined) node.append(c instanceof Node ? c : document.createTextNode(String(c)));
  return node;
}
const clear = (node) => { while (node.firstChild) node.removeChild(node.firstChild); return node; };
function setStatus(id, parts) {
  const box = $(id);
  clear(box);
  if (!parts || !parts.length) { box.hidden = true; return; }
  for (const p of parts) box.append(typeof p === 'string' ? el('p', { text: p }) : p);
  box.hidden = false;
}
const today = () => { const d = new Date(); return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0'); };
const stem = (name) => name.replace(/\.[^.]*$/, '');
function download(name, data, type) {
  const blob = new Blob([data], { type });
  const link = document.createElement('a');
  link.href = URL.createObjectURL(blob); link.download = name;
  document.body.appendChild(link); link.click(); link.remove();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}
const errorText = (e) => (e instanceof PanelMICError ? e.message : String(e && e.message ? e.message : e));

// ---------- step 1: the file ----------
const isWorkbook = (name) => /\.(xlsx|xlsm)$/i.test(name);
const fileLabel = (s) => (s.kind === 'pasted' ? message('pasted_label') : s.name);
async function readSource(sheet) {
  const s = R.source;
  WHERE.lines = s.kind === 'pasted';
  if (s.xlsx) R.raw = await readXlsx(s.bytes, sheet === undefined ? null : sheet, fileLabel(s));
  // text whose decoding or records fail keeps its error for the table reader, unless it is a Sensititre SWIN export
  else R.raw = s.kind === 'pasted' ? textSource(fileLabel(s), null, s.text) : textSource(fileLabel(s), s.bytes);
}
async function openSource(source) {
  R.version++;
  R.source = source;
  R.headed = null; R.swin = null; R.cells = null; R.result = null; R.model = null; R.error = null;
  try {
    await readSource();
  } catch (e) {
    if (!(e instanceof PanelMICError)) throw e;
    R.raw = null;
    setStatus('status1', [e.message]);
    refresh();
    return;
  }
  findHeader();
  await panelsFromWorkbook();
}
// a readings workbook with a sheet Panels in the form of a panel table fills step 3, as --panels does with that workbook
async function panelsFromWorkbook() {
  const s = R.source;
  if (!s.xlsx || !R.raw) return;
  const name = R.raw.sheetNames.find((n) => casefold(n) === casefold(SHARED.PANEL_TEMPLATE.sheet));
  if (name === undefined || name === R.raw.sheet) return;
  let panels;
  try { panels = panelsFromTable(await readXlsx(s.bytes, name, s.name)); } catch (e) { if (!(e instanceof PanelMICError)) throw e; return; }
  usePanels({ name: s.name, sha256: s.sha256, panels }, 'panels.loaded');
}
function showSheets() {
  const box = $('sheetbox'), menu = $('sheetmenu');
  if (!R.raw || R.raw.kind !== 'xlsx' || R.raw.sheetNames.length < 2) { box.hidden = true; return; }
  clear(menu);
  for (const name of R.raw.sheetNames) menu.append(el('option', { value: name, text: name, selected: name === R.raw.sheet }));
  box.hidden = false;
}
// the header row (title rows above it are skipped), the automatic role of each column, and the readings of one drug
function findHeader() {
  showSheets();
  R.swin = null;
  try {
    const long = accepts(false, {}, []), wide = accepts(true, {}, []);
    // a text in which no row names the columns of a long or a wide table may be a Sensititre SWIN export
    const exp = swinOf(R.raw, (fields) => long(fields) || wide(fields));
    if (exp !== null) {
      const records = swinRows(exp, R.raw.file).rows.length;   // a row that does not fit, or a bad date, stops here
      R.swin = exp; R.headed = null; R.auto = []; R.roles = [];
      R.conc = R.loaded ? new Map(R.loaded.values) : new Map();
      setStatus('status1', [pageText('status.swin', { layout: REPORT_TEXT['swin.layout.' + exp.layout], records,
        encoding: exp.encoding === 'pasted' ? REPORT_TEXT['source.pasted'] : SHARED.SWIN.encodings[exp.encoding] })]);
      refresh();
      return;
    }
    R.headed = tableWithHeader(R.raw, long);
    if (!long(R.headed.names)) {
      const other = tableWithHeader(R.raw, wide);
      if (wide(other.names)) R.headed = other;
    }
  } catch (e) {
    if (!(e instanceof PanelMICError)) throw e;
    R.headed = null;
    setStatus('status1', [e.message]);
    refresh();
    return;
  }
  R.auto = automaticRoles(R.headed.names, R.headed);
  R.roles = R.auto.slice();
  R.conc = R.loaded ? new Map(R.loaded.values) : new Map();
  statusOfFile();
  refresh();
}
// the roles the command line gives the columns without options: a column with one recognised name per role; without a
// column of readings, two or more columns that look like the readings of one drug are a table with one column per drug
function automaticRoles(names, table) {
  const roles = names.map(() => 'unused'), found = candidates(names, false, {}, []), taken = new Set();
  for (const role of ['species', 'drug', 'panel', 'mic']) if (found[role] && found[role].length === 1) { roles[names.indexOf(found[role][0])] = role; taken.add(found[role][0]); }
  if (!roles.includes('mic')) {
    const asDict = (row) => Object.fromEntries(names.map((n, i) => [n, row.values[i]]).filter(([n]) => pyStrip(n)));
    const looks = readingColumns(names, table.rows.slice(0, SHARED.READING_COLUMN_ROWS).filter((r) => !r.error).map(asDict), taken);
    if (looks.length >= 2) for (const name of looks) roles[names.indexOf(name)] = 'drugcol';
    if (looks.length >= 2 && roles.includes('drug')) roles[roles.indexOf('drug')] = 'unused';
  }
  return roles;
}
function statusOfFile() {
  const s = R.source, h = Object.assign({}, R.headed, { rows: R.headed.rows.filter((r) => !r.error) });
  const decimal = h.rows.some((r) => r.values.some((v) => /^[^.]*[0-9],[0-9]/.test(pyStrip(v)))) ? 'decimal.comma' : 'decimal.none';
  const separator = R.raw.kind === 'xlsx' ? pageText('sep.sheet', { sheet: R.raw.sheet, sheets: R.raw.sheetNames.length })
    : pageText(h.separator === '\t' ? 'sep.tab' : h.separator === ';' ? 'sep.semicolon' : 'sep.comma');
  const first = h.rows.length ? h.rows[0].number : h.header + 1, last = h.rows.length ? h.rows[h.rows.length - 1].number : h.header;
  const values = { name: s.name, rows: h.rows.length, columns: h.names.filter((n) => pyStrip(n)).length, separator, decimal: pageText(decimal), header: h.header, first, last };
  const lines = [pageText('status.read.' + (s.kind === 'pasted' ? 'pasted' : s.kind === 'example' ? 'example' : 'file'), values)];
  // a pasted table names its rows as lines (as its problems do); a file as the spreadsheet program numbers them
  if (h.titleRows) lines.push(pageText((s.kind === 'pasted' ? 'status.title_line.' : 'status.title_row.') + (h.titleRows === 1 ? 'one' : 'many'), { header: h.header, last: h.header - 1 }));
  setStatus('status1', [lines.join(' ')]);
}

// ---------- step 2: the columns ----------
function optionsFromRoles() {
  const panelName = pyStrip($('panelname').value);
  // a Sensititre SWIN export has fixed columns: no option but the panel of all rows of the compact layout
  if (R.swin) return Object.assign({ wide: false, drugColumns: null, groupBy: [], unitColumn: null, columns: {}, ignoreColumns: [] }, R.swin.layout === 'compact' && panelName ? { panelName } : {});
  const names = R.headed.names, of = (role) => names.filter((n, i) => R.roles[i] === role);
  const wide = of('drugcol').length > 0;
  const o = { wide, drugColumns: wide ? of('drugcol') : null, groupBy: of('by'), unitColumn: of('isolate')[0] || null, columns: {}, ignoreColumns: [] };
  for (const role of ['species', 'drug', 'panel', 'mic']) { const h = of(role)[0]; if (h !== undefined && !(wide && role === 'mic')) o.columns[role] = h; }
  names.forEach((n, i) => { if (R.roles[i] === 'unused' && R.auto[i] !== 'unused' && R.auto[i] !== 'drugcol') o.ignoreColumns.push(n); });
  if (o.columns.panel === undefined && pyStrip($('panelname').value)) o.panelName = pyStrip($('panelname').value);
  return o;
}
function readOptions(o) {
  // readCells resolves the columns again: the roles of the menus are given as explicit columns and ignored columns
  return { wide: o.wide, drugColumns: o.drugColumns, groupBy: o.groupBy.length ? o.groupBy : null, unitColumn: o.unitColumn,
    columns: o.columns, ignoreColumns: o.ignoreColumns, panelName: o.panelName === undefined ? null : o.panelName };
}
function renderPreview() {
  const table = clear($('preview'));
  if (!R.headed) return;
  const h = Object.assign({}, R.headed, { rows: R.headed.rows.filter((r) => !r.error) });
  const roleRow = el('tr', { class: 'roles' }, el('td', { class: 'rn' }));
  h.names.forEach((name, i) => {
    const menu = el('select', { 'aria-label': pageText('role.menu', { name }) });
    for (const [value, label] of ROLES) menu.append(el('option', { value, text: label, selected: R.roles[i] === value }));
    menu.addEventListener('change', () => setRole(i, menu.value));
    roleRow.append(el('td', {}, menu));
  });
  table.append(roleRow);
  const unused = (i) => (R.roles[i] === 'unused' ? 'unused' : null);
  table.append(el('tr', {}, el('th', { class: 'rn', text: String(h.header) }), ...h.names.map((n, i) => el('th', { class: unused(i), text: n }))));
  for (const row of h.rows.slice(0, PREVIEW_ROWS)) table.append(el('tr', {}, el('td', { class: 'rn', text: String(row.number) }), ...row.values.map((v, i) => el('td', { class: unused(i), text: v }))));
  if (h.rows.length > PREVIEW_ROWS) table.append(el('tr', {}, el('td', { class: 'rn' }), el('td', { colspan: String(h.names.length), text: pageText('preview.more', { k: h.rows.length - PREVIEW_ROWS, last: h.rows[h.rows.length - 1].number }) })));
}
function setRole(i, role) {
  if (SINGLE_ROLES.has(role)) R.roles = R.roles.map((r, k) => (k !== i && r === role ? 'unused' : r));
  R.roles[i] = role;
  refresh();
}
// how each written form of a reading was read
function readAs(text) {
  if (isMissing(text)) return pageText('read.missing');
  const parsed = parseReading(text);
  if (parsed === null) return null;
  const [op, v, second] = parsed, value = fmtG(v, 6);
  if (second !== null) return pageText('read.second', { v: value, w: fmtG(second, 6) });
  return pageText(op === '=' ? 'read.eq' : op === '<=' ? 'read.le' : op === '>' ? 'read.gt' : 'read.ge', { v: value });
}
function renderForms(cells) {
  const table = clear($('forms'));
  const forms = new Map();
  for (const cell of cells.values()) cell.readings.forEach((text, k) => {
    const f = forms.get(text) || { text, count: 0, rows: [] };
    f.count++; if (f.rows.length < 3) f.rows.push(cell.readingRows[k]);
    forms.set(text, f);
  });
  const list = [...forms.values()].map((f) => Object.assign(f, { as: readAs(f.text) }));
  list.sort((x, y) => ((x.as === null) !== (y.as === null) ? (x.as === null ? -1 : 1) : y.count - x.count));
  table.append(el('thead', {}, el('tr', {}, el('th', { text: pageText('forms.col.written') }), el('th', { text: pageText('forms.col.read_as') }), el('th', { class: 'num', text: pageText('forms.col.readings') }))));
  const body = el('tbody');
  for (const f of list.slice(0, MAX_FORMS)) {
    const bad = f.as === null;
    body.append(el('tr', {}, el('td', {}, el('b', { text: f.text })), el('td', {}, bad ? el('b', { text: pageText('read.bad', { rows: f.rows.join(', ') }) }) : f.as), el('td', { class: 'num', text: intText(f.count) })));
  }
  if (list.length > MAX_FORMS) body.append(el('tr', {}, el('td', { colspan: '3', text: pageText('read.more', { k: list.length - MAX_FORMS }) })));
  body.append(el('tr', {}, el('td', {}, el('b', { text: pageText('read.all') })), el('td'), el('td', { class: 'num' }, el('b', { text: intText(list.reduce((s, f) => s + f.count, 0)) }))));
  table.append(body);
}
function renderGroupsFound(cells, o) {
  const table = clear($('groupsfound'));
  table.append(el('thead', {}, el('tr', {}, el('th', { text: pageText('groups.col.group') }), el('th', { class: 'num', text: pageText('groups.col.readings') }))));
  const body = el('tbody');
  let readings = 0, missing = 0, bad = 0;
  for (const cell of cells.values()) {
    const label = [cell.species, cell.drug, cell.panel, ...cell.strata].filter((x) => x !== '').join(', ');
    body.append(el('tr', {}, el('td', { text: label }), el('td', { class: 'num', text: intText(cell.readings.length) })));
    readings += cell.readings.length; missing += cell.missing;
    bad += cell.readings.filter((t) => parseReading(t) === null).length;
  }
  table.append(body);
  const g = cells.size, parts = [];
  // the plural words come from the shared texts, as every other word of the page
  const word = (key, count) => (key === 'group' ? REPORT_TEXT : PAGE_TEXT)[key + (count === 1 ? '.one' : '.many')];
  const values = { n: readings, readings, g, group_w: word('group', g), k: missing, cell_w: word('cell', missing) };
  // "all were read" only when every reading can be read; then whether repeated isolates are checked
  parts.push(pageText(missing ? 'groups.status.missing' : bad ? 'groups.status.unread' : 'groups.status', values));
  if (bad) parts.push(pageText('groups.status.bad', { k: bad, reading_w: word('reading', bad) }));
  parts.push(pageText(R.swin ? 'groups.status.latest' : o.unitColumn ? 'groups.status.isolate' : 'groups.status.no_isolate'));
  if (o.columns.panel === undefined && !R.swin) parts.push(pageText('groups.nopanel'));
  setStatus('groupstatus', parts);
}

// ---------- step 3: the tested concentrations ----------
const pairKey = (panel, drug) => JSON.stringify([pyKey(panel), pyKey(drug)]);
function pairsOf(cells) {
  const pairs = new Map();
  for (const cell of cells.values()) {
    if (!cell.drug) continue;
    const key = pairKey(cell.panel, cell.drug);
    const p = pairs.get(key) || { key, panel: cell.panel, drug: cell.drug, readings: 0 };
    p.readings += cell.readings.length;
    pairs.set(key, p);
  }
  return [...pairs.values()];
}
// the concentrations typed for a pair: a list, [] when empty, or the message of a cell that cannot be read
function typed(pair) {
  const text = R.conc.get(pair.key) || '';
  try { return { list: parseConcentrations(text), error: null }; } catch (e) {
    if (!(e instanceof ConcentrationError)) throw e;
    // the message of the command line without its place in a file (file, row, panel and drug are this row of step 3)
    const full = message(e.key, { file: '', row: 0, panel: pair.panel, drug: pair.drug, token: e.token });
    return { list: [], error: full.slice(full.indexOf('): ') + 3) };
  }
}
function panelsTyped() {
  const panels = {};
  for (const pair of R.pairs) {
    if (!(pair.panel in panels)) panels[pair.panel] = {};
    panels[pair.panel][pair.drug] = typed(pair).list;
  }
  return panels;
}
function renderConcentrations() {
  const table = clear($('concentrations'));
  const head = (key, cls) => el('th', { class: cls || null, text: pageText('concentrations.col.' + key) });
  table.append(el('thead', {}, el('tr', {}, head('panel'), head('drug'), head('readings', 'num'), head('tested'), head('u', 'num'), head('check'))));
  const body = el('tbody');
  for (const pair of R.pairs) {
    const input = el('input', { 'aria-label': pair.panel ? pageText('concentrations.input', { drug: pair.drug, panel: pair.panel }) : pageText('concentrations.input.nopanel', { drug: pair.drug }), spellcheck: 'false', value: R.conc.get(pair.key) || '' });
    input.addEventListener('input', () => { R.conc.set(pair.key, input.value); markEdited(); updateU(pair, uCell); schedule(); });
    const uCell = el('td', { class: 'num' }), check = el('td', { 'data-pair': pair.key });
    updateU(pair, uCell);
    body.append(el('tr', {}, el('td', { text: pair.panel }), el('td', { text: pair.drug }), el('td', { class: 'num', text: intText(pair.readings) }), el('td', {}, input), uCell, check));
  }
  table.append(body);
}
function updateU(pair, cell) {
  const t = typed(pair);
  clear(cell);
  if (t.list.length && !t.error) cell.append(el('b', { text: fmtG(t.list[t.list.length - 1], 6) }));
}
function markEdited() {
  if (!R.loaded || R.edited) return;
  for (const pair of R.pairs) if ((R.conc.get(pair.key) || '') !== (R.loaded.values.get(pair.key) || '')) { R.edited = true; break; }
  if (R.edited) setStatus('status3', [reportText_('panels.edited', { name: R.loaded.name })]);
}
// the Check column: the problems of the groups of each panel and drug, or the counts when every reading fits
function renderChecks(result) {
  for (const pair of R.pairs) {
    const cell = document.querySelector('td[data-pair="' + CSS.escape(pair.key) + '"]');
    if (!cell) continue;
    clear(cell);
    const t = typed(pair), text = R.conc.get(pair.key) || '';
    if (t.error) { cell.textContent = t.error; continue; }
    if (!pyStrip(text) || !result) continue;
    const groups = result.cells.filter((c) => c.drug && pairKey(c.panel, c.drug) === pair.key);
    const problems = groups.flatMap((c) => c.problems);
    if (problems.length) {
      cell.append(el('span', { text: problems[0].message }));
      continue;
    }
    const n = groups.reduce((s, c) => s + (c.n || 0), 0), r = groups.map((c) => c.results[0]).filter((x) => x);
    const a = r.reduce((s, x) => s + x.A, 0), m = r.reduce((s, x) => s + x.M, 0);
    cell.textContent = pageText('check.ok', { c: n, n, a, m, u: fmtG(t.list[t.list.length - 1], 6) + ' mg/L' });
  }
}
async function loadPanelFile(file) {
  const bytes = new Uint8Array(await file.arrayBuffer());
  let panels;
  try {
    if (/\.json$/i.test(file.name)) panels = readJsonFile(bytes, file.name);
    else if (isWorkbook(file.name)) {
      let book = await readXlsx(bytes, null, file.name);
      const named = book.sheetNames.find((n) => casefold(n) === casefold(SHARED.PANEL_TEMPLATE.sheet));
      if (named !== undefined && named !== book.sheet) book = await readXlsx(bytes, named, file.name);
      panels = panelsFromTable(book);
    } else panels = panelsFromTable(readText(decodeText(bytes, file.name), file.name));
    normalisePanels(panels);
  } catch (e) {
    setStatus('status3', [errorText(e)]);
    return;
  }
  usePanels({ name: file.name, sha256: sha256Hex(bytes), panels }, 'panels.loaded');
}
// fill step 3 from a panel declaration: the pairs of the readings take its concentrations as text
function usePanels(loaded, statusKey) {
  const values = new Map();
  const declared = normalisePanels(loaded.panels);
  const text = (list) => (Array.isArray(list) ? list.map((v) => (typeof v === 'number' ? fmtG(v, 15) : String(v))).join(' ') : '');
  const fillPairs = (pairs) => { for (const pair of pairs) { const p = declared.get(pyKey(pair.panel)); if (p && p.has(pyKey(pair.drug))) values.set(pair.key, text(p.get(pyKey(pair.drug)))); } };
  fillPairs(R.pairs);
  for (const [panel, drugs] of Object.entries(loaded.panels)) for (const [drug, list] of Object.entries(drugs)) if (!values.has(pairKey(panel, drug))) values.set(pairKey(panel, drug), text(list));
  R.loaded = { name: loaded.name, sha256: loaded.sha256, values, panels: loaded.panels, example: !!loaded.example };
  R.edited = false;
  R.conc = new Map(values);
  setStatus('status3', statusKey ? [pageText(statusKey, { name: loaded.name })] : null);
  refresh();
}
// the rows of the panel table to save: the concentrations as typed, separated as the template separates them
function typedPanelRows() {
  return R.pairs.map((pair) => { const t = typed(pair); return [pair.panel, pair.drug, t.error ? (R.conc.get(pair.key) || '') : t.list.map((v) => fmtG(v, 15)).join(SHARED.PANEL_TEMPLATE.separator), pair.readings]; });
}

// ---------- step 4 and the report ----------
function settings() {
  const d = parseDesignEffect($('rdeff').value);
  const ps = [['p90', 0.9], ['p95', 0.95], ['p99', 0.99]].filter(([id]) => $(id).checked).map(([, p]) => p);
  return { iid: $('iid').checked, alpha: $('rlevel').value, d, ps };
}
// D from the box: a number from 1 to 100 with at most two decimals, decimal point or comma
function parseDesignEffect(text) {
  const t = pyStrip(text);
  if (t === '') return 1;
  if (!/^[0-9]+(?:[.,][0-9]{1,2})?$/.test(t)) return null;
  const v = Number(t.replace(',', '.'));
  return v >= 1 && v <= 100 ? v : null;
}
function schedule() {
  clearTimeout(R.timer);
  R.timer = setTimeout(analyseNow, DEBOUNCE_MS);
}
function refresh() {
  // steps 2 and 3 follow the file and the menus at once; the analysis and the report follow after a pause
  renderPreview();
  R.cells = null; R.pairs = [];
  setStatus('status2', null);
  clear($('forms')); clear($('groupsfound')); setStatus('groupstatus', null); setStatus('status3swin', null);
  if (R.swin) {
    // a Sensititre SWIN export: no column menus; the Columns line of the report; the compact layout waits for the panel name
    const o = optionsFromRoles(), info = {};
    $('panelnamebox').hidden = R.swin.layout !== 'compact';
    WHERE.lines = R.source.kind === 'pasted';
    if (R.swin.layout === 'compact' && o.panelName === undefined) setStatus('status3swin', [pageText('panels.swin_compact')]);
    else {
      try { R.cells = readCells(R.raw, readOptions(o), info); } catch (e) { if (!(e instanceof PanelMICError)) throw e; setStatus('status2', [e.message]); }
      if (R.cells) {
        setStatus('status2', [columnsLine(info)]);
        renderForms(R.cells);
        renderGroupsFound(R.cells, o);
        R.pairs = pairsOf(R.cells);
      }
    }
  } else if (R.headed) {
    const o = optionsFromRoles();
    $('panelnamebox').hidden = o.columns.panel !== undefined;
    WHERE.lines = R.source.kind === 'pasted';
    try {
      R.cells = readCells(R.raw, readOptions(o));
    } catch (e) {
      if (!(e instanceof PanelMICError)) throw e;
      setStatus('status2', [e.message]);
    }
    if (R.cells) {
      renderForms(R.cells);
      renderGroupsFound(R.cells, o);
      R.pairs = pairsOf(R.cells);
    }
  }
  renderConcentrations();
  updateBar();
  schedule();
}
// one status line for each panel and drug without tested concentrations, named as the report names a pair (record.pair)
function waitingLines(pairs) {
  if (!pairs.length) return null;
  return pairs.map((pair) => pageText('panels.waiting', { what: pair.panel ? tpl('record.pair', { drug: pair.drug, panel: pair.panel }) : tpl('record.pair.nopanel', { drug: pair.drug }) }));
}
function analyseNow() {
  R.result = null; R.model = null;
  const s = settings();
  setStatus('status4', s.d === null ? [message('deff_format')] : null);
  if (!R.cells || s.d === null || !s.ps.length) { showReport(); return; }
  const o = optionsFromRoles();
  const anyTyped = R.pairs.some((pair) => typed(pair).list.length);
  if (!anyTyped) { renderChecks(null); showReport(); return; }
  WHERE.lines = R.source.kind === 'pasted';
  R.details = {};
  // the command of "To reproduce", for the message of a group above the page limit (it names the command line run)
  const command = reproduceLine(commandOf(o, s, !!R.loaded && !R.edited));
  try {
    // a panel declaration opened from a file and not changed is used as it is (as --panels uses it); else the table of step 3
    R.result = analyseReadings(R.raw, R.loaded && !R.edited ? R.loaded.panels : panelsTyped(), Object.assign(readOptions(o), { iid: s.iid, alpha: s.alpha, designEffect: s.d, ps: s.ps, sha256: R.source.sha256, details: R.details, command }));
  } catch (e) {
    if (!(e instanceof PanelMICError)) throw e;
    setStatus('status5', [e.message]);
    showReport();
    return;
  }
  renderChecks(R.result);
  setStatus('status5', waitingLines(R.pairs.filter((pair) => !typed(pair).list.length)));
  R.context = reportContext(o, s);
  R.model = reportModel(R.result, R.context);
  showReport();
}
// the context of the report, as the command line builds it for the same table, panels and options
function reportContext(o, s) {
  const src = R.source, pasted = src.kind === 'pasted', fromFile = !!R.loaded && !R.edited, panels = fromFile ? R.loaded.panels : panelsTyped();
  const reader = Object.assign({}, R.details);
  delete reader.table; delete reader.names;
  return {
    version: SHARED.version, date: today(),
    readings: { name: pasted ? reportText_('source.pasted') : src.name, sha256: src.sha256, pasted },
    panels: fromFile ? { name: R.loaded.name, sha256: R.loaded.sha256, pasted: false } : { name: reportText_('source.typed'), sha256: null, pasted: true, started_from: R.loaded ? R.loaded.name : null },
    confidence: Number(s.alpha), design_effect: s.d, iid: s.iid, by_names: o.groupBy, percentiles: s.ps.slice(),
    reader, declared: Object.entries(panels).flatMap(([p, drugs]) => Object.keys(drugs).map((d) => [p, d])),
    command: commandOf(o, s, fromFile),
  };
}
// the options of the command line that give this report: a column is named only where the automatic
// recognition would give it another role
function commandOf(o, s, fromFile) {
  // a Sensititre SWIN export has no column options (optionsFromRoles); its columns are those of the export
  const names = R.swin ? [] : R.headed.names, autoHeader = (role) => { const i = R.auto.indexOf(role); return i < 0 ? null : names[i]; };
  const columns = {};
  for (const role of ['species', 'drug', 'panel']) if (o.columns[role] !== undefined && o.columns[role] !== autoHeader(role)) columns[role] = o.columns[role];
  return {
    readings: R.source.kind === 'pasted' ? reportText_('reproduce.pasted') : R.source.name,
    panels: fromFile ? R.loaded.name : reportText_('reproduce.typed'),
    panel_name: o.panelName === undefined ? null : o.panelName, columns,
    mic_column: !o.wide && o.columns.mic !== undefined && o.columns.mic !== autoHeader('mic') ? o.columns.mic : null,
    ignore: o.ignoreColumns, wide: o.wide, drug_columns: o.drugColumns || [], unit_column: o.unitColumn, by: o.groupBy,
    sheet: R.raw.kind === 'xlsx' && R.raw.sheetNames.indexOf(R.raw.sheet) > 0 ? R.raw.sheet : null,
    percentiles: s.ps.slice(), confidence: s.alpha === '0.05' ? 90 : 95, design_effect: s.d, iid: s.iid,
  };
}
function showReport() {
  const sheet = clear($('reportsheet'));
  const ok = R.model !== null;
  for (const id of ['printreport', 'savexlsx', 'savehtml', 'savecsv', 'copylead', 'copypaste', 'copytext']) $(id).disabled = !ok;
  sheet.classList.toggle('waiting', !ok);
  if (ok) sheet.innerHTML = reportHTML(R.model);   // the fragment escapes every text of the table (reportHTML, {x:html})
  else sheet.append(el('p', { text: pageText('report.waiting') }));
  updateBar();
}
function updateBar() {
  const done = [!!R.headed || !!R.swin, !!R.cells, R.pairs.length > 0 && R.pairs.every((pair) => typed(pair).list.length && !typed(pair).error), R.model !== null && $('iid').checked];
  const now = done.indexOf(false);
  for (let k = 0; k < 4; k++) {
    const item = $('bar' + (k + 1)), word = pageText(done[k] ? 'steps.done' : k === now ? 'steps.now' : 'steps.todo');
    item.querySelector('span').textContent = word;
    item.classList.toggle('now', k === now);
  }
}

// ---------- wiring ----------
function readFile(file) {
  file.arrayBuffer().then((buffer) => {
    const bytes = new Uint8Array(buffer);
    openSource({ kind: 'file', name: file.name, bytes, sha256: sha256Hex(bytes), xlsx: isWorkbook(file.name) });
  });
}
$('openfile').addEventListener('click', () => $('fileinput').click());
$('fileinput').addEventListener('change', () => { const f = $('fileinput').files[0]; $('fileinput').value = ''; if (f) readFile(f); });
for (const type of ['dragover', 'drop']) window.addEventListener(type, (e) => e.preventDefault());
$('drop').addEventListener('dragover', () => $('drop').classList.add('over'));
$('drop').addEventListener('dragleave', () => $('drop').classList.remove('over'));
$('drop').addEventListener('drop', (e) => { $('drop').classList.remove('over'); const f = e.dataTransfer && e.dataTransfer.files[0]; if (f) readFile(f); });
$('pasteopen').addEventListener('click', () => { $('pastebox').hidden = false; $('pastetext').focus(); });
$('pastetext').addEventListener('input', () => {
  clearTimeout(R.pasteTimer);
  R.pasteTimer = setTimeout(() => {
    const text = $('pastetext').value;
    $('savepasted').hidden = !text;
    if (!text.trim()) return;
    openSource({ kind: 'pasted', name: reportText_('reproduce.pasted'), text, sha256: sha256Hex(new TextEncoder().encode(text)), xlsx: false });
  }, DEBOUNCE_MS);
});
$('savepasted').addEventListener('click', () => download(reportText_('reproduce.pasted'), new TextEncoder().encode($('pastetext').value), 'text/csv;charset=utf-8'));
$('sheetmenu').addEventListener('change', async () => {
  try { await readSource($('sheetmenu').value); } catch (e) { setStatus('status1', [errorText(e)]); return; }
  findHeader();
});
$('tryexample').addEventListener('click', () => {
  const ex = JSON.parse($('example-data').textContent);
  const bytes = Uint8Array.from(atob(ex.base64), (c) => c.charCodeAt(0));
  R.loaded = null;
  openSource({ kind: 'example', name: ex.name, bytes, sha256: sha256Hex(bytes), xlsx: false }).then(() => {
    const pbytes = new TextEncoder().encode(ex.panels_text);
    usePanels({ name: ex.panels_name, sha256: sha256Hex(pbytes), panels: JSON.parse(ex.panels_text), example: true }, 'check.example');
  });
});
$('openpanels').addEventListener('click', () => $('panelinput').click());
$('panelinput').addEventListener('change', () => { const f = $('panelinput').files[0]; $('panelinput').value = ''; if (f) loadPanelFile(f); });
// the panel table is saved under the name that "To reproduce" gives typed concentrations (reproduce.typed), as CSV or as
// a workbook; the button that saves the file of that name comes first
$('savepanelscsv').addEventListener('click', () => download(stem(reportText_('reproduce.typed')) + '.csv', new TextEncoder().encode(panelsCsvText(typedPanelRows())), 'text/csv;charset=utf-8'));
$('savepanelsxlsx').addEventListener('click', () => download(stem(reportText_('reproduce.typed')) + '.xlsx', panelsXlsx(typedPanelRows(), today()), 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'));
if (isWorkbook(reportText_('reproduce.typed'))) $('savepanelscsv').before($('savepanelsxlsx'));
$('panelname').addEventListener('input', () => { clearTimeout(R.nameTimer); R.nameTimer = setTimeout(refresh, DEBOUNCE_MS); });
for (const id of ['iid', 'rlevel']) $(id).addEventListener('change', schedule);
// at least one percentile stays ticked
for (const id of ['p90', 'p95', 'p99']) $(id).addEventListener('change', () => { if (!['p90', 'p95', 'p99'].some((k) => $(k).checked)) $(id).checked = true; schedule(); });
$('rdeff').addEventListener('input', schedule);
const fileStem = () => (R.source.kind === 'pasted' ? 'pasted' : stem(R.source.name));
$('printreport').addEventListener('click', () => {
  const root = $('printroot');
  root.innerHTML = reportHTML(R.model);
  document.body.classList.add('printing-report');
  window.print();
});
window.addEventListener('afterprint', () => { document.body.classList.remove('printing-report'); clear($('printroot')); });
$('savehtml').addEventListener('click', () => download(fileStem() + '-panel-mic-report.html', new TextEncoder().encode(reportDocument(R.model)), 'text/html;charset=utf-8'));
$('savexlsx').addEventListener('click', () => download(fileStem() + '-panel-mic-results.xlsx', resultsXlsx(R.result, R.model, R.context), 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'));
$('savecsv').addEventListener('click', () => download(fileStem() + '-panel-mic-results.csv', new TextEncoder().encode(resultsCsvText(R.result)), 'text/csv;charset=utf-8'));
$('copylead').addEventListener('click', () => copyText(leadTableText(R.model), 'copied3'));
$('copypaste').addEventListener('click', () => copyText(pasteText(R.model), 'copied3'));
$('copytext').addEventListener('click', () => copyText(reportText(R.model), 'copied3'));
showReport();
// ---------- end of the readings user interface ----------

// ---------- counts sections: decision, the value to report and the next step in the words of the report ----------
// the swatch of a decision: a bar in the Fig 3 fill (unresolved: white with a border), always beside the words
const swatch = (r) => '<span class="sw ' + (r.decision === 'within the panel' ? 'within' : r.decision === 'above the panel' ? 'above' : 'unres') + '"></span>';
function countsDecision(r, name, u) {
  const top = u === '' || u === null || u === undefined ? 'U' : fill(SHARED.REPORT_TEMPLATES.u, { u: Number(u), unit: 'mg/L' });
  if (r.decision === 'within the panel') return '<span class="nw">' + swatch(r) + '<b>' + esc(r.decision) + '</b></span><br>' + esc(fill(SHARED.PAGE_TEMPLATES['decision.line.within'], { u: top, q: name }));
  if (r.decision === 'above the panel') return '<span class="nw">' + swatch(r) + '<b>' + esc(r.decision) + '</b></span><br>' + esc(fill(SHARED.PAGE_TEMPLATES['decision.line.above'], { u: top }));
  return '<span class="nw">' + swatch(r) + '<b>' + esc(r.decision) + ':</b></span><br><span class="nw">' + esc(r.type) + '</span>';
}
// English ordinal of a rank: 1st, 2nd, 3rd, 4th, 11th, 12th, 13th, 21st
const ordinal = (k) => big(k) + (k % 100 >= 11 && k % 100 <= 13 ? 'th' : ['th', 'st', 'nd', 'rd', 'th', 'th', 'th', 'th', 'th', 'th'][k % 10]);
// within the panel from counts: where the sample value and the ends of its interval are in the sorted readings
function countsRecipe(r, n, m, p, name, level) {
  if (m > 0) return SHARED.PAGE_TEMPLATES['recipe.unclear'];
  const values = { n, q: name, level, r_low: ordinal(exactRank(n, String(p))), hi: ordinal(n - r.within) };
  if (r.above === null) return fill(SHARED.PAGE_TEMPLATES['recipe.open_low'], values);
  return fill(SHARED.PAGE_TEMPLATES.recipe, Object.assign(values, { lo: ordinal(n - r.above + 1) }));
}
// the short action of the report and, when it differs, the 3.0.0 sentence of the page "In full"
function countsNext(r, n, a, m, p, name, alpha, u, d) {
  const top = u === '' || u === null || u === undefined ? 'U' : fill(SHARED.REPORT_TEMPLATES.u, { u: Number(u), unit: 'mg/L' });
  const result = { quantile: name, A: a, M: m, n, next_step: r.next, advice: adviceRecord(r, n, a, p, alpha, d), decision: r.decision, unresolved_type: r.type };
  const kind = r.decision === 'within the panel' ? 'within' : r.decision === 'above the panel' ? 'above' : r.type === 'too few isolates' ? 'too_few' : r.reread !== null ? 'unclear' : 'above_u';
  const short = shortNext(result, kind, top);
  return '<b>' + esc(short) + '</b>' + (sameSentence(short, r.next) ? '' : '<p class="full">' + esc(SHARED.REPORT_TEMPLATES['pct.label.full']) + ': ' + esc(r.next) + '</p>');
}
const nameHtml = (text) => italicHtml(text);

// ---------- one group ----------
function readSingle() {
  return { g: $('g').value.trim(), n: int($('n').value), a: int($('a').value), m: int($('m').value), u: conc($('u').value), alpha: $('level').value, d: deff($('d').value) };
}
function single() {
  const s = readSingle();
  const problem = checkCounts(s.n, s.a, s.m) || (Number.isNaN(s.u) ? 'U must be a positive number in mg/L' : null) || (Number.isNaN(s.d) ? deffProblem : null);
  saveHash(s);
  if (problem) { $('single').innerHTML = '<p class="error">' + esc(problem) + '</p>'; $('map1').innerHTML = ''; return; }
  const results = PERCENTILES.map(([p, name]) => words(s.n, s.a, s.m, p, name, s.alpha, s.u, s.d));
  const level = s.alpha === '0.025' ? '95%' : '90%';
  let html = '<table class="cards"><thead><tr><th>Percentile</th><th>Decision</th><th>Report</th><th>Next step</th><th class="num">Within if A + M &le;</th><th class="num">Above if A &ge;</th></tr></thead><tbody>';
  PERCENTILES.forEach(([p, name], i) => {
    const r = results[i];
    html += '<tr><td data-label="Percentile"><b>' + name + '</b></td><td data-label="Decision">' + countsDecision(r, name, s.u) + '</td><td data-label="Report">' + esc(r.report) +
            (r.decision === 'within the panel' ? '<p class="recipe">' + esc(countsRecipe(r, s.n, s.m, p, name, level)) + '</p>' : '') +
            '</td><td data-label="Next step">' + countsNext(r, s.n, s.a, s.m, p, name, s.alpha, s.u, s.d) + '</td><td class="num" data-label="Within if A + M &le;">' + (r.within === null ? 'none' : big(r.within)) +
            '</td><td class="num" data-label="Above if A &ge;">' + (r.above === null ? 'none' : big(r.above)) + '</td></tr>';
  });
  html += '</tbody></table><p class="muted">' + (s.g ? nameHtml(s.g) + '. ' : '') + 'n = ' + big(s.n) + ', A = ' + big(s.a) + ', M = ' + big(s.m) + '; readings definitely at or below U: ' + big(s.n - s.a - s.m) +
          '; unclear readings per 100 isolates: ' + (100 * s.m / s.n).toFixed(1) + '. Confidence ' + levelText(s.alpha) + '.' +
          (s.d === 1 ? '' : ' Design effect ' + s.d + ': the rule uses n/D = ' + big(Math.round(10 * s.n / s.d) / 10) + ' effective isolates for within and n/D<sub>above</sub> = ' + big(Math.round(10 * s.n / (1 + 1.2 * (s.d - 1))) / 10) + ' for above (D<sub>above</sub> = ' + Math.round(1000 * (1 + 1.2 * (s.d - 1))) / 1000 + '); the thresholds and numbers of isolates shown are isolates tested.') +
          ' &ldquo;none&rdquo;: no count gives this decision at this n.</p>';
  $('single').innerHTML = html + moreIsolates(s, results);
  drawMaps($('map1'), [{ group: s.g, n: s.n, a: s.a, m: s.m, results }], s.alpha, Number($('zoom1').value), true, 's', s.d);
}
// probabilities of a decision when isolates are added to an unresolved group (independent isolates)
function moreIsolates(s, results) {
  const totals = [2, 3, 5].map((f) => f * s.n).filter((N) => N <= NMAX);
  const open = PERCENTILES.map(([p, name], i) => [p, name, results[i]]).filter(([, , r]) => r.decision === 'unresolved');
  if (s.d !== 1 || !totals.length || !open.length) return '';
  let html = '<h3>Probability of a decision with more isolates</h3><table class="cards"><thead><tr><th>Percentile</th>' +
    totals.map((N) => '<th>' + big(N) + ' isolates in total</th>').join('') + '</tr></thead><tbody>';
  for (const [p, name] of open) {
    html += '<tr><td data-label="Percentile"><b>' + name + '</b></td>' + totals.map((N) => {
      const c = chancesWithMore(s.n, s.a, s.m, N, p, s.alpha);
      return '<td data-label="' + big(N) + ' isolates in total">within ' + Math.round(100 * c.within) + '%, above ' + Math.round(100 * c.above) + '%</td>';
    }).join('') + '</tr>';
  }
  return html + '</tbody></table><p class="muted">Calculated from the share of the present readings and the variation of new ones (see Method). ' +
    'The rest up to 100% is the probability that the percentile stays unresolved. Fix the total before testing the added isolates.</p>';
}
function planning() {
  const t = String($('ps').value).trim().replace('%', '').replace(',', '.'), share = /^\d*\.?\d+$/.test(t) ? Number(t) : NaN;
  if (!(share >= 0 && share <= 100)) { $('plan').innerHTML = '<p class="error">The expected share must be a number from 0 to 100</p>'; return; }
  const alpha = $('pl').value, target = Number($('pt').value);
  let html = '<table class="cards"><thead><tr><th>Percentile</th><th>Lies</th><th class="num">Isolates needed</th></tr></thead><tbody>';
  for (const [p, name] of PERCENTILES) {
    const need = isolatesPlanned(share / 100, p, alpha, target), within = share / 100 <= 1 - p + 1e-12;
    html += '<tr><td data-label="Percentile"><b>' + name + '</b></td><td data-label="Lies">' + (within ? 'at or below U' : 'above U') +
      '</td><td class="num" data-label="Isolates needed">' + (need === null ? 'more than ' + big(NMAX) : big(need)) + '</td></tr>';
  }
  $('plan').innerHTML = html + '</tbody></table><p class="muted">Share above U ' + esc(String(share)) + '%, probability ' + Math.round(100 * target) + '%, confidence ' + levelText(alpha) + ', independent isolates.</p>';
}
function saveHash(s) {
  const q = new URLSearchParams();
  if (s.g) q.set('group', s.g);
  q.set('n', $('n').value.trim()); q.set('A', $('a').value.trim()); q.set('M', $('m').value.trim());
  if (s.u) q.set('U', s.u);
  if (s.alpha === '0.05') q.set('level', '90');
  if (s.d !== 1 && !Number.isNaN(s.d)) q.set('D', String(s.d));
  try { history.replaceState(null, '', '#' + q.toString()); } catch (e) { /* some browsers block this for local files */ }
}
function loadHash() {
  if (!location.hash || location.hash.length < 2) return;
  const q = new URLSearchParams(location.hash.slice(1));
  const set = (id, key) => { $(id).value = q.get(key) || ''; };
  set('g', 'group'); set('n', 'n'); set('a', 'A'); set('m', 'M'); set('u', 'U');
  if (q.get('level') === '90') $('level').value = '0.05';
  $('d').value = q.get('D') || '1';
}

// ---------- many groups ----------
let lastRows = null;
const HEAD = { group: 'group', name: 'group', n: 'n', isolates: 'n', a: 'A', above: 'A', m: 'M', unclear: 'M', u: 'U' };
function parseBatch(text) {
  const lines = text.split(/\r?\n/).filter((l) => l.trim() !== '');
  const rows = [];
  let order = ['group', 'n', 'A', 'M', 'U'];
  lines.forEach((line, i) => {
    const sep = line.includes('\t') ? '\t' : line.includes(';') ? ';' : ',';
    const f = line.split(sep).map((x) => x.trim());
    if (i === 0 && f.length >= 2 && Number.isNaN(int(f[1]))) {
      const named = f.map((x) => HEAD[x.toLowerCase()] || null);
      if (['group', 'n', 'A', 'M'].every((k) => named.includes(k))) order = named;
      return;
    }
    const get = (k) => { const j = order.indexOf(k); return j < 0 || f[j] === undefined ? '' : f[j]; };
    if (f.length < 4 || f.length > order.length) {
      rows.push({ line: i + 1, group: f[0] || '', error: 'expected the columns group, n, A, M and optionally U' }); return;
    }
    const g = get('group'), n = int(get('n')), a = int(get('A')), m = int(get('M')), u = conc(get('U'));
    const problem = checkCounts(n, a, m) || (Number.isNaN(u) ? 'U must be a positive number in mg/L' : null);
    rows.push(problem ? { line: i + 1, group: g, error: problem } : { line: i + 1, group: g, n, a, m, u });
  });
  return rows;
}
function many() {
  const alpha = $('level2').value, d = deff($('d2').value), rows = parseBatch($('batch').value);
  const stop = !rows.length ? 'Paste at least one line.' : Number.isNaN(d) ? deffProblem : null;
  if (stop) { $('many').innerHTML = '<p class="error">' + esc(stop) + '</p>'; $('manysum').innerHTML = ''; $('map2wrap').style.display = 'none'; $('download').disabled = $('copytsv').disabled = true; lastRows = null; return; }
  for (const r of rows) if (!r.error) r.results = PERCENTILES.map(([p, name]) => words(r.n, r.a, r.m, p, name, alpha, r.u, d));
  const ok = rows.filter((r) => !r.error);
  // summary as in Fig 4A
  const cats = [['within the panel', null], ['above the panel', null], ['unresolved', 'too few isolates'], ['unresolved', 'readings above U']];
  let sum = '<table class="summary"><thead><tr><th>' + ok.length + ' group' + (ok.length === 1 ? '' : 's') + '</th><th>within the panel</th><th>above the panel</th><th>unresolved: too few isolates</th><th>unresolved: readings above U</th></tr></thead><tbody>';
  PERCENTILES.forEach(([, name], i) => {
    sum += '<tr><td><b>' + name + '</b></td>' + cats.map(([d, t]) => {
      const k = ok.filter((r) => r.results[i].decision === d && r.results[i].type === t).length;
      return '<td>' + k + (ok.length ? ' (' + Math.round(100 * k / ok.length) + '%)' : '') + '</td>';
    }).join('') + '</tr>';
  });
  $('manysum').innerHTML = ok.length ? sum + '</tbody></table>' : '';
  let html = '<table class="cards"><thead><tr><th>Group</th><th class="num">n</th><th class="num">A</th><th class="num">M</th><th class="num">U, mg/L</th>' +
             PERCENTILES.map(([, name]) => '<th>' + name + '</th>').join('') + '<th>Next step for MIC90</th></tr></thead><tbody>';
  for (const r of rows) {
    if (r.error) { html += '<tr><td data-label="Group">' + nameHtml(r.group) + '</td><td colspan="8" class="error">Line ' + r.line + ': ' + esc(r.error) + '</td></tr>'; continue; }
    html += '<tr><td data-label="Group">' + nameHtml(r.group) + '</td><td class="num" data-label="n">' + big(r.n) + '</td><td class="num" data-label="A">' + big(r.a) + '</td><td class="num" data-label="M">' + big(r.m) +
            '</td><td class="num" data-label="U, mg/L">' + esc(r.u ? r.u : '') + '</td>' + PERCENTILES.map(([, name], i) => '<td data-label="' + name + '">' + badge(r.results[i]) + '</td>').join('') +
            '<td data-label="Next step for MIC90">' + countsNext(r.results[0], r.n, r.a, r.m, 0.9, 'MIC90', alpha, r.u, d) + '</td></tr>';
  }
  $('many').innerHTML = html + '</tbody></table><p class="muted">Confidence ' + levelText(alpha) + '.' + (d === 1 ? '' : ' Design effect ' + d + ' for all groups (n and the counts divided by D; above uses D<sub>above</sub> = 1 + 1.2 (D &minus; 1)).') +
    ' The CSV and the copied table also give the reporting phrase and the next step for P95 and P99, in full.</p>';
  lastRows = { rows, alpha, d };
  $('download').disabled = $('copytsv').disabled = false;
  if (ok.length) { $('map2wrap').style.display = ''; drawMaps($('map2'), ok.map((r) => ({ group: r.group, n: r.n, a: r.a, m: r.m, results: r.results })), alpha, Number($('zoom2').value), false, 'b', d); }
  else $('map2wrap').style.display = 'none';
}
function resultLines() {
  const head = ['group', 'n', 'A', 'M', 'U (mg/L)', 'confidence', 'design effect'];
  for (const [, name] of PERCENTILES) head.push(name + ' decision', name + ' type', name + ' report as', name + ' next step', name + ' within if A+M <=', name + ' above if A >=');
  const lines = [head];
  for (const r of lastRows.rows) {
    if (r.error) { lines.push([r.group, '', '', '', '', levelText(lastRows.alpha), lastRows.d, 'line ' + r.line + ': ' + r.error]); continue; }
    const row = [r.group, r.n, r.a, r.m, r.u, levelText(lastRows.alpha), lastRows.d];
    for (const x of r.results) row.push(x.decision, x.type || '', x.report, x.next, x.within === null ? 'none' : x.within, x.above === null ? 'none' : x.above);
    lines.push(row);
  }
  return lines;
}
const csvCell = (v) => /[",;\n]/.test(String(v)) ? '"' + String(v).replace(/"/g, '""') + '"' : String(v);
function save(name, lines) {
  const blob = new Blob(['﻿' + lines.map((l) => l.map(csvCell).join(',')).join('\r\n') + '\r\n'], { type: 'text/csv;charset=utf-8' });
  const link = document.createElement('a');
  link.href = URL.createObjectURL(blob); link.download = name;
  document.body.appendChild(link); link.click(); link.remove();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}
function copyText(text, note) {
  const done = () => { $(note).textContent = 'Copied.'; setTimeout(() => { $(note).textContent = ''; }, 2500); };
  const fallback = () => {
    const t = document.createElement('textarea'); t.value = text; t.setAttribute('readonly', ''); t.style.position = 'fixed'; t.style.opacity = '0';
    document.body.appendChild(t); t.select();
    try { document.execCommand('copy'); done(); } catch (e) { $(note).textContent = 'Copying is blocked here; use Download CSV.'; }
    t.remove();
  };
  if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(text).then(done, fallback); else fallback();
}
function downloadThresholds() {
  const head = ['n'];
  for (const alpha of ['0.025', '0.05']) for (const [, name] of PERCENTILES)
    head.push(name + ' ' + levelText(alpha) + ' within if A+M <=', name + ' ' + levelText(alpha) + ' above if A >=');
  const lines = [head];
  for (let n = 1; n <= NMAX; n++) {
    const row = [n];
    for (const alpha of ['0.025', '0.05']) for (const [p] of PERCENTILES) {
      const t = thresholds(n, p, alpha);
      row.push(t.within === null ? 'none' : t.within, t.above === null ? 'none' : t.above);
    }
    lines.push(row);
  }
  save('counting_rule_thresholds_n1-' + NMAX + '.csv', lines);
}
const EXAMPLE = 'group,n,A,M,U\nC. jejuni streptomycin Spain 2016,161,6,0,16\nC. jejuni nalidixic acid Spain 2016,161,119,0,64\nC. jejuni ciprofloxacin Spain 2016,161,19,0,16\nE. faecium chloramphenicol NARMS 2007 pork chops,33,0,0,32\nM. tuberculosis ethionamide UKMYC6 laboratory 10,767,48,50,8';

const passed = selfCheck();
$('selfcheck').textContent = passed
  ? 'On opening, the page checked its stored thresholds against all ' + TABLE2['0.9'].length + ' rows of Table 1 of the article: they agree.'
  : 'On opening, the stored thresholds did not reproduce Table 1 of the article.';
if (!passed) $('selfcheck-warning').style.display = 'block';
loadHash();
for (const id of ['g', 'n', 'a', 'm', 'u', 'level', 'd', 'zoom1']) $(id).addEventListener('input', single);
for (const id of ['ps', 'pt', 'pl']) $(id).addEventListener('input', planning);
$('d2').addEventListener('change', () => { if (lastRows) many(); });
$('run').addEventListener('click', many);
$('example').addEventListener('click', () => { $('batch').value = EXAMPLE; many(); });
$('download').addEventListener('click', () => { if (lastRows) save('counting_rule_results.csv', resultLines()); });
$('copytsv').addEventListener('click', () => { if (lastRows) copyText(resultLines().map((l) => l.join('\t')).join('\n'), 'copied2'); });
$('level2').addEventListener('change', () => { if (lastRows) many(); });
$('zoom2').addEventListener('change', () => { if (lastRows) many(); });
$('thresholds').addEventListener('click', downloadThresholds);
$('copylink').addEventListener('click', () => copyText(location.href, 'copied1'));
$('print').addEventListener('click', () => window.print());
single();
planning();
</script>
</body>
</html>
'''

if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'docs/index.html')
