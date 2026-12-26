"""Migrazione 0033: anagrafica e calendario dei veicoli (W-VEH-002; REQ-VEH-002, HCM-07 §8, DAT-011, CA-VEH-002-01).

Ruoli reali (proprietario, runtime, manutenzione, conservazione, piattaforma). Provati: forma dello schema, RLS
FORCE con policy unica USING e WITH CHECK sulle tre tabelle (positivo e negativo cross-tenant col ruolo
applicativo, contesto assente = nessuna riga), FK composte (un veicolo o un blocco di un'altra azienda e
impossibile nel database, nemmeno col contesto giusto), codice unico senza maiuscole e immutabile, targa
normalizzata e unica, sede immutabile, versione dal database, periodo semiaperto con fine facoltativa,
indisponibilita sovrapposte ammesse (nessuna esclusione), inizio passato rifiutato, fine anticipata solo verso
il basso (anche ripetuta) e mai sotto `now()`, annullamento solo prima dell'inizio (anche dopo un
accorciamento), istanti fissati dal trigger, righe annullate immutabili, evento legato a un blocco dello stesso
veicolo, eventi di sola
aggiunta con contenuto coerente, inventario dei privilegi minimi (nessun DELETE), downgrade fail closed con
righe e pulito senza, nuovo upgrade. Dati sintetici."""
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
TABELLE = ("vehicle", "vehicle_unavailability", "vehicle_event")
ALTRI_RUOLI = ("hcm_maintenance", "hcm_retention", "hcm_platform")
FUTURO = ("now() + interval '1 day'", "now() + interval '3 days'")
# "In corso": l'INSERT rifiuta un inizio passato oltre 5 minuti, quindi si inserisce con inizio `now()` e si prova
# in una transazione SUCCESSIVA, dove `now()` e gia maggiore dell'inizio.
IN_CORSO = ("now()", "now() + interval '3 days'")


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


def blocca(
    dsn: str,
    az: Azienda,
    veicolo: uuid.UUID,
    attore: uuid.UUID,
    periodo: tuple[str, str | None] = FUTURO,
    motivo: str = "manutenzione",
    tenant: uuid.UUID | None = None,
) -> uuid.UUID:
    fine = periodo[1] or "NULL"
    with come(dsn, az.id) as c:
        riga: Any = c.execute(
            "INSERT INTO vehicle_unavailability (tenant_id, vehicle_id, period, reason_code, created_by) "
            f"VALUES (%s, %s, tstzrange({periodo[0]}, {fine}, '[)'), %s, %s) RETURNING id",
            (tenant or az.id, veicolo, motivo, attore),
        ).fetchone()
        c.commit()
    return uuid.UUID(str(riga[0]))


def _base(dsn: str) -> tuple[Azienda, uuid.UUID, uuid.UUID]:
    az = azienda_nuova(dsn)
    attore = inserisci(dsn, az, "amministrativo", [az.s1])
    return az, attore, inserisci_veicolo(dsn, az.id, az.s1, "V1", "AB123CD")


def test_schema_dopo_la_0033_rls_force_e_una_policy_con_using_e_with_check(schema: str) -> None:
    assert versione(schema) == VERSIONE_TESTA
    with psycopg.connect(schema) as c:
        for tabella in TABELLE:
            assert c.execute(
                "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE oid = %s::regclass",
                (f"public.{tabella}",),
            ).fetchone() == (True, True), tabella
            policy = c.execute(
                "SELECT polname, polcmd, pg_get_expr(polqual, polrelid), pg_get_expr(polwithcheck, polrelid) "
                "FROM pg_policy WHERE polrelid = %s::regclass",
                (f"public.{tabella}",),
            ).fetchall()
            assert [(p[0], p[1]) for p in policy] == [(f"{tabella}_tenant", "*")], tabella
            assert all("hcm.tenant_id" in p[2] and "hcm.tenant_id" in p[3] for p in policy), tabella
        for vincolo in (
            "vehicle_site_fk",
            "vehicle_unavailability_vehicle_fk",
            "vehicle_unavailability_created_by_fk",
            "vehicle_event_vehicle_fk",
            "vehicle_event_unavailability_fk",
        ):
            definizione = c.execute(
                "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = %s", (vincolo,)
            ).fetchone()
            assert definizione is not None and definizione[0].startswith("FOREIGN KEY (tenant_id, "), vincolo
        # nessun vincolo di esclusione sulle indisponibilita (HCM-07:184) e nessun campo assicurativo
        assert c.execute(
            "SELECT count(*) FROM pg_constraint WHERE conrelid = 'vehicle_unavailability'::regclass AND contype = 'x'"
        ).fetchone() == (0,)
        colonne = {
            r[0]
            for r in c.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_name = 'vehicle'"
            ).fetchall()
        }
        assert colonne == {
            "id", "tenant_id", "site_id", "code", "plate_normalized", "status", "version", "created_at", "updated_at",
        }  # fmt: skip


def test_rls_positivo_negativo_e_senza_contesto(schema: str, app_dsn: str) -> None:
    az, attore, v = _base(schema)
    altra = azienda_nuova(schema)
    blocca(schema, az, v, attore)
    with come(app_dsn, az.id) as c:
        assert c.execute("SELECT count(*) FROM vehicle").fetchone() == (1,)
        assert c.execute("SELECT count(*) FROM vehicle_unavailability").fetchone() == (1,)
    with come(app_dsn, altra.id) as c:
        for tabella in TABELLE:
            assert c.execute(f"SELECT count(*) FROM {tabella}").fetchone() == (0,), tabella
        with pytest.raises(
            psycopg.errors.InsufficientPrivilege
        ):  # WITH CHECK: niente righe di un'altra azienda
            c.execute(
                "INSERT INTO vehicle (tenant_id, site_id, code, plate_normalized) VALUES (%s, %s, 'X', 'XX11')",
                (az.id, az.s1),
            )
    with come(app_dsn, None) as c:
        for tabella in TABELLE:
            assert c.execute(f"SELECT count(*) FROM {tabella}").fetchone() == (0,), tabella


def test_fk_composte_niente_legami_fra_aziende_nemmeno_col_contesto(schema: str, app_dsn: str) -> None:
    az, attore, v = _base(schema)
    altra = azienda_nuova(schema)
    with come(app_dsn, altra.id) as c, pytest.raises(psycopg.errors.ForeignKeyViolation):
        c.execute(  # sede di un'altra azienda
            "INSERT INTO vehicle (tenant_id, site_id, code, plate_normalized) VALUES (%s, %s, 'X', 'XX11')",
            (altra.id, az.s1),
        )
    altro_attore = inserisci(schema, altra, "amministrativo", [altra.s1])
    with come(app_dsn, altra.id) as c, pytest.raises(psycopg.errors.ForeignKeyViolation):
        c.execute(  # veicolo di un'altra azienda
            "INSERT INTO vehicle_unavailability (tenant_id, vehicle_id, period, reason_code, created_by) "
            "VALUES (%s, %s, tstzrange(now() + interval '1 day', NULL, '[)'), 'guasto', %s)",
            (altra.id, v, altro_attore),
        )
    del attore


def test_codice_unico_senza_maiuscole_targa_unica_formato_e_immutabili(schema: str, app_dsn: str) -> None:
    az, _, v = _base(schema)
    with pytest.raises(psycopg.errors.UniqueViolation):
        inserisci_veicolo(app_dsn, az.id, az.s2, "v1", "ZZ999ZZ")  # codice con maiuscole diverse, altra sede
    with pytest.raises(psycopg.errors.UniqueViolation):
        inserisci_veicolo(app_dsn, az.id, az.s2, "V2", "AB123CD")  # stessa targa
    for targa in ("ab123cd", "AB 123", "A", "AB-123", "ABCDEFGHIJK"):
        with pytest.raises(psycopg.errors.CheckViolation):
            inserisci_veicolo(app_dsn, az.id, az.s2, f"T{len(targa)}", targa)
    altra = azienda_nuova(schema)
    inserisci_veicolo(app_dsn, altra.id, altra.s1, "V1", "AB123CD")  # un'altra azienda: ammesso
    with come(app_dsn, az.id) as c:  # targa facoltativa (D7): piu veicoli senza targa nella stessa azienda
        for codice in ("S1", "S2"):
            c.execute(
                "INSERT INTO vehicle (tenant_id, site_id, code) VALUES (%s, %s, %s)", (az.id, az.s2, codice)
            )
        c.commit()
    with come(app_dsn, az.id) as c:
        for colonna, valore in (("code", "'V9'"), ("site_id", f"'{az.s2}'"), ("tenant_id", f"'{altra.id}'")):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):  # nessun privilegio sulla colonna
                c.execute(f"UPDATE vehicle SET {colonna} = {valore} WHERE id = %s", (v,))
            c.rollback()
            c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(az.id),))
        c.execute(
            "UPDATE vehicle SET plate_normalized = 'EF456GH', status = 'non_attivo' WHERE id = %s", (v,)
        )
        assert c.execute("SELECT version, plate_normalized FROM vehicle WHERE id = %s", (v,)).fetchone() == (
            2,
            "EF456GH",
        )
        c.commit()
    with psycopg.connect(schema) as c, pytest.raises(psycopg.errors.CheckViolation):  # anche il proprietario
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute("UPDATE vehicle SET site_id = %s WHERE id = %s", (az.s2, v))


def test_periodo_fine_facoltativa_sovrapposizioni_ammesse_e_inizio_passato_rifiutato(
    schema: str, app_dsn: str
) -> None:
    az, attore, v = _base(schema)
    blocca(app_dsn, az, v, attore, ("now() + interval '1 day'", None), "guasto")  # senza fine nota
    blocca(app_dsn, az, v, attore, FUTURO, "manutenzione")  # sovrapposto: ammesso (nessuna esclusione)
    with pytest.raises(psycopg.errors.CheckViolation):  # inizio nel passato oltre la tolleranza
        blocca(app_dsn, az, v, attore, ("now() - interval '1 hour'", "now() + interval '1 day'"))
    with pytest.raises(psycopg.errors.CheckViolation):  # periodo vuoto
        blocca(app_dsn, az, v, attore, ("now() + interval '1 day'", "now() + interval '1 day'"))
    with pytest.raises(psycopg.errors.CheckViolation):  # motivo fuori elenco
        blocca(app_dsn, az, v, attore, FUTURO, "incidente")
    with (
        come(schema, az.id) as c,
        pytest.raises(psycopg.errors.CheckViolation),
    ):  # nasce gia annullata (proprietario)
        c.execute(
            "INSERT INTO vehicle_unavailability (tenant_id, vehicle_id, period, reason_code, created_by, cancelled_at, "
            "cancelled_by) VALUES (%s, %s, tstzrange(now() + interval '1 day', NULL, '[)'), 'guasto', %s, now(), %s)",
            (az.id, v, attore, attore),
        )


def test_fine_anticipata_annullamento_e_righe_terminate_immutabili(schema: str, app_dsn: str) -> None:
    az, attore, v = _base(schema)
    futuro = blocca(app_dsn, az, v, attore)
    aperto = blocca(app_dsn, az, v, attore, ("now()", None), "guasto")
    in_corso = blocca(app_dsn, az, v, attore, IN_CORSO)
    with come(app_dsn, az.id) as c:
        # futuro: annullabile, non anticipabile sotto now(); poi immutabile
        c.execute(
            "UPDATE vehicle_unavailability SET cancelled_at = now(), cancelled_by = %s WHERE id = %s",
            (attore, futuro),
        )
        c.commit()
        with pytest.raises(psycopg.errors.CheckViolation):
            c.execute(
                "UPDATE vehicle_unavailability SET period = tstzrange(lower(period), now() + interval '2 days', '[)'), "
                "ended_early_at = now(), ended_early_by = %s WHERE id = %s",
                (attore, futuro),
            )
        c.rollback()
        c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(az.id),))
        # in corso: annullamento rifiutato, fine verso l'alto rifiutata, fine sotto now() rifiutata
        for sql in (
            "UPDATE vehicle_unavailability SET cancelled_at = now(), cancelled_by = %(a)s WHERE id = %(i)s",
            "UPDATE vehicle_unavailability SET period = tstzrange(lower(period), upper(period) + interval '1 day', '[)'), "
            "ended_early_at = now(), ended_early_by = %(a)s WHERE id = %(i)s",
            "UPDATE vehicle_unavailability SET period = tstzrange(lower(period), now() - interval '1 second', '[)'), "
            "ended_early_at = now(), ended_early_by = %(a)s WHERE id = %(i)s",
            "UPDATE vehicle_unavailability SET period = tstzrange(now(), upper(period), '[)'), "
            "ended_early_at = now(), ended_early_by = %(a)s WHERE id = %(i)s",
        ):
            with pytest.raises((psycopg.errors.CheckViolation, psycopg.errors.DataException)):
                c.execute(sql, {"a": attore, "i": in_corso})
            c.rollback()
            c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(az.id),))
        with pytest.raises(psycopg.errors.InsufficientPrivilege):  # motivo: nessun privilegio sulla colonna
            c.execute("UPDATE vehicle_unavailability SET reason_code = 'altro' WHERE id = %s", (in_corso,))
        c.rollback()
        c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(az.id),))
        # senza fine nota: si chiude con una fine finita futura (l'istante lo fissa il trigger, non il chiamante),
        # poi si puo anticipare ancora, mai rialzare
        c.execute(
            "UPDATE vehicle_unavailability SET period = tstzrange(lower(period), now() + interval '1 hour', '[)'), "
            "ended_early_at = '2000-01-01', ended_early_by = %s WHERE id = %s",
            (attore, aperto),
        )
        c.commit()
        assert c.execute(
            "SELECT ended_early_at > now() - interval '1 hour' FROM vehicle_unavailability WHERE id = %s",
            (aperto,),
        ).fetchone() == (True,)
        c.execute(
            "UPDATE vehicle_unavailability SET period = tstzrange(lower(period), now() + interval '30 minutes', '[)'), "
            "ended_early_at = now(), ended_early_by = %s WHERE id = %s",
            (attore, aperto),
        )
        c.commit()
        with pytest.raises(psycopg.errors.CheckViolation):
            c.execute(
                "UPDATE vehicle_unavailability SET period = tstzrange(lower(period), now() + interval '2 hours', '[)'), "
                "ended_early_at = now(), ended_early_by = %s WHERE id = %s",
                (attore, aperto),
            )
        c.rollback()
        c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(az.id),))
        # un blocco futuro accorciato si puo ancora annullare prima dell'inizio
        accorciato = blocca(app_dsn, az, v, attore)
        c.execute(
            "UPDATE vehicle_unavailability SET period = tstzrange(lower(period), now() + interval '2 days', '[)'), "
            "ended_early_at = now(), ended_early_by = %s WHERE id = %s",
            (attore, accorciato),
        )
        c.execute(
            "UPDATE vehicle_unavailability SET cancelled_at = '2000-01-01', cancelled_by = %s WHERE id = %s",
            (attore, accorciato),
        )
        assert c.execute(
            "SELECT cancelled_at > now() - interval '1 hour', ended_early_at IS NOT NULL FROM vehicle_unavailability "
            "WHERE id = %s",
            (accorciato,),
        ).fetchone() == (True, True)
        c.commit()
        with pytest.raises(psycopg.errors.CheckViolation):  # annullato: immutabile
            c.execute(
                "UPDATE vehicle_unavailability SET period = tstzrange(lower(period), now() + interval '36 hours', '[)'), "
                "ended_early_at = now(), ended_early_by = %s WHERE id = %s",
                (attore, accorciato),
            )
        c.rollback()
        c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(az.id),))
        with pytest.raises(psycopg.errors.InsufficientPrivilege):  # nessun DELETE
            c.execute("DELETE FROM vehicle_unavailability WHERE id = %s", (in_corso,))


def test_eventi_sola_aggiunta_e_contenuto_coerente(schema: str, app_dsn: str) -> None:
    az, attore, v = _base(schema)
    b = blocca(app_dsn, az, v, attore)
    with come(app_dsn, az.id) as c:
        ins = "INSERT INTO vehicle_event (tenant_id, vehicle_id, action, actor_account_id, status_after, unavailability_id) VALUES (%s, %s, %s, %s, %s, %s)"
        c.execute(ins, (az.id, v, "creato", attore, "attivo", None))
        c.execute(ins, (az.id, v, "indisponibilita_registrata", attore, None, b))
        c.execute(ins, (az.id, v, "targa_modificata", attore, None, None))
        c.commit()
        altro = inserisci_veicolo(app_dsn, az.id, az.s1, "V2", "EF456GH")
        with pytest.raises(psycopg.errors.ForeignKeyViolation):  # blocco di un ALTRO veicolo
            c.execute(ins, (az.id, altro, "indisponibilita_annullata", attore, None, b))
        c.rollback()
        c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(az.id),))
        for incoerente in (
            ("creato", None, None),
            ("stato_cambiato", None, None),
            ("indisponibilita_terminata", None, None),
            ("targa_modificata", "attivo", None),
            ("indisponibilita_annullata", "attivo", b),
        ):
            with pytest.raises(psycopg.errors.CheckViolation):
                c.execute(ins, (az.id, v, incoerente[0], attore, incoerente[1], incoerente[2]))
            c.rollback()
            c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(az.id),))
    with psycopg.connect(schema) as c:  # anche il proprietario: sola aggiunta
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        for sql in (
            "UPDATE vehicle_event SET action = 'creato'",
            "DELETE FROM vehicle_event",
            "TRUNCATE vehicle_event",
        ):
            with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState):
                c.execute(sql)
            c.rollback()
            c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))


def test_inventario_privilegi_runtime_a_colonne_nessuno_per_gli_altri_ruoli(schema: str) -> None:
    inseribili = {
        "vehicle": {"tenant_id", "site_id", "code", "plate_normalized"},
        "vehicle_unavailability": {
            "tenant_id",
            "vehicle_id",
            "period",
            "reason_code",
            "source",
            "created_by",
            "immobilized",  # 0058
            "crew_return_at",  # 0058
        },
        "vehicle_event": {
            "tenant_id",
            "vehicle_id",
            "action",
            "actor_account_id",
            "status_after",
            "unavailability_id",
        },
    }
    aggiornabili = {
        "vehicle": {"plate_normalized", "status"},
        "vehicle_unavailability": {
            "period",
            "ended_early_at",
            "ended_early_by",
            "cancelled_at",
            "cancelled_by",
        },
        "vehicle_event": set(),
    }
    with psycopg.connect(schema) as c:
        for tabella in TABELLE:
            for priv in ("DELETE", "TRUNCATE", "REFERENCES", "TRIGGER"):
                assert c.execute(
                    "SELECT has_table_privilege('hcm_runtime', %s, %s)", (tabella, priv)
                ).fetchone() == (False,), (tabella, priv)
            for ruolo in ALTRI_RUOLI:
                for priv in ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE"):
                    assert c.execute(
                        "SELECT has_table_privilege(%s, %s, %s)", (ruolo, tabella, priv)
                    ).fetchone() == (False,), (ruolo, tabella, priv)
            for (colonna,) in c.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_name = %s", (tabella,)
            ).fetchall():
                for priv, ammesse in (("INSERT", inseribili), ("UPDATE", aggiornabili)):
                    assert c.execute(
                        "SELECT has_column_privilege('hcm_runtime', %s, %s, %s)", (tabella, colonna, priv)
                    ).fetchone() == (colonna in ammesse[tabella],), (tabella, colonna, priv)


def test_downgrade_fail_closed_con_righe_pulito_senza_e_nuovo_upgrade(schema: str) -> None:
    _base(schema)
    with pytest.raises(Exception, match="downgrade 0033 rifiutato"):
        migrate.run(schema, "downgrade", "0032")
    assert versione(schema) == VERSIONE_TESTA  # nessuna modifica
    svuota_veicoli_di_prova(schema)
    migrate.run(schema, "downgrade", "0032")
    assert versione(schema) == "0032"
    with psycopg.connect(schema) as c:
        for tabella in TABELLE:
            assert c.execute("SELECT to_regclass(%s)", (tabella,)).fetchone() == (None,)
        assert c.execute("SELECT count(*) FROM pg_proc WHERE proname LIKE 'vehicle%%'").fetchone() == (0,)
    migrate.run(schema, "upgrade", "head")
    assert versione(schema) == VERSIONE_TESTA
