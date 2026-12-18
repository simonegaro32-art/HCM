"""Migrazione 0023: cancellazione lecita dell'account e marcatori di riconciliazione (W-HIS-002; DEC-50).

Ruoli reali: proprietario (fixture), runtime, manutenzione e conservazione. RLS FORCE con USING e WITH CHECK,
FK composta, privilegi minimi, NESSUNA funzione SECURITY DEFINER (DEC-48), trigger che limitano il runtime
(attore, auto-gestione, blocco legale, email, marcatore, etichette) e `hcm_retention` (solo un account
anonimizzato), invarianti dell'account e delle sessioni, downgrade fail closed. Dati sintetici.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import psycopg
import pytest

from hcm_backend import migrate
from tests import conservazione_ambiente as amb
from tests import privacy_ambiente as pa
from tests.account_ambiente import Azienda, azienda_nuova, inserisci, svuota_rettifiche_di_prova
from tests.test_migrazione_0017 import come
from tests.versione_testa import VERSIONE_TESTA

pytestmark = pytest.mark.db
MARCATORE = "deletion_reconciliation_marker"
MIGRAZIONE = Path(migrate.__file__).parent / "migrations" / "versions" / "0023_cancellazione_lecita.py"
ANONIMIZZA = (
    "UPDATE account SET username_normalized = 'anon-' || replace(gen_random_uuid()::text, '-', ''), "
    "display_name = 'Account anonimizzato', "
    "status = 'disattivato', privacy_state = 'anonimizzato', privacy_changed_at = now(), updated_by = %s, "
    "version = version + 1, auth_revision = auth_revision + 1 WHERE id = %s"
)
LIMITA = (
    "UPDATE account SET status = 'sospeso', privacy_state = 'limitato', privacy_changed_at = now(), "
    "updated_by = %s, version = version + 1, auth_revision = auth_revision + 1 WHERE id = %s"
)
MARCA = (
    "INSERT INTO deletion_reconciliation_marker (tenant_id, subject_type, subject_ref, action) "
    "VALUES (%s, 'account', %s, %s)"
)


@pytest.fixture(scope="module")
def schema(owner_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "upgrade", "head")
    yield owner_dsn
    amb.svuota_conservazione_di_prova(owner_dsn)
    pa.svuota_privacy_di_prova(owner_dsn)
    svuota_rettifiche_di_prova(owner_dsn)
    migrate.run(owner_dsn, "downgrade", "base")


def applica(
    dsn: str, az: Azienda, attore: uuid.UUID, bersaglio: uuid.UUID, azione: str = "anonimizza"
) -> None:
    """La parte sincrona come la fa il runtime: stato dell'account e marcatore, in una transazione."""
    with come(dsn, az.id) as c:
        c.execute(ANONIMIZZA if azione == "anonimizza" else LIMITA, (attore, bersaglio))
        c.execute(MARCA, (az.id, bersaglio, azione))


def rifiuto(dsn: str, az: Azienda, sql: str, *args: Any) -> psycopg.Error:
    """Esegue `sql` in una transazione che deve fallire; torna l'errore."""
    with come(dsn, az.id) as c, pytest.raises(psycopg.Error) as eccezione:
        c.execute(sql, args)
    return eccezione.value


# --- Struttura -----------------------------------------------------------------------------------------


def test_marcatore_rls_forzata_policy_con_using_e_with_check_e_fk_composta(schema: str) -> None:
    with come(schema) as c:
        assert c.execute(
            "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = %s", (MARCATORE,)
        ).fetchone() == (True, True)
        assert c.execute(
            "SELECT polname, polqual IS NOT NULL, polwithcheck IS NOT NULL, polcmd FROM pg_policy "
            "WHERE polrelid = %s::regclass",
            (MARCATORE,),
        ).fetchall() == [(f"{MARCATORE}_tenant", True, True, "*")]
        assert c.execute(
            "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
            "WHERE conrelid = %s::regclass AND contype = 'f' "
            "ORDER BY 1",
            (MARCATORE,),
        ).fetchall() == [
            ("FOREIGN KEY (tenant_id) REFERENCES tenant(id)",),
            ("FOREIGN KEY (tenant_id, subject_ref) REFERENCES account(tenant_id, id)",),
        ]
        assert c.execute(
            "SELECT count(*) FROM pg_constraint WHERE conrelid = %s::regclass AND contype = 'u'", (MARCATORE,)
        ).fetchone() == (2,)  # (tenant_id, id) e il marcatore unico per soggetto e azione
        # solo id opaco, tipo, azione e istante: nessuna colonna di testo libero ne di dati personali
        assert {
            r[0]
            for r in c.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_name = %s", (MARCATORE,)
            )
        } == {"id", "tenant_id", "subject_type", "subject_ref", "action", "recorded_at"}


def test_privilegi_minimi_e_nessuna_funzione_definer(schema: str) -> None:
    with come(schema) as c:
        for ruolo in ("hcm_runtime", "hcm_maintenance", "hcm_retention"):
            for priv in ("UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER"):
                assert c.execute(
                    "SELECT has_table_privilege(%s, %s, %s)", (ruolo, MARCATORE, priv)
                ).fetchone() == (False,), (ruolo, priv)
        assert c.execute(  # il runtime legge e inserisce il marcatore (un trigger ne verifica la coerenza)
            "SELECT has_table_privilege('hcm_runtime', %s, 'SELECT'), "
            "has_table_privilege('hcm_runtime', %s, 'INSERT')",
            (MARCATORE, MARCATORE),
        ).fetchone() == (True, True)
        for ruolo in ("hcm_maintenance", "hcm_retention"):
            for priv in ("SELECT", "INSERT"):
                assert c.execute(
                    "SELECT has_table_privilege(%s, %s, %s)", (ruolo, MARCATORE, priv)
                ).fetchone() == (False,)
        # runtime: solo i privilegi di colonna minimi; nessun INSERT su account; credenziali inaccessibili
        for colonna in ("privacy_state", "privacy_changed_at"):
            assert c.execute(
                "SELECT has_column_privilege('hcm_runtime', 'account', %s, 'UPDATE')", (colonna,)
            ).fetchone() == (True,), colonna
        for colonna in (
            "verified_email",
            "email_verified_at",
        ):  # l'email la scrive solo hcm_retention (a NULL)
            assert c.execute(
                "SELECT has_column_privilege('hcm_runtime', 'account', %s, 'UPDATE')", (colonna,)
            ).fetchone() == (False,), colonna
            assert c.execute(
                "SELECT has_column_privilege('hcm_runtime', 'account', %s, 'INSERT')", (colonna,)
            ).fetchone() == (False,), colonna
        for tabella in ("credential", "totp_credential"):
            for priv in ("SELECT", "INSERT", "UPDATE", "DELETE"):
                assert c.execute(
                    "SELECT has_table_privilege('hcm_runtime', %s, %s)", (tabella, priv)
                ).fetchone() == (False,), (tabella, priv)
        assert c.execute(
            "SELECT has_table_privilege('hcm_runtime', 'auth_challenge', 'DELETE')"
        ).fetchone() == (False,)  # le sfide il runtime le emette e le consuma; non le cancella
        # hcm_retention: SELECT di colonna (mai hash o segreti), DELETE, nessuna scrittura su account
        for tabella in ("credential", "totp_credential", "auth_challenge"):
            assert c.execute(
                "SELECT has_table_privilege('hcm_retention', %s, 'DELETE')", (tabella,)
            ).fetchone() == (True,)
            assert c.execute(
                "SELECT has_table_privilege('hcm_retention', %s, 'SELECT')", (tabella,)
            ).fetchone() == (False,)  # solo di colonna
            assert c.execute(
                "SELECT has_column_privilege('hcm_retention', %s, 'account_id', 'SELECT')", (tabella,)
            ).fetchone() == (True,)
            for priv in ("INSERT", "UPDATE", "TRUNCATE"):
                assert c.execute(
                    "SELECT has_table_privilege('hcm_retention', %s, %s)", (tabella, priv)
                ).fetchone() == (False,)
        assert c.execute(
            "SELECT has_column_privilege('hcm_retention', 'credential', 'password_hash', 'SELECT')"
        ).fetchone() == (False,)
        assert c.execute("SELECT has_table_privilege('hcm_retention', 'account', 'UPDATE')").fetchone() == (
            False,
        )
        assert c.execute(
            "SELECT has_column_privilege('hcm_retention', 'account', 'verified_email', 'UPDATE'), "
            "has_column_privilege('hcm_retention', 'account', 'username_normalized', 'SELECT'), "
            "has_column_privilege('hcm_retention', 'account', 'display_name', 'SELECT'), "
            "has_column_privilege('hcm_retention', 'account', 'status', 'UPDATE')"
        ).fetchone() == (True, False, False, False)
        assert c.execute(
            "SELECT has_column_privilege('hcm_retention', 'account_status_event', 'reason_note', 'UPDATE'), "
            "has_column_privilege('hcm_retention', 'account_status_event', 'to_status', 'UPDATE')"
        ).fetchone() == (True, False)
        # DEC-48, DAT-019: nessuna funzione SECURITY DEFINER creata dalla 0023 (e nessuna funzione
        # `account_privacy_applica` / `account_privacy_core`)
        create = set(re.findall(r"CREATE (?:OR REPLACE )?FUNCTION (\w+)", MIGRAZIONE.read_text()))
        assert create >= {"account_privacy_invarianti", "session_invarianti_privacy"}
        rows = c.execute(
            "SELECT proname, prosecdef FROM pg_proc WHERE pronamespace = 'public'::regnamespace "
            "AND proname = ANY(%s)",
            (sorted(create),),
        ).fetchall()
        assert {r[0] for r in rows} == create and not any(r[1] for r in rows)
        assert c.execute(
            "SELECT count(*) FROM pg_proc "
            "WHERE proname IN ('account_privacy_applica', 'account_privacy_core')"
        ).fetchone() == (0,)


PRIVILEGI_RETENTION = {
    # (tabella, privilegio): colonne, a insieme CHIUSO (0021 + 0023); nessun'altra colonna, nessun REFERENCES
    ("account", "SELECT"): {"tenant_id", "id", "privacy_state", "email_verified_at"},  # mai l'email
    ("account", "UPDATE"): {"verified_email", "email_verified_at"},  # solo verso NULL (trigger)
    ("account_status_event", "SELECT"): {"tenant_id", "account_id"},  # mai la nota
    ("account_status_event", "UPDATE"): {"reason_note"},
    ("auth_challenge", "SELECT"): {"tenant_id", "account_id"},
    ("credential", "SELECT"): {"tenant_id", "account_id"},
    ("totp_credential", "SELECT"): {"tenant_id", "account_id"},
    ("tenant", "SELECT"): {"id", "status", "access_revision"},  # 0026 (W-CFG-009): le aziende attive
    ("legal_hold", "SELECT"): {
        "aggregate_ref",
        "authorized_by",
        "basis_ref",
        "category",
        "id",
        "imposed_at",
        "lifted_at",
        "lifted_by",
        "tenant_id",
    },
    ("operational_history_event", "SELECT"): {
        "actor_account_id",
        "aggregate_id",
        "aggregate_type",
        "before_after_minimal",
        "corrects_event_id",
        "correlation_id",
        "event_type",
        "id",
        "occurred_at",
        "reason_code",
        "site_id",
        "tenant_id",
    },
    ("retention_rule_revision", "SELECT"): {
        "action",
        "basis_ref",
        "category",
        "duration_days",
        "effective_from",
        "id",
        "recorded_at",
        "sintetica",
        "tenant_id",
        "trigger_kind",
        "version",
    },
    ("security_alert", "SELECT"): {
        "dedup_key",
        "detected_at",
        "event_ref",
        "id",
        "last_seen_at",
        "occurrences",
        "resolution_code",
        "resolved_at",
        "resolved_by",
        "rule_code",
        "scope_site_id",
        "severity",
        "state",
        "subject_ref",
        "tenant_id",
    },
    ("security_audit_event", "SELECT"): {
        "action_code",
        "actor_kind",
        "actor_ref",
        "attore_verificato",
        "client_kind",
        "correlation_id",
        "id",
        "object_code",
        "occurred_at",
        "outcome",
        "reason_code",
        "scope_site_id",
        "subject_account_ref",
        "target_ref",
        "target_type",
        "tenant_id",
    },
    ("security_audit_event", "INSERT"): {
        "action_code",
        "actor_kind",
        "actor_ref",
        "attore_verificato",
        "client_kind",
        "correlation_id",
        "object_code",
        "outcome",
        "reason_code",
        "scope_site_id",
        "subject_account_ref",
        "target_ref",
        "target_type",
        "tenant_id",
    },
    ("security_audit_event", "UPDATE"): {
        "actor_kind",
        "actor_ref",
        "correlation_id",
        "scope_site_id",
        "subject_account_ref",
        "target_ref",
    },
}


def test_privilegi_di_colonna_di_hcm_retention_a_insieme_chiuso(schema: str) -> None:
    """Ogni colonna di ogni tabella pubblica, per SELECT, INSERT, UPDATE e REFERENCES: l'insieme e ESATTO."""
    with come(schema) as c:
        trovati: dict[tuple[str, str], set[str]] = {}
        for tabella, colonna, priv in c.execute(
            "SELECT cl.relname, a.attname, p FROM pg_attribute a JOIN pg_class cl ON cl.oid = a.attrelid "
            "JOIN pg_namespace n ON n.oid = cl.relnamespace AND n.nspname = 'public', "
            "unnest(ARRAY['SELECT', 'INSERT', 'UPDATE', 'REFERENCES']) p "
            "WHERE a.attnum > 0 AND NOT a.attisdropped AND cl.relkind IN ('r', 'p', 'v', 'm', 'f') "
            "AND has_column_privilege('hcm_retention', cl.oid, a.attnum, p)"
        ).fetchall():
            trovati.setdefault((tabella, priv), set()).add(colonna)
    assert trovati == PRIVILEGI_RETENTION
    assert not any(priv == "REFERENCES" for _, priv in trovati)


def test_il_runtime_non_ha_credenziali_e_non_riscrive_il_marcatore(schema: str, app_dsn: str) -> None:
    a = azienda_nuova(schema)
    d = inserisci(schema, a, "direzione", [a.s1])
    o = inserisci(schema, a, "operatore", [a.s1])
    applica(app_dsn, a, d, o, "limita")  # positivo: parte sincrona del runtime
    for sql in (
        "UPDATE deletion_reconciliation_marker SET action = 'anonimizza'",
        "DELETE FROM deletion_reconciliation_marker",
        "TRUNCATE deletion_reconciliation_marker",
        "SELECT count(*) FROM credential",
        "DELETE FROM credential",
        "DELETE FROM totp_credential",
        "DELETE FROM auth_challenge",
        "UPDATE account_status_event SET reason_note = NULL",
    ):
        assert isinstance(rifiuto(app_dsn, a, sql), psycopg.errors.InsufficientPrivilege), sql
    with come(app_dsn, a.id) as c:
        assert c.execute("SELECT action FROM deletion_reconciliation_marker").fetchall() == [("limita",)]
    with come(schema, a.id) as c:
        assert c.execute("SELECT count(*) FROM credential WHERE account_id = %s", (o,)).fetchone() == (1,)


def test_marcatore_append_only_anche_per_il_proprietario_e_isolato_per_azienda(
    schema: str, app_dsn: str
) -> None:
    a, b = azienda_nuova(schema), azienda_nuova(schema)
    da, db_ = inserisci(schema, a, "direzione", [a.s1]), inserisci(schema, b, "direzione", [b.s1])
    oa, ob = inserisci(schema, a, "operatore", [a.s1]), inserisci(schema, b, "operatore", [b.s1])
    applica(app_dsn, a, da, oa)
    applica(app_dsn, b, db_, ob)
    for sql in (
        "UPDATE deletion_reconciliation_marker SET recorded_at = now()",
        "DELETE FROM deletion_reconciliation_marker",
        "TRUNCATE deletion_reconciliation_marker",
    ):
        with come(schema, a.id) as c, pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState):
            c.execute(sql)
    for ruolo_dsn, az, proprio in ((schema, a, oa), (app_dsn, a, oa), (schema, b, ob), (app_dsn, b, ob)):
        with come(ruolo_dsn, az.id) as c:  # ognuno vede solo i marcatori della propria azienda
            assert c.execute("SELECT subject_ref FROM deletion_reconciliation_marker").fetchall() == [
                (proprio,)
            ]
    with come(app_dsn) as c:  # senza contesto: nulla (fail closed)
        assert c.execute("SELECT count(*) FROM deletion_reconciliation_marker").fetchone() == (0,)
    ins = MARCA
    with come(schema, a.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute(ins, (b.id, ob, "limita"))  # WITH CHECK: azienda diversa dal contesto
    with come(schema, a.id) as c, pytest.raises(psycopg.errors.ForeignKeyViolation):
        c.execute(ins, (a.id, ob, "limita"))  # FK composta: l'account e di un'altra azienda
    with come(schema, a.id) as c, pytest.raises(psycopg.errors.UniqueViolation):
        c.execute(ins, (a.id, oa, "anonimizza"))  # un solo marcatore per soggetto e azione
    with come(schema, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):
        c.execute(ins, (a.id, oa, "cancella"))


# --- Il runtime e vincolato dal database (seconda barriera, senza funzioni definer) -------------------------


def test_il_runtime_cambia_lo_stato_privacy_solo_per_una_direzione_attiva_non_su_se_stessa(
    schema: str, app_dsn: str
) -> None:
    a = azienda_nuova(schema)
    d = inserisci(schema, a, "direzione", [a.s1])
    d_sospesa = inserisci(schema, a, "direzione", [a.s1], stato="sospeso")
    amm = inserisci(schema, a, "amministrativo", [a.s1])
    o = inserisci(schema, a, "operatore", [a.s1])
    for attore, atteso in (
        (amm, "attore_non_direzione"),
        (o, "attore_non_direzione"),
        (d_sospesa, "attore_non_direzione"),
        (uuid.uuid4(), "attore_non_direzione"),
        (None, "attore_non_direzione"),
    ):
        e = rifiuto(app_dsn, a, ANONIMIZZA, attore, o)
        assert isinstance(e, psycopg.errors.CheckViolation) and e.diag.message_hint == atteso, attore
        e = rifiuto(app_dsn, a, LIMITA, attore, o)
        assert isinstance(e, psycopg.errors.CheckViolation) and e.diag.message_hint == atteso, attore
    e = rifiuto(app_dsn, a, ANONIMIZZA, d, d)
    assert isinstance(e, psycopg.errors.CheckViolation) and e.diag.message_hint == "auto_gestione"
    with come(schema, a.id) as c:
        assert c.execute("SELECT privacy_state FROM account WHERE id = %s", (o,)).fetchone() == ("normale",)
    applica(app_dsn, a, d, o)  # positivo
    with come(schema, a.id) as c:
        assert c.execute("SELECT privacy_state FROM account WHERE id = %s", (o,)).fetchone() == (
            "anonimizzato",
        )


def test_il_runtime_non_attraversa_le_aziende(schema: str, app_dsn: str) -> None:
    a, b = azienda_nuova(schema), azienda_nuova(schema)
    da, db_ = inserisci(schema, a, "direzione", [a.s1]), inserisci(schema, b, "direzione", [b.s1])
    oa = inserisci(schema, a, "operatore", [a.s1])
    with come(app_dsn, b.id) as c:  # Direzione della B con il contesto B su un account della A: non esiste
        assert c.execute(LIMITA, (db_, oa)).rowcount == 0
    with come(app_dsn, b.id) as c:  # Direzione della A con il contesto B: non vede l'account della A
        assert c.execute(LIMITA, (da, oa)).rowcount == 0
    with come(app_dsn) as c:  # nessun contesto: nessuna riga (fail closed)
        assert c.execute(LIMITA, (da, oa)).rowcount == 0
    with come(schema, a.id) as c:
        assert c.execute("SELECT privacy_state FROM account WHERE id = %s", (oa,)).fetchone() == ("normale",)
    applica(app_dsn, a, da, oa, "limita")  # positivo


def test_il_blocco_legale_ferma_solo_l_anonimizzazione_e_il_marcatore_deve_essere_coerente(
    schema: str, app_dsn: str
) -> None:
    a = azienda_nuova(schema)
    d = inserisci(schema, a, "direzione", [a.s1])
    o = inserisci(schema, a, "operatore", [a.s1])
    amb.blocco(schema, a.id, "audit_sicurezza", o, d)
    e = rifiuto(app_dsn, a, ANONIMIZZA, d, o)
    assert isinstance(e, psycopg.errors.CheckViolation) and e.diag.message_hint == "blocco_legale_attivo"
    # un marcatore senza il cambio di stato non si scrive (nessun marcatore falso)
    e = rifiuto(app_dsn, a, MARCA, a.id, o, "anonimizza")
    assert isinstance(e, psycopg.errors.CheckViolation)
    applica(app_dsn, a, d, o, "limita")  # la limitazione non cancella nulla: ammessa sotto blocco
    e = rifiuto(app_dsn, a, MARCA, a.id, o, "anonimizza")  # limitato non e anonimizzato
    assert isinstance(e, psycopg.errors.CheckViolation)
    amb.svuota_conservazione_di_prova(schema)
    with come(app_dsn, a.id) as c:  # anonimizza un limitato: ammesso, poi il marcatore
        c.execute(ANONIMIZZA, (d, o))
        c.execute(MARCA, (a.id, o, "anonimizza"))
    with come(schema, a.id) as c:
        assert c.execute(
            "SELECT subject_ref, action FROM deletion_reconciliation_marker ORDER BY action"
        ).fetchall() == [(o, "anonimizza"), (o, "limita")]


def test_il_runtime_non_scrive_l_email_nemmeno_con_l_anonimizzazione(schema: str, app_dsn: str) -> None:
    a = azienda_nuova(schema)
    d = inserisci(schema, a, "direzione", [a.s1])
    o = inserisci(schema, a, "operatore", [a.s1])
    pa.popola(schema, a, o, con_totp=False)  # imposta un'email verificata
    for sql in (
        "UPDATE account SET verified_email = 'altra@esempio.test' WHERE id = %s",
        "UPDATE account SET verified_email = NULL, email_verified_at = NULL WHERE id = %s",
    ):
        assert isinstance(rifiuto(app_dsn, a, sql, o), psycopg.errors.InsufficientPrivilege), sql
    applica(
        app_dsn, a, d, o
    )  # positivo: l'anonimizzazione del runtime non tocca l'email (lo fa hcm_retention)
    with come(schema, a.id) as c:
        assert c.execute("SELECT verified_email IS NOT NULL FROM account WHERE id = %s", (o,)).fetchone() == (
            True,
        )


# --- hcm_retention: solo un account anonimizzato ----------------------------------------------------------


def test_hcm_retention_cancella_solo_le_righe_di_un_account_anonimizzato(
    schema: str, app_dsn: str, retention_dsn: str
) -> None:
    a, b = azienda_nuova(schema), azienda_nuova(schema)
    d = inserisci(schema, a, "direzione", [a.s1])
    normale = inserisci(schema, a, "operatore", [a.s1])
    anonimo = inserisci(schema, a, "operatore", [a.s1])
    altra = inserisci(schema, b, "operatore", [b.s1])
    for az, acc in ((a, normale), (a, anonimo), (b, altra)):
        pa.popola(schema, az, acc)
    applica(app_dsn, a, d, anonimo)
    cancellazioni = (
        "DELETE FROM credential WHERE account_id = %s",
        "DELETE FROM totp_credential WHERE account_id = %s",
        "DELETE FROM auth_challenge WHERE account_id = %s",
    )
    # account normale: i trigger rifiutano (55000), il contesto non basta
    for sql in cancellazioni:
        e = rifiuto(retention_dsn, a, sql, normale)
        assert isinstance(e, psycopg.errors.ObjectNotInPrerequisiteState), sql
    e = rifiuto(
        retention_dsn, a, "UPDATE account_status_event SET reason_note = NULL WHERE account_id = %s", normale
    )
    assert isinstance(e, psycopg.errors.ObjectNotInPrerequisiteState)
    # altra azienda: nel contesto della A l'account della B non esiste (RLS), nessuna riga cancellata
    with come(retention_dsn, a.id) as c:
        for sql in cancellazioni:
            assert c.execute(sql, (altra,)).rowcount == 0
    # nessun'altra scrittura: una nota non si riscrive, altre colonne e altre tabelle sono negate
    e = rifiuto(
        retention_dsn, a, "UPDATE account_status_event SET reason_note = 'x' WHERE account_id = %s", anonimo
    )
    assert isinstance(e, psycopg.errors.ObjectNotInPrerequisiteState)
    for sql in (
        "UPDATE account_status_event SET to_status = 'attivo' WHERE account_id = %s",
        "UPDATE account SET status = 'attivo' WHERE id = %s",
        "UPDATE account SET display_name = 'x' WHERE id = %s",
        "SELECT username_normalized FROM account WHERE id = %s",
        "SELECT password_hash FROM credential WHERE account_id = %s",
        "DELETE FROM account WHERE id = %s",
        "DELETE FROM session WHERE account_id = %s",
    ):
        assert isinstance(rifiuto(retention_dsn, a, sql, anonimo), psycopg.errors.InsufficientPrivilege), sql
    # positivo: l'account anonimizzato
    with come(retention_dsn, a.id) as c:
        for sql in cancellazioni:
            assert c.execute(sql, (anonimo,)).rowcount == 1, sql
        assert (
            c.execute(
                "UPDATE account_status_event SET reason_note = NULL WHERE account_id = %s", (anonimo,)
            ).rowcount
            >= 1
        )
    with come(schema, a.id) as c:  # l'account normale e intatto
        assert c.execute("SELECT count(*) FROM credential WHERE account_id = %s", (normale,)).fetchone() == (
            1,
        )
    pa.svuota_privacy_di_prova(schema)


def test_hcm_retention_email_solo_verso_null_e_solo_di_un_account_anonimizzato(
    schema: str, app_dsn: str, retention_dsn: str
) -> None:
    a = azienda_nuova(schema)
    d = inserisci(schema, a, "direzione", [a.s1])
    normale = inserisci(schema, a, "operatore", [a.s1])
    anonimo = inserisci(schema, a, "operatore", [a.s1])
    for acc in (normale, anonimo):
        pa.popola(schema, a, acc, con_totp=False)
    applica(app_dsn, a, d, anonimo)
    # account normale: l'azzeramento e rifiutato dal trigger (55000), anche con i soli privilegi di colonna
    for sql in (
        "UPDATE account SET verified_email = NULL WHERE id = %s",
        "UPDATE account SET verified_email = NULL, email_verified_at = NULL WHERE id = %s",
    ):
        e = rifiuto(retention_dsn, a, sql, normale)
        assert isinstance(e, psycopg.errors.ObjectNotInPrerequisiteState), sql
    # account anonimizzato: nessun valore, solo NULL
    for sql in (
        "UPDATE account SET verified_email = 'x' WHERE id = %s",
        "UPDATE account SET verified_email = 'x@esempio.test', email_verified_at = now() WHERE id = %s",
    ):
        e = rifiuto(retention_dsn, a, sql, anonimo)
        assert isinstance(e, (psycopg.errors.ObjectNotInPrerequisiteState, psycopg.errors.CheckViolation)), (
            sql
        )
    # l'email non si legge nemmeno con il contesto giusto
    for sql in (
        "SELECT verified_email FROM account WHERE id = %s",
        "SELECT reason_note FROM account_status_event WHERE account_id = %s",
    ):
        assert isinstance(rifiuto(retention_dsn, a, sql, anonimo), psycopg.errors.InsufficientPrivilege), sql
    with come(schema, a.id) as c:  # nulla e cambiato
        assert c.execute(
            "SELECT id, verified_email IS NOT NULL FROM account WHERE id IN (%s, %s) ORDER BY id",
            (normale, anonimo),
        ).fetchall() == sorted([(normale, True), (anonimo, True)])
    with come(retention_dsn, a.id) as c:  # positivo, idempotente
        sql = "UPDATE account SET verified_email = NULL, email_verified_at = NULL WHERE id = %s"
        assert c.execute(sql, (anonimo,)).rowcount == 1
        assert c.execute(sql, (anonimo,)).rowcount == 1  # NULL -> NULL ammesso
    with come(schema, a.id) as c:
        assert c.execute(
            "SELECT verified_email IS NULL FROM account WHERE id = %s", (anonimo,)
        ).fetchone() == (True,)
    pa.svuota_privacy_di_prova(schema)


# --- Invarianti dell'account e delle sessioni ------------------------------------------------------------


def test_invarianti_dell_account_nel_database(schema: str) -> None:
    a = azienda_nuova(schema)
    attivo = inserisci(schema, a, "operatore", [a.s1])
    limitabile = inserisci(schema, a, "operatore", [a.s1])
    anonimo = inserisci(schema, a, "operatore", [a.s1])
    with come(schema, a.id) as c:
        # forme: un anonimizzato ha nome costante, username casuale, nessuna email, disattivato
        for sql in (
            "UPDATE account SET privacy_state = 'anonimizzato', privacy_changed_at = now() WHERE id = %s",
            "UPDATE account SET privacy_state = 'limitato', privacy_changed_at = now() "
            "WHERE id = %s",  # l'account e attivo
            "UPDATE account SET privacy_state = 'limitato' WHERE id = %s",  # senza data
            "UPDATE account SET privacy_changed_at = now() WHERE id = %s",  # data senza stato
        ):
            with pytest.raises(psycopg.errors.CheckViolation):
                with c.transaction():
                    c.execute(sql, (attivo,))
        assert c.execute("SELECT privacy_state FROM account WHERE id = %s", (attivo,)).fetchone() == (
            "normale",
        )
        # positivo: limitato e sospeso
        c.execute(
            "UPDATE account SET privacy_state = 'limitato', privacy_changed_at = now(), status = 'sospeso' "
            "WHERE id = %s",
            (limitabile,),
        )
        with pytest.raises(psycopg.errors.CheckViolation):  # la limitazione non torna a normale
            with c.transaction():
                c.execute(
                    "UPDATE account SET privacy_state = 'normale', privacy_changed_at = NULL WHERE id = %s",
                    (limitabile,),
                )
        with pytest.raises(psycopg.errors.CheckViolation):  # e non si riattiva
            with c.transaction():
                c.execute("UPDATE account SET status = 'attivo' WHERE id = %s", (limitabile,))
        c.execute(
            "UPDATE account SET privacy_state = 'anonimizzato', privacy_changed_at = now(), "
            "status = 'disattivato', display_name = 'Account anonimizzato', "
            "username_normalized = 'anon-' || replace(gen_random_uuid()::text, '-', '') WHERE id = %s",
            (anonimo,),
        )
        for sql in (
            "UPDATE account SET privacy_state = 'normale', privacy_changed_at = NULL WHERE id = %s",
            "UPDATE account SET display_name = 'Mario Rossi' WHERE id = %s",
            "UPDATE account SET username_normalized = 'mario.rossi' WHERE id = %s",
            "UPDATE account SET username_normalized = 'anon-' || replace(gen_random_uuid()::text, '-', '') "
            "WHERE id = %s",
        ):
            with pytest.raises(psycopg.errors.CheckViolation):  # terminale: nessun dato personale torna
                with c.transaction():
                    c.execute(sql, (anonimo,))
        assert c.execute("SELECT display_name FROM account WHERE id = %s", (anonimo,)).fetchone() == (
            "Account anonimizzato",
        )
        c.execute("UPDATE account SET version = version + 1 WHERE id = %s", (anonimo,))  # il resto si muove
    pa.svuota_privacy_di_prova(schema)


def test_sessioni_l_etichetta_si_azzera_solo_se_l_account_e_anonimizzato(schema: str, app_dsn: str) -> None:
    a = azienda_nuova(schema)
    d = inserisci(schema, a, "direzione", [a.s1])
    o = inserisci(schema, a, "operatore", [a.s1])
    dati = pa.popola(schema, a, o, con_totp=False)
    attiva, revocata = dati.sessioni
    with come(app_dsn, a.id) as c:
        with pytest.raises(psycopg.errors.CheckViolation):  # una nuova etichetta non si scrive
            with c.transaction():
                c.execute("UPDATE session SET device_label = 'altra etichetta' WHERE id = %s", (attiva,))
        with pytest.raises(psycopg.errors.CheckViolation):  # ne l'identita
            with c.transaction():
                c.execute("UPDATE session SET client_kind = 'web' WHERE id = %s", (attiva,))
        # NEGATIVO: su un account normale (anche con la sessione revocata) l'etichetta non si azzera
        c.execute(
            "UPDATE session SET revoked_at = now(), revoked_reason = 'admin' WHERE id = %s", (revocata,)
        )
        for sessione_id in (attiva, revocata):
            with pytest.raises(psycopg.errors.CheckViolation):
                with c.transaction():
                    c.execute("UPDATE session SET device_label = NULL WHERE id = %s", (sessione_id,))
        assert c.execute("SELECT device_label FROM session WHERE id = %s", (attiva,)).fetchone() == (
            dati.etichetta,
        )
    # limitato non basta: serve l'anonimizzazione
    applica(app_dsn, a, d, o, "limita")
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):
        c.execute("UPDATE session SET device_label = NULL WHERE id = %s", (attiva,))
    pa.svuota_privacy_di_prova(schema)
    # ordine nella transazione: l'etichetta PRIMA dello stato dell'account e rifiutata, DOPO e ammessa
    with come(app_dsn, a.id) as c:
        with pytest.raises(psycopg.errors.CheckViolation):
            with c.transaction():
                c.execute("UPDATE session SET device_label = NULL WHERE id = %s", (attiva,))
                c.execute(ANONIMIZZA, (d, o))
        c.execute(ANONIMIZZA, (d, o))
        assert c.execute("UPDATE session SET device_label = NULL WHERE id = %s", (attiva,)).rowcount == 1
        assert c.execute("UPDATE session SET device_label = NULL WHERE id = %s", (revocata,)).rowcount == 1
        with pytest.raises(psycopg.errors.CheckViolation):  # il resto di una sessione revocata non cambia
            with c.transaction():
                c.execute("UPDATE session SET last_activity_at = now() WHERE id = %s", (revocata,))
    pa.svuota_privacy_di_prova(schema)


# --- Rollback fail closed ----------------------------------------------------------------------------------


def test_downgrade_rifiuta_con_marcatori_poi_toglie_tutto_e_la_risalita_riporta_le_funzioni(
    schema: str, app_dsn: str
) -> None:
    a = azienda_nuova(schema)
    d = inserisci(schema, a, "direzione", [a.s1])
    o = inserisci(schema, a, "operatore", [a.s1])
    applica(app_dsn, a, d, o)
    with pytest.raises(Exception, match="downgrade 0023 rifiutato"):
        migrate.run(schema, "downgrade", "0022")
    with come(schema, a.id) as c:  # nessuna modifica: versione, marcatore e account intatti
        assert c.execute("SELECT version_num FROM alembic_version").fetchone() == (VERSIONE_TESTA,)
        assert c.execute("SELECT count(*) FROM deletion_reconciliation_marker").fetchone() == (1,)
        assert c.execute("SELECT privacy_state FROM account WHERE id = %s", (o,)).fetchone() == (
            "anonimizzato",
        )
    pa.svuota_privacy_di_prova(schema)
    migrate.run(schema, "downgrade", "0022")
    with come(schema, a.id) as c:
        assert c.execute("SELECT version_num FROM alembic_version").fetchone() == ("0022",)
        assert c.execute("SELECT to_regclass(%s)", (MARCATORE,)).fetchone() == (None,)
        assert c.execute(
            "SELECT count(*) FROM pg_proc WHERE proname LIKE 'account\\_privacy\\_%' "
            "OR proname IN ('session_invarianti_privacy', 'retention_account_anonimizzato', "
            "'retention_evento_stato_anonimizzabile', 'deletion_reconciliation_marker_coerente')"
        ).fetchone() == (0,)
        assert c.execute(  # privilegi tolti
            "SELECT has_column_privilege('hcm_runtime', 'account', 'verified_email', 'UPDATE'), "
            "has_table_privilege('hcm_retention', 'credential', 'DELETE'), "
            "has_column_privilege('hcm_retention', 'account', 'id', 'SELECT')"
        ).fetchone() == (False, False, False)
        assert c.execute(
            "SELECT count(*) FROM information_schema.columns WHERE table_name = 'account' "
            "AND column_name IN ('privacy_state', 'privacy_changed_at')"
        ).fetchone() == (0,)
        assert c.execute(  # il trigger delle sessioni torna alla funzione di 0011
            "SELECT p.proname FROM pg_trigger t JOIN pg_proc p ON p.oid = t.tgfoid "
            "WHERE t.tgname = 'session_invarianti' AND t.tgrelid = 'session'::regclass"
        ).fetchone() == ("session_invarianti",)
    migrate.run(schema, "upgrade", "head")
    with come(schema, a.id) as c:
        assert c.execute("SELECT version_num FROM alembic_version").fetchone() == (VERSIONE_TESTA,)
        assert c.execute("SELECT privacy_state FROM account WHERE id = %s", (o,)).fetchone() == ("normale",)
    applica(app_dsn, a, d, o)  # lo stato privacy e i vincoli sono tornati
