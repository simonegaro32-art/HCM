-- Dati sintetici. Eseguito come amministratore (bypassa RLS solo in setup).
INSERT INTO fixture.tenant (id, name) VALUES
  ('aaaaaaaa-0000-4000-8000-000000000001', 'Tenant A sintetico'),
  ('bbbbbbbb-0000-4000-8000-000000000002', 'Tenant B sintetico');

INSERT INTO fixture.visit (tenant_id, id, note) VALUES
  ('aaaaaaaa-0000-4000-8000-000000000001', 'aaaaaaaa-1111-4000-8000-000000000001', 'A-1'),
  ('aaaaaaaa-0000-4000-8000-000000000001', 'aaaaaaaa-1111-4000-8000-000000000002', 'A-2'),
  ('bbbbbbbb-0000-4000-8000-000000000002', 'bbbbbbbb-1111-4000-8000-000000000001', 'B-1');
