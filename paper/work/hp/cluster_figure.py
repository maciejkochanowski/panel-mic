"""Figure ClusterError (S1 Fig): exact error of the design-effect option under clustered sampling.

Reads only the study's stored outputs (work/hp/out/cluster_equal.csv, cluster_narms.csv.gz, cluster_remedy2.csv.gz)
and writes work/hp/fig/ClusterError.png (450 dpi), ClusterError.tif (LZW, RGB, 450 dpi) and ClusterError_preview.png
(150 dpi), plus the numbers quoted in the caption to work/hp/out/cluster_figure_facts.json. Run from the folder that
contains work/:

    python3 work/hp/cluster_figure.py

Caption numbers for the implemented rule (cluster_figure_facts.json): implemented_all_rows covers every row of
cluster_remedy2.csv.gz with family b and c' = 1.2 (D from the true rho and, for the NARMS structures at rho = 0.033,
D from 0.031; grids and off-grid set); implemented_rows_D_from_true_rho is its subset with D from the true rho, from
which the panels are drawn; implemented_rows_plotted gives the rows each panel plots.

Rules compared: D = 1 (clustering ignored); W and B from D (the design effect alone, as before); the implemented rule,
W from D and B from 1 + 1.2 (D - 1) (remedy R4b of cluster_remedy2.*), the only curves in colour. All text is black
(asserted), panel letters bold; the figure writes alpha as the Greek letter and the minus sign as U+2212. The facts
file also records every text of the figure (texts).
A: exact false "above" error against the number of clusters k, logit-normal clusters of 20, 100 or 500 isolates,
   rho = 0.031, MIC90, alpha = 0.025, with the alpha line.
B: share of the 5,347 NARMS MIC90 groups whose larger error exceeds x times alpha (rho = 0.031, alpha = 0.025),
   logit-normal (solid) and beta-binomial (dashed) clusters.
C: exact false "within" error for the settings of A; W is the same under both rules, so one curve per cluster size.
"""
import json
import os

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import scienceplots  # noqa: F401,E402
from PIL import Image  # noqa: E402

plt.style.use(['science', 'no-latex'])
plt.rcParams.update({
    # PLOS: Arial (Liberation Sans, metrically identical, only where Arial is missing), 8 to 12 pt at print size; the
    # figure is saved at its print width. Mathtext (log-axis tick labels) in the same sans-serif font.
    'font.family': 'sans-serif', 'font.sans-serif': ['Arial', 'Liberation Sans'],
    'mathtext.fontset': 'custom', 'mathtext.rm': 'sans', 'mathtext.it': 'sans:italic', 'mathtext.bf': 'sans:bold',
    'mathtext.sf': 'sans', 'mathtext.cal': 'sans',
    'font.size': 8, 'axes.labelsize': 8.5, 'xtick.labelsize': 8, 'ytick.labelsize': 8, 'legend.fontsize': 8,
    'axes.linewidth': 0.7, 'xtick.major.width': 0.7, 'ytick.major.width': 0.7, 'xtick.minor.width': 0.5,
    'ytick.minor.width': 0.5, 'xtick.major.size': 3.5, 'ytick.major.size': 3.5, 'xtick.minor.size': 2,
    'ytick.minor.size': 2, 'lines.linewidth': 1.0, 'legend.frameon': False,
})
K, G, LG, B = 'black', '#6e6e6e', '#c4c4c4', '#2f4b7c'
O = './work/hp/out/'
FIG = './work/hp/fig/'
os.makedirs(FIG, exist_ok=True)
ALPHA, RHO, P, MODEL = 0.025, 0.031, 0.9, 2
MS = [(20, 'o'), (100, 's'), (500, '^')]
CB = 1.2                      # implemented rule: B from 1 + CB (D - 1)
LAB_OLD = 'W and B from D'
LAB_NEW = 'implemented: W from D, B from 1 + 1.2 (D − 1)'
ALPHA_TXT = 'α'        # alpha, as in the text


def lab(ax, s, x=-0.17, y=1.03):
    """Panel letter: capital, bold, 9 pt, above the top left corner of the axes."""
    ax.text(x, y, s, transform=ax.transAxes, fontsize=9, fontweight='bold', va='bottom', ha='left', gid='panel_letter')


def save(fig, name):
    meta = {'Software': None}
    fig.savefig(FIG + name + '.png', dpi=450, bbox_inches='tight', pad_inches=0.03, metadata=meta)
    im = Image.open(FIG + name + '.png').convert('RGB')
    im.save(FIG + name + '.tif', compression='tiff_lzw', dpi=(450, 450))
    fig.savefig(FIG + name + '_preview.png', dpi=150, bbox_inches='tight', pad_inches=0.03, metadata=meta)
    plt.close(fig)
    return im.size


def above_share(ax, ratio, lo, hi, **kw):
    """Share of groups (%) whose larger error exceeds x times alpha, against x (step function)."""
    v = np.sort(np.asarray(ratio, dtype=float))
    x = np.r_[lo, np.clip(v, lo, hi), hi]
    y = 100 * (1 - np.r_[0, np.arange(1, len(v) + 1), len(v)] / len(v))
    ax.step(x, y, where='post', **kw)


E = pd.read_csv(O + 'cluster_equal.csv')
N = pd.read_csv(O + 'cluster_narms.csv.gz')
R2 = pd.read_csv(O + 'cluster_remedy2.csv.gz', dtype={'grid': str, 'base_variant': str, 'family': str}, low_memory=False,
                 usecols=['grid', 'k', 'm', 'gid', 'rho', 'p', 'model', 'alpha', 'base_variant', 'family', 'parameter',
                          'err_within', 'err_above'])
R4 = R2[(R2.family == 'b') & (R2.parameter == CB) & (R2.base_variant == 'true')]
facts = dict(settings=dict(rho=RHO, p=P, alpha=ALPHA, model_A_C='logit-normal', implemented="B from 1 + 1.2 (D - 1)"))

fig, axes = plt.subplots(1, 3, figsize=(8.4, 2.9), gridspec_kw=dict(wspace=0.32))
fig.subplots_adjust(bottom=0.30)

# ---- A: false "above" against the number of clusters
ax = axes[0]
eqA = E[(E.variant == 'true') & (E.rho == RHO) & (E.p == P) & (E.alpha == ALPHA) & (E.model == MODEL)]
r4A = R4[(R4.grid == 'equal') & (R4.rho == RHO) & (R4.p == P) & (R4.alpha == ALPHA) & (R4.model == MODEL)]
fa = {}
for m, mk in MS:
    g0 = eqA[eqA.m == m].sort_values('k')
    g1 = r4A[r4A.m == m].sort_values('k')
    ax.plot(g0.k, 100 * g0.err_above, ls='-', color=G, lw=0.7, marker=mk, ms=3.2, mfc='white', mec=G, mew=0.8)
    ax.plot(g1.k, 100 * g1.err_above, ls='-', color=B, lw=1.1, marker=mk, ms=3.2, mfc=B, mec=B, mew=0)
    fa[str(m)] = dict(k_max=int(g0.k.max()), old_max_pct=float(100 * g0.err_above.max()),
                      old_k_above_alpha=[int(k) for k in g0.k[g0.err_above > ALPHA * (1 + 1e-9)]],
                      new_max_pct=float(100 * g1.err_above.max()))
facts['A'] = fa
ax.axhline(100 * ALPHA, color=K, lw=0.6, ls=':')
ax.text(500, 100 * ALPHA + 0.05, ALPHA_TXT, fontsize=8, va='bottom', ha='right')
ax.set_xscale('log')
ax.set_xlim(0.8, 700)
ax.set_ylim(0, 3.0)
ax.set_xlabel('Clusters (k)')
ax.set_ylabel('False "above" error (%)')
lab(ax, 'A')

# ---- B: NARMS MIC90 groups, larger error relative to alpha
ax = axes[1]
nQ = N[(N.rho == RHO) & (N.p == P) & (N.alpha == ALPHA)]
r4N = R4[(R4.grid == 'narms') & (R4.rho == RHO) & (R4.p == P) & (R4.alpha == ALPHA)]
XLO, XHI = 0.0, 2.0
fb = {}
series = [('D = 1', LG, 1.0, lambda mdl: nQ[(nQ.variant == 'one') & (nQ.model == mdl)]),
          (LAB_OLD, G, 1.0, lambda mdl: nQ[(nQ.variant == 'true') & (nQ.model == mdl)]),
          (LAB_NEW, B, 1.2, lambda mdl: r4N[r4N.model == mdl])]
for name, col, lw, get in series:
    for mdl, ls in ((2, '-'), (1, '--')):
        g = get(mdl)
        r = np.maximum(g.err_within, g.err_above) / ALPHA
        above_share(ax, r, XLO, XHI, color=col, ls=ls, lw=lw)
        fb[f'{name} | model {mdl}'] = dict(groups=int(len(g)), above_alpha=int((r > 1 + 1e-9).sum()),
                                           above_alpha_pct=float(100 * (r > 1 + 1e-9).mean()), max_ratio=float(r.max()))
facts['B'] = fb
ax.axvline(1, color=K, lw=0.6, ls=':')
ax.text(1.03, 97, ALPHA_TXT, fontsize=8, va='top', ha='left')
ax.set_xlim(XLO, XHI)
ax.set_ylim(0, 100)
ax.set_xlabel('Larger error / ' + ALPHA_TXT)
ax.set_ylabel('NARMS groups exceeding (%)')
lab(ax, 'B')

# ---- C: false "within" against the number of clusters (W from D under both rules)
ax = axes[2]
fc = {}
for m, mk in MS:
    g0 = eqA[eqA.m == m].sort_values('k')
    g1 = r4A[r4A.m == m].sort_values('k')
    assert np.array_equal(g0.err_within.to_numpy(), g1.err_within.to_numpy())   # identical W under both rules
    ax.plot(g1.k, 100 * g1.err_within, ls='-', color=B, lw=1.1, marker=mk, ms=3.2, mfc=B, mec=B, mew=0)
    fc[str(m)] = dict(max_pct=float(100 * g1.err_within.max()))
allw = np.r_[np.maximum(E[E.variant == 'true'].ratio_within, 0), N[N.variant == 'true'].ratio_within]
fc['all_rows_D_true'] = dict(rows=int(len(allw)), above_alpha=int((allw > 1 + 1e-9).sum()), max_ratio=float(allw.max()))
facts['C'] = fc
ax.axhline(100 * ALPHA, color=K, lw=0.6, ls=':')
ax.text(1.0, 100 * ALPHA + 0.05, ALPHA_TXT, fontsize=8, va='bottom', ha='left')
ax.set_xscale('log')
ax.set_xlim(0.8, 700)
ax.set_ylim(0, 3.0)
ax.set_xlabel('Clusters (k)')
ax.set_ylabel('False "within" error (%)')
lab(ax, 'C')

# one legend for the three panels
hs = [plt.Line2D([], [], color=LG, lw=1.0), plt.Line2D([], [], color=G, lw=0.7, marker='o', ms=3.2, mfc='white', mec=G, mew=0.8),
      plt.Line2D([], [], color=B, lw=1.1, marker='o', ms=3.2, mfc=B, mec=B, mew=0)]
hs += [plt.Line2D([], [], ls='none', marker=mk, ms=3.4, mfc=K, mec=K) for _, mk in MS]
hs += [plt.Line2D([], [], color=K, ls='-', lw=0.9), plt.Line2D([], [], color=K, ls='--', lw=0.9)]
names = ['D = 1 (no correction)', LAB_OLD, LAB_NEW] + [f'{m} isolates per cluster' for m, _ in MS] +         ['logit-normal clusters', 'beta-binomial clusters (B only)']
order = [0, 3, 6, 1, 4, 7, 2, 5]          # column-wise fill: rules, cluster sizes, models
fig.legend([hs[i] for i in order], [names[i] for i in order], loc='lower center', ncol=3, bbox_to_anchor=(0.5, 0.0),
           fontsize=8, handlelength=2.2, columnspacing=2.0, labelspacing=0.35)

# overall numbers for the caption: every row of the implemented rule, and the rows with D from the true rho
def _summary(df, note):
    r = np.maximum(df.err_within, df.err_above) / df.alpha
    return dict(rows=int(len(r)), base_variants=sorted(df.base_variant.unique().tolist()), grids=sorted(df.grid.unique().tolist()),
                above_alpha=int((r > 1 + 1e-9).sum()), max_ratio=float(r.max()), note=note)


R4all = R2[(R2.family == 'b') & (R2.parameter == CB)]
facts['implemented_all_rows'] = _summary(R4all, 'every row of the implemented rule in cluster_remedy2.csv.gz: D from the '
                                         'true rho and, for the NARMS structures at rho = 0.033, D from 0.031 (est031)')
facts['implemented_rows_D_from_true_rho'] = _summary(R4[R4.grid.isin(['equal', 'narms', 'equal_offgrid', 'narms_offrho'])],
                                                     'the subset with D from the true rho (base variant true), from which '
                                                     'the panels are drawn')
facts['implemented_rows_plotted'] = dict(A=int(r4A.m.isin([m for m, _ in MS]).sum()), B=int(len(r4N)),
                                         C=int(r4A.m.isin([m for m, _ in MS]).sum()),
                                         note='rows of the implemented rule drawn in each panel')
old = np.r_[np.maximum(E[E.variant == 'true'].ratio_within, E[E.variant == 'true'].ratio_above),
            np.maximum(N[N.variant == 'true'].ratio_within, N[N.variant == 'true'].ratio_above)]
facts['D_alone_all_grid_rows'] = dict(rows=int(len(old)), above_alpha=int((old > 1 + 1e-9).sum()), max_ratio=float(old.max()))

fig.canvas.draw()
TEXTS = [t for t in fig.findobj(matplotlib.text.Text) if t.get_visible() and t.get_text().strip()]
sizes = [t.get_fontsize() for t in TEXTS]
assert 8 <= min(sizes) and max(sizes) <= 12, (min(sizes), max(sizes))   # PLOS: 8 to 12 pt at print size
for t in TEXTS:   # every text black; the panel letters, and only they, bold
    assert matplotlib.colors.to_rgba(t.get_color()) == (0.0, 0.0, 0.0, 1.0), (t.get_text(), t.get_color())
    assert (t.get_fontweight() == 'bold') == (t.get_gid() == 'panel_letter'), (t.get_text(), t.get_fontweight())
assert sorted(t.get_text() for t in TEXTS if t.get_gid() == 'panel_letter') == ['A', 'B', 'C']
facts['texts'] = [t.get_text() for t in TEXTS]
px = save(fig, 'ClusterError')
# the size in pixels depends on the font rendering of the computer (Arial or Liberation Sans), so it is printed, not stored
facts['image'] = dict(dpi=450, font_pt_min=min(sizes), font_pt_max=max(sizes))
json.dump(facts, open(O + 'cluster_figure_facts.json', 'w', newline='\n', encoding='utf-8'), indent=1)      # LF on every platform
print('written', FIG + 'ClusterError.png', FIG + 'ClusterError.tif', FIG + 'ClusterError_preview.png',
      O + 'cluster_figure_facts.json', facts['image'], 'pixels', px)
