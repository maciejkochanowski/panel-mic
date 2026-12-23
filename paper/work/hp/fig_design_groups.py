"""Fig 1 (study design) and Fig 2 (the top-well rule on five real groups).

Reads data/spain_histograms.csv, data/narms_fda_long.csv.gz and work/hp/out/virtual_extensions.csv. Writes Fig1 and Fig2
(PNG and TIFF with LZW compression, 600 dpi) to work/hp/fig/ and work/hp/out/fig_design_groups_facts.json: the counts,
thresholds, decision, sample value and interval of the five groups and every text of the two figures, which do not
depend on the font. The thresholds are computed here from the Clopper-Pearson limits, separately from Panel-MIC.
"""
import json
import math
import os

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
import scienceplots  # noqa: F401,E402
from matplotlib.colors import to_rgba  # noqa: E402
from matplotlib.patches import Circle, FancyArrowPatch, Rectangle  # noqa: E402
from matplotlib.text import Text  # noqa: E402
from matplotlib.ticker import MultipleLocator, NullLocator  # noqa: E402
from matplotlib.transforms import ScaledTranslation, blended_transform_factory  # noqa: E402
from PIL import Image  # noqa: E402
from scipy.stats import beta, binom  # noqa: E402

PAPER, OUT = '.', './work/hp/fig/'
TEXTS = {}
os.makedirs(OUT, exist_ok=True)
DPI = 600

plt.style.use(['science', 'no-latex'])
plt.rcParams.update({
    'font.family': 'sans-serif', 'font.sans-serif': ['Arial', 'Liberation Sans'],
    'mathtext.fontset': 'custom', 'mathtext.rm': 'sans', 'mathtext.it': 'sans:italic', 'mathtext.bf': 'sans:bold',
    'mathtext.sf': 'sans', 'mathtext.fallback': 'stixsans',
    'font.size': 8, 'axes.labelsize': 8.5, 'xtick.labelsize': 8, 'ytick.labelsize': 8,
    'text.color': 'black', 'axes.labelcolor': 'black', 'xtick.color': 'black', 'ytick.color': 'black',
    'axes.edgecolor': 'black', 'axes.linewidth': 0.6, 'hatch.linewidth': 0.5, 'hatch.color': 'black',
    'xtick.major.width': 0.6, 'ytick.major.width': 0.6, 'xtick.minor.width': 0.5, 'ytick.minor.width': 0.5,
    'xtick.major.size': 3.0, 'ytick.major.size': 3.0, 'xtick.minor.size': 1.6, 'ytick.minor.size': 1.6,
    'xtick.major.pad': 9.5, 'ytick.major.pad': 2.5, 'axes.labelpad': 2.5, 'lines.linewidth': 1.0,
    'savefig.bbox': 'standard', 'axes.unicode_minus': True, 'savefig.dpi': DPI,
})
K, LIGHT, BLUE, DARK = '#000000', '#ececec', '#2f4b7c', '#4d4d4d'
FS, FS_LET = 8, 9


def it(s):
    """Italic species name in mathtext."""
    return r'$\mathit{' + s.replace(' ', r'\ ') + '}$'


def check_text(fig):
    """PLOS: text 8 to 12 pt at print size; text black or dark grey."""
    for t in fig.findobj(Text):
        if t.get_visible() and t.get_text().strip():
            assert 8 <= t.get_fontsize() <= 12, t.get_text()
            assert to_rgba(t.get_color()) in (to_rgba(K), to_rgba(DARK)), t.get_text()


def save(fig, name):
    TEXTS[name] = [t.get_text() for t in fig.findobj(Text) if t.get_visible() and t.get_text().strip()]
    png = os.path.join(OUT, name + '.png')
    fig.savefig(png, dpi=DPI, metadata={'Software': None})
    plt.close(fig)
    im = Image.open(png).convert('RGB')
    im.save(os.path.join(OUT, name + '.tif'), compression='tiff_lzw', dpi=(DPI, DPI))


def table1(n, p=0.90, a=0.025):
    """Table 1 values for n: largest A + M within the panel (None if none) and smallest A above it."""
    e = 1 - p
    w = None
    for k in range(n + 1):
        if (1.0 if k == n else beta.ppf(1 - a, k + 1, n - k)) <= e:
            w = k
        else:
            break
    ab = next(k for k in range(1, n + 1) if beta.ppf(a, k, n - k + 1) > e)
    return w, ab


# glyphs shared by Fig 1 B and Fig 2
LW_BAR, LW_MARK, LW_U, DASH_U, HATCH, TRI_PT = 0.6, 1.3, 0.6, (0, (4, 2.5)), '//////', 4.2
F_WITHIN, F_ABOVE = '#c5cdda', '#e5e5e5'   # Fig 3 shadings (blue 0.28, grey #6e6e6e 0.18) flattened on white
FS_H, FS_BIG = 9, 12

# ======================================================================== Fig 1: study design
W, H = 7.2, 6.88
fig = plt.figure(figsize=(W, H))
ax = fig.add_axes([0, 0, 1, 1])
ax.set_xlim(0, W)
ax.set_ylim(0, H)
ax.set_axis_off()
fig.canvas.draw()
REND = fig.canvas.get_renderer()
L0, R0, LS = 0.30, 0.04, 0.142


def T(x, y, s, size=FS, weight='normal', color=K, ha='left', va='top', **kw):
    return ax.text(x, y, s, fontsize=size, fontweight=weight, color=color, ha=ha, va=va, **kw)


def width_in(t):
    return t.get_window_extent(REND).width / fig.dpi


def right_in(t):
    return t.get_window_extent(REND).x1 / fig.dpi


def arrow(p0, p1):
    ax.add_patch(FancyArrowPatch(p0, p1, arrowstyle='-|>', mutation_scale=7, lw=0.6, color=K, shrinkA=0, shrinkB=0,
                                 zorder=2))


def heading(y, letter, s):
    ax.text(0.04, y, letter, fontsize=FS_LET, fontweight='bold', va='top', ha='left')
    T(L0, y - 0.005, s, size=FS_H, weight='bold')


# A: three programmes
CARDS = [
    dict(name='NARMS', sub='US retail-meat surveillance', iso='57,853', grp='5,731',
         lines=['7 taxa, 35 drugs', 'isolate-level MICs, 2002 to 2020', 'median 111 isolates per group',
                'group: drug, taxon, source, year, plate']),
    dict(name='Spanish monitoring', sub='EU-harmonised, broilers', iso='1,046', grp='34',
         lines=[it('C. jejuni') + ' and ' + it('C. coli') + ', 8 drugs', 'MIC histograms, 2016 to 2024',
                'median 170 isolates per group', 'group: drug, species, round']),
    dict(name='CRyPTIC', sub='clinical collection, 10 laboratories', iso='11,066', grp='208',
         lines=[it('M. tuberculosis') + ', 13 drugs', 'two plates, up to three readings',
                'median 670 isolates per group', 'group: drug, plate, laboratory']),
]
GAP_A = 0.20
cw = (W - L0 - R0 - 2 * GAP_A) / 3
yA = H - 0.05
heading(yA, 'A', 'Data sources')
yR = yA - 0.33
card_texts = []
for i, c in enumerate(CARDS):
    x = L0 + i * (cw + GAP_A)
    ax.plot([x, x + cw], [yR, yR], color=K, lw=1.3, solid_capstyle='butt')
    card_texts += [(x, T(x, yR - 0.06, c['name'], size=FS_H, weight='bold')), (x, T(x, yR - 0.225, c['sub'], color=DARK))]
    yb = yR - 0.56
    t1 = T(x, yb, c['iso'], size=FS_BIG, weight='bold', va='baseline')
    fig.canvas.draw()
    t2 = T(x + width_in(t1) + 0.05, yb, 'isolates', va='baseline')
    t3 = T(x + 1.08, yb, c['grp'], size=FS_BIG, weight='bold', va='baseline')
    fig.canvas.draw()
    t4 = T(x + 1.08 + width_in(t3) + 0.05, yb, 'groups', va='baseline')
    card_texts += [(x, t1), (x, t2), (x, t3), (x, t4)]
    card_texts += [(x, T(x, yR - 0.66 - j * LS, s)) for j, s in enumerate(c['lines'])]
fig.canvas.draw()
assert min(x + cw - right_in(t) for x, t in card_texts) > 0.08
yA_bot = yR - 0.66 - 3 * LS - 0.13

# B: one schematic group of 100 isolates, the rule and the four outcomes
yB = yA_bot - 0.20
heading(yB, 'B', 'Decision for one group')
GRID = ['≤U/16', 'U/8', 'U/4', 'U/2', 'U']
COUNTS, A1, M1 = [10, 25, 40, 12, 4], 6, 3
N1 = sum(COUNTS) + A1 + M1
W1, B1 = table1(N1)
assert (N1, W1, B1) == (100, 4, 17) and W1 < A1 + M1 and A1 < B1      # unresolved: readings above U
cum = 0
for i90, c in enumerate(COUNTS[:-1] + [COUNTS[-1] + M1]):              # unclear readings counted at U
    cum += c
    if cum >= 0.9 * N1:
        break
assert GRID[i90] == 'U'                                                 # the sample MIC90 is U
AXW, AXH, YMAX = 2.28, 1.18, 46
ax_left, ax_top = 0.66, yB - 0.34
hb = fig.add_axes([ax_left / W, (ax_top - AXH) / H, AXW / W, AXH / H])
x_gt, bw = len(GRID) - 1 + 1.30, 0.62
for x, c in enumerate(COUNTS):
    hb.add_patch(Rectangle((x - bw / 2, 0), bw, c, fc='white', ec=K, lw=LW_BAR, zorder=2))
hb.add_patch(Rectangle((x_gt - bw / 2, 0), bw, A1, fc=DARK, ec=K, lw=LW_BAR, zorder=2))
hb.add_patch(Rectangle((x_gt - bw / 2, A1), bw, M1, fc='white', ec=K, lw=LW_BAR, hatch=HATCH, zorder=2))
hb.axvline((len(GRID) - 1 + x_gt) / 2, ymin=0, ymax=21.5 / YMAX, color=K, lw=LW_U, ls=DASH_U, zorder=1)
for value, sign in ((W1, '≤ '), (B1, '≥ ')):
    hb.plot([x_gt - 0.42, x_gt + 0.42], [value, value], color=BLUE, lw=LW_MARK, solid_capstyle='butt', zorder=3)
    hb.text(x_gt + 0.52, value + 0.5, sign + str(value), ha='left', va='bottom', fontsize=FS)
hb.set_xlim(-0.55, 7.95)
hb.set_ylim(0, YMAX)
hb.set_xticks(list(range(len(GRID))) + [x_gt])
hb.set_xticklabels(GRID + ['>U'])
hb.xaxis.set_minor_locator(NullLocator())
hb.tick_params(axis='x', which='both', top=False)
hb.set_yticks([0, 20, 40])
hb.yaxis.set_minor_locator(MultipleLocator(10))
hb.tick_params(axis='y', which='both', right=False)
hb.set_ylabel('Isolates')
hb.set_xlabel('MIC (twofold dilutions)')
below = blended_transform_factory(hb.transData, hb.transAxes) + ScaledTranslation(0, -TRI_PT / 72, fig.dpi_scale_trans)
hb.plot([i90], [0], transform=below, ls='none', marker='^', ms=TRI_PT, color=K, clip_on=False, zorder=4)
KX, KY, KD = 2.62, 43.0, 5.6
KEY_TEXTS = []
for j, (glyph, s) in enumerate([(None, f'n = {N1} isolates'), ('dark', f'A = {A1}: readings above U'),
                                ('hatch', f'M = {M1}: unclear at U'), ('tri', 'sample MIC90 = U')]):
    yk = KY - j * KD
    if glyph in ('dark', 'hatch'):
        hb.add_patch(Rectangle((KX - 0.17, yk - 1.9), 0.34, 3.8, fc=DARK if glyph == 'dark' else 'white', ec=K,
                               lw=LW_BAR, hatch=HATCH if glyph == 'hatch' else None, zorder=3))
    elif glyph == 'tri':
        hb.plot([KX], [yk], ls='none', marker='^', ms=TRI_PT, color=K, zorder=3)
    KEY_TEXTS.append(hb.text(KX + 0.36, yk, s, ha='left', va='center', fontsize=FS))
bx, bwid, by_top, bh = 3.20, 1.32, ax_top + 0.02, 1.36
ax.add_patch(Rectangle((bx, by_top - bh), bwid, bh, fc='white', ec=K, lw=0.6, zorder=1))
rule_texts = []
for i, (s, wgt) in enumerate([(f'Table 1 for n = {N1}', 'bold'), ('within the panel', 'normal'),
                              (f'    if A + M ≤ {W1}', 'normal'), ('above the panel', 'normal'),
                              (f'    if A ≥ {B1}', 'normal'), ('otherwise unresolved', 'normal')]):
    rule_texts.append(T(bx + 0.09, by_top - 0.08 - i * LS - (0.04 if i else 0), s, weight=wgt))
ax.plot([bx + 0.09, bx + bwid - 0.09], [by_top - 0.08 - LS + 0.03] * 2, color=K, lw=0.4)
y_low = by_top - 0.08 - 6 * LS - 0.06
ax.plot([bx + 0.09, bx + bwid - 0.09], [y_low, y_low], color=K, lw=0.4)
rule_texts += [T(bx + 0.09, y_low - 0.05 - i * LS, s) for i, s in enumerate(['error ≤ 2.5% each way,',
                                                                              'any MIC distribution'])]
arrow((ax_left + AXW + 0.05, by_top - bh / 2), (bx, by_top - bh / 2))
ox = bx + bwid + 0.24
ow = W - R0 - ox
oh, og = 0.300, 0.053
OUTCOMES = [('Within the panel', 'report MIC90 with its 95% interval', F_WITHIN, False),
            ('Unresolved: too few isolates', 'test more isolates', 'white', False),
            ('Unresolved: readings above U', 'more isolates, wider panel or second reading', 'white', True),
            ('Above the panel', 'report MIC90 > U', F_ABOVE, False)]
y0 = by_top - (bh - (4 * oh + 3 * og)) / 2
out_texts = []
for i, (s1, s2, fc, this_group) in enumerate(OUTCOMES):
    yt = y0 - i * (oh + og)
    ax.add_patch(Rectangle((ox, yt - oh), ow, oh, fc=fc, ec=K, lw=1.3 if this_group else 0.6, zorder=1))
    out_texts += [T(ox + 0.08, yt - 0.045, s1, weight='bold'), T(ox + 0.08, yt - 0.045 - 0.128, s2)]
    arrow((bx + bwid, by_top - bh / 2), (ox, yt - oh / 2))
fig.canvas.draw()
assert min(W - R0 - right_in(t) for t in out_texts) > 0.06
assert max(right_in(t) for t in KEY_TEXTS) < ax_left + AXW - 0.04      # key inside the histogram frame
assert min(bx + bwid - right_in(t) for t in rule_texts) > 0.06
yB_bot = min(y0 - 4 * oh - 3 * og - 0.12, ax_top - AXH - 0.42)

# C: the analyses in the order of the Results, the data behind each and where shown
yC = yB_bot - 0.12
heading(yC, 'C', 'Analyses and data used')
COLS = {'NARMS': 4.14, 'Spain': 4.64, 'CRyPTIC': 5.16, 'Calculation\nonly': 5.84}
XREF, RH = 6.28, 0.335
ROWS = [
    ('1', 'Decisions of the top-well rule', 'MIC90, P95 and P99 in all groups, unresolved results by cause',
     ['used', 'used', 'used', 'used'], ['Figs 3 and 4A']),
    ('2', 'Number of isolates', 'new studies and added isolates in unresolved groups',
     ['used', '', 'used', 'used'], ['Table 2']),
    ('3', 'Unclear readings at the top well', 'two reading methods on the same plates, 170 isolates',
     ['', '', 'used', 'used'], ['Fig 4B and C']),
    ('4', 'Panel extensions and contractions', 'the same isolates at two ceilings, virtual ceilings U/2 to U/8',
     ['used', 'used', 'used', ''], ['Fig 5']),
    ('5', 'Sample MIC90 and its 95% interval', 'each histogram as a population, samples of 36 to 300',
     ['used', 'side', 'used', ''], ['Fig 6']),
    ('6', 'Robustness of the decisions', 'clustering of isolates, other levels and readings',
     ['used', 'used', 'used', 'used'], ['S1 Appendix,', 'S3 Table']),
]
ytop = yC - 0.30
ax.plot([L0, W - R0], [ytop, ytop], color=K, lw=0.9)
yh = ytop - 0.07
T(L0, yh - 0.035, 'Analysis', weight='bold')
for label, x in COLS.items():
    T(x, yh, label, ha='center', weight='bold', linespacing=1.05)
T(XREF, yh - 0.035, 'Shown in', weight='bold')
ymid = ytop - 0.36
ax.plot([L0, W - R0], [ymid, ymid], color=K, lw=0.5)
question_texts = []
for j, (num, q, a, dots, ref) in enumerate(ROWS):
    yr = ymid - 0.06 - j * RH
    ax.add_patch(Circle((L0 + 0.075, yr - 0.068), 0.072, fc='white', ec=K, lw=0.6, zorder=2))
    T(L0 + 0.075, yr - 0.068, num, ha='center', va='center', weight='bold')
    question_texts += [T(L0 + 0.22, yr, q, weight='bold'), T(L0 + 0.22, yr - LS, a)]
    for x, d in zip(COLS.values(), dots):
        if d:
            ax.plot([x], [yr - 0.10], ls='none', marker='o', ms=5.2, mfc=K if d == 'used' else 'white', mec=K,
                    mew=0.7, zorder=3)
    for i, s in enumerate(ref):
        T(XREF, yr - 0.035 - i * LS, s)
ybot = ymid - 0.06 - len(ROWS) * RH
ax.plot([L0, W - R0], [ybot, ybot], color=K, lw=0.9)
xk = W - R0 - 2.55
ax.plot([xk], [ybot - 0.13], ls='none', marker='o', ms=5.2, mfc=K, mec=K, mew=0.7)
T(xk + 0.08, ybot - 0.13, 'data used', va='center')
ax.plot([xk + 0.80], [ybot - 0.13], ls='none', marker='o', ms=5.2, mfc='white', mec=K, mew=0.7)
T(xk + 0.88, ybot - 0.13, 'side of U only (S3 Table)', va='center')
assert ybot - 0.20 > 0.05, ybot
fig.canvas.draw()
assert max(right_in(t) for t in question_texts) < COLS['NARMS'] - 0.25
check_text(fig)
save(fig, 'Fig1')


# ======================================================================== Fig 2: five real groups


GROUPS = []


def add(letter, name, grid, hist, U, M=0):
    """Counts per tested concentration (the lowest bin holds '<=' readings) and A, the readings above U."""
    counts, A = [0] * len(grid), 0
    for s, v, c in hist:
        if s == '>' or v > U:
            A += c
        else:
            i = min(range(len(grid)), key=lambda j: abs(math.log2(grid[j]) - math.log2(v)))
            counts[i] += c
    GROUPS.append(dict(letter=letter, name=name, grid=grid, counts=counts, A=A, M=M, U=U))


S = pd.read_csv(os.path.join(PAPER, 'data', 'spain_histograms.csv'))


def spain(dr):
    g = S[(S.species == 'jejuni') & (S.year == 2016) & (S.drug == dr)]
    return list(zip(g.sign, g.mic, g['count']))


add('A', it('C. jejuni') + ', streptomycin, Spain 2016', [0.25, 0.5, 1, 2, 4, 8, 16], spain('STR'), 16)
add('B', it('C. jejuni') + ', nalidixic acid, Spain 2016', [1, 2, 4, 8, 16, 32, 64], spain('NAL'), 64)
add('C', it('C. jejuni') + ', ciprofloxacin, Spain 2016', [0.125, 0.25, 0.5, 1, 2, 4, 8, 16], spain('CIP'), 16)
N = pd.read_csv(os.path.join(PAPER, 'data', 'narms_fda_long.csv.gz'),
                usecols=['GENUS_NAME', 'SPECIES', 'YEAR', 'SOURCE', 'PLATE', 'drug', 'sign', 'mic'])
g = N[N.GENUS_NAME.str.contains('Enterococcus', na=False) & N.SPECIES.astype(str).str.contains('faecium')
      & (N.drug == 'CHL') & (N.YEAR == 2007) & N.SOURCE.str.contains('Pork', na=False)]
assert len(g) == 33 and set(g.PLATE) == {'CMV2AGPF'}
h = g.groupby(['sign', 'mic']).size().reset_index(name='c')
add('D', it('E. faecium') + ', chloramphenicol, NARMS 2007', [2, 4, 8, 16, 32], list(zip(h.sign, h.mic, h.c)), 32)
# CRyPTIC ethionamide, UKMYC6, laboratory 10: counts above 4, 2 and 1 mg/L from the virtual-ceiling table, so
# readings at or below 1 mg/L are pooled; the 50 low-quality readings at U are drawn as unclear (M)
VE = pd.read_csv(os.path.join(PAPER, 'work', 'hp', 'out', 'virtual_extensions.csv'))
ve = VE[(VE.prog == 'CRyPTIC') & (VE.drug == 'ETH') & (VE.unit == 'site.10|UKMYC6')].set_index('c')
n_eth, a_eth, m_eth = 767, 48, 50
above = {c: int(ve.loc[c, 'A_old']) for c in (4.0, 2.0, 1.0)}
assert (ve.n == n_eth).all() and (ve.A_new == a_eth).all()
add('E', it('M. tuberculosis') + ', ethionamide, laboratory 10', [1, 2, 4, 8],
    [('<=', 1.0, n_eth - above[1.0]), ('=', 2.0, above[1.0] - above[2.0]), ('=', 4.0, above[2.0] - above[4.0]),
     ('=', 8.0, above[4.0] - a_eth - m_eth), ('>', 8.0, a_eth)], 8, M=m_eth)

for G in GROUPS:
    n, A, M = sum(G['counts']) + G['A'] + G['M'], G['A'], G['M']
    G['n'] = n
    G['w'], G['a'] = table1(n)
    G['decision'] = ('within the panel' if G['w'] is not None and A + M <= G['w'] else 'above the panel'
                     if A >= G['a'] else 'unresolved: ' + ('too few isolates' if G['w'] is None else 'readings above U'))
    cats = [v for v, c in zip(G['grid'], G['counts']) for _ in range(c)] + [G['U']] * M + [math.inf] * A
    r = math.ceil(0.9 * n - 1e-12)
    lo, hi = int(binom.ppf(0.025, n, 0.9)), int(binom.ppf(0.975, n, 0.9)) + 1
    G['sample'] = cats[r - 1]
    G['ci'] = (cats[lo - 1] if lo >= 1 else None, cats[hi - 1] if hi <= n else None)
# the counts of the five groups
assert [(G['n'], G['A'], G['M']) for G in GROUPS] == [(161, 6, 0), (161, 119, 0), (161, 19, 0), (33, 0, 0), (767, 48, 50)]
assert GROUPS[0]['sample'] == 2 and GROUPS[0]['ci'] == (1, 2) and (GROUPS[4]['w'], GROUPS[4]['a']) == (60, 94)


def lab(v):
    return {0.125: '0.12'}.get(v, f'{v:g}')


LINE4 = {
    'A': f"MIC90 {lab(GROUPS[0]['sample'])} mg/L (95% interval {lab(GROUPS[0]['ci'][0])} to {lab(GROUPS[0]['ci'][1])} mg/L)",
    'B': f"MIC90 >{lab(GROUPS[1]['U'])} mg/L",
    'C': 'more isolates or a wider panel',
    'D': f"at least {36 - GROUPS[3]['n']} more isolates; a wider panel cannot help",
    'E': f"re-read the {GROUPS[4]['M']} unclear readings",
}
W, H = 7.2, 8.05
fig = plt.figure(figsize=(W, H))
LEFT, RIGHT, GAP = 0.50, 0.10, 0.50
AX_W = (W - LEFT - RIGHT - GAP) / 2
AX_H = 1.36
COL_X = [LEFT, LEFT + AX_W + GAP]
LINE_DY, HEAD_GAP, LETTER_DX = 0.145, 0.09, 0.30
ROW_H = 4 * LINE_DY + HEAD_GAP + AX_H + 0.55
ROW_TOP = [H - 0.10 - (3 * LINE_DY + 0.12) - HEAD_GAP - i * ROW_H for i in range(3)]
X_GAP, ROOM = 1.30, 0.50          # units from the last tested concentration to >U; inches right of >U for labels
YSCALE = {161: (130, [0, 40, 80, 120], 10), 33: (25, [0, 10, 20], 5), 767: (300, [0, 100, 200, 300], 50)}
HEADERS = []


def header(x_axes, y_top, letter, lines, col):
    fig.text((x_axes - LETTER_DX) / W, y_top / H, letter, fontsize=FS_LET, fontweight='bold', va='top', ha='left')
    for i, s in enumerate(lines):
        HEADERS.append((col, fig.text(x_axes / W, (y_top - i * LINE_DY) / H, s, fontsize=FS, va='top', ha='left')))


def histogram(ax, G):
    k = len(G['grid'])
    xpos = list(range(k))
    x_gt = k - 1 + X_GAP
    total = (x_gt + 0.9) / (1 - ROOM / AX_W)
    ax.set_xlim(-0.55, total - 0.55)
    ymax, major, minor = YSCALE[G['n']]
    ax.set_ylim(0, ymax)
    bw = 0.62
    for x, c in zip(xpos, G['counts']):
        if c:
            ax.add_patch(Rectangle((x - bw / 2, 0), bw, c, fc='white', ec=K, lw=LW_BAR, zorder=2))
    if G['A']:
        ax.add_patch(Rectangle((x_gt - bw / 2, 0), bw, G['A'], fc=DARK, ec=K, lw=LW_BAR, zorder=2))
    if G['M']:
        ax.add_patch(Rectangle((x_gt - bw / 2, G['A']), bw, G['M'], fc='white', ec=K, lw=LW_BAR, hatch=HATCH,
                               zorder=2))
    ax.axvline((xpos[-1] + x_gt) / 2, color=K, lw=LW_U, ls=DASH_U, zorder=1)
    for value, sign in ((G['w'], '≤ '), (G['a'], '≥ ')):
        if value is not None:
            ax.plot([x_gt - 0.42, x_gt + 0.42], [value, value], color=BLUE, lw=LW_MARK, solid_capstyle='butt', zorder=3)
            ax.text(x_gt + 0.52, value + 0.012 * ymax, sign + str(value), ha='left', va='bottom', fontsize=FS)
    xs = x_gt if math.isinf(G['sample']) else xpos[G['grid'].index(G['sample'])]
    below = blended_transform_factory(ax.transData, ax.transAxes) + ScaledTranslation(0, -TRI_PT / 72,
                                                                                       fig.dpi_scale_trans)
    ax.plot([xs], [0], transform=below, ls='none', marker='^', ms=TRI_PT, color=K, clip_on=False, zorder=4)
    ax.set_xticks(xpos + [x_gt])
    ax.set_xticklabels([('≤' if i == 0 else '') + lab(v) for i, v in enumerate(G['grid'])] + ['>' + lab(G['U'])])
    ax.xaxis.set_minor_locator(NullLocator())
    ax.tick_params(axis='x', which='both', top=False)
    ax.set_yticks(major)
    ax.yaxis.set_minor_locator(MultipleLocator(minor))
    ax.set_xlabel('MIC (mg/L)')


for G, (row, col) in zip(GROUPS, [(0, 0), (0, 1), (1, 0), (1, 1), (2, 0)]):
    x0, top = COL_X[col], ROW_TOP[row]
    ax = fig.add_axes([x0 / W, (top - AX_H) / H, AX_W / W, AX_H / H])
    histogram(ax, G)
    if col == 0:
        ax.set_ylabel('Number of isolates')
    header(x0, top + HEAD_GAP + 3 * LINE_DY + 0.115, G['letter'],
           [G['name'], f"n = {G['n']}, A = {G['A']}, M = {G['M']}", G['decision'], LINE4[G['letter']]], col)
# F: key, drawn with the same glyphs
x0, top = COL_X[1], ROW_TOP[2]
header(x0, top + HEAD_GAP + 3 * LINE_DY + 0.115, 'F', ['Key'], 1)
kw, kh = W - x0 + LETTER_DX - 0.04, AX_H + 0.30
key = fig.add_axes([(x0 - LETTER_DX) / W, (top - kh) / H, kw / W, kh / H])
key.set_axis_off()
key.set_xlim(0, kw)
key.set_ylim(0, kh)
GX, TX, GW, GH, KEY_LINE, KEY_GAP = 0.12, LETTER_DX, 0.13, 0.16, 0.135, 0.07
y = kh - 0.02
for glyph, lines in [('open', ['isolates inhibited at this concentration']), ('dark', ['A: growth in every well (>U)']),
                     ('hatch', ['M: unclear at the top well, may lie on either side of U']), ('triangle', ['sample MIC90']),
                     ('marks', ['Table 1 values for n: within if A + M ≤ lower mark,', 'above if A ≥ upper mark']),
                     ('dashed', ['highest tested concentration U'])]:
    yc = y - len(lines) * KEY_LINE / 2
    if glyph in ('open', 'dark', 'hatch'):
        key.add_patch(Rectangle((GX - GW / 2, yc - GH / 2), GW, GH, fc=DARK if glyph == 'dark' else 'white', ec=K,
                                lw=LW_BAR, hatch=HATCH if glyph == 'hatch' else None))
    elif glyph == 'triangle':
        key.plot([GX], [yc], ls='none', marker='^', ms=TRI_PT, color=K)
    elif glyph == 'marks':
        for dy in (-0.05, 0.05):
            key.plot([GX - 0.1, GX + 0.1], [yc + dy, yc + dy], color=BLUE, lw=LW_MARK, solid_capstyle='butt')
    else:
        key.plot([GX, GX], [yc - 0.09, yc + 0.09], color=K, lw=LW_U, ls=DASH_U)
    for i, s in enumerate(lines):
        key.text(TX, y - (i + 0.5) * KEY_LINE, s, ha='left', va='center', fontsize=FS)
    y -= len(lines) * KEY_LINE + KEY_GAP
fig.canvas.draw()
rend = fig.canvas.get_renderer()
for col, t in HEADERS:        # header lines end before the next column's panel letter or the figure edge
    assert t.get_window_extent(rend).x1 / fig.dpi <= (COL_X[1] - LETTER_DX if col == 0 else W) - 0.05, t.get_text()
check_text(fig)
save(fig, 'Fig2')
FACTS = dict(groups=[dict(letter=G['letter'], n=G['n'], A=G['A'], M=G['M'], U=G['U'], counts=[int(c) for c in G['counts']],
                          within=G['w'], above=G['a'], decision=G['decision'],
                          sample='>U' if math.isinf(G['sample']) else G['sample'],
                          interval=[None if v is None else ('>U' if math.isinf(v) else v) for v in G['ci']]) for G in GROUPS],
             texts=TEXTS)
with open('./work/hp/out/fig_design_groups_facts.json', 'w', encoding='utf-8', newline='\n') as fh:
    json.dump(FACTS, fh, indent=1, sort_keys=True, default=int)
    fh.write('\n')
print('Fig1 and Fig2 written to', OUT)
