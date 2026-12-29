"""PLOS ONE figure Fig 7 (TIFF, LZW, 450 dpi, RGB): decisions of the top-well rule at the ECOFF, drawn from the
outputs of s5_biology.py in work/hp/out. Each cell is one decision, shaded by its outcome, with the percentage of
isolates above the ECOFF; a cell with too few isolates is an empty box.

A: Salmonella from retail chicken, ciprofloxacin, MIC90 by year, for all serovars, S. Infantis and the other serovars.
B: the nine commonest Salmonella serovars of all retail meats, 2016 to 2019, MIC90 for seven drugs.
C: E. coli, gentamicin, MIC90 by retail source and year.
D: Campylobacter, erythromycin, P95 of C. jejuni and C. coli, NARMS retail chicken and the Spanish broiler rounds.

    python3 work/hp/fig_ecoff.py

Text in Arial (PLOS), 8 to 9 pt at the saved size, which is the print size; where Arial is not installed (Linux),
Liberation Sans, metrically identical, is used, so the pixels differ but nothing else. All text is black (asserted);
the panel letters are bold. The content of the figure (cells, labels and texts) is written to
out/fig_ecoff_facts.json, which does not depend on the font or the platform. Deterministic: no timestamps or
software metadata.
"""
import json
import os

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
import scienceplots  # noqa: F401,E402
from matplotlib.patches import Rectangle  # noqa: E402
from matplotlib.ticker import NullLocator  # noqa: E402
from PIL import Image  # noqa: E402

O = './work/hp/out/'
FIG = './work/hp/fig/'
K, DARK = '#000000', '#4d4d4d'
F_WITHIN, F_ABOVE = '#c5cdda', '#e5e5e5'
FS = 8
CATS = [('within', F_WITHIN, 'none', None, 'at or below the ECOFF'),
        ('above', F_ABOVE, 'none', None, 'above the ECOFF'),
        ('unresolved: too few isolates', 'white', DARK, None, 'unresolved: too few isolates'),
        ('unresolved: readings above U', 'white', DARK, '////', 'unresolved: readings above the ECOFF')]
SOURCES = {'Retail Chickens': 'Chicken', 'Retail Ground Turkey': 'Ground turkey', 'Retail Ground Beef': 'Ground beef',
           'Retail Pork Chops': 'Pork chops'}
DRUGS = ('AMP', 'MER', 'GEN', 'TET', 'CHL', 'NAL', 'CIP')

plt.style.use(['science', 'no-latex'])
plt.rcParams.update({
    'font.family': 'sans-serif', 'font.sans-serif': ['Arial', 'Liberation Sans'],
    'mathtext.fontset': 'custom', 'mathtext.rm': 'sans', 'mathtext.it': 'sans:italic', 'mathtext.bf': 'sans:bold',
    'font.size': FS, 'xtick.labelsize': FS, 'ytick.labelsize': FS, 'hatch.linewidth': 0.5,
})


def it(s):
    return r'$\mathit{' + s.replace(' ', r'\ ') + '}$'


def cell(ax, x, y, rec, cells, row, col):
    """One decision: shaded by its outcome, with the % of isolates above the ECOFF (none where too few isolates)."""
    fc, ec, hatch = next((f, e, h) for d, f, e, h, _ in CATS if d == rec['decision'])
    ax.add_patch(Rectangle((x - 0.44, y - 0.40), 0.88, 0.80, fc=fc, ec=ec, lw=0.4, hatch=hatch))
    few = rec['decision'] == 'unresolved: too few isolates'
    txt = '' if few else f"{100 * rec['A'] / rec['n']:.0f}"
    if txt:
        kw = dict(bbox=dict(fc='white', ec='none', pad=0.15)) if hatch else {}
        ax.text(x, y, txt, ha='center', va='center', fontsize=FS, color=K, **kw)
    cells.append(dict(row=row, column=str(col), n=int(rec['n']), A=int(rec['A']), decision=rec['decision'], text=txt))


def grid(ax, nrow, ncol, xlabels):
    ax.set_xlim(-0.5, ncol - 0.5)
    ax.set_ylim(-0.5, nrow - 0.5)
    ax.set_yticks([])
    ax.set_xticks(range(ncol))
    ax.set_xticklabels(xlabels, fontsize=FS)
    ax.xaxis.set_minor_locator(NullLocator())
    ax.tick_params(axis='x', which='both', length=0, top=False, pad=1.5)
    for sp in ax.spines.values():
        sp.set_visible(False)


def draw(A_, B_, C_, D_):
    W, H, rh, cw = 7.5, 4.30, 0.19, 0.20
    fig = plt.figure(figsize=(W, H))
    ax_ = lambda x, y, w, h: fig.add_axes([x / W, y / H, w / W, h / H])    # noqa: E731
    even = lambda ys: [str(y) if y % 2 == 0 else '' for y in ys]            # noqa: E731
    panels = {}

    def title(x, y, letter, text):
        fig.text(x / W, y / H, letter, fontsize=9, fontweight='bold', ha='left', va='bottom', gid='panel_letter')
        fig.text((x + 0.17) / W, y / H, text, fontsize=FS, ha='left', va='bottom')
        panels[letter] = dict(title=text, cells=[])
        return panels[letter]['cells']

    years = list(range(2002, 2020))
    x0 = 0.95

    # A. Salmonella from retail chicken, ciprofloxacin
    rows = ['All serovars', 'Infantis', 'Other serovars']
    yA = 3.12
    ax = ax_(x0, yA, len(years) * cw, len(rows) * rh)
    cells = title(0.05, yA + len(rows) * rh + 0.05, 'A', it('Salmonella') + ', retail chicken, ciprofloxacin, MIC90')
    for i, r in enumerate(rows):
        y = len(rows) - 1 - i
        for rec in A_[A_.row == r].to_dict('records'):
            cell(ax, years.index(rec['year']), y, rec, cells, r, rec['year'])
        ax.text(-0.75, y, r, ha='right', va='center', fontsize=FS)
    grid(ax, len(rows), len(years), even(years))

    # C. E. coli, gentamicin, by retail source
    yC = 1.72
    ax = ax_(x0, yC, len(years) * cw, len(SOURCES) * rh)
    cells = title(0.05, yC + len(SOURCES) * rh + 0.05, 'C', it('E. coli') + ', gentamicin, MIC90')
    for i, (src, lab) in enumerate(SOURCES.items()):
        y = len(SOURCES) - 1 - i
        for rec in C_[C_.source == src].to_dict('records'):
            cell(ax, years.index(rec['year']), y, rec, cells, lab, rec['year'])
        ax.text(-0.75, y, lab, ha='right', va='center', fontsize=FS)
    grid(ax, len(SOURCES), len(years), even(years))

    # B. serovars of all retail meats, 2016 to 2019, most drugs above the ECOFF first
    assert set(DRUGS) == set(B_.drug)
    tally = B_.groupby('serovar').agg(above=('decision', lambda s: (s == 'above').sum()), n=('n', 'max'))
    order = tally.sort_values(['above', 'n'], ascending=[False, False]).index.tolist()
    cb = 0.26
    xB = W - 0.05 - len(DRUGS) * cb
    ax = ax_(xB, yC, len(DRUGS) * cb, len(order) * rh)
    cells = title(4.72, yA + len(rows) * rh + 0.05, 'B', it('Salmonella') + ' serovars, 2016–2019, MIC90')
    for i, sv in enumerate(order):
        y = len(order) - 1 - i
        for rec in B_[B_.serovar == sv].to_dict('records'):
            cell(ax, DRUGS.index(rec['drug']), y, rec, cells, sv, rec['drug'])
        ax.text(-0.75, y, sv, ha='right', va='center', fontsize=FS)
    grid(ax, len(order), len(DRUGS), DRUGS)

    # D. Campylobacter, erythromycin, P95
    yd = list(range(2004, 2025))
    rows_d = [('NARMS', 'C. jejuni'), ('NARMS', 'C. coli'), ('Spain', 'C. jejuni'), ('Spain', 'C. coli')]
    yD = 0.30
    ax = ax_(1.45, yD, len(yd) * cw, len(rows_d) * rh)
    cells = title(0.05, yD + len(rows_d) * rh + 0.05, 'D', it('Campylobacter') + ', erythromycin, P95')
    for i, (prog, sp) in enumerate(rows_d):
        y = len(rows_d) - 1 - i
        for rec in D_[(D_.programme == prog) & (D_.species == sp)].to_dict('records'):
            cell(ax, yd.index(rec['year']), y, rec, cells, f'{prog}, {sp}', rec['year'])
        ax.text(-0.75, y, prog + ', ' + it(sp), ha='right', va='center', fontsize=FS)
    grid(ax, len(rows_d), len(yd), even(yd))

    # key, entries spaced by their measured width
    lg = ax_(0.05, H - 0.24, W - 0.10, 0.20)
    lg.set_axis_off()
    lg.set_xlim(0, W - 0.10)
    lg.set_ylim(0, 0.20)
    x, rend = 0.0, fig.canvas.get_renderer()
    for _, fc, ec, hatch, lab in CATS:
        lg.add_patch(Rectangle((x, 0.04), 0.17, 0.13, fc=fc, ec=ec, lw=0.4, hatch=hatch))
        t = lg.text(x + 0.23, 0.10, lab, va='center', fontsize=FS)
        x += 0.23 + t.get_window_extent(rend).width / fig.dpi + 0.22
    assert x - 0.22 <= W - 0.10, 'key wider than the figure'
    return fig, panels


def check_text(fig):
    """Every text black, 8 to 12 pt; the panel letters, and only they, bold."""
    sizes = []
    for t in fig.findobj(matplotlib.text.Text):
        if t.get_visible() and t.get_text().strip():
            assert matplotlib.colors.to_rgba(t.get_color()) == (0.0, 0.0, 0.0, 1.0), (t.get_text(), t.get_color())
            assert (t.get_fontweight() == 'bold') == (t.get_gid() == 'panel_letter'), (t.get_text(), t.get_fontweight())
            sizes.append(t.get_fontsize())
    assert 8 <= min(sizes) and max(sizes) <= 12, (min(sizes), max(sizes))
    return min(sizes), max(sizes)


if __name__ == '__main__':
    os.makedirs(FIG, exist_ok=True)
    rd = lambda f: pd.read_csv(O + f)                                       # noqa: E731
    fig, panels = draw(rd('s5_bio_a_infantis.csv'), rd('s5_bio_b_serovars.csv'), rd('s5_bio_c_hosts.csv'),
                       rd('s5_bio_d_species.csv'))
    lo, hi = check_text(fig)
    facts = dict(Fig7=dict(panels=panels, key=[c[4] for c in CATS], min_font_pt=lo, max_font_pt=hi))
    name = 'Fig7'
    fig.savefig(FIG + name + '.png', dpi=450, bbox_inches='tight', pad_inches=0.03, metadata={'Software': None})
    Image.open(FIG + name + '.png').convert('RGB').save(FIG + name + '.tif', compression='tiff_lzw', dpi=(450, 450))
    fig.savefig(FIG + name + '_preview.png', dpi=150, bbox_inches='tight', pad_inches=0.03, metadata={'Software': None})
    plt.close(fig)
    with open(O + 'fig_ecoff_facts.json', 'w', encoding='utf-8', newline='\n') as fh:
        json.dump(facts, fh, indent=1, sort_keys=True)
        fh.write('\n')
    print('done', name, {k: len(v['cells']) for k, v in panels.items()}, (lo, hi))
