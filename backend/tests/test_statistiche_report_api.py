"""Calcoli in coda, risultati temporanei, file e modelli di report, via API (W-REP-007, W-REP-009; CA-REP-007-01, CA-REP-009-01;
HCM-11 §14 ST-T26, ST-T28, ST-T29, ST-T32, ST-T34; DEC-205...208; DoR M10 §8). Dati SINTETICI."""

# ruff: noqa: E501, F811 (righe lunghe nei test; fixture importate)
from __future__ import annotations

import asyncio
import uuid
from datetime import date, timedelta
from types import SimpleNamespace
from typing import Any

import psycopg
import pytest
from sqlalchemy.exc import OperationalError

from hcm_backend import jobs, riesame_job, statistiche, statistiche_job, statistiche_report
from tests.account_ambiente import Azienda, azienda_nuova
from tests.documenti_ambiente import leggi_csv, leggi_pdf, leggi_xlsx
from tests.parametri_ambiente import A, Amb, D, O
from tests.pian_ambiente import mondo, se
from tests.risorse_ambiente import Risorse, semina_risorse
from tests.statistiche_ambiente import Fatto, Tentativo, _superutente, semina
from tests.test_statistiche_api import MESE, chiedi
from tests.test_statistiche_economia_api import BASE, KM, RICAVO, e04, prezzi
from tests.variazioni_ambiente import amb, az  # noqa: F401

pytestmark = pytest.mark.db
T = Tentativo
G = date(2026, 10, 5)
ANNI = {  # oltre 366 giorni letti in tutto: in coda
    "period_start": "2025-11-01",
    "period_end": "2026-11-01",
    "comparison": {"kind": "periodo", "period_start": "2025-01-01", "period_end": "2025-04-01"},
}
SETTEMBRE = {"kind": "periodo", "period_start": "2026-09-01", "period_end": "2026-10-01"}
VISTA = {"label": "Mensile", "period": "mese_scorso", "show": "numeri"}
MODELLO = {"view": VISTA, "panels": ["esiti", "costi"], "format": "xlsx"}

CONFLITTO = (409, "conflitto_risorsa")


@pytest.fixture
def m(amb: Amb, az: Azienda) -> SimpleNamespace:
    return mondo(amb, az, giorni=())


def prendi(amb: Amb, m: SimpleNamespace, *parti: Any, h: Any = None, **q: Any) -> Any:
    return amb.client.get(amb.t(m.az, "reporting", *parti), headers=h or m.h, params=q)


def prepara(amb: Amb, m: SimpleNamespace, nome: str = "Mensile", h: Any = None, **corpo: Any) -> Any:
    r = amb.client.post(amb.t(m.az, "reporting", "exports"), headers=h or m.h, json={"label": nome, "query": {**MESE, **corpo}})  # fmt: skip
    return r


def lavora(amb: Amb, m: SimpleNamespace) -> list[str]:
    """Esegue i lavori in coda come farebbe il pool «statistiche»."""
    jobs.configura_worker(amb.banco.app)
    ids = amb.righe(m.az, "SELECT id, priorita FROM tec_job WHERE tipo = 'statistiche.calcolo' AND stato = 'in_coda' ORDER BY creato_il")  # fmt: skip
    assert all(p == "p4" or p == 4 for _, p in ids), ids
    return [jobs._esegui(str(m.az.id), str(i)) for i, _ in ids]


def sql(amb: Amb, m: SimpleNamespace, istruzione: str, *p: Any) -> None:
    with psycopg.connect(_superutente(amb.owner)) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(m.az.id),))
        c.execute("SET LOCAL session_replication_role = replica")
        c.execute(istruzione, p)


def codici(r: Any) -> tuple[int, str]:
    return r.status_code, r.json()["code"]


def test_ca_rep_009_una_domanda_lunga_va_in_coda_e_da_gli_stessi_numeri(amb: Amb, m: SimpleNamespace) -> None:
    semina(amb.owner, m, [Fatto(G, [T("completata")]), Fatto(date(2025, 3, 3), [T("non_eseguita")])])
    r = chiedi(amb, m.az, m.h, **ANNI)
    assert r.status_code == 202, r.text
    q = r.json()
    assert (q["state"], q["error"], q["label"], q["result"]) == ("in_attesa", None, None, None)
    assert chiedi(amb, m.az, m.h, **ANNI).json()["query_id"] == q["query_id"], "due clic, un lavoro solo"
    assert codici(prendi(amb, m, "exports", q["query_id"], "file", format="pdf"))[0] == 409, (
        "non ancora pronto"
    )
    assert lavora(amb, m) == ["completato"]
    pronto = prendi(amb, m, "queries", q["query_id"]).json()
    assert pronto["state"] == "pronto" and pronto["available_until"] > pronto["created_at"]
    # la stessa domanda calcolata subito ha gli stessi numeri
    amb_subito = pytest.MonkeyPatch()
    with amb_subito.context() as p:
        p.setattr(statistiche_report.ServizioReport, "giorni_subito", 10_000)
        subito = chiedi(amb, m.az, m.h, **ANNI).json()
    assert subito["results"] == pronto["result"]["results"] and subito["parts"] == pronto["result"]["parts"]
    assert prendi(amb, m, "exports").json() == {"items": []}, "una domanda della pagina non e un report"
    # ST-T34: un fatto nuovo si vede subito, il risultato di prima resta quello di prima
    semina(amb.owner, m, [Fatto(G, [T("completata", ora=15)])])
    nuova = chiedi(amb, m.az, m.h, **ANNI).json()
    assert nuova["query_id"] != q["query_id"] and lavora(amb, m) == ["completato"]

    def completate(x: str) -> float:
        righe = prendi(amb, m, "queries", x).json()["result"]["results"]
        return float(next(r["value"] for r in righe if r["metric_key"] == "KPI-VIS-04"))

    assert (completate(q["query_id"]), completate(nuova["query_id"])) == (1, 2)
    # consegna doppia del trasporto: il risultato non cambia
    assert asyncio.run(_esegui(amb, m, q["query_id"])) == {"esito": "niente_da_fare"}


async def _esegui(amb: Amb, m: SimpleNamespace, i: str) -> dict[str, Any]:
    motore = riesame_job.motore(amb.banco.app)
    try:
        return await statistiche_job.esegui(motore, m.az.id, uuid.UUID(i))
    finally:
        await motore.dispose()


def test_ca_rep_007_st_t28_due_periodi_tre_formati_gli_stessi_numeri(amb: Amb, m: SimpleNamespace) -> None:
    """E la tariffa e quella di allora: il report di settembre non cambia con il prezzo di ottobre."""
    sett = date(2026, 9, 7)
    ids = semina_risorse(amb.owner, m, Risorse(giri=[e04(), e04(giorno=sett, mezzo="m2", squadra=("z",))]))
    prezzi(amb, m, ids, *BASE, (RICAVO, "v1", 25, date(2020, 1, 1)), (RICAVO, "v2", 45, date(2020, 1, 1)), (KM, None, 1.0, date(2026, 10, 1)))  # fmt: skip
    r = prepara(amb, m, "Ottobre e settembre", comparison=SETTEMBRE)
    assert r.status_code == 202 and r.json()["label"] == "Ottobre e settembre"
    i = r.json()["query_id"]
    assert [(x["query_id"], x["state"]) for x in prendi(amb, m, "exports").json()["items"]] == [
        (i, "in_attesa")
    ]
    assert lavora(amb, m) == ["completato"]
    [voce] = prendi(amb, m, "exports").json()["items"]
    assert (voce["state"], voce["result"]) == ("pronto", None), "l'elenco non porta i numeri"
    esito = prendi(amb, m, "queries", i).json()["result"]
    km = {p: next(x["value"] for x in righe if x["metric_key"] == "KPI-ECO-05") for p, righe in (("ottobre", esito["results"]), ("settembre", esito["parts"][0]["results"]))}  # fmt: skip
    assert km == {"ottobre": pytest.approx(12), "settembre": pytest.approx(4.8)}, (
        "ogni periodo con la sua tariffa"
    )

    amb.banco.audit.eventi.clear()
    file = {f: prendi(amb, m, "exports", i, "file", format=f) for f in ("csv", "xlsx", "pdf")}
    for f, x in file.items():
        assert x.status_code == 200 and x.headers["content-disposition"] == f'attachment; filename="statistiche_2026-10-01_2026-10-31.{f}"'  # fmt: skip
        assert (x.headers["cache-control"], x.headers["x-content-type-options"]) == ("no-store", "nosniff")
    righe = leggi_csv(file["csv"].content)
    for periodo, misure in (("01/10/2026", esito["results"]), ("01/09/2026", esito["parts"][0]["results"])):
        scritti = {
            (x["Codice"], x["Misura"]): x for x in righe if x["Primo giorno"] == periodo and not x["Voce"]
        }
        for x in misure:
            y = scritti[x["metric_key"], x["measure"]]["Valore"]
            assert (float(y.replace(",", ".")) if y else None) == (None if x["value"] is None else pytest.approx(x["value"], abs=1e-5))  # fmt: skip
    fogli, testo = leggi_xlsx(file["xlsx"].content), "\n".join(leggi_pdf(file["pdf"].content))
    assert len(fogli["Dettaglio"]) == len(righe) + 1
    riga = next(x for x in fogli["Report"] if x and x[0] == "Costo dei chilometri")
    assert riga[1:] == [pytest.approx(12), pytest.approx(4.8), pytest.approx(7.2)]
    assert all(x in testo for x in ("Ottobre e settembre", "12,00 €", "4,80 €", "7,20 €"))
    # chi ha scaricato resta nel registro, con il formato ma senza numeri
    eventi = amb.eventi(m.az, "statistiche.esporta")
    assert [(e[1], e[2], str(e[4])) for e in eventi] == [("consentito", f, i) for f in ("csv", "xlsx", "pdf")]


def test_ogni_risposta_subito_si_scarica_e_restano_solo_le_ultime(
    amb: Amb, m: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(statistiche_report, "TENUTI", 2)
    nome = prepara(amb, m).json()["query_id"]
    sql(
        amb,
        m,
        "UPDATE report_run SET created_at = now() - interval '11 hours', expires_at = now() + interval '1 hour'",
    )
    assert lavora(amb, m) == ["completato"], "ha aspettato a lungo, ma si fa"
    assert amb.righe(m.az, "SELECT expires_at BETWEEN now() + interval '59 minutes' AND now() + interval '1 hour' FROM report_run") == [(True,)]  # fmt: skip
    ids = [chiedi(amb, m.az, m.h, period_end=f"2026-10-0{g}").json()["query_id"] for g in (2, 3, 4)]
    assert [prendi(amb, m, "queries", i).status_code for i in ids] == [404, 200, 200]
    assert prendi(amb, m, "queries", nome).json()["state"] == "pronto", (
        "un report con un nome resta la sua ora"
    )
    sql(amb, m, "DELETE FROM report_run WHERE id = %s", nome)
    assert leggi_csv(prendi(amb, m, "exports", ids[2], "file", format="csv").content)[0]["Ultimo giorno"] == "03/10/2026"  # fmt: skip
    assert prendi(amb, m, "exports", ids[2], "file", format="docx").status_code == 422
    # scaduto: non si apre piu, e il programmatore lo cancella anche se nessuno torna
    sql(amb, m, "UPDATE report_run SET created_at = now() - interval '2 hours', expires_at = now() - interval '1 second' WHERE id = %s", ids[1])  # fmt: skip
    assert codici(prendi(amb, m, "queries", ids[1])) == codici(prendi(amb, m, "queries", str(uuid.uuid4())))
    assert prendi(amb, m, "exports", ids[1], "file", format="csv").status_code == 404
    asyncio.run(riesame_job._report(amb.banco.app, m.az.id))
    assert amb.righe(m.az, "SELECT id::text FROM report_run") == [(ids[2],)]
    # un risultato del programma di prima non si apre: gli indicatori non sono piu gli stessi
    sql(amb, m, "UPDATE report_run SET metric_version = 'm10.0'")
    assert prendi(amb, m, "queries", ids[2]).status_code == 404


def test_st_t26_solo_la_direzione_e_solo_i_propri(amb: Amb, m: SimpleNamespace) -> None:
    i = chiedi(amb, m.az, m.h).json()["query_id"]
    modello = amb.client.post(amb.t(m.az, "reporting", "templates"), headers=m.h, json=MODELLO).json()["id"]
    altra = azienda_nuova(amb.owner)
    _, collega = amb.utente(m.az, D, [m.sede, m.az.s2])
    _, estranea = amb.utente(altra, D, [altra.s1])
    base = amb.t(m.az, "reporting")

    def tutte(h: Any) -> set[int]:
        v = {**h, **se("1")}
        r = [
            prendi(amb, m, "queries", i, h=h), prendi(amb, m, "exports", i, "file", h=h, format="csv"),
            amb.client.patch(f"{base}/templates/{modello}", headers=v, json=MODELLO), amb.client.delete(f"{base}/templates/{modello}", headers=v),
        ]  # fmt: skip
        return {x.status_code for x in r}

    assert tutte(collega) == {404}, "i risultati e i modelli sono personali, anche fra Direzioni"
    assert prendi(amb, m, "exports", h=collega).json() == prendi(amb, m, "templates", h=collega).json() == {"items": []}  # fmt: skip
    assert tutte(estranea) == {404}
    for ruolo in (A, O):
        chi, h = amb.utente(m.az, ruolo, [m.sede])
        if ruolo == A:
            for tipo in ("gdpr", "configurazione"):
                amb.delega(m.az, chi, m.d, m.sede, tipo)
        assert tutte(h) == {403}
        assert {prendi(amb, m, x, h=h).status_code for x in ("exports", "templates")} == {403}
        rotto = [amb.client.post(f"{base}/{x}", headers=h, json={"sql": 1}).status_code for x in ("exports", "templates")]  # fmt: skip
        assert rotto == [403, 403], "il ruolo si guarda prima del contenuto"
    assert amb.righe(m.az, "SELECT count(*) FROM report_run")[0][0] == 1


def test_st_t29_sede_o_ruolo_tolti_prima_e_dopo_il_calcolo(amb: Amb, m: SimpleNamespace) -> None:
    chi, h = amb.utente(m.az, D, [m.sede, m.az.s2])
    pronto = chiedi(amb, m.az, h).json()["query_id"]
    solo_prima = chiedi(amb, m.az, h, site_ids=[str(m.sede)]).json()["query_id"]
    in_coda = prepara(amb, m, h=h).json()["query_id"]
    sql(amb, m, "DELETE FROM account_site_scope WHERE account_id = %s AND site_id = %s", chi, m.az.s2)
    assert prendi(amb, m, "queries", pronto, h=h).status_code == 404
    assert prendi(amb, m, "exports", pronto, "file", h=h, format="pdf").status_code == 404
    assert prendi(amb, m, "exports", solo_prima, "file", h=h, format="pdf").status_code == 200
    assert prendi(amb, m, "exports", h=h).json() == {"items": []}
    assert lavora(amb, m) == ["completato"]
    assert amb.righe(m.az, "SELECT error_code, result FROM report_run WHERE id = %s", in_coda) == [("non_consentito", None)]  # fmt: skip
    # «tutte le sedi» valeva quelle di allora: una sede data dopo non entra in un risultato di prima
    altro = prepara(amb, m, "Dopo", h=h).json()["query_id"]
    sql(amb, m, "UPDATE account SET role_code = %s WHERE id = %s", A, chi)
    assert prendi(amb, m, "exports", solo_prima, "file", h=h, format="pdf").status_code == 403
    assert lavora(amb, m) == ["completato"]
    assert amb.righe(m.az, "SELECT error_code FROM report_run WHERE id = %s", altro) == [("non_consentito",)]


def test_un_calcolo_che_non_riesce_lo_dice(
    amb: Amb, m: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    lento = prepara(amb, m).json()["query_id"]
    with monkeypatch.context() as p:
        p.setattr(statistiche_job, "TOTALE_MS", 1)
        assert lavora(amb, m) == ["completato"], "non si ritenta: sarebbe lento anche dopo"
    x = prendi(amb, m, "queries", lento).json()
    assert (x["state"], x["error"], x["result"]) == ("fallito", "troppo_lento", None)
    assert codici(prendi(amb, m, "exports", lento, "file", format="csv"))[0] == 409

    # il database che cade e un guasto passeggero: il lavoro si ritenta, e dopo riesce
    caduto = prepara(amb, m, "Secondo").json()["query_id"]
    with monkeypatch.context() as p:

        async def cade(*_: Any) -> None:
            raise OperationalError("x", {}, psycopg.OperationalError("giu"))

        p.setattr(statistiche, "calcola", cade)
        with pytest.raises(jobs.ErroreTransitorio):
            _diretto(amb, m, caduto)
    assert prendi(amb, m, "queries", caduto).json()["state"] == "in_attesa"
    # finiti i tentativi il lavoro e fallito senza aver scritto niente: chi guarda lo sa
    sql(amb, m, "UPDATE tec_job SET stato = 'fallito' WHERE id = %s", caduto)
    assert prendi(amb, m, "queries", caduto).json()["error"] == "non_riuscito"


def _diretto(amb: Amb, m: SimpleNamespace, i: str) -> None:
    try:
        asyncio.run(_esegui(amb, m, i))
    except Exception as exc:
        raise jobs.ErroreTransitorio(exc.__class__.__name__) from None


def test_la_coda_ha_un_limite_per_azienda_e_una_domanda_sbagliata_non_ci_entra(
    amb: Amb, m: SimpleNamespace
) -> None:
    for corpo in (
        {"period_end": "2026-10-01"},
        {"site_ids": [str(uuid.uuid4())]},
        {"metrics": ["KPI-XXX-01"]},
    ):
        assert prepara(amb, m, **corpo).status_code in (404, 422)
    for nome in ("", "x" * 61, "a\nb"):
        assert prepara(amb, m, nome).status_code == 422
    assert amb.righe(m.az, "SELECT count(*) FROM tec_job WHERE tipo = 'statistiche.calcolo'") == [(0,)]
    for n in range(statistiche_report.IN_CODA_MASSIMI):
        assert prepara(amb, m, f"R{n}").status_code == 202
    assert codici(prepara(amb, m, "Uno di troppo")) == (503, statistiche.M_OCCUPATE)
    assert prepara(amb, m, "R0").status_code == 202, "lo stesso di prima non occupa un posto in piu"
    assert chiedi(amb, m.az, m.h).status_code == 200, "le domande brevi passano"
    altra = azienda_nuova(amb.owner)
    _, h = amb.utente(altra, D, [altra.s1])
    assert prepara(amb, SimpleNamespace(az=altra, h=h)).status_code == 202, "il limite e per azienda"
    assert lavora(amb, m) == ["completato"] * 5 and prepara(amb, m, "Adesso si").status_code == 202


def test_st_t32_un_modello_ricorda_le_scelte_e_non_avvia_niente(amb: Amb, m: SimpleNamespace) -> None:
    base = amb.t(m.az, "reporting", "templates")

    def crea(**x: Any) -> Any:
        return amb.client.post(base, headers=m.h, json={**MODELLO, **x})

    uno = crea()
    assert uno.status_code == 201 and uno.json()["version"] == 1 and uno.json()["view"]["label"] == "Mensile"
    i = uno.json()["id"]
    assert codici(crea(view={**VISTA, "label": "MENSILE"})) == CONFLITTO
    storti: tuple[dict[str, Any], ...] = ({"format": "docx"}, {"panels": []}, {"panels": ["esiti", "esiti"]}, {"panels": ["altro"]}, {"schedule": "ogni mese"}, {"email": "x"})  # fmt: skip
    for storto in storti:
        assert crea(**storto).status_code == 422
    assert crea(view={**VISTA, "label": "Annuale"}, format="pdf").status_code == 201
    assert [x["view"]["label"] for x in prendi(amb, m, "templates").json()["items"]] == ["Annuale", "Mensile"]

    nuovo = {**MODELLO, "view": {**VISTA, "label": "Mensile sedi", "show": "sedi"}, "format": "csv"}
    assert amb.client.patch(f"{base}/{i}", headers=m.h, json=nuovo).status_code == 428
    r = amb.client.patch(f"{base}/{i}", headers={**m.h, **se("1")}, json=nuovo)
    assert r.status_code == 200 and (r.json()["version"], r.json()["format"], r.json()["view"]["show"]) == (2, "csv", "sedi")  # fmt: skip
    for azione in ("patch", "delete"):
        extra = {"json": nuovo} if azione == "patch" else {}
        assert (
            getattr(amb.client, azione)(f"{base}/{i}", headers={**m.h, **se("1")}, **extra).status_code == 412
        )
    occupato = {**nuovo, "view": {**VISTA, "label": "annuale"}}
    assert codici(amb.client.patch(f"{base}/{i}", headers={**m.h, **se("2")}, json=occupato)) == CONFLITTO  # fmt: skip
    assert amb.client.delete(f"{base}/{i}", headers={**m.h, **se("2")}).status_code == 204
    assert amb.client.delete(f"{base}/{i}", headers={**m.h, **se("2")}).status_code == 404
    assert len(prendi(amb, m, "templates").json()["items"]) == 1
    # niente calcoli, niente lavori, niente avvisi
    for t in ("report_run", "tec_job"):
        assert amb.righe(m.az, f"SELECT count(*) FROM {t}") == [(0,)]  # noqa: S608
    for n in range(statistiche_report.MODELLI_MASSIMI - 1):
        assert crea(view={**VISTA, "label": f"M{n}"}).status_code == 201
    assert codici(crea(view={**VISTA, "label": "Troppi"})) == CONFLITTO
    percorsi = " ".join(p for p in amb.client.get("/openapi.json").json()["paths"] if "/reporting/" in p)
    assert not any(x in percorsi for x in ("schedul", "send", "recipient", "email"))


def test_due_calcoli_nello_stesso_momento_non_si_ostacolano(amb: Amb, m: SimpleNamespace) -> None:
    """Il primo toglie gli scaduti mentre il secondo sta leggendo: nessuno dei due fallisce."""
    for _ in range(3):
        chiedi(amb, m.az, m.h)
    sql(amb, m, "UPDATE report_run SET created_at = now() - interval '2 hours', expires_at = now() - interval '1 second'")  # fmt: skip
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(2) as due:
        assert {r.status_code for r in due.map(lambda _: chiedi(amb, m.az, m.h), range(4))} <= {200, 503}
    assert amb.righe(m.az, "SELECT count(*) FROM report_run WHERE expires_at < now()") == [(0,)]


def test_la_pulizia_che_non_riesce_non_toglie_i_numeri_a_chi_li_ha_chiesti(
    amb: Amb, m: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def cade(*_: Any) -> None:
        raise OperationalError("x", {}, psycopg.OperationalError("giu"))

    monkeypatch.setattr(statistiche_report, "pulisci", cade)
    r = chiedi(amb, m.az, m.h)
    assert r.status_code == 200 and prendi(amb, m, "queries", r.json()["query_id"]).status_code == 200


def test_la_domanda_pesante_si_riconosce_dai_giorni_letti_in_tutto(amb: Amb, m: SimpleNamespace) -> None:
    fine = date(2026, 11, 1)
    anno = {"period_start": str(fine - timedelta(days=366)), "period_end": str(fine)}
    assert chiedi(amb, m.az, m.h, **anno).status_code == 200
    prima = {"kind": "periodo", "period_start": "2024-01-01", "period_end": "2024-02-01"}
    assert chiedi(amb, m.az, m.h, **anno, comparison=prima).status_code == 202, "due periodi insieme"
    mesi = {"kind": "andamento", "step": "settimana"}
    assert chiedi(amb, m.az, m.h, period_start="2026-06-01", period_end=str(fine), comparison=mesi).status_code == 202  # fmt: skip
