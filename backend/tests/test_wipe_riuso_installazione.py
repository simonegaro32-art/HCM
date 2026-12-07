"""Riuso dell'installazione dopo il wipe confermato: prove di chiusura di W9 (W-SEC-012; DEC-46).

(a) il titolo offline della riga vecchia, presentato sulla riga nuova, non vale e non lega titoli nuovi;
(b) concorrenza fra la conferma del wipe sulla riga vecchia e il primo handshake di una sessione nuova.
API con ruolo applicativo reale (RLS forzata), PostgreSQL reale, dati sintetici.
"""

from __future__ import annotations

import threading
from typing import Any

import pytest

from tests import test_sessioni_altrui as base
from tests.account_ambiente import Azienda
from tests.test_dispositivi_altrui import HANDSHAKE, telefono
from tests.test_sessioni_altrui import UA_ANDROID, Amb, D, O, nuovo
from tests.test_wipe_remoto import ack, cancella, chiedi, righe_istanza, sessione_aperta, stato_wipe

amb = base.amb
az = base.az

pytestmark = pytest.mark.db
RIPETIZIONI = 5


def titoli_del_dispositivo(amb: Amb, az: Azienda, did: Any) -> list[tuple[Any, ...]]:
    return amb.righe(
        az, "SELECT id, revoked_at IS NOT NULL, revoked_reason FROM offline_grant WHERE device_id = %s", did
    )


def test_titolo_della_riga_vecchia_presentato_sulla_nuova_non_vale_e_non_lega_titoli(
    amb: Amb, az: Azienda
) -> None:
    _, d_nome = nuovo(amb, az, D, [az.s1, az.s2])
    o_id, o_nome = nuovo(amb, az, O, [az.s1])
    hd = amb.bearer(amb.login(az, d_nome))
    t = telefono(amb, az, o_nome)
    vecchio, titolo = t["did"], t["risposta"]["grants"][0]["id"]
    assert titoli_del_dispositivo(amb, az, vecchio), "positivo: la riga vecchia ha un titolo"
    cancella(amb, az, hd, o_id, t)
    prima_vecchia = titoli_del_dispositivo(amb, az, vecchio)
    assert all(riga[1] and riga[2] == "device" for riga in prima_vecchia)  # revocato dal wipe

    h2 = amb.bearer(amb.login(az, o_nome, UA_ANDROID))
    r = amb.client.post(
        HANDSHAKE, headers=h2, json={"app_instance_id": str(t["istanza"]), "grant_id": titolo}
    )
    # il titolo e di un altro dispositivo (la riga vecchia): 404 uniforme come uno sconosciuto, mai valido
    assert r.status_code == 404, r.text
    assert titolo not in r.text
    # il rifiuto annulla l'intera transazione: nessuna riga nuova, nessun titolo, la riga vecchia non cambia
    assert len(righe_istanza(amb, az, t["istanza"])) == 1
    assert titoli_del_dispositivo(amb, az, vecchio) == prima_vecchia
    # positivo: lo stesso handshake senza il titolo crea la riga nuova ed emette i titoli su di essa
    ok = amb.client.post(HANDSHAKE, headers=h2, json={"app_instance_id": str(t["istanza"])})
    assert ok.status_code == 200 and ok.json()["device_revoked"] is False and ok.json()["grants"]
    righe = righe_istanza(amb, az, t["istanza"])
    assert len(righe) == 2
    nuovo_id = next(x[0] for x in righe if x[1])
    emessi = {str(x[0]) for x in titoli_del_dispositivo(amb, az, nuovo_id)}
    assert emessi == {g["id"] for g in ok.json()["grants"]} and titolo not in emessi
    assert titoli_del_dispositivo(amb, az, vecchio) == prima_vecchia
    # e una volta legata la sessione alla riga nuova, il titolo vecchio resta 404 (mai valido, mai rivalutato)
    r = amb.client.post(
        HANDSHAKE, headers=h2, json={"app_instance_id": str(t["istanza"]), "grant_id": titolo}
    )
    assert r.status_code == 404 and titoli_del_dispositivo(amb, az, vecchio) == prima_vecchia
    assert len(titoli_del_dispositivo(amb, az, nuovo_id)) == len(emessi)


def test_conferma_del_wipe_e_primo_handshake_della_sessione_nuova_in_concorrenza(
    amb: Amb, az: Azienda
) -> None:
    _, d_nome = nuovo(amb, az, D, [az.s1, az.s2])
    o_id, o_nome = nuovo(amb, az, O, [az.s1])
    hd = amb.bearer(amb.login(az, d_nome))
    for _ in range(RIPETIZIONI):
        t = telefono(amb, az, o_nome)
        vecchio = t["did"]
        assert chiedi(amb, az, hd, o_id, vecchio).status_code == 200
        assert amb.client.post(
            HANDSHAKE, headers=t["h"], json={"app_instance_id": str(t["istanza"])}
        ).json()["wipe"] == "richiesto"  # fmt: skip
        corpo = amb.login(az, o_nome, UA_ANDROID)  # sessione nuova, non ancora legata a nessun dispositivo
        h2 = amb.bearer(corpo)
        barriera = threading.Barrier(2)
        esiti: dict[str, Any] = {}

        def lancia(
            nome: str, fn: Any, barriera: threading.Barrier = barriera, esiti: dict[str, Any] = esiti
        ) -> None:
            barriera.wait()
            esiti[nome] = fn()

        fili = [
            threading.Thread(target=lancia, args=("ack", lambda t=t: ack(amb, t))),
            threading.Thread(
                target=lancia,
                args=(
                    "hs",
                    lambda t=t, h2=h2: amb.client.post(
                        HANDSHAKE, headers=h2, json={"app_instance_id": str(t["istanza"])}
                    ),
                ),
            ),
        ]
        for f in fili:
            f.start()
        for f in fili:
            f.join(30)
            assert not f.is_alive(), "stallo: un thread non è terminato in 30 s"
        assert esiti["ack"].status_code == 200, esiti["ack"].text
        assert esiti["hs"].status_code == 200, esiti["hs"].text
        # la conferma e registrata una volta sola sulla riga vecchia, che e revocata e non cambia piu
        assert stato_wipe(amb, az, vecchio)[3] is not None
        righe = righe_istanza(amb, az, t["istanza"])
        assert sum(1 for x in righe if x[1]) <= 1, "mai due righe attive per l'installazione"
        legata = amb.righe(az, "SELECT device_id FROM session WHERE id = %s", corpo["session_id"])[0][0]
        if legata == vecchio:  # il primo handshake e arrivato prima della conferma: la conferma l'ha chiusa
            assert not sessione_aperta(amb, az, corpo["session_id"])
            assert esiti["hs"].json()["wipe"] == "richiesto"
        else:  # dopo la conferma: riga nuova, attiva, sessione viva, nessun wipe
            assert any(x[0] == legata and x[1] for x in righe)
            assert sessione_aperta(amb, az, corpo["session_id"])
            assert esiti["hs"].json()["wipe"] is None and esiti["hs"].json()["device_revoked"] is False
        assert not sessione_aperta(amb, az, t["sessione"])
        # in ogni ordine, un nuovo accesso converge a una riga attiva non revocata e senza wipe
        h3 = amb.bearer(amb.login(az, o_nome, UA_ANDROID))
        r = amb.client.post(HANDSHAKE, headers=h3, json={"app_instance_id": str(t["istanza"])})
        assert r.status_code == 200 and r.json()["wipe"] is None and r.json()["device_revoked"] is False
        assert sum(1 for x in righe_istanza(amb, az, t["istanza"]) if x[1]) == 1
