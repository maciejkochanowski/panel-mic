// node panelsave.js PAGE.html INPUT.json: [{rows: [[panel, drug, concentrations, readings], ...], date}] -> the panel
// table the page saves from step 3: the CSV text (panelsCsvText) and the workbook (panelsXlsx) as base64.
const fs = require('fs');
const { load } = require('./loader.js');
const { ctx } = load(process.argv[2]);
const out = JSON.parse(fs.readFileSync(process.argv[3], 'utf8')).map((c) => ({
  csv: ctx.panelsCsvText(c.rows),
  xlsx: Buffer.from(ctx.panelsXlsx(c.rows, c.date)).toString('base64'),
}));
process.stdout.write(JSON.stringify(out));
