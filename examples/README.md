# Examples

Run from the folder that contains `examples/`.

## JSON requests (`json/`)

- `table4_within_spain_2016_STR.json`, `table4_above_spain_2016_NAL.json`, `table4_readings_above_U_spain_2016_CIP.json`, `table4_too_few_narms_2007_CHL.json` and `table4_unclear_cryptic_ETH.json` are the five groups of Table 4 of the article, one for each outcome of the counting rule for MIC90. `panel-mic analyse` on each gives the reporting phrase of Table 4. The Spanish groups are *Campylobacter jejuni* from broilers in the 2016 Spanish monitoring round, read at the highest concentration of the EU panel then in use; the NARMS group is US retail-meat surveillance data (public-domain works of the US federal government). In the CRyPTIC group (*Mycobacterium tuberculosis*, ethionamide, UKMYC6 plate, laboratory 10) the 82 low-quality readings at U/2, U or above U are unclear, as in the pre-specified sensitivity analysis of the article; its readings at or below U are pooled, so the request gives the decision and the reporting phrase but no sample value.
- `campylobacter_tet_narms.json`: an archived NARMS *Campylobacter*/tetracycline collection of 34 readings, 13 of them above 64 mg/L.
- `certify_bdq.json`: 392 bedaquiline readings from the CRyPTIC collection, none above 1 mg/L, certified for P99 at 1 mg/L with `panel-mic certify`. It is a retained aggregate, not a raw clinical dataset.

## Laboratory tables (`lab/`)

- `narms_batch_demo.csv` with `narms_batch_demo_panels.json`: NARMS readings of three drugs on one plate, for `panel-mic analyse ... --panels ... --iid`.
- `wide_readings.csv` with `narms_batch_demo_panels.json`: a synthetic wide table, one row per isolate and one column per drug, with one missing reading. Run with `--wide --drug-column TET --drug-column CIP --unit-column isolate --iid`.
- `ambiguous_readings.csv` with `ambiguous_panels.json`: a synthetic table with signed, unclear and missing readings and a repeated isolate. Run with `--unit-column isolate --by source --iid`. The first record of isolate i05 is missing: it is selected before its reading is examined, left out of n as a missing reading, and the second record is counted as a removed duplicate.

The panel declarations and the independence of the isolates are assumptions of each example, not properties established by the software.
