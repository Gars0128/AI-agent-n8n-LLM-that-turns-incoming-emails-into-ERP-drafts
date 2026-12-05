const cls = $('Log classification').first().json;
const build = $('Build Sales Order').first().json;
const res = $('Create Sales Order').first().json;
const doc = res.data && res.data.name;
if (!doc) return result({ status: 'error', note: errText(build.error || res.error || res) });
const ref = build.so.po_no;
return result({
  status: build.flags.length ? 'draft_needs_check' : 'draft_created', erp_doc: `Sales Order ${doc}`,
  note: build.flags.join('; ') || null, reply: reply('ORDER', cls.language, cls.subject, { doc, ref }),
});
