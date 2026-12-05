// Item / customer matching. Pure functions, prepended to Code nodes by scripts/build_workflow.py.
const norm = s => String(s || '').toLowerCase().replace(/ł/g, 'l').normalize('NFD')
  .replace(/[\u0300-\u036f]/g, '').replace(/ß/g, 'ss').replace(/[^a-z0-9]+/g, ' ').trim();

function bigrams(s) {
  const t = ` ${norm(s)} `, g = new Map();
  for (let i = 0; i < t.length - 1; i++) g.set(t.slice(i, i + 2), (g.get(t.slice(i, i + 2)) || 0) + 1);
  return g;
}

// Sørensen–Dice on character bigrams: 1 = same text, 0 = nothing in common.
function dice(a, b) {
  const A = bigrams(a), B = bigrams(b);
  let inter = 0, n = 0;
  for (const [k, v] of A) { inter += Math.min(v, B.get(k) || 0); n += v; }
  for (const v of B.values()) n += v;
  return n && norm(a) && norm(b) ? (2 * inter) / n : 0;
}

const numbers = s => new Set(norm(s).match(/\d+/g) || []);

// "8 kW" must not match "12 kW": names that both carry numbers but share none are penalised.
function numbersConflict(a, b) {
  const A = numbers(a), B = numbers(b);
  return A.size > 0 && B.size > 0 && ![...A].some(n => B.has(n));
}

function matchLine(line, catalog) {
  const code = String(line.code || '').trim().toUpperCase();
  const hay = ` ${code} ${String(line.name || '').toUpperCase()} `;
  const byCode = catalog.find(c => c.item_code.toUpperCase() === code)
    || catalog.find(c => new RegExp(`[^A-Z0-9-]${c.item_code.toUpperCase()}[^A-Z0-9-]`).test(hay));
  if (byCode) return { item_code: byCode.item_code, score: 1, by: 'code' };
  let best = { item_code: null, score: 0, by: 'name' };
  for (const c of catalog) {
    let s = Math.max(dice(line.name_pl, c.item_name), dice(line.name, c.item_name));
    if (numbersConflict(`${line.name} ${line.name_pl}`, c.item_name)) s *= 0.7;
    if (s > best.score) best = { item_code: c.item_code, score: s, by: 'name' };
  }
  return best;
}

const normTax = s => String(s || '').toUpperCase().replace(/[^A-Z0-9]/g, '').replace(/^PL(?=\d)/, '');

function matchCustomer(name, taxId, customers, min = 0.6) {
  const t = normTax(taxId);
  const byTax = t && customers.find(c => normTax(c.tax_id) === t);
  if (byTax) return { name: byTax.name, score: 1, by: 'tax_id' };
  let best = { name: null, score: 0, by: 'name' };
  for (const c of customers) {
    let s = dice(name, c.customer_name);
    // "Instal-Bud" written in the email vs "Instal-Bud Kowalczyk Sp. j." in ERPNext: whole-word prefix/containment counts as a match.
    const a = norm(name), b = norm(c.customer_name);
    if (a.length >= 4 && ` ${b} `.includes(` ${a} `)) s = Math.max(s, 0.9);
    if (s > best.score) best = { name: c.name, score: s, by: 'name' };
  }
  return best.score >= min ? best : { name: null, score: best.score, by: 'none' };
}
