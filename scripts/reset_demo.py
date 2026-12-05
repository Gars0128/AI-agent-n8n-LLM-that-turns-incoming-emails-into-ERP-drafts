"""Wipe what a capsule's workflow created, so a demo run starts clean. Seed data stays.

Each target adapter deletes its own drafts (ERPNext: draft documents of the doctypes the capsule writes; Postgres table:
truncate). Then the capsule's rows leave the email log.
Usage: python scripts/reset_demo.py [--capsule NAME]
"""
import argparse
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from core import capsule as cap  # noqa: E402
from core.n8n import psql  # noqa: E402
from core.pipeline import TARGETS  # noqa: E402


def reset(c):
    for t in c["targets"].values():
        TARGETS[t["adapter"]].reset(c, t)
    psql("delete from email_log where capsule = :'c'", "-v", f"c={c['name']}")
    print(f"  email log cleared for {c['name']}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--capsule", help="capsule name (default: all)")
    a = ap.parse_args()
    for name in [a.capsule] if a.capsule else cap.names():
        reset(cap.load(name))
