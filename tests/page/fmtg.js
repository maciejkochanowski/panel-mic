// node fmtg.js PAGE.html INPUT.json: [[bits, prec], ...] -> [fmtG text, pyRepr text] of the double with those bits
const { load } = require('./loader.js');
const { ctx } = load(process.argv[2]);
const cases = JSON.parse(require('fs').readFileSync(process.argv[3], 'utf8'));
process.stdout.write(JSON.stringify(cases.map(([bits, prec]) => {
  const view = new DataView(new ArrayBuffer(8));
  view.setBigUint64(0, BigInt(bits));
  const x = view.getFloat64(0);
  return [ctx.fmtG(x, prec), ctx.pyRepr(x)];
})));
