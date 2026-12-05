# inbox-to-erp — agent rules

Hard rules: see PLAN.md (drafts only, test data only, no secrets in git, swappable LLM).
Capsule pipeline: `core/` is the same for every client; everything client-specific lives in `capsules/<name>/` (see docs/CAPSULE.md).
The workflow JSON is generated: edit `capsules/<name>/` or `core/`, then `python scripts/build_workflow.py [--capsule NAME]`.
Core must stay client-free (no client names, item codes, labels; ERP doctypes only in `core/adapters/erpnext.py`): the contract check fails otherwise.

## Checks (test pyramid)
| Tier | Command | Time | What |
|---|---|---|---|
| fast | `node .agent/verify.mjs fast` | ~2 s | unit (matching, checksums, Code nodes parse) + workflow contract (graph, `$()` refs, drafts only, no POST retry, no secrets, JSON in sync) |
| full | `node .agent/verify.mjs full` | ~2.5 min | + e2e: resets demo data, every capsule's test emails through the live stack, real LLM |

## Agent harness
- Done = `node .agent/verify.mjs fast` is green and its output is in the report. Changed prompts, schemas, model or ERP calls: run `full`.
- Never weaken a check to make it pass. Ask instead.
- New ERP call: POST never gets `retryOnFail` (duplicates); GET/PUT do.
- If `.agent/state/last-verify-failed` exists, report it first.
- After a mistake: add a row to `.agent/mistakes.md`; a second occurrence must end in a check (L3+), not more text here.
