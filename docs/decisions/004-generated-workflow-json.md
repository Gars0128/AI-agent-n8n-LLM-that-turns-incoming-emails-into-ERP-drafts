# ADR-004: the n8n workflow JSON is generated, never edited

Status: accepted · Date: 2026-12-05

**Problem.** The workflow is one large JSON. Editing it by hand (or in the n8n UI) drifted from the source, broke `$('Node name')` references, and a fix made in one client's copy never reached the others.
**Options.** A) edit in the n8n UI and export: no review, no diff that a human can read. B) one hand-kept JSON per client: every fix copied N times. C) build the JSON from code: `core/` (same for all) + `capsules/<name>/` (client config), one command.
**Decision.** C. `python scripts/build_workflow.py` writes `workflows/*.json`; nobody touches them.
**Enforced by.** The protect hook blocks edits to `workflows/**`; `check_workflow.py` regenerates and fails when the committed JSON is stale; the reference check fails on a dangling `$('Old name')`.
