"""Dati sintetici in piu misure (TST-004…TST-006; W-ARC-019; DEC-214): ripetibili, col manifesto consegnato, e veri per il programma:
nessun riferimento perso, nessuna visita confermata che il controllo di fattibilita rifiuti."""

# ruff: noqa: E501 (righe lunghe nei test)
from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, time, timedelta
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import psycopg
import pytest
from sqlalchemy import ARRAY, Uuid, bindparam, text

from hcm_backend import (
    agenda,
    db,
    messaggi,
    migrate,
    rivalutazione,
    simulatore_mezzi,
    turno_adesso,
)
from tests import conftest
from tests import misure_sintetiche as ms

PICCOLA = ms.MISURE["piccola"]


def test_la_misura_piccola_e_quella_del_manifesto_consegnato() -> None:
    assert ms.main(["verifica", "piccola"]) == 0


def test_ogni_misura_ha_il_manifesto_dei_suoi_parametri() -> None:
    """Le misure grandi si rigenerano per intero quando si caricano: qui solo che il manifesto parli di questa versione."""
    for nome, m in ms.MISURE.items():
        dati = json.loads((ms.MANIFESTI / f"{nome}.json").read_text(encoding="utf-8"))
        senza = ("righe", "righe_in_tutto", "sha256")
        vuoto = ms.manifesto(m, [])
        assert {k: v for k, v in dati.items() if k not in senza} == {
            k: v for k, v in vuoto.items() if k not in senza
        }
        assert dati["righe"]["tenant"] == m.aziende and dati["righe"]["site"] == m.aziende * m.sedi


def test_un_altro_seme_da_altri_dati_e_le_aziende_non_si_somigliano() -> None:
    una = ms.conta(("piccola", 0, 1))
    assert una == ms.conta(("piccola", 0, 1))
    assert una != ms.conta(("piccola", 0, 1), seme=1)
    assert una != ms.conta(("piccola", 1, 1))


def test_un_manifesto_alterato_si_scopre(tmp_path: object, monkeypatch: pytest.MonkeyPatch) -> None:
    from pathlib import Path

    assert isinstance(tmp_path, Path)
    testo = (ms.MANIFESTI / "piccola.json").read_text(encoding="utf-8")
    (tmp_path / "piccola.json").write_text(testo.replace('"vehicle": 12', '"vehicle": 13'), encoding="utf-8")
    monkeypatch.setattr(ms, "MANIFESTI", tmp_path)
    assert ms.main(["verifica", "piccola"]) == 1


@pytest.fixture(scope="module")
def caricato(owner_dsn: str) -> Iterator[str]:
    """Il DSN da superutente di un database con la misura piccola."""
    assert conftest.ADMIN_DSN is not None
    dsn = urlunsplit(urlsplit(conftest.ADMIN_DSN)._replace(path=urlsplit(owner_dsn).path))
    migrate.run(owner_dsn, "upgrade", "head")
    try:
        ms.carica(dsn, PICCOLA, processi=2)
        yield dsn
    finally:
        with psycopg.connect(dsn) as c:
            c.execute("SET LOCAL session_replication_role = replica")
            for tabella in ms.COLONNE:
                if tabella != "tenant":
                    c.execute(f"DELETE FROM {tabella}")  # noqa: S608
            c.execute("DELETE FROM tenant WHERE code LIKE 'piccola-%'")
        migrate.run(owner_dsn, "downgrade", "base")


@pytest.mark.db
def test_nessun_riferimento_perso_e_il_controllo_se_ne_accorge(caricato: str) -> None:
    assert ms.orfani(caricato) == []
    with psycopg.connect(caricato) as c:
        # quello che lo script ha scritto e quello che il database contiene
        righe = json.loads((ms.MANIFESTI / "piccola.json").read_text(encoding="utf-8"))["righe"]
        for tabella in ("visit", "chat_message", "operator_commitment"):
            assert c.execute(f"SELECT count(*) FROM {tabella}").fetchone() == (righe[tabella],)  # noqa: S608
        c.execute("SET session_replication_role = replica")
        tolta = c.execute("DELETE FROM visit_execution_event WHERE id = (SELECT last_event_id FROM visit_execution LIMIT 1) RETURNING *").fetchone()  # fmt: skip
        assert tolta is not None
        c.commit()
    try:
        assert ms.orfani(caricato) == [("visit_execution_event_fk", 1)]
    finally:
        with psycopg.connect(caricato) as c:
            c.execute("SET session_replication_role = replica")
            c.execute(f"INSERT INTO visit_execution_event VALUES ({', '.join(['%s'] * len(tolta))})", tolta)  # noqa: S608


@pytest.mark.db
def test_ogni_visita_confermata_e_fattibile_per_il_programma(caricato: str, app_dsn: str) -> None:
    """Il piano e un testimone noto (TST-005): lo giudica il controllo del programma, non il generatore."""

    async def valuta() -> tuple[int, dict[str, int]]:
        engine, quante, motivi = db.make_engine(app_dsn), 0, dict[str, int]()
        try:
            for a in range(PICCOLA.aziende):
                k = ms.Chiavi(ms.SEME, PICCOLA.nome, a)
                async with engine.begin() as conn:
                    await conn.execute(text("SELECT set_config('hcm.tenant_id', :t, true)"), {"t": k.t})
                    for s in range(PICCOLA.sedi):
                        sede = uuid.UUID(k("sede", s))
                        ids = (await conn.execute(text("SELECT id FROM visit WHERE site_id = :s"), {"s": sede})).scalars().all()  # fmt: skip
                        esito, _ = await rivalutazione.valuta_visite(conn, uuid.UUID(k.t), sede, ids)
                        quante += len(esito)
                        for v in esito.values():
                            for motivo in v.valutazione.motivi:
                                motivi[motivo] = motivi.get(motivo, 0) + 1
        finally:
            await engine.dispose()
        return quante, motivi

    quante, motivi = asyncio.run(valuta())
    assert motivi == {}
    assert quante == json.loads((ms.MANIFESTI / "piccola.json").read_text(encoding="utf-8"))["righe"]["visit"]


_ASSEGNATE = "SELECT 1 FROM visit_role_assignment WHERE tenant_id = :t AND visit_id = ANY(:ids)"
_IMPEGNI = "SELECT 1 FROM {} WHERE tenant_id = :t AND active AND route_block_id = ANY(:ids)"
_RIENTRI = "SELECT 1 FROM route_block WHERE tenant_id = :t AND site_id = :s AND planned_return <= :ora AND planned_return > CAST(:ora AS timestamptz) - interval '1 day'"


def _righe_guardate(nodo: dict[str, Any]) -> int:
    """Quante righe il database ha dovuto guardare in tutto il piano, comprese quelle scartate."""
    campi = (
        "Actual Rows",
        "Rows Removed by Filter",
        "Rows Removed by Join Filter",
        "Rows Removed by Index Recheck",
    )
    qui = sum(nodo.get(c, 0) for c in campi) * nodo["Actual Loops"]
    return int(qui) + sum(_righe_guardate(x) for x in nodo.get("Plans", ()))


@pytest.mark.db
def test_le_letture_di_ogni_giorno_non_scorrono_lo_storico(caricato: str, app_dsn: str) -> None:
    """DEC-215: ognuna di queste rileggeva tutto lo storico dell'azienda, e con un anno di dati diventava lenta. Si contano le righe
    guardate, non i secondi: il risultato non dipende dalla macchina. Ruolo applicativo, con la RLS accesa."""
    k = ms.Chiavi(ms.SEME, PICCOLA.nome, 0)
    ora = datetime.combine(ms.BASE, time(10), UTC)
    t, s, ufficio = (
        uuid.UUID(k(*x)) if x != ("t",) else uuid.UUID(k.t) for x in (("t",), ("sede", 0), ("ufficio", 0, 0))
    )
    chi = {"t": t, "a": ufficio, "s": s, "ora": ora, "canale": True, "individuale": True}

    async def conta() -> dict[str, int]:
        engine, esito = db.make_engine(app_dsn), dict[str, int]()
        try:
            async with engine.begin() as conn:
                await conn.execute(text("SELECT set_config('hcm.tenant_id', :t, true)"), {"t": str(t)})
                await conn.execute(text("SET LOCAL plan_cache_mode = force_generic_plan"))
                giri = list((await conn.execute(text("SELECT id FROM route_block WHERE site_id = :s ORDER BY planned_departure DESC LIMIT 5"), {"s": s})).scalars())  # fmt: skip
                visite = list((await conn.execute(text("SELECT id FROM visit WHERE site_id = :s LIMIT 5"), {"s": s})).scalars())  # fmt: skip
                # ha gia letto tutto: conta quanto costa sapere che non c'e niente di nuovo
                await conn.execute(text("UPDATE conversation_read_cursor r SET last_seen_sequence = c.last_sequence FROM conversation c WHERE c.id = r.conversation_id"))  # fmt: skip
                letture: dict[str, tuple[str, dict[str, Any]]] = {
                    "conversazioni": (messaggi._UFFICIO.text, {**chi, "da": ora - timedelta(days=30), "anteprima": 80, "lim": 200, "solo": None}),
                    "chi e in turno": (messaggi._OPERATORI.text, chi),
                    "turno di una persona": (turno_adesso._TRATTI.text, {"t": t, "op": uuid.UUID(k("operatore", 0, 0)), "da": ora - timedelta(days=2), "ora": ora}),
                    "tappe dell'agenda": (agenda._TAPPE.text, {"t": t, "ids": giri}),
                    "tappe dei mezzi": (simulatore_mezzi._TAPPE.text, {"t": t, "ids": giri}),
                    "assegnazioni di una visita": (_ASSEGNATE, {"t": t, "ids": visite}),
                    "impegni delle persone": (_IMPEGNI.format("operator_commitment"), {"t": t, "ids": giri}),
                    "impegni dei mezzi": (_IMPEGNI.format("vehicle_commitment"), {"t": t, "ids": giri}),
                    "rientri di un giorno": (_RIENTRI, {"t": t, "s": s, "ora": ora}),
                }  # fmt: skip
                for nome, (sql, valori) in letture.items():
                    q = text("EXPLAIN (ANALYZE, TIMING OFF, FORMAT JSON) " + sql)
                    if "ids" in valori:
                        q = q.bindparams(bindparam("ids", type_=ARRAY(Uuid())))
                    [piano] = (await conn.execute(q, valori)).scalar_one()
                    esito[nome] = _righe_guardate(piano["Plan"])
        finally:
            await engine.dispose()
        return esito

    # nel commento: quante ne guardava prima
    massimi = {
        "conversazioni": 1_000,  # 5.470
        "chi e in turno": 800,  # 2.002
        "turno di una persona": 150,  # 1.982
        "tappe dell'agenda": 8_000,  # 55.245
        "tappe dei mezzi": 1_000,  # 52.761
        "assegnazioni di una visita": 50,  # 1.744
        "impegni delle persone": 50,  # 1.036
        "impegni dei mezzi": 50,  # 973
        "rientri di un giorno": 50,  # 480
    }
    guardate = asyncio.run(conta())
    assert {k: v for k, v in guardate.items() if not 0 < v <= massimi[k]} == {}
