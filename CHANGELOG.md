# Changes

## 3.0.0

First public release, the software of the article "Counts at the highest tested concentration show whether MIC90 lies within the dilution panel and whether more isolates or wider panels help".

- Two commands: `analyse` (MIC90, P95 and P99 of laboratory tables or JSON requests) and `certify` (one percentile at one tested concentration). Python API: `Reference`, `report`, `certify`, `n_zero`.
- `analyse` reports each percentile with the decision of the counting rule and its type, the reporting phrase and the next step worded as in Table 4 of the article and on the calculator page, and the sample value with its distribution-free 95% interval.
- Empty and missing readings in laboratory tables are left out of n and counted separately.
- The calculator page of the article (`docs/index.html`, served by GitHub Pages) and its builder (`tools/build_page.py`). The page accepts decimal commas and units in U and spaces as thousands separators in counts.
- A user guide, `docs/GUIDE.md`, from the readings to the report on the page and the command line, with the output columns and the reasons for refused groups; the tests check its commands, tables, images and links. `tools/guide_images.py` makes its figure and screenshots. A wide-format example table, `examples/lab/wide_readings.csv`. All command-line options have help texts.
- A design effect for clustered isolates (`--design-effect`, the `design_effect` parameter and a field on the calculator page): n and the counts are divided by D for "within the panel", and n and the readings above U by 1 + 1.2 (D − 1) for "above the panel"; D = 1 is the exact rule and the correction is continuous in D. The factor 1.2 is the smallest value on a 0.1 grid for which the exact error stays at or below the nominal level in the clustered scenarios evaluated (S4 Appendix of the article). The numbers of isolates in the next steps remain isolates to test.
- The next step for a group with too few isolates says that the fewest added isolates are enough only if all of them read at or below U.
- `docs/METHOD.md` states the rule, the minimum numbers of isolates, the interval and the assumptions. Tests compare the rule with a separate Clopper-Pearson implementation for every n from 1 to 1,000, the page's stored thresholds with the package, and the interval with the decision; a workflow runs them on Linux, Windows and macOS with Python 3.11 to 3.13.

Development versions 1.0.0 to 2.1.1 were not released. Their planning, panel-design, plot and grouped-input functions are not part of Panel-MIC. The decisions of the counting rule are those of 2.1.1.
