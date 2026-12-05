// Input is the new lead from "Create Lead", or the "Find lead" result when the sender already is a lead.
const cls = $('Log classification').first().json;
const res = $input.first().json;
const answer = doc => reply('INQUIRY', cls.language, cls.subject, { doc });
if (Array.isArray(res.data)) {
  const doc = res.data[0].name;
  // shortcut: the inquiry is not appended to an existing lead; add a CRM Note here when sales asks for it.
  return result({ status: 'draft_created', erp_doc: `Lead ${doc}`, note: 'existing lead, inquiry not added to its notes', reply: answer(doc) });
}
const doc = res.data && res.data.name;
if (!doc) return result({ status: 'error', note: errText(res.error || res) });
return result({ status: 'draft_created', erp_doc: `Lead ${doc}`, reply: answer(doc) });
