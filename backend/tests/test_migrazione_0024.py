"""Migrazione 0024: anteprima monouso e delega privacy nel database (W-SEC-011; DEC-48, DEC-51).

Ruoli reali: proprietario (fixture), runtime e manutenzione. RLS FORCE con USING e WITH CHECK, FK composte,
privilegi minimi, NESSUNA funzione SECURITY DEFINER, anteprima monouso, trigger dell'account che ammette il
delegato solo con delega, sede, bersaglio e anteprima consumata nella stessa transazione, downgrade fail
closed. Dati sintetici.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
import pytest

from hcm_backend import migrate
from tests import conservazione_ambiente as amb
from tests import privacy_ambiente as pa
from tests.account_ambiente import Azienda, azienda_nuova, inserisci, svuota_rettifiche_di_prova
from tests.test_migrazione_0017 import come
from tests.test_migrazione_0023 import ANONIMIZZA, LIMITA, rifiuto
from tests.versione_testa import VERSIONE_TESTA

pytestmark = pytest.mark.db
TABELLA = "privacy_action_preview"
CREA = (
    "INSERT INTO privacy_action_preview (tenant_id, actor_id, target_id, action, reason_code, "
    "target_version, expires_at) VALUES (%s, %s, %s, %s, 'richiesta_interessato', 1, %s) "
)
CONSUMA = "UPDATE privacy_action_preview SET consumed_at = transaction_timestamp() WHERE id = %s"


def fra(minuti: int) -> datetime:
    """Un istante rispetto all'orologio REALE del database (created_at vale il default, non si scrive)."""
    return datetime.now(UTC) + timedelta(minutes=minuti)


@pytest.fixture(scope="module")
def schema(owner_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "upgrade", "head")
    yield owner_dsn
    amb.svuota_conservazione_di_prova(owner_dsn)
    pa.svuota_privacy_di_prova(owner_dsn)
    svuota_rettifiche_di_prova(owner_dsn)
    migrate.run(owner_dsn, "downgrade", "base")


def delega(schema: str, az: Azienda, a: uuid.UUID, d: uuid.UUID, *sedi: uuid.UUID) -> None:
    with come(schema, az.id) as c:
        for s in sedi or (az.s1,):
            c.execute(
                "INSERT INTO delegation (tenant_id, account_id, kind, site_id, granted_by) "
                "VALUES (%s, %s, 'gdpr', %s, %s)",
                (az.id, a, s, d),
            )


def anteprima(
    dsn: str, az: Azienda, attore: uuid.UUID, bersaglio: uuid.UUID, azione: str = "anonimizza"
) -> uuid.UUID:
    with come(dsn, az.id) as c:
        riga = c.execute(CREA + "RETURNING id", (az.id, attore, bersaglio, azione, fra(15))).fetchone()
    assert riga is not None
    return riga[0]  # type: ignore[no-any-return]


def prova(
    dsn: str,
    az: Azienda,
    attore: uuid.UUID,
    bersaglio: uuid.UUID,
    azione: str = "anonimizza",
    *,
    consuma: uuid.UUID | None = None,
) -> psycopg.Error | None:
    """Come la conferma: (se indicata) consuma l'anteprima e cambia lo stato privacy, in UNA transazione.
    Torna l'errore del database o None se e riuscita (la transazione si conclude con commit)."""
    try:
        with come(dsn, az.id) as c:
            if consuma is not None:
                c.execute(CONSUMA, (consuma,))
            c.execute(ANONIMIZZA if azione == "anonimizza" else LIMITA, (attore, bersaglio))
    except psycopg.Error as exc:
        return exc
    return None


def hint(e: psycopg.Error | None) -> str | None:
    assert isinstance(e, psycopg.errors.CheckViolation), e
    return e.diag.message_hint


def privacy(schema: str, az: Azienda, account: uuid.UUID) -> str:
    with come(schema, az.id) as c:
        r = c.execute("SELECT privacy_state FROM account WHERE id = %s", (account,)).fetchone()
    assert r is not None
    return str(r[0])


# --- Struttura -----------------------------------------------------------------------------------------


def test_anteprima_rls_forzata_policy_con_using_e_with_check_e_fk_composte(schema: str) -> None:
    with come(schema) as c:
        assert c.execute(
            "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = %s", (TABELLA,)
        ).fetchone() == (True, True)
        assert c.execute(
            "SELECT polname, polqual IS NOT NULL, polwithcheck IS NOT NULL, polcmd FROM pg_policy "
            "WHERE polrelid = %s::regclass",
            (TABELLA,),
        ).fetchall() == [(f"{TABELLA}_tenant", True, True, "*")]
        # Ordinamento in Python: ORDER BY in SQL dipende dalla collation (C in locale, en_US in CI).
        assert sorted(
            r[0]
            for r in c.execute(
                "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conrelid = %s::regclass "
                "AND contype = 'f'",
                (TABELLA,),
            ).fetchall()
        ) == [
            "FOREIGN KEY (tenant_id) REFERENCES tenant(id)",
            "FOREIGN KEY (tenant_id, actor_id) REFERENCES account(tenant_id, id)",
            "FOREIGN KEY (tenant_id, target_id) REFERENCES account(tenant_id, id)",
        ]
        # solo UUID, codici e istanti: nessuna colonna di testo libero ne di dati personali
        assert {
            r[0]
            for r in c.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_name = %s", (TABELLA,)
            )
        } == {
            "id",
            "tenant_id",
            "actor_id",
            "target_id",
            "action",
            "reason_code",
            "target_version",
            "created_at",
            "expires_at",
            "consumed_at",
        }


def test_privilegi_minimi_e_nessuna_funzione_definer(schema: str) -> None:
    with come(schema) as c:
        for ruolo in ("hcm_runtime", "hcm_maintenance", "hcm_retention"):
            for priv in ("DELETE", "TRUNCATE", "REFERENCES", "TRIGGER"):
                assert c.execute(
                    "SELECT has_table_privilege(%s, %s, %s)", (ruolo, TABELLA, priv)
                ).fetchone() == (False,), (ruolo, priv)
        for ruolo in ("hcm_maintenance", "hcm_retention"):
            for priv in ("SELECT", "INSERT", "UPDATE"):
                assert c.execute(
                    "SELECT has_any_column_privilege(%s, %s, %s)", (ruolo, TABELLA, priv)
                ).fetchone() == (False,), (ruolo, priv)
        assert c.execute(
            "SELECT has_table_privilege('hcm_runtime', %s, 'SELECT'), "
            "has_column_privilege('hcm_runtime', %s, 'target_id', 'INSERT'), "
            "has_column_privilege('hcm_runtime', %s, 'consumed_at', 'UPDATE'), "
            "has_column_privilege('hcm_runtime', %s, 'consumed_at', 'INSERT')",
            (TABELLA, TABELLA, TABELLA, TABELLA),
        ).fetchone() == (True, True, True, False)
        for colonna in ("id", "tenant_id", "actor_id", "target_id", "action", "reason_code", "expires_at"):
            assert c.execute(
                "SELECT has_column_privilege('hcm_runtime', %s, %s, 'UPDATE')", (TABELLA, colonna)
            ).fetchone() == (False,), colonna
        assert c.execute(
            "SELECT count(*) FROM pg_proc WHERE prosecdef AND proname IN "
            "('privacy_delega_valida', 'account_privacy_invarianti', 'privacy_action_preview_invarianti')"
        ).fetchone() == (0,)
        assert c.execute(
            "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = 'hcm_runtime'"
        ).fetchone() == (False, False)


# --- Isolamento fra aziende (ruolo applicativo reale) ---------------------------------------------------


def test_il_runtime_vede_e_scrive_solo_la_propria_azienda(schema: str, app_dsn: str) -> None:
    a, b = azienda_nuova(schema), azienda_nuova(schema)
    da, db_ = inserisci(schema, a, "direzione", [a.s1]), inserisci(schema, b, "direzione", [b.s1])
    oa, ob = inserisci(schema, a, "operatore", [a.s1]), inserisci(schema, b, "operatore", [b.s1])
    pa_, pb = anteprima(app_dsn, a, da, oa), anteprima(app_dsn, b, db_, ob)  # positivo: il proprio contesto
    for dsn_ruolo, az, proprio in ((app_dsn, a, pa_), (schema, a, pa_), (app_dsn, b, pb), (schema, b, pb)):
        with come(dsn_ruolo, az.id) as c:
            assert c.execute("SELECT id FROM privacy_action_preview").fetchall() == [(proprio,)]
    with come(app_dsn) as c:  # nessun contesto: nulla (fail closed)
        assert c.execute("SELECT count(*) FROM privacy_action_preview").fetchone() == (0,)
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute(CREA, (b.id, db_, ob, "limita", fra(15)))  # WITH CHECK
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.ForeignKeyViolation):
        c.execute(CREA, (a.id, da, ob, "limita", fra(15)))  # FK composta
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.ForeignKeyViolation):
        c.execute(CREA, (a.id, db_, oa, "limita", fra(15)))
    with come(app_dsn, b.id) as c:  # dall'altra azienda l'anteprima non si consuma (non la vede)
        assert c.execute(CONSUMA, (pa_,)).rowcount == 0
    with come(app_dsn, a.id) as c:
        assert c.execute(CONSUMA, (pa_,)).rowcount == 1  # positivo


def test_vincoli_di_forma_e_nessuna_cancellazione(schema: str, app_dsn: str) -> None:
    a = azienda_nuova(schema)
    d = inserisci(schema, a, "direzione", [a.s1])
    o = inserisci(schema, a, "operatore", [a.s1])
    pid = anteprima(app_dsn, a, d, o)
    for sql, args, tipo in (
        (CREA, (a.id, d, o, "cancella", fra(15)), "azione"),
        (CREA, (a.id, d, o, "limita", fra(-60)), "scadenza non dopo la creazione"),
    ):
        with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):
            c.execute(sql, args)
        assert tipo
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute("DELETE FROM privacy_action_preview WHERE id = %s", (pid,))
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute(
            "UPDATE privacy_action_preview SET expires_at = expires_at + interval '1 day'"
        )  # colonna senza UPDATE
    with come(app_dsn, a.id) as c:
        assert c.execute(CONSUMA, (pid,)).rowcount == 1  # positivo, e solo una volta
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):
        c.execute(CONSUMA, (pid,))
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):  # ne altro orario
        c.execute(
            "UPDATE privacy_action_preview SET consumed_at = now() + interval '1 hour' WHERE id = %s", (pid,)
        )


# --- Il database ammette il delegato solo alle condizioni di DEC-51 -----------------------------------------


def test_il_delegato_agisce_solo_con_delega_sede_bersaglio_e_anteprima_consumata(
    schema: str, app_dsn: str
) -> None:
    a = azienda_nuova(schema)
    d = inserisci(schema, a, "direzione", [a.s1, a.s2])
    am = inserisci(schema, a, "amministrativo", [a.s1, a.s2])
    o = inserisci(schema, a, "operatore", [a.s1])
    delega(schema, a, am, d)  # delega gdpr su S1
    # senza anteprima: il database rifiuta, anche con la delega
    assert hint(prova(app_dsn, a, am, o)) == "attore_non_direzione"
    # anteprima non consumata, o consumata in un'altra transazione: rifiutato
    pid = anteprima(app_dsn, a, am, o)
    assert hint(prova(app_dsn, a, am, o)) == "attore_non_direzione"
    with come(app_dsn, a.id) as c:
        c.execute(CONSUMA, (pid,))
    assert hint(prova(app_dsn, a, am, o)) == "attore_non_direzione"  # consumata prima: non vale
    # anteprima di un altro attore o per un altro bersaglio o per un'altra azione: rifiutato
    o2 = inserisci(schema, a, "operatore", [a.s1])
    for attore_p, bersaglio_p, azione_p in ((d, o2, "anonimizza"), (am, o, "anonimizza"), (am, o2, "limita")):
        p = anteprima(app_dsn, a, attore_p, bersaglio_p, azione_p)
        assert hint(prova(app_dsn, a, am, o2, "anonimizza", consuma=p)) == "attore_non_direzione", (attore_p,)
    assert privacy(schema, a, o2) == "normale"
    # positivo: anteprima dell'attore per quel bersaglio e quell'azione, consumata nella stessa transazione
    p = anteprima(app_dsn, a, am, o2)
    assert prova(app_dsn, a, am, o2, consuma=p) is None
    assert privacy(schema, a, o2) == "anonimizzato"
    p = anteprima(app_dsn, a, am, o, "limita")
    assert prova(app_dsn, a, am, o, "limita", consuma=p) is None
    assert privacy(schema, a, o) == "limitato"


def test_il_delegato_mai_su_se_stesso_ne_sulla_direzione_ne_fuori_delega(schema: str, app_dsn: str) -> None:
    a = azienda_nuova(schema)
    d = inserisci(schema, a, "direzione", [a.s1, a.s2])
    am = inserisci(schema, a, "amministrativo", [a.s1, a.s2])
    delega(schema, a, am, d, a.s1, a.s2)
    # DEC-51: sul proprio account
    p = anteprima(app_dsn, a, am, am)
    assert hint(prova(app_dsn, a, am, am, consuma=p)) == "auto_gestione"
    # DEC-51: su un account della Direzione
    d2 = inserisci(schema, a, "direzione", [a.s1])
    p = anteprima(app_dsn, a, am, d2)
    assert hint(prova(app_dsn, a, am, d2, consuma=p)) == "attore_non_direzione"
    # una delega copre S1 ma il bersaglio sta anche su S2: nessun accesso parziale
    am1 = inserisci(schema, a, "amministrativo", [a.s1, a.s2])
    delega(schema, a, am1, d)
    o12 = inserisci(schema, a, "operatore", [a.s1, a.s2])
    p = anteprima(app_dsn, a, am1, o12)
    assert hint(prova(app_dsn, a, am1, o12, consuma=p)) == "attore_non_direzione"
    delega(schema, a, am1, d, a.s2)  # ora entrambe: positivo
    assert prova(app_dsn, a, am1, o12, consuma=anteprima(app_dsn, a, am1, o12)) is None
    # delega revocata: rifiutato
    o3 = inserisci(schema, a, "operatore", [a.s1])
    with come(schema, a.id) as c:
        c.execute("UPDATE delegation SET revoked_at = now(), revoked_by = %s WHERE account_id = %s", (d, am1))
    assert hint(prova(app_dsn, a, am1, o3, consuma=anteprima(app_dsn, a, am1, o3))) == "attore_non_direzione"
    assert privacy(schema, a, o3) == "normale"


def test_il_delegato_non_agisce_con_un_deny_ne_se_sospeso_ne_senza_sede(schema: str, app_dsn: str) -> None:
    a = azienda_nuova(schema)
    d = inserisci(schema, a, "direzione", [a.s1, a.s2])
    am = inserisci(schema, a, "amministrativo", [a.s1])
    delega(schema, a, am, d)
    o, o2, o3 = (inserisci(schema, a, "operatore", [a.s1]) for _ in range(3))
    with come(schema, a.id) as c:
        c.execute(
            "INSERT INTO permission_exception (tenant_id, account_id, permission_key, scope_site_id, effect, "
            "granted_by) VALUES (%s, %s, 'gdpr.cancellazione', %s, 'deny', %s)",
            (a.id, am, a.s1, d),
        )
    # il deny sulla cancellazione ferma l'anonimizzazione ma non la limitazione (altra chiave)
    assert hint(prova(app_dsn, a, am, o, consuma=anteprima(app_dsn, a, am, o))) == "attore_non_direzione"
    assert prova(app_dsn, a, am, o, "limita", consuma=anteprima(app_dsn, a, am, o, "limita")) is None
    # amministrativo sospeso: rifiutato
    with come(schema, a.id) as c:
        c.execute("UPDATE account SET status = 'sospeso' WHERE id = %s", (am,))
    assert hint(prova(app_dsn, a, am, o2, "limita", consuma=anteprima(app_dsn, a, am, o2, "limita"))) == (
        "attore_non_direzione"
    )
    # bersaglio senza sedi attive: nessuna sede coperta da una delega, rifiutato
    with come(schema, a.id) as c:
        c.execute("UPDATE account SET status = 'attivo' WHERE id = %s", (am,))
        c.execute(
            "UPDATE account_site_scope SET revoked_at = now(), revoked_by = %s WHERE account_id = %s", (d, o3)
        )
    assert hint(prova(app_dsn, a, am, o3, "limita", consuma=anteprima(app_dsn, a, am, o3, "limita"))) == (
        "attore_non_direzione"
    )
    # rimane invariato il comportamento della Direzione (0023): non serve alcuna anteprima
    assert prova(app_dsn, a, d, o2, "limita") is None
    o4 = inserisci(schema, a, "operatore", [a.s1])
    assert hint(rifiuto(app_dsn, a, LIMITA, uuid.uuid4(), o4)) == "attore_non_direzione"
    assert hint(rifiuto(app_dsn, a, ANONIMIZZA, d, d)) == "auto_gestione"


def test_il_blocco_legale_ferma_anche_il_delegato(schema: str, app_dsn: str) -> None:
    a = azienda_nuova(schema)
    d = inserisci(schema, a, "direzione", [a.s1])
    am = inserisci(schema, a, "amministrativo", [a.s1])
    o = inserisci(schema, a, "operatore", [a.s1])
    delega(schema, a, am, d)
    amb.blocco(schema, a.id, "storico_operativo", o, d)
    assert hint(prova(app_dsn, a, am, o, consuma=anteprima(app_dsn, a, am, o))) == "blocco_legale_attivo"
    assert prova(app_dsn, a, am, o, "limita", consuma=anteprima(app_dsn, a, am, o, "limita")) is None


# --- Rollback fail closed ----------------------------------------------------------------------------------


def test_downgrade_rifiuta_con_anteprime_poi_riporta_la_funzione_di_0023(schema: str, app_dsn: str) -> None:
    a = azienda_nuova(schema)
    d = inserisci(schema, a, "direzione", [a.s1])
    am = inserisci(schema, a, "amministrativo", [a.s1])
    o = inserisci(schema, a, "operatore", [a.s1])
    anteprima(app_dsn, a, am, o)
    with pytest.raises(Exception, match="downgrade 0024 rifiutato"):
        migrate.run(schema, "downgrade", "0023")
    with come(schema, a.id) as c:  # nessuna modifica
        assert c.execute("SELECT version_num FROM alembic_version").fetchone() == (VERSIONE_TESTA,)
        assert c.execute("SELECT count(*) FROM privacy_action_preview").fetchone() == (1,)
    pa.svuota_privacy_di_prova(schema)
    migrate.run(schema, "downgrade", "0023")
    with come(schema, a.id) as c:
        assert c.execute("SELECT version_num FROM alembic_version").fetchone() == ("0023",)
        assert c.execute("SELECT to_regclass('privacy_action_preview')").fetchone() == (None,)
        assert c.execute(
            "SELECT count(*) FROM pg_proc WHERE proname IN ('privacy_delega_valida', "
            "'privacy_action_preview_invarianti')"
        ).fetchone() == (0,)
        corpo = c.execute(
            "SELECT prosrc FROM pg_proc WHERE proname = 'account_privacy_invarianti'"
        ).fetchone()
        assert corpo is not None and "privacy_delega_valida" not in corpo[0]
    # con la funzione di 0023 il delegato non passa piu, la Direzione si
    am2 = inserisci(schema, a, "amministrativo", [a.s1])
    assert hint(rifiuto(app_dsn, a, LIMITA, am2, o)) == "attore_non_direzione"
    with come(app_dsn, a.id) as c:
        assert c.execute(LIMITA, (d, o)).rowcount == 1
    pa.svuota_privacy_di_prova(schema)
    migrate.run(schema, "upgrade", "head")
    with come(schema, a.id) as c:
        assert c.execute("SELECT version_num FROM alembic_version").fetchone() == (VERSIONE_TESTA,)
        assert c.execute("SELECT to_regclass('privacy_action_preview')").fetchone() != (None,)


def _usato(_: Any) -> None:  # pragma: no cover
    return None


def test_created_at_non_si_scrive_e_la_conferma_oltre_la_scadenza_e_rifiutata_dal_database(
    schema: str, app_dsn: str
) -> None:
    a = azienda_nuova(schema)
    d = inserisci(schema, a, "direzione", [a.s1])
    o = inserisci(schema, a, "operatore", [a.s1])
    ok = anteprima(app_dsn, a, d, o)  # positivo: created_at vale il default
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute(
            "INSERT INTO privacy_action_preview (tenant_id, actor_id, target_id, action, reason_code, "
            "target_version, created_at, expires_at) VALUES (%s, %s, %s, 'limita', 'obbligo_legale', 1, "
            "%s, %s)",
            (a.id, d, o, datetime.now(UTC) - timedelta(days=1), fra(15)),
        )
    # scadenza breve, trascorsa: il consumo e rifiutato dal trigger anche aggirando l'applicazione
    with come(app_dsn, a.id) as c:
        scaduta = c.execute(
            CREA + "RETURNING id", (a.id, d, o, "limita", fra(0) + timedelta(seconds=1))
        ).fetchone()
    assert scaduta is not None
    time.sleep(1.2)
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):
        c.execute(CONSUMA, (scaduta[0],))
    with come(app_dsn, a.id) as c:  # positivo: quella ancora valida si consuma
        assert c.execute(CONSUMA, (ok,)).rowcount == 1
