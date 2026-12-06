"""Load and validate a capsule: capsules/<name>/capsule.json plus the files it points to.

A capsule is everything client-specific: document types, prompts, schemas, checks, targets, field mapping, replies, test emails.
Validation fails early with every problem listed, so a broken capsule never reaches n8n.
"""
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
CAPSULES = ROOT / "capsules"
CHECKS = set(re.findall(r"^  (\w+)\(ctx, c\)", (ROOT / "core/js/checks.js").read_text(encoding="utf-8"), re.M))
TARGET_ADAPTERS = {"erpnext", "pgtable"}
INTAKE_ADAPTERS = {"gmail"}
# Default idempotency key (ADR-001): every target document carries the e-mail it came from, so a re-run finds it instead of creating a second one.
KEY_FIELD = "inbox_message_id"


class CapsuleError(SystemExit):
    pass


def names():
    return sorted(p.parent.name for p in CAPSULES.glob("*/capsule.json"))


def load(name):
    path = CAPSULES / name / "capsule.json"
    if not path.exists():
        raise CapsuleError(f"no capsule {name!r}; available: {', '.join(names())}")
    c = json.loads(path.read_text(encoding="utf-8"))
    c["dir"] = path.parent
    problems = validate(c)
    if problems:
        raise CapsuleError(f"capsule {name!r} is invalid:\n  " + "\n  ".join(problems))
    for t in c["types"].values():  # the key is looked up before every create and written into the document
        act = t["act"]
        act.setdefault("dedupe", {KEY_FIELD: "$email.message_id"})
        act["map"] = {**act["map"], **act["dedupe"]}
    return c


def text(c, rel):
    return (c["dir"] / rel).read_text(encoding="utf-8")


def data(c, rel):
    return json.loads(text(c, rel))


def tests(c):
    cases = data(c, c["tests"])
    for case in cases:
        if "pdf_file" in case:
            case["pdf_text"] = text(c, pathlib.Path(c["tests"]).parent / case.pop("pdf_file"))
    return cases


def replies(c):
    return data(c, c["replies"]) if c.get("replies") else {}


def validate(c):
    p = []
    need = lambda cond, msg: cond or p.append(msg)
    exists = lambda rel: (c["dir"] / rel).exists()
    need(c.get("name") == c["dir"].name, f"name must equal the folder name ({c['dir'].name})")
    need(c.get("intake", {}).get("adapter") in INTAKE_ADAPTERS, f"intake.adapter must be one of {sorted(INTAKE_ADAPTERS)}")
    need(exists(c.get("classify", {}).get("prompt", "?")), "classify.prompt file missing")
    need(0 < c.get("classify", {}).get("threshold", 0) <= 1, "classify.threshold must be in (0, 1]")
    need(c.get("review", {}).get("label"), "review.label is required")
    need(c.get("languages"), "languages is required")
    need(exists(c.get("tests", "?")), "tests file missing")
    targets = c.get("targets", {})
    for t, cfg in targets.items():
        need(cfg.get("adapter") in TARGET_ADAPTERS, f"targets.{t}.adapter must be one of {sorted(TARGET_ADAPTERS)}")
    for name, lk in c.get("lookups", {}).items():
        need(lk.get("target") in targets or "file" in lk, f"lookups.{name} needs a known target or a file")
        need("file" not in lk or exists(lk["file"]), f"lookups.{name}.file missing")
    reply_texts = replies(c) if c.get("replies") and exists(c["replies"]) else {}
    need(not c.get("replies") or exists(c["replies"]), "replies file missing")
    types = c.get("types", {})
    need(types, "types is required")
    for t, cfg in types.items():
        need(re.fullmatch(r"[A-Z_]+", t) and t != "OTHER", f"type {t}: use UPPER_CASE; OTHER is built in (review)")
        if "extract" in cfg:
            need(exists(cfg["extract"].get("prompt", "?")) and exists(cfg["extract"].get("schema", "?")), f"{t}.extract prompt/schema missing")
        for ch in cfg.get("checks", []):
            need(ch.get("use") in CHECKS, f"{t}: unknown check {ch.get('use')!r}; known: {sorted(CHECKS)}")
            need("lookup" not in ch or ch["lookup"] in c.get("lookups", {}), f"{t}: check {ch.get('use')} uses unknown lookup {ch.get('lookup')!r}")
            need("extract" in cfg or ch.get("use") not in ("pl_nip_iban", "pl_vat_white_list", "account_history", "catalog_match", "party_match"),
                 f"{t}: check {ch.get('use')} reads extracted fields, so the type needs extract")
        act = cfg.get("act")
        need(act and act.get("target") in targets and act.get("map"), f"{t}.act needs a known target and a map")
        need(not cfg.get("reply") or t in reply_texts, f"{t}.reply is on but {c.get('replies')} has no {t} templates")
    for s in c.get("schedules", []):
        need(s.get("target") in targets, f"schedule {s.get('label')}: unknown target")
    return p
