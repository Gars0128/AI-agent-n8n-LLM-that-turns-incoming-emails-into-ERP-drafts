# inbox-to-erp — agent rules

Hard rules: see PLAN.md (drafts only, test data only, no secrets in git, swappable LLM).
The workflow JSON is generated: edit `scripts/build_workflow.py`, `n8n-code/`, `prompts/`, `schemas/`, then `python scripts/build_workflow.py`.

## Checks (test pyramid)
| Tier | Command | Time | What |
|---|---|---|---|
| fast | `node .agent/verify.mjs fast` | ~2 s | unit (matching, checksums, Code nodes parse) + workflow contract (graph, `$()` refs, drafts only, no POST retry, no secrets, JSON in sync) |
| full | `node .agent/verify.mjs full` | ~1.5 min | + e2e: resets demo data, 12 test emails through the live stack, real LLM |

## Agent harness
- Done = `node .agent/verify.mjs fast` is green and its output is in the report. Changed prompts, schemas, model or ERP calls: run `full`.
- Never weaken a check to make it pass. Ask instead.
- New ERP call: POST never gets `retryOnFail` (duplicates); GET/PUT do.
- If `.agent/state/last-verify-failed` exists, report it first.
- After a mistake: add a row to `.agent/mistakes.md`; a second occurrence must end in a check (L3+), not more text here.
