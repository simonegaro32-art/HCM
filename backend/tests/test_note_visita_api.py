"""Note di una visita (W-HUB-019, W-HUB-020; CA-HUB-019-01, CA-HUB-020-01; PER-026, PER-028; DEC-155; DoR M08 §6). Sessioni reali,
ruolo applicativo, RLS FORCE. Dati SINTETICI."""

# ruff: noqa: E501, F811 (righe lunghe nei test; fixture importate)
from __future__ import annotations

import json
import logging
import uuid
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from typing import Any

import pytest

from hcm_backend import note_visita
from tests.account_ambiente import Azienda, azienda_nuova
from tests.parametri_ambiente import A, Amb
from tests.pian_ambiente import conta, mondo
from tests.test_agenda_api import agenda, codice, mia, ok, persona, quando, registra
from tests.test_giri_api import tre
from tests.test_modifiche_api import chiedi
from tests.variazioni_ambiente import amb, annulla_visita, az  # noqa: F401
from tests.visite_ambiente import come

pytestmark = pytest.mark.db


def note(amb: Amb, m: SimpleNamespace, v: str, h: dict[str, str] | None = None) -> Any:
    return amb.client.get(amb.s(m.az, m.sede, "visits", v, "notes"), headers=h or m.h)


def scrivi(
    amb: Amb, m: SimpleNamespace, v: str, tipo: str, testo: str | None, letta: int = 0, h: Any = None
) -> Any:
    corpo = {"kind": tipo, "body": testo, "observed_revision": letta}
    return amb.client.patch(amb.s(m.az, m.sede, "visits", v, "notes"), headers=h or m.h, json=corpo)


def test_elenchi_uguali_alla_migrazione() -> None:
    import importlib

    m = importlib.import_module("hcm_backend.migrations.versions.0061_giro_in_corso")
    assert (note_visita.TIPI, note_visita.NOTA_MASSIMA) == (m.TIPI_NOTA, m.NOTA_MASSIMA)


def test_ca_hub_019_la_nota_interna_non_arriva_mai_all_operatore(amb: Amb, az: Azienda) -> None:
    m, (a, *_) = tre(amb, az)
    p = persona(amb, m, a.ops[0])
    quando(amb, m, "08:30", p)
    ok(agenda(amb, p))
    assert mia(amb, p, a.id)["instructions"] is None
    ok(scrivi(amb, m, a.id, "interna", "SOLOUFFICIO"))
    d = mia(amb, p, a.id)
    assert (
        d["modified"] is False and d["instructions"] is None
    )  # niente da rileggere: per lui non e cambiato nulla
    x = ok(scrivi(amb, m, a.id, "istruzioni", "  Suonare   due volte\r\n\r\ncitofono 4 "))
    assert x["instructions"]["body"] == "Suonare due volte\n\ncitofono 4"
    d = mia(amb, p, a.id)
    assert d["instructions"] == x["instructions"]["body"] and d["modified"] is True
    # l'interna ha piu revisioni delle istruzioni: conta il tipo, non il numero
    ok(scrivi(amb, m, a.id, "interna", "SOLOUFFICIO due", 1))
    ok(scrivi(amb, m, a.id, "interna", "SOLOUFFICIO tre", 2))
    d = mia(amb, p, a.id)
    assert d["instructions"] == x["instructions"]["body"]
    quando(amb, m, "09:00", p)
    risposte = [d, ok(agenda(amb, p)), ok(registra(amb, p, a.id, "arrivo"))]
    assert "SOLOUFFICIO" not in json.dumps(risposte)
    # le rotte dell'ufficio non sono sue
    assert note(amb, m, a.id, p.h).status_code == 403
    assert scrivi(amb, m, a.id, "istruzioni", "x", 1, p.h).status_code == 403


def test_ogni_salvataggio_e_una_revisione_e_chi_arriva_tardi_rilegge(amb: Amb, az: Azienda) -> None:
    m, (a, *_) = tre(amb, az)
    ok(scrivi(amb, m, a.id, "interna", "Prima"))
    assert codice(scrivi(amb, m, a.id, "interna", "Altra", 0)) == "nota_cambiata"
    ok(scrivi(amb, m, a.id, "interna", "Seconda", 1))
    x = ok(scrivi(amb, m, a.id, "interna", "Seconda", 2))  # uguale: niente di nuovo
    assert x["internal"]["revision"] == 2
    x = ok(scrivi(amb, m, a.id, "interna", "   ", 2))["internal"]
    assert (x["body"], x["revision"]) == (None, 3)
    assert [r["body"] for r in x["history"]] == [None, "Seconda", "Prima"] and x["history"][0]["author_name"]
    assert ok(note(amb, m, a.id))["instructions"] == {"body": None, "revision": 0, "editable": True, "history": []}  # fmt: skip


def test_due_salvataggi_insieme_ne_passa_uno(amb: Amb, az: Azienda) -> None:
    m, (a, *_) = tre(amb, az)
    with ThreadPoolExecutor(2) as pool:
        r = list(pool.map(lambda x: scrivi(amb, m, a.id, "istruzioni", x), ("uno", "due")))
    assert sorted(x.status_code for x in r) == [200, 409]
    assert conta(amb, az, "visit_note_revision") == [1]


def test_ca_hub_020_note_anche_a_visita_cominciata_e_istruzioni_ferme_quando_si_chiude(
    amb: Amb, az: Azienda
) -> None:
    m, (a, *_) = tre(amb, az)
    p = persona(amb, m, a.ops[0])
    quando(amb, m, "09:00", p)
    ok(registra(amb, p, a.id, "arrivo"))
    ok(registra(amb, p, a.id, "inizio"))
    ok(scrivi(amb, m, a.id, "istruzioni", "Passare dal retro"))
    assert codice(chiedi(amb, m, visit_id=a.id, start="2030-06-03T12:00:00+02:00")) == "visita_non_modificabile"  # fmt: skip
    versione = mia(amb, p, a.id)["version"]
    ok(registra(amb, p, a.id, "fine", observed_version=versione))
    x = ok(note(amb, m, a.id))
    assert (x["instructions"]["editable"], x["internal"]["editable"]) == (False, True)
    assert codice(scrivi(amb, m, a.id, "istruzioni", "Tardi", 1)) == "visita_non_modificabile"
    ok(scrivi(amb, m, a.id, "interna", "Richiamare domani"))


def test_annullata_nessuna_nota_nuova(amb: Amb, az: Azienda) -> None:
    m, (a, *_) = tre(amb, az)
    ok(scrivi(amb, m, a.id, "interna", "Prima"))
    v = ok(amb.client.get(amb.s(m.az, m.sede, "visits", a.id), headers=m.h))["version"]
    ok(annulla_visita(amb, m, a.id, versione=v))
    assert codice(scrivi(amb, m, a.id, "interna", "Dopo", 1)) == "visita_non_modificabile"
    assert ok(note(amb, m, a.id))["internal"]["body"] == "Prima"


def test_permessi_e_isolamento(amb: Amb, az: Azienda) -> None:
    m, (a, *_) = tre(amb, az)
    ok(scrivi(amb, m, a.id, "interna", "Riservata"))
    ok(scrivi(amb, m, a.id, "istruzioni", "Citofono"))
    conto, h = amb.utente(az, A, [m.sede])
    amb.sede(h, m.sede)
    amb.nega(az, conto, m.d, note_visita.CH_NOTE, m.sede)
    # senza PER-026 (configurabile per l'Amministrativo) legge solo le istruzioni
    x = ok(note(amb, m, a.id, h))
    assert x["internal"] is None and x["instructions"]["body"] == "Citofono" and not x["instructions"]["editable"]  # fmt: skip
    assert codice(scrivi(amb, m, a.id, "istruzioni", "Mia", 1, h), 403)
    altra = azienda_nuova(amb.owner)
    for chi in (mondo(amb, az, sede=az.s2), mondo(amb, altra)):
        assert note(amb, chi, a.id).status_code == 404
        assert scrivi(amb, chi, a.id, "interna", "x").status_code == 404
    assert note(amb, m, str(uuid.uuid4())).status_code == 404
    assert conta(amb, az, "visit_note_revision") == [2]


@pytest.mark.parametrize(
    "corpo",
    [
        {"kind": "altro", "body": "x", "observed_revision": 0},
        {"kind": "interna", "body": "x" * 501, "observed_revision": 0},
        {"kind": "interna", "body": "a\u0007b", "observed_revision": 0},
        {"kind": "interna", "observed_revision": 0},
        {"kind": "interna", "body": "x", "observed_revision": -1},
        {"kind": "interna", "body": "x", "observed_revision": 0, "visit": "y"},
    ],
)
def test_corpi_non_ammessi(amb: Amb, az: Azienda, corpo: dict[str, Any]) -> None:
    m, (a, *_) = tre(amb, az)
    r = amb.client.patch(amb.s(m.az, m.sede, "visits", a.id, "notes"), headers=m.h, json=corpo)
    assert r.status_code == 422, r.text


def test_il_testo_resta_fuori_da_storico_audit_outbox_e_log(
    amb: Amb, az: Azienda, caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]
) -> None:
    caplog.set_level(logging.DEBUG)
    m, (a, *_) = tre(amb, az)
    ok(scrivi(amb, m, a.id, "interna", "NOTARISERVATA"))
    ok(scrivi(amb, m, a.id, "istruzioni", "NOTARISERVATA"))
    uscite = capfd.readouterr()
    tutto = uscite.out + uscite.err + caplog.text
    with come(amb.owner, az.id) as c:
        for t in ("operational_history_event", "security_audit_event", "tec_outbox"):
            righe = c.execute(f"SELECT to_jsonb(x) FROM {t} x").fetchall()  # noqa: S608
            tutto += json.dumps(righe, default=str)
        eventi = c.execute("SELECT count(*) FROM operational_history_event WHERE event_type = %s", (note_visita.EVENTO,)).fetchone()  # fmt: skip
    assert "NOTARISERVATA" not in tutto and eventi == (2,)
