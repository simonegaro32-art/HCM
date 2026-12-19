"""Migrazione 0045: colonna di origine delle occupazioni (DoR M06 §1.2 punto 2; HCM-07:167; DAT-003).

Ruoli reali. Dopo 0048 la FK verso `schedule_revision` esiste (fixture con revisione e blocco veri). Provati: colonna nullable su entrambe le tabelle, righe senza origine ancora valide (dati M05),
INSERT dell'origine consentito al ruolo applicativo e UPDATE no, origine immutabile anche alla disattivazione
(la sola modifica ammessa resta la disattivazione, con controllo positivo), esclusione invariata, downgrade
fail closed con un'origine valorizzata, pulito altrimenti (funzione di trigger ripristinata, disattivazione
ancora ammessa) e nuovo upgrade. La colonna nasce senza FK (0045); la FK arriva con 0048 e qui se ne verifica la
presenza al head. Dati sintetici."""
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
from tests.pianificazione_ambiente import (
    origine_di_prova,
    scollega_e_svuota_origini,
    senza_obbligo_di_origine,
)
from tests.veicoli_ambiente import inserisci_veicolo, svuota_veicoli_di_prova
from tests.versione_testa import VERSIONE_TESTA

pytestmark = pytest.mark.db
TABELLE = {"operator_commitment": "operator_id", "vehicle_commitment": "vehicle_id"}
T0 = datetime(2031, 4, 7, 8, 0, tzinfo=UTC)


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


def come(dsn: str, tenant: uuid.UUID) -> psycopg.Connection[Any]:
    c = psycopg.connect(dsn)
    c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(tenant),))
    return c


def _base(dsn: str) -> tuple[Azienda, uuid.UUID, dict[str, uuid.UUID]]:
    az = azienda_nuova(dsn)
    attore = inserisci(dsn, az, "amministrativo", [az.s1, az.s2])
    risorse = {
        "operator_commitment": inserisci_operatore(dsn, az.id, az.s1, "OR45"),
        "vehicle_commitment": inserisci_veicolo(dsn, az.id, az.s1, "MZ45", "ZZ451AA"),
    }
    return az, attore, risorse


def crea_origine(
    app: str, az: Azienda, tabella: str, risorsa: uuid.UUID, attore: uuid.UUID, ora: int
) -> tuple[uuid.UUID, uuid.UUID]:
    """Dopo 0048 l'origine e una revisione vera e un blocco vero della sede (fixture, stesse asserzioni)."""
    da = T0 + timedelta(hours=ora)
    with come(app, az.id) as c:
        if tabella == "vehicle_commitment":
            esito = origine_di_prova(c, az.id, az.s1, attore, da, da + timedelta(hours=1), veicolo=risorsa)
        else:
            esito = origine_di_prova(
                c, az.id, az.s1, attore, da, da + timedelta(hours=1), operatori=[risorsa]
            )
        c.commit()
    return esito


def occupa(
    dsn: str,
    az: Azienda,
    tabella: str,
    risorsa: uuid.UUID,
    attore: uuid.UUID,
    ora: int,
    origine: uuid.UUID | None,
    blocco: uuid.UUID | None = None,
    owner: str | None = None,
) -> uuid.UUID:
    da = T0 + timedelta(hours=ora)
    sql = (
        f"INSERT INTO {tabella} (tenant_id, site_id, {TABELLE[tabella]}, occupied_range, created_by, source_schedule_revision_id, route_block_id) "
        "VALUES (%s, %s, %s, tstzrange(%s, %s, '[)'), %s, %s, %s) RETURNING id"
    )
    args = (az.id, az.s1, risorsa, da, da + timedelta(hours=1), attore, origine, blocco)
    if (
        origine is None
    ):  # riga come in M05 (senza origine): il proprietario sospende un istante il CHECK NOT VALID
        assert owner is not None
        with senza_obbligo_di_origine(owner), come(dsn, az.id) as c:
            riga: Any = c.execute(sql, args).fetchone()
            c.commit()
    else:
        with come(dsn, az.id) as c:
            riga = c.execute(sql, args).fetchone()
            c.commit()
    return uuid.UUID(str(riga[0]))


def test_colonna_nullable_con_fk_di_0048_e_grant_di_solo_insert(schema: str) -> None:
    assert versione(schema) == VERSIONE_TESTA
    with psycopg.connect(schema) as c:
        for tabella in TABELLE:
            assert c.execute(
                "SELECT is_nullable, data_type FROM information_schema.columns WHERE table_name = %s AND column_name = 'source_schedule_revision_id'",
                (tabella,),
            ).fetchone() == ("YES", "uuid")
            assert c.execute(
                "SELECT 1 FROM pg_constraint WHERE conrelid = %s::regclass AND contype = 'f' AND pg_get_constraintdef(oid) LIKE '%%source_schedule_revision_id%%'",
                (tabella,),
            ).fetchone()  # dopo 0048 la FK verso la revisione di calendario esiste
            privilegi = {
                r[0]
                for r in c.execute(
                    "SELECT privilege_type FROM information_schema.column_privileges WHERE grantee = 'hcm_runtime' AND table_name = %s AND column_name = 'source_schedule_revision_id'",
                    (tabella,),
                )
            }
            assert privilegi == {"INSERT", "SELECT"}  # nessun UPDATE della colonna


@pytest.mark.parametrize("tabella", list(TABELLE))
def test_origine_immutabile_anche_alla_disattivazione_e_righe_m05_valide(
    schema: str, app_dsn: str, tabella: str
) -> None:
    az, attore, risorse = _base(schema)
    senza = occupa(
        app_dsn, az, tabella, risorse[tabella], attore, 0, None, owner=schema
    )  # riga come in M05: valida
    origine, blocco = crea_origine(app_dsn, az, tabella, risorse[tabella], attore, 2)
    con = occupa(app_dsn, az, tabella, risorse[tabella], attore, 2, origine, blocco)
    with come(app_dsn, az.id) as c:
        assert c.execute(
            f"SELECT source_schedule_revision_id FROM {tabella} WHERE id = %s", (con,)
        ).fetchone() == (origine,)
        assert c.execute(
            f"SELECT source_schedule_revision_id FROM {tabella} WHERE id = %s", (senza,)
        ).fetchone() == (None,)
    with (
        come(app_dsn, az.id) as c,
        pytest.raises(psycopg.errors.InsufficientPrivilege),
    ):  # il runtime non scrive l'origine
        c.execute(f"UPDATE {tabella} SET source_schedule_revision_id = %s WHERE id = %s", (uuid.uuid4(), con))
    with (
        come(schema, az.id) as c,
        pytest.raises(psycopg.errors.CheckViolation),
    ):  # nemmeno il proprietario, nemmeno con la disattivazione
        c.execute(
            f"UPDATE {tabella} SET active = false, deactivated_by = %s, source_schedule_revision_id = %s WHERE id = %s",
            (attore, uuid.uuid4(), con),
        )
    with come(schema, az.id) as c, pytest.raises(psycopg.errors.CheckViolation):
        c.execute(
            f"UPDATE {tabella} SET active = false, deactivated_by = %s, source_schedule_revision_id = NULL WHERE id = %s",
            (attore, con),
        )
    with come(app_dsn, az.id) as c:  # positivo: la sola disattivazione, con l'origine invariata, riesce
        c.execute(f"UPDATE {tabella} SET active = false, deactivated_by = %s WHERE id = %s", (attore, con))
        assert c.execute(
            f"SELECT active, source_schedule_revision_id FROM {tabella} WHERE id = %s", (con,)
        ).fetchone() == (False, origine)
        c.commit()
    with come(app_dsn, az.id) as c:  # positivo: anche la riga senza origine si disattiva
        c.execute(f"UPDATE {tabella} SET active = false, deactivated_by = %s WHERE id = %s", (attore, senza))
        c.commit()


def test_esclusione_invariata_con_l_origine(schema: str, app_dsn: str) -> None:
    az, attore, risorse = _base(schema)
    for tabella in TABELLE:
        occupa(
            app_dsn,
            az,
            tabella,
            risorse[tabella],
            attore,
            0,
            *crea_origine(app_dsn, az, tabella, risorse[tabella], attore, 0),
        )
        with pytest.raises(psycopg.errors.ExclusionViolation):  # la doppia occupazione resta impossibile
            occupa(
                app_dsn,
                az,
                tabella,
                risorse[tabella],
                attore,
                0,
                *crea_origine(app_dsn, az, tabella, risorse[tabella], attore, 0),
            )
        occupa(
            app_dsn,
            az,
            tabella,
            risorse[tabella],
            attore,
            1,
            *crea_origine(app_dsn, az, tabella, risorse[tabella], attore, 1),
        )  # contigua: ammessa


def test_downgrade_fail_closed_con_origine_pulito_senza_e_nuovo_upgrade(schema: str, app_dsn: str) -> None:
    az, attore, risorse = _base(schema)
    senza = occupa(
        app_dsn, az, "operator_commitment", risorse["operator_commitment"], attore, 0, None, owner=schema
    )
    occupa(
        app_dsn,
        az,
        "vehicle_commitment",
        risorse["vehicle_commitment"],
        attore,
        0,
        *crea_origine(app_dsn, az, "vehicle_commitment", risorse["vehicle_commitment"], attore, 0),
    )
    scollega_e_svuota_origini(schema)  # il rollback di 0047 non deve rifiutare prima di quello di 0045
    with pytest.raises(Exception, match="downgrade 0045 rifiutato"):
        migrate.run(schema, "downgrade", "0044")
    assert versione(schema) == VERSIONE_TESTA
    svuota_veicoli_di_prova(schema)  # via le righe con origine; resta quella senza origine (dati come in M05)
    migrate.run(schema, "downgrade", "0044")
    assert versione(schema) == "0044"
    with psycopg.connect(schema) as c:
        for tabella in TABELLE:
            assert (
                c.execute(
                    "SELECT 1 FROM information_schema.columns WHERE table_name = %s AND column_name = 'source_schedule_revision_id'",
                    (tabella,),
                ).fetchone()
                is None
            )
    with come(app_dsn, az.id) as c:  # funzione ripristinata: la disattivazione funziona ancora
        c.execute(
            "UPDATE operator_commitment SET active = false, deactivated_by = %s WHERE id = %s",
            (attore, senza),
        )
        c.commit()
    migrate.run(schema, "upgrade", "head")
    assert versione(schema) == VERSIONE_TESTA
