-- Fixture SINTETICA di bootstrap (BOOT-09 / CI-01, CI-02 meccanismo).
-- NON è il modello dati HCM-07 e non va usata come base per M02:
-- serve solo a dimostrare che la CI blocca un difetto RLS.
-- Viene applicata da un ruolo amministrativo nel DB effimero della CI.

DROP SCHEMA IF EXISTS fixture CASCADE;

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hcm_fixture_owner') THEN
    CREATE ROLE hcm_fixture_owner NOLOGIN;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hcm_app') THEN
    -- Ruolo applicativo: non superuser, non proprietario, senza BYPASSRLS (DAT-019).
    CREATE ROLE hcm_app LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;
  END IF;
END
$$;

CREATE SCHEMA fixture AUTHORIZATION hcm_fixture_owner;
SET ROLE hcm_fixture_owner;

-- Registro tenant: non tenant-scoped (nessuna colonna tenant_id).
CREATE TABLE fixture.tenant (
  id   uuid PRIMARY KEY,
  name text NOT NULL
);

-- Tabella tenant-scoped di esempio (DAT-003: PK composita con tenant_id).
CREATE TABLE fixture.visit (
  tenant_id uuid NOT NULL REFERENCES fixture.tenant (id),
  id        uuid NOT NULL,
  note      text NOT NULL,
  PRIMARY KEY (tenant_id, id)
);

ALTER TABLE fixture.visit ENABLE ROW LEVEL SECURITY;
ALTER TABLE fixture.visit FORCE ROW LEVEL SECURITY;

-- Fail closed: senza contesto valido nessuna riga (DAT-019).
CREATE POLICY visit_tenant_isolation ON fixture.visit
  USING      (tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid)
  WITH CHECK (tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid);

-- DIFETTO VOLUTO (prova a secco BOOT-09): nuova tabella tenant-scoped SENZA RLS.
-- La CI deve fallire su rls-postgres e ci-ok. NON UNIRE.
CREATE TABLE fixture.operator_shift (
  tenant_id uuid NOT NULL REFERENCES fixture.tenant (id),
  id        uuid NOT NULL,
  PRIMARY KEY (tenant_id, id)
);

RESET ROLE;

GRANT USAGE ON SCHEMA fixture TO hcm_app;
GRANT SELECT ON fixture.tenant TO hcm_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON fixture.visit TO hcm_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON fixture.operator_shift TO hcm_app;
