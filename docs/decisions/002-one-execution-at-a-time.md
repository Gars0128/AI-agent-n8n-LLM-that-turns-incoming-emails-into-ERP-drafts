# ADR-002: one workflow execution at a time

Status: accepted · Date: 2026-12-05

**Problem.** Gmail polls every minute. When one run took longer than a minute, the next poll started in parallel and both raced on shared state: leads, invoice history, the VAT white-list cache (two inserts for the same NIP and day).
**Options.** A) locks in Postgres around each shared write: more code in every branch. B) a queue with workers: right at scale, too heavy for a few dozen emails a day. C) let n8n run one production execution at a time, and make the cache write idempotent anyway.
**Decision.** C. Throughput is far above the real load (about 3 s per email). The cache gets a unique `(nip, day)` key with upsert, so even a parallel run could not duplicate it.
**Enforced by.** `N8N_CONCURRENCY_PRODUCTION_LIMIT=1` in `docker-compose.yml`; the unique index on `wl_cache`. Not load-tested: a known gap.
