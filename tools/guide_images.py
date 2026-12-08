"""Images of docs/GUIDE.md: python tools/guide_images.py

Draws docs/img/wells.png (how readings count at U) and takes screenshots of docs/index.html for
docs/img/page_*.png. Needs matplotlib, SciencePlots and Playwright with Chromium, none of which
Panel-MIC itself needs.
"""
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import scienceplots  # noqa: F401  (registers the 'science' style)
from matplotlib.patches import Circle, Rectangle
from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/'docs'/'img'
G, C, Q, X = 'growth', 'clear', 'unread', 'absent'
GREY, LIGHT, BAND = '#6e6e6e', '#d4d4d4', '#e3e9f2'


def well(ax, x, y, kind, r=0.34):
    if kind == X:
        ax.add_patch(Circle((x, y), r, facecolor='none', edgecolor='#8c8c8c', lw=0.8, ls=(0, (2, 2))))
        return
    ax.add_patch(Circle((x, y), r, facecolor={G: GREY, C: 'white', Q: LIGHT}[kind], edgecolor='black', lw=0.8))
    if kind == Q:
        ax.text(x, y - 0.02, '?', ha='center', va='center', fontsize=9, fontweight='bold')


def wells():
    """Five isolates on a panel from 0.25 to 16 mg/L: their readings and how they count at U."""
    plt.style.use(['science', 'no-latex'])
    plt.rcParams.update({'font.family': 'sans-serif', 'font.sans-serif': ['Liberation Sans', 'Arial', 'DejaVu Sans'],
                         'font.size': 9})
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
    ax.text(3, 6.0, 'Concentration (mg/L)', ha='center', va='center', color='#444')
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
        ax.text(12.0, y, note, ha='left', va='center', fontsize=7.5, color='#555')
    for (kind, text), x in zip([(G, 'growth'), (C, 'no growth'), (Q, 'cannot be read'), (X, 'not on the panel')],
                               (-0.3, 2.3, 5.2, 8.7)):
        well(ax, x, -1.45, kind, r=0.24)
        ax.text(x + 0.42, -1.45, text, ha='left', va='center', fontsize=8)
    fig.savefig(OUT/'wells.png', dpi=260, bbox_inches='tight', pad_inches=0.05, facecolor='white')


def screenshots():
    """The page with the streptomycin group of Table 4, and with the five groups of Table 4 pasted."""
    top = 'e => e.getBoundingClientRect().top + window.scrollY'
    bottom = 'e => e.getBoundingClientRect().bottom + window.scrollY'
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        pg = browser.new_page(viewport={'width': 1060, 'height': 900}, device_scale_factor=2)
        pg.goto((ROOT/'docs'/'index.html').as_uri())
        pg.wait_for_timeout(500)

        def shot(name, first, last):
            y0, y1 = first.evaluate(top) - 6, last.evaluate(bottom) + 8
            pg.evaluate('document.activeElement.blur()')
            pg.wait_for_timeout(300)
            pg.screenshot(path=str(OUT/name), full_page=True, clip={'x': 0, 'y': y0, 'width': 1060, 'height': y1 - y0})

        for field, value in (('g', 'Streptomycin'), ('n', '161'), ('a', '6'), ('m', '0'), ('u', '16')):
            pg.fill('#' + field, value)
        shot('page_one_group.png', pg.locator('h2', has_text='One group'), pg.locator('#single'))
        shot('page_map.png', pg.locator('h3', has_text='Decision map').first, pg.locator('#map1'))
        pg.click('text=Load the five groups of Table 4')
        pg.wait_for_timeout(300)
        if not pg.inner_text('#many').strip():
            pg.click('#run')
        pg.wait_for_timeout(900)
        shot('page_many_groups.png', pg.locator('#batch'), pg.locator('#many'))
        browser.close()


if __name__ == '__main__':
    OUT.mkdir(exist_ok=True)
    wells()
    screenshots()
    for path in sorted(OUT.glob('*.png')):  # a 256-colour palette keeps the screenshots small
        Image.open(path).convert('RGB').quantize(colors=256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).save(path, optimize=True)
        print(path.name, path.stat().st_size)
