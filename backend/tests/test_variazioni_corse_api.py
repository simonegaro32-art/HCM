"""Annullamenti, spostamenti e trasferimenti mentre un'altra operazione lavora (revisione DEC-26 dell'ondata 6 di M06):
ricerca, anteprima, riesame e checklist rileggono lo stato di adesso; la sede che ha ceduto la richiesta non vede piu
l'indirizzo. Ruolo applicativo reale, RLS FORCE. Dati SINTETICI."""

# ruff: noqa: E501, F811 (righe lunghe nei test; fixture importate)
from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import psycopg
import pytest

from hcm_backend import checklist, jobs, modifiche, pianificazione, scadenze
from tests.account_ambiente import Azienda
from tests.parametri_ambiente import Amb
from tests.pian_ambiente import cerca, conta, mondo, richiesta_pianificabile, sede_con_turni
from tests.test_checklist_api import mia
from tests.test_checklist_visite_api import scena  # noqa: F401
from tests.test_conflitti_api import aperti, leggi
from tests.test_riesame_api import VIGILIA, entra, riesamina
from tests.test_trasferimento_richieste_api import destinazione, prendi, trasferisci
from tests.variazioni_ambiente import (
    POMERIGGIO,
    amb,  # noqa: F401
    annulla_occ,
    annulla_visita,
    anteprima,
    applica,
    az,  # noqa: F401
    conferma_occ,
    dettaglio,
    occorrenze,
    serie,
)

pytestmark = pytest.mark.db


@pytest.fixture(autouse=True)
def _nessun_broker(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(jobs, "pubblica", lambda *a: None)


def test_ricerca_e_anteprima_a_mano_durante_un_trasferimento_404_e_nulla_salvato(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = mondo(amb, az)
    b = destinazione(amb, m)
    rid, occ = richiesta_pianificabile(amb, m)
    altra, occ2 = richiesta_pianificabile(amb, m)
    p = cerca(amb, m, occurrence_id=occ2[0]["id"]).json()["proposals"][0]["changes"][0]
    vero = pianificazione._calcola

    def lento(*a: Any, **k: Any) -> Any:
        r = vero(*a, **k)
        assert trasferisci(amb, m, rid, b.sede).status_code == 200
        return r

    foto = conta(amb, az, "optimization_run", "planning_proposal")
    with monkeypatch.context() as mp:
        mp.setattr(pianificazione, "_calcola", lento)
        r = cerca(amb, m, occurrence_id=occ[0]["id"])
    assert r.status_code == 404, r.text
    salva = modifiche.ServizioModifiche._salva

    async def salva_lenta(self: Any, *a: Any) -> Any:
        assert (await asyncio.to_thread(trasferisci, amb, m, altra, b.sede)).status_code == 200
        return await salva(self, *a)

    with monkeypatch.context() as mp:
        mp.setattr(modifiche.ServizioModifiche, "_salva", salva_lenta)
        r = amb.client.post(
            amb.s(az, m.sede, "planning", "manual-previews"),
            headers=m.h,
            json={"occurrence_id": occ2[0]["id"], "start": p["proposed_start"], "vehicle_id": p["vehicle_id"], "assignments": p["assignments"]},
        )  # fmt: skip
    assert r.status_code == 404, r.text
    assert conta(amb, az, "optimization_run", "planning_proposal") == foto


def test_la_sede_che_ha_ceduto_la_richiesta_non_legge_piu_l_indirizzo(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    b = destinazione(amb, m)
    rid, _, occ = serie(amb, m)
    t = trasferisci(amb, m, rid, b.sede, dettaglio(amb, m, rid)["version"]).json()
    assert prendi(amb, b, t["id"]).status_code == 200
    v = conferma_occ(amb, b, occ[0]["id"])
    url = amb.s(az, b.sede, "visits", v.id)
    assert amb.client.get(url, headers=b.h).json()["address"] is not None
    assert annulla_visita(amb, b, v.id).status_code == 200
    assert amb.client.get(url, headers=b.h).json()["address"] is not None  # la richiesta e ancora qui
    assert trasferisci(amb, b, rid, m.sede, dettaglio(amb, b, rid)["version"]).status_code == 200
    r = amb.client.get(url, headers=b.h)
    assert r.status_code == 200 and r.json()["address"] is None and r.json()["address_changed"] is False


def test_l_esito_del_riesame_non_passa_all_altra_sede_ne_alla_nuova_data(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = mondo(amb, az, operatori=0)
    sede_con_turni(amb, m, "2030-06-03", "2030-06-04", "2030-06-05", "2030-06-06", "2030-06-07")
    b = destinazione(amb, m)
    rid, ric, occ = serie(amb, m)
    entra(amb, m, VIGILIA)
    riesamina(amb, m, VIGILIA, monkeypatch)
    entra(amb, m, VIGILIA)
    prima = {o["id"]: o for o in occorrenze(amb, m, rid)}
    assert (
        prima[occ[0]["id"]]["planning_state"] == "non_pianificabile"
        and prima[occ[0]["id"]]["pending_reasons"]
    )
    c = {"occurrence": {"occurrence_id": occ[0]["id"], "new_date": "2030-06-07", "window": POMERIGGIO}}
    assert applica(amb, m, ric, anteprima(amb, m, ric, **c).json()["digest"], **c).status_code == 200
    o = {x["id"]: x for x in occorrenze(amb, m, rid)}[occ[0]["id"]]
    assert (o["planning_state"], o["pending_reasons"], o["last_reviewed_at"]) == ("da_pianificare", [], None)
    t = trasferisci(amb, m, rid, b.sede, dettaglio(amb, m, rid)["version"])
    assert t.status_code == 200, t.text
    entra(amb, b, VIGILIA)
    for o in occorrenze(amb, b, rid):
        assert (o["planning_state"], o["pending_reasons"], o["last_reviewed_at"]) == (
            "da_pianificare",
            [],
            None,
        )


def test_annullata_mentre_il_riesame_apre_le_scadenze_nessun_conflitto_orfano(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = mondo(amb, az)
    rid, occ = richiesta_pianificabile(amb, m)
    ora = datetime(2030, 6, 3, 1, 0, tzinfo=UTC)
    entra(amb, m, ora)
    vera = scadenze.scadenza
    fatto: list[int] = []

    def durante(*a: Any) -> Any:
        if not fatto:
            fatto.append(annulla_occ(amb, m, rid, occ[0]["id"]).status_code)
        return vera(*a)

    with monkeypatch.context() as mp:
        mp.setattr(scadenze, "scadenza", durante)
        riesamina(amb, m, ora, mp)
    assert fatto == [200] and aperti(amb, m) == []


def test_visita_annullata_mentre_si_apre_la_checklist_nessun_errore(
    amb: Amb, scena: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    vere = checklist.ServizioChecklist._fonti
    fatto: list[int | None] = []
    prima = scena.visite[0]
    versione = leggi(amb, scena, prima)["version"]

    async def lente(self: Any, *a: Any) -> Any:
        r = await vere(self, *a)
        if not fatto:
            fatto.append(None)
            fatto[0] = (await asyncio.to_thread(annulla_visita, amb, scena, prima.id, versione)).status_code
        return r

    monkeypatch.setattr(checklist.ServizioChecklist, "_fonti", lente)
    r = mia(amb, scena.ho)
    assert r.status_code == 200 and fatto == [200], r.text
    assert [v["equipment_type_id"] for c in r.json()["checklists"] for v in c["items"]] == [scena.kit]


def test_lo_stato_annullata_vale_solo_senza_occorrenze_vive_anche_da_un_trigger(
    amb: Amb, az: Azienda
) -> None:
    """Il ruolo dei test ha il privilegio TEMP: un trigger temporaneo non basta a chiudere una richiesta viva."""
    m = mondo(amb, az)
    rid, _ = richiesta_pianificabile(amb, m)
    with psycopg.connect(amb.banco.app) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(az.id),))
        c.execute("CREATE TEMP TABLE x (i uuid)")
        c.execute(
            "CREATE FUNCTION pg_temp.f() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN "
            "UPDATE public.service_request SET state = 'annullata' WHERE id = NEW.i; RETURN NEW; END $$"
        )
        c.execute("CREATE TRIGGER t AFTER INSERT ON x FOR EACH ROW EXECUTE FUNCTION pg_temp.f()")
        with pytest.raises(psycopg.errors.CheckViolation):
            c.execute("INSERT INTO x VALUES (%s)", (rid,))
