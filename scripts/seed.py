"""Prepare the targets of a capsule (or of all capsules) for a demo. Idempotent: existing records are skipped.

What it does is up to each target adapter (ERPNext: setup wizard, items, customers, suppliers, API keys into .env;
Postgres table: create the table). Then the capsule's SQL fixtures go into the log database.
Usage: python scripts/seed.py [--capsule NAME]
"""
import argparse
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from core import capsule as cap  # noqa: E402
from core.n8n import ROOT, psql  # noqa: E402
from core.pipeline import TARGETS  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--capsule", help="capsule name (default: all)")
    a = ap.parse_args()
    for c in (cap.load(n) for n in ([a.capsule] if a.capsule else cap.names())):
        print(f"capsule {c['name']}")
        data = cap.data(c, c["seed"]) if c.get("seed") else {}
        for name, t in c["targets"].items():
            print(f" target {name} ({t['adapter']})")
            TARGETS[t["adapter"]].seed(c, t, data, ROOT / ".env")
        for f in c.get("fixtures", []):
            psql(cap.text(c, f))
            print(f" fixtures {f}")


if __name__ == "__main__":
    main()
