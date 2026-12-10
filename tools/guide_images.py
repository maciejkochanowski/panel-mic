"""Images of docs/GUIDE.md: python tools/guide_images.py [wells] [page] [report]

Draws docs/img/wells.png (how readings count at U), writes the printable report of two example runs with Panel-MIC,
and takes screenshots of those reports and of docs/index.html for the other docs/img/*.png. Without arguments it makes
all three parts; name parts to make only those: the page screenshots show docs/index.html as built, the report
screenshots show the reports of the installed package. Needs Panel-MIC with openpyxl, and matplotlib, SciencePlots,
Pillow and Playwright with Chrome or Chromium, none of which Panel-MIC itself needs. All text in the images is black;
the only colour is the fill of a decision, as in Fig 2 of the article.
"""
import json
import os
import sys
import tempfile
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import scienceplots  # noqa: F401  (registers the 'science' style)
from matplotlib.patches import Circle, Rectangle
from PIL import Image
from playwright.sync_api import sync_playwright

from panel_mic.cli import main

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/'docs'/'img'
CHROME = Path('/usr/bin/google-chrome')
EPOCH = '1796774400'   # 9 December 2026, the date of the reports shown in the guide
G, C, Q, X = 'growth', 'clear', 'unread', 'absent'
GREY, LIGHT, BAND = '#6e6e6e', '#d4d4d4', '#ececec'
IMAGES = {'wells': ['wells.png'],
          'page': ['page_readings.png', 'page_concentrations.png', 'page_one_group.png', 'page_map.png',
                   'page_many_groups.png'],
          'report': ['report_summary.png', 'report_group.png']}


def well(ax, x, y, kind, r=0.34):
    if kind == X:
        ax.add_patch(Circle((x, y), r, facecolor='none', edgecolor='black', lw=0.8, ls=(0, (2, 2))))
        return
    ax.add_patch(Circle((x, y), r, facecolor={G: GREY, C: 'white', Q: LIGHT}[kind], edgecolor='black', lw=0.8))
    if kind == Q:
        ax.text(x, y - 0.02, '?', ha='center', va='center', fontsize=9, fontweight='bold')


def wells():
    """Five isolates on a panel from 0.25 to 16 mg/L: their readings and how they count at U."""
    plt.style.use(['science', 'no-latex'])
    plt.rcParams.update({'font.family': 'sans-serif', 'font.sans-serif': ['Arial', 'Liberation Sans', 'DejaVu Sans'],
                         'font.size': 9, 'text.color': 'black'})
    rows = [([G, G, G, C, C, C, C], '2', 'n', ''),
            ([C, C, C, C, C, C, C], '≤0.25', 'n', ''),
            ([G, G, G, G, G, G, G], '>16', 'n and A', 'growth in every well'),
            ([G, G, G, G, G, G, Q], '≥16', 'n and M', 'top well cannot be read'),
            ([G, G, G, G, G, G, X], '>8', 'n and M', 'older panel, no 16 mg/L well')]
    fig, ax = plt.subplots(figsize=(8.2, 3.05))
    ax.set_xlim(-2.2, 16.6); ax.set_ylim(-1.75, 6.15); ax.set_aspect('equal'); ax.axis('off')
    ax.add_patch(Rectangle((5.55, -0.55), 0.9, 6.25, facecolor=BAND, edgecolor='none', zorder=0))
    for i, c in enumerate(['0.25', '0.5', '1', '2', '4', '8', '16']):
        ax.text(i, 5.45, c, ha='center', va='center')
    ax.text(3, 6.0, 'Concentration (mg/L)', ha='center', va='center')
    ax.text(6, -0.85, 'U', ha='center', va='center', fontweight='bold')
    ax.text(7.35, 5.45, 'Reading', ha='left', va='center', fontweight='bold')
    ax.text(9.7, 5.45, 'Counted in', ha='left', va='center', fontweight='bold')
    for k, (kinds, reading, counted, note) in enumerate(rows):
        y = 4.5 - k
        ax.text(-0.75, y, f'Isolate {k + 1}', ha='right', va='center')
        for i, kind in enumerate(kinds):
            well(ax, i, y, kind)
        ax.text(7.35, y, reading, ha='left', va='center')
        ax.text(9.7, y, counted, ha='left', va='center')
        ax.text(12.0, y, note, ha='left', va='center', fontsize=7.5)
    for (kind, text), x in zip([(G, 'growth'), (C, 'no growth'), (Q, 'cannot be read'), (X, 'not on the panel')],
                               (-0.3, 2.3, 5.2, 8.7)):
        well(ax, x, -1.45, kind, r=0.24)
        ax.text(x + 0.42, -1.45, text, ha='left', va='center', fontsize=8)
    fig.savefig(OUT/'wells.png', dpi=260, bbox_inches='tight', pad_inches=0.05, facecolor='white')


def reports(folder):
    """The --report files of the page's example (narms_excel_export.csv) and of the streptomycin group of Table 4 with
    MIC90, P95 and P99."""
    os.environ['SOURCE_DATE_EPOCH'] = EPOCH
    os.chdir(folder)
    assert main(['examples', 'try']) == 0
    assert main(['analyse', 'try/lab/narms_excel_export.csv', '--panels', 'try/lab/narms_batch_demo_panels.csv',
                 '--independent-isolates', '--report', 'export.html', '--output', 'export.txt']) == 0
    request = json.loads((folder/'try'/'json'/'table4_within_spain_2016_STR.json').read_text(encoding='utf-8'))
    request['percentiles'] = [0.9, 0.95, 0.99]   # the three percentiles reach three different decisions
    (folder/'streptomycin.json').write_text(json.dumps(request), encoding='utf-8')
    assert main(['analyse', 'streptomycin.json', '--report', 'str.html', '--output', 'str.txt']) == 0
    return folder/'export.html', folder/'str.html'


def shot(pg, name, first, last, width):
    """A screenshot of the page from the top of `first` to the bottom of `last`."""
    y0 = first.evaluate('e => e.getBoundingClientRect().top + window.scrollY') - 6
    y1 = last.evaluate('e => e.getBoundingClientRect().bottom + window.scrollY') + 8
    pg.evaluate('document.activeElement && document.activeElement.blur()')
    pg.wait_for_timeout(300)
    pg.screenshot(path=str(OUT/name), full_page=True, clip={'x': 0, 'y': y0, 'width': width, 'height': y1 - y0})


def page_shots(browser):
    """The four steps of From readings with the example, and the counts sections with the streptomycin group and the
    five groups of Table 4."""
    pg = browser.new_page(viewport={'width': 1060, 'height': 900}, device_scale_factor=2)
    pg.goto((ROOT/'docs'/'index.html').as_uri())
    pg.wait_for_timeout(500)
    pg.click('#tryexample')
    pg.wait_for_selector('#reportsheet .pm-report')
    pg.check('#iid')
    pg.wait_for_timeout(900)
    shot(pg, 'page_readings.png', pg.locator('#rbar'), pg.locator('#step2'), 1060)
    shot(pg, 'page_concentrations.png', pg.locator('#step3'), pg.locator('#reportbuttons'), 1060)

    for field, value in (('g', 'Streptomycin'), ('n', '161'), ('a', '6'), ('m', '0'), ('u', '16')):
        pg.fill('#' + field, value)
    pg.wait_for_timeout(500)
    shot(pg, 'page_one_group.png', pg.locator('#counts-one h2'), pg.locator('#single'), 1060)
    shot(pg, 'page_map.png', pg.locator('#counts-one h3', has_text='Decision map').first, pg.locator('#map1'), 1060)
    pg.click('text=Load the five groups of Table 4')
    pg.wait_for_timeout(300)
    if not pg.inner_text('#many').strip():
        pg.click('#run')
    pg.wait_for_timeout(900)
    shot(pg, 'page_many_groups.png', pg.locator('#batch'), pg.locator('#many'), 1060)
    pg.close()


def report_shots(browser, export, streptomycin):
    """The report: page 1 of the page's example, and the streptomycin group."""
    pg = browser.new_page(viewport={'width': 900, 'height': 900}, device_scale_factor=2)
    pg.goto(export.as_uri())
    pg.wait_for_timeout(500)
    shot(pg, 'report_summary.png', pg.locator('.pm-titlerow'), pg.locator('.pm-work'), 900)
    pg.goto(streptomycin.as_uri())
    pg.wait_for_timeout(500)
    shot(pg, 'report_group.png', pg.locator('.pm-group'), pg.locator('.pm-group .pm-pct'), 900)
    pg.close()


if __name__ == '__main__':
    parts = sys.argv[1:] or list(IMAGES)
    if not set(parts) <= set(IMAGES):
        sys.exit('usage: python tools/guide_images.py [wells] [page] [report]')
    OUT.mkdir(exist_ok=True)
    if 'wells' in parts:
        wells()
    if 'page' in parts or 'report' in parts:
        with tempfile.TemporaryDirectory() as work, sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=str(CHROME) if CHROME.exists() else None, args=['--no-sandbox'])
            if 'page' in parts:
                page_shots(browser)
            if 'report' in parts:
                here = Path.cwd()
                try:
                    report_shots(browser, *reports(Path(work)))
                finally:
                    os.chdir(here)
            browser.close()
    for path in [OUT/name for part in parts for name in IMAGES[part]]:  # a 256-colour palette keeps them small
        Image.open(path).convert('RGB').quantize(colors=256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).save(path, optimize=True)
        print(path.name, path.stat().st_size)
