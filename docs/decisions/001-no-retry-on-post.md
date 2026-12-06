# ADR-001: ERP calls retry only when they are idempotent

Status: accepted · Date: 2026-12-05

**Problem.** A POST that creates a Sales Order timed out on the n8n side, but ERPNext had already saved it. n8n's retry sent it again: two identical drafts for one email.
**Options.** A) retry everything, deduplicate later in ERP: someone has to find and delete the copies. B) no retries at all: a passing network blip fails the email. C) retry only GET and PUT, never POST: reads and updates are safe to repeat, creates are not.
**Decision.** C. A failed POST is logged with status `error` and the ERP message (`core/js/result.js`); a person checks ERP before re-running it.
**Enforced by.** `scripts/check_workflow.py` fails if any HTTP node has `retryOnFail` with a method other than GET/PUT; self-test rule `duplicates on timeout` proves the check fires.
**Known gap.** A re-run picks up rows with status `error`. If that POST had in fact succeeded in ERP (timeout after save), the re-run creates a second draft. Only `Lead` has a `dedupe` lookup today; the fix is a `dedupe` key per doctype (e.g. the customer PO number on Sales Order).
