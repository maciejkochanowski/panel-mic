# Method

This is the counting rule of the article "Counts at the highest tested concentration show whether MIC90 lies within the dilution panel and whether more isolates or wider panels help" (Kochanowski M, Żmudzki J), as Panel-MIC implements it.

## The rule

For one drug and one group of n independent isolates, let U be the highest tested concentration of the dilution panel, A the number of readings definitely above U and M the number of readings that may lie on either side of U (unclear). Let θ be the proportion of the population with an MIC above U. The population percentile of order p (0.90 for MIC90, 0.95 for P95, 0.99 for P99) lies at or below U exactly when θ ≤ 1 − p.

Panel-MIC computes exact (Clopper-Pearson) limits for θ with α = 0.025 in each tail (two-sided 95%; `alpha=0.05` gives 90%):

- **within the panel** when the upper limit computed from A + M is at most 1 − p;
- **above the panel** when the lower limit computed from A exceeds 1 − p;
- **unresolved** otherwise.

Unclear readings therefore count against whichever conclusion is tested. Equivalently, the decisions follow from binomial tail probabilities: within when P(X ≤ A + M) ≤ α for X ~ Binomial(n, 1 − p), above when P(X ≥ A) < α. Panel-MIC evaluates these tails with directed (outward-rounded) arithmetic, and with exact rational arithmetic at numerical ties for n up to 10,000, so that rounding never decides a result.

## Minimum number of isolates

With A + M = 0 the upper limit is 1 − α^(1/n), so the percentile can be placed within the panel only if n ≥ ln α / ln p: 36 isolates for MIC90, 72 for P95 and 368 for P99 at two-sided 95% (29, 59 and 299 at 90%). Below this number no count on any panel places the percentile within it. An unresolved result is therefore of one of two types: **too few isolates** (n below the minimum; only more isolates can help) or **readings above U** (n reaches the minimum, but too many readings are above or unclear at U; more isolates, a wider panel or re-reading may help).

## The interval reported with a percentile within the panel

The rule is equivalent to asking where the distribution-free 95% confidence interval for the population percentile lies (Thompson 1936). The interval runs from the order statistic X(L) to X(H) of the readings, with L and H the 2.5% and 97.5% quantiles of Binomial(n, p) (H plus one). The percentile is within the panel exactly when X(H) ≤ U and above it exactly when X(L) > U. Panel-MIC reports the sample percentile, X(⌈np⌉), with this interval, for example `2 mg/L (95% interval 1 to 2 mg/L)`. A reading that may lie in several panel intervals takes its lowest position for X(L) and its highest for X(H); if it could change the sample percentile, no sample value is given.

## Report and next step

The reporting phrase and the next step are those of Table 4 of the article and of the calculator page. Their numbers come from the same exact thresholds:

- too few isolates: the fewest added isolates that can place the percentile within the panel, which is enough only if all of them read at or below U;
- unresolved with unclear readings, if resolving them can decide: how many of the M unclear readings may turn out above U while the percentile stays within the panel;
- readings above U: how many of the readings above or unclear at U must read at or below the highest concentration of a panel reaching higher, and the number of isolates from which a share of readings like the present one would place the percentile within the panel (or show that it lies above). The last is a planning figure: a new sample varies around the present share.

Numbers of isolates are searched up to 5,000, as on the page (up to 2n for larger groups).

Rows without a reading are left out of n. For a group with k such rows the report checks each decision again with the k isolates counted as unclear at U, (n + k, A, M + k), which is the least favourable case for both decisions. If the decision holds there, it holds whatever they read. If not, the report gives the smallest number c of the k that must read against the decision to change it, from the same thresholds: for a result within the panel, c = W(n + k) - (A + M) + 1 readings above U, where W(N) is the largest count above or unclear at U that places the percentile within the panel with N isolates; for a result above the panel, c = A + k - B(n + k) + 1 readings at or below U, where B(N) is the smallest count above U that places it above. An unclear reading counts against the decision in both cases. Every c is checked by recomputing the decision: it holds with c - 1 such readings and changes with c. The report adds the share of the n isolates read that read that way, (A + M)/n or (n - A)/n, as a guide to how likely the change is.

## Clustered isolates: the design effect

When isolates still cluster by farm, flock or region after each unit is counted once, a design effect D > 1 (`--design-effect D`, the `design_effect` parameter, or the field on the calculator page) corrects the rule. The percentile is within the panel when I(1 − p; (A + M)/D + 1, (n − A − M)/D) ≥ 1 − α, and above it when A > 0 and I(1 − p; A/D′, (n − A)/D′ + 1) < α with D′ = 1 + 1.2 (D − 1), where I is the regularized incomplete beta function. The within side thus uses n/D effective isolates and the above side n/D′, a larger design effect than D for every D > 1. The reason is the exact error of the rule under clustered sampling (S4 Appendix of the article): with D on both sides, the exact error exceeded α only for false "above" decisions, never for false "within" decisions, and with D′ = 1 + 1.2 (D − 1) the error of each decision is at most α in every clustered scenario evaluated (beta-binomial and logit-normal clusters). At D = 1 both conditions are the Clopper-Pearson limits of the rule, and D′ = D = 1, so the correction is continuous in D. Both conditions are monotone in the counts and in n, so the thresholds are still a largest A + M and a smallest A for each n, and the report and the next step are found from them as above. The accepted range of D is 1 to 100; D′ may exceed 100 (119.8 at D = 100). The numbers of isolates in the next step are isolates to test, not effective isolates. The interval reported with a percentile within the panel is found by applying the same thresholds at every concentration of the panel, which gives the distribution-free interval at D = 1. D is an estimate from the sampling design, for example 1 + (m − 1)ρ for clusters of m isolates with intra-cluster correlation ρ.

## Assumptions and scope

The decisions hold for independent isolates sampled from the population described, and for correct readings. Isolates from the same animal, flock or batch should be counted once; clustering by farm or region makes the decisions too confident unless a design effect is given. With a design effect the error of each decision stays at or below α in the clustered scenarios evaluated (S4 Appendix of the article); the correction does not model clustering that the design effect does not describe. Each group and percentile is tested separately, without correction for multiple testing. The rule does not model the MIC distribution and never extrapolates beyond the last well: where the data cannot decide, the result is unresolved. MIC percentiles do not establish ECOFFs, susceptibility categories or treatment choices.

## Verification

The test suite compares `certify` with a separate implementation of the Clopper-Pearson limits (SciPy beta quantiles) on both sides of both thresholds for every n from 1 to 1,000, at the three percentiles and both confidence levels; checks the thresholds stored in the calculator page against the package for n up to 1,000; checks on random panels that the interval and the decision agree as stated above; and checks the design-effect decisions against the corrected formula (SciPy beta quantiles at n/D for the within side and n/D′ for the above side, D′ = 1 + 1.2 (D − 1)), that the within threshold does not depend on the correction, that the thresholds are continuous at D = 1, and that the interval found from the thresholds equals the distribution-free interval at D = 1. The reproducibility package of the article (the folder `paper/` of the branch `paper`, doi:10.5281/zenodo.25421184) checks the rule exhaustively for every count with n up to 1,000, and `panel-mic analyse` against the article's counts and decisions for all 5,731 NARMS groups and 34 Spanish groups, including the MIC90 decisions of the robustness analysis at both design effects.
