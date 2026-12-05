// Shared result shape for every branch + reply templates (drafts only, a human sends them).
const REPLIES = {
  ORDER: {
    pl: d => `Dzień dobry,\n\ndziękujemy za zamówienie${d.ref ? ' ' + d.ref : ''}. Zarejestrowaliśmy je pod numerem ${d.doc}. Potwierdzenie z terminem dostawy prześlemy po weryfikacji.\n\nPozdrawiamy\nTermoHurt Sp. z o.o.`,
    de: d => `Guten Tag,\n\nvielen Dank für Ihre Bestellung${d.ref ? ' ' + d.ref : ''}. Wir haben sie unter der Nummer ${d.doc} erfasst. Die Auftragsbestätigung mit Liefertermin folgt nach Prüfung.\n\nMit freundlichen Grüßen\nTermoHurt Sp. z o.o.`,
    en: d => `Hello,\n\nthank you for your order${d.ref ? ' ' + d.ref : ''}. We have registered it as ${d.doc}. A confirmation with the delivery date will follow after review.\n\nBest regards,\nTermoHurt Sp. z o.o.`,
  },
  INQUIRY: {
    pl: () => `Dzień dobry,\n\ndziękujemy za zapytanie. Przygotujemy ofertę i odezwiemy się w ciągu jednego dnia roboczego.\n\nPozdrawiamy\nTermoHurt Sp. z o.o.`,
    de: () => `Guten Tag,\n\nvielen Dank für Ihre Anfrage. Wir erstellen ein Angebot und melden uns innerhalb eines Werktages.\n\nMit freundlichen Grüßen\nTermoHurt Sp. z o.o.`,
    en: () => `Hello,\n\nthank you for your inquiry. We will prepare an offer and get back to you within one business day.\n\nBest regards,\nTermoHurt Sp. z o.o.`,
  },
  COMPLAINT: {
    pl: d => `Dzień dobry,\n\nprzyjęliśmy zgłoszenie reklamacyjne pod numerem ${d.doc}. Serwis skontaktuje się w ciągu 24 godzin.\n\nPozdrawiamy\nTermoHurt Sp. z o.o.`,
    de: d => `Guten Tag,\n\nwir haben Ihre Reklamation unter der Nummer ${d.doc} erfasst. Unser Service meldet sich innerhalb von 24 Stunden.\n\nMit freundlichen Grüßen\nTermoHurt Sp. z o.o.`,
    en: d => `Hello,\n\nwe have registered your complaint as ${d.doc}. Our service team will contact you within 24 hours.\n\nBest regards,\nTermoHurt Sp. z o.o.`,
  },
};

function reply(type, lang, subject, d) {
  const t = REPLIES[type];
  if (!t) return null;
  return { subject: /^(re|aw|odp):/i.test(subject || '') ? subject : `Re: ${subject || ''}`, body: (t[lang] || t.en)(d) };
}

// ERPNext errors arrive as escaped JSON inside n8n's error: keep only the human sentence, e.g. "Customer PO ... already exists".
function errText(x) {
  const s = (typeof x === 'string' ? x : JSON.stringify(x || 'unknown error'))
    .replace(/\\+n/g, ' ').replace(/\\/g, '').replace(/<[^>]*>/g, '');
  const m = s.match(/(?:ValidationError|Exception|Error): ([^"]+)/);
  return (m ? m[1] : s).trim().slice(0, 400);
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
