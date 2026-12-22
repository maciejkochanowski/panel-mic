"""What must not change in the calculator page: the rule block, the stored thresholds, the self-check, and what must hold of the file:
one self-contained page with a Content-Security-Policy, no network, no storage, nothing copied from the package by hand."""
import hashlib
import importlib.util
import json
import re
import subprocess
import sys

import pytest

from page_support import PAGE, PAGE_3_0_0, ROOT, needs_node, run_node

PAGE_TEXT = PAGE.read_text(encoding='utf-8')
#: SHA-256 of the text of <script id="rule"> in the page of version 3.0.0 (docs/index.html at the tag v3.0.0)
RULE_HASH_3_0_0 = '537716c23b643f6e12ec9f08f952d9f5408cb70d7bebbd6138a22ffed8992ded'
CSP = ("<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
       "img-src data:; connect-src 'none'; form-action 'none'; base-uri 'none'\">")


def rule_block(text):
    return re.search(r'<script id="rule">(.*?)</script>', text, re.S).group(1)


def old_page():
    if PAGE_3_0_0.is_file():
        return PAGE_3_0_0.read_text(encoding='utf-8')
    run = subprocess.run(['git', '-C', str(ROOT), 'show', 'v3.0.0:docs/index.html'], capture_output=True, text=True, encoding='utf-8')
    if run.returncode != 0:
        pytest.skip('the tag v3.0.0 is not available')
    return run.stdout


def thresholds_of(text):
    return json.loads(re.search(r'const THRESHOLDS = (\{.*?\});', text).group(1))


def test_the_recorded_hash_is_that_of_the_released_page():
    assert hashlib.sha256(rule_block(old_page()).encode('utf-8')).hexdigest() == RULE_HASH_3_0_0


def without_share_step(block):
    """The rule block without its stored thresholds and without the next step at an unchanged share (from the end of
    isolatesForWithin to advice), with the thresholds kept up to NMAX as in 3.0.0."""
    block = re.sub(r'const THRESHOLDS = \{.*?\};', 'const THRESHOLDS = ...;', block)
    start = block.index('  return null;\n}\n', block.index('function isolatesForWithin(')) + len('  return null;\n}\n')
    block = block[:start] + block[block.index('function advice('):]
    block = block.replace('const NMAX = THRESHOLDS.n_max, NEXT = THRESHOLDS.n_ext;  // thresholds are kept up to NEXT for isolatesAtShare',
                          'const NMAX = THRESHOLDS.n_max;')
    return block.replace('NEXT', 'NMAX')


def test_rule_block_is_unchanged():
    """The block holds the stored thresholds, the table, decide, advice and the self-check: byte for byte as in 3.0.0 except
    the version string and the correction of 3.1.1, in which isolatesAtShare checks numbers of isolates above NMAX, with
    thresholds kept up to NEXT (CHANGELOG; the thresholds are compared in test_stored_thresholds_equal_those_of_3_0_0)."""
    assert hashlib.sha256(rule_block(old_page()).encode('utf-8')).hexdigest() == RULE_HASH_3_0_0
    assert without_share_step(rule_block(PAGE_TEXT)) == without_share_step(rule_block(old_page()))


def test_stored_thresholds_equal_those_of_3_0_0():
    """Up to n = 5,000 the stored thresholds are those of 3.0.0; 3.1.1 stores them up to 15,000 for isolatesAtShare."""
    new, old = thresholds_of(PAGE_TEXT), thresholds_of(old_page())
    assert old['panel_mic_version'] == '3.0.0'
    assert new['n_max'] == old['n_max'] == 5000 and new['n_ext'] == 15000
    assert {key: dict(s, w_steps=[n for n in s['w_steps'] if n <= 5000], b_steps=[n for n in s['b_steps'] if n <= 5000])
            for key, s in new['series'].items()} == old['series']
    assert re.search(r'const TABLE2 = (\{.*?\});', PAGE_TEXT).group(1) == re.search(r'const TABLE2 = (\{.*?\});', old_page()).group(1)


@needs_node
def test_self_check_passes():
    assert json.loads(run_node('thresholds.js'))['selfCheck'] is True


def test_content_security_policy_is_the_first_element_after_the_charset():
    assert '<meta charset="utf-8">\n' + CSP + '\n' in PAGE_TEXT
    outside = re.sub(r'<script id="shared" type="application/json">.*?</script>', '', PAGE_TEXT, flags=re.S)
    assert outside.count('Content-Security-Policy') == 1      # the shared data hold the report file's own policy


FORBIDDEN = ['fetch', 'XMLHttpRequest', 'WebSocket', 'sendBeacon', 'localStorage', 'sessionStorage', 'document.cookie', 'indexedDB', 'EventSource', 'importScripts']


@pytest.mark.parametrize('name', FORBIDDEN)
def test_no_network_and_no_storage_api(name):
    assert not re.search(r'(?<![A-Za-z_])' + re.escape(name) + r'(?![A-Za-z_])', PAGE_TEXT), name


def test_one_self_contained_file():
    assert not re.search(r'<script[^>]*\ssrc=', PAGE_TEXT)
    assert not re.search(r'<link[^>]*rel=["\']?stylesheet', PAGE_TEXT)
    assert not re.search(r'(src|href)=["\']https?://', PAGE_TEXT.replace('href="https://github.com/maciejkochanowski/panel-mic', ''))
    assert not re.search(r'url\(\s*["\']?https?:', PAGE_TEXT)
    assert PAGE_TEXT.count('<script') == PAGE_TEXT.count('</script>')


def test_no_grey_text_and_no_middle_dot():
    for dot in ('\u00b7', '\u2022', '\u22c5', '\u2219'):
        assert dot not in PAGE_TEXT, hex(ord(dot))
    assert '--muted:#000;' in PAGE_TEXT
    style = re.search(r'<style>(.*?)</style>', PAGE_TEXT, re.S).group(1)
    for colour in re.findall(r'(?<![-\w])color:\s*(#[0-9a-fA-F]{3,6}|[a-z]+)', style):
        assert colour.lower() in ('#000', '#000000', 'black', 'var', 'inherit'), colour
    assert 'fill="#333"' not in PAGE_TEXT
    # a placeholder is drawn grey by the browser (Chrome: rgb(117, 117, 117)); the page has none
    assert not re.search(r'<(?:input|textarea)\b[^>]*\splaceholder=', PAGE_TEXT)


def test_every_colour_of_the_page_is_black_white_a_figure_grey_or_a_decision_fill():
    """Black, white, the two greys of the figures (#404040 for readings above U, #8c8c8c) and the fills of the decision map; the
    decision maps of the counts sections draw their lines and points in black (3.0.0 used #111)."""
    allowed = {'#000', '#000000', '#fff', '#ffffff', '#404040', '#8c8c8c', '#d2d8e3', '#e2e2e2'}
    colours = {c.lower() for c in re.findall(r'(?<![&\w])#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b', PAGE_TEXT)}
    assert colours and colours <= allowed, colours - allowed


def load_build_page():
    spec = importlib.util.spec_from_file_location('build_page_under_test', ROOT / 'tools' / 'build_page.py')
    module = importlib.util.module_from_spec(spec)
    sys.modules['build_page_under_test'] = module
    spec.loader.exec_module(module)
    return module


def test_the_shared_data_in_the_page_are_those_of_the_package():
    """The page holds no copy of its own: the block is the package's data, with the package's version."""
    embedded = json.loads(re.search(r'<script id="shared" type="application/json">(.*?)</script>', PAGE_TEXT, re.S).group(1).replace('<\\/', '</'))
    build = load_build_page()
    wanted = json.loads(json.dumps(build.shared_data()))
    assert embedded == wanted
    import panel_mic
    assert embedded['version'] == panel_mic.__version__ == thresholds_of(PAGE_TEXT)['panel_mic_version']


def block(name):
    return re.search(r'<script id="' + name + r'">(.*?)</script>', PAGE_TEXT, re.S).group(1)


def interface_script():
    """The user interface of the section From readings (the rest of the main script is the counts sections of 3.0.0,
    whose words() and tables keep their own 3.0.0 text)."""
    return re.search(r'// ---------- readings user interface ----------\n(.*?)// ---------- end of the readings user interface', PAGE_TEXT, re.S).group(1)


def test_the_scripts_hold_no_rule_text_or_words_of_their_own():
    """Aliases, tokens, unit names, messages, problem texts, report and page templates are read from SHARED, not typed
    into the scripts (the readings and report blocks and the user interface)."""
    shared = load_build_page().shared_data()
    texts = [*shared['MISSING_TOKENS'], *shared['UNITS'], *shared['UNIT_COLUMN_NAMES'], 'antibiotic', 'antimicrobial', 'organism', 'mic result',
             'tested concentrations', *shared['MIC_HEADERS'][1:], *shared['UNIT_TOKENS']]
    templates = [*shared['MESSAGES'].values(), *shared['PROBLEM_MESSAGES'].values(), *shared['REPORT_TEMPLATES'].values(),
                 *shared['PAGE_TEMPLATES'].values(), *[t for pair in shared['TERMS'] for t in pair], *[t for _, t in shared['FIGURE_KEY']]]
    # the fixed pieces of every template (the text between its placeholders)
    pieces = [p for t in templates for p in re.split(r'\{[^}]*\}', t) if len(p.strip()) > 14]
    # words that are also names in the code: the fill value 'none' of SVG and spreadsheet markup, the pattern 'unit', and
    # the literal null of JSON's grammar in the page's JSON reader (Python's json scanner has the same word)
    texts = [x for x in texts if x not in ('none', 'unit', 'null')]
    # the decision words of 3.0.0 are values of the result fields that the code compares, as report.decision_kind does
    pieces = [p for p in pieces if p.strip() not in ('within the panel', 'above the panel')]
    for name, script in (('readings', block('readings')), ('report', block('report')), ('interface', interface_script())):
        code = re.sub(r'^\s*//.*$|\s//\s.*$', '', script, flags=re.M)      # comments
        found = [x for x in texts if x and len(x) > 3 and (f"'{x}'" in code or f'"{x}"' in code)]
        found += [p for p in pieces if p in code]
        assert not found, (name, found[:10])


def test_page_texts_and_the_example_come_from_the_package():
    import base64
    import panel_mic
    from pathlib import Path
    from panel_mic import shared
    assert '__PAGE[' not in PAGE_TEXT
    for key in ('steps.1', 'steps.4', 'button.print', 'button.xlsx', 'step4.label', 'panel.all_rows'):
        assert shared.escape_html(shared.PAGE_TEMPLATES[key]) in PAGE_TEXT, key
    example = json.loads(re.search(r'<script id="example-data" type="application/json">(.*?)</script>', PAGE_TEXT, re.S).group(1).replace('<\\/', '</'))
    folder = Path(panel_mic.__file__).parent / 'examples'
    assert base64.b64decode(example['base64']) == (folder / shared.PAGE_EXAMPLE['readings']).read_bytes()
    assert example['panels_text'] == (folder / shared.PAGE_EXAMPLE['panels']).read_text(encoding='utf-8')
    css = re.search(r'<style id="report-css">\n(.*?)</style>', PAGE_TEXT, re.S).group(1)
    assert css == shared.CSS


def test_every_text_of_the_section_from_readings_is_a_page_text_of_the_package():
    """The written HTML of the section From readings (headings, help lines, labels, buttons) holds no words of its own:
    every key the builder fills is in PAGE_TEMPLATES and is in the page as filled, and every text between the tags of
    the section is part of one of those texts (or a percentile name, a step number)."""
    import html
    from panel_mic import shared
    build = load_build_page()
    keys = set(re.findall(r'__PAGE\[([A-Za-z0-9_.]+)\]__', build.TEMPLATE))
    assert keys <= set(shared.PAGE_TEMPLATES), keys - set(shared.PAGE_TEMPLATES)
    texts = {}
    for key in keys:
        values = {name: shared.PAGE_TEMPLATES[other] for name, other in build.PAGE_VALUES.get(key, {}).items()}
        texts[key] = shared.fill(shared.PAGE_TEMPLATES[key], values)
        assert shared.escape_html(texts[key]) in PAGE_TEXT, key
    assert texts['step2.roles'].count(shared.PAGE_TEMPLATES['role.isolate']) == 1
    section = re.search(r'<section id="from-readings">(.*?)</section>', PAGE_TEXT, re.S).group(1)
    allowed = [*texts.values(), *shared.PERCENTILE_NAMES.values()]
    for piece in re.findall(r'>([^<]+)<', section):
        piece = html.unescape(piece).strip()
        if not piece or piece.isdigit():
            continue
        assert any(piece in text for text in allowed), piece


def test_the_counts_sections_keep_every_control_of_3_0_0():
    old = old_page()
    for ident in re.findall(r'\sid="([a-z0-9]+)"', re.search(r'<h2>One group</h2>(.*?)<h2>Method</h2>', old, re.S).group(1)):
        assert f'id="{ident}"' in PAGE_TEXT, ident
    assert PAGE_TEXT.count('id="many"') == 1 and PAGE_TEXT.count('id="example"') == 1
