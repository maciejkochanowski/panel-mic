// node tables.js PAGE.html INPUT.json: [{path, kind, sheet, accept}] -> the table as the page reads it: the column names,
// the rows below them ({number, values}), the row of the names, title rows, separator and sheets; or the error message.
// accept: 'long' (find the row of a long table's names), 'panels' (a panel table's), or none (row 1).
const fs = require('fs');
const { load } = require('./loader.js');
const { ctx, get } = load(process.argv[2]);
(async () => {
  const out = [];
  for (const c of JSON.parse(fs.readFileSync(process.argv[3], 'utf8'))) {
    try {
      const bytes = new Uint8Array(fs.readFileSync(c.path));
      const source = c.kind === 'xlsx' ? await ctx.readXlsx(bytes, c.sheet === undefined ? null : c.sheet, c.path) : ctx.readText(ctx.decodeText(bytes, c.path), c.path);
      const accept = c.accept === 'long' ? get('accepts(false, {}, [])') : c.accept === 'panels' ? get('panelAccept') : null;
      const t = ctx.tableWithHeader(source, accept);
      const rows = [];
      for (const r of t.rows) { if (r.error) throw r.error; rows.push({ number: r.number, values: r.values }); }
      out.push({ names: t.names, rows, header: t.header, title_rows: t.titleRows, separator: t.separator, sheet: t.sheet, sheetNames: t.sheetNames });
    } catch (e) { if (e.name !== 'PanelMICError') throw e; out.push({ error: e.message }); }
  }
  process.stdout.write(JSON.stringify(out));
})();
