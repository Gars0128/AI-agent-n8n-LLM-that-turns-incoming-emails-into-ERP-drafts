-- Demo-only VAT white list entries for the invented suppliers of capsules/biuro-demo (day NULL = fixture).
INSERT INTO wl_cache (nip, day, response) SELECT '6260181591', NULL, '{"result": {"subject": {"name": "PAPIERNIK HURT SP. Z O.O.", "nip": "6260181591", "statusVat": "Czynny", "accountNumbers": ["72083016613186091390996030"]}, "requestId": "demo-fixture"}}'::jsonb
  WHERE NOT EXISTS (SELECT 1 FROM wl_cache WHERE nip = '6260181591' AND day IS NULL);
INSERT INTO wl_cache (nip, day, response) SELECT '9246281949', NULL, '{"result": {"subject": {"name": "CHMURA KSIĘGOWA SP. Z O.O.", "nip": "9246281949", "statusVat": "Czynny", "accountNumbers": ["67821993518190937865797543"]}, "requestId": "demo-fixture"}}'::jsonb
  WHERE NOT EXISTS (SELECT 1 FROM wl_cache WHERE nip = '9246281949' AND day IS NULL);
INSERT INTO wl_cache (nip, day, response) SELECT '3319487577', NULL, '{"result": {"subject": {"name": "CZYSTO SERWIS ANNA WRÓBEL", "nip": "3319487577", "statusVat": "Czynny", "accountNumbers": ["40491186252760189555979711"]}, "requestId": "demo-fixture"}}'::jsonb
  WHERE NOT EXISTS (SELECT 1 FROM wl_cache WHERE nip = '3319487577' AND day IS NULL);
-- a NIP with a broken checksum: not in the register (keeps the test off the live API)
INSERT INTO wl_cache (nip, day, response) SELECT '5710497462', NULL, '{"result": {"subject": null, "requestId": "demo-fixture"}}'::jsonb
  WHERE NOT EXISTS (SELECT 1 FROM wl_cache WHERE nip = '5710497462' AND day IS NULL);
