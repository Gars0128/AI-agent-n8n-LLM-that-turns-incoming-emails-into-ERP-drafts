-- One row per processed email. Re-processing the same message updates its row.
CREATE TABLE IF NOT EXISTS email_log (
  message_id     text PRIMARY KEY,
  source         text NOT NULL,          -- gmail | test
  received_at    timestamptz,
  logged_at      timestamptz NOT NULL DEFAULT now(),
  sender         text,
  subject        text,
  has_pdf        boolean,
  type           text,                   -- ORDER | INQUIRY | COST_INVOICE | COMPLAINT | OTHER
  confidence     numeric,
  language       text,
  reason         text,
  expected_type  text,                   -- test cases only
  status         text NOT NULL,          -- classified | needs_review | error, then the final status below
  duration_ms    integer,
  erp_doc        text,                   -- filled from M3
  token_cost_usd numeric                 -- filled later
);

-- M3/M4 columns (idempotent for databases created before them)
ALTER TABLE email_log ADD COLUMN IF NOT EXISTS note        text;     -- hold reasons, weak matches, errors
ALTER TABLE email_log ADD COLUMN IF NOT EXISTS nip         text;     -- cost invoices
ALTER TABLE email_log ADD COLUMN IF NOT EXISTS iban        text;     -- cost invoices, NRB digits
ALTER TABLE email_log ADD COLUMN IF NOT EXISTS reply_draft boolean NOT NULL DEFAULT false;
ALTER TABLE email_log ADD COLUMN IF NOT EXISTS capsule     text;     -- which capsule processed it
-- final status: draft_created | draft_needs_check | on_hold | needs_review | error

-- VAT white list responses. day = NULL marks a demo fixture (invented suppliers are not in the real register; capsules/*/fixtures).
CREATE TABLE IF NOT EXISTS wl_cache (
  nip        text NOT NULL,
  day        date,
  response   jsonb NOT NULL,
  fetched_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS wl_cache_nip_day_uq ON wl_cache (nip, day);  -- one live lookup per NIP per day, even under concurrent runs

DROP VIEW IF EXISTS email_metrics;
CREATE VIEW email_metrics AS
SELECT
  capsule,
  count(*)                                                        AS emails_processed,
  count(*) FILTER (WHERE status = 'draft_created')                AS automatic,
  count(*) FILTER (WHERE status <> 'draft_created')               AS needs_human,
  round(100.0 * count(*) FILTER (WHERE status = 'draft_created') / nullif(count(*), 0), 1) AS automatic_pct,
  round(avg(duration_ms))                                         AS avg_duration_ms,
  round(avg(token_cost_usd), 5)                                   AS avg_cost_usd
FROM email_log
WHERE source = 'gmail'
GROUP BY capsule;
