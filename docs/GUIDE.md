# Panel-MIC user guide

Suppose you tested 161 *Campylobacter jejuni* isolates against streptomycin on a panel whose top well is 16 mg/L, and six of them grew in every well. Sorted, the readings put the MIC90 at 2 mg/L. Can you report that as the MIC90 of the population? And when the answer is no, would more isolates or a wider panel help? Panel-MIC answers both questions from three counts at the top of the panel, and writes a report that you can print, keep with the raw data and quote from.

There are two ways to use it, and both give the same report, word for word:

- The calculator page, <https://maciejkochanowski.github.io/panel-mic/>, reads your table of MIC readings in the browser, or takes the counts of a group if that is all you have. Nothing is sent anywhere.
- The `panel-mic` command reads the same tables on your computer, for any number of groups and isolates, and writes the report as text, as a printable HTML file and as an Excel workbook.

This guide describes Panel-MIC 3.1.4. [What changed in 3.1.4](#what-changed-in-314) names the changes since 3.1.3, [What changed in 3.1.3](#what-changed-in-313) names the changes since 3.1.2, [What changed in 3.1.2](#what-changed-in-312) the one change since 3.1.1, [What changed in 3.1.1](#what-changed-in-311) lists the corrections since 3.1.0, and [What changed in 3.1.0](#what-changed-in-310) the differences from 3.0.0.

- [Counting n, A and M](#counting-n-a-and-m)
- [From readings to a report on the page](#from-readings-to-a-report-on-the-page)
- [Reading the report](#reading-the-report)
- [The command line](#the-command-line)
- [What to do with each result](#what-to-do-with-each-result)
- [Isolates that cluster by farm or region](#isolates-that-cluster-by-farm-or-region)
- [Counts without readings](#counts-without-readings)
- [When a group is refused](#when-a-group-is-refused)
- [Reference](#reference)
- [What changed in 3.1.4](#what-changed-in-314)
- [What changed in 3.1.3](#what-changed-in-313)
- [What changed in 3.1.2](#what-changed-in-312)
- [What changed in 3.1.1](#what-changed-in-311)
- [What changed in 3.1.0](#what-changed-in-310)
- [Questions](#questions)

## Counting n, A and M

Panel-MIC does this counting for you when it reads the MIC readings. You still need to know what the counts mean to read the report, and to use the counts sections of the page.

![Five isolates on a panel from 0.25 to 16 mg/L, with their readings and the counts each one enters](img/wells.png)

Everything is counted at U, the highest concentration the panel tested for the drug. In the figure U is 16 mg/L.

n is the number of isolates with a reading, so all five isolates in the figure count in n. A counts the readings definitely above U: isolate 3 grew in every well and reads `>16`. M counts the readings that could lie on either side of U. Isolate 4 grew up to 8 mg/L, but its 16 mg/L well cannot be read, so its MIC is 16 or higher (`>=16`). Isolate 5 was tested on an older panel that stopped at 8 mg/L, and `>8` says nothing about 16. A skipped or trailing top well also goes into M. Every other reading, including `<=0.25` and a reading of exactly 16, counts only in n.

> [!WARNING]
> Take U from the plate layout or the panel declaration, never from the highest MIC in your data. The decision is about U, and a group whose readings all stop below the top of the panel still has the panel's U. Panel-MIC never takes U from the readings.

Count each isolate once. Isolates from the same animal, flock or batch are one isolate for this purpose, and isolates without a reading are left out of n. If the group was tested on panels with different top concentrations, split it by panel.

The decision assumes independent isolates that represent the population you describe. When isolates still cluster by farm, flock or region, use a [design effect](#isolates-that-cluster-by-farm-or-region).

## From readings to a report on the page

Open the calculator at <https://maciejkochanowski.github.io/panel-mic/>. To work offline, save `docs/index.html` and open the file in any browser. The section **From readings** takes you through four steps, and the bar at its top shows each step as done, now or to do. Everything is computed in the page: the file is not uploaded, and nothing is kept after you close it.

![The page after Try the example: the bar of the four steps, the file as read and the role of each column](img/page_readings.png)

### Step 1: the file

Drop a file of MIC readings on the dashed box, or use **Open a file** (CSV, TSV, TXT, `.xlsx` or `.xlsm`), or **Paste from Excel**: select the cells in Excel, copy them and paste them into the box. **Try the example** loads a file as a laboratory system exports it on Windows: a title row above the column names, semicolons between the columns, decimal commas, the sign ≤, the column name `MIC (mg/L)` and a column that is not needed.

The framed line under the box says how the file was read: the number of rows and columns, which character separates the columns, whether decimal commas were read as decimal points, and the row of the column names. Read it before going on. A workbook with several sheets gets a menu to choose the sheet. The report calls a pasted table "pasted table", gives the SHA-256 of the text as pasted, and names it `readings.csv` in the line "To reproduce"; **Save the pasted table** saves it as that file, so the same analysis can be run again later.

### Step 2: the columns

Above each column a menu shows the role Panel-MIC gave it: Species, Drug, Panel, MIC reading, Isolate, Split groups by, Readings of one drug or Not used. The roles come from the column names ([Columns of your table](#columns-of-your-table) lists the names it knows); a column marked Not used is struck through. If a role is wrong, change the menu, and the steps below follow.

- **Isolate**: if an isolate can appear in more than one row, for example a retest added as a new row, give its ID column this role. Only the first row of each isolate is counted, and the report lists the others. Without an isolate column, every row counts as a separate isolate, and the page says so.
- **Split groups by**: a column such as source or year that splits the groups further.
- **Readings of one drug**: a table with one column per drug. When there is no MIC column but several columns hold readings, Panel-MIC proposes this role for them; check that each of them is a drug.

**How the readings were read** lists every reading as written, how it was read and how often it occurs, for example `≤0,015` read as at or below 0.015 mg/L. A misread reading is easiest to catch here. **Groups found** lists each species, drug and panel with its number of readings.

### Step 3: tested concentrations

![Steps 3 and 4 with the example: the tested concentrations of each panel and drug, the check of the readings against them, and the settings](img/page_concentrations.png)

There is one row for each panel and drug in the readings. Type the concentrations the panel tested for that drug, from the plate layout, lowest first, separated by spaces: `4 8 16 32`. The highest one is U. The **Check** column then compares the readings with them: "30 of 30 readings fit this panel: 15 above 32 mg/L (A), 0 unclear (M)", or the first reading that is not one of the tested concentrations, with its row.

**Open a panel table** fills the table from a file: the panel table of the command line (CSV, TSV, TXT, or a workbook with a sheet Panels) or a JSON panel file. **Save this table as an Excel workbook** (or **Save it as a CSV file**) keeps what you typed, for the next time and for the command line. If the readings have no panel column, a field **Panel for all rows** appears; type the name of the panel there. A group whose concentrations are still empty waits, and the other groups are already reported.

### Step 4: independence and settings

Tick the box "The isolates represent the population I report on, and are independent or have their clustering covered by the design effect below" only if this is true: one isolate per animal, flock or batch, sampled as planned. Panel-MIC cannot check it. Without the tick the report gives the counts and the sample values, but no decision about the population.

Leave **Confidence** at 95% unless your protocol uses 90%, and leave **Design effect** at 1 for independent isolates ([Isolates that cluster by farm or region](#isolates-that-cluster-by-farm-or-region) explains when to change it). Untick a percentile you do not need.

### The report on the page

The report appears under **Report**. **Print or save as PDF** prints the report alone, and **Results as Excel workbook** saves the workbook described in the [reference](#the-workbook). Under **More** are **Save the report (HTML)**, **Results as CSV (for software)**, **Copy the MIC90 table**, **Copy the text to paste** and **Copy the report as text**.

The report is the one the command line writes for the same table and concentrations, and its header gives that command under "To reproduce". The page analyses groups of up to 5,000 isolates, MIC90, P95 and P99, at 95% or 90% confidence. A larger group is listed as refused with a message that names the command line, which has no such limit.

## Reading the report

Every report, on the page, in the HTML file or as text, has the same parts in the same order. The first page holds what the head of a laboratory needs: the header, the summary, the MIC90 of each group with its decision, the overview figure and the work list.

![Page 1 of the report of the page's example: the header, the summary, the MIC90 table, the overview figure and the work list](img/report_summary.png)

### The header

| Line | What it says |
|---|---|
| Readings | the file, its rows and groups, and its SHA-256 (a fingerprint of the exact file read; a file changed by even one character has another one) |
| Panels | the panel file and its SHA-256, or "typed on the page" |
| Tested, mg/L | the tested concentrations of each panel and drug, with U |
| Columns | which column was read as what, the columns not used, title rows above the column names |
| Settings | confidence, design effect, the percentiles |
| Isolates | whether independence was declared |
| To reproduce | the command that gives this report again |
| Software | the version of Panel-MIC (the article was computed with 3.1.3, which gives the same decisions); the rule and its thresholds are unchanged since version 3.0.0, and the lines marked "Full wording" give the report and the next step in full |

### 1 Summary

The first sentence counts the groups analysed and refused. **Decisions** counts the groups with each result, for each percentile.

**MIC90 for the report** has one row per group: the group, the range of concentrations its panel tested, n, A and M, the value to report, its 95% interval, and the decision in words. A result within the panel is a value with its interval, for example `2 mg/L (95% interval 1 to 2 mg/L)`. A result above the panel is `>32`, with no interval. An unresolved result is **not determined**, and the line below gives the sample value with n, for example "sample MIC90 0.25 (n = 30)": that is the MIC90 of the isolates tested, not a result for the population. The next step of an unresolved result is printed under its row.

**Where the population MIC90 can lie** draws the 95% interval of each group's MIC90 as a box on the group's own panel, with the top of every panel, U, at the dashed line. The box ends left of the line when MIC90 is within the panel, lies right of it when MIC90 is above the panel, and crosses it when the result is unresolved. The triangle is the sample value, and an arrow means that the interval reaches the end of the panel or has no limit on that side.

The **Work list** groups what would resolve the unresolved results by what you would do: More isolates, A wider panel, Re-read or retest unclear readings, Declare independence, Fix the problems and run again. When every result is within or above the panel, it says that nothing is left to do.

### 2 Groups

![One group of a report: the streptomycin group with MIC90 within the panel, P95 unresolved and P99 above the panel](img/report_group.png)

Each group starts with its counts in words, for example "161 isolates tested; 6 read above 16 mg/L, 0 unclear at 16 mg/L (n = 161, A = 6, M = 0)", the concentrations its panel tested, and what happened to its rows.

The figure is the MIC distribution of the group:

- an open bar for each tested concentration; the lowest one holds the readings at or below it, labelled `≤`;
- a dark bar for the readings above U (A), and a hatched part on top of it for the unclear readings (M);
- the dashed line at U, and the number of isolates above each bar;
- readings given only as a range, which cannot be put under one concentration, as one dashed box over the concentrations where they may lie, with their number;
- under the axis, the 95% interval of each percentile as a box with a triangle at the sample value. The box is filled as in the decision map: light blue-grey for within the panel, light grey for above it, white for unresolved, and the decision is always written next to it.

In the streptomycin group above, the MIC90 box ends left of U, so MIC90 is within the panel; the P95 box starts at 2 mg/L and runs past U, so P95 is unresolved; the P99 box lies right of U, so P99 is above the panel.

The table under the figure has one row per percentile, and percentiles with the same result share a row ("MIC90, P95 and P99"). **Report** is what to write in your report. **Decision and check** gives the decision, what it means, and the check: the counts at which the percentile is within or above the panel for this number of isolates, and the count your group has. **Next step** is a short instruction. Lines marked "Full wording" give the report and the next step in full: for an unresolved result its phrase under the sample value, and its next step under the short one when the two differ. For a group with too few isolates and readings above U, a **Projection** says what an unchanged share of readings above U would show in a larger group. Each group ends with **What not to conclude**, at most three points such as "Write >32 mg/L, not 32 or a higher number."

The text report shows the same group with the distribution as two rows of numbers:

```sh
panel-mic analyse examples/lab/narms_excel_export.csv --panels examples/lab/narms_batch_demo_panels.csv --independent-isolates --percentile MIC90
```

```text
...
Group 3 of 3: Escherichia, AMP, panel CMV4AGNF
30 isolates tested; 7 read above 32 mg/L, 0 unclear at 32 mg/L (n = 30, A = 7,
M = 0).
Panel CMV4AGNF tested AMP at 1, 2, 4, 8, 16 and 32 mg/L; U = 32 mg/L.
Rows: 30 in the table, 0 without a reading; repeated isolates not checked (no
isolate column chosen).

  MIC, mg/L  ≤1   2  4  8  16  32 |  >32
  Isolates    1  10  9  3   0   0 |    7

  MIC90  not determined
    Sample value of the 30 isolates tested: >32 mg/L (n = 30, A = 7, M = 0);
      not the population MIC90.
    Full wording: >32 mg/L for the 30 isolates tested; population MIC90 not
      determined (141 isolates needed)
    Decision: unresolved (too few isolates). 7 of 30 readings are above
      32 mg/L, and at least 8 are needed to place MIC90 above the panel; 30
      isolates are too few to place it within the panel, whatever they read.
    Check: within the panel needs at least 36 isolates, and with these 7
      readings above 32 mg/L at least 141; above the panel needs at least 8
      readings above 32 mg/L, and there are 7.
    Projection: At an unchanged share of 23.3% (limit 10%), 39 isolates or
      more would show MIC90 above the panel, while 111 more isolates are
      enough for within the panel only if all of them read at or below
      32 mg/L.
    Next step: Test more isolates. At the same share (23.3%), 39 isolates in
      all would show MIC90 above the panel; MIC90 can be within the panel only
      with 141 isolates in all, all of the 111 new ones at or below 32 mg/L.
      Or report MIC90 for a larger group, for example several years together.
      A wider panel cannot help.
    Full wording: test at least 111 more isolates (enough only if all of them
      read at or below U); a wider panel cannot help
  What not to conclude
    >32 mg/L describes the 30 isolates tested, not the population.
...
```

### 3 Problems and notes

**Problems** lists every refused group and, for each, the rows that caused it: the row number as the spreadsheet shows it, the column, the reading as written and what to do. The code at the end of each entry is the one in the results table. Rows with the same problem are listed together, and at most 50 entries per code are shown; all of them are in the Problems sheet of the workbook and in the JSON. [When a group is refused](#when-a-group-is-refused) explains each code.

**Notes** lists the rows that were set aside without being a problem: rows without a reading, and later rows of an isolate that was already counted. When no isolate column was chosen, Notes also names a column that was not used but may hold isolate IDs (its name contains isolate, strain or ID, or a few of its values repeat within a group, in at most one row in ten), gives the option that would count each isolate once, and lists the rows of the first repeated value. See [Isolates entered twice and missing readings](#isolates-entered-twice-and-missing-readings) for an example.

### 4 to 6: terms, text to paste, record

**What the terms mean** explains U, n, A and M, the population, the decisions, the sample value, the interval, the check and the independence assumption.

**Text to paste** has a methods sentence, the two references (the article and the software with its version and DOI) and one line per group and percentile, for example "Salmonella, CIP, panel CMV4AGNF (n = 30, A = 0, M = 0): MIC90 not determined (too few isolates, 36 needed; sample value 0.25 mg/L)." Paste them into your report and edit as you need.

**Record of the run** gives the date and how the groups were formed, and the report ends with the scope of the decisions: independent, representative isolates and correct readings, each group and percentile tested separately, for research use and not for clinical interpretation.

## The command line

The command line reads the same tables as the page and writes the same report. Use it for large tables, for groups above 5,000 isolates, for percentiles other than MIC90, P95 and P99, and when the analysis is part of a script.

### Install

You need Python 3.11, 3.12, 3.13 or 3.14. On Linux or macOS:

```
python3 -m pip install "panel-mic[excel]"
panel-mic --version
```

On Windows, install Python from <https://www.python.org/downloads/> and tick **Add python.exe to PATH** in the installer. Then, in PowerShell:

```powershell
py -m pip install "panel-mic[excel]"
py -m panel_mic --version
```

The `[excel]` part adds support for `.xlsx` files. Without an internet connection, install the wheel `panel_mic-3.1.4-py3-none-any.whl` from the release page or from Zenodo: `py -m pip install "panel_mic-3.1.4-py3-none-any.whl[excel]"` (SciPy, and openpyxl for `[excel]`, must then be installed already). The Docker image of the release runs Panel-MIC without installing Python; `docker/README.md` of the source explains it. If the shell cannot find `panel-mic`, type `python -m panel_mic` instead (`py -m panel_mic` on Windows).

### Try the examples

`panel-mic examples FOLDER` copies the example files into a new folder:

```sh
panel-mic examples try
```

```text
try/README.md
try/lab/narms_batch_demo.csv
try/lab/narms_batch_demo_panels.json
try/lab/narms_batch_demo_panels.csv
try/lab/narms_excel_export.csv
try/lab/ambiguous_readings.csv
try/lab/ambiguous_panels.json
try/lab/ambiguous_panels.csv
try/lab/wide_readings.csv
try/json/outcome_within_spain_2016_STR.json
try/json/outcome_above_spain_2016_NAL.json
try/json/outcome_readings_above_U_spain_2016_CIP.json
try/json/outcome_too_few_narms_2007_CHL.json
try/json/outcome_unclear_cryptic_ETH.json
try/json/certify_bdq.json
try/json/campylobacter_tet_narms.json
```

`try/README.md` lists a command for each file. The commands below use the copies in the `examples/` folder of the repository, run from the repository folder; with the copied files, write `try/` instead of `examples/`.

### Prepare the table of readings

Use the table as your laboratory system exports it, one row per isolate and drug. `examples/lab/narms_excel_export.csv` is such an export, saved on Windows as a semicolon-separated file with decimal commas. Its first rows, and two rows further down:

```
Antimicrobial susceptibility export, 9 December 2026;;;;
Programme;Species;Antibiotic;Plate;MIC (mg/L)
NARMS;Salmonella;TET;CMV4AGNF;>32
NARMS;Salmonella;TET;CMV4AGNF;>32
NARMS;Salmonella;TET;CMV4AGNF;≤4
...
NARMS;Salmonella;CIP;CMV4AGNF;≤0,015
NARMS;Salmonella;CIP;CMV4AGNF;0,03
```

Row 1 is a title and the column names are in row 2; semicolons separate the columns; the readings have decimal commas and the sign ≤; the column Programme is not needed. Panel-MIC reads the file as it is, with no option, and [Run it](#run-it) shows the result. A plain comma-separated file works the same way, and so does a `.xlsx` workbook with the same columns:

```
species,drug,panel,isolate,mic
C. jejuni,CIP,EU,i001,0.25
C. jejuni,CIP,EU,i002,>16
C. jejuni,CIP,EU,i003,8
```

Species, drug and the reading are required. Add a panel column, because the tested concentrations are looked up by panel and drug, and an isolate column, so that each isolate is counted once. Each combination of species, drug and panel is one group, and `--by` splits groups further, for example by source or year. Panel-MIC knows the usual column names, including `organism`, `antibiotic`, `plate` and MIC headers with a unit such as `MIC (mg/L)` or `MIC, µg/mL` ([the full list](#columns-of-your-table)); for other names see [Columns with other names](#columns-with-other-names).

> [!IMPORTANT]
> If your export has a row for a retest, either replace the old reading in its row or choose the isolate column (`--isolate-column`, or Isolate on the page); otherwise the isolate is counted twice. With the isolate column, the first row of each isolate is the one counted, so the retest counts only when its reading is in that row ([Isolates entered twice and missing readings](#isolates-entered-twice-and-missing-readings)).

Write the readings as the laboratory system prints them. `0.5`, `<=0.25`, `>16` and `>=16` are understood with or without a unit, and so are `≤`, `≥` and a decimal comma. Empty cells and `NA`, `ND`, `NT` or `-` mean no reading; those rows are left out of n and listed under Notes. [How readings are read](#how-readings-are-read) has the full list.

Files as they come out of laboratory systems can be used as they are:

- Title rows above the column names are skipped: Panel-MIC looks for the column names in the first 20 rows.
- The separator is taken from the row of column names: a tab if it holds one, otherwise a semicolon if it holds one, otherwise a comma. Separators inside double quotes do not count.
- In a semicolon or tab file, decimal commas are read as decimal points. In a comma-separated file a decimal comma splits the cell, so such readings must be quoted.
- From Excel, save as `.xlsx` or as "CSV UTF-8"; old `.xls` files and "Unicode Text" files are refused with a message that says how to save them. Every row of a workbook sheet is read, whatever size the sheet declares.
- Native exports of Sensititre SWIN, text files without a row of column names, are read as they are, on the command line and on the page. The accession is the isolate, the organism code the species, the drug code the drug and the plate code the panel. An export in the compact layout has no plate code, so give the panel with `--panel-name`; the page asks for it. An isolate tested more than once with the same drug on the same panel is counted once, with its latest test, and the tests set aside are listed. Interpretation codes are not used, except NOMIC, which marks an MIC that was not recorded. [How Panel-MIC reads your readings](READINGS.md) shows how each MIC field of an export is read.

> [!TIP]
> A number such as `1,024` is refused because the comma could be a thousands separator or a decimal mark: write `1024`. If a reading such as `4/2` became a date in Excel, format the column as text and enter the readings again.

### Declare what each panel tested

U comes from a panel table that lists the concentrations each panel tested for each drug, in mg/L, lowest first, separated by spaces. It can be a CSV, TSV or text file or a workbook (a sheet called Panels, or else the first sheet):

```
panel,drug,concentrations (mg/L)
CMV4AGNF,TET,4 8 16 32
CMV4AGNF,CIP,0.015 0.03 0.06 0.125 0.25 0.5 1 2
CMV4AGNF,AMP,1 2 4 8 16 32
```

This is `examples/lab/narms_batch_demo_panels.csv`. You do not have to type the panel and drug names: `panel-mic template` writes the table from your readings, with the concentrations left empty for you to fill in from the plate layout:

```sh
panel-mic template examples/lab/narms_excel_export.csv
```

```text
panel,drug,concentrations (mg/L),readings,note
CMV4AGNF,TET,,30,"Type the concentrations this panel tested for this drug, in mg/L, lowest first, separated by spaces (for example 4 8 16 32). Panel-MIC never takes them from the readings."
CMV4AGNF,CIP,,30,
CMV4AGNF,AMP,,30,
```

The readings column only helps you find your way; it is not read back. To get a file to fill in, write it to a workbook (or a CSV file) with `--output`:

```sh
panel-mic template examples/lab/narms_excel_export.csv --output panels.xlsx
```

Names are matched without regard to case. Every reading must be one of the tested concentrations of its panel and drug: `>32`, `32` and `<=4` need 32 and 4 in the list, otherwise the group is refused with `READING_NOT_ON_PANEL`. The printed forms of the twofold series below 0.25 mg/L count as the same concentration (0.12 and 0.125, 0.06 and 0.0625, 0.015 and 0.016). If your readings have no panel column, leave the panel cell of the panel table empty, or give the panel of all rows with `--panel-name NAME`.

The JSON panel file of version 3.0.0 still works and gives the same results:

```json
{"CMV4AGNF": {"TET": [4, 8, 16, 32],
              "CIP": [0.015, 0.03, 0.06, 0.125, 0.25, 0.5, 1, 2]}}
```

### Run it

```sh
panel-mic analyse examples/lab/narms_excel_export.csv --panels examples/lab/narms_batch_demo_panels.csv --independent-isolates
```

```text
Panel-MIC 3.1.4 report                                         9 December 2026
Readings: narms_excel_export.csv, 90 rows in 3 groups
  SHA-256 8e7cfaac54dc53669d4f2910d2c71ef31aacc512599009fbd8af161b6440a996
Panels: narms_batch_demo_panels.csv
  SHA-256 44fc4434cf4b613a5b155eda779166794ea7002fb8bd0b1e874d35953a23f2d8
Tested, mg/L: CMV4AGNF: TET 4 8 16 32 (U 32), CIP 0.015 0.03 0.06 0.125 0.25
  0.5 1 2 (U 2), AMP 1 2 4 8 16 32 (U 32)
Columns: Species, Antibiotic as drug, Plate as panel, MIC (mg/L) as MIC
  readings; not used: Programme; row 1 is a title, the column names are in row
  2
Settings: two-sided 95% confidence; design effect 1 (no clustering assumed);
  MIC90, P95 and P99
Isolates: declared independent and representative; Panel-MIC cannot check this
To reproduce: panel-mic analyse examples/lab/narms_excel_export.csv --panels
  examples/lab/narms_batch_demo_panels.csv --independent-isolates
Software: Panel-MIC 3.1.4; the rule and its thresholds are those of version
  3.0.0, and the lines marked Full wording give the report and the next step
  in full.

==============================================================================
1 SUMMARY
3 groups analysed from 90 rows, none refused.

DECISIONS
                                       unresolved:  unresolved:
                 within     above      too few      readings
                 the panel  the panel  isolates     above U      refused
  MIC90          0          1          2            0            0
  P95            0          2          1            0            0
  P99            0          2          1            0            0

MIC90 FOR THE REPORT
  1  Salmonella, TET, panel CMV4AGNF (n = 30, A = 15, M = 0; tested 4 to
     32 mg/L)
     >32 mg/L                              above the panel
  2  Salmonella, CIP, panel CMV4AGNF (n = 30, A = 0, M = 0; tested 0.015 to
     2 mg/L)
     not determined                        unresolved: too few isolates
     sample MIC90 0.25 (n = 30)
     next step: Test at least 6 more isolates (enough only if all of them read
     at or below 2 mg/L), or report MIC90 for a larger group, for example
     several years together, which then describes that larger population. A
     wider panel cannot help.
  3  Escherichia, AMP, panel CMV4AGNF (n = 30, A = 7, M = 0; tested 1 to
     32 mg/L)
     not determined                        unresolved: too few isolates
     sample MIC90 >32 (n = 30)
     next step: Test more isolates. At the same share (23.3%), 39 isolates in
     all would show MIC90 above the panel; MIC90 can be within the panel only
     with 141 isolates in all, all of the 111 new ones at or below 32 mg/L. Or
     report MIC90 for a larger group, for example several years together. A
     wider panel cannot help.
n: isolates tested; A: readings above the highest tested concentration U (>U);
M: readings unclear at U. MIC90 is the value to report, with its 95% interval
when it lies within the panel. Range tested gives the concentrations of each
panel; the highest, U, is where the panel stops, not a MIC90 value. A sample
value describes only the isolates tested.

WORK LIST
More isolates
  2 Salmonella, CIP, MIC90: test at least 6 more isolates (36 in all) if all
    of them read at or below 2 mg/L
  2 Salmonella, CIP, P95: test at least 42 more isolates (72 in all) if all of
    them read at or below 2 mg/L
  2 Salmonella, CIP, P99: test at least 338 more isolates (368 in all) if all
    of them read at or below 2 mg/L
  3 Escherichia, AMP, MIC90: test at least 9 more isolates (39 in all) if the
    share above 32 mg/L stays at 23.3%
...
```

The header says how the file was read: the Columns line names the column taken for each role, the column not used and the title row, so check it first. The report goes on with the groups, the problems and notes, the terms, the text to paste and the record, as described in [Reading the report](#reading-the-report). Under it, on the screen but not in a saved file, Panel-MIC adds a line with the decisions and a hint about the files it can write:

```
Panel-MIC: 3 groups analysed, none refused. MIC90: 1 above the panel, 2 unresolved (too few isolates).
Panel-MIC: for a printable report add --report report.html; for Excel add --table results.xlsx.
```

`--independent-isolates` (or its short form `--iid`) declares that the isolates are independent and represent the population; without it there is a report but no decision. With more than 12 groups the screen shows only the header and sections 1, 3 and 6 (summary, problems and notes, record); all groups are in the files below.

The command ends with exit code 0 when every group was read and 2 otherwise, which a script can check.

### Save the report and the results

```sh
panel-mic analyse examples/lab/narms_excel_export.csv --panels examples/lab/narms_batch_demo_panels.csv --independent-isolates --report report.html --table results.xlsx
```

- `--report report.html` writes the report as one self-contained HTML file, the same as on the page. Open it in a browser and print it, or save it as PDF; it is laid out for A4. Add `--open` to open it in the browser as soon as it is written.
- `--table results.xlsx` writes an Excel workbook ([the workbook](#the-workbook)), `--table results.csv` the results as a comma-separated file for other software, and `--table results.tsv` the tab-separated table of version 3.0.0.
- `--output report.txt` saves the text report. On Windows, save it this way rather than with `>`, which may change the characters.

Panel-MIC never overwrites a file: give a new name each time, or move the old file.

### Percentiles and confidence

By default the report gives MIC90, P95 and P99. `--percentile` chooses others and can be repeated. MIC90 can be written `MIC90`, `90`, `90%` or `0.9`, and in the same way `P95`, `P99`, `MIC50` or `P80`. `--confidence 90` uses two-sided 90% confidence instead of 95%.

### Columns with other names

If a column has a name Panel-MIC does not know, name its role: `--column "species=Organism name"`, `--column drug=Agent`, `--column "panel=Plate type"`, and `--mic-column "Final MIC"` for the readings (quote a name with spaces). `--ignore-column NAME` stops a column from being used for any role. `--isolate-column NAME` names the isolate column (`--unit-column` is the same option). `--sheet NAME` chooses a sheet of a workbook.

The header line Columns says which column was read as what, as in [Run it](#run-it), where the export needed no option: `Antibiotic` and `Plate` are names Panel-MIC knows, `MIC (mg/L)` is a MIC header with a unit, and Programme has no role.

When a table has one row per isolate and a column per drug, give `--wide` and one `--drug-column` per drug:

```sh
panel-mic analyse examples/lab/wide_readings.csv --panels examples/lab/narms_batch_demo_panels.csv --wide --drug-column TET --drug-column CIP --isolate-column isolate --independent-isolates --percentile MIC90
```

```text
...
Columns: species, panel; one column of readings per drug: TET and CIP; each
  isolate counted once by isolate
...
```

Panel-MIC does not guess this layout. Without `--wide` it stops with a message that names the columns that look like readings and the options to use:

```
Panel-MIC: examples/lab/wide_readings.csv: no column of MIC readings was found, but the columns TET and CIP each look like the readings of one drug. If every column is one drug, run with --wide --drug-column TET --drug-column CIP. Otherwise name the readings column with --mic-column.
```

### Isolates entered twice and missing readings

`examples/lab/ambiguous_readings.csv` has unclear and missing readings and an isolate entered twice:

```sh
panel-mic analyse examples/lab/ambiguous_readings.csv --panels examples/lab/ambiguous_panels.csv --isolate-column isolate --by source --independent-isolates --percentile MIC90
```

```text
...
NOTES
Synthetic example, TET, panel DEMO, source demo:
  Row 7, isolate i05: the reading 1 was not used. Row 6 of the same isolate
  came first and has no reading, so the isolate is counted as without a
  reading. Delete the row you do not want counted.
  Row 6: no reading, not counted in n.
...
```

Isolate i05 has two rows. With `--isolate-column isolate` only its first row is used, and that row is empty, so i05 counts as a missing reading and its second row is set aside. Panel-MIC picks the first row before it looks at the reading, so the choice cannot favour one result over another. If a re-read or a retest gives a new reading, replace the old reading in its row; do not add a row. `>=4` on a panel ending at 4 is unclear, hence M = 1.

Each group with rows without a reading gets a line about them in its section of the report. Panel-MIC asks what those isolates could do to the decision once they are read, and the line gives one of three answers:

- The decision holds whatever they read: "Missing readings: 4, not counted in n. Whatever they read, the decision stays above the panel." For a result within the panel the line adds that the value to report and its interval can still change when they are read.
- The decision could change. The line says how many of them would have to read against it, and how often that happened among the isolates already read: "Missing readings: 4, not counted in n. The decision changes only if at least 1 of the 4 read above 32 mg/L; of the 100 isolates read, 4.0% did." For a result within the panel the count is of readings above U; for a result above the panel it is of readings at or below U ("read at or below 2 mg/L"). An unclear reading at U counts against the decision either way. The share is the proportion of the isolates already read that read that way: if it is small and the count is large, the change is unlikely, but the decision is only safe once they are read. Read or retest them before you report; the work list names them.
- The result is unresolved: "Reading them adds them to n."

### Without the independence declaration

Without `--independent-isolates` you get the counts and the sample values, but no decision:

```sh
panel-mic analyse examples/lab/narms_excel_export.csv --panels examples/lab/narms_batch_demo_panels.csv --percentile MIC90
```

```text
...
1 SUMMARY
3 groups from 90 rows, none refused. No decisions: the isolates were not
declared independent and representative.
...
```

The decision rests on independent isolates that represent the population, which only you can vouch for. Declare it when it is true, and say in your methods how the isolates were sampled.

## What to do with each result

| Result | What to report | What to do next |
|---|---|---|
| within the panel | the sample value with its 95% interval, for example 2 mg/L (95% interval 1 to 2 mg/L) | nothing |
| above the panel | >U, for example >32 mg/L | nothing; a panel reaching higher gives a value only if enough of the readings above U read at or below its top, and the next step says how many |
| unresolved: too few isolates | not determined; give the sample value only as describing the isolates tested | test more isolates, or report the percentile for a larger group, for example several years together; a wider panel cannot help |
| unresolved: readings above U | not determined | retest the isolates above U on a panel that reaches higher, or test more isolates, as the next step says |
| unresolved, and the unclear readings decide | not determined until they are resolved | re-read or retest the isolates with unclear readings |

The error of each decision, at most 2.5% at 95% confidence, holds for a number of isolates fixed before the results are seen. If you test more isolates because a result was unresolved and run the rule again on the enlarged group, the same isolates are looked at twice, and the error of the final decision can exceed 2.5%. Fix the number of isolates in advance, or say in your report that the group was enlarged after an unresolved result.

Five groups of the article cover every outcome, and each is in `examples/json/`. They are given as counts, so they need no panel file. Run one with, for example:

```sh
panel-mic analyse examples/json/outcome_readings_above_U_spain_2016_CIP.json --percentile 0.9
```

```text
...
MIC90 FOR THE REPORT
  1  C. jejuni, ciprofloxacin, Spain 2016 (n = 161, A = 19, M = 0; tested
     0.125 to 16 mg/L)
     not determined                        unresolved: readings above U
     sample MIC90 >16 (n = 161)
     next step: Retest the 19 isolates above 16 mg/L on a panel that reaches
     higher: MIC90 is within the panel if at least 11 of them read at or below
     its top. At the same share (11.8%), 1,255 isolates would show that MIC90
     lies above the panel.
...
```

### Within the panel

Streptomycin (`outcome_within_spain_2016_STR.json`; n = 161, A = 6). The population MIC90 lies at or below U, and Panel-MIC gives `2 mg/L (95% interval 1 to 2 mg/L)`. In a report: MIC90 2 mg/L (95% interval 1 to 2 mg/L; n = 161). Keep the interval, because the decision rests on it: its upper end lies at or below U. Do not report 16 mg/L, the top of the panel, or ≤16 mg/L.

### Above the panel

Nalidixic acid (`outcome_above_spain_2016_NAL.json`; n = 161, A = 119). The MIC90 lies above the highest concentration tested. Report `>64 mg/L` with n, not 64 mg/L or a higher number. A panel reaching higher places MIC90 within it only if at least 111 of the 119 readings above 64 mg/L read at or below its highest concentration.

### Unresolved: too few isolates

Chloramphenicol in pork chops, NARMS 2007 (`outcome_too_few_narms_2007_CHL.json`; n = 33, no reading above 32 mg/L). Below 36 isolates no count on any panel can place MIC90 within the panel (72 for P95 and 368 for P99), so a wider panel will not help. Panel-MIC reports MIC90 as not determined, gives the sample value of the 33 isolates (8 mg/L) and asks for at least 3 more isolates, which are enough only if all of them read at or below U. Another way is to report MIC90 for a larger group, for example several years together; the result then describes that larger population. If you give the sample value in a report, say that it describes the isolates tested and not the population.

### Unresolved: readings above U

Ciprofloxacin (`outcome_readings_above_U_spain_2016_CIP.json`; n = 161, A = 19), the run shown above. Here 161 isolates are plenty, but too many grew at 16 mg/L. Report MIC90 as not determined. Retesting the 19 isolates on a panel that reaches higher places MIC90 within the panel if at least 11 of them read at or below its top. More isolates at the same share (11.8%, above the 10% limit for MIC90) would not place it within the panel; 1,255 isolates or more would show that it lies above.

### Unresolved because of unclear readings

Ethionamide, CRyPTIC laboratory 10 (`outcome_unclear_cryptic_ETH.json`; n = 767, A = 48, M = 50). The 48 definite readings above 8 mg/L are few enough on their own; the 50 unclear ones decide. Panel-MIC labels the result unresolved (readings above U), because unclear readings count against a decision until they are resolved. Report MIC90 as not determined, then re-read or retest those 50 isolates: MIC90 is within the panel if at most 12 of them read above 8 mg/L.

Whatever the outcome, give n and U with the result, and state the confidence level and any design effect in your methods. The text to paste at the end of each report does this for you.

## Isolates that cluster by farm or region

Isolates from the same farm, flock or region tend to resemble each other, so 100 isolates from five farms carry less information than 100 isolates from a hundred farms. Treated as independent, they make a decision look more certain than it is. The design effect D corrects the decision for this: n and the counts are divided by D when deciding whether the percentile is within the panel, and n and the readings above U by 1 + 1.2 (D − 1) when deciding whether it is above. In every clustered scenario checked for the article, this kept the chance of a wrong decision within what the confidence level allows. Type D in **Design effect, D** on the page, or add `--design-effect D` on the command line:

```sh
panel-mic analyse examples/json/outcome_within_spain_2016_STR.json --percentile 0.9 --design-effect 1.65
```

```text
...
  MIC90  2 mg/L (95% interval 1 to 4 mg/L)
    Decision: within the panel. With 95% confidence the population MIC90 lies
      at or below 16 mg/L, the highest concentration tested, so the panel can
      locate it: the sample value estimates it and the 95% interval bounds it.
    Check: with 161 isolates and design effect 1.65, MIC90 is within the panel
      if at most 6 read above or unclear at 16 mg/L; 6 did.
    Next step: none
...
```

At D = 1.65 the streptomycin MIC90 is still within the panel, but its interval widens to 1 to 4 mg/L; from D = 1.8 it is unresolved, and so it is at D = 3.69. At D = 1.65 the MIC90 of 161 isolates is within the panel when at most 6 readings are above or unclear at U, and above it when at least 28 are above U; at D = 3.69 the numbers are 1 and 35. The thresholds and the numbers of isolates in the next steps are still isolates to test, not effective isolates.

To estimate D, take the number of isolates nᵢ from each cluster i and the intra-cluster correlation ρ: D = 1 + (Σnᵢ²/n − 1)ρ. Twenty isolates from twenty farms give D = 1, and twenty from four farms, five from each, give D = 1 + 4ρ. In the NARMS retail-meat data of the article, clustering by state gave a median design effect of 1.65.

If you do not know ρ, raise D on the page until the decision changes. The largest D at which it still holds is the decision's margin against clustering. A larger D can only make a decision unresolved; it never moves a group between within the panel and above the panel. A decision that still holds at the largest D you find plausible will survive clustering of that size.

## Counts without readings

If you already have n, A and M of a group, for example from a published table, the page decides from the counts alone in **Counts of one group** and **Counts of many groups**. These sections have no readings, so they cannot give a sample value or an interval; everything else is as in the report.

### One group

Type n, A, M and U under **Counts of one group**. U and the group name are optional, but with U the results name the concentration. The results appear as you type.

![Counts of one group: the streptomycin group, 161 isolates, 6 of them above 16 mg/L](img/page_one_group.png)

Each row is one percentile. For streptomycin, MIC90 lies within the panel. The page does not see the readings, so instead of a value it says which readings to take: the sample MIC90 is the 145th of the 161 readings sorted from lowest to highest, and its 95% interval runs from the 137th to the 153rd ([METHOD.md](METHOD.md) gives the formula). For streptomycin this gives 2 mg/L (95% interval 1 to 2 mg/L); the section From readings does this for you. P95 is unresolved because 6 readings above 16 mg/L are too many for 161 isolates: retesting those 6 on a panel that reaches higher would settle it if at least 4 of them read at or below its top, and so would 1,265 isolates at the same share. P99 lies above the panel, and you report it as >16 mg/L.

The last two columns are the thresholds for this n. With 161 isolates, MIC90 stays within the panel while A + M is 8 or less, and it is above the panel once A reaches 25. "none" means that no count gives that decision at this n.

Below the table, the decision map puts the group on the map of the article:

![Decision maps for MIC90, P95 and P99 of the streptomycin group](img/page_map.png)

The horizontal axis is the number of isolates on a log scale, and the vertical axis is the readings above U or unclear per 100 isolates. The zone filled light blue-grey is within the panel, the light grey zone above it, and the white zone unresolved; the black dot is your group. The dotted line marks the fewest isolates that can ever place the percentile within the panel: 36 for MIC90, 72 for P95 and 368 for P99. In the P95 map the dashed line runs to where the same share of readings would end up with more isolates, at 1,265. If a group has unclear readings, a line runs down from the dot to an open circle at the share definitely above U. The percentile is then within the panel only if the dot is in the within zone, and above it only if the circle is in the above zone. The **y-axis** menu zooms in to 0 to 15%.

If a percentile is unresolved, a table under the result gives the probability that two, three or five times as many isolates in total would place it within the panel or above it. It is calculated from the share of the present readings and the variation of new ones, for independent isolates (D = 1). Fix the total before you test the added isolates.

**Copy link to this result** gives an address that reopens the page with the same numbers, handy for a lab notebook or an email to a colleague. **Print** prints the page.

### Many groups

A monitoring report has dozens of groups. Paste them under **Counts of many groups**, one per line, with the columns group, n, A, M and, if you have it, U in mg/L. The quickest way is to copy the block from a spreadsheet together with its header row:

```
group,n,A,M,U
STR Spain 2016,161,6,0,16
CIP Spain 2016,161,19,0,16
CHL pork 2007,33,0,0,32
```

Commas, semicolons and tabs all work as separators. With a header, the columns can come in any order; without one, they must come in the order above. Press **Decide**. To try it first, **Load the five example groups** fills in five groups of the article, one for each outcome.

![The five example groups pasted and decided](img/page_many_groups.png)

The summary at the top counts the groups with each outcome for each percentile. The table below it shows every group's decisions and the next step for MIC90. A line the page cannot read is listed with its line number and the reason, and the other lines are still decided.

**Copy table for Excel** and **Download CSV** give everything for all three percentiles, including the reporting phrases and next steps for P95 and P99. Further down the page, **Download thresholds (CSV)** gives the thresholds for every n from 1 to 5,000 at both confidence levels; the article lists selected rows. These sections take up to 5,000 isolates per group and one design effect per batch; run groups with different design effects as separate batches.

### Number of isolates for a new study

Enter the share of the population you expect to read above U, for example from earlier years, and choose the probability of the decision and the confidence. The table gives, for each percentile, the fewest isolates from which every larger number, up to 5,000, places it on its side of U with at least that probability. At a share of 3%, for example, 141 isolates place MIC90 within the panel with a probability of 90%. The numbers are for independent isolates. Fix the number before testing and apply the rule once, when all isolates have been tested.

## When a group is refused

A refused group stays in the report with "refused, no decision", and the other groups are still decided. Section 3 of the report lists every row that caused the refusal with its row number, column, the reading as written and what to do; the code is the `reason` in the results table, where a number after a colon counts the rows with that problem (for `INCONSISTENT_OR_MISSING_SECOND_COMPONENT` it is always 1).

| Reason | What it means | What to do |
|---|---|---|
| `UNPARSEABLE_READING` | a reading is not a number with an optional sign, unit or second component; it is ambiguous, like `1,024`; it looks like a date; or it lost its ≤ or ≥ sign when the file was saved | correct the reading ([how readings are read](#how-readings-are-read)) |
| `READING_NOT_ON_PANEL` | a reading is not one of the tested concentrations of its panel and drug | check the reading against the plate, and the concentrations declared for the panel |
| `PANEL_NOT_DECLARED` | the panel table has no row for this panel and drug | add it, with the names as in the readings, or name the panel of all rows with `--panel-name` |
| `INVALID_DECLARED_PANEL` | the declared concentrations are empty, are not numbers, lie outside 10⁻⁶ to 10⁶ mg/L, or are less than 1.15-fold apart | declare the concentrations as tested, lowest first |
| `concentrations must be nonempty, strictly increasing and distinct` | in a JSON panel file, the list is empty, out of order or repeats a value | list the concentrations from lowest to highest, once each |
| `INCONSISTENT_OR_MISSING_SECOND_COMPONENT` | in a combination, some readings have a second component and some do not, or they are not in one ratio | write every reading of the group the same way |
| `INVALID_SECOND_COMPONENT` | the second component of a combination is too large to use | correct the reading |
| `MISSING_SPECIES_OR_DRUG` | a row has no species or drug | fill it in or delete the row |
| `MISSING_STRATUM` | a row has an empty value in a `--by` column | fill it in or delete the row |
| `MISSING_UNIT` | with an isolate column, a row has no isolate identifier | fill it in or delete the row |
| `NO_READINGS` | every row of the group is empty or marked as missing | check the column of the readings |

On the page, a group of more than 5,000 isolates is refused with a message that sends it to the command line, and a group whose concentrations are not yet typed waits as refused until they are.

For example, a reading of 64 on a panel that stops at 32 mg/L gives, in section 3 of the report:

```
Salmonella, TET, panel CMV4AGNF: refused, no decision.
  Row 3, column mic: the reading "64" is not a concentration tested for TET on
  panel CMV4AGNF (4, 8, 16 and 32 mg/L). This panel stops at 32 mg/L: if the
  isolate grew in every well, the reading is >32 mg/L. Check the plate layout;
  the tested concentrations come from the layout, never from the readings.
  The other 2 rows of this group have no problem.
  Code: READING_NOT_ON_PANEL:1
```

### Problems that stop the run

Some problems concern the whole file or command, and stop the run with one line that names the file, row or option and says what to do, and exit code 2. Among them: the file cannot be found or is not a table Panel-MIC can read; a required column is missing; a column name appears twice; a row has more or fewer fields than there are column names; an option names a column that does not exist; `--wide` is given without `--drug-column`; a unit is not supported; a panel table has the same panel and drug twice; an output file already exists. Two examples:

```
Panel-MIC: --table results.tsv already exists, and Panel-MIC never overwrites a file. Choose a new name or move the old file.
Panel-MIC: --panel is not an option. Abbreviations are not accepted; did you mean --panels? Write the full option name.
```

Options must be written in full: version 3.0.0 accepted a shortened option such as `--panel` for `--panels`, version 3.1.0 does not, so that a new option can never change the meaning of an old command line.

## Reference

### Command-line options

`panel-mic --help` prints the same list with examples.

| Option | Use |
|---|---|
| `--panels FILE` | the panel table (CSV, TSV, TXT, `.xlsx`) or the JSON panel file; required for a table of readings |
| `--independent-isolates`, `--iid` | declares that the isolates are independent and representative; without it there is no decision. Panel-MIC does not check this. |
| `--isolate-column NAME` | counts each isolate once per group: the first row is kept, chosen before its reading is looked at, and later rows are listed under Notes. `--unit-column` is the same option. |
| `--by NAME` | splits groups by a further column; repeat for several (`--by source --by year`) |
| `--percentile P` | one percentile: `MIC90`, `90`, `90%` or `0.9`, `P95`, `P99` and others; repeat for several; by default MIC90, P95 and P99 |
| `--confidence C` | two-sided confidence, 95 (default) or 90; also written 95%, 90%, 0.95 or 0.9 |
| `--design-effect D` | corrects for clustered isolates, D from 1 to 100: n and the counts are divided by D for within the panel and by 1 + 1.2 (D − 1) for above the panel |
| `--panel-name NAME` | the readings have no panel column: all rows were tested on panel NAME; also for `template` |
| `--column ROLE=NAME` | the column of a role whose name is not recognised; ROLE is species, drug, panel or mic |
| `--mic-column NAME` | the column of the readings (the same as `--column mic=NAME`) |
| `--ignore-column NAME` | a column that takes no role; repeat for several |
| `--wide`, `--drug-column TET` | a table with one column per drug; one `--drug-column` per drug |
| `--sheet NAME` | the sheet of a workbook to read; by default the first sheet |
| `--report FILE.html` | writes the printable report |
| `--open` | opens the report in the browser when it is written |
| `--table FILE` | writes the results: `.xlsx` a workbook, `.csv` comma-separated, `.tsv` the table of version 3.0.0 |
| `--output FILE` | writes the text report, or with `--json` the full result, to a file; with `template`, the panel table |
| `--json` | the full result as JSON, including the readings of each group in every panel interval ([API.md](API.md)) |
| `--text` | the text report (the default) |
| `--version` | the version of Panel-MIC |

The commands are `analyse` (also `analyze`) for a table of readings or a JSON request, `template` for a panel table to fill in, `examples` to copy the example files, and `certify` for one percentile at one concentration from a JSON request ([API.md](API.md)).

### Columns of your table

| Column | Required | Accepted names (any case) | Content |
|---|---|---|---|
| species | yes | `species`, `organism` | the organism |
| drug | yes | `drug`, `antimicrobial`, `agent`, `antibiotic` | the drug, named as in the panel table |
| reading | yes | `mic`, `mic value`, `mic result`, `result`, each also with a unit such as `MIC (mg/L)`, `MIC mg/L`, `MIC (µg/mL)` or `mic_value` | the reading as printed |
| panel | recommended | `panel`, `plate` | the panel, named as in the panel table |
| isolate | recommended | any name, given with `--isolate-column` | the isolate identifier |
| grouping columns | optional | any names, given with `--by` | for example source or year |
| unit | optional | `mic_unit`, `mic_units`, `concentration_unit`, `unit`, `units` | mg/L, µg/mL, ug/mL or mcg/mL in every row |

Other columns are not used, and the report lists them. In a column name, underscores and brackets count as spaces. A column called exactly `mic` is taken before the other reading names; two other reading columns in one table are an error that names both.

### How readings are read

| Reading | Means |
|---|---|
| `0.5`, `0,5`, `0.5 mg/L` | an MIC of 0.5 mg/L, that is, above the next lower concentration and at most 0.5 |
| `<=0.25`, `≤0.25`, `=<0.25`, `<0.25` | at or below 0.25 mg/L; `<` is read as `<=` |
| `>16` | above 16 mg/L, and so above U when U is 16 |
| `>=16`, `≥16` | 16 mg/L or higher, and so unclear when U is 16 |
| `>8` on a panel whose U is 16 | above 8 mg/L, possibly at or below 16: unclear |
| `4/2` | a combination; the first component is read, and the second must be the same, or in the same ratio, in every reading of the group |
| empty, `NA`, `N/A`, `ND`, `NT`, `-`, `--`, `.`, `null`, `none`, `–`, `—` | no reading: left out of n and listed under Notes |
| `1,024`, `2.048` | refused: the comma or point could be a thousands separator |
| `?4`, `? 0.5` | refused: the ≤ or ≥ sign was lost, usually when the file was saved as plain CSV |
| `2026-04-02`, a date cell of a workbook | refused: the spreadsheet turned a reading such as 4/2 into a date |

A unit after the reading may be mg/L, µg/mL, ug/mL or mcg/mL; µg/mL and mg/L are the same.

### The panel table

| Column | Accepted names (any case) | Content |
|---|---|---|
| panel | `panel`, `plate` | the panel name as in the readings; empty, or no panel column, for readings without a panel column |
| drug | `drug`, `antimicrobial`, `agent`, `antibiotic` | the drug name as in the readings |
| concentrations | `concentrations`, `concentrations (mg/L)`, `concentrations mg/L`, `tested concentrations`, `tested concentrations (mg/L)` | the tested concentrations in mg/L, lowest first, separated by spaces or semicolons; a decimal comma is accepted |

Each panel and drug may appear once. Other columns, such as the readings and note columns of the template, are not read. In a workbook the sheet called Panels is read, or else the first sheet.

### Columns of the results table

`--table results.tsv` writes these columns, as version 3.0.0 did; `--table results.csv` and the Results sheet of the workbook have the same columns.

| Column | Content |
|---|---|
| `species`, `drug`, `panel` | the group |
| `strata` | the `--by` columns and their values, for example `{"source": "demo"}` |
| `n` | readings counted |
| `n_input_rows` | rows of the group in the table |
| `missing_readings` | rows without a reading, not counted in n |
| `duplicates_removed` | later rows of an isolate already counted (with `--isolate-column`); 0 without an isolate column, where repeated isolates are not checked |
| `status` | ANALYSED, IID_NOT_DECLARED or REFUSED |
| `reason` | why the group was refused |
| `iid_declared` | whether independence was declared |
| `quantile`, `p` | MIC90 and 0.9, P95 and 0.95, P99 and 0.99 |
| `threshold`, `unit` | U and its unit |
| `A`, `M`, `possible` | readings above U, unclear at U, and their sum A + M |
| `design_effect` | D, 1 unless `--design-effect` was given |
| `decision` | within the panel, above the panel or unresolved |
| `unresolved_type` | too few isolates or readings above U |
| `verdict` | the decision as a code: INSIDE, ABOVE or UNDECIDED |
| `report_as` | the phrase for the report, as on the calculator page |
| `next_step` | what would resolve the result, or none, as on the calculator page |
| `sample` | the sample percentile X(⌈np⌉), empty if an unclear reading could change it |
| `interval_lower`, `interval_upper` | the ends of its interval as panel labels (`>32` beyond a panel ending at 32), empty when an end is open |
| `p_above` | P(X ≥ A) for X ~ Binomial(n, 1 − p), computed exactly; the percentile is above the panel when this is below α (0.025 at two-sided 95%); empty when D > 1 |
| `p_inside` | P(X ≤ A + M), computed exactly; the percentile is within the panel when this is at most α; empty when D > 1 |
| `software_version` | the Panel-MIC version |

### The workbook

`--table results.xlsx`, and **Results as Excel workbook** on the page, write a workbook with five sheets:

| Sheet | Content |
|---|---|
| Report | one row per group and percentile: the value to report, the interval, the decision (filled as in the decision map), the next step, the "Report as" phrase and next step in full wording, and a line for a report |
| Distributions | the readings of each group at each tested concentration, with A and M; the first count of a row holds the readings at or below the lowest tested concentration |
| Results | the columns of the results table above, numbers as numbers |
| Problems | every problem row and every note, one per row, with what to do |
| About | the run (files, SHA-256, settings), the decisions, the work list, the methods sentence, the references and the terms |

## What changed in 3.1.4

- The reports, the page, the README and this guide name the article by its present title and no longer refer to its tables and figures by number. The lines marked "Table 4 wording" are now marked "Full wording", the two columns of the workbook end in "(full wording)", and the rule is called the top-well rule, as in the article. The five example files `table4_*.json` are now `outcome_*.json`.
- The page gives the number of isolates for a new study, and under an unresolved group the probability that more isolates decide it.
- The decisions, the thresholds, the sample values, the intervals and the next steps are those of 3.1.3.

## What changed in 3.1.3

- The README, which PyPI shows as the description of the package, names the article by its title. The decisions, the thresholds, the sample values, the intervals and every word of the report are those of 3.1.2.
- Python 3.14 is named among the supported versions.

## What changed in 3.1.2

- The text to paste names the article by its title. The decisions, the thresholds, the sample values, the intervals and every other word of the report are those of 3.1.1.

## What changed in 3.1.1

- The next step of a result above the panel says how many of the readings above U a panel reaching higher must place at or below its top before the percentile lies within it, for example at least 111 of 119. Version 3.1.0 said that only concentrations well above U would locate it, which the counts do not show: at the threshold of the decision, fewer than half of the readings above U may be enough. With fewer isolates than any group needs to be within the panel, it says that no panel can place the percentile within it. The lines that give these words are marked "Table 4 wording", and so are the two columns of the workbook that hold them.
- The next step at an unchanged share names a number of isolates N only if every larger group at that share gives the decision; 3.1.0 checked this only up to 5,000 isolates. `CHANGELOG.md` gives the details.
- The guide and the README describe Sensititre SWIN exports, and say that the error of a decision holds for a number of isolates fixed in advance.

## What changed in 3.1.0

The decisions and the thresholds are those of 3.0.0, and so are its words: a result within or above the panel is reported with the phrase of 3.0.0, and the lines marked "Version 3.0.0 wording" give the words of 3.0.0 where the report puts it differently. What changed is how the results are shown, how the input is given, and how problems are explained:

- One report, the same on the page and on the command line: a summary with the MIC90 of each group, an overview figure, a work list, one section per group with a figure, problems and notes, terms, text to paste.
- The page reads tables of MIC readings (section From readings), and the command line writes the report as HTML (`--report`) and the results as an Excel workbook or CSV (`--table`).
- Panels can be declared as a table, and `panel-mic template` writes one to fill in; `panel-mic examples` copies the example files.
- Title rows, semicolons, decimal commas and MIC column names with a unit are read; `--column`, `--mic-column`, `--ignore-column`, `--isolate-column`, `--panel-name`, `--confidence` and percentile names such as `MIC90` are new.
- Every problem names the file, row, column or option and says what to do.
- Five behaviours of 3.0.0 were corrected: exact p-values, the interval at n = 2 and 98% confidence, the rule for the separator of text files, complete reading of Excel sheets, and options written in full. `CHANGELOG.md` gives the details.

## Questions

**Why not simply check whether the sample MIC90 is at or below U?** A sample MIC90 can lie within the panel while the population MIC90 cannot be placed there with confidence. With 33 isolates and none above U the sample MIC90 is a tested concentration, yet 36 isolates are the fewest that can place the population MIC90 within the panel.

**Can I decide many drugs and groups at once?** Yes. Each group and percentile is decided on its own, without correction for multiple testing, as in a surveillance report that gives one value per drug.

**Does the MIC90 tell me susceptibility, an ECOFF or a treatment?** No. It describes the MICs of the population sampled. ECOFFs, susceptibility categories and treatment choices need other methods.

**Can I use 90% instead of 95%?** Yes, if your protocol says so. Choose 90% on the page, add `--confidence 90` on the command line, or set `alpha` to 0.05 in a JSON request or in Python ([API.md](API.md)). The fewest isolates then fall to 29 for MIC90, 59 for P95 and 299 for P99.

**Is my file sent anywhere?** No. The page computes everything in the browser and has no way to send data: its security policy blocks every network request, and it stores nothing. The command line works on your computer only.

**How do I show which file was analysed?** Keep the report with the data. Its header gives the SHA-256 of the readings and the panel file; the same file always gives the same SHA-256, and a changed file a different one. On Linux, `sha256sum FILE` computes it; in PowerShell, `Get-FileHash FILE`.
