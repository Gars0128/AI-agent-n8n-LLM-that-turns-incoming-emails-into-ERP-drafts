"""Seed ERPNext with TermoHurt demo data. Idempotent: existing records are skipped.

Usage: python scripts/seed_erpnext.py
Env: ERPNEXT_URL (default http://localhost:8080), ERPNEXT_USER / ERPNEXT_PASSWORD (pwd.yml demo defaults).
Writes ERPNEXT_API_KEY / ERPNEXT_API_SECRET into .env if they are empty there.
"""
import http.cookiejar
import json
import os
import pathlib
import urllib.error
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
URL = os.environ.get("ERPNEXT_URL", "http://localhost:8080").rstrip("/")
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def call(method: str, path: str, data: dict | None = None) -> dict:
    body = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request(URL + path, body, method=method, headers={"Content-Type": "application/json", "Accept": "application/json"})
    try:
        with opener.open(req, timeout=300) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{method} {path} -> {e.code}: {e.read()[:800].decode(errors='replace')}") from None


def exists(doctype: str, name: str) -> bool:
    try:
        call("GET", f"/api/resource/{urllib.parse.quote(doctype)}/{urllib.parse.quote(name, safe='')}")
        return True
    except RuntimeError as e:
        if "-> 404" in str(e):
            return False
        raise


def ensure(doctype: str, name: str, doc: dict) -> None:
    if exists(doctype, name):
        print(f"  skip {doctype} {name}")
        return
    call("POST", f"/api/resource/{urllib.parse.quote(doctype)}", doc)
    print(f"  add  {doctype} {name}")


def main() -> None:
    seed = json.loads((ROOT / "seed" / "seed.json").read_text(encoding="utf-8"))
    call("POST", "/api/method/login", {"usr": os.environ.get("ERPNEXT_USER", "Administrator"), "pwd": os.environ.get("ERPNEXT_PASSWORD", "admin")})

    c = seed["company"]
    if not call("GET", "/api/resource/Company")["data"]:
        print("Running setup wizard (takes a minute)...")
        args = {
            "language": "English", "country": c["country"], "timezone": c["timezone"], "currency": c["currency"],
            "company_name": c["name"], "company_abbr": c["abbr"], "chart_of_accounts": "Standard",
            "fy_start_date": "2026-01-01", "fy_end_date": "2026-12-31", "setup_demo": 0,
        }
        call("POST", "/api/method/frappe.desk.page.setup_wizard.setup_wizard.setup_complete", {"args": json.dumps(args)})

    print("Item groups")
    for g in seed["item_groups"]:
        ensure("Item Group", g, {"item_group_name": g, "parent_item_group": "All Item Groups"})
    print("Items")
    for it in seed["items"]:
        ensure("Item", it["item_code"], {
            "item_code": it["item_code"], "item_name": it["item_name"], "item_group": it["item_group"],
            "stock_uom": it["stock_uom"], "standard_rate": it["rate"], "is_stock_item": it.get("is_stock_item", 1),
        })
    print("Customers")
    for cu in seed["customers"]:
        ensure("Customer", cu["customer_name"], {"customer_name": cu["customer_name"], "customer_type": "Company", "tax_id": cu["tax_id"] or None})
    print("Suppliers")
    for s in seed["suppliers"]:
        ensure("Supplier", s["supplier_name"], {"supplier_name": s["supplier_name"], "supplier_type": "Company", "tax_id": s["tax_id"] or None})

    env = ROOT / ".env"
    lines = env.read_text(encoding="utf-8").splitlines() if env.exists() else []
    if env.exists() and "ERPNEXT_API_SECRET=" in lines:
        secret = call("POST", "/api/method/frappe.core.doctype.user.user.generate_keys", {"user": "Administrator"})["message"]["api_secret"]
        key = call("GET", "/api/resource/User/Administrator")["data"]["api_key"]
        lines = [f"ERPNEXT_API_KEY={key}" if l == "ERPNEXT_API_KEY=" else f"ERPNEXT_API_SECRET={secret}" if l == "ERPNEXT_API_SECRET=" else l for l in lines]
        env.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print("API key/secret written to .env")
    print("Done.")


if __name__ == "__main__":
    main()
