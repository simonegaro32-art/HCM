# ruff: noqa: E501, S608 (righe lunghe di SQL; SQL con soli letterali costanti del test)
"""Migrazione 0049: fattibilita corrente, conflitti operativi, esiti del riesame, richieste di riesame (W-VIS-001/002/003,
W-LIF-003/004/005; DAT-003, DAT-019; DEC-100/101/102; DoR M06 §8.2). Ruoli reali non proprietari e senza BYPASSRLS.
Provati: nomi senza termini vietati, RLS FORCE con policy unica USING e WITH CHECK (cross-tenant negativo, contesto
assente = nessuna riga), privilegi per colonna senza DELETE, DELETE/TRUNCATE rifiutati anche al proprietario, trigger di
stato dell'occorrenza (solo SEARCH_EXHAUSTED_SUBDOMAIN rende non_pianificabile; mai una confermata), riga di conflitto
chiusa immutabile, deduplica dei conflitti aperti, contatori a +1, `optimization_run` di riesame senza account, riempimento
delle visite esistenti, downgrade fail closed e su-giu-su. Dati sintetici. Ogni prova negativa ha il suo positivo."""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import psycopg
import pytest

from hcm_backend import migrate
from tests.account_ambiente import inserisci
from tests.cataloghi_ambiente import svuota_cataloghi_di_prova
from tests.operatori_ambiente import svuota_operatori_di_prova
from tests.pazienti_ambiente import svuota_pazienti_di_prova
from tests.pianificazione_ambiente import svuota_pianificazione_di_prova
from tests.richieste_ambiente import svuota_richieste_di_prova
from tests.test_prodotto_unico import vietati
from tests.veicoli_ambiente import svuota_veicoli_di_prova
from tests.versione_testa import VERSIONE_TESTA
from tests.visite_ambiente import INIZIO, Mondo, come

pytestmark = pytest.mark.db
TABELLE = (
    "visit_feasibility_current",
    "operational_conflict",
    "occurrence_review_outcome",
    "planning_review_request",
)
ALTRI_RUOLI = ("hcm_maintenance", "hcm_retention", "hcm_platform")
UPDATE_AMMESSI = {
    "visit_feasibility_current": {"evaluated_schedule_revision_id", "evaluation_state", "reason_codes", "source_kind", "source_ref"},
    "operational_conflict": {"reason_codes", "source_kind", "source_ref", "occurrences", "state", "resolved_by", "resolution_code"},
    "planning_review_request": {"revision", "last_reasons", "reviewed_revision", "last_run_at"},
}  # fmt: skip
CLASSI = (
    "FEASIBLE",
    "TIME_LIMIT_FEASIBLE",
    "TIME_LIMIT_NO_SOLUTION",
    "SEARCH_EXHAUSTED_SUBDOMAIN",
    "DATA_UNAVAILABLE",
)


@pytest.fixture(scope="module")
def schema(owner_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "upgrade", "head")
    yield owner_dsn
    _pulisci(owner_dsn)
    migrate.run(owner_dsn, "downgrade", "base")


def _pulisci(dsn: str) -> None:
    svuota_pianificazione_di_prova(dsn)
    svuota_veicoli_di_prova(dsn)
    svuota_operatori_di_prova(dsn)
    svuota_richieste_di_prova(dsn)
    svuota_pazienti_di_prova(dsn)
    svuota_cataloghi_di_prova(dsn)


@pytest.fixture(autouse=True)
def _pulito(schema: str) -> Iterator[None]:
    yield
    _pulisci(schema)


@pytest.fixture
def m(schema: str, app_dsn: str) -> Mondo:
    return Mondo(schema, app_dsn)


def versione(dsn: str) -> str:
    with psycopg.connect(dsn) as c:
        riga = c.execute("SELECT version_num FROM alembic_version").fetchone()
    assert riga is not None
    return str(riga[0])


def uno(c: psycopg.Connection[Any], sql: str, *p: object) -> Any:
    return c.execute(sql, p).fetchone()


def visita_ok(m: Mondo, giorno: str = "2031-06-03") -> Any:
    occ, rid, slots = m.occorrenza(giorno)
    return m.conferma(occ, slots, rid, inizio=INIZIO.replace(day=int(giorno[-2:])))


def fattibilita(
    c: psycopg.Connection[Any], m: Mondo, v: Any, stato: str = "fattibile", motivi: str = "{}"
) -> Any:
    return uno(
        c,
        "INSERT INTO visit_feasibility_current (tenant_id, site_id, visit_id, evaluated_schedule_revision_id, evaluation_state, reason_codes, source_kind) "
        "VALUES (%s, %s, %s, %s, %s, %s::text[], 'conferma') RETURNING id",
        m.az.id, m.az.s1, v.visita, v.rev_visita, stato, motivi,
    )  # fmt: skip


def nuovo_job(
    c: psycopg.Connection[Any],
    m: Mondo,
    tipo: str = "pianificazione.riesame",
    stato: str = "in_esecuzione",
    sede: uuid.UUID | None = None,
) -> uuid.UUID:
    """Un job sintetico di `tec_job` (stesso schema dei job veri) con la chiave di deduplica del riesame."""
    r = uno(
        c,
        "INSERT INTO tec_job (tenant_id, tipo, priorita, chiave_dedup, stato) VALUES (%s, %s, 2, %s, %s) RETURNING id",
        m.az.id, tipo, f"riesame:{sede or m.az.s1}:1:{uuid.uuid4().int % 10**9}", stato,
    )  # fmt: skip
    return uuid.UUID(str(r[0]))


def corsa(
    c: psycopg.Connection[Any],
    m: Mondo,
    richiesta: uuid.UUID,
    classe: str,
    tipo: str = "riesame",
    creatore: uuid.UUID | None = None,
    job: uuid.UUID | str | None = "auto",
) -> uuid.UUID:
    """Un'esecuzione; un `riesame` cita per default un job `pianificazione.riesame` in esecuzione."""
    ora = datetime(2031, 6, 1, 8, 0, tzinfo=UTC)
    if job == "auto":
        job = nuovo_job(c, m) if tipo == "riesame" else None
    r = uno(
        c,
        "INSERT INTO optimization_run (tenant_id, site_id, request_id, run_kind, reference_at, input_digest, algorithm_version, result_class, started_at, finished_at, created_by, source_job_id) "
        "VALUES (%s, %s, %s, %s, %s, %s, 'prova', %s, %s, %s, %s, %s) RETURNING id",
        m.az.id, m.az.s1, richiesta, tipo, ora, hashlib.sha256(b"x").hexdigest(), classe, ora, ora, creatore, job,
    )  # fmt: skip
    return uuid.UUID(str(r[0]))


def esito(c: psycopg.Connection[Any], m: Mondo, occ: uuid.UUID, run: uuid.UUID, classe: str) -> None:
    c.execute(
        "INSERT INTO occurrence_review_outcome (tenant_id, site_id, occurrence_id, run_id, result_class, reason_codes, deadline_state) "
        "VALUES (%s, %s, %s, %s, %s, '{}', 'nei_termini')",
        (m.az.id, m.az.s1, occ, run, classe),
    )


def stato_occ(app: str, m: Mondo, occ: uuid.UUID) -> str:
    with come(app, m.az.id) as c:
        return str(uno(c, "SELECT planning_state FROM occurrence WHERE id = %s", occ)[0])


# --- schema, RLS, privilegi ---------------------------------------------------------------------------


def test_schema_nomi_ammessi_rls_force_privilegi_minimi(schema: str) -> None:
    assert versione(schema) == VERSIONE_TESTA == "0049"
    with psycopg.connect(schema) as c:
        nomi = [
            r[0]
            for r in c.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_name = ANY(%s)",
                (list(TABELLE),),
            )
        ]
        nomi += [
            r[0]
            for r in c.execute(
                "SELECT conname FROM pg_constraint WHERE conrelid = ANY(%s::regclass[])", (list(TABELLE),)
            )
        ]
        nomi += [
            r[0]
            for r in c.execute("SELECT indexname FROM pg_indexes WHERE tablename = ANY(%s)", (list(TABELLE),))
        ]
        nomi += [
            r[0]
            for r in c.execute(
                "SELECT tgname FROM pg_trigger WHERE tgrelid = ANY(%s::regclass[]) AND NOT tgisinternal",
                (list(TABELLE),),
            )
        ]
        nomi += list(TABELLE)
        assert len(nomi) > 80  # controllo positivo: il filtro guarda tutto
        assert vietati(nomi) == []  # TV-CFG-006
        assert vietati(["plan_revision", "module_x"]) == ["module_x", "plan_revision"]
        for tabella in TABELLE:
            assert uno(
                c, "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = %s", tabella
            ) == (True, True)
            assert c.execute(
                "SELECT polcmd, pg_get_expr(polqual, polrelid) IS NOT NULL, pg_get_expr(polwithcheck, polrelid) IS NOT NULL FROM pg_policy WHERE polrelid = %s::regclass",
                (tabella,),
            ).fetchall() == [("*", True, True)]
            usando, con_check = uno(
                c,
                "SELECT pg_get_expr(polqual, polrelid), pg_get_expr(polwithcheck, polrelid) FROM pg_policy WHERE polrelid = %s::regclass",
                tabella,
            )
            assert (
                usando
                == con_check
                == "(tenant_id = (NULLIF(current_setting('hcm.tenant_id'::text, true), ''::text))::uuid)"
            )
            for ruolo in ALTRI_RUOLI:
                if uno(c, "SELECT 1 FROM pg_roles WHERE rolname = %s", ruolo):
                    assert (
                        c.execute(
                            "SELECT privilege_type FROM information_schema.role_table_grants WHERE grantee = %s AND table_name = %s",
                            (ruolo, tabella),
                        ).fetchall()
                        == []
                    )
            privilegi = {
                r[0]
                for r in c.execute(
                    "SELECT privilege_type FROM information_schema.role_table_grants WHERE grantee = 'hcm_runtime' AND table_name = %s",
                    (tabella,),
                )
            }
            assert privilegi == {"SELECT"}
            for priv in ("DELETE", "TRUNCATE"):
                assert uno(c, "SELECT has_table_privilege('hcm_runtime', %s, %s)", tabella, priv) == (False,)
            aggiornabili = {
                r[0]
                for r in c.execute(
                    "SELECT column_name FROM information_schema.column_privileges WHERE grantee = 'hcm_runtime' AND table_name = %s AND privilege_type = 'UPDATE'",
                    (tabella,),
                )
            }
            assert aggiornabili == UPDATE_AMMESSI.get(tabella, set()), tabella
        fk = c.execute(
            "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE contype = 'f' AND conrelid = ANY(%s::regclass[]) AND confrelid <> 'tenant'::regclass",
            (list(TABELLE),),
        ).fetchall()
        assert len(fk) >= 11 and all("(tenant_id" in d[0] for d in fk)  # DAT-003
        # il runtime non puo aggiornare l'occorrenza (lo stato cambia solo dal trigger) ne eseguire la funzione definer
        assert uno(
            c, "SELECT has_column_privilege('hcm_runtime', 'occurrence', 'planning_state', 'UPDATE')"
        ) == (False,)
        riga = uno(
            c,
            "SELECT p.prosecdef, p.proconfig, p.oid FROM pg_proc p WHERE p.proname = 'occurrence_review_outcome_porta_stato'",
        )
        assert riga[0] is True and any(x.startswith("search_path=") and "pg_temp" in x for x in riga[1])
        for ruolo in ("hcm_runtime", "hcm_maintenance"):
            assert uno(c, "SELECT has_function_privilege(%s, %s, 'EXECUTE')", ruolo, riga[2]) == (False,)
        assert uno(
            c,
            "SELECT count(*) FROM pg_proc p, aclexplode(p.proacl) a WHERE p.oid = %s AND a.grantee = 0",
            riga[2],
        ) == (0,)


def test_rls_cross_tenant_contesto_assente_e_with_check(schema: str, app_dsn: str, m: Mondo) -> None:
    v = visita_ok(m)
    with come(app_dsn, m.az.id) as c:
        fattibilita(c, m, v)
        c.execute(
            "INSERT INTO planning_review_request (tenant_id, site_id) VALUES (%s, %s)", (m.az.id, m.az.s1)
        )
        c.execute(
            "INSERT INTO operational_conflict (tenant_id, site_id, visit_id, occurrence_id, cause_code, source_kind, dedup_key) VALUES (%s, %s, %s, %s, 'fuori_turno', 'import_turni', 'k1')",
            (m.az.id, m.az.s1, v.visita, v.occorrenza),
        )
        c.commit()
    altra = Mondo(schema, app_dsn)
    for t in ("visit_feasibility_current", "operational_conflict", "planning_review_request"):
        with come(app_dsn, m.az.id) as c:
            assert uno(c, f"SELECT count(*) FROM {t}")[0] >= 1
        with come(app_dsn, altra.az.id) as c:
            assert uno(c, f"SELECT count(*) FROM {t}") == (0,)
        with come(app_dsn, None) as c:
            assert uno(c, f"SELECT count(*) FROM {t}") == (0,)
    with come(app_dsn, altra.az.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):  # WITH CHECK
        c.execute(
            "INSERT INTO planning_review_request (tenant_id, site_id) VALUES (%s, %s)", (m.az.id, m.az.s1)
        )
    with (
        come(app_dsn, altra.az.id) as c,
        pytest.raises(psycopg.errors.ForeignKeyViolation),
    ):  # FK composta: sede di un'altra azienda
        c.execute(
            "INSERT INTO planning_review_request (tenant_id, site_id) VALUES (%s, %s)", (altra.az.id, m.az.s1)
        )
    with (
        come(app_dsn, altra.az.id) as c,
        pytest.raises(psycopg.errors.ForeignKeyViolation),
    ):  # visita di un'altra azienda
        c.execute(
            "INSERT INTO operational_conflict (tenant_id, site_id, visit_id, occurrence_id, cause_code, source_kind, dedup_key) VALUES (%s, %s, %s, %s, 'fuori_turno', 'import_turni', 'k9')",
            (altra.az.id, altra.az.s1, v.visita, v.occorrenza),
        )
    with come(app_dsn, altra.az.id) as c:  # positivo: la propria sede passa
        c.execute(
            "INSERT INTO planning_review_request (tenant_id, site_id) VALUES (%s, %s)",
            (altra.az.id, altra.az.s1),
        )
        c.commit()


def test_nessuna_cancellazione_nemmeno_per_il_proprietario_e_sola_aggiunta(
    schema: str, app_dsn: str, m: Mondo
) -> None:
    v = visita_ok(m)
    occ2, rid2, _ = m.occorrenza("2031-06-04")
    with come(app_dsn, m.az.id) as c:
        fattibilita(c, m, v)
        c.execute(
            "INSERT INTO planning_review_request (tenant_id, site_id) VALUES (%s, %s)", (m.az.id, m.az.s1)
        )
        c.execute(
            "INSERT INTO operational_conflict (tenant_id, site_id, occurrence_id, cause_code, source_kind, dedup_key) VALUES (%s, %s, %s, 'scadenza_a_rischio', 'scadenza', 'k2')",
            (m.az.id, m.az.s1, occ2),
        )
        run = corsa(c, m, rid2, "TIME_LIMIT_NO_SOLUTION")
        esito(c, m, occ2, run, "TIME_LIMIT_NO_SOLUTION")
        c.commit()
    with come(schema, m.az.id) as c:
        for tabella in TABELLE:
            assert uno(c, f"SELECT count(*) FROM {tabella}") != (0,)  # controllo positivo: tutte con righe
            for sql in (f"DELETE FROM {tabella}", f"TRUNCATE {tabella}"):
                with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState):
                    c.execute(sql)
                c.rollback()
                c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(m.az.id),))
        with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState):  # esito: nemmeno un UPDATE
            c.execute("UPDATE occurrence_review_outcome SET deadline_state = 'scaduta'")
    with come(app_dsn, m.az.id) as c:
        for tabella in TABELLE:
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                c.execute(f"DELETE FROM {tabella}")
            c.rollback()
            c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(m.az.id),))
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("UPDATE occurrence_review_outcome SET deadline_state = 'scaduta'")


# --- visit_feasibility_current ----------------------------------------------------------------------------


def test_fattibilita_una_per_visita_motivi_chiusi_versione_e_istante_dal_database(
    app_dsn: str, m: Mondo
) -> None:
    v = visita_ok(m)
    v2 = visita_ok(m, "2031-06-04")
    with come(app_dsn, m.az.id) as c:
        fid = fattibilita(c, m, v)[0]  # positivo
        c.commit()
        for stato, motivi in (
            ("fattibile", "{fuori_turno}"),
            ("non_fattibile", "{}"),
            ("da_verificare", "{}"),
            ("non_fattibile", "{inventato}"),
            ("non_fattibile", "{fuori_turno,NULL}"),
        ):
            with pytest.raises(psycopg.errors.CheckViolation):
                c.execute("SAVEPOINT a")
                fattibilita(c, m, v2, stato, motivi)
            c.execute("ROLLBACK TO SAVEPOINT a")
        with pytest.raises(psycopg.errors.UniqueViolation):  # una riga per visita
            c.execute("SAVEPOINT a")
            fattibilita(c, m, v)
        c.execute("ROLLBACK TO SAVEPOINT a")
        with pytest.raises(psycopg.errors.ForeignKeyViolation):  # revisione di un'altra visita
            c.execute("SAVEPOINT a")
            c.execute(
                "INSERT INTO visit_feasibility_current (tenant_id, site_id, visit_id, evaluated_schedule_revision_id, evaluation_state, reason_codes, source_kind) VALUES (%s, %s, %s, %s, 'fattibile', '{}', 'conferma')",
                (m.az.id, m.az.s1, v2.visita, v.rev_visita),
            )
        c.execute("ROLLBACK TO SAVEPOINT a")
        prima = uno(c, "SELECT version, evaluated_at FROM visit_feasibility_current WHERE id = %s", fid)
        assert prima[0] == 1
        c.execute(
            "UPDATE visit_feasibility_current SET evaluation_state = 'non_fattibile', reason_codes = '{fuori_turno, in_pausa}', source_kind = 'import_turni' WHERE id = %s",
            (fid,),
        )
        dopo = uno(
            c,
            "SELECT version, evaluated_at, evaluation_state FROM visit_feasibility_current WHERE id = %s",
            fid,
        )
        assert dopo[0] == 2 and dopo[1] > prima[1] and dopo[2] == "non_fattibile"
        with pytest.raises(
            psycopg.errors.InsufficientPrivilege
        ):  # visita e identificativo non si modificano (nemmeno per privilegio)
            c.execute("SAVEPOINT a")
            c.execute("UPDATE visit_feasibility_current SET visit_id = %s WHERE id = %s", (v2.visita, fid))
        c.execute("ROLLBACK TO SAVEPOINT a")
        assert uno(c, "SELECT lifecycle_state, version FROM visit WHERE id = %s", v.visita) == (
            "confermata",
            1,
        )  # la visita non cambia
        c.commit()


# --- operational_conflict ------------------------------------------------------------------------------------


def _conflitto(
    c: psycopg.Connection[Any], m: Mondo, v: Any, chiave: str = "k", causa: str = "fuori_turno"
) -> Any:
    return uno(
        c,
        "INSERT INTO operational_conflict (tenant_id, site_id, visit_id, occurrence_id, operator_id, cause_code, reason_codes, source_kind, dedup_key) "
        "VALUES (%s, %s, %s, %s, %s, %s, '{fuori_turno}', 'import_turni', %s) RETURNING id",
        m.az.id, m.az.s1, v.visita, v.occorrenza, m.ops[0], causa, chiave,
    )[0]  # fmt: skip


def test_conflitto_deduplica_contatore_chiusura_e_riga_chiusa_immutabile(app_dsn: str, m: Mondo) -> None:
    v = visita_ok(m)
    with come(app_dsn, m.az.id) as c:
        cid = _conflitto(c, m, v)
        riga = uno(
            c,
            "SELECT state, occurrences, version, detected_at = last_seen_at FROM operational_conflict WHERE id = %s",
            cid,
        )
        assert riga == ("aperto", 1, 1, True)
        with pytest.raises(psycopg.errors.UniqueViolation):  # un solo conflitto aperto per chiave
            c.execute("SAVEPOINT a")
            _conflitto(c, m, v)
        c.execute("ROLLBACK TO SAVEPOINT a")
        _conflitto(c, m, v, "altra", "in_pausa")  # chiave diversa: passa
        for dopo in (3, 1, 0):  # il contatore cresce solo di 1
            with pytest.raises(psycopg.errors.CheckViolation):
                c.execute("SAVEPOINT a")
                c.execute("UPDATE operational_conflict SET occurrences = %s WHERE id = %s", (dopo, cid))
            c.execute("ROLLBACK TO SAVEPOINT a")
        c.execute(
            "UPDATE operational_conflict SET occurrences = 2, source_kind = 'turno_manuale' WHERE id = %s",
            (cid,),
        )
        assert uno(
            c,
            "SELECT occurrences, version, last_seen_at > detected_at FROM operational_conflict WHERE id = %s",
            cid,
        ) == (2, 2, True)
        for sql in (  # stati e chiusure incoerenti rifiutati dal CHECK
            "UPDATE operational_conflict SET state = 'risolto' WHERE id = %s",
            "UPDATE operational_conflict SET state = 'risolto', resolution_code = 'verifica_amministrativa' WHERE id = %s",
            "UPDATE operational_conflict SET state = 'verificato', resolution_code = 'verifica_amministrativa' WHERE id = %s",
            "UPDATE operational_conflict SET state = 'aperto', resolution_code = 'conferma' WHERE id = %s",
        ):
            with pytest.raises(psycopg.errors.CheckViolation):
                c.execute("SAVEPOINT a")
                c.execute(sql, (cid,))
            c.execute("ROLLBACK TO SAVEPOINT a")
        c.execute(
            "UPDATE operational_conflict SET state = 'risolto', resolution_code = 'rivalutazione' WHERE id = %s",
            (cid,),
        )
        chiuso = uno(
            c,
            "SELECT state, resolved_at IS NOT NULL, occurrences, version FROM operational_conflict WHERE id = %s",
            cid,
        )
        assert chiuso == ("risolto", True, 2, 3)
        c.commit()
        for sql in (
            "UPDATE operational_conflict SET occurrences = 3 WHERE id = %s",
            "UPDATE operational_conflict SET state = 'verificato', resolved_by = %s, resolution_code = 'verifica_amministrativa' WHERE id = %s",
        ):
            with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState):  # riga chiusa immutabile
                c.execute("SAVEPOINT a")
                c.execute(sql, (cid,) if "%s, resolution" not in sql else (m.ua, cid))
            c.execute("ROLLBACK TO SAVEPOINT a")
        nuovo = _conflitto(c, m, v)  # chiuso il primo, la stessa chiave si riapre (nuovo conflitto)
        assert nuovo != cid
        c.execute(
            "UPDATE operational_conflict SET state = 'verificato', resolved_by = %s, resolution_code = 'verifica_amministrativa' WHERE id = %s",
            (m.ua, nuovo),
        )
        assert uno(c, "SELECT state, resolved_by FROM operational_conflict WHERE id = %s", nuovo) == (
            "verificato",
            m.ua,
        )
        c.commit()


def test_verifica_amministrativa_solo_di_un_amministratore_attivo_dell_azienda(
    schema: str, app_dsn: str, m: Mondo
) -> None:
    v = visita_ok(m)
    operatore = inserisci(schema, m.az, "operatore", [m.az.s1])
    sospeso = inserisci(schema, m.az, "amministrativo", [m.az.s1], stato="sospeso")
    direzione = inserisci(schema, m.az, "direzione", [m.az.s1])
    altro = Mondo(schema, app_dsn)  # amministratore di un'altra azienda
    verifica = "UPDATE operational_conflict SET state = 'verificato', resolved_by = %s, resolution_code = 'verifica_amministrativa' WHERE id = %s"
    with come(app_dsn, m.az.id) as c:
        cid = _conflitto(c, m, v)
        for chi, errore in (
            (operatore, psycopg.errors.CheckViolation),  # ruolo non amministrativo
            (sospeso, psycopg.errors.CheckViolation),  # account non attivo
            (uuid.uuid4(), psycopg.errors.CheckViolation),  # account inesistente
            (altro.ua, psycopg.errors.CheckViolation),  # account di un altro tenant
        ):
            with pytest.raises(errore):
                c.execute("SAVEPOINT a")
                c.execute(verifica, (chi, cid))
            c.execute("ROLLBACK TO SAVEPOINT a")
        with pytest.raises(
            psycopg.errors.CheckViolation
        ):  # chiusura di sistema: `risolto` non porta un autore
            c.execute("SAVEPOINT a")
            c.execute(
                "UPDATE operational_conflict SET state = 'risolto', resolved_by = %s, resolution_code = 'rivalutazione' WHERE id = %s",
                (m.ua, cid),
            )
        c.execute("ROLLBACK TO SAVEPOINT a")
        c.execute(verifica, (direzione, cid))  # positivo: direzione attiva
        assert uno(c, "SELECT state, resolved_by FROM operational_conflict WHERE id = %s", cid) == (
            "verificato",
            direzione,
        )
        c2 = _conflitto(c, m, v, "altra")
        c.execute(
            "UPDATE operational_conflict SET state = 'risolto', resolution_code = 'rivalutazione' WHERE id = %s",
            (c2,),
        )  # positivo: sistema, resolved_by NULL
        assert uno(c, "SELECT resolved_by FROM operational_conflict WHERE id = %s", c2) == (None,)
        c.commit()


def test_origine_migrazione_riservata_al_migratore(schema: str, app_dsn: str, m: Mondo) -> None:
    v = visita_ok(m)
    v2 = visita_ok(m, "2031-06-04")
    ins = "INSERT INTO visit_feasibility_current (tenant_id, site_id, visit_id, evaluated_schedule_revision_id, evaluation_state, reason_codes, source_kind) VALUES (%s, %s, %s, %s, 'da_verificare', '{non_valutata}', %s)"
    with come(app_dsn, m.az.id) as c:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):  # INSERT del runtime
            c.execute("SAVEPOINT a")
            c.execute(ins, (m.az.id, m.az.s1, v.visita, v.rev_visita, "migrazione"))
        c.execute("ROLLBACK TO SAVEPOINT a")
        fid = fattibilita(c, m, v)[0]  # positivo: origine vera
        with pytest.raises(psycopg.errors.InsufficientPrivilege):  # UPDATE del runtime
            c.execute("SAVEPOINT a")
            c.execute("UPDATE visit_feasibility_current SET source_kind = 'migrazione' WHERE id = %s", (fid,))
        c.execute("ROLLBACK TO SAVEPOINT a")
        cid = _conflitto(c, m, v)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("SAVEPOINT a")
            c.execute("UPDATE operational_conflict SET source_kind = 'migrazione' WHERE id = %s", (cid,))
        c.execute("ROLLBACK TO SAVEPOINT a")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("SAVEPOINT a")
            c.execute(
                "INSERT INTO operational_conflict (tenant_id, site_id, operator_id, cause_code, source_kind, dedup_key) VALUES (%s, %s, %s, 'fuori_turno', 'migrazione', 'm')",
                (m.az.id, m.az.s1, m.ops[0]),
            )
        c.execute("ROLLBACK TO SAVEPOINT a")
        c.commit()
    with come(schema, m.az.id) as c:  # il migratore (proprietario) puo: e il riempimento di 0049
        c.execute(ins, (m.az.id, m.az.s1, v2.visita, v2.rev_visita, "migrazione"))
        assert uno(c, "SELECT count(*) FROM visit_feasibility_current WHERE source_kind = 'migrazione'") == (
            1,
        )
        c.commit()
    # il downgrade non considera riempimento una riga `migrazione` modificata (version > 1)
    with come(schema, m.az.id) as c:
        c.execute(
            "UPDATE visit_feasibility_current SET reason_codes = '{non_valutata,fuori_turno}' WHERE visit_id = %s",
            (v2.visita,),
        )
        assert uno(c, "SELECT version FROM visit_feasibility_current WHERE visit_id = %s", v2.visita) == (2,)
        c.commit()
    with pytest.raises(Exception, match="downgrade 0049 rifiutato"):
        migrate.run(schema, "downgrade", "0048")
    assert versione(schema) == VERSIONE_TESTA


def test_conflitto_riferimenti_cause_chiuse_e_colonne_immutabili(app_dsn: str, m: Mondo) -> None:
    v = visita_ok(m)
    base = "INSERT INTO operational_conflict (tenant_id, site_id, {c}) VALUES (%s, %s, {p})"
    with come(app_dsn, m.az.id) as c:
        for colonne, valori, errore in (
            (
                "cause_code, source_kind, dedup_key",
                ("fuori_turno", "import_turni", "k"),
                psycopg.errors.CheckViolation,
            ),  # nessun riferimento
            (
                "visit_id, cause_code, source_kind, dedup_key",
                (v.visita, "fuori_turno", "import_turni", "k"),
                psycopg.errors.CheckViolation,
            ),  # visita senza occorrenza
            (
                "operator_id, cause_code, source_kind, dedup_key",
                (m.ops[0], "inventata", "import_turni", "k"),
                psycopg.errors.CheckViolation,
            ),
            (
                "operator_id, cause_code, source_kind, dedup_key",
                (m.ops[0], "non_valutata", "import_turni", "k"),
                psycopg.errors.CheckViolation,
            ),
            (
                "operator_id, cause_code, source_kind, dedup_key",
                (m.ops[0], "fuori_turno", "inventata", "k"),
                psycopg.errors.CheckViolation,
            ),
            (
                "operator_id, cause_code, source_kind, dedup_key",
                (m.ops[0], "fuori_turno", "import_turni", "con spazi"),
                psycopg.errors.CheckViolation,
            ),
            (
                "operator_id, cause_code, source_kind, dedup_key, state",
                (m.ops[0], "fuori_turno", "import_turni", "k", "risolto"),
                psycopg.errors.InsufficientPrivilege,
            ),  # la colonna non e inseribile
        ):
            with pytest.raises(errore):
                c.execute("SAVEPOINT a")
                c.execute(
                    base.format(c=colonne, p=", ".join(["%s"] * len(valori))), (m.az.id, m.az.s1, *valori)
                )
            c.execute("ROLLBACK TO SAVEPOINT a")
        with pytest.raises(psycopg.errors.ForeignKeyViolation):  # visita con l'occorrenza di un'altra visita
            c.execute("SAVEPOINT a")
            c.execute(
                base.format(
                    c="visit_id, occurrence_id, cause_code, source_kind, dedup_key",
                    p="%s, %s, 'fuori_turno', 'import_turni', 'k'",
                ),
                (m.az.id, m.az.s1, v.visita, uuid.uuid4()),
            )
        c.execute("ROLLBACK TO SAVEPOINT a")
        c.execute(
            base.format(
                c="operator_id, cause_code, source_kind, dedup_key",
                p="%s, 'fuori_turno', 'import_turni', 'solo-operatore'",
            ),
            (m.az.id, m.az.s1, m.ops[0]),
        )  # positivo
        c.execute(
            base.format(
                c="vehicle_id, cause_code, source_kind, dedup_key",
                p="%s, 'fermo_dopo_conferma', 'fermo_veicolo', 'solo-veicolo'",
            ),
            (m.az.id, m.az.s1, m.veicolo),
        )
        cid = _conflitto(c, m, v)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):  # la causa non si cambia
            c.execute("SAVEPOINT a")
            c.execute("UPDATE operational_conflict SET cause_code = 'in_pausa' WHERE id = %s", (cid,))
        c.execute("ROLLBACK TO SAVEPOINT a")
        c.commit()
    with (
        come(m.owner, m.az.id) as c,
        pytest.raises(psycopg.errors.CheckViolation),
    ):  # nemmeno il proprietario cambia la chiave
        c.execute("UPDATE operational_conflict SET dedup_key = 'z' WHERE id = %s", (cid,))


def test_fattibilita_valuta_solo_la_revisione_corrente_della_visita(
    schema: str, app_dsn: str, m: Mondo
) -> None:
    v = visita_ok(m)
    with come(app_dsn, m.az.id) as c:
        fid = fattibilita(c, m, v)[0]  # positivo: la revisione corrente
        c.commit()
    with come(
        schema, m.az.id
    ) as c:  # una nuova revisione corrente (la scrive il flusso delle modifiche, qui il proprietario)
        for t in (
            "visit",
            "visit_schedule_revision",
        ):  # solo in questa transazione: niente «visita completa» per la prova
            c.execute(f"ALTER TABLE {t} DISABLE TRIGGER USER")
        c.execute("UPDATE visit_schedule_revision SET state = 'superata' WHERE id = %s", (v.rev_visita,))
        nuova: Any = uno(
            c,
            "INSERT INTO visit_schedule_revision (tenant_id, site_id, visit_id, schedule_revision_id, agreement_revision_id, feasibility_at_commit, supersedes_id) "
            "VALUES (%s, %s, %s, %s, %s, 'fattibile', %s) RETURNING id",
            m.az.id, m.az.s1, v.visita, v.revisione, v.accordo, v.rev_visita,
        )  # fmt: skip
        c.execute("UPDATE visit SET current_schedule_revision_id = %s WHERE id = %s", (nuova[0], v.visita))
        c.execute("SET CONSTRAINTS ALL IMMEDIATE")  # FK differite controllate ora, poi trigger riabilitati
        for t in ("visit", "visit_schedule_revision"):  # riabilitati prima del commit: mai disattivati fuori
            c.execute(f"ALTER TABLE {t} ENABLE TRIGGER USER")
        c.commit()
    with come(app_dsn, m.az.id) as c:
        with pytest.raises(psycopg.errors.CheckViolation):  # UPDATE verso la revisione ormai vecchia
            c.execute("SAVEPOINT a")
            c.execute(
                "UPDATE visit_feasibility_current SET evaluation_state = 'fattibile', reason_codes = '{}', source_kind = 'riesame' WHERE id = %s",
                (fid,),
            )
        c.execute("ROLLBACK TO SAVEPOINT a")
        c.execute(
            "UPDATE visit_feasibility_current SET evaluated_schedule_revision_id = %s, source_kind = 'riesame' WHERE id = %s",
            (nuova[0], fid),
        )  # positivo: allineata alla corrente
        c.commit()


def test_fk_composte_cross_sede_tutte_rifiutate(app_dsn: str, m: Mondo) -> None:
    """Ogni riferimento di una riga della sede B verso un oggetto della sede A (o di un'altra visita) e 23503."""
    v = visita_ok(m)  # visita, occorrenza, revisione e veicolo della sede 1
    v2 = visita_ok(m, "2031-06-04")
    occ, rid, _ = m.occorrenza("2031-06-05")
    sede_b = m.az.s2
    conflitto = "INSERT INTO operational_conflict (tenant_id, site_id, {c}, cause_code, source_kind, dedup_key) VALUES (%s, %s, {p}, 'fuori_turno', 'import_turni', 'x')"
    esito_sql = "INSERT INTO occurrence_review_outcome (tenant_id, site_id, occurrence_id, run_id, result_class, reason_codes, deadline_state) VALUES (%s, %s, %s, %s, 'FEASIBLE', '{}', 'nei_termini')"
    fatt_sql = "INSERT INTO visit_feasibility_current (tenant_id, site_id, visit_id, evaluated_schedule_revision_id, evaluation_state, reason_codes, source_kind) VALUES (%s, %s, %s, %s, 'fattibile', '{}', 'conferma')"
    with come(app_dsn, m.az.id) as c:
        run = corsa(c, m, rid, "FEASIBLE")  # run della sede 1
        casi = (
            ("conflitto: visita di un'altra sede", conflitto.format(c="visit_id, occurrence_id", p="%s, %s"), (m.az.id, sede_b, v.visita, v.occorrenza)),
            ("conflitto: occorrenza di un'altra sede", conflitto.format(c="occurrence_id", p="%s"), (m.az.id, sede_b, v.occorrenza)),
            ("conflitto: veicolo di un'altra sede", conflitto.format(c="vehicle_id", p="%s"), (m.az.id, sede_b, m.veicolo)),
            ("esito: occorrenza e run di un'altra sede", esito_sql, (m.az.id, sede_b, occ, run)),
            ("esito: run che non e della sede", esito_sql, (m.az.id, m.az.s1, occ, uuid.uuid4())),
            ("fattibilita: visita di un'altra sede", fatt_sql, (m.az.id, sede_b, v.visita, v.rev_visita)),
            ("fattibilita: revisione di un'altra visita", fatt_sql, (m.az.id, m.az.s1, v2.visita, v.rev_visita)),
        )  # fmt: skip
        for nome, sql, valori in casi:
            with pytest.raises(psycopg.errors.ForeignKeyViolation), c.transaction():
                c.execute(sql, valori)
            assert nome
        # positivi: gli stessi riferimenti nella sede giusta passano
        c.execute(
            conflitto.format(c="visit_id, occurrence_id", p="%s, %s"),
            (m.az.id, m.az.s1, v.visita, v.occorrenza),
        )
        c.execute(
            conflitto.replace("'x'", "'y'").format(c="vehicle_id", p="%s"), (m.az.id, m.az.s1, m.veicolo)
        )
        esito(c, m, occ, run, "FEASIBLE")
        c.commit()
        assert uno(
            c, "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = 'optimization_run_job_fk'"
        ) == (
            "FOREIGN KEY (tenant_id, source_job_id) REFERENCES tec_job(tenant_id, id)",
        )  # FK composta anche verso il job (DAT-003)


# --- esiti del riesame e stato dell'occorrenza ----------------------------------------------------------------


def test_trigger_di_stato_solo_search_exhausted_rende_non_pianificabile(app_dsn: str, m: Mondo) -> None:
    risultati = {}
    for classe in CLASSI:
        occ, rid, _ = m.occorrenza(f"2031-07-{10 + CLASSI.index(classe)}")
        with come(app_dsn, m.az.id) as c:
            esito(c, m, occ, corsa(c, m, rid, classe), classe)
            c.commit()
        risultati[classe] = stato_occ(app_dsn, m, occ)
    assert risultati == {
        "FEASIBLE": "da_pianificare",
        "TIME_LIMIT_FEASIBLE": "da_pianificare",
        "TIME_LIMIT_NO_SOLUTION": "da_pianificare",  # un timeout non e mai non pianificabile
        "SEARCH_EXHAUSTED_SUBDOMAIN": "non_pianificabile",
        "DATA_UNAVAILABLE": "da_pianificare",
    }


def test_non_pianificabile_torna_da_pianificare_solo_con_slot_e_la_confermata_non_si_tocca(
    app_dsn: str, m: Mondo
) -> None:
    occ, rid, slots = m.occorrenza()
    with come(app_dsn, m.az.id) as c:
        esito(c, m, occ, corsa(c, m, rid, "SEARCH_EXHAUSTED_SUBDOMAIN"), "SEARCH_EXHAUSTED_SUBDOMAIN")
        c.commit()
    assert stato_occ(app_dsn, m, occ) == "non_pianificabile"
    for classe in (
        "TIME_LIMIT_NO_SOLUTION",
        "DATA_UNAVAILABLE",
        "SEARCH_EXHAUSTED_SUBDOMAIN",
    ):  # non lo riportano indietro
        with come(app_dsn, m.az.id) as c:
            esito(c, m, occ, corsa(c, m, rid, classe), classe)
            c.commit()
        assert stato_occ(app_dsn, m, occ) == "non_pianificabile"
    with come(app_dsn, m.az.id) as c:
        esito(c, m, occ, corsa(c, m, rid, "TIME_LIMIT_FEASIBLE"), "TIME_LIMIT_FEASIBLE")
        c.commit()
    assert stato_occ(app_dsn, m, occ) == "da_pianificare"
    with come(
        app_dsn, m.az.id
    ) as c:  # di nuovo non pianificabile, e la conferma di una non pianificabile e ammessa (0047)
        esito(c, m, occ, corsa(c, m, rid, "SEARCH_EXHAUSTED_SUBDOMAIN"), "SEARCH_EXHAUSTED_SUBDOMAIN")
        c.commit()
    m.conferma(occ, slots, rid)
    assert stato_occ(app_dsn, m, occ) == "confermata"
    for classe in ("SEARCH_EXHAUSTED_SUBDOMAIN", "FEASIBLE"):  # mai toccata
        with come(app_dsn, m.az.id) as c:
            esito(c, m, occ, corsa(c, m, rid, classe), classe)
            c.commit()
        assert stato_occ(app_dsn, m, occ) == "confermata"
    with come(app_dsn, m.az.id) as c:  # la visita e la richiesta non sono cambiate
        assert uno(c, "SELECT state FROM service_request WHERE id = %s", rid) == ("pianificata",)


def test_esito_deve_citare_un_riesame_della_stessa_richiesta_e_classe(app_dsn: str, m: Mondo) -> None:
    occ, rid, _ = m.occorrenza()
    occ2, rid2, _ = m.occorrenza("2031-06-05")
    with come(app_dsn, m.az.id) as c:
        for run, classe in (
            (corsa(c, m, rid, "FEASIBLE", "slot_singolo", m.ua), "FEASIBLE"),  # non e un riesame
            (corsa(c, m, rid, "FEASIBLE"), "SEARCH_EXHAUSTED_SUBDOMAIN"),  # classe diversa
            (corsa(c, m, rid2, "FEASIBLE"), "FEASIBLE"),  # richiesta diversa
        ):
            with pytest.raises(psycopg.errors.CheckViolation):
                c.execute("SAVEPOINT a")
                esito(c, m, occ, run, classe)
            c.execute("ROLLBACK TO SAVEPOINT a")
        esito(c, m, occ, corsa(c, m, rid, "FEASIBLE"), "FEASIBLE")  # positivo
        with pytest.raises(psycopg.errors.UniqueViolation):  # un esito per corsa e occorrenza
            c.execute("SAVEPOINT a")
            esito(c, m, occ2, corsa(c, m, rid2, "FEASIBLE"), "FEASIBLE")
            esito(
                c,
                m,
                occ2,
                uno(c, "SELECT run_id FROM occurrence_review_outcome WHERE occurrence_id = %s", occ2)[0],
                "FEASIBLE",
            )
        c.execute("ROLLBACK TO SAVEPOINT a")
        c.commit()
    with (
        come(app_dsn, m.az.id) as c,
        pytest.raises(psycopg.errors.InsufficientPrivilege),
    ):  # il runtime non scrive lo stato
        c.execute("UPDATE occurrence SET planning_state = 'non_pianificabile' WHERE id = %s", (occ,))


def test_riesame_senza_account_solo_per_il_riesame(app_dsn: str, m: Mondo) -> None:
    _, rid, _ = m.occorrenza()
    with come(app_dsn, m.az.id) as c:
        assert corsa(c, m, rid, "FEASIBLE") is not None  # riesame, nessun account
        assert corsa(c, m, rid, "FEASIBLE", "slot_serie", m.ua) is not None
        for tipo in ("slot_singolo", "slot_serie"):
            with pytest.raises(psycopg.errors.CheckViolation):
                c.execute("SAVEPOINT a")
                corsa(c, m, rid, "FEASIBLE", tipo, None)
            c.execute("ROLLBACK TO SAVEPOINT a")
        with pytest.raises(psycopg.errors.CheckViolation):
            c.execute("SAVEPOINT a")
            corsa(c, m, rid, "FEASIBLE", "altro", m.ua)
        c.execute("ROLLBACK TO SAVEPOINT a")
        with pytest.raises(psycopg.errors.CheckViolation):  # mai OPTIMAL
            c.execute("SAVEPOINT a")
            corsa(c, m, rid, "OPTIMAL")
        c.execute("ROLLBACK TO SAVEPOINT a")
        c.commit()


def test_riesame_cita_un_job_tracciato_dello_stesso_tipo_azienda_e_sede(
    schema: str, app_dsn: str, m: Mondo
) -> None:
    _, rid, _ = m.occorrenza()
    m2 = Mondo(schema, app_dsn)  # altra azienda
    with come(app_dsn, m2.az.id) as c2:
        job_altrui = nuovo_job(c2, m2)
        c2.commit()
    with come(app_dsn, m.az.id) as c:
        for stato in ("in_coda", "in_esecuzione"):  # positivi
            assert corsa(c, m, rid, "FEASIBLE", job=nuovo_job(c, m, stato=stato)) is not None
        for job, errore in (
            (None, psycopg.errors.CheckViolation),  # riesame senza job: nessun autore tracciato
            (nuovo_job(c, m, tipo="pianificazione.altro"), psycopg.errors.CheckViolation),  # altro tipo
            (nuovo_job(c, m, stato="completato"), psycopg.errors.CheckViolation),  # job non piu attivo
            (nuovo_job(c, m, stato="fallito"), psycopg.errors.CheckViolation),
            (nuovo_job(c, m, sede=m.az.s2), psycopg.errors.CheckViolation),  # job di un'altra sede
            (
                job_altrui,
                psycopg.errors.CheckViolation,
            ),  # job di un altro tenant: la RLS lo nasconde, il trigger rifiuta
            (uuid.uuid4(), psycopg.errors.CheckViolation),  # job inesistente
        ):
            with pytest.raises(errore):
                c.execute("SAVEPOINT a")
                corsa(c, m, rid, "FEASIBLE", job=job)
            c.execute("ROLLBACK TO SAVEPOINT a")
        with pytest.raises(psycopg.errors.CheckViolation):  # un run con account non cita un job
            c.execute("SAVEPOINT a")
            corsa(c, m, rid, "FEASIBLE", "slot_singolo", m.ua, job=nuovo_job(c, m))
        c.execute("ROLLBACK TO SAVEPOINT a")
        assert corsa(c, m, rid, "FEASIBLE", "slot_singolo", m.ua, job=None) is not None  # positivo
        c.commit()


# --- planning_review_request --------------------------------------------------------------------------------


def test_richiesta_di_riesame_una_per_sede_contatore_a_piu_uno(app_dsn: str, m: Mondo) -> None:
    with come(app_dsn, m.az.id) as c:
        c.execute(
            "INSERT INTO planning_review_request (tenant_id, site_id, last_reasons) VALUES (%s, %s, '{turno_cambiato}')",
            (m.az.id, m.az.s1),
        )
        c.commit()
        assert uno(c, "SELECT revision, reviewed_revision, last_run_at FROM planning_review_request") == (
            1,
            0,
            None,
        )
        with pytest.raises(psycopg.errors.UniqueViolation):
            c.execute("SAVEPOINT a")
            c.execute(
                "INSERT INTO planning_review_request (tenant_id, site_id) VALUES (%s, %s)", (m.az.id, m.az.s1)
            )
        c.execute("ROLLBACK TO SAVEPOINT a")
        c.execute(
            "INSERT INTO planning_review_request (tenant_id, site_id) VALUES (%s, %s)", (m.az.id, m.az.s2)
        )  # altra sede
        for sql, errore in (
            (
                "UPDATE planning_review_request SET revision = 3 WHERE site_id = %s",
                psycopg.errors.CheckViolation,
            ),
            (
                "UPDATE planning_review_request SET revision = 0 WHERE site_id = %s",
                psycopg.errors.CheckViolation,
            ),
            (
                "UPDATE planning_review_request SET reviewed_revision = 2 WHERE site_id = %s",
                psycopg.errors.CheckViolation,
            ),  # oltre la revisione
            (
                "UPDATE planning_review_request SET revision = 2, reviewed_revision = 1 WHERE site_id = %s",
                psycopg.errors.CheckViolation,
            ),  # due scritture distinte
            (
                "UPDATE planning_review_request SET last_reasons = '{inventato}' WHERE site_id = %s",
                psycopg.errors.CheckViolation,
            ),
        ):
            with pytest.raises(errore):
                c.execute("SAVEPOINT a")
                c.execute(sql, (m.az.s1,))
            c.execute("ROLLBACK TO SAVEPOINT a")
        c.execute(
            "UPDATE planning_review_request SET revision = 2, last_reasons = '{fermo_dopo_conferma}' WHERE site_id = %s",
            (m.az.s1,),
        )
        c.execute(
            "UPDATE planning_review_request SET reviewed_revision = 2, last_run_at = clock_timestamp() WHERE site_id = %s",
            (m.az.s1,),
        )
        assert uno(
            c,
            "SELECT revision, reviewed_revision, last_run_at IS NOT NULL FROM planning_review_request WHERE site_id = %s",
            m.az.s1,
        ) == (2, 2, True)
        with pytest.raises(psycopg.errors.CheckViolation):  # mai indietro
            c.execute("SAVEPOINT a")
            c.execute(
                "UPDATE planning_review_request SET reviewed_revision = 1 WHERE site_id = %s", (m.az.s1,)
            )
        c.execute("ROLLBACK TO SAVEPOINT a")
        with pytest.raises(psycopg.errors.CheckViolation):
            c.execute("SAVEPOINT a")
            c.execute(
                "UPDATE planning_review_request SET last_run_at = '2000-01-01' WHERE site_id = %s", (m.az.s1,)
            )
        c.execute("ROLLBACK TO SAVEPOINT a")
        with pytest.raises(psycopg.errors.CheckViolation):  # mai nel futuro
            c.execute("SAVEPOINT a")
            c.execute(
                "UPDATE planning_review_request SET last_run_at = clock_timestamp() + interval '1 hour' WHERE site_id = %s",
                (m.az.s2,),
            )
        c.execute("ROLLBACK TO SAVEPOINT a")
        c.commit()


# --- upgrade su dati esistenti, downgrade, su-giu-su --------------------------------------------------------


def test_visite_esistenti_nascono_da_verificare_non_valutata(schema: str, app_dsn: str, m: Mondo) -> None:
    migrate.run(schema, "downgrade", "0048")
    assert versione(schema) == "0048"
    v = visita_ok(m)  # dati come in 0048: nessuna fattibilita
    migrate.run(schema, "upgrade", "head")
    assert versione(schema) == VERSIONE_TESTA
    with come(app_dsn, m.az.id) as c:
        assert uno(c, "SELECT evaluation_state, reason_codes, source_kind, evaluated_schedule_revision_id, version FROM visit_feasibility_current WHERE visit_id = %s", v.visita) == (
            "da_verificare", ["non_valutata"], "migrazione", v.rev_visita, 1,
        )  # fmt: skip
        assert uno(c, "SELECT count(*) FROM visit_feasibility_current") == (1,)
        assert uno(c, "SELECT version, lifecycle_state FROM visit WHERE id = %s", v.visita) == (
            1,
            "confermata",
        )  # visita intatta


def test_downgrade_fail_closed_il_riempimento_non_blocca_e_su_giu_su(
    schema: str, app_dsn: str, m: Mondo
) -> None:
    v = visita_ok(m)
    with come(app_dsn, m.az.id) as c:
        cid = _conflitto(c, m, v)
        c.commit()
    with pytest.raises(Exception, match="downgrade 0049 rifiutato"):  # un conflitto blocca
        migrate.run(schema, "downgrade", "0048")
    assert versione(schema) == VERSIONE_TESTA
    with come(app_dsn, m.az.id) as c:
        assert uno(c, "SELECT id FROM operational_conflict") == (cid,)  # nulla e cambiato
    _pulisci(schema)
    # un riesame senza account blocca; una fattibilita non della migrazione blocca
    m2 = Mondo(schema, app_dsn)
    _, rid, _ = m2.occorrenza()
    with come(app_dsn, m2.az.id) as c:
        corsa(c, m2, rid, "FEASIBLE")
        c.commit()
    with pytest.raises(Exception, match="downgrade 0049 rifiutato"):
        migrate.run(schema, "downgrade", "0048")
    _pulisci(schema)
    m3 = Mondo(schema, app_dsn)
    v3 = visita_ok(m3)
    with come(app_dsn, m3.az.id) as c:
        fattibilita(c, m3, v3)
        c.commit()
    with pytest.raises(Exception, match="downgrade 0049 rifiutato"):
        migrate.run(schema, "downgrade", "0048")
    _pulisci(schema)
    # solo il riempimento della migrazione (derivabile): il downgrade passa e il nuovo upgrade lo ricostruisce
    m4 = Mondo(schema, app_dsn)
    migrate.run(schema, "downgrade", "0048")
    v4 = visita_ok(m4)
    migrate.run(schema, "upgrade", "head")
    migrate.run(schema, "downgrade", "0048")
    assert versione(schema) == "0048"
    with psycopg.connect(schema) as c:
        for tabella in TABELLE:
            assert uno(c, "SELECT to_regclass(%s)", tabella) == (None,)
        for funzione in (
            "operational_conflict_invarianti",
            "visit_feasibility_current_invarianti",
            "visit_feasibility_current_revisione",
            "optimization_run_riesame_job",
            "planning_review_request_invarianti",
            "occurrence_review_outcome_porta_stato",
        ):
            assert uno(c, "SELECT 1 FROM pg_proc WHERE proname = %s", funzione) is None
        assert (
            uno(c, "SELECT 1 FROM pg_proc WHERE proname = 'pianificazione_sola_aggiunta'") is not None
        )  # di 0047, intatta
        definizione = uno(
            c,
            "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = 'optimization_run_run_kind_check'",
        )[0]
        assert "riesame" not in definizione
        assert uno(
            c,
            "SELECT is_nullable FROM information_schema.columns WHERE table_name = 'optimization_run' AND column_name = 'created_by'",
        ) == ("NO",)
        assert uno(c, "SELECT 1 FROM pg_constraint WHERE conname = 'optimization_run_creatore'") is None
        assert (
            uno(
                c,
                "SELECT 1 FROM pg_constraint WHERE conname IN ('optimization_run_job', 'tec_job_tenant_id_id_key')",
            )
            is None
        )
        assert (
            uno(
                c,
                "SELECT 1 FROM information_schema.columns WHERE table_name = 'optimization_run' AND column_name = 'source_job_id'",
            )
            is None
        )
    migrate.run(schema, "upgrade", "head")
    assert versione(schema) == VERSIONE_TESTA
    with come(app_dsn, m4.az.id) as c:
        assert uno(
            c, "SELECT evaluation_state FROM visit_feasibility_current WHERE visit_id = %s", v4.visita
        ) == ("da_verificare",)
    m5 = Mondo(schema, app_dsn)  # dopo il nuovo upgrade tutto funziona ancora
    visita_ok(m5)
