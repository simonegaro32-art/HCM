"""Migrazione 0044: pazienti, accesso per sede, domicilio versionato ed eventi (W-REQ-001, W-REQ-007, W-HUB-029;
REQ-REQ-001, REQ-REQ-007, REQ-HUB-029; DAT-003, DAT-009, DAT-019; DEC-89, DEC-90).

Ruoli reali. Provati: forma dello schema (nessun codice fiscale, data di nascita, email, stato attivo/inattivo),
RLS FORCE con policy unica USING e WITH CHECK (cross-tenant negativo col ruolo applicativo, contesto assente =
nessuna riga), FK composte (nessun legame fra aziende), versione dal trigger, un solo accesso attivo per paziente
e sede e sola revoca, un solo domicilio corrente e nessuna riscrittura dello storico, coordinate coerenti con la
qualita, note al piu 500 caratteri, registro eventi di sola aggiunta con soli codici, privilegi minimi (nessun
DELETE, nulla a manutenzione, conservazione e piattaforma), elenchi chiusi estesi con `paziente`, downgrade fail
closed con righe e pulito senza, nuovo upgrade. Dati sintetici. Ogni prova negativa ha il suo controllo
positivo."""
# ruff: noqa: E501, S608 (righe lunghe di SQL e commenti; SQL con soli letterali costanti del test)

from __future__ import annotations

import uuid
from collections.abc import Iterator
from typing import Any

import psycopg
import pytest

from hcm_backend import migrate
from tests.account_ambiente import Azienda, azienda_nuova, inserisci
from tests.pazienti_ambiente import inserisci_paziente, svuota_pazienti_di_prova
from tests.versione_testa import VERSIONE_TESTA

pytestmark = pytest.mark.db
TABELLE = ("patient", "patient_site_access", "patient_address", "patient_event")
ALTRI_RUOLI = ("hcm_maintenance", "hcm_retention", "hcm_platform")
COLONNE_PAZIENTE = {
    "id",
    "tenant_id",
    "first_name",
    "last_name",
    "phone",
    "version",
    "created_by",
    "created_at",
    "updated_at",
}
VIETATE = {
    "fiscal_code",
    "tax_code",
    "birth_date",
    "date_of_birth",
    "email",
    "status",
    "active",
    "is_active",
    "archived",
    "deleted",
}


@pytest.fixture(scope="module")
def schema(owner_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "upgrade", "head")
    yield owner_dsn
    svuota_pazienti_di_prova(owner_dsn)
    migrate.run(owner_dsn, "downgrade", "base")


@pytest.fixture(autouse=True)
def _pulito(schema: str) -> Iterator[None]:
    yield
    svuota_pazienti_di_prova(schema)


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


def _base(dsn: str) -> tuple[Azienda, uuid.UUID]:
    az = azienda_nuova(dsn)
    return az, inserisci(dsn, az, "amministrativo", [az.s1, az.s2])


def _indirizzo(
    c: psycopg.Connection[Any], az: Azienda, paz: uuid.UUID, attore: uuid.UUID, **campi: Any
) -> uuid.UUID:
    valori: dict[str, Any] = {"street": "Via Prova", "civic": "1", "city": "Cittanova"}
    valori.update(campi)
    colonne = ", ".join(valori)
    segnaposto = ", ".join(["%s"] * len(valori))
    riga: Any = c.execute(
        f"INSERT INTO patient_address (tenant_id, patient_id, created_by, {colonne}) VALUES (%s, %s, %s, {segnaposto}) RETURNING id",
        (az.id, paz, attore, *valori.values()),
    ).fetchone()
    return uuid.UUID(str(riga[0]))


def test_schema_senza_dati_vietati_rls_force_e_privilegi_minimi(schema: str) -> None:
    assert versione(schema) == VERSIONE_TESTA
    with psycopg.connect(schema) as c:
        colonne = {
            r[0]
            for r in c.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_name = 'patient'"
            )
        }
        assert colonne == COLONNE_PAZIENTE  # controllo positivo: lo schema e esattamente quello atteso
        tutte = {
            r[0].lower()
            for t in TABELLE
            for r in c.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_name = %s", (t,)
            )
        }
        assert tutte.isdisjoint(VIETATE)  # REQ-HUB-029 e DEC-90: niente stato, codice fiscale, nascita, email
        for tabella in TABELLE:
            assert c.execute(
                "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = %s", (tabella,)
            ).fetchone() == (True, True)
            politiche = c.execute(
                "SELECT polcmd, pg_get_expr(polqual, polrelid) IS NOT NULL, pg_get_expr(polwithcheck, polrelid) IS NOT NULL "
                "FROM pg_policy WHERE polrelid = %s::regclass",
                (tabella,),
            ).fetchall()
            assert politiche == [("*", True, True)]
            for ruolo in ALTRI_RUOLI:
                if c.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (ruolo,)).fetchone():
                    assert (
                        c.execute(
                            "SELECT privilege_type FROM information_schema.role_table_grants WHERE grantee = %s AND table_name = %s",
                            (ruolo, tabella),
                        ).fetchall()
                        == []
                    )
            tabellari = {
                r[0]
                for r in c.execute(
                    "SELECT privilege_type FROM information_schema.role_table_grants WHERE grantee = 'hcm_runtime' AND table_name = %s",
                    (tabella,),
                )
            }
            assert tabellari == {"SELECT"}  # nessun DELETE, nessun TRUNCATE
        per_colonna: dict[str, dict[str, set[str]]] = {}
        for tabella, priv, col in c.execute(
            "SELECT table_name, privilege_type, column_name FROM information_schema.column_privileges "
            "WHERE grantee = 'hcm_runtime' AND table_name = ANY(%s) AND privilege_type IN ('INSERT', 'UPDATE')",
            (list(TABELLE),),
        ):
            per_colonna.setdefault(tabella, {}).setdefault(priv, set()).add(col)
        assert per_colonna["patient"]["UPDATE"] == {"first_name", "last_name", "phone"}
        assert per_colonna["patient_address"]["UPDATE"] == {"superseded_at"}
        assert per_colonna["patient_site_access"]["UPDATE"] == {"revoked_at", "revoked_by"}
        assert "UPDATE" not in per_colonna["patient_event"]
        assert (
            "version" not in per_colonna["patient"]["INSERT"]
            and "version" not in per_colonna["patient"]["UPDATE"]
        )
        assert "effective_from" not in per_colonna["patient_address"]["INSERT"]
        # FK composte: ogni FK verso una tabella tenant-scoped include tenant_id
        for riga in c.execute(
            "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint "
            "WHERE contype = 'f' AND conrelid = ANY(%s::regclass[]) AND conname NOT LIKE '%%tenant_id_fkey'",
            (list(TABELLE),),
        ):
            assert riga[1].startswith("FOREIGN KEY (tenant_id,"), riga


def test_isolamento_fra_aziende_con_il_ruolo_applicativo(schema: str, app_dsn: str) -> None:
    a, ua = _base(schema)
    b, ub = _base(schema)
    pa = inserisci_paziente(app_dsn, a.id, a.s1, ua)
    inserisci_paziente(app_dsn, b.id, b.s1, ub, "Bruno", "Altrove")
    with come(app_dsn, a.id) as c:  # positivo: vede solo il proprio
        assert c.execute("SELECT id FROM patient").fetchall() == [(pa,)]
        assert c.execute("SELECT count(*) FROM patient_site_access").fetchone() == (1,)
    with come(app_dsn, None) as c:  # contesto assente: fail closed
        assert c.execute("SELECT count(*) FROM patient").fetchone() == (0,)
    with come(app_dsn, b.id) as c:
        assert c.execute("SELECT count(*) FROM patient WHERE id = %s", (pa,)).fetchone() == (0,)
    with come(app_dsn, a.id) as c:  # WITH CHECK: nessun inserimento a nome di un'altra azienda
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute(
                "INSERT INTO patient (tenant_id, first_name, last_name, phone, created_by) VALUES (%s, 'X', 'Y', '055 111', %s)",
                (b.id, ub),
            )
    with come(
        app_dsn, a.id
    ) as c:  # FK composte: ne un autore, ne una sede, ne un paziente di un'altra azienda
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            c.execute(
                "INSERT INTO patient (tenant_id, first_name, last_name, phone, created_by) VALUES (%s, 'X', 'Y', '055 111', %s)",
                (a.id, ub),
            )
    with come(app_dsn, a.id) as c:
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            c.execute(
                "INSERT INTO patient_site_access (tenant_id, patient_id, site_id, access_basis, granted_by) VALUES (%s, %s, %s, 'creazione', %s)",
                (a.id, pa, b.s1, ua),
            )
    with come(app_dsn, a.id) as c:  # positivo: la stessa operazione con una sede della propria azienda riesce
        c.execute(
            "INSERT INTO patient_site_access (tenant_id, patient_id, site_id, access_basis, granted_by) VALUES (%s, %s, %s, 'richiesta', %s)",
            (a.id, pa, a.s2, ua),
        )
        c.commit()


def test_anagrafica_valida_versione_dal_trigger_e_campi_immutabili(schema: str, app_dsn: str) -> None:
    az, ua = _base(schema)
    paz = inserisci_paziente(app_dsn, az.id, az.s1, ua)
    ruolo = [("first_name", ""), ("last_name", " x"), ("phone", "abc"), ("phone", "1")]
    for colonna, valore in ruolo:  # nome o telefono non validi
        with come(app_dsn, az.id) as c, pytest.raises(psycopg.errors.CheckViolation):
            c.execute(f"UPDATE patient SET {colonna} = %s WHERE id = %s", (valore, paz))
    with come(app_dsn, az.id) as c:  # positivo: valori validi, versione incrementata dal trigger
        assert c.execute("SELECT version FROM patient WHERE id = %s", (paz,)).fetchone() == (1,)
        c.execute("UPDATE patient SET first_name = 'Bea', phone = '+39 055 111222' WHERE id = %s", (paz,))
        assert c.execute("SELECT version FROM patient WHERE id = %s", (paz,)).fetchone() == (2,)
        c.commit()
    with (
        come(app_dsn, az.id) as c,
        pytest.raises(psycopg.errors.InsufficientPrivilege),
    ):  # la versione non si scrive
        c.execute("UPDATE patient SET version = 99 WHERE id = %s", (paz,))
    with come(app_dsn, az.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):  # nessun DELETE
        c.execute("DELETE FROM patient WHERE id = %s", (paz,))
    with (
        come(schema, az.id) as c,
        pytest.raises(psycopg.errors.CheckViolation),
    ):  # nemmeno il proprietario cambia l'autore
        c.execute("UPDATE patient SET created_by = %s WHERE id = %s", (uuid.uuid4(), paz))


def test_un_solo_accesso_attivo_per_paziente_e_sede_e_sola_revoca(schema: str, app_dsn: str) -> None:
    az, ua = _base(schema)
    paz = inserisci_paziente(app_dsn, az.id, az.s1, ua)
    ins = "INSERT INTO patient_site_access (tenant_id, patient_id, site_id, access_basis, granted_by) VALUES (%s, %s, %s, %s, %s)"
    with (
        come(app_dsn, az.id) as c,
        pytest.raises(psycopg.errors.UniqueViolation),
    ):  # secondo accesso attivo nella stessa sede
        c.execute(ins, (az.id, paz, az.s1, "richiesta", ua))
    with come(app_dsn, az.id) as c, pytest.raises(psycopg.errors.CheckViolation):  # base fuori dall'elenco
        c.execute(ins, (az.id, paz, az.s2, "tutto_il_tenant", ua))
    with come(app_dsn, az.id) as c:  # positivo: altra sede, basi ammesse
        c.execute(ins, (az.id, paz, az.s2, "trasferimento", ua))
        c.commit()
    with (
        come(app_dsn, az.id) as c,
        pytest.raises(psycopg.errors.InsufficientPrivilege),
    ):  # il runtime non ha il privilegio di cambiare la sede
        c.execute("UPDATE patient_site_access SET site_id = %s WHERE patient_id = %s", (az.s2, paz))
    with (
        come(schema, az.id) as c,
        pytest.raises(psycopg.errors.CheckViolation),
    ):  # nemmeno il proprietario: il trigger ammette solo la revoca
        c.execute(
            "UPDATE patient_site_access SET revoked_by = %s, site_id = %s WHERE patient_id = %s AND site_id = %s",
            (ua, az.s2, paz, az.s1),
        )
    with come(app_dsn, az.id) as c:  # positivo: la revoca fissa l'istante nel database
        c.execute(
            "UPDATE patient_site_access SET revoked_by = %s WHERE patient_id = %s AND site_id = %s",
            (ua, paz, az.s1),
        )
        assert c.execute(
            "SELECT revoked_at IS NOT NULL FROM patient_site_access WHERE patient_id = %s AND site_id = %s",
            (paz, az.s1),
        ).fetchone() == (True,)
        c.commit()
    with come(app_dsn, az.id) as c, pytest.raises(psycopg.errors.CheckViolation):  # una volta sola
        c.execute(
            "UPDATE patient_site_access SET revoked_by = %s WHERE patient_id = %s AND site_id = %s",
            (ua, paz, az.s1),
        )
    with come(app_dsn, az.id) as c:  # positivo: dopo la revoca la sede puo riavere un accesso attivo
        c.execute(ins, (az.id, paz, az.s1, "richiesta", ua))
        c.commit()


def test_domicilio_versionato_un_solo_corrente_e_storico_mai_riscritto(schema: str, app_dsn: str) -> None:
    az, ua = _base(schema)
    paz = inserisci_paziente(app_dsn, az.id, az.s1, ua)
    with come(app_dsn, az.id) as c:
        primo = _indirizzo(c, az, paz, ua, postal_code="99901")
        c.commit()
    with come(app_dsn, az.id) as c, pytest.raises(psycopg.errors.UniqueViolation):  # due correnti
        _indirizzo(c, az, paz, ua, street="Via Altra")
    with (
        come(app_dsn, az.id) as c,
        pytest.raises(psycopg.errors.InsufficientPrivilege),
    ):  # il runtime non riscrive
        c.execute("UPDATE patient_address SET street = 'Via Riscritta' WHERE id = %s", (primo,))
    with come(schema, az.id) as c, pytest.raises(psycopg.errors.CheckViolation):  # nemmeno il proprietario
        c.execute("UPDATE patient_address SET street = 'Via Riscritta' WHERE id = %s", (primo,))
    with (
        come(schema, az.id) as c,
        pytest.raises(psycopg.errors.CheckViolation),
    ):  # chiusura con altro cambiato
        c.execute(
            "UPDATE patient_address SET superseded_at = now(), city = 'Altrove' WHERE id = %s", (primo,)
        )
    with (
        come(app_dsn, az.id) as c,
        pytest.raises(psycopg.errors.InsufficientPrivilege),
    ):  # la data di inizio non si scrive
        c.execute("UPDATE patient_address SET effective_from = now() WHERE id = %s", (primo,))
    with come(app_dsn, az.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute("DELETE FROM patient_address WHERE id = %s", (primo,))
    with come(app_dsn, az.id) as c:  # positivo: chiude il corrente e ne nasce uno nuovo
        c.execute("UPDATE patient_address SET superseded_at = now() WHERE id = %s", (primo,))
        secondo = _indirizzo(c, az, paz, ua, street="Via Nuova")
        c.commit()
    with (
        come(schema, az.id) as c,
        pytest.raises(psycopg.errors.CheckViolation),
    ):  # lo storico non si riscrive (nemmeno il proprietario)
        c.execute("UPDATE patient_address SET street = 'Via Riscritta' WHERE id = %s", (primo,))
    with come(app_dsn, az.id) as c, pytest.raises(psycopg.errors.CheckViolation):  # chiuso una volta sola
        c.execute("UPDATE patient_address SET superseded_at = now() WHERE id = %s", (primo,))
    with come(app_dsn, az.id) as c:
        righe = c.execute(
            "SELECT id, street, superseded_at IS NULL, effective_from FROM patient_address WHERE patient_id = %s ORDER BY effective_from",
            (paz,),
        ).fetchall()
        assert [(r[0], r[1], r[2]) for r in righe] == [
            (primo, "Via Prova", False),
            (secondo, "Via Nuova", True),
        ]
        assert righe[0][3] < righe[1][3]
    with (
        come(schema, az.id) as c,
        pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState),
    ):  # TRUNCATE rifiutato anche al proprietario
        c.execute(
            "TRUNCATE patient_address CASCADE"
        )  # senza CASCADE e gia impossibile (FK); con, lo ferma il registro


def test_coordinate_coerenti_con_la_qualita_e_note_al_massimo_500(schema: str, app_dsn: str) -> None:
    az, ua = _base(schema)
    paz = inserisci_paziente(app_dsn, az.id, az.s1, ua)
    cattivi: list[dict[str, Any]] = [
        {"coordinates": "(100.1,10.2)"},  # coordinate senza qualita
        {"geocode_quality": "alta"},  # qualita senza coordinate
        {"coordinates": "(181,10)", "geocode_quality": "manuale"},
        {"coordinates": "(100,-91)", "geocode_quality": "manuale"},
        {"coordinates": "(100.1,10.2)", "geocode_quality": "ottima"},  # qualita fuori dall'elenco chiuso
        {"access_notes": "x" * 501},
        {"access_notes": ""},
        {"postal_code": "!!"},
        {"contact_phone": "ciao"},
    ]
    for campi in cattivi:
        with come(app_dsn, az.id) as c, pytest.raises(psycopg.errors.CheckViolation):
            _indirizzo(c, az, paz, ua, **campi)
    with come(app_dsn, az.id) as c:  # positivi: il limite esatto e le coordinate ai bordi
        _indirizzo(c, az, paz, ua, coordinates="(180,-90)", geocode_quality="manuale", access_notes="y" * 500)
        riga = c.execute(
            "SELECT coordinates[0], coordinates[1], char_length(access_notes) FROM patient_address WHERE patient_id = %s",
            (paz,),
        ).fetchone()
        assert riga == (180.0, -90.0, 500)


def test_eventi_di_sola_aggiunta_con_contenuto_coerente(schema: str, app_dsn: str) -> None:
    az, ua = _base(schema)
    paz = inserisci_paziente(app_dsn, az.id, az.s1, ua)
    ins = "INSERT INTO patient_event (tenant_id, patient_id, site_id, action, actor_account_id, address_id) VALUES (%s, %s, %s, %s, %s, %s)"
    with come(app_dsn, az.id) as c:
        ind = _indirizzo(c, az, paz, ua)
        c.execute(ins, (az.id, paz, az.s1, "creato", ua, None))
        c.execute(ins, (az.id, paz, az.s1, "domicilio_registrato", ua, ind))
        c.commit()
    with (
        come(app_dsn, az.id) as c,
        pytest.raises(psycopg.errors.CheckViolation),
    ):  # domicilio senza riferimento
        c.execute(ins, (az.id, paz, az.s1, "domicilio_registrato", ua, None))
    with (
        come(app_dsn, az.id) as c,
        pytest.raises(psycopg.errors.CheckViolation),
    ):  # riferimento con altra azione
        c.execute(ins, (az.id, paz, az.s1, "creato", ua, ind))
    with come(app_dsn, az.id) as c, pytest.raises(psycopg.errors.CheckViolation):  # azione fuori elenco
        c.execute(ins, (az.id, paz, az.s1, "archiviato", ua, None))
    with (
        come(app_dsn, az.id) as c,
        pytest.raises(psycopg.errors.ForeignKeyViolation),
    ):  # domicilio di un altro paziente
        altro = inserisci_paziente(app_dsn, az.id, az.s1, ua, "Carla", "Seconda")
        c.execute(ins, (az.id, altro, az.s1, "domicilio_registrato", ua, ind))
    for sql in ("UPDATE patient_event SET action = 'creato'", "DELETE FROM patient_event"):
        for dsn in (app_dsn, schema):
            with (
                come(dsn, az.id) as c,
                pytest.raises(
                    (psycopg.errors.ObjectNotInPrerequisiteState, psycopg.errors.InsufficientPrivilege)
                ),
            ):
                c.execute(sql)
    with come(schema, az.id) as c, pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState):
        c.execute("TRUNCATE patient_event")
    with come(app_dsn, az.id) as c:
        assert c.execute("SELECT count(*) FROM patient_event").fetchone() == (2,)


def test_elenchi_chiusi_estesi_con_paziente_e_ancora_chiusi(schema: str, app_dsn: str) -> None:
    az, ua = _base(schema)
    paz = inserisci_paziente(app_dsn, az.id, az.s1, ua)
    with come(app_dsn, az.id) as c:  # positivo: storico operativo del paziente (solo codici e UUID)
        c.execute(
            "INSERT INTO operational_history_event (tenant_id, site_id, aggregate_type, aggregate_id, event_type, before_after_minimal, actor_account_id, correlation_id) "
            "VALUES (%s, %s, 'paziente', %s, 'paziente.creato', '{}', %s, 'corr-0044-test')",
            (az.id, az.s1, paz, ua),
        )
        c.commit()
    with come(app_dsn, az.id) as c, pytest.raises(psycopg.errors.CheckViolation):
        c.execute(
            "INSERT INTO operational_history_event (tenant_id, site_id, aggregate_type, aggregate_id, event_type, before_after_minimal, actor_account_id, correlation_id) "
            "VALUES (%s, %s, 'anagrafica', %s, 'paziente.creato', '{}', %s, 'corr-0044-test')",
            (az.id, az.s1, paz, ua),
        )
    # regole e blocchi: la categoria `paziente` e ammessa, una categoria inventata no (transazione annullata)
    with come(schema, az.id) as c:
        for tabella in ("retention_rule_revision", "legal_hold"):
            definizione = c.execute(
                "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conrelid = %s::regclass AND conname = %s",
                (tabella, f"{tabella}_category_check"),
            ).fetchone()
            assert definizione is not None
            assert all(
                f"'{k}'" in definizione[0] for k in ("storico_operativo", "audit_sicurezza", "paziente")
            )
            assert "'anagrafica'" not in definizione[0]


def test_downgrade_fail_closed_con_righe_pulito_senza_e_nuovo_upgrade(schema: str, app_dsn: str) -> None:
    az, ua = _base(schema)
    paz = inserisci_paziente(app_dsn, az.id, az.s1, ua)
    with pytest.raises(Exception, match="downgrade 0044 rifiutato"):
        migrate.run(schema, "downgrade", "0043")
    assert versione(schema) == VERSIONE_TESTA
    with come(app_dsn, az.id) as c:  # nulla e cambiato
        assert c.execute("SELECT count(*) FROM patient WHERE id = %s", (paz,)).fetchone() == (1,)
    # anche il solo storico `paziente` (senza pazienti) blocca il rollback
    svuota_pazienti_di_prova(schema)
    paz = inserisci_paziente(app_dsn, az.id, az.s1, ua)
    with come(app_dsn, az.id) as c:
        c.execute(
            "INSERT INTO operational_history_event (tenant_id, site_id, aggregate_type, aggregate_id, event_type, before_after_minimal, actor_account_id, correlation_id) "
            "VALUES (%s, %s, 'paziente', %s, 'paziente.creato', '{}', %s, 'corr-0044-test')",
            (az.id, az.s1, paz, ua),
        )
        c.commit()
    svuota_pazienti_di_prova(schema)
    migrate.run(schema, "downgrade", "0043")
    assert versione(schema) == "0043"
    with psycopg.connect(schema) as c:
        for tabella in TABELLE:
            assert c.execute("SELECT to_regclass(%s)", (tabella,)).fetchone() == (None,)
        for funzione in (
            "patient_invarianti",
            "patient_site_access_invarianti",
            "patient_address_invarianti",
            "patient_event_sola_aggiunta",
        ):
            assert c.execute("SELECT 1 FROM pg_proc WHERE proname = %s", (funzione,)).fetchone() is None
        definizione = c.execute(
            "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = 'operational_history_event_aggregate_type_check'"
        ).fetchone()
        assert definizione is not None and "'paziente'" not in definizione[0]  # elenco ripristinato
    migrate.run(schema, "upgrade", "head")
    assert versione(schema) == VERSIONE_TESTA
