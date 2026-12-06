"""Target adapter: ERPNext / Frappe REST API. The only core file that knows Frappe endpoints and doctype names.

Workflow side: lookup (list a doctype), act (create a DRAFT, optional dedupe + hold tag/comment), escalate (scheduled).
Host side: seed (setup wizard + master data, API keys into .env) and reset (delete drafts the capsule created).
"""
from http.cookiejar import CookieJar
import json
import os
import subprocess
import urllib.error
import urllib.parse
import urllib.request

from core.capsule import KEY_FIELD
from core.n8n import CONTINUE, code, http, if_true, manual, node

CRED = {"erpNextApi": {"id": "erpnextLocal0001", "name": "ERPNext local"}}
q = urllib.parse.quote


def _http(name, method, url, body=None, **extra):
    return http(name, method, url, body, cred="erpNextApi", credentials=CRED, **extra)


def _list_url(t, doctype, fields, filters=None):
    params = {"fields": json.dumps(fields), "limit_page_length": "0"} | ({"filters": json.dumps(filters)} if filters else {})
    return f"{t['url']}/api/resource/{q(doctype)}?{urllib.parse.urlencode(params)}"


def lookup(name, cfg, t):
    return _http(name, "GET", _list_url(t, cfg["doctype"], cfg["fields"], cfg.get("filters")))


def act(lane, label, act_cfg, t, prepare):
    """Nodes after "prepare". Returns (exits, result_cfg): exits are the nodes that feed the result node.

    Every create is preceded by a find on the capsule's dedupe key (ADR-001): a re-run after a lost response reuses the draft.
    """
    doctype, base = act_cfg["doctype"], f"{t['url']}/api/resource"
    find = lane.put(_http(f"{label} · find {doctype}", "GET",
                          f"={{{{ '{base}/{q(doctype)}?fields=' + encodeURIComponent('[\"name\"]') + '&filters=' + "
                          f"encodeURIComponent(JSON.stringify(Object.entries($json.dedupe || {{}}).map(([k, v]) => [k, '=', v]))) }}}}"))
    exists = lane.put(if_true(f"{label} · exists?", "={{ ($json.data || []).length > 0 && !$('" + prepare + "').first().json.error }}"))
    lane.g.link(prepare, find)
    lane.g.link(find, exists)
    create = lane.put(_http(f"{label} · create {doctype}", "POST", f"{base}/{q(doctype)}", "={{ JSON.stringify($('" + prepare + "').first().json.doc) }}", **CONTINUE))
    lane.g.link(exists, create, 1)
    exits = [(exists, 0)]
    cfg = {"doc_label": doctype, "id_path": "data.name", "nodes": {"prepare": prepare, "find": find, "create": create}}
    hold = act_cfg.get("hold")
    if not hold:
        return exits + [(create, 0)], cfg
    # Frappe allows "on hold" only on submitted documents and we never submit: a tag (list view + form) and a comment (timeline).
    held = lane.put(if_true(f"{label} · hold?", "={{ $('" + prepare + "').first().json.ctx.hold && !!$json.data?.name }}"))
    tag = lane.put(_http(f"{label} · tag {hold['tag']}", "POST", f"{t['url']}/api/method/frappe.desk.doctype.tag.tag.add_tag",
                         f"={{{{ JSON.stringify({{ tag: {json.dumps(hold['tag'])}, dt: {json.dumps(doctype)}, dn: $json.data.name }}) }}}}", **CONTINUE), dy=-100)
    comment = lane.put(_http(f"{label} · comment hold reason", "POST", f"{base}/Comment",
                             "={{ JSON.stringify({ comment_type: 'Comment', reference_doctype: " + json.dumps(doctype) + ", "
                             "reference_name: $('" + create + "').first().json.data.name, content: $('" + prepare + "').first().json.texts.hold_comment }) }}",
                             **CONTINUE), dy=-100)
    lane.g.chain(create, held)
    lane.g.link(held, tag, 0)
    lane.g.chain(tag, comment)
    return exits + [(held, 1), (comment, 0)], cfg


def escalate(g, s, t, x, y):
    """Scheduled: documents matching the filters and older than open_hours get `set` + a comment."""
    base, label, doctype = f"{t['url']}/api/resource", s["label"], s["doctype"]
    cutoff = f"$now.minus({{ hours: {s['open_hours']} }}).toFormat('yyyy-MM-dd HH:mm:ss')"
    lane = g.lane(y, x)
    every = lane.put(node(f"{label} · every hour", "n8n-nodes-base.scheduleTrigger", 1.2, {"rule": {"interval": [{"field": "hours", "hoursInterval": 1}]}}))
    test = g.put(manual(f"Test: run {label} now"), x, y + 160)
    find = lane.put(_http(f"{label} · find overdue", "GET",
                          f"={{{{ '{base}/{q(doctype)}?limit_page_length=0&fields=' + encodeURIComponent('[\"name\"]') + '&filters=' + "
                          f"encodeURIComponent(JSON.stringify({json.dumps(s['filters'])}.concat([['creation', '<', {cutoff}]]))) }}}}"))
    split = lane.put(code(f"{label} · each", "split-overdue.js"))
    update = lane.put(_http(f"{label} · update", "PUT", f"={{{{ '{base}/{q(doctype)}/' + encodeURIComponent($json.name) }}}}", json.dumps(s["set"])))
    comment = lane.put(_http(f"{label} · comment", "POST", f"{base}/Comment",
                             "={{ JSON.stringify({ comment_type: 'Comment', reference_doctype: " + json.dumps(doctype) + ", "
                             "reference_name: $('" + split + "').item.json.name, content: " + json.dumps(s["comment"]) + " }) }}"))
    g.chain(every, find, split, update, comment)
    g.link(test, find)


# ---------- host side ----------
def _client(t):
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
    url = os.environ.get("ERPNEXT_URL", t.get("public_url", t["url"])).rstrip("/")

    def call(method, path, data=None):
        req = urllib.request.Request(url + path, json.dumps(data).encode() if data is not None else None, method=method,
                                     headers={"Content-Type": "application/json", "Accept": "application/json"})
        try:
            with opener.open(req, timeout=300) as r:
                return json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"{method} {path} -> {e.code}: {e.read()[:800].decode(errors='replace')}") from None

    call("POST", "/api/method/login", {"usr": os.environ.get("ERPNEXT_USER", "Administrator"), "pwd": os.environ.get("ERPNEXT_PASSWORD", "admin")})
    return call


def seed(c, t, seed_data, env_file):
    """Idempotent: setup wizard if there is no company, then item groups, items, customers, suppliers; API keys into .env."""
    call = _client(t)

    def ensure(doctype, name, doc):
        try:
            call("GET", f"/api/resource/{q(doctype)}/{q(name, safe='')}")
            print(f"  skip {doctype} {name}")
        except RuntimeError as e:
            if "-> 404" not in str(e):
                raise
            call("POST", f"/api/resource/{q(doctype)}", doc)
            print(f"  add  {doctype} {name}")

    co = seed_data["company"]
    if not call("GET", "/api/resource/Company")["data"]:
        print("Running the ERPNext setup wizard (takes a minute)...")
        args = {"language": "English", "country": co["country"], "timezone": co["timezone"], "currency": co["currency"],
                "company_name": co["name"], "company_abbr": co["abbr"], "chart_of_accounts": "Standard",
                "fy_start_date": "2026-01-01", "fy_end_date": "2026-12-31", "setup_demo": 0}
        call("POST", "/api/method/frappe.desk.page.setup_wizard.setup_wizard.setup_complete", {"args": json.dumps(args)})
    for g in seed_data.get("item_groups", []):
        ensure("Item Group", g, {"item_group_name": g, "parent_item_group": "All Item Groups"})
    for it in seed_data.get("items", []):
        ensure("Item", it["item_code"], {"item_code": it["item_code"], "item_name": it["item_name"], "item_group": it["item_group"],
                                         "stock_uom": it["stock_uom"], "standard_rate": it["rate"], "is_stock_item": it.get("is_stock_item", 1)})
    for cu in seed_data.get("customers", []):
        ensure("Customer", cu["customer_name"], {"customer_name": cu["customer_name"], "customer_type": "Company", "tax_id": cu["tax_id"] or None})
    for dt in sorted({a["act"]["doctype"] for a in c["types"].values() if KEY_FIELD in a["act"]["dedupe"] and a["act"]["target"] in _targets(c, t)}):
        ensure("Custom Field", f"{dt}-{KEY_FIELD}", {"dt": dt, "fieldname": KEY_FIELD, "label": "Inbox message id", "fieldtype": "Data",
                                                     "read_only": 1, "no_copy": 1, "search_index": 1})
    for s in seed_data.get("suppliers", []):
        ensure("Supplier", s["supplier_name"], {"supplier_name": s["supplier_name"], "supplier_type": "Company", "tax_id": s["tax_id"] or None})
    lines = env_file.read_text(encoding="utf-8").splitlines() if env_file.exists() else []
    if "ERPNEXT_API_SECRET=" in lines:
        secret = call("POST", "/api/method/frappe.core.doctype.user.user.generate_keys", {"user": "Administrator"})["message"]["api_secret"]
        key = call("GET", "/api/resource/User/Administrator")["data"]["api_key"]
        lines = [f"ERPNEXT_API_KEY={key}" if l == "ERPNEXT_API_KEY=" else f"ERPNEXT_API_SECRET={secret}" if l == "ERPNEXT_API_SECRET=" else l for l in lines]
        env_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print("ERPNext API key/secret written to .env")


def credential(t, env):
    """n8n credential for this target, from .env (n8n encrypts it on import)."""
    if env.get("ERPNEXT_API_KEY"):
        return {**CRED["erpNextApi"], "type": "erpNextApi",
                "data": {"apiKey": env["ERPNEXT_API_KEY"], "apiSecret": env["ERPNEXT_API_SECRET"], "environment": "selfHosted", "domain": t["url"]}}


def reset(c, t):
    """Delete the DRAFT documents of every doctype this capsule writes. Submitted documents and master data stay."""
    doctypes = sorted({a["act"]["doctype"] for a in c["types"].values() if a["act"]["target"] in _targets(c, t)}
                      | {s["doctype"] for s in c.get("schedules", [])})
    snippet = ("import frappe\nfrappe.init(site='frontend'); frappe.connect()\n"
               f"for dt in {doctypes!r}:\n"
               "    meta = frappe.get_meta(dt)\n"
               "    names = frappe.get_all(dt, filters={'docstatus': 0} if meta.is_submittable else {}, pluck='name')\n"
               "    for n in names: frappe.delete_doc(dt, n, force=1, ignore_permissions=True)\n"
               "    print(f'  deleted {len(names):3} {dt}')\n"
               "frappe.db.commit()\n")
    subprocess.run(["docker", "exec", "-i", "-w", "/home/frappe/frappe-bench/sites", "erpnext-backend-1",
                    "/home/frappe/frappe-bench/env/bin/python", "-W", "ignore", "-"], input=snippet, text=True, check=True)


def _targets(c, t):
    return [k for k, v in c["targets"].items() if v is t]
