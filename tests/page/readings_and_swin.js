// node readings_and_swin.js PAGE.html INPUT.json: the page's functions for written readings, rows without a reading and
// Sensititre SWIN exports on lists of inputs, for comparison with the package: {tokens: [text], decisions: [[n, a, m,
// p, alpha, d]], letters: [position], decode: [path], lines: [check], worst: [[k, results, alpha, d]], detect: [{path} |
// {text}], pasted: [{text, panels, options}], reports: [{path, panels, options, context}]} -> the same keys with the
// page's answers.
const fs = require('fs');
const { load } = require('./loader.js');
const { get } = load(process.argv[2]);
// functions and constants of the page's scripts (const declarations are not properties of the context)
const ctx = Object.fromEntries(['tokenKey', 'isMissing', 'parseReading', 'whyUnreadable', 'countDecision', 'worstCase', 'letters', 'swinDecode', 'swinDetect', 'swinRows',
  'missingLine', 'missingRowText', 'textSource', 'analyseReadings', 'columnsLine', 'reportModel', 'reportText', 'reportHTML', 'reportDocument',
  'leadTableText', 'pasteText', 'resultsXlsx', 'resultsCsvText'].map((name) => [name, get(name)]));
const input = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
const out = {};
const errorOf = (f) => { try { return f(); } catch (e) { if (e.name !== 'PanelMICError') throw e; return { error: e.message }; } };
// a written reading: its token key, whether it is missing, how it is read and why it cannot be
out.tokens = (input.tokens || []).map((t) => {
  const parsed = ctx.parseReading(t);
  return { key: ctx.tokenKey(t), missing: ctx.isMissing(t), parsed, why: !ctx.isMissing(t) && parsed === null ? ctx.whyUnreadable(t) : null };
});
out.decisions = (input.decisions || []).map(([n, a, m, p, alpha, d]) => ctx.countDecision(n, a, m, p, alpha, d));
out.letters = (input.letters || []).map((k) => ctx.letters(k));
out.decode = (input.decode || []).map((path) => ctx.swinDecode(new Uint8Array(fs.readFileSync(path))));
out.lines = (input.lines || []).map((check) => ({ line: ctx.missingLine(check), rows: check.results.map((r) => ctx.missingRowText(check, r)) }));
out.worst = (input.worst || []).map(([k, results, alpha, d]) => ctx.worstCase(k, results, alpha, d));
// whether a text is a SWIN export, and its layout, separator, first record and time column; or the whole-file error of
// its records (swinRows)
out.detect = (input.detect || []).map((c) => {
  const decoded = c.path !== undefined ? ctx.swinDecode(new Uint8Array(fs.readFileSync(c.path))) : { text: c.text, encoding: 'pasted' };
  const exp = decoded === null ? null : ctx.swinDetect(decoded.text, decoded.encoding);
  if (exp === null) return null;
  const read = errorOf(() => { const { rows, order } = ctx.swinRows(exp, 'file'); return { order, rows: rows.map(([number, , time, blocks, keys]) => [number, time, blocks, keys]) }; });
  return { encoding: exp.encoding, sep: exp.sep, first: exp.first, layout: exp.layout, time: exp.time, read };
});
// a text pasted on the page (a SWIN export pasted from its file): the analysis and the Columns line of the report
out.pasted = (input.pasted || []).map((c) => errorOf(() => {
  const details = {}, result = ctx.analyseReadings(ctx.textSource('pasted', null, c.text), c.panels, Object.assign({}, c.options, { details }));
  for (const cell of result.cells) delete cell.intervals;
  return { result, columns: ctx.columnsLine(details) };
}));
// every output of the report of a table (the context is the command line's, the reader the page's own)
out.reports = (input.reports || []).map((c) => errorOf(() => {
  const details = {}, result = ctx.analyseReadings(ctx.textSource(c.path, new Uint8Array(fs.readFileSync(c.path))), c.panels, Object.assign({}, c.options, { details }));
  const context = Object.assign({}, c.context, { reader: details }), model = ctx.reportModel(result, context);
  return { model, text: ctx.reportText(model), brief: ctx.reportText(model, true), html: ctx.reportHTML(model), document: ctx.reportDocument(model),
    lead: ctx.leadTableText(model), paste: ctx.pasteText(model), csv: ctx.resultsCsvText(result), xlsx: Buffer.from(ctx.resultsXlsx(result, model, context)).toString('base64') };
}));
process.stdout.write(JSON.stringify(out));
