// node paneltable.js PAGE.html INPUT.json: [{path, kind, sheet}] -> panelsFromTable of the file, or the error (the
// file named by its path, as the command line names it)
const fs = require('fs');
const { load } = require('./loader.js');
const { ctx } = load(process.argv[2]);
(async () => {
  const out = [];
  for (const c of JSON.parse(fs.readFileSync(process.argv[3], 'utf8'))) {
    try {
      const bytes = new Uint8Array(fs.readFileSync(c.path));
      const t = c.kind === 'xlsx' ? await ctx.readXlsx(bytes, c.sheet === undefined ? null : c.sheet, c.path) : ctx.readText(ctx.decodeText(bytes, c.path), c.path);
      out.push({ panels: ctx.panelsFromTable(t) });
    } catch (e) { if (e.name !== 'PanelMICError') throw e; out.push({ error: e.message }); }
  }
  process.stdout.write(JSON.stringify(out));
})();
