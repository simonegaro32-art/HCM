# ruff: noqa: E501, S608 (righe lunghe di SQL e commenti; SQL con soli letterali costanti del test)
"""Migrazione 0048: FK e obbligo di origine delle occupazioni (DoR M06 §7.2; DEC-98 p.8; DAT-003). Ruoli reali.
Provati: FK composte verso revisione, blocco e membri; CHECK `NOT active OR (...)` NOT VALID (mai validato);
INSERT senza origine o senza blocco rifiutato, con entrambi accettato; riga di M05 attiva e senza origine ancora
DISATTIVABILE; blocco di un altro mezzo, operatore non membro, revisione di un'altra sede rifiutati; downgrade che
toglie SOLO i vincoli (colonne e righe intatte, ripetibile) e nuovo upgrade che fallisce chiuso con un'origine
inesistente. Dati sintetici. Ogni prova negativa ha il suo controllo positivo."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import psycopg
import pytest

from hcm_backend import migrate
from tests.cataloghi_ambiente import svuota_cataloghi_di_prova
from tests.operatori_ambiente import svuota_operatori_di_prova
from tests.pazienti_ambiente import svuota_pazienti_di_prova
from tests.pianificazione_ambiente import origine_di_prova, svuota_pianificazione_di_prova
from tests.richieste_ambiente import svuota_richieste_di_prova
from tests.veicoli_ambiente import inserisci_veicolo, svuota_veicoli_di_prova
from tests.versione_testa import VERSIONE_TESTA
from tests.visite_ambiente import INIZIO, Mondo, come

pytestmark = pytest.mark.db
TABELLE = {"operator_commitment": "operator_id", "vehicle_commitment": "vehicle_id"}
VINCOLI = ("origine_fk", "blocco_fk", "origine_blocco_fk", "blocco_risorsa_fk", "origine_obbligatoria")


def _pulisci(dsn: str) -> None:
    svuota_pianificazione_di_prova(dsn)
    svuota_veicoli_di_prova(dsn)
    svuota_operatori_di_prova(dsn)
    svuota_richieste_di_prova(dsn)
    svuota_pazienti_di_prova(dsn)
    svuota_cataloghi_di_prova(dsn)


@pytest.fixture(scope="module")
def schema(owner_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "upgrade", "head")
    yield owner_dsn
    _pulisci(owner_dsn)
    migrate.run(owner_dsn, "downgrade", "base")


@pytest.fixture(autouse=True)
def _pulito(schema: str) -> Iterator[None]:
    yield
    _pulisci(schema)


@pytest.fixture
def m(schema: str, app_dsn: str) -> Mondo:
    return Mondo(schema, app_dsn)


def versione(dsn: str) -> str:
    with psycopg.connect(dsn) as c:
        riga = c.execute("SELECT version_num FROM alembic_version").fetchone()
    assert riga is not None
    return str(riga[0])


def occupa(
    app: str,
    m: Mondo,
    tabella: str,
    risorsa: uuid.UUID,
    origine: uuid.UUID | None,
    blocco: uuid.UUID | None,
    ora: int = 0,
    sede: uuid.UUID | None = None,
) -> uuid.UUID:
    da = INIZIO + timedelta(hours=ora)
    with come(app, m.az.id) as c:
        riga: Any = c.execute(
            f"INSERT INTO {tabella} (tenant_id, site_id, {TABELLE[tabella]}, occupied_range, created_by, source_schedule_revision_id, route_block_id) "
            "VALUES (%s, %s, %s, tstzrange(%s, %s, '[)'), %s, %s, %s) RETURNING id",
            (m.az.id, sede or m.az.s1, risorsa, da, da + timedelta(hours=1), m.ua, origine, blocco),
        ).fetchone()
        c.commit()
    return uuid.UUID(str(riga[0]))


def origine(
    app: str, m: Mondo, tabella: str, risorsa: uuid.UUID, ora: int = 0, sede: uuid.UUID | None = None
) -> tuple[uuid.UUID, uuid.UUID]:
    da = INIZIO + timedelta(hours=ora)
    with come(app, m.az.id) as c:
        if tabella == "vehicle_commitment":
            esito = origine_di_prova(
                c, m.az.id, sede or m.az.s1, m.ua, da, da + timedelta(hours=1), veicolo=risorsa
            )
        else:
            esito = origine_di_prova(
                c, m.az.id, sede or m.az.s1, m.ua, da, da + timedelta(hours=1), operatori=[risorsa]
            )
        c.commit()
    return esito


def risorsa_di(m: Mondo, tabella: str) -> uuid.UUID:
    return m.ops[0] if tabella == "operator_commitment" else m.veicolo


def test_vincoli_presenti_e_check_mai_validato(schema: str) -> None:
    assert versione(schema) == VERSIONE_TESTA
    with psycopg.connect(schema) as c:
        for tabella in TABELLE:
            for v in VINCOLI:
                riga: Any = c.execute(
                    "SELECT contype, convalidated, pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = %s AND conrelid = %s::regclass",
                    (f"{tabella}_{v}", tabella),
                ).fetchone()
                assert riga is not None, (tabella, v)
                if v == "origine_obbligatoria":
                    assert riga[0] == "c" and riga[1] is False  # NOT VALID: le righe di M05 restano
                    assert (
                        "(NOT active) OR" in riga[2]
                        and "source_schedule_revision_id IS NOT NULL" in riga[2]
                        and "route_block_id IS NOT NULL" in riga[2]
                    )
                else:
                    assert (
                        riga[0] == "f" and riga[1] is True and "tenant_id" in riga[2]
                    )  # FK composta con l'azienda
    fk_blocco = {
        "operator_commitment": "route_block_member(tenant_id, route_block_id, operator_id)",
        "vehicle_commitment": "route_block(tenant_id, id, vehicle_id)",
    }
    with psycopg.connect(schema) as c:
        for tabella, atteso in fk_blocco.items():
            definizione: Any = c.execute(
                "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = %s",
                (f"{tabella}_blocco_risorsa_fk",),
            ).fetchone()
            assert atteso in definizione[0]


@pytest.mark.parametrize("tabella", list(TABELLE))
def test_insert_senza_origine_o_senza_blocco_rifiutato_con_entrambi_accettato(
    schema: str, app_dsn: str, m: Mondo, tabella: str
) -> None:
    r = risorsa_di(m, tabella)
    rev, blocco = origine(app_dsn, m, tabella, r)
    for o, b in ((None, None), (rev, None), (None, blocco)):
        with pytest.raises(psycopg.errors.CheckViolation) as e:
            occupa(app_dsn, m, tabella, r, o, b)
        assert e.value.diag.constraint_name == f"{tabella}_origine_obbligatoria"
    assert occupa(app_dsn, m, tabella, r, rev, blocco)  # controllo positivo
    with psycopg.connect(schema) as c:  # il CHECK non e mai stato validato dall'uso
        assert c.execute(
            "SELECT convalidated FROM pg_constraint WHERE conname = %s", (f"{tabella}_origine_obbligatoria",)
        ).fetchone() == (False,)


@pytest.mark.parametrize("tabella", list(TABELLE))
def test_righe_m05_a_revisione_0047_restano_valide_dopo_l_upgrade_e_si_disattivano(
    schema: str, app_dsn: str, m: Mondo, tabella: str
) -> None:
    """Dati come in M05: attivi e senza origine, scritti quando la testa e 0047 (nessun obbligo ancora). L'upgrade li
    lascia, il CHECK NOT VALID non li tocca, la disattivazione resta possibile; nei test nessun DDL sui vincoli."""
    migrate.run(schema, "downgrade", "0047")
    vecchia = occupa(app_dsn, m, tabella, risorsa_di(m, tabella), None, None, ora=5)
    migrate.run(schema, "upgrade", "head")
    assert versione(schema) == VERSIONE_TESTA
    with psycopg.connect(schema) as c:
        assert c.execute(
            "SELECT convalidated FROM pg_constraint WHERE conname = %s", (f"{tabella}_origine_obbligatoria",)
        ).fetchone() == (False,)
        assert c.execute(  # FORCE RLS mai toccato dalla migrazione
            "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = %s", (tabella,)
        ).fetchone() == (True, True)
    with come(app_dsn, m.az.id) as c:
        assert c.execute(
            f"SELECT active, source_schedule_revision_id, route_block_id FROM {tabella} WHERE id = %s",
            (vecchia,),
        ).fetchone() == (True, None, None)
        c.execute(f"UPDATE {tabella} SET active = false, deactivated_by = %s WHERE id = %s", (m.ua, vecchia))
        assert c.execute(
            f"SELECT active, source_schedule_revision_id, route_block_id FROM {tabella} WHERE id = %s",
            (vecchia,),
        ).fetchone() == (False, None, None)
        c.commit()
    # la riga disattivata non e piu attiva: il vincolo continua a valere per le nuove
    with pytest.raises(psycopg.errors.CheckViolation) as e:
        occupa(app_dsn, m, tabella, risorsa_di(m, tabella), None, None, ora=5)
    assert e.value.diag.constraint_name == f"{tabella}_origine_obbligatoria"


@pytest.mark.parametrize("tabella", list(TABELLE))
def test_origine_e_blocco_devono_coincidere(schema: str, app_dsn: str, m: Mondo, tabella: str) -> None:
    r = risorsa_di(m, tabella)
    rev1, blocco1 = origine(app_dsn, m, tabella, r, ora=0)
    rev2, blocco2 = origine(app_dsn, m, tabella, r, ora=4)
    with pytest.raises(psycopg.errors.ForeignKeyViolation) as e:  # revisione di un blocco, blocco di un'altra
        occupa(app_dsn, m, tabella, r, rev2, blocco1, ora=0)
    assert e.value.diag.constraint_name == f"{tabella}_origine_blocco_fk"
    assert occupa(app_dsn, m, tabella, r, rev1, blocco1, ora=0)  # controllo positivo: coppia coerente
    assert occupa(app_dsn, m, tabella, r, rev2, blocco2, ora=4)


def test_fk_blocco_di_un_altro_mezzo_operatore_non_membro_revisione_di_un_altra_sede(
    schema: str, app_dsn: str, m: Mondo
) -> None:
    altro_mezzo = inserisci_veicolo(schema, m.az.id, m.az.s1, "MZALTRO", "ZZ999ZZ")
    rev, blocco = origine(app_dsn, m, "vehicle_commitment", altro_mezzo)  # blocco del mezzo `altro_mezzo`
    with pytest.raises(psycopg.errors.ForeignKeyViolation) as e:
        occupa(app_dsn, m, "vehicle_commitment", m.veicolo, rev, blocco)  # il blocco non e del mezzo occupato
    assert e.value.diag.constraint_name == "vehicle_commitment_blocco_risorsa_fk"
    assert occupa(app_dsn, m, "vehicle_commitment", altro_mezzo, rev, blocco)  # positivo: il mezzo del blocco
    rev2, blocco2 = origine(app_dsn, m, "operator_commitment", m.ops[0], ora=3)
    with pytest.raises(psycopg.errors.ForeignKeyViolation) as e2:
        occupa(
            app_dsn, m, "operator_commitment", m.ops[1], rev2, blocco2, ora=3
        )  # operatore non membro del blocco
    assert e2.value.diag.constraint_name == "operator_commitment_blocco_risorsa_fk"
    assert occupa(app_dsn, m, "operator_commitment", m.ops[0], rev2, blocco2, ora=3)
    # revisione di un'altra sede (stesso blocco): la FK composta con la sede lo impedisce
    with come(app_dsn, m.az.id) as c:
        altra_rev: Any = c.execute(
            "INSERT INTO schedule_revision (tenant_id, site_id, cause, approved_by) VALUES (%s, %s, 'conferma', %s) RETURNING id",
            (m.az.id, m.az.s2, m.ua),
        ).fetchone()
        c.commit()
    rev3, blocco3 = origine(app_dsn, m, "vehicle_commitment", m.veicolo, ora=8)
    with pytest.raises(psycopg.errors.ForeignKeyViolation) as e3:
        occupa(app_dsn, m, "vehicle_commitment", m.veicolo, altra_rev[0], blocco3, ora=8)
    assert e3.value.diag.constraint_name == "vehicle_commitment_origine_fk"
    assert occupa(app_dsn, m, "vehicle_commitment", m.veicolo, rev3, blocco3, ora=8)
    # origine inesistente
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        occupa(app_dsn, m, "vehicle_commitment", m.veicolo, uuid.uuid4(), blocco3, ora=12)


def test_downgrade_toglie_solo_i_vincoli_e_nuovo_upgrade_fallisce_chiuso_con_origine_inesistente(
    schema: str, app_dsn: str, m: Mondo
) -> None:
    rev, blocco = origine(app_dsn, m, "vehicle_commitment", m.veicolo)
    ok = occupa(app_dsn, m, "vehicle_commitment", m.veicolo, rev, blocco)
    migrate.run(schema, "downgrade", "0047")
    assert versione(schema) == "0047"
    with psycopg.connect(schema) as c:
        for tabella in TABELLE:
            for v in VINCOLI:
                assert (
                    c.execute(
                        "SELECT 1 FROM pg_constraint WHERE conname = %s", (f"{tabella}_{v}",)
                    ).fetchone()
                    is None
                )
            assert c.execute(
                "SELECT count(*) FROM information_schema.columns WHERE table_name = %s AND column_name IN ('source_schedule_revision_id', 'route_block_id')",
                (tabella,),
            ).fetchone() == (2,)
    with come(app_dsn, m.az.id) as c:  # la riga resta; senza i vincoli si scrive come in M05
        assert c.execute("SELECT count(*) FROM vehicle_commitment WHERE id = %s", (ok,)).fetchone() == (1,)
    dangling = occupa(app_dsn, m, "operator_commitment", m.ops[0], uuid.uuid4(), uuid.uuid4(), ora=4)
    with pytest.raises(
        Exception, match="violates foreign key constraint"
    ):  # fail closed: l'origine non esiste
        migrate.run(schema, "upgrade", "head")
    assert versione(schema) == "0047"
    with come(app_dsn, m.az.id) as c:
        c.execute(
            "UPDATE operator_commitment SET active = false, deactivated_by = %s WHERE id = %s",
            (m.ua, dangling),
        )
        c.commit()
    # disattivata ma con origine inesistente: la FK la rifiuta comunque (nessuna riga orfana ammessa)
    with pytest.raises(Exception, match="violates foreign key constraint"):
        migrate.run(schema, "upgrade", "head")
    svuota_pianificazione_di_prova(schema)  # (toglie anche le occupazioni di prova)
    migrate.run(schema, "upgrade", "head")
    assert versione(schema) == VERSIONE_TESTA
    migrate.run(schema, "downgrade", "0047")  # ripetibile
    migrate.run(schema, "upgrade", "head")
    assert versione(schema) == VERSIONE_TESTA
