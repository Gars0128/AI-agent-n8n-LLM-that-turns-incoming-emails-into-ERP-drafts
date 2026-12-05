"""Build the n8n workflow of a capsule (or of all capsules), write it to workflows/<capsule>.json, import and publish it.

Usage: python scripts/build_workflow.py [--capsule NAME] [--no-import] [--cli-start "<manual trigger>"]

Each capsule is one workflow with these entry points:
  Gmail Trigger                           production: new email -> target DRAFT + reply draft (nothing is ever sent)
  Test: run test emails                   the capsule's test emails straight into the pipeline (no Gmail)
  Test: put test emails into Gmail inbox  inserts them (with PDFs) via messages.insert; nothing is sent
  <schedule> · every hour / Test: run <schedule> now   scheduled jobs of the capsule (e.g. complaint SLA)
Re-running overwrites edits made in the n8n UI. --cli-start orders that trigger first, for `n8n execute`.
"""
import argparse
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from core import capsule as cap  # noqa: E402
from core import n8n  # noqa: E402
from core.pipeline import TARGETS, build, llm  # noqa: E402

ROOT = n8n.ROOT


def env():
    f = ROOT / ".env"
    return dict(l.split("=", 1) for l in f.read_text(encoding="utf-8").splitlines() if "=" in l and not l.startswith("#")) if f.exists() else {}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--capsule", help="capsule name (default: all)")
    ap.add_argument("--no-import", action="store_true")
    ap.add_argument("--cli-start")
    a = ap.parse_args()
    capsules = [cap.load(n) for n in ([a.capsule] if a.capsule else cap.names())]
    creds = None
    for c in capsules:
        wf = build(c)
        out = ROOT / "workflows" / f"{c['name']}.json"
        out.write_text(json.dumps(wf, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print("wrote", out.relative_to(ROOT).as_posix())
        if a.no_import:
            continue
        if creds is None:
            creds, e = n8n.credentials(), env()
            new = [cr for t in c["targets"].values() for cr in [TARGETS[t["adapter"]].credential(t, e)] if cr and cr["type"] not in creds]
            if "postgres" not in creds and e.get("POSTGRES_PASSWORD"):
                new.append({**n8n.PG_CRED["postgres"], "type": "postgres", "data": {
                    "host": "postgres", "port": 5432, "database": e["POSTGRES_DB"], "user": e["POSTGRES_USER"], "password": e["POSTGRES_PASSWORD"]}})
            if new:
                n8n.import_credentials(new)
                creds |= {cr["type"]: {"id": cr["id"], "name": cr["name"]} for cr in new}
        n8n.import_workflow(build(c, a.cli_start) if a.cli_start else wf, creds, ["gmailOAuth2", n8n.CRED_BY_TYPE[llm(c)["type"]]])


if __name__ == "__main__":
    main()
