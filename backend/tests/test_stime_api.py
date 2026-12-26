"""Tempi di viaggio dietro l'adattatore, via API e nel riesame (W-OPT-013, W-OPT-016; CA-OPT-013-01, CA-OPT-016-01;
TV-OPT-013, TV-OPT-016, INT-13, SC-03-19; DEC-122...124; DoR M07 §5). Il servizio e finto e si puo spegnere; PostgreSQL
reale, ruolo applicativo, RLS FORCE. Coordinate inventate, dati SINTETICI."""

# ruff: noqa: E501 (righe lunghe nei test; fixture importate)
from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from datetime import datetime, timedelta
from typing import Any

import psycopg
import pytest

from hcm_backend import integrazioni, jobs, stime, viaggi
from tests.account_ambiente import Azienda, azienda_nuova
from tests.parametri_ambiente import Amb
from tests.pian_ambiente import CASA_XY, SEDE_XY, cerca, conferma, conta, coords_sede, mondo, sede_con_turni
from tests.pian_ambiente import richiesta_pianificabile as richiesta
from tests.previsioni_ambiente import ricalcola
from tests.test_agenda_api import ok, persona, quando, registra
from tests.test_conflitti_api import aperti, cambia_turno, leggi, rimedi, verifica_c, visita
from tests.test_giri_api import (
    VICINO_XY,
    alle,
    fissa,
    istante,
    occorrenza_alle,
    paziente,
    proposta,
    tappe,
    tre,
)
from tests.test_modifiche_api import anteprima, applica
from tests.test_riesame_api import VIGILIA, entra, occorrenze, proposte, pubblicati, riesame_forzato
from tests.variazioni_ambiente import amb, annulla_visita, az
from tests.visite_ambiente import come

__all__ = ["amb", "az", "pubblicati"]
pytestmark = pytest.mark.db


class Servizio:
    """La matrice finta con un interruttore, un moltiplicatore dei tempi e il registro di cio che riceve."""

    nome = "finto_di_prova"

    def __init__(self) -> None:
        self.acceso, self.fattore, self.senza_tratta = True, 1, False
        self.dopo: int | None = None  # si spegne dopo tante chiamate
        self.durante: Callable[[], None] | None = None
        self.corpi: list[dict[str, Any]] = []

    @property
    def tratte(self) -> list[tuple[tuple[float, ...], tuple[float, ...], datetime]]:
        return [
            (tuple(t["da"]), tuple(t["a"]), datetime.fromisoformat(t["partenza"]))
            for c in self.corpi
            for t in c["tratte"]
        ]

    async def esegui(self, operazione: str, dati: dict[str, Any]) -> dict[str, Any]:
        self.corpi.append(dati)
        if self.durante is not None:
            self.durante()
        if not self.acceso or (self.dopo is not None and len(self.corpi) > self.dopo):
            raise integrazioni.ErroreTransitorioProvider("rete")
        r = await viaggi.MatriceFinta().esegui(operazione, dati)
        for t in r["tratte"]:
            t["secondi"] = None if self.senza_tratta else t["secondi"] * self.fattore
        return r


@pytest.fixture(autouse=True)
def servizio(monkeypatch: pytest.MonkeyPatch) -> Iterator[Servizio]:
    s, a = Servizio(), stime.adattatore_predefinito()

    async def subito(_: float) -> None:
        return None

    monkeypatch.setattr(a, "provider", s)
    monkeypatch.setattr(a, "_attesa", subito)
    a.circuito.successo()
    yield s
    a.circuito.successo()


def scadono(amb: Amb, az: Azienda) -> None:
    """Il tempo passa: tutte le stime dell'azienda sono scadute da un minuto."""
    with psycopg.connect(amb.owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute("ALTER TABLE travel_estimate DISABLE TRIGGER USER")
        c.execute(
            "UPDATE travel_estimate SET requested_at = clock_timestamp() - interval '24 hours', "
            "valid_until = clock_timestamp() - interval '1 minute'"
        )
        c.execute("ALTER TABLE travel_estimate ENABLE TRIGGER USER")


def nessun_impegno(amb: Amb, az: Azienda) -> None:
    assert conta(amb, az, "visit", "operator_commitment", "vehicle_commitment", "route_leg") == [0, 0, 0, 0]


# --- CA-OPT-013-01: richieste -------------------------------------------------------------------------------------------


def test_opt_013_solo_le_tratte_che_servono_senza_dati_personali(
    amb: Amb, az: Azienda, servizio: Servizio
) -> None:
    m = mondo(amb, az)
    occ = occorrenza_alle(amb, m, "10:00", "12:00")
    p = proposta(amb, m, occ)
    # due versi, per le ore in cui si parte davvero (chi arriva alle 10:00 parte alle 9); ogni tratta una volta sola
    ore = {(da, a): [t for x, y, t in servizio.tratte if (x, y) == (da, a)] for da, a, _ in servizio.tratte}
    assert set(ore) == {(SEDE_XY, CASA_XY), (CASA_XY, SEDE_XY)}
    assert sorted(ore[SEDE_XY, CASA_XY]) == [istante(alle(f"{h:02d}:00")) for h in (9, 10, 11)]
    assert sorted(ore[CASA_XY, SEDE_XY]) == [istante(alle(f"{h:02d}:00")) for h in (10, 11, 12)]
    # al servizio arrivano solo punti e orari
    for c in servizio.corpi:
        assert set(c) == {"fuso", "tratte"} and all(set(t) == {"da", "a", "partenza"} for t in c["tratte"])
    # nel database nessuna coordinata, solo impronte e scadenza
    righe = json.dumps([r[0] for r in amb.righe(az, "SELECT to_jsonb(e) FROM travel_estimate e")])
    assert len(json.loads(righe)) == 6 and "12.05" not in righe and str(m.paz) not in righe
    # le stime si riusano: ne la ricerca ripetuta ne la conferma chiedono altro
    fatte = len(servizio.corpi)
    assert cerca(amb, m, occurrence_id=occ).json()["result_class"] == "FEASIBLE"
    assert conferma(amb, m, p).status_code == 200
    assert len(servizio.corpi) == fatte


def test_opt_013_prima_si_filtrano_le_risorse(amb: Amb, az: Azienda, servizio: Servizio) -> None:
    m = mondo(amb, az, operatori=0)
    sede_con_turni(amb, m)
    occ = occorrenza_alle(amb, m, "10:00", "12:00")
    r = cerca(amb, m, occurrence_id=occ).json()
    assert r["result_class"] == "SEARCH_EXHAUSTED_SUBDOMAIN" and r["diagnostic_codes"] == [
        "qualifica_mancante"
    ]
    assert servizio.corpi == []  # nessun operatore: nessuna tratta da chiedere


def test_un_giro_chiede_anche_la_tratta_fra_le_due_case(amb: Amb, az: Azienda, servizio: Servizio) -> None:
    m = mondo(amb, az, operatori=1)
    a = fissa(amb, m, "10:00")
    b = fissa(amb, paziente(amb, m), "10:45")
    assert tappe(amb, m, b) == [a.id, b.id]
    assert (CASA_XY, (12.06, 42.0), istante(alle("10:00"))) in servizio.tratte


# --- CA-OPT-016-01: servizio fermo --------------------------------------------------------------------------------------


def test_opt_016_servizio_fermo_con_stime_ancora_valide(amb: Amb, az: Azienda, servizio: Servizio) -> None:
    m = mondo(amb, az)
    occ = occorrenza_alle(amb, m, "10:00", "12:00")
    proposta(amb, m, occ)
    servizio.acceso = False
    r = cerca(amb, m, occurrence_id=occ).json()
    assert r["result_class"] == "FEASIBLE"
    assert conferma(amb, m, r["proposals"][0]).status_code == 200


def test_opt_016_int_13_servizio_fermo_senza_stime_valide(amb: Amb, az: Azienda, servizio: Servizio) -> None:
    m = mondo(amb, az)
    confermata = visita(amb, m)
    prima = leggi(amb, m, confermata)
    rid, [o] = richiesta(amb, paziente(amb, m))
    p = proposta(amb, m, o["id"])
    impegni = conta(amb, az, "visit", "operator_commitment", "vehicle_commitment", "schedule_revision")
    scadono(amb, az)
    servizio.acceso = False

    # la proposta di prima non si conferma piu e una ricerca nuova non inventa tempi
    r = conferma(amb, m, p)
    assert (r.status_code, r.json()["code"]) == (409, "proposta_non_valida")
    assert r.json()["violations"] == [{"occurrence_id": o["id"], "code": "dati_non_disponibili"}]
    r = cerca(amb, m, occurrence_id=o["id"])
    assert r.status_code == 200 and r.json()["result_class"] == "DATA_UNAVAILABLE"
    assert r.json()["proposals"] == [] and "dati_non_disponibili" in r.json()["diagnostic_codes"]

    # nulla e cambiato: la visita confermata resta fattibile, l'altra resta da pianificare
    assert impegni == conta(
        amb, az, "visit", "operator_commitment", "vehicle_commitment", "schedule_revision"
    )
    entra(amb, m, VIGILIA)
    c = riesame_forzato(amb, m, VIGILIA)
    assert (c.errori, c.non_fattibili, c.proposte) == (0, 0, 0)
    dopo = leggi(amb, m, confermata)
    assert dopo["feasibility_state"] == prima["feasibility_state"] == "fattibile"
    assert dopo["route_block"] == prima["route_block"] and dopo["version"] == prima["version"]
    [stato] = occorrenze(amb, m, rid)
    assert stato["planning_state"] == "da_pianificare"  # mai «non pianificabile» per un servizio fermo
    assert aperti(amb, m) == []

    # il servizio torna: il riesame successivo ritenta da solo e propone
    servizio.acceso = True
    stime.adattatore_predefinito().circuito.successo()
    c = riesame_forzato(amb, m, VIGILIA + timedelta(hours=2))
    assert c.proposte > 0 and proposte(amb, m, o["id"])


def test_opt_016_dopo_troppi_errori_non_si_insiste(amb: Amb, az: Azienda, servizio: Servizio) -> None:
    m = mondo(amb, az)
    occ = occorrenza_alle(amb, m, "10:00", "12:00")
    servizio.acceso = False
    for _ in range(4):
        assert cerca(amb, m, occurrence_id=occ).json()["result_class"] == "DATA_UNAVAILABLE"
    assert len(servizio.corpi) == 5  # due tentativi per ricerca, poi il circuito si apre
    nessun_impegno(amb, az)


def test_una_risposta_senza_durata_non_diventa_zero(amb: Amb, az: Azienda, servizio: Servizio) -> None:
    m = mondo(amb, az)
    occ = occorrenza_alle(amb, m, "10:00")
    servizio.senza_tratta = True
    r = cerca(amb, m, occurrence_id=occ).json()
    assert r["result_class"] == "DATA_UNAVAILABLE" and r["proposals"] == []
    assert len(servizio.tratte) == len(set(servizio.tratte))  # chiesta una volta, non a ogni giro
    assert conta(amb, az, "travel_estimate") == [0]


# --- Stime nuove, piani confermati --------------------------------------------------------------------------------------


def test_un_tempo_cambiato_dopo_la_proposta_la_rende_non_valida(
    amb: Amb, az: Azienda, servizio: Servizio
) -> None:
    m = mondo(amb, az)
    occ = occorrenza_alle(amb, m, "10:00")
    p = proposta(amb, m, occ)
    scadono(amb, az)
    servizio.fattore = 2
    r = conferma(amb, m, p)
    assert r.status_code == 409 and r.json()["violations"][0]["code"] == "blocco_incoerente"
    nessun_impegno(amb, az)
    nuova = proposta(amb, m, occ)
    assert istante(nuova["changes"][0]["planned_departure"]) < istante(p["changes"][0]["planned_departure"])
    assert conferma(amb, m, nuova).status_code == 200


def test_una_stima_nuova_non_rende_dubbia_una_visita_confermata(
    amb: Amb, az: Azienda, servizio: Servizio
) -> None:
    m = mondo(amb, az, operatori=1)
    a = fissa(amb, m, "10:00")
    giro = leggi(amb, m, a)["route_block"]
    scadono(amb, az)
    servizio.fattore = 3
    cambia_turno(amb, m, a.ops[0], ("07:00", "19:00"))  # un evento la rivaluta
    entra(amb, m, VIGILIA)
    assert riesame_forzato(amb, m, VIGILIA).non_fattibili == 0
    dopo = leggi(amb, m, a)
    assert dopo["feasibility_state"] == "fattibile" and dopo["route_block"] == giro
    # chi entra nel giro usa la stima nuova solo per le tratte che cambiano: l'andata resta quella concordata
    b = fissa(amb, paziente(amb, m), "11:00")
    assert tappe(amb, m, b) == [a.id, b.id]
    assert leggi(amb, m, b)["route_block"]["stops"][0]["travel_min"] == giro["stops"][0]["travel_min"]


def test_se_la_sede_si_sposta_i_minuti_di_prima_non_valgono_piu(
    amb: Amb, az: Azienda, servizio: Servizio
) -> None:
    m = mondo(amb, az)
    a = fissa(amb, m, "10:00")
    coords_sede(amb, az, m.sede, m.h, (12.2, 42.0))
    entra(amb, m, VIGILIA)
    assert riesame_forzato(amb, m, VIGILIA).non_fattibili == 1
    x = leggi(amb, m, a)  # ricalcolata con la strada vera dalla sede nuova: l'uscita concordata non torna
    assert (x["feasibility_state"], x["feasibility_reasons"]) == ("da_verificare", ["blocco_incoerente"])


# --- Le altre strade che usano i viaggi -----------------------------------------------------------------------------------


def test_modifica_a_mano_con_il_servizio_fermo(amb: Amb, az: Azienda, servizio: Servizio) -> None:
    m = mondo(amb, az, operatori=2)
    a = fissa(amb, m, "10:00", "15:00")
    scadono(amb, az)
    servizio.acceso = False
    r = anteprima(amb, m, visit_id=a.id, start=alle("13:00"))
    assert r["feasible"] is False and r["violations"] == ["dati_non_disponibili"] and r["id"] is None
    servizio.acceso = True
    stime.adattatore_predefinito().circuito.successo()
    r = anteprima(amb, m, visit_id=a.id, start=alle("13:00"))
    assert r["feasible"] is True, r
    scadono(amb, az)
    servizio.acceso = False
    x = applica(amb, m, r, verificata=True)
    assert x.status_code == 409 and x.json()["violations"][0]["code"] == "dati_non_disponibili"
    assert istante(leggi(amb, m, a)["agreed_start"]) == istante(alle("10:00"))
    servizio.acceso = True
    stime.adattatore_predefinito().circuito.successo()
    assert (
        applica(amb, m, r, verificata=True).status_code == 200
    )  # la conferma ritenta da sola la richiesta delle stime
    assert istante(leggi(amb, m, a)["agreed_start"]) == istante(alle("13:00"))


def test_annullare_chiede_la_strada_nuova_e_non_si_blocca_mai(
    amb: Amb, az: Azienda, servizio: Servizio
) -> None:
    m, [a, b, c] = tre(amb, az)
    assert tappe(amb, m, a) == [a.id, b.id, c.id]
    scadono(amb, az)
    assert annulla_visita(amb, m, b.id, leggi(amb, m, b)["version"]).status_code == 200
    assert tappe(amb, m, a) == [a.id, c.id]
    assert leggi(amb, m, a)["feasibility_state"] == leggi(amb, m, c)["feasibility_state"] == "fattibile"


def test_annullare_con_il_servizio_fermo_segnala_chi_resta(amb: Amb, az: Azienda, servizio: Servizio) -> None:
    m = mondo(amb, az, operatori=1)
    vicino, lontano = paziente(amb, m), paziente(amb, m, (12.08, 42.0))
    a, c = fissa(amb, m, "10:00"), fissa(amb, lontano, "11:30", "13:00")
    b = fissa(amb, vicino, "10:45", "13:00")
    assert tappe(amb, m, a) == [a.id, b.id, c.id]
    scadono(amb, az)
    servizio.acceso = False
    assert annulla_visita(amb, m, b.id, leggi(amb, m, b)["version"]).status_code == 200
    for v in (a, c):  # restano confermate con il loro orario: la strada nuova non si conosce e si dice
        x = leggi(amb, m, v)
        assert x["confirmation_state"] == "confermata" and x["feasibility_state"] == "da_verificare"
    assert {x["cause_code"] for x in aperti(amb, m)} == {"dati_non_disponibili"}


def test_i_rimedi_a_un_conflitto_chiedono_le_stime(amb: Amb, az: Azienda, servizio: Servizio) -> None:
    m = mondo(amb, az, operatori=2)
    a = fissa(amb, m, "10:00", "15:00")
    scadono(amb, az)
    cambia_turno(amb, m, a.ops[0], ("14:00", "18:00"))
    [c] = aperti(amb, m)
    assert rimedi(amb, m, c)["remedies"]


def test_le_stime_di_un_azienda_non_servono_a_un_altra(amb: Amb, az: Azienda, servizio: Servizio) -> None:
    m = mondo(amb, az)
    proposta(amb, m, occorrenza_alle(amb, m, "10:00"))
    altra = azienda_nuova(amb.owner)
    n = mondo(amb, altra)
    servizio.acceso = False
    r = cerca(amb, n, occurrence_id=occorrenza_alle(amb, n, "10:00")).json()
    assert r["result_class"] == "DATA_UNAVAILABLE" and conta(amb, altra, "travel_estimate") == [0]
    p = viaggi.Punto(*SEDE_XY)
    assert stime.impronta(az.id, p) != stime.impronta(altra.id, p)


def test_le_stime_scadute_si_cancellano(amb: Amb, az: Azienda, servizio: Servizio) -> None:
    m = mondo(amb, az)
    proposta(amb, m, occorrenza_alle(amb, m, "10:00"))
    [vecchie] = conta(amb, az, "travel_estimate")
    scadono(amb, az)
    proposta(amb, m, occorrenza_alle(amb, m, "15:00"))
    assert vecchie > 0
    assert amb.righe(az, "SELECT count(*) FROM travel_estimate WHERE valid_until <= clock_timestamp()") == [
        (0,)
    ]


def scade_la_tratta(amb: Amb, az: Azienda, da: tuple[float, float], a: tuple[float, float]) -> None:
    """Scade solo la stima fra due punti, in un verso."""
    with psycopg.connect(amb.owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        n = c.execute(
            "DELETE FROM travel_estimate WHERE origin_ref = %s AND destination_ref = %s",
            (stime.impronta(az.id, viaggi.Punto(*da)), stime.impronta(az.id, viaggi.Punto(*a))),
        ).rowcount
        assert n > 0


def test_modifica_in_un_giro_con_una_sola_tratta_mancante(amb: Amb, az: Azienda, servizio: Servizio) -> None:
    m, [a, b, c] = tre(amb, az)
    r = anteprima(amb, m, visit_id=b.id, duration_s=2100)
    assert r["feasible"] is True, r
    scade_la_tratta(amb, az, VICINO_XY, CASA_XY)
    servizio.acceso = False
    x = applica(amb, m, r, verificata=True)
    assert x.status_code == 409, x.text
    assert x.json()["violations"][0]["code"] == "dati_non_disponibili"
    assert tappe(amb, m, a) == [a.id, b.id, c.id]


def test_nessun_orario_si_dice_solo_se_si_conoscono_anche_i_giri(
    amb: Amb, az: Azienda, servizio: Servizio
) -> None:
    """L'operatore e gia fuori: la visita vicina ci sta solo entrando nel suo giro, e la strada fra le case non si sa."""
    m = mondo(amb, az, operatori=1)
    lontano = (12.3, 42.0)
    fissa(amb, paziente(amb, m, lontano), "10:00")
    occ = occorrenza_alle(amb, paziente(amb, m, (12.31, 42.0)), "10:45")
    servizio.acceso = False
    r = cerca(amb, m, occurrence_id=occ).json()
    assert r["result_class"] == "DATA_UNAVAILABLE" and "dati_non_disponibili" in r["diagnostic_codes"]
    servizio.acceso = True
    stime.adattatore_predefinito().circuito.successo()
    assert cerca(amb, m, occurrence_id=occ).json()["result_class"] == "FEASIBLE"


def test_verificare_un_conflitto_chiede_le_stime(amb: Amb, az: Azienda, servizio: Servizio) -> None:
    m = mondo(amb, az)
    fissa(amb, m, "10:00")
    coords_sede(amb, az, m.sede, m.h, (12.2, 42.0))
    entra(amb, m, VIGILIA)
    riesame_forzato(amb, m, VIGILIA)
    [c] = aperti(amb, m)
    assert c["cause_code"] == "blocco_incoerente"
    scadono(amb, az)
    fatte = len(servizio.corpi)
    r = verifica_c(amb, m, c)
    assert len(servizio.corpi) > fatte, r.text
    assert [x["cause_code"] for x in aperti(amb, m)] != ["dati_non_disponibili"]


def test_una_regola_di_riuso_nuova_non_usa_le_stime_vecchie(
    amb: Amb, az: Azienda, servizio: Servizio, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = mondo(amb, az)
    occ = occorrenza_alle(amb, m, "10:00")
    proposta(amb, m, occ)
    monkeypatch.setattr(stime, "REGOLA_RIUSO", "finta-2")
    servizio.acceso = False
    assert cerca(amb, m, occurrence_id=occ).json()["result_class"] == "DATA_UNAVAILABLE"


def test_una_risposta_a_meta_salva_cio_che_e_arrivato(
    amb: Amb, az: Azienda, servizio: Servizio, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = mondo(amb, az)
    occ = occorrenza_alle(amb, m, "10:00", "12:00")
    monkeypatch.setattr(stime, "TRATTE_PER_CHIAMATA", 1)
    servizio.dopo = 2
    assert cerca(amb, m, occurrence_id=occ).json()["result_class"] == "DATA_UNAVAILABLE"
    assert conta(amb, az, "travel_estimate") == [2]
    nessun_impegno(amb, az)


def test_oltre_l_attesa_massima_non_si_chiede_altro(
    amb: Amb, az: Azienda, servizio: Servizio, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = mondo(amb, az)
    occ = occorrenza_alle(amb, m, "10:00", "12:00")
    monkeypatch.setattr(stime, "ATTESA_MASSIMA_S", 0.0)
    assert cerca(amb, m, occurrence_id=occ).json()["result_class"] == "DATA_UNAVAILABLE"
    assert servizio.corpi == []


def test_durante_la_richiesta_nessuna_transazione_resta_aperta(
    amb: Amb, az: Azienda, servizio: Servizio
) -> None:
    """Un servizio lento non tiene ferme le agende: mentre risponde, il ruolo applicativo non ha transazioni aperte."""
    m = mondo(amb, az)
    occ = occorrenza_alle(amb, m, "10:00")
    p = proposta(amb, m, occ)
    scadono(amb, az)
    aperte: list[int] = []

    def guarda() -> None:
        with psycopg.connect(amb.owner) as c:
            riga = c.execute(
                "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
                "AND xact_start IS NOT NULL AND pid <> pg_backend_pid()"
            ).fetchone()
            assert riga is not None
            aperte.append(riga[0])

    servizio.durante = guarda
    assert conferma(amb, m, p).status_code == 200
    assert aperte and set(aperte) == {0}


def test_spostare_a_mano_in_un_altro_giro_con_la_strada_ignota(
    amb: Amb, az: Azienda, servizio: Servizio
) -> None:
    """La visita ci sta solo entrando nel giro di un'altra: senza la strada fra le due case il motivo e quello, non «mezzo
    occupato» ne «proposta superata»."""
    m = mondo(amb, az, operatori=1)
    lontano, vicino = (12.3, 42.0), (12.31, 42.0)
    b = fissa(amb, paziente(amb, m, vicino), "10:45", "15:00")
    r = anteprima(amb, m, visit_id=b.id, start=alle("14:00"))
    assert applica(amb, m, r, verificata=True).status_code == 200
    a = fissa(amb, paziente(amb, m, lontano), "10:00")
    assert tappe(amb, m, a) == [a.id]
    r = anteprima(amb, m, visit_id=b.id, start=alle("10:45"))
    assert r["feasible"] is True, r

    scade_la_tratta(amb, az, lontano, vicino)
    servizio.acceso = False
    x = applica(amb, m, r, verificata=True)
    assert (x.status_code, x.json()["code"]) == (409, "proposta_non_valida"), x.text
    assert x.json()["violations"][0]["code"] == "dati_non_disponibili"
    y = anteprima(amb, m, visit_id=b.id, start=alle("10:45"))
    assert y["feasible"] is False and y["violations"] == ["dati_non_disponibili"]

    servizio.acceso = True
    stime.adattatore_predefinito().circuito.successo()
    assert applica(amb, m, r, verificata=True).status_code == 200
    assert tappe(amb, m, a) == [a.id, b.id]


def test_dec_153_a_servizio_fermo_il_ricalcolo_del_giro_si_ripete(
    amb: Amb, az: Azienda, servizio: Servizio, monkeypatch: pytest.MonkeyPatch
) -> None:
    m, (a, b, _c) = tre(amb, az)
    p = persona(amb, m, a.ops[0])
    monkeypatch.setattr(jobs, "pubblica", lambda *_, **__: None)
    scadono(amb, az)
    servizio.acceso = False
    quando(amb, m, "09:50", p)
    ok(registra(amb, p, a.id, "arrivo"))
    [(stato, _)] = ricalcola(amb, m, monkeypatch)
    assert stato == "in_coda" and leggi(amb, m, b)["delay"] is None
    servizio.acceso = True
    [(stato, _)] = ricalcola(amb, m, monkeypatch)
    assert stato == "completato" and leggi(amb, m, b)["delay"]["state"] == "orario_mancato"


def test_dec_153_senza_le_coordinate_della_sede_nessun_orario_inventato_e_nessun_errore(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    m, (a, _b, c) = tre(amb, az)
    p = persona(amb, m, a.ops[0])
    scadono(amb, az)
    with come(amb.owner, az.id) as k:
        k.execute("UPDATE site SET coordinates = NULL, coordinates_quality = NULL WHERE id = %s", (m.sede,))
        k.commit()
    quando(amb, m, "09:25", p)
    ok(registra(amb, p, a.id, "arrivo"))
    [(stato, esito)] = ricalcola(amb, m, monkeypatch)
    assert (stato, esito["orari_cambiati"]) == ("completato", 0)
    r = annulla_visita(amb, m, c.id, versione=leggi(amb, m, c)["version"])
    assert r.status_code == 200, r.text
