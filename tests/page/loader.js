// Load the pure blocks of the calculator page into a Node vm context, without a DOM.
const fs = require('fs'), vm = require('vm');

function blocks(htmlPath) {
  const html = fs.readFileSync(htmlPath, 'utf8');
  const pick = (re, what) => { const m = html.match(re); if (!m) throw new Error('missing in the page: ' + what); return m[1]; };
  const out = {
    html,
    rule: pick(/<script id="rule">([\s\S]*?)<\/script>/, 'rule block'),
    planning: pick(/<script id="planning">([\s\S]*?)<\/script>/, 'planning block'),
    helpers: pick(/<script>\n(const \$ = \(id\)[\s\S]*?)\/\/ ---------- decision map/, 'helper slice'),
    shared: pick(/<script id="shared" type="application\/json">([\s\S]*?)<\/script>/, 'shared data'),
    readings: pick(/<script id="readings">([\s\S]*?)<\/script>/, 'readings block'),
  };
  const report = html.match(/<script id="report">([\s\S]*?)<\/script>/);
  out.report = report ? report[1] : null;
  return out;
}

function load(htmlPath) {
  const b = blocks(htmlPath);
  const ctx = { TextDecoder, TextEncoder, DecompressionStream, console };
  vm.createContext(ctx);
  vm.runInContext(b.rule, ctx, { filename: 'page-rule.js' });
  vm.runInContext(b.planning, ctx, { filename: 'page-planning.js' });
  vm.runInContext(b.helpers, ctx, { filename: 'page-helpers.js' });
  vm.runInContext('const SHARED = JSON.parse(' + JSON.stringify(b.shared) + ');', ctx);
  vm.runInContext(b.readings, ctx, { filename: 'page-readings.js' });
  if (b.report !== null) vm.runInContext(b.report, ctx, { filename: 'page-report.js' });
  return { ctx, blocks: b, get: (expr) => vm.runInContext(expr, ctx) };
}

module.exports = { blocks, load };
