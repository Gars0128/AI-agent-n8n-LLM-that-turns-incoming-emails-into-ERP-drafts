const chk = $('Check invoice').first().json;
const res = $('Create Purchase Invoice').first().json;
const doc = res.data && res.data.name;
if (!doc) return result({ status: 'error', note: errText(chk.error || res.error || res), nip: chk.nip, iban: chk.nrb });
return result({
  status: chk.reasons.length ? 'on_hold' : 'draft_created', erp_doc: `Purchase Invoice ${doc}`,
  note: chk.reasons.length ? 'HOLD: ' + chk.reasons.join('; ') : null, nip: chk.nip, iban: chk.nrb,
});
