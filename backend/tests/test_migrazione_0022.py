"""Migrazione 0022: privilegi minimi del runtime sui blocchi legali (W-HIS-003; DEC-49).

Ruoli reali. La tabella, RLS FORCE e le policy sono di 0021 e non cambiano: qui si prova che restano e che
il runtime ha solo gli INSERT e gli UPDATE di colonna delle rotte. Rollback: toglie privilegi e indice, non
perde nessun blocco. Dati sintetici.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator

import psycopg
import pytest

from hcm_backend import migrate
from tests import conservazione_ambiente as amb
from tests.account_ambiente import azienda_nuova, inserisci, svuota_rettifiche_di_prova
from tests.test_migrazione_0017 import come
from tests.versione_testa import VERSIONE_TESTA

pytestmark = pytest.mark.db
COLONNE_INSERT = {"tenant_id", "category", "aggregate_ref", "basis_ref", "authorized_by"}
COLONNE_UPDATE = {"lifted_at", "lifted_by"}


@pytest.fixture(scope="module")
def schema(owner_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "upgrade", "head")
    yield owner_dsn
    amb.svuota_conservazione_di_prova(owner_dsn)
    svuota_rettifiche_di_prova(owner_dsn)
    migrate.run(owner_dsn, "downgrade", "base")


def _colonne(c: psycopg.Connection, ruolo: str, privilegio: str) -> set[str]:
    nomi = [
        r[0]
        for r in c.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name = 'legal_hold'"
        ).fetchall()
    ]
    return {
        n
        for n in nomi
        if c.execute(
            "SELECT has_column_privilege(%s, 'legal_hold', %s, %s)", (ruolo, n, privilegio)
        ).fetchone()
        == (True,)
    }


def test_privilegi_di_colonna_del_runtime_e_nulla_agli_altri_ruoli(schema: str) -> None:
    with come(schema) as c:
        ins = _colonne(c, "hcm_runtime", "INSERT")
        upd = _colonne(c, "hcm_runtime", "UPDATE")
        # i privilegi di tabella restano negati: solo colonne
        for ruolo in ("hcm_runtime", "hcm_retention", "hcm_maintenance"):
            for priv in ("DELETE", "TRUNCATE", "REFERENCES", "TRIGGER"):
                assert c.execute(
                    "SELECT has_table_privilege(%s, 'legal_hold', %s)", (ruolo, priv)
                ).fetchone() == (False,)
        for ruolo in ("hcm_retention", "hcm_maintenance"):
            assert _colonne(c, ruolo, "INSERT") == set() and _colonne(c, ruolo, "UPDATE") == set()
        assert c.execute("SELECT has_table_privilege('hcm_runtime', 'legal_hold', 'SELECT')").fetchone() == (
            True,
        )
    assert (ins, upd) == (COLONNE_INSERT, COLONNE_UPDATE)  # id, imposed_at e i campi della revoca: no INSERT


def test_rls_forzata_e_policy_con_using_e_with_check_restano(schema: str) -> None:
    with come(schema) as c:
        assert c.execute(
            "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = 'legal_hold'"
        ).fetchone() == (True, True)
        pol = c.execute(
            "SELECT polname, polqual IS NOT NULL, polwithcheck IS NOT NULL FROM pg_policy "
            "WHERE polrelid = 'legal_hold'::regclass"
        ).fetchall()
        assert pol == [("legal_hold_tenant", True, True)]
        assert c.execute(
            "SELECT rolbypassrls, rolsuper FROM pg_roles WHERE rolname = 'hcm_runtime'"
        ).fetchone() == (False, False)


def test_il_runtime_scrive_solo_per_la_direzione_e_solo_la_revoca(schema: str, app_dsn: str) -> None:
    a = azienda_nuova(schema)
    altra = azienda_nuova(schema)
    d = inserisci(schema, a, "direzione", [a.s1])
    amm = inserisci(schema, a, "amministrativo", [a.s1])
    d_altra = inserisci(schema, altra, "direzione", [altra.s1])
    ins = (
        "INSERT INTO legal_hold (tenant_id, category, aggregate_ref, basis_ref, authorized_by) "
        "VALUES (%s, 'storico_operativo', %s, 'contenzioso', %s) RETURNING id"
    )
    rif = uuid.uuid4()
    with come(app_dsn, a.id) as c:  # positivo
        hold = c.execute(ins, (a.id, rif, d)).fetchone()
        assert hold is not None
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation, match="Direzione"):
        c.execute(ins, (a.id, uuid.uuid4(), amm))
    with (
        come(app_dsn, a.id) as c,
        pytest.raises((psycopg.errors.CheckViolation, psycopg.errors.InsufficientPrivilege)),
    ):
        c.execute(ins, (altra.id, uuid.uuid4(), d_altra))  # tenant diverso dal contesto
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.UniqueViolation):
        c.execute(ins, (a.id, rif, d))  # un solo blocco attivo
    with come(app_dsn, a.id) as c:
        assert (
            c.execute(
                "UPDATE legal_hold SET lifted_at = clock_timestamp(), lifted_by = %s WHERE id = %s",
                (d, hold[0]),
            ).rowcount
            == 1
        )
        assert (
            c.execute(ins, (a.id, rif, d)).fetchone() is not None
        )  # dopo la revoca se ne puo imporre un altro
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState):
        c.execute("UPDATE legal_hold SET lifted_at = NULL, lifted_by = NULL WHERE id = %s", (hold[0],))
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute("UPDATE legal_hold SET category = 'audit_sicurezza' WHERE id = %s", (hold[0],))
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState):
        c.execute(
            "UPDATE legal_hold SET lifted_at = clock_timestamp(), lifted_by = %s WHERE id = %s", (d, hold[0])
        )
    amb.svuota_conservazione_di_prova(schema)


def test_il_database_rifiuta_una_revoca_nel_futuro_e_ammette_la_tolleranza(schema: str, app_dsn: str) -> None:
    a = azienda_nuova(schema)
    d = inserisci(schema, a, "direzione", [a.s1])
    ins = (
        "INSERT INTO legal_hold (tenant_id, category, aggregate_ref, basis_ref, authorized_by) "
        "VALUES (%s, 'storico_operativo', %s, 'contenzioso', %s) RETURNING id"
    )
    with come(app_dsn, a.id) as c:
        hold = c.execute(ins, (a.id, uuid.uuid4(), d)).fetchone()
    assert hold is not None
    sql = "UPDATE legal_hold SET lifted_at = clock_timestamp() + %s::interval, lifted_by = %s WHERE id = %s"
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation, match="futuro"):
        c.execute(sql, ("1 hour", d, hold[0]))
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation, match="futuro"):
        c.execute(sql, ("1 minute", d, hold[0]))
    with come(schema, a.id) as c:  # nessuna revoca e passata
        assert c.execute("SELECT lifted_at FROM legal_hold WHERE id = %s", (hold[0],)).fetchone() == (None,)
    with come(app_dsn, a.id) as c:  # positivo: entro la tolleranza (clock skew) la revoca passa
        assert c.execute(sql, ("1 second", d, hold[0])).rowcount == 1
    amb.svuota_conservazione_di_prova(schema)


def test_downgrade_toglie_privilegi_e_indice_senza_perdere_blocchi_e_la_risalita_li_ridona(
    schema: str, app_dsn: str
) -> None:
    a = azienda_nuova(schema)
    d = inserisci(schema, a, "direzione", [a.s1])
    hold = amb.blocco(schema, a.id, "storico_operativo", uuid.uuid4(), d)
    migrate.run(schema, "downgrade", "0021")
    with come(schema, a.id) as c:
        assert c.execute("SELECT version_num FROM alembic_version").fetchone() == ("0021",)
        assert c.execute("SELECT to_regclass('legal_hold_unico_attivo')").fetchone() == (None,)
        assert _colonne(c, "hcm_runtime", "INSERT") == set() and _colonne(c, "hcm_runtime", "UPDATE") == set()
        assert c.execute("SELECT lifted_at FROM legal_hold WHERE id = %s", (hold,)).fetchone() == (None,)
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute(
            "INSERT INTO legal_hold (tenant_id, category, aggregate_ref, basis_ref, authorized_by) "
            "VALUES (%s, 'storico_operativo', gen_random_uuid(), 'contenzioso', %s)",
            (a.id, d),
        )
    with come(app_dsn, a.id) as c:  # il blocco resta visibile e quindi attivo per il job
        assert c.execute("SELECT count(*) FROM legal_hold WHERE lifted_at IS NULL").fetchone() == (1,)
    migrate.run(schema, "upgrade", "head")
    with come(schema, a.id) as c:
        assert c.execute("SELECT version_num FROM alembic_version").fetchone() == (VERSIONE_TESTA,)
        assert _colonne(c, "hcm_runtime", "INSERT") == COLONNE_INSERT
    amb.svuota_conservazione_di_prova(schema)
