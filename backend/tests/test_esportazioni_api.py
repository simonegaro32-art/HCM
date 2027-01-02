"""Esportazioni operative e modelli, via API (W-HUB-013; CA-HUB-013-01, GX-HUB-013; SV-06, SV-28, API-T32, API-T41; PER-039;
DEC-209…211; DoR M10 §9). Sessioni reali, ruolo applicativo, RLS FORCE, orologio finto 2030-01-07. Dati SINTETICI."""

# ruff: noqa: E501, F811 (righe lunghe nei test; fixture importate)
from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import psycopg
import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from hcm_backend import (
    annunci,
    avvisi,
    documento,
    esportazioni,
    esportazioni_dati,
    messaggi,
    permessi,
    storico,
)
from tests.account_ambiente import Azienda, azienda_nuova
from tests.documenti_ambiente import leggi_csv, leggi_pdf, leggi_xlsx
from tests.operatori_ambiente import inserisci_operatore
from tests.parametri_ambiente import A, Amb, D, O
from tests.pazienti_ambiente import COGNOME, NOME, VIA, inserisci_paziente
from tests.pian_ambiente import GIORNO, mondo, richiesta_pianificabile, se
from tests.statistiche_ambiente import Fatto, Tentativo, _superutente, semina
from tests.test_agenda_api import ok
from tests.test_annunci_api import apre, pubblica
from tests.test_messaggi_api import base, chat, rientro, scrive, ufficio  # noqa: F401
from tests.test_messaggi_urgenti_api import urgente
from tests.test_sincronizzazione_api import invia
from tests.variazioni_ambiente import amb, annulla_visita, az, conferma_occ  # noqa: F401
from tests.veicoli_ambiente import inserisci_veicolo

pytestmark = pytest.mark.db
PERIODO = {"period_start": GIORNO, "period_end": GIORNO}
VISITE = ["inizio", "paziente", "prestazione", "operatori", "veicolo", "stato"]
PAZIENTE = f"{COGNOME} {NOME}"
MODELLO = {"label": "Giro di oggi", "dataset": "visite", "columns": VISITE, "format": "xlsx", "filters": {"visit_state": "da_eseguire"}, "period": "oggi"}  # fmt: skip


def esporta(amb: Amb, m: Any, quale: str, colonne: list[str], h: Any = None, formato: str = "csv", sede: Any = None, **x: Any) -> Any:  # fmt: skip
    corpo = {"dataset": quale, "columns": colonne, "format": formato, **x}
    return amb.client.post(amb.s(m.az, sede or m.sede, "exports"), headers=h or m.h, json=corpo)


def righe(r: Any) -> list[list[str]]:
    assert r.status_code == 200, r.text
    return [list(x.values()) for x in leggi_csv(r.content)]


def elenchi(amb: Amb, m: Any, h: Any = None) -> dict[str, Any]:
    r = amb.client.get(amb.s(m.az, m.sede, "exports"), headers=h or m.h)
    return {x["dataset"]: x for x in ok(r)["items"]}


def codici(r: Any) -> tuple[int, str]:
    return r.status_code, (r.json().get("field_errors") or [{"code": r.json()["code"]}])[0]["code"]


@pytest.fixture
def v(amb: Amb, az: Azienda) -> SimpleNamespace:
    """Una visita confermata e una annullata, lo stesso giorno."""
    m = mondo(amb, az)
    _, occ = richiesta_pianificabile(amb, m, priority="urgente")
    m.visita = conferma_occ(amb, m, occ[0]["id"])
    _, altra = richiesta_pianificabile(amb, m)
    m.tolta = conferma_occ(amb, m, altra[0]["id"])
    assert annulla_visita(amb, m, m.tolta.id).status_code == 200
    return m


# --- CA-HUB-013-01 -----------------------------------------------------------------------------------------------------


def test_ca_hub_013_visite_filtrate_colonne_scelte_tre_formati_e_registro(
    amb: Amb, v: SimpleNamespace
) -> None:
    tutte = righe(esporta(amb, v, "visite", VISITE, **PERIODO))
    assert sorted(r[-1] for r in tutte) == ["Annullata", "Da eseguire"]
    amb.banco.audit.eventi.clear()
    filtri = {"visit_state": "da_eseguire", "priority": "urgente", "service_id": str(v.svc), "operator_id": v.visita.ops[0], "vehicle_id": v.visita.veicolo}  # fmt: skip
    r = esporta(amb, v, "visite", VISITE, filters=filtri, **PERIODO)
    [una] = righe(r)
    assert una[1] == PAZIENTE and una[5] == "Da eseguire" and una[0].startswith("03/06/2030 ")
    codice_sede = amb.righe(v.az, "SELECT code FROM site WHERE id = %s", v.sede)[0][0]
    assert list(leggi_csv(r.content)[0]) == ["Inizio concordato", "Paziente", "Prestazione", "Operatori", "Veicolo", "Stato"]  # fmt: skip
    assert (
        r.headers["content-disposition"]
        == f'attachment; filename="visite_{codice_sede}_{GIORNO}_{GIORNO}_filtrato.csv"'
    )
    assert r.headers["cache-control"].startswith("no-store") and r.headers["x-content-type-options"] == "nosniff"  # fmt: skip
    # l'ordine delle colonne e quello scelto, e i formati dicono la stessa cosa
    assert righe(esporta(amb, v, "visite", ["stato", "paziente"], filters=filtri, **PERIODO)) == [["Da eseguire", PAZIENTE]]  # fmt: skip
    foglio = leggi_xlsx(esporta(amb, v, "visite", VISITE, formato="xlsx", filters=filtri, **PERIODO).content)
    assert foglio["Dati"][1][1:] == una[1:] and isinstance(foglio["Dati"][1][0], float)
    info = {str(r[0]): r[1] for r in foglio["Informazioni"] if len(r) == 2}
    assert info["Righe"] == "1" and info["Periodo"] == "dal 03/06/2030 al 03/06/2030"
    assert str(info["Filtri"]).startswith("stato: Da eseguire; priorità: Urgente; prestazione: ")
    pdf = "\n".join(leggi_pdf(esporta(amb, v, "visite", VISITE, formato="pdf", filters=filtri, **PERIODO).content))  # fmt: skip
    assert COGNOME in pdf and "Contiene dati di persone" in pdf
    eventi = [e for e in amb.banco.audit.eventi if e.action_code == "esportazioni.persone.visite"]
    assert [(e.outcome, e.reason_code) for e in eventi] == [("consentito", x) for x in ("csv", "csv", "xlsx", "pdf")]  # fmt: skip
    assert {
        (e.actor_ref, e.scope_site_id, e.target_type, e.object_code, str(e.target_ref)) for e in eventi
    } == {(v.d, v.sede, "operator", "operativo.ricerca.esportare", v.visita.ops[0])}
    assert COGNOME not in repr(amb.banco.audit.eventi)
    # ogni filtro restringe davvero
    for solo in ({"priority": "ordinaria"}, {"visit_state": "annullata"}):
        assert [x[-1] for x in righe(esporta(amb, v, "visite", VISITE, filters=solo, **PERIODO))] == ["Annullata"]  # fmt: skip
    for nessuna in ({"operator_id": str(uuid.uuid4())}, {"vehicle_id": str(uuid.uuid4())}, {"service_id": str(uuid.uuid4())}):  # fmt: skip
        assert righe(esporta(amb, v, "visite", VISITE, filters=nessuna, **PERIODO)) == []
    altro = {"period_start": "2030-06-04", "period_end": "2030-06-30"}
    assert righe(esporta(amb, v, "visite", VISITE, **altro)) == []


def test_ca_hub_013_fuori_sede_e_negato(amb: Amb, v: SimpleNamespace) -> None:
    conto, h = amb.utente(v.az, A, [v.az.s2])
    amb.sede(h, v.az.s2)
    inserisci_operatore(amb.owner, v.az.id, v.az.s2, "ALTROVE1")
    amb.banco.audit.eventi.clear()
    assert esporta(amb, v, "visite", VISITE, h, **PERIODO).status_code == 404
    assert [(e.outcome, e.actor_ref) for e in amb.banco.audit.eventi] == [("negato", conto)]
    # nella propria sede escono solo le righe della propria sede, anche chiedendo un operatore dell'altra
    assert righe(esporta(amb, v, "visite", VISITE, h, sede=v.az.s2, **PERIODO)) == []
    r = esporta(amb, v, "visite", VISITE, h, "xlsx", v.az.s2, filters={"operator_id": v.visita.ops[0]}, **PERIODO)  # fmt: skip
    assert ["Filtri", "operatore: non più disponibile"] in leggi_xlsx(r.content)["Informazioni"]
    assert [x[0] for x in righe(esporta(amb, v, "operatori", ["codice"], h, sede=v.az.s2))] == ["ALTROVE1"]
    assert righe(esporta(amb, v, "pazienti", ["cognome"], h, sede=v.az.s2)) == []
    assert righe(esporta(amb, v, "veicoli", ["codice"], h, sede=v.az.s2)) == []
    ieri, domani = (str((datetime.now(UTC) + timedelta(days=g)).date()) for g in (-1, 1))
    assert righe(esporta(amb, v, "storico", ["evento"], h, sede=v.az.s2, period_start=ieri, period_end=domani)) == []  # fmt: skip
    # chi e prestato alla sede ha un nome nei filtri, anche se la sua sede non e fra quelle di chi esporta
    amb.righe(v.az, "INSERT INTO operator_site_assignment (tenant_id, operator_id, origin_site_id, destination_site_id, period, approved_by) "
              "VALUES (%s, %s, %s, %s, tstzrange('2030-01-01', '2030-02-01'), %s) RETURNING 1", v.az.id, v.visita.ops[0], v.sede, v.az.s2, v.d)  # fmt: skip
    r = esporta(amb, v, "visite", VISITE, h, "xlsx", v.az.s2, filters={"operator_id": v.visita.ops[0]}, **PERIODO)  # fmt: skip
    [filtri] = [x[1] for x in leggi_xlsx(r.content)["Informazioni"] if x[0] == "Filtri"]
    # il nome di una sede che non e fra le sue non esce, come nell'elenco degli operatori
    sue = righe(esporta(amb, v, "operatori", ["codice", "sede"], h, sede=v.az.s2))
    assert (
        {x[0]: x[1] for x in sue}["ALTROVE1"]
        != "Un'altra sede"
        == next(x[1] for x in sue if x[0] != "ALTROVE1")
    )
    assert str(filtri).startswith("operatore: ") and "non più" not in str(filtri)
    # la Direzione con due sedi esporta solo quella attiva
    assert codici(esporta(amb, v, "visite", VISITE, sede=v.az.s2, **PERIODO))[0] == 409
    # un'altra azienda non arriva nemmeno alla sede
    estranea = azienda_nuova(amb.owner)
    _, he = amb.utente(estranea, D, [estranea.s1])
    assert esporta(amb, v, "visite", VISITE, he, **PERIODO).status_code in (403, 404)


def test_gx_hub_013_un_modello_vale_dopo_il_cambio_di_sede_con_le_righe_di_quella_sede(
    amb: Amb, v: SimpleNamespace
) -> None:
    def rotta(sede: uuid.UUID, *altro: Any) -> str:
        return amb.s(v.az, sede, "export-templates", *altro)

    r = amb.client.post(rotta(v.sede), headers=v.h, json=MODELLO)
    assert r.status_code == 201, r.text
    salvato = r.json()
    assert salvato["version"] == 1 and "period_start" not in salvato
    s2 = v.az.s2
    amb.sede(v.h, s2)
    [letto] = ok(amb.client.get(rotta(s2), headers=v.h))["items"]
    assert letto == salvato
    scelte = {k: letto[k] for k in ("columns", "filters")}
    assert righe(esporta(amb, v, letto["dataset"], scelte["columns"], filters=scelte["filters"], sede=s2, **PERIODO)) == []  # fmt: skip
    amb.sede(v.h, v.sede)
    assert len(righe(esporta(amb, v, letto["dataset"], scelte["columns"], filters=scelte["filters"], **PERIODO))) == 1  # fmt: skip
    # si cambia con la versione vista, si elimina; un collega non lo vede e non lo tocca
    nuovo = {**MODELLO, "label": "Domani", "period": None}
    _, ha = amb.utente(v.az, A, [v.sede])
    amb.sede(ha, v.sede)
    i = salvato["id"]
    assert ok(amb.client.get(rotta(v.sede), headers=ha)) == {"items": [], "unusable": []}
    assert amb.client.patch(rotta(v.sede, i), headers={**ha, **se("1")}, json=nuovo).status_code == 404
    assert amb.client.delete(rotta(v.sede, i), headers={**ha, **se("1")}).status_code == 404
    r = amb.client.patch(rotta(v.sede, i), headers={**v.h, **se("1")}, json=nuovo)
    assert (r.status_code, r.json()["version"], r.json()["label"]) == (200, 2, "Domani")
    assert amb.client.patch(rotta(v.sede, i), headers={**v.h, **se("1")}, json=nuovo).status_code == 412
    assert codici(amb.client.post(rotta(v.sede), headers=v.h, json={**MODELLO, "label": "DOMANI"}))[0] == 409
    assert amb.client.delete(rotta(v.sede, i), headers={**v.h, **se("2")}).status_code == 204
    assert ok(amb.client.get(rotta(v.sede), headers=v.h))["items"] == []


def test_modelli_limite_scelte_sbagliate_e_colonne_che_non_ci_sono_piu(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, giorni=())
    u = amb.s(az, m.sede, "export-templates")
    storto: dict[str, Any]
    for storto in (
        {"columns": ["inizio", "inizio"]}, {"columns": ["citofono"]}, {"columns": []}, {"filters": {"channel": "sede"}}, {"period": "ieri"},
        {"filters": {"operator_id": str(uuid.uuid4())}}, {"label": " "}, {"dataset": "statistiche"}, {"dataset": "veicoli", "columns": ["codice"], "filters": {}},
    ):  # fmt: skip
        assert amb.client.post(u, headers=m.h, json={**MODELLO, **storto}).status_code == 422, storto
    for n in range(esportazioni.MODELLI_MASSIMI):
        assert amb.client.post(u, headers=m.h, json={**MODELLO, "label": f"M{n:02}"}).status_code == 201
    r = amb.client.post(u, headers=m.h, json=MODELLO)
    assert codici(r) == (409, "troppi_modelli")
    amb.righe(az, "UPDATE export_template SET spec = jsonb_set(spec, '{columns}', '[\"sparita\"]') WHERE label = 'M00' RETURNING 1")  # fmt: skip
    letti = ok(amb.client.get(u, headers=m.h))
    assert [x["label"] for x in letti["unusable"]] == ["M00"] and len(letti["items"]) == 19
    # quelli delle statistiche sono un'altra cosa
    assert ok(amb.client.get(amb.t(az, "reporting", "templates"), headers=m.h))["items"] == []


# --- valori, uno per uno -----------------------------------------------------------------------------------------------


def test_visita_completata_ogni_colonna_nell_ora_della_sede_e_nel_giorno_giusto(
    amb: Amb, v: SimpleNamespace
) -> None:
    def fatta(giorno: date, ora: float, **x: Any) -> Fatto:
        return Fatto(giorno, [Tentativo("completata", ora=ora, ritardo=5, durata=40, concordata=45, squadra=("a", "b"), squadra_prima=("c",), **x)])  # fmt: skip

    semina(amb.owner, v, [fatta(date(2030, 7, 1), 0.25), fatta(date(2030, 10, 26), 9), fatta(date(2030, 10, 28), 9),
                          Fatto(date(2030, 7, 2), [Tentativo("interrotta", squadra=("a",))])])  # fmt: skip
    # la squadra seminata non ha un'anagrafica: la si da a due persone, e una terza era nella revisione di prima
    chi = [inserisci_operatore(amb.owner, v.az.id, v.sede, f"SQ{i}") for i in range(3)]
    with psycopg.connect(_superutente(amb.owner)) as c:
        c.execute("SET LOCAL session_replication_role = replica")
        for i, o in enumerate(chi):
            c.execute(
                "UPDATE operator SET last_name = %s, first_name = 'X' WHERE id = %s", (f"Squadra{i}", o)
            )
        c.execute("UPDATE visit_execution SET arrived_at = started_at - interval '3 minutes' WHERE tenant_id = %s", (v.az.id,))  # fmt: skip
        vecchia = ("SELECT a.operator_id FROM visit_role_assignment a JOIN visit w ON w.id = a.visit_id WHERE a.tenant_id = %s "
                   "AND a.visit_schedule_revision_id <> w.current_schedule_revision_id AND a.operator_id NOT IN (SELECT id FROM operator) LIMIT 1")  # fmt: skip
        [prima] = c.execute(vecchia, (v.az.id,)).fetchone() or [None]
        nuove = c.execute("SELECT DISTINCT operator_id FROM visit_role_assignment WHERE tenant_id = %s AND operator_id NOT IN (SELECT id FROM operator) "
                          "AND operator_id <> %s", (v.az.id, prima)).fetchall()  # fmt: skip
        for vero, finto in zip(chi, [*(x[0] for x in nuove), prima], strict=True):
            c.execute(
                "UPDATE visit_role_assignment SET operator_id = %s WHERE operator_id = %s", (vero, finto)
            )
    colonne = ["inizio", "durata", "prestazione", "priorita", "operatori", "stato", "motivo", "arrivo", "iniziata", "finita"]  # fmt: skip
    prestazione = amb.righe(v.az, "SELECT name FROM service_catalog WHERE id = %s", v.svc)[0][0]
    estate = {"period_start": "2030-07-01", "period_end": "2030-07-01"}
    [una] = righe(esporta(amb, v, "visite", colonne, **estate))
    assert una == ["01/07/2030 00:15", "45", prestazione, "Ordinaria", "Squadra0 X, Squadra1 X", "Completata", "",
                   "01/07/2030 00:17", "01/07/2030 00:20", "01/07/2030 01:00"]  # fmt: skip
    r = esporta(amb, v, "visite", colonne, formato="xlsx", **estate)
    assert leggi_xlsx(r.content)["Dati"][1][0] == pytest.approx(47665 + 0.25 / 24)
    assert righe(esporta(amb, v, "visite", colonne, period_start="2030-06-30", period_end="2030-06-30")) == []
    autunno = righe(esporta(amb, v, "visite", ["inizio"], period_start="2030-10-26", period_end="2030-10-28"))
    assert autunno == [["26/10/2030 09:00"], ["28/10/2030 09:00"]], "prima e dopo il ritorno all'ora solare"
    luglio = {"period_start": "2030-07-01", "period_end": "2030-07-31"}
    [rotta] = righe(esporta(amb, v, "visite", ["stato", "motivo"], filters={"visit_state": "interrotta"}, **luglio))  # fmt: skip
    assert rotta == ["Interrotta", "Causa legata al paziente"]
    # una registrazione tolta da una riapertura non conta e non raddoppia la riga
    with psycopg.connect(_superutente(amb.owner)) as c:
        c.execute("SET LOCAL session_replication_role = replica")
        c.execute("UPDATE visit_execution SET active = false WHERE tenant_id = %s", (v.az.id,))
    assert righe(esporta(amb, v, "visite", ["stato", "finita"], **estate)) == [["Da eseguire", ""]]


def test_pazienti_e_fermi_ogni_colonna_al_suo_posto(amb: Amb, v: SimpleNamespace) -> None:
    with psycopg.connect(_superutente(amb.owner)) as c:
        c.execute("SET LOCAL session_replication_role = replica")
        c.execute("UPDATE patient_address SET contact_name = 'Zia Inventata', contact_phone = '055 0100999', postal_code = '50100', city = 'Firenze' "
                  "WHERE patient_id = %s", (v.paz,))  # fmt: skip
    dati = ["cognome", "nome", "telefono", "indirizzo", "cap", "citta", "referente", "telefono_referente"]
    assert righe(esporta(amb, v, "pazienti", dati)) == [
        [COGNOME, NOME, "055 0100123", f"{VIA} 7", "50100", "Firenze", "Zia Inventata", "055 0100999"]
    ]
    amb.righe(v.az, "INSERT INTO vehicle_unavailability (tenant_id, vehicle_id, period, reason_code, source, created_by) "
              "VALUES (%s, %s, tstzrange('2030-01-06 08:00+01', '2030-01-09 18:30+01'), 'manutenzione', 'manuale', %s) RETURNING 1", v.az.id, v.veicolo, v.d)  # fmt: skip
    [mezzo] = righe(esporta(amb, v, "veicoli", ["fermo", "motivo", "fermo_da", "fermo_fino"]))
    assert mezzo == ["Sì", "Manutenzione", "06/01/2030 08:00", "09/01/2030 18:30"]


# --- permessi ----------------------------------------------------------------------------------------------------------


def test_ogni_elenco_e_ogni_colonna_con_il_suo_permesso(amb: Amb, v: SimpleNamespace) -> None:
    assert list(elenchi(amb, v)) == list(esportazioni_dati.REGISTRO)
    casi: dict[str, tuple[str, list[str]]] = {
        "visite": ("operativo.calendario.consultare", ["stato"]), "operatori": ("operativo.operatori.gestire", ["codice"]),
        "veicoli": ("operativo.risorse.gestire", ["codice"]), "storico": (storico.CH_STORICO, ["evento"]),
        "pazienti": (storico.CH_PAZIENTE, ["cognome"]), "comunicazioni": ("operativo.comunicazioni.archivio", ["testo"]),
    }  # fmt: skip
    for quale, (chiave, colonne) in casi.items():
        a, h = amb.utente(v.az, A, [v.sede])
        amb.sede(h, v.sede)
        periodo = PERIODO if esportazioni_dati.REGISTRO[quale].periodo else {}  # type: ignore[index]
        assert quale in elenchi(amb, v, h)
        assert esporta(amb, v, quale, colonne, h, **periodo).status_code == 200, quale
        amb.nega(v.az, a, v.d, chiave, v.sede)
        assert quale not in elenchi(amb, v, h)
        assert esporta(amb, v, quale, colonne, h, **periodo).status_code == 403, quale
    # senza l'anagrafica la visita si esporta, il paziente no: ne nome, ne indirizzo, ne telefono
    a, h = amb.utente(v.az, A, [v.sede])
    amb.sede(h, v.sede)
    amb.nega(v.az, a, v.d, storico.CH_PAZIENTE, v.sede)
    visibili = {c["key"] for c in elenchi(amb, v, h)["visite"]["columns"]}
    assert visibili.isdisjoint({"paziente", "indirizzo", "telefono"}) and "operatori" in visibili
    for c in ("paziente", "indirizzo", "telefono"):
        assert esporta(amb, v, "visite", ["inizio", c], h, **PERIODO).status_code == 403
    # senza PER-039 niente, nemmeno i modelli
    amb.nega(v.az, a, v.d, esportazioni.CH_ESPORTA, v.sede)
    assert amb.client.get(amb.s(v.az, v.sede, "exports"), headers=h).status_code == 403
    assert esporta(amb, v, "veicoli", ["codice"], h).status_code == 403
    assert amb.client.get(amb.s(v.az, v.sede, "export-templates"), headers=h).status_code == 403


def test_operatore_senza_accesso_e_nessuna_statistica(amb: Amb, v: SimpleNamespace) -> None:
    _, h = amb.utente(v.az, O, [v.sede])
    for r in (
        amb.client.get(amb.s(v.az, v.sede, "exports"), headers=h), esporta(amb, v, "visite", VISITE, h, **PERIODO),
        amb.client.get(amb.s(v.az, v.sede, "export-templates"), headers=h), amb.client.post(amb.s(v.az, v.sede, "export-templates"), headers=h, json={}),
    ):  # fmt: skip
        assert r.status_code == 403, r.text
    _, a = amb.utente(v.az, A, [v.sede])
    amb.sede(a, v.sede)
    for quale in ("statistiche", "tariffe", "audit"):  # SV-06, API-T32
        assert esporta(amb, v, quale, ["valore"], a).status_code == 422


def test_paziente_non_piu_della_sede(amb: Amb, v: SimpleNamespace) -> None:
    colonne = ["paziente", "indirizzo", "telefono"]
    [una, _] = righe(esporta(amb, v, "visite", colonne, **PERIODO))
    assert una[0] == PAZIENTE and VIA in una[1]
    amb.righe(v.az, "UPDATE patient_site_access SET revoked_at = now(), revoked_by = %s WHERE patient_id = %s RETURNING 1", v.d, v.paz)  # fmt: skip
    assert righe(esporta(amb, v, "visite", colonne, **PERIODO)) == [["Nome non visibile", "", ""]] * 2
    assert righe(esporta(amb, v, "pazienti", ["cognome"])) == []


# --- gli altri elenchi -------------------------------------------------------------------------------------------------


def test_pazienti_operatori_veicoli(amb: Amb, v: SimpleNamespace) -> None:
    inserisci_paziente(amb.owner, v.az.id, v.sede, v.d, "Ada", "Abati")
    p = righe(esporta(amb, v, "pazienti", ["cognome", "nome", "telefono", "indirizzo", "citta"]))
    assert [x[:2] for x in p] == [["Abati", "Ada"], [COGNOME, NOME]]
    assert p[1][3] == f"{VIA} 7" and p[1][2] == "055 0100123"
    ops = righe(esporta(amb, v, "operatori", ["codice", "qualifiche", "guida", "stato"]))
    assert len(ops) == 2 and all(x[1] and x[2] in ("Sì", "No") and x[3] == "Attivo" for x in ops)
    senza = inserisci_operatore(amb.owner, v.az.id, v.sede, "SENZAQ")
    amb.righe(v.az, "UPDATE operator SET status = 'non_attivo', status_reason_code = 'altro' WHERE id = %s RETURNING 1", senza)  # fmt: skip
    assert len(righe(esporta(amb, v, "operatori", ["codice"], filters={"qualification_id": str(v.q)}))) == 2
    assert righe(esporta(amb, v, "operatori", ["codice"], filters={"status": "non_attivo"})) == [["SENZAQ"]]
    fermo = inserisci_veicolo(amb.owner, v.az.id, v.sede, "AAA", "FE111RM")
    amb.righe(v.az, "INSERT INTO vehicle_unavailability (tenant_id, vehicle_id, period, reason_code, source, created_by) "
              "VALUES (%s, %s, tstzrange('2030-01-01', NULL), 'guasto', 'manuale', %s) RETURNING 1", v.az.id, fermo, v.d)  # fmt: skip
    amb.banco.audit.eventi.clear()
    mezzi = righe(esporta(amb, v, "veicoli", ["codice", "targa", "fermo", "motivo", "fermo_fino"]))
    assert mezzi[0] == ["AAA", "FE111RM", "Sì", "Guasto", ""] and mezzi[1][2:] == ["No", "", ""]
    assert [e.action_code for e in amb.banco.audit.eventi] == [esportazioni.A_ESPORTA]


def test_storico_con_parole_e_nomi_secondo_i_permessi(amb: Amb, v: SimpleNamespace) -> None:
    # gli eventi portano l'istante del database, non quello dell'orologio finto
    ieri, domani = (str((datetime.now(UTC) + timedelta(days=g)).date()) for g in (-1, 1))
    colonne, periodo = ["quando", "evento", "soggetto", "autore", "motivo"], {"period_start": ieri, "period_end": domani}  # fmt: skip
    tutto = righe(esporta(amb, v, "storico", colonne, **periodo))
    fatti = [r[1] for r in tutto]
    assert {"Richiesta creata", "Visita confermata", "Visita annullata"} <= set(fatti)
    assert any(r[2].startswith(PAZIENTE) for r in tutto) and all(r[3] != "Nome non visibile" for r in tutto)
    assert [r[4] for r in tutto if r[1] == "Visita annullata"] == ["Lo chiede il paziente"]
    solo = righe(esporta(amb, v, "storico", colonne, filters={"event_type": "visita.annullata"}, **periodo))
    assert [r[1] for r in solo] == ["Visita annullata"]
    assert righe(esporta(amb, v, "storico", colonne, filters={"vehicle_id": str(uuid.uuid4())}, **periodo)) == []  # fmt: skip
    for f in ({"operator_id": v.visita.ops[0]}, {"vehicle_id": v.visita.veicolo}):
        suoi = [r[1] for r in righe(esporta(amb, v, "storico", colonne, filters=f, **periodo))]
        assert "Visita confermata" in suoi and "Richiesta creata" not in suoi
    a, h = amb.utente(v.az, A, [v.sede])
    amb.sede(h, v.sede)
    amb.nega(v.az, a, v.d, storico.CH_PAZIENTE, v.sede)
    amb.nega(v.az, a, v.d, storico.CH_RICHIESTE, v.sede)
    r = esporta(amb, v, "storico", colonne, h, **periodo)
    assert "richieste non ci sono" in elenchi(amb, v, h)["storico"]["note"]
    assert "richieste non ci sono" not in elenchi(amb, v)["storico"]["note"]
    assert COGNOME not in r.text and not [x for x in righe(r) if x[1].startswith("Richiesta")]


def test_comunicazioni_canale_e_annunci_mai_i_messaggi_individuali(amb: Amb, base: SimpleNamespace) -> None:
    b, m = base, base.m
    invia(amb, b.p, chat(m.sede, "Arrivo tardi\ndomani"))
    invia(amb, b.p, chat(m.sede, "SEGRETO fra noi", b.anna.id))
    invia(amb, b.q, urgente(m.sede, "Porta chiusa"))
    scrive(amb, m, b.anna, str(m.ops[0]), "Va bene")
    i = ok(pubblica(amb, m, b.anna, "Riunione"))["id"]
    rientro(amb, b, "08:10")
    assert apre(amb, b.p, i, "08:05").status_code == 204
    giorno = {"period_start": GIORNO, "period_end": GIORNO}
    colonne = ["dove", "autore", "titolo", "testo", "urgenza", "aperto_da"]
    r = esporta(amb, m, "comunicazioni", colonne, b.anna.h, **giorno)
    tutte = righe(r)
    assert sorted(x[3] for x in tutte) == [
        "Arrivo tardi\ndomani",
        "Giovedi alle 15",
        "Porta chiusa",
        "Va bene",
    ]
    assert "SEGRETO" not in r.text, "nemmeno a chi l'ha ricevuto"
    [annuncio] = [x for x in tutte if x[0] == "Annuncio"]
    assert annuncio[2] == "Riunione" and annuncio[5]
    assert [x[4] for x in tutte if x[3] == "Porta chiusa"] == ["In attesa"]
    op = {"operator_id": str(m.ops[0])}
    assert len(righe(esporta(amb, m, "comunicazioni", ["testo"], b.anna.h, filters=op, **giorno))) == 2
    assert righe(esporta(amb, m, "comunicazioni", ["titolo"], b.anna.h, filters={"channel": "annuncio"}, **giorno)) == [["Riunione"]]  # fmt: skip
    # ogni valore nella sua colonna
    amb.righe(b.az, "UPDATE account SET display_name = 'Anna Ufficio' WHERE id = %s RETURNING 1", b.anna.id)
    nome = {
        x: amb.righe(b.az, "SELECT last_name || ' ' || first_name FROM operator WHERE id = %s", x)[0][0]
        for x in map(str, m.ops)
    }
    scrive_ = {
        u: amb.righe(b.az, "SELECT display_name FROM account WHERE id = %s", u)[0][0] for u in (b.anna.id,)
    }
    intere = {x[2]: x for x in righe(esporta(amb, m, "comunicazioni", ["operatore", "autore", "testo"], b.anna.h, **giorno))}  # fmt: skip
    assert intere["Va bene"][:2] == [nome[str(m.ops[0])], scrive_[b.anna.id]]
    assert intere["Arrivo tardi\ndomani"][0] == nome[str(m.ops[0])] and intere["Arrivo tardi\ndomani"][1] != scrive_[b.anna.id]  # fmt: skip
    assert intere["Giovedi alle 15"][:2] == ["", scrive_[b.anna.id]]
    # l'altra sede, lo stesso giorno, non ha niente
    _, altrove = amb.utente(b.az, A, [b.az.s2])
    amb.sede(altrove, b.az.s2)
    assert righe(esporta(amb, m, "comunicazioni", ["testo"], altrove, sede=b.az.s2, **giorno)) == []
    # un permesso in meno, un ramo in meno
    for chiave, resta in ((messaggi.CH_CANALE, {"Annuncio"}), (annunci.CH_LEGGI, {"Canale di sede"})):
        u = ufficio(amb, m)
        amb.nega(b.az, u.id, m.d, chiave, m.sede)
        assert {x[0] for x in righe(esporta(amb, m, "comunicazioni", ["dove"], u.h, **giorno))} == resta
        vietato = {"channel": "sede" if chiave == messaggi.CH_CANALE else "annuncio"}
        assert esporta(amb, m, "comunicazioni", ["dove"], u.h, filters=vietato, **giorno).status_code == 403
        assert "il tuo accesso non comprende" in elenchi(amb, m, u.h)["comunicazioni"]["note"]
        info = leggi_xlsx(esporta(amb, m, "comunicazioni", ["dove"], u.h, "xlsx", **giorno).content)[
            "Informazioni"
        ]
        assert any("il tuo accesso non comprende" in str(x[0]) for x in info)
    amb.nega(b.az, u.id, m.d, annunci.CH_APERTURE, m.sede)
    assert esporta(amb, m, "comunicazioni", ["aperto_da"], u.h, **giorno).status_code == 403
    amb.nega(b.az, u.id, m.d, messaggi.CH_CANALE, m.sede)
    assert esporta(amb, m, "comunicazioni", ["testo"], u.h, **giorno).status_code == 403
    # l'esportazione dei dati di una persona dice quante, mai che cosa
    conto = amb.righe(b.az, "SELECT id FROM account WHERE operator_id = %s", str(m.ops[0]))[0][0]
    r = amb.client.post(amb.t(b.az, "privacy", "exports"), headers=m.h, json={"account_id": str(conto), "purpose_code": "richiesta_interessato"})  # fmt: skip
    assert r.status_code == 200, r.text
    assert {x["kind"]: x["count"] for x in r.json()["communications"]} == {"messaggi_canale_sede": 1, "messaggi_individuali": 1, "annunci_aperti": 1}  # fmt: skip
    assert "SEGRETO" not in r.text and "Arrivo tardi" not in r.text and "Riunione" not in r.text
    r = amb.client.post(amb.t(b.az, "privacy", "exports"), headers=m.h, json={"account_id": str(b.anna.id), "purpose_code": "richiesta_interessato"})  # fmt: skip
    suoi = {x["kind"]: x for x in r.json()["communications"]}
    assert {k: x["count"] for k, x in suoi.items()} == {"messaggi_canale_sede": 1, "annunci_pubblicati": 1}
    assert all(x["first_at"] <= x["last_at"] for x in suoi.values())


# --- limiti e guasti ---------------------------------------------------------------------------------------------------


def test_troppe_righe_non_si_troncano_e_periodi_sbagliati(
    amb: Amb, v: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    for periodo, codice in (
        ({"period_start": "2030-06-04", "period_end": "2030-06-03"}, "periodo_non_valido"),
        ({"period_start": "2029-06-01", "period_end": "2030-06-02"}, "periodo_troppo_ampio"),
        ({"period_start": "0001-01-01", "period_end": "0001-01-02"}, "periodo_non_valido"),
        ({"period_start": "9999-12-30", "period_end": "9999-12-31"}, "periodo_non_valido"),
    ):
        assert codici(esporta(amb, v, "visite", VISITE, **periodo)) == (422, codice)
    anno = {"period_start": "2030-01-01", "period_end": "2031-01-01"}
    assert len(righe(esporta(amb, v, "visite", VISITE, **anno))) == 2
    for x in ({}, {"period_start": GIORNO}):
        assert esporta(amb, v, "visite", VISITE, **x).status_code == 422
    assert esporta(amb, v, "veicoli", ["codice"], **PERIODO).status_code == 422
    molte = list(esportazioni_dati.REGISTRO["visite"].colonne)
    assert esporta(amb, v, "visite", molte[:9], formato="pdf", **PERIODO).status_code == 422
    assert esporta(amb, v, "visite", molte[:8], formato="pdf", **PERIODO).status_code == 200
    assert len(righe(esporta(amb, v, "visite", molte, **PERIODO))) == 2, "tutte le colonne si leggono"
    amb.banco.audit.eventi.clear()
    monkeypatch.setattr(esportazioni.ServizioEsportazioni, "righe_massime", 1)
    assert codici(esporta(amb, v, "visite", VISITE, **PERIODO)) == (422, "troppe_righe")
    assert not [e for e in amb.banco.audit.eventi if e.outcome == "consentito"], (
        "niente file, niente concesso"
    )
    assert esporta(amb, v, "operatori", ["codice"]).status_code == 200, "senza periodo il limite e un altro"
    monkeypatch.setattr(esportazioni.ServizioEsportazioni, "righe_anagrafica", 1)
    assert codici(esporta(amb, v, "operatori", ["codice"])) == (422, "troppe_righe")
    monkeypatch.setattr(esportazioni.ServizioEsportazioni, "righe_massime", 2)
    assert len(righe(esporta(amb, v, "visite", VISITE, **PERIODO))) == 2


def test_tutte_le_colonne_di_ogni_elenco(amb: Amb, v: SimpleNamespace) -> None:
    for quale, d in esportazioni_dati.REGISTRO.items():
        r = esporta(amb, v, quale, list(d.colonne), formato="xlsx", **(PERIODO if d.periodo else {}))
        assert r.status_code == 200, (quale, r.text)
        assert leggi_xlsx(r.content)["Dati"][0] == [c.titolo for c in d.colonne.values()]
        for f in d.filtri:
            valore = {"visit_state": "annullata", "priority": "urgente", "status": "attivo", "event_type": "visita.annullata", "channel": "sede"}.get(f, str(uuid.uuid4()))  # fmt: skip
            r = esporta(amb, v, quale, [next(iter(d.colonne))], filters={f: valore}, **(PERIODO if d.periodo else {}))  # fmt: skip
            assert r.status_code == 200, (quale, f, r.text)


def test_la_lettura_ha_davvero_un_limite_di_tempo(
    amb: Amb, v: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def dorme(conn: Any, *_: Any) -> Any:
        await conn.execute(text("SELECT pg_sleep(5)"))

    monkeypatch.setattr(esportazioni, "_TEMPO", text("SET LOCAL statement_timeout = 100"))
    monkeypatch.setattr(esportazioni_dati, "leggi", dorme)
    assert esporta(amb, v, "visite", VISITE, **PERIODO).json()["code"] == "esportazione_troppo_lenta"


def test_occupate_lente_e_posto_sempre_liberato(
    amb: Amb, v: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    vero = esportazioni_dati.leggi

    class Tolta(Exception):
        sqlstate = "57014"

    async def lenta(*_: Any, **__: Any) -> Any:
        raise OperationalError("x", {}, Tolta())

    monkeypatch.setattr(esportazioni_dati, "leggi", lenta)
    for _ in range(esportazioni.INSIEME + 1):
        r = esporta(amb, v, "visite", VISITE, **PERIODO)
        assert (r.status_code, r.json()["code"]) == (503, "esportazione_troppo_lenta")
    monkeypatch.setattr(esportazioni_dati, "leggi", vero)
    monkeypatch.setattr(esportazioni.ServizioEsportazioni, "attesa_s", 0.05)
    acquisisci = asyncio.Semaphore.acquire

    async def mai(self: asyncio.Semaphore) -> bool:
        await asyncio.sleep(1)
        return True

    monkeypatch.setattr(asyncio.Semaphore, "acquire", mai)
    r = esporta(amb, v, "visite", VISITE, **PERIODO)
    assert (r.status_code, r.json()["code"]) == (503, "esportazioni_occupate")
    monkeypatch.setattr(asyncio.Semaphore, "acquire", acquisisci)
    assert esporta(amb, v, "visite", VISITE, **PERIODO).status_code == 200


def test_sv_28_molti_elenchi_di_persone_in_un_ora_avvisano_la_direzione_senza_bloccare(
    amb: Amb, v: SimpleNamespace
) -> None:
    a, h = amb.utente(v.az, A, [v.sede])
    amb.sede(h, v.sede)

    def avvisi_() -> list[tuple[Any, ...]]:
        return amb.righe(v.az, "SELECT severity, occurrences FROM security_alert WHERE rule_code = 'export_anomalo' AND subject_ref = %s", a)  # fmt: skip

    for _ in range(4):  # i veicoli non sono persone
        assert esporta(amb, v, "veicoli", ["codice"], h).status_code == 200
    for _ in range(avvisi.SOGLIA_ESPORTA_PERSONE - 1):
        assert esporta(amb, v, "pazienti", ["cognome"], h).status_code == 200
    assert avvisi_() == []
    assert esporta(amb, v, "visite", VISITE, h, **PERIODO).status_code == 200
    assert avvisi_() == [("media", 1)]
    assert esporta(amb, v, "operatori", ["cognome"], h).status_code == 200
    assert avvisi_() == [("media", 2)]
    # le esportazioni dei dati di una persona hanno un avviso loro, che queste non coprono
    for _ in range(avvisi.SOGLIA_EXPORT):
        corpo = {"account_id": str(a), "purpose_code": "richiesta_interessato"}
        assert amb.client.post(amb.t(v.az, "privacy", "exports"), headers=v.h, json=corpo).status_code == 200
    righe_ = amb.righe(v.az, "SELECT count(*) FROM security_alert WHERE rule_code = 'export_anomalo' AND subject_ref = %s", v.d)  # fmt: skip
    assert righe_ == [(1,)]


def test_il_registro_degli_elenchi_e_coerente() -> None:
    chiavi = set(permessi.CATALOGO)
    for quale, d in esportazioni_dati.REGISTRO.items():
        assert {*d.permessi, *(c.permesso for c in d.colonne.values() if c.permesso)} <= chiavi, quale
        assert all(len(c.sql) == len(d.rami) for c in d.colonne.values()), quale
        proposte = [c for c in d.colonne.values() if c.base]
        assert 0 < len(proposte) <= esportazioni.COLONNE_PDF, "le colonne proposte stanno in un PDF"
        assert len(d.colonne) <= 20
    assert set(documento.TIPI) == {"pdf", "xlsx", "csv"}
