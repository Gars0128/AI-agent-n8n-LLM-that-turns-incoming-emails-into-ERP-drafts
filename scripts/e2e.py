"""End to end: reset a capsule's demo data, push its test emails through the live workflow, assert log and target.

Expectations come from the capsule's test cases: expected_type, expected_status, optional expected_note.
Needs the Docker stack running. Calls the real LLM (cents) and takes about a minute per capsule.
Run: python scripts/e2e.py [--capsule NAME]   (default: all capsules)
"""
import argparse
import json
import os
import pathlib
import subprocess
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from core import capsule as cap  # noqa: E402
from core.n8n import ROOT, psql  # noqa: E402
from core.pipeline import workflow_id  # noqa: E402
from scripts.reset_demo import reset  # noqa: E402

PY, ENV = sys.executable, {**os.environ, "MSYS_NO_PATHCONV": "1"}
N8N_CLI = ["docker", "exec", "-e", "N8N_RUNNERS_BROKER_PORT=5699", "-e", "QUEUE_HEALTH_CHECK_PORT=5698", "-e", "N8N_PORT=5697",
           "inbox-to-erp-n8n-1", "n8n", "execute"]
BUDGET_MS = 30000
# USD per 1M tokens (input, output), keyed by the model name the provider reports back.
# shortcut: hand-copied prices (grok-4.3: openrouter.ai/x-ai/grok-4.3, Dec 2026), check the provider's billing page when they change.
PRICES = {"grok-4.3": (1.25, 2.50)}


def llm_usage(out, emails):
    """Tokens and cost per email from the Chat Model runs in `n8n execute` output (JSON after the ==== line)."""
    runs = json.loads(out.split("=" * 36, 1)[1])["data"]["resultData"]["runData"].get("Chat Model", [])
    calls = [r["data"]["ai_languageModel"][0][0]["json"] for r in runs]
    tin = sum(c["tokenUsage"]["promptTokens"] for c in calls) / emails
    tout = sum(c["tokenUsage"]["completionTokens"] for c in calls) / emails
    models = {c["response"]["generations"][0][0]["generationInfo"].get("model_name") for c in calls}
    price = PRICES.get(next(iter(models))) if len(models) == 1 else None
    cost = f", ~${(tin * price[0] + tout * price[1]) / 1e6:.4f}" if price else ""
    return f"{len(calls)} LLM calls ({'/'.join(sorted(map(str, models)))}), per email {tin:.0f} in + {tout:.0f} out tokens{cost}"


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", env=ENV, check=True, cwd=ROOT, **kw).stdout


def run_test_emails(c):
    """One run of the capsule's test emails through the live workflow; returns the `n8n execute` output."""
    build = [PY, "scripts/build_workflow.py", "--capsule", c["name"]]
    run(build + ["--cli-start", "Test: run test emails"])
    try:
        return run(N8N_CLI + [f"--id={workflow_id(c)}"], timeout=600)
    finally:
        run(build)  # leave the canonical workflow imported


def logged(c):
    rows = psql("select message_id, coalesce(type,''), status, coalesce(erp_doc,''), duration_ms, coalesce(note,'') "
                "from email_log where capsule = :'c'", "-At", "-v", f"c={c['name']}")
    return {r[0]: r for r in (l.split("|") for l in rows.splitlines() if l)}


def lost_response(c, got):
    """ADR-001: the target saved the document but its response was lost (timeout), so the log says error. A re-run must reuse it."""
    mid, doc = next((m, r[3]) for m, r in got.items() if r[3])
    psql("update email_log set status = 'error', erp_doc = null where capsule = :'c' and message_id = :'m'",
         "-v", f"c={c['name']}", "-v", f"m={mid}")
    run_test_emails(c)
    again = logged(c)[mid][3]
    return [] if again == doc else [f"{mid}: re-run after a lost response gave {again or 'no document'!r}, not the same {doc!r}: duplicate"]


def e2e(c):
    cases = cap.tests(c)
    reset(c)
    t = time.time()
    out = run_test_emails(c)
    took = time.time() - t
    got = logged(c)
    fails = []
    for case in cases:
        mid, r = case["message_id"], got.get(case["message_id"])
        if not r:
            fails.append(f"{mid}: not logged")
            continue
        _, typ, status, doc, ms, note = r
        want = case["expected_status"]
        if typ != case["expected_type"]:
            fails.append(f"{mid}: classified {typ}, expected {case['expected_type']}")
        if status != want:
            fails.append(f"{mid}: status {status}, expected {want} ({note[:120]})")
        if want != "needs_review" and not doc:
            fails.append(f"{mid}: no target document")
        if case.get("expected_note") and case["expected_note"] not in note:
            fails.append(f"{mid}: note does not mention {case['expected_note']!r} ({note[:120]})")
        if int(ms or 0) > BUDGET_MS:
            fails.append(f"{mid}: {ms} ms, over the {BUDGET_MS // 1000} s budget")
    fails += lost_response(c, got)
    return fails, f"{c['name']}: {len(cases)} emails, {took:.0f} s; {llm_usage(out, len(cases))}; re-run after a lost response reused the document"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--capsule", help="capsule name (default: all)")
    a = ap.parse_args()
    bad = False
    for name in [a.capsule] if a.capsule else cap.names():
        fails, summary = e2e(cap.load(name))
        print("\n".join(f"FAIL {name} {f}" for f in fails) or f"e2e ok: {summary}, all as expected")
        bad |= bool(fails)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
