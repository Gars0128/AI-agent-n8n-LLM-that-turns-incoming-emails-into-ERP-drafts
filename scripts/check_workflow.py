"""Contract checks on every capsule's generated workflow, and on the core staying client-free. No Docker, no network.

Run: python scripts/check_workflow.py            (also regenerates workflows/*.json and fails if one was stale)
     python scripts/check_workflow.py --self-test (proves every rule fires on a broken copy)
"""
import json
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from core import capsule as cap  # noqa: E402

# Core = the same code for every client. Doctype names may live only in the ERPNext adapter; test.js holds fixtures.
CORE_FILES = [*sorted((ROOT / "core").rglob("*.py")), *sorted((ROOT / "core" / "js").glob("*.js"))]
CORE_EXEMPT = {"core/js/test.js"}
DOCTYPES = ["Sales Order", "Purchase Invoice", "Purchase Order", "Quotation", "Lead", "Issue", "Customer", "Supplier", "Item"]
REF = re.compile(r"\$\(\\?['\"]([^'\"\\]+)\\?['\"]\)")
SECRET = re.compile(r"token [0-9a-f]{10,}:|sk-[A-Za-z0-9]{16,}|xai-[A-Za-z0-9]{16,}|AIza[0-9A-Za-z_-]{20,}")


def problems(wf):
    errors, nodes = [], {n["name"]: n for n in wf["nodes"]}
    # Graph integrity: every edge and every $('Node') reference points at a node that exists.
    for src, outs in wf["connections"].items():
        for branch in (b for kind in outs.values() for b in kind):
            for c in branch or []:
                if src not in nodes or c["node"] not in nodes:
                    errors.append(f"connection {src!r} -> {c['node']!r} uses a missing node")
    for n in wf["nodes"]:
        p, body = n["parameters"], json.dumps(n["parameters"], ensure_ascii=False)
        url = str(p.get("url", ""))
        errors += [f"{n['name']!r} references missing node $({r!r})" for r in REF.findall(body) if r not in nodes]
        # Drafts only (hard rule 1): never send mail, never submit an ERP document.
        if n["type"] == "n8n-nodes-base.gmail" and p.get("operation") == "send":
            errors.append(f"{n['name']!r} sends email: create a draft instead")
        if re.search(r"/send\b|submit|cancel", url) or re.search(r"docstatus\\?['\"]?\s*:\s*[12]", body):
            errors.append(f"{n['name']!r} sends or submits ({url}): drafts only")
        # Retries only on idempotent calls: a retried POST can create a duplicate draft.
        if n["type"].endswith("httpRequest") and n.get("retryOnFail") and p.get("method", "GET") not in ("GET", "PUT"):
            errors.append(f"{n['name']!r} retries a {p.get('method')}: duplicates on timeout")
        # ADR-001: a create without a find on the idempotency key duplicates the document when a lost response is re-run.
        if " · create " in n["name"] and n["name"].replace(" · create ", " · find ") not in nodes:
            errors.append(f"{n['name']!r} has no find on the dedupe key before it: a re-run duplicates the document")
        # No secrets (hard rule 3): credentials are referenced by id only.
        if any(set(c) - {"id", "name"} for c in (n.get("credentials") or {}).values()):
            errors.append(f"{n['name']!r} embeds credential data")
        if SECRET.search(body):
            errors.append(f"{n['name']!r} contains something that looks like a secret")
    return errors


def client_strings(c):
    """What only this client has: names, labels, fallback parties, item codes, master data names."""
    seed = cap.data(c, c["seed"]) if c.get("seed") else {}
    strings = {c["name"], c.get("title", ""), c["review"]["label"], seed.get("company", {}).get("name", "")}
    strings |= {ch.get(k, "") for t in c["types"].values() for ch in t.get("checks", []) for k in ("fallback", "placeholder")}
    strings |= {r.get(k, "") for k in ("items", "customers", "suppliers") for r in seed.get(k, [])
                for k in ("item_code", "item_name", "customer_name", "supplier_name")}
    return sorted(s for s in strings if len(s) >= 4)


def core_problems(files, strings):
    """files: {repo path: text}. Core must not name a client, its data or (outside the ERPNext adapter) an ERP doctype."""
    errors = []
    for path, body in files.items():
        if path in CORE_EXEMPT:
            continue
        bad = [s for s in strings if s.lower() in body.lower()]
        if path != "core/adapters/erpnext.py":
            bad += [d for d in DOCTYPES if re.search(rf"\b{d}\b", body)]
        errors += [f"{path} names {s!r}: client specifics belong in capsules/, ERP doctypes in core/adapters/erpnext.py" for s in bad]
    return errors


def core_files():
    return {f.relative_to(ROOT).as_posix(): f.read_text(encoding="utf-8") for f in CORE_FILES}


def all_client_strings():
    return sorted({s for n in cap.names() for s in client_strings(cap.load(n))})


def self_test():
    """A rule never seen failing is not a check: break a copy of the real workflow (and of the core) once per rule."""
    base = json.loads((ROOT / "workflows" / f"{cap.names()[0]}.json").read_text(encoding="utf-8"))
    node = lambda **kw: {"name": "X", "type": "x", "parameters": {}, **kw}
    cases = {
        "missing node": lambda w: w["connections"].update(Ghost={"main": [[{"node": "Nope", "type": "main", "index": 0}]]}),
        "references missing": lambda w: w["nodes"][0]["parameters"].update(x="={{ $('Renamed node').first() }}"),
        "sends email": lambda w: w["nodes"].append(node(type="n8n-nodes-base.gmail", parameters={"operation": "send"})),
        "drafts only": lambda w: w["nodes"].append(node(parameters={"url": "http://erp/api/method/frappe.client.submit"})),
        "duplicates on timeout": lambda w: w["nodes"].append(node(type="n8n-nodes-base.httpRequest", retryOnFail=True, parameters={"method": "POST"})),
        "re-run duplicates": lambda w: w["nodes"].append(node(name="Order · create Thing", type="n8n-nodes-base.httpRequest", parameters={"method": "POST"})),
        "embeds credential": lambda w: w["nodes"].append(node(credentials={"t": {"id": "1", "data": "k"}})),
        "secret": lambda w: w["nodes"].append(node(parameters={"h": "token 0123456789abcdef:0123456789abcdef"})),
    }
    assert not problems(base), problems(base)
    for expect, mutate in cases.items():
        w = json.loads(json.dumps(base))
        mutate(w)
        assert any(expect in e for e in problems(w)), f"rule '{expect}' did not fire"
    files, strings = core_files(), all_client_strings()
    assert not core_problems(files, strings), core_problems(files, strings)
    for path, sneak in (("core/js/checks.js", strings[0]), ("core/pipeline.py", "Sales Order")):
        assert core_problems(files | {path: files[path] + f"\n// {sneak}"}, strings), f"core-clean rule missed {sneak!r} in {path}"
    assert not core_problems({"core/adapters/erpnext.py": "Sales Order"}, strings), "doctypes are allowed in the ERPNext adapter"
    print(f"workflow contract self-test: ok ({len(cases) + 2} rules seen failing)")


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        self_test()
        sys.exit(0)
    wfs = {n: ROOT / "workflows" / f"{n}.json" for n in cap.names()}
    committed = {n: f.read_text(encoding="utf-8") if f.exists() else "" for n, f in wfs.items()}
    subprocess.run([sys.executable, str(ROOT / "scripts" / "build_workflow.py"), "--no-import"], check=True, capture_output=True)
    errors = core_problems(core_files(), all_client_strings())
    for n, f in wfs.items():
        errors += [f"{n}: {e}" for e in problems(json.loads(f.read_text(encoding="utf-8")))]
        if f.read_text(encoding="utf-8") != committed[n]:  # someone hand-edited the JSON or forgot to rebuild
            errors.append(f"workflows/{n}.json was stale vs the capsule and core (regenerated now: review and commit)")
    print("\n".join(f"FAIL {e}" for e in errors) or f"workflow contract: ok ({', '.join(wfs)}; core is client-free)")
    sys.exit(1 if errors else 0)
