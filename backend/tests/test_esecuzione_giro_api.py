"""La pianificazione sa che una visita e cominciata o chiusa (DEC-130, DEC-137, DEC-138, DEC-139, DEC-145; revisione dell'ondata 1
di M08): urgenze e scenari su un giro con registrazioni vere, riesame, controlli e ritardi su visite chiuse, mezzanotte.
Sessioni reali, ruolo applicativo, RLS FORCE. Dati SINTETICI."""

# ruff: noqa: E501, F811 (righe lunghe nei test; fixture importate)
from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, timedelta
from types import SimpleNamespace
from typing import Any

import psycopg
import pytest

from hcm_backend import giri, ritardi, slot
from tests.account_ambiente import Azienda
from tests.parametri_ambiente import Amb
from tests.test_agenda_api import agenda, mia, ok, persona, quando, registra
from tests.test_conflitti_api import aperti, cambia_turno, leggi
from tests.test_controlli_api import controlla
from tests.test_giri_api import alle, istante, tappe, tre
from tests.test_riesame_api import riesame_forzato
from tests.test_ritardi_giro_api import ritardo
from tests.test_scenari_api import applica, assente, scenari
from tests.test_urgenze_api import conferma, occorrenza, sentito, stretto, urgente
from tests.variazioni_ambiente import amb, az  # noqa: F401
from tests.visite_ambiente import come

pytestmark = pytest.mark.db


def fino_a(amb: Amb, p: SimpleNamespace, visita: str, *azioni: str) -> None:
    for a in azioni:
        ok(registra(amb, p, visita, a))


def quadro(amb: Amb, m: SimpleNamespace) -> dict[str, Any]:
    r = amb.client.get(amb.s(m.az, m.sede, "dashboard"), headers=m.h)
    assert r.status_code == 200, r.text
    return dict(r.json()["visits"])


@pytest.mark.parametrize("azioni", [("arrivo",), ("arrivo", "inizio", "fine")])
def test_un_urgenza_entra_nel_giro_con_la_prima_visita_registrata(
    amb: Amb, az: Azienda, azioni: tuple[str, ...]
) -> None:
    w = stretto(amb, az)
    m, p = w.m, persona(amb, w.m, w.a.ops[0])
    quando(amb, m, "09:10", p)
    w.altro.h = m.h
    fino_a(amb, p, w.a.id, *azioni)
    prima = mia(amb, p, w.a.id)
    ric = ok(urgente(amb, m, occorrenza(amb, w.altro, "09:00", "10:00")))
    s = next(x for x in ric["proposals"] if x["route_in_progress"])
    r = conferma(amb, m, s, [sentito(i["visit_id"]) for i in s["urgent_impacts"]])
    assert r.status_code == 200, r.text
    assert tappe(amb, m, w.a) == [w.a.id, r.json()["visits"][0]["visit_id"], w.b.id]
    # la visita cominciata non cambia, e chi e sul posto continua con la versione di prima, senza rileggere
    dopo = mia(amb, p, w.a.id)
    uguali = (
        "agreed_start",
        "expected_start",
        "execution_state",
        "execution",
        "operators",
        "vehicle",
    )
    assert {k: dopo[k] for k in uguali} == {k: prima[k] for k in uguali}
    if azioni == ("arrivo",):
        ok(registra(amb, p, w.a.id, "inizio", observed_version=prima["version"]))


def test_un_urgenza_non_si_mette_davanti_a_una_visita_gia_registrata() -> None:
    t = istante(alle("10:00"))
    nuova = giri.Fermata(uuid.uuid4(), t, 1800, None)
    dopo = giri.Fermata(
        uuid.uuid4(), t + timedelta(minutes=15), 1800, None, uuid.uuid4(), esecuzione="arrivata"
    )
    sede = slot.SedeDati(uuid.uuid4(), "Europe/Rome", None)
    assert ritardi.inserisci(nuova, [], [dopo], sede) is None


def test_un_urgenza_prima_di_una_visita_gia_chiusa_solo_se_non_la_sposta(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    t = istante(alle("10:00"))
    nuova = giri.Fermata(uuid.uuid4(), t, 1800, None)
    sede = slot.SedeDati(uuid.uuid4(), "Europe/Rome", None)
    monkeypatch.setattr(giri, "arrivo_a", lambda da, a, sede: da.fine + timedelta(minutes=10))
    for minuti, entra in ((40, True), (39, False)):
        dopo = giri.Fermata(uuid.uuid4(), t + timedelta(minutes=minuti), 1800, None, uuid.uuid4(), esecuzione="non_eseguita")  # fmt: skip
        assert (ritardi.inserisci(nuova, [], [dopo], sede) == (nuova, dopo)) is entra


def test_uno_scenario_lascia_dove_sono_le_visite_registrate_anche_in_anticipo(amb: Amb, az: Azienda) -> None:
    m, (a, b, c) = tre(amb, az, veicoli=2, operatori=2)
    p = persona(amb, m, a.ops[0])
    quando(amb, m, "08:55", p)  # in anticipo: per l'orologio la prima non e ancora cominciata
    fino_a(amb, p, a.id, "arrivo", "inizio")
    assert assente(amb, m, p.op, None, "23:00").status_code == 201
    ric = ok(scenari(amb, m, a.id, b.id, c.id))
    s = ric["scenarios"][0]
    assert {x["visit_id"] for x in s["changes"]} == {b.id, c.id}
    r = applica(amb, m, s)
    assert r.status_code == 200, r.text
    x = leggi(amb, m, a)
    assert (x["operator_ids"], x["execution_state"], tappe(amb, m, a)) == ([p.op], "in_corso", [a.id])
    fino_a(amb, p, a.id, "fine")
    assert {v["id"] for v in ok(agenda(amb, p))["items"]} == {a.id}


def test_registrata_fra_la_ricerca_e_la_conferma_dello_scenario(amb: Amb, az: Azienda) -> None:
    m, (a, b, c) = tre(amb, az, veicoli=2, operatori=2)
    p = persona(amb, m, a.ops[0])
    quando(amb, m, "08:55", p)
    assert assente(amb, m, p.op, None, "23:00").status_code == 201
    s = next(x for x in ok(scenari(amb, m, a.id, b.id, c.id))["scenarios"] if b.id in {v["visit_id"] for v in x["changes"]})  # fmt: skip
    ok(registra(amb, p, b.id, "non_eseguita", reason="paziente_rifiuta"))
    r = applica(amb, m, s)
    assert (r.status_code, r.json()["code"]) == (409, "visita_non_modificabile"), r.text
    assert leggi(amb, m, b)["operator_ids"] == [p.op]


def test_registrazione_e_conferma_dello_scenario_insieme(amb: Amb, az: Azienda) -> None:
    m, (a, b, c) = tre(amb, az, veicoli=2, operatori=2)
    p = persona(amb, m, a.ops[0])
    quando(amb, m, "08:55", p)
    assert assente(amb, m, p.op, None, "23:00").status_code == 201
    s = next(x for x in ok(scenari(amb, m, a.id, b.id, c.id))["scenarios"] if b.id in {v["visit_id"] for v in x["changes"]})  # fmt: skip
    versione = mia(amb, p, b.id)["version"]
    with ThreadPoolExecutor(2) as pool:
        x = pool.submit(registra, amb, p, b.id, "non_eseguita", reason="altro", observed_version=versione)
        y = pool.submit(applica, amb, m, s)
        arrivo, scenario = x.result(), y.result()
    # vince uno solo dei due, e l'altro lo dice
    assert sorted((arrivo.status_code == 200, scenario.status_code == 200)) == [False, True], (arrivo.text, scenario.text)  # fmt: skip
    assert arrivo.status_code in (200, 404, 409) and scenario.status_code in (200, 409)
    v = leggi(amb, m, b)
    assert (v["execution_state"] == "non_eseguita", v["operator_ids"] == [p.op]) == ((True, True) if arrivo.status_code == 200 else (False, False))  # fmt: skip


def test_il_database_non_lascia_cambiare_il_piano_di_una_visita_cominciata(amb: Amb, az: Azienda) -> None:
    m, (a, b, _) = tre(amb, az)
    p = persona(amb, m, a.ops[0])
    quando(amb, m, "09:00", p)
    fino_a(amb, p, a.id, "arrivo")
    for visita, ferma in ((a.id, True), (b.id, False)):
        with come(amb.owner, az.id) as c:
            c.execute(
                "WITH x AS (UPDATE visit_schedule_revision r SET state = 'superata' FROM visit v WHERE v.id = %(v)s "
                "AND r.id = v.current_schedule_revision_id RETURNING r.*) "
                "INSERT INTO visit_schedule_revision (tenant_id, site_id, visit_id, schedule_revision_id, agreement_revision_id, "
                "feasibility_at_commit, supersedes_id) SELECT tenant_id, site_id, visit_id, schedule_revision_id, "
                "agreement_revision_id, 'da_verificare', id FROM x",
                {"v": visita},
            )
            c.execute(
                "UPDATE visit v SET current_schedule_revision_id = r.id FROM visit_schedule_revision r "
                "WHERE v.id = %s AND r.visit_id = v.id AND r.state = 'corrente'",
                (visita,),
            )
            # la revisione nuova non ha ne persone ne mezzo: per una visita cominciata e un piano diverso
            if ferma:
                with pytest.raises(
                    psycopg.errors.CheckViolation, match="persone, mezzo e orario non cambiano"
                ):
                    c.execute("SET CONSTRAINTS visit_con_esecuzione_stesso_piano IMMEDIATE")
            else:
                c.execute("SET CONSTRAINTS visit_con_esecuzione_stesso_piano IMMEDIATE")
            c.rollback()


def test_una_visita_chiusa_resta_fuori_da_riesame_controlli_e_ritardi(amb: Amb, az: Azienda) -> None:
    m, (a, b, c) = tre(amb, az)
    p = persona(amb, m, a.ops[0])
    quando(amb, m, "09:01", p)
    ok(registra(amb, p, b.id, "non_eseguita", reason="paziente_rifiuta"))
    assert cambia_turno(amb, m, p.op, ("08:00", "09:20")).status_code == 200
    riesame_forzato(amb, m, amb.banco.orologio.ora)
    x = ok(controlla(amb, m))
    assert (x["repeated"], ok(controlla(amb, m))["repeated"]) == (False, True)
    # un ritardo della prima ricalcola quelle dopo, non quella gia chiusa
    x = ok(ritardo(amb, m, a.id, "09:20", "10:20"))
    assert b.id not in {v["visit_id"] for v in x["visits"]} and c.id in {v["visit_id"] for v in x["visits"]}
    assert leggi(amb, m, b)["feasibility_state"] == "fattibile" and leggi(amb, m, b)["delay"] is None
    assert b.id not in {k["visit_id"] for k in aperti(amb, m)}
    assert leggi(amb, m, c)["feasibility_state"] == "non_fattibile"
    r = ritardo(amb, m, b.id, "10:00", "10:40")
    assert (r.status_code, r.json()["code"]) == (409, "visita_non_modificabile"), r.text


def test_il_quadro_conta_ogni_visita_una_volta_e_vede_quelle_chiuse_dopo_mezzanotte(
    amb: Amb, az: Azienda
) -> None:
    m, (a, _b, c) = tre(amb, az)
    p = persona(amb, m, a.ops[0])
    quando(amb, m, "09:00", p)
    assert (quadro(amb, m)["ready"], quadro(amb, m)["in_progress"]) == (3, 0)
    ok(registra(amb, p, c.id, "non_eseguita", reason="altro"))
    fino_a(amb, p, a.id, "arrivo", "inizio")
    q = quadro(amb, m)
    assert (q["total"], q["ready"], q["in_progress"], q["completed"], q["not_done_total"]) == (3, 1, 1, 0, 1)
    amb.banco.orologio.ora = istante(alle("23:59")).astimezone(UTC) + timedelta(hours=1)
    for x, conto in ((p, p.id), (m, m.d)):
        x.h = amb.accesso(az, amb.righe(az, "SELECT username_normalized FROM account WHERE id = %s", conto)[0][0])  # fmt: skip
    m.h = amb.sede(m.h, m.sede)
    ok(registra(amb, p, a.id, "interruzione", reason="ambiente"))
    q = quadro(amb, m)
    assert (q["total"], q["not_done_total"], [n["visit_id"] for n in q["not_done"]]) == (0, 1, [a.id])
