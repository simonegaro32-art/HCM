"""Migrazione 0028: cataloghi di qualifiche, dotazioni e prestazioni (W-CFG-007; REQ-CFG-007).

Ruoli reali (proprietario, runtime, manutenzione, conservazione, piattaforma). Provati: forma dello schema,
RLS FORCE con policy unica USING e WITH CHECK su ogni tabella (positivo e negativo cross-tenant col ruolo
applicativo, contesto assente = nessuna riga), FK composte (nessun legame fra aziende), codice unico senza
distinzione di maiuscole e per azienda, codice e identificativo immutabili con `version` incrementata dal
database, CHECK su durata e conteggio, FK del requisito di dotazione per ruolo nella STESSA revisione,
`current_revision_id` solo di una revisione della stessa prestazione, continuita delle revisioni, requisiti
solo nella transazione della revisione e solo con elementi attivi, sola aggiunta per chiunque (UPDATE, DELETE,
TRUNCATE anche del proprietario), inventario dei privilegi minimi, downgrade fail closed con righe e pulito
senza, nuovo upgrade. Dati sintetici.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from typing import Any

import psycopg
import pytest

from hcm_backend import migrate
from tests.account_ambiente import Azienda, azienda_nuova, inserisci
from tests.cataloghi_ambiente import SOLA_AGGIUNTA, inserisci_voce, svuota_cataloghi_di_prova
from tests.versione_testa import VERSIONE_TESTA

pytestmark = pytest.mark.db
TABELLE = (
    "qualification",
    "equipment_type",
    "service_catalog",
    "service_revision",
    "service_role_requirement",
    "service_equipment_requirement",
    "catalog_event",
)
ENTITA = ("qualification", "equipment_type", "service_catalog")
RIFIUTO_LEGAME = (psycopg.errors.ForeignKeyViolation, psycopg.errors.CheckViolation)
ALTRI_RUOLI = ("hcm_maintenance", "hcm_retention", "hcm_platform")


@pytest.fixture(scope="module")
def schema(owner_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "upgrade", "head")
    yield owner_dsn
    svuota_cataloghi_di_prova(owner_dsn)
    migrate.run(owner_dsn, "downgrade", "base")


@pytest.fixture(autouse=True)
def _pulito(schema: str) -> Iterator[None]:
    yield
    svuota_cataloghi_di_prova(schema)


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


def prestazione(
    dsn: str,
    az: Azienda,
    attore: uuid.UUID,
    codice: str = "P1",
    ruoli: tuple[tuple[uuid.UUID, int], ...] = (),
    dotazioni: tuple[tuple[uuid.UUID, uuid.UUID | None], ...] = (),
    durata: int = 1800,
) -> tuple[uuid.UUID, uuid.UUID, dict[uuid.UUID, uuid.UUID]]:
    """Prestazione con la revisione 1 e i requisiti, in UNA transazione (come fa il servizio). Ritorna
    (prestazione, revisione, requisiti di ruolo per qualifica)."""
    with come(dsn, az.id) as c:
        s = c.execute(
            "INSERT INTO service_catalog (tenant_id, code, name) VALUES (%s, %s, 'Prestazione') RETURNING id",
            (az.id, codice),
        ).fetchone()
        assert s is not None
        r = c.execute(
            "INSERT INTO service_revision (tenant_id, service_id, revision_no, duration_s, actor_account_id) "
            "VALUES (%s, %s, 1, %s, %s) RETURNING id",
            (az.id, s[0], durata, attore),
        ).fetchone()
        assert r is not None
        per_ruolo: dict[uuid.UUID, uuid.UUID] = {}
        for qualifica, n in ruoli:
            x = c.execute(
                "INSERT INTO service_role_requirement (tenant_id, service_revision_id, "
                "qualification_id, count) "
                "VALUES (%s, %s, %s, %s) RETURNING id",
                (az.id, r[0], qualifica, n),
            ).fetchone()
            assert x is not None
            per_ruolo[qualifica] = x[0]
        for tipo, per_q in dotazioni:
            c.execute(
                "INSERT INTO service_equipment_requirement (tenant_id, service_revision_id, "
                "equipment_type_id, "
                "role_requirement_id) VALUES (%s, %s, %s, %s)",
                (az.id, r[0], tipo, None if per_q is None else per_ruolo[per_q]),
            )
        c.execute("UPDATE service_catalog SET current_revision_id = %s WHERE id = %s", (r[0], s[0]))
        c.commit()
    return s[0], r[0], per_ruolo


def test_schema_dopo_la_0028_rls_force_e_una_policy_con_using_e_with_check(schema: str) -> None:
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
        # il catalogo di una azienda nuova parte vuoto (D10): nessun dato iniziale nella migrazione
        for tabella in TABELLE:
            assert c.execute(f"SELECT count(*) FROM {tabella}").fetchone() == (0,)  # noqa: S608


def test_inventario_privilegi_runtime_a_colonne_nessuno_per_gli_altri_ruoli(schema: str) -> None:
    with psycopg.connect(schema) as c:
        for tabella in TABELLE:
            for priv in ("DELETE", "TRUNCATE", "REFERENCES", "TRIGGER", "UPDATE"):
                assert c.execute(
                    "SELECT has_table_privilege('hcm_runtime', %s, %s)", (tabella, priv)
                ).fetchone() == (False,), (tabella, priv)
            assert c.execute(
                "SELECT has_table_privilege('hcm_runtime', %s, 'SELECT')", (tabella,)
            ).fetchone() == (True,)
            for colonna in ("id", "created_at", "effective_at", "version", "created_xact"):
                esiste = c.execute(
                    "SELECT count(*) FROM information_schema.columns WHERE table_name = %s AND "
                    "column_name = %s",
                    (tabella, colonna),
                ).fetchone()
                if esiste == (1,):  # id, data e versione le mette il database: mai inseribili dal runtime
                    assert c.execute(
                        "SELECT has_column_privilege('hcm_runtime', %s, %s, 'INSERT')", (tabella, colonna)
                    ).fetchone() == (False,), (tabella, colonna)
            for ruolo in ALTRI_RUOLI:
                for priv in ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE"):
                    assert c.execute(
                        "SELECT has_table_privilege(%s, %s, %s)", (ruolo, tabella, priv)
                    ).fetchone() == (False,), (ruolo, tabella, priv)
        # UPDATE a colonne: solo etichetta/nome, stato, revisione corrente (la versione la imposta il trigger)
        permessi = {
            "qualification": {"label", "active"},
            "equipment_type": {"label", "active"},
            "service_catalog": {"name", "active", "current_revision_id"},
        }
        for tabella, ammesse in permessi.items():
            colonne = [
                r[0]
                for r in c.execute(
                    "SELECT column_name FROM information_schema.columns WHERE table_name = %s", (tabella,)
                )
            ]
            for colonna in colonne:
                assert c.execute(
                    "SELECT has_column_privilege('hcm_runtime', %s, %s, 'UPDATE')", (tabella, colonna)
                ).fetchone() == (colonna in ammesse,), (tabella, colonna)
        for tabella in SOLA_AGGIUNTA:  # nessun UPDATE a nessuna colonna
            assert c.execute(
                "SELECT count(*) FROM information_schema.columns c WHERE c.table_name = %s AND "
                "has_column_privilege('hcm_runtime', %s, c.column_name, 'UPDATE')",
                (tabella, tabella),
            ).fetchone() == (0,)


def test_rls_cross_tenant_con_il_ruolo_applicativo_positivo_e_negativo(schema: str, app_dsn: str) -> None:
    a, b = azienda_nuova(schema), azienda_nuova(schema)
    da, db_ = inserisci(schema, a, "direzione", [a.s1]), inserisci(schema, b, "direzione", [b.s1])
    qa = inserisci_voce(
        app_dsn, a.id, "qualification", "INF"
    )  # positivo: il runtime scrive nella propria azienda
    qb = inserisci_voce(app_dsn, b.id, "qualification", "INF")  # stesso codice in un'altra azienda: ammesso
    ea = inserisci_voce(app_dsn, a.id, "equipment_type", "LET")
    prestazione(app_dsn, a, da, "P1", ((qa, 1),), ((ea, qa),))
    prestazione(app_dsn, b, db_, "P1", ((qb, 2),))
    for tabella in TABELLE:
        with come(app_dsn, a.id) as c:  # solo la propria azienda
            assert {r[0] for r in c.execute(f"SELECT tenant_id FROM {tabella}")} <= {a.id}, tabella  # noqa: S608
        with come(app_dsn, None) as c:  # contesto assente: fail closed
            assert c.execute(f"SELECT count(*) FROM {tabella}").fetchone() == (0,), tabella  # noqa: S608
    with come(app_dsn, a.id) as c:
        assert c.execute("SELECT id FROM qualification").fetchall() == [(qa,)]
        assert c.execute("SELECT count(*) FROM service_role_requirement").fetchone() == (1,)
    with come(app_dsn, b.id) as c:
        assert c.execute("SELECT count(*) FROM service_role_requirement").fetchone() == (1,)
        assert c.execute("SELECT count(*) FROM equipment_type").fetchone() == (0,)
    with come(app_dsn, None) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute("INSERT INTO qualification (tenant_id, code, label) VALUES (%s, 'X1', 'X')", (a.id,))
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):  # WITH CHECK
        c.execute("INSERT INTO qualification (tenant_id, code, label) VALUES (%s, 'X1', 'X')", (b.id,))
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute(
            "INSERT INTO catalog_event (tenant_id, object_type, object_id, action, actor_account_id, "
            "label_after) VALUES (%s, 'qualification', %s, 'creato', %s, 'Nome')",
            (b.id, qb, db_),
        )
    with come(app_dsn, a.id) as c:  # UPDATE di una riga altrui: invisibile, nessuna riga toccata
        assert c.execute("UPDATE qualification SET label = 'Hack' WHERE id = %s", (qb,)).rowcount == 0
    with come(app_dsn, b.id) as c:
        assert c.execute("SELECT label FROM qualification").fetchall() == [("Etichetta",)]


def test_fk_composte_nessun_legame_fra_aziende_nemmeno_col_contesto_giusto(schema: str, app_dsn: str) -> None:
    a, b = azienda_nuova(schema), azienda_nuova(schema)
    da, db_ = inserisci(schema, a, "direzione", [a.s1]), inserisci(schema, b, "direzione", [b.s1])
    qb = inserisci_voce(app_dsn, b.id, "qualification", "INF")
    eb = inserisci_voce(app_dsn, b.id, "equipment_type", "LET")
    sb, rb, _ = prestazione(app_dsn, b, db_, "P1", ((qb, 1),))
    qa = inserisci_voce(app_dsn, a.id, "qualification", "INF")
    sa, ra, _ = prestazione(app_dsn, a, da, "P1", ((qa, 1),))
    with come(app_dsn, a.id) as c:
        # revisione di A su una prestazione di B
        with pytest.raises(psycopg.errors.ForeignKeyViolation), c.transaction():
            c.execute(
                "INSERT INTO service_revision (tenant_id, service_id, revision_no, duration_s, "
                "actor_account_id) "
                "VALUES (%s, %s, 1, 60, %s)",
                (a.id, sb, da),
            )
        # attore di B
        with pytest.raises(psycopg.errors.ForeignKeyViolation), c.transaction():
            c.execute(
                "INSERT INTO service_revision (tenant_id, service_id, revision_no, duration_s, "
                "actor_account_id) "
                "VALUES (%s, %s, 2, 60, %s)",
                (a.id, sa, db_),
            )
        # evento con attore di B
        with pytest.raises(psycopg.errors.ForeignKeyViolation), c.transaction():
            c.execute(
                "INSERT INTO catalog_event (tenant_id, object_type, object_id, action, actor_account_id, "
                "label_after) VALUES (%s, 'service', %s, 'creato', %s, 'Nome')",
                (a.id, sa, db_),
            )
        # revisione corrente di B su una prestazione di A
        with pytest.raises(RIFIUTO_LEGAME), c.transaction():  # prima il trigger, poi la FK composta
            c.execute("UPDATE service_catalog SET current_revision_id = %s WHERE id = %s", (rb, sa))
    # requisiti: qualifica o tipo di B, o revisione di B, nella transazione della revisione di A
    with come(app_dsn, a.id) as c:
        r2 = c.execute(
            "INSERT INTO service_revision (tenant_id, service_id, revision_no, duration_s, actor_account_id) "
            "VALUES (%s, %s, 2, 60, %s) RETURNING id",
            (a.id, sa, da),
        ).fetchone()
        assert r2 is not None
        with pytest.raises(RIFIUTO_LEGAME), c.transaction():
            c.execute(
                "INSERT INTO service_role_requirement (tenant_id, service_revision_id, "
                "qualification_id, count) "
                "VALUES (%s, %s, %s, 1)",
                (a.id, r2[0], qb),
            )
        with pytest.raises(RIFIUTO_LEGAME), c.transaction():
            c.execute(
                "INSERT INTO service_equipment_requirement (tenant_id, service_revision_id, "
                "equipment_type_id) "
                "VALUES (%s, %s, %s)",
                (a.id, r2[0], eb),
            )
        with pytest.raises(RIFIUTO_LEGAME), c.transaction():
            c.execute(
                "INSERT INTO service_role_requirement (tenant_id, service_revision_id, "
                "qualification_id, count) "
                "VALUES (%s, %s, %s, 1)",
                (a.id, rb, qa),
            )
        # positivo: la stessa scrittura con la qualifica propria
        c.execute(
            "INSERT INTO service_role_requirement (tenant_id, service_revision_id, qualification_id, count) "
            "VALUES (%s, %s, %s, 2)",
            (a.id, r2[0], qa),
        )
        c.commit()
    assert ra != rb


def test_codice_unico_senza_maiuscole_formato_e_immutabile_version_dal_database(
    schema: str, app_dsn: str
) -> None:
    a, b = azienda_nuova(schema), azienda_nuova(schema)
    for tabella in ENTITA:
        inserisci_voce(app_dsn, a.id, tabella, "Nord-1")
        with pytest.raises(psycopg.errors.UniqueViolation):
            inserisci_voce(app_dsn, a.id, tabella, "NORD-1")
        inserisci_voce(app_dsn, b.id, tabella, "NORD-1")  # un'altra azienda puo usarlo
        for codice in ("", "-x", "a b", "a" * 33, "a/b", "é1"):
            with pytest.raises(psycopg.errors.CheckViolation):
                inserisci_voce(app_dsn, a.id, tabella, codice)
        colonna = "name" if tabella == "service_catalog" else "label"
        for etichetta in ("", "x" * 121):
            with pytest.raises(psycopg.errors.CheckViolation):
                inserisci_voce(app_dsn, a.id, tabella, "ok1", etichetta)
        with come(app_dsn, a.id) as c:
            assert c.execute(f"SELECT version FROM {tabella}").fetchone() == (1,)  # noqa: S608
            c.execute(f"UPDATE {tabella} SET {colonna} = 'Nuova'")  # noqa: S608
            c.execute(f"UPDATE {tabella} SET active = false")  # noqa: S608
            assert c.execute(f"SELECT version, active FROM {tabella}").fetchone() == (3, False)  # noqa: S608
            for sql in (
                f"UPDATE {tabella} SET code = 'ALTRO'",  # noqa: S608
                f"UPDATE {tabella} SET id = gen_random_uuid()",  # noqa: S608
            ):
                with (
                    pytest.raises(psycopg.errors.InsufficientPrivilege),
                    c.transaction(),
                ):  # il runtime: privilegio
                    c.execute(sql)
        with come(schema, a.id) as c:  # anche il proprietario: lo ferma il trigger
            for sql in (
                f"UPDATE {tabella} SET code = 'ALTRO'",  # noqa: S608
                f"UPDATE {tabella} SET id = gen_random_uuid()",  # noqa: S608
                f"UPDATE {tabella} SET created_at = now()",  # noqa: S608
                f"UPDATE {tabella} SET tenant_id = '{b.id}'",  # noqa: S608
            ):
                with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
                    c.execute(sql)
            # la versione non la sceglie il chiamante: il trigger la riscrive
            c.execute(f"UPDATE {tabella} SET version = 99")  # noqa: S608
            assert c.execute(f"SELECT version FROM {tabella}").fetchone() == (4,)  # noqa: S608
            c.rollback()


def test_check_durata_e_conteggio_continuita_e_ruolo_della_stessa_revisione(
    schema: str, app_dsn: str
) -> None:
    az = azienda_nuova(schema)
    d = inserisci(schema, az, "direzione", [az.s1])
    q1 = inserisci_voce(app_dsn, az.id, "qualification", "Q1")
    q2 = inserisci_voce(app_dsn, az.id, "qualification", "Q2")
    e1 = inserisci_voce(app_dsn, az.id, "equipment_type", "E1")
    for durata in (0, -5):
        with pytest.raises(psycopg.errors.CheckViolation):
            prestazione(app_dsn, az, d, "PX", durata=durata)
    for n in (0, -1):
        with pytest.raises(psycopg.errors.CheckViolation):
            prestazione(app_dsn, az, d, "PY", ((q1, n),))
    s, r1, ruoli = prestazione(app_dsn, az, d, "P1", ((q1, 1), (q2, 2)), ((e1, q1), (e1, None)))
    with come(app_dsn, az.id) as c:
        assert c.execute(
            "SELECT current_revision_id FROM service_catalog WHERE id = %s", (s,)
        ).fetchone() == (r1,)
        # stessa qualifica due volte nella stessa revisione, stessa dotazione due volte: UNIQUE
        r = c.execute(
            "INSERT INTO service_revision (tenant_id, service_id, revision_no, duration_s, actor_account_id) "
            "VALUES (%s, %s, 2, 60, %s) RETURNING id",
            (az.id, s, d),
        ).fetchone()
        assert r is not None
        c.execute(
            "INSERT INTO service_role_requirement (tenant_id, service_revision_id, qualification_id, count) "
            "VALUES (%s, %s, %s, 1)",
            (az.id, r[0], q1),
        )
        with pytest.raises(psycopg.errors.UniqueViolation), c.transaction():
            c.execute(
                "INSERT INTO service_role_requirement (tenant_id, service_revision_id, "
                "qualification_id, count) "
                "VALUES (%s, %s, %s, 1)",
                (az.id, r[0], q1),
            )
        # il ruolo della dotazione deve essere della STESSA revisione: ruolo della revisione 1
        # nella 2 = rifiuto
        with pytest.raises(psycopg.errors.ForeignKeyViolation), c.transaction():
            c.execute(
                "INSERT INTO service_equipment_requirement (tenant_id, service_revision_id, "
                "equipment_type_id, "
                "role_requirement_id) VALUES (%s, %s, %s, %s)",
                (az.id, r[0], e1, ruoli[q2]),
            )
        # dotazione comune doppia (NULL non e un jolly: NULLS NOT DISTINCT)
        c.execute(
            "INSERT INTO service_equipment_requirement (tenant_id, service_revision_id, equipment_type_id) "
            "VALUES (%s, %s, %s)",
            (az.id, r[0], e1),
        )
        with pytest.raises(psycopg.errors.UniqueViolation), c.transaction():
            c.execute(
                "INSERT INTO service_equipment_requirement (tenant_id, service_revision_id, "
                "equipment_type_id) "
                "VALUES (%s, %s, %s)",
                (az.id, r[0], e1),
            )
        c.commit()
    # continuita: nessun buco, nessun doppione, mai da 2
    with come(app_dsn, az.id) as c:
        for n in (2, 4, 1):
            with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
                c.execute(
                    "INSERT INTO service_revision (tenant_id, service_id, revision_no, duration_s, "
                    "actor_account_id) VALUES (%s, %s, %s, 60, %s)",
                    (az.id, s, n, d),
                )
        s2 = c.execute(
            "INSERT INTO service_catalog (tenant_id, code, name) VALUES (%s, 'P2', 'Due') RETURNING id",
            (az.id,),
        ).fetchone()
        assert s2 is not None
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute(
                "INSERT INTO service_revision (tenant_id, service_id, revision_no, duration_s, "
                "actor_account_id) "
                "VALUES (%s, %s, 2, 60, %s)",
                (az.id, s2[0], d),
            )


def test_la_revisione_corrente_e_una_revisione_della_stessa_prestazione(schema: str, app_dsn: str) -> None:
    az = azienda_nuova(schema)
    d = inserisci(schema, az, "direzione", [az.s1])
    s1, r1, _ = prestazione(app_dsn, az, d, "P1")
    s2, r2, _ = prestazione(app_dsn, az, d, "P2")
    with come(app_dsn, az.id) as c:
        with pytest.raises(RIFIUTO_LEGAME), c.transaction():  # revisione di un'altra prestazione
            c.execute("UPDATE service_catalog SET current_revision_id = %s WHERE id = %s", (r2, s1))
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():  # NULL
            c.execute("UPDATE service_catalog SET current_revision_id = NULL WHERE id = %s", (s1,))
        # senza cambiare la revisione corrente, l'UPDATE passa
        c.execute("UPDATE service_catalog SET name = 'Altro' WHERE id = %s", (s1,))
        # positivo: revisione 2 creata nella stessa transazione
        n = c.execute(
            "INSERT INTO service_revision (tenant_id, service_id, revision_no, duration_s, actor_account_id) "
            "VALUES (%s, %s, 2, 60, %s) RETURNING id",
            (az.id, s1, d),
        ).fetchone()
        assert n is not None
        c.execute("UPDATE service_catalog SET current_revision_id = %s WHERE id = %s", (n[0], s1))
        c.commit()
    with come(app_dsn, az.id) as c:  # la revisione 1 (transazione precedente) non si rimette
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute("UPDATE service_catalog SET current_revision_id = %s WHERE id = %s", (r1, s1))
    with come(app_dsn, az.id) as c:  # created_xact: ne inseribile ne aggiornabile dal runtime
        with pytest.raises(psycopg.errors.InsufficientPrivilege), c.transaction():
            c.execute(
                "INSERT INTO service_revision (tenant_id, service_id, revision_no, duration_s, "
                "actor_account_id, created_xact) VALUES (%s, %s, 3, 60, %s, '1')",
                (az.id, s1, d),
            )
        with pytest.raises(psycopg.errors.InsufficientPrivilege), c.transaction():
            c.execute("UPDATE service_revision SET created_xact = '1'")
    assert s2 != s1


def test_i_requisiti_solo_nella_transazione_della_revisione_e_solo_con_elementi_attivi(
    schema: str, app_dsn: str
) -> None:
    az = azienda_nuova(schema)
    d = inserisci(schema, az, "direzione", [az.s1])
    q = inserisci_voce(app_dsn, az.id, "qualification", "Q1")
    spenta = inserisci_voce(app_dsn, az.id, "qualification", "Q2", attiva=False)
    spento = inserisci_voce(app_dsn, az.id, "equipment_type", "E2", attiva=False)
    # elemento disattivato: rifiutato dal database (seconda barriera), nella transazione della revisione
    with pytest.raises(psycopg.errors.CheckViolation):
        prestazione(app_dsn, az, d, "P1", ((spenta, 1),))
    with pytest.raises(psycopg.errors.CheckViolation):
        prestazione(app_dsn, az, d, "P1", ((q, 1),), ((spento, None),))
    s, r1, _ = prestazione(app_dsn, az, d, "P1", ((q, 1),))  # positivo
    # revisione chiusa (transazione precedente): nessun requisito aggiunto in un secondo momento
    with come(app_dsn, az.id) as c, pytest.raises(psycopg.errors.CheckViolation):
        c.execute(
            "INSERT INTO service_role_requirement (tenant_id, service_revision_id, qualification_id, count) "
            "VALUES (%s, %s, %s, 1)",
            (az.id, r1, q),
        )
    with come(app_dsn, az.id) as c, pytest.raises(psycopg.errors.CheckViolation):
        c.execute(
            "INSERT INTO service_equipment_requirement (tenant_id, service_revision_id, equipment_type_id) "
            "VALUES (%s, %s, %s)",
            (az.id, r1, inserisci_voce(app_dsn, az.id, "equipment_type", "E1")),
        )
    assert s is not None


@pytest.mark.parametrize("tabella", SOLA_AGGIUNTA)
def test_sola_aggiunta_per_chiunque_update_delete_truncate(
    schema: str, app_dsn: str, maint_dsn: str, tabella: str
) -> None:
    az = azienda_nuova(schema)
    d = inserisci(schema, az, "direzione", [az.s1])
    q = inserisci_voce(app_dsn, az.id, "qualification", "Q1")
    e = inserisci_voce(app_dsn, az.id, "equipment_type", "E1")
    s, _, _ = prestazione(app_dsn, az, d, "P1", ((q, 1),), ((e, q),))
    with come(app_dsn, az.id) as c:
        c.execute(
            "INSERT INTO catalog_event (tenant_id, object_type, object_id, action, actor_account_id, "
            "label_after) VALUES (%s, 'service', %s, 'creato', %s, 'Nome')",
            (az.id, s, d),
        )
        c.commit()
    mutazioni = {
        "service_revision": "UPDATE service_revision SET duration_s = 5",
        "service_role_requirement": "UPDATE service_role_requirement SET count = 5",
        "service_equipment_requirement": "UPDATE service_equipment_requirement SET equipment_type_id = "
        "equipment_type_id",
        "catalog_event": "UPDATE catalog_event SET action = 'riattivato'",
    }
    with come(app_dsn, az.id) as c:  # il runtime non ha UPDATE ne DELETE: lo ferma il privilegio
        for sql in (mutazioni[tabella], f"DELETE FROM {tabella}"):  # noqa: S608
            with pytest.raises(psycopg.errors.InsufficientPrivilege), c.transaction():
                c.execute(sql)
        with pytest.raises(psycopg.errors.InsufficientPrivilege), c.transaction():
            c.execute(f"TRUNCATE {tabella}")
    with come(schema, az.id) as c:  # il proprietario ha il privilegio: lo ferma il trigger (55000)
        for sql in (mutazioni[tabella], f"DELETE FROM {tabella}"):  # noqa: S608
            with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState), c.transaction():
                c.execute(sql)
        with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState), c.transaction():
            c.execute(f"TRUNCATE {tabella} CASCADE")  # il trigger ferma anche il TRUNCATE a cascata
        with (  # senza CASCADE una tabella referenziata e ferma gia dalla FK: comunque rifiutato
            pytest.raises((psycopg.errors.ObjectNotInPrerequisiteState, psycopg.errors.FeatureNotSupported)),
            c.transaction(),
        ):
            c.execute(f"TRUNCATE {tabella}")
    with come(maint_dsn, az.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute(f"SELECT * FROM {tabella}")  # noqa: S608
    with come(app_dsn, az.id) as c:
        assert c.execute(f"SELECT count(*) FROM {tabella}").fetchone() != (0,)  # noqa: S608


def test_catalog_event_azioni_e_tipi_ammessi_e_data_dal_database(schema: str, app_dsn: str) -> None:
    az = azienda_nuova(schema)
    d = inserisci(schema, az, "direzione", [az.s1])
    q = inserisci_voce(app_dsn, az.id, "qualification", "Q1")
    with come(app_dsn, az.id) as c:
        nomi = {"creato": (None, "B"), "rinominato": ("A", "B")}
        for azione in ("creato", "rinominato", "disattivato", "riattivato", "nuova_revisione"):
            prima, dopo = nomi.get(azione, (None, None))
            c.execute(
                "INSERT INTO catalog_event (tenant_id, object_type, object_id, action, actor_account_id, "
                "label_before, label_after) VALUES (%s, 'qualification', %s, %s, %s, %s, %s)",
                (az.id, q, azione, d, prima, dopo),
            )
        # storico dei nomi coerente con l'azione (CHECK)
        incoerenti = (
            ("creato", None, None),
            ("creato", "A", "B"),
            ("rinominato", None, "B"),
            ("rinominato", "A", None),
            ("rinominato", "B", "B"),
            ("rinominato", "A", "x" * 121),
            ("disattivato", None, "B"),
            ("riattivato", "A", None),
            ("nuova_revisione", "A", "B"),
        )
        for azione, prima, dopo in incoerenti:
            with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
                c.execute(
                    "INSERT INTO catalog_event (tenant_id, object_type, object_id, action, "
                    "actor_account_id, label_before, label_after) "
                    "VALUES (%s, 'qualification', %s, %s, %s, %s, %s)",
                    (az.id, q, azione, d, prima, dopo),
                )
        for tipo, azione in (("altro", "creato"), ("service", "cancellato")):
            with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
                c.execute(
                    "INSERT INTO catalog_event (tenant_id, object_type, object_id, action, actor_account_id, "
                    "label_after) VALUES (%s, %s, %s, %s, %s, 'N')",
                    (az.id, tipo, q, azione, d),
                )
        with (
            pytest.raises(psycopg.errors.InsufficientPrivilege),
            c.transaction(),
        ):  # l'istante lo sceglie il DB
            c.execute(
                "INSERT INTO catalog_event (tenant_id, object_type, object_id, action, actor_account_id, "
                "label_after, created_at) VALUES (%s, 'qualification', %s, 'creato', %s, 'N', now())",
                (az.id, q, d),
            )
        c.commit()


def test_downgrade_rifiutato_con_righe_poi_pulito_e_nuovo_upgrade(schema: str, app_dsn: str) -> None:
    az = azienda_nuova(schema)
    d = inserisci(schema, az, "direzione", [az.s1])
    q = inserisci_voce(app_dsn, az.id, "qualification", "Q1")
    with pytest.raises(Exception, match="downgrade 0028 rifiutato"):
        migrate.run(schema, "downgrade", "0027")
    assert versione(schema) == VERSIONE_TESTA  # nessuna modifica
    with come(app_dsn, az.id) as c:
        assert c.execute("SELECT count(*) FROM qualification").fetchone() == (1,)
    # anche le sole righe di storico bastano a fermarlo
    svuota_cataloghi_di_prova(schema)
    q = inserisci_voce(app_dsn, az.id, "qualification", "Q1")
    prestazione(app_dsn, az, d, "P1", ((q, 1),))
    svuota_cataloghi_di_prova(schema)
    migrate.run(schema, "downgrade", "0027")
    assert versione(schema) == "0027"
    with psycopg.connect(schema) as c:
        for tabella in TABELLE:
            assert c.execute("SELECT to_regclass(%s)", (tabella,)).fetchone() == (None,)
        for funzione in (
            "catalog_entity_invarianti",
            "catalog_sola_aggiunta",
            "service_revision_continuita",
            "service_requirement_ammesso",
            "service_catalog_revisione",
        ):
            assert c.execute("SELECT count(*) FROM pg_proc WHERE proname = %s", (funzione,)).fetchone() == (
                0,
            )
        assert c.execute("SELECT to_regclass('parameter_revision')").fetchone() != (None,)  # la 0027 resta
    migrate.run(schema, "upgrade", "head")
    assert versione(schema) == VERSIONE_TESTA
    with come(app_dsn, az.id) as c:
        assert c.execute("SELECT count(*) FROM qualification").fetchone() == (0,)
