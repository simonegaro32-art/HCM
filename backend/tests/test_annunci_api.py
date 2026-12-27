"""Annunci di sede via API (W-CHT-010, W-CHT-011, W-CHT-012, W-CHT-014; CA-CHT-010-01, CA-CHT-011-01, CA-CHT-012-01, CA-CHT-014-01;
DEC-178…180; DoR M09 §6). Sessioni reali, ruolo applicativo, RLS FORCE, orologio finto del server. Dati SINTETICI."""

# ruff: noqa: E501, F811 (righe lunghe nei test; fixture importate)
from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from functools import partial
from types import SimpleNamespace
from typing import Any

import pytest

from hcm_backend import annunci
from tests.account_ambiente import azienda_nuova
from tests.parametri_ambiente import Amb, D, O
from tests.pian_ambiente import conta
from tests.test_agenda_api import codice, ok, quando
from tests.test_conflitti_api import impronta
from tests.test_giri_api import alle, istante
from tests.test_messaggi_api import base, disattiva, rientro, trasferito, ufficio  # noqa: F401
from tests.test_sincronizzazione_api import giro  # noqa: F401
from tests.variazioni_ambiente import amb, az  # noqa: F401

pytestmark = pytest.mark.db
MIEI = "/api/v1/me/announcements"


def oggi(piu: int = 0) -> str:
    return str((istante(alle("08:00")) + timedelta(days=piu)).date())


def pubblica(amb: Amb, m: SimpleNamespace, u: SimpleNamespace, titolo: str = "Riunione", **x: Any) -> Any:
    corpo = {"title": titolo, "body": "Giovedi alle 15", "client_announcement_id": str(uuid.uuid4()), **x}
    return amb.client.post(amb.s(m.az, m.sede, "announcements"), headers=u.h, json=corpo)


def elenco(amb: Amb, m: SimpleNamespace, u: SimpleNamespace, **q: Any) -> dict[str, Any]:
    return ok(amb.client.get(amb.s(m.az, m.sede, "announcements"), headers=u.h, params=q))


def archivia(amb: Amb, m: SimpleNamespace, u: SimpleNamespace, i: str, versione: int = 1) -> Any:
    return amb.client.post(
        amb.s(m.az, m.sede, "announcements", i, "archive"), headers=u.h, json={"observed_version": versione}
    )


def aperture(amb: Amb, m: SimpleNamespace, u: SimpleNamespace, i: str) -> Any:
    return amb.client.get(amb.s(m.az, m.sede, "announcements", i, "views"), headers=u.h)


def miei(amb: Amb, p: SimpleNamespace, **q: Any) -> dict[str, Any]:
    return ok(amb.client.get(MIEI, headers=p.h, params=q))


def apre(amb: Amb, p: SimpleNamespace, i: str, ora: str) -> Any:
    return amb.client.post(f"{MIEI}/{i}/view", headers=p.h, json={"opened_at": alle(ora)})


def ids(x: dict[str, Any]) -> list[str]:
    return [v["id"] for v in x["items"]]


# --- pubblicare e leggere -----------------------------------------------------------------------------------------------


def test_ca_cht_010_tutti_gli_operatori_della_sede_leggono_e_nessuno_risponde(
    amb: Amb, base: SimpleNamespace, caplog: Any, capsys: Any
) -> None:
    b = base
    capsys.readouterr()
    with caplog.at_level(logging.DEBUG):
        v = ok(
            pubblica(
                amb, b.m, b.anna, "  Riunione \n di sede ", body=" TESTORISERVATO\r\nportate il tesserino "
            )
        )
    assert (v["title"], v["body"]) == ("Riunione di sede", "TESTORISERVATO\nportate il tesserino")
    assert (v["version"], v["archived_at"], v["expires_at"], v["expired"]) == (1, None, None, False)
    assert (v["opened_count"], v["not_opened_count"]) == (0, 2)
    assert "TESTORISERVATO" not in caplog.text + capsys.readouterr().out
    tracce = amb.righe(
        b.az,
        "SELECT row_to_json(e)::text FROM security_audit_event e WHERE action_code = %s",
        annunci.A_PUBBLICA,
    )
    assert len(tracce) == 1 and "TESTORISERVATO" not in tracce[0][0] and "Riunione" not in tracce[0][0]
    for p in (b.p, b.q):
        x = miei(amb, p)
        [a] = x["items"]
        assert x["unread_count"] == 1 and x["site"]["site_id"] == str(b.m.sede) and not x["has_more"]
        assert a["title"] == "Riunione di sede" and a["opened_at"] is None and "body" not in a
        t = ok(amb.client.get(f"{MIEI}/{a['id']}", headers=p.h))
        assert t["body"] == v["body"] and t["author_name"] == v["author_name"]
        # l'operatore non pubblica, non archivia, non vede chi ha aperto, non risponde
        assert pubblica(amb, b.m, p).status_code in (403, 404)
        assert archivia(amb, b.m, p, v["id"]).status_code in (403, 404)
        assert aperture(amb, b.m, p, v["id"]).status_code in (403, 404)
        for metodo in ("POST", "PUT", "PATCH", "DELETE"):
            assert (
                amb.client.request(metodo, f"{MIEI}/{v['id']}", headers=p.h, json={"body": "ok"}).status_code
                == 405
            )
    assert miei(amb, b.p)["unread_count"] == 1  # leggere il testo in anticipo non e aprirlo
    # l'altra persona dell'ufficio vede lo stesso annuncio; nessuna rotta per cambiarlo
    e = elenco(amb, b.m, b.bruno)
    assert ids(e) == [v["id"]] and e["can_publish"] and e["can_see_views"]
    u = amb.s(b.az, b.m.sede, "announcements", v["id"])
    assert amb.client.patch(u, headers=b.anna.h, json={"title": "x"}).status_code in (404, 405)


def test_pubblicare_due_volte_e_dati_non_validi(amb: Amb, base: SimpleNamespace) -> None:
    b, cid = base, str(uuid.uuid4())
    with ThreadPoolExecutor(3) as pool:
        r = list(
            pool.map(
                lambda _: ok(pubblica(amb, b.m, b.anna, client_announcement_id=cid, last_day=oggi())),
                range(3),
            )
        )
    assert len({x["id"] for x in r}) == 1 and conta(amb, b.az, "announcement") == [1]
    for diverso in ({"titolo": "Altro"}, {"body": "altro"}, {"last_day": oggi(1)}, {"last_day": None}):
        x: dict[str, Any] = {"client_announcement_id": cid, "last_day": oggi(), **diverso}
        assert codice(pubblica(amb, b.m, b.anna, **x)) == "evento_duplicato"
    for storto in (
        {"titolo": "  "}, {"titolo": "x" * 121}, {"body": ""}, {"body": "x" * 4001}, {"body": "a\x00b"}, {"last_day": oggi(-1)},
        {"last_day": oggi(367)}, {"last_day": "9999-12-31"}, {"last_day": "domani"}, {"site_id": str(b.m.sede)},
    ):  # fmt: skip
        assert pubblica(amb, b.m, b.anna, **storto).status_code == 422, storto
    ok(pubblica(amb, b.m, b.anna, body="x" * 4000, last_day=oggi(366)))
    assert conta(amb, b.az, "announcement") == [2]
    # l'id di un invio e di chi pubblica: un collega puo averlo uguale, lo stesso autore no, nemmeno in un'altra sede
    # anche a cavallo del cambio dell'ora finisce a mezzanotte della sede
    inverno = f"{oggi()[:4]}-12-24"
    assert istante(ok(pubblica(amb, b.m, b.bruno, "Inverno", last_day=inverno))["expires_at"]) == istante(
        f"{inverno}T23:00:00Z"
    )
    ok(pubblica(amb, b.m, b.bruno, client_announcement_id=cid))
    ok(pubblica(amb, b.m, b.m, client_announcement_id=cid))
    amb.sede(b.m.h, b.az.s2)
    m2 = SimpleNamespace(az=b.az, sede=b.az.s2)
    assert codice(pubblica(amb, m2, b.m, client_announcement_id=cid)) == "evento_duplicato"


def test_oltre_il_limite_si_archivia_prima(
    amb: Amb, base: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    b = base
    monkeypatch.setattr(annunci, "ATTIVI_MASSIMI", 1)
    x: dict[str, Any] = {"client_announcement_id": str(uuid.uuid4()), "last_day": oggi()}
    uno = ok(pubblica(amb, b.m, b.anna, **x))
    assert ok(pubblica(amb, b.m, b.anna, **x))["id"] == uno["id"]  # risposta persa: era gia uscito
    ok(archivia(amb, b.m, b.anna, uno["id"]))
    r = ok(pubblica(amb, b.m, b.anna, **x))
    assert r["id"] == uno["id"] and r["archived_at"]
    monkeypatch.setattr(annunci, "ATTIVI_MASSIMI", 2)
    with ThreadPoolExecutor(4) as pool:
        stati = sorted(r.status_code for r in pool.map(lambda _: pubblica(amb, b.m, b.anna), range(4)))
    assert stati == [200, 200, 409, 409]
    assert codice(pubblica(amb, b.m, b.bruno)) == "troppi_annunci_attivi"
    ok(archivia(amb, b.m, b.bruno, ids(elenco(amb, b.m, b.bruno))[0]))
    ok(pubblica(amb, b.m, b.bruno))


# --- aperture -----------------------------------------------------------------------------------------------------------


def test_ca_cht_011_una_sola_apertura_anche_senza_rete_e_da_due_telefoni(
    amb: Amb, base: SimpleNamespace
) -> None:
    b = base
    i = ok(pubblica(amb, b.m, b.anna))["id"]
    rientro(amb, b, "12:00")
    with ThreadPoolExecutor(3) as pool:
        assert {r.status_code for r in pool.map(lambda _: apre(amb, b.p, i, "12:00"), range(3))} == {204}
    x = miei(amb, b.p)
    assert x["unread_count"] == 0 and istante(x["items"][0]["opened_at"]) == istante(alle("12:00"))
    # l'altro telefono era senza rete e lo aveva aperto prima: vale la prima volta
    rientro(amb, b, "13:00")
    assert apre(amb, b.p, i, "10:00").status_code == 204
    assert apre(amb, b.p, i, "11:00").status_code == 204
    v = ok(aperture(amb, b.m, b.anna, i))
    [a] = v["items"]
    assert (v["opened_count"], v["not_opened_count"]) == (1, 1)
    assert istante(a["first_opened_at"]) == istante(alle("10:00")) and istante(a["received_at"]) == istante(
        alle("13:00")
    )
    assert set(a) == {"operator_name", "first_opened_at", "received_at"}  # niente che dica «capito»
    # orologio sbagliato: mai prima della pubblicazione, mai nel futuro
    assert apre(amb, b.q, i, "06:00").status_code == 204
    assert istante(miei(amb, b.q)["items"][0]["opened_at"]) == istante(alle("08:00"))
    nomi = [
        amb.righe(
            b.az,
            "SELECT o.last_name || ' ' || o.first_name FROM operator o JOIN account w ON w.operator_id = o.id WHERE w.id = %s",
            p.id,
        )[0][0]
        for p in (b.q, b.p)
    ]
    assert [x["operator_name"] for x in ok(aperture(amb, b.m, b.anna, i))["items"]] == nomi
    j = ok(pubblica(amb, b.m, b.anna, "Secondo"))["id"]
    assert apre(amb, b.q, j, "18:00").status_code == 204
    assert istante(miei(amb, b.q)["items"][0]["opened_at"]) == istante(alle("13:00"))
    e = {v["id"]: (v["opened_count"], v["not_opened_count"]) for v in elenco(amb, b.m, b.anna)["items"]}
    assert e == {i: (2, 0), j: (1, 1)}
    assert apre(amb, b.p, str(uuid.uuid4()), "12:00").status_code == 404
    assert (
        amb.client.post(
            f"{MIEI}/{i}/view", headers=b.p.h, json={"opened_at": "2026-12-14T10:00:00"}
        ).status_code
        == 422
    )
    for assurda in ("0001-01-01T00:00:00+01:00", "9999-12-31T23:00:00-05:00"):
        r = amb.client.post(f"{MIEI}/{i}/view", headers=b.p.h, json={"opened_at": assurda})
        assert r.status_code == 422
    # chi non lavora piu li non si conta fra chi manca; quello che aveva aperto resta
    disattiva(amb, b, b.p.id)
    e = {v["id"]: (v["opened_count"], v["not_opened_count"]) for v in elenco(amb, b.m, b.anna)["items"]}
    assert e == {i: (2, 0), j: (1, 0)}


# --- archivio -----------------------------------------------------------------------------------------------------------


def test_ca_cht_012_alla_scadenza_si_archivia_solo_quello_che_scade(amb: Amb, base: SimpleNamespace) -> None:
    b = base
    scade_il, cid = oggi(), str(uuid.uuid4())
    scade = ok(pubblica(amb, b.m, b.anna, "Scade", last_day=scade_il, client_announcement_id=cid))
    resta = ok(pubblica(amb, b.m, b.anna, "Resta"))
    fine = istante(scade["expires_at"])
    assert fine == istante(alle("00:00")) + timedelta(days=1)  # mezzanotte della sede, non di Londra
    assert set(ids(elenco(amb, b.m, b.anna))) == {scade["id"], resta["id"]}
    amb.banco.orologio.ora = fine - timedelta(seconds=1)
    for u in (b.anna, b.p):
        nome = amb.righe(b.az, "SELECT username_normalized FROM account WHERE id = %s", u.id)[0][0]
        u.h = amb.accesso(b.az, nome)
    amb.sede(b.anna.h, b.m.sede)
    assert len(ids(elenco(amb, b.m, b.anna))) == len(ids(miei(amb, b.p))) == 2
    amb.banco.orologio.ora = fine
    assert ids(elenco(amb, b.m, b.anna)) == ids(miei(amb, b.p)) == [resta["id"]]
    assert miei(amb, b.p)["unread_count"] == 1
    [x] = elenco(amb, b.m, b.anna, state="archiviati")["items"]
    assert x["id"] == scade["id"] and x["expired"] and istante(x["archived_at"]) == fine and x["body"]
    assert x["not_opened_count"] is None and x["opened_count"] == 0
    assert codice(archivia(amb, b.m, b.anna, scade["id"])) == "annuncio_gia_archiviato"
    # riprovare dopo mezzanotte un invio gia riuscito ridice quello, non «giorno passato»
    di_nuovo = pubblica(amb, b.m, b.anna, "Scade", last_day=scade_il, client_announcement_id=cid)
    assert ok(di_nuovo)["id"] == scade["id"]
    # l'operatore lo legge ancora, e la prima apertura conta
    assert ids(miei(amb, b.p, state="archiviati")) == [scade["id"]]
    assert ok(amb.client.get(f"{MIEI}/{scade['id']}", headers=b.p.h))["body"]
    r = amb.client.post(f"{MIEI}/{scade['id']}/view", headers=b.p.h, json={"opened_at": fine.isoformat()})
    assert r.status_code == 204 and ok(aperture(amb, b.m, b.anna, scade["id"]))["opened_count"] == 1
    # a mano, una volta sola; nulla si cancella
    amb.banco.orologio.ora = fine + timedelta(minutes=5)
    assert codice(archivia(amb, b.m, b.anna, resta["id"], 2)) == "annuncio_gia_archiviato"
    y = ok(archivia(amb, b.m, b.anna, resta["id"]))
    assert y["version"] == 2 and not y["expired"] and y["archived_at"]
    assert codice(archivia(amb, b.m, b.anna, resta["id"], 2)) == "annuncio_gia_archiviato"
    assert ids(elenco(amb, b.m, b.anna)) == [] and conta(amb, b.az, "announcement") == [2]
    tracce = amb.righe(
        b.az,
        "SELECT outcome, target_type, row_to_json(e)::text FROM security_audit_event e WHERE action_code = %s",
        annunci.A_ARCHIVIA,
    )
    assert [t[0] for t in tracce].count("consentito") == 1 and {t[1] for t in tracce} == {annunci.TIPO}
    assert not any("Resta" in t[2] or "Giovedi" in t[2] for t in tracce)
    assert ids(elenco(amb, b.m, b.anna, state="archiviati")) == [resta["id"], scade["id"]]


def test_archivio_a_pagine(amb: Amb, base: SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    b = base
    monkeypatch.setattr(annunci, "PAGINA", 2)
    tutti = []
    for n in range(7):  # gli ultimi due archiviati nello stesso istante: l'ordine resta stabile
        amb.banco.orologio.ora += timedelta(minutes=n < 6)
        i = ok(pubblica(amb, b.m, b.anna, f"N{n}"))["id"]
        ok(archivia(amb, b.m, b.anna, i))
        tutti.append(i)
    attesi = sorted(tutti[5:], reverse=True) + tutti[4::-1]
    dall_hub: Callable[..., dict[str, Any]] = partial(elenco, amb, b.m, b.anna)
    for leggi in (dall_hub, partial(miei, amb, b.p)):
        visti: list[str] = []
        altri = True
        while altri:
            x = leggi(state="archiviati", **({"before": visti[-1]} if visti else {}))
            visti += ids(x)
            altri = x["has_more"]
        assert visti == attesi
        assert ids(leggi(state="archiviati", before=str(uuid.uuid4()))) == []


# --- sede, permessi e isolamento -----------------------------------------------------------------------------------------


def test_ca_cht_014_durante_un_trasferimento(amb: Amb, base: SimpleNamespace) -> None:
    b = base
    m2 = SimpleNamespace(az=b.az, sede=b.az.s2)
    carla = ufficio(amb, m2)
    uno, altro = (
        ok(pubblica(amb, b.m, b.anna, "Prima sede"))["id"],
        ok(pubblica(amb, b.m, b.anna, "Mai aperto"))["id"],
    )
    due = ok(pubblica(amb, m2, carla, "Seconda sede"))["id"]
    assert set(ids(miei(amb, b.p))) == {uno, altro}
    trasferito(amb, b, "09:00", "14:00")
    rientro(amb, b, "10:00")
    x = miei(amb, b.p)
    assert ids(x) == [due] and x["site"]["site_id"] == str(b.az.s2)
    assert amb.client.get(f"{MIEI}/{uno}", headers=b.p.h).status_code == 404
    # aperto senza rete quando era ancora li: si registra; aperto dopo essere partito no
    assert apre(amb, b.p, uno, "08:30").status_code == 204
    assert apre(amb, b.p, altro, "09:30").status_code == 404
    assert apre(amb, b.p, due, "08:30").status_code == 404
    # pubblicato quando era gia via: un'ora del telefono precedente alla pubblicazione non lo fa risultare aperto
    dopo = ok(pubblica(amb, b.m, b.bruno, "Quando era via"))["id"]
    assert apre(amb, b.p, dopo, "08:30").status_code == 404
    ok(archivia(amb, b.m, b.bruno, dopo))
    v = {y["id"]: (y["opened_count"], y["not_opened_count"]) for y in elenco(amb, b.m, b.anna)["items"]}
    assert v == {uno: (1, 1), altro: (0, 1)}  # si conta chi lavora qui adesso
    # le due sedi non si vedono fra loro
    quando(amb, b.m, "10:00", carla)
    amb.sede(carla.h, b.az.s2)
    assert ids(elenco(amb, m2, carla)) == [due]
    assert archivia(amb, m2, carla, uno).status_code == aperture(amb, m2, carla, uno).status_code == 404
    rientro(amb, b, "15:00")
    assert set(ids(miei(amb, b.p))) == {uno, altro}
    assert amb.client.get(f"{MIEI}/{due}", headers=b.p.h).status_code == 404
    # tornato, il telefono racconta le aperture fatte la senza rete; non ne inventa qui mentre era via
    assert apre(amb, b.p, due, "11:00").status_code == 204
    assert apre(amb, b.p, altro, "11:00").status_code == 404


def test_permessi_separati_ruoli_e_altra_azienda(amb: Amb, base: SimpleNamespace) -> None:
    b, s = base, base.m.sede
    i = ok(pubblica(amb, b.m, b.m))["id"]  # la Direzione
    amb.nega(b.az, b.anna.id, b.m.d, annunci.CH_APERTURE, s)
    [v] = elenco(amb, b.m, b.anna)["items"]
    assert v["opened_count"] is None and v["not_opened_count"] is None
    assert aperture(amb, b.m, b.anna, i).status_code == 403
    amb.nega(b.az, b.anna.id, b.m.d, annunci.CH_PUBBLICA, s)
    assert not elenco(amb, b.m, b.anna)["can_publish"]
    assert pubblica(amb, b.m, b.anna).status_code == archivia(amb, b.m, b.anna, i).status_code == 403
    amb.nega(b.az, b.anna.id, b.m.d, annunci.CH_LEGGI, s)
    assert amb.client.get(amb.s(b.az, s, "announcements"), headers=b.anna.h).status_code == 403
    # all'operatore senza il permesso l'annuncio non arriva, e l'ufficio non lo conta fra chi deve aprirlo
    amb.nega(b.az, b.p.id, b.m.d, annunci.CH_LEGGI, None)
    assert amb.client.get(MIEI, headers=b.p.h).status_code == 403
    assert amb.client.get(f"{MIEI}/{i}", headers=b.p.h).status_code == 403
    assert apre(amb, b.p, i, "08:00").status_code in (403, 404)
    assert elenco(amb, b.m, b.bruno)["items"][0]["not_opened_count"] == 1
    # ruoli e azienda
    assert amb.client.get(MIEI, headers=b.m.h).status_code == 403
    assert apre(amb, b.m, i, "08:00").status_code == 403
    _, h = amb.utente(b.az, O, [s])  # accesso non collegato a un operatore
    x = ok(amb.client.get(MIEI, headers=h))
    assert x["site"] is None and x["items"] == []
    assert amb.client.get(f"{MIEI}/{i}", headers=h).status_code == 404
    assert (
        amb.client.post(f"{MIEI}/{i}/view", headers=h, json={"opened_at": alle("08:00")}).status_code == 404
    )
    altra = azienda_nuova(amb.owner)
    _, h = amb.utente(altra, D, [altra.s1])
    amb.sede(h, altra.s1)
    assert amb.client.get(amb.s(b.az, s, "announcements"), headers=h).status_code in (403, 404)
    assert ok(amb.client.get(amb.s(altra, altra.s1, "announcements"), headers=h))["items"] == []
    r = amb.client.post(
        amb.s(altra, altra.s1, "announcements", i, "archive"), headers=h, json={"observed_version": 1}
    )
    assert r.status_code == 404
    assert amb.client.get(amb.s(altra, altra.s1, "announcements", i, "views"), headers=h).status_code == 404


def test_un_annuncio_non_tocca_visite_e_pianificazione(amb: Amb, giro: SimpleNamespace) -> None:
    g = giro
    u = ufficio(amb, SimpleNamespace(az=g.az, sede=g.m.sede))
    prima, conti = impronta(amb, g.az), conta(amb, g.az, "notification", "tec_job", "tec_outbox")
    i = ok(pubblica(amb, SimpleNamespace(az=g.az, sede=g.m.sede), u))["id"]
    assert apre(amb, g.p, i, "06:55").status_code == 204
    assert impronta(amb, g.az) == prima and conta(amb, g.az, "notification", "tec_job", "tec_outbox") == conti
