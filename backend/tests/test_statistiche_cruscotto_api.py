"""Pagina delle statistiche: disposizione e viste salvate (W-REP-001, W-REP-006; CA-REP-001-01; TV-REP-001; DEC-204; DoR M10 §7).
Dati SINTETICI."""

# ruff: noqa: E501, F811 (righe lunghe nei test; fixture importate)
from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from typing import Any

import pytest

from hcm_backend import statistiche_cruscotto
from hcm_backend.statistiche_cruscotto import PANNELLI
from tests.account_ambiente import Azienda, azienda_nuova
from tests.parametri_ambiente import A, Amb, D, O
from tests.pian_ambiente import mondo
from tests.variazioni_ambiente import amb, az  # noqa: F401
from tests.visite_ambiente import come

pytestmark = pytest.mark.db
VISTA = {"label": "Mese scorso", "period": "mese_scorso", "show": "numeri"}
ANDAMENTO = {
    "label": "Puntualità", "is_default": True, "period": "date", "period_start": "2026-01-01", "period_end": "2026-07-01",
    "show": "andamento", "step": "mese", "metric": "KPI-VIS-12", "filters": {"priority": "urgente"},
}  # fmt: skip


@pytest.fixture
def m(amb: Amb, az: Azienda) -> SimpleNamespace:
    return mondo(amb, az, giorni=())


def pannelli(*primi: str, nascosti: tuple[str, ...] = ()) -> list[dict[str, Any]]:
    return [
        {"panel": p, "visible": p not in nascosti} for p in (*primi, *(x for x in PANNELLI if x not in primi))
    ]


def leggi(amb: Amb, az: Azienda, h: Any) -> Any:
    return amb.client.get(amb.t(az, "reporting", "dashboard-preference"), headers=h)


def salva(amb: Amb, az: Azienda, h: Any, versione: int | None, **corpo: Any) -> Any:
    testa = h if versione is None else {**h, "If-Match": f'"{versione}"'}
    return amb.client.put(
        amb.t(az, "reporting", "dashboard-preference"), headers=testa, json={"panels": pannelli(), "views": [], **corpo}
    )  # fmt: skip


def test_ca_rep_001_la_pagina_si_personalizza_e_resta(amb: Amb, m: SimpleNamespace) -> None:
    r = leggi(amb, m.az, m.h)
    assert r.status_code == 200 and r.headers["etag"] == '"0"'
    assert r.json() == {"panels": pannelli(), "views": [], "version": 0}
    mia = pannelli("margini", "esiti", nascosti=("viaggi", "motivi"))
    r = salva(amb, m.az, m.h, 0, panels=mia, views=[VISTA, {**ANDAMENTO, "site_ids": [str(m.sede)]}])
    assert r.status_code == 200 and r.headers["etag"] == '"1"', r.text
    assert leggi(amb, m.az, m.h).json() == r.json()
    assert r.json()["panels"] == mia
    assert [v["label"] for v in r.json()["views"]] == ["Mese scorso", "Puntualità"]
    assert r.json()["views"][0]["site_ids"] is None, "tutte, anche quelle che arriveranno"
    assert r.json()["views"][1] == {**ANDAMENTO, "site_ids": [str(m.sede)], "compare": None, "compare_start": None, "compare_end": None,
                                    "filters": {"service_id": None, "priority": "urgente", "kind": None}}  # fmt: skip
    # un salvataggio sostituisce tutto
    assert salva(amb, m.az, m.h, 1).json() == {"panels": pannelli(), "views": [], "version": 2}


def test_ognuno_ha_la_sua_e_la_pagina_iniziale_resta_quella(amb: Amb, m: SimpleNamespace) -> None:
    casa = [{"panel": p, "visible": True, "wide": False} for p in ("bozze", "riepilogo", "visite", "da_pianificare", "operatori", "veicoli")]  # fmt: skip
    hs = {**amb.sede(m.h, m.sede), "If-Match": '"0"'}
    assert amb.client.put(amb.s(m.az, m.sede, "dashboard-preference"), headers=hs, json={"panels": casa}).status_code == 200  # fmt: skip
    _, collega = amb.utente(m.az, D, [m.sede])
    assert leggi(amb, m.az, m.h).json()["version"] == 0, "la pagina iniziale non e questa"
    assert salva(amb, m.az, m.h, 0, views=[VISTA]).status_code == 200
    assert leggi(amb, m.az, collega).json() == {"panels": pannelli(), "views": [], "version": 0}
    assert salva(amb, m.az, collega, 0).status_code == 200
    assert len(leggi(amb, m.az, m.h).json()["views"]) == 1
    r = amb.client.get(amb.s(m.az, m.sede, "dashboard-preference"), headers=amb.sede(m.h, m.sede)).json()
    assert r["panels"] == casa and r["version"] == 1
    altra = azienda_nuova(amb.owner)
    _, estranea = amb.utente(altra, D, [altra.s1])
    assert leggi(amb, m.az, estranea).status_code == salva(amb, m.az, estranea, 0).status_code == 404


def test_solo_la_direzione_anche_con_deleghe_e_corpo_rotto(amb: Amb, m: SimpleNamespace) -> None:
    for ruolo in (A, O):
        chi, h = amb.utente(m.az, ruolo, [m.sede])
        if ruolo == A:
            for tipo in ("gdpr", "configurazione"):
                amb.delega(m.az, chi, m.d, m.sede, tipo)
        assert leggi(amb, m.az, h).status_code == 403
        assert salva(amb, m.az, h, 0).status_code == 403
        assert salva(amb, m.az, h, None, panels="x").status_code == 403
    negati = [e[:3] for e in amb.eventi(m.az, "statistiche")]
    assert len(negati) == 6 and {e[1:] for e in negati} == {("negato", "ruolo_non_consentito")}
    with come(amb.owner, m.az.id) as c:
        assert c.execute("SELECT count(*) FROM dashboard_preference").fetchone() == (0,)


def test_due_finestre_non_si_sovrascrivono(amb: Amb, m: SimpleNamespace) -> None:
    assert salva(amb, m.az, m.h, None).status_code == 428
    with ThreadPoolExecutor(2) as due:
        esiti = sorted(r.status_code for r in due.map(lambda v: salva(amb, m.az, m.h, 0, views=[v]), (VISTA, ANDAMENTO)))  # fmt: skip
    assert esiti == [200, 412]
    assert salva(amb, m.az, m.h, 7).status_code == 412
    assert leggi(amb, m.az, m.h).json()["version"] == 1


def test_una_vista_non_dice_se_una_sede_esiste(amb: Amb, m: SimpleNamespace) -> None:
    """La vista ricorda e basta: se la sede non e piu del mandato lo dice il calcolo, che rilegge i permessi."""
    _, parziale = amb.utente(m.az, D, [m.sede])
    sedi = [str(m.sede), str(m.az.s2), str(uuid.uuid4())]
    r = salva(amb, m.az, parziale, 0, views=[{**VISTA, "site_ids": sedi}])
    assert r.status_code == 200 and r.json()["views"][0]["site_ids"] == sedi
    corpo = {"period_start": "2026-10-01", "period_end": "2026-11-01", "site_ids": sedi}
    assert (
        amb.client.post(amb.t(m.az, "reporting", "queries"), headers=parziale, json=corpo).status_code == 404
    )


def test_solo_scelte_da_elenchi_chiusi(amb: Amb, m: SimpleNamespace) -> None:
    def vista(**x: Any) -> dict[str, Any]:
        return {"views": [{**VISTA, **x}]}

    for corpo in (
        {"panels": pannelli()[1:]},
        {"panels": [*pannelli()[1:], pannelli()[1]]},
        {"panels": [{"panel": "operatore"}, *pannelli()[1:]]},
        {"views": [VISTA, {**VISTA, "label": "MESE scorso"}]},
        {"views": [{**VISTA, "is_default": True}, {**VISTA, "label": "Altra", "is_default": True}]},
        {"views": [{**VISTA, "label": f"v{i}"} for i in range(statistiche_cruscotto.VISTE_MASSIME + 1)]},
        vista(label="  "), vista(label="a\nb"), vista(label="x" * 61), vista(formula="a/b"), vista(target=90),
        vista(period="date"), vista(period_start="2026-01-01"), vista(period="date", period_start="2026-02-01", period_end="2026-02-01"),
        vista(show="periodo"), vista(compare="precedente"), vista(show="periodo", compare="date"),
        vista(show="andamento"), vista(show="andamento", step="mese"), vista(step="mese", metric="KPI-VIS-04"),
        vista(show="andamento", step="mese", metric="KPI-VIS-19"), vista(show="andamento", step="mese", metric="a; DROP"),
        vista(site_ids=[]), vista(filters={"operator_id": str(uuid.uuid4())}),
    ):  # fmt: skip
        assert salva(amb, m.az, m.h, 0, **corpo).status_code == 422, corpo
    assert salva(amb, m.az, m.h, 0, **vista(show="periodo", compare="date", compare_start="2025-01-01", compare_end="2025-02-01")).status_code == 200  # fmt: skip


def test_la_vista_piu_grande_ci_sta(amb: Amb, m: SimpleNamespace) -> None:
    sedi = [str(uuid.uuid4()) for _ in range(200)]
    viste = [
        {**ANDAMENTO, "is_default": False, "label": f"{i}" + "à" * 59, "site_ids": sedi} for i in range(10)
    ]
    assert salva(amb, m.az, m.h, 0, views=viste).status_code == 200


def test_un_gruppo_nuovo_va_in_fondo_e_uno_tolto_sparisce(amb: Amb, m: SimpleNamespace) -> None:
    salva(amb, m.az, m.h, 0, panels=pannelli("motivi"))
    with come(amb.owner, m.az.id) as c:
        c.execute("UPDATE dashboard_preference SET layout_spec = jsonb_set(layout_spec, '{panels}', '[{\"panel\": \"vecchio\", \"visible\": true}, {\"panel\": \"motivi\", \"visible\": false}]')")  # fmt: skip
        c.commit()
    p = leggi(amb, m.az, m.h).json()["panels"]
    assert p[0] == {"panel": "motivi", "visible": False}
    assert [x["panel"] for x in p[1:]] == [x for x in PANNELLI if x != "motivi"]


def test_una_vista_non_piu_ammessa_si_lascia_fuori(amb: Amb, m: SimpleNamespace) -> None:
    salva(amb, m.az, m.h, 0, views=[{**VISTA, "label": "Mia"}, {**VISTA, "label": "Vecchia"}])
    with come(amb.owner, m.az.id) as c:
        c.execute("UPDATE dashboard_preference SET layout_spec = jsonb_set(jsonb_set(layout_spec, '{views,1,show}', '\"andamento\"'), '{views,1,metric}', '\"KPI-TOLTO\"')")  # fmt: skip
        c.commit()
    letta = leggi(amb, m.az, m.h)
    assert letta.status_code == 200 and [v["label"] for v in letta.json()["views"]] == ["Mia"]
    assert (
        salva(amb, m.az, m.h, letta.json()["version"], views=[{**VISTA, "label": "Mia"}]).status_code == 200
    )


def test_si_cancella_con_l_account(amb: Amb, m: SimpleNamespace, app_dsn: str) -> None:
    from hcm_backend.hub_personale import CANCELLA_ACCOUNT

    assert salva(amb, m.az, m.h, 0).status_code == 200
    with come(app_dsn, m.az.id) as c:  # il ruolo del server puo farlo, e prende anche la riga senza sede
        for q in CANCELLA_ACCOUNT:
            c.execute(str(q).replace(":t", "%(t)s").replace(":id", "%(id)s"), {"t": m.az.id, "id": m.d})
        assert c.execute("SELECT count(*) FROM dashboard_preference").fetchone() == (0,)
