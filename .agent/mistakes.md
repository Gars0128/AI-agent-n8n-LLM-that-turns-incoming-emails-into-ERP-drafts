# Agent mistakes ledger
| id | class of mistake | seen | level | enforced by | proven |
|----|------------------|------|-------|-------------|--------|
| M1 | re-running the workflow re-processes finished emails and overwrites their final status | 1 | L5 | `Find previous run` → `New email?` guard in the workflow; e2e asserts final statuses | e2e green on a clean run |
| M2 | retrying a POST that timed out creates a duplicate ERP draft | 1 | L3 | `check_workflow.py`: retries only on GET/PUT | self-test rule `duplicates on timeout` |
| M3 | n8n → ERPNext calls via host.docker.internal silently dropped (Docker Desktop) | 2 | L5 | shared Docker network `erpnext_frappe_network`, ERP = `erpnext-frontend-1:8080` | 3 clean 12/12 runs after the change |
| M4 | hand-editing the generated workflow JSON, or forgetting to rebuild it | 1 | L4+L3 | protect hook on `workflows/**`; `check_workflow.py` fails when the JSON is stale | sync check regenerates and diffs |
| M5 | a node renamed, `$('Old name')` left dangling in another node | 0 | L3 | `check_workflow.py` reference check (47 refs) | self-test rule `references missing` |
| M6 | broken JS in a Code node only discovered at runtime in n8n | 0 | L3 | `core/js/test.js` parses every deployed Code node | appended `const x = ;` → test failed on "Route" |
| M7 | overlapping Gmail polls race on leads, invoice history, white-list cache | 0 | L5 | `N8N_CONCURRENCY_PRODUCTION_LIMIT=1`; unique `wl_cache (nip, day)` + upsert | config + index applied; not load-tested |
| M9 | a lost create response (timeout after save) + a re-run makes a second document | 0 | L5+L3 | idempotency key looked up before every create (`dedupe`, default `inbox_message_id`); contract rule `re-run duplicates` | self-test rule fires; e2e `lost_response` gets the same document back |
| M8 | HOLD reason invisible in ERPNext UI (on_hold needs submit; remarks tab hidden) | 1 | L5 | HOLD tag + reason comment on the draft; e2e asserts the reason text | e2e green |
