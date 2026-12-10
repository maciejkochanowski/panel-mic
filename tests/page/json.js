// node json.js PAGE.html INPUT.json: [{path, file}] -> for each JSON panel file, what the page's reader gives (as
// "Open a panel table" reads a .json file): the value, or the message.
const fs = require('fs');
const { load } = require('./loader.js');
const { ctx } = load(process.argv[2]);
const out = [];
for (const c of JSON.parse(fs.readFileSync(process.argv[3], 'utf8'))) {
  try { out.push({ value: ctx.readJsonFile(new Uint8Array(fs.readFileSync(c.path)), c.file) }); }
  catch (e) { if (e.name !== 'PanelMICError') throw e; out.push({ error: e.message }); }
}
process.stdout.write(JSON.stringify(out));
