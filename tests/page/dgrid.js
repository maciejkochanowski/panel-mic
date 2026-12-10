// node dgrid.js PAGE.html INPUT.json: [d, ...] -> for each d, the within and above thresholds of the page for n = 1 to 5000, six (p, alpha) pairs
const fs = require('fs');
const { load } = require('./loader.js');
const { ctx } = load(process.argv[2]);
const out = {};
for (const d of JSON.parse(fs.readFileSync(process.argv[3], 'utf8'))) {
  for (const alpha of ['0.025', '0.05']) for (const p of [0.9, 0.95, 0.99]) {
    const t = ctx.table(p, alpha, d);
    out[p + '|' + alpha + '|' + d] = { within: Array.from(t.within).slice(1), above: Array.from(t.above).slice(1) };
  }
}
process.stdout.write(JSON.stringify(out));
