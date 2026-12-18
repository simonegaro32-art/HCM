"""Migrazione 0032: sede principale e trasferimenti (W-STA-002; REQ-STA-002, DAT-010, BR-ORG-003, CA-STA-002-01).

Ruoli reali (proprietario, runtime, manutenzione, conservazione, piattaforma). Provati: forma dello schema,
RLS FORCE con policy unica USING e WITH CHECK su entrambe le tabelle (positivo e negativo cross-tenant col
ruolo applicativo, contesto assente = nessuna riga), FK composte (un trasferimento interaziendale e
impossibile nel database, nemmeno col contesto giusto), esclusione delle sovrapposizioni (23P01) con le
assegnazioni annullate escluse e i periodi adiacenti ammessi, origine = sede principale (niente catene),
periodo semiaperto e non vuoto, fine anticipata (solo verso il basso e mai sotto `now()`), annullamento solo
prima dell'inizio, righe terminate immutabili, richiesta per persona o per figura, transizioni di stato e
coerenza dell'assegnazione creata, `version` dal database, inventario dei privilegi minimi (nessun DELETE),
downgrade fail closed con righe e pulito senza, nuovo upgrade. Dati sintetici."""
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
from tests.operatori_ambiente import inserisci_operatore, svuota_operatori_di_prova
from tests.versione_testa import VERSIONE_TESTA

pytestmark = pytest.mark.db
TABELLE = ("operator_site_assignment", "operator_transfer_request")
ALTRI_RUOLI = ("hcm_maintenance", "hcm_retention", "hcm_platform")
# SQL dei periodi, relativi all'orologio del database (i trigger usano `now()`)
FUTURO = ("now() + interval '1 day'", "now() + interval '3 days'")
# "In corso": l'INSERT rifiuta un inizio nel passato oltre 5 minuti (tolleranza), quindi si inserisce con inizio
# `now()` e si prova in una transazione SUCCESSIVA, dove `now()` e gia maggiore dell'inizio (nessuna scorciatoia).
IN_CORSO = ("now()", "now() + interval '3 days'")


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


def assegna(
    dsn: str,
    az: Azienda,
    operatore: uuid.UUID,
    origine: uuid.UUID,
    destinazione: uuid.UUID,
    periodo: tuple[str, str],
    attore: uuid.UUID,
    *,
    tenant: uuid.UUID | None = None,
    richiesta: uuid.UUID | None = None,
) -> uuid.UUID:
    with come(dsn, az.id) as c:
        riga: Any = c.execute(
            "INSERT INTO operator_site_assignment (tenant_id, operator_id, origin_site_id, destination_site_id, "
            f"period, request_id, approved_by) VALUES (%s, %s, %s, %s, tstzrange({periodo[0]}, {periodo[1]}, '[)'), "
            "%s, %s) RETURNING id",
            (tenant or az.id, operatore, origine, destinazione, richiesta, attore),
        ).fetchone()
        c.commit()
    return uuid.UUID(str(riga[0]))


def richiedi(
    dsn: str,
    az: Azienda,
    destinazione: uuid.UUID,
    origine: uuid.UUID,
    attore: uuid.UUID,
    *,
    operatore: uuid.UUID | None = None,
    qualifica: uuid.UUID | None = None,
    periodo: tuple[str, str] = FUTURO,
) -> uuid.UUID:
    with come(dsn, az.id) as c:
        riga: Any = c.execute(
            "INSERT INTO operator_transfer_request (tenant_id, destination_site_id, origin_site_id, operator_id, "
            f"qualification_id, period, requested_by) VALUES (%s, %s, %s, %s, %s, "
            f"tstzrange({periodo[0]}, {periodo[1]}, '[)'), %s) RETURNING id",
            (az.id, destinazione, origine, operatore, qualifica, attore),
        ).fetchone()
        c.commit()
    return uuid.UUID(str(riga[0]))


def test_schema_dopo_la_0032_rls_force_e_una_policy_con_using_e_with_check(schema: str) -> None:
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
            assert c.execute(f"SELECT count(*) FROM {tabella}").fetchone() == (0,)
        assert c.execute(
            "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = 'operator_site_assignment_esclusiva'"
        ).fetchone() == (
            "EXCLUDE USING gist (tenant_id WITH =, operator_id WITH =, period WITH &&) "
            "WHERE ((cancelled_at IS NULL))",
        )
        for vincolo in (
            "operator_site_assignment_operator_fk",
            "operator_site_assignment_origin_fk",
            "operator_site_assignment_destination_fk",
            "operator_transfer_request_operator_fk",
            "operator_transfer_request_destination_fk",
            "operator_transfer_request_origin_fk",
            "operator_transfer_request_qualification_fk",
        ):
            definizione = c.execute(
                "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = %s", (vincolo,)
            ).fetchone()
            assert definizione is not None and definizione[0].startswith("FOREIGN KEY (tenant_id, "), vincolo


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
            for ruolo in ALTRI_RUOLI:
                for priv in ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE"):
                    assert c.execute(
                        "SELECT has_table_privilege(%s, %s, %s)", (ruolo, tabella, priv)
                    ).fetchone() == (False,), (ruolo, tabella, priv)
        inseribili = {
            "operator_site_assignment": {
                "tenant_id", "operator_id", "origin_site_id", "destination_site_id", "period", "request_id",
                "approved_by",
            },
            "operator_transfer_request": {
                "tenant_id", "destination_site_id", "origin_site_id", "operator_id", "qualification_id",
                "period", "requested_by",
            },
        }  # fmt: skip
        aggiornabili = {
            "operator_site_assignment": {
                "period",
                "ended_early_at",
                "ended_early_by",
                "cancelled_at",
                "cancelled_by",
            },
            "operator_transfer_request": {"state", "decided_by", "decided_at", "assignment_id"},
        }
        for tabella in TABELLE:
            for (colonna,) in c.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_name = %s", (tabella,)
            ).fetchall():
                for priv, ammesse in (("INSERT", inseribili), ("UPDATE", aggiornabili)):
                    assert c.execute(
                        "SELECT has_column_privilege('hcm_runtime', %s, %s, %s)", (tabella, colonna, priv)
                    ).fetchone() == (colonna in ammesse[tabella],), (tabella, colonna, priv)


def test_rls_cross_tenant_con_il_ruolo_applicativo_positivo_e_negativo(schema: str, app_dsn: str) -> None:
    a, b = azienda_nuova(schema), azienda_nuova(schema)
    da, db_ = inserisci(schema, a, "direzione", [a.s1]), inserisci(schema, b, "direzione", [b.s1])
    oa, ob = (
        inserisci_operatore(app_dsn, a.id, a.s1, "M001"),
        inserisci_operatore(app_dsn, b.id, b.s1, "M001"),
    )
    ass_a = assegna(
        app_dsn, a, oa, a.s1, a.s2, FUTURO, da
    )  # positivo: il runtime scrive nella propria azienda
    assegna(app_dsn, b, ob, b.s1, b.s2, FUTURO, db_)
    richiedi(app_dsn, a, a.s2, a.s1, da, operatore=oa)
    for tabella in TABELLE:
        with come(app_dsn, a.id) as c:  # solo la propria azienda
            assert {r[0] for r in c.execute(f"SELECT tenant_id FROM {tabella}")} == {a.id}, tabella
        with come(app_dsn, None) as c:  # contesto assente: fail closed
            assert c.execute(f"SELECT count(*) FROM {tabella}").fetchone() == (0,), tabella
    with come(app_dsn, b.id) as c:
        assert c.execute("SELECT count(*) FROM operator_site_assignment").fetchone() == (1,)
        assert c.execute("SELECT count(*) FROM operator_transfer_request").fetchone() == (0,)
    # contesto assente o di un'altra azienda: nessuna scrittura (il trigger o la policy la rifiutano)
    for contesto, tenant, operatore, origine, destinazione, attore in (
        (None, a.id, oa, a.s1, a.s2, da),
        (a.id, b.id, ob, b.s1, b.s2, db_),
    ):
        with (
            come(app_dsn, contesto) as c,
            pytest.raises((psycopg.errors.InsufficientPrivilege, psycopg.errors.CheckViolation)),
        ):
            c.execute(
                "INSERT INTO operator_site_assignment (tenant_id, operator_id, origin_site_id, "
                "destination_site_id, period, approved_by) VALUES (%s, %s, %s, %s, "
                "tstzrange(now(), now() + interval '1 day'), %s)",
                (tenant, operatore, origine, destinazione, attore),
            )
    qa = inserisci_voce(app_dsn, a.id, "qualification", "INF")
    qb = inserisci_voce(app_dsn, b.id, "qualification", "INF")
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):  # WITH CHECK (policy)
        c.execute(
            "INSERT INTO operator_transfer_request (tenant_id, destination_site_id, origin_site_id, "
            "qualification_id, period, requested_by) VALUES (%s, %s, %s, %s, "
            "tstzrange(now(), now() + interval '1 day'), %s)",
            (b.id, b.s2, b.s1, qb, db_),
        )
    with come(app_dsn, None) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute(
            "INSERT INTO operator_transfer_request (tenant_id, destination_site_id, origin_site_id, "
            "qualification_id, period, requested_by) VALUES (%s, %s, %s, %s, "
            "tstzrange(now(), now() + interval '1 day'), %s)",
            (a.id, a.s2, a.s1, qa, da),
        )
    with come(app_dsn, a.id) as c:  # UPDATE di una riga altrui: invisibile, nessuna riga toccata
        assert (
            c.execute(
                "UPDATE operator_site_assignment SET cancelled_at = now(), cancelled_by = %s", (da,)
            ).rowcount
            == 1
        )
        c.rollback()
        assert (
            c.execute(
                "UPDATE operator_site_assignment SET cancelled_at = now(), cancelled_by = %s WHERE tenant_id = %s",
                (db_, b.id),
            ).rowcount
            == 0
        )
    with come(app_dsn, b.id) as c:
        assert c.execute("SELECT cancelled_at IS NULL FROM operator_site_assignment").fetchone() == (True,)
    assert ass_a


def test_trasferimento_interaziendale_impossibile_nel_database_fk_composte(schema: str, app_dsn: str) -> None:
    a, b = azienda_nuova(schema), azienda_nuova(schema)
    da, db_ = inserisci(schema, a, "direzione", [a.s1]), inserisci(schema, b, "direzione", [b.s1])
    oa, ob = (
        inserisci_operatore(app_dsn, a.id, a.s1, "M001"),
        inserisci_operatore(app_dsn, b.id, b.s1, "M001"),
    )
    qb = inserisci_voce(app_dsn, b.id, "qualification", "INF")
    # sede di destinazione (o di origine) di un'altra azienda, col contesto GIUSTO: violazione della FK composta
    for origine, destinazione, operatore in ((a.s1, b.s1, oa), (b.s1, a.s2, oa)):
        with pytest.raises((psycopg.errors.ForeignKeyViolation, psycopg.errors.CheckViolation)):
            assegna(app_dsn, a, operatore, origine, destinazione, FUTURO, da)
    with pytest.raises(
        (psycopg.errors.ForeignKeyViolation, psycopg.errors.CheckViolation)
    ):  # operatore altrui
        assegna(app_dsn, a, ob, a.s1, a.s2, FUTURO, da)
    with pytest.raises(psycopg.errors.ForeignKeyViolation):  # chi approva e di un'altra azienda
        assegna(app_dsn, a, oa, a.s1, a.s2, FUTURO, db_)
    # richieste: sede, operatore, qualifica o autore di un'altra azienda
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        richiedi(app_dsn, a, b.s1, a.s1, da, operatore=oa)
    with pytest.raises((psycopg.errors.ForeignKeyViolation, psycopg.errors.CheckViolation)):
        richiedi(app_dsn, a, a.s2, a.s1, da, operatore=ob)
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        richiedi(app_dsn, a, a.s2, a.s1, da, qualifica=qb)
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        richiedi(app_dsn, a, a.s2, a.s1, db_, operatore=oa)
    with come(schema, a.id) as c:  # anche il proprietario, nel contesto giusto
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            c.execute(
                "INSERT INTO operator_site_assignment (tenant_id, operator_id, origin_site_id, destination_site_id, "
                "period, approved_by) VALUES (%s, %s, %s, %s, tstzrange(now(), now() + interval '1 day'), %s)",
                (a.id, oa, a.s1, b.s2, da),
            )
    # positivo di controllo: la stessa scrittura entro l'azienda
    assert assegna(app_dsn, a, oa, a.s1, a.s2, FUTURO, da)
    assert richiedi(app_dsn, a, a.s2, a.s1, da, operatore=oa)


def test_esclusione_delle_sovrapposizioni_annullate_escluse_e_adiacenti_ammesse(
    schema: str, app_dsn: str
) -> None:
    a = azienda_nuova(schema)
    d = inserisci(schema, a, "direzione", [a.s1])
    x, y = inserisci_operatore(app_dsn, a.id, a.s1, "M001"), inserisci_operatore(app_dsn, a.id, a.s1, "M002")
    prima = assegna(app_dsn, a, x, a.s1, a.s2, ("now() + interval '1 day'", "now() + interval '3 days'"), d)
    for da, fine in (
        ("now() + interval '2 days'", "now() + interval '4 days'"),  # parziale
        ("now() + interval '1 day'", "now() + interval '3 days'"),  # identico
        ("now() + interval '36 hours'", "now() + interval '40 hours'"),  # contenuto
        ("now() + interval '12 hours'", "now() + interval '5 days'"),  # contiene
    ):
        with pytest.raises(psycopg.errors.ExclusionViolation):
            assegna(app_dsn, a, x, a.s1, a.s2, (da, fine), d)
    # estremo finale escluso: adiacente ammesso; altro operatore ammesso
    assegna(app_dsn, a, x, a.s1, a.s2, ("now() + interval '3 days'", "now() + interval '4 days'"), d)
    assegna(app_dsn, a, y, a.s1, a.s2, ("now() + interval '1 day'", "now() + interval '3 days'"), d)
    # annullata (prima dell'inizio): non conta piu e il periodo si riassegna
    with come(app_dsn, a.id) as c:
        c.execute(
            "UPDATE operator_site_assignment SET cancelled_at = now(), cancelled_by = %s WHERE id = %s",
            (d, prima),
        )
        c.commit()
    assegna(app_dsn, a, x, a.s1, a.s2, ("now() + interval '2 days'", "now() + interval '2 days 12 hours'"), d)
    # un'altra azienda con lo stesso id operatore non esiste: l'esclusione e per azienda (stesso orario, altra azienda)
    b = azienda_nuova(schema)
    db_ = inserisci(schema, b, "direzione", [b.s1])
    ob = inserisci_operatore(app_dsn, b.id, b.s1, "M001")
    assegna(app_dsn, b, ob, b.s1, b.s2, ("now() + interval '1 day'", "now() + interval '3 days'"), db_)


def test_origine_e_la_sede_principale_niente_catene_periodo_semiaperto_e_non_vuoto(
    schema: str, app_dsn: str
) -> None:
    a = azienda_nuova(schema)
    d = inserisci(schema, a, "direzione", [a.s1])
    x = inserisci_operatore(app_dsn, a.id, a.s1, "M001")
    # origine diversa dalla sede principale (anche l'altra sede dell'azienda): niente catene s2 -> s1
    with pytest.raises(psycopg.errors.CheckViolation):
        assegna(app_dsn, a, x, a.s2, a.s1, FUTURO, d)
    with pytest.raises(psycopg.errors.CheckViolation):  # origine = destinazione
        assegna(app_dsn, a, x, a.s1, a.s1, FUTURO, d)
    for periodo in (
        ("now() + interval '2 days'", "now() + interval '1 day'"),  # invertito -> errore di range
        ("now() + interval '1 day'", "now() + interval '1 day'"),  # vuoto
        ("NULL", "now() + interval '1 day'"),  # senza inizio
        ("now() + interval '1 day'", "NULL"),  # senza fine (la fine e obbligatoria)
    ):
        with pytest.raises((psycopg.errors.CheckViolation, psycopg.errors.DataException)):
            assegna(app_dsn, a, x, a.s1, a.s2, periodo, d)
    with come(schema, a.id) as c:  # estremi inclusi o esclusi in modo diverso da `[)`
        for limiti in ("(]", "[]", "()"):
            with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
                c.execute(
                    "INSERT INTO operator_site_assignment (tenant_id, operator_id, origin_site_id, "
                    "destination_site_id, period, approved_by) VALUES (%s, %s, %s, %s, "
                    f"tstzrange(now() + interval '1 day', now() + interval '2 days', '{limiti}'), %s)",
                    (a.id, x, a.s1, a.s2, d),
                )
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():  # kind diverso da `temporaneo`
            c.execute(
                "INSERT INTO operator_site_assignment (tenant_id, operator_id, origin_site_id, destination_site_id, "
                "period, approved_by, kind) VALUES (%s, %s, %s, %s, "
                "tstzrange(now() + interval '1 day', now() + interval '2 days'), %s, 'definitivo')",
                (a.id, x, a.s1, a.s2, d),
            )
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():  # nasce attiva
            c.execute(
                "INSERT INTO operator_site_assignment (tenant_id, operator_id, origin_site_id, destination_site_id, "
                "period, approved_by, cancelled_at, cancelled_by) VALUES (%s, %s, %s, %s, "
                "tstzrange(now() + interval '1 day', now() + interval '2 days'), %s, now(), %s)",
                (a.id, x, a.s1, a.s2, d, d),
            )
    assert assegna(app_dsn, a, x, a.s1, a.s2, FUTURO, d)  # positivo


def test_inizio_nel_passato_rifiutato_all_insert_con_tolleranza_di_5_minuti(
    schema: str, app_dsn: str
) -> None:
    a = azienda_nuova(schema)
    d = inserisci(schema, a, "direzione", [a.s1])
    x = inserisci_operatore(app_dsn, a.id, a.s1, "M001")
    for inizio in ("now() - interval '6 minutes'", "now() - interval '1 hour'", "now() - interval '3 days'"):
        with pytest.raises(psycopg.errors.CheckViolation):
            assegna(app_dsn, a, x, a.s1, a.s2, (inizio, "now() + interval '1 day'"), d)
        with pytest.raises(
            psycopg.errors.CheckViolation
        ):  # nemmeno il proprietario (il trigger vale per tutti)
            with come(schema, a.id) as c:
                c.execute(
                    "INSERT INTO operator_site_assignment (tenant_id, operator_id, origin_site_id, "
                    f"destination_site_id, period, approved_by) VALUES (%s, %s, %s, %s, tstzrange({inizio}, "
                    "now() + interval '1 day'), %s)",
                    (a.id, x, a.s1, a.s2, d),
                )
    # dentro la tolleranza (scarto di orologio) e ammesso
    assert assegna(app_dsn, a, x, a.s1, a.s2, ("now() - interval '1 minute'", "now() + interval '1 day'"), d)


def test_fine_anticipata_solo_verso_il_basso_annullamento_solo_prima_dell_inizio_righe_chiuse_immutabili(
    schema: str, app_dsn: str
) -> None:
    a = azienda_nuova(schema)
    d = inserisci(schema, a, "direzione", [a.s1])
    x = inserisci_operatore(app_dsn, a.id, a.s1, "M001")
    in_corso = assegna(app_dsn, a, x, a.s1, a.s2, IN_CORSO, d)
    futura = assegna(app_dsn, a, inserisci_operatore(app_dsn, a.id, a.s1, "M002"), a.s1, a.s2, FUTURO, d)
    with come(app_dsn, a.id) as c:
        # il runtime non tocca nulla di diverso: colonne senza privilegio
        for sql in (
            "UPDATE operator_site_assignment SET destination_site_id = %s",
            "UPDATE operator_site_assignment SET version = 9",
            "UPDATE operator_site_assignment SET approved_by = %s",
        ):
            with pytest.raises(psycopg.errors.InsufficientPrivilege), c.transaction():
                c.execute(sql, (a.s1,) if "%s" in sql else ())
    with come(app_dsn, a.id) as c:
        # fine anticipata: ammessa, verso il basso, non sotto `now()`
        for fine in (
            "now() + interval '4 days'",
            "lower(period) + interval '1 microsecond'",
        ):  # sale / sotto l'istante corrente (l'inizio e gia passato in questa transazione)
            with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
                c.execute(
                    "UPDATE operator_site_assignment SET period = tstzrange(lower(period), "
                    f"{fine}, '[)'), ended_early_at = now(), ended_early_by = %s WHERE id = %s",
                    (d, in_corso),
                )
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():  # l'inizio non cambia
            c.execute(
                "UPDATE operator_site_assignment SET period = tstzrange(lower(period) + interval '1 minute', "
                "now() + interval '1 day', '[)'), ended_early_at = now(), ended_early_by = %s WHERE id = %s",
                (d, in_corso),
            )
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():  # annullare dopo l'inizio
            c.execute(
                "UPDATE operator_site_assignment SET cancelled_at = now(), cancelled_by = %s WHERE id = %s",
                (d, in_corso),
            )
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():  # annullare cambiando il periodo
            c.execute(
                "UPDATE operator_site_assignment SET cancelled_at = now(), cancelled_by = %s, "
                "period = tstzrange(lower(period), upper(period) - interval '1 hour', '[)') WHERE id = %s",
                (d, futura),
            )
        with (
            pytest.raises(psycopg.errors.CheckViolation),
            c.transaction(),
        ):  # nessuna decisione: nulla da fare
            c.execute("UPDATE operator_site_assignment SET period = period WHERE id = %s", (futura,))
        c.execute(
            "UPDATE operator_site_assignment SET period = tstzrange(lower(period), now() + interval '1 hour', '[)'), "
            "ended_early_at = now(), ended_early_by = %s WHERE id = %s",
            (d, in_corso),
        )
        c.execute(
            "UPDATE operator_site_assignment SET cancelled_at = now(), cancelled_by = %s WHERE id = %s",
            (d, futura),
        )
        c.commit()
    with come(app_dsn, a.id) as c:
        assert c.execute(
            "SELECT version, upper(period) < now() + interval '2 hours' FROM operator_site_assignment WHERE id = %s",
            (in_corso,),
        ).fetchone() == (2, True)
        assert c.execute(
            "SELECT version FROM operator_site_assignment WHERE id = %s", (futura,)
        ).fetchone() == (2,)
    # una riga terminata o annullata non si tocca piu, nemmeno dal proprietario
    with come(schema, a.id) as c:
        for riga in (in_corso, futura):
            with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
                c.execute(
                    "UPDATE operator_site_assignment SET cancelled_at = NULL, cancelled_by = NULL, "
                    "ended_early_at = NULL, ended_early_by = NULL WHERE id = %s",
                    (riga,),
                )
            with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
                c.execute("UPDATE operator_site_assignment SET period = period WHERE id = %s", (riga,))


def test_richiesta_persona_o_figura_stati_coerenza_e_transizioni(schema: str, app_dsn: str) -> None:
    a = azienda_nuova(schema)
    d = inserisci(schema, a, "direzione", [a.s1])
    x = inserisci_operatore(app_dsn, a.id, a.s1, "M001")
    q = inserisci_voce(app_dsn, a.id, "qualification", "INF")
    with pytest.raises(psycopg.errors.CheckViolation):  # ne persona ne figura
        richiedi(app_dsn, a, a.s2, a.s1, d)
    with pytest.raises(psycopg.errors.CheckViolation):  # entrambe
        richiedi(app_dsn, a, a.s2, a.s1, d, operatore=x, qualifica=q)
    with pytest.raises(psycopg.errors.CheckViolation):  # origine = destinazione
        richiedi(app_dsn, a, a.s1, a.s1, d, operatore=x)
    with pytest.raises(psycopg.errors.CheckViolation):  # origine non e la sede principale della persona
        richiedi(app_dsn, a, a.s1, a.s2, d, operatore=x)
    with pytest.raises((psycopg.errors.CheckViolation, psycopg.errors.DataException)):  # senza fine
        richiedi(app_dsn, a, a.s2, a.s1, d, operatore=x, periodo=("now()", "NULL"))
    persona = richiedi(app_dsn, a, a.s2, a.s1, d, operatore=x)
    figura = richiedi(app_dsn, a, a.s2, a.s1, d, qualifica=q)
    with come(app_dsn, a.id) as c:
        for sql in (
            "UPDATE operator_transfer_request SET origin_site_id = %s",
            "UPDATE operator_transfer_request SET version = 9",
            "UPDATE operator_transfer_request SET operator_id = NULL",
            "UPDATE operator_transfer_request SET requested_by = %s",
        ):
            with pytest.raises(psycopg.errors.InsufficientPrivilege), c.transaction():
                c.execute(sql, (a.s1,) if "%s" in sql else ())
        # `in_attesa` con decisione, o `rifiutata` senza: incoerenti
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute("UPDATE operator_transfer_request SET state = 'rifiutata' WHERE id = %s", (persona,))
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute(
                "UPDATE operator_transfer_request SET decided_by = %s, decided_at = now() WHERE id = %s",
                (d, persona),
            )
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():  # accettata senza assegnazione
            c.execute(
                "UPDATE operator_transfer_request SET state = 'accettata', decided_by = %s, decided_at = now() "
                "WHERE id = %s",
                (d, persona),
            )
        c.execute(
            "UPDATE operator_transfer_request SET state = 'rifiutata', decided_by = %s, decided_at = now() "
            "WHERE id = %s",
            (d, persona),
        )
        assert c.execute(
            "SELECT version, state FROM operator_transfer_request WHERE id = %s", (persona,)
        ).fetchone() == (
            2,
            "rifiutata",
        )
        c.commit()
    with come(schema, a.id) as c:  # stato finale: nessuna nuova decisione, nemmeno del proprietario
        for stato in ("accettata", "ritirata", "in_attesa"):
            with pytest.raises((psycopg.errors.CheckViolation,)), c.transaction():
                c.execute(
                    "UPDATE operator_transfer_request SET state = %s, decided_by = %s, decided_at = now() "
                    "WHERE id = %s",
                    (stato, d, persona),
                )
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():  # periodo e persona immutabili
            c.execute("UPDATE operator_transfer_request SET period = period WHERE id = %s", (figura,))
    # accettata: solo con un'assegnazione coerente (richiesta, sedi, operatore, periodo contenuto)
    altra_sede = inserisci_operatore(app_dsn, a.id, a.s2, "M002")
    with come(app_dsn, a.id) as c:
        incoerente = assegna(
            app_dsn, a, x, a.s1, a.s2, ("now() + interval '10 days'", "now() + interval '11 days'"), d
        )
        for ass in (incoerente,):
            with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
                c.execute(
                    "UPDATE operator_transfer_request SET state = 'accettata', decided_by = %s, decided_at = now(), "
                    "assignment_id = %s WHERE id = %s",
                    (d, ass, figura),
                )
    assert altra_sede
    # l'assegnazione di una richiesta richiede una richiesta in attesa e coerente con sedi, operatore e periodo
    for periodo in (
        ("now() + interval '12 hours'", "now() + interval '2 days'"),  # prima dell'inizio richiesto
        ("now() + interval '1 day'", "now() + interval '5 days'"),  # dopo la fine richiesta
    ):
        with pytest.raises(psycopg.errors.CheckViolation):
            assegna(app_dsn, a, x, a.s1, a.s2, periodo, d, richiesta=figura)
    with pytest.raises(psycopg.errors.CheckViolation):  # richiesta gia decisa
        assegna(app_dsn, a, x, a.s1, a.s2, FUTURO, d, richiesta=persona)
    # il percorso valido, con le FK circolari rinviabili solo dalla pulizia: assegnazione, poi accettazione
    ok = assegna(
        app_dsn,
        a,
        x,
        a.s1,
        a.s2,
        ("now() + interval '1 day'", "now() + interval '2 days'"),
        d,
        richiesta=figura,
    )
    # una richiesta genera al piu un'assegnazione: indice unico parziale (tenant_id, request_id)
    terzo = inserisci_operatore(app_dsn, a.id, a.s1, "M003")
    with pytest.raises(psycopg.errors.UniqueViolation):
        assegna(
            app_dsn,
            a,
            terzo,
            a.s1,
            a.s2,
            ("now() + interval '1 day'", "now() + interval '2 days'"),
            d,
            richiesta=figura,
        )
    with come(schema, a.id) as c:
        indice = c.execute(
            "SELECT indexdef FROM pg_indexes WHERE indexname = 'operator_site_assignment_richiesta_key'"
        ).fetchone()
    assert indice is not None
    assert "UNIQUE" in indice[0] and "request_id IS NOT NULL" in indice[0]
    with come(app_dsn, a.id) as c:
        c.execute(
            "UPDATE operator_transfer_request SET state = 'accettata', decided_by = %s, decided_at = now(), "
            "assignment_id = %s WHERE id = %s",
            (d, ok, figura),
        )
        assert c.execute(
            "SELECT state, assignment_id, version FROM operator_transfer_request WHERE id = %s", (figura,)
        ).fetchone() == ("accettata", ok, 2)
        c.commit()


def test_nessun_delete_e_nessun_truncate_per_il_runtime_e_la_version_la_decide_il_database(
    schema: str, app_dsn: str
) -> None:
    a = azienda_nuova(schema)
    d = inserisci(schema, a, "direzione", [a.s1])
    x = inserisci_operatore(app_dsn, a.id, a.s1, "M001")
    ass = assegna(app_dsn, a, x, a.s1, a.s2, FUTURO, d)
    richiedi(app_dsn, a, a.s2, a.s1, d, operatore=x)
    with come(app_dsn, a.id) as c:
        for tabella in TABELLE:
            with pytest.raises(psycopg.errors.InsufficientPrivilege), c.transaction():
                c.execute(f"DELETE FROM {tabella}")
            with pytest.raises(psycopg.errors.InsufficientPrivilege), c.transaction():
                c.execute(f"TRUNCATE {tabella}")
        assert c.execute("SELECT version FROM operator_site_assignment WHERE id = %s", (ass,)).fetchone() == (
            1,
        )
    with come(schema, a.id) as c:  # il proprietario non sceglie la versione: la reimposta il trigger
        c.execute(
            "UPDATE operator_site_assignment SET cancelled_at = now(), cancelled_by = %s, version = 77 WHERE id = %s",
            (d, ass),
        )
        assert c.execute("SELECT version FROM operator_site_assignment WHERE id = %s", (ass,)).fetchone() == (
            2,
        )


def test_downgrade_rifiutato_con_righe_poi_pulito_e_nuovo_upgrade(schema: str, app_dsn: str) -> None:
    a = azienda_nuova(schema)
    d = inserisci(schema, a, "direzione", [a.s1])
    x = inserisci_operatore(app_dsn, a.id, a.s1, "M001")
    richiedi(app_dsn, a, a.s2, a.s1, d, operatore=x)  # 1) solo la richiesta
    with pytest.raises(Exception, match="downgrade 0032 rifiutato"):
        migrate.run(schema, "downgrade", "0031")
    assert versione(schema) == VERSIONE_TESTA  # nessuna modifica
    _svuota(schema)
    x = inserisci_operatore(app_dsn, a.id, a.s1, "M001")
    assegna(app_dsn, a, x, a.s1, a.s2, FUTURO, d)  # 2) solo l'assegnazione
    with pytest.raises(Exception, match="downgrade 0032 rifiutato"):
        migrate.run(schema, "downgrade", "0031")
    assert versione(schema) == VERSIONE_TESTA
    with psycopg.connect(schema) as c:
        for tabella in TABELLE:
            assert c.execute("SELECT to_regclass(%s)", (tabella,)).fetchone() != (None,)
    _svuota(schema)
    migrate.run(schema, "downgrade", "0031")
    assert versione(schema) == "0031"
    with psycopg.connect(schema) as c:
        for tabella in TABELLE:
            assert c.execute("SELECT to_regclass(%s)", (tabella,)).fetchone() == (None,)
        for funzione in ("operator_site_assignment_invarianti", "operator_transfer_request_invarianti"):
            assert c.execute("SELECT count(*) FROM pg_proc WHERE proname = %s", (funzione,)).fetchone() == (
                0,
            )
        assert c.execute("SELECT to_regclass('operator')").fetchone() != (None,)  # la 0031 resta
        assert c.execute("SELECT to_regclass('onboarding_progress')").fetchone() != (None,)  # la 0030 resta
    migrate.run(schema, "upgrade", "head")
    assert versione(schema) == VERSIONE_TESTA
    with come(app_dsn, a.id) as c:
        for tabella in TABELLE:
            assert c.execute(f"SELECT count(*) FROM {tabella}").fetchone() == (0,)
