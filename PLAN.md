# inbox-to-erp — build plan

## Goal
A working demo: an email arrives in Gmail → an AI workflow in n8n understands what it is → creates a **draft** document in an ERP → a human approves.
Focus now: **make it work end to end**. README polish, video and docs come last.

## Demo scenario
Fictional company **TermoHurt Sp. z o.o.** — sells heat pumps and spare parts.
It receives ~40 emails a day (PL/DE/EN, often with PDF attachments) and staff retype them into the ERP by hand.

## Hard rules (do not break)
1. **Drafts only.** The workflow never sends an email, never submits/posts an ERP document. It creates drafts; a human approves.
2. **Test data only.** A dedicated test Gmail account and invented companies, NIPs, bank accounts. No real client data.
3. **No secrets in git.** API keys and OAuth live in n8n credentials / `.env`. `.env` is git-ignored; ship `.env.example`. Before committing an exported workflow JSON, check it contains no credentials.
4. **LLM provider is swappable** (OpenAI / Anthropic / Gemini / local Ollama). Do not hard-wire one vendor into the logic.
5. Small steps. After each milestone: run it, show it works, commit.

## Architecture (n8n workflow)
```
Gmail Trigger (new email + attachments)
  → Extract From File (PDF → text)
  → Text Classifier (LLM): ORDER | INQUIRY | COST_INVOICE | COMPLAINT | OTHER
      ORDER        → Information Extractor (order schema)
                     → match items to ERP catalog (code + fuzzy name)
                     → ERPNext: draft Sales Order
                     → Gmail: draft reply to customer
      INQUIRY      → ERPNext: Lead (+ note) → Gmail: draft reply
      COST_INVOICE → extract NIP, bank account, amounts
                     → VAT white list check (Biała lista)
                     → ERPNext: draft Purchase Invoice
                     → account mismatch / not on list → flag HOLD
      COMPLAINT    → ERPNext: Issue + 24h SLA check → escalate if still open
      OTHER or confidence < 0.8
                   → Gmail label "Do sprawdzenia" + notify a human
  → Log every email (type, confidence, ERP doc id, duration, token cost, status)
```

## Stack
- **n8n** in Docker (`docker.n8n.io/n8nio/n8n`), data in a named volume.
- **ERPNext** in Docker via the official `frappe/frappe_docker` quick-start (`pwd.yml`). Runs as its own compose project; n8n reaches it over the shared Docker network (`erpnext_frappe_network`). Verify the current recommended setup in the frappe_docker README before starting.
- n8n nodes: Gmail Trigger, Extract From File, Text Classifier, Information Extractor, ERPNext node (fall back to HTTP Request + ERPNext REST API if the node lacks something), Gmail (create draft), Postgres (or Google Sheets) for the log.
- Small Python/JS Code nodes only where n8n can't do it (fuzzy matching, NIP/IBAN checksum).
- **VAT white list API:** `https://wykazpodatnikowvat.mf.gov.pl/api/` (the old `wl-api.mf.gov.pl` host is retired since 1.12.2026). No API key. `search` is limited to 100 requests/day → cache results per NIP for the day.

## Repo structure
```
inbox-to-erp/
  core/                     # the pipeline, same for every client
    pipeline.py             #   intake -> normalize -> classify -> extract -> checks -> act -> review -> log
    adapters/               #   gmail (intake), erpnext + pgtable (targets)
    js/                     #   Code-node JavaScript + unit tests
  capsules/<client>/        # everything client-specific: capsule.json, prompts, schemas, replies, seed, fixtures, test emails
  workflows/<client>.json   # generated n8n workflows (no credentials)
  scripts/                  # build_workflow, seed, reset_demo, e2e, check_workflow, make_walkthrough
  db/init.sql               # email log, metrics, VAT white list cache
  docs/                     # CAPSULE.md, walkthrough video
  .agent/                   # harness: verify (fast/full), hooks, mistakes ledger
```

## Milestones

### M1 — Infrastructure (day 1)
- [x] `docker-compose.yml` with n8n + Postgres; n8n at http://localhost:5678.
- [x] ERPNext running via frappe_docker; site created, admin login works.
- [x] ERPNext API key/secret created; n8n can GET `/api/resource/Item` from ERPNext.
- [x] Seed script: 30 items (heat pumps, parts), 10 customers, 5 suppliers.
- [x] Gmail OAuth set up in n8n (Google Cloud OAuth client, redirect to localhost). Test Gmail account.
**Done when:** a test email in Gmail triggers n8n and the workflow can read an ERPNext item.

### M2 — Classify + log (day 1–2)
- [x] Classifier prompt in `prompts/`; returns type + confidence.
- [x] PDF attachments converted to text and included.
- [x] Every email logged to Postgres.
- [x] 10 test emails covering all 5 types.
**Done when:** ≥ 9/10 test emails classified correctly; all logged.

### M3 — ORDER and INQUIRY branches (day 2)
- [x] `schemas/order.json` (customer, items[code?, name, qty, unit], requested date, notes).
- [x] Item matching: exact code first, then fuzzy name; each line gets a match score.
- [x] Draft Sales Order in ERPNext; low-score lines flagged in the order note.
- [x] Draft Gmail reply (confirmation in the sender's language).
- [x] INQUIRY → Lead in ERPNext + draft reply.
**Done when:** a German PDF order produces a correct draft Sales Order and a draft reply in < 30 s.

### M4 — COST_INVOICE and COMPLAINT branches (day 3)
- [x] `schemas/invoice.json` (supplier, NIP, bank account, invoice no., dates, net/VAT/gross).
- [x] NIP + bank account checksum, then white list check (with daily cache).
- [x] Draft Purchase Invoice in ERPNext; HOLD flag when the account is not on the list or differs from earlier invoices of that supplier.
- [x] COMPLAINT → ERPNext Issue; scheduled check escalates issues open > 24 h.
- [x] OTHER / low confidence → Gmail label "Do sprawdzenia" + notification.
**Done when:** an invoice with a swapped bank account ends up as HOLD with a clear reason.

### M5 — Demo-ready (day 4)
- [ ] 20 test emails (PL/DE/EN, messy PDFs, ambiguous cases) + a script that sends them to the test inbox.
- [ ] Simple metrics from the log: emails processed, % automatic vs human, avg time, avg cost per email.
- [x] Export workflows to `workflows/`, verify no secrets.
- [x] Then (only then): README with diagram, how to run in 3 commands, risks and limits, 60–90 s video.

## Out of scope for now
SAP, Peppol/KSeF, VIES, UI app, auth, deployment to cloud, auto-sending anything.
