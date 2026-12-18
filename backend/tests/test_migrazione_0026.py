"""Migrazione 0026: stato dell'azienda, revisione di accesso ed eventi di stato (W-CFG-009; DEC-62).

Ruoli reali (proprietario, runtime, manutenzione, conservazione, piattaforma). Provati: forma dello schema,
trigger che assegna revisione e istante (il chiamante non li sceglie), cambio di stato del GP possibile solo
con il suo evento (e viceversa), evento di sicurezza dell'azienda scritto dal database senza l'identita del
GP e con il contesto RLS ripristinato, nessuna scrittura del GP su aziende esistenti al di fuori di quella,
registro degli eventi di sola aggiunta, privilegi dei ruoli di servizio, aziende gia disattivate che partono
dalla revisione 2, downgrade fail closed e pulito (con la funzione di provisioning della 0025 ripristinata).
Dati sintetici.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from typing import Any

import psycopg
import pytest

from hcm_backend import migrate
from tests.account_ambiente import azienda_nuova, svuota_rettifiche_di_prova
from tests.auth_ambiente import utente
from tests.piattaforma_ambiente import Gp, nuovo_gp, svuota_piattaforma_di_prova
from tests.versione_testa import VERSIONE_TESTA

pytestmark = pytest.mark.db
GP = "hcm_platform"
SEGNAPOSTO = "00000000-0000-0000-0000-00000000fa11"
CID = "cid-12345678"
EVENTO_STATO = (
    "INSERT INTO tenant_status_event (tenant_ref, from_status, to_status, reason_code, actor_ref, "
    "correlation_id) VALUES (%s, %s, %s, %s, %s, %s)"
)


@pytest.fixture(scope="module")
def schema(owner_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "upgrade", "head")
    yield owner_dsn
    svuota_piattaforma_di_prova(owner_dsn)
    svuota_rettifiche_di_prova(owner_dsn)
    migrate.run(owner_dsn, "downgrade", "base")


@pytest.fixture
def gp(schema: str) -> Gp:
    return nuovo_gp(schema)


@pytest.fixture(autouse=True)
def _pulito(schema: str) -> Iterator[None]:
    yield
    svuota_piattaforma_di_prova(schema)


def versione(dsn: str) -> str:
    with psycopg.connect(dsn) as c:
        riga = c.execute("SELECT version_num FROM alembic_version").fetchone()
    assert riga is not None
    return str(riga[0])


def admin() -> psycopg.Connection[Any]:
    return psycopg.connect(os.environ["HCM_PG_ADMIN_DSN"], autocommit=True)


def stato(dsn: str, tenant: uuid.UUID) -> tuple[Any, ...]:
    with psycopg.connect(dsn) as c:
        riga = c.execute("SELECT status, access_revision FROM tenant WHERE id = %s", (tenant,)).fetchone()
    assert riga is not None
    return tuple(riga)


def cambia_come_gp(
    c: psycopg.Connection[Any],
    tenant: uuid.UUID,
    gp: Gp,
    a: str = "disattivato",
    motivo: str = "richiesta_cliente",
) -> None:
    """Il cambio di stato del GP: UPDATE della colonna e, nella stessa transazione, il suo evento."""
    da = "attivo" if a == "disattivato" else "disattivato"
    assert c.execute("UPDATE tenant SET status = %s WHERE id = %s", (a, tenant)).rowcount == 1
    c.execute(EVENTO_STATO, (tenant, da, a, motivo, gp.id, CID))


def eventi_azienda(dsn: str, tenant: uuid.UUID) -> list[tuple[Any, ...]]:
    with psycopg.connect(dsn) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant),))
        return c.execute(
            "SELECT actor_kind, actor_ref, action_code, outcome, object_code, target_type, target_ref, "
            "subject_account_ref, attore_verificato FROM security_audit_event "
            "WHERE actor_kind = 'piattaforma' ORDER BY occurred_at, id"
        ).fetchall()


# --- Forma dello schema --------------------------------------------------------------------------------


def test_schema_dopo_la_0026(schema: str) -> None:
    assert versione(schema) == VERSIONE_TESTA
    with psycopg.connect(schema) as c:
        colonne = {
            (r[0], r[1]): (r[2], r[3], r[4])
            for r in c.execute(
                "SELECT table_name, column_name, data_type, is_nullable, column_default "
                "FROM information_schema.columns WHERE table_schema = 'public' AND "
                "(table_name, column_name) IN (('tenant', 'access_revision'), "
                "('tenant', 'status_changed_at'), "
                "('session', 'tenant_access_revision'))"
            )
        }
        assert colonne[("tenant", "access_revision")] == ("bigint", "NO", "1")
        assert colonne[("session", "tenant_access_revision")] == ("bigint", "NO", "1")
        assert colonne[("tenant", "status_changed_at")][:2] == ("timestamp with time zone", "NO")
        # la tabella degli eventi non e tenant-scoped (nessuna colonna `tenant_id`) e ha il suo elenco chiuso
        tabella = {
            r[0]
            for r in c.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_name = 'tenant_status_event'"
            )
        }
        assert "tenant_id" not in tabella and {"tenant_ref", "reason_code", "actor_ref"} <= tabella
        assert {
            r[0]
            for r in c.execute(
                "SELECT tgname FROM pg_trigger WHERE tgrelid = 'tenant_status_event'::regclass "
                "AND NOT tgisinternal"
            )
        } == {
            "tenant_status_event_riempi",
            "tenant_status_event_audit_azienda",
            "tenant_status_event_no_change",
            "tenant_status_event_no_truncate",
        }
        assert {
            r[0]
            for r in c.execute(
                "SELECT tgname FROM pg_trigger WHERE tgrelid = 'tenant'::regclass AND NOT tgisinternal"
            )
        } == {"tenant_cambio_stato", "tenant_cambio_stato_con_evento"}
        # nessuna SECURITY DEFINER nuova: le funzioni della 0026 girano coi privilegi di chi le attiva
        assert c.execute(
            "SELECT count(*) FROM pg_proc WHERE prosecdef AND proname LIKE 'tenant%%'"
        ).fetchone() == (0,)
        for funzione in (
            "tenant_cambio_stato",
            "tenant_stato_richiede_evento",
            "tenant_status_event_riempi",
            "tenant_status_event_audit_azienda",
            "piattaforma_solo_azienda_nuova",
        ):
            config = c.execute(
                "SELECT proconfig::text FROM pg_proc WHERE proname = %s", (funzione,)
            ).fetchone()
            assert config is not None and "search_path=pg_catalog, pg_temp" in config[0], funzione
        # la segnaposto parte da 1
        assert c.execute("SELECT access_revision FROM tenant WHERE id = %s", (SEGNAPOSTO,)).fetchone() == (1,)


# --- Trigger di revisione e istante --------------------------------------------------------------------


def test_il_trigger_assegna_revisione_e_istante_e_solo_se_lo_stato_cambia(schema: str) -> None:
    az = azienda_nuova(schema)
    assert stato(schema, az.id) == ("attivo", 1)
    with psycopg.connect(schema) as c:
        riga = c.execute(
            "UPDATE tenant SET status = 'disattivato' WHERE id = %s "
            "RETURNING access_revision, status_changed_at = now()",
            (az.id,),
        ).fetchone()
        assert riga == (2, True)  # revisione + 1 e istante del database, scelti dal trigger
    # il chiamante non li sceglie: un valore esplicito viene sovrascritto
    with psycopg.connect(schema) as c:
        riga = c.execute(
            "UPDATE tenant SET status = 'attivo', access_revision = 50, status_changed_at = '2001-01-01' "
            "WHERE id = %s RETURNING access_revision, status_changed_at = now()",
            (az.id,),
        ).fetchone()
        assert riga == (3, True)
    # nessun cambio di stato: nessun avanzamento
    with psycopg.connect(schema) as c:
        c.execute("UPDATE tenant SET name = 'altro nome' WHERE id = %s", (az.id,))
        c.execute("UPDATE tenant SET status = 'attivo' WHERE id = %s", (az.id,))
    assert stato(schema, az.id) == ("attivo", 3)


def test_la_revisione_non_scende_mai_e_resta_positiva(schema: str) -> None:
    az = azienda_nuova(schema)
    with psycopg.connect(schema) as c, pytest.raises(psycopg.errors.CheckViolation):
        c.execute("UPDATE tenant SET access_revision = 0 WHERE id = %s", (az.id,))


# --- Il cambio di stato del GP -------------------------------------------------------------------------


def test_il_gp_cambia_lo_stato_con_il_suo_evento_e_il_database_scrive_l_audit_dell_azienda(
    schema: str, platform_dsn: str, gp: Gp
) -> None:
    az = azienda_nuova(schema)
    with psycopg.connect(platform_dsn) as c:
        cambia_come_gp(c, az.id, gp)
        # il contesto RLS non resta impostato dal trigger (gli errori dopo di lui non lo ereditano)
        assert c.execute("SELECT coalesce(current_setting('hcm.tenant_id', true), '')").fetchone() == ("",)
        c.commit()
    assert stato(schema, az.id) == ("disattivato", 2)
    with psycopg.connect(schema) as c:
        riga = c.execute(
            "SELECT from_status, to_status, reason_code, actor_ref, access_revision, "
            "occurred_at = (SELECT status_changed_at FROM tenant WHERE id = tenant_ref) "
            "FROM tenant_status_event WHERE tenant_ref = %s",
            (az.id,),
        ).fetchone()
        assert riga == ("attivo", "disattivato", "richiesta_cliente", gp.id, 2, True)
    # evento di sicurezza della Direzione: del tipo piattaforma, SENZA l'identita del GP (ne altro account)
    assert eventi_azienda(schema, az.id) == [
        (
            "piattaforma",
            None,
            "platform.tenant_deactivated",
            "consentito",
            "piattaforma.stato",
            "tenant",
            az.id,
            None,
            True,
        )
    ]
    with psycopg.connect(schema) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        righe = c.execute("SELECT t::text FROM security_audit_event t").fetchall()
    assert righe and all(str(gp.id) not in r[0] and gp.id.hex not in r[0] for r in righe)
    # riattivazione: nuova revisione, nuovo evento, motivo dell'elenco di riattivazione
    with psycopg.connect(platform_dsn) as c:
        cambia_come_gp(c, az.id, gp, "attivo", "rapporto_ripreso")
        c.commit()
    assert stato(schema, az.id) == ("attivo", 3)
    assert [e[2] for e in eventi_azienda(schema, az.id)] == [
        "platform.tenant_deactivated",
        "platform.tenant_reactivated",
    ]


def test_il_contesto_precedente_si_ripristina_dopo_il_trigger_di_audit(
    schema: str, platform_dsn: str, gp: Gp
) -> None:
    az, altra = azienda_nuova(schema), azienda_nuova(schema)
    with psycopg.connect(platform_dsn) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(altra.id),))
        cambia_come_gp(c, az.id, gp)
        assert c.execute("SELECT current_setting('hcm.tenant_id', true)").fetchone() == (str(altra.id),)
        c.commit()


def test_il_gp_non_cambia_lo_stato_senza_il_suo_evento(schema: str, platform_dsn: str) -> None:
    az = azienda_nuova(schema)
    with psycopg.connect(platform_dsn) as c:
        c.execute("UPDATE tenant SET status = 'disattivato' WHERE id = %s", (az.id,))
        with pytest.raises(psycopg.errors.CheckViolation, match="richiede il suo evento"):
            c.commit()  # il controllo e rinviato a fine transazione
    assert stato(schema, az.id) == ("attivo", 1)
    # anche con l'evento di un'altra revisione (e un'altra azienda) il cambio non passa
    gp2 = nuovo_gp(schema)
    altra = azienda_nuova(schema)
    with psycopg.connect(platform_dsn) as c:
        cambia_come_gp(c, altra.id, gp2)
        assert c.execute("UPDATE tenant SET status = 'disattivato' WHERE id = %s", (az.id,)).rowcount == 1
        with pytest.raises(psycopg.errors.CheckViolation, match="richiede il suo evento"):
            c.commit()
    assert stato(schema, az.id) == ("attivo", 1) and stato(schema, altra.id) == ("attivo", 1)


def test_l_evento_si_scrive_solo_con_il_cambio_di_stato_della_stessa_transazione(
    schema: str, platform_dsn: str, gp: Gp
) -> None:
    az = azienda_nuova(schema)
    casi = (
        # nessun cambio di stato in questa transazione
        (az.id, "attivo", "disattivato", "richiesta_cliente"),
        (az.id, "disattivato", "attivo", "rapporto_ripreso"),
    )
    for caso in casi:
        with psycopg.connect(platform_dsn) as c, pytest.raises(psycopg.errors.CheckViolation):
            c.execute(EVENTO_STATO, (*caso, gp.id, CID))
    # cambio fatto, ma evento con lo stato sbagliato
    with psycopg.connect(platform_dsn) as c:
        c.execute("UPDATE tenant SET status = 'disattivato' WHERE id = %s", (az.id,))
        with pytest.raises(psycopg.errors.CheckViolation):
            c.execute(EVENTO_STATO, (az.id, "disattivato", "attivo", "rapporto_ripreso", gp.id, CID))
    # motivo dell'altro elenco o fuori elenco, stati uguali, attore inesistente, cid malformato
    base = (az.id, "attivo", "disattivato", "richiesta_cliente", gp.id, CID)
    for modifica, errore in (
        ({3: "rapporto_ripreso"}, psycopg.errors.CheckViolation),
        ({3: "a_piacere"}, psycopg.errors.CheckViolation),
        ({3: None}, psycopg.errors.NotNullViolation),
        ({1: "attivo", 2: "attivo"}, psycopg.errors.CheckViolation),
        ({4: uuid.uuid4()}, psycopg.errors.ForeignKeyViolation),
        ({5: "x"}, psycopg.errors.CheckViolation),
    ):
        valori = list(base)
        for i, v in modifica.items():
            valori[i] = v
        with psycopg.connect(platform_dsn) as c:
            c.execute("UPDATE tenant SET status = 'disattivato' WHERE id = %s", (az.id,))
            with pytest.raises(errore):
                c.execute(EVENTO_STATO, valori)
    assert stato(schema, az.id) == ("attivo", 1)


def test_un_solo_evento_per_ogni_revisione(schema: str, platform_dsn: str, gp: Gp) -> None:
    az = azienda_nuova(schema)
    with psycopg.connect(platform_dsn) as c:
        cambia_come_gp(c, az.id, gp)
        with pytest.raises(psycopg.errors.UniqueViolation):
            c.execute(EVENTO_STATO, (az.id, "attivo", "disattivato", "fine_rapporto", gp.id, CID))


def test_il_gp_non_modifica_altro_del_registro_ne_la_segnaposto(
    schema: str, platform_dsn: str, gp: Gp
) -> None:
    az = azienda_nuova(schema)
    for sql in (
        "UPDATE tenant SET name = 'x' WHERE id = %s",
        "UPDATE tenant SET code = 'x' WHERE id = %s",
        "UPDATE tenant SET access_revision = 9 WHERE id = %s",
        "UPDATE tenant SET status_changed_at = now() WHERE id = %s",
        "UPDATE tenant SET status = 'disattivato', name = 'x' WHERE id = %s",
    ):
        with psycopg.connect(platform_dsn) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute(sql, (az.id,))
    # la segnaposto non si vede ne si aggiorna (policy FOR UPDATE esclude la riga)
    with psycopg.connect(platform_dsn) as c:
        assert c.execute("UPDATE tenant SET status = 'attivo' WHERE id = %s", (SEGNAPOSTO,)).rowcount == 0
    assert stato(schema, uuid.UUID(SEGNAPOSTO)) == ("disattivato", 1)
    assert stato(schema, az.id) == ("attivo", 1)


def test_la_policy_di_aggiornamento_e_separata_e_riservata_al_gp(schema: str, app_dsn: str) -> None:
    with psycopg.connect(schema) as c:
        riga = c.execute(
            "SELECT polcmd, polroles::regrole[]::text, pg_get_expr(polqual, polrelid), "
            "pg_get_expr(polwithcheck, polrelid) FROM pg_policy "
            "WHERE polname = 'tenant_piattaforma_aggiornamento'"
        ).fetchone()
        assert riga is not None
        assert riga[0] == "w" and riga[1] == "{hcm_platform}"  # FOR UPDATE, non FOR ALL
        assert SEGNAPOSTO in riga[2] and SEGNAPOSTO in riga[3]  # USING e WITH CHECK
    with psycopg.connect(app_dsn) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute("UPDATE tenant SET status = 'disattivato'")


# --- Il GP non scrive altrove nelle aziende esistenti ---------------------------------------------------


EVENTO_SICUREZZA = (
    "INSERT INTO security_audit_event (tenant_id, actor_kind, attore_verificato, action_code, outcome, "
    "correlation_id) VALUES (%s, 'piattaforma', true, %s, 'consentito', 'cid-12345678')"
)


def test_l_unica_scrittura_ammessa_su_un_azienda_esistente_e_l_evento_coerente_col_cambio(
    schema: str, platform_dsn: str, gp: Gp
) -> None:
    az, altra = azienda_nuova(schema), azienda_nuova(schema)
    rifiuto = psycopg.errors.InsufficientPrivilege
    # senza cambio di stato in questa transazione
    for codice in ("platform.tenant_deactivated", "platform.tenant_reactivated", "platform.altro"):
        with psycopg.connect(platform_dsn) as c:
            c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
            with pytest.raises(rifiuto, match="solo nella transazione"):
                c.execute(EVENTO_SICUREZZA, (az.id, codice))
    with psycopg.connect(platform_dsn) as c:
        cambia_come_gp(c, az.id, gp)  # disattiva
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        # codice incoerente con lo stato nuovo, codice diverso, tabella diversa
        for codice in ("platform.tenant_reactivated", "platform.altro"):
            c.execute("SAVEPOINT s")
            with pytest.raises(rifiuto, match="solo nella transazione"):
                c.execute(EVENTO_SICUREZZA, (az.id, codice))
            c.execute("ROLLBACK TO SAVEPOINT s")
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(altra.id),))
        with pytest.raises(rifiuto, match="solo nella transazione"):  # un'altra azienda, non cambiata
            c.execute(EVENTO_SICUREZZA, (altra.id, "platform.tenant_deactivated"))
        c.rollback()
    assert stato(schema, az.id) == ("attivo", 1)
    # le altre tabelle d'azienda restano chiuse anche dopo un cambio di stato
    with psycopg.connect(platform_dsn) as c:
        cambia_come_gp(c, az.id, gp)
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        with pytest.raises(rifiuto, match="solo nella transazione"):
            c.execute(
                "INSERT INTO site (id, tenant_id, code, name) VALUES (%s, %s, 'X', 'X')",
                (uuid.uuid4(), az.id),
            )
        c.rollback()
    # e il GP non legge mai l'audit dell'azienda
    with psycopg.connect(platform_dsn) as c, pytest.raises(rifiuto):
        c.execute("SELECT count(*) FROM security_audit_event")


def test_l_insert_diretto_del_gp_nell_audit_dell_azienda_e_rifiutato_anche_dopo_un_cambio_reale(
    schema: str, platform_dsn: str, gp: Gp
) -> None:
    """Solo l'INSERT annidato nel trigger di audit passa: mai l'INSERT diretto, nemmeno coerente o doppio."""
    az = azienda_nuova(schema)
    rifiuto = psycopg.errors.InsufficientPrivilege
    forma = (
        "INSERT INTO security_audit_event (tenant_id, actor_kind, attore_verificato, action_code, outcome, "
        "object_code, target_type, target_ref, subject_account_ref, scope_site_id, correlation_id) "
        "VALUES (%s, 'piattaforma', true, 'platform.tenant_deactivated', 'consentito', 'piattaforma.stato', "
        "'tenant', %s, %s, %s, %s)"
    )
    with psycopg.connect(platform_dsn) as c:
        cambia_come_gp(c, az.id, gp)  # il database scrive il suo evento (profondita 2)
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        evento = c.execute(
            "SELECT id::text FROM tenant_status_event WHERE tenant_ref = %s", (az.id,)
        ).fetchone()
        assert evento is not None
        tentativi: list[tuple[Any, ...]] = [
            (az.id, az.id, None, None, evento[0]),  # forma esatta, correlazione dell'evento: duplicato
            (az.id, az.id, None, None, "cid-12345678"),  # correlazione scelta dal client
            (az.id, az.id, uuid.uuid4(), None, evento[0]),  # con un account
            (az.id, az.id, None, uuid.uuid4(), evento[0]),  # con una sede
        ]
        for t in tentativi:
            c.execute("SAVEPOINT s")
            with pytest.raises(rifiuto, match="solo nella transazione"):
                c.execute(forma, t)
            c.execute("ROLLBACK TO SAVEPOINT s")
        # il codice coerente con il cambio, senza altro: sempre l'INSERT diretto
        c.execute("SAVEPOINT s")
        with pytest.raises(rifiuto, match="solo nella transazione"):
            c.execute(EVENTO_SICUREZZA, (az.id, "platform.tenant_deactivated"))
        c.execute("ROLLBACK TO SAVEPOINT s")
        c.commit()
    # un solo evento d'azienda, quello del trigger: correlation_id = id dell'evento di stato
    with psycopg.connect(schema) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        righe = c.execute(
            "SELECT action_code, correlation_id FROM security_audit_event WHERE actor_kind = 'piattaforma'"
        ).fetchall()
        eid = c.execute("SELECT id::text FROM tenant_status_event WHERE tenant_ref = %s", (az.id,)).fetchone()
    assert eid is not None and righe == [("platform.tenant_deactivated", eid[0])]


def test_nessuno_altro_scrive_eventi_di_stato_o_li_legge(
    schema: str, app_dsn: str, maint_dsn: str, retention_dsn: str, platform_dsn: str
) -> None:
    for dsn in (app_dsn, maint_dsn, retention_dsn):
        for sql in (
            "SELECT count(*) FROM tenant_status_event",
            EVENTO_STATO.replace("%s", "NULL"),
            "DELETE FROM tenant_status_event",
        ):
            with psycopg.connect(dsn) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
                c.execute(sql)
    with psycopg.connect(platform_dsn) as c:  # il GP legge il registro ma non lo modifica
        assert c.execute("SELECT count(*) FROM tenant_status_event").fetchone() is not None
        for sql in ("UPDATE tenant_status_event SET reason_code = 'x'", "DELETE FROM tenant_status_event"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                c.execute(sql)
            c.rollback()


def test_il_registro_degli_eventi_e_di_sola_aggiunta_per_chiunque(
    schema: str, platform_dsn: str, gp: Gp
) -> None:
    az = azienda_nuova(schema)
    with psycopg.connect(platform_dsn) as c:
        cambia_come_gp(c, az.id, gp)
        c.commit()
    for sql in (
        "UPDATE tenant_status_event SET reason_code = 'fine_rapporto'",
        "DELETE FROM tenant_status_event",
        "TRUNCATE tenant_status_event",
    ):
        with psycopg.connect(schema) as c, pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState):
            c.execute(sql)


# --- Privilegi dei ruoli di servizio -------------------------------------------------------------------


def test_manutenzione_e_conservazione_leggono_solo_stato_e_revisione(
    schema: str, maint_dsn: str, retention_dsn: str
) -> None:
    az = azienda_nuova(schema)
    for dsn in (maint_dsn, retention_dsn):
        with psycopg.connect(dsn) as c:
            riga = c.execute(
                "SELECT id, status, access_revision FROM tenant WHERE id = %s", (az.id,)
            ).fetchone()
            assert riga == (az.id, "attivo", 1)  # positivo
            for colonna in ("name", "code", "creato_il", "status_changed_at"):
                c.rollback()
                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    c.execute(f"SELECT {colonna} FROM tenant")  # noqa: S608
            c.rollback()
            for sql in ("UPDATE tenant SET status = 'attivo'", "DELETE FROM tenant"):
                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    c.execute(sql)
                c.rollback()


def test_il_runtime_legge_la_propria_revisione_e_scrive_quella_della_sessione(
    schema: str, app_dsn: str
) -> None:
    az = azienda_nuova(schema)
    with psycopg.connect(app_dsn) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        assert c.execute("SELECT status, access_revision FROM tenant").fetchall() == [("attivo", 1)]
        assert c.execute(
            "SELECT has_column_privilege('hcm_runtime', 'session', 'tenant_access_revision', 'INSERT')"
        ).fetchone() == (True,)
        for sql in ("UPDATE tenant SET status = 'disattivato'", "UPDATE tenant SET access_revision = 5"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                c.execute(sql)
            c.rollback()


# --- Aziende gia disattivate e downgrade ---------------------------------------------------------------


def test_le_aziende_gia_disattivate_partono_dalla_revisione_2(schema: str) -> None:
    attiva, spenta = azienda_nuova(schema), azienda_nuova(schema)
    with psycopg.connect(schema) as c:
        c.execute("UPDATE tenant SET status = 'disattivato' WHERE id = %s", (spenta.id,))
        c.execute("UPDATE tenant SET status = 'attivo' WHERE id = %s", (spenta.id,))  # per scendere a 0025
    migrate.run(schema, "downgrade", "0025")
    try:
        with psycopg.connect(schema) as c:
            c.execute("UPDATE tenant SET status = 'disattivato' WHERE id = %s", (spenta.id,))
        migrate.run(schema, "upgrade", "head")
        assert stato(schema, spenta.id) == (
            "disattivato",
            2,
        )  # nessuna sessione di prima rivive alla riattivazione
        assert stato(schema, attiva.id) == ("attivo", 1)
        assert stato(schema, uuid.UUID(SEGNAPOSTO)) == ("disattivato", 1)  # la segnaposto non conta
    finally:
        if versione(schema) != VERSIONE_TESTA:
            migrate.run(schema, "upgrade", "head")
        with psycopg.connect(schema) as c:
            c.execute("UPDATE tenant SET status = 'attivo' WHERE id = %s", (spenta.id,))


def test_downgrade_rifiuta_con_eventi_di_stato(schema: str, platform_dsn: str, gp: Gp) -> None:
    az = azienda_nuova(schema)
    with psycopg.connect(platform_dsn) as c:
        cambia_come_gp(c, az.id, gp)
        c.execute("SELECT 1")
        cambia_come_gp(c, az.id, gp, "attivo", "disattivazione_errata")
        c.commit()
    assert stato(schema, az.id) == ("attivo", 3)  # riattivata: resta l'evento (e' prova)
    with pytest.raises(Exception, match="downgrade 0026 rifiutato"):
        migrate.run(schema, "downgrade", "0025")
    assert versione(schema) == VERSIONE_TESTA  # nessuna modifica
    assert stato(schema, az.id) == ("attivo", 3)


def test_downgrade_con_un_azienda_disattivata_revoca_le_sue_sessioni_e_lascia_lo_stato(
    schema: str, app_dsn: str
) -> None:
    """Senza la revisione di accesso una riattivazione a mano farebbe rivivere le sessioni: si revocano."""
    spenta, viva = azienda_nuova(schema), azienda_nuova(schema)
    sessioni_aperte = {}
    for az in (spenta, viva):
        d_id, _ = utente(schema, az, ruolo="direzione")
        sid = uuid.uuid4()
        with psycopg.connect(schema) as c:
            c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
            c.execute(
                "INSERT INTO session (id, tenant_id, account_id, client_kind, auth_revision, refresh_digest, "
                "issued_at, absolute_expires_at, last_activity_at) "
                "VALUES (%s, %s, %s, 'android', 1, %s, now(), now() + interval '1 day', now())",
                (sid, az.id, d_id, b"\x01" * 32),
            )
        sessioni_aperte[az.id] = sid
    with psycopg.connect(schema) as c:
        c.execute("UPDATE tenant SET status = 'disattivato' WHERE id = %s", (spenta.id,))
    migrate.run(schema, "downgrade", "0025")
    try:
        assert stato_0025(schema, spenta.id) == "disattivato"  # lo stato resta
        for az, attesa in ((spenta, "admin"), (viva, None)):
            with psycopg.connect(schema) as c:
                c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
                riga = c.execute(
                    "SELECT revoked_reason FROM session WHERE id = %s", (sessioni_aperte[az.id],)
                ).fetchone()
            assert riga == (attesa,), az.id
    finally:
        migrate.run(schema, "upgrade", "head")
        with psycopg.connect(schema) as c:
            c.execute("UPDATE tenant SET status = 'attivo' WHERE id = %s", (spenta.id,))
    assert versione(schema) == VERSIONE_TESTA


def stato_0025(dsn: str, tenant: uuid.UUID) -> str:
    with psycopg.connect(dsn) as c:
        riga = c.execute("SELECT status FROM tenant WHERE id = %s", (tenant,)).fetchone()
    assert riga is not None
    return str(riga[0])


def test_downgrade_pulito_toglie_tutto_e_il_nuovo_upgrade_lo_rimette(schema: str) -> None:
    migrate.run(schema, "downgrade", "0025")
    assert versione(schema) == "0025"
    with psycopg.connect(schema) as c:
        assert c.execute("SELECT to_regclass('tenant_status_event')").fetchone() == (None,)
        assert c.execute(
            "SELECT count(*) FROM information_schema.columns WHERE (table_name, column_name) IN "
            "(('tenant', 'access_revision'), ('tenant', 'status_changed_at'), "
            "('session', 'tenant_access_revision'))"
        ).fetchone() == (0,)
        assert c.execute(
            "SELECT count(*) FROM pg_proc WHERE proname IN ('tenant_cambio_stato', "
            "'tenant_stato_richiede_evento',"
            " 'tenant_status_event_riempi', 'tenant_status_event_audit_azienda')"
        ).fetchone() == (0,)
        assert c.execute(
            "SELECT count(*) FROM pg_trigger WHERE tgrelid = 'tenant'::regclass AND NOT tgisinternal"
        ).fetchone() == (0,)
        assert c.execute(
            "SELECT count(*) FROM pg_policy WHERE polname = 'tenant_piattaforma_aggiornamento'"
        ).fetchone() == (0,)
        # il GP non conserva l'UPDATE e i ruoli di servizio non conservano le nuove colonne
        assert c.execute("SELECT has_any_column_privilege(%s, 'tenant', 'UPDATE')", (GP,)).fetchone() == (
            False,
        )
        for ruolo in ("hcm_maintenance", "hcm_retention"):
            assert c.execute(
                "SELECT count(*) FROM information_schema.column_privileges WHERE grantee = %s "
                "AND table_name = 'tenant'",
                (ruolo,),
            ).fetchone() == (1,)  # resta la sola colonna `id` della 0006/0021
        # la funzione di provisioning e quella della 0025 (nessuna eccezione sullo stato)
        corpo = c.execute(
            "SELECT prosrc FROM pg_proc WHERE proname = 'piattaforma_solo_azienda_nuova'"
        ).fetchone()
        assert (
            corpo is not None and "status_changed_at" not in corpo[0] and "tenant_deactivated" not in corpo[0]
        )
    migrate.run(schema, "upgrade", "head")
    assert versione(schema) == VERSIONE_TESTA
    with psycopg.connect(schema) as c:
        assert c.execute("SELECT to_regclass('tenant_status_event')").fetchone() != (None,)
        corpo = c.execute(
            "SELECT prosrc FROM pg_proc WHERE proname = 'piattaforma_solo_azienda_nuova'"
        ).fetchone()
        assert corpo is not None and "tenant_deactivated" in corpo[0]


def test_upgrade_rifiutato_se_il_ruolo_della_piattaforma_ha_ruoli_di_gruppo(schema: str) -> None:
    migrate.run(schema, "downgrade", "0025")
    try:
        with admin() as a:
            a.execute("CREATE ROLE hcm_test_figlio_gp0026 NOLOGIN")
            a.execute(f"GRANT {GP} TO hcm_test_figlio_gp0026")
        try:
            with pytest.raises(Exception, match="ruoli di gruppo o membri"):
                migrate.run(schema, "upgrade", "head")
            assert versione(schema) == "0025"
        finally:
            with admin() as a:
                a.execute("DROP ROLE hcm_test_figlio_gp0026")
        migrate.run(schema, "upgrade", "head")  # positivo: a posto il ruolo, la migrazione passa
        assert versione(schema) == VERSIONE_TESTA
    finally:
        if versione(schema) != VERSIONE_TESTA:
            migrate.run(schema, "upgrade", "head")
