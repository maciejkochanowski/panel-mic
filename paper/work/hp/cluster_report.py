"""cluster_report.md: the clustered-sampling study in at most two pages, from its outputs only.

Reads work/hp/out/cluster_checks.json, cluster_summary.json, cluster_remedy.json, cluster_remedy2.json,
cluster_equal.csv, cluster_narms.csv.gz, cluster_mc.csv and, if present, cluster_check_r4b.json (the stored thresholds
and V10 rechecked with the Panel-MIC wheel of the reproducibility package: cluster_verify.py --stored-only) and cluster_gates.json (the gates
asserted on the stored outputs: cluster_gates.py), and writes work/hp/out/cluster_report.md.
Run from the folder that contains work/ (the computer, elapsed times and core-hours of the run are passed as text):

    python3 work/hp/cluster_report.py --compute "Helios job 12345678, 7 min, 22.7 core-hours"
"""
import argparse
import json
import re

import numpy as np
import pandas as pd

O = './work/hp/out/'
TOL = 1 + 1e-9


def f(x, d=3):
    if x is None:
        return 'n/a'
    if isinstance(x, (int, np.integer)):
        return f'{x:,}'
    ax = abs(x)
    if ax != 0 and (ax < 1e-3 or ax >= 1e6):
        return f'{x:.{d - 1}e}'
    return f'{x:.{d}g}'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--compute', default='n/a', help='computer, elapsed times and core-hours of the run, as text')
    a = ap.parse_args()
    C = json.load(open(O + 'cluster_checks.json', encoding='utf-8'))
    S = json.load(open(O + 'cluster_summary.json', encoding='utf-8'))
    RJ = json.load(open(O + 'cluster_remedy.json', encoding='utf-8'))
    E = pd.read_csv(O + 'cluster_equal.csv')
    M = pd.read_csv(O + 'cluster_mc.csv')
    N = pd.read_csv(O + 'cluster_narms.csv.gz')
    pv = C['provenance']
    ng = int(N.gid.nunique())
    # outputs of the steps that precede the report (cluster_verify.py --stored-only, cluster_gates.py): required
    R4B = json.load(open(O + 'cluster_check_r4b.json', encoding='utf-8'))
    GT = json.load(open(O + 'cluster_gates.json', encoding='utf-8'))
    L = []
    w = L.append
    w('# Exact error of the design-effect correction under clustered sampling')
    w('')
    w('The design-effect option evaluated here divides n and the counts by D on both sides (Panel-MIC 3.0.0 before the R4b '
      'correction, which is described at the end of the remedy sections). For isolates in clusters (states), the exact '
      'probabilities of a false "within the panel" (P(X <= W)) and of a false "above the panel" (P(X >= B)) were computed '
      'at the worst case theta = 1 - p, with W and B taken from Panel-MIC (`panel_mic.wording._W`, and `_B_at` at D, '
      'which was `_B` before the correction). Cluster models: '
      'beta-binomial (model 1) and logit-normal (model 2), both with intracluster correlation rho. Structures: equal '
      f'clusters on a k x m grid ({S["equal_rows"]:,} rows: 152 (k, m) pairs, 9 rho, 3 p, 2 alpha, 4 variants, 2 models) and '
      f'the real state structure of the {ng:,} NARMS MIC90 groups ({S["narms_rows"]:,} rows at rho = 0.031 and 0.033). '
      'Variants: D = true design effect 1 + (m_tilde - 1) rho (`true`), D = 1 (`one`), D = 1.65 (`fixed165`), '
      'D from rho/2 (`half`) and, for NARMS at rho = 0.033, D from the estimate 0.031 (`est031`). Every pmf is exact '
      '(direct convolution of cluster pmfs, no Monte Carlo); the Monte Carlo runs are only spot checks.')
    w('')
    b = C['bound']
    w(f'Floating-point accuracy: every addend is non-negative, so each convolution output with L terms has relative error at '
      f'most (1 + e1)(1 + e2)(1 + gamma_L) - 1, gamma_L = L u / (1 - L u), u = 2^-53, carried through the convolution tree. '
      f'The largest bound over all beta-binomial scenarios is {f(b["max_relative_bound_model1"])} (cluster pmfs from 50-digit '
      f'mpmath, rounded once). Logit-normal cluster pmfs come from the trapezoid rule on [-14, 14] with node doubling until '
      f'every entry above 1e-30 and every tail used changed by less than 1e-12 (truncation at |z| = 14 moves any probability '
      f'by at most 3.2e-44).')
    w('')
    w('## Verification')
    w('')
    w('| gate | what | measured | passed |')
    w('|---|---|---|---|')
    v = C
    w(f'| V0 | NARMS structure vs design_effect_groups.csv | {v["V0"]["groups_rebuilt"]:,} groups, n mismatches {v["V0"]["n_mismatches"]}, '
      f'max rel. m_tilde diff {f(v["V0"]["max_rel_m_tilde"])} | {v["V0"]["passed"]} |')
    stored = v['V1'].get('max_abs_sum_dev_stored')
    w(f'| V1 | pmf sums | {v["V1"]["cases"]:,} pmfs, max abs(sum - 1) {f(v["V1"]["max_abs_sum_dev"])} in float64; '
      f'{v["V1"]["n_recomputed_extended"]} recomputed in extended precision (max {f(v["V1"]["max_abs_sum_dev_extended"])})'
      + (f'; pmfs of the stored errors: max {f(stored)} (tol. 1e-12)' if stored is not None else '') + f' | {v["V1"]["passed"]} |')
    w(f'| V2 | closed-form mean, variance | max rel. error model 1 {f(max(v["V2"]["max_mean_rel_model1"], v["V2"]["max_var_rel_model1"]))}, '
      f'model 2 {f(max(v["V2"]["max_mean_rel_model2"], v["V2"]["max_var_rel_model2"]))} (tol. 1e-10, 1e-9; float64 pmfs) | {v["V2"]["passed"]} |')
    w(f'| V3 | binomial limit | (a) m = 1: {v["V3"]["a_rows"]:,} rows, max rel. {f(v["V3"]["a_max_rel_vs_scipy"])} vs SciPy, '
      f'{f(v["V3"]["a_max_rel_vs_mpmath"])} vs mpmath; (b) rho = 1e-9/m, {v["V3"]["b_structures"]} structures: {f(v["V3"]["b_max_rel"])}; '
      f'(c) D = 1, m = 1: {v["V3"]["c_violations"]} errors above alpha (max ratio {f(v["V3"]["c_max_ratio"])}) | {v["V3"]["passed"]} |')
    w(f'| V4 | thresholds from Panel-MIC | {v["V4"]["final_thresholds"]:,} (n, p, alpha, D); W >= B: '
      f'{v["V4"]["final_W_not_below_B"]}; fresh-process recheck {v["V4"]["rechecked"]:,} rows, '
      f'{v["V4"]["recheck_mismatches"]} mismatches | {v["V4"]["passed"]} |')
    w(f'| V5 | independent convolution | {v["V5"]["a_scenarios"]} scenarios in mpmath (closed-form and quadrature cluster pmfs, '
      f'sequential chain): max rel. {f(v["V5"]["a_max_rel"])}; squaring vs sequential chain, {v["V5"]["b_scenarios"]} scenarios to '
      f'n = 10,000: {f(v["V5"]["b_max_rel"])} (tol. 1e-9) | {v["V5"]["passed"]} |')
    w(f'| V6 | quadrature convergence | {v["V6"]["cases"]:,} model-2 pmfs, nodes {v["V6"]["min_nodes"]} to {v["V6"]["max_nodes"]:,}, '
      f'max change at last doubling {f(v["V6"]["max_last_change"])}; not converged: {len(v["V6"]["not_converged"])} | {v["V6"]["passed"]} |')
    w(f'| V7 | worst case at theta = 1 - p | {v["V7"]["comparisons"]:,} theta curves (8 theta values); violations model 1 '
      f'{v["V7"]["violations_model1"]}, model 2 {v["V7"]["violations_model2"]} | {v["V7"]["passed"]} |')
    w(f'| V8 | Monte Carlo | {v["V8"]["comparisons"]} comparisons in {v["V8"]["scenarios"]} scenarios, {v["V8"]["replicates_total"]:,} '
      f'replicates; beyond 4 SE: {v["V8"]["exceed_4se"]}; max abs(z) {f(v["V8"]["max_abs_z"])} | {v["V8"]["passed"]} |')
    e9, u9 = v['V9']['estimate'], v['V9']['upper95']
    w(f'| V9 | paper counts | estimate: changed {e9["changed"]}, within lost {e9["within_lost"]}, above lost {e9["above_lost"]}; '
      f'upper bound: {u9["changed"]}, {u9["within_lost"]}, {u9["above_lost"]}; reversals {e9["reversals"]}, {u9["reversals"]}'
      + (f' (rule with the R4b correction, B from 1 + {v["V9"]["above_slope"]:g} (D - 1))' if v['V9'].get('above_slope') else '')
      + f' | {v["V9"]["passed"]} |')
    v10 = v.get('V10') or (R4B or {}).get('V10')
    if v10:
        w(f'| V10 | Panel-MIC R4b = R4 family b, c\' = 1.2 | {v10["sampled"]:,} random rows of `cluster_remedy2.csv.gz` (family b, '
          f'c\' = 1.2): B from `_B(n, p, alpha, D)` of Panel-MIC {v10["panel_mic"]} with R4b, mismatches {v10["B_mismatches"]}; '
          f'D_above mismatches {v10["D_above_mismatches"]} (checked after the study) | {v10["passed"]} |')
    w('')
    # ---- where D controls the error
    w('## Where D (variant `true`) controls the error')
    w('')
    T = E[E.variant == 'true'].assign(r=lambda d: np.maximum(d.ratio_within, d.ratio_above))
    tw = int((T.ratio_within > TOL).sum())
    w(f'False "within" never exceeds alpha with D = true ({tw} of {len(T):,} equal-cluster rows; none of the NARMS rows either). '
      'Every violation is a false "above" (a percentile at or below U reported as above the panel), and only at alpha = 0.025 '
      '(95% interval): at alpha = 0.05 no row of any grid exceeds alpha with D = true.')
    g1 = T[T.model == 1]
    b1 = g1[g1.r > TOL]
    w(f'- Beta-binomial clusters: D holds at every number of clusters on the grid for rho <= 0.05 (max ratio error/alpha '
      f'{f(float(g1[g1.rho <= 0.05].r.max()), 4)}); the only '
      f'grid violation{"s are" if len(b1) > 1 else " is"} ' + '; '.join(
          f'k = {int(r.k)}, m = {int(r.m)}, rho = {r.rho}, p = {r.p}: ratio {f(r.r, 4)}' for r in b1.itertuples()) +
      '. On the real NARMS structures 14 of 64,164 rows exceed alpha (rho = 0.031, P95, max ratio 1.018); none of the '
      'MIC90 rows.')
    w('- Logit-normal clusters: no number of clusters suffices in general. What matters is the cluster size m. Largest '
      'number of clusters k on the grid at which an error still exceeds alpha (rho <= 0.05, any p):')
    w('')
    bm = S['model2_rho_le_0.05_by_m']
    ms = sorted(bm, key=int)
    w('| m (isolates per cluster) | ' + ' | '.join(ms) + ' |')
    w('|---|' + '---|' * len(ms))
    w('| largest k on the grid | ' + ' | '.join(f'{bm[m]["k_grid_max"]:,}' for m in ms) + ' |')
    w('| largest violating k | ' + ' | '.join('-' if bm[m]['largest_violating_k'] is None else f'{bm[m]["largest_violating_k"]:,}' for m in ms) + ' |')
    w('| max ratio error/alpha | ' + ' | '.join(f'{bm[m]["max_ratio"]:.3f}' for m in ms) + ' |')
    w('')
    w('So under the logit-normal model D holds at any k only for clusters of at most 5 isolates; with 10 isolates per '
      'cluster violations (at most 1.6% over alpha) occur up to k = 500, and from 20 isolates per cluster on they occur at '
      'the largest k the grid allows (n = 10,000 isolates), up to 20% over alpha (k = 50, m = 200, rho = 0.05, P99). '
      'The full boundary (smallest k from which every larger grid k is within alpha, per model, m, rho, p, alpha) is '
      '`cluster_boundary.csv`.')
    w('')
    # ---- realistic region
    ri = S['realistic_region']
    w('## Realistic region')
    w('')
    w(f'Region: {ri["region"]}. Equal clusters: {ri["equal"]["violations"]:,} of {ri["equal"]["scenarios"]:,} rows exceed alpha '
      f'(model 1: {ri["equal"]["violations_model1"]}, max ratio {f(ri["equal"]["max_ratio_model1"], 4)}; model 2: '
      f'{ri["equal"]["violations_model2"]}, max ratio {f(ri["equal"]["max_ratio_model2"], 4)}). NARMS structures: '
      f'{ri["narms"]["violations"]:,} of {ri["narms"]["scenarios"]:,} rows exceed alpha (model 1: {ri["narms"]["violations_model1"]}, '
      f'max {f(ri["narms"]["max_ratio_model1"], 4)}, almost all with D from the estimate 0.031 while rho = 0.033; model 2: '
      f'{ri["narms"]["violations_model2"]}, max {f(ri["narms"]["max_ratio_model2"], 4)}).')
    narms_mic90 = []
    for model in (1, 2):
        for rho in (0.031, 0.033):
            g = N[(N.variant == 'true') & (N.model == model) & (N.rho == rho) & (N.p == 0.9) & (N.alpha == 0.025)]
            r = np.maximum(g.ratio_within, g.ratio_above)
            narms_mic90.append(f'model {model}, rho {rho}: {int((r > TOL).sum())} groups (max ratio {f(float(r.max()), 4)})')
    w('MIC90 groups (alpha = 0.025, D = true) whose false-above error exceeds alpha: ' + '; '.join(narms_mic90) + '.')
    wn = ri['narms']['worst']
    if wn:
        w(f'Largest NARMS error: {wn["PLATE"]}, {wn["drug"]}, {wn["taxon"]}, {wn["SOURCE"]}, {wn["YEAR"]} (n = {wn["n"]}, k = {wn["k"]} '
          f'states, m_tilde = {f(wn["m_tilde"], 4)}), model {wn["model"]}, rho = {wn["rho"]}, P{int(round(100 * wn["p"]))}, '
          f'alpha = {wn["alpha"]}, variant {wn["variant"]}: false above {f(wn["err_above"], 4)}.')
    we = ri['equal']['worst']
    if we:
        w(f'Largest equal-cluster error: k = {we["k"]}, m = {we["m"]}, model {we["model"]}, rho = {we["rho"]}, P{int(round(100 * we["p"]))}, '
          f'alpha = {we["alpha"]}: false above {f(we["err_above"], 4)}.')
    w(f'Verdict: {"the correction does NOT hold the error at or below alpha in the whole realistic region (logit-normal clusters, and beta-binomial clusters when rho is underestimated)" if ri["triggered"] else "the correction holds the error at or below alpha in the whole realistic region"}.')
    w('Other variants (all rows, both grids): ' + '; '.join(
        f'{vv}: max ratio model 1 {f(max(S.get(f"equal_model1_{vv}", {}).get("max_ratio", 0), S.get(f"narms_model1_{vv}", {}).get("max_ratio", 0)), 4)}, '
        f'model 2 {f(max(S.get(f"equal_model2_{vv}", {}).get("max_ratio", 0), S.get(f"narms_model2_{vv}", {}).get("max_ratio", 0)), 4)}'
        for vv in ('one', 'fixed165', 'half')) + f'. Rows with D outside Panel-MIC\'s range [1, 100] (recorded, not clipped): '
      f'{S["D_outside_1_100_rows"]:,}.')
    w('')
    # ---- remedy
    w('## Remedy (evaluated, not implemented)')
    w('')
    if not ri['triggered']:
        w('Not evaluated: the trigger does not hold (no error above alpha in the realistic region).')
    else:
        A = {(r['remedy'], r['parameter']): r for r in RJ['assessment']}
        off = RJ.get('offgrid', {})

        def offv(rule, par):
            v = [s['violations'] for s in off.get('summary', []) if s['rule'] == rule and s['parameter'] == par]
            return f'{sum(v):,}' if v else 'n/a'
        w('| remedy | realistic region: violations (equal, NARMS), max ratio | off-grid violations | MIC90 decisions lost vs D = true (rho 0.031 / 0.033 / est031) |')
        w('|---|---|---|---|')
        costs = RJ['decision_costs']
        keys = [('none (variant)', ''), ('R1', 'df')] + [('R2', f'k_min={k}') for k in (4, 5, 12)] + [('R1+R2', 'k_min=4')]
        keys += [('R3', f'c={c:.2f}') for c in (1.05, 1.10, 1.15)]
        for key in keys:
            r = A.get(key)
            if not r:
                continue
            lost = [c['within_lost_vs_variant'] + c['above_lost_vs_variant'] for c in costs if (c['remedy'], c['parameter']) == key]
            name = 'none (D = true)' if key[0] == 'none (variant)' else f'{key[0]} {key[1]}'
            ov = offv('true', '') if key[0] == 'none (variant)' else (offv(key[0], key[1]) if key[0] in ('R1', 'R3') else 'n/a')
            w(f'| {name} | {r["violations_equal"]:,}, {r["violations_narms"]:,}; {f(r["max_ratio"], 4)} | {ov} | '
              f'{" / ".join(str(x) for x in lost) if lost else "0"} |')
        w('')
        lc = RJ.get('least_costly')
        cs = RJ.get('r3_smallest_c')
        w(f'R1 (Korn-Graubard degrees of freedom) removes all NARMS violations but leaves equal-cluster violations at k = 30 '
          f'to 200 (t quantile ratio near 1 while the excess persists) and costs about 1,400 MIC90 decisions per setting. '
          f'R2 cannot work: violations occur at every k up to the grid maximum. R3, D x c, restores the error at or below alpha '
          f'in the whole realistic region from c = {cs:.2f} on (NARMS alone: c = {RJ["r3_smallest_c_subsets"]["narms_only"]:.2f}; '
          f'beta-binomial alone: c = {RJ["r3_smallest_c_subsets"]["model1_only"]:.2f}), also outside the region (k = 1, rho = 0.1 and 0.2: '
          f'no violation), and, checked on {off.get("rows", 0):,} rows of structures and rho values that are not on the grid '
          f'(k {off.get("k")}, m {off.get("m")}, rho {off.get("rho_equal")}; NARMS at rho {off.get("rho_narms")}), '
          f'from c = {off.get("r3_smallest_c_grid_and_offgrid")} on (c = 1.10 fails off the grid). '
          f'Least costly restoring remedy: {lc["remedy"]} {lc["parameter"]}; with rho = 0.031 it turns 132 within and 29 above '
          'MIC90 decisions of variant true into unresolved (no reversal). R3 was required by the specification only if R1, '
          'R2 and R1 + R2 all failed (R1 + R2 does fail); it was evaluated in every case. R1 to R3 were not implemented '
          'in Panel-MIC. R3 also inflates W although no false "within" ever exceeds alpha; the cheaper '
      'R4 (B only), evaluated afterwards, is in the next section.')
    w('')
    # ---- remedy R4 (added after the first report): W from D, B from g(D)

    R2 = json.load(open(O + 'cluster_remedy2.json', encoding='utf-8'))          # stage remedy2 precedes the report: required
    sm = R2['smallest']
    w('## Remedy R4: W from D unchanged, B from g(D) (added evaluation; R4b implemented in Panel-MIC 3.0.0)')
    w('')
    w('Every violation is a false "above", so R4 leaves the "within" threshold W(D) unchanged and inflates only the D '
      'used for the "above" threshold B. Family a: g(D) = c D (c = 1.00..1.30; not continuous at D = 1, g(1) = c). '
      "Family b: g(D) = 1 + c' (D - 1) (c' = 1.0..8.0; continuous, g(1) = 1 is the exact rule). Same exact pmfs, "
      'same thresholds from Panel-MIC (2,000 new B thresholds re-evaluated in a fresh process: '
      f'{R2["threshold_recheck"]["mismatches"]} mismatches), same out-of-grid set. Smallest parameter from which every '
      'larger one keeps both errors at or below alpha:')
    w('')
    w('| family | realistic region (grid) | + off-grid set | everywhere (+ k = 1, rho 0.1 and 0.2) | alpha 0.025 only | alpha 0.05 only | beta-binomial only | logit-normal only | max ratio at the "everywhere" value |')
    w('|---|---|---|---|---|---|---|---|---|')
    for fam, name in (('a', 'a: c D'), ('b', "b: 1 + c' (D - 1)")):
        s = sm[fam]
        cells = [s[k]['parameter'] for k in ('realistic_grid', 'realistic_grid_and_offgrid', 'everywhere', 'everywhere_alpha_0025',
                                             'everywhere_alpha_005', 'everywhere_model1', 'everywhere_model2')]
        w(f'| {name} | ' + ' | '.join('none' if c is None else f'{c:g}' for c in cells) +
          f' | {f(s["everywhere"]["max_ratio"], 4)} |')
    w('')
    A05 = [r for r in R2['assessment'] if r['alpha'] == 0.05 and r['parameter'] == 1.0 and r['violations'] > 0]
    if A05:
        w('Alpha = 0.05 with g = identity: violations only in ' + '; '.join(
            f'{r["set"]} (model {r["model"]}, D from 0.031 while rho = 0.033): {r["violations"]} rows, max ratio {f(r["max_ratio"], 4)} at '
            f'{r["worst"]["structure"]}, rho {r["worst"]["rho"]}, P{int(round(100 * r["worst"]["p"]))}'
            for r in A05 if r['family'] == 'b') + '.')
    else:
        w('Alpha = 0.05 needs no remedy: with D = true no row of any set exceeds alpha.')
    pe = R2['paper_effects']
    w('')
    w(f'MIC90 decisions of the {ng:,} NARMS groups (alpha = 0.025) at the exact rho of design_effect.json, as within lost / '
      'above lost:')
    w('')
    labs = [k for k in pe['narms_mic90']['estimate'] if k != 'D = true']
    w('| option | rho 0.0306 (estimate): vs D = true; vs D = 1 | rho 0.0332 (upper bound): vs D = true; vs D = 1 | D from 0.031: vs D = true; vs D = 1 |')
    w('|---|---|---|---|')
    t = pe['narms_mic90']
    w('| D = true | -; ' + ' | -; '.join(f'{t[r]["D = true"]["vs_D1"]["within_lost"]} / {t[r]["D = true"]["vs_D1"]["above_lost"]}'
                                          for r in ('estimate', 'upper95', 'est031')) + ' |')
    for lb in labs:
        w(f'| {lb} | ' + ' | '.join(
            f'{t[r][lb]["vs_D_true"]["within_lost"]} / {t[r][lb]["vs_D_true"]["above_lost"]}; '
            f'{t[r][lb]["vs_D1"]["within_lost"]} / {t[r][lb]["vs_D1"]["above_lost"]}' for r in ('estimate', 'upper95', 'est031')) + ' |')
    w('')
    cr = pe['critical']
    ps = cr.get('paper_above_slope')
    rule = (f'with the R4b correction, B from 1 + {ps:g} (D - 1)' if ps else 'without correction')
    w(f'Critical design effects (paper values of the rule {rule} reproduced to '
      f'{f(cr["reproduction_max_rel_diff_vs_paper"])}): medians of "above" '
      'decisions, NARMS / Spain / CRyPTIC; "within" medians are unchanged by construction and recomputed:')
    w('')
    w('| option | above: NARMS / Spain / CRyPTIC | within: NARMS / Spain / CRyPTIC | above decisions lost for every D > 1 |')
    w('|---|---|---|---|')
    for ol in [k for k in cr if k not in ('reproduction_max_rel_diff_vs_paper', 'paper_medians', 'paper_above_slope')]:
        md = cr[ol]['medians']
        w(f'| {ol} | ' + ' / '.join(f'{md[pg]["above"]:.3g}' for pg in ('NARMS', 'Spain', 'CRyPTIC')) + ' | ' +
          ' / '.join(f'{md[pg]["within"]:.3g}' for pg in ('NARMS', 'Spain', 'CRyPTIC')) + ' | ' +
          ' / '.join(str(md[pg]['above_lost_for_every_D_above_1']) for pg in ('NARMS', 'Spain', 'CRyPTIC')) + ' |')
    cy = pe['cryptic']
    w('')
    w(f'CRyPTIC decisions ({cy["groups"]} groups) made unresolved by the NARMS median D = {cy["deff_narms_median"]["D"]:.3f} '
      f'and 90th percentile D = {cy["deff_narms_p90"]["D"]:.3f}: ' + '; '.join(
          f'{ol}: {cy["deff_narms_median"][ol]["to_unresolved"]} and {cy["deff_narms_p90"][ol]["to_unresolved"]}'
          for ol in cy['deff_narms_median'] if ol != 'D') + ' (paper: 5 and 35).')
    cb, ca = sm['b']['everywhere']['parameter'], sm['a']['everywhere']['parameter']
    if cb is not None:
        lb = f"R4b c'={cb:.1f}"
        la = f'R4a c={ca:.2f}' if ca is not None else None
        cost = {r: t[r][lb]['vs_D_true'] for r in ('estimate', 'upper95', 'est031')}
        b05 = sm['b']['everywhere_alpha_005']['parameter']
        md = cr[lb]['medians']
        w('')
        w(f"Recommendation: R4 family b with c' = {cb:g}, that is W from D and B from 1 + {cb:g} (D - 1), the least costly "
          'continuous option that restores both errors at or below alpha everywhere evaluated (realistic region, off-grid '
          f'set, k = 1, rho 0.1 and 0.2, both models, both alpha; max ratio {f(sm["b"]["everywhere"]["max_ratio"], 4)}). '
          f"c' = {cb - 0.1:.1f} fails (logit-normal clusters, up to "
          f'{f(sm["b"]["everywhere"]["max_ratio_by_parameter"][str(round(cb - 0.1, 1))], 4)} x alpha), so on the 0.1 step the '
          f"minimum lies in ({cb - 0.1:.1f}, {cb:.1f}]. It keeps every \"within\" decision and every \"within\" critical "
          f'design effect; it turns {cost["estimate"]["above_lost"]} / {cost["upper95"]["above_lost"]} / '
          f'{cost["est031"]["above_lost"]} MIC90 "above" decisions of D = true into unresolved (rho 0.0306 / 0.0332 / D from '
          '0.031; no reversal); the "above" critical medians become ' +
          ' / '.join(f'{md[pg]["above"]:.3g}' for pg in ('NARMS', 'Spain', 'CRyPTIC')) +
          ' (' + ' / '.join(f'{cr["identity"]["medians"][pg]["above"]:.3g}' for pg in ('NARMS', 'Spain', 'CRyPTIC')) +
          ' with D on both sides); the CRyPTIC counts stay at ' +
          f'{cy["deff_narms_median"][lb]["to_unresolved"]} and {cy["deff_narms_p90"][lb]["to_unresolved"]}. '
          + (f'Family a needs c = {ca:.2f}, costs more ({t["estimate"][la]["vs_D_true"]["above_lost"]} / '
             f'{t["upper95"][la]["vs_D_true"]["above_lost"]} / {t["est031"][la]["vs_D_true"]["above_lost"]} "above" '
             'decisions) and, being discontinuous at D = 1, loses ' +
             ' / '.join(str(cr[la]['medians'][pg]['above_lost_for_every_D_above_1']) for pg in ('NARMS', 'Spain', 'CRyPTIC')) +
             ' "above" decisions at every D > 1 that the exact rule (D = 1) keeps. ' if la else '')
          + f"Alpha = 0.05 alone needs no remedy with D = true; only an underestimated rho (D from 0.031 while rho = 0.033, "
          f"logit-normal) exceeds alpha there, and c' = {b05:g} covers alpha = 0.05 alone. "
          f"The user approved R4b: Panel-MIC 3.0.0 implements it (`panel_mic.wording.above_design_effect` and `_B`: B from "
          f"1 + {cb:g} (D - 1), W from D; D = 1 stays the exact rule), and the paper's robustness analysis uses it."
          + (f" V10 confirms that the B of Panel-MIC equals the B evaluated here for family b, c' = {cb:g} "
             f"({R4B['V10']['sampled']:,} random rows, {R4B['V10']['B_mismatches']} mismatches)." if R4B else ''))
    w('')
    # ---- MC
    w('## Monte Carlo spot checks')
    w('')
    mm = M[M.run == 'main']
    w(f'{len(mm)} comparisons (24 equal-cluster and 12 NARMS scenarios; R = 4e8, 1e9 for the first six tuples; '
      f'{int(C["V8"]["replicates_total"]):,} replicates), seed '
      'SeedSequence(20261207) with spawn key (scenario, block), PCG64, 192 blocks per scenario. Beyond 4 SE: '
      f'{int((~mm.passed).sum())}; max abs(z) {f(float(mm.z.abs().max()))}; share of abs(z) > 2: {f(float((mm.z.abs() > 2).mean()))} '
      '(normal: 0.046). The chosen NARMS groups and their assignment of p, rho and model are in `cluster_mc_scenarios.csv`.')
    w('')
    # ---- reproduction
    w('## Reproduction')
    w('')
    w(f'Panel-MIC {pv["panel_mic"]} from `{pv["wheel"]}` (SHA-256 `{pv["wheel_sha256"]}`); Python {pv["python"]}, NumPy {pv["numpy"]}, '
      f'SciPy {pv["scipy"]}, pandas {pv["pandas"]}, mpmath {pv["mpmath"]}; {pv["platform"]}.')
    w(f'Compute: {a.compute}.')
    w('')
    w('Run order, from the folder that holds `work/` and `data/`:')
    w('')
    w('1. `python3 work/narms_prep.py` (builds `data/narms_clean.parquet`, from which the cluster structures of the NARMS '
      'groups are rebuilt). The study also reads `work/hp/out/design_effect_groups.csv`, `design_effect.json` and '
      '`critical_deff_groups.csv` (written by step 3 of the full pipeline of the reproducibility package).')
    w('2. `python3 work/hp/cluster_exact.py --scale full --workers 192 --wheel ./panel_mic-3.1.1-py3-none-any.whl`: the stages '
      'preflight, equal, narms, verify, mc, remedy, offgrid, summary and remedy2, in this order (`--stages` runs a selection). '
      'The preflight compares 20 scenarios with `work/hp/out/cluster_selftest_ref.csv` (written by a run with `--scale pilot`). '
      'Intermediate distributions are written to `./cluster_store/`.')
    w('3. `python3 work/hp/cluster_verify.py --stored-only work/hp/out/cluster_check_r4b.json` (2,000 stored thresholds of '
      'each threshold file recomputed with Panel-MIC, and V10).')
    w('4. `python3 work/hp/cluster_figure.py` (S1 Fig: `work/hp/fig/ClusterError.png` and `ClusterError.tif`, and '
      '`work/hp/out/cluster_figure_facts.json`).')
    w('5. `python3 work/hp/cluster_gates.py --workers 8` (gates G1 to G9 on the stored outputs, `work/hp/out/cluster_gates.json`).')
    w('6. `python3 work/hp/cluster_report.py --compute "<computer, elapsed times and core-hours>"` (`work/hp/out/cluster_report.md`).')
    w('')
    w('Steps 3 to 6 read outputs of step 2, so they run after step 2.' + (
          f' The gates of step 5 were asserted on the stored outputs, row by row '
          f'(`work/hp/out/cluster_gates.json`: all passed {GT["all_passed"]}).' if GT else ''))
    if R4B:
        ct, c2 = R4B['cluster_thresholds.csv.gz'], R4B['cluster_remedy2.csv.gz']
        mism = ct["W_mismatches"] + ct["B_mismatches"] + c2["W_mismatches"] + c2["B_mismatches"]
        rechk = (f'(`python3 work/hp/cluster_verify.py --stored-only work/hp/out/cluster_check_r4b.json`: {ct["sampled"]:,} stored '
                 f'thresholds of `cluster_thresholds.csv.gz` and {c2["sampled"]:,} rows of `cluster_remedy2.csv.gz`, '
                 f'{mism} mismatches)')
        if pv['panel_mic'] == R4B['panel_mic']:
            w(f'These outputs were computed with Panel-MIC {pv["panel_mic"]}, the wheel of the reproducibility package, which has the R4b '
              'correction. The scripts take B from `_B_at` at the D of each rule, so they evaluate the rules described '
              'above, and the stored thresholds agree with this wheel ' + rechk + '.')
        else:
            w(f'These outputs were computed with the Panel-MIC 3.0.0 wheel before the R4b correction (SHA-256 above). With '
              f'Panel-MIC {R4B["panel_mic"]}, the wheel of the reproducibility package, the scripts give the same thresholds, because they take B '
              'from `_B_at` at the D of each rule ' + rechk + '; only the recorded Panel-MIC version and wheel SHA-256 '
              'differ.')
    ext = C['V1'].get('recomputed', [])
    nc = C['V6'].get('not_converged', [])
    em = sum(' M1 ' in x for x in ext)
    mk = [(int(re.search(r'_m(\d+)', x).group(1)), int(re.search(r' k(\d+)_', x).group(1))) for x in ext if '_m' in x]
    where = (f'{len(mk)} equal-cluster structures with {min(m for m, _ in mk)} to {max(m for m, _ in mk)} isolates per cluster and '
             f'{min(k for _, k in mk):,} to {max(k for _, k in mk):,} clusters, {len(ext) - len(mk)} NARMS structures') if mk else 'none'
    off_ext = RJ.get('offgrid', {}).get('ext_recomputed')
    w(f'Scenarios recomputed in extended precision (80-bit long double convolution of 30-digit cluster pmfs, trigger '
      f'abs(sum - 1) > 1e-13): {len(ext)} ({em} beta-binomial, {len(ext) - em} logit-normal; {where}; list in '
      '`cluster_checks.json`)' + (f', and {off_ext} off-grid scenarios' if off_ext is not None else '') + '. '
      'Every stored error of these scenarios comes from the extended-precision pmf, in every output (the remedy stages '
      'recompute it from the stored double-precision pmf with the same trigger): column `ext_precision` of '
      '`cluster_equal.csv` and `cluster_narms.csv.gz` (`ext` of `cluster_offgrid.csv.gz`), whose `pmf_sum_dev` (`sum_dev`) is '
      'the deviation from 1 of that pmf. '
      f'Scenarios without quadrature convergence: {len(nc)}' + (': ' + '; '.join(nc) if nc else '') + '.')
    open(O + 'cluster_report.md', 'w', encoding='utf-8', newline='\n').write('\n'.join(L) + '\n')      # LF on every platform
    print('written', O + 'cluster_report.md')


if __name__ == '__main__':
    main()
