# What the three counts can show at a fixed concentration

The top-well rule needs three counts at one concentration c: the isolates, the readings above c and those unclear at c. Any c fixed in advance will do, such as a breakpoint, an ECOFF or the top of a panel, with an error of at most 2.5%. Table E of S2 Appendix of the article lists questions that can be answered in this way. This document shows examples in the data of the article. The article reports the main ones in its section "The same counts at an ECOFF", and its Fig 7 shows the decisions of Fig A below (drawn by `work/hp/fig_ecoff.py`).

## 1. Biological patterns

Split by year, serovar, host or species, the counts recovered four known biological patterns. In *Salmonella* from retail chicken, the ciprofloxacin MIC90 rose above the ECOFF in 2018. *S.* Infantis lay above it from 2016, and the other serovars stayed within in all 17 years, so that Infantis made up 391 of the 439 isolates above it in 2019 (Fig A, a). Above the ECOFF for six of seven drugs, Infantis matches the plasmid genes and *gyrA* mutation of a clone that emerged in US poultry [1] (Fig A, b). The gentamicin MIC90 of *E. coli* lay above the ECOFF in poultry and within in beef and pork in all 17 years (Fig A, c), and gentamicin is the main hatchery antimicrobial of US turkeys [2]. The erythromycin P95 lay within in *C. jejuni* in every round and above in *C. coli* in 8 of 14, in both programmes, as known for the two species [3] (Fig A, d).

![Fig A](fig_a_biology.png)

Fig A. Biological patterns at the ECOFF. Numbers: percentage of isolates above the ECOFF, or above/total where too few. MIC90 in a to c, P95 in d. a, *Salmonella* from retail chicken. b, the nine commonest serovars, all retail meats. c, *E. coli* by retail source. d, NARMS retail chicken, Spanish broilers. AMP ampicillin, MER meropenem, GEN gentamicin, TET tetracycline, CHL chloramphenicol, NAL nalidixic acid, CIP ciprofloxacin. Blank: no isolates (2015 has no plate codes).

## 2. Changes over time

Dated changes show when a percentile crossed c, and flag those that came with a new panel. In 506 NARMS series, the next decided year confirmed 11 of 21 changes of the MIC90 decision. Both rises came on an unchanged plate, whereas 6 of the 9 falls came with a new plate design, such as nitrofurantoin in *E. faecium* in 2018 (Fig B).

![Fig B](fig_b_timelines.png)

Fig B. Dated changes in NARMS series. The 11 series whose MIC90 decision at c changed between consecutive decided years and kept the change in the next. c, at the right, is the highest concentration tested on every plate of the series. Bars mark the changes, dotted where the plate design changed. Blank: no readings, including 2015, whose records carry no plate code.

## 3. Published tables and planning

Published counts of tested and resistant isolates suffice, but small samples cannot show small shares. In the EU tables for 2018 [4, 5], the MIC90 of indicator *E. coli* lay at or below the ECOFF in 274 of 602 groups and above it in 238 (Fig C, a). Only 14 of 2,262 groups had the 368 isolates that a share of at most 1% needs. With 5% above c, 170 isolates decide with probability 0.65, and any sample of 316 or more with at least 0.9 (Fig C, b).

![Fig C](fig_c_practice.png)

Fig C. Published tables and planning. a, decisions at the ECOFF in NARMS groups and Spanish rounds that test it, and in country groups of the EU tables for 2018 (M = 0), numbers of groups in brackets. b, smallest probability that n to 1,000 isolates give a decision, for true shares above c of 0.2 to 2 times 1 − p. Solid lines: fewest isolates for at or below c. Dotted: 170.

## Notes

The counts show where and when the upper tail lies, and the cited sources show why. Each of the 210 cells of Fig A may be wrong with probability up to 2.5%, but the patterns repeat across years or programmes. Gentamicin is the most consistent of 167 host differences in a scan of all taxa, drugs and years. ECOFFs follow Decision (EU) 2020/1729 [6]. Decisions came from Panel-MIC 3.1.3. The scripts are `work/hp/s5_applications.py`, `s5_biology.py`, `s5_figures.py` and `s5_check.py`, the tables `work/hp/out/s5_*.csv`.

## References

1. Tate H, Folster JP, Hsu CH, Chen J, Hoffmann M, Li C, et al. Comparative analysis of extended-spectrum-β-lactamase CTX-M-65-producing Salmonella enterica serovar Infantis isolates from humans, food animals, and retail chickens in the United States. Antimicrob Agents Chemother. 2017;61(7):e00488-17. doi: 10.1128/AAC.00488-17
2. Singer RS, Schrag NFD, Ricke I, Apley MD. On-farm antimicrobial usage in commercial turkey production in the United States, 2013–2021. Front Vet Sci. 2023;10:1158943. doi: 10.3389/fvets.2023.1158943
3. Bolinger H, Kathariou S. The current state of macrolide resistance in Campylobacter spp.: trends and impacts of resistance mechanisms. Appl Environ Microbiol. 2017;83(12):e00416-17. doi: 10.1128/AEM.00416-17
4. European Food Safety Authority, European Centre for Disease Prevention and Control. The European Union summary report on antimicrobial resistance in zoonotic and indicator bacteria from humans, animals and food in 2017/2018. EFSA J. 2020;18(3):e06007. doi: 10.2903/j.efsa.2020.6007
5. European Food Safety Authority, European Centre for Disease Prevention and Control. Annexes to the European Union Summary Report on Antimicrobial Resistance in zoonotic and indicator bacteria from humans, animals and food 2017/2018 [dataset]. Version 1. Zenodo; 2020. doi: 10.5281/zenodo.3628719
6. European Commission. Commission Implementing Decision (EU) 2020/1729 of 17 November 2020 on the monitoring and reporting of antimicrobial resistance in zoonotic and commensal bacteria and repealing Implementing Decision 2013/652/EU. Off J Eur Union. 2020;L387:8–21.
