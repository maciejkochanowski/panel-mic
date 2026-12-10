// node identity.js PAGE.html INPUT.json: [{table: {path, file, kind}, panels: {path, file, kind}, options, context}]
// -> for each run, what the page gives for the file of readings and the panel declaration opened in it: the report
// model, the report text (also brief), the saved HTML report, the results as CSV and TSV and the workbook (base64), or
// the error message. The page reads the panel declaration as its "Open a panel table" does (JSON, a panel table, or the
// sheet Panels of a workbook) and hashes both files itself; the rest of the context is the command line's for the same
// run, without `reader`, which the page takes from its own reader.
const fs = require('fs');
const { load } = require('./loader.js');
const { ctx, get } = load(process.argv[2]);
const SHARED = get('SHARED'), casefold = get('casefold');

async function readings(t, bytes) {
  return t.kind === 'xlsx' ? ctx.readXlsx(bytes, null, t.file) : ctx.textSource(t.file, bytes);
}
// as loadPanelFile of the page
async function panelsOf(p) {
  const bytes = new Uint8Array(fs.readFileSync(p.path));
  let panels;
  if (/\.json$/i.test(p.file)) panels = ctx.readJsonFile(bytes, p.file);
  else if (p.kind === 'xlsx') {
    let book = await ctx.readXlsx(bytes, null, p.file);
    const named = book.sheetNames.find((n) => casefold(n) === casefold(SHARED.PANEL_TEMPLATE.sheet));
    if (named !== undefined && named !== book.sheet) book = await ctx.readXlsx(bytes, named, p.file);
    panels = ctx.panelsFromTable(book);
  } else panels = ctx.panelsFromTable(ctx.readText(ctx.decodeText(bytes, p.file), p.file));
  ctx.normalisePanels(panels);
  return { panels, sha256: ctx.sha256Hex(bytes) };
}

(async () => {
  const out = [];
  for (const c of JSON.parse(fs.readFileSync(process.argv[3], 'utf8'))) {
    try {
      const declared = await panelsOf(c.panels);
      const bytes = new Uint8Array(fs.readFileSync(c.table.path));
      const sha256 = ctx.sha256Hex(bytes);
      const source = await readings(c.table, bytes);
      const details = {};
      const result = ctx.analyseReadings(source, declared.panels, Object.assign({}, c.options, { sha256, details }));
      const reader = Object.assign({}, details);
      delete reader.table; delete reader.names;
      const context = Object.assign({}, c.context, {
        reader,
        readings: Object.assign({}, c.context.readings, { sha256 }),
        panels: Object.assign({}, c.context.panels, { sha256: declared.sha256 }),
        declared: Object.entries(declared.panels).flatMap(([p, drugs]) => Object.keys(drugs).map((d) => [p, d])),
      });
      const model = ctx.reportModel(result, context);
      out.push({
        model, text: ctx.reportText(model), brief: ctx.reportText(model, true), document: ctx.reportDocument(model),
        csv: ctx.resultsCsvText(result), tsv: ctx.resultsTsvText(result), xlsx: Buffer.from(ctx.resultsXlsx(result, model, context)).toString('base64'),
        invalid: result.cohorts_invalid, groups: model.groups.length,
      });
    } catch (e) { out.push(e.name === 'PanelMICError' ? { error: e.message } : { crash: String(e && e.stack || e) }); }
  }
  process.stdout.write(JSON.stringify(out));
})();
