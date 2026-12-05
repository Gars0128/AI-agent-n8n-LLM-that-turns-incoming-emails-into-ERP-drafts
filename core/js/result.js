// Stage "act" outcome -> one log row. Status: error > on_hold > draft_needs_check > draft_created; no act = review.
// CFG: { act, doc_label, id_path, reply, nodes: { prepare, find, create } }
const cls = $('Log classification').first().json;
if (!CFG.act) return result({ status: cls.status, note: `${cls.type || 'unclassified'} (confidence ${cls.confidence ?? '-'}): ${cls.reason}` });

const prep = $(CFG.nodes.prepare).first().json;
if (prep.error) return result({ status: 'error', note: errText(prep.error) });
const ctx = prep.ctx;
const found = CFG.nodes.find ? ($(CFG.nodes.find).first().json.data || [])[0] : null;
const res = found ? null : $(CFG.nodes.create).first().json;
const id = found ? found.name : get(res, CFG.id_path);
if (!id) return result({ status: 'error', note: errText(res.error || res), nip: ctx.nip, iban: ctx.iban });

const note = [ctx.hold && `HOLD: ${ctx.hold_reason}`, ...ctx.flags, found && 'already exists, not updated', ...ctx.notes]
  .filter(Boolean).join('; ');
return result({
  status: ctx.hold ? 'on_hold' : ctx.flags.length ? 'draft_needs_check' : 'draft_created',
  erp_doc: `${CFG.doc_label} ${id}`, note, nip: ctx.nip, iban: ctx.iban,
  reply: reply(CFG.reply, cls.language, cls.subject, { ...ctx, doc: id }),
});
