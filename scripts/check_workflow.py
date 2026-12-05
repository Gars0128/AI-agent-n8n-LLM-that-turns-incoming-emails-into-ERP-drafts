"""Contract checks on the generated workflow. No Docker, no network, ~1 s. Exit 1 names every violation.

Run: python scripts/check_workflow.py            (also regenerates the JSON and fails if it was stale)
     python scripts/check_workflow.py --self-test (proves every rule fires on a broken copy)
"""
import json
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
WF = ROOT / "workflows" / "inbox-to-erp.json"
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
        # No secrets (hard rule 3): credentials are referenced by id only.
        if any(set(c) - {"id", "name"} for c in (n.get("credentials") or {}).values()):
            errors.append(f"{n['name']!r} embeds credential data")
        if SECRET.search(body):
            errors.append(f"{n['name']!r} contains something that looks like a secret")
    return errors


def self_test():
    """A rule never seen failing is not a check: break a copy of the real workflow once per rule."""
    base = json.loads(WF.read_text(encoding="utf-8"))
    node = lambda **kw: {"name": "X", "type": "x", "parameters": {}, **kw}
    cases = {
        "missing node": lambda w: w["connections"].update(Ghost={"main": [[{"node": "Nope", "type": "main", "index": 0}]]}),
        "references missing": lambda w: w["nodes"][0]["parameters"].update(x="={{ $('Renamed node').first() }}"),
        "sends email": lambda w: w["nodes"].append(node(type="n8n-nodes-base.gmail", parameters={"operation": "send"})),
        "drafts only": lambda w: w["nodes"].append(node(parameters={"url": "http://erp/api/method/frappe.client.submit"})),
        "duplicates on timeout": lambda w: w["nodes"].append(node(type="n8n-nodes-base.httpRequest", retryOnFail=True, parameters={"method": "POST"})),
        "embeds credential": lambda w: w["nodes"].append(node(credentials={"t": {"id": "1", "data": "k"}})),
        "secret": lambda w: w["nodes"].append(node(parameters={"h": "token 0123456789abcdef:0123456789abcdef"})),
    }
    assert not problems(base), problems(base)
    for expect, mutate in cases.items():
        w = json.loads(json.dumps(base))
        mutate(w)
        assert any(expect in e for e in problems(w)), f"rule '{expect}' did not fire"
    print(f"workflow contract self-test: ok ({len(cases)} rules seen failing)")


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        self_test()
        sys.exit(0)
    committed = WF.read_text(encoding="utf-8")
    subprocess.run([sys.executable, str(ROOT / "scripts" / "build_workflow.py"), "--no-import"], check=True, capture_output=True)
    errors = problems(json.loads(WF.read_text(encoding="utf-8")))
    if WF.read_text(encoding="utf-8") != committed:  # someone hand-edited the JSON or forgot to rebuild
        errors.append("workflows/inbox-to-erp.json was stale vs scripts/build_workflow.py (regenerated now: review and commit)")
    print("\n".join(f"FAIL {e}" for e in errors) or "workflow contract: ok")
    sys.exit(1 if errors else 0)
