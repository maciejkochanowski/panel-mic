// node thresholds.js PAGE.html: within and above thresholds for n = 1 to 5000, every percentile and level; the self-check
const { load } = require('./loader.js');
const { ctx, get } = load(process.argv[2]);
const out = { selfCheck: get('selfCheck()'), series: {} };
for (const alpha of ['0.025', '0.05']) for (const p of [0.9, 0.95, 0.99]) {
  const w = [], b = [];
  for (let n = 1; n <= 5000; n++) {
    const t = ctx.thresholds(n, p, alpha);
    w.push(t.within === null ? -1 : t.within);
    b.push(t.above === null ? n + 1 : t.above);
  }
  out.series[p + '|' + alpha] = { within: w, above: b };
}
process.stdout.write(JSON.stringify(out));
