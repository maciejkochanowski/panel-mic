# Exact error of the design-effect correction under clustered sampling

This document holds the full study behind sections 6 and 7 of S1 Appendix of the article. The scripts are described in the README, section "Clustered-sampling study". `work/hp/cluster_appendix.py` computes the numbers quoted here from the outputs of the study.

![Exact error under clustered sampling](cluster_error.png)

Exact error of the decisions within and above the panel for MIC90 at the worst case θ = 0.10, with α = 0.025 and ρ = 0.031, the grid value nearest to the NARMS estimate. W and B are the largest A + M for a decision within the panel and the smallest A for a decision above it. Light grey: no correction. Grey, open symbols: W and B from D. Blue: the implemented rule, W from D and B from 1 + 1.2 (D − 1). (A) False decision above the panel by the number of clusters, logit-normal clusters of 20, 100 and 500 isolates. With D on both sides it reached 2.61% and 2.67% with 100 and 500 isolates per cluster, with the implemented rule at most 2.06%. (B) Share of the 5,731 NARMS groups whose larger error exceeds a given multiple of α, logit-normal (solid) and beta-binomial clusters (dashed). Above α lie 72.2% and 71.6% of groups without a correction, 12.1% and none with D on both sides, and none with the implemented rule. (C) False decision within the panel, at most 2.30%.

## 1. The intra-state correlation

Isolates of a NARMS group come from states that differ in resistance, so the count of readings above the top of the panel varies more than a binomial count would [1]. The outcome per isolate here is a reading above or unclear at the highest tested concentration, the same event the rule counts. Within a group the isolates were clustered by state, and the Pearson statistic of the state counts has approximately the expectation (k − 1)(1 + (n₀ − 1)ρ) for k states and n₀ = (n − Σ nᵢ²/n)/(k − 1), which gives the pooled moment estimator ρ = Σ(X² − df) / Σ df (n₀ − 1) over groups. A group carries information only when it has at least two states and both outcomes occur, which holds for 2,926 of the 5,731 groups, drawn from 22 states with a median of 4 states per group. The estimate is ρ = 0.0296, and 2,000 bootstrap resamples of whole groups put the upper endpoint of a two-sided 95% interval at 0.0321. Both values are used below, the second as a check that the conclusions do not rest on the point estimate.

## 2. The correlation by taxon and by drug class

The correlation is not the same everywhere, which matters because one pooled value is applied to every group. Across the 7 taxa it runs from 0.0112 in E. coli to 0.1285 in E. hirae. Grouping the 35 drugs into classes, which is the one assignment made by hand in this document and is listed in full in the output of the script, gives 11 classes with at least 50 informative groups, and there the correlation runs from 0.0092 for the phenicols to 0.0612 for the nitrofurans. A single pooled value therefore corrects too little where the correlation is high and too much where it is low. Recomputing every MIC90 decision with the correlation of the group’s own taxon changes 622 decisions rather than 496, and with that of its own drug class 452, in both cases with no decision reversed. The pooled value is thus a compromise across strata, and its effect on the count of changed decisions lies between the two. Where a reader cares about one stratum, the critical design effects of section 11 are the safer guide, because they say how much clustering each decision tolerates without assuming any value of the correlation at all.

## 3. The correlation between CRyPTIC laboratories

CRyPTIC isolates cluster by laboratory rather than by state, and the same estimator with laboratories in place of states gives 0.0306, with an upper endpoint of 0.0447 from the same bootstrap. This rests on 26 groups of one drug and one plate design, holding 141,536 isolate readings from 10 laboratories, a median of 8 laboratories per group. The correlation is close to the NARMS value, but its consequence is not, because CRyPTIC laboratories are large. The mean cluster size Σ nᵢ²/n has a median of 952 isolates, so a statement about the consortium as a whole would carry a design effect with a median of 30.1 and a maximum of 31.1, about twenty times what the NARMS groups show. Every CRyPTIC group in this work is one drug, one plate design and one laboratory, so this between-laboratory design effect does not enter its decisions. It would apply only to a statement about the consortium as a whole.

## 4. Design effects of the NARMS groups and what they cost

The design effect of a group is D = 1 + (Σ nᵢ²/n − 1)ρ [2], the factor by which clustering inflates the variance of its count. Over the NARMS groups it has a median of 1.60, a 90th percentile of 3.58 and a maximum of 4.12. Recomputing every MIC90 decision with each group’s own design effect, with exact limits for the effective sample sizes [3], changes 496 of the 5,731 decisions, 8.7%. Of those, 404 were decisions within the panel and 92 above it, and every one became unresolved. No decision turned into its opposite. With the upper endpoint of the correlation the design effects rise to a median of 1.65 and a maximum of 4.38, and 527 decisions change, again with no reversal. Clustering of this size therefore costs decisions but does not move any of them to the other side of the panel.

## 5. Two cluster models

The error of the rule depends on how the clustering is shaped, not only on how large the design effect is, so two models were evaluated. In the first the probability of the outcome within a cluster is drawn from a Beta distribution, which makes the cluster count beta-binomial. In the second it is drawn as expit(µ + σZ) with Z standard normal, the logit-normal model, whose parameters were solved so that its mean and its within-cluster correlation match the first model’s. The two agree in mean and in correlation and differ in the shape of the tail, which is what the rule reads. The group count is the sum of independent cluster counts, so its distribution is the convolution of the cluster distributions, and both tails were summed exactly rather than simulated.

## 6. What was evaluated

The evaluation covered two families of cluster structures. The first is equal clusters, k clusters of m isolates, with group sizes from 10 to 10,000 isolates, at correlations of 0.001, 0.005, 0.01, 0.02, 0.031, 0.033, 0.05, 0.1 and 0.2, at the three percentiles 90, 95 and 99%, and at both error levels 0.025 and 0.05. The second is the real NARMS structures, the 5,731 groups with their own state counts. Both were run under both models and under several rule variants, which differ in the design effect handed to the thresholds. The variant that matters for the error of the published rule is the one given each group’s true design effect, and it accounts for 16,416 of the 65,664 cases on the equal grid and 137,544 of the 618,948 on the NARMS structures. The other variants, among them a fixed design effect and half the estimated one, bound what an error in the estimate would do.

## 7. Verification of the computation

The computation was verified by eleven gates, listed in the table below. They rebuild the cluster structures from the data, check that every distribution sums to one and matches its closed-form mean and variance, compare the beta-binomial against two independent implementations and the whole chain against a convolution carried out in 30 digits, confirm that the quadrature of the logit-normal model has converged, recompute the thresholds in a fresh process, check that the error moves in the expected direction as the correlation grows, and compare the exact errors with a Monte Carlo simulation. A separate bound on the accumulated relative error of the convolution is 8.8e-12, which is far below every quantity reported here. The last gates reproduce the design-effect counts of the article and compare the released rule with the evaluated one.

| Gate | What it checks | Result |
|---|---|---|
| V0 | cluster structures rebuilt from the data | 5,731 groups, 0 mismatches, clusters 1 to 19 |
| V1 | every distribution sums to one | 76,980 cases, largest deviation 2.2e-12 |
| V2 | mean and variance against closed forms | 76,980 cases, largest relative difference 2.2e-12 |
| V3 | beta-binomial against two independent implementations | 5,184 rows, largest relative difference 1.0e-13 |
| V4 | thresholds recomputed in a fresh process | 23,136 thresholds, 0 mismatches in 2,000 rechecked |
| V5 | whole chain against a convolution in 30 digits | 480 comparisons, largest relative difference 1.6e-13 |
| V6 | quadrature of the logit-normal model converged | 38,490 distributions, all converged, last change at most 1.0e-12 |
| V7 | error grows with the correlation | 6,336 comparisons, 0 violations |
| V8 | exact errors against a Monte Carlo simulation | 600 comparisons in 36 scenarios, 21.6 billion replicates, none beyond 4 standard errors |
| V9 | the counts of the article reproduced | 496 and 527 changed decisions, identical |
| V10 | the released rule equals the evaluated correction | 5,000 rows, 0 threshold mismatches |

## 8. The error with the design effect alone

With the design effect applied on both sides of the rule, the error of the decision within the panel never exceeded its budget anywhere, reaching at most 0.9987 times α on the equal grid. The decision above the panel did exceed it. On the equal grid 763 of 16,416 cases ran over, up to 1.2015 times α, and on the NARMS structures 3,680 of 137,544, up to 1.0967 times. Every one of them is at the tighter error level, 0.025 in each tail, and almost all are under the logit-normal model, 762 of the 763 on the equal grid. The heavier tail of that model, at the same mean and the same correlation, is what the design effect alone fails to cover.

## 9. Remedies

Each remedy is described by whether it brings every evaluated error back to the budget and by what it costs in decisions. Over the 218,244 scenarios of the region where a remedy was required, the uncorrected rule violates the budget 10,114 times, always on the side above the panel. Widening the limits by the degrees of freedom of the cluster count [3] leaves 15 violations and gives no decision at all in 10,224 scenarios, those with a single cluster. Requiring a minimum number of clusters lowers the count of violations, to 893 at a minimum of twelve, but never to zero, and the worst error stays at 1.2015 times α at every minimum tried. Inflating the design effect on both sides needs a factor of 1.15 to succeed, and that costs 184 NARMS decisions against the uncorrected rule, 155 of them within the panel, which is the side that was never in trouble.

## 10. The factor 1.2

Every excess was a false claim that the percentile lies above the panel, so the correction touches only that side. It leaves the threshold for the decision within the panel as it is and takes the threshold above it from an inflated design effect g(D). Two forms were compared. The multiplicative form g(D) = cD needs 1.13, but g(1) = 1.13, so it would penalise a group with no clustering at all. The form g(D) = 1 + c(D − 1) has g(1) = 1 and so reduces to the exact rule when there is nothing to correct, and the smallest value that holds is 1.2. It holds at that value on the grid, off the grid, under both models and at both error levels, with the worst error reaching 0.9988 times α. Its cost is 11 NARMS decisions against the uncorrected rule, all of them on the side above the panel and none within it, against 25 for the multiplicative form and 184 for inflating both sides. Panel-MIC 3.1.3 implements this rule, and its threshold was compared with the one evaluated here on 5,000 random cases, with the same threshold and the same design effect on the side above the panel in every one of them.

## 11. Critical design effects

A design effect estimated from the states that happen to be recorded can still be too small, so each decision also carries a critical design effect, the largest at which it still holds. For the NARMS decisions within the panel the median is 4.35 over 2,525 decisions, and for those above the panel 9.6 over 1,094. In the Spanish rounds the medians are 4.86 and 13.4, and in CRyPTIC 12.9 and 25. Measured against the largest design effect the NARMS data themselves show, 4.12, 54% of the NARMS decisions within the panel and 68% of those above it survive. A check over 7,522,500 grid cases found no instance in which a larger design effect widened a limit the wrong way, and over the 5,973 groups of the three programmes no decision was reversed or regained as the design effect grew.

## 12. Scope

The results of this document have three bounds. The error is exact for the two cluster models evaluated and says nothing about a third shape of clustering, though the two agree in mean and correlation and differ in the tail, which is the quantity the rule reads. The correlation is estimated from the states and laboratories that the data record, and clustering the data do not record is covered by the critical design effects rather than by the estimate. The factor 1.2 is the smallest on a grid of step 0.1 that holds everywhere evaluated, and 1.1 leaves 783 errors over the budget, up to 1.0509 times α, so the smallest factor that would work lies between the two, and a finer search could only lower it, never raise it. In all, 684,612 evaluated cases of the rule and 3,024,840 of the corrections were computed exactly.

## References

1. Kalanxhi E, Osena G, Kapoor G, Klein E. Confidence interval methods for antimicrobial resistance surveillance data. Antimicrob Resist Infect Control. 2021;10(1):91. doi: 10.1186/s13756-021-00960-5
2. Kish L. Survey sampling. New York: John Wiley & Sons; 1965.
3. Korn EL, Graubard BI. Confidence intervals for proportions with small expected number of positive counts estimated from survey data. Surv Methodol. 1998;24(2):193–201.
