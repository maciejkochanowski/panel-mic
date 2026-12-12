# Exact error of the design-effect correction under clustered sampling

The design-effect option evaluated here divides n and the counts by D on both sides (Panel-MIC 3.0.0 before the R4b correction, which is described at the end of the remedy sections). For isolates in clusters (states), the exact probabilities of a false "within the panel" (P(X <= W)) and of a false "above the panel" (P(X >= B)) were computed at the worst case theta = 1 - p, with W and B taken from Panel-MIC (`panel_mic.wording._W`, and `_B_at` at D, which was `_B` before the correction). Cluster models: beta-binomial (model 1) and logit-normal (model 2), both with intracluster correlation rho. Structures: equal clusters on a k x m grid (65,664 rows: 152 (k, m) pairs, 9 rho, 3 p, 2 alpha, 4 variants, 2 models) and the real state structure of the 5,347 NARMS MIC90 groups (577,476 rows at rho = 0.031 and 0.033). Variants: D = true design effect 1 + (m_tilde - 1) rho (`true`), D = 1 (`one`), D = 1.65 (`fixed165`), D from rho/2 (`half`) and, for NARMS at rho = 0.033, D from the estimate 0.031 (`est031`). Every pmf is exact (direct convolution of cluster pmfs, no Monte Carlo); the Monte Carlo runs are only spot checks.

Floating-point accuracy: every addend is non-negative, so each convolution output with L terms has relative error at most (1 + e1)(1 + e2)(1 + gamma_L) - 1, gamma_L = L u / (1 - L u), u = 2^-53, carried through the convolution tree. The largest bound over all beta-binomial scenarios is 8.84e-12 (cluster pmfs from 50-digit mpmath, rounded once). Logit-normal cluster pmfs come from the trapezoid rule on [-14, 14] with node doubling until every entry above 1e-30 and every tail used changed by less than 1e-12 (truncation at |z| = 14 moves any probability by at most 3.2e-44).

## Verification

| gate | what | measured | passed |
|---|---|---|---|
| V0 | NARMS structure vs design_effect_groups.csv | 5,347 groups, n mismatches 0, max rel. m_tilde diff 0 | True |
| V1 | pmf sums | 72,372 pmfs, max abs(sum - 1) 2.20e-12 in float64; 323 recomputed in extended precision (max 2.76e-16); pmfs of the stored errors: max 9.99e-14 (tol. 1e-12) | True |
| V2 | closed-form mean, variance | max rel. error model 1 4.02e-13, model 2 2.20e-12 (tol. 1e-10, 1e-9; float64 pmfs) | True |
| V3 | binomial limit | (a) m = 1: 5,184 rows, max rel. 1.08e-13 vs SciPy, 1.05e-13 vs mpmath; (b) rho = 1e-9/m, 30 structures: 3.89e-09; (c) D = 1, m = 1: 0 errors above alpha (max ratio 0.993) | True |
| V4 | thresholds from Panel-MIC | 580,566 (n, p, alpha, D); W >= B: 0; fresh-process recheck 2,000 rows, 0 mismatches | True |
| V5 | independent convolution | 40 scenarios in mpmath (closed-form and quadrature cluster pmfs, sequential chain): max rel. 3.35e-14; squaring vs sequential chain, 20 scenarios to n = 10,000: 1.61e-13 (tol. 1e-9) | True |
| V6 | quadrature convergence | 36,186 model-2 pmfs, nodes 1024 to 16,384, max change at last doubling 9.98e-13; not converged: 0 | True |
| V7 | worst case at theta = 1 - p | 6,336 theta curves (8 theta values); violations model 1 0, model 2 0 | True |
| V8 | Monte Carlo | 600 comparisons in 36 scenarios, 21,600,000,000 replicates; beyond 4 SE: 0; max abs(z) 3.15 | True |
| V9 | paper counts | estimate: changed 473, within lost 387, above lost 86; upper bound: 507, 407, 100; reversals 0, 0 (rule with the R4b correction, B from 1 + 1.2 (D - 1)) | True |
| V10 | Panel-MIC R4b = R4 family b, c' = 1.2 | 5,000 random rows of `cluster_remedy2.csv.gz` (family b, c' = 1.2): B from `_B(n, p, alpha, D)` of Panel-MIC 3.1.0 with R4b, mismatches 0; D_above mismatches 0 (checked after the study) | True |

## Where D (variant `true`) controls the error

False "within" never exceeds alpha with D = true (0 of 16,416 equal-cluster rows; none of the NARMS rows either). Every violation is a false "above" (a percentile at or below U reported as above the panel), and only at alpha = 0.025 (95% interval): at alpha = 0.05 no row of any grid exceeds alpha with D = true.
- Beta-binomial clusters: D holds at every number of clusters on the grid for rho <= 0.05 (max ratio error/alpha 0.9988); the only grid violation is k = 6, m = 3, rho = 0.1, p = 0.99: ratio 1.003. On the real NARMS structures 14 of 64,164 rows exceed alpha (rho = 0.031, P95, max ratio 1.018); none of the MIC90 rows.
- Logit-normal clusters: no number of clusters suffices in general. What matters is the cluster size m. Largest number of clusters k on the grid at which an error still exceeds alpha (rho <= 0.05, any p):

| m (isolates per cluster) | 1 | 2 | 3 | 5 | 10 | 20 | 50 | 100 | 200 | 500 | 1000 | 2000 | 5000 | 10000 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| largest k on the grid | 10,000 | 5,000 | 2,000 | 2,000 | 1,000 | 500 | 200 | 100 | 50 | 20 | 10 | 5 | 2 | 1 |
| largest violating k | - | - | - | - | 500 | 500 | 200 | 100 | 50 | 20 | 10 | 5 | 2 | 1 |
| max ratio error/alpha | 0.993 | 0.999 | 0.999 | 0.998 | 1.016 | 1.067 | 1.115 | 1.154 | 1.201 | 1.173 | 1.151 | 1.139 | 1.128 | 1.123 |

So under the logit-normal model D holds at any k only for clusters of at most 5 isolates; with 10 isolates per cluster violations (at most 1.6% over alpha) occur up to k = 500, and from 20 isolates per cluster on they occur at the largest k the grid allows (n = 10,000 isolates), up to 20% over alpha (k = 50, m = 200, rho = 0.05, P99). The full boundary (smallest k from which every larger grid k is within alpha, per model, m, rho, p, alpha) is `cluster_boundary.csv`.

## Realistic region

Region: (i) every NARMS structure at rho 0.031 and 0.033 with variants true and est031; (ii) equal clusters with k >= 2 and rho <= 0.05 with variant true; both models. Equal clusters: 551 of 11,928 rows exceed alpha (model 1: 0, max ratio 0.9988; model 2: 551, max ratio 1.201). NARMS structures: 9,051 of 192,492 rows exceed alpha (model 1: 1563, max 1.102, almost all with D from the estimate 0.031 while rho = 0.033; model 2: 7488, max 1.186).
MIC90 groups (alpha = 0.025, D = true) whose false-above error exceeds alpha: model 1, rho 0.031: 0 groups (max ratio 0.9848); model 1, rho 0.033: 0 groups (max ratio 0.9925); model 2, rho 0.031: 663 groups (max ratio 1.065); model 2, rho 0.033: 946 groups (max ratio 1.086).
Largest NARMS error: CMV2AGNF, AMC, E. coli, Retail Ground Turkey, 2011 (n = 368, k = 4 states, m_tilde = 94.73), model 2, rho = 0.033, P95, alpha = 0.025, variant est031: false above 0.02964.
Largest equal-cluster error: k = 50, m = 200, model 2, rho = 0.05, P99, alpha = 0.025: false above 0.03004.
Verdict: the correction does NOT hold the error at or below alpha in the whole realistic region (logit-normal clusters, and beta-binomial clusters when rho is underestimated).
Other variants (all rows, both grids): one: max ratio model 1 35.41, model 2 33.72; fixed165: max ratio model 1 35.3, model 2 33.42; half: max ratio model 1 3, model 2 3.085. Rows with D outside Panel-MIC's range [1, 100] (recorded, not clipped): 1,080.

## Remedy (evaluated, not implemented)

| remedy | realistic region: violations (equal, NARMS), max ratio | off-grid violations | MIC90 decisions lost vs D = true (rho 0.031 / 0.033 / est031) |
|---|---|---|---|
| none (D = true) | 551, 9,051; 1.201 | 5,684 | 0 |
| R1 df | 15, 0; 1.114 | 7 | 1406 / 1462 / 1406 |
| R2 k_min=4 | 429, 7,348; 1.201 | n/a | 426 / 418 / 426 |
| R2 k_min=5 | 372, 1,623; 1.201 | n/a | 1872 / 1857 / 1872 |
| R2 k_min=12 | 148, 745; 1.201 | n/a | 2555 / 2539 / 2555 |
| R1+R2 k_min=4 | 15, 0; 1.114 | n/a | 1501 / 1554 / 1501 |
| R3 c=1.05 | 137, 1,505; 1.111 | 169 | 46 / 60 / 46 |
| R3 c=1.10 | 7, 0; 1.027 | 5 | 94 / 102 / 94 |
| R3 c=1.15 | 0, 0; 0.9588 | 0 | 161 / 178 / 161 |

R1 (Korn-Graubard degrees of freedom) removes all NARMS violations but leaves equal-cluster violations at k = 30 to 200 (t quantile ratio near 1 while the excess persists) and costs about 1,400 MIC90 decisions per setting. R2 cannot work: violations occur at every k up to the grid maximum. R3, D x c, restores the error at or below alpha in the whole realistic region from c = 1.15 on (NARMS alone: c = 1.10; beta-binomial alone: c = 1.05), also outside the region (k = 1, rho = 0.1 and 0.2: no violation), and, checked on 2,337,696 rows of structures and rho values that are not on the grid (k [2, 3, 7, 12, 25, 40, 70, 150, 300, 700, 1500], m [4, 7, 15, 30, 75, 150, 300, 700, 1500, 3000], rho [0.015, 0.025, 0.04, 0.045]; NARMS at rho [0.02, 0.04, 0.05]), from c = 1.15 on (c = 1.10 fails off the grid). Least costly restoring remedy: R3 c=1.15; with rho = 0.031 it turns 132 within and 29 above MIC90 decisions of variant true into unresolved (no reversal). R3 was required by the specification only if R1, R2 and R1 + R2 all failed (R1 + R2 does fail); it was evaluated in every case. R1 to R3 were not implemented in Panel-MIC. R3 also inflates W although no false "within" ever exceeds alpha; the cheaper R4 (B only), evaluated afterwards, is in the next section.

## Remedy R4: W from D unchanged, B from g(D) (added evaluation; R4b implemented in Panel-MIC 3.0.0)

Every violation is a false "above", so R4 leaves the "within" threshold W(D) unchanged and inflates only the D used for the "above" threshold B. Family a: g(D) = c D (c = 1.00..1.30; not continuous at D = 1, g(1) = c). Family b: g(D) = 1 + c' (D - 1) (c' = 1.0..8.0; continuous, g(1) = 1 is the exact rule). Same exact pmfs, same thresholds from Panel-MIC (2,000 new B thresholds re-evaluated in a fresh process: 0 mismatches), same out-of-grid set. Smallest parameter from which every larger one keeps both errors at or below alpha:

| family | realistic region (grid) | + off-grid set | everywhere (+ k = 1, rho 0.1 and 0.2) | alpha 0.025 only | alpha 0.05 only | beta-binomial only | logit-normal only | max ratio at the "everywhere" value |
|---|---|---|---|---|---|---|---|---|
| a: c D | 1.13 | 1.13 | 1.13 | 1.13 | 1.01 | 1.04 | 1.13 | 0.9987 |
| b: 1 + c' (D - 1) | 1.2 | 1.2 | 1.2 | 1.2 | 1.1 | 1.1 | 1.2 | 0.9988 |

Alpha = 0.05 with g = identity: violations only in realistic_narms (model 2, D from 0.031 while rho = 0.033): 77 rows, max ratio 1.015 at g36, rho 0.033, P90.

MIC90 decisions of the 5,347 NARMS groups (alpha = 0.025) at the exact rho of design_effect.json, as within lost / above lost:

| option | rho 0.0306 (estimate): vs D = true; vs D = 1 | rho 0.0332 (upper bound): vs D = true; vs D = 1 | D from 0.031: vs D = true; vs D = 1 |
|---|---|---|---|
| D = true | -; 387 / 77 | -; 407 / 80 | -; 393 / 77 |
| R3 c=1.15 (W and B) | 136 / 27; 523 / 104 | 159 / 30; 566 / 110 | 132 / 29; 525 / 106 |
| R4a c=1.13 | 0 / 26; 387 / 103 | 0 / 27; 407 / 107 | 0 / 27; 393 / 104 |
| R4b c'=1.2 | 0 / 9; 387 / 86 | 0 / 20; 407 / 100 | 0 / 11; 393 / 88 |

Critical design effects (paper values of the rule with the R4b correction, B from 1 + 1.2 (D - 1) reproduced to 3.55e-15): medians of "above" decisions, NARMS / Spain / CRyPTIC; "within" medians are unchanged by construction and recomputed:

| option | above: NARMS / Spain / CRyPTIC | within: NARMS / Spain / CRyPTIC | above decisions lost for every D > 1 |
|---|---|---|---|
| identity | 11.4 / 15.9 / 29.8 | 4.35 / 4.86 / 12.9 | 0 / 0 / 0 |
| R4a c=1.13 | 10.1 / 14.1 / 26.4 | 4.35 / 4.86 / 12.9 | 13 / 0 / 1 |
| R4b c'=1.2 | 9.67 / 13.4 / 25 | 4.35 / 4.86 / 12.9 | 0 / 0 / 0 |

CRyPTIC decisions (208 groups) made unresolved by the NARMS median D = 1.651 and 90th percentile D = 3.691: identity: 5 and 35; R3 c=1.15 (W and B): 13 and 37; R4a c=1.13: 5 and 35; R4b c'=1.2: 5 and 35 (paper: 5 and 35).

Recommendation: R4 family b with c' = 1.2, that is W from D and B from 1 + 1.2 (D - 1), the least costly continuous option that restores both errors at or below alpha everywhere evaluated (realistic region, off-grid set, k = 1, rho 0.1 and 0.2, both models, both alpha; max ratio 0.9988). c' = 1.1 fails (logit-normal clusters, up to 1.051 x alpha), so on the 0.1 step the minimum lies in (1.1, 1.2]. It keeps every "within" decision and every "within" critical design effect; it turns 9 / 20 / 11 MIC90 "above" decisions of D = true into unresolved (rho 0.0306 / 0.0332 / D from 0.031; no reversal); the "above" critical medians become 9.67 / 13.4 / 25 (11.4 / 15.9 / 29.8 with D on both sides); the CRyPTIC counts stay at 5 and 35. Family a needs c = 1.13, costs more (26 / 27 / 27 "above" decisions) and, being discontinuous at D = 1, loses 13 / 0 / 1 "above" decisions at every D > 1 that the exact rule (D = 1) keeps. Alpha = 0.05 alone needs no remedy with D = true; only an underestimated rho (D from 0.031 while rho = 0.033, logit-normal) exceeds alpha there, and c' = 1.1 covers alpha = 0.05 alone. The user approved R4b: Panel-MIC 3.0.0 implements it (`panel_mic.wording.above_design_effect` and `_B`: B from 1 + 1.2 (D - 1), W from D; D = 1 stays the exact rule), and the paper's robustness analysis uses it. V10 confirms that the B of Panel-MIC equals the B evaluated here for family b, c' = 1.2 (5,000 random rows, 0 mismatches).

## Monte Carlo spot checks

600 comparisons (24 equal-cluster and 12 NARMS scenarios; R = 4e8, 1e9 for the first six tuples; 21,600,000,000 replicates), seed SeedSequence(20261207) with spawn key (scenario, block), PCG64, 192 blocks per scenario. Beyond 4 SE: 0; max abs(z) 3.15; share of abs(z) > 2: 0.02 (normal: 0.046). The chosen NARMS groups and their assignment of p, rho and model are in `cluster_mc_scenarios.csv`.

## Reproduction

Panel-MIC 3.0.0 from `panel_mic-3.0.0-py3-none-any.whl` (SHA-256 `789d00e4d5bb3e2ea72cdbb1f9ce59f129891094ee4b2dc0435dbc4f831914b6`); Python 3.13.15, NumPy 2.5.5, SciPy 1.18.1, pandas 3.1.2, mpmath 1.4.1; Linux-5.14.0-687.58.1.cyfp2.el9.x86_64-x86_64-with-glibc2.34.
Helios: jobs 27486261 (all stages; 7 min 06 s, 22.72 core-hours), 27486813 (stages equal to summary rerun with the stricter extended-precision trigger after V3(a) reached 1.006e-12 against its 1e-12 tolerance; 3 min 43 s, 11.89 core-hours), 27487062 (summary stage after a fix of the boundary summary; 26 s, 1.39 core-hours), 27487555 (remedy2 stage, R4; 1 min 52 s, 5.97 core-hours), 27492442 (stages equal, narms, verify, remedy, offgrid, summary and remedy2 rerun so that every stored error and pmf deviation of the scenarios recomputed in extended precision comes from the extended-precision pmf; 5 min 00 s, 16.00 core-hours), 27492625 (stages narms, verify, remedy, offgrid, summary and remedy2 rerun with a fixed row order, fixed gzip headers and a fixed rule for naming one scenario among equal maxima, so that the outputs do not depend on the order in which parallel tasks finish; 4 min 34 s, 14.61 core-hours), 27492775 (stages verify, summary and remedy2 rerun with the article's corrected inputs design_effect.json, design_effect_groups.csv and critical_deff_groups.csv; 2 min 15 s, 7.20 core-hours) and 27495026 (stages verify and summary rerun so that gate V4 reads only the thresholds of the stages that precede it; 58 s, 3.09 core-hours); total 82.87 core-hours for this study, 192 cores billed per job.

Run order, from the folder that holds `work/` and `data/`:

1. `python3 work/narms_prep.py` (builds `data/narms_clean.parquet`, from which the cluster structures of the NARMS groups are rebuilt). The study also reads `work/hp/out/design_effect_groups.csv`, `design_effect.json` and `critical_deff_groups.csv` (written by step 3 of the full pipeline of S2 File).
2. `python3 work/hp/cluster_exact.py --scale full --workers 192 --wheel ./panel_mic-3.1.0-py3-none-any.whl`: the stages preflight, equal, narms, verify, mc, remedy, offgrid, summary and remedy2, in this order (`--stages` runs a selection). The preflight compares 20 scenarios with `work/hp/out/cluster_selftest_ref.csv` (written by a run with `--scale pilot`). Intermediate distributions are written to `./cluster_store/`.
3. `python3 work/hp/cluster_verify.py --stored-only work/hp/out/cluster_check_r4b.json` (2,000 stored thresholds of each threshold file recomputed with Panel-MIC, and V10).
4. `python3 work/hp/cluster_figure.py` (S1 Fig: `work/hp/fig/ClusterError.png` and `ClusterError.tif`, and `work/hp/out/cluster_figure_facts.json`).
5. `python3 work/hp/cluster_report.py --helios "<jobs, elapsed times and core-hours>"` (`work/hp/out/cluster_report.md`).

Steps 3 to 5 read outputs of step 2, so they run after step 2. Laptop runner for the Helios jobs: `helios/cluster/run_cluster_helios.ps1`. The gates of the study were also asserted on the stored outputs, row by row (`python3 work/hp/cluster_gates.py`, `work/hp/out/cluster_gates.json`: all passed True).
These outputs were computed with the Panel-MIC 3.0.0 wheel before the R4b correction (SHA-256 above). With Panel-MIC 3.1.0, the wheel of S2 File, the scripts give the same thresholds, because they take B from `_B_at` at the D of each rule (`python3 work/hp/cluster_verify.py --stored-only work/hp/out/cluster_check_r4b.json`: 2,000 stored thresholds of `cluster_thresholds.csv.gz` and 2,000 rows of `cluster_remedy2.csv.gz`, 0 mismatches); only the recorded Panel-MIC version and wheel SHA-256 differ.
Scenarios recomputed in extended precision (80-bit long double convolution of 30-digit cluster pmfs, trigger abs(sum - 1) > 1e-13): 323 (63 beta-binomial, 260 logit-normal; 323 equal-cluster structures with 1 to 20 isolates per cluster and 500 to 10,000 clusters, 0 NARMS structures; list in `cluster_checks.json`), and 26 off-grid scenarios. Every stored error of these scenarios comes from the extended-precision pmf, in every output (the remedy stages recompute it from the stored double-precision pmf with the same trigger): column `ext_precision` of `cluster_equal.csv` and `cluster_narms.csv.gz` (`ext` of `cluster_offgrid.csv.gz`), whose `pmf_sum_dev` (`sum_dev`) is the deviation from 1 of that pmf. Scenarios without quadrature convergence: 0.
