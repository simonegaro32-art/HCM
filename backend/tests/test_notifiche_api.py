"""Centro avvisi via API (W-LIF-006, W-HUB-004, W-HUB-017, W-APP-008; CA-LIF-006-01, CA-HUB-004-01, CA-HUB-017-01, CA-APP-008-01;
DEC-161, DEC-162; DoR M08 §8). Sessioni reali, ruolo applicativo, RLS FORCE. Dati SINTETICI."""

# ruff: noqa: E501, F811 (righe lunghe nei test; fixture importate)
from __future__ import annotations

import importlib
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import psycopg
import pytest

from hcm_backend import notifiche, trasferimenti
from tests.account_ambiente import Azienda, azienda_nuova
from tests.parametri_ambiente import A, Amb, D
from tests.pian_ambiente import mondo, richiesta_pianificabile
from tests.test_agenda_api import codice, mia, ok, persona, quando, registra
from tests.test_conflitti_api import leggi
from tests.test_giri_api import alle, fissa, istante, tre
from tests.test_modifiche_api import altro_operatore, anteprima, applica, posti
from tests.test_note_visita_api import scrivi
from tests.test_passaggi_api import salva
from tests.test_rettifiche_api import riapri
from tests.test_ritardi_giro_api import ritardo
from tests.test_scenari_api import assente, fermo
from tests.test_sincronizzazione_api import controlla, fatto, giro, invia, rientra  # noqa: F401
from tests.test_trasferimento_richieste_api import prendi, trasferisci
from tests.variazioni_ambiente import amb, annulla_visita, az, dettaglio  # noqa: F401
from tests.visite_ambiente import come

pytestmark = pytest.mark.db


def centro(amb: Amb, m: SimpleNamespace, h: Any = None, **q: Any) -> dict[str, Any]:
    return ok(amb.client.get(amb.t(m.az, "notifications"), headers=h or m.h, params=q))


def leggi_avviso(amb: Amb, m: SimpleNamespace, x: dict[str, Any], h: Any = None) -> Any:
    return amb.client.post(
        amb.t(m.az, "notifications", x["id"], "read"), headers=h or m.h, json={"last_at": x["last_at"]}
    )


def risolvi(amb: Amb, m: SimpleNamespace, i: str, h: Any = None) -> Any:
    return amb.client.post(amb.s(m.az, m.sede, "notifications", i, "resolve"), headers=h or m.h)


def miei(amb: Amb, p: SimpleNamespace) -> dict[str, Any]:
    return ok(amb.client.get("/api/v1/me/notifications", headers=p.h))


def mio_letto(amb: Amb, p: SimpleNamespace, x: dict[str, Any], quando_: str | None = None) -> Any:
    return amb.client.post(
        f"/api/v1/me/notifications/{x['id']}/read", headers=p.h, json={"last_at": quando_ or x["last_at"]}
    )


def codici(x: dict[str, Any]) -> list[str]:
    return [v["code"] for v in x["items"]]


def sposta(amb: Amb, m: SimpleNamespace, v: SimpleNamespace, ora: str) -> None:
    p = anteprima(amb, m, visit_id=v.id, start=alle(ora))
    r = applica(amb, m, p, verificata=True)
    assert r.status_code == 200, r.text


def passa_a(amb: Amb, m: SimpleNamespace, v: SimpleNamespace, op: str) -> None:
    libero = str(
        amb.righe(m.az, "SELECT id FROM vehicle WHERE site_id = %s AND id <> %s", m.sede, v.veicolo)[0][0]
    )
    p = anteprima(amb, m, visit_id=v.id, assignments=posti(v.cambio, op), vehicle_id=libero)
    r = applica(amb, m, p)
    assert r.status_code == 200, r.text


def annulla(amb: Amb, m: SimpleNamespace, v: SimpleNamespace) -> None:
    r = annulla_visita(amb, m, v.id, versione=leggi(amb, m, v)["version"])
    assert r.status_code == 200, r.text


def rinasce(amb: Amb, m: SimpleNamespace, categoria: str) -> None:
    """Come al passaggio a 0063: cio che e gia aperto entra nel centro avvisi, uguale a come sarebbe nato."""

    def aperti() -> list[Any]:
        return amb.righe(
            m.az,
            "SELECT site_id, code, dedup_key, cause_code, visit_id, subject_operator_id, subject_vehicle_id, request_id FROM notification "
            "WHERE state = 'aperto' AND operator_id IS NULL AND category = %s ORDER BY dedup_key",
            categoria,
        )

    prima = aperti()
    with psycopg.connect(amb.owner) as k:
        k.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(m.az.id),))
        k.execute(
            "UPDATE notification SET state = 'risolto', resolved_at = clock_timestamp() WHERE state = 'aperto' AND operator_id IS NULL"
        )
        k.execute(importlib.import_module("hcm_backend.migrations.versions.0063_avvisi").GIA_APERTI)
        k.commit()
    assert prima and aperti() == prima


# --- hub ---------------------------------------------------------------------------------------------------------------


def test_ca_lif_006_un_mezzo_fermo_fa_un_solo_avviso_che_resta_dopo_la_lettura(amb: Amb, az: Azienda) -> None:
    m, visite = tre(amb, az)
    assert centro(amb, m)["items"] == []
    assert fermo(amb, m, str(m.veicolo)).status_code == 201
    x = centro(amb, m)
    [n] = [v for v in x["items"] if v["cause_code"] == "fermo_dopo_conferma"]
    # raggruppate: un avviso per il mezzo, con le tre visite dalla prima
    assert n["category"] == "conflitto" and n["count"] == 3 and n["vehicle_id"] == str(m.veicolo)
    assert [v["visit_id"] for v in n["visits"]] == [v.id for v in visite]
    assert n["severity"] == "importante" and not n["can_resolve"] and n["vehicle_code"]
    rinasce(amb, m, "conflitto")
    x = centro(amb, m)
    [n] = [v for v in x["items"] if v["cause_code"] == "fermo_dopo_conferma"]
    assert x["unread_count"] == x["open_count"] == len(x["items"])
    # leggere non risolve: resta, solo non e piu da leggere
    assert leggi_avviso(amb, m, n).status_code == 204
    y = centro(amb, m)
    assert [v["read"] for v in y["items"] if v["id"] == n["id"]] == [True]
    assert y["open_count"] == x["open_count"] and y["unread_count"] == x["unread_count"] - 1
    assert n["id"] not in {v["id"] for v in centro(amb, m, unread=True)["items"]}
    # chi non l'ha letto lo vede ancora da leggere; a mano non si chiude
    _, h2 = amb.utente(az, A, [m.sede])
    assert [v["read"] for v in centro(amb, m, h2)["items"] if v["id"] == n["id"]] == [False]
    assert codice(risolvi(amb, m, n["id"])) == "avviso_si_chiude_da_solo"
    # sistemata una visita ne restano due; sistemate tutte si chiude da solo
    annulla(amb, m, visite[0])
    [n] = [v for v in centro(amb, m)["items"] if v["id"] == n["id"]]
    assert n["count"] == 2 and n["read"]
    for v in visite[1:]:
        annulla(amb, m, v)
    assert n["id"] not in {v["id"] for v in centro(amb, m)["items"]}
    [chiuso] = [v for v in centro(amb, m, state="risolto")["items"] if v["id"] == n["id"]]
    assert chiuso["state"] == "risolto" and chiuso["resolved_at"]


def test_lo_stesso_problema_che_si_ripete_torna_da_leggere(amb: Amb, az: Azienda) -> None:
    m, (a, *_) = tre(amb, az, veicoli=2, operatori=2)
    assert assente(amb, m, a.ops[0], "09:00", "09:20").status_code == 201

    def suo() -> dict[str, Any]:
        [n] = [v for v in centro(amb, m)["items"] if v["cause_code"] == "assenza_dopo_conferma"]
        return dict(n)

    n = suo()
    assert leggi_avviso(amb, m, n).status_code == 204 and suo()["read"]
    assert assente(amb, m, a.ops[0], "09:20", "09:40").status_code == 201
    d = suo()
    assert d["id"] == n["id"] and not d["read"] and d["occurrences"] > n["occurrences"]


def test_un_trasferimento_e_un_avviso_insieme_non_si_bloccano(amb: Amb, az: Azienda) -> None:
    """Chi trasferisce tiene l'operatore e poi apre un avviso; chi cambia le istruzioni avvisa quell'operatore: nessuno stallo."""
    m, (a, *_) = tre(amb, az)
    op, avviso = str(a.ops[0]), (
        "SELECT notification_apri(%s, %s, %s, 'visita', 'visita_modificata', 'importante', %s, NULL, NULL, NULL, NULL, NULL, NULL, NULL)"
    )  # fmt: skip
    with psycopg.connect(amb.owner) as uno, psycopg.connect(amb.owner) as due:
        for k in (uno, due):
            k.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
            k.execute("SET LOCAL lock_timeout = '5s'")
        uno.execute(str(trasferimenti._OPERATORE).replace(":t", "%s").replace(":o", "%s"), (az.id, op))
        due.execute(avviso, (az.id, m.sede, op, "prova:1"))
        due.commit()
        uno.execute(avviso, (az.id, m.sede, op, "prova:2"))
        uno.commit()


def test_ca_hub_004_dall_avviso_alla_visita_e_dalla_visita_all_avviso(amb: Amb, az: Azienda) -> None:
    m, (a, *_) = tre(amb, az, veicoli=2, operatori=2)
    assert assente(amb, m, a.ops[0], "09:00", "09:40").status_code == 201
    x = centro(amb, m, visit=a.id)
    assert {v["category"] for v in x["items"]} == {"conflitto"}
    assert all(a.id in {y["visit_id"] for y in v["visits"]} for v in x["items"])
    assert centro(amb, m, visit=str(uuid.uuid4()))["items"] == []
    # entro 24 ore lo stesso avviso diventa urgente
    assert {v["severity"] for v in x["items"]} == {"importante"}
    quando(amb, m, "07:00")
    urgenti = centro(amb, m, severity="urgente")
    assert (
        a.id in {y["visit_id"] for v in urgenti["items"] for y in v["visits"]}
        and urgenti["urgent_count"] >= 1
    )


def test_ca_hub_017_avvisi_di_un_altra_sede_senza_nessun_diritto_in_piu(amb: Amb, az: Azienda) -> None:
    b = mondo(amb, az, sede=az.s2)
    v = fissa(amb, b, "09:00")
    assert fermo(amb, b, str(b.veicolo)).status_code == 201
    m = mondo(amb, az)  # la direzione di `m` lavora nella sede 1
    x = centro(amb, m)
    [n] = [y for y in x["items"] if y["cause_code"] == "fermo_dopo_conferma"]
    assert n["site_id"] == str(az.s2) and n["site_name"]
    assert {s["site_id"]: s["open_count"] > 0 for s in x["sites"]} == {str(az.s1): False, str(az.s2): True}
    assert centro(amb, m, origin=str(az.s1))["items"] == [] and centro(amb, m, origin=str(az.s2))["items"]
    # la visita dell'altra sede non si apre finche non si passa a quella sede
    r = amb.client.get(amb.s(az, az.s2, "visits", v.id), headers=m.h)
    assert codice(r) == "contesto_sede_diverso"
    assert amb.client.get(amb.s(az, az.s2, "visits", v.id), headers=amb.sede(m.h, az.s2)).status_code == 200
    # chi non ha quella sede non sa che l'avviso esiste
    _, h1 = amb.utente(az, A, [az.s1])
    assert centro(amb, m, h1)["items"] == [] and len(centro(amb, m, h1)["sites"]) == 1
    assert leggi_avviso(amb, m, n, h1).status_code == 404
    r = amb.client.get(amb.t(az, "notifications"), headers=h1, params={"origin": str(az.s2)})
    assert r.status_code == 404
    # un'altra azienda: ne avvisi ne conferma che esistano
    z = azienda_nuova(amb.owner)
    _, hz = amb.utente(z, D, [z.s1])
    assert ok(amb.client.get(amb.t(z, "notifications"), headers=hz))["items"] == []
    assert amb.client.get(amb.t(az, "notifications"), headers=hz).status_code == 404
    r = amb.client.post(
        amb.t(z, "notifications", n["id"], "read"), headers=hz, json={"last_at": n["last_at"]}
    )
    assert r.status_code == 404
    # senza il permesso in una sede, quella sede sparisce
    chi, h3 = amb.utente(az, A, [az.s1, az.s2])
    amb.nega(az, chi, m.d, notifiche.CH_NOTIFICHE, az.s2)
    assert centro(amb, m, h3)["items"] == []


def test_senza_il_calendario_niente_nomi(amb: Amb, az: Azienda) -> None:
    m, (a, *_) = tre(amb, az)
    assert assente(amb, m, a.ops[0]).status_code == 201
    assert any(v["operator_name"] for v in centro(amb, m)["items"])
    chi, h = amb.utente(az, A, [m.sede])
    amb.nega(az, chi, m.d, "operativo.calendario.consultare", m.sede)
    x = centro(amb, m, h)
    assert x["items"] and all(v["operator_name"] is None and v["vehicle_code"] is None for v in x["items"])


def test_registrazioni_da_controllare_un_avviso_per_operatore_e_l_esito_al_telefono(
    amb: Amb, giro: SimpleNamespace
) -> None:
    g, p = giro, giro.p
    altro = next(str(o) for o in g.m.ops if str(o) != p.op)
    c = fatto(p, g.a.id, "arrivo", "09:02")
    d = fatto(p, g.b.id, "arrivo", "09:46")
    for v in (g.a, g.b):
        passa_a(amb, g.m, v, altro)
    rientra(amb, g.m, "12:00", p)
    assert [e for e, _ in invia(amb, p, c, d)] == ["conflict"] * 2
    [n] = centro(amb, g.m, category="registrazione")["items"]
    assert (n["count"], n["occurrences"], n["operator_id"]) == (2, 2, p.op)
    rinasce(amb, g.m, "registrazione")
    ids = [str(r[0]) for r in amb.righe(g.az, "SELECT id FROM sync_conflict ORDER BY occurred_at")]
    assert controlla(amb, g, ids[0], "valida").status_code == 200
    assert centro(amb, g.m, category="registrazione")["items"][0]["count"] == 1
    assert controlla(amb, g, ids[1], "non_valida").status_code == 200
    assert centro(amb, g.m, category="registrazione")["items"] == []
    suoi = [(x["code"], x["severity"]) for x in miei(amb, p)["items"] if x["category"] == "registrazione"]
    assert sorted(suoi) == [
        ("registrazione_accettata", "informativa"),
        ("registrazione_non_accettata", "importante"),
    ]


def test_visita_interrotta_avvisa_subito(amb: Amb, giro: SimpleNamespace) -> None:
    g, p = giro, giro.p
    quando(amb, g.m, "09:00", p)
    for azione in ("arrivo", "inizio"):
        ok(registra(amb, p, g.a.id, azione))
    ok(registra(amb, p, g.a.id, "interruzione", reason="ambiente"))
    [n] = centro(amb, g.m, category="esecuzione")["items"]
    assert (n["code"], n["severity"], n["can_resolve"]) == ("visita_interrotta", "urgente", True)


def test_visita_non_eseguita_la_chiude_una_persona_una_volta(amb: Amb, giro: SimpleNamespace) -> None:
    g, p = giro, giro.p
    quando(amb, g.m, "09:00", p)
    ok(registra(amb, p, g.a.id, "arrivo"))
    ok(registra(amb, p, g.a.id, "non_eseguita", reason="paziente_assente", note="NOTARISERVATA"))
    [n] = centro(amb, g.m, category="esecuzione")["items"]
    assert (n["code"], n["severity"], n["can_resolve"], n["report"]) == (
        "visita_non_eseguita",
        "urgente",
        True,
        None,
    )
    assert [v["visit_id"] for v in n["visits"]] == [g.a.id]
    assert "NOTARISERVATA" not in str(centro(amb, g.m))
    with ThreadPoolExecutor(3) as pool:
        esiti = sorted(r.status_code for r in pool.map(lambda _: risolvi(amb, g.m, n["id"]), range(3)))
    assert esiti == [200, 409, 409]
    assert codice(risolvi(amb, g.m, n["id"])) == "avviso_gia_risolto"
    assert centro(amb, g.m, category="esecuzione")["items"] == []
    assert risolvi(amb, g.m, str(uuid.uuid4())).status_code == 404
    [(chi,)] = amb.righe(g.az, "SELECT resolved_by FROM notification WHERE id = %s", n["id"])
    assert chi == g.m.d


def test_richiesta_trasferita_avvisa_la_sede_che_la_riceve_finche_non_la_prende(
    amb: Amb, az: Azienda
) -> None:
    m = mondo(amb, az)
    b = mondo(amb, az, sede=az.s2)
    ric = richiesta_pianificabile(amb, m)
    rid = str(ric["id"] if isinstance(ric, dict) else ric[0])
    r = trasferisci(amb, m, rid, az.s2, versione=dettaglio(amb, m, rid)["version"])
    assert r.status_code in (200, 201), r.text
    [n] = centro(amb, b, category="trasferimento")["items"]
    assert (n["site_id"], n["request_id"], n["code"]) == (str(az.s2), rid, "richiesta_trasferita")
    rinasce(amb, b, "trasferimento")
    [(tid,)] = amb.righe(az, "SELECT id FROM request_transfer")
    assert prendi(amb, b, str(tid)).status_code == 200
    assert centro(amb, b, category="trasferimento")["items"] == []


def test_passaggio_che_blocca_si_chiude_con_la_verifica(amb: Amb, giro: SimpleNamespace) -> None:
    g, p = giro, giro.p
    altro = next(str(o) for o in g.m.ops if str(o) != p.op)
    salva(amb, p)
    passa_a(amb, g.m, g.c, altro)
    [n] = centro(amb, g.m, category="passaggio")["items"]
    assert n["code"] == "passaggio_da_comunicare" and n["severity"] == "urgente" and n["operator_id"] == p.op
    rinasce(amb, g.m, "passaggio")
    [(i,)] = amb.righe(g.az, "SELECT id FROM assignment_handover WHERE blocking AND state = 'aperto'")
    r = amb.client.post(
        amb.s(g.az, g.m.sede, "planning", "assignment-notices", i, "verify-communication"), headers=g.m.h, json={"channel": "telefono"}
    )  # fmt: skip
    assert r.status_code == 200, r.text
    assert centro(amb, g.m, category="passaggio")["items"] == []


def test_un_avviso_per_ogni_operatore_da_chiamare(amb: Amb, giro: SimpleNamespace) -> None:
    g, p = giro, giro.p
    altro = next(str(o) for o in g.m.ops if str(o) != p.op)
    salva(amb, p)
    passa_a(amb, g.m, g.c, altro)
    apri = (
        "INSERT INTO assignment_handover SELECT (jsonb_populate_record(h, jsonb_build_object('id', gen_random_uuid(), "
        "'affected_operator_id', %s::text))).* FROM assignment_handover h WHERE h.blocking AND h.state = 'aperto'"
    )
    with come(amb.owner, g.az.id) as k:
        k.execute(apri, (altro,))
        k.commit()
    voci = centro(amb, g.m, category="passaggio")["items"]
    assert {n["operator_id"] for n in voci} == {p.op, altro}
    with come(amb.owner, g.az.id) as k:
        k.execute(
            "UPDATE assignment_handover SET state = 'superato' WHERE affected_operator_id = %s AND state = 'aperto'",
            (p.op,),
        )
        k.commit()
    assert [n["operator_id"] for n in centro(amb, g.m, category="passaggio")["items"]] == [altro]


def test_trasferito_altrove_sa_della_visita_tolta(amb: Amb, giro: SimpleNamespace) -> None:
    g, p = giro, giro.p
    altro = next(str(o) for o in g.m.ops if str(o) != p.op)
    passa_a(amb, g.m, g.c, altro)
    with come(amb.owner, g.az.id) as k:
        k.execute(
            "INSERT INTO operator_site_assignment (tenant_id, operator_id, origin_site_id, destination_site_id, period, approved_by) "
            "VALUES (%s, %s, %s, %s, tstzrange(%s, %s, '[)'), %s)",
            (g.az.id, p.op, g.az.s1, g.az.s2, alle("07:00"), alle("20:00"), g.m.d),
        )
        k.commit()
    quando(amb, g.m, "08:30", p)
    [n] = [x for x in miei(amb, p)["items"] if x["code"] == "visita_tolta"]
    assert n["visit_id"] is None
    r = amb.client.post(
        f"/api/v1/me/notifications/{n['id']}/read", headers=p.h, json={"last_at": n["last_at"]}
    )
    assert r.status_code == 204, r.text


# --- app ---------------------------------------------------------------------------------------------------------------


def test_ca_app_008_ordine_conteggio_e_visita_da_aprire(amb: Amb, az: Azienda) -> None:
    m, (a, b, c) = tre(amb, az, veicoli=2, operatori=2)
    p, q = persona(amb, m, a.ops[0]), persona(amb, m, altro_operatore(m, a))
    x = miei(amb, p)
    # confermate mesi prima: importanti; nessun nome ne indirizzo
    assert codici(x) == ["visita_assegnata"] * 3 and x["unread_count"] == 3 and not x["on_shift"]
    assert {v["severity"] for v in x["items"]} == {"importante"}
    assert "Sintetica" not in str(x)
    quando(amb, m, "08:30", p, q)
    for v in miei(amb, p)["items"]:
        assert mio_letto(amb, p, v).status_code == 204
    assert miei(amb, p)["unread_count"] == 0
    assert scrivi(amb, m, b.id, "istruzioni", "Suonare al secondo citofono").status_code == 200
    passa_a(amb, m, c, q.op)
    x = miei(amb, p)
    assert x["on_shift"] and x["unread_count"] == 2
    primi = x["items"][:2]
    assert [v["code"] for v in primi] == ["visita_tolta", "istruzioni_cambiate"]
    assert all(v["severity"] == "urgente" and not v["read"] for v in primi)
    # non e piu sua: si dice che e stata tolta, ma non si apre
    assert primi[0]["visit_id"] is None and primi[1]["visit_id"] == b.id
    assert istante(primi[0]["starts_at"]) == istante(alle("10:30"))
    [nuovo] = [v for v in miei(amb, q)["items"] if v["visit_id"] == c.id]
    assert nuovo["code"] == "visita_assegnata" and mia(amb, q, c.id)["id"] == c.id
    # l'avviso di un altro non esiste
    assert mio_letto(amb, q, primi[0]).status_code == 404
    assert [r for r in codici(centro(amb, m)) if r.startswith("visita_")] == []


def test_spostata_annullata_ritardo_e_solo_giro_riscritto(amb: Amb, az: Azienda) -> None:
    m, (a, b, c) = tre(amb, az, veicoli=2, operatori=2)
    p = persona(amb, m, a.ops[0])
    quando(amb, m, "06:00", p)
    for v in miei(amb, p)["items"]:
        mio_letto(amb, p, v)
    sposta(amb, m, c, "11:30")
    x = miei(amb, p)
    # spostata solo l'ultima: le altre, col giro riscritto intorno, non dicono niente
    assert [(v["code"], v["visit_id"]) for v in x["items"] if not v["read"]] == [("visita_spostata", c.id)]
    assert istante(x["items"][0]["starts_at"]) == istante(alle("11:30"))
    annulla(amb, m, a)
    assert ("visita_annullata", None) in [(v["code"], v["visit_id"]) for v in miei(amb, p)["items"]]
    r = ritardo(amb, m, b.id, "10:15", "10:45")
    assert r.status_code in (200, 201), r.text
    [n] = [v for v in miei(amb, p)["items"] if v["category"] == "ritardo"]
    assert n["severity"] == "urgente" and istante(n["starts_at"]) == istante(alle("10:15"))


def test_una_novita_dopo_la_lettura_torna_da_leggere(amb: Amb, az: Azienda) -> None:
    m, (_a, _b, c) = tre(amb, az, veicoli=2, operatori=2)
    p = persona(amb, m, c.ops[0])
    quando(amb, m, "06:00", p)
    [x] = [v for v in miei(amb, p)["items"] if v["visit_id"] == c.id]
    sposta(amb, m, c, "11:30")
    # il telefono segna letto cio che aveva davanti: la novita di dopo resta
    assert mio_letto(amb, p, x).status_code == 204
    [y] = [v for v in miei(amb, p)["items"] if v["visit_id"] == c.id]
    assert y["id"] == x["id"] and y["code"] == "visita_spostata" and not y["read"]
    assert mio_letto(amb, p, y).status_code == 204
    # una lettura vecchia arrivata tardi non la riporta indietro, una nel futuro non copre il futuro
    assert mio_letto(amb, p, x).status_code == 204
    assert mio_letto(amb, p, y, "2100-01-01T00:00:00Z").status_code == 204
    assert [v["read"] for v in miei(amb, p)["items"] if v["id"] == y["id"]] == [True]
    sposta(amb, m, c, "11:45")
    assert [v["read"] for v in miei(amb, p)["items"] if v["id"] == y["id"]] == [False]


def test_riaperta_lo_sa_la_squadra(amb: Amb, giro: SimpleNamespace) -> None:
    g, p = giro, giro.p
    for ora, azione in (("09:00", "arrivo"), ("09:01", "inizio"), ("09:30", "fine")):
        quando(amb, g.m, ora, p)
        ok(registra(amb, p, g.a.id, azione))
    r = riapri(amb, g)
    assert r.status_code == 200, r.text
    [n] = [v for v in miei(amb, p)["items"] if v["code"] == "visita_riaperta"]
    assert n["severity"] == "urgente" and n["visit_id"] == g.a.id


def test_spostata_e_poi_modificata_prima_di_leggere_resta_spostata(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, veicoli=2)
    a = fissa(amb, m, "10:30", "12:00")
    p = persona(amb, m, a.ops[0])

    def suo() -> dict[str, Any]:
        [n] = [x for x in miei(amb, p)["items"] if x["visit_id"] == a.id]
        return dict(n)

    n = suo()
    assert n["code"] == "visita_assegnata" and mio_letto(amb, p, n).status_code == 204
    sposta(amb, m, a, "11:30")
    assert suo()["code"] == "visita_spostata"
    altro = amb.righe(az, "SELECT id FROM vehicle WHERE site_id = %s AND id <> %s", m.sede, a.veicolo)[0][0]
    r = applica(amb, m, anteprima(amb, m, visit_id=a.id, vehicle_id=str(altro)))
    assert r.status_code == 200, r.text
    n = suo()
    assert (n["code"], istante(n["starts_at"]), n["read"]) == (
        "visita_spostata",
        istante(alle("11:30")),
        False,
    )
    assert mio_letto(amb, p, n).status_code == 204
    r = applica(amb, m, anteprima(amb, m, visit_id=a.id, vehicle_id=str(a.veicolo)))
    assert r.status_code == 200 and suo()["code"] == "visita_modificata"


def test_oltre_il_limite_restano_quelli_urgenti_e_lo_si_dice(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    m, (a, *_) = tre(amb, az)
    p = persona(amb, m, a.ops[0])
    assert (miei(amb, p)["truncated"], miei(amb, p)["unread_count"]) == (False, 3)
    annulla(amb, m, a)
    with come(amb.owner, az.id) as k:
        k.execute(
            "SELECT notification_apri(%s, %s, %s, 'istruzioni', 'istruzioni_cambiate', 'importante', 'prova', "
            "NULL, NULL, NULL, NULL, NULL, NULL, now() + interval '30 years')",
            (az.id, m.sede, p.op),
        )
        k.execute("UPDATE notification SET severity = 'urgente' WHERE code = 'visita_annullata'")
        k.commit()
    monkeypatch.setattr(notifiche, "LIMITE_OPERATORE", 1)
    x = miei(amb, p)
    assert codici(x) == ["visita_annullata"] and x["truncated"] and x["unread_count"] == 4


def test_visite_passate_e_avvisi_vecchi_non_si_mostrano(amb: Amb, az: Azienda) -> None:
    m, (a, *_) = tre(amb, az)
    p = persona(amb, m, a.ops[0])
    assert miei(amb, p)["unread_count"] == 3
    amb.banco.orologio.ora = (istante(alle("10:00")) + timedelta(days=1)).astimezone(UTC)
    p.h = amb.accesso(
        m.az, amb.righe(m.az, "SELECT username_normalized FROM account WHERE id = %s", p.id)[0][0]
    )
    assert [istante(v["starts_at"]) for v in miei(amb, p)["items"]] == [istante(alle("10:30"))]
    with come(amb.owner, az.id) as k:
        k.execute("ALTER TABLE notification DISABLE TRIGGER USER")
        k.execute("UPDATE notification SET last_at = last_at - interval '15 days'")
        k.execute("ALTER TABLE notification ENABLE TRIGGER USER")
        k.commit()
    assert miei(amb, p)["items"] == []


def test_ruoli_e_accesso_non_collegato(amb: Amb, az: Azienda) -> None:
    m, (a, *_) = tre(amb, az)
    p = persona(amb, m, a.ops[0])
    assert amb.client.get("/api/v1/me/notifications", headers=m.h).status_code == 403
    assert amb.client.get(amb.t(az, "notifications"), headers=p.h).status_code == 403
    _, h = amb.utente(az, "operatore", [m.sede])
    x = ok(amb.client.get("/api/v1/me/notifications", headers=h))
    assert (x["items"], x["on_shift"]) == ([], False)
    chi, h2 = p.id, p.h
    amb.nega(az, chi, m.d, notifiche.CH_NOTIFICHE, m.sede)
    assert amb.client.get("/api/v1/me/notifications", headers=h2).status_code == 403


def test_due_chiusure_insieme_l_ultima_chiude_l_avviso(amb: Amb, az: Azienda) -> None:
    """Due transazioni che chiudono gli ultimi due conflitti dello stesso avviso: l'ultima lo chiude."""
    m, _ = tre(amb, az)
    assert fermo(amb, m, str(m.veicolo)).status_code == 201
    [(chiave,)] = amb.righe(az, "SELECT dedup_key FROM notification WHERE cause_code = 'fermo_dopo_conferma'")
    righe = amb.righe(
        az, "SELECT id FROM operational_conflict WHERE cause_code = 'fermo_dopo_conferma' ORDER BY id"
    )
    chiudi = (
        "UPDATE operational_conflict SET state = 'risolto', resolution_code = 'rivalutazione' WHERE id = %s"
    )
    with psycopg.connect(amb.owner) as uno, psycopg.connect(amb.owner) as due:
        for k in (uno, due):
            k.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        uno.execute(chiudi, (righe[0][0],))
        due.execute(chiudi, (righe[1][0],))
        due.execute(chiudi, (righe[2][0],))
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(lambda k: k.commit(), (uno, due)))
    stati = amb.righe(az, "SELECT state FROM notification WHERE dedup_key = %s", chiave)
    assert stati == [("risolto",)]


def test_gravita_pura() -> None:
    ora = datetime(2030, 6, 3, 8, tzinfo=UTC)
    h = timedelta(hours=1)
    assert notifiche.gravita("importante", ora + 24 * h, ora) == "urgente"
    assert notifiche.gravita("importante", ora + 25 * h, ora) == "importante"
    assert notifiche.gravita("importante", None, ora) == "importante"
    assert notifiche.gravita("importante", ora - 25 * h, ora) == "importante"
    assert notifiche.gravita("informativa", ora + h, ora) == "informativa"
