"""Architettura delle rotte di sede (W-HUB-016): senza database, sempre eseguita (mai SKIPPED).

Ogni rotta `S` e riconosciuta dal segmento parametrico dopo `sites`; se non e esattamente `{site_id}` e un
difetto (la guardia legge solo `site_id` dal percorso). Deve usare UNA volta la guardia `sessione_sede` (che
dipende da `sessione_tenant`), non leggere `site_id` ne `tenant_id` dal percorso e, se scrive (metodo non di
lettura), richiamare `sedi.verifica_in` nella propria transazione (TOCTOU). Il controllo e esso stesso
provato su rotte difettose. App con `engine=None` (nessun database) e la rotta di prova.
"""

from __future__ import annotations

import ast
import inspect
import textwrap
import uuid
from typing import Any

from fastapi import Depends, FastAPI
from fastapi.routing import APIRoute

from hcm_backend import audit
from hcm_backend.config import Settings
from hcm_backend.main import create_app
from tests.account_ambiente import Orologio
from tests.auth_ambiente import CHIAVE_TICKET, CHIAVE_TOTP
from tests.sede_ambiente import PERCORSO, aggiungi_prova

LETTURA = {"GET", "HEAD", "OPTIONS"}
ROTTE_DI_SEDE_DI_PRODUZIONE = (
    "/api/v1/tenants/{tenant_id}/sites/{site_id}",  # PATCH S (W-CFG-002) e GET S (W-CFG-004)
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/parameters",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/parameters/{key}",  # PUT e DELETE
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/operators",  # GET e POST (W-STA-001)
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/operators/{operator_id}",  # GET e PATCH
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/operators/{operator_id}/qualifications",  # PUT
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/operators/{operator_id}/equipment",  # PUT (W-VEH-006)
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/operators/{operator_id}/account",  # POST
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/operators/{operator_id}/overruns",  # GET e POST (W-STA-006)
    # W-REQ-005: checklist delle attrezzature
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/checklists",  # GET
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/checklists/standard",  # GET e PUT
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/checklists/extras",  # POST
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/checklists/extras/{extra_id}",  # DELETE
    # W-STA-002: trasferimenti
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/operators/{operator_id}/site-assignments",  # GET e POST
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/operators/{operator_id}/site-assignments/{assignment_id}/end",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/transfer-requests",  # GET e POST
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/transfer-requests/{request_id}/accept",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/transfer-requests/{request_id}/reject",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/transfer-requests/{request_id}/withdraw",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/transfer-candidates",  # GET
    # W-VEH-002: veicoli e indisponibilita
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/vehicles",  # GET e POST
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/vehicles/{vehicle_id}",  # GET e PATCH
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/vehicles/{vehicle_id}/unavailability",  # GET e POST
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/vehicles/{vehicle_id}/unavailability/{unavailability_id}/end",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/vehicles/{vehicle_id}/returns",  # GET e POST (W-VEH-007)
    # W-REQ-001, W-REQ-007: pazienti e domicilio
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/patients",  # GET e POST
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/patients/{patient_id}",  # GET e PATCH
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/patients/{patient_id}/addresses",  # GET
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/addresses/geocode",  # POST (geocodifica finta, DEC-88)
    # W-REQ-006, W-REQ-003: richieste e occorrenze da pianificare
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/requests",  # GET e POST
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/requests/{request_id}",  # GET e PATCH
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/requests/{request_id}/occurrences",  # GET
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/requests/{request_id}/duplicate-check",  # POST (avviso)
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/requests/{request_id}/retry-planning",  # POST (W-LIF-003)
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/shifts",  # GET e POST (W-STA-005)
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/shifts/{shift_id}",  # PATCH
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/shift-imports",  # POST (W-STA-003)
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/shift-imports/template",  # GET
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/shift-imports/{import_id}",  # GET
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/shift-imports/{import_id}/confirm",  # POST
    # M06 onda 3 PR2: pianificazione, conferma, calendario visite
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/recurrences/{recurrence_id}/apply-change",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/recurrences/{recurrence_id}/preview-change",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/recurrences/{recurrence_id}/terminate",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/request-transfers",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/request-transfers/{transfer_id}/claim",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/requests/{request_id}/occurrences/{occurrence_id}/cancel",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/requests/{request_id}/transfer",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/visits/{visit_id}/cancel",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/planning/manual-previews",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/planning/manual-previews/{preview_id}/confirm",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/planning/slot-searches",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/planning/urgent-searches",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/planning/slot-searches/{search_id}",
    # M07 onda 6: assenze, scenari, ritardi e controlli
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/operators/{operator_id}/unavailability",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/operators/{operator_id}/unavailability/{unavailability_id}/end",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/planning/scenario-searches",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/planning/scenario-searches/{search_id}",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/planning/scenarios/{scenario_id}/confirm",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/planning/checks",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/visits/{visit_id}/delays",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/planning/conflicts",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/planning/conflicts/{conflict_id}/search-remedies",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/planning/conflicts/{conflict_id}/verify",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/planning/proposals",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/planning/proposals/{proposal_id}",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/planning/proposals/{proposal_id}/confirm",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/fleet-map",  # M08 ondata 6, W-OPS-009, W-OPS-012
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/address-proposals",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/address-proposals/{proposal_id}/approve",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/address-proposals/{proposal_id}/reject",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/conversations",  # M09 ondata 1, W-CHT-002
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/conversations/messages",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/conversations/{conversation_id}/messages",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/conversations/{conversation_id}/read-cursor",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/files",  # M09 ondata 4, W-CHT-003
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/files/{client_file_id}/check",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/files/{file_id}/content",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/announcements",  # M09 ondata 3, W-CHT-010…012
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/announcements/{announcement_id}/archive",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/announcements/{announcement_id}/views",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/chat/dashboard",  # M09 ondata 2, W-CHT-004…007
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/chat/search",  # M09 ondata 5, W-CHT-020
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/chat/urgent-cases",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/chat/urgent-cases/{case_id}/claim",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/chat/urgent-cases/{case_id}/reassign",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/chat/urgent-cases/{case_id}/resolve",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/admin-presence/self",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/sync-conflicts",  # M08 ondata 2, W-ARC-009
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/sync-conflicts/{conflict_id}/review",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/visits",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/visits/{visit_id}",
    # M06 onda 7: pagina iniziale, ricerca, dati personali dell'hub, storia della visita
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/dashboard",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/search",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/dashboard-preference",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/drafts",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/drafts/{draft_id}",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/saved-views",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/saved-views/{view_id}",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/edit-presence",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/visits/{visit_id}/history",
    # M08 ondata 3: note e recupero in giornata
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/visits/{visit_id}/notes",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/visits/{visit_id}/recovery",
    # M08 ondata 4: rettifica, riapertura, passaggio ad altri
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/visits/{visit_id}/actual-time-corrections",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/visits/{visit_id}/actual-time-corrections/preview",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/visits/{visit_id}/reopen",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/planning/assignment-notices/{notice_id}",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/planning/assignment-notices/{notice_id}/verify-communication",
    # M08 ondata 5: centro avvisi
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/notifications/{notification_id}/resolve",
    # M10 ondata 6: esportazioni operative
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/exports",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/export-templates",
    "/api/v1/tenants/{tenant_id}/sites/{site_id}/export-templates/{template_id}",
)


def parametro_di_sede(percorso: str) -> str | None:
    """Nome del segmento parametrico subito dopo `sites`, qualunque sia (None: non e una rotta di sede)."""
    parti = percorso.strip("/").split("/")
    for i, parte in enumerate(parti[:-1]):
        if parte == "sites" and parti[i + 1].startswith("{") and parti[i + 1].endswith("}"):
            return parti[i + 1][1:-1]
    return None


def rotte_di_sede(app: FastAPI) -> list[APIRoute]:
    return [r for r in app.routes if isinstance(r, APIRoute) and parametro_di_sede(r.path) is not None]


def chiama_verifica_in(rotta: APIRoute) -> bool:
    albero = ast.parse(textwrap.dedent(inspect.getsource(rotta.endpoint)))
    return any(
        isinstance(n, ast.Call)
        and (
            (isinstance(n.func, ast.Attribute) and n.func.attr == "verifica_in")
            or (isinstance(n.func, ast.Name) and n.func.id == "verifica_in")
        )
        for n in ast.walk(albero)
    )


def difetti(app: FastAPI) -> list[str]:
    cattive: list[str] = []
    for rotta in rotte_di_sede(app):
        nomi = [d.call.__name__ for d in rotta.dependant.dependencies if d.call is not None]
        propri = {p.name for p in rotta.dependant.path_params}
        sede = parametro_di_sede(rotta.path)
        if sede != "site_id":  # la guardia legge SOLO `site_id` dal percorso: altro nome = difetto
            cattive.append(f"{rotta.path}: il segmento dopo `sites` deve essere {{site_id}}")
        elif nomi.count("sessione_sede") != 1 or sede in propri or "tenant_id" in propri:
            cattive.append(f"{rotta.path}: guardia mancante o percorso letto dal gestore")
        elif set(rotta.methods or ()) - LETTURA and not chiama_verifica_in(rotta):
            cattive.append(f"{rotta.path}: scrive senza verifica_in nella propria transazione")
    return cattive


def app_di_prova() -> FastAPI:
    app = create_app(
        Settings(database_url="", environment="test", ticket_chiave=CHIAVE_TICKET, totp_chiave=CHIAVE_TOTP),
        registro_audit=audit.RegistroSenzaDatabase(),
    )
    assert app.state.engine is None, "nessun database: il controllo non ne ha bisogno"
    aggiungi_prova(app, [], audit.RegistroSenzaDatabase(), Orologio())
    return app


def test_ogni_rotta_di_sede_usa_la_guardia_e_rilegge_nella_propria_transazione() -> None:
    app = app_di_prova()
    # W-CFG-002: oltre alla rotta di prova esistono le prime rotte `S` di produzione. L'elenco e ESATTO (una
    # rotta `S` nuova va dichiarata qui) e `difetti` le controlla tutte: guardia, nessuna lettura del percorso
    # e `verifica_in` nel gestore se scrivono.
    assert {r.path for r in rotte_di_sede(app)} == {PERCORSO, *ROTTE_DI_SEDE_DI_PRODUZIONE}
    assert difetti(app) == []
    guardia = next(d for r in rotte_di_sede(app) for d in r.dependant.dependencies if d.call is not None)
    assert [x.call.__name__ for x in guardia.dependencies if x.call is not None] == ["sessione_tenant"]


def test_le_rotte_di_sede_di_produzione_hanno_esattamente_questi_metodi() -> None:
    """W-CFG-004: `GET S` di dettaglio si aggiunge a `PATCH S` sullo stesso percorso; l'elenco e ESATTO per
    (percorso, metodo) cosi un metodo nuovo su una rotta `S` va dichiarato qui."""
    app = app_di_prova()
    coppie = {
        (r.path, m)
        for r in rotte_di_sede(app)
        if r.path != PERCORSO
        for m in (r.methods or ())
        if m != "HEAD"
    }
    base = "/api/v1/tenants/{tenant_id}/sites/{site_id}"
    assert coppie == {
        (base, "GET"),  # W-CFG-004
        (base, "PATCH"),
        (f"{base}/parameters", "GET"),
        (f"{base}/parameters/{{key}}", "PUT"),
        (f"{base}/parameters/{{key}}", "DELETE"),
        (f"{base}/operators", "GET"),  # W-STA-001
        (f"{base}/operators", "POST"),
        (f"{base}/operators/{{operator_id}}", "GET"),
        (f"{base}/operators/{{operator_id}}", "PATCH"),
        (f"{base}/operators/{{operator_id}}/qualifications", "PUT"),
        (f"{base}/operators/{{operator_id}}/equipment", "PUT"),
        (f"{base}/operators/{{operator_id}}/account", "POST"),
        (f"{base}/operators/{{operator_id}}/overruns", "GET"),  # W-STA-006
        (f"{base}/operators/{{operator_id}}/overruns", "POST"),
        (f"{base}/checklists", "GET"),  # W-REQ-005
        (f"{base}/checklists/standard", "GET"),
        (f"{base}/checklists/standard", "PUT"),
        (f"{base}/checklists/extras", "POST"),
        (f"{base}/checklists/extras/{{extra_id}}", "DELETE"),
        (f"{base}/operators/{{operator_id}}/site-assignments", "GET"),  # W-STA-002
        (f"{base}/operators/{{operator_id}}/site-assignments", "POST"),
        (f"{base}/operators/{{operator_id}}/site-assignments/{{assignment_id}}/end", "POST"),
        (f"{base}/transfer-requests", "GET"),
        (f"{base}/transfer-requests", "POST"),
        (f"{base}/transfer-requests/{{request_id}}/accept", "POST"),
        (f"{base}/transfer-requests/{{request_id}}/reject", "POST"),
        (f"{base}/transfer-requests/{{request_id}}/withdraw", "POST"),
        (f"{base}/transfer-candidates", "GET"),
        (f"{base}/vehicles", "GET"),  # W-VEH-002
        (f"{base}/vehicles", "POST"),
        (f"{base}/vehicles/{{vehicle_id}}", "GET"),
        (f"{base}/vehicles/{{vehicle_id}}", "PATCH"),
        (f"{base}/vehicles/{{vehicle_id}}/unavailability", "GET"),
        (f"{base}/vehicles/{{vehicle_id}}/unavailability", "POST"),
        (f"{base}/vehicles/{{vehicle_id}}/unavailability/{{unavailability_id}}/end", "POST"),
        (f"{base}/vehicles/{{vehicle_id}}/returns", "GET"),  # W-VEH-007
        (f"{base}/vehicles/{{vehicle_id}}/returns", "POST"),
        (f"{base}/patients", "GET"),  # W-REQ-001
        (f"{base}/patients", "POST"),
        (f"{base}/patients/{{patient_id}}", "GET"),
        (f"{base}/patients/{{patient_id}}", "PATCH"),
        (f"{base}/patients/{{patient_id}}/addresses", "GET"),
        (f"{base}/addresses/geocode", "POST"),
        (f"{base}/requests", "GET"),  # W-REQ-003
        (f"{base}/requests", "POST"),
        (f"{base}/requests/{{request_id}}", "GET"),
        (f"{base}/requests/{{request_id}}", "PATCH"),
        (f"{base}/requests/{{request_id}}/occurrences", "GET"),
        (f"{base}/requests/{{request_id}}/duplicate-check", "POST"),
        (f"{base}/requests/{{request_id}}/retry-planning", "POST"),
        (f"{base}/shifts", "GET"),  # W-STA-005
        (f"{base}/shifts", "POST"),
        (f"{base}/shifts/{{shift_id}}", "PATCH"),
        (f"{base}/shift-imports", "POST"),  # W-STA-003
        (f"{base}/shift-imports/template", "GET"),
        (f"{base}/shift-imports/{{import_id}}", "GET"),
        (f"{base}/shift-imports/{{import_id}}/confirm", "POST"),
        (f"{base}/recurrences/{{recurrence_id}}/apply-change", "POST"),  # W-HUB-008, 007, 024, 032
        (f"{base}/recurrences/{{recurrence_id}}/preview-change", "POST"),
        (f"{base}/recurrences/{{recurrence_id}}/terminate", "POST"),
        (f"{base}/request-transfers", "GET"),
        (f"{base}/request-transfers/{{transfer_id}}/claim", "POST"),
        (f"{base}/requests/{{request_id}}/occurrences/{{occurrence_id}}/cancel", "POST"),
        (f"{base}/requests/{{request_id}}/transfer", "POST"),
        (f"{base}/visits/{{visit_id}}/cancel", "POST"),
        (f"{base}/planning/manual-previews", "POST"),
        (f"{base}/planning/manual-previews/{{preview_id}}/confirm", "POST"),
        (f"{base}/operators/{{operator_id}}/unavailability", "GET"),  # W-STA-004
        (f"{base}/operators/{{operator_id}}/unavailability", "POST"),
        (f"{base}/operators/{{operator_id}}/unavailability/{{unavailability_id}}/end", "POST"),
        (f"{base}/planning/scenario-searches", "GET"),  # W-STA-004, W-STA-010, W-VEH-005
        (f"{base}/planning/scenario-searches", "POST"),
        (f"{base}/planning/scenario-searches/{{search_id}}", "GET"),
        (f"{base}/planning/scenarios/{{scenario_id}}/confirm", "POST"),
        (f"{base}/planning/checks", "GET"),  # W-HUB-034
        (f"{base}/planning/checks", "POST"),
        (f"{base}/visits/{{visit_id}}/delays", "POST"),  # W-OPT-014
        (f"{base}/planning/slot-searches", "POST"),
        (f"{base}/planning/urgent-searches", "POST"),
        (f"{base}/planning/slot-searches/{{search_id}}", "GET"),
        (f"{base}/planning/conflicts", "GET"),  # W-VIS-001
        (f"{base}/planning/conflicts/{{conflict_id}}/search-remedies", "POST"),
        (f"{base}/planning/conflicts/{{conflict_id}}/verify", "POST"),
        (f"{base}/planning/proposals", "GET"),
        (f"{base}/planning/proposals/{{proposal_id}}", "GET"),
        (f"{base}/planning/proposals/{{proposal_id}}/confirm", "POST"),
        (f"{base}/notifications/{{notification_id}}/resolve", "POST"),  # W-LIF-006
        (f"{base}/fleet-map", "GET"),  # W-OPS-009
        (f"{base}/address-proposals", "GET"),  # W-OPS-012
        (f"{base}/address-proposals/{{proposal_id}}/approve", "POST"),
        (f"{base}/address-proposals/{{proposal_id}}/reject", "POST"),
        (f"{base}/conversations", "GET"),  # W-CHT-002
        (f"{base}/conversations/messages", "POST"),
        (f"{base}/conversations/{{conversation_id}}/messages", "GET"),
        (f"{base}/conversations/{{conversation_id}}/read-cursor", "POST"),
        (f"{base}/files", "POST"),  # W-CHT-003
        (f"{base}/files/{{client_file_id}}/check", "POST"),
        (f"{base}/files/{{file_id}}/content", "GET"),
        (f"{base}/announcements", "GET"),  # W-CHT-010…012
        (f"{base}/announcements", "POST"),
        (f"{base}/announcements/{{announcement_id}}/archive", "POST"),
        (f"{base}/announcements/{{announcement_id}}/views", "GET"),
        (f"{base}/chat/dashboard", "GET"),  # W-CHT-004…007
        (f"{base}/chat/search", "GET"),  # W-CHT-020
        (f"{base}/chat/urgent-cases", "GET"),
        (f"{base}/chat/urgent-cases/{{case_id}}/claim", "POST"),
        (f"{base}/chat/urgent-cases/{{case_id}}/reassign", "POST"),
        (f"{base}/chat/urgent-cases/{{case_id}}/resolve", "POST"),
        (f"{base}/admin-presence/self", "PUT"),
        (f"{base}/sync-conflicts", "GET"),  # W-ARC-009
        (f"{base}/sync-conflicts/{{conflict_id}}/review", "POST"),
        (f"{base}/visits", "GET"),
        (f"{base}/visits/{{visit_id}}", "GET"),
        (f"{base}/dashboard", "GET"),
        (f"{base}/search", "GET"),
        (f"{base}/dashboard-preference", "GET"),
        (f"{base}/dashboard-preference", "PUT"),
        (f"{base}/drafts", "GET"),
        (f"{base}/drafts", "POST"),
        (f"{base}/drafts/{{draft_id}}", "GET"),
        (f"{base}/drafts/{{draft_id}}", "PATCH"),
        (f"{base}/drafts/{{draft_id}}", "DELETE"),
        (f"{base}/saved-views", "GET"),
        (f"{base}/saved-views", "POST"),
        (f"{base}/saved-views/{{view_id}}", "PATCH"),
        (f"{base}/saved-views/{{view_id}}", "DELETE"),
        (f"{base}/edit-presence", "POST"),
        (f"{base}/visits/{{visit_id}}/history", "GET"),
        (f"{base}/visits/{{visit_id}}/notes", "GET"),  # M08 ondata 3
        (f"{base}/visits/{{visit_id}}/notes", "PATCH"),
        (f"{base}/visits/{{visit_id}}/recovery", "POST"),
        (f"{base}/visits/{{visit_id}}/actual-time-corrections", "POST"),  # M08 ondata 4
        (f"{base}/visits/{{visit_id}}/actual-time-corrections/preview", "POST"),
        (f"{base}/visits/{{visit_id}}/reopen", "POST"),
        (f"{base}/planning/assignment-notices/{{notice_id}}", "GET"),
        (f"{base}/planning/assignment-notices/{{notice_id}}/verify-communication", "POST"),
        (f"{base}/exports", "GET"),  # M10 ondata 6
        (f"{base}/exports", "POST"),
        (f"{base}/export-templates", "GET"),
        (f"{base}/export-templates", "POST"),
        (f"{base}/export-templates/{{template_id}}", "PATCH"),
        (f"{base}/export-templates/{{template_id}}", "DELETE"),
    }
    assert difetti(app) == []


def test_il_controllo_segnala_le_rotte_difettose_con_qualunque_nome_del_parametro() -> None:
    app = app_di_prova()
    guardia = app.state.sessione_sede

    async def nuda() -> dict[str, str]:
        return {}

    async def legge_il_percorso(site_id: uuid.UUID) -> dict[str, str]:
        return {}

    async def scrive_senza_rilettura(sede: Any = Depends(guardia)) -> dict[str, str]:  # noqa: B008
        return {}

    app.add_api_route("/api/v1/tenants/{tenant_id}/sites/{sede_x}/nuda", nuda, methods=["GET"])
    app.add_api_route("/api/v1/tenants/{tenant_id}/sites/{site_id}/legge", legge_il_percorso, methods=["GET"])
    app.add_api_route(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/scrive", scrive_senza_rilettura, methods=["POST"]
    )
    app.add_api_route("/api/v1/tenants/{tenant_id}/sites/{s}/x", nuda, methods=["GET"])
    segnalate = difetti(app)
    assert len(segnalate) == 4
    assert any("sede_x}/nuda" in x and "{site_id}" in x for x in segnalate)
    assert any("/legge" in x and "guardia" in x for x in segnalate)
    assert any("{site_id}/scrive" in x and "verifica_in" in x for x in segnalate)
    assert any("{s}/x" in x and "{site_id}" in x for x in segnalate), "`{s}` e un difetto"
    assert parametro_di_sede("/api/v1/tenants/{tenant_id}/sites") is None
