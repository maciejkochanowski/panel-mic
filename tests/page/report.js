// node report.js PAGE.html INPUT.json: [{table: {path, kind, sheet}, panels, options, context}] -> for each: the report
// model of the page (reportModel), its text, HTML fragment and document, or the error message. The context is the
// command line's for the same run without `reader`, which the page takes from its own reader.
const fs = require('fs');
const { load } = require('./loader.js');
const { ctx } = load(process.argv[2]);
(async () => {
  const out = [];
  for (const c of JSON.parse(fs.readFileSync(process.argv[3], 'utf8'))) {
    try {
      const bytes = new Uint8Array(fs.readFileSync(c.table.path));
      const t = c.table.kind === 'xlsx' ? await ctx.readXlsx(bytes, c.table.sheet === undefined ? null : c.table.sheet, c.table.file) : ctx.textSource(c.table.file, bytes);
      const details = {};
      const result = ctx.analyseReadings(t, c.panels, Object.assign({}, c.options, { details }));
      const context = Object.assign({}, c.context, { reader: details });
      const model = ctx.reportModel(result, context);
      out.push({ model, text: ctx.reportText(model), brief: ctx.reportText(model, true), html: ctx.reportHTML(model), document: ctx.reportDocument(model), lead: ctx.leadTableText(model), paste: ctx.pasteText(model),
        xlsx: c.xlsx ? Buffer.from(ctx.resultsXlsx(result, model, context)).toString('base64') : null });
    } catch (e) { if (e.name !== 'PanelMICError') throw e; out.push({ error: e.message }); }
  }
  process.stdout.write(JSON.stringify(out));
})();
