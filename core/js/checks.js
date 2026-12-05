// Checks a capsule lists under types.<TYPE>.checks, run in order on one email.
// Each may set fields on ctx and add to ctx.flags (a human should look), ctx.holds (do not pay / act) or ctx.notes.
// Needs lib-match.js, lib-checks.js and lib-map.js before it.
const digits = s => String(s || '').replace(/\D/g, '');
const nrbOf = s => String(s || '').toUpperCase().replace(/[^A-Z0-9]/g, '').replace(/^PL/, '');

const CHECKS = {
  // Lines -> catalog: exact code first, then fuzzy name. Sets ctx.lines [{code, qty, rate, raw, score, note}].
  catalog_match(ctx, c) {
    const catalog = ctx.lookup(c.lookup).map(r => ({ item_code: r[c.code], item_name: r[c.name], rate: r[c.price] }));
    const weak = c.weak ?? 0.6, none = c.none ?? 0.35;
    ctx.lines = (get(ctx.x, c.lines) || []).map(l => {
      const m = matchLine(l, catalog);
      const raw = [l.code, l.name, l.unit && `(${l.qty} ${l.unit})`].filter(Boolean).join(' ');
      const line = { qty: Number(l.qty) > 0 ? Number(l.qty) : 1, raw, score: m.score.toFixed(2) };
      if (m.score < none) {
        ctx.flags.push(`no catalog match for "${raw}"`);
        return { ...line, code: c.placeholder, rate: 0, note: interpolate(c.none_note || '{raw}', line) };
      }
      if (m.score < weak) {
        ctx.flags.push(`weak match ${line.score}: "${raw}" -> ${m.item_code}`);
        line.note = interpolate(c.weak_note || '{raw}', line);
      }
      return { ...line, code: m.item_code, rate: catalog.find(r => r.item_code === m.item_code).rate || 0 };
    });
    if (!ctx.lines.length) throw new Error(`no ${c.lines} found in the email`);
  },

  // Counterparty -> existing record, by tax id, then by name unless by = "tax_id". Sets ctx[c.as].
  party_match(ctx, c) {
    const rows = ctx.lookup(c.lookup).map(r => ({ name: r.name, customer_name: r[c.label] || r.name, tax_id: r.tax_id }));
    const name = c.by === 'tax_id' ? '' : get(ctx.x, c.name), tax = get(ctx.x, c.tax_id);
    const m = matchParty(name, tax, rows);
    ctx[c.as] = m.name || c.fallback;
    if (!m.name) (c.on_miss === 'hold' ? ctx.holds : ctx.flags).push(`${c.as} not found: "${name || tax || '?'}"`);
  },

  // Polish NIP and bank account checksums. Sets ctx.nip, ctx.iban (NRB digits).
  pl_nip_iban(ctx, c) {
    ctx.nip = digits(get(ctx.x, c.tax_id || 'nip'));
    ctx.iban = nrbOf(get(ctx.x, c.account || 'iban'));
    if (!nipValid(ctx.nip)) ctx.holds.push(`NIP ${ctx.nip || '(missing)'} fails the checksum`);
    if (!nrbValid(ctx.iban)) ctx.holds.push(`bank account ${ctx.iban || '(missing)'} fails the checksum`);
  },

  // Polish VAT white list (cached per NIP per day): the taxpayer is active and the account is registered.
  pl_vat_white_list(ctx, c) {
    const nip = digits(get(ctx.x, c.tax_id || 'nip')), nrb = nrbOf(get(ctx.x, c.account || 'iban'));
    const wl = ctx.io('white_list').response;
    const subject = wl && wl.result && wl.result.subject;
    if (!wl || !wl.result) ctx.holds.push('VAT white list could not be checked (API error)');
    else if (!subject) ctx.holds.push(`NIP ${nip} is not on the VAT white list`);
    else {
      if (subject.statusVat !== 'Czynny') ctx.holds.push(`VAT status is "${subject.statusVat}", not active`);
      if (!(subject.accountNumbers || []).includes(nrb)) ctx.holds.push(`account ${nrb} is not on the white list for NIP ${nip}`);
    }
  },

  // Same counterparty, different bank account than on its last accepted document: classic invoice fraud.
  account_history(ctx, c) {
    const prev = ctx.io('account_history').iban, nrb = nrbOf(get(ctx.x, c.account || 'iban'));
    if (prev && prev !== nrb) ctx.holds.push(`account differs from earlier invoices of this supplier (was ${prev})`);
  },
};
