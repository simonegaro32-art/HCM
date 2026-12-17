"""Dotazioni standard degli operatori (W-VEH-006; REQ-VEH-006, CA-VEH-006-01, TV-VEH-006, INT-16; DEC-76).

Sessioni reali (login, ticket HMAC), ruolo applicativo reale, RLS FORCE. Provati: sostituzione dell'insieme
(idempotente, `If-Match`), chiusura con storico mai cancellato ed evento `dotazioni_aggiornate`, tipo
disattivato, inesistente o di un'altra azienda = 422 `dotazione_non_disponibile` senza effetti, dipendenze dei
cataloghi (un tipo usato conta come usato), stessi permesso, ambito e 404 uniforme delle qualifiche,
`missing_equipment` come SOLA segnalazione (CA-VEH-006-01: l'operatore senza la dotazione resta nell'elenco),
nessun dato di inventario. Dati sintetici."""
# ruff: noqa: F401, F811, E501 (fixture e helper importati da test_operatori_api; righe lunghe di SQL)

from __future__ import annotations

import uuid
from typing import Any

import psycopg
import pytest

from tests.account_ambiente import Azienda
from tests.operatori_ambiente import PERMESSO_OPERATORI
from tests.parametri_ambiente import A, Amb, O
from tests.test_operatori_api import (
    altra,
    amb,
    az,
    crea_op,
    direzione,
    operatore,
    qualifica,
    qualifiche,
    se,
)

pytestmark = pytest.mark.db


def tipo(amb: Amb, az: Azienda, h: dict[str, str], codice: str) -> str:
    r = amb.client.post(
        amb.t(az, "equipment-types"), headers=h, json={"code": codice, "label": f"T {codice}"}
    )
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


def servizio(amb: Amb, az: Azienda, h: dict[str, str], codice: str, ruolo: str, *tipi: str) -> str:
    blocco = {
        "duration_s": 1800,
        "roles": [{"qualification_id": ruolo, "count": 1}],
        "equipment": [{"equipment_type_id": t, "role_qualification_id": None} for t in tipi],
    }
    r = amb.client.post(
        amb.t(az, "services"), headers=h, json={"code": codice, "name": f"P {codice}", "revision": blocco}
    )
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


def dotazioni(amb: Amb, az: Azienda, h: dict[str, str], sede: uuid.UUID, op: str, v: int, *t: str) -> Any:
    return amb.client.put(
        amb.s(az, sede, "operators", op, "equipment"),
        headers={**h, **se(v)},
        json={"equipment_type_ids": t},
    )


def elenco(amb: Amb, az: Azienda, h: dict[str, str], sede: uuid.UUID, **filtri: str) -> dict[str, Any]:
    r = amb.client.get(amb.s(az, sede, "operators"), headers=h, params=filtri)
    assert r.status_code == 200, r.text
    return {x["id"]: x for x in r.json()["items"]}


def conta(amb: Amb, az: Azienda) -> dict[str, int]:
    return {
        t: int(amb.righe(az, f"SELECT count(*) FROM {t}")[0][0])  # noqa: S608
        for t in ("operator_equipment", "operator_event")
    }


def test_sostituzione_idempotente_chiusura_con_storico_ed_evento(amb: Amb, az: Azienda) -> None:
    _, h = direzione(amb, az, az.s1)
    t1, t2 = tipo(amb, az, h, "BORSA"), tipo(amb, az, h, "ECG")
    x = operatore(amb, az, h, az.s1, "M001")
    url = amb.s(az, az.s1, "operators", x)
    assert amb.client.get(url, headers=h).json()["equipment"] == []
    # If-Match: assente 428, sbagliata 412; nessun effetto
    assert amb.client.put(url + "/equipment", headers=h, json={"equipment_type_ids": [t1]}).status_code == 428
    assert dotazioni(amb, az, h, az.s1, x, 9, t1).status_code == 412
    assert conta(amb, az)["operator_equipment"] == 0
    r = dotazioni(amb, az, h, az.s1, x, 1, t1, t2)
    assert r.status_code == 200 and r.headers["etag"] == '"2"', r.text
    assert [(e["code"], e["label"], e["valid_from"]) for e in r.json()["equipment"]] == [
        ("BORSA", "T BORSA", "2030-01-07"),
        ("ECG", "T ECG", "2030-01-07"),
    ]
    assert amb.client.get(url, headers=h).json()["equipment"] == r.json()["equipment"]  # dettaglio
    assert elenco(amb, az, h, az.s1)[x]["equipment"] == r.json()["equipment"]  # elenco
    # idempotente: stesso insieme, nessuna scrittura, nessun evento, nessun incremento
    prima = conta(amb, az)
    r = dotazioni(amb, az, h, az.s1, x, 2, t2, t1)
    assert r.status_code == 200 and r.json()["version"] == 2 and conta(amb, az) == prima
    # si toglie un tipo: l'associazione si CHIUDE (storico), non si cancella
    r = dotazioni(amb, az, h, az.s1, x, 2, t1)
    assert r.status_code == 200 and r.json()["version"] == 3
    assert [e["code"] for e in r.json()["equipment"]] == ["BORSA"]
    storico = amb.righe(
        az,
        "SELECT t.code, o.valid_to IS NOT NULL, o.origin FROM operator_equipment o "
        "JOIN equipment_type t ON t.id = o.equipment_type_id WHERE o.operator_id = %s ORDER BY t.code",
        uuid.UUID(x),
    )
    assert storico == [("BORSA", False, "standard"), ("ECG", True, "standard")]
    # svuotare e poi riassegnare lo stesso giorno: ammesso (intervallo [da, a) vuoto), lo storico cresce
    assert dotazioni(amb, az, h, az.s1, x, 3).json()["equipment"] == []
    assert dotazioni(amb, az, h, az.s1, x, 4, t1).status_code == 200
    assert conta(amb, az)["operator_equipment"] == 3
    # eventi: solo codici e UUID dei tipi
    dettaglio = amb.client.get(url, headers=h).json()
    eventi = [e for e in dettaglio["events"] if e["action"] == "dotazioni_aggiornate"]
    assert [(e["added_equipment_type_ids"], e["removed_equipment_type_ids"]) for e in eventi] == [
        (sorted([t1, t2], key=lambda u: uuid.UUID(u).int), []),
        ([], [t2]),
        ([], [t1]),
        ([t1], []),
    ]
    assert all(e["added_qualification_ids"] == [] and e["removed_qualification_ids"] == [] for e in eventi)
    # audit con azione propria
    assert any(
        e[0] == "operatori.dotazioni_sostituisci" and e[1] == "consentito"
        for e in amb.eventi(az, "operatori.")
    )


def test_tipo_disattivato_inesistente_o_di_un_altra_azienda_422_le_gia_assegnate_restano(
    amb: Amb, az: Azienda, altra: Azienda
) -> None:
    _, h = direzione(amb, az, az.s1)
    _, hb = direzione(amb, altra, altra.s1)
    t1, t2 = tipo(amb, az, h, "BORSA"), tipo(amb, az, h, "ECG")
    estraneo = tipo(amb, altra, hb, "BORSA")
    x, y = operatore(amb, az, h, az.s1, "M001"), operatore(amb, az, h, az.s1, "M002")
    assert dotazioni(amb, az, h, az.s1, x, 1, t1).status_code == 200
    assert dotazioni(amb, az, h, az.s1, y, 1, t1).status_code == 200
    # dipendenze dei cataloghi: il tipo usato dagli operatori conta come usato (solo il numero)
    voce = {v["code"]: v for v in amb.client.get(amb.t(az, "equipment-types"), headers=h).json()["items"]}
    assert voce["BORSA"]["used_by_operators"] == 2 and voce["ECG"]["used_by_operators"] == 0
    assert amb.client.get(amb.t(az, "equipment-types", t1), headers=h).json()["used_by_operators"] == 2
    # disattivare un tipo in uso e ammesso
    r = amb.client.patch(amb.t(az, "equipment-types", t1), headers={**h, **se(1)}, json={"active": False})
    assert r.status_code == 200 and r.json()["used_by_operators"] == 2
    # disattivato: nessuna NUOVA associazione; stesso errore di inesistente e di un'altra azienda
    z = operatore(amb, az, h, az.s1, "M003")
    prima = conta(amb, az)
    for sbagliato in (t1, str(uuid.uuid4()), estraneo):
        r = dotazioni(amb, az, h, az.s1, z, 1, sbagliato)
        assert r.status_code == 422 and r.json()["field_errors"] == [
            {"field": "equipment_type_ids", "code": "dotazione_non_disponibile"}
        ], sbagliato
    assert conta(amb, az) == prima  # nessun effetto
    assert amb.righe(az, "SELECT version FROM operator WHERE id = %s", uuid.UUID(z)) == [(1,)]
    # le gia assegnate restano; mantenerle in un nuovo PUT non e una nuova assegnazione
    r = dotazioni(amb, az, h, az.s1, x, 2, t1, t2)
    assert r.status_code == 200 and {e["code"] for e in r.json()["equipment"]} == {"BORSA", "ECG"}
    # si puo togliere; poi non si riassegna finche e disattivato; la riattivazione lo rende assegnabile
    assert dotazioni(amb, az, h, az.s1, x, 3, t2).status_code == 200
    assert dotazioni(amb, az, h, az.s1, x, 4, t2, t1).status_code == 422
    r = amb.client.patch(amb.t(az, "equipment-types", t1), headers={**h, **se(2)}, json={"active": True})
    assert r.status_code == 200
    assert dotazioni(amb, az, h, az.s1, x, 4, t2, t1).status_code == 200
    # un altro corpo (campo ignoto, doppioni) e una richiesta non valida
    url = amb.s(az, az.s1, "operators", x, "equipment")
    assert (
        amb.client.put(url, headers={**h, **se(5)}, json={"equipment_type_ids": [t1, t1]}).status_code == 422
    )
    assert (
        amb.client.put(
            url, headers={**h, **se(5)}, json={"equipment_type_ids": [], "quantity": 2}
        ).status_code
        == 422
    )


def test_permesso_ambito_e_404_uniforme_come_le_qualifiche(amb: Amb, az: Azienda, altra: Azienda) -> None:
    d, hd = direzione(amb, az, az.s1)
    _, hd2 = direzione(amb, az)
    amb.sede(hd2, az.s2)
    _, h_altra = direzione(amb, altra, altra.s1)
    _, ha = amb.utente(az, A, [az.s1])
    amb.sede(ha, az.s1)
    a_deny, ha_deny = amb.utente(az, A, [az.s1])
    amb.nega(az, a_deny, d, PERMESSO_OPERATORI, az.s1)
    amb.sede(ha_deny, az.s1)
    _, ho = amb.utente(az, O, [az.s1])
    t1 = tipo(amb, az, hd, "BORSA")
    t_altra = tipo(amb, altra, h_altra, "BORSA")
    op1 = operatore(amb, az, hd, az.s1, "M001")
    op2 = operatore(amb, az, hd2, az.s2, "M001-S2")
    op_altra = operatore(amb, altra, h_altra, altra.s1, "M001")
    assert dotazioni(amb, az, ha, az.s1, op1, 1, t1).status_code == 200  # Amministrativo dell'ambito
    n = conta(amb, az)
    for h in (ha_deny, ho):  # deny sulla chiave di sede e Operatore: 403 senza effetti
        assert dotazioni(amb, az, h, az.s1, op1, 2).status_code == 403
    assert conta(amb, az) == n
    # sede fuori ambito: 404; sede diversa dal contesto: 409
    assert dotazioni(amb, az, ha, az.s2, op2, 1, t1).status_code == 404
    assert dotazioni(amb, az, hd, az.s2, op2, 1, t1).status_code == 409
    # operatore di un'altra sede o di un'altra azienda: lo stesso 404 di un inesistente
    inesistente = dotazioni(amb, az, hd, az.s1, str(uuid.uuid4()), 1, t1)
    assert inesistente.status_code == 404
    for r in (dotazioni(amb, az, hd, az.s1, op2, 1, t1), dotazioni(amb, az, hd, az.s1, op_altra, 1, t1)):
        assert r.status_code == 404 and r.json()["code"] == inesistente.json()["code"]
    assert dotazioni(amb, altra, hd, altra.s1, op1, 1, t1).status_code == 404  # percorso altra azienda
    # la versione si controlla prima del tipo (come le qualifiche)
    assert dotazioni(amb, az, hd, az.s1, op1, 99, t_altra).status_code == 412
    assert dotazioni(amb, az, hd, az.s1, op1, 2, t_altra).status_code == 422
    assert amb.righe(altra, "SELECT count(*) FROM operator_equipment")[0][0] == 0  # altra azienda intatta
    # dettaglio ed elenco non mostrano le dotazioni di un'altra azienda
    assert elenco(amb, az, hd, az.s1)[op1]["equipment"][0]["code"] == "BORSA"
    assert {k for k in elenco(amb, altra, h_altra, altra.s1)} == {op_altra}
    assert elenco(amb, altra, h_altra, altra.s1)[op_altra]["equipment"] == []
    negati = {e[2] for e in amb.eventi(az, "operatori.") if e[1] == "negato"}
    assert {"permesso_negato", "dotazione_non_disponibile", "versione_diversa"} <= negati


def test_ca_veh_006_01_missing_equipment_e_solo_segnalazione_nessun_filtro(amb: Amb, az: Azienda) -> None:
    d, h = direzione(amb, az, az.s1)
    inf = qualifica(amb, az, h, "INF")
    borsa, ecg = tipo(amb, az, h, "BORSA"), tipo(amb, az, h, "ECG")
    p_borsa = servizio(amb, az, h, "P1", inf, borsa)
    p_due = servizio(amb, az, h, "P2", inf, borsa, ecg)
    p_nulla = servizio(amb, az, h, "P3", inf)  # nessuna dotazione richiesta
    senza, con, solo_una, senza_qualifica = (
        operatore(amb, az, h, az.s1, c) for c in ("M001", "M002", "M003", "M004")
    )
    for o in (senza, con, solo_una):
        assert qualifiche(amb, az, h, az.s1, o, 1, inf).status_code == 200
    assert dotazioni(amb, az, h, az.s1, con, 2, borsa, ecg).status_code == 200
    assert dotazioni(amb, az, h, az.s1, solo_una, 2, borsa).status_code == 200

    def mancanti(e: dict[str, Any], o: str) -> list[str]:
        return [m["code"] for m in e[o]["missing_equipment"]]

    # prestazione che richiede la borsa: l'operatore SENZA dotazione resta nell'elenco con la segnalazione
    e = elenco(amb, az, h, az.s1, service_id=p_borsa)
    assert set(e) == {senza, con, solo_una}  # idoneita per qualifica, invariata; senza_qualifica escluso
    assert mancanti(e, senza) == ["BORSA"] and mancanti(e, con) == [] and mancanti(e, solo_una) == []
    assert e[senza]["missing_equipment"][0]["label"] == "T BORSA"
    e = elenco(amb, az, h, az.s1, service_id=p_due)
    assert set(e) == {senza, con, solo_una}
    assert sorted(mancanti(e, senza)) == ["BORSA", "ECG"] and mancanti(e, solo_una) == ["ECG"]
    assert mancanti(e, con) == []
    # senza dotazioni richieste: nessuna segnalazione
    e = elenco(amb, az, h, az.s1, service_id=p_nulla)
    assert all(v["missing_equipment"] == [] for v in e.values())
    # senza service_id il campo c'e ed e sempre vuoto; il dettaglio idem
    e = elenco(amb, az, h, az.s1)
    assert set(e) == {senza, con, solo_una, senza_qualifica}
    assert all(v["missing_equipment"] == [] for v in e.values())
    assert amb.client.get(amb.s(az, az.s1, "operators", senza), headers=h).json()["missing_equipment"] == []
    # una dotazione chiusa non conta piu; il filtro non cambia
    assert dotazioni(amb, az, h, az.s1, con, 3, ecg).status_code == 200
    e = elenco(amb, az, h, az.s1, service_id=p_borsa)
    assert set(e) == {senza, con, solo_una} and mancanti(e, con) == ["BORSA"]
    futuro = operatore(amb, az, h, az.s1, "M005")
    assert qualifiche(amb, az, h, az.s1, futuro, 1, inf).status_code == 200
    # alla data: una dotazione che inizia piu avanti manca prima del suo inizio e non dopo (estremo iniziale incluso)
    with psycopg.connect(amb.owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute(
            "INSERT INTO operator_equipment (tenant_id, operator_id, equipment_type_id, valid_from, created_by) "
            "VALUES (%s, %s, %s, '2030-01-10', %s)",
            (az.id, futuro, borsa, d),
        )
        c.commit()
    for giorno, atteso in (("2030-01-07", ["BORSA"]), ("2030-01-09", ["BORSA"]), ("2030-01-10", [])):
        assert mancanti(elenco(amb, az, h, az.s1, service_id=p_borsa, on=giorno), futuro) == atteso
    # tipo disattivato ma ancora richiesto: la mancanza resta segnalata, marcata come non assegnabile
    r = amb.client.patch(amb.t(az, "equipment-types", ecg), headers={**h, **se(1)}, json={"active": False})
    assert r.status_code == 200
    e = elenco(amb, az, h, az.s1, service_id=p_due)
    assert {m["code"]: m["type_active"] for m in e[senza]["missing_equipment"]} == {
        "BORSA": True,
        "ECG": False,
    }
    # nessun dato di inventario: nessuna quantita, serie, magazzino o veicolo nello schema ne nelle risposte
    r = amb.client.get(amb.s(az, az.s1, "operators", con), headers=h).json()
    assert set(r["equipment"][0]) == {"equipment_type_id", "code", "label", "valid_from"}
    colonne = {
        c[0]
        for c in amb.righe(
            az, "SELECT column_name FROM information_schema.columns WHERE table_name = 'operator_equipment'"
        )
    }
    assert not {c for c in colonne if any(p in c for p in ("quantity", "serial", "stock", "vehicle"))}
