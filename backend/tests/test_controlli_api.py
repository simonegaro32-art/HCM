"""Controlli programmati della pianificazione (W-HUB-034; CA-HUB-034-01; TV-HUB-034; DEC-139; DoR M07 §9). Regola pura, job eseguito
col percorso del worker (l'hub e «chiuso»: nessuna sessione aperta), API con RLS FORCE. Dati SINTETICI."""

# ruff: noqa: E501, F811 (righe lunghe nei test; fixture importate)
from __future__ import annotations

import importlib
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, time, timedelta
from types import SimpleNamespace
from typing import Any, get_args

import psycopg
import pytest

from hcm_backend import controlli, jobs, riesame_job
from tests.account_ambiente import Azienda
from tests.parametri_ambiente import Amb, O
from tests.pian_ambiente import GIORNO, conta, richiesta_pianificabile
from tests.test_conflitti_api import aperti, impronta, leggi
from tests.test_giri_api import alle, istante, tre
from tests.test_riesame_api import dsn, pubblicati  # noqa: F401
from tests.test_scenari_api import applica, assente, rileggi
from tests.test_urgenze_api import adesso
from tests.variazioni_ambiente import amb, az  # noqa: F401

VIGILIA_16 = datetime(2030, 6, 2, 14, 0, tzinfo=UTC)  # le 16:00 a Roma del giorno prima
ORARI: dict[controlli.Programmato, time] = {"giorno_prima": time(16), "pre_avvio": time(7)}


def test_dovuti_nell_ora_della_sede() -> None:
    def d(iso: str, fuso: str = "Europe/Rome") -> list[tuple[str, date]]:
        return list(controlli.dovuti(datetime.fromisoformat(iso), fuso, ORARI))

    oggi, domani = date(2030, 6, 2), date(2030, 6, 3)
    assert d("2030-06-02T04:59:00Z") == [("giorno_prima", oggi)]  # quello di ieri, se ieri non si e fatto
    assert d("2030-06-02T05:00:00Z") == [("pre_avvio", oggi)]
    assert d("2030-06-02T13:59:59Z") == [("pre_avvio", oggi)]
    assert d("2030-06-02T14:00:00Z") == [("pre_avvio", oggi), ("giorno_prima", domani)]
    assert d("2030-06-02T14:00:00Z", "America/New_York") == [("pre_avvio", oggi)]
    assert d("2030-01-02T15:00:00Z")[-1] == ("giorno_prima", date(2030, 1, 3))  # ora solare


def test_elenchi_e_chiave() -> None:
    m = importlib.import_module("hcm_backend.migrations.versions.0058_assenze_scenari")
    assert get_args(controlli.TipoControllo) == controlli.TIPI == m.TIPI_CONTROLLO
    import uuid

    s = uuid.uuid4()
    k = controlli.chiave(s, date(2030, 6, 3), "pre_avvio")
    assert controlli.leggi_chiave(k) == (s, date(2030, 6, 3), "pre_avvio")
    for storta in ("riesame:" + k.split(":", 1)[1], k.replace("pre_avvio", "manuale")):
        with pytest.raises(ValueError):
            controlli.leggi_chiave(storta)


def controlla(amb: Amb, m: SimpleNamespace, giorno: str = GIORNO, h: dict[str, str] | None = None) -> Any:
    return amb.client.post(amb.s(m.az, m.sede, "planning", "checks"), headers=h or m.h, json={"service_date": giorno})  # fmt: skip


def elenco(amb: Amb, m: SimpleNamespace, **filtri: Any) -> list[dict[str, Any]]:
    r = amb.client.get(amb.s(m.az, m.sede, "planning", "checks"), headers=m.h, params=filtri)
    assert r.status_code == 200, r.text
    return list(r.json()["items"])


def programma(amb: Amb, m: SimpleNamespace, ora: datetime, monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, dict[str, Any]]]:  # fmt: skip
    """Il tick e poi il worker, a quell'ora: restituisce stato ed esito dei controlli eseguiti adesso."""
    monkeypatch.setattr(riesame_job, "_ora", lambda: ora)
    monkeypatch.setattr(controlli, "_ora", lambda: ora)
    riesame_job.programma_azienda(dsn(amb), m.az.id, ora)
    jobs.configura_worker(dsn(amb))
    esiti = []
    for (j,) in amb.righe(m.az, "SELECT id FROM tec_job WHERE tipo = 'pianificazione.controllo' AND stato = 'in_coda' ORDER BY chiave_dedup"):  # fmt: skip
        stato = jobs._esegui(str(m.az.id), str(j))
        [(esito,)] = amb.righe(m.az, "SELECT esito FROM tec_job WHERE id = %s", j)
        esiti.append((stato, esito or {}))
    return esiti


@pytest.mark.db
def test_ca_hub_034_a_hub_chiuso_segnala_propone_e_non_tocca_le_confermate(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    m, visite = tre(amb, az, veicoli=2, operatori=2)
    richiesta_pianificabile(amb, m)  # una visita ancora da pianificare
    assert assente(amb, m, visite[0].ops[0]).status_code == 201
    prima = impronta(amb, az)
    assert programma(amb, m, VIGILIA_16 - timedelta(minutes=1), monkeypatch) == [
        ("completato", {"superato": 0, "visite": 0, "da_sistemare": 0, "pendenti": 0})  # pre avvio di oggi
    ]
    [(stato, esito)] = programma(amb, m, VIGILIA_16, monkeypatch)
    assert (stato, esito) == ("completato", {"superato": 0, "visite": 3, "da_sistemare": 3, "pendenti": 1})
    assert impronta(amb, az) == prima
    # la stessa sera non si rifa
    assert programma(amb, m, VIGILIA_16 + timedelta(minutes=30), monkeypatch) == []
    # la mattina si trova tutto pronto: l'esito, gli avvisi e gli scenari ancora confermabili
    adesso(amb, m, istante(alle("06:30")))
    [c] = elenco(amb, m, service_date=GIORNO)
    assert (c["kind"], c["visits_checked"], c["visits_to_fix"], c["pending_occurrences"]) == ("giorno_prima", 3, 3, 1)  # fmt: skip
    assert len(aperti(amb, m)) >= 3
    ric = rileggi(amb, m, {"id": c["scenario_search_id"]})
    assert ric["source"] == "controllo" and ric["scenarios"][0]["state"] == "disponibile"
    r = applica(amb, m, ric["scenarios"][0])
    assert r.status_code == 200, r.text
    # il controllo del mattino, con tutto sistemato: niente da proporre
    [(stato, esito)] = programma(amb, m, istante(alle("07:00")).astimezone(UTC), monkeypatch)
    assert (stato, esito["visite"], esito["da_sistemare"]) == ("completato", 3, 0)
    assert {leggi(amb, m, v)["feasibility_state"] for v in visite} == {"fattibile"}
    assert elenco(amb, m, service_date=GIORNO)[0]["scenario_search_id"] is None


@pytest.mark.db
def test_due_worker_un_controllo_solo(amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch) -> None:
    m, _ = tre(amb, az)
    monkeypatch.setattr(riesame_job, "_ora", lambda: VIGILIA_16)
    monkeypatch.setattr(controlli, "_ora", lambda: VIGILIA_16)
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(lambda _: riesame_job.programma_azienda(dsn(amb), m.az.id, VIGILIA_16), range(2)))
    righe = amb.righe(az, "SELECT id FROM tec_job WHERE tipo = 'pianificazione.controllo'")
    assert len(righe) == 2  # oggi e domani, uno per tipo
    jobs.configura_worker(dsn(amb))
    for (j,) in righe:
        jobs._esegui(str(m.az.id), str(j))
        jobs._esegui(str(m.az.id), str(j))  # riconsegna del broker
    assert conta(amb, az, "planning_check") == [2]


@pytest.mark.db
def test_un_controllo_perso_si_recupera_finche_il_giorno_non_e_finito(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    m, _ = tre(amb, az)
    vero = controlli._esegui

    async def guasto(*_: Any) -> dict[str, Any]:
        raise RuntimeError("database fermo")

    monkeypatch.setattr(controlli, "_esegui", guasto)
    programma(amb, m, VIGILIA_16, monkeypatch)
    with psycopg.connect(amb.owner) as con:
        con.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        con.execute("UPDATE tec_job SET stato = 'fallito', tentativi = max_tentativi WHERE tipo = 'pianificazione.controllo'")  # fmt: skip
    assert conta(amb, az, "planning_check") == [0]
    monkeypatch.setattr(controlli, "_esegui", vero)
    # il tick dopo lo rilancia da capo, una volta sola
    esiti = programma(amb, m, VIGILIA_16 + timedelta(minutes=10), monkeypatch)
    assert [s for s, _ in esiti] == ["completato"] * 2
    assert conta(amb, az, "planning_check") == [2]
    assert programma(amb, m, VIGILIA_16 + timedelta(minutes=11), monkeypatch) == []


@pytest.mark.db
def test_a_mano_con_deduplica_permessi_e_sede(amb: Amb, az: Azienda) -> None:
    m, visite = tre(amb, az, veicoli=2, operatori=2)
    adesso(amb, m, VIGILIA_16)
    r = controlla(amb, m)
    assert r.status_code == 200, r.text
    primo = r.json()
    assert (primo["kind"], primo["repeated"], primo["visits_checked"], primo["visits_to_fix"]) == ("manuale", False, 3, 0)  # fmt: skip
    corse = conta(amb, az, "optimization_run", "planning_check")
    due = controlla(amb, m).json()
    assert due["repeated"] is True and due["id"] == primo["id"]
    assert conta(amb, az, "optimization_run", "planning_check") == corse
    # cambia qualcosa: si rifa
    assert assente(amb, m, visite[0].ops[0]).status_code == 201
    tre_ = controlla(amb, m).json()
    assert (tre_["repeated"], tre_["visits_to_fix"]) == (False, 3) and tre_["scenario_search_id"]
    assert controlla(amb, m).json()["id"] == tre_["id"]
    # scaduti gli scenari si rifa
    adesso(amb, m, amb.banco.orologio.ora + timedelta(minutes=20))
    assert controlla(amb, m).json()["repeated"] is False
    for giorno in ("2030-06-01", "2030-09-01"):
        r = controlla(amb, m, giorno)
        assert r.status_code == 422 and r.json()["field_errors"][0]["code"] == "giorno_non_valido", r.text
    _, ho = amb.utente(az, O, [m.sede])
    assert controlla(amb, m, h=ho).status_code == 403
    _, h2 = amb.utente(az, "direzione", [az.s2])
    amb.sede(h2, az.s2)
    assert elenco(amb, SimpleNamespace(az=az, sede=az.s2, h=h2)) == []
