const cls = $('Log classification').first().json;
const res = $('Create Issue').first().json;
const doc = res.data && res.data.name;
if (!doc) return result({ status: 'error', note: errText(res.error || res) });
return result({ status: 'draft_created', erp_doc: `Issue ${doc}`, reply: reply('COMPLAINT', cls.language, cls.subject, { doc }) });
