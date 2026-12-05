-- Demo-only VAT white list entries for the invented suppliers in seed/seed.json (generated).
INSERT INTO wl_cache (nip, day, response) SELECT '4231948758', NULL, '{"result": {"subject": {"name": "KOMPONENTY CHŁODNICZE MAZUR SP. Z O.O.", "nip": "4231948758", "statusVat": "Czynny", "accountNumbers": ["65924402685995289078666617"]}, "requestId": "demo-fixture"}}'::jsonb
  WHERE NOT EXISTS (SELECT 1 FROM wl_cache WHERE nip = '4231948758' AND day IS NULL);
INSERT INTO wl_cache (nip, day, response) SELECT '8491186253', NULL, '{"result": {"subject": {"name": "TRANSPORT-EKSPRES LEWANDOWSKI", "nip": "8491186253", "statusVat": "Czynny", "accountNumbers": ["43603137215901092815901396"]}, "requestId": "demo-fixture"}}'::jsonb
  WHERE NOT EXISTS (SELECT 1 FROM wl_cache WHERE nip = '8491186253' AND day IS NULL);
INSERT INTO wl_cache (nip, day, response) SELECT '3760189559', NULL, '{"result": {"subject": {"name": "ELEKTRO-HURT DĄBROWSKI SP. Z O.O.", "nip": "3760189559", "statusVat": "Czynny", "accountNumbers": ["39245957117777412154728038"]}, "requestId": "demo-fixture"}}'::jsonb
  WHERE NOT EXISTS (SELECT 1 FROM wl_cache WHERE nip = '3760189559' AND day IS NULL);
INSERT INTO wl_cache (nip, day, response) SELECT '6979711479', NULL, '{"result": {"subject": {"name": "BIURO RACHUNKOWE KAMIŃSKA", "nip": "6979711479", "statusVat": "Czynny", "accountNumbers": ["23528084148525388853933633"]}, "requestId": "demo-fixture"}}'::jsonb
  WHERE NOT EXISTS (SELECT 1 FROM wl_cache WHERE nip = '6979711479' AND day IS NULL);
INSERT INTO wl_cache (nip, day, response) SELECT '2049746501', NULL, '{"result": {"subject": {"name": "MAGAZYNY LOGISTYCZNE WÓJCIK SP. Z O.O.", "nip": "2049746501", "statusVat": "Czynny", "accountNumbers": ["73875004743957551313735379"]}, "requestId": "demo-fixture"}}'::jsonb
  WHERE NOT EXISTS (SELECT 1 FROM wl_cache WHERE nip = '2049746501' AND day IS NULL);
