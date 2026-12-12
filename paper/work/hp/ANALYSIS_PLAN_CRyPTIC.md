# Pre-specified analysis plan: CRyPTIC UKMYC5/UKMYC6

Written 2026-12-02, before any percentile decision was computed on these data.
Known at this point: file structure, plate design per isolate, the concentration
range of each drug on each plate, and the gate counts (data/compendium agreement).

## Data
- CRyPTIC_reuse_table_20240917.csv (12,287 isolates; 2 fewer than the 12,289 published).
- Plate design from cryptic-index_20231027.json (plate image file name); isolates without
  a plate image (1,221) are excluded because their plate design is unknown.
- Gate passed: per-drug MIC totals are exactly 2 below Table 1 of the compendium for every
  drug (the 2 removed samples); HIGH-quality counts differ by 0 or 1; resistant counts for
  BDQ, CFZ, DLM and LZD equal the published 109, 525, 186 and 156.

## Ceilings (upper tested concentration U, mg/L), UKMYC5 -> UKMYC6
- Extensions: AMI 8 -> 16; EMB 8 -> 32; INH 1.6 -> 12.8; LZD 2 -> 4; RIF 4 -> 8.
- Contractions: BDQ 2 -> 1; CFZ 4 -> 2; DLM 1 -> 0.5.
- Unchanged: ETH 8; KAN 16; LEV 8; MXF 4; RFB 2.

## Counting at the top well
- A: reading '>U'. B: any other reading (all are <= U on that plate).
- Primary analysis: all released MICs, M = 0.
- Sensitivity S1: HIGH-quality MICs only.
- Sensitivity S2: LOW-quality readings (all three reading methods disagree) reported at U/2, U
  or >U are counted as M (unclear relative to U); all other readings as in the primary.
- Decision rule, percentiles (0.90, 0.95, 0.99) and alpha (0.025 per direction) are those of
  the main paper (micstats.decision); no other test is added.

## Units
- Primary unit: drug x plate x site (site = laboratory code in UNIQUEID).
- Secondary: drug x plate, all sites pooled (describes the collection only; the collection is
  enriched for resistance by design and is not a population sample).

## Analyses
1. Audit: decision for every unit, both plates, all 13 drugs.
2. Information added by an extension (same isolates): UKMYC6 units of the 5 extension drugs,
   decision at the UKMYC5 ceiling (readings above it re-counted as A) versus at the UKMYC6 ceiling.
   Contraction (same isolates): UKMYC5 units of the 3 contraction drugs, decision at the UKMYC5
   ceiling versus at the UKMYC6 ceiling.
   Categories fixed by arithmetic (within stays within under extension; unresolved with A+M = 0
   stays unresolved under extension; above stays above under contraction) are used as built-in
   checks: any violation stops the analysis as a code error. Empirical results are reported only
   for the other categories.
3. Previous design predicts next design (different isolates): for sites that tested a drug on both
   plates, the UKMYC5 decision at the UKMYC5 ceiling versus the UKMYC6 decision at the UKMYC6
   ceiling. Every disagreement is listed with n on each plate and the share above the old ceiling.
   Units with n ratio between plates outside 0.5-2 are flagged in advance as not comparable.
4. Independent recount: a second script, sharing no code with the first, recounts n and A for every
   unit of analyses 1-3 from the raw CSV strings; any mismatch stops the analysis.

## Not done
- No S/I/R or prevalence statements; no ECOFF re-estimation; no use of published MIC50/MIC90 tables.
