const LOW = 0.6, NONE = 0.35; // match score: below LOW flag the line, below NONE use the placeholder item
const ie = $('Extract order').first().json;
if (!ie.output) throw new Error('order extraction failed: ' + JSON.stringify(ie.error || ie).slice(0, 300));
const o = ie.output;
const catalog = $('Get items').first().json.data;
const prices = Object.fromEntries($('Get prices').first().json.data.map(p => [p.item_code, p.price_list_rate]));
const cust = matchCustomer(o.customer_name, o.customer_tax_id, $('Get customers').first().json.data);
const today = new Date().toISOString().slice(0, 10);
const inTwoWeeks = new Date(Date.now() + 14 * 864e5).toISOString().slice(0, 10);
const delivery = /^\d{4}-\d{2}-\d{2}$/.test(o.requested_delivery_date || '') && o.requested_delivery_date > today ? o.requested_delivery_date : inTwoWeeks;

const flags = [];
const items = (o.items || []).map(l => {
  const m = matchLine(l, catalog);
  const qty = Number(l.qty) > 0 ? Number(l.qty) : 1;
  const raw = [l.code, l.name, l.unit && `(${l.qty} ${l.unit})`].filter(Boolean).join(' ');
  if (m.score < NONE) {
    flags.push(`no catalog match for "${raw}"`);
    return { item_code: 'TH-UNMATCHED', qty, rate: 0, delivery_date: delivery, description: `DO SPRAWDZENIA – brak dopasowania: ${raw}` };
  }
  const row = { item_code: m.item_code, qty, rate: prices[m.item_code] || 0, delivery_date: delivery };
  if (m.score < LOW) {
    flags.push(`weak match ${m.score.toFixed(2)}: "${raw}" -> ${m.item_code}`);
    row.description = `DO SPRAWDZENIA (dopasowanie ${m.score.toFixed(2)}): ${raw}`;
  }
  return row;
});
if (!items.length) throw new Error('no order lines found in the email');
if (!cust.name) flags.push(`customer not matched: "${o.customer_name}"`);

return [{ json: { flags, so: {
  customer: cust.name || 'Klient do weryfikacji', transaction_date: today, delivery_date: delivery,
  po_no: o.order_number || null, items,
} } }];
