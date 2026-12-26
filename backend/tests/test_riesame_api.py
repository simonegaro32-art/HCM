"""Riesame periodico, alternative e scadenze (W-LIF-003, W-LIF-004, W-LIF-005; CA-LIF-003-01, CA-LIF-004-01,
CA-LIF-005-01; TV-LIF-003/004/005, SC-03-28, INT-16, L12; DEC-101, DEC-102, DEC-104; DoR M06 §8.6). PostgreSQL reale, ruolo
applicativo, RLS FORCE; il job si esegue in processo (le prove col broker sono in fondo). Dati SINTETICI."""

# ruff: noqa: E501, S608 (righe lunghe nei test; nomi di tabella fissi)
from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import psycopg
import pytest
from kombu.exceptions import OperationalError as BrokerGiu

from hcm_backend import contesto, controlli, jobs, riesame, riesame_job, rivalutazione, slot, worker
from tests.account_ambiente import Azienda, azienda_nuova
from tests.parametri_ambiente import A, Amb, O
from tests.pazienti_ambiente import SENTINELLE
from tests.pian_ambiente import GIORNO, cerca, conferma, mondo, richiesta_pianificabile, sede_con_turni, turno
from tests.richieste_ambiente import riga
from tests.test_conflitti_api import amb, aperti, az, blocca_mezzo, impronta, leggi, preparazione, visita

__all__ = ["amb", "az"]
pytestmark = pytest.mark.db
VIGILIA = datetime(2030, 6, 1, 8, tzinfo=UTC)  # due giorni prima della visita di prova


@pytest.fixture(autouse=True)
def pubblicati(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[tuple[uuid.UUID, uuid.UUID]]]:
    """Il trasporto e sostituito: qui conta cio che si scrive nel database, una pubblicazione per job nuovo."""
    elenco: list[tuple[uuid.UUID, uuid.UUID]] = []
    monkeypatch.setattr(jobs, "pubblica", lambda t, j, *_: elenco.append((t, j)))
    yield elenco


def dsn(amb: Amb) -> str:
    return amb.banco.app


def entra(amb: Amb, m: SimpleNamespace, ora: datetime) -> None:
    """Sposta l'orologio del server e rientra (le sessioni di prima sono scadute)."""
    amb.banco.orologio.ora = ora
    _, m.h = amb.utente(m.az, "direzione", [m.az.s1, m.az.s2])
    amb.sede(m.h, m.sede)


def situazione(amb: Amb, tenant: uuid.UUID, sede: uuid.UUID) -> riesame_job.DaAccodare:
    async def leggi_() -> riesame_job.DaAccodare:
        engine = riesame_job.motore(dsn(amb))
        try:
            async with contesto.transazione_async(engine, tenant) as conn:
                return await riesame_job.situazione(conn, tenant, sede)
        finally:
            await engine.dispose()

    return asyncio.run(leggi_())


def riesamina(
    amb: Amb, m: SimpleNamespace, ora: datetime, monkeypatch: pytest.MonkeyPatch
) -> tuple[str, dict[str, Any]]:
    """Accoda ed esegue un riesame della sede col percorso del worker (presa, handler, esito)."""
    monkeypatch.setattr(riesame_job, "_ora", lambda: ora)
    jobs.configura_worker(dsn(amb))
    j = riesame_job.accoda(dsn(amb), m.az.id, situazione(amb, m.az.id, m.sede), ora)
    stato = jobs._esegui(str(m.az.id), str(j.job_id))
    [(esito,)] = amb.righe(m.az, "SELECT esito FROM tec_job WHERE id = %s", j.job_id)
    return stato, esito or {}


def occorrenze(amb: Amb, m: SimpleNamespace, richiesta: str) -> list[dict[str, Any]]:
    r = amb.client.get(amb.s(m.az, m.sede, "requests", richiesta, "occurrences"), headers=m.h)
    assert r.status_code == 200, r.text
    return list(r.json()["items"])


def proposte(amb: Amb, m: SimpleNamespace, occ: str) -> list[dict[str, Any]]:
    r = amb.client.get(
        amb.s(m.az, m.sede, "planning", "proposals"), headers=m.h, params={"occurrence_id": occ}
    )
    assert r.status_code == 200, r.text
    return list(r.json()["items"])


def riprova(amb: Amb, m: SimpleNamespace, richiesta: str, h: dict[str, str] | None = None) -> Any:
    return amb.client.post(amb.s(m.az, m.sede, "requests", richiesta, "retry-planning"), headers=h or m.h)


# --- LIF-003 / LIF-004 ---------------------------------------------------------------------------------------------------


def test_lif_004_pendente_non_pianificabile_poi_proposta_mai_visita(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = mondo(amb, az, operatori=0)
    sede_con_turni(amb, m)
    rid, [occ] = richiesta_pianificabile(amb, m)
    entra(amb, m, VIGILIA)
    stato, esito = riesamina(amb, m, VIGILIA, monkeypatch)
    assert (stato, esito["esaminate"], esito["proposte"]) == ("completato", 1, 0)
    [o] = occorrenze(amb, m, rid)
    assert o["planning_state"] == "non_pianificabile" and o["pending_reasons"], (
        o
    )  # la motivazione resta visibile
    assert o["deadline_state"] == "nei_termini" and o["last_reviewed_at"]
    assert proposte(amb, m, occ["id"]) == []
    # arriva una risorsa: al ciclo successivo la pendente torna proponibile
    from tests.operatori_ambiente import inserisci_operatore
    from tests.pian_ambiente import qualifica

    op = inserisci_operatore(amb.owner, az.id, m.sede, "OPNUOVO")
    qualifica(amb.owner, az, op, m.q, m.d)
    turno(amb.owner, az, m.sede, op, m.d)
    ora = VIGILIA + timedelta(minutes=30)
    entra(amb, m, ora)
    stato, esito = riesamina(amb, m, ora, monkeypatch)
    assert stato == "completato" and 1 <= esito["proposte"] <= riesame.PROPOSTE_PER_OCCORRENZA
    [o] = occorrenze(amb, m, rid)
    assert (o["planning_state"], o["pending_reasons"]) == ("da_pianificare", [])
    elenco = proposte(amb, m, occ["id"])
    assert len(elenco) == esito["proposte"] and {p["state"] for p in elenco} == {"disponibile"}
    fine = riesame.fine_finestra(riesame.finestra(ora, 30), 30)
    assert {datetime.fromisoformat(p["expires_at"]) for p in elenco} == {fine}
    assert amb.righe(az, "SELECT count(*) FROM visit") == [(0,)]  # solo l'Amministrativo conferma
    assert amb.righe(az, "SELECT count(*) FROM operator_commitment") == [(0,)]
    # la proposta del riesame si conferma come le altre
    p = amb.client.get(amb.s(az, m.sede, "planning", "proposals", elenco[0]["id"]), headers=m.h).json()
    c = conferma(amb, m, p)
    assert c.status_code == 200, c.text
    d = amb.client.get(amb.s(az, m.sede, "requests", rid), headers=m.h)
    assert d.status_code == 200 and d.json()["state"] == "pianificata", d.text
    [o] = occorrenze(amb, m, rid)
    assert (o["planning_state"], o["deadline_at"], o["deadline_state"]) == ("confermata", None, None)
    v = o["visit"]
    assert v["visit_id"] == c.json()["visits"][0]["visit_id"]
    assert (v["feasibility_state"], v["reason_codes"]) == ("fattibile", [])
    assert datetime.fromisoformat(v["agreed_start"]) == datetime.fromisoformat(
        p["changes"][0]["proposed_start"]
    )
    # senza calendario (PER-028) la visita non si vede, la richiesta si
    a, ha = amb.utente(az, A, [m.sede])
    amb.nega(az, a, m.d, "operativo.calendario.consultare", m.sede)
    amb.sede(ha, m.sede)
    r = amb.client.get(amb.s(az, m.sede, "requests", rid, "occurrences"), headers=ha)
    assert r.status_code == 200 and r.json()["items"][0]["visit"] is None, r.text


def test_non_pianificabile_si_puo_ancora_cercare_e_confermare(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = mondo(amb, az, operatori=1)
    v = m.ops[0]
    rid, [occ] = richiesta_pianificabile(amb, m)
    entra(amb, m, VIGILIA)
    with psycopg.connect(amb.owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute(
            "UPDATE operator SET status = 'non_attivo', status_reason_code = 'altro' WHERE id = %s", (v,)
        )
    assert riesamina(amb, m, VIGILIA, monkeypatch)[0] == "completato"
    assert occorrenze(amb, m, rid)[0]["planning_state"] == "non_pianificabile"
    with psycopg.connect(amb.owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute("UPDATE operator SET status = 'attivo', status_reason_code = NULL WHERE id = %s", (v,))
    r = cerca(amb, m, occurrence_id=occ["id"])
    assert r.status_code == 200 and r.json()["proposals"], r.text
    assert cerca(amb, m, request_id=rid).status_code == 200
    ok = conferma(amb, m, r.json()["proposals"][0])
    assert ok.status_code == 200, ok.text
    assert occorrenze(amb, m, rid)[0]["planning_state"] == "confermata"


def test_sc_03_28_un_timeout_non_e_mai_non_pianificabile(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = mondo(amb, az)
    rid, _ = richiesta_pianificabile(amb, m)
    entra(amb, m, VIGILIA)
    monkeypatch.setattr(
        slot, "cerca", lambda *_, **__: slot.Esito("TIME_LIMIT_NO_SOLUTION", (), {"fuori_turno": 3}, 3)
    )
    assert riesamina(amb, m, VIGILIA, monkeypatch)[0] == "completato"
    [o] = occorrenze(amb, m, rid)
    assert (o["planning_state"], o["pending_reasons"]) == ("da_pianificare", ["fuori_turno"])


@pytest.fixture
def solo_riesami(monkeypatch: pytest.MonkeyPatch) -> None:
    """Il tick accoda anche i controlli programmati (`test_controlli_api.py`): qui si contano solo i riesami."""

    async def nessuno(*_: object) -> list[tuple[uuid.UUID, str]]:
        return []

    monkeypatch.setattr(controlli, "da_accodare", nessuno)


@pytest.mark.usefixtures("solo_riesami")
def test_lif_004_evento_tick_e_rotta_concorrenti_un_solo_job(
    amb: Amb, az: Azienda, pubblicati: list[tuple[uuid.UUID, uuid.UUID]]
) -> None:
    """Dieci ripetizioni: rotta e tick nello stesso istante, stessa finestra e stessa disponibilita."""
    m = mondo(amb, az)
    rid, _ = richiesta_pianificabile(amb, m)
    entra(amb, m, VIGILIA)
    for n in range(10):
        ora = VIGILIA + timedelta(minutes=30 * n + 1)
        entra(amb, m, ora)
        prima = len(pubblicati)
        with ThreadPoolExecutor(4) as pool:
            esiti = [
                pool.submit(riprova, amb, m, rid),
                pool.submit(riesame_job.programma_azienda, dsn(amb), az.id, ora),
                pool.submit(riesame_job.programma_azienda, dsn(amb), az.id, ora),
                pool.submit(riprova, amb, m, rid),
            ]
            r1, t1, t2, r2 = (e.result() for e in esiti)
        assert (r1.status_code, r2.status_code) == (202, 202), (r1.text, r2.text)
        assert r1.json()["job_id"] == r2.json()["job_id"] and r1.json()["state"] == "in_coda"
        assert r1.json()["new"] + r2.json()["new"] + t1 + t2 == 1
        assert len(pubblicati) == prima + 1
        # ripetuto senza cambi nella stessa finestra: nessun job
        assert riesame_job.programma_azienda(dsn(amb), az.id, ora) == 0
        assert riprova(amb, m, rid).json()["new"] is False
    assert amb.righe(az, "SELECT count(*) FROM tec_job") == [(10,)]


@pytest.mark.usefixtures("solo_riesami")
def test_una_variazione_nella_stessa_finestra_chiede_un_altro_riesame(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = mondo(amb, az, veicoli=2)
    richiesta_pianificabile(amb, m)
    entra(amb, m, VIGILIA)
    assert riesame_job.programma_azienda(dsn(amb), az.id, VIGILIA) == 1
    assert riesame_job.programma_azienda(dsn(amb), az.id, VIGILIA) == 0
    assert blocca_mezzo(amb, m, str(m.veicolo)).status_code == 201
    assert riesame_job.programma_azienda(dsn(amb), az.id, VIGILIA) == 1
    assert amb.righe(az, "SELECT revision, reviewed_revision FROM planning_review_request") == [(1, 0)]
    assert riesamina(amb, m, VIGILIA, monkeypatch)[0] == "completato"
    assert amb.righe(az, "SELECT revision, reviewed_revision FROM planning_review_request") == [(1, 1)]


def test_urgenti_prima_e_chi_resta_fuori_passa_davanti_al_ciclo_dopo(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = mondo(amb, az)
    normali = [richiesta_pianificabile(amb, m)[1][0]["id"] for _ in range(2)]
    urgente = richiesta_pianificabile(amb, m, priority="urgente")[1][0]["id"]
    entra(amb, m, VIGILIA)
    vero = riesame.da_esaminare
    monkeypatch.setattr(riesame, "da_esaminare", lambda p: vero(p, 2))

    def esaminate(ora: datetime) -> list[str]:
        prima = amb.righe(az, "SELECT count(*) FROM occurrence_review_outcome")[0][0]
        assert riesamina(amb, m, ora, monkeypatch)[0] == "completato"
        righe = amb.righe(az, "SELECT occurrence_id FROM occurrence_review_outcome ORDER BY created_at")
        return [str(r[0]) for r in righe[prima:]]

    primo = esaminate(VIGILIA)
    assert primo[0] == urgente and len(primo) == 2
    secondo = esaminate(VIGILIA + timedelta(minutes=30))
    assert secondo[0] == urgente and {primo[1], secondo[1]} == set(normali)


def test_riprova_permessi_isolamento_e_stati(amb: Amb, az: Azienda) -> None:
    altra = azienda_nuova(amb.owner)
    m, m2, mb = mondo(amb, az), mondo(amb, az, sede=az.s2), mondo(amb, altra)
    rid, occ = richiesta_pianificabile(amb, m)
    for chi in (m2, mb):
        r = riprova(amb, chi, rid)
        assert r.status_code == 404 and r.json()["code"] == "risorsa_non_disponibile", r.text
    _, ho = amb.utente(az, O, [m.sede])
    assert riprova(amb, m, rid, ho).status_code == 403
    assert riprova(amb, m, str(uuid.uuid4()), ho).status_code == 403
    assert amb.righe(az, "SELECT count(*) FROM tec_job") == [(0,)]
    p = cerca(amb, m, occurrence_id=occ[0]["id"]).json()["proposals"][0]
    assert conferma(amb, m, p).status_code == 200
    r = riprova(amb, m, rid)
    assert r.status_code == 409 and r.json()["code"] == "occorrenza_non_pianificabile", r.text


def test_broker_irraggiungibile_il_job_resta_salvato(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = mondo(amb, az)
    rid, _ = richiesta_pianificabile(amb, m)

    def giu(*_: Any) -> None:
        raise BrokerGiu("amqp://utente:SEGRETO@broker")

    monkeypatch.setattr(jobs, "pubblica", giu)
    r = riprova(amb, m, rid)
    assert r.status_code == 202 and r.json()["new"] is True and "SEGRETO" not in r.text, r.text
    assert amb.righe(az, "SELECT stato FROM tec_job") == [("in_coda",)]


# --- LIF-005: scadenze -----------------------------------------------------------------------------------------------------


def test_lif_005_scadenza_prima_al_confine_dopo_e_conferma(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = mondo(amb, az, veicoli=1)
    rid, [occ] = richiesta_pianificabile(amb, m)
    scade = datetime.fromisoformat(occurrence_end(amb, m, rid))
    rischio = scade - timedelta(hours=24)
    entra(amb, m, rischio - timedelta(seconds=1))
    riesamina(amb, m, rischio - timedelta(seconds=1), monkeypatch)
    assert aperti(amb, m) == [] and occorrenze(amb, m, rid)[0]["deadline_state"] == "nei_termini"
    entra(amb, m, rischio)
    riesame_forzato(amb, m, rischio)
    [c] = aperti(amb, m)
    assert (c["cause_code"], c["occurrence_id"], c["visit_id"]) == ("scadenza_a_rischio", occ["id"], None)
    riesame_forzato(amb, m, rischio + timedelta(minutes=30))  # nessun contatore che cresce a ogni ciclo
    assert [(x["id"], x["occurrences"]) for x in aperti(amb, m)] == [(c["id"], 1)]
    v = amb.client.post(
        amb.s(az, m.sede, "planning", "conflicts", c["id"], "verify"),
        headers={**m.h, "If-Match": f'"{c["version"]}"'},
    )
    assert v.status_code == 409  # una scadenza non si nasconde con la verifica
    assert amb.righe(az, "SELECT count(*) FROM visit") == [(0,)]
    # confermata in tempo: il conflitto si chiude con la conferma
    p = cerca(amb, m, occurrence_id=occ["id"]).json()["proposals"][0]
    assert conferma(amb, m, p).status_code == 200
    assert aperti(amb, m) == []
    [chiuso] = aperti(amb, m, state="risolto")
    assert chiuso["resolution_code"] == "conferma"


def test_lif_005_scaduta_segnalata_senza_modifiche(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = mondo(amb, az)
    rid, _ = richiesta_pianificabile(amb, m)
    scade = datetime.fromisoformat(occurrence_end(amb, m, rid))
    entra(amb, m, scade - timedelta(hours=1))
    riesamina(amb, m, scade - timedelta(hours=1), monkeypatch)
    prima = occorrenze(amb, m, rid)[0]["planning_state"]
    entra(amb, m, scade)
    riesame_forzato(amb, m, scade)
    [c] = aperti(amb, m)
    assert c["cause_code"] == "scadenza_superata"
    assert [x["cause_code"] for x in aperti(amb, m, state="risolto")] == ["scadenza_a_rischio"]
    [o] = occorrenze(amb, m, rid)
    assert (o["deadline_state"], o["planning_state"]) == ("scaduta", prima)
    assert amb.righe(az, "SELECT count(*) FROM visit") == [(0,)]


def occurrence_end(amb: Amb, m: SimpleNamespace, rid: str) -> str:
    [o] = occorrenze(amb, m, rid)
    assert o["deadline_at"] == o["window_end"]
    return str(o["deadline_at"])


def riesame_forzato(amb: Amb, m: SimpleNamespace, ora: datetime) -> riesame_job.Conteggi:
    """Il corpo del riesame con un job proprio, qualunque sia la finestra."""
    j = riesame_job.accoda(dsn(amb), m.az.id, situazione(amb, m.az.id, m.sede), ora)
    if not j.nuovo:
        with psycopg.connect(amb.owner) as c:
            c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(m.az.id),))
            c.execute("UPDATE tec_job SET stato = 'in_coda' WHERE id = %s", (j.job_id,))

    async def esegui() -> riesame_job.Conteggi:
        engine = riesame_job.motore(dsn(amb))
        try:
            return await riesame_job.Riesame(engine, m.az.id, m.sede, j.job_id, lambda: ora).esegui()
        finally:
            await engine.dispose()

    return asyncio.run(esegui())


# --- Visite confermate, isolamento, guasti ----------------------------------------------------------------------------------


def test_riesame_aggiorna_la_fattibilita_e_non_tocca_la_visita(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = mondo(amb, az)
    v = visita(amb, m)
    preparazione(amb, m, 25, 0)  # nessun evento rivaluta: ci pensa il riesame
    prima = impronta(amb, az)
    assert leggi(amb, m, v)["feasibility_state"] == "fattibile"
    entra(amb, m, VIGILIA)
    stato, esito = riesamina(amb, m, VIGILIA, monkeypatch)
    assert (stato, esito["visite"], esito["non_fattibili"]) == ("completato", 1, 1)
    d = leggi(amb, m, v)
    assert (d["feasibility_state"], d["feasibility_reasons"]) == ("da_verificare", ["blocco_incoerente"])
    [c] = aperti(amb, m)
    assert (c["source_kind"], c["occurrences"]) == ("riesame", 1)
    assert impronta(amb, az) == prima
    riesame_forzato(amb, m, VIGILIA + timedelta(minutes=30))
    assert [x["occurrences"] for x in aperti(amb, m)] == [1]  # gia noto: nessun incremento


def test_int_16_il_riesame_di_una_sede_non_tocca_le_altre(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch, maint_dsn: str
) -> None:
    altra = azienda_nuova(amb.owner)
    mondi = [mondo(amb, az), mondo(amb, az, sede=az.s2), mondo(amb, altra), mondo(amb, altra, sede=altra.s2)]
    rid = [richiesta_pianificabile(amb, x)[0] for x in mondi]
    # il tick vede tutte le aziende attive e accoda una volta per sede: un riesame e il controllo del mattino
    r = riesame_job.programma_tutti(dsn(amb), maint_dsn, VIGILIA)
    assert r.completo and {t: n for t, n in r.per_tenant.items() if n} == {az.id: 4, altra.id: 4}
    assert riesame_job.programma_tutti(dsn(amb), maint_dsn, VIGILIA).per_tenant[az.id] == 0
    m = mondi[0]
    riesame_forzato(amb, m, VIGILIA)
    entra(amb, m, VIGILIA)
    for x in mondi[1:]:
        entra(amb, x, VIGILIA)
    assert occorrenze(amb, m, rid[0])[0]["last_reviewed_at"] is not None
    for x, i in zip(mondi[1:], rid[1:], strict=True):
        assert occorrenze(amb, x, i)[0]["last_reviewed_at"] is None
        assert amb.righe(x.az, "SELECT count(*) FROM optimization_run WHERE site_id = %s", x.sede) == [(0,)]
    # un job di una sede con parametri alterati verso un'altra sede: il database rifiuta la corsa
    with psycopg.connect(amb.owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute(
            "UPDATE tec_job SET parametri = %s WHERE chiave_dedup LIKE %s",
            (json.dumps({"sede": str(az.s2)}), f"riesame:{az.s1}:%"),
        )
        [(job,)] = c.execute(
            "SELECT id FROM tec_job WHERE chiave_dedup LIKE %s", (f"riesame:{az.s1}:%",)
        ).fetchall()
    jobs.configura_worker(dsn(amb))
    monkeypatch.setattr(riesame_job, "_ora", lambda: VIGILIA)
    assert jobs._esegui(str(az.id), str(job)) == "fallito"  # job alterato: non si ritenta
    assert amb.righe(az, "SELECT count(*) FROM optimization_run WHERE site_id = %s", az.s2) == [(0,)]
    assert amb.righe(az, "SELECT count(*) FROM operational_conflict WHERE site_id = %s", az.s2) == [(0,)]


def test_guasto_di_una_occorrenza_non_ferma_le_altre_e_nulla_di_personale_negli_errori(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = mondo(amb, az)
    a, b = (richiesta_pianificabile(amb, m)[1][0]["id"] for _ in range(2))
    assert blocca_mezzo(amb, m, str(m.veicolo), "00:00", "01:00").status_code == 201
    vero = slot.cerca

    def rotta(occ: slot.Occorrenza, *resto: Any, **altro: Any) -> slot.Esito:
        if str(occ.id) == a:
            raise RuntimeError(f"guasto con {SENTINELLE[0]}")
        return vero(occ, *resto, **altro)

    monkeypatch.setattr(slot, "cerca", rotta)
    assert riesamina(amb, m, VIGILIA, monkeypatch)[0] == "in_coda"  # transitorio: si ritenta
    fatti = amb.righe(az, "SELECT occurrence_id FROM occurrence_review_outcome")
    assert [str(r[0]) for r in fatti] == [b]
    assert amb.righe(az, "SELECT reviewed_revision FROM planning_review_request") == [(0,)]
    testo = "".join(
        str(amb.righe(az, f"SELECT to_jsonb(x)::text FROM {t} x"))
        for t in ("tec_job", "tec_outbox", "optimization_run", "occurrence_review_outcome")
    )
    assert not [s for s in SENTINELLE if s in testo]


def test_la_rivalutazione_che_fallisce_lascia_andare_avanti_le_pendenti(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = mondo(amb, az)
    visita(amb, m)
    richiesta_pianificabile(amb, m)

    async def rotta(*_: Any, **__: Any) -> Any:
        raise RuntimeError("guasto")

    monkeypatch.setattr(rivalutazione, "valuta_visite", rotta)
    assert riesamina(amb, m, VIGILIA, monkeypatch)[0] == "in_coda"
    assert amb.righe(az, "SELECT count(*) FROM occurrence_review_outcome") == [(1,)]


def test_tick_del_programmatore(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("HCM_MAINT_DATABASE_URL", raising=False)
    monkeypatch.setenv("HCM_DATABASE_URL", "postgresql://nessuno@localhost:1/x")
    with pytest.raises(RuntimeError, match="HCM_MAINT_DATABASE_URL"):
        worker.run("riesame")
    monkeypatch.setenv("HCM_MAINT_DATABASE_URL", "postgresql://nessuno:SEGRETO@localhost:1/x")
    esito = worker.run("riesame")  # database irraggiungibile: il ciclo non si ferma e il segreto non esce
    assert esito.startswith("riesame: errore") and "SEGRETO" not in esito


def test_il_giorno_di_prova_e_nell_orizzonte() -> None:
    da, a = riesame.orizzonte(VIGILIA)
    assert da < datetime.fromisoformat(f"{GIORNO}T08:00:00+02:00") < a


# --- Rilievi della revisione DEC-26 ------------------------------------------------------------------------------------------


def test_lif_003_due_slot_possibili_esattamente_due_proposte_anche_con_finestra_stretta(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    """La finestra 9:00-9:30 ammette due orari; viaggio e rientro cadono fuori e il turno li copre."""
    m = mondo(amb, az, operatori=1)
    stretta = riga(m.svc, window={"start": "09:00", "end": "09:30", "mode": "inizio"})
    rid, [occ] = richiesta_pianificabile(amb, m, stretta)
    attesi = len(cerca(amb, m, occurrence_id=occ["id"]).json()["proposals"])
    entra(amb, m, VIGILIA)
    _, esito = riesamina(amb, m, VIGILIA, monkeypatch)
    assert (attesi, esito["proposte"]) == (2, 2)
    assert occorrenze(amb, m, rid)[0]["planning_state"] == "da_pianificare"


def test_un_impegno_accanto_alla_finestra_si_vede(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = mondo(amb, az, operatori=1)
    stretta = riga(m.svc, window={"start": "09:00", "end": "09:15", "mode": "inizio"})
    rid, _ = richiesta_pianificabile(amb, m, stretta)
    assert blocca_mezzo(amb, m, str(m.veicolo), "08:00", "09:00").status_code == 201  # durante il viaggio
    entra(amb, m, VIGILIA)
    assert riesamina(amb, m, VIGILIA, monkeypatch)[1]["proposte"] == 0
    [o] = occorrenze(amb, m, rid)
    assert (o["planning_state"], o["pending_reasons"]) == ("non_pianificabile", ["veicolo_indisponibile"])


def test_nessun_orario_rimasto_nessun_esito_senza_motivo(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = mondo(amb, az)
    rid, _ = richiesta_pianificabile(
        amb, m, riga(m.svc, window={"start": "08:00", "end": "12:00", "mode": "servizio"})
    )
    tardi = datetime.fromisoformat(f"{GIORNO}T11:50:00+02:00")
    entra(amb, m, tardi)
    assert riesamina(amb, m, tardi, monkeypatch)[0] == "completato"
    [o] = occorrenze(amb, m, rid)
    assert (o["planning_state"], o["last_reviewed_at"]) == ("da_pianificare", None)
    assert [c["cause_code"] for c in aperti(amb, m)] == ["scadenza_a_rischio"]


def test_un_job_arretrato_si_chiude_senza_lavoro(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = mondo(amb, az)
    richiesta_pianificabile(amb, m)
    jobs.configura_worker(dsn(amb))
    arretrati = [
        riesame_job.accoda(
            dsn(amb), az.id, situazione(amb, az.id, m.sede), VIGILIA + timedelta(minutes=30 * n)
        )
        for n in range(3)
    ]
    monkeypatch.setattr(riesame_job, "_ora", lambda: VIGILIA + timedelta(minutes=61))
    assert {jobs._esegui(str(az.id), str(j.job_id)) for j in arretrati} == {"completato"}
    esiti = [r[0]["superato"] for r in amb.righe(az, "SELECT esito FROM tec_job ORDER BY creato_il")]
    assert esiti == [1, 1, 0]
    assert amb.righe(az, "SELECT count(*) FROM optimization_run") == [(1,)]


def test_revisione_gia_coperta_nella_stessa_finestra(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Due variazioni ravvicinate accodano due job: il primo legge gia lo stato di entrambe, il secondo si chiude."""
    m = mondo(amb, az, veicoli=2)
    richiesta_pianificabile(amb, m)
    ora = VIGILIA
    jobs.configura_worker(dsn(amb))
    monkeypatch.setattr(riesame_job, "_ora", lambda: ora)
    lavori = []
    for v, a in (("00:00", "01:00"), ("02:00", "03:00")):
        assert blocca_mezzo(amb, m, str(m.veicolo), v, a).status_code == 201
        lavori.append(riesame_job.accoda(dsn(amb), az.id, situazione(amb, az.id, m.sede), ora))
    for j in lavori:
        assert jobs._esegui(str(az.id), str(j.job_id)) == "completato"
    assert [r[0]["superato"] for r in amb.righe(az, "SELECT esito FROM tec_job ORDER BY creato_il")] == [0, 1]


def test_un_solo_riesame_alla_volta_per_sede(amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch) -> None:
    m = mondo(amb, az)
    richiesta_pianificabile(amb, m)
    with psycopg.connect(dsn(amb), autocommit=True) as altro:
        altro.execute("SELECT pg_advisory_lock(hashtextextended(%s, 0))", (f"riesame:{az.id}:{m.sede}",))
        assert riesamina(amb, m, VIGILIA, monkeypatch)[0] == "in_coda"  # si ritenta piu tardi
        assert amb.righe(az, "SELECT count(*) FROM optimization_run") == [(0,)]
    assert riesamina(amb, m, VIGILIA, monkeypatch)[0] == "completato"
    assert amb.righe(az, "SELECT count(*) FROM optimization_run") == [(1,)]


def test_presa_persa_il_primo_worker_non_sovrascrive_l_esito(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch, pubblicati: list[tuple[uuid.UUID, uuid.UUID]]
) -> None:
    m = mondo(amb, az)
    richiesta_pianificabile(amb, m)

    def lento(_: dict[str, Any]) -> dict[str, Any]:
        with psycopg.connect(amb.owner) as c:  # intanto la presa scade e un altro worker riprende il job
            c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
            c.execute("UPDATE tec_job SET tentativi = tentativi + 1")
        raise jobs.ErroreTransitorio("tardi")

    monkeypatch.setitem(jobs.HANDLERS, riesame_job.TIPO, lento)
    prima = len(pubblicati)
    assert riesamina(amb, m, VIGILIA, monkeypatch)[0] == "presa_persa"
    assert amb.righe(az, "SELECT stato, tentativi FROM tec_job") == [("in_esecuzione", 2)]
    assert len(pubblicati) == prima + 1  # solo l'accodamento


def test_al_piu_tre_proposte_disponibili_dopo_due_riesami(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = mondo(amb, az, veicoli=2)
    _, [occ] = richiesta_pianificabile(amb, m)
    entra(amb, m, VIGILIA)
    assert riesamina(amb, m, VIGILIA, monkeypatch)[1]["proposte"] == 3
    assert blocca_mezzo(amb, m, str(m.veicolo)).status_code == 201
    assert riesamina(amb, m, VIGILIA, monkeypatch)[1]["proposte"] == 3
    stati = sorted(p["state"] for p in proposte(amb, m, occ["id"]))
    assert stati == ["disponibile"] * 3 + ["superata"] * 3
    p = proposte(amb, m, occ["id"])[0]
    r = amb.client.get(amb.s(az, m.sede, "planning", "slot-searches", p["run_id"]), headers=m.h)
    assert r.status_code == 200 and r.json()["kind"] == "slot"


def test_riesame_e_conferma_concorrenti(amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch) -> None:
    m = mondo(amb, az)
    rid, [occ] = richiesta_pianificabile(amb, m)
    entra(amb, m, VIGILIA)
    p = cerca(amb, m, occurrence_id=occ["id"]).json()["proposals"][0]
    with ThreadPoolExecutor(2) as pool:
        f1 = pool.submit(conferma, amb, m, p)
        f2 = pool.submit(riesamina, amb, m, VIGILIA, monkeypatch)
        c, (stato, _) = f1.result(), f2.result()
    assert (c.status_code, stato) == (200, "completato"), c.text
    assert occorrenze(amb, m, rid)[0]["planning_state"] == "confermata"
    assert amb.righe(az, "SELECT count(*) FROM visit") == [(1,)]


def test_un_riesame_a_cavallo_di_due_finestre_non_copre_la_seconda(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Conta la finestra della chiave: la seconda si riesamina anche a disponibilita invariata, chiunque finisca dopo."""
    m = mondo(amb, az)
    richiesta_pianificabile(amb, m)
    jobs.configura_worker(dsn(amb))
    for istante in (VIGILIA, VIGILIA + timedelta(minutes=30)):
        monkeypatch.setattr(riesame_job, "_ora", lambda i=istante: i)
        j = riesame_job.accoda(dsn(amb), az.id, situazione(amb, az.id, m.sede), istante)
        assert jobs._esegui(str(az.id), str(j.job_id)) == "completato"
    assert [r[0]["superato"] for r in amb.righe(az, "SELECT esito FROM tec_job ORDER BY creato_il")] == [0, 0]
    assert amb.righe(az, "SELECT count(*) FROM optimization_run") == [(2,)]


def test_nuovo_tentativo_non_segna_come_vista_una_disponibilita_cambiata(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = mondo(amb, az, veicoli=2)
    richiesta_pianificabile(amb, m)
    richiesta_pianificabile(amb, m)
    entra(amb, m, VIGILIA)
    jobs.configura_worker(dsn(amb))
    monkeypatch.setattr(riesame_job, "_ora", lambda: VIGILIA)
    vero, viste = riesame_job.Riesame._esamina, []

    async def seconda_guasta(self: Any, p: Any, s: datetime) -> None:
        viste.append(p.ordine.occorrenza)
        if len(viste) == 2:
            raise RuntimeError("guasto")
        await vero(self, p, s)

    monkeypatch.setattr(riesame_job.Riesame, "_esamina", seconda_guasta)
    primo = riesame_job.accoda(dsn(amb), az.id, situazione(amb, az.id, m.sede), VIGILIA)
    assert jobs._esegui(str(az.id), str(primo.job_id)) == "in_coda"
    assert (
        blocca_mezzo(amb, m, str(m.veicolo)).status_code == 201
    )  # la disponibilita cambia fra i due tentativi
    assert jobs._esegui(str(az.id), str(primo.job_id)) == "completato"
    assert len(viste) == 3 and viste[2] == viste[1]  # la prima non si ripete
    [(rev, vista)] = amb.righe(az, "SELECT revision, reviewed_revision FROM planning_review_request")
    assert vista < rev
    secondo = riesame_job.accoda(dsn(amb), az.id, situazione(amb, az.id, m.sede), VIGILIA)
    assert secondo.nuovo and jobs._esegui(str(az.id), str(secondo.job_id)) == "completato"
    assert len(viste) == 5  # entrambe rilette con la disponibilita nuova
    assert amb.righe(az, "SELECT reviewed_revision FROM planning_review_request") == [(rev,)]
