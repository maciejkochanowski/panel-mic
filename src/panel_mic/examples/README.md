# Panel-MIC examples

These files were copied by `panel-mic examples FOLDER`. Run the commands below from the folder that holds `lab/` and
`json/`. The panel declarations and the independence of the isolates are assumptions of each example, not properties
established by the software.

## Tables of readings (`lab/`)

- `narms_batch_demo.csv`: NARMS readings of three drugs on one plate (CMV4AGNF). The tested concentrations of each
  drug are in `narms_batch_demo_panels.csv` (a panel table) and in `narms_batch_demo_panels.json` (the same, as JSON).

      panel-mic analyse lab/narms_batch_demo.csv --panels lab/narms_batch_demo_panels.csv --independent-isolates
      panel-mic analyse lab/narms_batch_demo.csv --panels lab/narms_batch_demo_panels.csv --independent-isolates --report report.html --table results.xlsx

- `narms_excel_export.csv`: the same 90 readings as a laboratory system exports them on Windows: a title row above the
  column names, semicolons, decimal commas, the sign ≤, the column `MIC (mg/L)` and a column that is not used. Its
  results equal those of `narms_batch_demo.csv`.

      panel-mic analyse lab/narms_excel_export.csv --panels lab/narms_batch_demo_panels.csv --independent-isolates

- `wide_readings.csv`: one row per isolate and one column per drug, with one missing reading.

      panel-mic analyse lab/wide_readings.csv --panels lab/narms_batch_demo_panels.csv --wide --drug-column TET --drug-column CIP --isolate-column isolate --independent-isolates

- `ambiguous_readings.csv` with `ambiguous_panels.csv`: signed, unclear and missing readings and a repeated isolate.
  The first row of isolate i05 has no reading: it is the row counted (chosen before its reading is looked at), so i05
  is counted as without a reading and its second row is set aside; the report lists that row under Notes.

      panel-mic analyse lab/ambiguous_readings.csv --panels lab/ambiguous_panels.csv --isolate-column isolate --by source --independent-isolates

- A panel table to fill in, written from the readings with the concentrations left empty:

      panel-mic template lab/narms_batch_demo.csv --output panels.xlsx

## Counts as JSON requests (`json/`)

The five `table4_*.json` files are the five groups of Table 4 of the article, one for each outcome of the counting rule
for MIC90:

    panel-mic analyse json/table4_within_spain_2016_STR.json
    panel-mic analyse json/table4_above_spain_2016_NAL.json
    panel-mic analyse json/table4_readings_above_U_spain_2016_CIP.json
    panel-mic analyse json/table4_too_few_narms_2007_CHL.json
    panel-mic analyse json/table4_unclear_cryptic_ETH.json

`campylobacter_tet_narms.json` is an archived NARMS collection of 34 readings; `certify_bdq.json` gives 392 bedaquiline
readings for `panel-mic certify json/certify_bdq.json`.
