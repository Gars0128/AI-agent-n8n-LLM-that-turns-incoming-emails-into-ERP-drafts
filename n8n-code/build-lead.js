const ie = $('Extract inquiry').first().json;
const o = ie.output || {};
const ctx = $('Received').first().json;
return [{ json: { lead: {
  first_name: o.contact_name || ctx.sender.split('@')[0],
  company_name: o.company_name || null,
  email_id: ctx.sender,
  notes: [{ note: `${o.summary_pl || ''}\n\n--- ${ctx.subject} ---\n${ctx.body}`.slice(0, 5000) }],
} } }];
