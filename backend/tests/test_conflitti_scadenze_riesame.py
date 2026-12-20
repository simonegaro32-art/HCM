# ruff: noqa: E501 (testo lungo)
"""Conflitti operativi, scadenze e riesame (W-VIS-*, W-LIF-004/005; DEC-100/101/102). Regole PURE senza DB, orologio
iniettato. Casi limite: scadenza al confine, 24 ore, timeout mai `non_pianificabile`, un solo job per evento e tick."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta

import pytest

from hcm_backend import conflitti, riesame, scadenze
from hcm_backend.fattibilita_corrente import FATTIBILE, Valutazione
from tests.slot_ambiente import u

V, O, OP, VE = u(1), u(2), u(3), u(4)  # noqa: E741
NON_FATT = Valutazione("non_fattibile", ("fuori_turno",))


# --- conflitti -----------------------------------------------------------------------------------


def test_chiave_di_deduplica_per_visita_causa_risorsa() -> None:
    a = conflitti.chiave_dedup("fuori_turno", conflitti.Riferimenti(V, O, OP))
    assert a == conflitti.chiave_dedup("fuori_turno", conflitti.Riferimenti(V, O, OP))
    assert a != conflitti.chiave_dedup("in_pausa", conflitti.Riferimenti(V, O, OP))
    assert a != conflitti.chiave_dedup("fuori_turno", conflitti.Riferimenti(V, O, u(9)))
    assert a != conflitti.chiave_dedup("fuori_turno", conflitti.Riferimenti(u(9), O, OP))
    with pytest.raises(ValueError):
        conflitti.chiave_dedup("inventata", conflitti.Riferimenti(V, O))
    with pytest.raises(ValueError):
        conflitti.chiave_dedup("non_valutata", conflitti.Riferimenti(V, O))
    with pytest.raises(ValueError):
        conflitti.Riferimenti()
    with pytest.raises(ValueError):
        conflitti.Riferimenti(visita=V)  # la visita si cita con la sua occorrenza


def test_dalla_causa_dell_evento_al_conflitto() -> None:
    (r,) = conflitti.da_valutazione(
        "fermo_veicolo", V, O, Valutazione("non_fattibile", ("veicolo_indisponibile",)), OP, VE
    )
    assert (r.causa, r.rif.veicolo, r.rif.operatore) == ("fermo_dopo_conferma", VE, None)
    (r,) = conflitti.da_valutazione("import_turni", V, O, NON_FATT, OP, VE)
    assert (r.causa, r.rif.operatore, r.rif.veicolo) == ("turno_cambiato", OP, None)
    (r,) = conflitti.da_valutazione(
        "sospensione_account", V, O, Valutazione("da_verificare", ("account_sospeso",)), OP
    )
    assert r.causa == "account_sospeso" and r.rif.operatore == OP
    # il riesame usa i motivi come cause, una chiave per causa e risorsa
    due = conflitti.da_valutazione(
        "riesame", V, O, Valutazione("non_fattibile", ("fuori_turno", "veicolo_indisponibile")), OP, VE
    )
    assert [x.causa for x in due] == ["fuori_turno", "veicolo_indisponibile"]
    assert due[0].rif.operatore == OP and due[1].rif.veicolo == VE
    assert conflitti.da_valutazione("import_turni", V, O, FATTIBILE, OP) == []  # fattibile: nessun conflitto


def test_riconcilia_apre_o_incrementa_e_deduplica_nel_lotto() -> None:
    (r,) = conflitti.da_valutazione("import_turni", V, O, NON_FATT, OP)
    nuovo = conflitti.riconcilia([r, r], [])
    assert nuovo.da_aprire == (r,) and nuovo.da_incrementare == ()
    esistente = conflitti.Aperto(u(50), r.chiave, V)
    ripetuto = conflitti.riconcilia([r], [esistente])
    assert ripetuto.da_aprire == () and ripetuto.da_incrementare == ((u(50), r),)
    altro = conflitti.Aperto(u(51), "c:in_pausa|v:-|o:-|p:-|m:-", V)
    assert conflitti.riconcilia([r], [altro]).da_aprire == (r,)


def test_chiusura_solo_con_visita_di_nuovo_fattibile() -> None:
    aperti = [
        conflitti.Aperto(u(50), "a", V),
        conflitti.Aperto(u(51), "b", u(77)),
        conflitti.Aperto(u(52), "c", None),
    ]
    assert conflitti.da_chiudere(aperti, V, FATTIBILE) == (u(50),)
    assert conflitti.da_chiudere(aperti, V, NON_FATT) == ()
    assert conflitti.da_chiudere(aperti, V, Valutazione("da_verificare", ("non_valutata",))) == ()
    assert conflitti.da_chiudere(aperti, u(88), FATTIBILE) == ()


def test_transizioni_e_verifica_amministrativa() -> None:
    assert conflitti.transizione_ammessa("aperto", "risolto") and conflitti.transizione_ammessa(
        "aperto", "verificato"
    )
    for da, a in (
        ("risolto", "aperto"),
        ("verificato", "risolto"),
        ("aperto", "aperto"),
        ("risolto", "verificato"),
    ):
        assert not conflitti.transizione_ammessa(da, a)
    assert not conflitti.verifica_ammessa(NON_FATT)  # 409 conflitto_non_risolto
    assert not conflitti.verifica_ammessa(None)
    assert conflitti.verifica_ammessa(FATTIBILE)
    assert conflitti.verifica_ammessa(Valutazione("da_verificare", ("account_sospeso",)))


def test_scadenze_come_cause() -> None:
    assert set(conflitti.SCADENZE) <= set(conflitti.CAUSE)
    r = conflitti.da_scadenza("scadenza_superata", O)
    assert r.rif == conflitti.Riferimenti(occorrenza=O) and r.chiave.startswith("c:scadenza_superata|v:-")
    with pytest.raises(ValueError):
        conflitti.da_scadenza("fuori_turno", O)


# --- scadenze (D30) --------------------------------------------------------------------------------

FINE = datetime(2031, 6, 10, 12, 0, tzinfo=UTC)


def test_scadenza_e_la_prima_tra_finestra_e_deadline() -> None:
    assert scadenze.scadenza(FINE, None) == FINE
    assert scadenze.scadenza(FINE, FINE - timedelta(hours=1)) == FINE - timedelta(hours=1)
    assert scadenze.scadenza(FINE, FINE + timedelta(days=1)) == FINE
    with pytest.raises(ValueError):
        scadenze.scadenza(FINE.replace(tzinfo=None), None)


def test_stato_al_confine_e_24_ore() -> None:
    s = FINE
    assert scadenze.stato(s, s - timedelta(hours=24, microseconds=1)) == "nei_termini"
    assert scadenze.stato(s, s - timedelta(hours=24)) == "a_rischio"  # da 24 ore prima, compreso
    assert scadenze.stato(s, s - timedelta(microseconds=1)) == "a_rischio"
    assert scadenze.stato(s, s) == "scaduta"  # dalla scadenza, compresa
    assert scadenze.stato(s, s + timedelta(days=30)) == "scaduta"
    assert scadenze.causa("a_rischio") == "scadenza_a_rischio"
    assert scadenze.causa("scaduta") == "scadenza_superata"
    assert scadenze.causa("nei_termini") is None
    with pytest.raises(ValueError):
        scadenze.stato(s, s.replace(tzinfo=None))


def test_confini_esatti_con_la_deadline_prima_della_fine_della_finestra() -> None:
    deadline = FINE - timedelta(days=2)  # deadline < fine finestra: la scadenza e la deadline
    s = scadenze.scadenza(FINE, deadline)
    assert s == deadline
    assert scadenze.stato(s, s - timedelta(hours=24, microseconds=1)) == "nei_termini"
    assert scadenze.stato(s, s - timedelta(hours=24)) == "a_rischio"
    assert scadenze.stato(s, s - timedelta(microseconds=1)) == "a_rischio"
    assert scadenze.stato(s, s) == "scaduta"
    # tra la deadline e la fine della finestra la scadenza e GIA superata (non si usa la fine della finestra)
    assert scadenze.stato(s, FINE - timedelta(hours=1)) == "scaduta"
    # positivo: senza deadline la stessa ora e ancora a rischio
    assert scadenze.stato(scadenze.scadenza(FINE, None), FINE - timedelta(hours=1)) == "a_rischio"
    # deadline uguale alla fine della finestra: stessa scadenza
    assert scadenze.scadenza(FINE, FINE) == FINE


# --- riesame ---------------------------------------------------------------------------------------


def test_ordine_urgenti_prima_poi_scadenza_data_id() -> None:
    t = datetime(2031, 6, 10, tzinfo=UTC)
    p = [
        riesame.Pendente(u(1), False, t, date(2031, 6, 5)),
        riesame.Pendente(u(2), True, t + timedelta(days=5), date(2031, 6, 9)),
        riesame.Pendente(u(3), False, None, date(2031, 6, 1)),
        riesame.Pendente(u(4), False, t - timedelta(days=1), date(2031, 6, 8)),
        riesame.Pendente(u(5), True, t + timedelta(days=5), date(2031, 6, 8)),
        riesame.Pendente(u(6), False, t, date(2031, 6, 5)),
    ]
    assert [x.occorrenza.int for x in riesame.ordina(p)] == [5, 2, 4, 1, 6, 3]
    assert [x.occorrenza.int for x in riesame.da_esaminare(p, 2)] == [5, 2]
    assert (
        len(
            riesame.da_esaminare(
                [riesame.Pendente(u(i), False, None, date(2031, 6, 1)) for i in range(1, 300)]
            )
        )
        == 200
    )
    with pytest.raises(ValueError):
        riesame.da_esaminare(p, 0)


def test_evento_e_tick_nella_stessa_finestra_danno_la_stessa_chiave() -> None:
    sede = uuid.UUID(int=900)
    a = datetime(2031, 6, 3, 10, 0, 1, tzinfo=UTC)
    b = datetime(2031, 6, 3, 10, 29, 59, tzinfo=UTC)
    c = datetime(2031, 6, 3, 10, 30, 0, tzinfo=UTC)
    k = riesame.chiave_da_istante(sede, 7, a, 30)
    assert k == riesame.chiave_da_istante(sede, 7, b, 30)  # un solo job
    assert k != riesame.chiave_da_istante(sede, 7, c, 30)  # finestra successiva
    assert k != riesame.chiave_da_istante(sede, 8, a, 30)  # revisione diversa
    assert k != riesame.chiave_da_istante(uuid.UUID(int=901), 7, a, 30)
    assert (
        k
        == riesame.chiave_job(sede, 7, riesame.finestra(a, 30))
        == f"riesame:{sede}:7:{riesame.finestra(a, 30)}"
    )
    assert riesame.fine_finestra(riesame.finestra(a, 30), 30) == c
    assert riesame.da_riesaminare(3, 2) and not riesame.da_riesaminare(3, 3)
    with pytest.raises(ValueError):
        riesame.finestra(a.replace(tzinfo=None), 30)
    with pytest.raises(ValueError):
        riesame.finestra(a, 0)
    for minuti in (0, -1):
        with pytest.raises(ValueError):
            riesame.fine_finestra(5, minuti)
    with pytest.raises(ValueError):
        riesame.fine_finestra(-1, 30)
    assert riesame.fine_finestra(0, 1) == datetime(1970, 1, 1, 0, 1, tzinfo=UTC)  # minimo valido


@pytest.mark.parametrize("stato", ["da_pianificare", "non_pianificabile", "confermata"])
def test_transizione_dall_esito(stato: str) -> None:
    esatta = {
        ("da_pianificare", "SEARCH_EXHAUSTED_SUBDOMAIN"): "non_pianificabile",
        ("non_pianificabile", "FEASIBLE"): "da_pianificare",
        ("non_pianificabile", "TIME_LIMIT_FEASIBLE"): "da_pianificare",
    }
    for classe in (
        "FEASIBLE", "TIME_LIMIT_FEASIBLE", "TIME_LIMIT_NO_SOLUTION", "SEARCH_EXHAUSTED_SUBDOMAIN", "DATA_UNAVAILABLE",
    ):  # fmt: skip
        atteso = esatta.get((stato, classe), stato)
        assert riesame.transizione(classe, stato) == atteso
    if stato == "confermata":  # mai toccata
        assert all(riesame.transizione(c, stato) == stato for c in ("FEASIBLE", "SEARCH_EXHAUSTED_SUBDOMAIN"))


def test_un_timeout_non_rende_mai_non_pianificabile() -> None:
    for classe in ("TIME_LIMIT_NO_SOLUTION", "TIME_LIMIT_FEASIBLE", "DATA_UNAVAILABLE", "FEASIBLE"):
        assert riesame.transizione(classe, "da_pianificare") == "da_pianificare"
    assert (
        riesame.transizione("SEARCH_EXHAUSTED_SUBDOMAIN", "da_pianificare") == "non_pianificabile"
    )  # controllo
    with pytest.raises(ValueError):
        riesame.transizione("OPTIMAL", "da_pianificare")
    with pytest.raises(ValueError):
        riesame.transizione("FEASIBLE", "annullata")


def test_orizzonte_62_giorni() -> None:
    t = datetime(2031, 6, 3, 8, 0, tzinfo=UTC)
    assert riesame.orizzonte(t) == (t, t + timedelta(days=62))
