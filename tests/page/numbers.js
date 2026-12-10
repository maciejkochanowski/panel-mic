// node numbers.js PAGE.html INPUT.json: [["rat", N, D], ["exact", n, above, possible, p], ["sha", hexBytes]] -> the page's values
const fs = require('fs');
const { load } = require('./loader.js');
const { ctx } = load(process.argv[2]);
const out = JSON.parse(fs.readFileSync(process.argv[3], 'utf8')).map(([kind, ...a]) => {
  if (kind === 'rat') return ctx.ratToDouble(BigInt(a[0]), BigInt(a[1]));
  if (kind === 'exact') return ctx.exactTails(a[0], a[1], a[2], a[3]);
  if (kind === 'sha') return ctx.sha256Hex(Uint8Array.from(Buffer.from(a[0], 'hex')));
  throw new Error('unknown kind ' + kind);
});
process.stdout.write(JSON.stringify(out, (k, v) => (typeof v === 'number' && !Number.isFinite(v) ? String(v) : v)));
