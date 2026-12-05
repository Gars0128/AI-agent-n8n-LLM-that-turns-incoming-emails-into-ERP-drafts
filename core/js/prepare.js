// Stage "checks" + the first half of "act": run the capsule's checks on one email, then map it onto the target document.
// CFG (injected by core/pipeline.py): { checks, vars, map, dedupe, texts, nodes: { extract, lookup: {name: node}, io: {name: node} } }
// texts: capsule templates an adapter needs as plain strings (e.g. the hold comment).
const email = $('Received').first().json;
let x = {};
if (CFG.nodes.extract) {
  const ie = $(CFG.nodes.extract).first().json;
  if (!ie.output) throw new Error('extraction failed: ' + JSON.stringify(ie.error || ie).slice(0, 300));
  x = ie.output;
}
const ctx = {
  email: { ...email, sender_name: String(email.sender || '').split('@')[0],
           text: email.body + (email.pdf_text ? '\n\n--- PDF ---\n' + email.pdf_text : '') },
  x, flags: [], holds: [], notes: [],
  lookup: name => $(CFG.nodes.lookup[name]).first().json.data || [],
  io: name => $(CFG.nodes.io[name]).first().json,
};
for (const c of CFG.checks) CHECKS[c.use](ctx, c);
ctx.hold = ctx.holds.length > 0;
ctx.hold_reason = ctx.holds.join('; ');
for (const [k, v] of Object.entries(CFG.vars)) ctx[k] = mapValue(v, ctx);

const { lookup, io, ...keep } = ctx;
const texts = Object.fromEntries(Object.entries(CFG.texts).map(([k, t]) => [k, interpolate(t, ctx)]));
return [{ json: { doc: mapValue(CFG.map, ctx), dedupe: CFG.dedupe && mapValue(CFG.dedupe, ctx), texts, ctx: keep } }];
