"""Bozze personali, viste salvate, disposizione, presenza e continuita fra Amministrativi (W-HUB-010, W-HUB-015, W-HUB-001,
W-HUB-011, W-HUB-018; CA-HUB-010-01, CA-HUB-015-01, CA-HUB-001-01, CA-HUB-018-01; TV-HUB-010/015/018; DEC-112…114).
Dati SINTETICI; orologio finto 2030-01-07."""

# ruff: noqa: E501, F401, F811 (righe lunghe; fixture riusate)
from __future__ import annotations

import threading
import uuid
from types import SimpleNamespace
from typing import Any

import psycopg
import pytest

from tests.account_ambiente import Azienda, azienda_nuova
from tests.parametri_ambiente import A, Amb, D, O
from tests.pazienti_ambiente import COGNOME, NOME, PERMESSO_PAZIENTE
from tests.pian_ambiente import GIORNO, conta, mondo, richiesta_pianificabile, se
from tests.privacy_ambiente import svuota_privacy_di_prova
from tests.variazioni_ambiente import amb, annulla_visita, az, conferma_occ

pytestmark = pytest.mark.db


def nuova(paz: Any = "", **extra: Any) -> dict[str, Any]:
    riga = {
        "k": 0, "servizio": "", "durata": "", "durataCatalogo": "", "posti": [], "attrezzature": [], "tipo": "singola", "data": GIORNO,
        "giorni": [1, 3], "inizio": "", "fineModo": "data", "fine": "", "conteggio": "", "da": "08:00", "a": "12:00", "modo": "inizio",
    }  # fmt: skip
    return {"paziente": str(paz), "priorita": "ordinaria", "scadenza": "", "righe": [{**riga, **extra}]}


def modifica(**extra: Any) -> dict[str, Any]:
    return {"inizio": f"{GIORNO}T09:30", "minuti": "45", "veicolo": "", "operatori": {}, "conducente": "", "domicilio": False, **extra}  # fmt: skip


VISTA: dict[str, Any] = {
    "label": "Da rivedere",
    "filters": {"layout": "settimana", "offset": 1, "feasibility": "da_verificare"},
    "columns": ["inizio", "paziente", "stato"],
    "sort": {"column": "paziente", "direction": "desc"},
}


def url(amb: Amb, m: SimpleNamespace, *parti: Any) -> str:
    return amb.s(m.az, m.sede, *parti)


def amministrativo(
    amb: Amb, az: Azienda, sede: uuid.UUID, ruolo: str = A
) -> tuple[uuid.UUID, dict[str, str]]:
    i, h = amb.utente(az, ruolo, [sede])
    return i, amb.sede(h, sede)


def con_visita(amb: Amb, az: Azienda) -> tuple[SimpleNamespace, SimpleNamespace]:
    m = mondo(amb, az)
    _, occ = richiesta_pianificabile(amb, m)
    return m, conferma_occ(amb, m, occ[0]["id"])


def test_bozza_salvata_ripresa_aggiornata_e_scartata(amb: Amb, az: Azienda) -> None:
    m, v = con_visita(amb, az)
    prima = conta(
        amb, az, "operator_commitment", "vehicle_commitment", "planning_proposal", "schedule_revision"
    )
    r = amb.client.post(url(amb, m, "drafts"), headers=m.h, json={"new_request": nuova(m.paz)})
    assert r.status_code == 201, r.text
    b = r.json()
    assert (b["kind"], b["version"], b["stale"], b["patient_name"]) == (
        "nuova_richiesta",
        1,
        False,
        f"{COGNOME} {NOME}",
    )
    assert r.headers["ETag"] == '"1"' and b["new_request"] == nuova(m.paz)
    corpo = {"visit_change": modifica(), "visit_id": v.id, "base_version": 1}
    x = amb.client.post(url(amb, m, "drafts"), headers=m.h, json=corpo)
    assert x.status_code == 201, x.text
    assert x.json()["visit_id"] == v.id and x.json()["agreed_start"] and x.json()["request_id"]
    doppia = amb.client.post(url(amb, m, "drafts"), headers=m.h, json=corpo)
    assert (doppia.status_code, doppia.json()["code"]) == (409, "bozza_gia_presente")
    # elenco: i nomi si leggono dal vivo e non stanno nella bozza
    voci = amb.client.get(url(amb, m, "drafts"), headers=m.h).json()["items"]
    assert [y["id"] for y in voci] == [x.json()["id"], b["id"]]
    sola = amb.client.get(url(amb, m, "drafts"), headers=m.h, params={"visit_id": v.id}).json()["items"]
    assert [y["id"] for y in sola] == [x.json()["id"]]
    assert COGNOME not in str(amb.righe(az, "SELECT body FROM personal_draft"))
    # salvataggio con versione; una seconda finestra rimasta indietro non sovrascrive
    s = amb.client.patch(
        url(amb, m, "drafts", b["id"]),
        headers={**m.h, **se("1")},
        json={"new_request": nuova(m.paz, durata="50")},
    )
    assert (
        s.status_code == 200
        and s.json()["version"] == 2
        and s.json()["new_request"]["righe"][0]["durata"] == "50"
    )
    vecchia = amb.client.patch(
        url(amb, m, "drafts", b["id"]), headers={**m.h, **se("1")}, json={"new_request": nuova()}
    )
    assert vecchia.status_code == 412
    assert (
        amb.client.patch(
            url(amb, m, "drafts", b["id"]), headers=m.h, json={"new_request": nuova()}
        ).status_code
        == 428
    )
    tipo = amb.client.patch(
        url(amb, m, "drafts", b["id"]), headers={**m.h, **se("2")}, json={"visit_change": modifica()}
    )
    assert tipo.status_code == 422
    # nessuna risorsa riservata e nessuna proposta
    assert (
        conta(amb, az, "operator_commitment", "vehicle_commitment", "planning_proposal", "schedule_revision")
        == prima
    )
    assert amb.client.delete(url(amb, m, "drafts", b["id"]), headers=m.h).status_code == 204
    assert amb.client.get(url(amb, m, "drafts", b["id"]), headers=m.h).status_code == 404
    assert amb.client.delete(url(amb, m, "drafts", b["id"]), headers=m.h).status_code == 404


def test_bozza_obsoleta_quando_la_visita_cambia(amb: Amb, az: Azienda) -> None:
    m, v = con_visita(amb, az)
    b = amb.client.post(
        url(amb, m, "drafts"),
        headers=m.h,
        json={"visit_change": modifica(), "visit_id": v.id, "base_version": 1},
    ).json()
    assert b["stale"] is False
    assert annulla_visita(amb, m, v.id).status_code == 200
    dopo = amb.client.get(url(amb, m, "drafts", b["id"]), headers=m.h).json()
    assert dopo["stale"] is True, "la bozza resta leggibile ma si sa che la visita e cambiata"


def test_nessuno_vede_le_bozze_e_le_viste_di_un_altro(amb: Amb, az: Azienda) -> None:
    """CA-HUB-010-01 / CA-HUB-018-01: due Amministrativi della stessa sede, nessun passaggio di bozze o viste."""
    m = mondo(amb, az)
    _, h1 = amministrativo(amb, az, m.sede)
    _, h2 = amministrativo(amb, az, m.sede)
    b = amb.client.post(url(amb, m, "drafts"), headers=h1, json={"new_request": nuova(m.paz)}).json()["id"]
    v = amb.client.post(url(amb, m, "saved-views"), headers=h1, json={**VISTA, "is_default": True}).json()[
        "id"
    ]
    disp = amb.client.get(url(amb, m, "dashboard-preference"), headers=h1).json()["panels"]
    disp[0]["visible"] = False
    assert (
        amb.client.put(
            url(amb, m, "dashboard-preference"), headers={**h1, **se("0")}, json={"panels": disp}
        ).status_code
        == 200
    )
    for h in (h2, m.h):  # un pari e la Direzione
        assert amb.client.get(url(amb, m, "drafts"), headers=h).json()["items"] == []
        assert amb.client.get(url(amb, m, "saved-views"), headers=h).json()["items"] == []
        assert amb.client.get(url(amb, m, "dashboard-preference"), headers=h).json()["version"] == 0
        assert amb.client.get(url(amb, m, "drafts", b), headers=h).status_code == 404
        assert (
            amb.client.patch(
                url(amb, m, "drafts", b), headers={**h, **se("1")}, json={"new_request": nuova()}
            ).status_code
            == 404
        )
        assert amb.client.delete(url(amb, m, "drafts", b), headers=h).status_code == 404
        assert (
            amb.client.patch(url(amb, m, "saved-views", v), headers={**h, **se("1")}, json=VISTA).status_code
            == 404
        )
        assert amb.client.delete(url(amb, m, "saved-views", v), headers=h).status_code == 404
    assert amb.client.get(url(amb, m, "drafts", b), headers=h1).status_code == 200


def test_stesso_autore_in_un_altra_sede_e_altra_azienda(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    b = amb.client.post(url(amb, m, "drafts"), headers=m.h, json={"new_request": nuova(m.paz)}).json()["id"]
    amb.sede(m.h, az.s2)
    assert amb.client.get(amb.s(az, az.s2, "drafts"), headers=m.h).json()["items"] == []
    assert amb.client.get(amb.s(az, az.s2, "drafts", b), headers=m.h).status_code == 404
    assert amb.client.get(url(amb, m, "drafts", b), headers=m.h).status_code == 409, (
        "sede diversa da quella attiva"
    )
    altra = azienda_nuova(amb.owner)
    _, h = amministrativo(amb, altra, altra.s1)
    assert amb.client.get(amb.s(altra, altra.s1, "drafts", b), headers=h).status_code == 404
    assert amb.client.get(url(amb, m, "drafts", b), headers=h).status_code in (403, 404)


def test_operatore_e_permesso_negato(amb: Amb, az: Azienda) -> None:
    """INT-16: l'Operatore non arriva a bozze, viste, pagina iniziale, ricerca e storia, neppure con dati malformati."""
    m = mondo(amb, az)
    _, o = amb.utente(az, O, [m.sede])
    for metodo, *parti in (
        ("get", "drafts"), ("post", "drafts"), ("get", "saved-views"), ("post", "saved-views"), ("get", "dashboard"),
        ("get", "dashboard-preference"), ("get", "search"), ("post", "edit-presence"), ("get", "visits", uuid.uuid4(), "history"),
        ("get", "drafts", uuid.uuid4()), ("delete", "saved-views", uuid.uuid4()),
    ):  # fmt: skip
        r = getattr(amb.client, metodo)(url(amb, m, *parti), headers=o)
        assert r.status_code == 403, (metodo, parti, r.status_code)


@pytest.mark.parametrize(
    "corpo",
    [
        {},
        {"new_request": {**nuova(), "nota": "chiamare la figlia"}},  # campo in piu
        {"new_request": {**nuova(), "paziente": "Rossi Maria"}},  # un nome al posto dell'id
        {"new_request": nuova(durata="mezz'ora")},
        {"new_request": {**nuova(), "righe": []}},
        {"visit_change": modifica()},  # senza visita
        {"new_request": nuova(), "visit_id": str(uuid.uuid4()), "base_version": 1},
        {
            "new_request": nuova(),
            "visit_change": modifica(),
            "visit_id": str(uuid.uuid4()),
            "base_version": 1,
        },
        {
            "visit_change": modifica(operatori={"tizio": "caio"}),
            "visit_id": str(uuid.uuid4()),
            "base_version": 1,
        },
    ],
)
def test_bozza_solo_id_numeri_e_codici(amb: Amb, az: Azienda, corpo: dict[str, Any]) -> None:
    m = mondo(amb, az)
    r = amb.client.post(url(amb, m, "drafts"), headers=m.h, json=corpo)
    assert r.status_code == 422 and "figlia" not in r.text and "Rossi" not in r.text
    assert conta(amb, az, "personal_draft") == [0]


def test_bozza_di_visita_sconosciuta_e_limite(amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch) -> None:
    m = mondo(amb, az)
    r = amb.client.post(
        url(amb, m, "drafts"),
        headers=m.h,
        json={"visit_change": modifica(), "visit_id": str(uuid.uuid4()), "base_version": 1},
    )
    assert r.status_code == 404
    monkeypatch.setattr("hcm_backend.hub_personale.BOZZE_MASSIME", 1)
    monkeypatch.setattr("hcm_backend.hub_personale.VISTE_MASSIME", 1)
    for parte, corpo in (("drafts", {"new_request": nuova()}), ("saved-views", VISTA)):
        assert amb.client.post(url(amb, m, parte), headers=m.h, json=corpo).status_code == 201
        pieno = amb.client.post(
            url(amb, m, parte),
            headers=m.h,
            json={**corpo, **({"label": "Altra"} if parte == "saved-views" else {})},
        )
        assert (pieno.status_code, pieno.json()["code"]) == (409, "limite_raggiunto")


def test_il_nome_del_paziente_segue_il_permesso(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    a, h = amministrativo(amb, az, m.sede)
    amb.client.post(url(amb, m, "drafts"), headers=h, json={"new_request": nuova(m.paz)})
    assert (
        amb.client.get(url(amb, m, "drafts"), headers=h).json()["items"][0]["patient_name"]
        == f"{COGNOME} {NOME}"
    )
    amb.nega(az, a, m.d, PERMESSO_PAZIENTE, m.sede)
    r = amb.client.get(url(amb, m, "drafts"), headers=h)
    assert r.json()["items"][0]["patient_name"] is None and COGNOME not in r.text


def test_viste_ciclo_completo(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    r = amb.client.post(url(amb, m, "saved-views"), headers=m.h, json={**VISTA, "is_default": True})
    assert r.status_code == 201, r.text
    uno = r.json()
    assert uno["filters"]["offset"] == 1 and uno["filters"]["fixed_date"] is None, (
        "data relativa, non assoluta"
    )
    due = amb.client.post(
        url(amb, m, "saved-views"), headers=m.h, json={**VISTA, "label": "Copia", "is_default": True}
    ).json()
    elenco = {v["label"]: v for v in amb.client.get(url(amb, m, "saved-views"), headers=m.h).json()["items"]}
    assert (elenco["Copia"]["is_default"], elenco["Da rivedere"]["is_default"]) == (True, False), (
        "una sola predefinita"
    )
    nome = amb.client.post(url(amb, m, "saved-views"), headers=m.h, json={**VISTA, "label": " copia "})
    assert (nome.status_code, nome.json()["code"]) == (409, "vista_nome_usato")
    # la prima ha cambiato versione quando ha perso la predefinita
    v1 = elenco["Da rivedere"]["version"]
    fissa = {**VISTA, "label": "Giugno", "filters": {"layout": "giorno", "fixed_date": GIORNO}}
    assert (
        amb.client.patch(
            url(amb, m, "saved-views", uno["id"]), headers={**m.h, **se("77")}, json=fissa
        ).status_code
        == 412
    )
    p = amb.client.patch(url(amb, m, "saved-views", uno["id"]), headers={**m.h, **se(str(v1))}, json=fissa)
    assert (
        p.status_code == 200 and p.json()["filters"]["fixed_date"] == GIORNO and p.json()["label"] == "Giugno"
    )
    rinomina = amb.client.patch(
        url(amb, m, "saved-views", uno["id"]),
        headers={**m.h, **se(str(p.json()["version"]))},
        json={**fissa, "label": "COPIA"},
    )
    assert rinomina.status_code == 409
    assert amb.client.delete(url(amb, m, "saved-views", due["id"]), headers=m.h).status_code == 204
    assert [v["label"] for v in amb.client.get(url(amb, m, "saved-views"), headers=m.h).json()["items"]] == [
        "Giugno"
    ]


@pytest.mark.parametrize(
    "cambio",
    [
        {"columns": ["inizio", "inizio"]},
        {"columns": []},
        {"columns": ["telefono"]},
        {"label": "   "},
        {"sort": {"column": "inizio", "direction": "su"}},
        {"filters": {"offset": 2, "fixed_date": GIORNO}},
        {"filters": {"testo": "Rossi"}},
        {"alerts_hidden": True},  # gli avvisi non si nascondono con una vista
    ],
)
def test_viste_valori_chiusi(amb: Amb, az: Azienda, cambio: dict[str, Any]) -> None:
    m = mondo(amb, az)
    assert (
        amb.client.post(url(amb, m, "saved-views"), headers=m.h, json={**VISTA, **cambio}).status_code == 422
    )


def test_disposizione_valida_versionata_e_senza_avvisi(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    u = url(amb, m, "dashboard-preference")
    r = amb.client.get(u, headers=m.h)
    assert r.json()["version"] == 0 and r.headers["ETag"] == '"0"'
    pannelli = r.json()["panels"]
    assert "avvisi" not in [p["panel"] for p in pannelli], (
        "gli avvisi non sono un riquadro: non si nascondono"
    )
    pannelli.reverse()
    for p in pannelli:
        p["visible"] = False
    s = amb.client.put(u, headers={**m.h, **se("0")}, json={"panels": pannelli})
    assert s.status_code == 200 and s.json()["version"] == 1 and s.json()["panels"] == pannelli
    assert amb.client.put(u, headers={**m.h, **se("0")}, json={"panels": pannelli}).status_code == 412
    assert amb.client.put(u, headers=m.h, json={"panels": pannelli}).status_code == 428
    assert amb.client.put(u, headers={**m.h, **se("1")}, json={"panels": pannelli}).json()["version"] == 2
    for sbagliati in (
        pannelli[1:],
        [*pannelli, pannelli[0]],
        [{**pannelli[0], "panel": "avvisi"}, *pannelli[1:]],
    ):
        assert amb.client.put(u, headers={**m.h, **se("2")}, json={"panels": sbagliati}).status_code == 422
    # con tutti i riquadri nascosti il quadro porta comunque gli avvisi
    q = amb.client.get(url(amb, m, "dashboard"), headers=m.h).json()
    assert {"alerts_total", "alerts"} <= set(q)


def test_salvataggi_contemporanei(amb: Amb, az: Azienda) -> None:
    """Due finestre dello stesso autore: una sola predefinita, una sola prima disposizione, nessun 500."""
    m = mondo(amb, az)
    pannelli = amb.client.get(url(amb, m, "dashboard-preference"), headers=m.h).json()["panels"]
    esiti: list[tuple[str, int]] = []
    via = threading.Barrier(6)

    def lancia(che: str, i: int) -> None:
        via.wait()
        if che == "vista":
            r = amb.client.post(
                url(amb, m, "saved-views"), headers=m.h, json={**VISTA, "label": f"V{i}", "is_default": True}
            )
        else:
            r = amb.client.put(
                url(amb, m, "dashboard-preference"), headers={**m.h, **se("0")}, json={"panels": pannelli}
            )
        esiti.append((che, r.status_code))

    fili = [threading.Thread(target=lancia, args=(c, i)) for i in range(3) for c in ("vista", "disposizione")]
    for f in fili:
        f.start()
    for f in fili:
        f.join()
    assert sorted(c for q, c in esiti if q == "vista") == [201, 201, 201]
    assert sorted(c for q, c in esiti if q == "disposizione") == [200, 412, 412]
    assert amb.righe(az, "SELECT count(*) FROM saved_view WHERE is_default")[0][0] == 1


def test_presenza_informa_scade_e_non_blocca(amb: Amb, az: Azienda) -> None:
    m, v = con_visita(amb, az)
    _, h1 = amministrativo(amb, az, m.sede)
    _, h2 = amministrativo(amb, az, m.sede)

    def presenza(h: dict[str, str], azione: str = "apri", cosa: str = v.id, tipo: str = "visita") -> Any:
        return amb.client.post(
            url(amb, m, "edit-presence"),
            headers=h,
            json={"aggregate_type": tipo, "aggregate_id": cosa, "action": azione},
        )

    r = presenza(h1)
    assert r.status_code == 200 and r.json() == {"others": [], "expires_in_s": 90}
    altri = presenza(h2).json()["others"]
    assert len(altri) == 1 and set(altri[0]) == {"account_id", "display_name", "opened_at"}
    assert len(presenza(h1).json()["others"]) == 1, "si vedono a vicenda"
    # informativa: con altri due in modifica, la Direzione annulla lo stesso
    assert annulla_visita(amb, m, v.id).status_code == 200
    assert presenza(h2, "chiudi").status_code == 200
    assert presenza(h1).json()["others"] == []
    presenza(h2)
    amb.banco.avanza(seconds=91)
    assert presenza(h1).json()["others"] == [], "chi ha chiuso il browser sparisce da solo"
    assert presenza(h1, cosa=str(uuid.uuid4())).status_code == 404
    assert presenza(h1, cosa=v.id, tipo="richiesta").status_code == 404
    assert presenza(h1, tipo="paziente").status_code == 422
    # le righe scadute non restano nemmeno se nessuno riapre lo stesso oggetto; chi rientra riparte da adesso
    amb.banco.avanza(seconds=91)
    assert presenza(h2).status_code == 200
    assert amb.righe(az, "SELECT count(*) FROM edit_presence") == [(1,)]
    # per una richiesta serve anche PER-022: negato, un id esistente non si distingue da uno inventato
    richiesta = str(amb.righe(az, "SELECT id FROM service_request")[0][0])
    assert presenza(h1, cosa=richiesta, tipo="richiesta").status_code == 200
    a3, h3 = amministrativo(amb, az, m.sede)
    amb.nega(az, a3, m.d, "operativo.richieste.creare", m.sede)
    esiti = {presenza(h3, cosa=x, tipo="richiesta").status_code for x in (richiesta, str(uuid.uuid4()))}
    assert esiti == {403}


def test_presenze_scadute_rinnovate_insieme_senza_stallo(amb: Amb, az: Azienda) -> None:
    m, v = con_visita(amb, az)
    teste = [amministrativo(amb, az, m.sede)[1] for _ in range(4)]
    corpo = {"aggregate_type": "visita", "aggregate_id": v.id, "action": "apri"}
    for _ in range(3):
        via = threading.Barrier(len(teste))
        esiti: list[int] = []

        def rinnova(h: dict[str, str], via: threading.Barrier = via, esiti: list[int] = esiti) -> None:
            via.wait()
            esiti.append(amb.client.post(url(amb, m, "edit-presence"), headers=h, json=corpo).status_code)

        fili = [threading.Thread(target=rinnova, args=(h,)) for h in teste]
        for f in fili:
            f.start()
        for f in fili:
            f.join()
        assert esiti == [200] * len(teste)
        amb.banco.avanza(seconds=91)


def test_continuita_fra_amministrativi_senza_passaggio_di_consegne(amb: Amb, az: Azienda) -> None:
    """CA-HUB-018-01, TV-HUB-018: il secondo Amministrativo trova gli stessi avvisi e lo stesso quadro del primo."""
    m, v = con_visita(amb, az)
    fermo = {
        "starts_at": f"{GIORNO}T00:00:00+02:00",
        "ends_at": f"{GIORNO}T23:00:00+02:00",
        "reason_code": "guasto",
    }
    r = amb.client.post(url(amb, m, "vehicles", m.veicolo, "unavailability"), headers=m.h, json=fermo)
    assert r.status_code == 201, r.text
    _, h1 = amministrativo(amb, az, m.sede)
    _, h2 = amministrativo(amb, az, m.sede)
    q1, q2 = (amb.client.get(url(amb, m, "dashboard"), headers=h).json() for h in (h1, h2))
    q1.pop("as_of"), q2.pop("as_of")
    assert q1 == q2 and [x["visit_id"] for x in q1["alerts"]] == [v.id], "la criticita e condivisa"
    percorsi = " ".join(amb.client.get("/openapi.json").json()["paths"]).lower()
    assert "/dashboard" in percorsi, "il controllo non e vuoto"
    for parola in ("handover", "consegn", "takeover", "shift-change"):
        assert parola not in percorsi


def test_nessun_dato_personale_in_audit_e_storico(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    amb.banco.audit.eventi.clear()
    amb.client.post(url(amb, m, "saved-views"), headers=m.h, json={**VISTA, "label": f"Visite di {COGNOME}"})
    amb.client.post(url(amb, m, "drafts"), headers=m.h, json={"new_request": nuova(m.paz)})
    r = amb.client.get(url(amb, m, "search"), headers=m.h, params={"q": COGNOME})
    assert r.status_code == 200 and COGNOME in r.text
    assert "hub.ricerca" in repr(amb.banco.audit.eventi), "PER-039: la ricerca si registra, senza il testo"
    assert COGNOME not in repr(amb.banco.audit.eventi)
    assert COGNOME not in str(amb.righe(az, "SELECT before_after_minimal FROM operational_history_event"))


def test_anonimizzare_un_account_cancella_i_suoi_dati_dell_hub(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    rid, _ = richiesta_pianificabile(amb, m)
    a, h = amministrativo(amb, az, m.sede)
    for chi in (h, m.h):
        amb.client.post(url(amb, m, "drafts"), headers=chi, json={"new_request": nuova(m.paz)})
        amb.client.post(url(amb, m, "saved-views"), headers=chi, json=VISTA)
        u = url(amb, m, "dashboard-preference")
        pannelli = amb.client.get(u, headers=chi).json()["panels"]
        assert amb.client.put(u, headers={**chi, **se("0")}, json={"panels": pannelli}).status_code == 200
        presenza = {"aggregate_type": "richiesta", "aggregate_id": rid, "action": "apri"}
        assert amb.client.post(url(amb, m, "edit-presence"), headers=chi, json=presenza).status_code == 200
    with psycopg.connect(amb.owner) as c:  # di chi e stato in Direzione e adesso non lo e piu (0072)
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        for chi_id in (a, m.d):
            c.execute(
                "INSERT INTO report_run (id, tenant_id, account_id, site_ids, question, created_at, expires_at) "
                "VALUES (gen_random_uuid(), %s, %s, %s, '{}', now(), now() + interval '1 hour')",
                (az.id, chi_id, [m.sede]),
            )
            c.execute(
                "INSERT INTO export_template (tenant_id, account_id, template_kind, label, spec, format) "
                "VALUES (%s, %s, 'direzionale', 'Mensile', '{}', 'pdf')",
                (az.id, chi_id),
            )
    ver = amb.righe(az, "SELECT version FROM account WHERE id = %s", a)[0][0]
    r = amb.client.post(
        f"/api/v1/tenants/{az.id}/accounts/{a}/anonymize",
        headers={**m.h, **se(str(ver))},
        json={"reason_code": "richiesta_interessato"},
    )
    assert r.status_code == 200, r.text
    for t in (
        "personal_draft",
        "saved_view",
        "dashboard_preference",
        "edit_presence",
        "report_run",
        "export_template",
    ):
        assert amb.righe(az, f"SELECT account_id FROM {t}") == [(m.d,)], "resta solo cio che e di altri"  # noqa: S608
    svuota_privacy_di_prova(amb.owner)
