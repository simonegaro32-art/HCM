"""Migrazione 0029: marchio dell'azienda, nome mostrato e logo PNG (W-CFG-005; REQ-CFG-005).

Ruoli reali (proprietario, runtime, manutenzione, conservazione, piattaforma). Provati: forma dello schema,
RLS FORCE con policy unica USING e WITH CHECK su entrambe le tabelle (positivo e negativo cross-tenant col
ruolo applicativo, contesto assente = nessuna riga), FK composte (nessun legame fra aziende), CHECK su nome,
logo, firma PNG, dimensione e hash (ricalcolato dal database), `version` e `updated_at` dal database,
`tenant_id` immutabile, eventi di sola aggiunta per chiunque (UPDATE, DELETE, TRUNCATE anche del
proprietario), inventario dei privilegi minimi, downgrade fail closed con righe e pulito senza, nuovo
upgrade. Dati sintetici.
"""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Iterator
from typing import Any

import psycopg
import pytest

from hcm_backend import migrate
from tests.account_ambiente import Azienda, azienda_nuova, inserisci
from tests.marchio_ambiente import png, svuota_marchio_di_prova
from tests.versione_testa import VERSIONE_TESTA

pytestmark = pytest.mark.db
TABELLE = ("tenant_branding", "tenant_branding_event")
ALTRI_RUOLI = ("hcm_maintenance", "hcm_retention", "hcm_platform")
LOGO = png(4, 4)
HASH = hashlib.sha256(LOGO).digest()


@pytest.fixture(scope="module")
def schema(owner_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "upgrade", "head")
    yield owner_dsn
    svuota_marchio_di_prova(owner_dsn)
    migrate.run(owner_dsn, "downgrade", "base")


@pytest.fixture(autouse=True)
def _pulito(schema: str) -> Iterator[None]:
    yield
    svuota_marchio_di_prova(schema)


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


def marchio(
    dsn: str, az: Azienda, attore: uuid.UUID, nome: str | None = None, logo: bytes | None = None
) -> None:
    with come(dsn, az.id) as c:
        c.execute(
            "INSERT INTO tenant_branding (tenant_id, display_name, logo_png, logo_sha256, updated_by) "
            "VALUES (%s, %s, %s, %s, %s)",
            (az.id, nome, logo, None if logo is None else hashlib.sha256(logo).digest(), attore),
        )
        c.commit()


def evento(
    dsn: str, az: Azienda, attore: uuid.UUID, azione: str, prima: str | None = None, dopo: str | None = None,
    sha: bytes | None = None,
) -> None:  # fmt: skip
    with come(dsn, az.id) as c:
        c.execute(
            "INSERT INTO tenant_branding_event (tenant_id, action, actor_account_id, name_before, "
            "name_after, logo_sha256) VALUES (%s, %s, %s, %s, %s, %s)",
            (az.id, azione, attore, prima, dopo, sha),
        )
        c.commit()


def test_schema_dopo_la_0029_rls_force_e_una_policy_con_using_e_with_check(schema: str) -> None:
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
            assert c.execute(f"SELECT count(*) FROM {tabella}").fetchone() == (0,)  # noqa: S608 - nessun dato


def test_inventario_privilegi_runtime_a_colonne_nessuno_per_gli_altri_ruoli(schema: str) -> None:
    with psycopg.connect(schema) as c:
        for tabella in TABELLE:
            for priv in ("DELETE", "TRUNCATE", "REFERENCES", "TRIGGER"):
                assert c.execute(
                    "SELECT has_table_privilege('hcm_runtime', %s, %s)", (tabella, priv)
                ).fetchone() == (False,), (tabella, priv)
            assert c.execute(  # UPDATE di tabella mai: solo a colonne
                "SELECT has_table_privilege('hcm_runtime', %s, 'UPDATE')", (tabella,)
            ).fetchone() == (False,)
            for ruolo in ALTRI_RUOLI:
                for priv in ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE"):
                    assert c.execute(
                        "SELECT has_table_privilege(%s, %s, %s)", (ruolo, tabella, priv)
                    ).fetchone() == (False,), (ruolo, tabella, priv)
        # il marchio si legge; gli eventi si scrivono soltanto (il runtime non li legge)
        assert c.execute(
            "SELECT has_table_privilege('hcm_runtime', 'tenant_branding', 'SELECT')"
        ).fetchone() == (True,)
        assert c.execute(
            "SELECT has_table_privilege('hcm_runtime', 'tenant_branding_event', 'SELECT')"
        ).fetchone() == (False,)
        ammesse = {
            ("tenant_branding", "INSERT"): {
                "tenant_id", "display_name", "logo_png", "logo_sha256", "updated_by"
            },
            ("tenant_branding", "UPDATE"): {"display_name", "logo_png", "logo_sha256", "updated_by"},
            ("tenant_branding_event", "INSERT"): {
                "tenant_id", "action", "actor_account_id", "name_before", "name_after", "logo_sha256"
            },
            ("tenant_branding_event", "UPDATE"): set(),
        }  # fmt: skip
        for (tabella, priv), attese in ammesse.items():
            colonne = [
                r[0]
                for r in c.execute(
                    "SELECT column_name FROM information_schema.columns WHERE table_name = %s", (tabella,)
                )
            ]
            for colonna in colonne:
                assert c.execute(
                    "SELECT has_column_privilege('hcm_runtime', %s, %s, %s)", (tabella, colonna, priv)
                ).fetchone() == (colonna in attese,), (tabella, priv, colonna)


def test_rls_cross_tenant_con_il_ruolo_applicativo_positivo_e_negativo(schema: str, app_dsn: str) -> None:
    a, b = azienda_nuova(schema), azienda_nuova(schema)
    da, db_ = inserisci(schema, a, "direzione", [a.s1]), inserisci(schema, b, "direzione", [b.s1])
    marchio(app_dsn, a, da, "Alfa", LOGO)  # positivo: il runtime scrive nella propria azienda
    marchio(app_dsn, b, db_, "Beta")
    evento(app_dsn, a, da, "logo_caricato", sha=HASH)
    evento(app_dsn, b, db_, "nome_cambiato", None, "Beta")
    with come(app_dsn, a.id) as c:
        assert c.execute("SELECT tenant_id, display_name FROM tenant_branding").fetchall() == [(a.id, "Alfa")]
    with come(app_dsn, b.id) as c:
        assert c.execute("SELECT display_name, logo_png FROM tenant_branding").fetchall() == [("Beta", None)]
    with come(app_dsn, None) as c:  # contesto assente: fail closed
        assert c.execute("SELECT count(*) FROM tenant_branding").fetchone() == (0,)
    # il proprietario, con FORCE, vede solo l'azienda del contesto
    with come(schema, a.id) as c:
        assert c.execute("SELECT count(*) FROM tenant_branding_event").fetchone() == (1,)
        assert c.execute("SELECT count(*) FROM tenant_branding").fetchone() == (1,)
    with come(schema, None) as c:
        assert c.execute("SELECT count(*) FROM tenant_branding").fetchone() == (0,)
        assert c.execute("SELECT count(*) FROM tenant_branding_event").fetchone() == (0,)
    with come(app_dsn, None) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute("INSERT INTO tenant_branding (tenant_id, updated_by) VALUES (%s, %s)", (a.id, da))
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):  # WITH CHECK
        c.execute("INSERT INTO tenant_branding (tenant_id, updated_by) VALUES (%s, %s)", (b.id, db_))
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute(
            "INSERT INTO tenant_branding_event (tenant_id, action, actor_account_id) "
            "VALUES (%s, 'logo_tolto', %s)",
            (b.id, db_),
        )
    with come(app_dsn, a.id) as c:  # UPDATE di una riga altrui: invisibile, nessuna riga toccata
        assert (
            c.execute(
                "UPDATE tenant_branding SET display_name = 'Hack' WHERE tenant_id = %s", (b.id,)
            ).rowcount
            == 0
        )
        assert c.execute("UPDATE tenant_branding SET display_name = 'Hack'").rowcount == 1  # la propria
        c.rollback()
    with come(app_dsn, b.id) as c:
        assert c.execute("SELECT display_name FROM tenant_branding").fetchall() == [("Beta",)]


def test_fk_composta_dell_attore_nessun_legame_fra_aziende(schema: str, app_dsn: str) -> None:
    a, b = azienda_nuova(schema), azienda_nuova(schema)
    da, db_ = inserisci(schema, a, "direzione", [a.s1]), inserisci(schema, b, "direzione", [b.s1])
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        marchio(app_dsn, a, db_, "Alfa")  # attore di un'altra azienda
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        evento(app_dsn, a, db_, "logo_tolto")
    marchio(app_dsn, a, da, "Alfa")  # controllo positivo
    evento(app_dsn, a, da, "logo_tolto")
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.ForeignKeyViolation):
        c.execute("UPDATE tenant_branding SET updated_by = %s", (db_,))


def test_una_sola_riga_per_azienda_e_check_su_nome_logo_firma_dimensione_e_hash(
    schema: str, app_dsn: str
) -> None:
    az = azienda_nuova(schema)
    d = inserisci(schema, az, "direzione", [az.s1])
    marchio(app_dsn, az, d, "Alfa", LOGO)
    with pytest.raises(psycopg.errors.UniqueViolation):
        marchio(app_dsn, az, d)
    altra = azienda_nuova(schema)
    da = inserisci(schema, altra, "direzione", [altra.s1])
    for nome in ("", "x" * 121):
        with pytest.raises(psycopg.errors.CheckViolation):
            marchio(app_dsn, altra, da, nome)
    marchio(app_dsn, altra, da, "x" * 120)  # estremo valido
    with come(app_dsn, altra.id) as c:
        c.execute("UPDATE tenant_branding SET display_name = NULL")  # NULL = nome di registro
        c.commit()
    grande = png(4, 4, prima_di_idat=[])[:8] + b"\x00" * (262_144 - 8 + 1)
    esatto = png(4, 4)[:8] + b"\x00" * (262_144 - 8)
    GIF = b"GIF89a" + b"\x00" * 20
    cattivi = {
        "logo senza hash": ("logo_png", "logo_sha256", LOGO, None),
        "hash senza logo": ("logo_png", "logo_sha256", None, HASH),
        "hash sbagliato": ("logo_png", "logo_sha256", LOGO, hashlib.sha256(b"altro").digest()),
        "senza firma": ("logo_png", "logo_sha256", GIF, hashlib.sha256(GIF).digest()),
        "oltre 256 KB": ("logo_png", "logo_sha256", grande, hashlib.sha256(grande).digest()),
        "troppo corto": ("logo_png", "logo_sha256", b"\x89PNG", hashlib.sha256(b"\x89PNG").digest()),
    }  # fmt: skip
    for _, (_, _, dati, impronta) in cattivi.items():
        with come(app_dsn, altra.id) as c, pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute("UPDATE tenant_branding SET logo_png = %s, logo_sha256 = %s", (dati, impronta))
    with come(app_dsn, altra.id) as c:  # estremo valido: esattamente 256 KB con firma e hash giusto
        c.execute(
            "UPDATE tenant_branding SET logo_png = %s, logo_sha256 = %s",
            (esatto, hashlib.sha256(esatto).digest()),
        )
        c.commit()


def test_version_e_updated_at_dal_database_tenant_id_immutabile(schema: str, app_dsn: str) -> None:
    a, b = azienda_nuova(schema), azienda_nuova(schema)
    da = inserisci(schema, a, "direzione", [a.s1])
    marchio(app_dsn, a, da, "Alfa")
    with come(app_dsn, a.id) as c:
        v1 = c.execute("SELECT version, updated_at, created_at FROM tenant_branding").fetchone()
        assert v1 is not None and v1[0] == 1
        c.execute("UPDATE tenant_branding SET display_name = 'Beta'")
        c.execute("UPDATE tenant_branding SET logo_png = %s, logo_sha256 = %s", (LOGO, HASH))
        v3 = c.execute("SELECT version, updated_at, created_at FROM tenant_branding").fetchone()
        assert v3 is not None and v3[0] == 3 and v3[1] > v1[1] and v3[2] == v1[2]
        for colonna in ("version", "updated_at", "created_at", "tenant_id"):  # il runtime non le sceglie
            with pytest.raises(psycopg.errors.InsufficientPrivilege), c.transaction():
                c.execute(f"UPDATE tenant_branding SET {colonna} = {colonna}")  # noqa: S608
        with pytest.raises(psycopg.errors.InsufficientPrivilege), c.transaction():
            c.execute(
                "INSERT INTO tenant_branding (tenant_id, updated_by, version) VALUES (%s, %s, 9)", (b.id, da)
            )
        c.commit()
    with come(schema, a.id) as c:  # anche il proprietario: lo ferma il trigger; la versione la riscrive lui
        for sql in (
            "UPDATE tenant_branding SET tenant_id = gen_random_uuid()",
            "UPDATE tenant_branding SET created_at = now()",
        ):
            with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
                c.execute(sql)
        c.execute("UPDATE tenant_branding SET version = 99")
        assert c.execute("SELECT version FROM tenant_branding").fetchone() == (4,)
        c.rollback()


def test_evento_azioni_nomi_e_hash_coerenti_con_l_azione(schema: str, app_dsn: str) -> None:
    az = azienda_nuova(schema)
    d = inserisci(schema, az, "direzione", [az.s1])
    validi: list[tuple[str, str | None, str | None, bytes | None]] = [
        ("nome_cambiato", None, "Nuovo", None),  # da nome di registro a nome scelto
        ("nome_cambiato", "Vecchio", None, None),  # ritorno al nome di registro
        ("nome_cambiato", "Vecchio", "Nuovo", None),
        ("logo_caricato", None, None, HASH),
        ("logo_tolto", None, None, None),
    ]
    for azione, prima, dopo, impronta in validi:
        evento(app_dsn, az, d, azione, prima, dopo, impronta)
    incoerenti: list[tuple[str, str | None, str | None, bytes | None]] = [
        ("nome_cambiato", None, None, None),
        ("nome_cambiato", "A", "A", None),
        ("nome_cambiato", "A", "B", HASH),
        ("nome_cambiato", "", "B", None),
        ("nome_cambiato", "A", "x" * 121, None),
        ("logo_caricato", None, None, None),
        ("logo_caricato", "A", None, HASH),
        ("logo_caricato", None, None, b"corto"),
        ("logo_tolto", "A", None, None),
        ("logo_tolto", None, None, HASH),
        ("cancellato", None, None, None),
    ]
    for azione, prima, dopo, impronta in incoerenti:
        with pytest.raises(psycopg.errors.CheckViolation):
            evento(app_dsn, az, d, azione, prima, dopo, impronta)
    with come(app_dsn, az.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute("INSERT INTO tenant_branding_event (tenant_id, action, actor_account_id, created_at) "
                  "VALUES (%s, 'logo_tolto', %s, now())", (az.id, d))  # fmt: skip
    with come(schema, az.id) as c:
        assert c.execute(
            "SELECT count(*), count(DISTINCT id), bool_and(created_at IS NOT NULL) FROM tenant_branding_event"
        ).fetchone() == (5, 5, True)


def test_eventi_di_sola_aggiunta_per_chiunque_update_delete_truncate(
    schema: str, app_dsn: str, maint_dsn: str
) -> None:
    az = azienda_nuova(schema)
    d = inserisci(schema, az, "direzione", [az.s1])
    evento(app_dsn, az, d, "logo_tolto")
    mutazione = "UPDATE tenant_branding_event SET action = 'logo_caricato'"
    with come(app_dsn, az.id) as c:  # il runtime non ha UPDATE ne DELETE: lo ferma il privilegio
        for sql in (mutazione, "DELETE FROM tenant_branding_event", "TRUNCATE tenant_branding_event"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege), c.transaction():
                c.execute(sql)
    with come(schema, az.id) as c:  # il proprietario ha il privilegio: lo ferma il trigger (55000)
        for sql in (mutazione, "DELETE FROM tenant_branding_event", "TRUNCATE tenant_branding_event"):
            with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState), c.transaction():
                c.execute(sql)
    with come(maint_dsn, az.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute("SELECT * FROM tenant_branding_event")
    with come(maint_dsn, az.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute("SELECT * FROM tenant_branding")
    with come(schema, az.id) as c:
        assert c.execute("SELECT count(*) FROM tenant_branding_event").fetchone() == (1,)


@pytest.mark.parametrize("con", ["marchio", "evento"])
def test_downgrade_rifiutato_con_righe_poi_pulito_e_nuovo_upgrade(
    schema: str, app_dsn: str, con: str
) -> None:
    az = azienda_nuova(schema)
    d = inserisci(schema, az, "direzione", [az.s1])
    if con == "marchio":
        marchio(app_dsn, az, d)
    else:
        evento(app_dsn, az, d, "logo_tolto")
    with pytest.raises(Exception, match="downgrade 0029 rifiutato"):
        migrate.run(schema, "downgrade", "0028")
    assert versione(schema) == VERSIONE_TESTA  # nessuna modifica
    with come(schema, az.id) as c:
        assert c.execute("SELECT count(*) FROM tenant_branding").fetchone() == (
            (1,) if con == "marchio" else (0,)
        )
    svuota_marchio_di_prova(schema)
    migrate.run(schema, "downgrade", "0028")
    assert versione(schema) == "0028"
    with psycopg.connect(schema) as c:
        for tabella in TABELLE:
            assert c.execute("SELECT to_regclass(%s)", (tabella,)).fetchone() == (None,)
        for funzione in ("tenant_branding_invarianti", "tenant_branding_sola_aggiunta"):
            assert c.execute("SELECT count(*) FROM pg_proc WHERE proname = %s", (funzione,)).fetchone() == (
                0,
            )
        assert c.execute("SELECT to_regclass('qualification')").fetchone() != (None,)  # la 0028 resta
    migrate.run(schema, "upgrade", "head")
    assert versione(schema) == VERSIONE_TESTA
    with come(app_dsn, az.id) as c:
        assert c.execute("SELECT count(*) FROM tenant_branding").fetchone() == (0,)
