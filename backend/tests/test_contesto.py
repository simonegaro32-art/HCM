"""Modulo unico di contesto tenant (W-ARC-005; SEC-POL-005, DAT-019; ARCH-VAL-005/006).

Unit senza database e prove su PostgreSQL reale con i ruoli non privilegiati dei test.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import psycopg
import pytest
from pydantic import BaseModel
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from hcm_backend import contesto, db, migrate
from tests.conftest import carica_aziende

A = uuid.UUID("aaaaaaaa-0000-4000-8000-0000000000a1")


@dataclass(frozen=True)
class PrincipalProva(contesto.PrincipalServer):
    tenant_id: uuid.UUID


class ModelloClient(BaseModel):
    """Come un corpo JSON del client: ha un `tenant_id`, ma non è un'identità del server."""

    tenant_id: uuid.UUID


@dataclass(frozen=True)
class FintoPrincipal:  # duck typing: stessa forma, nessuna base nominale
    tenant_id: uuid.UUID


def test_solo_tipi_nominali_del_server() -> None:
    for estraneo in (ModelloClient(tenant_id=A), FintoPrincipal(A), {"tenant_id": A}):
        with pytest.raises(contesto.ErroreContestoTenant):
            contesto.tenant_di(estraneo)  # type: ignore[arg-type]


def test_tenant_di_accetta_uuid_e_principal() -> None:
    assert contesto.tenant_di(A) == A
    assert contesto.tenant_di(PrincipalProva(A)) == A


@pytest.mark.parametrize("cattivo", ["aaaaaaaa-0000-4000-8000-0000000000a1", None, 7, uuid.UUID(int=0)])
def test_tenant_non_valido_rifiutato(cattivo: Any) -> None:
    """Una stringa (tipicamente arrivata dal client) o l'UUID nullo non diventano mai un tenant."""
    with pytest.raises(contesto.ErroreContestoTenant):
        contesto.tenant_di(cattivo)
    with pytest.raises(contesto.ErroreContestoTenant):
        contesto.tenant_di(PrincipalProva(cattivo))


@pytest.fixture(scope="module")
def schema(owner_dsn: str, app_dsn: str, maint_dsn: str) -> Iterator[Any]:
    migrate.run(owner_dsn, "upgrade", "head")
    yield carica_aziende(owner_dsn)
    migrate.run(owner_dsn, "downgrade", "base")


@pytest.fixture
def engine_app(app_dsn: str) -> Iterator[Engine]:
    e = create_engine(db.sync_url(app_dsn), pool_size=1, max_overflow=0)  # una sola connessione: si riusa
    yield e
    e.dispose()


@pytest.fixture
def engine_maint(maint_dsn: str) -> Iterator[Engine]:
    e = create_engine(db.sync_url(maint_dsn), pool_size=1, max_overflow=0)
    yield e
    e.dispose()


@pytest.mark.db
def test_helper_rifiuta_fuori_transazione(schema: Any, engine_app: Engine) -> None:
    with engine_app.connect() as conn, pytest.raises(contesto.FuoriTransazione):
        contesto.imposta_sync(conn, schema.azienda("alfa").id)


@pytest.mark.db
def test_helper_rifiuta_autocommit(schema: Any, engine_app: Engine) -> None:
    """In autocommit `set_config(..., true)` svanirebbe subito: lo si rileva rileggendo la variabile."""
    with engine_app.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        with conn.begin(), pytest.raises(contesto.FuoriTransazione):
            contesto.imposta_sync(conn, schema.azienda("alfa").id)


@pytest.mark.db
def test_helper_async_rifiuta_fuori_transazione(schema: Any, app_dsn: str) -> None:
    async def go() -> None:
        engine = db.make_engine(app_dsn)
        try:
            async with engine.connect() as conn:
                with pytest.raises(contesto.FuoriTransazione):
                    await contesto.imposta(conn, schema.azienda("alfa").id)
        finally:
            await engine.dispose()

    asyncio.run(go())


@pytest.mark.db
def test_contesto_non_sopravvive_a_commit_rollback_ed_errore(schema: Any, engine_app: Engine) -> None:
    """ARCH-VAL-006: sulla stessa connessione del pool il tenant non passa alla transazione successiva."""
    alfa = schema.azienda("alfa").id

    def dopo() -> tuple[str | None, int]:
        with engine_app.begin() as conn:  # stessa e unica connessione del pool
            ctx = conn.execute(text("SELECT current_setting('hcm.tenant_id', true)")).scalar()
            righe = conn.execute(text("SELECT count(*) FROM site")).scalar_one()
            return ctx, righe

    with contesto.transazione(engine_app, alfa) as conn:
        assert conn.execute(text("SELECT count(*) FROM site")).scalar_one() == 2
    assert dopo() == ("", 0), "dopo il commit"

    with pytest.raises(RuntimeError), contesto.transazione(engine_app, alfa) as conn:
        assert conn.execute(text("SELECT count(*) FROM site")).scalar_one() == 2
        raise RuntimeError("errore applicativo a metà transazione")
    assert dopo() == ("", 0), "dopo il rollback per errore"

    with (
        pytest.raises(Exception, match=r"(?i)violates|permission|row-level"),
        contesto.transazione(engine_app, alfa) as conn,
    ):
        conn.execute(text("INSERT INTO tenant (code, name) VALUES ('x', 'x')"))
    assert dopo() == ("", 0), "dopo un errore del database"


@pytest.mark.db
def test_manutenzione_legge_solo_elenco_id(schema: Any, engine_maint: Engine, engine_app: Engine) -> None:
    attesi = {a.id for a in schema.aziende}
    assert set(contesto.tenant_registrati(engine_maint)) == attesi
    with pytest.raises(contesto.ErroreContestoTenant, match="manutenzione"):
        contesto.tenant_registrati(engine_app)  # il runtime non è membro di hcm_maintenance
    with engine_maint.begin() as conn:
        for colonna in ("name", "code", "status"):
            with pytest.raises(Exception, match=r"(?i)permission denied"), conn.begin_nested():
                conn.execute(text(f"SELECT {colonna} FROM tenant"))  # noqa: S608 (colonne fisse del test)


@pytest.mark.db
def test_manutenzione_senza_contesto_non_vede_dati_ne_scrive(schema: Any, engine_maint: Engine) -> None:
    with engine_maint.begin() as conn:
        assert conn.execute(text("SELECT count(*) FROM tec_outbox")).scalar_one() == 0
        for sql in (
            "SELECT count(*) FROM site",
            "INSERT INTO tec_outbox (tenant_id, tipo, aggregato_id, payload) "
            "VALUES (gen_random_uuid(), 'x', gen_random_uuid(), '{}')",
            "DELETE FROM tec_outbox",
            "CREATE TABLE intrusa (id int)",
            "TRUNCATE tec_outbox",
        ):
            with pytest.raises(Exception, match=r"(?i)permission denied"), conn.begin_nested():
                conn.execute(text(sql))


@pytest.mark.db
def test_per_ogni_tenant_non_si_ferma_al_primo_guasto(schema: Any, engine_maint: Engine) -> None:
    alfa, beta = schema.azienda("alfa").id, schema.azienda("beta").id
    viste: list[uuid.UUID] = []

    def azione(t: uuid.UUID) -> int:
        viste.append(t)
        if t == min(alfa, beta):
            raise ConnectionError("guasto sintetico con dettagli riservati")
        return 7

    r = contesto.per_ogni_tenant(engine_maint, azione)
    assert sorted(viste) == sorted([alfa, beta]), "il guasto di un tenant non ferma gli altri"
    assert r.errori == {min(alfa, beta): "ConnectionError"}, "solo la classe dell'errore, mai il testo"
    assert r.per_tenant == {max(alfa, beta): 7}
    assert not r.completo


@pytest.mark.db
def test_il_contesto_si_legge_solo_dentro_la_transazione_psycopg(schema: Any, app_dsn: str) -> None:
    """Controllo di contorno: fuori da `transazione` un ruolo runtime non vede nessuna sede."""
    with psycopg.connect(app_dsn) as conn:
        assert conn.execute("SELECT count(*) FROM site").fetchone() == (0,)
