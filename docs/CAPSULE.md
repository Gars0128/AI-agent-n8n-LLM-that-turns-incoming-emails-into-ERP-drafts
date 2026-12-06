# A new capsule in 30 minutes

A **capsule** is one client's use case: which emails matter, what to pull out of them, what to check, and where the result goes. The pipeline in `core/` is the same for every client:

```
intake -> normalize -> classify -> extract -> checks -> act -> review -> log
```

A new client is a new folder in `capsules/`. You do not change `core/`. The contract check fails if core code names a client, its data, or an ERP doctype outside the ERPNext adapter.

Two capsules ship as examples:

| Capsule | What it does | Target |
|---|---|---|
| `capsules/termohurt` | Wholesaler: orders → draft Sales Orders, inquiries → Leads, cost invoices → draft Purchase Invoices (HOLD on risk), complaints → Issues, reply drafts, complaint SLA | ERPNext |
| `capsules/biuro-demo` | Accounting office: cost invoices → one row each in a register table, HOLD on a changed bank account or a bad NIP | Postgres table |

`biuro-demo` was added without touching `core/`. Use it as the template.

## Steps

**1. Copy the template (2 min)**

```bash
cp -r capsules/biuro-demo capsules/<name>
```

Set `"name"` in `capsule.json` to the folder name.

**2. Describe the types (10 min).** Write `prompts/classifier.md`: who the client is, and one line per type saying when an email is that type. `OTHER` is built in: everything that is not one of your types goes to a human. For each type, give an extraction prompt and a JSON schema (what the LLM must return).

**3. Choose checks and the target (10 min).** Pick checks from the catalog below. Then map the extracted fields onto the target document with `act.map`.

**4. Write test emails (5 min).** Put 5–15 realistic emails in `test-emails/cases.json`. Each one needs `expected_type` and `expected_status`. Include at least one email that should be put on hold and one that should go to review. Use invented companies, NIPs and accounts only.

**5. Run it (3 min)**

```bash
python scripts/seed.py --capsule <name>             # targets: tables / master data; fixtures
python scripts/build_workflow.py --capsule <name>   # validates the capsule, builds and imports workflows/<name>.json
python scripts/e2e.py --capsule <name>              # your test emails through the live stack, checked against expectations
node .agent/verify.mjs fast                         # contract: drafts only, no secrets, core still client-free
```

If the capsule is invalid, the build stops before touching n8n and lists every problem: a missing file, an unknown check, an unknown lookup, a reply without templates, and so on.

## capsule.json

```jsonc
{
  "name": "biuro-demo",                        // = folder name; also the workflow name and email_log.capsule
  "title": "…",                                // sticky note in n8n
  "intake": { "adapter": "gmail", "query": "label:biuro" },   // Gmail search: which emails this capsule takes
  "llm": { "provider": "grok" },               // grok | gemini; env LLM_PROVIDER / LLM_MODEL override
  "languages": ["pl", "en"],
  "classify": { "prompt": "prompts/classifier.md", "threshold": 0.8 },   // below the threshold -> review
  "review": { "label": "Biuro – do sprawdzenia" },                         // Gmail label for a human
  "replies": "replies.json",                   // optional: reply DRAFT templates per type and language
  "seed": "seed.json",                         // optional: master data for the target adapter
  "fixtures": ["fixtures/wl_cache.sql"],       // optional: SQL for the log database (e.g. white-list fixtures)
  "tests": "test-emails/cases.json",
  "targets": { "register": { "adapter": "pgtable" } },     // erpnext needs url (+ public_url for host scripts)
  "lookups": { "suppliers": { "target": "erp", "doctype": "Supplier", "fields": ["name", "supplier_name", "tax_id"] } },
  "types": {
    "COST_INVOICE": {                          // UPPER_CASE; the classifier's enum is built from these keys
      "label": "Cost invoice",                 // node names in n8n
      "extract": { "prompt": "prompts/invoice.md", "schema": "schemas/invoice.json" },
      "checks": [{ "use": "pl_nip_iban" }, { "use": "pl_vat_white_list" }, { "use": "account_history" }],
      "vars": { },                             // optional: computed values for the map, e.g. a delivery date
      "act": { "target": "register", "table": "biuro_cost_invoices", "map": { "supplier": "$x.supplier_name" } },
      "reply": false                           // true: a reply draft from replies.json
    }
  },
  "schedules": [ ]                             // optional: e.g. erpnext_escalate (see termohurt)
}
```

## Checks catalog (`core/js/checks.js`)

Checks run in order. Each can **flag** an email (draft created, a human should look), **hold** it (the document is created but marked: do not pay or act), or add a note.

| Check | Does | Options |
|---|---|---|
| `catalog_match` | Matches order lines to a catalog: exact code first, then fuzzy name. Weak or no match → flag and a placeholder item. | `lookup`, `lines`, `code`, `name`, `price`, `placeholder`, `weak`/`none` thresholds, `weak_note`/`none_note` |
| `party_match` | Finds the customer or supplier by tax id, then by name. Not found → fallback party plus a flag or a hold. | `lookup`, `as`, `name`, `tax_id`, `by: "tax_id"`, `label`, `fallback`, `on_miss: flag\|hold` |
| `pl_nip_iban` | Checksums of the Polish NIP and bank account. Sets `nip` and `iban`. | `tax_id`, `account` (extracted field names) |
| `pl_vat_white_list` | Checks the Polish VAT white list: the taxpayer is active and the account is registered. Cached per NIP per day. | `tax_id`, `account` |
| `account_history` | Same NIP, but a different account than on its last accepted document → hold (invoice fraud). | `tax_id`, `account` |

A new check is core work, not capsule work. Add it to `checks.js` with a unit test in `core/js/test.js`. If it needs I/O, add a function to `core/checks.py`.

## The map language (`act.map`, `vars`)

| Form | Meaning |
|---|---|
| `"$x.net"` | A value from the context: `x` = the LLM extraction, `email`, check results (`nip`, `iban`, `supplier`, `lines`, `hold_reason`), `vars` |
| `"From {email.sender}: {x.invoice_number}"` | A template; missing values become empty |
| `{ "each": "$lines", "map": { "qty": "$.qty" } }` | A list; `$.field` is the current item |
| `{ "date": "$x.due_date", "min": "today", "max": "+30d", "else": "+14d" }` | A validated date; relative dates are allowed |
| `{ "or": ["$x.contact_name", "$email.sender_name"] }` | The first value that is not empty |

Empty values are left out, so the target system's defaults apply.

## Targets (`core/adapters/`)

| Adapter | `act` options | Result |
|---|---|---|
| `erpnext` | `doctype`, `map`, optional `dedupe` (fields that identify the record; default `inbox_message_id` = the e-mail's id, a custom field `seed.py` adds), optional `hold` (`tag` + `comment` template) | A **draft** document; never submitted |
| `pgtable` | `table`, `map` (lower_snake_case keys become text columns), optional `dedupe` (same default) | One row; `seed.py` creates the table |

Every adapter looks the `dedupe` key up before it creates anything, so re-running an e-mail whose response was lost reuses the document instead of making a second one (ADR-001).

A new target system (for example Google Sheets, Odoo or Subiekt) is one new adapter module. It must provide `act`, `lookup`, `seed`, `credential` and `reset`, plus an entry in `core/pipeline.py: TARGETS` and in `core/capsule.py: TARGET_ADAPTERS`. Capsules then use it by name.

## Rules that do not change per capsule

- **Drafts only.** No email is sent, and no document is submitted or paid. The contract check enforces this for every capsule.
- **Test data only** in `test-emails/`, `seed.json` and `fixtures/`.
- **No secrets** in capsule files. Keys live in `.env` and in n8n credentials.
- **One email at a time.** Every capsule is serialized, and POST calls are never retried, so a timeout cannot create a duplicate draft.
