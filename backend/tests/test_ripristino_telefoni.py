"""Il database torna indietro mentre i telefoni lavorano senza rete (W-ARC-019, W-SEC-013; SY-10, FT-12; DEC-222; DoR M11 §7). API vera, copia
intera del database, orologio finto. Che cosa fa il telefono lo prova `mobile/test/ripristino.test.ts`. Dati SINTETICI."""

# ruff: noqa: E501, F811 (righe lunghe nei test; fixture importate)
from __future__ import annotations

from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from types import SimpleNamespace
from typing import Any

import pytest

from hcm_backend import ripristino
from tests.account_ambiente import Azienda
from tests.parametri_ambiente import Amb
from tests.pian_ambiente import conta, mondo
from tests.ripristino_ambiente import Fotografia, incidente, proprietario, svuota_ripristini_di_prova
from tests.test_agenda_api import mia, ok, persona, quando
from tests.test_giri_api import alle, fissa, istante, paziente
from tests.test_sincronizzazione_api import conflitti, fatto, giro, guarda, invia, rientra, telefono  # noqa: F401
from tests.variazioni_ambiente import amb as amb_variazioni  # noqa: F401
from tests.variazioni_ambiente import az  # noqa: F401

pytestmark = pytest.mark.db
SCRITTE = ("visit_execution_event", "visit_execution", "sync_conflict", "operational_history_event")


@pytest.fixture
def amb(amb_variazioni: Amb) -> Iterator[Amb]:
    yield amb_variazioni
    svuota_ripristini_di_prova(amb_variazioni.owner)


@pytest.fixture
def foto(amb: Amb) -> Iterator[Callable[[], Fotografia]]:
    fatte: list[Fotografia] = []

    def scatta() -> Fotografia:
        fatte.append(Fotografia(amb.owner))
        return fatte[-1]

    yield scatta
    for f in fatte:
        f.butta()


def handshake(amb: Amb, p: SimpleNamespace) -> dict[str, Any]:
    return ok(
        amb.client.post("/api/v1/me/sync/handshake", headers=p.h, json={"app_instance_id": str(p.istanza)})
    )


def test_sy_10_niente_perso_e_niente_doppio(amb: Amb, giro: SimpleNamespace, foto: Any) -> None:
    """Alle 9:10 la prima registrazione arriva; alle 9:20 e il punto; alle 9:40 ne arrivano altre due, che il ripristino cancella; una quarta
    resta sul telefono. Dopo, il telefono rimanda tutto cio che l'avviso gli dice, e il server sa dire che cosa ha gia."""
    g, p = giro, giro.p
    rientra(amb, g.m, "09:10", p)
    arrivo = fatto(p, g.a.id, "arrivo", "09:02")
    assert invia(amb, p, arrivo) == [("applied", None)]
    quando(amb, g.m, "09:20")
    punto, f = amb.banco.orologio(), foto()
    rientra(amb, g.m, "09:40", p)
    inizio, fine = fatto(p, g.a.id, "inizio", "09:05"), fatto(p, g.a.id, "fine", "09:31")
    assert invia(amb, p, inizio, fine) == [("applied", None)] * 2
    prima = conta(amb, g.az, *SCRITTE)
    in_coda = fatto(p, g.b.id, "arrivo", "09:46")  # il server e gia fermo

    quando(amb, g.m, "10:30")
    vecchie = p.h
    esito = incidente(amb.owner, f, punto, amb.banco.orologio())
    assert next(a for a in esito.aziende if a.azienda == str(g.az.id)).da_rivedere == []
    assert conta(amb, g.az, "visit_execution_event") == [1]  # persi davvero
    assert (
        amb.client.get(
            "/api/v1/me/agenda", headers=vecchie, params={"from": "2030-06-03", "to": "2030-06-03"}
        ).status_code
        == 401
    )

    rientra(amb, g.m, "10:40", p)
    avviso = handshake(amb, p)["restore"]
    assert istante(avviso["recovered_to"]) == punto and istante(avviso["reopened_at"]) == istante(
        alle("10:30")
    )
    # il telefono rimanda le confermate dell'intervallo (con il margine anche la prima), poi la sua coda
    assert invia(amb, p, arrivo, inizio, fine, in_coda) == [
        ("duplicate", None),
        ("applied", None),
        ("applied", None),
        ("applied", None),
    ]
    assert conta(amb, g.az, "visit_execution_event", "sync_conflict") == [prima[0] + 1, 0]
    x = mia(amb, p, g.a.id)
    assert x["execution_state"] == "completata"
    assert [istante(x["execution"][k]) for k in ("arrived_at", "started_at", "ended_at")] == [istante(alle(o)) for o in ("09:02", "09:05", "09:31")]  # fmt: skip
    # un secondo giro non aggiunge niente
    foto_dati = conta(amb, g.az, *SCRITTE)
    assert invia(amb, p, arrivo, inizio, fine, in_coda) == [("duplicate", None)] * 4
    assert conta(amb, g.az, *SCRITTE) == foto_dati


def test_sy_10_titolo_nato_dopo_il_punto_va_in_ufficio_e_non_si_perde(
    amb: Amb, giro: SimpleNamespace, foto: Any
) -> None:
    """Il server non ricorda piu di aver dato quel titolo: non puo applicare da solo, e non butta via. Decide l'ufficio."""
    g, p = giro, giro.p
    punto, f = amb.banco.orologio(), foto()
    nuovo = SimpleNamespace(id=p.id, h=p.h, op=p.op, visto=p.visto)
    rientra(amb, g.m, "08:50", nuovo)  # un altro telefono della stessa persona, registrato dopo il punto
    c = fatto(nuovo, g.a.id, "arrivo", "09:02")
    quando(amb, g.m, "09:30")
    incidente(amb.owner, f, punto, amb.banco.orologio())
    rientra(amb, g.m, "09:40", nuovo)
    [(esito, motivo)] = invia(amb, nuovo, c)
    assert esito == "conflict" and motivo is not None
    [aperto] = ok(conflitti(amb, g))["items"]
    assert aperto["visit_id"] == g.a.id


def test_sy_10_chi_e_stato_sospeso_dopo_il_punto_non_rientra_con_la_coda(
    amb: Amb, giro: SimpleNamespace, foto: Any
) -> None:
    g, p = giro, giro.p
    punto, f = amb.banco.orologio(), foto()
    quando(amb, g.m, "08:30")
    url = f"/api/v1/tenants/{g.az.id}/accounts/{p.id}"
    versione = amb.client.get(url, headers=g.m.h).headers["etag"]
    assert (
        amb.client.post(
            f"{url}/suspend", headers=g.m.h | {"If-Match": versione}, json={"reason_code": "prova"}
        ).status_code
        == 200
    )
    c = fatto(p, g.a.id, "arrivo", "09:02")  # fatto senza sapere della sospensione
    quando(amb, g.m, "09:30")
    incidente(amb.owner, f, punto, amb.banco.orologio())
    r = amb.client.post("/api/v1/me/sync/commands", headers=p.h, json={"commands": [c]})
    assert r.status_code == 401
    # la Direzione lo riattiva: quello che ha fatto mentre era sospeso lo guarda l'ufficio
    quando(amb, g.m, "10:00")
    versione = amb.client.get(url, headers=g.m.h).headers["etag"]
    r = amb.client.post(
        f"{url}/reactivate", headers=g.m.h | {"If-Match": versione}, json={"reason_code": "prova"}
    )
    assert r.status_code == 200, r.text
    rientra(amb, g.m, "10:10", p)
    assert [e for e, _ in invia(amb, p, c)] == ["conflict"]


def test_sy_10_il_lavoro_fatto_da_sospeso_non_vale_nemmeno_se_poi_e_stato_riattivato(
    amb: Amb, giro: SimpleNamespace, foto: Any
) -> None:
    """Sospeso alle 8:30 e riattivato alle 9:20, tutto dopo il punto: il database non ne saprebbe piu niente."""
    g, p = giro, giro.p
    punto, f = amb.banco.orologio(), foto()
    url = f"/api/v1/tenants/{g.az.id}/accounts/{p.id}"
    for ora, azione in (("08:30", "suspend"), ("09:20", "reactivate")):
        quando(amb, g.m, ora)
        versione = amb.client.get(url, headers=g.m.h).headers["etag"]
        r = amb.client.post(f"{url}/{azione}", headers=g.m.h | {"If-Match": versione}, json={"reason_code": "prova"})  # fmt: skip
        assert r.status_code == 200, r.text
    c = fatto(p, g.a.id, "arrivo", "09:02")
    quando(amb, g.m, "09:30")
    incidente(amb.owner, f, punto, amb.banco.orologio())
    quando(amb, g.m, "10:00")
    versione = amb.client.get(url, headers=g.m.h).headers["etag"]
    r = amb.client.post(f"{url}/reactivate", headers=g.m.h | {"If-Match": versione}, json={"reason_code": "prova"})  # fmt: skip
    assert r.status_code == 200, r.text
    rientra(amb, g.m, "10:10", p)
    assert [e for e, _ in invia(amb, p, c)] == ["conflict"]


def test_ft_12_guasto_lungo_si_lavora_sul_giro_noto_fino_alla_scadenza_del_titolo(
    amb: Amb, giro: SimpleNamespace, foto: Any
) -> None:
    """Il server resta fermo piu di un giorno. Cio che e stato fatto con il titolo valido entra da solo; dopo la scadenza decide l'ufficio."""
    g, p = giro, giro.p  # titolo delle 7:00, vale 24 ore
    punto, f = amb.banco.orologio(), foto()
    dentro = [
        fatto(p, g.a.id, "arrivo", "09:02"),
        fatto(p, g.a.id, "inizio", "09:05"),
        fatto(p, g.a.id, "fine", "09:31"),
    ]
    tardi = (istante(alle("07:00")) + timedelta(hours=25)).isoformat()
    fuori = fatto(p, g.b.id, "arrivo", tardi)
    domani = istante(alle("07:00")) + timedelta(hours=27)
    amb.banco.orologio.ora = domani
    incidente(amb.owner, f, punto, domani)
    nome = amb.righe(g.az, "SELECT username_normalized FROM account WHERE id = %s", p.id)[0][0]
    p.h = amb.accesso(g.az, nome)
    telefono(amb, p)
    esiti = invia(amb, p, *dentro, fuori)
    assert esiti[:3] == [("applied", None)] * 3
    assert esiti[3][0] == "conflict"
    assert conta(amb, g.az, "visit_execution_event", "sync_conflict") == [3, 1]
    with proprietario(amb.owner) as e:
        assert ripristino.esporta(e)["aziende"]  # il database riaperto si puo esportare di nuovo


def test_ft_12_dopo_il_guasto_i_telefoni_tornano_tutti_insieme(amb: Amb, az: Azienda, foto: Any) -> None:
    """Quattro squadre hanno lavorato tutta la mattina sul giro noto. Rientrano nello stesso momento e ognuna manda la sua coda due volte,
    come fa chi non ha avuto risposta: entra tutto, una volta sola, e a ciascuno solo il suo."""
    m = mondo(amb, az, veicoli=4, operatori=4)
    visite = [fissa(amb, x, "09:00") for x in (m, *(paziente(amb, m) for _ in range(3)))]
    squadre = [persona(amb, m, v.ops[0]) for v in visite]
    assert len({p.op for p in squadre}) == 4
    rientra(amb, m, "07:00", *squadre)
    for p, v in zip(squadre, visite, strict=True):
        guarda(amb, p, v)
    punto, f = amb.banco.orologio(), foto()
    code = [
        [
            fatto(p, v.id, che, ora)
            for che, ora in (("arrivo", "09:02"), ("inizio", "09:05"), ("fine", "09:31"))
        ]
        for p, v in zip(squadre, visite, strict=True)
    ]
    quando(amb, m, "12:00")
    incidente(amb.owner, f, punto, amb.banco.orologio())
    rientra(amb, m, "12:10", *squadre)
    via = Barrier(8)

    def manda(i: int) -> list[tuple[str, str | None]]:
        via.wait(timeout=30)
        return invia(amb, squadre[i % 4], *code[i % 4])

    with ThreadPoolExecutor(8) as insieme:
        esiti = list(insieme.map(manda, range(8)))
    assert all(e in (("applied", None), ("duplicate", None)) for lotto in esiti for e in lotto), esiti
    assert sum(e == ("applied", None) for lotto in esiti for e in lotto) == 12
    assert conta(amb, az, "visit_execution_event", "sync_conflict") == [12, 0]
    for p, v in zip(squadre, visite, strict=True):
        assert mia(amb, p, v.id)["execution_state"] == "completata"
