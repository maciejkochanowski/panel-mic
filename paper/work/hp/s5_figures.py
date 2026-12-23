"""Figures A to C of docs/fixed_concentration.md, drawn from the outputs of s5_biology.py and s5_applications.py in work/hp/out.

A: biological patterns at the ECOFF (S. Infantis in chicken, serovar profiles, E. coli gentamicin by host,
Campylobacter erythromycin by species). B: NARMS series whose MIC90 decision at c changed between years.
C: decisions at the ECOFF for MIC90 and P99 in NARMS, Spain and EFSA 2018 (a), and the probability that n isolates give
a decision (b).

    python3 work/hp/s5_figures.py

draw(out_dir) returns the three figures without saving them (for layout checks); run as a script it saves them as PNG
files in work/hp/fig/.
"""
import os
import sys

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import scienceplots  # noqa: F401,E402
from matplotlib.patches import Rectangle  # noqa: E402
from matplotlib.ticker import FixedLocator, NullLocator  # noqa: E402

STYLE = {
    'font.family': 'sans-serif', 'font.sans-serif': ['Arial', 'Liberation Sans'],
    'mathtext.fontset': 'custom', 'mathtext.rm': 'sans', 'mathtext.it': 'sans:italic', 'mathtext.bf': 'sans:bold',
    'font.size': 8, 'axes.labelsize': 8.5, 'xtick.labelsize': 8, 'ytick.labelsize': 8, 'legend.fontsize': 8,
    'axes.linewidth': 0.6, 'xtick.major.width': 0.6, 'ytick.major.width': 0.6, 'xtick.minor.width': 0.5,
    'ytick.minor.width': 0.5, 'lines.linewidth': 1.0, 'hatch.linewidth': 0.5, 'savefig.bbox': 'standard',
    'savefig.dpi': 600, 'legend.frameon': False, 'axes.unicode_minus': True,
}
K, DARK, BLUE = '#000000', '#4d4d4d', '#2f4b7c'
F_WITHIN, F_ABOVE = '#c5cdda', '#e5e5e5'
HATCH = '//////'
DRUG = dict(AMC='amoxicillin-clavulanate', AMI='amikacin', AMP='ampicillin', ATM='aztreonam', AXO='ceftriaxone',
            AZI='azithromycin', CAZ='ceftazidime', CHL='chloramphenicol', CIP='ciprofloxacin', CLI='clindamycin',
            COL='colistin', COT='trimethoprim-sulfamethoxazole', CTX='cefotaxime', DAP='daptomycin',
            DOX='doxycycline', ERY='erythromycin', FEP='cefepime', FFN='florfenicol', FIS='sulfisoxazole',
            FOX='cefoxitin', GEN='gentamicin', IMI='imipenem', KAN='kanamycin', LIN='lincomycin', LZD='linezolid',
            MER='meropenem', NAL='nalidixic acid', NIT='nitrofurantoin', PEN='penicillin', PTZ='piperacillin-tazobactam',
            QDA='quinupristin-dalfopristin', SMX='sulfamethoxazole', STR='streptomycin', TEL='telithromycin',
            TET='tetracycline', TGC='tigecycline', TIO='ceftiofur', TYL='tylosin', VAN='vancomycin', AVL='avilamycin',
            BAC='bacitracin', FLA='flavomycin', SAL='salinomycin', CEP='cephalothin', CEQ='cefquinome',
            CCV='ceftazidime-clavulanate', CTC='cefotaxime-clavulanate')
SOURCE = {'Retail Chickens': 'chicken', 'Retail Ground Turkey': 'ground turkey', 'Retail Ground Beef': 'ground beef',
          'Retail Pork Chops': 'pork chops', 'Retail Veal': 'veal'}


def it(s):
    return r'$\mathit{' + s.replace(' ', r'\ ') + '}$'


def fmt_c(c):
    return f'{c:g}'


def fig_timeline(TL, CH):
    """Rows: series with a confirmed change of the MIC90 decision; cells: decision in each year."""
    c90 = CH[(CH.percentile == 'mic90') & CH.confirmed]
    keys = c90[['drug', 'taxon', 'source']].drop_duplicates()
    rows = TL.merge(keys, on=['drug', 'taxon', 'source'])
    order = (rows[['taxon', 'drug', 'source']].drop_duplicates()
             .sort_values(['taxon', 'drug', 'source']).itertuples(index=False))
    order = list(order)
    years = list(range(int(TL.year.min()), int(TL.year.max()) + 1))
    nr = len(order)
    rh = 0.165
    H = 0.55 + nr * rh + 0.75
    fig = plt.figure(figsize=(7.2, H))
    left, right = 2.30, 0.85
    ax = fig.add_axes([left / 7.2, 0.62 / H, (7.2 - left - right) / 7.2, nr * rh / H])
    for i, (tax, drug, src) in enumerate(order):
        s = rows[(rows.taxon == tax) & (rows.drug == drug) & (rows.source == src)].set_index('year')
        y = nr - 1 - i
        for j, yr in enumerate(years):
            if yr not in s.index:
                continue
            d = s.loc[yr, 'mic90']
            fc = F_WITHIN if d == 'within' else F_ABOVE if d == 'above' else 'white'
            ax.add_patch(Rectangle((j - 0.45, y - 0.40), 0.90, 0.80, fc=fc, ec=DARK if d.startswith('unres') else 'none',
                                   lw=0.4))
        for ch in c90[(c90.taxon == tax) & (c90.drug == drug) & (c90.source == src)].itertuples():
            j = years.index(int(ch.year))
            ax.plot([j - 0.5, j - 0.5], [y - 0.48, y + 0.48], color=K, lw=1.1, solid_capstyle='butt',
                    ls=(0, (1.6, 1.0)) if bool(ch.plate_change) else '-')
        ax.text(-0.9, y, it(tax) + ', ' + DRUG.get(drug, drug) + ', ' + SOURCE.get(src, src), ha='right', va='center',
                fontsize=8)
        ax.text(len(years) - 0.2, y, 'c = ' + fmt_c(s.c.iloc[0]), ha='left', va='center', fontsize=8)
    ax.set_xlim(-0.6, len(years) - 0.4)
    ax.set_ylim(-0.6, nr - 0.4)
    ax.set_yticks([])
    ax.set_xticks(range(len(years)))
    ax.set_xticklabels([str(y) if (y - years[0]) % 2 == 0 else '' for y in years])
    ax.xaxis.set_minor_locator(NullLocator())
    ax.tick_params(axis='x', which='both', top=False, length=2)
    for sp in ('top', 'right', 'left'):
        ax.spines[sp].set_visible(False)
    ax.set_xlabel('Year')
    lg = fig.add_axes([0.30 / 7.2, (0.62 + nr * rh + 0.12) / H, 6.8 / 7.2, 0.22 / H])
    lg.set_axis_off()
    lg.set_xlim(0, 6.8)
    lg.set_ylim(0, 0.22)
    x = 0.0
    for fc, ec, s in ((F_WITHIN, 'none', 'MIC90 at or below c'), ('white', DARK, 'unresolved'), (F_ABOVE, 'none', 'above c')):
        lg.add_patch(Rectangle((x, 0.04), 0.16, 0.14, fc=fc, ec=ec, lw=0.4))
        t = lg.text(x + 0.22, 0.11, s, va='center', fontsize=8)
        x += 0.30 + 0.062 * len(s)
    lg.plot([x + 0.08, x + 0.08], [0.02, 0.20], color=K, lw=1.1)
    lg.text(x + 0.18, 0.11, 'change', va='center', fontsize=8)
    x += 0.18 + 0.062 * 6 + 0.20
    lg.plot([x + 0.08, x + 0.08], [0.02, 0.20], color=K, lw=1.1, ls=(0, (1.6, 1.0)))
    lg.text(x + 0.18, 0.11, 'change with a new plate design', va='center', fontsize=8)
    return fig


HOSTS = {'Retail Chickens': 'Chicken', 'Retail Ground Turkey': 'Turkey', 'Retail Ground Beef': 'Beef',
         'Retail Pork Chops': 'Pork'}
CATS_CELL = [('within', F_WITHIN, 'none', None, 'at or below the ECOFF'),
             ('above', F_ABOVE, 'none', None, 'above the ECOFF'),
             ('unresolved: too few isolates', 'white', DARK, None, 'unresolved: too few isolates'),
             ('unresolved: readings above U', 'white', DARK, '////', 'unresolved: readings above c')]


def _cell(ax, x, y, rec):
    """One decision: shaded by its outcome, with the % of isolates above the ECOFF, or A/n where too few."""
    fc, ec, hatch = next((f, e, h) for d, f, e, h, _ in CATS_CELL if d == rec['decision'])
    ax.add_patch(Rectangle((x - 0.44, y - 0.40), 0.88, 0.80, fc=fc, ec=ec, lw=0.4, hatch=hatch))
    few = rec['decision'] == 'unresolved: too few isolates'
    txt = f"{int(rec['A'])}/{int(rec['n'])}" if few else f"{100 * rec['A'] / rec['n']:.0f}"
    kw = dict(bbox=dict(fc='white', ec='none', pad=0.15)) if hatch else {}
    ax.text(x, y, txt, ha='center', va='center', fontsize=7, color=DARK if few else K, **kw)


def _grid(ax, nrow, ncol, xlabels):
    ax.set_xlim(-0.5, ncol - 0.5)
    ax.set_ylim(-0.5, nrow - 0.5)
    ax.set_yticks([])
    ax.set_xticks(range(ncol))
    ax.set_xticklabels(xlabels, fontsize=7)
    ax.xaxis.set_minor_locator(NullLocator())
    ax.tick_params(axis='x', which='both', length=0, top=False, pad=1.5)
    for sp in ax.spines.values():
        sp.set_visible(False)


def fig_biology(A_, B_, C_, D_):
    """Decisions at the ECOFF split by year and serovar (a), serovar and drug (b), host and year (c), species and year
    (d). Each cell is one decision of the top-well rule."""
    W, H, rh = 7.2, 3.80, 0.17
    fig = plt.figure(figsize=(W, H))
    ax_ = lambda x, y, w, h: fig.add_axes([x / W, y / H, w / W, h / H])   # noqa: E731
    even = lambda ys: [str(y) if y % 2 == 0 else '' for y in ys]           # noqa: E731

    def title(x, y, letter, text):
        fig.text(x / W, y / H, letter, fontsize=8, weight='bold', ha='left', va='bottom')
        fig.text((x + 0.14) / W, y / H, text, fontsize=8, ha='left', va='bottom')

    # a. S. Infantis in retail chicken, ciprofloxacin
    years = list(range(2002, 2020))
    cy, cb = 0.175, 0.235                                                  # column widths: years (a, c), drugs (b)
    rows = ['All serovars', 'Infantis', 'Other serovars']
    ax = ax_(1.00, 2.70, len(years) * cy, 3 * rh)
    for i, r in enumerate(rows):
        y = len(rows) - 1 - i
        for rec in A_[A_.row == r].to_dict('records'):
            _cell(ax, years.index(rec['year']), y, rec)
        ax.text(-0.75, y, r, ha='right', va='center', fontsize=8)
    _grid(ax, len(rows), len(years), even(years))
    title(0.10, 3.29, 'a', 'Infantis carried the rise: ' + it('Salmonella') + ', chicken, ciprofloxacin, MIC90')

    # c. E. coli, gentamicin, by retail source
    ax = ax_(1.00, 1.55, len(years) * cy, 4 * rh)
    for i, (src, lab) in enumerate(HOSTS.items()):
        y = len(HOSTS) - 1 - i
        for rec in C_[C_.source == src].to_dict('records'):
            _cell(ax, years.index(rec['year']), y, rec)
        ax.text(-0.75, y, lab, ha='right', va='center', fontsize=8)
    _grid(ax, len(HOSTS), len(years), even(years))
    title(0.10, 2.31, 'c', 'Poultry above, beef and pork within: ' + it('E. coli') + ', gentamicin, MIC90')

    # b. serovar profiles, 2016 to 2019
    drugs = [d for d in ('AMP', 'MER', 'GEN', 'TET', 'CHL', 'NAL', 'CIP') if d in set(B_.drug)]
    assert len(drugs) == B_.drug.nunique()
    tally = B_.groupby('serovar').agg(above=('decision', lambda s: (s == 'above').sum()), n=('n', 'max'))
    order = tally.sort_values(['above', 'n'], ascending=[False, False]).index.tolist()
    ax = ax_(7.15 - len(drugs) * cb, 1.55, len(drugs) * cb, len(order) * rh)
    for i, sv in enumerate(order):
        y = len(order) - 1 - i
        for rec in B_[B_.serovar == sv].to_dict('records'):
            _cell(ax, drugs.index(rec['drug']), y, rec)
        ax.text(-0.75, y, f"{sv} ({int(tally.loc[sv, 'n'])})", ha='right', va='center', fontsize=8)
    _grid(ax, len(order), len(drugs), drugs)
    title(4.25, 3.29, 'b', 'Serovar profiles, 2016–2019, MIC90')

    # d. Campylobacter, erythromycin, P95
    yd = list(range(2004, 2025))
    rows_d = [('NARMS', 'C. jejuni'), ('NARMS', 'C. coli'), ('Spain', 'C. jejuni'), ('Spain', 'C. coli')]
    ax = ax_(1.20, 0.30, 5.80, 4 * rh)
    for i, (prog, sp) in enumerate(rows_d):
        y = len(rows_d) - 1 - i
        for rec in D_[(D_.programme == prog) & (D_.species == sp)].to_dict('records'):
            _cell(ax, yd.index(rec['year']), y, rec)
        ax.text(-0.6, y, prog + ', ' + it(sp), ha='right', va='center', fontsize=8)
    _grid(ax, len(rows_d), len(yd), even(yd))
    jw =int((D_[D_.species == 'C. jejuni'].decision == 'within').sum())
    ca = int((D_[D_.species == 'C. coli'].decision == 'above').sum())
    assert jw == int((D_.species == 'C. jejuni').sum()), 'title says C. jejuni within in every round'
    title(0.10, 1.06, 'd', it('C. jejuni') + ' within in every round, ' + it('C. coli') + f' above in {ca} of '
          f"{int((D_.species == 'C. coli').sum())}: erythromycin, P95")

    # legend
    lg = ax_(0.10, 3.56, 7.0, 0.18)
    lg.set_axis_off()
    lg.set_xlim(0, 7.0)
    lg.set_ylim(0, 0.18)
    x, rend = 0.0, fig.canvas.get_renderer()
    for _, fc, ec, hatch, lab in CATS_CELL:                               # entries spaced by their measured width
        lg.add_patch(Rectangle((x, 0.03), 0.16, 0.12, fc=fc, ec=ec, lw=0.4, hatch=hatch))
        t = lg.text(x + 0.22, 0.09, lab, va='center', fontsize=8)
        x += 0.22 + t.get_window_extent(rend).width / fig.dpi + 0.25
    assert x - 0.25 <= 7.0, 'legend wider than the figure'
    return fig


def fig_ecoff(EC, EF, fig=None):
    """Shares of groups by decision at the ECOFF, MIC90 and P99."""
    EC = EC.copy()
    EC['org'] = EC.taxon.map({'Salmonella': 'Salmonella', 'E. coli': 'E. coli', 'C. jejuni': 'Campylobacter',
                              'C. coli': 'Campylobacter', 'E. faecalis': 'enterococci', 'E. faecium': 'enterococci'})
    EF = EF.assign(programme='EFSA 2018', org=EF.organism)
    rows = [('NARMS', 'Salmonella'), ('NARMS', 'E. coli'), ('NARMS', 'Campylobacter'), ('NARMS', 'enterococci'),
            ('Spain', 'Campylobacter'), ('EFSA 2018', 'Salmonella'), ('EFSA 2018', 'E. coli'),
            ('EFSA 2018', 'C. jejuni'), ('EFSA 2018', 'C. coli')]
    data = pd.concat([EC[['programme', 'org', 'mic90', 'p99']], EF[['programme', 'org', 'mic90', 'p99']]])
    CATS = [('within', F_WITHIN, None, 'at or below the ECOFF'), ('unresolved: too few isolates', 'white', None,
            'unresolved: too few isolates'), ('unresolved: readings above U', 'white', HATCH, 'unresolved: readings above c'),
            ('above', F_ABOVE, None, 'above the ECOFF')]
    H = 3.35
    fig = plt.figure(figsize=(7.2, H)) if fig is None else fig
    axs = fig.subplots(1, 2, sharey=True)
    fig.subplots_adjust(left=0.275, right=0.985, top=0.80, bottom=0.17, wspace=0.06)
    for ax, col, title in zip(axs, ('mic90', 'p99'), ('MIC90', 'P99')):
        for i, (prog, org) in enumerate(rows):
            d = data[(data.programme == prog) & (data.org == org)][col]
            y = len(rows) - 1 - i
            x0 = 0.0
            for cat, fc, hatch, _ in CATS:
                share = 100 * (d == cat).mean() if len(d) else 0
                if share > 0:
                    ax.add_patch(Rectangle((x0, y - 0.36), share, 0.72, fc=fc, ec=K, lw=0.4, hatch=hatch))
                x0 += share
            if col == 'mic90':
                ax.text(-2, y, f'{prog}, ' + (it(org) if org in ('Salmonella', 'E. coli', 'C. jejuni', 'C. coli') else org)
                        + f' ({len(d):,})', ha='right', va='center', fontsize=8)
        ax.set_xlim(0, 100)
        ax.set_ylim(-0.6, len(rows) - 0.4)
        ax.set_yticks([])
        ax.set_xticks([0, 25, 50, 75, 100])
        ax.xaxis.set_minor_locator(FixedLocator(range(0, 101, 5)))
        ax.tick_params(axis='x', which='both', top=False)
        for sp in ('top', 'right', 'left'):
            ax.spines[sp].set_visible(False)
        ax.set_xlabel('Groups (%)')
        ax.set_title(title, loc='left', fontsize=8.5, pad=3)
    handles = [Rectangle((0, 0), 1, 1, fc=fc, ec=K, lw=0.4, hatch=h) for _, fc, h, _ in CATS]
    fig.legend(handles, [s for *_, s in CATS], loc='upper left', bbox_to_anchor=(0.035, 0.985), ncol=4, fontsize=8,
               handlelength=1.3, columnspacing=1.2, handletextpad=0.5)
    return fig


def fig_planning(PL, fig=None):
    """Smallest probability of a decision over samples of n or more isolates, for three percentiles and true shares
    above c of 0.2 to 2 times 1 - p (the minimum over larger n removes the saw-tooth of integer thresholds)."""
    fig = plt.figure(figsize=(7.2, 2.95)) if fig is None else fig
    axs = fig.subplots(1, 3, sharey=True)
    fig.subplots_adjust(left=0.085, right=0.985, top=0.78, bottom=0.16, wspace=0.08)
    nmin = {0.90: 36, 0.95: 72, 0.99: 368}
    STY = {0.2: (BLUE, '-'), 0.5: (BLUE, (0, (5, 2))), 0.8: (BLUE, (0, (1, 1.5))), 1.2: (K, (0, (5, 1.5, 1, 1.5))),
           2.0: (K, '-')}
    for ax, p, title in zip(axs, (0.90, 0.95, 0.99), ('MIC90', 'P95', 'P99')):
        d = PL[PL.p == p]
        for f, (col, ls) in STY.items():
            g = d[d.factor == f].sort_values('n')
            env = np.minimum.accumulate(g.prob_decision.to_numpy()[::-1])[::-1]
            ax.plot(g.n, env, color=col, ls=ls, lw=1.0, label=f'{f:g}')
        ax.axvline(170, color=DARK, lw=0.6, ls=(0, (1, 1.5)))
        ax.axvline(nmin[p], color=DARK, lw=0.6)
        left_first = nmin[p] < 170                      # the label of the smaller n goes left of its line
        ax.text(nmin[p] * (0.94 if left_first else 1.06), 1.045, str(nmin[p]), ha='right' if left_first else 'left',
                va='bottom', fontsize=8)
        ax.text(170 * (1.06 if left_first else 0.94), 1.045, '170', ha='left' if left_first else 'right', va='bottom',
                fontsize=8)
        ax.set_xscale('log')
        ax.set_xlim(17.5, 1000)
        ax.set_ylim(0, 1.0)
        ax.set_yticks([0, 0.2, 0.4, 0.6, 0.8, 1.0])
        ax.set_yticklabels(['0', '0.2', '0.4', '0.6', '0.8', '1'])
        ax.tick_params(axis='x', pad=4)
        ax.set_xticks([20, 50, 100, 200, 500, 1000])
        ax.set_xticklabels(['20', '50', '100', '200', '500', '1k'])
        ax.xaxis.set_minor_locator(NullLocator())
        ax.tick_params(axis='both', which='both', top=False, right=False)
        ax.set_xlabel('Isolates (n)')
        ax.text(0.0, 1.13, title, transform=ax.transAxes, ha='left', va='bottom', fontsize=8.5)
    axs[0].set_ylabel('Probability of a decision')
    h, lab = axs[0].get_legend_handles_labels()
    fig.legend(h, ['0.2', '0.5', '0.8', '1.2', '2'], loc='upper left', bbox_to_anchor=(0.30, 1.0), ncol=5,
               fontsize=8, handlelength=2.6, columnspacing=1.2, title=None)
    fig.text(0.085, 0.965, 'True share above c, times 1 − p:', ha='left', va='center', fontsize=8)
    return fig


def fig_practice(EC, EF, PL):
    """Decisions at the ECOFF (a) above the planning curves (b), in one figure."""
    fig = plt.figure(figsize=(7.2, 3.35 + 2.95))
    top, bottom = fig.subfigures(2, 1, height_ratios=[3.35, 2.95])
    fig_ecoff(EC, EF, fig=top)
    fig_planning(PL, fig=bottom)
    for sf in (top, bottom):
        sf.text(0.004, 0.985, 'a' if sf is top else 'b', fontsize=8, weight='bold', ha='left', va='top')
    return fig


def draw(out):
    rd = lambda f: pd.read_csv(os.path.join(out, f))                       # noqa: E731
    plt.style.use(['science', 'no-latex'])
    plt.rcParams.update(STYLE)
    return {'S5_FigA_biology': fig_biology(rd('s5_bio_a_infantis.csv'), rd('s5_bio_b_serovars.csv'),
                                           rd('s5_bio_c_hosts.csv'), rd('s5_bio_d_species.csv')),
            'S5_FigB_timelines': fig_timeline(rd('s5_narms_timeline.csv'), rd('s5_narms_changes.csv')),
            'S5_FigC_practice': fig_practice(rd('s5_ecoff_groups.csv'), rd('s5_efsa_groups.csv'),
                                             rd('s5_planning.csv'))}


if __name__ == '__main__':
    FIG = 'work/hp/fig'
    os.makedirs(FIG, exist_ok=True)
    for name, fig in draw('work/hp/out').items():
        fig.savefig(os.path.join(FIG, name + '.png'), dpi=600, metadata={'Software': None})
        plt.close(fig)
    print('figures written to', FIG)
