"""Audit nella transazione e stallo (W-SEC-009; DAT-017). PostgreSQL reale, ruolo applicativo reale.

L'audit di successo sta nella transazione del fatto: se PostgreSQL annulla la transazione per stallo (40P01)
la ripetizione ricomincia da capo e, alla fine, c'e UNA riga di audit (non zero, non due) e UNA notifica
(fuori dalla ripetizione). Dopo i tentativi previsti l'errore passa: nessuna riga di successo, nessuna
negazione inventata, nessuna notifica. Lo stallo e iniettato dopo la scrittura dell'audit, cosi si prova che
anche la riga dell'audit torna indietro con la transazione.
"""

# ruff: noqa: F811
from __future__ import annotations

import ast
import re
import uuid
from pathlib import Path
from typing import Any

import pytest

from hcm_backend import audit, sessioni, sessioni_altrui
from tests.account_ambiente import Azienda
from tests.auth_ambiente import esegui
from tests.test_sessioni_altrui import (  # noqa: F401  (le fixture si importano per nome)
    Amb,
    D,
    O,
    amb,
    az,
    nuovo,
    servizi,
    sessione_di,
)
from tests.test_sessioni_altrui_contratto import _errore_db

pytestmark = pytest.mark.db
SRC = Path(sessioni.__file__).parent


class Iniettore:
    """Dopo la scrittura vera dell'audit di `azione`, solleva 40P01 per le prime `volte` chiamate."""

    def __init__(self, amb: Amb, azione: str, volte: int) -> None:
        self.azione, self.volte, self.chiamate = azione, volte, 0
        self.originale = amb.banco.audit.registra
        self.notifiche: list[tuple[Any, ...]] = []

    async def registra(self, evento: audit.EventoAudit, conn: Any = None) -> None:
        await self.originale(evento, conn)
        if evento.action_code == self.azione and evento.outcome == "consentito":
            self.chiamate += 1
            if self.chiamate <= self.volte:
                raise _errore_db("40P01")


def conta(amb: Amb, az: Azienda, azione: str, esito: str = "consentito") -> int:
    righe = amb.righe(
        az,
        "SELECT count(*) FROM security_audit_event WHERE action_code = %s AND outcome = %s",
        azione,
        esito,
    )
    return int(righe[0][0])


def prepara(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch, azione: str, volte: int
) -> tuple[Iniettore, list[tuple[Any, ...]]]:
    iniettore = Iniettore(amb, azione, volte)
    monkeypatch.setattr(amb.banco.audit, "registra", iniettore.registra)
    return iniettore, iniettore.notifiche


def con_notifica_contata(auth: Any, notifiche: list[tuple[Any, ...]]) -> None:
    async def notifica(t: uuid.UUID, s: str | None, a: uuid.UUID | None, x: str | None) -> None:
        notifiche.append((t, s, a, x))

    auth.sessioni.notifica = notifica


@pytest.mark.parametrize("percorso", ["admin_una", "admin_tutte", "me_una", "me_altre"])
def test_uno_stallo_una_riga_di_audit_e_una_notifica(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch, percorso: str
) -> None:
    _, d_nome = nuovo(amb, az, D)
    o_id, o_nome = nuovo(amb, az, O)
    sd = sessione_di(amb, amb.login(az, d_nome))
    t1, t2 = amb.login(az, o_nome), amb.login(az, o_nome)
    so = sessione_di(amb, t1)
    azione = {
        "admin_una": sessioni_altrui.A_REVOCA,
        "admin_tutte": sessioni_altrui.A_REVOCA_TUTTE,
        "me_una": sessioni.A_REVOCA,
        "me_altre": sessioni.A_REVOCA_ALTRE,
    }[percorso]
    iniettore, notifiche = prepara(amb, az, monkeypatch, azione, 1)

    async def scenario(engine: Any) -> None:
        _, auth, altrui = servizi(amb, engine)
        con_notifica_contata(auth, notifiche)
        sid2 = uuid.UUID(t2["session_id"])
        if percorso == "admin_una":
            await altrui.revoca(sd, o_id, sid2)
        elif percorso == "admin_tutte":
            await altrui.revoca_tutte(sd, o_id)
        elif percorso == "me_una":
            await auth.sessioni.revoca_una(so, uuid.UUID(t1["session_id"]))
        else:
            await auth.sessioni.revoca_altre(so)

    esegui(amb.banco.app, scenario)
    assert iniettore.chiamate == 2, "un tentativo annullato e uno riuscito"
    assert conta(amb, az, azione) == 1, "la riga del tentativo annullato e tornata indietro"
    assert len(notifiche) == 1, "la notifica sta fuori dalla ripetizione: una sola volta"
    if percorso in ("admin_una", "admin_tutte", "me_altre"):
        assert not amb.viva(t2)
    assert conta(amb, az, azione, "negato") == 0


@pytest.mark.parametrize("percorso", ["admin_una", "admin_tutte", "me_una", "me_altre"])
def test_stallo_ripetuto_oltre_i_tentativi_nessun_audit_di_successo_ne_notifica(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch, percorso: str
) -> None:
    from sqlalchemy.exc import DBAPIError

    _, d_nome = nuovo(amb, az, D)
    o_id, o_nome = nuovo(amb, az, O)
    sd = sessione_di(amb, amb.login(az, d_nome))
    t1, t2 = amb.login(az, o_nome), amb.login(az, o_nome)
    so = sessione_di(amb, t1)
    azione = {
        "admin_una": sessioni_altrui.A_REVOCA,
        "admin_tutte": sessioni_altrui.A_REVOCA_TUTTE,
        "me_una": sessioni.A_REVOCA,
        "me_altre": sessioni.A_REVOCA_ALTRE,
    }[percorso]
    iniettore, notifiche = prepara(amb, az, monkeypatch, azione, sessioni.TENTATIVI_STALLO + 5)

    async def scenario(engine: Any) -> None:
        _, auth, altrui = servizi(amb, engine)
        con_notifica_contata(auth, notifiche)
        if percorso == "admin_una":
            await altrui.revoca(sd, o_id, uuid.UUID(t2["session_id"]))
        elif percorso == "admin_tutte":
            await altrui.revoca_tutte(sd, o_id)
        elif percorso == "me_una":
            await auth.sessioni.revoca_una(so, uuid.UUID(t1["session_id"]))
        else:
            await auth.sessioni.revoca_altre(so)

    with pytest.raises(DBAPIError):
        esegui(amb.banco.app, scenario)
    assert iniettore.chiamate == sessioni.TENTATIVI_STALLO
    assert conta(amb, az, azione) == 0, "nessuna riga di successo per un fatto annullato"
    assert conta(amb, az, azione, "negato") == 0, "nessuna negazione inventata"
    assert notifiche == []
    assert amb.viva(t1) and amb.viva(t2), "nessuna sessione chiusa: la transazione e tornata indietro"


def test_le_funzioni_ripetute_non_notificano_e_la_notifica_sta_fuori() -> None:
    """Struttura: ogni funzione passata a `ripeti_su_stallo` (e quanto chiama) non contiene `_notifica`;
    la notifica e chiamata dal metodo pubblico, dopo la ripetizione."""
    for nome in ("sessioni.py", "sessioni_altrui.py"):
        albero = ast.parse((SRC / nome).read_text())
        metodi = {
            f.name: f for f in ast.walk(albero) if isinstance(f, ast.AsyncFunctionDef | ast.FunctionDef)
        }
        ripetuti = {
            m.group(1)
            for m in re.finditer(r"ripeti_su_stallo\(\s*lambda: self\.(\w+)\(", (SRC / nome).read_text())
        }
        assert ripetuti, nome
        for ripetuto in ripetuti:
            testo = ast.unparse(metodi[ripetuto])
            assert "_notifica" not in testo, (nome, ripetuto)
        for pubblico in (m for m in metodi.values() if "ripeti_su_stallo" in ast.unparse(m)):
            if pubblico.name == "ripeti_su_stallo":
                continue
            assert "_notifica" in ast.unparse(pubblico), (nome, pubblico.name)
