"""Schema dei permessi col ruolo applicativo reale (W-SEC-001; DAT-003, DAT-019; HCM-14 ST-01/03).

Per `permission_exception` e `delegation`: RLS con USING e WITH CHECK (positivo e negativo, due aziende),
nessun
contesto = nessuna riga, nessun DELETE per il runtime, chiavi composte fra aziende, CHECK (auto-concessione,
allow solo per sede, revoca coerente), unicita delle voci attive, trigger (bersaglio e concedente ammessi,
solo revoca, nessun inizio futuro), migrazione 0008 su e giu con analisi del rollback. Dati sintetici.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import psycopg
import pytest

from hcm_backend import migrate
from tests.account_ambiente import Azienda, azienda_nuova, inserisci
from tests.versione_testa import VERSIONE_TESTA

pytestmark = pytest.mark.db
D, A, O = "direzione", "amministrativo", "operatore"  # noqa: E741
INS_ECC = (
    "INSERT INTO permission_exception "
    "(tenant_id, account_id, permission_key, scope_site_id, effect, granted_by) "
    "VALUES (%s, %s, %s, %s, %s, %s)"
)
INS_DEL = (
    "INSERT INTO delegation (tenant_id, account_id, kind, site_id, granted_by) VALUES (%s, %s, %s, %s, %s)"
)
CHIAVE = "account.ordinari.gestire"


@pytest.fixture(scope="module")
def schema(owner_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "upgrade", "head")
    yield owner_dsn
    migrate.run(owner_dsn, "downgrade", "base")


@contextmanager
def come(dsn: str, tenant: uuid.UUID | None) -> Iterator[psycopg.Connection[Any]]:
    with psycopg.connect(dsn) as c:
        if tenant is not None:
            c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant),))
        yield c


class Mondo:
    def __init__(self, dsn: str) -> None:
        self.az: Azienda = azienda_nuova(dsn)
        self.d = inserisci(dsn, self.az, D, [self.az.s1])
        self.a = inserisci(dsn, self.az, A, [self.az.s1])
        self.o = inserisci(dsn, self.az, O, [self.az.s1])


@pytest.fixture
def due(schema: str, app_dsn: str) -> tuple[Mondo, Mondo]:
    a, b = Mondo(schema), Mondo(schema)
    for m in (a, b):
        with come(app_dsn, m.az.id) as c:
            c.execute(INS_ECC, (m.az.id, m.a, CHIAVE, m.az.s1, "deny", m.d))
            c.execute(INS_DEL, (m.az.id, m.a, "gdpr", m.az.s1, m.d))
    return a, b


@pytest.mark.parametrize("tabella", ["permission_exception", "delegation"])
def test_rls_ogni_azienda_vede_solo_le_proprie_voci(
    app_dsn: str, due: tuple[Mondo, Mondo], tabella: str
) -> None:
    a, b = due
    conta = f"SELECT count(*) FROM {tabella}"  # noqa: S608
    for propria, altra in ((a, b), (b, a)):
        with come(app_dsn, propria.az.id) as c:
            assert c.execute(conta + " WHERE tenant_id = %s", (propria.az.id,)).fetchone() == (1,), "positivo"
            assert c.execute(conta + " WHERE tenant_id = %s", (altra.az.id,)).fetchone() == (0,)
            assert c.execute(conta).fetchone() == (1,)
    with come(app_dsn, None) as c:
        assert c.execute(conta).fetchone() == (0,), "senza contesto, nessuna riga"
    with come(app_dsn, uuid.uuid4()) as c:
        assert c.execute(conta).fetchone() == (0,)


def test_rls_scrittura_cross_tenant_negata_e_nessuna_modifica_dell_altra(
    app_dsn: str, due: tuple[Mondo, Mondo]
) -> None:
    a, b = due
    with come(app_dsn, a.az.id) as c:
        for sql, args in (
            (INS_ECC, (b.az.id, b.a, CHIAVE, b.az.s2, "deny", b.d)),
            (INS_DEL, (b.az.id, b.a, "gdpr", b.az.s2, b.d)),
        ):
            # Respinto dalla RLS (WITH CHECK) o, prima, dal trigger che non vede il bersaglio altrui.
            with (
                pytest.raises((psycopg.errors.InsufficientPrivilege, psycopg.errors.CheckViolation)),
                c.transaction(),
            ):
                c.execute(sql, args)
        assert (
            c.execute("UPDATE permission_exception SET revoked_at = now(), revoked_by = %s", (a.d,)).rowcount
            == 1
        )
        assert c.execute("UPDATE delegation SET revoked_at = now(), revoked_by = %s", (a.d,)).rowcount == 1
    with come(app_dsn, b.az.id) as c:
        assert c.execute("SELECT count(*) FROM permission_exception WHERE revoked_at IS NULL").fetchone() == (
            1,
        )
        assert c.execute("SELECT count(*) FROM delegation WHERE revoked_at IS NULL").fetchone() == (1,)


def test_fk_composte_vietano_riferimenti_fra_aziende(app_dsn: str, due: tuple[Mondo, Mondo]) -> None:
    a, b = due
    with come(app_dsn, a.az.id) as c:
        for sql, args in (
            (INS_ECC, (a.az.id, b.a, CHIAVE, a.az.s1, "deny", a.d)),  # account di un'altra azienda
            (INS_ECC, (a.az.id, a.o, CHIAVE, b.az.s1, "deny", a.d)),  # sede di un'altra azienda
            (INS_ECC, (a.az.id, a.o, CHIAVE, a.az.s1, "deny", b.d)),  # concedente di un'altra azienda
            (INS_DEL, (a.az.id, a.a, "configurazione", b.az.s1, a.d)),
        ):
            with (
                pytest.raises((psycopg.errors.ForeignKeyViolation, psycopg.errors.CheckViolation)),
                c.transaction(),
            ):
                c.execute(sql, args)


def test_il_runtime_non_cancella_e_non_fa_ddl(app_dsn: str, due: tuple[Mondo, Mondo]) -> None:
    a, _ = due
    with come(app_dsn, a.az.id) as c:
        for tabella in ("permission_exception", "delegation"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege), c.transaction():
                c.execute(f"DELETE FROM {tabella}")  # noqa: S608
            with pytest.raises(psycopg.errors.InsufficientPrivilege), c.transaction():
                c.execute(f"TRUNCATE {tabella}")


def test_vincoli_check_e_unicita(app_dsn: str, due: tuple[Mondo, Mondo]) -> None:
    a, _ = due
    t = a.az.id
    with come(app_dsn, t) as c:
        casi = (
            (INS_ECC, (t, a.o, CHIAVE, None, "allow", a.d)),  # allow solo per sede
            (INS_ECC, (t, a.o, CHIAVE, a.az.s1, "forse", a.d)),
            (INS_ECC, (t, a.o, "Chiave Maiuscola", a.az.s1, "deny", a.d)),
            (INS_ECC, (t, a.o, "senzapunto", a.az.s1, "deny", a.d)),
            (INS_ECC, (t, a.d, CHIAVE, a.az.s1, "deny", a.d)),  # auto-concessione (e bersaglio D)
            (INS_DEL, (t, a.a, "audit", a.az.s1, a.d)),
            (INS_DEL, (t, a.a, "gdpr", None, a.d)),  # delega sempre per sede
        )
        for sql, args in casi:
            with (
                pytest.raises((psycopg.errors.CheckViolation, psycopg.errors.NotNullViolation)),
                c.transaction(),
            ):
                c.execute(sql, args)
        # Unicita delle voci attive, anche per "tutte le sedi" (NULL non distinto).
        c.execute(INS_ECC, (t, a.o, CHIAVE, None, "deny", a.d))
        with pytest.raises(psycopg.errors.UniqueViolation), c.transaction():
            c.execute(INS_ECC, (t, a.o, CHIAVE, None, "deny", a.d))
        with pytest.raises(psycopg.errors.UniqueViolation), c.transaction():
            c.execute(INS_DEL, (t, a.a, "gdpr", a.az.s1, a.d))
        # Dopo la revoca la stessa voce si puo riconcedere (positivo).
        c.execute("UPDATE delegation SET revoked_at = now(), revoked_by = %s WHERE kind = 'gdpr'", (a.d,))
        c.execute(INS_DEL, (t, a.a, "gdpr", a.az.s1, a.d))
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():  # revoca incoerente
            c.execute("UPDATE permission_exception SET revoked_at = now() WHERE scope_site_id IS NULL")


def test_trigger_bersaglio_e_concedente(app_dsn: str, due: tuple[Mondo, Mondo]) -> None:
    a, _ = due
    t = a.az.id
    with come(app_dsn, t) as c:
        errori = (
            (INS_ECC, (t, a.d, CHIAVE, a.az.s1, "deny", a.a)),  # concede un A, e il bersaglio e un D
            (INS_ECC, (t, a.o, CHIAVE, a.az.s1, "deny", a.a)),  # concede un A
            (INS_ECC, (t, a.o, CHIAVE, a.az.s1, "deny", a.o)),  # concede un O
            (INS_DEL, (t, a.o, "gdpr", a.az.s1, a.d)),  # delega a un O
            (INS_DEL, (t, a.d, "gdpr", a.az.s1, a.a)),  # delega a un D
            (INS_DEL, (t, a.a, "configurazione", a.az.s1, a.a)),  # concede un A
        )
        for sql, args in errori:
            with (
                pytest.raises((psycopg.errors.CheckViolation, psycopg.errors.IntegrityError)),
                c.transaction(),
            ):
                c.execute(sql, args)
        c.execute(INS_ECC, (t, a.o, CHIAVE, a.az.s1, "deny", a.d))  # positivo: eccezione a un O dal D
        c.execute(INS_DEL, (t, a.a, "configurazione", a.az.s1, a.d))  # positivo: delega a un A dal D
    # Un concedente D sospeso non concede piu.
    with psycopg.connect(app_dsn) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(t),))
        c.execute("UPDATE account SET status = 'sospeso' WHERE id = %s", (a.d,))
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute(INS_DEL, (t, a.a, "gdpr", a.az.s1, a.d))
    # Senza contesto tenant il trigger non trova nulla: fail closed (la RLS lo respinge prima o dopo).
    with come(app_dsn, None) as c:
        with pytest.raises((psycopg.errors.CheckViolation, psycopg.errors.InsufficientPrivilege)):
            c.execute(INS_DEL, (t, a.a, "gdpr", a.az.s1, a.d))


def test_trigger_solo_revoca(app_dsn: str, due: tuple[Mondo, Mondo]) -> None:
    a, _ = due
    with come(app_dsn, a.az.id) as c:
        modifiche = (
            "UPDATE permission_exception SET effect = 'allow'",
            "UPDATE permission_exception SET permission_key = 'altra.chiave'",
            "UPDATE permission_exception SET scope_site_id = NULL",
            "UPDATE permission_exception SET granted_by = account_id",
            "UPDATE permission_exception SET effective_from = now() + interval '1 day'",
            "UPDATE delegation SET kind = 'configurazione'",
            "UPDATE delegation SET site_id = gen_random_uuid()",
            "UPDATE delegation SET granted_at = now() - interval '1 day'",
        )
        for sql in modifiche:
            with (
                pytest.raises((psycopg.errors.CheckViolation, psycopg.errors.IntegrityError)),
                c.transaction(),
            ):
                c.execute(sql)
        for tabella in ("permission_exception", "delegation"):  # la revoca e ammessa una volta sola
            q = f"UPDATE {tabella} SET revoked_at = now(), revoked_by = %s"  # noqa: S608
            assert c.execute(q, (a.d,)).rowcount == 1
            with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
                c.execute(q, (a.d,))
            with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
                c.execute(f"UPDATE {tabella} SET revoked_at = NULL, revoked_by = NULL")  # noqa: S608


def test_nessun_inizio_futuro_ne_voce_gia_revocata_in_inserimento(
    app_dsn: str, due: tuple[Mondo, Mondo]
) -> None:
    a, _ = due
    t = a.az.id
    with come(app_dsn, t) as c:
        for sql in (
            "INSERT INTO permission_exception (tenant_id, account_id, permission_key, scope_site_id, effect, "
            "granted_by, effective_from) VALUES (%s, %s, %s, %s, 'deny', %s, now() + interval '1 hour')",
        ):
            with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
                c.execute(sql, (t, a.o, "operativo.slot.consultare", a.az.s1, a.d))
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute(
                "INSERT INTO delegation (tenant_id, account_id, kind, site_id, granted_by, revoked_at, "
                "revoked_by) VALUES (%s, %s, 'gdpr', %s, %s, now(), %s)",
                (t, a.a, a.az.s2, a.d, a.d),
            )


def test_migrazione_0008_su_giu_e_risalita_con_dati(owner_dsn: str, app_dsn: str) -> None:
    """Rollback: il downgrade elimina eccezioni e deleghe (solo quelle); la risalita riparte da zero."""
    migrate.run(owner_dsn, "downgrade", "base")
    migrate.run(owner_dsn, "upgrade", "0007")
    with psycopg.connect(owner_dsn) as c:
        assert c.execute("SELECT to_regclass('permission_exception') IS NULL").fetchone() == (True,)
    migrate.run(owner_dsn, "upgrade", "head")
    m = Mondo(owner_dsn)
    with come(app_dsn, m.az.id) as c:
        c.execute(INS_ECC, (m.az.id, m.a, CHIAVE, m.az.s1, "deny", m.d))
        c.execute(INS_DEL, (m.az.id, m.a, "gdpr", m.az.s1, m.d))
    migrate.run(owner_dsn, "downgrade", "0007")
    with psycopg.connect(owner_dsn) as c:
        assert c.execute(
            "SELECT to_regclass('permission_exception') IS NULL, to_regclass('delegation') IS NULL"
        ).fetchone() == (True, True)
        assert c.execute(
            "SELECT count(*) FROM pg_proc "
            "WHERE proname IN ('permission_exception_invarianti', 'delegation_invarianti')"
        ).fetchone() == (0,)
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(m.az.id),))
        assert c.execute("SELECT count(*) FROM account").fetchone() == (3,), "gli account di 0007 restano"
    migrate.run(owner_dsn, "upgrade", "head")
    with psycopg.connect(owner_dsn) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(m.az.id),))
        assert c.execute("SELECT count(*) FROM permission_exception").fetchone() == (0,)
        assert c.execute("SELECT version_num FROM alembic_version").fetchone() == (VERSIONE_TESTA,)  # head


def test_trigger_revoca_solo_da_d_attivo_o_da_a_per_le_riduzioni_e_mai_nel_futuro(
    app_dsn: str, due: tuple[Mondo, Mondo]
) -> None:
    a, _ = due
    t = a.az.id
    revoca = "UPDATE {} SET revoked_at = {}, revoked_by = %s"
    with come(app_dsn, t) as c:
        for tabella in ("permission_exception", "delegation"):
            for chi in (a.o,):  # un O non revoca mai
                with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
                    c.execute(revoca.format(tabella, "now()"), (chi,))
            with pytest.raises(psycopg.errors.CheckViolation), c.transaction():  # revoca nel futuro
                c.execute(revoca.format(tabella, "now() + interval '1 hour'"), (a.d,))
        # un A non toglie un deny (sarebbe un'estensione dei permessi)...
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute(revoca.format("permission_exception", "now()"), (a.a,))
        # ...una delega non la revoca finche il bersaglio ha ancora un ambito attivo su quella sede...
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute(revoca.format("delegation", "now()"), (a.a,))
        # ...ma la revoca una volta tolta la sede (riduzione, come la PATCH che toglie la sede)
        c.execute(
            "UPDATE account_site_scope SET revoked_at = now(), revoked_by = %s WHERE account_id = %s",
            (a.d, a.a),
        )
        assert c.execute(revoca.format("delegation", "now()"), (a.a,)).rowcount == 1
        # un D sospeso non revoca piu (la modifica di stato si annulla con il savepoint)
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute("UPDATE account SET status = 'sospeso' WHERE id = %s", (a.d,))
            c.execute(revoca.format("permission_exception", "now()"), (a.d,))
        # positivo: un D attivo revoca il deny
        assert c.execute(revoca.format("permission_exception", "now()"), (a.d,)).rowcount == 1


def test_trigger_inserimento_bersaglio_disattivato_e_sede_fuori_dagli_ambiti(
    app_dsn: str, due: tuple[Mondo, Mondo]
) -> None:
    a, _ = due
    t = a.az.id
    with come(app_dsn, t) as c:
        # sede non fra gli ambiti attivi del bersaglio (a.o ha solo S1)
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute(INS_ECC, (t, a.o, CHIAVE, a.az.s2, "deny", a.d))
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute(INS_DEL, (t, a.a, "configurazione", a.az.s2, a.d))
        # positivo: sede fra gli ambiti, e "tutte le sedi" (NULL) per un deny
        c.execute(INS_ECC, (t, a.o, CHIAVE, a.az.s1, "deny", a.d))
        c.execute(INS_ECC, (t, a.o, "operativo.slot.consultare", None, "deny", a.d))
        # ambito revocato: la sede non e piu fra quelli attivi
        c.execute(
            "UPDATE account_site_scope SET revoked_at = now(), revoked_by = %s WHERE account_id = %s",
            (a.d, a.a),
        )
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute(INS_DEL, (t, a.a, "configurazione", a.az.s1, a.d))
        # bersaglio disattivato
        c.execute("UPDATE account SET status = 'disattivato' WHERE id = %s", (a.o,))
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute(INS_ECC, (t, a.o, "operativo.viste.salvare", None, "deny", a.d))


def test_check_revoca_non_precede_l_inizio_della_voce(app_dsn: str, due: tuple[Mondo, Mondo]) -> None:
    a, _ = due
    with come(app_dsn, a.az.id) as c:
        for tabella, inizio in (("permission_exception", "effective_from"), ("delegation", "granted_at")):
            q = f"UPDATE {tabella} SET revoked_at = {inizio} - interval '1 day', revoked_by = %s"  # noqa: S608
            with pytest.raises(psycopg.errors.CheckViolation) as e, c.transaction():
                c.execute(q, (a.d,))
            assert "revoca_dopo_inizio" in str(e.value)
            ok = f"UPDATE {tabella} SET revoked_at = now(), revoked_by = %s"  # noqa: S608
            assert c.execute(ok, (a.d,)).rowcount == 1, "positivo: la revoca di adesso passa"


def test_hint_concedente_non_attivo_solo_per_chi_non_e_un_d_attivo(
    app_dsn: str, due: tuple[Mondo, Mondo]
) -> None:
    a, _ = due
    with come(app_dsn, a.az.id) as c:
        c.execute("UPDATE account SET status = 'sospeso' WHERE id = %s", (a.d,))
        with pytest.raises(psycopg.errors.CheckViolation) as e, c.transaction():
            c.execute("UPDATE delegation SET revoked_at = now(), revoked_by = %s", (a.d,))
        assert e.value.diag.message_hint == "concedente_non_attivo"
        with pytest.raises(psycopg.errors.CheckViolation) as e, c.transaction():
            c.execute(INS_DEL, (a.az.id, a.a, "configurazione", a.az.s1, a.d))
        assert e.value.diag.message_hint == "concedente_non_attivo"
        c.execute("UPDATE account SET status = 'attivo' WHERE id = %s", (a.d,))
        with pytest.raises(psycopg.errors.CheckViolation) as e, c.transaction():  # un O: altra invariante
            c.execute("UPDATE delegation SET revoked_at = now(), revoked_by = %s", (a.o,))
        assert e.value.diag.message_hint is None
