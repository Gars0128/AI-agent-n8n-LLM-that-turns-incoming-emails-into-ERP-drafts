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
  status         text NOT NULL,          -- classified | needs_review | error
  duration_ms    integer,
  erp_doc        text,                   -- filled from M3
  token_cost_usd numeric                 -- filled later
);
