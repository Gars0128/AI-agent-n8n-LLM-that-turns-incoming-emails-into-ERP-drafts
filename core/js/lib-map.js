// Capsule "map" values -> document fields. Pure functions.
//   "$x.field"            value from the context (x = LLM extraction, email, check results, vars)
//   "$.field"             value from the current item inside "each"
//   "text {x.field}"      template; missing values become empty
//   {each, map}           list; {date, min, max, else} validated date; {or: [...]} first non-empty
// Empty results (null, undefined, "") are left out of objects, so ERP defaults apply.
const DAY = 864e5;
const iso = d => d.toISOString().slice(0, 10);
const get = (obj, path) => String(path).split('.').reduce((o, k) => (o == null ? undefined : o[k]), obj);
const empty = v => v == null || v === '';

function relDate(s) { // "today", "+14d", "-1d" or a literal date
  if (s === 'today') return iso(new Date());
  const m = /^([+-]\d+)d$/.exec(s || '');
  return m ? iso(new Date(Date.now() + Number(m[1]) * DAY)) : s;
}

function interpolate(t, ctx) {
  return t.replace(/\{([\w.]+)\}/g, (_, p) => (empty(get(ctx, p)) ? '' : String(get(ctx, p)))).replace(/ +([.,;:])/g, '$1').trim();
}

function mapValue(v, ctx, item) {
  if (typeof v === 'string') {
    if (v.startsWith('$.')) return get(item, v.slice(2));
    if (v.startsWith('$')) return get(ctx, v.slice(1));
    return v.includes('{') ? interpolate(v, item ? { ...ctx, ...item } : ctx) : v;
  }
  if (Array.isArray(v)) return v.map(x => mapValue(x, ctx, item));
  if (!v || typeof v !== 'object') return v;
  if ('each' in v) return (mapValue(v.each, ctx, item) || []).map(it => mapValue(v.map, ctx, it));
  if ('or' in v) return v.or.map(x => mapValue(x, ctx, item)).find(x => !empty(x));
  if ('date' in v) {
    const d = v.date === 'today' ? relDate('today') : mapValue(v.date, ctx, item);
    const ok = /^\d{4}-\d{2}-\d{2}$/.test(d || '') && (!v.min || d >= relDate(v.min)) && (!v.max || d <= relDate(v.max));
    return ok ? d : (v.else ? relDate(v.else) : null);
  }
  const out = {};
  for (const [k, x] of Object.entries(v)) {
    const r = mapValue(x, ctx, item);
    if (!empty(r)) out[k] = r;
  }
  return out;
}
