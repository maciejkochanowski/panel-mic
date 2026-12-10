// node words.js PAGE.html INPUT.json [OTHER.html]: [{n, a, m, p, name, alpha, u, d, values}] -> report, next step, decision and type of words()
// from the page, and from OTHER (the 3.0.0 page) when given
const fs = require('fs');
const { load } = require('./loader.js');
const cases = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
function run(page) {
  const { ctx } = load(page);
  return cases.map((c) => {
    const r = c.values === undefined || c.values === null ? ctx.words(c.n, c.a, c.m, c.p, c.name, c.alpha, c.u, c.d) : ctx.words(c.n, c.a, c.m, c.p, c.name, c.alpha, c.u, c.d, c.values);
    return { report: r.report, next: r.next, decision: r.decision, type: r.type };
  });
}
const result = { page: run(process.argv[2]) };
if (process.argv[4]) {
  // the 3.0.0 page has no readings block; load its rule block and helper slice only
  const vm = require('vm');
  const html = fs.readFileSync(process.argv[4], 'utf8');
  const ctx = {};
  vm.createContext(ctx);
  vm.runInContext(html.match(/<script id="rule">([\s\S]*?)<\/script>/)[1], ctx);
  vm.runInContext(html.match(/<script>\n(const \$ = \(id\)[\s\S]*?)\/\/ ---------- decision map/)[1], ctx);
  result.old = cases.map((c) => { const r = ctx.words(c.n, c.a, c.m, c.p, c.name, c.alpha, c.u, c.d); return { report: r.report, next: r.next, decision: r.decision, type: r.type }; });
}
process.stdout.write(JSON.stringify(result));
