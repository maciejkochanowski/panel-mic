# Examples

Run from the folder that contains `examples/`. `panel-mic examples FOLDER` copies the same files, with a README of its own, into a new folder.

## JSON requests (`json/`)

- `table4_within_spain_2016_STR.json`, `table4_above_spain_2016_NAL.json`, `table4_readings_above_U_spain_2016_CIP.json`, `table4_too_few_narms_2007_CHL.json` and `table4_unclear_cryptic_ETH.json` are the five groups of Table 4 of the article, one for each outcome of the counting rule for MIC90. `panel-mic analyse` on each gives the reporting phrase of Table 4. The Spanish groups are *Campylobacter jejuni* from broilers in the 2016 Spanish monitoring round, read at the highest concentration of the EU panel then in use; the NARMS group is US retail-meat surveillance data (public-domain works of the US federal government). In the CRyPTIC group (*Mycobacterium tuberculosis*, ethionamide, UKMYC6 plate, laboratory 10) the 50 low-quality readings at or above U are counted as unclear, as in the pre-specified sensitivity analysis of the article; its readings at or below U are pooled, so the request gives the decision and the reporting phrase but no sample value.
- `campylobacter_tet_narms.json`: an archived NARMS *Campylobacter*/tetracycline collection of 34 readings, 13 of them above 64 mg/L.
- `certify_bdq.json`: 392 bedaquiline readings from the CRyPTIC collection, none above 1 mg/L, decided at or below 1 mg/L for P99 with `panel-mic certify`. It is a retained aggregate, not a raw clinical dataset.

## Laboratory tables (`lab/`)

The tested concentrations of each panel are given twice: as a panel table (`*_panels.csv`, the form `panel-mic template` writes) and as JSON (`*_panels.json`, the form of version 3.0.0). Both give the same results.

- `narms_batch_demo.csv` with `narms_batch_demo_panels.csv` or `narms_batch_demo_panels.json`: NARMS readings of three drugs on one plate, for `panel-mic analyse examples/lab/narms_batch_demo.csv --panels examples/lab/narms_batch_demo_panels.csv --independent-isolates`.
- `narms_excel_export.csv` with `narms_batch_demo_panels.csv`: the same 90 readings as a laboratory system exports them on Windows, with a title row above the column names, semicolons, decimal commas, the sign ≤, the column `MIC (mg/L)` and a column that is not used. Its results equal those of `narms_batch_demo.csv`. It is the example of the calculator page.
- `wide_readings.csv` with `narms_batch_demo_panels.csv`: a synthetic wide table, one row per isolate and one column per drug, with one missing reading. Run with `--wide --drug-column TET --drug-column CIP --isolate-column isolate --independent-isolates`.
- `ambiguous_readings.csv` with `ambiguous_panels.csv` or `ambiguous_panels.json`: a synthetic table with signed, unclear and missing readings and a repeated isolate. Run with `--isolate-column isolate --by source --independent-isolates`. The first row of isolate i05 has no reading: it is the row counted, chosen before its reading is looked at, so i05 counts as a missing reading, and its second row is set aside and listed under Notes in the report.

The panel declarations and the independence of the isolates are assumptions of each example, not properties established by the software.
