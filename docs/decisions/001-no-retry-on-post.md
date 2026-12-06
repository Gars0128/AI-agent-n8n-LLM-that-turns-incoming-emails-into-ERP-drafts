# ADR-001: ERP calls retry only when they are idempotent

Status: accepted · Date: 2026-12-05

**Problem.** A POST that creates a Sales Order timed out on the n8n side, but ERPNext had already saved it. n8n's retry sent it again: two identical drafts for one email.
**Options.** A) retry everything, deduplicate later in ERP: someone has to find and delete the copies. B) no retries at all: a passing network blip fails the email. C) retry only GET and PUT, never POST: reads and updates are safe to repeat, creates are not.
**Decision.** C. A failed POST is logged with status `error` and the ERP message (`core/js/result.js`); a person checks ERP before re-running it.
**Enforced by.** `scripts/check_workflow.py` fails if any HTTP node has `retryOnFail` with a method other than GET/PUT; self-test rule `duplicates on timeout` proves the check fires.
**Re-runs.** A re-run picks up rows with status `error`, and the POST may in fact have succeeded (timeout after save). So every create is preceded by a find on an idempotency key: the capsule's `dedupe` per type, by default `inbox_message_id` (the e-mail's id, written into every document). Found means reused, not created again. Enforced by the contract rule `re-run duplicates` (no create without a find) and an e2e case that blanks a logged document, re-runs, and expects the same document back.
**Still open.** On that reuse path the HOLD tag and comment are not added again: if the first run died between create and tag, the invoice is logged `on_hold` but carries no tag in ERP.
