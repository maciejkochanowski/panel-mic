// node analyse.js PAGE.html INPUT.json: [{table: {path, kind, sheet}, panels, panelsTable, options}]
// -> analyseReadings result, its CSV lines and texts, the columns not used and the isolate hints of the reader, or the
// error message. The file is named by its path, as the command line names it; a text file is opened as the page opens it
// (textSource), so a Sensititre SWIN export is read too.
const fs = require('fs');
const { load } = require('./loader.js');
const { ctx } = load(process.argv[2]);
async function source(t) {
  const bytes = new Uint8Array(fs.readFileSync(t.path));
  if (t.kind === 'xlsx') return ctx.readXlsx(bytes, t.sheet === undefined ? null : t.sheet, t.path);
  return ctx.textSource(t.path, bytes);   // as the page opens a text file: a SWIN export is found when read
}
(async () => {
  const out = [];
  for (const c of JSON.parse(fs.readFileSync(process.argv[3], 'utf8'))) {
    try {
      const t = await source(c.table);
      const panels = c.panelsTable ? ctx.panelsFromTable(await source(c.panelsTable)) : c.panels;
      const details = {};
      const result = ctx.analyseReadings(t, panels, Object.assign({}, c.options || {}, { details }));
      for (const cell of result.cells) delete cell.intervals;
      out.push({ result, csv: ctx.resultsCsvLines(result), csvText: ctx.resultsCsvText(result), tsvText: ctx.resultsTsvText(result),
        unused: details.unused, isolate_hints: details.isolate_hints });
    } catch (e) { if (e.name !== 'PanelMICError') throw e; out.push({ error: e.message }); }
  }
  process.stdout.write(JSON.stringify(out));
})();
