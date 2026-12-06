# inbox-to-erp

**An email lands in Gmail. A few seconds later, a draft document is waiting in the ERP for a person to approve.**

![Walkthrough: emails → n8n → ERPNext drafts](docs/walkthrough.gif)

*70-second walkthrough ([MP4](docs/walkthrough.mp4)): email → n8n workflow → ERPNext draft. The ERPNext screens are real screenshots, and the workflow graph is the real generated one.*

This is an n8n workflow with an LLM. It reads incoming emails in Polish, German and English, including PDF attachments. It works out what each email is: an order, an inquiry, a supplier invoice, a complaint, or something else. It then creates a **draft** in ERPNext and a **draft** reply in Gmail.

Nothing is ever sent, submitted or paid automatically. A human approves every step.

Demo company: *TermoHurt Sp. z o.o.*, a fictional Polish wholesaler of heat pumps. All companies, tax IDs (NIP) and bank accounts are invented.

It is built to be reused: one **core** pipeline, and one **capsule** (a config folder) per client. See [How it is built](#how-it-is-built-one-core-many-clients).

```mermaid
flowchart LR
  A[Gmail<br/>new email + PDF] --> B[n8n: PDF → text]
  B --> C{LLM classifier}
  C -->|ORDER| D[extract lines<br/>match catalog] --> D2[ERPNext<br/>draft Sales Order]
  C -->|INQUIRY| E[ERPNext Lead]
  C -->|COST_INVOICE| F[NIP + IBAN checksum<br/>VAT white list] --> F2[ERPNext draft<br/>Purchase Invoice<br/>HOLD if suspicious]
  C -->|COMPLAINT| G[ERPNext Issue<br/>24 h SLA escalation]
  C -->|OTHER / unsure| H[Gmail label<br/>“Do sprawdzenia”]
  D2 & E & G --> R[Gmail draft reply<br/>in sender's language]
  D2 & E & F2 & G & H --> L[(Postgres log<br/>+ metrics)]
```

## How it is built: one core, many clients

Every client goes through the same eight stages. What changes per client is only configuration.

```mermaid
flowchart LR
  subgraph CORE["core/ — same code for every client"]
    direction LR
    I[intake] --> N[normalize] --> C[classify] --> X[extract] --> K[checks] --> A[act] --> R[review] --> L[log]
  end
  subgraph CAP["capsules/client-name/ — configuration only"]
    T[types + prompts<br/>schemas + checks<br/>field mapping + replies<br/>test emails]
  end
  subgraph AD["core/adapters/"]
    G[Gmail] ~~~ E[ERPNext] ~~~ P[Postgres table] ~~~ M[LLM: Grok / Gemini]
  end
  CAP -- "scripts/build_workflow.py" --> CORE
  CORE --- AD
```

| Where | What lives there |
|---|---|
| [`core/pipeline.py`](core/pipeline.py) | **The core**: the eight stages, wired into an n8n workflow |
| [`core/adapters/`](core/adapters/) | Connections to outside systems: Gmail (in), ERPNext and a Postgres table (out). A new system is one new file here. |
| [`core/js/`](core/js/) | Logic that runs inside n8n: the checks catalog (NIP/IBAN, VAT white list, catalog and party matching), field mapping, results, unit tests |
| [`capsules/termohurt/`](capsules/termohurt/) | Client 1, a wholesaler: orders, inquiries, invoices and complaints become ERPNext drafts |
| [`capsules/biuro-demo/`](capsules/biuro-demo/) | Client 2, an accounting office: cost invoices become a register table, with HOLD on a changed bank account. **Built from config only, with no change in core.** |
| [`workflows/`](workflows/) | The generated n8n workflows, one per capsule. Never edited by hand. |
| [`scripts/`](scripts/) | Build, seed, reset, end-to-end test, contract check, walkthrough video |

A new client is one folder: `capsule.json`, a few prompts and schemas, and test emails. Guide: [docs/CAPSULE.md](docs/CAPSULE.md) ("a new capsule in 30 minutes"). An automated check fails the build if client-specific text ever leaks into `core/`.

## Walkthrough: one email, end to end

### 1. A customer sends an order as a German PDF

```
From: einkauf@waermetechnik-brandt.example
Subject: Bestellung BW-7790
Attachment: BW-7790.pdf

BESTELLUNG Nr. BW-7790
1  Luft-Wasser-Wärmepumpe 12 kW Split (TH-HP-12S)  2 Stk
2  Umwälzpumpe 25-60                               4 Stk
3  Wandkonsole für Außeneinheit                    2 Stk
4  Propylenglykol 20 l                             3 Kanister
Gewünschter Liefertermin: KW 51 / 2026
```

### 2. n8n picks the email up within a minute

The Gmail Trigger polls the inbox. The workflow then:

1. Turns the PDF into text.
2. Asks the LLM what kind of email this is. Answer: `ORDER`, language `de`.
3. Extracts the customer, the order number, the lines and the delivery date. The prompt converts "KW 51" to that week's Friday: **2026-12-18**.
4. Matches each line to the ERP catalog. An exact item code wins. Otherwise it fuzzy-matches the name, which the LLM has also translated into Polish. *Umwälzpumpe 25-60* becomes `TH-SP-PUMP-25`, and *Wandkonsole* becomes `TH-AC-BRKT`.

Lines with a weak match are not dropped. They go into the order as **"DO SPRAWDZENIA"** (to check) so that a person sees them.

### 3. A draft Sales Order appears in ERPNext

Open <http://localhost:8080/app/sales-order> and log in as `Administrator` / `admin`.

```
SAL-ORD-2026-00004   Draft   Wärmetechnik Brandt GmbH   PO BW-7790   delivery 2026-12-18
  TH-HP-12S         2 × 33 200.00
  TH-SP-PUMP-25     4 ×    610.00
  TH-AC-BRKT        2 ×    290.00
  TH-AC-GLYCOL-20   3 ×    310.00
  Grand total       70 350.00 PLN
```

Prices come from the ERP price list, not from the LLM. The order stays a **Draft** until someone clicks *Submit*.

### 4. A draft reply waits in Gmail

The reply is written in the sender's language and is saved under **Drafts**. It is never sent:

> Guten Tag, vielen Dank für Ihre Bestellung BW-7790. Wir haben sie unter der Nummer SAL-ORD-2026-00004 erfasst…

### 5. Everything is logged

There is one row per email in Postgres, with its type, status, ERP document, duration and notes. The `email_metrics` view sums them up:

```
docker exec inbox-to-erp-postgres-1 psql -U inbox -d inbox_log -c "select * from email_metrics"
```

## The other branches

| Email | What ends up in ERPNext | Where to look |
|---|---|---|
| Supplier invoice | Draft **Purchase Invoice**. The tax ID (NIP) and bank account are checked with checksums, then against the Polish VAT white list (cached per day). If the account is not on the list, or differs from that supplier's earlier invoices, the invoice gets the tag **HOLD** and the reason is posted as a comment on it. | `/app/purchase-invoice` |
| Inquiry | A **Lead** with the request in its notes, plus a draft reply. | `/app/lead` |
| Complaint | An **Issue**, plus a draft reply. Every hour, issues open for more than 24 h get priority *High* and an escalation comment. | `/app/issue` |
| Newsletter, auto-reply, unsure | No document. The email gets the Gmail label **"Do sprawdzenia"** (to check). | Gmail |

Example: a supplier invoice that asks you to pay into a *new* bank account.

```
HOLD – Komponenty Chłodnicze Mazur Sp. z o.o.        Draft   9 400.00 net
HOLD – do not pay before checking: account 4890…0297 is not on the white list for NIP 4231948758;
account differs from earlier invoices of this supplier (was 6592…6617).
```

## Results on the test set

The test set has 12 emails: Polish, German and English, PDFs, a newsletter, an auto-reply, and an invoice with a swapped bank account.

| | |
|---|---|
| Correct classification | **12 / 12** |
| Draft created in ERPNext | 10 / 10 business emails (the other 2 correctly sent to a human) |
| Swapped-account invoice | caught as HOLD |
| Time per email | 2–5 s, 3.2 s on average in the latest run |
| LLM cost per email | ~1,600 input + ~125 output tokens ≈ **$0.0023, under 1 grosz** (grok-4.3 list price; printed by every e2e run) |

The workflow asks for `grok-4-1-fast-non-reasoning`; xAI currently answers as `grok-4.3`, so cost is computed at the grok-4.3 price.

Run them yourself in n8n: open the workflow and click **Test: run test emails**.

## Run it

You need Docker and Python 3.10+.

```bash
cp .env.example .env                       # then set N8N_ENCRYPTION_KEY and POSTGRES_PASSWORD
docker compose -p erpnext -f erpnext/pwd.yml up -d   # ERPNext on :8080 first: n8n joins its network (first start takes a few minutes)
docker compose up -d                        # n8n on :5678, Postgres for the log
python scripts/seed.py                      # per capsule: ERPNext company, items, customers, suppliers (API keys into .env); tables; fixtures
python scripts/build_workflow.py            # one workflow per capsule; creates ERP + Postgres credentials, imports and publishes
```

Then add two credentials in the n8n UI (<http://localhost:5678>), and run `build_workflow.py` again so it links them:

- **Gmail OAuth2**: needs a Google Cloud OAuth client with the Gmail API enabled. Use a test account.
- **An LLM key**: xAI by default.

To start a demo from a clean state, and to re-record the walkthrough:

```bash
python scripts/reset_demo.py --capsule termohurt   # deletes the drafts, leads, issues and the log; seed data stays
# n8n: click "Test: run test emails", then "Test: run Complaint SLA now"
python scripts/make_walkthrough.py          # docs/walkthrough.mp4 + .gif (needs Playwright + ffmpeg)
```

## Switching the LLM

Every AI step uses one shared *Chat Model* node. To switch provider:

```bash
LLM_PROVIDER=gemini python scripts/build_workflow.py           # or grok (default)
LLM_MODEL=grok-4-1-fast-non-reasoning python scripts/build_workflow.py
```

In the n8n UI you can also swap the Chat Model node for OpenAI, Anthropic or Ollama. Nothing else depends on the vendor.

## The workflow

Each capsule becomes one n8n workflow, `workflows/<capsule>.json` (TermoHurt: `workflows/termohurt.json`), with these entry points:

| Trigger | Use |
|---|---|
| Gmail Trigger | Production: every new email |
| Test: run test emails | Pushes the capsule's `test-emails/cases.json` straight through the pipeline, without Gmail |
| Test: put test emails into Gmail inbox | Inserts the same cases, PDFs included, into the inbox with `messages.insert`. Nothing is sent. |
| Complaint SLA · every hour | Complaint SLA escalation (a schedule of the TermoHurt capsule) |
| Test: run Complaint SLA now | The same SLA check, run on demand |

The pipeline lives in `core/` (stages, adapters, the JavaScript of the Code nodes in `core/js/`, tested by `node core/js/test.js`). Everything client-specific (types, prompts, schemas, checks, field mapping, replies, test emails) lives in `capsules/<name>/`. `scripts/build_workflow.py` generates the workflows from both. Re-running it overwrites edits made in the n8n UI.

## Tests

| Layer | Command | Time | Checks |
|---|---|---|---|
| Unit + contract | `node .agent/verify.mjs fast` | < 1 s | item matching, NIP/IBAN checksums, every Code node parses, workflow graph and `$('Node')` references, **drafts only**, no retried POSTs (no duplicate drafts), no secrets, JSON in sync with the generator, core free of client strings |
| End to end | `node .agent/verify.mjs full` | ~2.5 min | per capsule: resets its demo data, runs its test emails through the live stack with the real LLM, and asserts type, status, target document, HOLD reason and the 30 s budget per email |

Production executions run one at a time (`N8N_CONCURRENCY_PRODUCTION_LIMIT=1`), so overlapping Gmail polls cannot race.

## Safety rules

- **Drafts only.** No email is sent, and no ERP document is submitted or paid.
- **Test data only.** All companies, NIPs and IBANs are invented.
- **No secrets in git.** Keys live in `.env` (git-ignored) and in n8n's encrypted credentials. The exported workflow JSON contains only credential IDs.

## How I built it

I built it with Claude Code as the coding agent, in a harness that follows Lauren Tan's approach: a check beats a prompt.
`node .agent/verify.mjs fast` (unit + workflow contract) must be green before the agent may call a change done, and `full` adds the live end-to-end run.
Every mistake the agent made goes into [`.agent/mistakes.md`](.agent/mistakes.md) and ends as an automated check or a design change. For example, a retried POST that duplicated ERP drafts is now a contract rule. Each rule has a self-test that shows it failing. The four biggest of these are written up as architecture decisions in [`docs/decisions/`](docs/decisions/).

## Known limits

- Only the first PDF attachment is read, and only text PDFs work. There is no OCR for scans.
- The invented suppliers are not in the real VAT white list, so `capsules/termohurt/fixtures/wl_cache.sql` provides fake register entries for them. Real NIPs go to the live API.
- An inquiry from an existing lead is not appended to that lead's notes.
- The LLM's self-reported confidence is nearly constant (0.95, or 1.0 for `OTHER`), so it is logged but not trusted. The "unsure" route is driven by the `OTHER` type, failed extractions and failed checks. A real signal, such as two independent classifications that must agree, would double the LLM cost.
- Cost is measured per test run (average per email, from n8n's token counts). It is not stored per email yet (`token_cost_usd` is empty).
- Gmail OAuth in Google's *testing* mode expires every 7 days.
