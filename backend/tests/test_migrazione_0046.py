"""Migrazione 0046: richieste, righe, ricorrenze, occorrenze, ricevute idempotenti ed eventi (W-REQ-003 e
collegati; DAT-003, DAT-009, DAT-019; DEC-91, DEC-92, DEC-93).

Ruoli reali non proprietari e senza BYPASSRLS. Provati: nomi senza termini vietati (TV-CFG-006, `vietati()`), RLS
FORCE con policy unica USING e WITH CHECK (cross-tenant negativo col ruolo applicativo, contesto assente = nessuna
riga), FK composte, privilegi per colonna senza DELETE (nulla a manutenzione, conservazione e piattaforma),
stato a senso unico e versione dal trigger, registri di sola aggiunta anche per il proprietario, regole della
riga, della ricorrenza (una e una sola tra fine e conteggio, tetti 366 giorni e 200 occorrenze) e dell'occorrenza
(chiave stabile UNIQUE, solo per richieste da_pianificare), ricevuta idempotente con FK differita, elenco chiuso
dello storico esteso, downgrade fail closed con righe e pulito senza, nuovo upgrade. Dati sintetici. Ogni prova
negativa ha il suo controllo positivo."""
# ruff: noqa: E501, S608 (righe lunghe di SQL e commenti; SQL con soli letterali costanti del test)

from __future__ import annotations

import uuid
from collections.abc import Iterator
from typing import Any

import psycopg
import pytest

from hcm_backend import migrate
from tests.account_ambiente import Azienda, azienda_nuova, inserisci
from tests.cataloghi_ambiente import inserisci_voce, svuota_cataloghi_di_prova
from tests.pazienti_ambiente import inserisci_paziente, svuota_pazienti_di_prova
from tests.richieste_ambiente import inserisci_prestazione, svuota_richieste_di_prova
from tests.test_prodotto_unico import vietati
from tests.versione_testa import VERSIONE_TESTA

pytestmark = pytest.mark.db
TABELLE = (
    "service_request", "request_line", "request_line_extra", "recurrence_rule", "recurrence_revision",
    "occurrence", "occurrence_role_slot", "occurrence_equipment_requirement", "request_command_receipt",
    "request_event",
)  # fmt: skip
SOLA_AGGIUNTA = (
    "request_line", "request_line_extra", "recurrence_revision", "occurrence_role_slot",
    "occurrence_equipment_requirement", "request_command_receipt", "request_event",
)  # fmt: skip
ALTRI_RUOLI = ("hcm_maintenance", "hcm_retention", "hcm_platform")


@pytest.fixture(scope="module")
def schema(owner_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "upgrade", "head")
    yield owner_dsn
    _pulisci_tutto(owner_dsn)
    migrate.run(owner_dsn, "downgrade", "base")


def _pulisci_tutto(dsn: str) -> None:
    svuota_richieste_di_prova(dsn)
    svuota_pazienti_di_prova(dsn)
    svuota_cataloghi_di_prova(dsn)


@pytest.fixture(autouse=True)
def _pulito(schema: str) -> Iterator[None]:
    yield
    _pulisci_tutto(schema)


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


class Mondo:
    def __init__(self, dsn: str, app: str) -> None:
        self.az: Azienda = azienda_nuova(dsn)
        self.ua = inserisci(dsn, self.az, "amministrativo", [self.az.s1, self.az.s2])
        self.app = app
        self.paz = inserisci_paziente(app, self.az.id, self.az.s1, self.ua)
        self.qual = inserisci_voce(dsn, self.az.id, "qualification", "Q1")
        self.tipo = inserisci_voce(dsn, self.az.id, "equipment_type", "E1")
        self.svc, self.rev = inserisci_prestazione(
            dsn, self.az.id, self.ua, "P1", ruoli=((self.qual, 1),), durata=1800
        )

    def richiesta(self, c: psycopg.Connection[Any], stato: str = "bozza", **campi: Any) -> uuid.UUID:
        valori: dict[str, Any] = {"priority": "ordinaria"}
        valori.update(campi)
        colonne = ", ".join(valori)
        segnaposto = ", ".join(["%s"] * len(valori))
        r: Any = c.execute(
            f"INSERT INTO service_request (tenant_id, site_id, patient_id, created_by, {colonne}) "
            f"VALUES (%s, %s, %s, %s, {segnaposto}) RETURNING id",
            (self.az.id, self.az.s1, self.paz, self.ua, *valori.values()),
        ).fetchone()
        if stato != "bozza":
            c.execute("UPDATE service_request SET state = %s WHERE id = %s", (stato, r[0]))
        return uuid.UUID(str(r[0]))

    def riga(self, c: psycopg.Connection[Any], rid: uuid.UUID, n: int = 1, **campi: Any) -> uuid.UUID:
        v: dict[str, Any] = {
            "kind": "singola", "requested_date": "2030-06-03", "authorized_duration_s": 1800,
            "window_start_min": 480, "window_end_min": 720, "window_mode": "inizio",
        }  # fmt: skip
        v.update(campi)
        colonne = ", ".join(v)
        segnaposto = ", ".join(["%s"] * len(v))
        r: Any = c.execute(
            f"INSERT INTO request_line (tenant_id, request_id, line_no, service_id, service_revision_id, {colonne}) "
            f"VALUES (%s, %s, %s, %s, %s, {segnaposto}) RETURNING id",
            (self.az.id, rid, n, self.svc, self.rev, *v.values()),
        ).fetchone()
        return uuid.UUID(str(r[0]))

    def occorrenza(
        self, c: psycopg.Connection[Any], rid: uuid.UUID, riga: uuid.UUID, chiave: str = "s:2030-06-03"
    ) -> uuid.UUID:
        r: Any = c.execute(
            "INSERT INTO occurrence (tenant_id, site_id, request_id, request_line_id, occurrence_key, intended_date, window_start, window_end) "
            "VALUES (%s, %s, %s, %s, %s, '2030-06-03', '2030-06-03T06:00Z', '2030-06-03T10:00Z') RETURNING id",
            (self.az.id, self.az.s1, rid, riga, chiave),
        ).fetchone()
        return uuid.UUID(str(r[0]))


@pytest.fixture
def m(schema: str, app_dsn: str) -> Mondo:
    return Mondo(schema, app_dsn)


def test_schema_nomi_ammessi_rls_force_privilegi_minimi_e_fk_composte(schema: str) -> None:
    assert versione(schema) == VERSIONE_TESTA
    with psycopg.connect(schema) as c:
        nomi = [t for t in TABELLE]
        nomi += [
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
        assert len(nomi) > 100  # controllo positivo: il filtro guarda tutto
        assert (
            vietati(nomi) == []
        )  # TV-CFG-006: niente plan, piano, module, feature, flag, enabled, latitude...
        assert vietati(["plan_revision", "enabled", "latitude"]) == ["enabled", "latitude", "plan_revision"]
        colonne_richiesta = {
            r[0]
            for r in c.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_name = 'service_request'"
            )
        }
        assert colonne_richiesta == {
            "id",
            "tenant_id",
            "site_id",
            "patient_id",
            "priority",
            "intake_at",
            "deadline",
            "state",
            "version",
            "created_by",
            "created_at",
            "updated_at",
        }
        for tabella in TABELLE:
            assert c.execute(
                "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = %s", (tabella,)
            ).fetchone() == (True, True)
            assert c.execute(
                "SELECT polcmd, pg_get_expr(polqual, polrelid) IS NOT NULL, pg_get_expr(polwithcheck, polrelid) IS NOT NULL FROM pg_policy WHERE polrelid = %s::regclass",
                (tabella,),
            ).fetchall() == [("*", True, True)]
            for ruolo in ALTRI_RUOLI:
                if c.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (ruolo,)).fetchone():
                    assert (
                        c.execute(
                            "SELECT privilege_type FROM information_schema.role_table_grants WHERE grantee = %s AND table_name = %s",
                            (ruolo, tabella),
                        ).fetchall()
                        == []
                    )
            assert {
                r[0]
                for r in c.execute(
                    "SELECT privilege_type FROM information_schema.role_table_grants WHERE grantee = 'hcm_runtime' AND table_name = %s",
                    (tabella,),
                )
            } == {"SELECT"}
        per_colonna: dict[str, dict[str, set[str]]] = {}
        for tabella, priv, col in c.execute(
            "SELECT table_name, privilege_type, column_name FROM information_schema.column_privileges WHERE grantee = 'hcm_runtime' AND table_name = ANY(%s) AND privilege_type IN ('INSERT', 'UPDATE')",
            (list(TABELLE),),
        ):
            per_colonna.setdefault(tabella, {}).setdefault(priv, set()).add(col)
        assert per_colonna["service_request"]["UPDATE"] == {"priority", "deadline", "state"}
        assert per_colonna["recurrence_rule"]["UPDATE"] == {"current_revision_id"}
        assert {t for t, v in per_colonna.items() if "UPDATE" in v} == {"service_request", "recurrence_rule"}
        assert {"intake_at", "version", "created_at", "updated_at"}.isdisjoint(
            per_colonna["service_request"]["INSERT"]
        )
        assert "created_xact" not in per_colonna["recurrence_revision"]["INSERT"]
        for riga in c.execute(
            "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint WHERE contype = 'f' AND conrelid = ANY(%s::regclass[]) AND conname NOT LIKE '%%tenant_id_fkey'",
            (list(TABELLE),),
        ):
            assert riga[1].startswith("FOREIGN KEY (tenant_id,"), riga
        # nessuna FK verso le occupazioni: l'urgenza (e ogni richiesta) non puo toccarle (DEC-92)
        assert c.execute(
            "SELECT count(*) FROM pg_constraint WHERE contype = 'f' AND conrelid = ANY(%s::regclass[]) AND confrelid::regclass::text IN ('operator_commitment', 'vehicle_commitment')",
            (list(TABELLE),),
        ).fetchone() == (0,)


def test_isolamento_fra_aziende_con_il_ruolo_applicativo(schema: str, app_dsn: str, m: Mondo) -> None:
    b = Mondo(schema, app_dsn)
    with come(app_dsn, m.az.id) as c:
        rid = m.richiesta(c)
        c.commit()
    with come(app_dsn, b.az.id) as c:
        rb = b.richiesta(c)
        c.commit()
    with come(app_dsn, m.az.id) as c:  # positivo: vede solo la propria
        assert c.execute("SELECT id FROM service_request").fetchall() == [(rid,)]
    with come(app_dsn, None) as c:  # contesto assente: fail closed
        assert c.execute("SELECT count(*) FROM service_request").fetchone() == (0,)
    with come(app_dsn, b.az.id) as c:
        assert c.execute("SELECT count(*) FROM service_request WHERE id = %s", (rid,)).fetchone() == (0,)
        assert c.execute("SELECT id FROM service_request").fetchall() == [(rb,)]
    with come(app_dsn, m.az.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):  # WITH CHECK
        c.execute(
            "INSERT INTO service_request (tenant_id, site_id, patient_id, priority, created_by) VALUES (%s, %s, %s, 'ordinaria', %s)",
            (b.az.id, b.az.s1, b.paz, b.ua),
        )
    for sede, paz, autore in (
        (b.az.s1, m.paz, m.ua),
        (m.az.s1, b.paz, m.ua),
        (m.az.s1, m.paz, b.ua),
    ):  # FK composte
        with come(app_dsn, m.az.id) as c, pytest.raises(psycopg.errors.ForeignKeyViolation):
            c.execute(
                "INSERT INTO service_request (tenant_id, site_id, patient_id, priority, created_by) VALUES (%s, %s, %s, 'ordinaria', %s)",
                (m.az.id, sede, paz, autore),
            )
    with come(app_dsn, m.az.id) as c:  # positivo: gli stessi riferimenti dell'azienda riescono
        m.richiesta(c)
        c.commit()
    # prestazione di un'altra azienda nella riga: impossibile anche col contesto giusto
    with come(app_dsn, m.az.id) as c, pytest.raises(psycopg.errors.ForeignKeyViolation):
        r = m.richiesta(c)
        c.execute(
            "INSERT INTO request_line (tenant_id, request_id, line_no, kind, requested_date, service_id, service_revision_id, authorized_duration_s, window_start_min, window_end_min, window_mode) "
            "VALUES (%s, %s, 1, 'singola', '2030-06-03', %s, %s, 600, 480, 720, 'inizio')",
            (m.az.id, r, b.svc, b.rev),
        )


def test_richiesta_stato_a_senso_unico_versione_dal_trigger_e_campi_immutabili(
    schema: str, app_dsn: str, m: Mondo
) -> None:
    with come(app_dsn, m.az.id) as c:
        with pytest.raises(psycopg.errors.CheckViolation):  # nasce in bozza
            c.execute(
                "INSERT INTO service_request (tenant_id, site_id, patient_id, priority, state, created_by) VALUES (%s, %s, %s, 'ordinaria', 'da_pianificare', %s)",
                (m.az.id, m.az.s1, m.paz, m.ua),
            )
        c.rollback()
        c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(m.az.id),))
        with pytest.raises(psycopg.errors.InsufficientPrivilege):  # la ricezione la fissa il database
            c.execute(
                "INSERT INTO service_request (tenant_id, site_id, patient_id, priority, created_by, intake_at) VALUES (%s, %s, %s, 'ordinaria', %s, now())",
                (m.az.id, m.az.s1, m.paz, m.ua),
            )
        c.rollback()
        c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(m.az.id),))
        rid = m.richiesta(c)
        assert c.execute("SELECT version FROM service_request WHERE id = %s", (rid,)).fetchone() == (1,)
        c.execute("UPDATE service_request SET priority = 'urgente' WHERE id = %s", (rid,))
        assert c.execute(
            "SELECT version, priority FROM service_request WHERE id = %s", (rid,)
        ).fetchone() == (2, "urgente")
        c.execute("UPDATE service_request SET state = 'da_pianificare' WHERE id = %s", (rid,))
        assert c.execute("SELECT state, version FROM service_request WHERE id = %s", (rid,)).fetchone() == (
            "da_pianificare",
            3,
        )
        c.commit()
        for sql in (
            "UPDATE service_request SET state = 'bozza' WHERE id = %s",  # mai indietro
            "UPDATE service_request SET state = 'annullata' WHERE id = %s",
            "UPDATE service_request SET priority = 'critica' WHERE id = %s",
            "UPDATE service_request SET deadline = '2000-01-01T00:00Z' WHERE id = %s",  # prima della ricezione
        ):
            with pytest.raises(psycopg.errors.IntegrityError):
                c.execute(sql, (rid,))
            c.rollback()
            c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(m.az.id),))
        for colonna in ("site_id", "patient_id", "tenant_id", "created_by", "intake_at", "id", "version"):
            with pytest.raises(
                psycopg.errors.InsufficientPrivilege
            ):  # nessun privilegio sulle colonne immutabili
                c.execute(f"UPDATE service_request SET {colonna} = {colonna} WHERE id = %s", (rid,))
            c.rollback()
            c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(m.az.id),))
        with pytest.raises(psycopg.errors.InsufficientPrivilege):  # nessun DELETE
            c.execute("DELETE FROM service_request WHERE id = %s", (rid,))
    # il proprietario non cancella ne tronca comunque (trigger), e non sposta la sede
    with come(schema, m.az.id) as c:
        with pytest.raises(psycopg.errors.Error, match="nessuna cancellazione"):
            c.execute("DELETE FROM service_request WHERE id = %s", (rid,))
        c.rollback()
        c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(m.az.id),))
        with pytest.raises(psycopg.errors.CheckViolation):
            c.execute("UPDATE service_request SET site_id = %s WHERE id = %s", (m.az.s2, rid))
    with come(schema, None) as c, pytest.raises(psycopg.errors.Error, match="nessuna cancellazione"):
        c.execute("TRUNCATE service_request CASCADE")


def test_registri_di_sola_aggiunta_anche_per_il_proprietario(schema: str, app_dsn: str, m: Mondo) -> None:
    with come(app_dsn, m.az.id) as c:
        rid = m.richiesta(c)
        riga = m.riga(c, rid)
        c.execute(
            "INSERT INTO request_event (tenant_id, request_id, site_id, action, actor_account_id) VALUES (%s, %s, %s, 'creata', %s)",
            (m.az.id, rid, m.az.s1, m.ua),
        )
        c.execute(
            "INSERT INTO request_line_extra (tenant_id, request_line_id, extra_kind, qualification_id, count) VALUES (%s, %s, 'posto', %s, 2)",
            (m.az.id, riga, m.qual),
        )
        c.commit()
    with come(schema, m.az.id) as c:
        for tabella in ("request_line", "request_event", "request_line_extra"):
            for sql in (f"UPDATE {tabella} SET id = id", f"DELETE FROM {tabella}"):
                with pytest.raises(psycopg.errors.Error, match="sola aggiunta"):
                    c.execute(sql)
                c.rollback()
                c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(m.az.id),))
    with come(schema, None) as c:
        for tabella in SOLA_AGGIUNTA:
            with pytest.raises(psycopg.errors.Error, match="sola aggiunta"):
                c.execute(f"TRUNCATE {tabella} CASCADE")
            c.rollback()
    with come(app_dsn, m.az.id) as c:  # il ruolo applicativo: nessun UPDATE ne DELETE (privilegi)
        for tabella in SOLA_AGGIUNTA:
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                c.execute(f"UPDATE {tabella} SET tenant_id = tenant_id")
            c.rollback()
            c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(m.az.id),))
        assert c.execute("SELECT count(*) FROM request_event").fetchone() == (
            1,
        )  # controllo positivo: la riga c'e
    with (
        come(app_dsn, m.az.id) as c,
        pytest.raises(psycopg.errors.CheckViolation),
    ):  # azione fuori dall'elenco chiuso
        c.execute(
            "INSERT INTO request_event (tenant_id, request_id, site_id, action, actor_account_id) VALUES (%s, %s, %s, 'confermata', %s)",
            (m.az.id, rid, m.az.s1, m.ua),
        )


def test_riga_finestra_durata_data_coerente_e_solo_su_richiesta_in_bozza(app_dsn: str, m: Mondo) -> None:
    casi: list[dict[str, Any]] = [
        {"window_start_min": 485},  # fuori griglia
        {"window_end_min": 725},
        {"window_start_min": 720, "window_end_min": 480},  # fine prima dell'inizio
        {"window_start_min": 480, "window_end_min": 480},
        {"window_end_min": 1455},  # oltre la giornata
        {"window_start_min": -15},
        {"authorized_duration_s": 0},
        {"authorized_duration_s": 86401},
        {"kind": "singola", "requested_date": None},  # la singola vuole una data
        {"kind": "ricorrente", "requested_date": "2030-06-03"},  # la ricorrente no
        {"window_mode": "tutto"},
        {
            "window_mode": "servizio",
            "authorized_duration_s": 1800,
            "window_start_min": 480,
            "window_end_min": 495,
        },  # 15 min < 30
    ]
    for caso in casi:
        with come(app_dsn, m.az.id) as c, pytest.raises(psycopg.errors.IntegrityError):
            m.riga(c, m.richiesta(c), **caso)
    with come(
        app_dsn, m.az.id
    ) as c:  # positivi ai limiti: griglia, 24:00, 86400 s, servizio che ci sta giusto
        r = m.richiesta(c)
        m.riga(c, r, 1, window_start_min=1425, window_end_min=1440)
        m.riga(
            c,
            r,
            2,
            authorized_duration_s=86400,
            window_start_min=0,
            window_end_min=1440,
            window_mode="servizio",
        )
        m.riga(
            c,
            r,
            3,
            authorized_duration_s=1800,
            window_start_min=480,
            window_end_min=510,
            window_mode="servizio",
        )
        m.riga(c, r, 4, kind="ricorrente", requested_date=None)
        c.commit()
    with come(app_dsn, m.az.id) as c:  # numero di riga unico per richiesta
        with pytest.raises(psycopg.errors.UniqueViolation):
            m.riga(c, r, 1)
    with (
        come(app_dsn, m.az.id) as c,
        pytest.raises(psycopg.errors.CheckViolation),
    ):  # richiesta non piu in bozza
        r2 = m.richiesta(c, stato="da_pianificare")
        m.riga(c, r2)


def test_ricorrenza_una_e_una_sola_tra_fine_e_conteggio_tetti_e_revisione_corrente(
    app_dsn: str, m: Mondo
) -> None:
    def revisione(c: psycopg.Connection[Any], regola: uuid.UUID, n: int = 1, **campi: Any) -> uuid.UUID:
        v: dict[str, Any] = {
            "weekdays": [1, 3],
            "start_date": "2030-06-03",
            "end_date": "2030-06-30",
            "occurrence_count": None,
        }
        v.update(campi)
        r: Any = c.execute(
            "INSERT INTO recurrence_revision (tenant_id, rule_id, revision_no, weekdays, start_date, end_date, occurrence_count) VALUES (%s, %s, %s, %s::smallint[], %s, %s, %s) RETURNING id",
            (m.az.id, regola, n, v["weekdays"], v["start_date"], v["end_date"], v["occurrence_count"]),
        ).fetchone()
        return uuid.UUID(str(r[0]))

    with come(app_dsn, m.az.id) as c:
        rid = m.richiesta(c)
        singola = m.riga(c, rid, 1)
        ricorrente = m.riga(c, rid, 2, kind="ricorrente", requested_date=None)
        with pytest.raises(psycopg.errors.CheckViolation):  # la regola e solo di una riga ricorrente
            c.execute(
                "INSERT INTO recurrence_rule (tenant_id, request_line_id) VALUES (%s, %s)", (m.az.id, singola)
            )
        c.rollback()
    with come(app_dsn, m.az.id) as c:
        rid = m.richiesta(c)
        ricorrente = m.riga(c, rid, 1, kind="ricorrente", requested_date=None)
        regola: Any = c.execute(
            "INSERT INTO recurrence_rule (tenant_id, request_line_id) VALUES (%s, %s) RETURNING id",
            (m.az.id, ricorrente),
        ).fetchone()[0]  # type: ignore[index]
        c.commit()
        with pytest.raises(psycopg.errors.UniqueViolation):  # al piu una regola per riga
            c.execute(
                "INSERT INTO recurrence_rule (tenant_id, request_line_id) VALUES (%s, %s)",
                (m.az.id, ricorrente),
            )
        c.rollback()
        c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(m.az.id),))
        cattivi: list[dict[str, Any]] = [
            {"end_date": None, "occurrence_count": None},  # ne fine ne conteggio
            {"end_date": "2030-06-30", "occurrence_count": 3},  # entrambi
            {"end_date": "2030-06-02"},  # fine prima dell'inizio
            {"end_date": "2031-06-04"},  # 366 giorni dopo l'inizio = 367 giorni di arco
            {"end_date": None, "occurrence_count": 0},
            {"end_date": None, "occurrence_count": 201},
            {"weekdays": []},
            {"weekdays": [0]},
            {"weekdays": [8]},
            {"weekdays": [1, 1]},
        ]
        for caso in cattivi:
            with pytest.raises(psycopg.errors.IntegrityError):
                revisione(c, regola, **caso)
            c.rollback()
            c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(m.az.id),))
        with pytest.raises(psycopg.errors.CheckViolation):  # le revisioni seguono senza buchi
            revisione(c, regola, 2)
        c.rollback()
        c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(m.az.id),))
        # positivi ai limiti: 366 giorni esatti, 200 occorrenze, tutti i giorni
        v1 = revisione(c, regola, 1, weekdays=[1, 2, 3, 4, 5, 6, 7], end_date="2031-06-03")
        c.execute(
            "UPDATE recurrence_rule SET current_revision_id = %s WHERE id = %s", (v1, regola)
        )  # stessa transazione: ok
        assert c.execute("SELECT version FROM recurrence_rule WHERE id = %s", (regola,)).fetchone() == (2,)
        c.commit()
        with pytest.raises(
            psycopg.errors.CheckViolation
        ):  # una revisione di una transazione precedente non diventa corrente
            c.execute("UPDATE recurrence_rule SET current_revision_id = %s WHERE id = %s", (v1, regola))
            c.execute("UPDATE recurrence_rule SET current_revision_id = NULL WHERE id = %s", (regola,))
            c.execute("UPDATE recurrence_rule SET current_revision_id = %s WHERE id = %s", (v1, regola))
    with come(app_dsn, m.az.id) as c:
        rid = m.richiesta(c)
        r2 = m.riga(c, rid, 1, kind="ricorrente", requested_date=None)
        regola2: Any = c.execute(
            "INSERT INTO recurrence_rule (tenant_id, request_line_id) VALUES (%s, %s) RETURNING id",
            (m.az.id, r2),
        ).fetchone()[0]  # type: ignore[index]
        v200 = revisione(c, regola2, 1, end_date=None, occurrence_count=200)
        with pytest.raises(psycopg.errors.IntegrityError):  # la revisione corrente e della stessa regola
            c.execute("UPDATE recurrence_rule SET current_revision_id = %s WHERE id = %s", (v1, regola2))
        c.rollback()
        assert v200 is not None


def test_occorrenza_chiave_stabile_unique_solo_per_richieste_da_pianificare_e_posti(
    schema: str, app_dsn: str, m: Mondo
) -> None:
    with come(app_dsn, m.az.id) as c:
        rid = m.richiesta(c)
        riga = m.riga(c, rid)
        with pytest.raises(psycopg.errors.CheckViolation):  # la bozza non ha occorrenze
            m.occorrenza(c, rid, riga)
    with come(app_dsn, m.az.id) as c:
        rid = m.richiesta(c)
        riga = m.riga(c, rid)
        c.execute("UPDATE service_request SET state = 'da_pianificare' WHERE id = %s", (rid,))
        occ = m.occorrenza(c, rid, riga)
        c.commit()
        with pytest.raises(psycopg.errors.UniqueViolation):  # chiave stabile: nessun duplicato
            m.occorrenza(c, rid, riga)
        c.rollback()
        c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(m.az.id),))
        m.occorrenza(c, rid, riga, "s:2030-06-04")  # positivo: un'altra chiave passa
        for chiave in ("x:2030-06-03", "s:3/6/2030", "r:2030-06-03", "s:2030-06-03 "):
            with pytest.raises(psycopg.errors.CheckViolation):
                m.occorrenza(c, rid, riga, chiave)
            c.rollback()
            c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(m.az.id),))
        with pytest.raises(psycopg.errors.CheckViolation):  # finestra invertita
            c.execute(
                "INSERT INTO occurrence (tenant_id, site_id, request_id, request_line_id, occurrence_key, intended_date, window_start, window_end) VALUES (%s, %s, %s, %s, 's:2030-07-01', '2030-07-01', '2030-07-01T10:00Z', '2030-07-01T06:00Z')",
                (m.az.id, m.az.s1, rid, riga),
            )
        c.rollback()
        c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(m.az.id),))
        with pytest.raises(psycopg.errors.ForeignKeyViolation):  # sede diversa da quella della richiesta
            c.execute(
                "INSERT INTO occurrence (tenant_id, site_id, request_id, request_line_id, occurrence_key, intended_date, window_start, window_end) VALUES (%s, %s, %s, %s, 's:2030-07-02', '2030-07-02', '2030-07-02T06:00Z', '2030-07-02T10:00Z')",
                (m.az.id, m.az.s2, rid, riga),
            )
        c.rollback()
        c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(m.az.id),))
        # posti e dotazioni
        s1: Any = c.execute(
            "INSERT INTO occurrence_role_slot (tenant_id, occurrence_id, slot_no, qualification_id, origin) VALUES (%s, %s, 1, %s, 'catalogo') RETURNING id",
            (m.az.id, occ, m.qual),
        ).fetchone()[0]  # type: ignore[index]
        c.execute(
            "INSERT INTO occurrence_equipment_requirement (tenant_id, occurrence_id, equipment_type_id, role_slot_id, origin) VALUES (%s, %s, %s, %s, 'aggiuntivo')",
            (m.az.id, occ, m.tipo, s1),
        )
        c.execute(
            "INSERT INTO occurrence_equipment_requirement (tenant_id, occurrence_id, equipment_type_id, role_slot_id, origin) VALUES (%s, %s, %s, NULL, 'catalogo')",
            (m.az.id, occ, m.tipo),
        )
        c.commit()
        for sql, args, errore in (
            (
                "INSERT INTO occurrence_role_slot (tenant_id, occurrence_id, slot_no, qualification_id, origin) VALUES (%s, %s, 1, %s, 'catalogo')",
                (m.az.id, occ, m.qual),
                psycopg.errors.UniqueViolation,
            ),
            (
                "INSERT INTO occurrence_role_slot (tenant_id, occurrence_id, slot_no, qualification_id, origin) VALUES (%s, %s, 2, %s, 'extra')",
                (m.az.id, occ, m.qual),
                psycopg.errors.CheckViolation,
            ),
            (
                "INSERT INTO occurrence_equipment_requirement (tenant_id, occurrence_id, equipment_type_id, role_slot_id, origin) VALUES (%s, %s, %s, NULL, 'catalogo')",
                (m.az.id, occ, m.tipo),
                psycopg.errors.UniqueViolation,
            ),
        ):
            with pytest.raises(errore):
                c.execute(sql, args)
            c.rollback()
            c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(m.az.id),))
        # un posto di un'altra occorrenza non si lega a questa (FK composta con l'occorrenza)
        altra = m.occorrenza(c, rid, riga, "s:2030-07-03")
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            c.execute(
                "INSERT INTO occurrence_equipment_requirement (tenant_id, occurrence_id, equipment_type_id, role_slot_id, origin) VALUES (%s, %s, %s, %s, 'aggiuntivo')",
                (m.az.id, altra, m.tipo, s1),
            )
        c.rollback()
        c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(m.az.id),))
        with pytest.raises(
            psycopg.errors.InsufficientPrivilege
        ):  # l'occorrenza non si modifica (nessuna conferma qui)
            c.execute("UPDATE occurrence SET planning_state = 'da_pianificare' WHERE id = %s", (occ,))
        c.rollback()
        c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(m.az.id),))
    with come(schema, m.az.id) as c:  # il proprietario: solo `da_pianificare` fino alla conferma
        with pytest.raises(psycopg.errors.CheckViolation):
            c.execute(
                "INSERT INTO occurrence (tenant_id, site_id, request_id, request_line_id, occurrence_key, intended_date, window_start, window_end, planning_state) VALUES (%s, %s, %s, %s, 's:2030-07-04', '2030-07-04', '2030-07-04T06:00Z', '2030-07-04T10:00Z', 'confermata')",
                (m.az.id, m.az.s1, rid, riga),
            )


def test_ricevuta_idempotente_chiave_unica_fk_differita_e_forma_dell_impronta(
    schema: str, app_dsn: str, m: Mondo
) -> None:
    k = uuid.uuid4()
    h = "a" * 64
    with come(app_dsn, m.az.id) as c:
        rid = m.richiesta(c)
        c.execute(
            "INSERT INTO request_command_receipt (tenant_id, account_id, operation, idempotency_key, body_hash, site_id, request_id) VALUES (%s, %s, 'richiesta_crea', %s, %s, %s, %s)",
            (m.az.id, m.ua, k, h, m.az.s1, rid),
        )
        c.commit()
        with pytest.raises(psycopg.errors.UniqueViolation):  # stessa azienda, account, operazione e chiave
            c.execute(
                "INSERT INTO request_command_receipt (tenant_id, account_id, operation, idempotency_key, body_hash, site_id, request_id) VALUES (%s, %s, 'richiesta_crea', %s, %s, %s, %s)",
                (m.az.id, m.ua, k, "b" * 64, m.az.s1, rid),
            )
        c.rollback()
        c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(m.az.id),))
        altro = inserisci(schema, m.az, "amministrativo", [m.az.s1])
        c.execute(  # positivo: un altro account puo usare la stessa chiave
            "INSERT INTO request_command_receipt (tenant_id, account_id, operation, idempotency_key, body_hash, site_id, request_id) VALUES (%s, %s, 'richiesta_crea', %s, %s, %s, %s)",
            (m.az.id, altro, k, h, m.az.s1, rid),
        )
        c.commit()
        for cattivo in ("A" * 64, "a" * 63, "g" * 64, ""):
            with pytest.raises(psycopg.errors.CheckViolation):
                c.execute(
                    "INSERT INTO request_command_receipt (tenant_id, account_id, operation, idempotency_key, body_hash, site_id, request_id) VALUES (%s, %s, 'richiesta_crea', %s, %s, %s, %s)",
                    (m.az.id, m.ua, uuid.uuid4(), cattivo, m.az.s1, rid),
                )
            c.rollback()
            c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(m.az.id),))
        with pytest.raises(psycopg.errors.CheckViolation):  # operazione fuori dall'elenco chiuso
            c.execute(
                "INSERT INTO request_command_receipt (tenant_id, account_id, operation, idempotency_key, body_hash, site_id, request_id) VALUES (%s, %s, 'conferma', %s, %s, %s, %s)",
                (m.az.id, m.ua, uuid.uuid4(), h, m.az.s1, rid),
            )
        c.rollback()
    # la FK verso la richiesta e DIFFERITA: la ricevuta puo precedere la richiesta, ma non restare orfana
    with come(app_dsn, m.az.id) as c:
        c.execute(
            "INSERT INTO request_command_receipt (tenant_id, account_id, operation, idempotency_key, body_hash, site_id, request_id) VALUES (%s, %s, 'richiesta_crea', %s, %s, %s, %s)",
            (m.az.id, m.ua, uuid.uuid4(), h, m.az.s1, uuid.uuid4()),
        )
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            c.commit()
    with come(app_dsn, m.az.id) as c:  # positivo: prima la ricevuta, poi la richiesta con l'id annunciato
        nuovo = uuid.uuid4()
        c.execute(
            "INSERT INTO request_command_receipt (tenant_id, account_id, operation, idempotency_key, body_hash, site_id, request_id) VALUES (%s, %s, 'richiesta_crea', %s, %s, %s, %s)",
            (m.az.id, m.ua, uuid.uuid4(), h, m.az.s1, nuovo),
        )
        c.execute(
            "INSERT INTO service_request (id, tenant_id, site_id, patient_id, priority, created_by) VALUES (%s, %s, %s, %s, 'ordinaria', %s)",
            (nuovo, m.az.id, m.az.s1, m.paz, m.ua),
        )
        c.commit()
    with (
        come(app_dsn, m.az.id) as c,
        pytest.raises(psycopg.errors.ForeignKeyViolation),
    ):  # la sede della ricevuta e quella della richiesta
        rid = m.richiesta(c)
        c.execute(
            "INSERT INTO request_command_receipt (tenant_id, account_id, operation, idempotency_key, body_hash, site_id, request_id) VALUES (%s, %s, 'richiesta_crea', %s, %s, %s, %s)",
            (m.az.id, m.ua, uuid.uuid4(), h, m.az.s2, rid),
        )
        c.commit()


def test_storico_operativo_ammette_richiesta_e_resta_un_elenco_chiuso(app_dsn: str, m: Mondo) -> None:
    sql = (
        "INSERT INTO operational_history_event (tenant_id, site_id, aggregate_type, aggregate_id, event_type, before_after_minimal, actor_account_id, correlation_id) "
        "VALUES (%s, %s, %s, %s, 'richiesta.creata', '{}', %s, 'corr-0046-test')"
    )
    with come(app_dsn, m.az.id) as c:
        c.execute(sql, (m.az.id, m.az.s1, "richiesta", uuid.uuid4(), m.ua))
        c.commit()
    with come(app_dsn, m.az.id) as c, pytest.raises(psycopg.errors.CheckViolation):
        c.execute(sql, (m.az.id, m.az.s1, "ordine", uuid.uuid4(), m.ua))


def test_downgrade_fail_closed_con_righe_pulito_senza_e_nuovo_upgrade(
    schema: str, app_dsn: str, m: Mondo
) -> None:
    with come(app_dsn, m.az.id) as c:
        rid = m.richiesta(c)
        c.commit()
    with pytest.raises(Exception, match="downgrade 0046 rifiutato"):
        migrate.run(schema, "downgrade", "0045")
    assert versione(schema) == VERSIONE_TESTA
    with come(app_dsn, m.az.id) as c:  # nulla e cambiato
        assert c.execute("SELECT count(*) FROM service_request WHERE id = %s", (rid,)).fetchone() == (1,)
    # anche il solo storico `richiesta` (senza richieste) blocca il rollback
    svuota_richieste_di_prova(schema)
    with come(app_dsn, m.az.id) as c:
        c.execute(
            "INSERT INTO operational_history_event (tenant_id, site_id, aggregate_type, aggregate_id, event_type, before_after_minimal, actor_account_id, correlation_id) VALUES (%s, %s, 'richiesta', %s, 'richiesta.creata', '{}', %s, 'corr-0046-test')",
            (m.az.id, m.az.s1, uuid.uuid4(), m.ua),
        )
        c.commit()
    with pytest.raises(Exception, match="downgrade 0046 rifiutato"):
        migrate.run(schema, "downgrade", "0045")
    svuota_richieste_di_prova(schema)
    migrate.run(schema, "downgrade", "0045")
    assert versione(schema) == "0045"
    with psycopg.connect(schema) as c:
        for tabella in TABELLE:
            assert c.execute("SELECT to_regclass(%s)", (tabella,)).fetchone() == (None,)
        for funzione in (
            "service_request_invarianti", "request_line_ammessa", "request_line_extra_ammessa",
            "request_line_in_bozza", "recurrence_rule_invarianti", "recurrence_revision_valida", "occurrence_invarianti", "request_sola_aggiunta",
            "request_senza_cancellazione",
        ):  # fmt: skip
            assert c.execute("SELECT 1 FROM pg_proc WHERE proname = %s", (funzione,)).fetchone() is None
        definizione = c.execute(
            "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = 'operational_history_event_aggregate_type_check'"
        ).fetchone()
        assert (
            definizione is not None and "'richiesta'" not in definizione[0] and "'paziente'" in definizione[0]
        )  # elenco ripristinato
    migrate.run(schema, "upgrade", "head")
    assert versione(schema) == VERSIONE_TESTA


def test_policy_espressione_esatta_su_tenant_id_con_using_e_with_check_uguali(schema: str) -> None:
    """Non basta che la policy esista: l'espressione e `tenant_id = contesto` (fail closed: contesto assente = NULL)."""
    atteso = "(tenant_id = (NULLIF(current_setting('hcm.tenant_id'::text, true), ''::text))::uuid)"
    with psycopg.connect(schema) as c:
        for tabella in TABELLE:
            usando, con_check = c.execute(
                "SELECT pg_get_expr(polqual, polrelid), pg_get_expr(polwithcheck, polrelid) FROM pg_policy WHERE polrelid = %s::regclass",
                (tabella,),
            ).fetchone()  # type: ignore[misc]
            assert usando == atteso and con_check == atteso, (tabella, usando, con_check)


def test_slot_no_entro_100(app_dsn: str, m: Mondo) -> None:
    with come(app_dsn, m.az.id) as c:
        rid = m.richiesta(c)
        riga = m.riga(c, rid)
        c.execute("UPDATE service_request SET state = 'da_pianificare' WHERE id = %s", (rid,))
        occ = m.occorrenza(c, rid, riga)
        sql = "INSERT INTO occurrence_role_slot (tenant_id, occurrence_id, slot_no, qualification_id, origin) VALUES (%s, %s, %s, %s, 'catalogo')"
        c.execute(sql, (m.az.id, occ, 100, m.qual))  # positivo: il limite esatto
        for n in (101, 0, -1):
            with pytest.raises(psycopg.errors.CheckViolation):
                c.execute(sql, (m.az.id, occ, n, m.qual))
            c.rollback()
            c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(m.az.id),))


def test_extra_regole_e_revisioni_solo_su_richiesta_in_bozza(app_dsn: str, m: Mondo) -> None:
    def extra(c: psycopg.Connection[Any], riga: uuid.UUID) -> None:
        c.execute(
            "INSERT INTO request_line_extra (tenant_id, request_line_id, extra_kind, qualification_id, count) VALUES (%s, %s, 'posto', %s, 2)",
            (m.az.id, riga, m.qual),
        )

    def regola(c: psycopg.Connection[Any], riga: uuid.UUID) -> uuid.UUID:
        r: Any = c.execute(
            "INSERT INTO recurrence_rule (tenant_id, request_line_id) VALUES (%s, %s) RETURNING id",
            (m.az.id, riga),
        ).fetchone()
        return uuid.UUID(str(r[0]))

    def revisione(c: psycopg.Connection[Any], reg: uuid.UUID) -> uuid.UUID:
        r: Any = c.execute(
            "INSERT INTO recurrence_revision (tenant_id, rule_id, revision_no, weekdays, start_date, occurrence_count) VALUES (%s, %s, 1, '{1}'::smallint[], '2030-06-03', 3) RETURNING id",
            (m.az.id, reg),
        ).fetchone()
        return uuid.UUID(str(r[0]))

    def ricarica(c: psycopg.Connection[Any]) -> None:
        c.rollback()
        c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(m.az.id),))

    # positivo: in bozza tutto passa, anche la revisione corrente
    with come(app_dsn, m.az.id) as c:
        rid = m.richiesta(c)
        r1 = m.riga(c, rid, 1)
        extra(c, r1)
        r2 = m.riga(c, rid, 2, kind="ricorrente", requested_date=None)
        reg = regola(c, r2)
        rev = revisione(c, reg)
        c.execute("UPDATE recurrence_rule SET current_revision_id = %s WHERE id = %s", (rev, reg))
        c.commit()
    # negativo: richiesta preparata in bozza, poi portata a da_pianificare
    with come(app_dsn, m.az.id) as c:
        rid = m.richiesta(c)
        r1 = m.riga(c, rid, 1)
        r2 = m.riga(c, rid, 2, kind="ricorrente", requested_date=None)
        r3 = m.riga(c, rid, 3, kind="ricorrente", requested_date=None)
        reg2 = regola(c, r3)
        c.commit()
        c.execute("UPDATE service_request SET state = 'da_pianificare' WHERE id = %s", (rid,))
        c.commit()
        with pytest.raises(psycopg.errors.CheckViolation, match="in bozza"):
            extra(c, r1)
        ricarica(c)
        with pytest.raises(psycopg.errors.CheckViolation, match="in bozza"):
            regola(c, r2)
        ricarica(c)
        with pytest.raises(psycopg.errors.CheckViolation, match="in bozza"):
            revisione(c, reg2)
    # la revisione corrente non cambia dopo il passaggio (stessa transazione della revisione: il solo controllo
    # di bozza la ferma, non quello sulla transazione di creazione)
    with come(app_dsn, m.az.id) as c:
        rid = m.richiesta(c)
        r2 = m.riga(c, rid, 1, kind="ricorrente", requested_date=None)
        reg = regola(c, r2)
        rev = revisione(c, reg)
        c.execute("UPDATE service_request SET state = 'da_pianificare' WHERE id = %s", (rid,))
        with pytest.raises(psycopg.errors.CheckViolation, match="solo per una richiesta in bozza"):
            c.execute("UPDATE recurrence_rule SET current_revision_id = %s WHERE id = %s", (rev, reg))


def test_inserire_una_riga_trattiene_la_richiesta_in_bozza_for_share(app_dsn: str, m: Mondo) -> None:
    with come(app_dsn, m.az.id) as c:
        rid = m.richiesta(c)
        c.commit()
    with come(app_dsn, m.az.id) as a, come(app_dsn, m.az.id) as b:
        m.riga(a, rid)  # transazione aperta: il trigger ha preso FOR SHARE sulla richiesta
        b.execute("SET lock_timeout = '500ms'")
        with pytest.raises(psycopg.errors.LockNotAvailable):  # il passaggio di stato aspetta, non scavalca
            b.execute("UPDATE service_request SET state = 'da_pianificare' WHERE id = %s", (rid,))
        b.rollback()
        a.commit()
        b.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(m.az.id),))
        b.execute("UPDATE service_request SET state = 'da_pianificare' WHERE id = %s", (rid,))  # poi passa
        b.commit()
