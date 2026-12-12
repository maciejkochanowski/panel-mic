// The calculator page's thresholds for design effects D > 1, for every n of the page, run in Node.
// Usage: node check_deff.js PAGE.html OUT.json D1 D2 ...
const fs = require('fs'), vm = require('vm');
const html = fs.readFileSync(process.argv[2], 'utf8');
const rule = html.match(/<script id="rule">([\s\S]*?)<\/script>/)[1];
const ctx = {}; vm.createContext(ctx);
vm.runInContext(rule + '\nthis.table = table; this.T = THRESHOLDS;', ctx);
const out = {};
for (const d of process.argv.slice(4).map(Number)) for (const alpha of ['0.025', '0.05']) for (const p of [0.9, 0.95, 0.99]) {
  const t = ctx.table(p, alpha, d);
  out[p + '|' + alpha + '|' + d] = { n0: t.n0, within: Array.from(t.within).slice(1), above: Array.from(t.above).slice(1) };
}
fs.writeFileSync(process.argv[3], JSON.stringify({ n_max: ctx.T.n_max, version: ctx.T.panel_mic_version, tables: out }));
console.log('tables', Object.keys(out).length);
