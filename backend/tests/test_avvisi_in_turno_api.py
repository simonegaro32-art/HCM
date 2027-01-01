"""L'app richiama l'attenzione solo in turno (W-CHT-013, W-CHT-015; CA-CHT-013-01, CA-CHT-015-01, SC-03-20, SV-26, GX-CHT-018; DEC-189;
DoR M09 §9). Turno spezzato vero, orologio finto del server. Dati SINTETICI."""

# ruff: noqa: E501, F811 (righe lunghe nei test; fixture importate)
from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

from hcm_backend import turno_adesso
from tests.parametri_ambiente import Amb
from tests.pian_ambiente import GIORNO
from tests.test_agenda_api import ok
from tests.test_annunci_api import miei as miei_annunci
from tests.test_annunci_api import pubblica
from tests.test_giri_api import alle, istante
from tests.test_messaggi_api import base, chat, elenco, mie, rientro, scrive, trasferito  # noqa: F401
from tests.test_notifiche_api import miei
from tests.test_sincronizzazione_api import giro, invia  # noqa: F401
from tests.variazioni_ambiente import amb, az  # noqa: F401
from tests.visite_ambiente import come

SPEZZATO = [("08:00", "10:00", "lavoro"), ("10:00", "10:30", "pausa"), ("10:30", "12:00", "lavoro"), ("14:00", "18:00", "lavoro")]  # fmt: skip


def turno_nuovo(amb: Amb, b: SimpleNamespace, tratti: list[tuple[str, str, str]]) -> None:
    with come(amb.owner, b.az.id) as k:
        prima: Any = k.execute(
            "UPDATE shift_revision SET superseded_at = now() WHERE operator_id = %s RETURNING id", (b.p.op,)
        ).fetchone()
        r: Any = k.execute(
            "INSERT INTO shift_revision (tenant_id, site_id, operator_id, service_date, revision_no, source_kind, supersedes_id, created_by) "
            "VALUES (%s, %s, %s, %s, 2, 'manuale', %s, %s) RETURNING id",
            (b.az.id, b.m.sede, b.p.op, GIORNO, prima[0], b.m.d),
        ).fetchone()
        for da, a, tipo in tratti:
            k.execute(
                "INSERT INTO shift_segment (tenant_id, shift_revision_id, period, kind) "
                "VALUES (%s, %s, tstzrange(%s, %s, '[)'), %s)",
                (b.az.id, r[0], alle(da), alle(a), tipo),
            )
        k.commit()


def adesso(amb: Amb, b: SimpleNamespace) -> tuple[bool, datetime | None]:
    """Che cosa sa il telefono; l'ufficio deve vedere la stessa cosa."""
    x = miei(amb, b.p)
    o = {v["operator_id"]: v["on_shift"] for v in elenco(amb, b.m, b.anna)["operators"]}
    assert o[b.p.op] == x["on_shift"] == (x["on_shift_since"] is not None)
    return x["on_shift"], x["on_shift_since"] and istante(x["on_shift_since"])


@pytest.mark.db
def test_ca_cht_013_e_015_solo_nel_turno_effettivo(amb: Amb, base: SimpleNamespace) -> None:
    b = base
    turno_nuovo(amb, b, SPEZZATO)
    # il messaggio arriva sempre; cambia solo se l'app puo farsi notare
    for ora, da in [
        ("07:30", None),
        ("08:00", "08:00"),
        ("10:15", "08:00"),  # pausa interna: resta abilitato
        ("11:00", "08:00"),
        ("12:00", None),  # la fine e gia fuori
        ("13:00", None),  # fra le due parti di un turno spezzato
        ("14:00", "14:00"),
        ("18:30", None),
    ]:
        rientro(amb, b, ora)
        assert adesso(amb, b) == (da is not None, da and istante(alle(da))), ora
        ok(scrive(amb, b.m, b.anna, b.p.op, f"alle {ora}"))
    x = mie(amb, b.p)
    assert x["unread_count"] == 8


@pytest.mark.db
def test_sc_03_20_urgente_nell_intervallo_si_conserva_e_si_riepiloga(amb: Amb, base: SimpleNamespace) -> None:
    """L'urgenza la apre l'operatore in turno; la risposta arriva nell'intervallo: silenzio, poi al rientro e da leggere e precedente."""
    b = base
    turno_nuovo(amb, b, SPEZZATO)
    rientro(amb, b, "11:50")
    urgente = chat(b.m.sede, "Serve aiuto", ora="11:49")
    urgente["payload"]["urgent"] = "true"
    assert invia(amb, b.p, urgente) == [("applied", None)]
    rientro(amb, b, "13:00")
    ok(scrive(amb, b.m, b.anna, b.p.op, "Arriva Bruno"))
    ok(pubblica(amb, b.m, b.anna))
    assert adesso(amb, b) == (False, None)
    rientro(amb, b, "14:01")
    [k] = mie(amb, b.p)["items"]
    [a] = miei_annunci(amb, b.p)["items"]
    turno, da = adesso(amb, b)
    assert turno and da is not None and k["unread_count"] == 1
    assert istante(k["last_message"]["sent_at"]) < da and istante(a["published_at"]) < da
    ok(scrive(amb, b.m, b.anna, b.p.op, "Tutto bene?"))  # una novita del turno
    [k] = mie(amb, b.p)["items"]
    assert k["unread_count"] == 2 and istante(k["last_message"]["sent_at"]) >= da


@pytest.mark.db
def test_ca_cht_018_in_assenza_niente_avvisi_e_l_ufficio_non_sa_perche(
    amb: Amb, base: SimpleNamespace
) -> None:
    b = base
    r = amb.client.post(
        amb.s(b.az, b.m.sede, "operators", b.p.op, "unavailability"), headers=b.m.h,
        json={"reason_code": "assenza_imprevista", "starts_at": alle("07:00"), "ends_at": alle("12:00")},
    )  # fmt: skip
    assert r.status_code == 201, r.text
    ok(scrive(amb, b.m, b.anna, b.p.op, "Riposati"))
    assert adesso(amb, b) == (False, None)
    [k] = elenco(amb, b.m, b.anna)["items"]
    assert k["can_write"] and not k["on_shift"] and "assen" not in str(k).lower()
    rientro(amb, b, "12:30")  # il turno era cominciato alle 8, ma lui c'e da mezzogiorno
    assert adesso(amb, b) == (True, istante(alle("12:00")))


@pytest.mark.db
def test_trasferito_il_turno_vale_dovunque_lavori(amb: Amb, base: SimpleNamespace) -> None:
    b = base
    ok(scrive(amb, b.m, b.anna, b.p.op, "Buon viaggio"))
    trasferito(amb, b, "09:00", "14:00")
    rientro(amb, b, "10:00")
    x = miei(amb, b.p)
    assert (x["on_shift"], istante(x["on_shift_since"])) == (True, istante(alle("08:00")))
    # la sede di prima sa solo che e altrove, non se sta lavorando
    e = elenco(amb, b.m, b.anna)
    assert {o["operator_id"]: o["on_shift"] for o in e["operators"]} == {b.p.op: None, b.q.op: True}
    assert [k["on_shift"] for k in e["items"]] == [None]


def ora(h: float) -> datetime:
    return istante(alle("00:00")) + timedelta(hours=h)


@pytest.mark.parametrize(
    ("tratti", "assenze", "quando", "atteso"),
    [
        ([], [], 9, None),
        ([(20, 24), (24, 30)], [], 26, 20),  # notte a cavallo dei giorni
        ([(8, 12), (11, 13), (13, 15)], [], 14, 8),
        ([(8, 12), (12.5, 15)], [], 14, 12.5),
        ([(8, 18)], [(None, 9)], 10, 9),
        ([(8, 18)], [(9, None)], 10, None),
        ([(8, 18)], [(9, 10)], 10, 10),
        ([(8, 18)], [(5, 6)], 10, 8),
        ([(8, 18)], [(10, 11)], 10, None),
    ],
)
def test_da_quando_e_in_turno(tratti: Any, assenze: Any, quando: float, atteso: float | None) -> None:
    def t(x: float | None) -> Any:
        return None if x is None else ora(x)

    coppie = [(ora(a), ora(b)) for a, b in tratti]
    assert turno_adesso.inizio(coppie, [(t(a), t(b)) for a, b in assenze], ora(quando)) == t(atteso)
