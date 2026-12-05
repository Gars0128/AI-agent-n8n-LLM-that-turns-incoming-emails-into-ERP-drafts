// node core/js/test.js — unit tests for the pure JS that runs inside Code nodes, plus a parse check of every built workflow.
// Fixture data comes from capsules/termohurt (tests may use a capsule as data; core code may not).
const fs = require('fs'), path = require('path'), assert = require('assert');
const ROOT = path.join(__dirname, '..', '..');
const load = f => fs.readFileSync(path.join(__dirname, f), 'utf8');
const m = new Function(['lib-match.js', 'lib-checks.js', 'lib-map.js', 'lib-result.js', 'checks.js'].map(load).join('\n') +
  '; return { dice, matchLine, matchParty, nipValid, nrbValid, errText, mapValue, interpolate, reply, CHECKS };')();
const seed = JSON.parse(fs.readFileSync(path.join(ROOT, 'capsules', 'termohurt', 'seed.json'), 'utf8'));
const catalog = seed.items.map(i => ({ item_code: i.item_code, item_name: i.item_name }));
const customers = seed.customers.map(c => ({ name: c.customer_name, customer_name: c.customer_name, tax_id: c.tax_id }));

// matching
const best = (name, name_pl, code = '') => m.matchLine({ code, name, name_pl }, catalog);
assert.deepStrictEqual(best('x', 'y', 'th-hp-08m'), { item_code: 'TH-HP-08M', score: 1, by: 'code' });
assert.strictEqual(best('Luft-Wasser-Wärmepumpe 12 kW Split (TH-HP-12S)', '').item_code, 'TH-HP-12S');
assert.strictEqual(best('Luft-Wasser-Wärmepumpe 12 kW Split', 'Pompa ciepła powietrze-woda 12 kW split').item_code, 'TH-HP-12S');
assert.strictEqual(best('Umwälzpumpe 25-60', 'Pompa obiegowa 25-60').item_code, 'TH-SP-PUMP-25');
assert.strictEqual(best('Propylenglykol 20 l', 'Glikol propylenowy 20 l').item_code, 'TH-AC-GLYCOL-20');
assert.strictEqual(best('heat pump 8 kW monobloc', 'pompa ciepła powietrze-woda 8 kW monoblok').item_code, 'TH-HP-08M');
const wall = best('Wandkonsole für Außeneinheit', 'Konsola ścienna do jednostki zewnętrznej');
assert.strictEqual(wall.item_code, 'TH-AC-BRKT');
assert.ok(wall.score >= 0.6, `wall bracket score ${wall.score}`);
assert.ok(best('Laptop Dell', 'Laptop Dell').score < 0.35, 'unrelated product must not match');
assert.strictEqual(m.matchParty('Wärmetechnik Brandt GmbH', '', customers).name, 'Wärmetechnik Brandt GmbH');
assert.strictEqual(m.matchParty('whatever', 'PL 626-018-15-91', customers).by, 'tax_id');
assert.strictEqual(m.matchParty('Acme Corp', '', customers).name, null);
assert.strictEqual(m.matchParty('Instal-Bud', '', customers).name, 'Instal-Bud Kowalczyk Sp. j.');
assert.strictEqual(m.matchParty('Bud', '', customers).name, null);

// checksums
for (const s of seed.suppliers.filter(s => s.tax_id)) { assert.ok(m.nipValid(s.tax_id), s.tax_id); assert.ok(m.nrbValid(s.iban), s.iban); }
assert.ok(!m.nipValid('4231948759'));
assert.ok(m.nrbValid('PL65 9244 0268 5995 2890 7866 6617'));
assert.ok(!m.nrbValid('PL65924402685995289078666618'));

// mapping
const today = new Date().toISOString().slice(0, 10);
const ctx = { x: { no: 'A-1', due: '2000-01-01', lines: [{ c: 'X', q: 2 }] }, email: { sender: 'a@b.c' }, party: 'P' };
assert.deepStrictEqual(m.mapValue({
  ref: '$x.no', who: '$party', gone: '$x.missing', text: 'Order {x.no} from {email.sender}.', due: { date: '$x.due', min: 'today', else: 'today' },
  first: { or: ['$x.missing', '$email.sender'] }, items: { each: '$x.lines', map: { code: '$.c', qty: '$.q', label: '{c} x{q}' } },
}, ctx), { ref: 'A-1', who: 'P', text: 'Order A-1 from a@b.c.', due: today, first: 'a@b.c', items: [{ code: 'X', qty: 2, label: 'X x2' }] });
assert.strictEqual(m.interpolate('Bestellung {x.none}. Danke', ctx), 'Bestellung. Danke');
assert.strictEqual(m.mapValue({ date: '$x.due', max: 'today' }, ctx), '2000-01-01');
assert.strictEqual(m.reply({ de: 'Nr {doc}' }, 'de', 'Bestellung', { doc: 'SO-1' }).subject, 'Re: Bestellung');

// checks
const run = (use, cfg, x, data = {}) => {
  const c = { x, flags: [], holds: [], notes: [], lookup: n => data[n], io: n => data[n] };
  m.CHECKS[use](c, cfg);
  return c;
};
const suppliers = [{ name: 'Mazur', supplier_name: 'Mazur', tax_id: '4231948758' }];
const good = { nip: '4231948758', iban: 'PL65 9244 0268 5995 2890 7866 6617' };
const wlOk = { response: { result: { subject: { statusVat: 'Czynny', accountNumbers: ['65924402685995289078666617'] } } } };
assert.deepStrictEqual(run('pl_nip_iban', {}, good).holds, []);
assert.strictEqual(run('pl_nip_iban', {}, { nip: '123', iban: '' }).holds.length, 2);
assert.deepStrictEqual(run('pl_vat_white_list', {}, good, { white_list: wlOk }).holds, []);
assert.match(run('pl_vat_white_list', {}, { ...good, iban: 'PL48907511637265167612220297' }, { white_list: wlOk }).holds[0], /not on the white list/);
assert.match(run('account_history', {}, good, { account_history: { iban: '48907511637265167612220297' } }).holds[0], /account differs/);
assert.deepStrictEqual(run('account_history', {}, good, { account_history: {} }).holds, []);
const sup = run('party_match', { lookup: 's', as: 'supplier', tax_id: 'nip', by: 'tax_id', label: 'supplier_name', fallback: '?', on_miss: 'hold' }, { nip: '0000000000' }, { s: suppliers });
assert.strictEqual(sup.supplier, '?');
assert.strictEqual(sup.holds.length, 1);
const order = run('catalog_match', { lookup: 'cat', lines: 'items', code: 'item_code', name: 'item_name', price: 'rate', placeholder: 'NONE', none_note: 'CHECK {raw}' },
  { items: [{ code: 'TH-HP-08M', qty: 2 }, { name: 'Laptop Dell', qty: 1 }] }, { cat: seed.items.map(i => ({ item_code: i.item_code, item_name: i.item_name, rate: i.rate })) });
assert.deepStrictEqual(order.lines.map(l => [l.code, l.qty]), [['TH-HP-08M', 2], ['NONE', 1]]);
assert.ok(order.lines[0].rate > 0 && order.lines[1].note === 'CHECK Laptop Dell' && order.flags.length === 1);

// errors
const n8nErr = { message: 'Your request is invalid', description: '417 - "{\\"exception\\":\\"frappe.exceptions.ValidationError: Sales Order <a href=\\"/app/sales-order/SAL-ORD-1\\">SAL-ORD-1</a> already exists against Customer PO BW-7781\\",\\"exc_type\\":\\"ValidationError\\"}"' };
assert.strictEqual(m.errText(n8nErr), 'Sales Order SAL-ORD-1 already exists against Customer PO BW-7781');
assert.strictEqual(m.errText('plain'), 'plain');

// Every Code node of every built workflow, exactly as deployed (files concatenated by the generator), must parse.
const AsyncFunction = (async () => {}).constructor;
let parsed = 0;
for (const f of fs.readdirSync(path.join(ROOT, 'workflows')).filter(f => f.endsWith('.json'))) {
  const wf = JSON.parse(fs.readFileSync(path.join(ROOT, 'workflows', f), 'utf8'));
  for (const n of wf.nodes.filter(n => n.type === 'n8n-nodes-base.code')) {
    try { new AsyncFunction('$', '$input', '$json', n.parameters.jsCode); parsed++; } catch (e) { assert.fail(`${f} / "${n.name}": ${e.message}`); }
  }
}
console.log(`core js tests: ok (${parsed} Code nodes parse)`);
