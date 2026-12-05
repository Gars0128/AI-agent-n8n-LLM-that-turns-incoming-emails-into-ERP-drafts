// Polish NIP and bank account (NRB) checksums. Pure functions.
function nipValid(nip) {
  const d = String(nip || '').replace(/\D/g, '');
  if (d.length !== 10) return false;
  const w = [6, 5, 7, 2, 3, 4, 5, 6, 7];
  const c = w.reduce((s, x, i) => s + x * Number(d[i]), 0) % 11;
  return c !== 10 && c === Number(d[9]);
}

// NRB = 26 digits of a Polish IBAN without "PL"; valid when IBAN mod 97 == 1.
function nrbValid(nrb) {
  const d = String(nrb || '').replace(/\s/g, '').toUpperCase().replace(/^PL/, '');
  if (!/^\d{26}$/.test(d)) return false;
  const s = d.slice(2) + '2521' + d.slice(0, 2); // P=25, L=21
  let r = 0;
  for (const ch of s) r = (r * 10 + Number(ch)) % 97;
  return r === 1;
}
