"""Migrazione 0041: occupazioni esclusive di operatori e veicoli (W-VEH-001; REQ-VEH-001, CA-VEH-001-01,
TV-VEH-001; HCM-07 §9.2, DAT-003, DAT-019; HCM-15:157 «impossibile doppia occupazione»).

Ruoli reali. Provati: forma dello schema, RLS FORCE con policy unica USING e WITH CHECK (cross-tenant negativo
col ruolo applicativo, contesto assente = nessuna riga), esclusione senza sede (stesso operatore in due sedi
nello stesso istante impossibile), occupazioni disattivate fuori dal vincolo, veicolo di un'altra sede
impossibile (FK composta), sede operativa dell'operatore verificata nel tempo (trasferimento), risorse non
attive rifiutate, intervalli non validi, sola disattivazione, nessun DELETE o TRUNCATE, privilegi minimi,
downgrade fail closed con righe e pulito senza, nuovo upgrade. Dati sintetici."""
# ruff: noqa: E501, S608 (righe lunghe di SQL e commenti; SQL con soli letterali costanti del test)

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
import pytest

from hcm_backend import migrate
from tests.account_ambiente import Azienda, azienda_nuova, inserisci
from tests.operatori_ambiente import inserisci_operatore, svuota_operatori_di_prova
from tests.pianificazione_ambiente import origine_di_prova, senza_obbligo_di_origine
from tests.veicoli_ambiente import inserisci_veicolo, svuota_veicoli_di_prova
from tests.versione_testa import VERSIONE_TESTA

pytestmark = pytest.mark.db
TABELLE = ("operator_commitment", "vehicle_commitment")
ALTRI_RUOLI = ("hcm_maintenance", "hcm_retention", "hcm_platform")
COMUNI = {
    "tenant_id",
    "site_id",
    "occupied_range",
    "kind",
    "route_block_id",
    "created_by",
}
T0 = datetime(2031, 3, 3, 8, 0, tzinfo=UTC)


def h(ore: float) -> datetime:
    return T0 + timedelta(hours=ore)


@pytest.fixture(scope="module")
def schema(owner_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "upgrade", "head")
    yield owner_dsn
    svuota_veicoli_di_prova(owner_dsn)
    svuota_operatori_di_prova(owner_dsn)
    migrate.run(owner_dsn, "downgrade", "base")


@pytest.fixture(autouse=True)
def _pulito(schema: str) -> Iterator[None]:
    yield
    svuota_veicoli_di_prova(schema)
    svuota_operatori_di_prova(schema)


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


def occupa(
    dsn: str,
    az: Azienda,
    tabella: str,
    risorsa: uuid.UUID,
    sede: uuid.UUID,
    da: datetime,
    a: datetime,
    attore: uuid.UUID,
    *,
    tenant: uuid.UUID | None = None,
    m05: bool = False,
) -> uuid.UUID:
    colonna = "operator_id" if tabella == "operator_commitment" else "vehicle_id"
    with come(dsn, az.id) as c:
        rev, blocco = (None, None) if m05 else _origine(c, az, tabella, risorsa, sede, da, a, attore)
        riga: Any = c.execute(
            f"INSERT INTO {tabella} (tenant_id, site_id, {colonna}, occupied_range, created_by, source_schedule_revision_id, route_block_id) "
            "VALUES (%s, %s, %s, tstzrange(%s, %s, '[)'), %s, %s, %s) RETURNING id",
            (tenant or az.id, sede, risorsa, da, a, attore, rev, blocco),
        ).fetchone()
        c.commit()
    return uuid.UUID(str(riga[0]))


def _origine(
    c: psycopg.Connection[Any],
    az: Azienda,
    tabella: str,
    risorsa: uuid.UUID,
    sede: uuid.UUID,
    da: datetime,
    a: datetime,
    attore: uuid.UUID,
) -> tuple[uuid.UUID, uuid.UUID]:
    """Dopo 0048 un'occupazione attiva cita revisione e blocco: li crea (come fara la conferma). Se la creazione
    fallisce il test fallisce: nessuna eccezione e inghiottita. I casi negativi in cui l'origine non si puo creare
    (risorsa di un'altra azienda) passano `m05=True` e asseriscono il rifiuto del trigger per nome o messaggio."""
    if tabella == "vehicle_commitment":
        reale: Any = c.execute("SELECT site_id FROM vehicle WHERE id = %s", (risorsa,)).fetchone()
        # blocco nella sede REALE del mezzo: un mezzo d'altra sede e rifiutato dalla FK della 0041, che scatta prima
        return origine_di_prova(c, az.id, reale[0] if reale else sede, attore, da, a, veicolo=risorsa)
    return origine_di_prova(c, az.id, sede, attore, da, a, operatori=[risorsa])


def test_schema_rls_force_esclusione_e_privilegi_minimi(schema: str) -> None:
    assert versione(schema) == VERSIONE_TESTA
    with psycopg.connect(schema) as c:
        for tabella, colonna in zip(TABELLE, ("operator_id", "vehicle_id"), strict=True):
            assert c.execute(
                "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = %s", (tabella,)
            ).fetchone() == (True, True)
            politiche = c.execute(
                "SELECT polcmd, pg_get_expr(polqual, polrelid) IS NOT NULL, pg_get_expr(polwithcheck, polrelid) IS NOT NULL "
                "FROM pg_policy WHERE polrelid = %s::regclass",
                (tabella,),
            ).fetchall()
            assert politiche == [("*", True, True)]
            esclusione: Any = c.execute(
                "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = %s",
                (f"{tabella}_esclusiva",),
            ).fetchone()
            definizione = esclusione[0]
            assert f"{colonna} WITH =" in definizione and "occupied_range WITH &&" in definizione
            assert "site_id" not in definizione and "WHERE (active)" in definizione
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
            assert tabellari == {"SELECT"}
            per_colonna: dict[str, set[str]] = {}
            for priv, col in c.execute(
                "SELECT privilege_type, column_name FROM information_schema.column_privileges "
                "WHERE grantee = 'hcm_runtime' AND table_name = %s AND privilege_type IN ('INSERT', 'UPDATE')",
                (tabella,),
            ):
                per_colonna.setdefault(priv, set()).add(col)
            assert per_colonna == {
                "INSERT": COMUNI
                | {colonna, "source_schedule_revision_id"},  # la colonna di origine e della 0045
                "UPDATE": {"active", "deactivated_at", "deactivated_by"},
            }


def test_doppia_occupazione_impossibile_anche_in_sedi_diverse(schema: str, app_dsn: str) -> None:
    """Stesso operatore o stesso mezzo nello stesso istante: il secondo inserimento fallisce (23P01), anche
    col ruolo applicativo; intervalli contigui `[)` ammessi; una disattivata non conta piu."""
    az, attore = _base(schema)
    op = inserisci_operatore(schema, az.id, az.s1, "OCC01")
    mezzo = inserisci_veicolo(schema, az.id, az.s1, "MZ01", "ZZ111AA")
    primo = occupa(app_dsn, az, "operator_commitment", op, az.s1, h(0), h(2), attore)
    occupa(app_dsn, az, "vehicle_commitment", mezzo, az.s1, h(0), h(2), attore)
    with pytest.raises(psycopg.errors.ExclusionViolation) as e:
        occupa(app_dsn, az, "operator_commitment", op, az.s1, h(1), h(3), attore)
    assert e.value.diag.constraint_name == "operator_commitment_esclusiva"
    with pytest.raises(psycopg.errors.ExclusionViolation) as e:
        occupa(app_dsn, az, "vehicle_commitment", mezzo, az.s1, h(1.5), h(2.5), attore)
    assert e.value.diag.constraint_name == "vehicle_commitment_esclusiva"
    occupa(app_dsn, az, "operator_commitment", op, az.s1, h(2), h(3), attore)  # contiguo
    occupa(app_dsn, az, "vehicle_commitment", mezzo, az.s1, h(2), h(3), attore)
    with come(app_dsn, az.id) as c:
        c.execute(
            "UPDATE operator_commitment SET active = false, deactivated_by = %s WHERE id = %s",
            (attore, primo),
        )
        c.commit()
    occupa(app_dsn, az, "operator_commitment", op, az.s1, h(0.5), h(1.5), attore)
    # sede diversa nello stesso istante: l'esclusione non guarda la sede (trasferimento nell'intervallo)
    with come(schema, az.id) as c:
        c.execute(
            "INSERT INTO operator_site_assignment (tenant_id, operator_id, origin_site_id, destination_site_id, period, approved_by) "
            "VALUES (%s, %s, %s, %s, tstzrange(%s, %s, '[)'), %s)",
            (az.id, op, az.s1, az.s2, h(24), h(48), attore),
        )
        c.commit()
    occupa(app_dsn, az, "operator_commitment", op, az.s2, h(25), h(26), attore)
    with pytest.raises(psycopg.errors.ExclusionViolation) as e:
        occupa(app_dsn, az, "operator_commitment", op, az.s2, h(25.5), h(27), attore)
    assert e.value.diag.constraint_name == "operator_commitment_esclusiva"


def test_sede_del_veicolo_e_sede_operativa_dell_operatore(schema: str, app_dsn: str) -> None:
    az, attore = _base(schema)
    op = inserisci_operatore(schema, az.id, az.s1, "OCC02")
    mezzo = inserisci_veicolo(schema, az.id, az.s1, "MZ02", "ZZ222AA")
    with pytest.raises(
        psycopg.errors.ForeignKeyViolation
    ) as e:  # mezzo della sede 1 su un blocco della sede 2
        occupa(app_dsn, az, "vehicle_commitment", mezzo, az.s2, h(0), h(1), attore)
    assert e.value.diag.constraint_name == "vehicle_commitment_risorsa_fk"
    with pytest.raises(psycopg.errors.CheckViolation, match="la sede non e la sede operativa dell'operatore"):
        occupa(
            app_dsn, az, "operator_commitment", op, az.s2, h(0), h(1), attore
        )  # sede principale 1, nessun trasferimento
    with come(schema, az.id) as c:
        c.execute(
            "INSERT INTO operator_site_assignment (tenant_id, operator_id, origin_site_id, destination_site_id, period, approved_by) "
            "VALUES (%s, %s, %s, %s, tstzrange(%s, %s, '[)'), %s)",
            (az.id, op, az.s1, az.s2, h(24), h(48), attore),
        )
        c.commit()
    occupa(app_dsn, az, "operator_commitment", op, az.s2, h(30), h(31), attore)
    for sede, da, a in (
        (az.s1, h(30), h(31)),  # durante il trasferimento non e nella sede d'origine
        (az.s2, h(23), h(25)),  # a cavallo dell'inizio del trasferimento
        (az.s2, h(47), h(49)),  # a cavallo della fine
        (az.s2, h(50), h(51)),  # dopo il ritorno
    ):
        with pytest.raises(
            psycopg.errors.CheckViolation,
            match=r"operator_commitment: (sede non operativa|la sede non e la sede operativa)",
        ):
            occupa(app_dsn, az, "operator_commitment", op, sede, da, a, attore)
    occupa(app_dsn, az, "operator_commitment", op, az.s1, h(50), h(51), attore)


def test_risorse_non_attive_intervalli_e_altra_azienda(schema: str, app_dsn: str) -> None:
    az, attore = _base(schema)
    altra, attore2 = _base(schema)
    spento = inserisci_operatore(schema, az.id, az.s1, "OCC03", stato="non_attivo")
    fermo = inserisci_veicolo(schema, az.id, az.s1, "MZ03", "ZZ333AA", stato="non_attivo")
    with pytest.raises(psycopg.errors.CheckViolation, match="operatore non attivo"):
        occupa(app_dsn, az, "operator_commitment", spento, az.s1, h(0), h(1), attore)
    with pytest.raises(psycopg.errors.CheckViolation) as e:
        occupa(app_dsn, az, "vehicle_commitment", fermo, az.s1, h(0), h(1), attore)
    assert e.value.diag.constraint_name == "vehicle_commitment_disponibile"
    op = inserisci_operatore(schema, az.id, az.s1, "OCC04")
    with come(app_dsn, az.id) as c:
        for intervallo, args in (
            ("tstzrange(%s, %s, '(]')", (h(0), h(1))),  # estremi non semiaperti
            ("tstzrange(%s, NULL, '[)')", (h(0),)),  # senza fine
            ("tstzrange(%s, %s, '[)')", (h(0), h(0))),  # vuoto
        ):
            # l'origine (revisione e blocco) c'e: il rifiuto atteso e quello dell'intervallo, non dell'obbligo di origine
            rev, blocco = origine_di_prova(c, az.id, az.s1, attore, h(0), h(1), operatori=[op])
            with pytest.raises(psycopg.errors.CheckViolation) as e:
                c.execute(
                    f"INSERT INTO operator_commitment (tenant_id, site_id, operator_id, occupied_range, created_by, source_schedule_revision_id, route_block_id) "
                    f"VALUES (%s, %s, %s, {intervallo}, %s, %s, %s)",
                    (az.id, az.s1, op, *args, attore, rev, blocco),
                )
            assert e.value.diag.constraint_name == "operator_commitment_periodo"
            c.rollback()
            c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(az.id),))
    with (
        come(schema, az.id) as c,
        pytest.raises(psycopg.errors.CheckViolation) as e,
    ):  # solo attiva (proprietario)
        c.execute(
            "INSERT INTO operator_commitment (tenant_id, site_id, operator_id, occupied_range, created_by, active) "
            "VALUES (%s, %s, %s, tstzrange(%s, %s, '[)'), %s, false)",
            (az.id, az.s1, op, h(0), h(1), attore),
        )
    assert "si inserisce solo un'occupazione attiva" in str(e.value)
    # operatore di un'altra azienda, o riga per un'altra azienda: impossibile anche col contesto giusto
    op2 = inserisci_operatore(schema, altra.id, altra.s1, "OCC05")
    # l'origine non si puo creare per un operatore di un'altra azienda (m05=True: nessuna origine): il rifiuto atteso
    # e quello del trigger, che gira prima del CHECK sull'origine e non vede l'operatore (RLS) prima ancora della FK
    with pytest.raises(psycopg.errors.CheckViolation, match="operatore non attivo"):
        occupa(app_dsn, az, "operator_commitment", op2, az.s1, h(0), h(1), attore, m05=True)
    # riga di un'altra azienda col contesto di questa: rifiutata (il trigger, che gira prima del WITH CHECK
    # della policy, non vede l'operatore attraverso la RLS)
    with pytest.raises((psycopg.errors.InsufficientPrivilege, psycopg.errors.CheckViolation)) as e2:
        occupa(
            app_dsn, az, "operator_commitment", op2, altra.s1, h(0), h(1), attore2, tenant=altra.id, m05=True
        )
    assert "operatore non attivo" in str(e2.value) or isinstance(
        e2.value, psycopg.errors.InsufficientPrivilege
    )


def test_rls_sola_disattivazione_e_nessuna_cancellazione(schema: str, app_dsn: str) -> None:
    az, attore = _base(schema)
    altra, _ = _base(schema)
    op = inserisci_operatore(schema, az.id, az.s1, "OCC06")
    occ = occupa(app_dsn, az, "operator_commitment", op, az.s1, h(0), h(1), attore)
    with come(app_dsn, altra.id) as c:
        assert c.execute("SELECT count(*) FROM operator_commitment").fetchone() == (0,)
    with come(app_dsn, None) as c:
        assert c.execute("SELECT count(*) FROM operator_commitment").fetchone() == (0,)
    with come(schema, az.id) as c:  # anche il proprietario: nessuna modifica che non sia la disattivazione
        for sql, args in (
            ("UPDATE operator_commitment SET site_id = %s WHERE id = %s", (az.s2, occ)),
            ("UPDATE operator_commitment SET active = false WHERE id = %s", (occ,)),  # senza chi disattiva
            ("UPDATE operator_commitment SET route_block_id = gen_random_uuid() WHERE id = %s", (occ,)),
        ):
            with pytest.raises(psycopg.errors.CheckViolation):
                c.execute(sql, args)
            c.rollback()
            c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(az.id),))
        riga: Any = c.execute(
            "UPDATE operator_commitment SET active = false, deactivated_by = %s, deactivated_at = '2001-01-01' "
            "WHERE id = %s RETURNING deactivated_at > now() - interval '1 minute'",
            (attore, occ),
        ).fetchone()
        assert riga == (True,)  # istante fissato dal database
        c.commit()
        with pytest.raises(psycopg.errors.CheckViolation):  # una volta sola, niente riattivazione
            c.execute(
                "UPDATE operator_commitment SET active = true, deactivated_by = NULL, deactivated_at = NULL"
            )
        c.rollback()
        c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(az.id),))
        for sql in ("DELETE FROM operator_commitment", "TRUNCATE operator_commitment"):
            with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState):
                c.execute(sql)
            c.rollback()
            c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(az.id),))
    with come(app_dsn, az.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute("DELETE FROM vehicle_commitment")


def test_downgrade_fail_closed_con_righe_pulito_senza_e_nuovo_upgrade(schema: str, app_dsn: str) -> None:
    az, attore = _base(schema)
    mezzo = inserisci_veicolo(schema, az.id, az.s1, "MZ07", "ZZ777AA")
    with senza_obbligo_di_origine(schema):  # dati come in M05: nessuna origine
        occupa(app_dsn, az, "vehicle_commitment", mezzo, az.s1, h(0), h(1), attore, m05=True)
    with pytest.raises(Exception, match="downgrade 0041 rifiutato"):
        migrate.run(schema, "downgrade", "0040")
    assert versione(schema) == VERSIONE_TESTA
    svuota_veicoli_di_prova(schema)
    migrate.run(schema, "downgrade", "0040")
    assert versione(schema) == "0040"
    with psycopg.connect(schema) as c:
        for tabella in TABELLE:
            assert c.execute("SELECT to_regclass(%s)", (tabella,)).fetchone() == (None,)
        assert (
            c.execute("SELECT 1 FROM pg_constraint WHERE conname = 'vehicle_tenant_site_id_key'").fetchone()
            is None
        )
    migrate.run(schema, "upgrade", "head")
    assert versione(schema) == VERSIONE_TESTA
