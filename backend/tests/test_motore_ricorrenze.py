# ruff: noqa: E501 (testo lungo)
"""Visite ricorrenti nel motore e nella ricerca degli orari (W-ECO-001/002/003, W-OPT-011, W-OPT-012; CA-ECO-001-01,
CA-ECO-002-01, CA-ECO-003-01, CA-OPT-011-01, CA-OPT-012-01; CON-04, MAT-016, MAT-021, SC-03-09; DEC-133...135), senza DB.

L'oracolo prova ogni combinazione con l'aritmetica di `test_motore_oracolo` e applica la regola in due passi: il costo minimo
a pari urgenti e pari servite, poi la massima continuita delle sole ricorrenti entro la tolleranza."""

from __future__ import annotations

import dataclasses
import itertools
import random
import uuid
from collections import Counter
from collections.abc import Iterator, Sequence
from datetime import date, datetime, timedelta
from typing import Any

import pytest

from hcm_backend import giri, motore, rimedi, slot, urgenze, validatore
from hcm_backend.continuita import TOLLERANZA, riferimento
from hcm_backend.idoneita import RuoloRichiesto, copertura, posti, puo_guidare
from hcm_backend.motore import Problema, Soluzione
from hcm_backend.slot import Occorrenza, OperatoreDati, Risorse
from hcm_backend.validatore import CambioProposto
from hcm_backend.viaggi import Punto
from tests.slot_ambiente import (
    ADESSO,
    GIORNO,
    Q1,
    Q2,
    OrologioFinto,
    locale,
    mezzo,
    occorrenza,
    operatore,
    risorse,
    turno,
    u,
)
from tests.test_motore_oracolo import Uso, _istanza, _Oracolo, _partizioni

SERIE = uuid.UUID(int=5000)
VICINA = Punto(12.018, 42.0)  # un'uscita apposta costa meno della tolleranza
LONTANA = Punto(12.12, 42.0)  # un'uscita apposta costa molto piu della tolleranza


def _risolvi(occ: Sequence[Occorrenza], r: Risorse) -> Soluzione:
    return motore.risolvi(Problema(tuple(occ), r, ADESSO, insieme=True), OrologioFinto(), 1000.0)


def _una(occ: Occorrenza, r: Risorse) -> Soluzione:
    return motore.risolvi(Problema((occ,), r, ADESSO), OrologioFinto(), 1000.0)


def _ricorrente(o: Occorrenza, storia: dict[int, int] | None = None) -> Occorrenza:
    s = tuple((u(k), n) for k, n in (storia or {}).items())
    return dataclasses.replace(o, serie=SERIE, storia=s, preferiti=frozenset(k for k, _ in s))


def _con_giro(casa: Punto) -> Risorse:
    """L'operatore 1 ha gia un giro confermato alle 10 nella stessa casa; il 2 e libero. Entrare nel giro costa quasi nulla."""
    r = risorse((operatore(1), operatore(2)), (mezzo(50, "A"), mezzo(51, "B")))
    f = giri.Fermata(u(700), locale(GIORNO, 10), 1800, casa, u(701), u(702))
    p = giri.calcola((f,), r.sede)
    r = slot.con_occupazioni(r, u(50), {u(1)}, [(p.partenza, p.rientro)])
    g = giri.GiroAttivo(u(703), u(50), frozenset({u(1)}), u(1), (f,), p.partenza, p.rientro)
    return dataclasses.replace(r, giri=(g,))


def _chi(x: Soluzione) -> dict[uuid.UUID, frozenset[uuid.UUID]]:
    return {s.occorrenza: s.operatori for s in x.piani[0].cambi}


# --- criteri di accettazione ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("insieme", [False, True])
def test_ca_eco_001_la_tolleranza_vale_solo_per_la_ricorrente(insieme: bool) -> None:
    r = _con_giro(VICINA)
    singola = occorrenza(1, da=(10, 30), a=(11, 0), domicilio=VICINA, preferiti=frozenset({u(2)}))
    ricorrente = _ricorrente(singola, {2: 3})

    def primo(o: Occorrenza) -> slot.Slot:
        return (_risolvi([o], r) if insieme else _una(o, r)).piani[0].cambi[0]

    a, b = primo(singola), primo(ricorrente)
    assert a.operatori == {u(1)} and a.blocchi  # il costo prima di tutto
    assert b.operatori == {u(2)} and a.costo < b.costo <= a.costo + TOLLERANZA


@pytest.mark.parametrize("insieme", [False, True])
def test_ca_eco_002_e_opt_011_fuori_tolleranza_vince_il_costo(insieme: bool) -> None:
    r = _con_giro(LONTANA)
    o = _ricorrente(occorrenza(1, da=(10, 30), a=(11, 0), domicilio=LONTANA), {2: 3})
    x = _risolvi([o], r) if insieme else _una(o, r)
    [s] = x.piani[0].cambi
    assert s.operatori == {u(1)} and s.blocchi
    apposta = slot.uscita_sua(dataclasses.replace(o, preferiti=frozenset({u(2)})), r, s.inizio)
    assert isinstance(apposta, slot.Slot) and apposta.operatori == {u(2)}  # era possibile, ma troppo cara
    assert apposta.costo > s.costo + TOLLERANZA


def test_ca_eco_002_la_continuita_non_toglie_una_visita() -> None:
    """Due visite alla stessa ora e un operatore abituale solo: si servono tutte e due."""
    ora: dict[str, Any] = {"da": (10, 0), "a": (10, 15)}
    occ = [_ricorrente(occorrenza(n, **ora), {1: 5}) for n in (1, 2)]
    x = _risolvi(occ, risorse((operatore(1), operatore(2)), (mezzo(50, "A"), mezzo(51, "B"))))
    assert len(_chi(x)) == 2 and set().union(*_chi(x).values()) == {u(1), u(2)}


@pytest.mark.parametrize("insieme", [False, True])
def test_ca_eco_003_stesso_operatore_anche_a_un_orario_diverso(insieme: bool) -> None:
    r = risorse(
        (operatore(1, segmenti=turno(GIORNO, 8, 13)), operatore(2, segmenti=turno(GIORNO, 13, 17))),
        (mezzo(50, "A"),),
    )
    o = occorrenza(1, da=(9, 0), a=(16, 0))
    x = _risolvi([_ricorrente(o, {2: 4})], r) if insieme else _una(_ricorrente(o, {2: 4}), r)
    [s] = x.piani[0].cambi
    assert s.operatori == {u(2)} and s.inizio >= locale(GIORNO, 13)
    [t] = _una(o, r).piani[0].cambi  # senza una serie decide il costo
    assert t.operatori == {u(1)} and t.inizio < locale(GIORNO, 13)


def test_ricerca_singola_abituale_assente_passa_al_successivo() -> None:
    r = risorse(tuple(operatore(n) for n in (1, 2, 3)), (mezzo(50, "A"),))
    o = _ricorrente(occorrenza(1), {3: 5, 2: 2})
    assert _una(o, r).piani[0].cambi[0].operatori == {u(3)}  # il piu abituale, non uno qualsiasi della storia
    senza = dataclasses.replace(r, operatori=tuple(x for x in r.operatori if x.id != u(3)))
    assert _una(o, senza).piani[0].cambi[0].operatori == {u(2)}
    fermo = dataclasses.replace(r.operatori[2], segmenti=turno(GIORNO + timedelta(days=1), 8, 18))
    x = _una(o, dataclasses.replace(r, operatori=(*r.operatori[:2], fermo)))
    assert x.piani[0].cambi[0].operatori == {u(2)}
    # nessuno della storia: si serve lo stesso
    assert _una(o, risorse((operatore(1),), (mezzo(50, "A"),))).piani[0].cambi[0].operatori == {u(1)}


# --- scelta dell'operatore abituale in una serie --------------------------------------------------------------------


def _giorni(n: int) -> list[date]:
    return [GIORNO + timedelta(days=k) for k in range(n)]


def _di_turno(n: int, giorni: Sequence[date], **altro: Any) -> OperatoreDati:
    return operatore(n, segmenti=tuple(x for g in giorni for x in turno(g, 8, 18)), **altro)


def _serie(giorni: Sequence[date], storia: dict[int, int] | None = None, **altro: Any) -> list[Occorrenza]:
    return [_ricorrente(occorrenza(100 + k, giorno=g, **altro), storia) for k, g in enumerate(giorni)]


def test_serie_nuova_lo_stesso_operatore_ovunque_puo_e_un_solo_sostituto() -> None:
    g = _giorni(10)
    ops = (_di_turno(1, g[:4]), _di_turno(2, g[2:]), _di_turno(3, g), _di_turno(4, g[:5]))
    ops = (ops[0], ops[1], dataclasses.replace(ops[2], segmenti=ops[2].segmenti[:2]), ops[3])
    x = _risolvi(_serie(g), risorse(ops, (mezzo(50, "A"),)))
    chi = Counter(next(iter(s)) for s in _chi(x).values())
    assert x.classe == "OPTIMAL" and chi == {u(2): 8, u(1): 2}


def test_la_storia_pesa_quanto_le_visite_ancora_possibili() -> None:
    g = _giorni(6)
    r = risorse((_di_turno(1, g), _di_turno(2, g[:4])), (mezzo(50, "A"),))
    assert set(_chi(_risolvi(_serie(g), r)).values()) == {frozenset({u(1)})}  # 6 contro 4
    chi = Counter(next(iter(s)) for s in _chi(_risolvi(_serie(g, {2: 3}), r)).values())
    assert chi == {u(2): 4, u(1): 2}  # 6 contro 4 + 3


def test_chi_non_guida_non_e_un_abituale_se_dovrebbe_andare_da_solo() -> None:
    g = _giorni(3)
    r = risorse((_di_turno(1, g, guida=False), _di_turno(2, g)), (mezzo(50, "A"),))
    assert set(_chi(_risolvi(_serie(g, {1: 9}), r)).values()) == {frozenset({u(2)})}


@pytest.mark.parametrize("seme", range(40))
def test_scelta_contro_la_ricerca_completa(seme: int) -> None:
    """Un posto, turni casuali: il primo operatore fa tutte le visite che puo, ed e quello che ne raggiunge di piu."""
    rnd = random.Random(seme)  # noqa: S311 (seme fisso, nessuna crittografia)
    g = _giorni(8)
    di_turno = {n: [x for x in g if rnd.random() < 0.6] for n in (1, 2, 3, 4)}
    storia = {n: rnd.randrange(1, 4) for n in (1, 2, 3, 4) if rnd.random() < 0.4}
    x = _risolvi(
        _serie(g, storia), risorse(tuple(_di_turno(n, di_turno[n]) for n in di_turno), (mezzo(50, "A"),))
    )
    chi = Counter(next(iter(s)) for s in _chi(x).values()) if x.piani else Counter[uuid.UUID]()
    assert sum(chi.values()) == len({d for xs in di_turno.values() for d in xs})
    attesi, restano = Counter[uuid.UUID](), set(g)
    while any(restano & set(v) for v in di_turno.values()):
        n = min(
            (n for n in di_turno if restano & set(di_turno[n])),
            key=lambda n: (-len(restano & set(di_turno[n])) - storia.get(n, 0), -storia.get(n, 0), n),
        )
        attesi[u(n)] = len(restano & set(di_turno[n]))
        restano -= set(di_turno[n])
    assert chi == attesi


def test_squadra_di_due_i_due_abituali() -> None:
    g = _giorni(6)
    due = (RuoloRichiesto(Q1, 1), RuoloRichiesto(Q2, 1))
    ops = (
        _di_turno(1, g[:2], qualifiche=(Q1,)),
        _di_turno(2, g, qualifiche=(Q1,)),
        _di_turno(3, g[:3], qualifiche=(Q2,)),
        _di_turno(4, g, qualifiche=(Q2,)),
    )
    x = _risolvi(_serie(g, requisiti=due), risorse(ops, (mezzo(50, "A"),)))
    assert x.classe == "OPTIMAL" and set(_chi(x).values()) == {frozenset({u(2), u(4)})}


def _squadra_con_sostituti() -> tuple[list[date], tuple[RuoloRichiesto, ...], Risorse]:
    g = _giorni(10)
    ops = (
        _di_turno(1, g, qualifiche=(Q1,)),
        _di_turno(5, g[:6], qualifiche=(Q2,)),
        _di_turno(4, g[6:], qualifiche=(Q2,)),
        _di_turno(2, g[6:8], qualifiche=(Q2,)),
        _di_turno(3, g[8:9], qualifiche=(Q2,)),
    )
    return g, (RuoloRichiesto(Q1, 1), RuoloRichiesto(Q2, 1)), risorse(ops, (mezzo(50, "A"),))


def test_squadra_di_due_un_solo_sostituto_per_chi_manca() -> None:
    g, due, r = _squadra_con_sostituti()
    x = _risolvi(_serie(g, requisiti=due), r)
    chi = _chi(x)
    assert x.classe == "OPTIMAL"
    assert [chi[u(100 + k)] for k in range(10)] == [frozenset({u(1), u(5)})] * 6 + [
        frozenset({u(1), u(4)})
    ] * 4
    # anche cercando una data sola: il 5 non c'e, al suo posto chi ha piu storia, non il primo in elenco
    o = _serie(g, {1: 6, 5: 6, 4: 1}, requisiti=due)[7]
    assert set(_una(o, r).piani[0].cambi[0].operatori) == {u(1), u(4)}


def test_ricerca_interrotta_non_sostituisce_quella_gia_completa() -> None:
    """Il primo abituale manca: si ricerca per il secondo. Se il tempo finisce li, vale la prima ricerca, completa."""
    base = _con_giro(VICINA)
    r = dataclasses.replace(base, operatori=(*base.operatori, _di_turno(3, [GIORNO + timedelta(days=1)])))
    o = _ricorrente(occorrenza(1, da=(8, 30), a=(11, 0), domicilio=VICINA), {3: 5, 2: 2})

    def cerca(letture: float) -> slot.Esito:
        n = itertools.count(1)
        return slot.cerca_abituali(o, r, ADESSO, lambda: 0.0 if next(n) <= letture else 1e9, 5)

    letture = itertools.count()
    prima = slot.cerca(
        dataclasses.replace(o, preferiti=frozenset({u(3)})), r, ADESSO, lambda: 0.0 * next(letture), 5
    )
    giro = next(letture)
    piena = cerca(float("inf"))
    assert prima.classe == piena.classe == "FEASIBLE"
    interrotte = [cerca(giro + k) for k in range(1, 6)]
    assert all((e.classe, e.slot) == (prima.classe, prima.slot) for e in interrotte)


def test_senza_storia_la_tolleranza_non_si_spende_e_i_rimedi_usano_la_stessa_scelta() -> None:
    r = _con_giro(VICINA)
    o = occorrenza(1, da=(10, 30), a=(11, 0), domicilio=VICINA)
    nuova = dataclasses.replace(
        o, serie=SERIE, preferiti=frozenset({u(2)})
    )  # il 2 ha fatto un'altra prestazione della richiesta
    assert _una(nuova, r).piani[0].cambi[0].operatori == _una(o, r).piani[0].cambi[0].operatori
    tre = risorse(tuple(operatore(k) for k in (1, 2, 3)), (mezzo(50, "A"),))
    s = _ricorrente(occorrenza(1), {3: 5, 2: 1})
    assert rimedi.per_occorrenza(s, tre, ADESSO, lambda: 0.0)[0].cambio.assegnati[0][1] == u(3)


def test_riferimento_uno_per_posto_e_qualcuno_che_guida() -> None:
    profili = {o.id: o.profilo for o in (operatore(1), operatore(2), operatore(3, (Q2,)))}
    tutti = set(profili)
    due = (RuoloRichiesto(Q1, 1), RuoloRichiesto(Q2, 1))
    assert riferimento(due, GIORNO, {u(1): 9, u(2): 8, u(3): 1}, profili, tutti) == {u(1), u(3)}
    uno = (RuoloRichiesto(Q1, 1),)
    assert riferimento(uno, GIORNO, {u(1): 2, u(2): 2}, profili, tutti) == {u(1)}
    assert riferimento(uno, GIORNO, {u(3): 5, u(9): 7, u(1): 0}, profili, tutti) == frozenset()
    pari = (RuoloRichiesto(Q1, 2),)
    profili[u(4)] = operatore(4).profilo
    storia = {u(1): 9, u(2): 8, u(4): 1}
    assert riferimento(pari, GIORNO, storia, profili, tutti) == {u(1), u(2)}
    assert riferimento(pari, GIORNO, storia, profili, {u(4)}) == {u(1), u(4)}  # 1 e 2 non guidano


def test_squadra_abituale_ha_sempre_chi_guida() -> None:
    """L'1 e il 3 non guidano: l'abituale dell'altro posto e il conducente che c'e piu spesso, non quello col primo id."""
    g, due = _giorni(10), (RuoloRichiesto(Q1, 2),)
    ops = (
        _di_turno(1, g, guida=False),
        _di_turno(2, [*g[::2], g[9]]),
        _di_turno(3, g, guida=False),
        _di_turno(4, g[:9]),
    )
    x = _risolvi(_serie(g, requisiti=due), risorse(ops, (mezzo(50, "A"),)))
    assert Counter(o.int for s in _chi(x).values() for o in s) == {1: 10, 4: 9, 2: 1}


@pytest.mark.parametrize("seme", range(150))
def test_equipaggio_col_massimo_di_abituali(seme: int) -> None:
    """Squadre da 2 o 3, qualifiche doppie, chi guida e chi no: tanti preferiti quanti ne ammette la prova di ogni squadra."""
    rnd = random.Random(seme)  # noqa: S311 (seme fisso, nessuna crittografia)
    req = rnd.choice(
        [
            (RuoloRichiesto(Q1, 1), RuoloRichiesto(Q2, 1)),
            (RuoloRichiesto(Q1, 2),),
            (RuoloRichiesto(Q1, 2), RuoloRichiesto(Q2, 1)),
        ]
    )
    ops = [
        operatore(k, rnd.choice([(Q1,), (Q2,), (Q1, Q2)]), guida=rnd.random() < 0.4)
        for k in rnd.sample(range(1, 20), rnd.randrange(2, 8))
    ]
    preferiti = frozenset(o.id for o in ops if rnd.random() < 0.5)
    buone = [
        len(preferiti & {o.id for o in c})
        for c in itertools.combinations(ops, sum(x.count for x in req))
        if any(puo_guidare(o.profilo, o.autorizzato_guida) for o in c)
        and copertura(req, [o.profilo for o in c], GIORNO).completa
    ]
    e = slot._equipaggio(req, ops, GIORNO, preferiti)
    if not buone:
        assert isinstance(e, str)
        return
    assert not isinstance(e, str)
    squadra, conducente = e
    per_id = {o.id: o for o in ops}
    assert len(preferiti & set(squadra.values())) == max(buone)
    assert set(squadra) == set(posti(req)) and len(set(squadra.values())) == len(squadra)
    assert all(
        copertura((RuoloRichiesto(p.qualification_id, 1),), [per_id[x].profilo], GIORNO).completa
        for p, x in squadra.items()
    )
    assert conducente in squadra.values()
    assert puo_guidare(per_id[conducente].profilo, per_id[conducente].autorizzato_guida)


# --- oracolo dell'obiettivo ------------------------------------------------------------------------------------------


class _OracoloRicorrente(_Oracolo):
    def _uscita(self, gruppo: tuple[tuple[int, datetime], ...]) -> Iterator[tuple[int, int, Uso]]:
        """La continuita delle ricorrenti in migliaia, quella di tutte nelle unita."""
        serie = [self.occ[i] for i, _ in gruppo if self.occ[i].serie]
        for costo, tutte, uso in super()._uscita(gruppo):
            yield costo, 1000 * sum(len(uso[2] & o.preferiti) for o in serie) + tutte, uso

    def con_tolleranza(self, tolleranza: int) -> tuple[tuple[int, int, int, int], int]:
        """(urgenti, servite, -costo, continuita) della soluzione preferita e il costo minimo."""
        orari = [
            [None, *(t for k in range(96) if o.inizio_finestra <= (t := locale(GIORNO, k // 4, k % 4 * 15)) < o.fine_finestra)]
            for o in self.occ
        ]  # fmt: skip
        pari, copertura = set[tuple[int, int]](), (0, 0)
        for scelta in itertools.product(*orari):
            servite = [(i, t) for i, t in enumerate(scelta) if t is not None]
            mia = (sum(self.occ[i].urgente for i, _ in servite), len(servite))
            if mia < copertura:
                continue
            for parti in _partizioni(servite):
                modi = [self.uscita(tuple(sorted(p, key=lambda x: x[1]))) for p in parti]
                for c in itertools.product(*modi):
                    misura = (sum(x for x, _, _ in c), sum(k for _, k, _ in c))
                    if (mia > copertura or misura not in pari) and self._insieme(tuple(x for _, _, x in c)):
                        if mia > copertura:
                            pari, copertura = set(), mia
                        pari.add(misura)
        minimo = min(c for c, _ in pari)
        costo, k = min(
            (x for x in pari if x[0] <= minimo + tolleranza), key=lambda x: (-(x[1] // 1000), x[0], -x[1])
        )
        return (*copertura, -costo, k % 1000), minimo


SEMI = range(120)


def _con_serie(seme: int) -> tuple[list[Occorrenza], Risorse]:
    occ, r = _istanza(seme)
    rnd = random.Random(seme + 1)  # noqa: S311 (seme fisso, nessuna crittografia)
    return [
        dataclasses.replace(o, serie=SERIE, preferiti=o.preferiti or frozenset({u(rnd.choice([10, 11, 12]))}))
        if rnd.random() < 0.8
        else o
        for o in occ
    ], r


@pytest.fixture
def abituali_dati(monkeypatch: pytest.MonkeyPatch) -> None:
    """Gli abituali sono quelli dell'istanza: qui si prova l'obiettivo, la scelta ha le sue prove."""
    monkeypatch.setattr(motore._Insieme, "_abituali", lambda *_: None)


@pytest.mark.usefixtures("abituali_dati")
@pytest.mark.parametrize("seme", SEMI)
def test_obiettivo_delle_ricorrenti_uguale_all_enumerazione_completa(seme: int) -> None:
    occ, r = _con_serie(seme)
    x = _risolvi(occ, r)
    tolleranza = TOLLERANZA * sum(o.serie is not None for o in occ)
    if not x.piani:
        assert _Oracolo(occ, r).migliore()[1] == 0
        return
    atteso, _ = _OracoloRicorrente(occ, r).con_tolleranza(tolleranza)
    assert x.piani[0].metriche.chiave == atteso and x.classe == "OPTIMAL"
    per_id = {o.id: o for o in occ}
    assert (
        validatore.verifica(
            [CambioProposto.da_slot(per_id[s.occorrenza], s) for s in x.piani[0].cambi], r, ADESSO
        )
        == []
    )


@pytest.mark.usefixtures("abituali_dati")
def test_le_istanze_spendono_davvero_e_la_ricerca_locale_rispetta_la_tolleranza(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Controllo positivo dell'oracolo, e stesso confronto quando le visite sono troppe per il solver."""
    casi = []
    for s in SEMI:
        occ, r = _con_serie(s)
        senza = _risolvi([dataclasses.replace(o, serie=None) for o in occ], r)
        if senza.piani:
            casi.append((occ, r, senza.piani[0].metriche, _risolvi(occ, r).piani[0].metriche))
    assert (
        sum(con.costo > prima.costo and con.continuita > prima.continuita for _, _, prima, con in casi) >= 10
    )
    monkeypatch.setattr(motore, "VISITE_PER_SOLVER", 0)
    uguali = 0
    for occ, r, _, con in casi:
        x = _risolvi(occ, r)
        base = _risolvi([dataclasses.replace(o, serie=None) for o in occ], r).piani[0].metriche
        assert x.classe == "FEASIBLE" and x.metodi == ("ricerca_locale",)
        m = x.piani[0].metriche
        assert (m.urgenti, m.servite) >= (base.urgenti, base.servite)
        if (m.urgenti, m.servite) == (base.urgenti, base.servite):
            assert m.costo <= base.costo + TOLLERANZA * sum(o.serie is not None for o in occ)
        uguali += m == con
    assert uguali >= 0.9 * len(casi)


# --- orizzonte e turni non ancora caricati (CA-OPT-012-01) ----------------------------------------------------------------


def test_ca_opt_012_trenta_giorni_l_ultima_settimana_aspetta_i_turni() -> None:
    g = _giorni(30)
    r = risorse((_di_turno(1, g[:23]), _di_turno(2, g[:23])), (mezzo(50, "A"),))
    r = dataclasses.replace(r, giorni_con_turni=frozenset(g[:23]))
    occ = _serie(g)
    x = _risolvi(occ, r)
    assert set(_chi(x)) == {o.id for o in occ[:23]} and len(set(_chi(x).values())) == 1
    assert [(k.occorrenza, k.classe, set(k.codici)) for k in x.scoperte] == [
        (o.id, "DATA_UNAVAILABLE", {"turni_mancanti"}) for o in occ[23:]
    ]
    # arrivano i turni: le stesse visite si propongono
    dopo = dataclasses.replace(
        risorse((_di_turno(1, g), _di_turno(2, g)), (mezzo(50, "A"),)), giorni_con_turni=frozenset(g)
    )
    assert set(_chi(_risolvi(occ[23:], dopo))) == {o.id for o in occ[23:]}


def test_turni_mancanti_solo_se_la_sede_non_ne_ha_nessuno_quel_giorno() -> None:
    o, m = occorrenza(1), (mezzo(50, "A"),)
    vuote = risorse((), m)
    senza = _una(o, dataclasses.replace(vuote, giorni_con_turni=frozenset()))
    assert senza.classe == "DATA_UNAVAILABLE" and set(senza.codici) == {"turni_mancanti"} and senza.esaminati
    # quel giorno la sede ha turni, ma nessuno puo: si e cercato davvero
    assert (
        _una(o, dataclasses.replace(vuote, giorni_con_turni=frozenset({GIORNO}))).classe
        == "SEARCH_EXHAUSTED_SUBDOMAIN"
    )
    assert _una(o, vuote).classe == "SEARCH_EXHAUSTED_SUBDOMAIN"  # non si sa
    # un turno di notte cominciato il giorno prima basta a servirla
    notte = operatore(1, segmenti=(turno(GIORNO, 0, 12)))
    x = _una(o, dataclasses.replace(risorse((notte,), m), giorni_con_turni=frozenset()))
    assert x.classe == "FEASIBLE"
    # orari ormai passati: non sono i turni a mancare
    ieri = occorrenza(1, giorno=ADESSO.date() - timedelta(days=1))
    assert (
        _una(ieri, dataclasses.replace(vuote, giorni_con_turni=frozenset())).classe
        == "SEARCH_EXHAUSTED_SUBDOMAIN"
    )


def test_urgenza_in_un_giorno_senza_turni_aspetta() -> None:
    o = dataclasses.replace(occorrenza(1), urgente=True)
    r = dataclasses.replace(risorse((), (mezzo(50, "A"),)), giorni_con_turni=frozenset())
    e = urgenze.cerca(o, r, ADESSO, OrologioFinto())
    assert e.classe == "DATA_UNAVAILABLE" and set(e.scarti) == {"turni_mancanti"}
    assert {x.esito for x in e.livelli} == {"dati_mancanti"}
    con = dataclasses.replace(r, giorni_con_turni=frozenset({GIORNO}))
    assert urgenze.cerca(o, con, ADESSO, OrologioFinto()).classe == "SEARCH_EXHAUSTED_SUBDOMAIN"
