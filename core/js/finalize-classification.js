// CFG: { threshold, capsule } — below the threshold a human reviews the email.
const src = $('Received').first().json;
const o = $input.first().json.output;
const ok = !!(o && o.type);
const confidence = ok ? Number(o.confidence) : null;
return [{ json: {
  message_id: src.message_id, capsule: CFG.capsule, source: src.source, received_at: src.received_at || null,
  sender: src.sender, subject: src.subject, has_pdf: !!src.pdf_text,
  type: ok ? o.type : null, confidence, language: ok ? o.language : null,
  reason: ok ? o.reason : String(JSON.stringify($input.first().json.error || 'no classifier output')).slice(0, 500),
  expected_type: src.expected_type, status: !ok ? 'error' : (o.type === 'OTHER' || confidence < CFG.threshold) ? 'needs_review' : 'classified',
  duration_ms: Date.now() - src.t0,
} }];
