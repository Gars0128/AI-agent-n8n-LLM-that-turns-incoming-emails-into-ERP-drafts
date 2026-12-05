"""End to end: reset the demo, push the 12 test emails through the live workflow, assert what lands in the log and ERP.

Needs the Docker stack running. Calls the real LLM (~12 emails, cents) and takes about a minute.
Run: python scripts/e2e.py
"""
import json
import os
import pathlib
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
PY, ENV = sys.executable, {**os.environ, "MSYS_NO_PATHCONV": "1"}
N8N_CLI = ["docker", "exec", "-e", "N8N_RUNNERS_BROKER_PORT=5699", "-e", "QUEUE_HEALTH_CHECK_PORT=5698", "-e", "N8N_PORT=5697",
           "inbox-to-erp-n8n-1", "n8n", "execute", "--id=inboxToErpMain01", "--rawOutput"]
# Expected final status per case; everything else in the email is checked against expected_type.
STATUS = {"test-09": "needs_review", "test-10": "needs_review", "test-11": "on_hold"}


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", env=ENV, check=True, **kw).stdout


def main():
    cases = {c["message_id"]: c["expected_type"] for c in json.loads((ROOT / "test-emails/m2-cases.json").read_text(encoding="utf-8"))}
    cases["pdf-brandt"] = "ORDER"
    run([PY, "scripts/reset_demo.py"], cwd=ROOT)
    run([PY, "scripts/build_workflow.py", "--cli-start", "Test: run test emails"], cwd=ROOT)
    t = time.time()
    try:
        run(N8N_CLI, timeout=600)
    finally:
        run([PY, "scripts/build_workflow.py"], cwd=ROOT)  # leave the canonical workflow imported
    took = time.time() - t
    rows = [l.split("|") for l in run(["docker", "exec", "inbox-to-erp-postgres-1", "psql", "-U", "inbox", "-d", "inbox_log", "-At", "-c",
                                        "select message_id, coalesce(type,''), status, coalesce(erp_doc,''), duration_ms, coalesce(note,'') from email_log"]).splitlines() if l]
    got = {r[0]: r for r in rows}
    fails = []
    for mid, exp in cases.items():
        r = got.get(mid)
        if not r:
            fails.append(f"{mid}: not logged")
            continue
        _, typ, status, doc, ms, note = r
        want = STATUS.get(mid, "draft_created")
        if typ != exp:
            fails.append(f"{mid}: classified {typ}, expected {exp}")
        if status != want:
            fails.append(f"{mid}: status {status}, expected {want} ({note[:120]})")
        if want != "needs_review" and not doc:
            fails.append(f"{mid}: no ERP document")
        if int(ms) > 30000:
            fails.append(f"{mid}: {ms} ms, over the 30 s budget")
    if "account differs" not in got.get("test-11", [""] * 6)[5]:
        fails.append("test-11: HOLD reason does not mention the changed bank account")
    print("\n".join(f"FAIL {f}" for f in fails) or f"e2e: ok ({len(cases)} emails, {took:.0f} s, all classified and drafted as expected)")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
