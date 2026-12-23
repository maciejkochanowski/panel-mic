// Run the rule script of the calculator page (S1 File) in Node on a list of cases; write its answers as JSON.
// Usage: node check_page.js PAGE.html CASES.json OUT.json   (cases: [n, A, M, p, alpha]; an optional fourth file
// PLAN.json holds {isolates: [[share, p, alpha, probability]], more: [[n, A, M, N, p, alpha]]} for the planning functions)
const fs = require('fs'), vm = require('vm');
const html = fs.readFileSync(process.argv[2], 'utf8');
const code = html.match(/<script id="rule">([\s\S]*?)<\/script>/)[1];
const ctx = {}; vm.createContext(ctx);
vm.runInContext(code + '\nthis.advice = advice; this.checkCounts = checkCounts; this.planned = isolatesPlanned; this.more = chancesWithMore; this.selfCheck = selfCheck; this.T = THRESHOLDS;', ctx);
const cases = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
const out = cases.map(([n, a, m, p, alpha]) => {
  if (ctx.checkCounts(n, a, m) !== null) return null;
  const r = ctx.advice(n, a, m, p, String(alpha));
  return [r.decision, r.type, r.reread, r.extra, r.wider, r.shareWithin, r.shareAbove];
});
let planning = null;
if (process.argv[5]) {
  const q = JSON.parse(fs.readFileSync(process.argv[5], 'utf8'));
  planning = { isolates: q.isolates.map(([t, p, al, g]) => ctx.planned(t, p, String(al), g)),
               more: q.more.map(([n, a, m, N, p, al]) => { const c = ctx.more(n, a, m, N, p, String(al)); return [c.within, c.above]; }) };
}
fs.writeFileSync(process.argv[4], JSON.stringify({ planning, n_max: ctx.T.n_max, version: ctx.T.panel_mic_version, self_check: ctx.selfCheck(), answers: out }));
console.log('cases', cases.length);
