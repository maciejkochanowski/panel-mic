"""PLOS ONE figures Fig 3 to Fig 6 (TIFF, LZW, 450 dpi, RGB) in SciencePlots physics style; all numbers from
out/results.json. Fig 1 and Fig 2 are drawn by fig_design_groups.py. Deterministic: no timestamps or
software metadata. Text in Arial (PLOS), 8 to 12 pt at the saved size, which is the print size; where Arial is not
installed (Linux), Liberation Sans, metrically identical, is used, so the pixels differ but nothing else. All text is
black (#000000; asserted); panel letters A, B, C are bold. The content of each figure (plotted values, limits, texts) is
written to out/figures_plos_facts.json, which does not depend on the font or the platform."""
import hashlib
import json
import os
import sys

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import scienceplots  # noqa: F401,E402
from PIL import Image  # noqa: E402

sys.path.insert(0, './work')
from rule import max_possible_for_within, min_definite_for_above  # noqa: E402

plt.style.use(['science', 'no-latex'])
plt.rcParams.update({
    # PLOS: Arial (Liberation Sans, metrically identical, only where Arial is missing), 8 to 12 pt at print size; the
    # figures are saved at their print width. Mathtext (log-axis tick labels) in the same sans-serif font.
    'font.family': 'sans-serif', 'font.sans-serif': ['Arial', 'Liberation Sans'],
    'mathtext.fontset': 'custom', 'mathtext.rm': 'sans', 'mathtext.it': 'sans:italic', 'mathtext.bf': 'sans:bold',
    'mathtext.sf': 'sans', 'mathtext.cal': 'sans',
    'font.size': 8, 'axes.labelsize': 8.5, 'xtick.labelsize': 8, 'ytick.labelsize': 8, 'legend.fontsize': 8,
    'axes.linewidth': 0.7, 'xtick.major.width': 0.7, 'ytick.major.width': 0.7, 'xtick.minor.width': 0.5,
    'ytick.minor.width': 0.5, 'xtick.major.size': 3.5, 'ytick.major.size': 3.5, 'xtick.minor.size': 2,
    'ytick.minor.size': 2, 'lines.linewidth': 1.0, 'legend.frameon': False, 'hatch.linewidth': 0.5,
})
K, G, LG, B = 'black', '#6e6e6e', '#c4c4c4', '#2f4b7c'
# Fig 4A fills behind black numbers, lightened to a contrast ratio of at least 4.5:1 with black (WCAG) and in the same
# order of shading as before: B at 74% over white (contrast 4.8:1), mid grey (5.3:1)
B3, G3 = '#657a9e', '#808080'
FS = 8            # annotations and legends (pt at print size; PLOS minimum)
O = './work/hp/out/'
FIG = './work/hp/fig/'
os.makedirs(FIG, exist_ok=True)
R = json.load(open(O + 'results.json', encoding='utf-8'))


def lab(ax, s, x=-0.15, y=1.03):
    """Panel letter: capital, bold, 9 pt, above the top left corner of the axes."""
    ax.text(x, y, s, transform=ax.transAxes, fontsize=9, fontweight='bold', va='bottom', ha='left', gid='panel_letter')


def check_text(fig):
    """Every text black; the panel letters, and only they, bold."""
    for t in fig.findobj(matplotlib.text.Text):
        if t.get_visible() and t.get_text().strip():
            assert matplotlib.colors.to_rgba(t.get_color()) == (0.0, 0.0, 0.0, 1.0), (t.get_text(), t.get_color())
            assert (t.get_fontweight() == 'bold') == (t.get_gid() == 'panel_letter'), (t.get_text(), t.get_fontweight())


FACTS = {}


def r6(v):
    """A plotted value rounded to 6 significant digits (None for NaN or infinity), so that the facts do not depend on
    the last bits of floating-point results."""
    v = float(v)
    return float(f'{v:.6g}') if np.isfinite(v) else None


def digest(values):
    return hashlib.sha256(json.dumps([r6(v) for v in np.ravel(np.asarray(values, dtype=float))]).encode()).hexdigest()


def facts(fig):
    """The content of a figure, independent of fonts and rendering: per panel the plotted data (lines, markers, bars,
    shaded areas: number of values and SHA-256 of the values rounded to 6 significant digits), the axis limits and
    scales, and every text (axis labels, tick labels, titles, annotations, legend entries)."""
    fig.canvas.draw()
    panels = []
    for ax in fig.axes:
        data = [dict(kind='line', n=len(ln.get_xydata()), sha256=digest(ln.get_xydata())) for ln in ax.get_lines()]
        for c in ax.collections:
            pts = np.concatenate([p.vertices for p in c.get_paths()]) if c.get_paths() else np.empty((0, 2))
            if len(c.get_offsets()) and not len(pts) > 4 * len(c.get_offsets()):
                pts = c.get_offsets()
            data.append(dict(kind=type(c).__name__, n=len(pts), sha256=digest(pts)))
        bars = [(p.get_x(), p.get_y(), p.get_width(), p.get_height()) for p in ax.patches if hasattr(p, 'get_width')]
        if bars:
            data.append(dict(kind='bars', n=len(bars), sha256=digest(bars)))
        texts = [t.get_text() for t in ax.texts] + [t.get_text() for t in ax.get_xticklabels() + ax.get_yticklabels()]
        panels.append(dict(xlabel=ax.get_xlabel(), ylabel=ax.get_ylabel(), title=ax.get_title(), xscale=ax.get_xscale(),
                           yscale=ax.get_yscale(), xlim=[r6(v) for v in ax.get_xlim()], ylim=[r6(v) for v in ax.get_ylim()],
                           texts=[s for s in texts if s.strip()], data=data))
    legends = [t.get_text() for lg in fig.legends + [a.get_legend() for a in fig.axes if a.get_legend()] for t in lg.get_texts()]
    sizes = [t.get_fontsize() for t in fig.findobj(matplotlib.text.Text) if t.get_visible() and t.get_text().strip()]
    return dict(panels=panels, legend_texts=legends, min_font_pt=min(sizes), max_font_pt=max(sizes))


def save(fig, name):
    check_text(fig)
    FACTS[name] = facts(fig)
    fig.savefig(FIG + name + '.png', dpi=450, bbox_inches='tight', pad_inches=0.03, metadata={'Software': None})
    im = Image.open(FIG + name + '.png').convert('RGB')
    im.save(FIG + name + '.tif', compression='tiff_lzw', dpi=(450, 450))
    fig.savefig(FIG + name + '_preview.png', dpi=150, bbox_inches='tight', pad_inches=0.03, metadata={'Software': None})
    plt.close(fig)


# ===== Fig 3: decision map =====
N = pd.read_csv('./data/narms_strata_audit.csv')
S = pd.read_csv('./data/spain_histograms.csv')
U_OLD = dict(CIP=16, ERY=128, GEN=16, NAL=64, STR=16, TET=64)
U_NEW = dict(CIP=32, ERY=512, GEN=16, TET=64, CHL=64, ETP=4)
sp = []
for (s, y, d), g in S.groupby(['species', 'year', 'drug']):
    U = (U_OLD if y < 2022 else U_NEW)[d]
    A = g[((g.sign == '>') & (g.mic >= U)) | ((g.sign != '>') & (g.mic > U))]['count'].sum()
    M = g[(g.sign == '>') & (g.mic < U)]['count'].sum()
    sp.append((int(g.n.iloc[0]), int(A + M)))
sp = np.array(sp)
C = pd.read_csv(O + 'cryptic_audit.csv'); C = C[(C.variant == 'primary') & (C.p == 0.9)]
YMAX = 50.0
fig, axes = plt.subplots(1, 3, figsize=(7.2, 2.6), sharey=True, gridspec_kw=dict(wspace=0.08))
ns = np.unique(np.round(np.logspace(np.log10(2), np.log10(2000), 400)).astype(int))
for ax, (p, nm, key) in zip(axes, [(0.9, 'MIC90', '0.9'), (0.95, 'P95', '0.95'), (0.99, 'P99', '0.99')]):
    w = np.array([np.nan if max_possible_for_within(n, p) is None else 100 * max_possible_for_within(n, p) / n for n in ns])
    a = np.array([np.nan if min_definite_for_above(n, p) is None else 100 * min_definite_for_above(n, p) / n for n in ns])
    ax.fill_between(ns, 0, np.nan_to_num(w, nan=-1), where=~np.isnan(w), step='post', color=B, alpha=0.28, lw=0)
    ax.fill_between(ns, np.minimum(a, YMAX), YMAX, where=~np.isnan(a), step='post', color=G, alpha=0.18, lw=0)
    ax.step(ns, w, where='post', color=K, lw=0.8)
    ax.step(ns, a, where='post', color=K, lw=0.8)
    nmin = R['min_n'][key]
    ax.axvline(nmin, color=K, lw=0.6, ls=':')
    ax.text(nmin, YMAX * 1.015, f'{nmin}', fontsize=FS, va='bottom', ha='center', clip_on=False)
    for x, y, kw in ((N.n, 100 * (N.A + N.M) / N.n, dict(s=2.2, c=G, alpha=0.35, marker='o', lw=0, label='NARMS (USA)')),
                     (sp[:, 0], 100 * sp[:, 1] / sp[:, 0], dict(s=9, c=K, marker='^', lw=0, label='Spain (EU)')),
                     (C.n, 100 * (C.A + C.M) / C.n, dict(s=9, facecolors='none', edgecolors=K, marker='s', lw=0.5, label='CRyPTIC'))):
        y = np.asarray(y, dtype=float)
        ax.scatter(np.asarray(x), np.minimum(y, YMAX * 0.995), zorder=3, clip_on=False, **kw)
    ax.set_xscale('log'); ax.set_xlim(2, 2000); ax.set_ylim(0, YMAX)
    ax.set_xlabel('Isolates in group (n)')
    ax.set_title(nm, fontsize=8.5, pad=11)
axes[0].set_ylabel('Readings above U or unclear (%)')
# the five groups of Fig 2 (worked examples), labelled by drug, at their counts as reported (primary analysis); for
# ethionamide, the unclear readings of Fig 2E are added below
LABEL_POS = dict(within=(1.25, -1.2, 'left'), above=(1.25, -4.5, 'left'), unresolved_above_U=(1.25, 0.6, 'left'),
                 too_few=(0.80, 2.0, 'right'), unclear=(0.80, 2.4, 'right'))   # (x factor, y offset in %, alignment)
for key, (fx, dy, ha) in LABEL_POS.items():
    ex = R['worked_examples'][key]
    x, y = ex['n'], min(100 * (ex['A'] + ex['M']) / ex['n'], YMAX * 0.995)
    axes[0].scatter([x], [y], s=26, facecolors='white', edgecolors=K, marker='o', lw=0.9, zorder=6, clip_on=False)
    axes[0].text(x * fx, y + dy, ex['group'].split(', ')[1], fontsize=FS, ha=ha, va='center', zorder=7,
                 bbox=dict(boxstyle='square,pad=0.1', fc='white', ec='none', alpha=0.85))
# ethionamide (Fig 2E): the circle is A/n, the readings above U alone; a line leads up to a dot at (A + M)/n, with the
# 50 low-quality readings at U counted as unclear. The range between them crosses both boundaries: unresolved.
ex = R['worked_examples']['unclear']
M_ETH = ex['M_s2']
y0, y1 = 100 * ex['A'] / ex['n'], 100 * (ex['A'] + M_ETH) / ex['n']
assert ex['A'] + M_ETH > max_possible_for_within(ex['n'], 0.9) and ex['A'] < min_definite_for_above(ex['n'], 0.9)
axes[0].plot([ex['n']] * 2, [y0, y1], color=K, lw=0.9, zorder=5.5, solid_capstyle='butt')
axes[0].scatter([ex['n']], [y1], s=14, c=K, marker='o', lw=0, zorder=6)
axes[0].text(2.6, 44, 'above', fontsize=FS)
axes[0].text(2.6, 22, 'unresolved', fontsize=FS)
axes[0].text(1900, 2.0, 'within', fontsize=FS, ha='right', zorder=5, bbox=dict(boxstyle='square,pad=0.15', fc='white', ec='none', alpha=0.85))
for ax, s in zip(axes, ['A', 'B', 'C']):
    lab(ax, s, x=-0.04 if s != 'A' else -0.2)
fig.legend(*axes[0].get_legend_handles_labels(), loc='upper center', bbox_to_anchor=(0.5, 1.1), ncol=3, handletextpad=0.2, columnspacing=1.2, markerscale=1.6)
save(fig, 'Fig3')

# ===== Fig 4: decision profile, unclear readings =====
fig = plt.figure(figsize=(7.2, 4.4))
gs = fig.add_gridspec(2, 2, height_ratios=[1.25, 1], hspace=0.55, wspace=0.32)
ax = fig.add_subplot(gs[0, :])
cats = [('within', 'within the panel', dict(color=LG, edgecolor=K, lw=0.4)),
        ('unresolved_n', 'unresolved: too few isolates', dict(color='white', edgecolor=K, lw=0.4, hatch='////')),
        ('unresolved_offscale', 'unresolved: readings above U', dict(color=B3, edgecolor=K, lw=0.4)),
        ('above', 'above the panel', dict(color=G3, edgecolor=K, lw=0.4))]
progs = [('NARMS', 'NARMS'), ('Spain', 'Spain'), ('CRyPTIC', 'CRyPTIC')]
ylabels, y = [], 0
ypos = []
for pk, pn in progs:
    for p, nm in (('0.9', 'MIC90'), ('0.95', 'P95'), ('0.99', 'P99')):
        prof = R['profile'][pk][p]; tot = sum(prof.values()); left = 0
        for ck, cl, kw in cats:
            v = 100 * prof[ck] / tot
            ax.barh(y, v, left=left, height=0.72, label=cl if (pk == 'NARMS' and p == '0.9') else None, **kw)
            if v >= 7:
                ax.text(left + v / 2, y, f'{v:.0f}', ha='center', va='center', fontsize=FS, color=K,
                        bbox=dict(boxstyle='square,pad=0.1', fc='white', ec='none') if ck == 'unresolved_n' else None)
            left += v
        ylabels.append(f'{pn}  {nm}'); ypos.append(y); y -= 1
    y -= 0.6
ax.set_yticks(ypos); ax.set_yticklabels(ylabels); ax.set_xlim(0, 100); ax.set_ylim(y + 0.3, 0.7)
ax.minorticks_off(); ax.tick_params(axis='y', length=0)
ax.set_xlabel('Groups (%)')
ax.legend(loc='upper center', bbox_to_anchor=(0.5, 1.2), ncol=4, handlelength=1.4, columnspacing=1.0)
lab(ax, 'A', x=-0.105, y=1.06)

ax = fig.add_subplot(gs[1, 0])
base = R['profile']['CRyPTIC']; unc = R['profile_cryptic_unclear']
for i, (p, nm) in enumerate((('0.9', 'MIC90'), ('0.95', 'P95'), ('0.99', 'P99'))):
    b0, b1 = base[p]['within'], unc[p]['within']
    ax.annotate('', xy=(b1, i), xytext=(b0, i), arrowprops=dict(arrowstyle='->', color=B, lw=0.9))
    ax.plot([b0], [i], 'o', ms=4.5, mfc='white', mec=K, mew=0.8)
    ax.plot([b1], [i], 'o', ms=4.5, mfc=B, mec=B)
    ax.text(b0 + 3, i + 0.18, str(b0), fontsize=FS); ax.text(b1 - 3, i + 0.18, str(b1), fontsize=FS, ha='right')
ax.set_yticks([0, 1, 2]); ax.set_yticklabels(['MIC90', 'P95', 'P99']); ax.set_ylim(2.6, -0.6)
ax.set_xlim(0, 160); ax.minorticks_off(); ax.tick_params(axis='y', length=0)
ax.set_xlabel('CRyPTIC groups with percentile in panel')
ax.plot([], [], 'o', ms=4.5, mfc='white', mec=K, label='as reported')
ax.plot([], [], 'o', ms=4.5, mfc=B, mec=B, label='unclear readings counted')
ax.legend(loc='lower right', fontsize=FS, handletextpad=0.2)
lab(ax, 'B', x=-0.22)

ax = fig.add_subplot(gs[1, 1])
b = np.arange(7)
for q, col, ls in (('0.02', G, '--'), ('0.04', B, '-'), ('0.06', K, ':')):
    ax.plot(b, R['unclear_calc']['q' + q], ls=ls, color=col, marker='o', ms=3, mfc='white' if q != '0.04' else B,
            label=f'{float(q) * 100:.0f}% of isolates above U')
ax.set_xlabel('Unclear readings at the top well'); ax.set_ylabel('MIC90 confirmed in panel (%)')
ax.set_ylim(0, 100); ax.set_xlim(-0.3, 6.3); ax.set_xticks(b); ax.minorticks_off()
for q, (tx, ty) in (('0.02', (4.45, 88)), ('0.04', (4.1, 38)), ('0.06', (0.25, 46))):   # each just by its own curve
    ax.text(tx, ty, f'{float(q) * 100:.0f}% above U', fontsize=FS, va='bottom')
ax.text(0.03, 0.05, 'n = 170', transform=ax.transAxes, fontsize=FS)
lab(ax, 'C', x=-0.27)
save(fig, 'Fig4')

# ===== Fig 5: panel extensions (real and virtual) =====
fig, axes = plt.subplots(1, 2, figsize=(7.0, 2.8), gridspec_kw=dict(wspace=0.32))
ax = axes[0]
VX = R['virtual_extensions']; RX = R['extensions']
ds = [1, 2, 3]
for cat, col, mk in (('unresolved', B, 'o'), ('above', K, 's')):
    y = [VX[f'{cat}|{d}']['pct_within'] for d in ds]
    ax.plot(ds, y, color=col, marker=mk, ms=4, lw=1.0)
    for d in ds:
        v = VX[f'{cat}|{d}']
        ax.text(d + (0.15 if d == 1 else 0.09), v['pct_within'] - 1.5, f"{v['within']}/{v['groups']}", fontsize=FS,
                va='top')                                  # at +1 clear of the marker of the real panel change
    bd = RX[cat]['by_doublings']
    xs = [d for d in ds if str(d) in bd]
    ys = [100 * bd[str(d)]['within'] / bd[str(d)]['groups'] for d in xs]
    ax.plot(xs, ys, ls='none', marker=mk, ms=6.5, mfc='none', mec=col, mew=0.9)
    for d, yy in zip(xs, ys):
        ax.text(d - 0.11, yy + 1.5, f"{bd[str(d)]['within']}/{bd[str(d)]['groups']}", fontsize=FS, ha='right', va='bottom')
ax.text(1.55, 61, 'unresolved,\n36 or more isolates', fontsize=FS, ha='center', va='bottom')
ax.text(2.45, 6, 'above the panel', fontsize=FS, ha='left')
ax.plot([], [], ls='none', marker='o', ms=4, color=G, label='all groups, virtual ceilings')
ax.plot([], [], ls='none', marker='o', ms=6.5, mfc='none', mec=G, mew=0.9, label='real panel changes')
ax.legend(loc='upper right', fontsize=FS, handlelength=1.0, borderaxespad=0.3)
ax.set_xticks(ds); ax.set_xticklabels([f'+{d}' for d in ds]); ax.set_xlim(0.55, 3.95); ax.set_ylim(-4, 104); ax.minorticks_off()
ax.set_xlabel('Doubling dilutions added'); ax.set_ylabel('MIC90 within the panel after extension (%)')
lab(ax, 'A', x=-0.2)
ax = axes[1]
V = pd.read_csv(O + 'virtual_extensions.csv')
a1 = V[(V.old == 'above') & (V.d == 1) & (V.n >= 36)]
nn = np.unique(np.round(np.logspace(np.log10(36), np.log10(2000), 300)).astype(int))
req = []
for n_ in nn:
    T = max_possible_for_within(n_, 0.9); Am = min_definite_for_above(n_, 0.9)
    req.append(100.0 if T is None else 100 * (Am - T) / Am)
ok = a1.new == 'within'
ax.scatter(a1.n[~ok], 100 * a1.share_observed[~ok], s=3, c=G, alpha=0.45, lw=0, label='stayed outside')
ax.scatter(a1.n[ok], 100 * a1.share_observed[ok], s=9, c=B, lw=0, label='entered the panel')
ax.step(nn, req, where='post', color=K, lw=1.0, label='minimum share required')
ax.set_xscale('log'); ax.set_xlim(30, 2000); ax.set_ylim(-3, 103)
ax.set_xlabel('Isolates in group (n)'); ax.set_ylabel('Readings above U in the added dilution (%)')
# legend above the plot area (as the top legend of Fig 3), so that it hides no data point
ax.legend(loc='lower center', bbox_to_anchor=(0.5, 1.02), ncol=2, fontsize=FS, markerscale=1.5, handlelength=1.6,
          handletextpad=0.3, columnspacing=0.9, borderaxespad=0.0)
lab(ax, 'B', x=-0.24, y=1.04)
save(fig, 'Fig5')

# ===== Fig 6: sample MIC90 and its interval =====
fig, axes = plt.subplots(1, 2, figsize=(7.0, 2.7), gridspec_kw=dict(wspace=0.32))
SM = pd.DataFrame(R['sample_mic90']['table'])
SM = SM[SM.populations == 'all']
for prog, ls, mk in (('NARMS', '-', 'o'), ('CRyPTIC', '--', 's')):
    bm = SM[SM.programme == prog]
    axes[0].plot(bm.n, bm.sample_wrong, ls=ls, marker=mk, ms=3, color=K, mfc='white')
    axes[0].plot(bm.n, bm.interval_missed, ls=ls, marker=mk, ms=3, color=B, mfc='white', lw=0.8)
    axes[0].plot(bm.n, bm.interval_wrong_alone, ls=ls, marker=mk, ms=3, color=B, mfc=B)
    axes[1].plot(bm.n, bm.interval_right_alone, ls=ls, marker=mk, ms=3, color=B, mfc=B, label=prog)
for ax in axes:
    ax.set_xscale('log'); ax.set_xlim(30, 340)
    ax.set_xticks([36, 50, 100, 170, 300]); ax.set_xticklabels(['36', '50', '100', '170', '300'])
    ax.xaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
    ax.set_xlabel('Isolates tested (n)')
ax = axes[0]
ax.set_yscale('log'); ax.set_ylim(0.03, 100)
ax.set_yticks([0.1, 1, 10, 100]); ax.set_yticklabels(['0.1', '1', '10', '100'])
ax.set_ylabel('Samples (%)')
ax.text(300, 30, 'sample MIC90 wrong', fontsize=FS, ha='right')
ax.text(300, 0.75, 'interval misses the population MIC90', fontsize=FS, ha='right', va='bottom')
ax.text(300, 0.034, 'interval is a single wrong concentration', fontsize=FS, ha='right', va='bottom')
lab(ax, 'A', x=-0.2)
ax = axes[1]
ax.set_ylim(0, 100)
ax.set_ylabel('Interval is the population\nMIC90 alone (%)')
ax.legend(loc='lower right')
lab(ax, 'B', x=-0.2)
save(fig, 'Fig6')
with open(O + 'figures_plos_facts.json', 'w', encoding='utf-8', newline='\n') as fh:
    json.dump(FACTS, fh, indent=1, sort_keys=True)
    fh.write('\n')
assert all(8 <= f['min_font_pt'] and f['max_font_pt'] <= 12 for f in FACTS.values()), {k: (f['min_font_pt'], f['max_font_pt']) for k, f in FACTS.items()}
print('done', sorted(os.listdir(FIG)), {k: (f['min_font_pt'], f['max_font_pt']) for k, f in FACTS.items()})
