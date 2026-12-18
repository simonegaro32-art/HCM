"""Migrazione 0034: rientro del mezzo in sede (W-VEH-007; REQ-VEH-007, HCM-07 §8 `vehicle_operational_event`,
DAT-011, DEC-75).

Ruoli reali. Provati: forma dello schema, RLS FORCE con policy unica USING e WITH CHECK (positivo e negativo
cross-tenant col ruolo applicativo, contesto assente = nessuna riga), FK composte (preparazione di un altro
veicolo impossibile), istante di registrazione fissato dal database, rientro piu vecchio di 24 ore rifiutato,
sola aggiunta per chiunque, nuova origine `rientro` delle indisponibilita (altre origini rifiutate),
privilegi minimi (nessun UPDATE o DELETE), downgrade fail closed con righe e pulito senza, nuovo upgrade.
Dati sintetici."""
# ruff: noqa: E501, S608 (righe lunghe di SQL e commenti; SQL con soli letterali costanti del test)

from __future__ import annotations

import uuid
from collections.abc import Iterator
from typing import Any

import psycopg
import pytest

from hcm_backend import migrate
from tests.account_ambiente import Azienda, azienda_nuova, inserisci
from tests.veicoli_ambiente import inserisci_veicolo, svuota_veicoli_di_prova
from tests.versione_testa import VERSIONE_TESTA

pytestmark = pytest.mark.db
TABELLA = "vehicle_operational_event"
ALTRI_RUOLI = ("hcm_maintenance", "hcm_retention", "hcm_platform")
INSERIBILI = {
    "tenant_id",
    "vehicle_id",
    "type",
    "occurred_at",
    "source",
    "recorded_by",
    "preparation_minutes",
    "preparation_unavailability_id",
}


@pytest.fixture(scope="module")
def schema(owner_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "upgrade", "head")
    yield owner_dsn
    svuota_veicoli_di_prova(owner_dsn)
    migrate.run(owner_dsn, "downgrade", "base")


@pytest.fixture(autouse=True)
def _pulito(schema: str) -> Iterator[None]:
    yield
    svuota_veicoli_di_prova(schema)


def versione(dsn: str) -> str:
    with psycopg.connect(dsn) as c:
        riga = c.execute("SELECT version_num FROM alembic_version").fetchone()
    assert riga is not None
    return str(riga[0])


def come(dsn: str, tenant: uuid.UUID | None) -> psycopg.Connection[Any]:
    c = psycopg.connect(dsn)
    if tenant is not None:
        c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(tenant),))
    return c


def _base(dsn: str) -> tuple[Azienda, uuid.UUID, uuid.UUID]:
    az = azienda_nuova(dsn)
    attore = inserisci(dsn, az, "amministrativo", [az.s1])
    return az, attore, inserisci_veicolo(dsn, az.id, az.s1, "V1", None)  # type: ignore[arg-type]


def preparazione(
    dsn: str, az: Azienda, veicolo: uuid.UUID, attore: uuid.UUID, origine: str = "rientro"
) -> uuid.UUID:
    with come(dsn, az.id) as c:
        riga: Any = c.execute(
            "INSERT INTO vehicle_unavailability (tenant_id, vehicle_id, period, reason_code, source, created_by) "
            "VALUES (%s, %s, tstzrange(now(), now() + interval '30 minutes', '[)'), 'preparazione', %s, %s) "
            "RETURNING id",
            (az.id, veicolo, origine, attore),
        ).fetchone()
        c.commit()
    return uuid.UUID(str(riga[0]))


def rientro(
    dsn: str,
    az: Azienda,
    veicolo: uuid.UUID,
    attore: uuid.UUID,
    quando: str = "now()",
    blocco: uuid.UUID | None = None,
    tenant: uuid.UUID | None = None,
) -> uuid.UUID:
    with come(dsn, az.id) as c:
        riga: Any = c.execute(
            "INSERT INTO vehicle_operational_event (tenant_id, vehicle_id, type, occurred_at, source, recorded_by, "
            f"preparation_minutes, preparation_unavailability_id) VALUES (%s, %s, 'rientro', {quando}, 'hub', %s, "
            "30, %s) RETURNING id",
            (tenant or az.id, veicolo, attore, blocco),
        ).fetchone()
        c.commit()
    return uuid.UUID(str(riga[0]))


def test_schema_rls_force_e_privilegi_minimi(schema: str) -> None:
    assert versione(schema) == VERSIONE_TESTA
    with psycopg.connect(schema) as c:
        assert c.execute(
            "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = %s", (TABELLA,)
        ).fetchone() == (True, True)
        politiche = c.execute(
            "SELECT polname, polcmd, pg_get_expr(polqual, polrelid) IS NOT NULL, "
            "pg_get_expr(polwithcheck, polrelid) IS NOT NULL FROM pg_policy WHERE polrelid = %s::regclass",
            (TABELLA,),
        ).fetchall()
        assert politiche == [(f"{TABELLA}_tenant", "*", True, True)]
        for priv in ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE"):
            assert c.execute(
                "SELECT has_table_privilege('hcm_runtime', %s, %s)", (TABELLA, priv)
            ).fetchone() == (priv == "SELECT",), priv
            for ruolo in ALTRI_RUOLI:
                if c.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (ruolo,)).fetchone():
                    assert c.execute(
                        "SELECT has_table_privilege(%s, %s, %s)", (ruolo, TABELLA, priv)
                    ).fetchone() == (False,), (ruolo, priv)
        for (colonna,) in c.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name = %s", (TABELLA,)
        ).fetchall():
            for priv, ammesse in (("INSERT", INSERIBILI), ("UPDATE", set())):
                assert c.execute(
                    "SELECT has_column_privilege('hcm_runtime', %s, %s, %s)", (TABELLA, colonna, priv)
                ).fetchone() == (colonna in ammesse,), (colonna, priv)


def test_rls_cross_tenant_e_fk_composte(schema: str, app_dsn: str) -> None:
    az, attore, veicolo = _base(schema)
    altra, attore_altra, veicolo_altra = _base(schema)
    blocco = preparazione(schema, az, veicolo, attore)
    rientro(schema, az, veicolo, attore, blocco=blocco)
    with come(app_dsn, az.id) as c:
        assert c.execute(f"SELECT count(*) FROM {TABELLA}").fetchone() == (1,)
    with come(app_dsn, altra.id) as c:
        assert c.execute(f"SELECT count(*) FROM {TABELLA}").fetchone() == (0,)
    with come(app_dsn, None) as c:
        assert c.execute(f"SELECT count(*) FROM {TABELLA}").fetchone() == (0,)
    # scrivere per un'altra azienda col proprio contesto: rifiutato dalla policy
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        rientro(app_dsn, az, veicolo_altra, attore_altra, tenant=altra.id)
    # la preparazione di un altro veicolo (anche della stessa azienda) e impossibile
    altro = inserisci_veicolo(schema, az.id, az.s1, "V2", None)  # type: ignore[arg-type]
    with pytest.raises((psycopg.errors.ForeignKeyViolation, psycopg.errors.CheckViolation)):  # trigger o FK
        rientro(schema, az, altro, attore, blocco=preparazione(schema, az, veicolo, attore))


def test_istanti_sola_aggiunta_e_origini(schema: str) -> None:
    az, attore, veicolo = _base(schema)
    # istante di registrazione dal database, anche se il chiamante prova a fissarlo
    with come(schema, az.id) as c:
        riga: Any = c.execute(
            "INSERT INTO vehicle_operational_event (tenant_id, vehicle_id, type, occurred_at, recorded_at, source, "
            "recorded_by, preparation_minutes) VALUES (%s, %s, 'rientro', now(), '2001-01-01', 'hub', %s, 0) "
            "RETURNING recorded_at > now() - interval '1 minute'",
            (az.id, veicolo, attore),
        ).fetchone()
        assert riga == (True,)
        c.commit()
    # nel futuro (oltre 5 minuti) o piu vecchio di 24 ore: rifiutato; tipo, origine e minuti fuori elenco: rifiutati
    for quando in ("now() - interval '25 hours'", "now() + interval '10 minutes'"):
        with pytest.raises(psycopg.errors.CheckViolation):
            rientro(schema, az, veicolo, attore, quando=quando)
    # la preparazione collegata deve essere nata dal rientro (motivo preparazione, origine rientro)
    manuale = preparazione(schema, az, veicolo, attore, "manuale")
    with pytest.raises(psycopg.errors.CheckViolation):
        rientro(schema, az, veicolo, attore, blocco=manuale)
    # storico del veicolo: la nuova azione `rientro_registrato`, con o senza preparazione
    with come(schema, az.id) as c:
        for blocco in (None, preparazione(schema, az, veicolo, attore)):
            c.execute(
                "INSERT INTO vehicle_event (tenant_id, vehicle_id, action, actor_account_id, unavailability_id) "
                "VALUES (%s, %s, 'rientro_registrato', %s, %s)",
                (az.id, veicolo, attore, blocco),
            )
        with pytest.raises(psycopg.errors.CheckViolation):
            c.execute(
                "INSERT INTO vehicle_event (tenant_id, vehicle_id, action, actor_account_id, status_after) "
                "VALUES (%s, %s, 'rientro_registrato', %s, 'attivo')",
                (az.id, veicolo, attore),
            )
    for colonna, valore in (("type", "'guasto'"), ("source", "'app'"), ("preparation_minutes", "61")):
        with come(schema, az.id) as c, pytest.raises(psycopg.errors.CheckViolation):
            valori = {"type": "'rientro'", "source": "'hub'", "preparation_minutes": "0"} | {colonna: valore}
            c.execute(
                "INSERT INTO vehicle_operational_event (tenant_id, vehicle_id, type, occurred_at, source, recorded_by, "
                f"preparation_minutes) VALUES (%s, %s, {valori['type']}, now(), {valori['source']}, %s, "
                f"{valori['preparation_minutes']})",
                (az.id, veicolo, attore),
            )
    # sola aggiunta anche per il proprietario
    for sql in (f"UPDATE {TABELLA} SET source = 'hub'", f"DELETE FROM {TABELLA}", f"TRUNCATE {TABELLA}"):
        with come(schema, az.id) as c, pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState):
            c.execute(sql)
    # origini delle indisponibilita: manuale e rientro, nient'altro
    preparazione(schema, az, veicolo, attore, "manuale")
    with pytest.raises(psycopg.errors.CheckViolation):
        preparazione(schema, az, veicolo, attore, "gps")


def test_downgrade_fail_closed_con_righe_pulito_senza_e_nuovo_upgrade(schema: str) -> None:
    az, attore, veicolo = _base(schema)
    preparazione(schema, az, veicolo, attore)  # sola indisponibilita con origine `rientro`: basta a rifiutare
    with pytest.raises(Exception, match="downgrade 0034 rifiutato"):
        migrate.run(schema, "downgrade", "0033")
    assert versione(schema) == VERSIONE_TESTA
    svuota_veicoli_di_prova(schema)
    migrate.run(schema, "downgrade", "0033")
    assert versione(schema) == "0033"
    with psycopg.connect(schema) as c:
        assert c.execute("SELECT to_regclass(%s)", (TABELLA,)).fetchone() == (None,)
        assert c.execute(
            "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = 'vehicle_unavailability_source_check'"
        ).fetchone() == ("CHECK ((source = 'manuale'::text))",)
        definizione = c.execute(
            "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = 'vehicle_event_action_check'"
        ).fetchone()
        assert definizione is not None and "rientro_registrato" not in definizione[0]
    migrate.run(schema, "upgrade", "head")
    assert versione(schema) == VERSIONE_TESTA
