# ruff: noqa: E501 (testo lungo)
"""Il benchmark in piccolo, a ogni PR (CA-ARC-018-01, CA-OPT-015-01; TV-ARC-018, TV-OPT-015; MAT-029, TST-016; DoR M07 §10).

Non misura tempi: una macchina di CI non e un riferimento. Prova che i casi si rifanno uguali, che ogni proposta di ogni classe
supera il validatore e il controllo con conti propri, che gli esiti sono distinti, e che il controllo VEDE gli errori."""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path

import pytest

from hcm_backend import motore, scenari, slot
from tests import benchmark_controllo as controllo
from tests.benchmark_corpo import (
    CLASSI,
    SEMI_CALIBRAZIONE,
    SEMI_VALIDAZIONE,
    Caso,
    impronta,
    limiti,
)
from tests.benchmark_motore import a_vuoto, misura, percentile, tabella_corpo, tabella_strategie
from tests.slot_ambiente import OrologioFinto, u

DOCS = Path(__file__).parents[2] / "docs" / "m07" / "benchmark"
SEME = 11  # ne di calibrazione ne di validazione
VELOCI = (
    "slot_piccola", "slot_media", "giornata_4", "serie_30", "urgenza_media", "assenza_media", "guasto_media",
    "impossibile", "senza_strada", "senza_tempo",
)  # fmt: skip


def risolvi(c: Caso) -> motore.Soluzione:
    p = motore.Problema(c.occorrenze, c.risorse, c.adesso, c.azione == "insieme", c.azione == "urgenza")
    return motore.risolvi(p, OrologioFinto(), 1000.0)


def test_stesso_seme_stesso_caso_e_semi_separati() -> None:
    nomi = ("giornata_4", "serie_30", "urgenza_media", "assenza_media")
    assert impronta(CLASSI[n].caso(SEME) for n in nomi) == impronta(CLASSI[n].caso(SEME) for n in nomi)
    assert impronta([CLASSI["giornata_4"].caso(1)]) != impronta([CLASSI["giornata_4"].caso(2)])
    assert not {*SEMI_CALIBRAZIONE, SEME} & set(SEMI_VALIDAZIONE)


@pytest.mark.parametrize("classe", VELOCI)
def test_nessuna_violazione_e_l_esito_atteso(classe: str) -> None:
    r = misura(CLASSI[classe].caso(SEME))
    assert r["violazioni"] == []
    if classe in ("impossibile", "senza_strada"):
        assert r["servite"] == 0 and r["proposte"] == 0
    elif classe == "senza_tempo":
        assert r["esito"].startswith("TIME_LIMIT")
    else:
        assert 0 < r["servite"] <= r["eleggibili"] and r["proposte"] >= 1


def test_il_metodo_si_sceglie_da_solo() -> None:
    """Una visita sola e un'urgenza non scomodano il solver; poche visite insieme si."""
    metodi = {
        c: misura(CLASSI[c].caso(SEME))["metodo"] for c in ("slot_piccola", "urgenza_media", "giornata_4")
    }
    assert metodi == {"slot_piccola": "enumerazione", "urgenza_media": "enumerazione", "giornata_4": "cp_sat"}


def test_stesso_caso_stessa_risposta() -> None:
    c = CLASSI["giornata_4"].caso(SEME)
    assert risolvi(c) == risolvi(c)


def test_i_limiti_provati_si_rimettono_a_posto() -> None:
    prima = motore.VISITE_PER_SOLVER
    with pytest.raises(RuntimeError), limiti(VISITE_PER_SOLVER=0):
        assert motore.VISITE_PER_SOLVER == 0
        raise RuntimeError
    assert motore.VISITE_PER_SOLVER == prima


# --- Il controllo con conti propri vede gli errori ------------------------------------------------------------------------


def _piano(c: Caso) -> tuple[slot.Slot, ...]:
    cambi = risolvi(c).piani[0].cambi
    assert controllo.violazioni(c, cambi) == []
    return cambi


def _sposta(s: slot.Slot) -> slot.Slot:
    q = timedelta(minutes=1)
    return dataclasses.replace(s, inizio=s.inizio + q, fine=s.fine + q)


@pytest.mark.parametrize(
    ("guasta", "attesa"),
    [
        (_sposta, "fuori dalla griglia"),
        (lambda s: dataclasses.replace(s, partenza=s.partenza + timedelta(minutes=5)), "partenza o rientro sbagliati"),
        (lambda s: dataclasses.replace(s, veicolo=u(999_999)), "mezzo fermo"),
        (lambda s: dataclasses.replace(s, assegnati=()), "posti non coperti"),
        (lambda s: dataclasses.replace(s, conducente=u(999_999)), "chi guida non puo guidare"),
    ],
)  # fmt: skip
def test_il_controllo_vede_una_proposta_sbagliata(
    guasta: Callable[[slot.Slot], slot.Slot], attesa: str
) -> None:
    c = CLASSI["slot_piccola"].caso(SEME)
    [s] = _piano(c)
    assert attesa in controllo.violazioni(c, [guasta(s)])


def test_il_controllo_vede_turni_qualifiche_e_sovrapposizioni() -> None:
    c = CLASSI["slot_piccola"].caso(SEME)
    [s] = _piano(c)

    def con(cambia: Callable[[slot.OperatoreDati], slot.OperatoreDati]) -> Caso:
        ops = tuple(cambia(o) if o.id in s.operatori else o for o in c.risorse.operatori)
        return dataclasses.replace(c, risorse=dataclasses.replace(c.risorse, operatori=ops))

    a_casa = con(lambda o: dataclasses.replace(o, segmenti=()))
    assert "fuori turno" in controllo.violazioni(a_casa, [s])
    senza = con(lambda o: dataclasses.replace(o, profilo=dataclasses.replace(o.profilo, qualifiche=())))
    assert "qualifica mancante" in controllo.violazioni(senza, [s])
    # lo stesso piano due volte, per due visite diverse: stessa persona e stesso mezzo in due posti
    altra = dataclasses.replace(c.occorrenze[0], id=u(2))
    doppio = dataclasses.replace(c, occorrenze=(*c.occorrenze, altra))
    x = dataclasses.replace(s, occorrenza=altra.id, partenza=s.partenza - timedelta(minutes=1))
    assert {"mezzo in due posti", "persona in due posti"} <= set(controllo.violazioni(doppio, [s, x]))


def test_il_controllo_vede_persone_e_mezzi_non_disponibili() -> None:
    c = CLASSI["slot_piccola"].caso(SEME)
    [s] = _piano(c)
    ore = (s.partenza - timedelta(hours=1), s.partenza + timedelta(minutes=1))

    def persone(cambia: Callable[[slot.OperatoreDati], slot.OperatoreDati]) -> Caso:
        ops = tuple(cambia(o) if o.id in s.operatori else o for o in c.risorse.operatori)
        return dataclasses.replace(c, risorse=dataclasses.replace(c.risorse, operatori=ops))

    def mezzi(**cambia: object) -> Caso:
        ms = tuple(
            dataclasses.replace(m, dati=dataclasses.replace(m.dati, **cambia)) if m.id == s.veicolo else m  # type: ignore[arg-type]
            for m in c.risorse.mezzi
        )
        return dataclasses.replace(c, risorse=dataclasses.replace(c.risorse, mezzi=ms))

    [preso] = [m.dati.occupazioni for m in c.risorse.mezzi if m.id == s.veicolo]
    for caso, attesa in (
        (persone(lambda o: dataclasses.replace(o, nella_sede=False)), "persona non disponibile"),
        (persone(lambda o: dataclasses.replace(o, profilo=dataclasses.replace(o.profilo, attivo=False))), "persona non disponibile"),
        (persone(lambda o: dataclasses.replace(o, occupazioni=(*o.occupazioni, ore))), "impegno gia preso"),
        (mezzi(sede=u(9)), "mezzo di un'altra sede"),
        (mezzi(blocchi=((ore[0], None),)), "mezzo con un fermo programmato"),
        (mezzi(occupazioni=(*preso, ore)), "impegno gia preso"),
    ):  # fmt: skip
        assert attesa in controllo.violazioni(caso, [s])
    assert "fine sbagliata" in controllo.violazioni(
        c, [dataclasses.replace(s, fine=s.fine + timedelta(minutes=1))]
    )


def test_il_controllo_vede_una_visita_confermata_piu_corta() -> None:
    for seme in range(SEME, SEME + 20):
        c = CLASSI["slot_media"].caso(seme)
        s = next((p.cambi[0] for p in risolvi(c).piani if p.cambi[0].vicine), None)
        if s is not None:
            break
    else:
        pytest.fail("nessuna visita che entra in un giro confermato")
    corta = tuple(dataclasses.replace(f, durata_s=f.durata_s - 60) for f in s.vicine)
    assert "una visita confermata ha cambiato durata o domicilio" in controllo.violazioni(
        c, [dataclasses.replace(s, vicine=corta)]
    )


def test_i_casi_hanno_persone_e_mezzi_non_disponibili() -> None:
    """Le regole qui sopra servono a qualcosa solo se i casi le mettono alla prova."""
    r = [CLASSI[n].caso(s).risorse for n in ("giornata_4", "slot_media") for s in SEMI_CALIBRAZIONE]
    ops, mezzi = [o for x in r for o in x.operatori], [m.dati for x in r for m in x.mezzi]
    assert any(not o.profilo.attivo for o in ops) and any(not o.nella_sede for o in ops)
    assert any(m.sede != r[0].sede.id for m in mezzi) and any(m.blocchi for m in mezzi)
    liberi = [o for x in r if not x.giri for o in x.operatori]
    assert any(o.occupazioni for o in liberi)


def test_un_motore_che_non_risponde_non_passa_a_vuoto(monkeypatch: pytest.MonkeyPatch) -> None:
    muto = motore.Soluzione("SEARCH_EXHAUSTED_SUBDOMAIN")
    monkeypatch.setattr(motore, "risolvi", lambda *_: muto)
    assert misura(CLASSI["giornata_4"].caso(SEME))["violazioni"] == ["nessuna proposta"]
    r = misura(CLASSI["urgenza_media"].caso(SEME))
    assert r["violazioni"] == [] and a_vuoto([r]) == ["urgenza_media"]


def test_i_risultati_consegnati_vengono_da_questi_casi() -> None:
    """Se il generatore cambia, i file in docs/m07/benchmark vanno rifatti."""
    dati = json.loads((DOCS / "corpo.json").read_text(encoding="utf-8"))
    assert dati["esito"] == "PASS"
    for n in ("giornata_4", "slot_piccola", "serie_30"):
        assert dati["impronte"][n] == impronta(CLASSI[n].caso(s) for s in SEMI_VALIDAZIONE)


def test_il_controllo_vede_un_ritardo_oltre_il_limite() -> None:
    for seme in range(SEME, SEME + 20):
        c = CLASSI["urgenza_media"].caso(seme)
        s = next((p.cambi[0] for p in risolvi(c).piani if p.cambi[0].impatti), None)
        if s is not None:
            break
    else:
        pytest.fail("nessuna urgenza che ritarda qualcuno")
    assert controllo.violazioni(c, [s]) == []
    massimo = max(x.ritardo_s for x in s.impatti) // 60
    stretta = dataclasses.replace(c.risorse.sede, ritardo_massimo_min=massimo - 1)
    severo = dataclasses.replace(c, risorse=dataclasses.replace(c.risorse, sede=stretta))
    assert "ritardo oltre il limite" in controllo.violazioni(severo, [s])
    # chi non e urgente non ritarda nessuno
    assert "una visita confermata si e spostata" in controllo.violazioni(
        dataclasses.replace(c, azione="singola"), [s]
    )


def test_il_controllo_vede_una_squadra_gia_andata_via() -> None:
    for seme in range(SEME, SEME + 20):
        c = CLASSI["urgenza_media"].caso(seme)
        s = next((p.cambi[0] for p in risolvi(c).piani if p.cambi[0].in_corso), None)
        if s is not None:
            break
    else:
        pytest.fail("nessuna urgenza affidata a una squadra gia in giro")
    assert controllo.violazioni(c, [s]) == []
    prima = max(f.fine for f in s.vicine if f.inizio < s.inizio)
    tardi = dataclasses.replace(c, adesso=prima + timedelta(minutes=1))
    assert "squadra non piu raggiungibile" in controllo.violazioni(tardi, [s])


@pytest.mark.parametrize("classe", ["assenza_media", "guasto_media"])
def test_il_controllo_vede_un_giro_lasciato_senza_dirlo(classe: str) -> None:
    c = CLASSI[classe].caso(SEME)
    [s, *_] = scenari.cerca(c.colpiti, c.risorse, c.adesso, OrologioFinto()).scenari
    assert controllo.violazioni_scenario(c, s) == []
    for g in c.colpiti:
        suoi = {v.occorrenza.id for v in g.visite}
        zitto = dataclasses.replace(
            s,
            cambi=tuple(x for x in s.cambi if x.occorrenza.id not in suoi),
            irrisolte=tuple(x for x in s.irrisolte if x[0] not in {v.id for v in g.visite}),
        )
        assert any(v.startswith("giro lasciato") for v in controllo.violazioni_scenario(c, zitto))
    for x in s.cambi:  # anche una visita sola, quando il suo giro ne ha altre
        zitto = dataclasses.replace(s, cambi=tuple(y for y in s.cambi if y is not x))
        assert controllo.violazioni_scenario(c, zitto) != []


def test_il_controllo_vede_uno_scenario_con_una_visita_estranea() -> None:
    c = CLASSI["assenza_media"].caso(SEME)
    [s, *_] = scenari.cerca(c.colpiti, c.risorse, c.adesso, OrologioFinto()).scenari
    assert controllo.violazioni_scenario(c, s) == []
    estranea = dataclasses.replace(s.cambi[0], occorrenza=dataclasses.replace(s.cambi[0].occorrenza, id=u(1)))
    falso = dataclasses.replace(s, cambi=(estranea, *s.cambi[1:]))
    assert controllo.violazioni_scenario(c, falso) == ["visite dello scenario sbagliate"]


# --- Le tabelle -------------------------------------------------------------------------------------------------------------


def test_percentili_osservati_mai_interpolati() -> None:
    valori = [float(n) for n in range(1, 21)]
    assert [percentile(valori, p) for p in (0.5, 0.95, 1.0)] == [10.0, 19.0, 20.0]
    assert percentile([3.0], 0.95) == 3.0


def test_il_costo_si_confronta_solo_a_pari_visite() -> None:
    base = {"classe": "x", "seme": 1, "urgenti": 0, "esito": "FEASIBLE", "secondi": 1.0}
    righe = [
        {**base, "strategia": "a", "servite": 3, "costo": 100},
        {**base, "strategia": "b", "servite": 3, "costo": 110},
        {**base, "strategia": "c", "servite": 2, "costo": 10},
    ]
    testo = tabella_strategie(righe).splitlines()
    assert "| x | a | 1/1 | 0 | 0,00 % (1 casi)" in testo[2]
    assert "| x | b | 0/1 | 0 | 10,00 % (1 casi)" in testo[3]
    assert "| x | c | 0/1 | 1 | non confrontabile" in testo[4]


def test_una_violazione_si_vede_nella_tabella() -> None:
    r = {**misura(CLASSI["impossibile"].caso(SEME)), "ripetizione": 0, "memoria_mb": 1, "violazioni": ["x"]}
    assert tabella_corpo([r]).endswith("| 1 |")
