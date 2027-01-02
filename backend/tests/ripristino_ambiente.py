"""Un ripristino a un istante, in prova: la fotografia e il ritorno indietro sono copie vere dell'intero database (`CREATE DATABASE …
TEMPLATE`), quindi torna indietro tutto, non solo le tabelle che la prova conosce. Il PITR con i WAL si prova in `compose_smoke.sh`."""

# ruff: noqa: E501 (righe lunghe nei test)
from __future__ import annotations

import contextlib
import uuid
from collections.abc import Callable, Iterator
from datetime import datetime
from typing import Any

import psycopg
from psycopg import sql
from sqlalchemy import Engine, create_engine

from hcm_backend import ripristino
from hcm_backend.db import sync_url
from tests.conftest import ADMIN_DSN


@contextlib.contextmanager
def proprietario(dsn: str) -> Iterator[Engine]:
    engine = create_engine(sync_url(dsn), hide_parameters=True)
    try:
        yield engine
    finally:
        engine.dispose()


class Fotografia:
    """Il database com'e adesso. `torna()` rimette questo al posto di quello corrente: le connessioni aperte cadono, come in un guasto."""

    def __init__(self, owner_dsn: str) -> None:
        self.owner = owner_dsn
        with psycopg.connect(owner_dsn) as c:
            riga = c.execute("SELECT current_database(), current_user").fetchone()
        assert riga is not None
        self.db, self.ruolo = str(riga[0]), str(riga[1])
        self.copia = f"{self.db}_foto_{uuid.uuid4().hex[:6]}"
        self._clona(self.db, self.copia)

    def _clona(self, da: str, a: str) -> None:
        assert ADMIN_DSN is not None
        with psycopg.connect(ADMIN_DSN, autocommit=True) as admin:
            ferma = sql.SQL("ALTER DATABASE {} ALLOW_CONNECTIONS {}")
            admin.execute(ferma.format(sql.Identifier(da), sql.Literal(False)))
            try:
                admin.execute(
                    "SELECT pg_terminate_backend(pid, 5000) FROM pg_stat_activity WHERE datname = %s", (da,)
                )
                admin.execute(
                    sql.SQL("CREATE DATABASE {} TEMPLATE {} OWNER {}").format(
                        sql.Identifier(a), sql.Identifier(da), sql.Identifier(self.ruolo)
                    )
                )
            finally:
                admin.execute(ferma.format(sql.Identifier(da), sql.Literal(True)))

    def torna(self) -> None:
        assert ADMIN_DSN is not None
        with psycopg.connect(ADMIN_DSN, autocommit=True) as admin:
            admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(self.db)))
        self._clona(self.copia, self.db)

    def butta(self) -> None:
        assert ADMIN_DSN is not None
        with psycopg.connect(ADMIN_DSN, autocommit=True) as admin:
            admin.execute(
                sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(self.copia))
            )


def incidente(
    owner_dsn: str,
    foto: Fotografia,
    punto: datetime,
    adesso: datetime,
    *,
    elenco: bool = True,
    lascia: tuple[uuid.UUID, ...] = (),
) -> ripristino.EsitoRipristino:
    """La procedura intera: legge l'elenco dall'ultimo stato, torna alla fotografia, riconcilia."""
    with proprietario(owner_dsn) as e:
        note: dict[str, Any] | None = ripristino.esporta(e) if elenco else None
    if note is not None:
        note["letto"] = adesso.isoformat()  # l'orologio della prova e nel futuro
        note["impronta"] = ripristino._impronta(note)
    foto.torna()
    with proprietario(owner_dsn) as e:
        return ripristino.riconcilia(e, punto, note, lascia_attivi=lascia, adesso=adesso)


def svuota_ripristini_di_prova(owner_dsn: str) -> None:
    """Solo per i test: il downgrade 0075 rifiuta se c'e stato un ripristino da poco."""
    with psycopg.connect(owner_dsn) as c:
        if not c.execute("SELECT to_regclass('restore_event')").fetchone()[0]:  # type: ignore[index]
            return
        c.execute("ALTER TABLE restore_event DISABLE TRIGGER USER")
        for (tenant,) in c.execute("SELECT id FROM tenant").fetchall():
            c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant),))
            c.execute("DELETE FROM restore_event")
        c.execute("ALTER TABLE restore_event ENABLE TRIGGER USER")


