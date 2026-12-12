// Run the calculator page's rule script and its reporting phrases (function words) in Node on a list of cases.
// Usage: node check_words.js PAGE.html CASES.json OUT.json   (cases: [n, A, M, p, alpha, U] or [n, A, M, p, alpha, U, D])
const fs = require('fs'), vm = require('vm');
const html = fs.readFileSync(process.argv[2], 'utf8');
const rule = html.match(/<script id="rule">([\s\S]*?)<\/script>/)[1];
const i = html.indexOf('const $ = (id)'), j = html.indexOf('// ---------- decision map');
if (i < 0 || j < i) throw new Error('reporting script not found');
const ctx = {}; vm.createContext(ctx);
vm.runInContext(rule + '\n' + html.slice(i, j) + '\nthis.words = words; this.checkCounts = checkCounts; this.T = THRESHOLDS;', ctx);
const cases = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
const names = { 0.9: 'MIC90', 0.95: 'P95', 0.99: 'P99' };
const out = cases.map(([n, a, m, p, alpha, u, d]) => {
  if (ctx.checkCounts(n, a, m) !== null) return null;
  const r = ctx.words(n, a, m, p, names[p], String(alpha), u, d === undefined ? 1 : d);
  return [r.decision, r.type, r.report, r.next];
});
fs.writeFileSync(process.argv[4], JSON.stringify({ n_max: ctx.T.n_max, version: ctx.T.panel_mic_version, answers: out }));
console.log('cases', cases.length);
