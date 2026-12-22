// node planning.js PAGE.html CASES.json: isolatesPlanned and chancesWithMore of the page for the cases
const fs = require('fs'), { load } = require('./loader.js');
const { ctx } = load(process.argv[2]);
const cases = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
process.stdout.write(JSON.stringify({
  planned: cases.planned.map((c) => ctx.isolatesPlanned(c.share, c.p, c.alpha, c.target)),
  more: cases.more.map((c) => ctx.chancesWithMore(c.n, c.a, c.m, c.total, c.p, c.alpha)),
}));
