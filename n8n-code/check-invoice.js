const ie = $('Extract invoice').first().json;
if (!ie.output) throw new Error('invoice extraction failed: ' + JSON.stringify(ie.error || ie).slice(0, 300));
const o = ie.output;
const ctx = $('Received').first().json;
const nip = String(o.nip || '').replace(/\D/g, '');
const nrb = String(o.iban || '').toUpperCase().replace(/[^A-Z0-9]/g, '').replace(/^PL/, '');
const reasons = [];

if (!nipValid(nip)) reasons.push(`NIP ${nip || '(missing)'} fails the checksum`);
if (!nrbValid(nrb)) reasons.push(`bank account ${nrb || '(missing)'} fails the checksum`);

const wl = $input.first().json.response; // from the cache, or from the API call just saved to it
const subject = wl && wl.result && wl.result.subject;
if (!wl || !wl.result) reasons.push('VAT white list could not be checked (API error)');
else if (!subject) reasons.push(`NIP ${nip} is not on the VAT white list`);
else {
  if (subject.statusVat !== 'Czynny') reasons.push(`VAT status is "${subject.statusVat}", not active`);
  if (!(subject.accountNumbers || []).includes(nrb)) reasons.push(`account ${nrb} is not on the white list for NIP ${nip}`);
}

const prev = $('Get account history').first().json.iban;
if (prev && prev !== nrb) reasons.push(`account differs from earlier invoices of this supplier (was ${prev})`);

const sup = $('Get suppliers').first().json.data.find(s => String(s.tax_id || '').replace(/\D/g, '') === nip);
if (!sup) reasons.push(`no supplier with NIP ${nip} in ERPNext`);

const today = new Date().toISOString().slice(0, 10);
const date = s => (/^\d{4}-\d{2}-\d{2}$/.test(s || '') ? s : null);
const supplier = sup ? sup.name : 'Dostawca do weryfikacji';
const summary = `From e-mail "${ctx.subject}" (${ctx.sender}). Net ${o.net}, VAT ${o.vat}, gross ${o.gross} ${o.currency || 'PLN'}. Account ${nrb}.`;
// ERPNext only allows "on hold" on submitted invoices and we never submit, so HOLD lives in a tag (added after create), the title and the remarks.
return [{ json: { nip, nrb, reasons, pi: {
  title: reasons.length ? `HOLD – ${supplier}` : supplier,
  supplier,
  bill_no: o.invoice_number || null,
  bill_date: date(o.issue_date) && o.issue_date <= today ? o.issue_date : null,
  due_date: date(o.due_date) && o.due_date >= today ? o.due_date : today,
  // shortcut: one cost line at the net amount, VAT only in remarks; add tax rows when accounting wants them posted.
  items: [{ item_code: 'TH-COST', qty: 1, rate: Number(o.net) || 0 }],
  remarks: reasons.length ? `HOLD – do not pay before checking: ${reasons.join('; ')}.
${summary}` : summary,
} } }];
