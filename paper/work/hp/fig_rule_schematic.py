"""Fig 1: the counting rule at the top well, shown on five example MIC distributions.

Small multiples (2 x 3): panels A-E are MIC histograms of five example groups (MIC90) on a panel tested from
0.5 to 16 mg/L, so U = 16 mg/L; panel F is the key (panel letters bold, so that panel A differs from the count A).
The variables n, U, A and M are set upright, as in the text and tables. At '>16' the dark bar is A (growth in every well) and the
hatched bar on top of it is M (unclear at the top well). The triangle under the axis marks the sample MIC90. The
two blue marks on the '>16' column are the Table 2 values for n: MIC90 lies within the panel if A + M does not
exceed the lower mark and above the panel if A reaches the upper mark.

Every decision, sample value, interval and next step is computed with panel_mic.report from the histogram with
the grid of the panel, as for Table 4; the Table 2 values (n = 100: 4 and 17; n = 20: '-' and 6) are asserted,
and so are the style rules (text 8 to 12 pt at print size, as PLOS requires; Arial, or Liberation Sans, which has
the same character widths, where Arial is not installed; #000000; lines black except the Table 2 marks in #2f4b7c).
The checks are written to work/hp/fig/Fig1_check.log. Writes work/hp/fig/Fig1.png and Fig1.tif (LZW, RGB, 600 dpi)
and work/hp/out/fig_rule_schematic_facts.json: the content of the figure, independent of the font (counts, A, M
and n of each panel, the Table 2 marks, every decision, sample value, interval, report and next step computed by
panel_mic, the geometry of the bars and every text). No timestamps, so reruns are byte-identical.

    python3 work/hp/fig_rule_schematic.py
"""
import hashlib
import json
import os

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.colors import to_hex, to_rgba  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Rectangle  # noqa: E402
from matplotlib.text import Text  # noqa: E402
from matplotlib.ticker import MultipleLocator, NullLocator  # noqa: E402
from matplotlib.transforms import ScaledTranslation, blended_transform_factory  # noqa: E402
import scienceplots  # noqa: F401,E402
from PIL import Image  # noqa: E402

import panel_mic as pm  # noqa: E402
from panel_mic import wording as wd  # noqa: E402
from panel_mic.integrated import epsilon  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
FIG, OUT = os.path.join(HERE, 'fig'), os.path.join(HERE, 'out')
os.makedirs(FIG, exist_ok=True)
NAME = 'Fig1'
DPI = 600

# ================================================================ the examples (all outputs checked below)
P, ALPHA = 0.90, 0.025                     # MIC90; 2.5% in each tail
GRID = [0.5, 1, 2, 4, 8, 16]               # tested concentrations, mg/L; U = 16 mg/L
N_MIN = 36                                 # minimum n for MIC90
TABLE2 = {100: (4, 17), 20: (None, 6)}     # n: (within value, above value); None = '-'
PANELS = [  # letter, n, counts at 0.5 ... 16, A, M, expected decision, type, sample, report, step (start)
    ('A', 100, [5, 20, 38, 25, 8, 2], 2, 0, 'within the panel', None, '8',
     '8 mg/L (95% interval 4 to 8 mg/L)', 'none'),
    ('B', 100, [5, 20, 38, 25, 7, 0], 2, 3, 'unresolved', 'readings above U', '8',
     'within only after the unclear readings are resolved', 're-read or retest the 3 isolates with unclear readings'),
    ('C', 100, [3, 15, 30, 25, 12, 6], 9, 0, 'unresolved', 'readings above U', '16',
     'not determined: 9 of 100 readings above 16 mg/L', 'more isolates or a wider panel'),
    ('D', 20, [1, 5, 8, 4, 2, 0], 0, 0, 'unresolved', 'too few isolates', '4',
     '4 mg/L for the 20 isolates tested; population MIC90 not determined (36 isolates needed)',
     'test at least 16 more isolates'),
    ('E', 100, [2, 10, 25, 24, 14, 6], 19, 0, 'above the panel', None, '>16', '>16 mg/L',
     'a panel reaching higher places MIC90 within it if at least 15 of the 19 readings above 16 mg/L read at or below '
     'its highest concentration'),
]
# short in-panel line 3: the report for decided groups, the next step otherwise (C in the article's wording)
LINE3 = {'A': 'MIC90 {report}', 'B': 're-read the {M} unclear readings', 'C': 'more isolates or a wider panel',
         'D': 'at least {extra} more isolates', 'E': 'MIC90 {report}'}


def reference(counts, a, m):
    """Readings as intervals on the grid: (prev, c] per tested concentration, (16, inf) for A, (8, inf) for M."""
    rows, prev = [], None
    for c, k in zip(GRID, counts):
        if k:
            rows.append({'lower': prev, 'upper': float(c), 'count': k})
        prev = float(c)
    if a:
        rows.append({'lower': float(GRID[-1]), 'upper': None, 'count': a})
    if m:
        rows.append({'lower': float(GRID[-2]), 'upper': None, 'count': m})
    return pm.Reference.from_intervals(rows, iid=True)


def compute():
    eps = epsilon(P)
    log = [f'panel_mic {pm.__version__}; MIC90 (p = {P}); alpha = {ALPHA} in each tail; grid {GRID} mg/L, U = 16 mg/L']
    assert pm.n_zero(P, ALPHA) == N_MIN
    log.append(f'minimum n for MIC90 (panel_mic n_zero): {N_MIN}')
    for n, (w_exp, b_exp) in TABLE2.items():
        w, b = wd._within(n, eps, ALPHA), wd._above(n, eps, ALPHA)
        assert (None if w < 0 else w, b) == (w_exp, b_exp), (n, w, b)
        log.append(f'Table 2, n = {n}: within if A + M <= {"-" if w_exp is None else w_exp}; above if A >= {b_exp} '
                   '(panel_mic agrees)')
    out = []
    for letter, n, counts, a, m, dec, kind, sample, rep, step in PANELS:
        assert sum(counts) + a + m == n, letter
        r = wd.report(reference(counts, a, m), P, ALPHA, grid=GRID)
        assert (r['n'], r['A'], r['M']) == (n, a, m), letter
        assert (r['decision'], r['unresolved_type'], r['sample'], r['report_as']) == (dec, kind, sample, rep), (letter, r)
        assert r['next_step'].startswith(step), (letter, r['next_step'])
        w, b = TABLE2[n]
        by_table = ('within the panel' if w is not None and a + m <= w else 'above the panel' if a >= b
                    else 'unresolved')
        assert by_table == dec, (letter, by_table)
        assert (kind == 'too few isolates') == (dec == 'unresolved' and n < N_MIN)
        # the sample MIC90: the concentration at which the cumulative count first reaches 90% of n
        rank = -(-9 * n // 10)
        cum, at = 0, None
        for lab, k in zip([f'{c:g}' for c in GRID] + ['>16'], counts + [a + m]):
            cum += k
            if at is None and cum >= rank:
                at = lab
        assert at == sample, (letter, at)
        line3 = LINE3[letter].format(report=r['report_as'], M=m, extra=N_MIN - n)
        if letter == 'C':
            assert r['next_step'].startswith(line3 + '.'), r['next_step']
        if letter == 'D':
            assert f'test at least {N_MIN - n} more isolates' in r['next_step'] and 'a wider panel cannot help' in r['next_step']
        out.append(dict(letter=letter, n=n, counts=counts, A=a, M=m, decision=dec, kind=kind, sample=sample,
                        within=w, above=b, line3=line3))
        log += ['', f'({letter}) n = {n}; counts at {", ".join(f"{c:g}" for c in GRID)} mg/L: {counts}; A = {a}; M = {m}',
                f'    decision: {dec}' + (f': {kind}' if kind else ''),
                f'    sample MIC90: {r["sample"]}; 95% interval: {r["interval_lower"]} to {r["interval_upper"]} '
                '(None = open end)',
                f'    limits for theta: [{r["q_bounds"][0]:.6f}, {r["q_bounds"][1]:.6f}]; Table 2: within '
                f'{"-" if w is None else w}, above {b}',
                f'    report as: {r["report_as"]}', f'    next step: {r["next_step"]}', f'    in-panel line 3: {line3}']
    return out, log


EXAMPLES, LOG = compute()

# ================================================================ style
plt.style.use(['science', 'no-latex'])
plt.rcParams.update({
    'font.family': 'sans-serif', 'font.sans-serif': ['Arial', 'Liberation Sans'],
    'mathtext.fontset': 'custom', 'mathtext.rm': 'sans', 'mathtext.it': 'sans:italic',
    'mathtext.bf': 'sans:bold', 'mathtext.sf': 'sans', 'mathtext.tt': 'sans', 'mathtext.cal': 'sans',
    'mathtext.fallback': 'stixsans',
    'font.size': 8, 'axes.labelsize': 8.5, 'xtick.labelsize': 8, 'ytick.labelsize': 8,
    'text.color': 'black', 'axes.labelcolor': 'black', 'xtick.color': 'black', 'ytick.color': 'black',
    'axes.edgecolor': 'black', 'axes.linewidth': 0.6, 'hatch.linewidth': 0.5, 'hatch.color': 'black',
    'xtick.major.width': 0.6, 'ytick.major.width': 0.6, 'xtick.minor.width': 0.5, 'ytick.minor.width': 0.5,
    'xtick.major.size': 3.0, 'ytick.major.size': 3.0, 'xtick.minor.size': 1.6, 'ytick.minor.size': 1.6,
    'xtick.major.pad': 9.5, 'ytick.major.pad': 2.5, 'axes.labelpad': 2.5,
    'lines.linewidth': 1.0, 'savefig.bbox': 'standard', 'axes.unicode_minus': True,
})
K, BLUE, DARK = '#000000', '#2f4b7c', '#4d4d4d'
LW_BAR, LW_MARK, LW_U = 0.6, 1.3, 0.6
DASH_U = (0, (4, 2.5))
HATCH = '//////'
FS, FS_LAB = 8, 9

W, H = 7.2, 5.0
fig = plt.figure(figsize=(W, H))

LEFT, RIGHT, GAP = 0.45, 0.15, 0.38         # figure margins and gap between columns, inches
AX_H = 1.45                                # axes height, inches
AX_W = (W - LEFT - RIGHT - 2 * GAP) / 3     # axes width, inches
COL_X = [LEFT + i * (AX_W + GAP) for i in range(3)]   # axes left edges
ROW_TOP = [4.374, 1.964]                   # axes top edges (equal white margins top and bottom)
LINE_DY = 0.145                            # header line spacing, inches
HEAD_GAP = 0.09                            # header bottom line to axes top
LETTER_DX = 0.30                           # panel letter sits this far left of the axes

XPOS = list(range(len(GRID)))              # bar positions of the tested concentrations
X_GT = len(GRID) + 0.55                    # position of the '>16' column
X_U = (XPOS[-1] + X_GT) / 2                # dashed line between 16 and >16
BAR_W = 0.62
MARK_HALF = 0.42
XLIM = (-0.55, 8.5)
TRI_PT = 4.2                               # triangle size; its centre sits TRI_PT below the axis
TICKLABELS = ['≤0.5'] + [f'{c:g}' for c in GRID[1:]] + ['>16']


HEADER_TEXTS = []                          # (column, Text) of every header line, for the fit check


def header(x_axes, y_top, letter, lines, col):
    """Panel letter and up to three header lines above the axes, top-aligned at y_top (inches)."""
    fig.text((x_axes - LETTER_DX) / W, y_top / H, letter, fontsize=FS_LAB, fontweight='bold', va='top', ha='left',
             gid='panel_letter')
    for i, s in enumerate(lines):
        HEADER_TEXTS.append((col, fig.text(x_axes / W, (y_top - i * LINE_DY) / H, s, fontsize=FS, va='top',
                                           ha='left')))


def histogram(ax, ex, ymax, major, minor):
    ax.set_xlim(*XLIM)
    ax.set_ylim(0, ymax)
    for x, k in zip(XPOS, ex['counts']):
        if k:
            ax.add_patch(Rectangle((x - BAR_W / 2, 0), BAR_W, k, fc='white', ec=K, lw=LW_BAR, zorder=2))
    if ex['A']:
        ax.add_patch(Rectangle((X_GT - BAR_W / 2, 0), BAR_W, ex['A'], fc=DARK, ec=K, lw=LW_BAR, zorder=2))
    if ex['M']:
        ax.add_patch(Rectangle((X_GT - BAR_W / 2, ex['A']), BAR_W, ex['M'], fc='white', ec=K, lw=LW_BAR,
                               hatch=HATCH, zorder=2))
    ax.axvline(X_U, color=K, lw=LW_U, ls=DASH_U, zorder=1)
    # Table 2 values for n on the '>16' column (blue), each with a short black label
    for value, label in ((ex['within'], rf"$\leq\,{ex['within']}$"), (ex['above'], rf"$\geq\,{ex['above']}$")):
        if value is None:
            continue
        ax.plot([X_GT - MARK_HALF, X_GT + MARK_HALF], [value, value], color=BLUE, lw=LW_MARK,
                solid_capstyle='butt', zorder=3, gid='table2')
        ax.text(X_GT + MARK_HALF + 0.08, value, label, ha='left', va='center', fontsize=FS)
    # sample MIC90: filled triangle under the axis
    xs = X_GT if ex['sample'] == '>16' else XPOS[[f'{c:g}' for c in GRID].index(ex['sample'])]
    below = blended_transform_factory(ax.transData, ax.transAxes) + ScaledTranslation(0, -TRI_PT / 72,
                                                                                       fig.dpi_scale_trans)
    ax.plot([xs], [0], transform=below, ls='none', marker='^', ms=TRI_PT, color=K, clip_on=False, zorder=4)
    ax.set_xticks(XPOS + [X_GT])
    ax.set_xticklabels(TICKLABELS)
    ax.xaxis.set_minor_locator(NullLocator())
    ax.tick_params(axis='x', which='both', top=False)
    ax.set_yticks(major)
    ax.yaxis.set_minor_locator(MultipleLocator(minor))


def decision_words(ex):
    return ex['decision'] + (': ' + ex['kind'] if ex['kind'] else '')


cells = [(0, 0), (0, 1), (0, 2), (1, 0), (1, 1)]
axes = []
for ex, (row, col) in zip(EXAMPLES, cells):
    x0, top = COL_X[col], ROW_TOP[row]
    ax = fig.add_axes([x0 / W, (top - AX_H) / H, AX_W / W, AX_H / H])
    if ex['n'] == 100:
        histogram(ax, ex, 40, [0, 10, 20, 30, 40], 5)
    else:
        histogram(ax, ex, 10, [0, 5, 10], 1)
    if col == 0:
        ax.set_ylabel('Number of isolates')
    if row == 1:
        ax.set_xlabel('MIC (mg/L)')
    counts = f"n = {ex['n']}, A = {ex['A']}, M = {ex['M']}"
    header(x0, top + HEAD_GAP + 2 * LINE_DY + 0.115, ex['letter'], [counts, decision_words(ex), ex['line3']], col)
    axes.append(ax)

# ================================================================ F: key, drawn with the same glyphs
x0, top = COL_X[2], ROW_TOP[1]
header(x0, top + HEAD_GAP + 2 * LINE_DY + 0.115, 'F', ['Key'], 2)
key = fig.add_axes([(x0 - LETTER_DX) / W, (top - AX_H - 0.25) / H, (W - x0 + LETTER_DX - 0.04) / W,
                    (AX_H + 0.25) / H])
key.set_xticks([])
key.set_yticks([])
key.set_axis_off()
kw_in = (W - x0 + LETTER_DX - 0.04)        # key axes size in inches; data units = inches
kh_in = AX_H + 0.25
key.set_xlim(0, kw_in)
key.set_ylim(0, kh_in)
GX, TX = 0.12, LETTER_DX                  # glyph centre (under the letter) and text start (under 'Key'), inches
GW, GH = 0.13, 0.16                        # glyph bar size, inches
entries = [
    ('open', ['isolates inhibited at', 'this concentration']),
    ('dark', ['A: growth in every well (>U)']),
    ('hatch', ['M: unclear at the top well,', 'may lie on either side of U']),
    ('triangle', ['sample MIC90']),
    ('marks', ['Table 2 values for n:', 'within if A + M ≤ lower mark,', 'above if A ≥ upper mark']),
    ('dashed', ['highest tested concentration U']),
]
KEY_LINE, KEY_GAP = 0.135, 0.06
y = kh_in - 0.05
for glyph, lines in entries:
    yc = y - (len(lines) * KEY_LINE) / 2   # vertical centre of the entry
    if glyph in ('open', 'dark', 'hatch'):
        fc = {'open': 'white', 'dark': DARK, 'hatch': 'white'}[glyph]
        key.add_patch(Rectangle((GX - GW / 2, yc - GH / 2), GW, GH, fc=fc, ec=K, lw=LW_BAR,
                                hatch=HATCH if glyph == 'hatch' else None))
    elif glyph == 'triangle':
        key.plot([GX], [yc], ls='none', marker='^', ms=TRI_PT, color=K)
    elif glyph == 'marks':
        for dy in (-0.05, 0.05):
            key.plot([GX - 0.1, GX + 0.1], [yc + dy, yc + dy], color=BLUE, lw=LW_MARK, solid_capstyle='butt',
                     gid='table2')
    elif glyph == 'dashed':
        key.plot([GX, GX], [yc - 0.09, yc + 0.09], color=K, lw=LW_U, ls=DASH_U)
    for i, s in enumerate(lines):
        key.text(TX, y - (i + 0.5) * KEY_LINE, s, ha='left', va='center', fontsize=FS)
    y -= len(lines) * KEY_LINE + KEY_GAP

# ================================================================ style assertions
fig.canvas.draw()
n_text = 0
for t in fig.findobj(Text):
    if not (t.get_visible() and t.get_text().strip()):
        continue
    n_text += 1
    assert 8 <= t.get_fontsize() <= 12, (t.get_text(), t.get_fontsize())   # PLOS: 8 to 12 pt at print size
    assert to_rgba(t.get_color()) == (0.0, 0.0, 0.0, 1.0), (t.get_text(), t.get_color())
    assert t.get_fontname() in ('Arial', 'Liberation Sans'), (t.get_text(), t.get_fontname())
    # panel letters bold; every other text regular, and no variable in mathtext italics (n, U, A, M upright)
    assert (t.get_fontweight() == 'bold') == (t.get_gid() == 'panel_letter'), (t.get_text(), t.get_fontweight())
    assert not any(f'${v}' in t.get_text() for v in 'nUAM'), t.get_text()
LETTERS = [t.get_text() for t in fig.findobj(Text) if t.get_gid() == 'panel_letter']
assert sorted(LETTERS) == list('ABCDEF'), LETTERS
n_line = 0
for ln in fig.findobj(Line2D):
    if ln.get_visible():
        n_line += 1
        assert to_hex(ln.get_color()) == (BLUE if ln.get_gid() == 'table2' else K), (ln.get_gid(), ln.get_color())
bars = [pa for pa in fig.findobj(Rectangle) if pa.get_visible() and pa not in [a.patch for a in axes + [key]]
        and pa is not fig.patch]
for pa in bars:
    assert to_hex(pa.get_facecolor()) in ('#ffffff', DARK) and to_hex(pa.get_edgecolor()) == K
# every header line ends before the next column's panel letter (or the figure edge), with a clear gap
FIT_GAP = 0.05                             # inches
renderer = fig.canvas.get_renderer()
fit = []
for col, t in HEADER_TEXTS:
    right = t.get_window_extent(renderer).x1 / fig.dpi
    limit = COL_X[col + 1] - LETTER_DX if col < 2 else W
    assert right <= limit - FIT_GAP, (t.get_text(), right, limit)
    fit.append(limit - right)
SIZES = sorted({t.get_fontsize() for t in fig.findobj(Text) if t.get_visible() and t.get_text().strip()})
FONTS = sorted({t.get_fontname() for t in fig.findobj(Text) if t.get_visible() and t.get_text().strip()})
LOG += ['', f'style: {n_text} text elements, all {" and ".join(FONTS)}, {SIZES[0]:g}-{SIZES[-1]:g} pt, #000000; {n_line} lines, black except the Table 2 '
        f'marks ({BLUE}); {len(bars)} bars, white or {DARK}, black edges, M hatched black; panel letters '
        f'{", ".join(sorted(LETTERS))} bold',
        f'header lines: smallest gap to the next column or the figure edge {min(fit):.2f} in (required {FIT_GAP})',
        f'figure {W} x {H} in at {DPI} dpi']
with open(os.path.join(FIG, 'Fig1_check.log'), 'w', encoding='utf-8', newline='\n') as fh:
    fh.write('\n'.join(LOG) + '\n')

# ================================================================ content facts (job B gate; independent of the font)


def r6(v):
    """A value rounded to 6 significant digits (None stays None)."""
    return None if v is None else float(f'{float(v):.6g}')


def digest(values):
    return hashlib.sha256(json.dumps([r6(v) for v in values]).encode()).hexdigest()


facts_panels = []
for ex in EXAMPLES:
    r = wd.report(reference(ex['counts'], ex['A'], ex['M']), P, ALPHA, grid=GRID)
    facts_panels.append(dict(
        letter=ex['letter'], n=ex['n'], counts=ex['counts'], A=ex['A'], M=ex['M'],
        table2_within=ex['within'], table2_above=ex['above'], decision=r['decision'],
        unresolved_type=r['unresolved_type'], sample=r['sample'],
        interval=[v if v is None or isinstance(v, str) else r6(v) for v in (r['interval_lower'], r['interval_upper'])],
        q_bounds=[r6(v) for v in r['q_bounds']],
        report_as=r['report_as'], next_step=r['next_step'], line3=ex['line3']))
bar_geometry = [v for pa in bars for v in (pa.get_x(), pa.get_y(), pa.get_width(), pa.get_height())]
FACTS = dict(
    panel_mic=pm.__version__, p=P, alpha=ALPHA, grid_mg_l=GRID, minimum_n=N_MIN,
    table2={str(n): dict(within=w, above=b) for n, (w, b) in TABLE2.items()},
    panels=facts_panels, bars=dict(n=len(bars), sha256=digest(bar_geometry)),
    table2_marks=sum(1 for ln in fig.findobj(Line2D) if ln.get_visible() and ln.get_gid() == 'table2'),
    texts=[t.get_text() for t in fig.findobj(Text) if t.get_visible() and t.get_text().strip()],
    figure=dict(width_in=W, height_in=H, dpi=DPI, pixels=[round(W * DPI), round(H * DPI)],
                font_pt_min=SIZES[0], font_pt_max=SIZES[-1]))
os.makedirs(OUT, exist_ok=True)
with open(os.path.join(OUT, 'fig_rule_schematic_facts.json'), 'w', encoding='utf-8', newline='\n') as fh:
    json.dump(FACTS, fh, indent=1, sort_keys=True)
    fh.write('\n')
print(f'Fig1: text {SIZES[0]:g} to {SIZES[-1]:g} pt in {", ".join(FONTS)} at {W} x {H} in, {DPI} dpi; '
      f'{len(FACTS["texts"])} texts, {len(bars)} bars')

# ================================================================ save (deterministic)
png = os.path.join(FIG, NAME + '.png')
fig.savefig(png, dpi=DPI, metadata={'Software': None})
plt.close(fig)
im = Image.open(png).convert('RGB')
im.save(os.path.join(FIG, NAME + '.tif'), compression='tiff_lzw', dpi=(DPI, DPI))
im.save(png, dpi=(DPI, DPI))
