// node n8n-code/test.js — checks the pure helpers used inside Code nodes.
const fs = require('fs'), path = require('path'), assert = require('assert');
const load = f => fs.readFileSync(path.join(__dirname, f), 'utf8');
const m = new Function(load('lib-match.js') + load('lib-checks.js') + load('lib-result.js') + '; return { dice, matchLine, matchCustomer, nipValid, nrbValid, errText };')();
const seed = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'seed', 'seed.json'), 'utf8'));
const catalog = seed.items.map(i => ({ item_code: i.item_code, item_name: i.item_name }));
const customers = seed.customers.map(c => ({ name: c.customer_name, customer_name: c.customer_name, tax_id: c.tax_id }));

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

assert.strictEqual(m.matchCustomer('Wärmetechnik Brandt GmbH', '', customers).name, 'Wärmetechnik Brandt GmbH');
assert.strictEqual(m.matchCustomer('whatever', 'PL 626-018-15-91', customers).by, 'tax_id');
assert.strictEqual(m.matchCustomer('Acme Corp', '', customers).name, null);
assert.strictEqual(m.matchCustomer('Instal-Bud', '', customers).name, 'Instal-Bud Kowalczyk Sp. j.');
assert.strictEqual(m.matchCustomer('Bud', '', customers).name, null);

for (const s of seed.suppliers.filter(s => s.tax_id)) { assert.ok(m.nipValid(s.tax_id), s.tax_id); assert.ok(m.nrbValid(s.iban), s.iban); }
assert.ok(!m.nipValid('4231948759'));
assert.ok(m.nrbValid('PL65 9244 0268 5995 2890 7866 6617'));
assert.ok(!m.nrbValid('PL65924402685995289078666618'));
const n8nErr = { message: 'Your request is invalid', description: '417 - "{\\"exception\\":\\"frappe.exceptions.ValidationError: Sales Order <a href=\\"/app/sales-order/SAL-ORD-1\\">SAL-ORD-1</a> already exists against Customer PO BW-7781\\",\\"exc_type\\":\\"ValidationError\\"}"' };
assert.strictEqual(m.errText(n8nErr), 'Sales Order SAL-ORD-1 already exists against Customer PO BW-7781');
assert.strictEqual(m.errText('plain'), 'plain');
// Every Code node, exactly as deployed (files concatenated by the generator), must at least parse.
const AsyncFunction = (async () => {}).constructor;
const wf = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'workflows', 'inbox-to-erp.json'), 'utf8'));
const codeNodes = wf.nodes.filter(n => n.type === 'n8n-nodes-base.code');
for (const n of codeNodes) {
  try { new AsyncFunction('$', '$input', '$json', n.parameters.jsCode); } catch (e) { assert.fail(`Code node "${n.name}": ${e.message}`); }
}
console.log(`n8n-code tests: ok (${codeNodes.length} Code nodes parse)`);
