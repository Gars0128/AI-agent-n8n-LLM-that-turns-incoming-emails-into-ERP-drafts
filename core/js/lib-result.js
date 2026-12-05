// Shared result shape for every type + reply drafts (a human sends them). Needs lib-map.js.

// Target errors arrive as escaped JSON inside n8n's error: keep only the human sentence.
function errText(x) {
  const s = (typeof x === 'string' ? x : JSON.stringify(x || 'unknown error'))
    .replace(/\\+n/g, ' ').replace(/\\/g, '').replace(/<[^>]*>/g, '');
  const m = s.match(/(?:ValidationError|Exception|Error): ([^"]+)/);
  return (m ? m[1] : s).trim().slice(0, 400);
}

// templates: { lang: "text with {doc} and {x.field}" } from the capsule's replies file, or null.
function reply(templates, lang, subject, ctx) {
  if (!templates) return null;
  const t = templates[lang] || templates.en || Object.values(templates)[0];
  return { subject: /^(re|aw|odp):/i.test(subject || '') ? subject : `Re: ${subject || ''}`, body: interpolate(t, ctx) };
}

function result(f) {
  const ctx = $('Received').first().json;
  return [{ json: {
    message_id: ctx.message_id, source: ctx.source, sender: ctx.sender, thread_id: ctx.thread_id || null,
    status: f.status, erp_doc: f.erp_doc || null, note: f.note || null, nip: f.nip || null, iban: f.iban || null,
    reply_subject: f.reply ? f.reply.subject : null, reply_body: f.reply ? f.reply.body : null,
    reply_draft: false, duration_ms: Date.now() - ctx.t0,
  } }];
}
