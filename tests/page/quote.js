// node quote.js PAGE.html INPUT.json: {values: [text], options: [[option, text]], commands: [command]} -> the page's
// shellQuote of each value, shellOption of each pair and the "To reproduce" line (reproduceLine) of each command
const fs = require('fs');
const { load } = require('./loader.js');
const { ctx, get } = load(process.argv[2]);
const input = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
const shellOption = get('shellOption');
process.stdout.write(JSON.stringify({
  quote: input.values.map((v) => ctx.shellQuote(v)),
  option: input.options.map(([option, v]) => shellOption(option, v)),
  lines: input.commands.map((c) => ctx.reproduceLine(c)),
}));
