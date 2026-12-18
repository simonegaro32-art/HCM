"""Migrazione 0031: operatori e qualifiche multiple (W-STA-001; REQ-STA-001, DAT-010, HCM-07:81).

Ruoli reali (proprietario, runtime, manutenzione, conservazione, piattaforma). Provati: forma dello schema,
RLS FORCE con policy unica USING e WITH CHECK su ogni tabella (positivo e negativo cross-tenant col ruolo
applicativo, contesto assente = nessuna riga), FK composte (nessun legame fra aziende, nemmeno col contesto
giusto), codice unico senza distinzione di maiuscole e per azienda, codice e sede principale immutabili con
`version` dal database, CHECK su motivo e contenuto degli eventi, associazioni di qualifica (solo qualifiche
attive, chiusura e basta, nessuna doppia associazione attiva), registro eventi di sola aggiunta per
chiunque, `account.operator_id` (solo ruolo operatore, al piu un account non disattivato per operatore,
collegamento immutabile), inventario dei privilegi minimi, downgrade fail closed con righe e pulito senza,
nuovo upgrade. Dati sintetici."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from typing import Any

import psycopg
import pytest

from hcm_backend import migrate
from tests.account_ambiente import Azienda, azienda_nuova, inserisci
from tests.cataloghi_ambiente import inserisci_voce, svuota_cataloghi_di_prova
from tests.operatori_ambiente import inserisci_operatore, svuota_operatori_di_prova
from tests.versione_testa import VERSIONE_TESTA

pytestmark = pytest.mark.db
TABELLE = ("operator", "operator_qualification", "operator_event")
ALTRI_RUOLI = ("hcm_maintenance", "hcm_retention", "hcm_platform")
RIFIUTO_LEGAME = (psycopg.errors.ForeignKeyViolation, psycopg.errors.CheckViolation)


def _svuota(dsn: str) -> None:
    svuota_operatori_di_prova(dsn)
    svuota_cataloghi_di_prova(dsn)


@pytest.fixture(scope="module")
def schema(owner_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "upgrade", "head")
    yield owner_dsn
    _svuota(owner_dsn)
    migrate.run(owner_dsn, "downgrade", "base")


@pytest.fixture(autouse=True)
def _pulito(schema: str) -> Iterator[None]:
    yield
    _svuota(schema)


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


def associa(dsn: str, az: Azienda, operatore: uuid.UUID, qualifica: uuid.UUID, attore: uuid.UUID) -> None:
    with come(dsn, az.id) as c:
        c.execute(
            "INSERT INTO operator_qualification (tenant_id, operator_id, qualification_id, valid_from, "
            "created_by) VALUES (%s, %s, %s, '2030-01-07', %s)",
            (az.id, operatore, qualifica, attore),
        )
        c.commit()


def test_schema_dopo_la_0031_rls_force_e_una_policy_con_using_e_with_check(schema: str) -> None:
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
            assert c.execute(
                "SELECT is_nullable FROM information_schema.columns "
                "WHERE table_name = %s AND column_name = 'tenant_id'",
                (tabella,),
            ).fetchone() == ("NO",)
            assert c.execute(f"SELECT count(*) FROM {tabella}").fetchone() == (0,)  # noqa: S608
        # `account.operator_id`: FK composta, CHECK sul ruolo, indice unico parziale
        assert c.execute(
            "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = 'account_operator_fk'"
        ).fetchone() == ("FOREIGN KEY (tenant_id, operator_id) REFERENCES operator(tenant_id, id)",)


def test_inventario_privilegi_runtime_a_colonne_nessuno_per_gli_altri_ruoli(schema: str) -> None:
    with psycopg.connect(schema) as c:
        for tabella in TABELLE:
            for priv in ("DELETE", "TRUNCATE", "REFERENCES", "TRIGGER"):
                assert c.execute(
                    "SELECT has_table_privilege('hcm_runtime', %s, %s)", (tabella, priv)
                ).fetchone() == (False,), (tabella, priv)
            assert c.execute(
                "SELECT has_table_privilege('hcm_runtime', %s, 'SELECT')", (tabella,)
            ).fetchone() == (True,)
            for colonna in ("id", "created_at", "updated_at", "version", "status", "valid_to", "closed_by"):
                esiste = c.execute(
                    "SELECT count(*) FROM information_schema.columns WHERE table_name = %s AND "
                    "column_name = %s",
                    (tabella, colonna),
                ).fetchone()
                if esiste == (1,):  # id, date, versione, stato e chiusura: mai inseribili dal runtime
                    assert c.execute(
                        "SELECT has_column_privilege('hcm_runtime', %s, %s, 'INSERT')", (tabella, colonna)
                    ).fetchone() == (False,), (tabella, colonna)
            for ruolo in ALTRI_RUOLI:
                for priv in ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE"):
                    assert c.execute(
                        "SELECT has_table_privilege(%s, %s, %s)", (ruolo, tabella, priv)
                    ).fetchone() == (False,), (ruolo, tabella, priv)
        permessi = {
            "operator": {"first_name", "last_name", "status", "status_reason_code", "driving_eligible"},
            "operator_qualification": {"valid_to", "closed_by"},
            "operator_event": set(),  # sola aggiunta: nessun UPDATE a nessuna colonna
        }
        for tabella, ammesse in permessi.items():
            for (colonna,) in c.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_name = %s", (tabella,)
            ).fetchall():
                assert c.execute(
                    "SELECT has_column_privilege('hcm_runtime', %s, %s, 'UPDATE')", (tabella, colonna)
                ).fetchone() == (colonna in ammesse,), (tabella, colonna)


def test_rls_cross_tenant_con_il_ruolo_applicativo_positivo_e_negativo(schema: str, app_dsn: str) -> None:
    a, b = azienda_nuova(schema), azienda_nuova(schema)
    da, db_ = inserisci(schema, a, "direzione", [a.s1]), inserisci(schema, b, "direzione", [b.s1])
    oa = inserisci_operatore(app_dsn, a.id, a.s1, "M001")  # positivo: il runtime scrive nella propria azienda
    ob = inserisci_operatore(app_dsn, b.id, b.s1, "M001")  # stesso codice in un'altra azienda: ammesso
    qa = inserisci_voce(app_dsn, a.id, "qualification", "INF")
    associa(app_dsn, a, oa, qa, da)
    with come(app_dsn, a.id) as c:
        c.execute(
            "INSERT INTO operator_event (tenant_id, operator_id, action, actor_account_id, status_after, "
            "driving_eligible_after) VALUES (%s, %s, 'creato', %s, 'attivo', true)",
            (a.id, oa, da),
        )
        c.commit()
    for tabella in TABELLE:
        with come(app_dsn, a.id) as c:  # solo la propria azienda
            assert {r[0] for r in c.execute(f"SELECT tenant_id FROM {tabella}")} <= {a.id}, tabella  # noqa: S608
        with come(app_dsn, None) as c:  # contesto assente: fail closed
            assert c.execute(f"SELECT count(*) FROM {tabella}").fetchone() == (0,), tabella  # noqa: S608
    with come(app_dsn, a.id) as c:
        assert c.execute("SELECT id FROM operator").fetchall() == [(oa,)]
    with come(app_dsn, b.id) as c:
        assert c.execute("SELECT id FROM operator").fetchall() == [(ob,)]
        assert c.execute("SELECT count(*) FROM operator_qualification").fetchone() == (0,)
    with come(app_dsn, None) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute(
            "INSERT INTO operator (tenant_id, code, first_name, last_name, main_site_id) "
            "VALUES (%s, 'X1', 'N', 'C', %s)",
            (a.id, a.s1),
        )
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):  # WITH CHECK
        c.execute(
            "INSERT INTO operator (tenant_id, code, first_name, last_name, main_site_id) "
            "VALUES (%s, 'X1', 'N', 'C', %s)",
            (b.id, b.s1),
        )
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute(
            "INSERT INTO operator_event (tenant_id, operator_id, action, actor_account_id) "
            "VALUES (%s, %s, 'anagrafica_modificata', %s)",
            (b.id, ob, db_),
        )
    with come(app_dsn, a.id) as c:  # UPDATE di una riga altrui: invisibile, nessuna riga toccata
        assert c.execute("UPDATE operator SET first_name = 'Hack' WHERE id = %s", (ob,)).rowcount == 0
    with come(app_dsn, b.id) as c:
        assert c.execute("SELECT first_name FROM operator").fetchall() == [("Nome",)]


def test_fk_composte_nessun_legame_fra_aziende_nemmeno_col_contesto_giusto(schema: str, app_dsn: str) -> None:
    a, b = azienda_nuova(schema), azienda_nuova(schema)
    da, db_ = inserisci(schema, a, "direzione", [a.s1]), inserisci(schema, b, "direzione", [b.s1])
    oa, ob = (
        inserisci_operatore(app_dsn, a.id, a.s1, "M001"),
        inserisci_operatore(app_dsn, b.id, b.s1, "M001"),
    )
    qa, qb = (
        inserisci_voce(app_dsn, a.id, "qualification", "INF"),
        inserisci_voce(app_dsn, b.id, "qualification", "INF"),
    )
    with come(app_dsn, a.id) as c:
        # sede principale di un'altra azienda
        with pytest.raises(psycopg.errors.ForeignKeyViolation), c.transaction():
            c.execute(
                "INSERT INTO operator (tenant_id, code, first_name, last_name, main_site_id) "
                "VALUES (%s, 'M002', 'N', 'C', %s)",
                (a.id, b.s1),
            )
        # qualifica o operatore di un'altra azienda
        for operatore, qualifica in ((oa, qb), (ob, qa)):
            with pytest.raises(RIFIUTO_LEGAME), c.transaction():  # prima il trigger, poi la FK composta
                c.execute(
                    "INSERT INTO operator_qualification (tenant_id, operator_id, qualification_id, "
                    "valid_from, created_by) VALUES (%s, %s, %s, '2030-01-07', %s)",
                    (a.id, operatore, qualifica, da),
                )
        # autore di un'altra azienda
        with pytest.raises(psycopg.errors.ForeignKeyViolation), c.transaction():
            c.execute(
                "INSERT INTO operator_qualification (tenant_id, operator_id, qualification_id, valid_from, "
                "created_by) VALUES (%s, %s, %s, '2030-01-07', %s)",
                (a.id, oa, qa, db_),
            )
        # evento: operatore, attore o account collegato di un'altra azienda
        for operatore, attore, collegato in ((ob, da, None), (oa, db_, None), (oa, da, db_)):
            with pytest.raises(psycopg.errors.ForeignKeyViolation), c.transaction():
                c.execute(
                    "INSERT INTO operator_event (tenant_id, operator_id, action, actor_account_id, "
                    "linked_account_id) VALUES (%s, %s, 'account_collegato', %s, %s)",
                    (a.id, operatore, attore, collegato or da),
                )
        # positivo: la stessa scrittura con gli elementi propri
        c.execute(
            "INSERT INTO operator_qualification (tenant_id, operator_id, qualification_id, valid_from, "
            "created_by) VALUES (%s, %s, %s, '2030-01-07', %s)",
            (a.id, oa, qa, da),
        )
        c.commit()
    # account.operator_id: operatore di un'altra azienda (col migratore, nel contesto di A)
    conto = inserisci(schema, a, "operatore", [a.s1])
    with come(schema, a.id) as c:
        with pytest.raises(psycopg.errors.ForeignKeyViolation), c.transaction():
            c.execute("UPDATE account SET operator_id = %s WHERE id = %s", (ob, conto))
        c.execute("UPDATE account SET operator_id = %s WHERE id = %s", (oa, conto))  # positivo
        c.commit()


def test_codice_unico_senza_maiuscole_formato_immutabili_e_version_dal_database(
    schema: str, app_dsn: str
) -> None:
    a, b = azienda_nuova(schema), azienda_nuova(schema)
    operatore = inserisci_operatore(app_dsn, a.id, a.s1, "Nord-1")
    with pytest.raises(psycopg.errors.UniqueViolation):
        inserisci_operatore(app_dsn, a.id, a.s2, "NORD-1")  # anche in un'altra sede della stessa azienda
    inserisci_operatore(app_dsn, b.id, b.s1, "NORD-1")  # un'altra azienda puo usarlo
    for codice in ("", "-x", "a b", "a" * 33, "a/b", "é1"):
        with pytest.raises(psycopg.errors.CheckViolation):
            inserisci_operatore(app_dsn, a.id, a.s1, codice)
    for nome in ("", "x" * 121):
        with pytest.raises(psycopg.errors.CheckViolation):
            inserisci_operatore(app_dsn, a.id, a.s1, "ok1", nome)
    with come(app_dsn, a.id) as c:
        assert c.execute("SELECT version FROM operator WHERE id = %s", (operatore,)).fetchone() == (1,)
        c.execute("UPDATE operator SET first_name = 'Nuovo' WHERE id = %s", (operatore,))
        c.execute("UPDATE operator SET driving_eligible = false WHERE id = %s", (operatore,))
        assert c.execute(
            "SELECT version, driving_eligible FROM operator WHERE id = %s", (operatore,)
        ).fetchone() == (3, False)
        for sql in (
            "UPDATE operator SET code = 'ALTRO'",
            "UPDATE operator SET id = gen_random_uuid()",
            "UPDATE operator SET main_site_id = %s",
            "UPDATE operator SET version = 99",
        ):
            with pytest.raises(psycopg.errors.InsufficientPrivilege), c.transaction():  # il runtime
                c.execute(sql, (a.s2,) if "%s" in sql else ())
    # il proprietario, che ha privilegio, e fermato dal trigger (immutabili)
    with come(schema, a.id) as c:
        for sql in (
            "UPDATE operator SET code = 'ALTRO'",
            "UPDATE operator SET id = gen_random_uuid()",
            "UPDATE operator SET main_site_id = %s",
            "UPDATE operator SET created_at = now() - interval '1 day'",
        ):
            with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
                c.execute(sql, (a.s2,) if "%s" in sql else ())
        c.execute("UPDATE operator SET version = 99")  # il trigger la reimposta: il chiamante non la sceglie
        assert c.execute("SELECT version FROM operator WHERE id = %s", (operatore,)).fetchone() == (4,)


def test_stato_e_motivo_coerenti(schema: str, app_dsn: str) -> None:
    a = azienda_nuova(schema)
    operatore = inserisci_operatore(app_dsn, a.id, a.s1, "M001")
    with come(app_dsn, a.id) as c:
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute("UPDATE operator SET status = 'non_attivo' WHERE id = %s", (operatore,))
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute("UPDATE operator SET status_reason_code = 'altro' WHERE id = %s", (operatore,))
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute(
                "UPDATE operator SET status = 'sospeso', status_reason_code = 'altro' WHERE id = %s",
                (operatore,),
            )
        # elenco CHIUSO provvisorio: ne un testo libero ne un codice ben formato ma fuori elenco
        for fuori_elenco in ("Testo libero", "ferie", "ferie_lunghe"):
            with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
                c.execute(
                    "UPDATE operator SET status = 'non_attivo', status_reason_code = %s WHERE id = %s",
                    (fuori_elenco, operatore),
                )
        c.execute(
            "UPDATE operator SET status = 'non_attivo', status_reason_code = 'cessazione_rapporto' "
            "WHERE id = %s",
            (operatore,),
        )
        c.execute(
            "UPDATE operator SET status = 'attivo', status_reason_code = NULL WHERE id = %s", (operatore,)
        )  # non terminale
        assert c.execute("SELECT status, version FROM operator WHERE id = %s", (operatore,)).fetchone() == (
            "attivo",
            3,
        )


def test_associazioni_di_qualifica_attive_chiusura_e_nessuna_doppia_associazione(
    schema: str, app_dsn: str
) -> None:
    a = azienda_nuova(schema)
    d = inserisci(schema, a, "direzione", [a.s1])
    operatore = inserisci_operatore(app_dsn, a.id, a.s1, "M001")
    q = inserisci_voce(app_dsn, a.id, "qualification", "INF")
    spenta = inserisci_voce(app_dsn, a.id, "qualification", "OSS", attiva=False)
    sql = (
        "INSERT INTO operator_qualification (tenant_id, operator_id, qualification_id, valid_from, "
        "created_by) VALUES (%s, %s, %s, %s, %s)"
    )
    with come(app_dsn, a.id) as c:
        # nessuna nuova assegnazione di una qualifica disattivata (seconda barriera di CA-CFG-007)
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute(sql, (a.id, operatore, spenta, "2030-01-07", d))
        # una nuova associazione nasce aperta: valid_to e closed_by non sono inseribili dal runtime
        with pytest.raises(psycopg.errors.InsufficientPrivilege), c.transaction():
            c.execute(
                "INSERT INTO operator_qualification (tenant_id, operator_id, qualification_id, valid_from, "
                "valid_to, created_by, closed_by) VALUES (%s, %s, %s, '2030-01-07', '2030-02-01', %s, %s)",
                (a.id, operatore, q, d, d),
            )
        c.execute(sql, (a.id, operatore, q, "2030-01-07", d))
        # nessuna doppia associazione attiva: aperta+aperta e intervalli sovrapposti
        with pytest.raises(psycopg.errors.ExclusionViolation), c.transaction():
            c.execute(sql, (a.id, operatore, q, "2030-03-01", d))
        # chiusura: solo valid_to e closed_by, da NULL; mai prima dell'inizio
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute(
                "UPDATE operator_qualification SET valid_to = '2030-01-01', closed_by = %s", (d,)
            )  # intervallo rovesciato
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute("UPDATE operator_qualification SET valid_to = '2030-02-01'")  # senza closed_by
        c.execute("UPDATE operator_qualification SET valid_to = '2030-02-01', closed_by = %s", (d,))
        # una chiusa non si riscrive ne si riapre
        for aggiorna in ("valid_to = '2030-03-01'", "valid_to = NULL, closed_by = NULL"):
            with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
                c.execute(f"UPDATE operator_qualification SET {aggiorna}")  # noqa: S608
        # intervallo che si sovrappone alla chiusa: rifiutato; dal giorno di chiusura (escluso): ammesso
        with pytest.raises(psycopg.errors.ExclusionViolation), c.transaction():
            c.execute(sql, (a.id, operatore, q, "2030-01-31", d))
        c.execute(sql, (a.id, operatore, q, "2030-02-01", d))
        assert c.execute("SELECT count(*) FROM operator_qualification").fetchone() == (2,)
        c.commit()
    # il proprietario non puo riscrivere l'identita dell'associazione (trigger), ne il runtime cancellare
    with come(schema, a.id) as c:
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute("UPDATE operator_qualification SET valid_from = '2029-01-01'")
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute("DELETE FROM operator_qualification")


def test_registro_eventi_di_sola_aggiunta_per_chiunque_e_contenuto_coerente(
    schema: str, app_dsn: str
) -> None:
    a = azienda_nuova(schema)
    d = inserisci(schema, a, "direzione", [a.s1])
    operatore = inserisci_operatore(app_dsn, a.id, a.s1, "M001")
    q = inserisci_voce(app_dsn, a.id, "qualification", "INF")
    sql = (
        "INSERT INTO operator_event (tenant_id, operator_id, action, actor_account_id, status_after, "
        "reason_code, driving_eligible_after, linked_account_id, added_qualification_ids, "
        "removed_qualification_ids) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
    )

    def evento(
        c: psycopg.Connection[Any],
        azione: str,
        stato: str | None = None,
        motivo: str | None = None,
        guida: bool | None = None,
        collegato: uuid.UUID | None = None,
        aggiunte: list[uuid.UUID] | None = None,
    ) -> None:
        c.execute(sql, (a.id, operatore, azione, d, stato, motivo, guida, collegato, aggiunte or [], []))

    with come(app_dsn, a.id) as c:
        evento(c, "creato", "attivo", None, True)
        evento(c, "anagrafica_modificata")
        evento(c, "stato_cambiato", "non_attivo", "sospensione_temporanea")
        evento(c, "stato_cambiato", "attivo")
        evento(c, "guida_modificata", guida=False)
        evento(c, "account_collegato", collegato=d)
        evento(c, "qualifiche_aggiornate", aggiunte=[q])
        c.commit()
    incoerenti: list[dict[str, Any]] = [
        {"azione": "creato"},  # senza stato e guida
        {"azione": "creato", "stato": "non_attivo", "guida": True},
        {"azione": "stato_cambiato", "stato": "non_attivo"},  # senza motivo
        {"azione": "stato_cambiato", "stato": "attivo", "motivo": "altro"},  # motivo con attivo
        {"azione": "stato_cambiato", "stato": "non_attivo", "motivo": "ferie"},  # motivo fuori elenco
        {"azione": "guida_modificata"},
        {"azione": "account_collegato"},
        {"azione": "anagrafica_modificata", "stato": "attivo"},  # nessun contenuto ammesso
        {"azione": "qualifiche_aggiornate"},  # nessuna qualifica
        {"azione": "anagrafica_modificata", "aggiunte": [q]},  # qualifiche con un'altra azione
        {"azione": "nome_cambiato"},  # azione fuori elenco
    ]
    for dati in incoerenti:
        with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):
            evento(c, **dati)
    # sola aggiunta: il proprietario e il runtime non modificano ne cancellano; nemmeno TRUNCATE
    with come(schema, a.id) as c:
        for istruzione in (
            "UPDATE operator_event SET reason_code = 'x_altro'",
            "DELETE FROM operator_event",
            "TRUNCATE operator_event",
        ):
            with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState), c.transaction():
                c.execute(istruzione)
        assert c.execute("SELECT count(*) FROM operator_event").fetchone() == (7,)
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute("UPDATE operator_event SET reason_code = 'x_altro'")


def test_account_operator_id_solo_operatore_uno_attivo_collegamento_immutabile(
    schema: str, app_dsn: str
) -> None:
    a = azienda_nuova(schema)
    operatore, altro = (inserisci_operatore(app_dsn, a.id, a.s1, c) for c in ("M001", "M002"))
    o1, o2, o3 = (inserisci(schema, a, "operatore", [a.s1]) for _ in range(3))
    amministrativo = inserisci(schema, a, "amministrativo", [a.s1])
    with come(schema, a.id) as c:
        # solo il ruolo operatore
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute("UPDATE account SET operator_id = %s WHERE id = %s", (operatore, amministrativo))
        c.execute("UPDATE account SET operator_id = %s WHERE id = %s", (operatore, o1))
        # al piu un account non disattivato per operatore
        with pytest.raises(psycopg.errors.UniqueViolation), c.transaction():
            c.execute("UPDATE account SET operator_id = %s WHERE id = %s", (operatore, o2))
        # il collegamento non si cambia ne si toglie
        for nuovo in (altro, None):
            with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
                c.execute("UPDATE account SET operator_id = %s WHERE id = %s", (nuovo, o1))
        # un account disattivato conserva l'operatore e ne libera il posto
        c.execute("UPDATE account SET status = 'disattivato' WHERE id = %s", (o1,))
        c.execute("UPDATE account SET operator_id = %s WHERE id = %s", (operatore, o2))
        assert c.execute(
            "SELECT id FROM account WHERE operator_id = %s AND status <> 'disattivato'", (operatore,)
        ).fetchall() == [(o2,)]
        c.execute("UPDATE account SET operator_id = %s WHERE id = %s", (altro, o3))
        c.commit()
    # privilegi sulla colonna: il runtime scrive `operator_id` (INSERT e UPDATE, per collegare); gli altri
    # ruoli (manutenzione, retention, piattaforma) non hanno alcun privilegio su quella colonna
    with psycopg.connect(schema) as c:
        for priv in ("INSERT", "UPDATE"):
            assert c.execute(
                "SELECT has_column_privilege('hcm_runtime', 'account', 'operator_id', %s)", (priv,)
            ).fetchone() == (True,), priv
        for ruolo in ALTRI_RUOLI:
            for priv in ("SELECT", "INSERT", "UPDATE", "REFERENCES"):
                assert c.execute(
                    "SELECT has_column_privilege(%s, 'account', 'operator_id', %s)", (ruolo, priv)
                ).fetchone() == (False,), (ruolo, priv)
    # il runtime stesso (non solo il proprietario) non cambia ne toglie un collegamento gia impostato
    with come(app_dsn, a.id) as c:
        assert c.execute("SELECT operator_id FROM account WHERE id = %s", (o3,)).fetchone() == (altro,)
        for nuovo in (operatore, None):
            with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
                c.execute("UPDATE account SET operator_id = %s WHERE id = %s", (nuovo, o3))
        assert c.execute("SELECT operator_id FROM account WHERE id = %s", (o3,)).fetchone() == (altro,)
    # NULL -> valore con il ruolo applicativo riesce (e una sola volta)
    libero = inserisci(schema, a, "operatore", [a.s1])
    terzo = inserisci_operatore(app_dsn, a.id, a.s1, "M003")
    with come(app_dsn, a.id) as c:
        c.execute("UPDATE account SET operator_id = %s WHERE id = %s", (terzo, libero))
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute("UPDATE account SET operator_id = %s WHERE id = %s", (altro, libero))
        c.commit()


def test_downgrade_rifiutato_con_righe_poi_pulito_e_nuovo_upgrade(schema: str, app_dsn: str) -> None:
    a = azienda_nuova(schema)
    d = inserisci(schema, a, "direzione", [a.s1])
    operatore = inserisci_operatore(app_dsn, a.id, a.s1, "M001")
    q = inserisci_voce(app_dsn, a.id, "qualification", "INF")
    with pytest.raises(Exception, match="downgrade 0031 rifiutato"):
        # 1) solo l'operatore
        migrate.run(schema, "downgrade", "0030")
    assert versione(schema) == VERSIONE_TESTA  # nessuna modifica
    associa(app_dsn, a, operatore, q, d)
    with pytest.raises(Exception, match="downgrade 0031 rifiutato"):  # 2) anche l'associazione
        migrate.run(schema, "downgrade", "0030")
    assert versione(schema) == VERSIONE_TESTA
    with psycopg.connect(schema) as c:
        assert c.execute("SELECT to_regclass('operator')").fetchone() != (None,)
        assert c.execute(
            "SELECT count(*) FROM information_schema.columns "
            "WHERE table_name = 'account' AND column_name = 'operator_id'"
        ).fetchone() == (1,)
    _svuota(schema)
    # 3) solo il collegamento di un account (operatore e associazioni tolti, ma il collegamento resta)
    conto = inserisci(schema, a, "operatore", [a.s1])
    operatore = inserisci_operatore(app_dsn, a.id, a.s1, "M002")
    with come(schema, a.id) as c:
        c.execute("UPDATE account SET operator_id = %s WHERE id = %s", (operatore, conto))
        c.commit()
    with pytest.raises(Exception, match="downgrade 0031 rifiutato"):
        migrate.run(schema, "downgrade", "0030")
    assert versione(schema) == VERSIONE_TESTA
    _svuota(schema)
    migrate.run(schema, "downgrade", "0030")
    assert versione(schema) == "0030"
    with psycopg.connect(schema) as c:
        for tabella in TABELLE:
            assert c.execute("SELECT to_regclass(%s)", (tabella,)).fetchone() == (None,)
        for funzione in (
            "operator_invarianti",
            "operator_qualification_invarianti",
            "operator_event_sola_aggiunta",
            "account_operator_invarianti",
        ):
            assert c.execute("SELECT count(*) FROM pg_proc WHERE proname = %s", (funzione,)).fetchone() == (
                0,
            )
        assert c.execute(
            "SELECT count(*) FROM information_schema.columns "
            "WHERE table_name = 'account' AND column_name = 'operator_id'"
        ).fetchone() == (0,)
        assert c.execute("SELECT to_regclass('qualification')").fetchone() != (None,)  # la 0028 resta
        assert c.execute("SELECT to_regclass('onboarding_progress')").fetchone() != (None,)  # la 0030 resta
    migrate.run(schema, "upgrade", "head")
    assert versione(schema) == VERSIONE_TESTA
    with come(app_dsn, a.id) as c:
        assert c.execute("SELECT count(*) FROM operator").fetchone() == (0,)
