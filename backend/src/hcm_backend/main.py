"""Applicazione FastAPI: contratto REST/OpenAPI (REQ-ARC-002).

Ogni richiesta ha un correlation ID (intestazione X-Correlation-ID, W-ARC-012) e produce una riga
di log JSON e una misura di durata. Le metriche dell'API si espongono su una porta separata
(HCM_METRICS_PORT), mai sulla porta pubblica dell'API.
"""

from __future__ import annotations

import asyncio
import functools
import os
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import date, datetime
from typing import Annotated, Any, Literal

import structlog
from fastapi import (
    BackgroundTasks,
    Depends,
    FastAPI,
    Header,
    HTTPException,
    Path,
    Query,
    Request,
    Response,
    WebSocket,
    WebSocketDisconnect,
    status,
)
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import AwareDatetime, BaseModel
from sqlalchemy.ext.asyncio import AsyncEngine
from starlette.concurrency import run_in_threadpool

from hcm_backend import (
    __version__,
    account,
    agenda,
    allegati_messaggi,
    annullamenti,
    annunci,
    assenze,
    audit,
    autenticazione,
    blocco_legale,
    cache,
    cancellazione_account,
    cataloghi,
    checklist,
    conferma,
    conflitti_operativi,
    consegne,
    conservazione,
    contesto,
    controlli,
    correzioni_domicilio,
    cruscotto,
    db,
    dispositivi_altrui,
    documento,
    errori,
    esportazioni,
    formati_file,
    hub_personale,
    identita,
    jobs,
    marchio,
    messaggi,
    metriche,
    mezzi_in_giro,
    modifiche,
    note_visita,
    notifiche,
    onboarding,
    operatori,
    osservabilita,
    parametri,
    pazienti,
    permessi,
    permessi_servizio,
    pianificazione,
    piattaforma,
    previsioni_job,
    privacy_export,
    profilo,
    realtime,
    recupero,
    recupero_visita,
    rettifiche,
    ricerca_comunicazioni,
    richieste,
    riesame_job,
    ritardi_giro,
    rivalutazione,
    scenari_servizio,
    sedi,
    serie,
    sessioni,
    sessioni_altrui,
    sforamenti,
    sicurezza,
    sincronizzazione,
    statistiche,
    statistiche_cruscotto,
    statistiche_report,
    storico,
    tariffe,
    titolo_offline,
    totp,
    trasferimenti,
    trasferimento_richieste,
    turni,
    turni_formati,
    turni_import,
    urgenze_chat,
    veicoli,
    veicoli_rientri,
    visite,
    xlsx,
)
from hcm_backend.allegati import Allegati, LinkNonValido, NonDisponibile
from hcm_backend.config import Settings
from hcm_backend.posta import Posta
from hcm_backend.ticket import TicketHMAC

AnnunciPrima = Annotated[
    uuid.UUID | None, Query(description="Solo quelli archiviati prima di questo; vale con `archiviati`")
]
DoveCercare = Annotated[
    ricerca_comunicazioni.Dove | None,
    Query(description="Canale della sede, conversazioni individuali o annunci; senza, tutti"),
]
ParoleCercate = Annotated[
    str,
    Query(
        max_length=ricerca_comunicazioni.CERCA_MASSIMO,
        description="Al piu 8 parole, anche solo l'inizio; vuoto: tutto l'archivio",
    ),
]
GiornoDa = Annotated[date | None, Query(alias="from", description="Primo giorno, nel calendario della sede")]
GiornoA = Annotated[date | None, Query(alias="to", description="Ultimo giorno, compreso")]
CursoreRicerca = Annotated[str | None, Query(max_length=120, description="`next_cursor` della pagina prima")]
PrimaDi = Annotated[int | None, Query(ge=1, le=2**62, description="Solo i messaggi con `sequence` minore")]
NomeFile = Annotated[
    str,
    Header(
        alias="X-HCM-File-Name",
        min_length=1,
        max_length=allegati_messaggi.NOME_CODIFICATO_MASSIMO,
        description="Nome del file in UTF-8 con codifica percentuale; mai nell'indirizzo",
    ),
]
A_SESSIONE_LIMITATA = "sessione.limitata_negata"  # DEC-43: richiesta negata a una sessione limitata dal wipe

API_TITLE = "HomeCare Management API"
BINARIO: dict[str, Any] = {"type": "string", "format": "binary"}  # corpo o risposta grezza (logo PNG)
# operation_id -> codice azione dell'audit per le rotte sotto /api/v1/tenants/ (codici fissi, mai input).
AZIONI_AUDIT = {
    "account_elenco": "account.list",
    "account_crea": "account.create",
    "account_dettaglio": "account.read",
    "account_modifica": "account.update",
    "account_sospendi": "account.suspend",
    "account_riattiva": "account.reactivate",
    "account_disattiva": "account.deactivate",
    "account_reset_password": "account.reset_password",
    "account_reset_totp": "account.reset_totp",
    "permessi_lettura": permessi_servizio.A_LETTURA,
    "permessi_eccezioni_sostituisci": permessi_servizio.A_ECCEZIONI,
    "permessi_deleghe_sostituisci": permessi_servizio.A_DELEGHE,
    "sessioni_account_elenco": sessioni_altrui.A_ELENCO,
    "sessioni_account_revoca": sessioni_altrui.A_REVOCA,
    "sessioni_account_revoca_tutte": sessioni_altrui.A_REVOCA_TUTTE,
    "dispositivi_account_elenco": dispositivi_altrui.A_ELENCO,
    "dispositivi_account_revoca": dispositivi_altrui.A_REVOCA,
    "dispositivi_account_wipe": dispositivi_altrui.A_WIPE,
    "sicurezza_audit_elenco": sicurezza.A_CONSULTAZIONE,
    "sicurezza_avvisi_elenco": sicurezza.A_CONSULTAZIONE,
    "sicurezza_avviso_risolvi": sicurezza.A_RISOLVI,
    "blocco_legale_elenco": blocco_legale.A_ELENCO,
    "blocco_legale_crea": blocco_legale.A_CREA,
    "blocco_legale_rilascia": blocco_legale.A_RILASCIA,
    "account_anonimizza": cancellazione_account.A_ANONIMIZZA,
    "account_limita": cancellazione_account.A_LIMITA,
    "privacy_export_crea": privacy_export.A_EXPORT,
    "privacy_azione_anteprima": cancellazione_account.A_ANTEPRIMA,
    "privacy_azione_conferma": cancellazione_account.A_CONFERMA,
    "sedi_elenco": sedi.A_ELENCO,
    "sedi_crea": sedi.A_CREA,
    "parametri_azienda_elenco": parametri.A_ELENCO_AZIENDA,
    "parametri_azienda_imposta": parametri.A_IMPOSTA_AZIENDA,
    "qualifiche_elenco": cataloghi.A_QUALIFICHE_ELENCO,
    "qualifiche_dettaglio": cataloghi.A_QUALIFICA_DETTAGLIO,
    "qualifiche_crea": cataloghi.A_QUALIFICA_CREA,
    "qualifiche_modifica": cataloghi.A_QUALIFICA_MODIFICA,
    "dotazioni_elenco": cataloghi.A_DOTAZIONI_ELENCO,
    "dotazioni_dettaglio": cataloghi.A_DOTAZIONE_DETTAGLIO,
    "dotazioni_crea": cataloghi.A_DOTAZIONE_CREA,
    "dotazioni_modifica": cataloghi.A_DOTAZIONE_MODIFICA,
    "prestazioni_elenco": cataloghi.A_PRESTAZIONI_ELENCO,
    "prestazioni_dettaglio": cataloghi.A_PRESTAZIONE_DETTAGLIO,
    "prestazioni_crea": cataloghi.A_PRESTAZIONE_CREA,
    "prestazioni_modifica": cataloghi.A_PRESTAZIONE_MODIFICA,
    "marchio_leggi": marchio.A_LEGGI,
    "marchio_modifica": marchio.A_NOME_MODIFICA,
    "marchio_logo_leggi": marchio.A_LOGO_LEGGI,
    "marchio_logo_carica": marchio.A_LOGO_CARICA,
    "marchio_logo_togli": marchio.A_LOGO_TOGLI,
    "onboarding_leggi": onboarding.A_LEGGI,
    "onboarding_passo": onboarding.A_PASSO,
    "onboarding_parametri_conferma": onboarding.A_PARAMETRI,
    "onboarding_completa": onboarding.A_COMPLETA,
    "operatori_elenco": operatori.A_ELENCO,
    "operatori_crea": operatori.A_CREA,
    "operatori_dettaglio": operatori.A_DETTAGLIO,
    "operatori_modifica": operatori.A_MODIFICA,
    "operatori_qualifiche_sostituisci": operatori.A_QUALIFICHE,
    "operatori_dotazioni_sostituisci": operatori.A_DOTAZIONI,
    "operatori_account_collega": operatori.A_ACCOUNT_COLLEGA,
    "operatori_sforamento_elenco": sforamenti.A_ELENCO,
    "operatori_sforamento_registra": sforamenti.A_REGISTRA,
    "operatori_assenza_elenco": assenze.A_ELENCO,
    "operatori_assenza_crea": assenze.A_CREA,
    "operatori_assenza_termina": assenze.A_TERMINA,
    "trasferimenti_assegnazioni_elenco": trasferimenti.A_ASSEGNAZIONI_ELENCO,
    "trasferimenti_assegnazione_crea": trasferimenti.A_ASSEGNAZIONE_CREA,
    "trasferimenti_assegnazione_termina": trasferimenti.A_ASSEGNAZIONE_TERMINA,
    "trasferimenti_richieste_elenco": trasferimenti.A_RICHIESTE_ELENCO,
    "trasferimenti_richiesta_crea": trasferimenti.A_RICHIESTA_CREA,
    "trasferimenti_richiesta_accetta": trasferimenti.A_RICHIESTA_ACCETTA,
    "trasferimenti_richiesta_rifiuta": trasferimenti.A_RICHIESTA_RIFIUTA,
    "trasferimenti_richiesta_ritira": trasferimenti.A_RICHIESTA_RITIRA,
    "trasferimenti_candidati_elenco": trasferimenti.A_CANDIDATI_ELENCO,
    "pazienti_elenco": pazienti.A_ELENCO,
    "pazienti_crea": pazienti.A_CREA,
    "pazienti_dettaglio": pazienti.A_DETTAGLIO,
    "pazienti_modifica": pazienti.A_MODIFICA,
    "pazienti_indirizzi": pazienti.A_INDIRIZZI,
    "pazienti_geocodifica": pazienti.A_GEOCODIFICA,
    "richieste_elenco": richieste.A_ELENCO,
    "richieste_crea": richieste.A_CREA,
    "richieste_dettaglio": richieste.A_DETTAGLIO,
    "richieste_modifica": richieste.A_MODIFICA,
    "richieste_occorrenze": richieste.A_OCCORRENZE,
    "richieste_controllo_duplicati": richieste.A_DUPLICATI,
    "pianificazione_ricerca_crea": pianificazione.A_RICERCA,
    "pianificazione_ricerca_leggi": pianificazione.A_RICERCA_LEGGI,
    "pianificazione_proposte_elenco": pianificazione.A_PROPOSTE,
    "pianificazione_proposta_dettaglio": pianificazione.A_PROPOSTA,
    "pianificazione_proposta_conferma": conferma.A_CONFERMA,
    "scenari_ricerca_crea": scenari_servizio.A_CERCA,
    "scenari_ricerche_elenco": scenari_servizio.A_ELENCO,
    "scenari_ricerca_leggi": scenari_servizio.A_LEGGI,
    "scenari_conferma": scenari_servizio.A_CONFERMA,
    "controlli_crea": controlli.A_CONTROLLA,
    "controlli_elenco": controlli.A_ELENCO,
    "visite_ritardo_registra": ritardi_giro.A_REGISTRA,
    "mezzi_mappa": mezzi_in_giro.A_MAPPA,
    "domicili_proposte": correzioni_domicilio.A_ELENCO,
    "domicilio_proposta_approva": correzioni_domicilio.A_APPROVA,
    "domicilio_proposta_rifiuta": correzioni_domicilio.A_RIFIUTA,
    "annunci_elenco": annunci.A_ELENCO,
    "annunci_pubblica": annunci.A_PUBBLICA,
    "annunci_archivia": annunci.A_ARCHIVIA,
    "annunci_aperture": annunci.A_APERTURE,
    "messaggi_file_carica": allegati_messaggi.A_CARICA,
    "messaggi_file_controlla": allegati_messaggi.A_CONTROLLA,
    "messaggi_file_apri": allegati_messaggi.A_APRI,
    "messaggi_elenco": messaggi.A_ELENCO,
    "messaggi_conversazione": messaggi.A_LEGGI,
    "messaggi_invia": messaggi.A_SCRIVI,
    "messaggi_letti": messaggi.A_LETTO,
    "messaggi_urgenze": urgenze_chat.A_ELENCO,
    "messaggi_urgenza_prendi": urgenze_chat.A_PRENDI,
    "messaggi_urgenza_passa": urgenze_chat.A_PASSA,
    "messaggi_urgenza_risolvi": urgenze_chat.A_RISOLVI,
    "messaggi_quadro": urgenze_chat.A_QUADRO,
    "messaggi_cerca": ricerca_comunicazioni.A_CERCA,
    "messaggi_presenza": urgenze_chat.A_PRESENZA,
    "avvisi_centro": notifiche.A_ELENCO,
    "avviso_letto": notifiche.A_LETTO,
    "avviso_risolvi": notifiche.A_RISOLVI,
    "visite_elenco": visite.A_ELENCO,
    "visite_dettaglio": visite.A_DETTAGLIO,
    "visite_note": note_visita.A_LEGGI,
    "visite_nota_modifica": note_visita.A_SCRIVI,
    "visite_recupero": recupero_visita.A_RECUPERO,
    "visite_orari_anteprima": rettifiche.A_ANTEPRIMA,
    "visite_orari_rettifica": rettifiche.A_RETTIFICA,
    "visite_riapri": rettifiche.A_RIAPRI,
    "passaggio_dettaglio": consegne.A_LEGGI,
    "passaggio_verifica": consegne.A_VERIFICA,
    "visite_storia": storico.A_CONSULTAZIONE,
    "statistiche_indicatori": statistiche.A_CONSULTA,
    "statistiche_interroga": statistiche.A_CONSULTA,
    "statistiche_calcolo": statistiche.A_CONSULTA,
    "statistiche_report_prepara": statistiche_report.A_ESPORTA,
    "statistiche_report_elenco": statistiche_report.A_ESPORTA,
    "statistiche_report_file": statistiche_report.A_ESPORTA,
    "esportazioni_elenchi": esportazioni.A_ELENCHI,
    "esportazioni_file": esportazioni.A_ESPORTA,
    "esportazioni_modelli": esportazioni.A_MODELLI,
    "esportazioni_modello_crea": esportazioni.A_MODELLI,
    "esportazioni_modello_cambia": esportazioni.A_MODELLI,
    "esportazioni_modello_elimina": esportazioni.A_MODELLI,
    "statistiche_modelli": statistiche_report.A_MODELLI,
    "statistiche_modello_crea": statistiche_report.A_MODELLI,
    "statistiche_modello_cambia": statistiche_report.A_MODELLI,
    "statistiche_modello_elimina": statistiche_report.A_MODELLI,
    "statistiche_disposizione": statistiche_cruscotto.A_DISPOSIZIONE,
    "statistiche_disposizione_salva": statistiche_cruscotto.A_DISPOSIZIONE,
    "tariffe_elenco": tariffe.A_ELENCO,
    "tariffe_imposta": tariffe.A_IMPOSTA,
    "hub_quadro": cruscotto.A_QUADRO,
    "hub_ricerca": cruscotto.A_RICERCA,
    "hub_disposizione": hub_personale.A_DISPOSIZIONE,
    "hub_disposizione_salva": hub_personale.A_DISPOSIZIONE,
    "hub_bozze_elenco": hub_personale.A_BOZZE,
    "hub_bozze_crea": hub_personale.A_BOZZE,
    "hub_bozze_dettaglio": hub_personale.A_BOZZE,
    "hub_bozze_salva": hub_personale.A_BOZZE,
    "hub_bozze_elimina": hub_personale.A_BOZZE,
    "hub_viste_elenco": hub_personale.A_VISTE,
    "hub_viste_crea": hub_personale.A_VISTE,
    "hub_viste_modifica": hub_personale.A_VISTE,
    "hub_viste_elimina": hub_personale.A_VISTE,
    "hub_presenza": hub_personale.A_PRESENZA,
    "veicoli_elenco": veicoli.A_ELENCO,
    "veicoli_crea": veicoli.A_CREA,
    "veicoli_dettaglio": veicoli.A_DETTAGLIO,
    "veicoli_modifica": veicoli.A_MODIFICA,
    "veicoli_indisponibilita_elenco": veicoli.A_INDISPONIBILITA_ELENCO,
    "veicoli_indisponibilita_crea": veicoli.A_INDISPONIBILITA_CREA,
    "veicoli_indisponibilita_termina": veicoli.A_INDISPONIBILITA_TERMINA,
    "veicoli_rientro_elenco": veicoli_rientri.A_RIENTRO_ELENCO,
    "veicoli_rientro_registra": veicoli_rientri.A_RIENTRO_REGISTRA,
    "turni_elenco": turni.A_ELENCO,
    "turni_crea": turni.A_CREA,
    "turni_modifica": turni.A_MODIFICA,
    "turni_import_modello": turni_import.A_MODELLO,
    "turni_import_anteprima": turni_import.A_ANTEPRIMA,
    "turni_import_leggi": turni_import.A_LETTURA,
    "turni_import_conferma": turni_import.A_CONFERMA,
    "formati_excel_elenco": turni_formati.A_ELENCO,
    "formati_excel_crea": turni_formati.A_CREA,
    "formati_excel_modifica": turni_formati.A_MODIFICA,
}
ERRORI_ACCOUNT: dict[int | str, dict[str, Any]] = {
    401: {"model": errori.Problema, "description": "Non autenticato"},
    403: {"model": errori.Problema, "description": "Operazione non consentita"},
    404: {"model": errori.Problema, "description": "Risorsa non disponibile"},
    409: {"model": errori.Problema, "description": "Conflitto o transizione di stato non valida"},
    412: {"model": errori.Problema, "description": "Versione diversa da If-Match"},
    422: {"model": errori.ProblemaValidazione, "description": "Richiesta non valida"},
    428: {"model": errori.Problema, "description": "If-Match obbligatorio"},
    503: {"model": errori.Problema, "description": "Database non configurato o analisi impatti fallita"},
}
# Rotte di accesso (W-SEC-003): 401 uniforme, 429 con Retry-After, nessun dettaglio nel corpo.
ERRORI_ACCESSO: dict[int | str, dict[str, Any]] = {
    401: {"model": errori.Problema, "description": "Credenziali o sfida non valide (risposta uniforme)"},
    422: {"model": errori.ProblemaValidazione, "description": "Password non conforme o richiesta non valida"},
    429: {
        "model": errori.Problema,
        "description": "Troppi tentativi",
        "headers": {"Retry-After": {"description": "Secondi di attesa", "schema": {"type": "integer"}}},
    },
    503: {"model": errori.Problema, "description": "Autenticazione non configurata"},
}
# Recupero dell'accesso e verifica dell'email (W-SEC-005): 401 uniforme, 429 con Retry-After, 503 se
# l'indirizzo pubblico o l'adattatore email non sono configurati. 403: Origin fuori lista (client web).
ERRORI_RECUPERO: dict[int | str, dict[str, Any]] = {
    **ERRORI_ACCESSO,
    403: {"model": errori.Problema, "description": "Origin non consentito (client web)"},
    409: {"model": errori.Problema, "description": "Indirizzo email non disponibile"},
}
# Risoluzione di un avviso: niente If-Match (una volta sola: la seconda e 409).
ERRORI_RISOLVI: dict[int | str, dict[str, Any]] = {
    codice: voce for codice, voce in ERRORI_ACCOUNT.items() if codice not in (412, 428)
}
ERRORI_ME: dict[int | str, dict[str, Any]] = {
    **ERRORI_ACCESSO,
    403: {"model": errori.Problema, "description": "Password corrente non valida"},
    409: {"model": errori.Problema, "description": "Stato del secondo fattore non compatibile"},
}
# La lettura dei permessi non ha If-Match ne transizioni di stato: niente 409, 412, 428 (m-i).
ERRORI_LETTURA: dict[int | str, dict[str, Any]] = {
    codice: voce for codice, voce in ERRORI_ACCOUNT.items() if codice not in (409, 412, 428)
}


class Health(BaseModel):
    """Esito di un controllo di salute, senza dettagli interni."""

    status: Literal["ok", "unavailable"]
    version: str


class EventoPubblico(BaseModel):
    """Evento senza payload (HCM-08 API-022/023): il client ricarica il dato autorevole via REST."""

    kind: Literal["event"]
    event_id: str
    event_type: str
    aggregate_id: str
    aggregate_version: int | None
    occurred_at: str


class PaginaEventi(BaseModel):
    eventi: list[EventoPubblico]
    cursore: int
    completo: bool


def create_app(
    settings: Settings | None = None,
    autorizzazione: realtime.Autorizzazione | None = None,
    allegati: Allegati | None = None,
    registro_audit: audit.RegistroAudit | None = None,
    impatti: account.AnalisiImpattiSospensione | None = None,
    orologio: account.Orologio = account.adesso_utc,
    posta: Posta | None = None,
) -> FastAPI:
    settings = settings or Settings.from_env()
    settings.verifica()  # fail-closed: configurazione non sicura, l'API non parte (W-SEC-014)
    engine: AsyncEngine | None = db.make_engine(settings.database_url) if settings.database_url else None
    # Ticket firmati (W-SEC-003) se la chiave e configurata; senza chiave nessun ticket vale (fail closed):
    # il WebSocket, il recupero eventi e le rotte autenticate rifiutano tutti.
    emettitore = (
        TicketHMAC(settings.ticket_chiave, settings.ticket_chiavi_precedenti, orologio)
        if settings.ticket_chiave
        else None
    )
    autorizzazione = autorizzazione or emettitore or realtime.NessunaAutorizzazione()
    hub = realtime.Hub(autorizzazione)
    servizio_allegati = allegati or settings.servizio_allegati()
    # Registro di sicurezza su database (W-SEC-009); senza database non c'e dove scrivere e si conta soltanto.
    registro: audit.RegistroAudit = registro_audit or (
        audit.RegistroAuditDb(engine) if engine is not None else audit.RegistroSenzaDatabase()
    )
    # Gestore piattaforma (W-CFG-001, DEC-55): motore, ruolo DB e titoli SEPARATI da quelli aziendali.
    # Senza DSN del ruolo `hcm_platform` o senza le chiavi, le rotte `/api/v1/platform/*` rispondono 503.
    engine_piattaforma: AsyncEngine | None = (
        db.make_engine(settings.database_url_piattaforma) if settings.database_url_piattaforma else None
    )
    servizio_piattaforma = (
        piattaforma.ServizioPiattaforma(
            engine_piattaforma,
            totp.Cifratore(settings.totp_chiave, settings.totp_chiavi_precedenti),
            piattaforma.TitoliPiattaforma(
                settings.ticket_chiave, settings.ticket_chiavi_precedenti, orologio
            ),
            orologio,
        )
        if engine_piattaforma is not None and settings.totp_chiave and settings.ticket_chiave
        else None
    )
    cache_locale = cache.CacheLocale()  # cache selettiva locale (W-ARC-011), invalidata per azienda
    servizio_account = (
        account.ServizioAccount(
            engine, registro, impatti or rivalutazione.ImpattiSospensione(orologio), orologio
        )
        if engine is not None
        else None
    )
    servizio_permessi = (
        permessi_servizio.ServizioPermessi(servizio_account) if servizio_account is not None else None
    )
    servizio_sedi = sedi.ServizioSedi(engine, registro, orologio) if engine is not None else None
    servizio_parametri = (
        parametri.ServizioParametri(engine, registro, orologio) if engine is not None else None
    )
    servizio_cataloghi = (
        cataloghi.ServizioCataloghi(engine, registro, orologio) if engine is not None else None
    )
    servizio_marchio = marchio.ServizioMarchio(engine, registro, orologio) if engine is not None else None
    servizio_onboarding = (
        onboarding.ServizioOnboarding(engine, registro, orologio) if engine is not None else None
    )
    servizio_operatori = (
        operatori.ServizioOperatori(engine, registro, orologio, servizio_account)
        if engine is not None and servizio_account is not None
        else None
    )
    servizio_trasferimenti = (
        trasferimenti.ServizioTrasferimenti(engine, registro, orologio) if engine is not None else None
    )
    servizio_veicoli = veicoli.ServizioVeicoli(engine, registro, orologio) if engine is not None else None
    servizio_pazienti = pazienti.ServizioPazienti(engine, registro, orologio) if engine is not None else None
    servizio_richieste = (
        richieste.ServizioRichieste(engine, registro, orologio) if engine is not None else None
    )
    servizio_pianificazione = (
        pianificazione.ServizioPianificazione(engine, registro, orologio) if engine is not None else None
    )
    servizio_conferma = (
        conferma.ServizioConferma(servizio_pianificazione) if servizio_pianificazione is not None else None
    )
    servizio_visite = visite.ServizioVisite(engine, registro, orologio) if engine is not None else None
    servizio_agenda = (
        agenda.ServizioAgenda(servizio_visite, previsioni_job.pubblica if settings.broker_url else None)
        if servizio_visite is not None
        else None
    )
    servizio_statistiche = (
        statistiche.ServizioStatistiche(engine, registro, orologio) if engine is not None else None
    )
    servizio_report = (
        statistiche_report.ServizioReport(
            servizio_statistiche, jobs.pubblica if settings.broker_url else None
        )
        if servizio_statistiche is not None
        else None
    )
    servizio_tariffe = tariffe.ServizioTariffe(engine, registro, orologio) if engine is not None else None
    servizio_esportazioni = (
        esportazioni.ServizioEsportazioni(engine, registro, orologio) if engine is not None else None
    )
    servizio_cruscotto = (
        cruscotto.ServizioCruscotto(engine, registro, orologio) if engine is not None else None
    )
    servizio_personale = (
        hub_personale.ServizioHubPersonale(engine, registro, orologio) if engine is not None else None
    )
    servizio_conflitti = (
        conflitti_operativi.ServizioConflitti(engine, registro, orologio) if engine is not None else None
    )
    servizio_rientri = (
        veicoli_rientri.ServizioRientri(engine, registro, orologio) if engine is not None else None
    )
    servizio_turni = turni.ServizioTurni(engine, registro, orologio) if engine is not None else None
    servizio_formati = (
        turni_formati.ServizioFormati(engine, registro, orologio) if engine is not None else None
    )
    servizio_import_turni = (
        turni_import.ServizioImportTurni(servizio_turni) if servizio_turni is not None else None
    )
    servizio_sforamenti = (
        sforamenti.ServizioSforamenti(servizio_turni) if servizio_turni is not None else None
    )
    servizio_assenze = assenze.ServizioAssenze(servizio_turni) if servizio_turni is not None else None
    servizio_scenari = (
        scenari_servizio.ServizioScenari(servizio_conferma) if servizio_conferma is not None else None
    )
    servizio_checklist = (
        checklist.ServizioChecklist(engine, registro, orologio) if engine is not None else None
    )
    servizio_sincronizzazione = (
        sincronizzazione.ServizioSincronizzazione(servizio_agenda, servizio_checklist)
        if servizio_agenda is not None and servizio_checklist is not None
        else None
    )
    servizio_mezzi = (
        mezzi_in_giro.ServizioMezziInGiro(servizio_visite) if servizio_visite is not None else None
    )
    servizio_correzioni = (
        correzioni_domicilio.ServizioCorrezioni(servizio_visite, servizio_pazienti)
        if servizio_visite is not None and servizio_pazienti is not None
        else None
    )
    servizio_notifiche = notifiche.ServizioNotifiche(servizio_visite) if servizio_visite is not None else None
    servizio_messaggi = messaggi.ServizioMessaggi(servizio_visite) if servizio_visite is not None else None
    servizio_ricerca = (
        ricerca_comunicazioni.ServizioRicerca(servizio_visite) if servizio_visite is not None else None
    )
    servizio_annunci = annunci.ServizioAnnunci(servizio_visite) if servizio_visite is not None else None
    servizio_file = (
        allegati_messaggi.ServizioFile(servizio_visite, servizio_allegati)
        if servizio_visite is not None
        else None
    )
    servizio_urgenze = urgenze_chat.ServizioUrgenze(servizio_visite) if servizio_visite is not None else None
    servizio_profilo = profilo.ServizioProfilo(servizio_visite) if servizio_visite is not None else None
    servizio_titolo = (
        titolo_offline.ServizioTitoloOffline(engine, registro, orologio) if engine is not None else None
    )
    servizio_sicurezza = (
        sicurezza.ServizioSicurezza(servizio_account) if servizio_account is not None else None
    )
    servizio_blocco_legale = (
        blocco_legale.ServizioBloccoLegale(servizio_account) if servizio_account is not None else None
    )
    servizio_storico = storico.ServizioStorico(servizio_account) if servizio_account is not None else None
    servizio_auth = (
        autenticazione.ServizioAutenticazione(
            engine,
            registro,
            emettitore,
            totp.Cifratore(settings.totp_chiave, settings.totp_chiavi_precedenti),
            settings.ticket_chiave or "",
            orologio,
            settings.ticket_chiavi_precedenti,
        )
        if engine is not None and emettitore is not None and settings.totp_chiave and settings.ticket_chiave
        else None
    )
    # Recupero e verifica email (W-SEC-005, DEC-38): servono l'indirizzo pubblico e l'adattatore email (solo
    # il finto, DEC-27). Senza, le rotte rispondono 503 (fail closed: nessun link senza una base fidata).
    posta_attiva = posta or (Posta.con_provider_finto() if settings.recupero_configurato() else None)
    servizio_recupero = (
        recupero.ServizioRecupero(
            engine, registro, servizio_auth, posta_attiva, settings.url_pubblico, orologio
        )
        if engine is not None and servizio_auth is not None and posta_attiva is not None
        and settings.url_pubblico
        else None
    )  # fmt: skip

    osservabilita.configura("api")

    def revoca_ricevuta(msg: dict[str, Any], loop: asyncio.AbstractEventLoop) -> None:
        """Messaggio dello scambio di revoca (`hcm.revoche`) ricevuto da un'altra replica."""
        try:
            t = uuid.UUID(str(msg["t"]))
            conta = uuid.UUID(str(msg["a"])) if "a" in msg else None
        except (KeyError, ValueError):
            return
        if msg.get("k") == "azienda":  # disattivazione dell'azienda (W-CFG-009): cache e tutti i socket
            cache_locale.invalida_tenant(t)  # la cache e per replica: svuotarla qui, non solo dove e arrivata
            asyncio.run_coroutine_threadsafe(hub.revoca_azienda(t), loop)
            return
        if msg.get("k") == "sedi":  # una sede nuova: gli ambiti di tutta l'azienda
            asyncio.run_coroutine_threadsafe(rivaluta_azienda_qui(t), loop)
            return
        if msg.get("k") == "permessi":  # permessi o sedi ridotti a un account: mai una chiusura in piu
            if conta is not None:
                asyncio.run_coroutine_threadsafe(rivaluta_qui(t, conta), loop)
            return
        frame = realtime.FRAME_WIPE if msg.get("k") == "wipe" else realtime.FRAME_REVOCA
        asyncio.run_coroutine_threadsafe(chiudi_ws_locali(t, msg.get("s"), conta, msg.get("x"), frame), loop)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        porta = os.environ.get("HCM_METRICS_PORT")
        if porta:
            esposte = metriche.avvia_server(int(porta))  # con piu processi le espone uno solo
            osservabilita.log().info("metriche.server", esposte=esposte)
        ricevitore = None
        ricevitore_revoche = None
        if settings.broker_url:
            loop = asyncio.get_running_loop()

            def ricevuto(msg: dict[str, Any]) -> None:
                asyncio.run_coroutine_threadsafe(hub.consegna(realtime.Evento.da_messaggio(msg)), loop)

            ricevitore = realtime.Ricevitore(settings.broker_url, ricevuto)
            ricevitore.start()

            def revocato(msg: dict[str, Any]) -> None:
                revoca_ricevuta(msg, loop)

            ricevitore_revoche = realtime.Ricevitore(settings.broker_url, revocato, realtime.SCAMBIO_REVOCHE)
            ricevitore_revoche.start()
        app.state.hub, app.state.ricevitore, app.state.loop = hub, ricevitore, asyncio.get_running_loop()
        app.state.ricevitore_revoche = ricevitore_revoche
        app.state.timer_confini = timer_confini
        yield
        for timer in list(
            timer_confini.values()
        ):  # W-STA-002: nessun timer di confine oltre la vita dell'app
            timer.cancel()
        timer_confini.clear()
        if ricevitore is not None:
            ricevitore.ferma()
        if ricevitore_revoche is not None:
            ricevitore_revoche.ferma()
        if engine is not None:
            await engine.dispose()
        if engine_piattaforma is not None:
            await engine_piattaforma.dispose()

    app = FastAPI(title=API_TITLE, version=__version__, lifespan=lifespan)
    app.state.revoca_ricevuta = revoca_ricevuta  # per le prove (il broker non serve)
    app.state.cache = cache_locale  # cache selettiva: invalidata per azienda a ogni cambio di stato
    app.state.servizio_piattaforma = servizio_piattaforma  # per le prove, mai usato dai gestori
    app.state.engine = engine  # per le prove (conteggio delle query), mai usato dai gestori
    app.include_router(piattaforma.crea_router(servizio_piattaforma))
    app.state.posta = posta_attiva  # per le prove (casella del provider finto), mai usato dai gestori
    ritoccato: list[bool] = []

    def openapi_contratto() -> dict[str, Any]:
        """Contratto standard di FastAPI con tre precisazioni per le rotte degli account."""
        spec = FastAPI.openapi(app)
        if ritoccato:
            return spec
        ritoccato.append(True)
        etag = {"ETag": {"description": "Versione dell'account", "schema": {"type": "string"}}}
        for percorso, operazioni in spec["paths"].items():
            if percorso.endswith("/platform/tenants/{id}/activation"):  # W-CFG-009: stesso If-Match
                for p in operazioni["post"].get("parameters", []):
                    if p["in"] == "header" and p["name"] == "if-match":
                        p["required"] = True
                operazioni["post"]["responses"]["200"].setdefault("headers", {}).update(
                    {"ETag": {"description": "Versione dell'azienda", "schema": {"type": "string"}}}
                )
            if "/parameters/{key}" in percorso or percorso.endswith("/sites/{site_id}"):
                for op in operazioni.values():  # W-CFG-002: If-Match obbligatorio, ETag = revisione
                    for p in op.get("parameters", []):
                        if p["in"] == "header" and p["name"] == "if-match":
                            p["required"] = True
                    if "200" in op["responses"]:
                        op["responses"]["200"].setdefault("headers", {}).update(
                            {"ETag": {"description": "Revisione o versione", "schema": {"type": "string"}}}
                        )
            if any(x in percorso for x in ("/qualifications", "/equipment-types", "/services")):
                for metodo, op in operazioni.items():  # W-CFG-007: If-Match obbligatorio, ETag = versione
                    if metodo == "patch":
                        for p in op.get("parameters", []):
                            if p["in"] == "header" and p["name"] == "if-match":
                                p["required"] = True
                    elenco = metodo == "get" and not percorso.endswith("_id}")
                    for codice in ("200", "201"):
                        if codice in op["responses"] and not elenco:
                            op["responses"][codice].setdefault("headers", {}).update(
                                {
                                    "ETag": {
                                        "description": "Versione dell'elemento",
                                        "schema": {"type": "string"},
                                    }
                                }
                            )
            # W-CFG-005, W-CFG-010: If-Match obbligatorio in scrittura, ETag = versione
            if "/branding" in percorso or "/onboarding" in percorso:
                for metodo, op in operazioni.items():
                    for p in op.get("parameters", []):
                        if p["in"] == "header" and p["name"] == "if-match":
                            p["required"] = True
                    if "200" in op["responses"]:
                        descrizione = (
                            "Impronta SHA-256 del logo" if percorso.endswith("/logo") and metodo == "get"
                            else "Versione dell'onboarding" if "/onboarding" in percorso
                            else "Versione del marchio"
                        )  # fmt: skip
                        op["responses"]["200"].setdefault("headers", {}).update(
                            {"ETag": {"description": descrizione, "schema": {"type": "string"}}}
                        )
            if any(x in percorso for x in ("/site-assignments", "/transfer-requests")):
                # W-STA-002: If-Match obbligatorio nelle decisioni, ETag = versione della richiesta o
                # dell'assegnazione (non sugli elenchi)
                for metodo, op in operazioni.items():
                    for p in op.get("parameters", []):
                        if p["in"] == "header" and p["name"] == "if-match":
                            p["required"] = True
                    elenco = metodo == "get" and percorso.endswith(
                        ("/site-assignments", "/transfer-requests")
                    )
                    for codice in ("200", "201"):
                        if codice in op["responses"] and not elenco:
                            op["responses"][codice].setdefault("headers", {}).update(
                                {
                                    "ETag": {
                                        "description": "Versione della richiesta o dell'assegnazione",
                                        "schema": {"type": "string"},
                                    }
                                }
                            )
            elif (
                "/requests" in percorso
            ):  # W-REQ-003: If-Match sul PATCH, Idempotency-Key sul POST di creazione
                for metodo, op in operazioni.items():
                    for p in op.get("parameters", []):
                        if p["in"] == "header" and p["name"] in ("if-match", "idempotency-key"):
                            p["required"] = True
                    con_versione = percorso.endswith("}") and metodo in ("get", "patch")
                    for codice in ("200", "201"):
                        if codice in op["responses"] and (
                            con_versione or (metodo == "post" and percorso.endswith("/requests"))
                        ):
                            op["responses"][codice].setdefault("headers", {}).update(
                                {
                                    "ETag": {
                                        "description": "Versione della richiesta",
                                        "schema": {"type": "string"},
                                    }
                                }
                            )
            elif "/patients" in percorso:  # W-REQ-001: If-Match obbligatorio sul PATCH, ETag = versione
                for metodo, op in operazioni.items():
                    for p in op.get("parameters", []):
                        if p["in"] == "header" and p["name"] == "if-match":
                            p["required"] = True
                    con_versione = percorso.endswith("}") and metodo in ("get", "patch")
                    for codice in ("200", "201"):
                        if codice in op["responses"] and (
                            con_versione or (metodo == "post" and percorso.endswith("/patients"))
                        ):
                            op["responses"][codice].setdefault("headers", {}).update(
                                {
                                    "ETag": {
                                        "description": "Versione del paziente",
                                        "schema": {"type": "string"},
                                    }
                                }
                            )
            elif "/export-templates" in percorso:  # W-HUB-013: If-Match obbligatorio; la versione e nel corpo
                for op in operazioni.values():
                    for p in op.get("parameters", []):
                        if p["in"] == "header" and p["name"] == "if-match":
                            p["required"] = True
            elif any(x in percorso for x in ("/drafts", "/saved-views", "/dashboard-preference")):
                # W-HUB-001/010/015: If-Match obbligatorio in modifica, ETag = versione
                for metodo, op in operazioni.items():
                    for p in op.get("parameters", []):
                        if p["in"] == "header" and p["name"] == "if-match":
                            p["required"] = True
                    elenco = metodo == "get" and percorso.endswith(("/drafts", "/saved-views"))
                    for codice in ("200", "201"):
                        if codice in op["responses"] and not elenco:
                            op["responses"][codice].setdefault("headers", {}).update(
                                {"ETag": {"description": "Versione", "schema": {"type": "string"}}}
                            )
            elif "/recurrences/" in percorso or percorso.endswith("/visits/{visit_id}/cancel"):
                # W-HUB-007/008/024: If-Match (digest dell'anteprima o versione) sempre obbligatorio
                for op in operazioni.values():
                    for p in op.get("parameters", []):
                        if p["in"] == "header" and p["name"] == "if-match":
                            p["required"] = True
            elif "/vehicles" in percorso:  # W-VEH-002: If-Match obbligatorio sul PATCH, ETag = versione
                for metodo, op in operazioni.items():
                    for p in op.get("parameters", []):
                        if p["in"] == "header" and p["name"] == "if-match":
                            p["required"] = True
                    con_versione = percorso.endswith("}") and metodo in ("get", "patch")
                    for codice in ("200", "201"):
                        if codice in op["responses"] and (
                            con_versione or (metodo == "post" and percorso.endswith("/vehicles"))
                        ):
                            op["responses"][codice].setdefault("headers", {}).update(
                                {
                                    "ETag": {
                                        "description": "Versione del veicolo",
                                        "schema": {"type": "string"},
                                    }
                                }
                            )
            elif "/operators" in percorso:  # W-STA-001: If-Match obbligatorio in scrittura, ETag = versione
                for metodo, op in operazioni.items():
                    for p in op.get("parameters", []):
                        if p["in"] == "header" and p["name"] == "if-match":
                            p["required"] = True
                    elenco = metodo == "get" and percorso.endswith("/operators")
                    for codice in ("200", "201"):
                        if codice in op["responses"] and not elenco:
                            op["responses"][codice].setdefault("headers", {}).update(
                                {
                                    "ETag": {
                                        "description": "Versione dell'operatore",
                                        "schema": {"type": "string"},
                                    }
                                }
                            )
            if percorso.endswith("/sites") and "post" in operazioni:
                operazioni["post"]["responses"]["201"].setdefault("headers", {}).update(
                    {"ETag": {"description": "Versione della sede", "schema": {"type": "string"}}}
                )
            if "/accounts" not in percorso:
                continue
            for metodo, op in operazioni.items():
                for p in op.get("parameters", []):
                    if p["in"] == "header" and p["name"] == "if-match":
                        p["required"] = True  # se manca risponde 428 (non 422), ma il contratto lo richiede
                elenco = metodo == "get" and percorso.endswith("/accounts")
                for codice in ("200", "201"):
                    if codice in op["responses"] and not elenco:
                        op["responses"][codice].setdefault("headers", {}).update(etag)
                if "201" in op["responses"]:
                    op["responses"]["201"]["headers"]["Location"] = {
                        "description": "Percorso dell'account creato",
                        "schema": {"type": "string"},
                    }
        return spec

    app.openapi = openapi_contratto  # type: ignore[method-assign]

    @app.exception_handler(account.ErroreAccount)
    async def errore_account(request: Request, exc: account.ErroreAccount) -> Response:
        extra: dict[str, Any] | None = (
            {"field_errors": [{"field": exc.campo, "code": exc.motivo}]}
            if isinstance(exc, account.RichiestaNonValida)
            else None
        )  # nome e codice fissi, mai il valore ricevuto
        if extra is not None and isinstance(exc, richieste.RichiestaConDate):
            extra["dates"] = exc.date_interessate  # solo date ISO delle occorrenze interessate
        esteso = getattr(exc, "extra_risposta", None)  # solo UUID e codici (violazioni della conferma)
        if esteso:
            extra = {**(extra or {}), **esteso}
        return errori.risposta(request, exc.status, exc.voce, extra=extra)

    limitate_viste: dict[str, float] = {}  # sessione -> ultimo audit (monotonic): al piu uno al minuto

    async def audit_limitata(request: Request, sessione: realtime.Sessione) -> None:
        """Audit negato `sessione.limitata_negata` (codice fisso, solo UUID e codici). Al piu uno per sessione
        al minuto su questa replica: un telefono che insiste non inonda il registro."""
        adesso_m = time.monotonic()
        if len(limitate_viste) > 4096:  # limite di memoria: si scartano le voci scadute
            for k in [k for k, v in limitate_viste.items() if adesso_m - v >= 60]:
                del limitate_viste[k]
        if adesso_m - limitate_viste.get(sessione.id, -60.0) < 60:
            return
        limitate_viste[sessione.id] = adesso_m
        operazione = str(getattr(request.scope.get("route"), "operation_id", ""))
        evento = account.evento_audit(
            sessione,
            A_SESSIONE_LIMITATA,
            "negato",
            None,
            [],
            "dispositivo_in_cancellazione",
            oggetto=operazione,
        )
        if evento is not None:
            await registro.registra(evento)

    @app.exception_handler(identita.SessioneLimitata)
    async def sessione_limitata(request: Request, exc: identita.SessioneLimitata) -> Response:
        try:
            await audit_limitata(request, sessione_da_richiesta(request))
        except HTTPException:  # nessuna identita da registrare: resta il 403
            pass
        return errori.risposta(request, status.HTTP_403_FORBIDDEN, errori.DISPOSITIVO_IN_CANCELLAZIONE)

    @app.exception_handler(autenticazione.TroppiTentativi)
    async def troppi_tentativi(request: Request, exc: autenticazione.TroppiTentativi) -> Response:
        return errori.risposta(request, exc.status, headers={"Retry-After": str(exc.attesa)})

    @app.middleware("http")
    async def correlazione(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        cid = osservabilita.id_valido(request.headers.get(osservabilita.INTESTAZIONE))
        inizio = time.perf_counter()
        with structlog.contextvars.bound_contextvars(correlation_id=cid):
            try:
                response = await call_next(request)
            except Exception as exc:
                # Errore imprevisto: corpo fisso e log della sola classe. Niente traceback: il testo di
                # un errore del database potrebbe contenere valori (username, nomi, hash).
                if request.method in ("GET", "HEAD") and errori.database_assente(exc):
                    # Solo le letture: di una scrittura interrotta non si sa se e arrivata, e non si puo dire
                    # «non eseguito, riprova» (DEC-218). Chi conferma una visita ha il suo 503 (conferma.py).
                    osservabilita.log().error("api.database_assente", errore=exc.__class__.__name__)
                    response = errori.risposta(
                        request, status.HTTP_503_SERVICE_UNAVAILABLE, headers={"Retry-After": "5"}
                    )
                else:
                    osservabilita.log().error("api.errore_interno", errore=exc.__class__.__name__)
                    response = errori.risposta(request, status.HTTP_500_INTERNAL_SERVER_ERROR)
            durata = time.perf_counter() - inizio
            route = request.scope.get("route")
            rotta = getattr(route, "path", "non_trovata")  # modello della rotta, mai il percorso con gli ID
            classe = f"{response.status_code // 100}xx"
            metriche.API_DURATA.labels(request.method, rotta, classe).observe(durata)
            osservabilita.log().info(
                "api.richiesta",
                metodo=request.method,
                rotta=rotta,
                stato=response.status_code,
                durata_ms=round(durata * 1000, 1),
            )
        response.headers[osservabilita.INTESTAZIONE] = cid
        logo_riusabile = (  # W-CFG-005: il logo e l'unica risposta di tenant che puo stare in cache privata
            getattr(request.scope.get("route"), "operation_id", "") == "marchio_logo_leggi"
            and response.status_code in (200, 304)
        )
        if not logo_riusabile and request.url.path.startswith(
            ("/api/v1/tenants/", "/api/v1/auth/", "/api/v1/me/", "/api/v1/platform/")
        ):
            response.headers["Cache-Control"] = (
                "no-store"  # dati di gestione, credenziali e ticket: mai in cache
            )
        return response

    @app.get("/health/live", response_model=Health, tags=["health"], operation_id="health_live")
    async def live() -> Health:
        """Il processo risponde."""
        return Health(status="ok", version=__version__)

    @app.get(
        "/health/ready",
        response_model=Health,
        tags=["health"],
        operation_id="health_ready",
        responses={503: {"model": Health, "description": "Database non raggiungibile"}},
    )
    async def ready(response: Response) -> Health:
        """Il processo può servire richieste: il database risponde."""
        if engine is None or not await db.ping(engine):
            response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
            return Health(status="unavailable", version=__version__)
        return Health(status="ok", version=__version__)

    servizio_sessioni = servizio_auth.sessioni if servizio_auth is not None else None
    servizio_altrui = (
        sessioni_altrui.ServizioSessioniAltrui(servizio_account, servizio_sessioni)
        if servizio_account is not None and servizio_sessioni is not None
        else None
    )

    servizio_dispositivi = (
        dispositivi_altrui.ServizioDispositiviAltrui(servizio_altrui, servizio_titolo)
        if servizio_altrui is not None and servizio_titolo is not None
        else None
    )

    servizio_cancellazione = (
        cancellazione_account.ServizioCancellazioneAccount(servizio_account, servizio_sessioni, servizio_auth)
        if servizio_account is not None
        else None
    )

    servizio_esportazione = (
        privacy_export.ServizioEsportazione(servizio_cancellazione)
        if servizio_cancellazione is not None
        else None
    )

    def modalita_web(request: Request) -> bool:
        """Client web (cookie HttpOnly) se dichiara `X-HCM-Client: web`; altrimenti Bearer (Android, API)."""
        return request.headers.get(sessioni.INTESTAZIONE_CLIENT, "").lower() == "web"

    def controlla_origine(request: Request) -> None:
        """Origin obbligatorio e in lista per ogni richiesta del browser con i cookie (CSRF, livello 1)."""
        if request.headers.get("origin") not in settings.origini_ws:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "origine non consentita")

    def controlla_csrf(request: Request, sid: uuid.UUID | None) -> None:
        """Origin in lista e token CSRF legato alla sessione (livello 2) sulle richieste con i cookie."""
        controlla_origine(request)
        if (
            servizio_sessioni is None
            or sid is None
            or not servizio_sessioni.csrf_valido(sid, request.headers.get(sessioni.INTESTAZIONE_CSRF))
        ):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "csrf non valido")

    def sessione_da_richiesta(request: Request) -> realtime.Sessione:
        """Autenticazione di ogni rotta protetta: ticket Bearer, oppure cookie `__Host-hcm_at` (web) con
        Origin e token CSRF sulle richieste che modificano. Un'intestazione Authorization non valida non
        ripiega sul cookie."""
        autorizzazione_h = request.headers.get("authorization")
        if autorizzazione_h is not None:
            ticket = autorizzazione_h.removeprefix("Bearer ").strip()
            sessione = autorizzazione.verifica_ticket(ticket) if ticket else None
        else:
            ticket = request.cookies.get(sessioni.COOKIE_ACCESSO, "")
            sessione = autorizzazione.verifica_ticket(ticket) if ticket else None
            if sessione is not None and request.method not in ("GET", "HEAD", "OPTIONS"):
                controlla_csrf(request, identita.id_sessione(sessione))
        if sessione is None:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "ticket non valido")
        return sessione

    def con_cookie(request: Request) -> bool:
        return request.headers.get("authorization") is None and sessioni.COOKIE_ACCESSO in request.cookies

    def imposta_cookie(
        response: Response,
        ticket: str,
        scade_ticket: datetime,
        adesso: datetime,
        refresh: str | None = None,
        scade_sessione: datetime | None = None,
        sid: uuid.UUID | None = None,
    ) -> None:
        """Cookie del client web: `__Host-` (Secure, Path=/, senza Domain), SameSite=Strict; ticket e refresh
        HttpOnly, il token CSRF no (lo legge il JavaScript del sito)."""
        base: dict[str, Any] = {"secure": True, "samesite": "strict", "path": "/"}
        response.set_cookie(
            sessioni.COOKIE_ACCESSO, ticket, max_age=max(1, int((scade_ticket - adesso).total_seconds())),
            httponly=True, **base,
        )  # fmt: skip
        if refresh is not None and scade_sessione is not None:
            durata = max(1, int((scade_sessione - adesso).total_seconds()))
            response.set_cookie(sessioni.COOKIE_REFRESH, refresh, max_age=durata, httponly=True, **base)
        if sid is not None and servizio_sessioni is not None and scade_sessione is not None:
            response.set_cookie(
                sessioni.COOKIE_CSRF, servizio_sessioni.csrf(sid),
                max_age=max(1, int((scade_sessione - adesso).total_seconds())), httponly=False, **base,
            )  # fmt: skip

    def cancella_cookie(response: Response) -> None:
        for nome, http_only in (
            (sessioni.COOKIE_ACCESSO, True),
            (sessioni.COOKIE_REFRESH, True),
            (sessioni.COOKIE_CSRF, False),
        ):
            response.delete_cookie(nome, secure=True, httponly=http_only, samesite="strict", path="/")

    async def attore_attuale(sessione: realtime.Sessione) -> identita.Attore | None:
        """Attore riletto dal DB (ruolo, ambiti, eccezioni, deleghe, revisione): una sessione con account
        vale solo finche l'account e attivo (W-SEC-002) e con i permessi di adesso (W-SEC-001)."""
        if sessione.account_id is None or engine is None:
            return None
        async with contesto.transazione_async(engine, sessione) as conn:
            return await identita.carica_attore(conn, sessione, orologio())

    async def ambito_ammesso(sessione: realtime.Sessione, ambito: str) -> bool:
        """Ambito di tempo reale: l'autenticatore E, per le sessioni con account, `permessi.ambito_consentito`
        sull'attore riletto dal database (grammatica `tenant | site:<uuid> | account:<uuid>`)."""
        if not autorizzazione.consentito(sessione, ambito):
            return False
        if sessione.account_id is None:
            return True
        attore = await attore_attuale(sessione)
        return attore is not None and permessi.ambito_consentito(attore, ambito)

    timer_confini: dict[tuple[uuid.UUID, uuid.UUID], asyncio.TimerHandle] = {}
    compiti_confine: set[asyncio.Task[None]] = set()

    def pianifica_confine(t: uuid.UUID, account_id: uuid.UUID, confine: datetime | None) -> None:
        """Timer in-process al prossimo confine di sede dell'Operatore (W-STA-002, SV-05): un solo timer per
        account, sostituito a ogni rivalutazione. Allo scatto rilegge l'ambito dal database (`rivaluta_qui`),
        che ripianifica il confine successivo. Ogni processo ha il timer delle proprie connessioni."""
        chiave = (t, account_id)
        vecchio = timer_confini.pop(chiave, None)
        if vecchio is not None:
            vecchio.cancel()
        if confine is None:
            return
        loop = asyncio.get_running_loop()

        def scattato() -> None:
            timer_confini.pop(chiave, None)
            compito = loop.create_task(rivaluta_qui(t, account_id))
            compiti_confine.add(compito)
            compito.add_done_callback(compiti_confine.discard)

        timer_confini[chiave] = loop.call_later(max(0.0, (confine - orologio()).total_seconds()), scattato)

    async def diffondi(messaggio: dict[str, str], se_fallisce: str) -> None:
        """Avvisa gli altri processi e le altre repliche (`hcm.revoche`, solo id opachi). Mai un errore verso
        il chiamante: lo stato e gia committato, e senza broker resta il ricontrollo ogni 60 s."""
        if not settings.broker_url:
            return
        try:
            await asyncio.wait_for(
                asyncio.to_thread(realtime.pubblica_revoca, settings.broker_url, messaggio), timeout=4
            )
        except Exception as exc:
            osservabilita.log().warning(se_fallisce, errore=exc.__class__.__name__)

    async def rivaluta_ws(sessione: realtime.Sessione, account_id: uuid.UUID) -> None:
        """Dopo il commit di una riduzione: le connessioni dell'account, in questo processo e negli altri."""
        await asyncio.gather(
            diffondi(
                {"t": str(sessione.tenant_id), "k": "permessi", "a": str(account_id)},
                "permessi.rivaluta_non_diffusa",
            ),
            rivaluta_qui(sessione.tenant_id, account_id),
        )

    async def rivaluta_qui(t: uuid.UUID, account_id: uuid.UUID) -> None:
        """Le connessioni dell'account in questo processo: ambiti ridotti (scope_changed) o connessioni
        chiuse. Mai un errore verso il chiamante."""
        try:
            # il contesto viene dall'identita della connessione aperta, mai da cio che dice il messaggio
            sessione = next(
                (
                    c.sessione
                    for c in list(hub.connessioni)
                    if c.sessione.account_id == account_id and c.sessione.tenant_id == t
                ),
                None,
            )
            if engine is None or sessione is None:
                pianifica_confine(t, account_id, None)
                return
            async with contesto.transazione_async(engine, sessione) as conn:
                attore = await identita.carica_attore_corrente(conn, t, account_id, orologio())
            valuta = None if attore is None else (lambda ambito: permessi.ambito_consentito(attore, ambito))
            # le connessioni con ticket di una revisione precedente si chiudono (il ticket non vale piu)
            await hub.rivaluta_account(t, account_id, valuta, None if attore is None else attore.revisione)
            # W-STA-002: l'ambito di un Operatore cambia da solo al prossimo confine di sede (inizio o fine di
            # un trasferimento): lo si rivaluta anche allora, senza job
            if (
                attore is not None
                and attore.confine is not None
                and any(
                    c.sessione.account_id == account_id and c.sessione.tenant_id == t
                    for c in list(hub.connessioni)
                )
            ):
                pianifica_confine(t, account_id, attore.confine)
            else:
                pianifica_confine(t, account_id, None)
        except Exception as exc:
            osservabilita.log().warning("permessi.rivaluta_ws_fallita", errore=exc.__class__.__name__)

    async def rivaluta_azienda_ws(sessione: realtime.Sessione) -> None:
        """Dopo `POST T/sites`: le connessioni di tutta l'azienda, in questo processo e negli altri."""
        await asyncio.gather(
            diffondi({"t": str(sessione.tenant_id), "k": "sedi"}, "permessi.rivaluta_non_diffusa"),
            rivaluta_azienda_qui(sessione.tenant_id),
        )

    async def rivaluta_azienda_qui(t: uuid.UUID) -> None:
        """Rivaluta le connessioni di TUTTI gli account dell'azienda in questo processo: l'insieme delle sedi
        e cambiato, quindi l'ambito `tenant` di alcuni.
        `auth_revision` non cambia: nessun ticket diventa invalido, solo gli ambiti si riducono."""
        account_ids = {
            c.sessione.account_id
            for c in list(hub.connessioni)
            if c.sessione.tenant_id == t and c.sessione.account_id is not None
        }
        for account_id in sorted(account_ids, key=str):
            await rivaluta_qui(t, account_id)

    @app.get(
        "/api/v1/eventi",
        response_model=PaginaEventi,
        tags=["realtime"],
        operation_id="eventi_recupero",
        responses={401: {"description": "Ticket non valido"}, 403: {"description": "Ambito non autorizzato"}},
    )
    async def eventi(
        request: Request,
        ambito: str = Query(max_length=64),
        dopo: int = Query(ge=0),
        authorization: str | None = Header(default=None),
    ) -> PaginaEventi:
        """Recupero dopo una riconnessione: eventi dell'ambito con id maggiore del cursore."""
        sessione = sessione_da_richiesta(request)
        if sessione.account_id is not None and await attore_attuale(sessione) is None:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "ticket non valido")
        if not await ambito_ammesso(sessione, ambito):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "ambito non autorizzato")
        if engine is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "database non configurato")
        lista = await realtime.eventi_dopo(engine, sessione.tenant_id, ambito, dopo)
        return PaginaEventi(
            eventi=[EventoPubblico(**e.pubblico()) for e in lista],
            cursore=lista[-1].id if lista else dopo,
            completo=len(lista) < realtime.LIMITE_RECUPERO,
        )

    @app.get(
        "/api/v1/allegati/{allegato_id}/contenuto",
        tags=["allegati"],
        operation_id="allegato_contenuto",
        response_class=Response,
        responses={
            200: {"content": {"application/octet-stream": {}}, "description": "Contenuto dell'allegato"},
            403: {"description": "Link scaduto o non valido"},
            404: {"description": "Allegato non disponibile"},
        },
    )
    def allegato_contenuto(
        request: Request,
        allegato_id: uuid.UUID,
        t: uuid.UUID,
        scade: int,
        firma: str = Query(max_length=128),
    ) -> Response:
        """Download con link firmato a scadenza (W-ARC-010). Mai dal bucket direttamente."""
        if servizio_allegati is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "allegati non configurati")
        try:
            tipo, dati = servizio_allegati.scarica(t, allegato_id, scade, firma)
        except LinkNonValido:
            return errori.risposta(request, status.HTTP_403_FORBIDDEN, errori.LINK_NON_VALIDO)
        except NonDisponibile:
            # Inesistente, in quarantena, rimosso o di un altro tenant (la RLS lo nasconde): stessa risposta.
            raise HTTPException(status.HTTP_404_NOT_FOUND) from None
        return Response(
            dati,
            media_type=tipo,
            headers={
                "Content-Disposition": "attachment",
                "X-Content-Type-Options": "nosniff",
                "Cache-Control": "no-store",
            },
        )

    # --- Gestione account (W-SEC-002; HCM-08 API-006): il tenant del percorso si confronta con l'identita ---

    async def registra_tenant_diverso(
        request: Request, sessione: realtime.Sessione, attore: uuid.UUID
    ) -> None:
        """Audit di una richiesta con tenant del percorso diverso o malformato (404 uniforme).

        Si scrive nel tenant dell'IDENTITA (mai in quello del percorso: l'altra azienda non vede ne riceve
        nulla) con una transazione breve: l'INSERT dell'evento e la valutazione degli alert (che legge solo il
        registro dell'azienda dell'identita), senza leggere nulla dell'altra azienda. Se la scrittura
        fallisce la risposta resta il 404 uniforme. L'account dell'attore NON si rilegge dal database
        (l'identita e quella del ticket): `attore_verificato` e falso."""
        operazione = str(getattr(request.scope.get("route"), "operation_id", ""))
        if "/sites/" in request.url.path:  # rotte di sede (W-HUB-016): prefisso `sede.`
            codice = AZIONI_AUDIT.get(operazione, f"{sedi.A_PREFISSO_GUARDIA}{operazione}")
        else:
            codice = AZIONI_AUDIT.get(operazione, f"account.{operazione}")
        await registro.registra(
            audit.EventoAudit(
                action_code=codice,
                actor_ref=attore,
                tenant_ref=sessione.tenant_id,  # dall'identita, mai dal percorso
                target_ref=None,
                scope_site_id=None,
                outcome="negato",
                correlation_id=osservabilita.correlazione_corrente() or "",
                reason_code="tenant_diverso",
                attore_verificato=False,
            )
        )

    async def sessione_tenant(
        request: Request, tenant_id: uuid.UUID, authorization: Annotated[str | None, Header()] = None
    ) -> realtime.Sessione:
        """Unico punto che legge `tenant_id` dal percorso (DEC-31): lo confronta con l'identita e restituisce
        la sola `Sessione`. Nessun handler, servizio, contesto RLS o query vede il valore del percorso."""
        sessione = sessione_da_richiesta(request)
        if sessione.account_id is None:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED)
        if sessione.tenant_id != tenant_id:  # diverso = non disponibile, prima di ogni accesso al database
            await registra_tenant_diverso(request, sessione, sessione.account_id)
            raise HTTPException(status.HTTP_404_NOT_FOUND)
        return sessione

    async def prima_della_validazione(request: Request, exc: RequestValidationError) -> JSONResponse | None:
        """Identita prima della validazione sotto `/api/v1/tenants/` (minore m1).

        FastAPI valida corpo e formato del percorso prima delle dipendenze: senza questo gestore un JSON
        malformato o un `tenant_id` non UUID darebbero 422 anche senza ticket. Qui: nessun ticket valido
        -> 401; ticket valido e `tenant_id` diverso da quello del ticket o malformato -> 404 uniforme con
        audit `tenant_diverso`, anche con JSON malformato. Residuo dichiarato: un ticket di revisione
        precedente o di un account sospeso con tenant uguale e corpo malformato riceve 422 (il database non
        si legge qui). Nessun accesso al database."""
        if not request.url.path.startswith("/api/v1/tenants/"):
            return None
        try:
            sessione = sessione_da_richiesta(request)
        except HTTPException as negato:  # 401 senza ticket valido, 403 per cookie senza Origin o CSRF validi
            return errori.risposta(request, negato.status_code)
        if sessione.account_id is None:
            return errori.risposta(request, status.HTTP_401_UNAUTHORIZED)
        # Tenant del percorso diverso da quello del ticket, o malformato: 404 uniforme e audit, anche con
        # un corpo JSON malformato (m-c). Lo stesso confronto di `sessione_tenant`, ma sul segmento grezzo.
        segmento = request.url.path.split("/")[4] if request.url.path.count("/") >= 4 else ""
        try:
            diverso = uuid.UUID(segmento) != sessione.tenant_id
        except ValueError:
            diverso = True
        if diverso or any(tuple(e["loc"][:2]) == ("path", "tenant_id") for e in exc.errors()):
            await registra_tenant_diverso(request, sessione, sessione.account_id)
            return errori.risposta(request, status.HTTP_404_NOT_FOUND)
        # Rotte di sede (`/tenants/{t}/sites/{s}/...`, W-HUB-016): una sede malformata e un 404 uniforme
        # prima della validazione del corpo, come una sede non disponibile (stessa risposta, stesso audit).
        # Il confronto con l'ambito e con il contesto resta alla dipendenza `sessione_sede`.
        parti = request.url.path.split("/")
        sede_malformata = False
        if len(parti) > 6 and parti[5] == "sites":
            try:
                uuid.UUID(parti[6])
            except ValueError:  # segmento grezzo: vale anche con un corpo JSON malformato
                sede_malformata = True
        if sede_malformata or any(tuple(e["loc"][:2]) == ("path", "site_id") for e in exc.errors()):
            operazione = str(getattr(request.scope.get("route"), "operation_id", ""))
            # Il database non e stato letto: l'account dell'attore non e verificato (`verificato=False`), come
            # in `registra_tenant_diverso`. Azienda e attore vengono dall'identita, mai dal percorso.
            evento = account.evento_audit(
                sessione,
                f"{sedi.A_PREFISSO_GUARDIA}{operazione}",
                "negato",
                None,
                [],
                "sede_non_disponibile",
                verificato=False,
            )
            if evento is not None:
                await registro.registra(evento)
            return errori.risposta(request, status.HTTP_404_NOT_FOUND)
        if len(parti) > 6 and parti[5] == "sites":
            # Sede UUID valido ma richiesta non valida (es. corpo malformato): lo stesso controllo d'ambito
            # della guardia, cosi una sede fuori ambito e un 404 uniforme con audit e mai un 422 che la
            # distingua. In ambito (o altro esito) resta il 422.
            try:
                operazione = str(getattr(request.scope.get("route"), "operation_id", ""))
                await sedi_o_503().verifica(sessione, uuid.UUID(parti[6]), operazione)
            except account.NonTrovato:
                return errori.risposta(request, status.HTTP_404_NOT_FOUND)
            except identita.SessioneLimitata:  # DEC-43: mai un 500 dal gestore della validazione
                await audit_limitata(request, sessione)
                return errori.risposta(
                    request, status.HTTP_403_FORBIDDEN, errori.DISPOSITIVO_IN_CANCELLAZIONE
                )
            except (account.ErroreAccount, HTTPException):
                return None
        return None

    errori.installa(app, prima_della_validazione)

    def servizio_o_503() -> account.ServizioAccount:
        if servizio_account is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_account

    def permessi_o_503() -> permessi_servizio.ServizioPermessi:
        if servizio_permessi is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_permessi

    # Le annotazioni sono stringhe (from __future__): FastAPI le risolve nel modulo, non fra i locali.
    # Per questo la dipendenza e il valore predefinito e non un alias di Annotated.
    identita_tenant = Depends(sessione_tenant)

    def sedi_o_503() -> sedi.ServizioSedi:
        if servizio_sedi is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_sedi

    def titolo_o_503() -> titolo_offline.ServizioTitoloOffline:
        if servizio_titolo is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_titolo

    async def sessione_sede(
        request: Request,
        site_id: Annotated[uuid.UUID, Path()],  # SOLO il percorso: una query `?site_id=` non lo sostituisce
        sessione: realtime.Sessione = identita_tenant,
    ) -> sedi.SedeAttiva:
        """Unico punto che legge `site_id` dal percorso delle rotte `S` (W-HUB-016): dopo `sessione_tenant`
        (DEC-31) verifica che la sede sia nell'ambito dell'attore (404 uniforme) e coincida con la sede attiva
        della sessione (409 `contesto_sede_diverso`). Restituisce la sede verificata: i gestori non leggono
        mai il segmento del percorso."""
        operazione = str(getattr(request.scope.get("route"), "operation_id", ""))
        site_id = uuid.UUID(str(request.path_params["site_id"]))  # difesa: mai dalla query
        await sedi_o_503().verifica(sessione, site_id, operazione)
        return sedi.SedeAttiva(sessione, site_id)

    # Per le prove: le rotte `S` nascono con i pacchetti operativi; la prova ne registra una nella sua app.
    app.state.sessione_sede = sessione_sede

    def con_etag(response: Response, a: account.AccountPubblico) -> None:
        response.headers["ETag"] = f'"{a.version}"'

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites",
        response_model=sedi.ElencoSedi,
        tags=["sedi"],
        operation_id="sedi_elenco",
        responses={k: v for k, v in ERRORI_LETTURA.items() if k in (401, 403, 404, 503)},
    )
    async def sedi_elenco(sessione: realtime.Sessione = identita_tenant) -> sedi.ElencoSedi:
        """Le sedi nell'ambito dell'attore (solo D e A): mai sedi non assegnate né di altre aziende."""
        return await sedi_o_503().elenco(sessione)

    # --- Parametri di azienda e sede, sedi (W-CFG-002; HCM-08 API-007). Autorizzazioni in `parametri` e
    # `sedi` (D9 c): valori aziendali e creazione sedi solo alla Direzione; override di sede e PATCH S anche
    # all'Amministrativo con la delega di configurazione su quella sede. ---

    def parametri_o_503() -> parametri.ServizioParametri:
        if servizio_parametri is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_parametri

    guardia_sede = Depends(sessione_sede)

    def con_etag_numero(response: Response, numero: int) -> None:
        response.headers["ETag"] = f'"{numero}"'

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites",
        response_model=sedi.SedeDettaglio,
        response_model_exclude_unset=True,
        status_code=status.HTTP_201_CREATED,
        tags=["sedi"],
        operation_id="sedi_crea",
        responses={k: v for k, v in ERRORI_ACCOUNT.items() if k in (401, 403, 409, 422, 503)},
    )
    async def sedi_crea(
        dati: sedi.CreaSede, response: Response, sessione: realtime.Sessione = identita_tenant
    ) -> sedi.SedeDettaglio:
        """Crea una sede (solo Direzione, con la chiave consentita su tutte le sedi). Chi crea e le altre
        Direzioni con ambito su tutte le sedi esistenti ricevono l'ambito della nuova sede (DEC-66). Codice
        gia usato, anche con maiuscole diverse: 409."""
        creata = await sedi_o_503().crea_sede(sessione, dati)
        # dopo il commit: chi non copre piu tutte le sedi perde `tenant` (scope_changed) sulle connessioni
        # aperte; chi le copre ancora lo conserva (DEC-66)
        await rivaluta_azienda_ws(sessione)
        con_etag_numero(response, creata.version)
        return creata

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}",
        response_model=sedi.SedeDettaglio,
        response_model_exclude_unset=True,
        tags=["sedi"],
        operation_id="sede_dettaglio",
        responses={k: v for k, v in ERRORI_ACCOUNT.items() if k in (401, 403, 404, 409, 503)},
    )
    async def sede_dettaglio(response: Response, sede: sedi.SedeAttiva = guardia_sede) -> sedi.SedeDettaglio:
        """Dettaglio della sede con `version` (ETag) per `PATCH S`: Direzione, o Amministrativo con la delega
        di configurazione su quella sede."""
        dettaglio = await sedi_o_503().dettaglio(sede.sessione, sede.site_id)
        con_etag_numero(response, dettaglio.version)
        return dettaglio

    @app.patch(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}",
        response_model=sedi.SedeDettaglio,
        response_model_exclude_unset=True,
        tags=["sedi"],
        operation_id="sede_modifica",
        responses=ERRORI_ACCOUNT,
    )
    async def sede_modifica(
        dati: sedi.ModificaSede,
        response: Response,
        if_match: str | None = Header(default=None),
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> sedi.SedeDettaglio:
        """Nome, fuso, indirizzo di una sede (il codice non cambia); If-Match = versione della sede."""
        servizio = sedi_o_503()
        versione = account.versione_da_if_match(if_match)
        async with servizio.scrittura(sede.sessione, sedi.A_AGGIORNA) as conn:
            attore = await sedi.verifica_in(
                conn, sede, orologio()
            )  # TOCTOU: nella transazione della scrittura
            modificata = await servizio.modifica_sede(conn, attore, sede.site_id, dati, versione)
        con_etag_numero(response, modificata.version)
        return modificata

    @app.get(
        "/api/v1/tenants/{tenant_id}/parameters",
        response_model=parametri.ElencoParametriAzienda,
        tags=["parametri"],
        operation_id="parametri_azienda_elenco",
        responses={k: v for k, v in ERRORI_LETTURA.items() if k in (401, 403, 404, 503)},
    )
    async def parametri_azienda_elenco(
        sessione: realtime.Sessione = identita_tenant,
    ) -> parametri.ElencoParametriAzienda:
        """Definizioni, valore aziendale efficace, origine e revisioni recenti (solo Direzione)."""
        return await parametri_o_503().elenco_azienda(sessione)

    @app.put(
        "/api/v1/tenants/{tenant_id}/parameters/{key}",
        response_model=parametri.ParametroAzienda,
        tags=["parametri"],
        operation_id="parametri_azienda_imposta",
        responses=ERRORI_ACCOUNT,
    )
    async def parametri_azienda_imposta(
        key: str,
        dati: parametri.ImpostaParametro,
        response: Response,
        if_match: str | None = Header(default=None),
        sessione: realtime.Sessione = identita_tenant,
    ) -> parametri.ParametroAzienda:
        """Valore aziendale di un parametro (solo Direzione, chiave consentita su tutte le sedi); If-Match =
        revisione corrente (0 se non ce n'e). Fuori dall'intervallo consigliato (provvisorio) serve
        `confirm_outside_recommended`: senza, 422 `conferma_richiesta` e nessun effetto."""
        servizio = parametri_o_503()
        versione = account.versione_da_if_match(if_match)
        esito = await servizio.imposta_azienda(
            sessione, key, dati.value, versione, dati.confirm_outside_recommended
        )
        con_etag_numero(response, esito.revision_no)
        return esito

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/parameters",
        response_model=parametri.ElencoParametriSede,
        tags=["parametri"],
        operation_id="parametri_sede_elenco",
        responses={k: v for k, v in ERRORI_ACCOUNT.items() if k in (401, 403, 404, 409, 503)},
    )
    async def parametri_sede_elenco(sede: sedi.SedeAttiva = guardia_sede) -> parametri.ElencoParametriSede:
        """Valore efficace e origine (iniziale, azienda, sede) di ogni parametro per la sede attiva."""
        return await parametri_o_503().elenco_sede(sede.sessione, sede.site_id)

    @app.put(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/parameters/{key}",
        response_model=parametri.ParametroSede,
        tags=["parametri"],
        operation_id="parametri_sede_imposta",
        responses=ERRORI_ACCOUNT,
    )
    async def parametri_sede_imposta(
        key: str,
        dati: parametri.ImpostaParametro,
        response: Response,
        if_match: str | None = Header(default=None),
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> parametri.ParametroSede:
        """Override di sede (Direzione, o Amministrativo con delega su quella sede); If-Match = revisione di
        sede (0 se non ce n'e)."""
        servizio = parametri_o_503()
        versione = account.versione_da_if_match(if_match)
        async with servizio.scrittura(sede.sessione, parametri.A_IMPOSTA_SEDE) as conn:
            attore = await sedi.verifica_in(
                conn, sede, orologio()
            )  # TOCTOU: nella transazione della scrittura
            esito = await servizio.imposta_sede(
                conn, attore, sede.site_id, key, dati.value, versione, dati.confirm_outside_recommended
            )
        con_etag_numero(response, esito.site_revision_no)
        return esito

    @app.delete(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/parameters/{key}",
        response_model=parametri.ParametroSede,
        tags=["parametri"],
        operation_id="parametri_sede_reset",
        responses=ERRORI_ACCOUNT,
    )
    async def parametri_sede_reset(
        key: str,
        response: Response,
        if_match: str | None = Header(default=None),
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> parametri.ParametroSede:
        """Reset: la sede torna al valore ereditato (lo storico resta); If-Match = revisione di sede."""
        servizio = parametri_o_503()
        versione = account.versione_da_if_match(if_match)
        async with servizio.scrittura(sede.sessione, parametri.A_RESET_SEDE) as conn:
            attore = await sedi.verifica_in(
                conn, sede, orologio()
            )  # TOCTOU: nella transazione della scrittura
            esito = await servizio.reset_sede(conn, attore, sede.site_id, key, versione)
        con_etag_numero(response, esito.site_revision_no)
        return esito

    # --- Cataloghi di qualifiche, tipi di dotazione e prestazioni (W-CFG-007; HCM-08 API-007). Oggetti di
    # livello azienda (D9 c, DEC-64): scrittura solo Direzione con la chiave su tutte le sedi; lettura D e A
    # con ambito su almeno una sede; Operatore 403. Autorizzazioni in `cataloghi`. ---

    def cataloghi_o_503() -> cataloghi.ServizioCataloghi:
        if servizio_cataloghi is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_cataloghi

    ERRORI_CATALOGO: dict[int | str, dict[str, Any]] = {
        k: v for k, v in ERRORI_ACCOUNT.items() if k in (401, 403, 404, 409, 412, 422, 428, 503)
    }
    ERRORI_CATALOGO_CREA: dict[int | str, dict[str, Any]] = {
        k: v for k, v in ERRORI_ACCOUNT.items() if k in (401, 403, 409, 422, 503)
    }
    ERRORI_CATALOGO_LETTURA: dict[int | str, dict[str, Any]] = {
        k: v for k, v in ERRORI_ACCOUNT.items() if k in (401, 403, 404, 503)
    }

    @app.get(
        "/api/v1/tenants/{tenant_id}/qualifications",
        response_model=cataloghi.ElencoVoci,
        tags=["cataloghi"],
        operation_id="qualifiche_elenco",
        responses=ERRORI_CATALOGO_LETTURA,
    )
    async def qualifiche_elenco(sessione: realtime.Sessione = identita_tenant) -> cataloghi.ElencoVoci:
        """Elenco con, per ogni voce, le prestazioni la cui revisione corrente la richiede (Direzione e
        Amministrativo con ambito su almeno una sede)."""
        return await cataloghi_o_503().elenco_voci(
            sessione, cataloghi.QUALIFICHE, cataloghi.A_QUALIFICHE_ELENCO
        )

    @app.post(
        "/api/v1/tenants/{tenant_id}/qualifications",
        response_model=cataloghi.VoceCatalogo,
        status_code=status.HTTP_201_CREATED,
        tags=["cataloghi"],
        operation_id="qualifiche_crea",
        responses=ERRORI_CATALOGO_CREA,
    )
    async def qualifiche_crea(
        dati: cataloghi.CreaVoce, response: Response, sessione: realtime.Sessione = identita_tenant
    ) -> cataloghi.VoceCatalogo:
        """Crea una qualifica (solo Direzione, chiave consentita su tutte le sedi). Codice
        immutabile, unico per
        azienda anche con maiuscole diverse: gia usato = 409."""
        creata = await cataloghi_o_503().crea_voce(
            sessione, cataloghi.QUALIFICHE, cataloghi.TIPO_QUALIFICA, dati, cataloghi.A_QUALIFICA_CREA
        )
        con_etag_numero(response, creata.version)
        return creata

    @app.get(
        "/api/v1/tenants/{tenant_id}/qualifications/{qualification_id}",
        response_model=cataloghi.VoceDettaglio,
        tags=["cataloghi"],
        operation_id="qualifiche_dettaglio",
        responses=ERRORI_CATALOGO_LETTURA,
    )
    async def qualifiche_dettaglio(
        qualification_id: uuid.UUID, response: Response, sessione: realtime.Sessione = identita_tenant
    ) -> cataloghi.VoceDettaglio:
        """Dettaglio con `version` (ETag), dipendenze ed eventi (creato, rinominato, disattivato,
        riattivato)."""
        voce = await cataloghi_o_503().dettaglio_voce(
            sessione,
            cataloghi.QUALIFICHE,
            cataloghi.TIPO_QUALIFICA,
            qualification_id,
            cataloghi.A_QUALIFICA_DETTAGLIO,
        )
        con_etag_numero(response, voce.version)
        return voce

    @app.patch(
        "/api/v1/tenants/{tenant_id}/qualifications/{qualification_id}",
        response_model=cataloghi.VoceCatalogo,
        tags=["cataloghi"],
        operation_id="qualifiche_modifica",
        responses=ERRORI_CATALOGO,
    )
    async def qualifiche_modifica(
        qualification_id: uuid.UUID,
        dati: cataloghi.ModificaVoce,
        response: Response,
        if_match: str | None = Header(default=None),
        sessione: realtime.Sessione = identita_tenant,
    ) -> cataloghi.VoceCatalogo:
        """Etichetta e/o stato di una qualifica (solo Direzione; il codice non cambia); If-Match = versione.
        Disattivare una voce in uso e ammesso: la risposta riporta le prestazioni che la richiedono."""
        versione = account.versione_da_if_match(if_match)
        modificata = await cataloghi_o_503().modifica_voce(
            sessione,
            cataloghi.QUALIFICHE,
            cataloghi.TIPO_QUALIFICA,
            qualification_id,
            dati,
            versione,
            cataloghi.A_QUALIFICA_MODIFICA,
        )
        con_etag_numero(response, modificata.version)
        return modificata

    @app.get(
        "/api/v1/tenants/{tenant_id}/equipment-types",
        response_model=cataloghi.ElencoVoci,
        tags=["cataloghi"],
        operation_id="dotazioni_elenco",
        responses=ERRORI_CATALOGO_LETTURA,
    )
    async def dotazioni_elenco(sessione: realtime.Sessione = identita_tenant) -> cataloghi.ElencoVoci:
        """Elenco con, per ogni voce, le prestazioni la cui revisione corrente la richiede (Direzione e
        Amministrativo con ambito su almeno una sede)."""
        return await cataloghi_o_503().elenco_voci(
            sessione, cataloghi.DOTAZIONI, cataloghi.A_DOTAZIONI_ELENCO
        )

    @app.post(
        "/api/v1/tenants/{tenant_id}/equipment-types",
        response_model=cataloghi.VoceCatalogo,
        status_code=status.HTTP_201_CREATED,
        tags=["cataloghi"],
        operation_id="dotazioni_crea",
        responses=ERRORI_CATALOGO_CREA,
    )
    async def dotazioni_crea(
        dati: cataloghi.CreaVoce, response: Response, sessione: realtime.Sessione = identita_tenant
    ) -> cataloghi.VoceCatalogo:
        """Crea un tipo di dotazione (solo Direzione, chiave consentita su tutte le sedi). Codice
        immutabile, unico per
        azienda anche con maiuscole diverse: gia usato = 409."""
        creata = await cataloghi_o_503().crea_voce(
            sessione, cataloghi.DOTAZIONI, cataloghi.TIPO_DOTAZIONE, dati, cataloghi.A_DOTAZIONE_CREA
        )
        con_etag_numero(response, creata.version)
        return creata

    @app.get(
        "/api/v1/tenants/{tenant_id}/equipment-types/{equipment_type_id}",
        response_model=cataloghi.VoceDettaglio,
        tags=["cataloghi"],
        operation_id="dotazioni_dettaglio",
        responses=ERRORI_CATALOGO_LETTURA,
    )
    async def dotazioni_dettaglio(
        equipment_type_id: uuid.UUID, response: Response, sessione: realtime.Sessione = identita_tenant
    ) -> cataloghi.VoceDettaglio:
        """Dettaglio con `version` (ETag), dipendenze ed eventi (creato, rinominato, disattivato,
        riattivato)."""
        voce = await cataloghi_o_503().dettaglio_voce(
            sessione,
            cataloghi.DOTAZIONI,
            cataloghi.TIPO_DOTAZIONE,
            equipment_type_id,
            cataloghi.A_DOTAZIONE_DETTAGLIO,
        )
        con_etag_numero(response, voce.version)
        return voce

    @app.patch(
        "/api/v1/tenants/{tenant_id}/equipment-types/{equipment_type_id}",
        response_model=cataloghi.VoceCatalogo,
        tags=["cataloghi"],
        operation_id="dotazioni_modifica",
        responses=ERRORI_CATALOGO,
    )
    async def dotazioni_modifica(
        equipment_type_id: uuid.UUID,
        dati: cataloghi.ModificaVoce,
        response: Response,
        if_match: str | None = Header(default=None),
        sessione: realtime.Sessione = identita_tenant,
    ) -> cataloghi.VoceCatalogo:
        """Etichetta e/o stato di un tipo di dotazione (solo Direzione; il codice non cambia);
        If-Match = versione.
        Disattivare una voce in uso e ammesso: la risposta riporta le prestazioni che la richiedono."""
        versione = account.versione_da_if_match(if_match)
        modificata = await cataloghi_o_503().modifica_voce(
            sessione,
            cataloghi.DOTAZIONI,
            cataloghi.TIPO_DOTAZIONE,
            equipment_type_id,
            dati,
            versione,
            cataloghi.A_DOTAZIONE_MODIFICA,
        )
        con_etag_numero(response, modificata.version)
        return modificata

    @app.get(
        "/api/v1/tenants/{tenant_id}/services",
        response_model=cataloghi.ElencoPrestazioni,
        tags=["cataloghi"],
        operation_id="prestazioni_elenco",
        responses=ERRORI_CATALOGO_LETTURA,
    )
    async def prestazioni_elenco(
        sessione: realtime.Sessione = identita_tenant,
    ) -> cataloghi.ElencoPrestazioni:
        """Prestazioni con la revisione corrente (Direzione e Amministrativo con ambito su una sede)."""
        return await cataloghi_o_503().elenco_prestazioni(sessione)

    @app.post(
        "/api/v1/tenants/{tenant_id}/services",
        response_model=cataloghi.PrestazioneDettaglio,
        status_code=status.HTTP_201_CREATED,
        tags=["cataloghi"],
        operation_id="prestazioni_crea",
        responses=ERRORI_CATALOGO_CREA,
    )
    async def prestazioni_crea(
        dati: cataloghi.CreaPrestazione, response: Response, sessione: realtime.Sessione = identita_tenant
    ) -> cataloghi.PrestazioneDettaglio:
        """Crea una prestazione con la sua prima revisione (solo Direzione). Qualifiche e dotazioni devono
        essere attive e dell'azienda (422 con codice fisso); codice gia usato = 409. La prestazione nasce con
        `version` 2 (creazione, poi assegnazione della revisione corrente): per `If-Match` usa l'ETag."""
        creata = await cataloghi_o_503().crea_prestazione(sessione, dati)
        con_etag_numero(response, creata.version)
        return creata

    @app.get(
        "/api/v1/tenants/{tenant_id}/services/{service_id}",
        response_model=cataloghi.PrestazioneDettaglio,
        tags=["cataloghi"],
        operation_id="prestazioni_dettaglio",
        responses=ERRORI_CATALOGO_LETTURA,
    )
    async def prestazioni_dettaglio(
        service_id: uuid.UUID, response: Response, sessione: realtime.Sessione = identita_tenant
    ) -> cataloghi.PrestazioneDettaglio:
        """Dettaglio con `version` (ETag), storico delle revisioni ed eventi."""
        dettaglio = await cataloghi_o_503().dettaglio_prestazione(sessione, service_id)
        con_etag_numero(response, dettaglio.version)
        return dettaglio

    @app.patch(
        "/api/v1/tenants/{tenant_id}/services/{service_id}",
        response_model=cataloghi.PrestazioneDettaglio,
        tags=["cataloghi"],
        operation_id="prestazioni_modifica",
        responses=ERRORI_CATALOGO,
    )
    async def prestazioni_modifica(
        service_id: uuid.UUID,
        dati: cataloghi.ModificaPrestazione,
        response: Response,
        if_match: str | None = Header(default=None),
        sessione: realtime.Sessione = identita_tenant,
    ) -> cataloghi.PrestazioneDettaglio:
        """Nome, stato e/o `revision` (crea una nuova revisione immutabile e la rende corrente); solo
        Direzione; If-Match = versione. Le revisioni vecchie non cambiano."""
        versione = account.versione_da_if_match(if_match)
        modificata = await cataloghi_o_503().modifica_prestazione(sessione, service_id, dati, versione)
        con_etag_numero(response, modificata.version)
        return modificata

    # --- Marchio dell'azienda: nome mostrato e logo PNG (W-CFG-005; HCM-08 `T/branding`). Lettura a ogni
    # account dell'azienda con ambito su almeno una sede; scrittura come i cataloghi (DEC-67). Regole in
    # `marchio`. ---

    def marchio_o_503() -> marchio.ServizioMarchio:
        if servizio_marchio is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_marchio

    ERRORI_MARCHIO_LETTURA: dict[int | str, dict[str, Any]] = {
        k: v for k, v in ERRORI_ACCOUNT.items() if k in (401, 403, 404, 503)
    }

    @app.get(
        "/api/v1/tenants/{tenant_id}/branding",
        response_model=marchio.Marchio,
        tags=["marchio"],
        operation_id="marchio_leggi",
        responses=ERRORI_MARCHIO_LETTURA,
    )
    async def marchio_leggi(
        response: Response, sessione: realtime.Sessione = identita_tenant
    ) -> marchio.Marchio:
        """Nome mostrato (quello scelto, altrimenti il nome di registro), presenza del logo, impronta e
        versione (ETag; 0 se il marchio non e mai stato scritto). Ogni account dell'azienda."""
        letto = await marchio_o_503().leggi(sessione)
        con_etag_numero(response, letto.version)
        return letto

    @app.patch(
        "/api/v1/tenants/{tenant_id}/branding",
        response_model=marchio.Marchio,
        tags=["marchio"],
        operation_id="marchio_modifica",
        responses=ERRORI_CATALOGO,
    )
    async def marchio_modifica(
        dati: marchio.ModificaNome,
        response: Response,
        if_match: str | None = Header(default=None),
        sessione: realtime.Sessione = identita_tenant,
    ) -> marchio.Marchio:
        """Nome mostrato; `null` torna al nome di registro. If-Match = versione del marchio."""
        versione = account.versione_da_if_match(if_match)
        modificato = await marchio_o_503().modifica_nome(sessione, dati, versione)
        con_etag_numero(response, modificato.version)
        return modificato

    @app.get(
        "/api/v1/tenants/{tenant_id}/branding/logo",
        response_model=None,
        response_class=Response,
        tags=["marchio"],
        operation_id="marchio_logo_leggi",
        responses={
            **ERRORI_MARCHIO_LETTURA,
            200: {
                "description": "Il logo (PNG)",
                "content": {marchio.TIPO_PNG: {"schema": BINARIO}},
                "headers": {
                    "ETag": {
                        "description": "SHA-256 esadecimale del logo, tra virgolette",
                        "schema": {"type": "string"},
                    },
                    "Cache-Control": {
                        "description": "`private, no-cache`: sempre rivalidato",
                        "schema": {"type": "string"},
                    },
                },
            },
            304: {
                "description": "Il client ha gia questa versione del logo (If-None-Match)",
                "headers": {
                    "ETag": {
                        "description": "SHA-256 esadecimale del logo, tra virgolette",
                        "schema": {"type": "string"},
                    },
                    "Cache-Control": {"description": "`private, no-cache`", "schema": {"type": "string"}},
                },
            },
        },
    )
    async def marchio_logo_leggi(
        if_none_match: str | None = Header(default=None), sessione: realtime.Sessione = identita_tenant
    ) -> Response:
        """Il logo dell'azienda del chiamante (PNG ripulito dai blocchi accessori). ETag = impronta SHA-256;
        con `If-None-Match` uguale: 304. Senza logo: 404."""
        logo = await marchio_o_503().logo(
            sessione, lambda impronta: marchio.etag_corrisponde(if_none_match, impronta)
        )
        if logo is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND)  # nessun logo: non e una negazione, nessun audit
        intestazioni = {
            "ETag": f'"{logo.sha256}"',
            "Cache-Control": "private, no-cache",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
            "Cross-Origin-Resource-Policy": "same-origin",
        }
        if logo.png is None:
            return Response(status_code=status.HTTP_304_NOT_MODIFIED, headers=intestazioni)
        return Response(
            logo.png,
            media_type=marchio.TIPO_PNG,
            headers=intestazioni | {"Content-Disposition": "inline"},
        )

    @app.put(
        "/api/v1/tenants/{tenant_id}/branding/logo",
        response_model=marchio.Marchio,
        tags=["marchio"],
        operation_id="marchio_logo_carica",
        responses=ERRORI_CATALOGO,
        openapi_extra={"requestBody": {"required": True, "content": {marchio.TIPO_PNG: {"schema": BINARIO}}}},
    )
    async def marchio_logo_carica(
        request: Request,
        response: Response,
        if_match: str | None = Header(default=None),
        sessione: realtime.Sessione = identita_tenant,
    ) -> marchio.Marchio:
        """Carica il logo: corpo `image/png` grezzo (Content-Type obbligatorio, al massimo 256 KB, 1024x1024
        px). Il file si valida e si RICOSTRUISCE con i soli blocchi di immagine; rifiuti 422 con codice fisso
        (`logo_non_png`, `logo_danneggiato`, `logo_troppo_grande`, `logo_dimensioni`). If-Match = versione."""
        versione = account.versione_da_if_match(if_match)
        servizio = marchio_o_503()
        tipo = request.headers.get("content-type", "").partition(";")[0].strip().lower()
        if tipo != marchio.TIPO_PNG:
            await servizio.rifiuta_logo(sessione, marchio.E_NON_PNG)
        try:
            grezzo = await marchio.leggi_corpo_limitato(request, marchio.MAX_LOGO_BYTE)
        except marchio.LogoNonValido as exc:
            await servizio.rifiuta_logo(sessione, exc.codice)
        except marchio.RichiestaInterrotta:  # client sparito a meta corpo: 400 fisso, nessuna scrittura
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "richiesta_interrotta") from None
        caricato = await servizio.carica_logo(sessione, grezzo, versione)
        con_etag_numero(response, caricato.version)
        return caricato

    @app.delete(
        "/api/v1/tenants/{tenant_id}/branding/logo",
        response_model=marchio.Marchio,
        tags=["marchio"],
        operation_id="marchio_logo_togli",
        responses=ERRORI_CATALOGO,
    )
    async def marchio_logo_togli(
        response: Response,
        if_match: str | None = Header(default=None),
        sessione: realtime.Sessione = identita_tenant,
    ) -> marchio.Marchio:
        """Toglie il logo (si torna al solo nome). If-Match = versione del marchio."""
        versione = account.versione_da_if_match(if_match)
        tolto = await marchio_o_503().togli_logo(sessione, versione)
        con_etag_numero(response, tolto.version)
        return tolto

    # --- Onboarding guidato (W-CFG-010; HCM-08 `T/onboarding`, HCM-09 UI-CFG-01). Minimi ricalcolati dal
    # database (DEC-69, DEC-70); D, o A con la delega di configurazione, su tutte le sedi; conferma dei
    # parametri solo dalla Direzione. Regole in `onboarding`. ---

    def onboarding_o_503() -> onboarding.ServizioOnboarding:
        if servizio_onboarding is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_onboarding

    @app.get(
        "/api/v1/tenants/{tenant_id}/onboarding",
        response_model=onboarding.Onboarding,
        tags=["onboarding"],
        operation_id="onboarding_leggi",
        responses=ERRORI_MARCHIO_LETTURA,
    )
    async def onboarding_leggi(
        response: Response, sessione: realtime.Sessione = identita_tenant
    ) -> onboarding.Onboarding:
        """Passi, passo su cui riprendere, minimi mancanti (ricalcolati) e versione (ETag; 0 se mai
        scritto)."""
        letto = await onboarding_o_503().leggi(sessione)
        con_etag_numero(response, letto.version)
        return letto

    @app.put(
        "/api/v1/tenants/{tenant_id}/onboarding/progress",
        response_model=onboarding.Onboarding,
        tags=["onboarding"],
        operation_id="onboarding_passo",
        responses=ERRORI_CATALOGO,
    )
    async def onboarding_passo(
        dati: onboarding.SalvaPasso,
        response: Response,
        if_match: str | None = Header(default=None),
        sessione: realtime.Sessione = identita_tenant,
    ) -> onboarding.Onboarding:
        """Salva il passo su cui riprendere il wizard. If-Match = versione; dopo il completamento 409."""
        versione = account.versione_da_if_match(if_match)
        salvato = await onboarding_o_503().salva_passo(sessione, dati, versione)
        con_etag_numero(response, salvato.version)
        return salvato

    @app.post(
        "/api/v1/tenants/{tenant_id}/onboarding/parameters/confirm",
        response_model=onboarding.Onboarding,
        tags=["onboarding"],
        operation_id="onboarding_parametri_conferma",
        responses=ERRORI_CATALOGO,
    )
    async def onboarding_parametri_conferma(
        response: Response,
        if_match: str | None = Header(default=None),
        sessione: realtime.Sessione = identita_tenant,
    ) -> onboarding.Onboarding:
        """La Direzione conferma i parametri dell'azienda (minimo dell'onboarding). If-Match = versione."""
        versione = account.versione_da_if_match(if_match)
        confermato = await onboarding_o_503().conferma_parametri(sessione, versione)
        con_etag_numero(response, confermato.version)
        return confermato

    @app.post(
        "/api/v1/tenants/{tenant_id}/onboarding/complete",
        response_model=onboarding.Onboarding,
        tags=["onboarding"],
        operation_id="onboarding_completa",
        responses=ERRORI_CATALOGO,
    )
    async def onboarding_completa(
        response: Response,
        if_match: str | None = Header(default=None),
        sessione: realtime.Sessione = identita_tenant,
    ) -> onboarding.Onboarding:
        """Verifica i minimi nel database e completa l'onboarding; 409 `prerequisiti_mancanti` senza effetti.
        If-Match = versione; gia completato: risposta uguale, nessuna scrittura, qualunque If-Match."""
        versione = account.versione_da_if_match(if_match)
        completato = await onboarding_o_503().completa(sessione, versione)
        con_etag_numero(response, completato.version)
        return completato

    # --- Operatori e qualifiche multiple (W-STA-001; HCM-08 API-008). Rotte `S`: guardia di sede, permesso
    # `operativo.operatori.gestire` (PER-029) sulla sede, scritture con `verifica_in` nella propria
    # transazione. ---

    def operatori_o_503() -> operatori.ServizioOperatori:
        if servizio_operatori is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_operatori

    ERRORI_OPERATORI: dict[int | str, dict[str, Any]] = {
        k: v for k, v in ERRORI_ACCOUNT.items() if k in (401, 403, 404, 409, 412, 422, 428, 503)
    }

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/operators",
        response_model=operatori.ElencoOperatori,
        tags=["operatori"],
        operation_id="operatori_elenco",
        responses={k: v for k, v in ERRORI_OPERATORI.items() if k in (401, 403, 404, 409, 422, 503)},
    )
    async def operatori_elenco(
        stato: Annotated[operatori.Stato | None, Query(alias="status")] = None,
        qualification_id: uuid.UUID | None = None,
        service_id: uuid.UUID | None = None,
        on: date | None = None,
        driving_eligible: bool | None = None,
        cursor: uuid.UUID | None = None,
        limit: int = Query(default=50, ge=1, le=operatori.LIMITE_PAGINA),
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> operatori.ElencoOperatori:
        """Operatori della sede, filtrabili per stato, qualifica (associazione aperta) e idoneita a una
        prestazione (revisione corrente) alla data `on` (default: oggi nella sede). `driving_eligible=true`
        restituisce solo chi puo fare il conducente (attivo e autorizzato dall'azienda alla guida,
        BR-RES-005); e indipendente dall'idoneita alla prestazione."""
        return await operatori_o_503().elenco(
            sede,
            stato=stato,
            qualifica=qualification_id,
            prestazione=service_id,
            giorno=on,
            guida=driving_eligible,
            cursore=cursor,
            limite=limit,
        )

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/operators",
        response_model=operatori.OperatoreCreato,
        status_code=status.HTTP_201_CREATED,
        tags=["operatori"],
        operation_id="operatori_crea",
        responses={k: v for k, v in ERRORI_OPERATORI.items() if k in (401, 403, 404, 409, 422, 503)},
    )
    async def operatori_crea(
        dati: operatori.CreaOperatore, response: Response, sede: sedi.SedeAttiva = guardia_sede
    ) -> operatori.OperatoreCreato:
        """Crea un operatore nella sede (sede principale, immutabile). Con `account_id` collega un account
        Operatore esistente, con `new_account` ne crea uno nella stessa transazione (password temporanea
        mostrata una sola volta); senza, nessun account. Codice duplicato (anche con maiuscole diverse): 409.
        Gli omonimi della sede sono segnalati, mai uniti."""
        servizio = operatori_o_503()
        async with servizio.scrittura(sede.sessione, operatori.A_CREA) as conn:
            attore = await sedi.verifica_in(
                conn, sede, orologio()
            )  # TOCTOU: nella transazione della scrittura
            creato = await servizio.crea(conn, attore, sede.site_id, dati)
        con_etag_numero(response, creato.operator.version)
        response.headers["Location"] = (
            f"/api/v1/tenants/{sede.sessione.tenant_id}/sites/{sede.site_id}/operators/{creato.operator.id}"
        )
        return creato

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/operators/{operator_id}",
        response_model=operatori.OperatoreDettaglio,
        tags=["operatori"],
        operation_id="operatori_dettaglio",
        responses={k: v for k, v in ERRORI_OPERATORI.items() if k in (401, 403, 404, 409, 503)},
    )
    async def operatori_dettaglio(
        operator_id: uuid.UUID, response: Response, sede: sedi.SedeAttiva = guardia_sede
    ) -> operatori.OperatoreDettaglio:
        """Dettaglio con `version` (ETag), qualifiche aperte ed eventi (solo codici e UUID). Operatore di
        un'altra sede o di un'altra azienda: 404 uniforme."""
        dettaglio = await operatori_o_503().dettaglio(sede, operator_id)
        con_etag_numero(response, dettaglio.version)
        return dettaglio

    @app.patch(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/operators/{operator_id}",
        response_model=operatori.OperatoreDettaglio,
        tags=["operatori"],
        operation_id="operatori_modifica",
        responses=ERRORI_OPERATORI,
    )
    async def operatori_modifica(
        operator_id: uuid.UUID,
        dati: operatori.ModificaOperatore,
        response: Response,
        if_match: str | None = Header(default=None),
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> operatori.OperatoreDettaglio:
        """Nome, cognome, abilitazione alla guida e/o stato (non_attivo con motivo). Il codice non cambia;
        If-Match = versione."""
        versione = account.versione_da_if_match(if_match)
        servizio = operatori_o_503()
        async with servizio.scrittura(sede.sessione, operatori.A_MODIFICA) as conn:
            attore = await sedi.verifica_in(
                conn, sede, orologio()
            )  # TOCTOU: nella transazione della scrittura
            esito = await servizio.modifica(conn, attore, sede.site_id, operator_id, dati, versione)
        con_etag_numero(response, esito.version)
        return esito

    @app.put(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/operators/{operator_id}/qualifications",
        response_model=operatori.OperatorePubblico,
        tags=["operatori"],
        operation_id="operatori_qualifiche_sostituisci",
        responses=ERRORI_OPERATORI,
    )
    async def operatori_qualifiche_sostituisci(
        operator_id: uuid.UUID,
        dati: operatori.SostituisciQualifiche,
        response: Response,
        if_match: str | None = Header(default=None),
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> operatori.OperatorePubblico:
        """Sostituisce l'insieme delle qualifiche (anche vuoto): le tolte si chiudono, lo storico resta; una
        qualifica disattivata non si assegna (422). If-Match = versione dell'operatore."""
        versione = account.versione_da_if_match(if_match)
        servizio = operatori_o_503()
        async with servizio.scrittura(sede.sessione, operatori.A_QUALIFICHE) as conn:
            attore = await sedi.verifica_in(
                conn, sede, orologio()
            )  # TOCTOU: nella transazione della scrittura
            esito = await servizio.sostituisci_qualifiche(
                conn, attore, sede.site_id, operator_id, dati, versione
            )
        con_etag_numero(response, esito.version)
        return esito

    @app.put(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/operators/{operator_id}/equipment",
        response_model=operatori.OperatorePubblico,
        tags=["operatori"],
        operation_id="operatori_dotazioni_sostituisci",
        responses=ERRORI_OPERATORI,
    )
    async def operatori_dotazioni_sostituisci(
        operator_id: uuid.UUID,
        dati: operatori.SostituisciDotazioni,
        response: Response,
        if_match: str | None = Header(default=None),
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> operatori.OperatorePubblico:
        """Sostituisce l'insieme delle dotazioni standard (anche vuoto): le tolte si chiudono, lo storico
        resta; un tipo disattivato, inesistente o di un'altra azienda non si assegna (422). If-Match =
        versione dell'operatore."""
        versione = account.versione_da_if_match(if_match)
        servizio = operatori_o_503()
        async with servizio.scrittura(sede.sessione, operatori.A_DOTAZIONI) as conn:
            attore = await sedi.verifica_in(
                conn, sede, orologio()
            )  # TOCTOU: nella transazione della scrittura
            esito = await servizio.sostituisci_dotazioni(
                conn, attore, sede.site_id, operator_id, dati, versione
            )
        con_etag_numero(response, esito.version)
        return esito

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/operators/{operator_id}/account",
        response_model=operatori.AccountCollegato,
        tags=["operatori"],
        operation_id="operatori_account_collega",
        responses=ERRORI_OPERATORI,
    )
    async def operatori_account_collega(
        operator_id: uuid.UUID,
        dati: operatori.CollegaAccount,
        response: Response,
        if_match: str | None = Header(default=None),
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> operatori.AccountCollegato:
        """Collega un account Operatore esistente (`account_id`, ambito esattamente la sede) o ne crea uno
        (`new_account`, password temporanea mostrata una sola volta) a un operatore SENZA account non
        disattivato (altrimenti 409). Serve PER-029 e `account.ordinari.gestire`. If-Match = versione."""
        versione = account.versione_da_if_match(if_match)
        servizio = operatori_o_503()
        async with servizio.scrittura(sede.sessione, operatori.A_ACCOUNT_COLLEGA) as conn:
            attore = await sedi.verifica_in(
                conn, sede, orologio()
            )  # TOCTOU: nella transazione della scrittura
            esito = await servizio.collega_account(conn, attore, sede.site_id, operator_id, dati, versione)
        con_etag_numero(response, esito.operator.version)
        return esito

    # --- Sforamenti reali (W-STA-006, DEC-81). Rotte `S`: guardia di sede, PER-029 sulla sede, scritture con
    # `verifica_in` nella propria transazione. ---

    def sforamenti_o_503() -> sforamenti.ServizioSforamenti:
        if servizio_sforamenti is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_sforamenti

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/operators/{operator_id}/overruns",
        response_model=sforamenti.ElencoSforamenti,
        tags=["operatori"],
        operation_id="operatori_sforamento_elenco",
        responses={k: v for k, v in ERRORI_OPERATORI.items() if k in (401, 403, 404, 409, 503)},
    )
    async def operatori_sforamento_elenco(
        operator_id: uuid.UUID, sede: sedi.SedeAttiva = guardia_sede
    ) -> sforamenti.ElencoSforamenti:
        """Ultimi sforamenti reali dell'operatore registrati nella sede (al piu 50), dal piu recente."""
        servizio = sforamenti_o_503()
        async with servizio.scrittura(sede.sessione, sforamenti.A_ELENCO) as conn:
            attore = await sedi.verifica_in(conn, sede, orologio())
            return await servizio.elenco(conn, attore, sede.site_id, operator_id)

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/operators/{operator_id}/overruns",
        response_model=sforamenti.Sforamento,
        status_code=status.HTTP_201_CREATED,
        tags=["operatori"],
        operation_id="operatori_sforamento_registra",
        responses={k: v for k, v in ERRORI_OPERATORI.items() if k in (401, 403, 404, 409, 422, 503)},
    )
    async def operatori_sforamento_registra(
        operator_id: uuid.UUID, dati: sforamenti.NuovoSforamento, sede: sedi.SedeAttiva = guardia_sede
    ) -> sforamenti.Sforamento:
        """Registra uno sforamento reale: il lavoro e finito a `ended_at` (fino a 72 ore fa). Il tempo
        effettivo si salva cosi com'e; il conflitto col turno in vigore (`oltre_turno` con i minuti, o
        `nessun_turno`) si fotografa nella riga. Nessun turno o visita viene modificato. Fine dentro il
        turno: 422 `entro_il_turno`. Stesso `client_event_id`: stesso esito (dati diversi: 409
        `evento_duplicato`)."""
        servizio = sforamenti_o_503()
        async with servizio.scrittura(sede.sessione, sforamenti.A_REGISTRA) as conn:
            attore = await sedi.verifica_in(
                conn, sede, orologio()
            )  # TOCTOU: nella transazione della scrittura
            return await servizio.registra(conn, attore, sede.site_id, operator_id, dati)

    # --- Assenze degli operatori (W-STA-004, DEC-136). Rotte `S`: come gli sforamenti. ---

    def assenze_o_503() -> assenze.ServizioAssenze:
        if servizio_assenze is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_assenze

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/operators/{operator_id}/unavailability",
        response_model=assenze.ElencoAssenze,
        tags=["operatori"],
        operation_id="operatori_assenza_elenco",
        responses={k: v for k, v in ERRORI_OPERATORI.items() if k in (401, 403, 404, 409, 503)},
    )
    async def operatori_assenza_elenco(
        operator_id: uuid.UUID,
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> assenze.ElencoAssenze:
        """Assenze in corso, programmate e recenti dell'operatore, dalla piu recente."""
        servizio = assenze_o_503()
        async with servizio.scrittura(sede.sessione, assenze.A_ELENCO) as conn:
            attore = await sedi.verifica_in(conn, sede, orologio())
            return await servizio.elenco(conn, attore, sede.site_id, operator_id)

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/operators/{operator_id}/unavailability",
        response_model=assenze.AssenzaRegistrata,
        status_code=status.HTTP_201_CREATED,
        tags=["operatori"],
        operation_id="operatori_assenza_crea",
        responses={k: v for k, v in ERRORI_OPERATORI.items() if k in (401, 403, 404, 409, 422, 503)},
    )
    async def operatori_assenza_crea(
        operator_id: uuid.UUID,
        dati: assenze.NuovaAssenza,
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> assenze.AssenzaRegistrata:
        """Registra un'assenza: vale in ogni sede. Nessuna visita cambia da sola: quelle toccate diventano non
        fattibili e `affected_visit_ids` le elenca (solo di questa sede), per cercare gli scenari."""
        servizio = assenze_o_503()
        async with servizio.scrittura(sede.sessione, assenze.A_CREA) as conn:
            attore = await sedi.verifica_in(conn, sede, orologio())
            return await servizio.crea(conn, attore, sede.site_id, operator_id, dati)

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/operators/{operator_id}/unavailability/{unavailability_id}/end",
        response_model=assenze.AssenzaRegistrata,
        tags=["operatori"],
        operation_id="operatori_assenza_termina",
        responses={k: v for k, v in ERRORI_OPERATORI.items() if k in (401, 403, 404, 409, 422, 503)},
    )
    async def operatori_assenza_termina(
        operator_id: uuid.UUID,
        unavailability_id: uuid.UUID,
        dati: assenze.FineAssenza,
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> assenze.AssenzaRegistrata:
        """Chiude un'assenza in corso o annulla quella non ancora cominciata."""
        servizio = assenze_o_503()
        async with servizio.scrittura(sede.sessione, assenze.A_TERMINA) as conn:
            attore = await sedi.verifica_in(conn, sede, orologio())
            return await servizio.termina(conn, attore, sede.site_id, operator_id, unavailability_id, dati)

    # --- Checklist delle attrezzature (W-REQ-005, DEC-85). Rotte `S`: guardia di sede, PER-031 sulla sede,
    # rilettura con `verifica_in` nella propria transazione. Rotte `M`: solo Operatore collegato a un
    # operatore, PER-035, sede dell'ambito effettivo (HCM-08 API-002). ---

    def checklist_o_503() -> checklist.ServizioChecklist:
        if servizio_checklist is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_checklist

    ERRORI_CHECKLIST: dict[int | str, dict[str, Any]] = {
        k: v for k, v in ERRORI_ACCOUNT.items() if k in (401, 403, 404, 409, 422, 503)
    }

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/checklists/standard",
        response_model=checklist.ChecklistStandard,
        tags=["checklist"],
        operation_id="checklist_standard_leggi",
        responses={k: v for k, v in ERRORI_CHECKLIST.items() if k in (401, 403, 404, 409, 503)},
    )
    async def checklist_standard_leggi(sede: sedi.SedeAttiva = guardia_sede) -> checklist.ChecklistStandard:
        """La checklist della sede: i tipi di dotazione che tutto il personale della sede controlla ogni
        giorno."""
        servizio = checklist_o_503()
        async with servizio.scrittura(sede.sessione, checklist.A_STANDARD_LEGGI) as conn:
            attore = await sedi.verifica_in(conn, sede, orologio())
            return await servizio.standard(conn, attore, sede.site_id)

    @app.put(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/checklists/standard",
        response_model=checklist.ChecklistStandard,
        tags=["checklist"],
        operation_id="checklist_standard_sostituisci",
        responses=ERRORI_CHECKLIST,
    )
    async def checklist_standard_sostituisci(
        dati: checklist.SostituisciStandard, sede: sedi.SedeAttiva = guardia_sede
    ) -> checklist.ChecklistStandard:
        """Sostituisce l'insieme dei tipi della checklist della sede (anche vuoto): i tolti si chiudono da
        oggi, i nuovi valgono da oggi, lo storico resta. Un tipo disattivato, inesistente o di un'altra
        azienda: 422 `dotazione_non_disponibile`."""
        servizio = checklist_o_503()
        async with servizio.scrittura(sede.sessione, checklist.A_STANDARD) as conn:
            attore = await sedi.verifica_in(conn, sede, orologio())  # TOCTOU: nella transazione
            return await servizio.sostituisci_standard(conn, attore, sede.site_id, dati)

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/checklists",
        response_model=checklist.EsitiSede,
        tags=["checklist"],
        operation_id="checklist_esiti",
        responses={k: v for k, v in ERRORI_CHECKLIST.items() if k in (401, 403, 404, 409, 422, 503)},
    )
    async def checklist_esiti(
        service_date: date | None = None, sede: sedi.SedeAttiva = guardia_sede
    ) -> checklist.EsitiSede:
        """Esiti del giorno (predefinito: oggi) per ogni operatore che lavora per la sede: voci con origini e
        stato, e le mancanze dichiarate (`non_disponibile`). Nessun annullamento automatico."""
        servizio = checklist_o_503()
        async with servizio.scrittura(sede.sessione, checklist.A_ESITI) as conn:
            attore = await sedi.verifica_in(conn, sede, orologio())
            return await servizio.esiti(conn, attore, sede.site_id, service_date)

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/checklists/extras",
        response_model=checklist.Extra,
        status_code=status.HTTP_201_CREATED,
        tags=["checklist"],
        operation_id="checklist_extra_aggiungi",
        responses=ERRORI_CHECKLIST,
    )
    async def checklist_extra_aggiungi(
        dati: checklist.NuovoExtra, sede: sedi.SedeAttiva = guardia_sede
    ) -> checklist.Extra:
        """Aggiunge a un operatore un extra per un giorno (oggi o fino a 60 giorni avanti). L'operatore deve
        lavorare per la sede quel giorno (404 uniforme). Lo stesso extra gia attivo: 409
        `extra_gia_presente`."""
        servizio = checklist_o_503()
        async with servizio.scrittura(sede.sessione, checklist.A_EXTRA) as conn:
            attore = await sedi.verifica_in(conn, sede, orologio())  # TOCTOU: nella transazione
            return await servizio.aggiungi_extra(conn, attore, sede.site_id, dati)

    @app.delete(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/checklists/extras/{extra_id}",
        status_code=status.HTTP_204_NO_CONTENT,
        tags=["checklist"],
        operation_id="checklist_extra_rimuovi",
        responses={k: v for k, v in ERRORI_CHECKLIST.items() if k in (401, 403, 404, 409, 503)},
    )
    async def checklist_extra_rimuovi(extra_id: uuid.UUID, sede: sedi.SedeAttiva = guardia_sede) -> Response:
        """Rimuove un extra attivo (la riga resta nello storico con l'istante di rimozione)."""
        servizio = checklist_o_503()
        async with servizio.scrittura(sede.sessione, checklist.A_EXTRA_RIMOSSO) as conn:
            attore = await sedi.verifica_in(conn, sede, orologio())  # TOCTOU: nella transazione
            await servizio.rimuovi_extra(conn, attore, sede.site_id, extra_id)
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    # --- Pazienti: anagrafica minima e domicilio (W-REQ-001, W-REQ-007, W-HUB-029; API-010; DEC-88..90).
    # Rotte `S`: guardia di sede (Operatore 403 prima di leggere), permesso PER-021 sulla sede, visibilita per
    # sede con `patient_site_access`, scritture con `verifica_in` nella propria transazione. ---

    def pazienti_o_503() -> pazienti.ServizioPazienti:
        if servizio_pazienti is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_pazienti

    ERRORI_PAZIENTI: dict[int | str, dict[str, Any]] = {
        k: v for k, v in ERRORI_ACCOUNT.items() if k in (401, 403, 404, 409, 412, 422, 428, 503)
    }

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/patients",
        response_model=pazienti.ElencoPazienti,
        tags=["pazienti"],
        operation_id="pazienti_elenco",
        responses={k: v for k, v in ERRORI_PAZIENTI.items() if k in (401, 403, 404, 409, 422, 503)},
    )
    async def pazienti_elenco(
        q: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
        cursor: uuid.UUID | None = None,
        limit: int = Query(default=50, ge=1, le=pazienti.LIMITE_PAGINA),
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> pazienti.ElencoPazienti:
        """Pazienti visibili nella SEDE CORRENTE (mai le altre sedi), per cognome e nome. `q`: ogni parola
        deve comparire nel nome, nel cognome o nel telefono. Il log non registra la query string."""
        return await pazienti_o_503().elenco(sede, q=q, cursore=cursor, limite=limit)

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/patients",
        response_model=pazienti.PazienteDettaglio,
        status_code=status.HTTP_201_CREATED,
        tags=["pazienti"],
        operation_id="pazienti_crea",
        responses={k: v for k, v in ERRORI_PAZIENTI.items() if k in (401, 403, 404, 409, 422, 503)},
    )
    async def pazienti_crea(
        dati: pazienti.CreaPaziente, response: Response, sede: sedi.SedeAttiva = guardia_sede
    ) -> pazienti.PazienteDettaglio:
        """Crea un paziente con accesso alla sede del percorso: nome, cognome, telefono ed eventuale
        domicilio. Nessun dato clinico. Gli omonimi visibili nella sede sono un avviso (`homonym_ids`)."""
        servizio = pazienti_o_503()
        async with servizio.scrittura(sede.sessione, pazienti.A_CREA) as conn:
            attore = await sedi.verifica_in(conn, sede, orologio())  # TOCTOU: nella transazione
            creato = await servizio.crea(conn, attore, sede.site_id, dati)
        con_etag_numero(response, creato.version)
        response.headers["Location"] = (
            f"/api/v1/tenants/{sede.sessione.tenant_id}/sites/{sede.site_id}/patients/{creato.id}"
        )
        return creato

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/patients/{patient_id}",
        response_model=pazienti.PazienteDettaglio,
        tags=["pazienti"],
        operation_id="pazienti_dettaglio",
        responses={k: v for k, v in ERRORI_PAZIENTI.items() if k in (401, 403, 404, 409, 503)},
    )
    async def pazienti_dettaglio(
        patient_id: uuid.UUID, response: Response, sede: sedi.SedeAttiva = guardia_sede
    ) -> pazienti.PazienteDettaglio:
        """Dettaglio con `version` (ETag), domicilio corrente e avviso omonimi. Paziente di un'altra sede o di
        un'altra azienda: 404 uniforme."""
        dettaglio = await pazienti_o_503().dettaglio(sede, patient_id)
        con_etag_numero(response, dettaglio.version)
        return dettaglio

    @app.patch(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/patients/{patient_id}",
        response_model=pazienti.PazienteDettaglio,
        tags=["pazienti"],
        operation_id="pazienti_modifica",
        responses=ERRORI_PAZIENTI,
    )
    async def pazienti_modifica(
        patient_id: uuid.UUID,
        dati: pazienti.ModificaPaziente,
        response: Response,
        if_match: str | None = Header(default=None),
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> pazienti.PazienteDettaglio:
        """Nome, cognome, telefono e/o un domicilio NUOVO (una nuova versione: la vecchia resta nello
        storico). If-Match = versione del paziente."""
        versione = account.versione_da_if_match(if_match)
        servizio = pazienti_o_503()
        async with servizio.scrittura(sede.sessione, pazienti.A_MODIFICA) as conn:
            attore = await sedi.verifica_in(conn, sede, orologio())  # TOCTOU: nella transazione
            esito = await servizio.modifica(conn, attore, sede.site_id, patient_id, dati, versione)
        con_etag_numero(response, esito.version)
        return esito

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/patients/{patient_id}/addresses",
        response_model=pazienti.ElencoIndirizzi,
        tags=["pazienti"],
        operation_id="pazienti_indirizzi",
        responses={k: v for k, v in ERRORI_PAZIENTI.items() if k in (401, 403, 404, 409, 503)},
    )
    async def pazienti_indirizzi(
        patient_id: uuid.UUID, sede: sedi.SedeAttiva = guardia_sede
    ) -> pazienti.ElencoIndirizzi:
        """Storico dei domicili, dal piu recente: il corrente (`current`) e il primo; i precedenti non si
        riscrivono mai."""
        return await pazienti_o_503().indirizzi(sede, patient_id)

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/addresses/geocode",
        response_model=pazienti.EsitoGeocodifica,
        tags=["pazienti"],
        operation_id="pazienti_geocodifica",
        responses={k: v for k, v in ERRORI_PAZIENTI.items() if k in (401, 403, 404, 409, 422, 503)},
    )
    async def pazienti_geocodifica(
        dati: pazienti.RichiestaGeocodifica, sede: sedi.SedeAttiva = guardia_sede
    ) -> pazienti.EsitoGeocodifica:
        """Candidati SINTETICI e deterministici (DEC-88): provider `finto`, coordinate artificiali, qualita
        dichiarata. Nessuna rete e nessuna scrittura."""
        servizio = pazienti_o_503()
        async with servizio.scrittura(sede.sessione, pazienti.A_GEOCODIFICA) as conn:
            attore = await sedi.verifica_in(conn, sede, orologio())  # TOCTOU: nella transazione
            return servizio.geocodifica(attore, sede.site_id, dati)

    # --- Richieste di prestazione e occorrenze (W-REQ-006, W-REQ-003, W-REQ-008, W-REQ-004, W-REQ-002,
    # W-HUB-033, W-HUB-025, W-HUB-026; API-011; DEC-91..93). Rotte `S`: guardia di sede (Operatore 403 prima
    # di leggere), PER-022 sulla sede anche in lettura, `verifica_in` nella propria transazione. Nessuna rotta
    # `/me/` o di azienda crea richieste (BR-REQ-001). ---

    def richieste_o_503() -> richieste.ServizioRichieste:
        if servizio_richieste is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_richieste

    ERRORI_RICHIESTE: dict[int | str, dict[str, Any]] = {
        k: v for k, v in ERRORI_ACCOUNT.items() if k in (401, 403, 404, 409, 412, 422, 428, 503)
    }

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/requests",
        response_model=richieste.ElencoRichiesteServizio,
        tags=["richieste"],
        operation_id="richieste_elenco",
        responses={k: v for k, v in ERRORI_RICHIESTE.items() if k in (401, 403, 404, 409, 422, 503)},
    )
    async def richieste_elenco(
        state: richieste.StatoRichiesta | None = None,
        priority: richieste.Priorita | None = None,
        patient_id: uuid.UUID | None = None,
        cursor: uuid.UUID | None = None,
        limit: int = Query(default=50, ge=1, le=richieste.LIMITE_PAGINA),
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> richieste.ElencoRichiesteServizio:
        """Richieste della SEDE CORRENTE, dalla piu recente (pagina al piu 100, cursore = id)."""
        servizio = richieste_o_503()
        async with servizio.scrittura(sede.sessione, richieste.A_ELENCO) as conn:
            attore = await sedi.verifica_in(conn, sede, orologio())  # TOCTOU: nella transazione
            return await servizio.elenco(
                conn,
                attore,
                sede.site_id,
                stato=state,
                priorita=priority,
                paziente=patient_id,
                cursore=cursor,
                limite=limit,
            )

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/requests",
        response_model=richieste.RichiestaDettaglio,
        status_code=status.HTTP_201_CREATED,
        tags=["richieste"],
        operation_id="richieste_crea",
        responses={k: v for k, v in ERRORI_RICHIESTE.items() if k in (401, 403, 404, 409, 422, 428, 503)},
    )
    async def richieste_crea(
        dati: richieste.CreaRichiesta,
        response: Response,
        idempotency_key: str | None = Header(default=None),
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> richieste.RichiestaDettaglio:
        """Crea una richiesta in `bozza` nella sede del percorso (la sede non e nel corpo). `Idempotency-Key`
        (UUID) obbligatoria: stessa chiave e stesso corpo = la stessa richiesta; corpo diverso = 409
        `chiave_riutilizzata`. L'origine e amministrativa: nessuna rotta dell'app crea richieste."""
        chiave = richieste.chiave_idempotenza(idempotency_key)
        servizio = richieste_o_503()
        async with servizio.scrittura(sede.sessione, richieste.A_CREA) as conn:
            attore = await sedi.verifica_in(conn, sede, orologio())  # TOCTOU: nella transazione
            creata, replica = await servizio.crea(conn, attore, sede.site_id, dati, chiave)
        con_etag_numero(response, creata.version)
        response.headers["Location"] = (
            f"/api/v1/tenants/{sede.sessione.tenant_id}/sites/{sede.site_id}/requests/{creata.id}"
        )
        if replica:
            response.headers["Idempotent-Replayed"] = "true"
        return creata

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/requests/{request_id}",
        response_model=richieste.RichiestaDettaglio,
        tags=["richieste"],
        operation_id="richieste_dettaglio",
        responses={k: v for k, v in ERRORI_RICHIESTE.items() if k in (401, 403, 404, 409, 503)},
    )
    async def richieste_dettaglio(
        request_id: uuid.UUID, response: Response, sede: sedi.SedeAttiva = guardia_sede
    ) -> richieste.RichiestaDettaglio:
        """Dettaglio con `version` (ETag), righe, ricorrenze ed extra. Altra sede o azienda: 404 uniforme."""
        servizio = richieste_o_503()
        async with servizio.scrittura(sede.sessione, richieste.A_DETTAGLIO) as conn:
            attore = await sedi.verifica_in(conn, sede, orologio())  # TOCTOU: nella transazione
            dettaglio = await servizio.dettaglio(conn, attore, sede.site_id, request_id)
        con_etag_numero(response, dettaglio.version)
        return dettaglio

    @app.patch(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/requests/{request_id}",
        response_model=richieste.RichiestaDettaglio,
        tags=["richieste"],
        operation_id="richieste_modifica",
        responses=ERRORI_RICHIESTE,
    )
    async def richieste_modifica(
        request_id: uuid.UUID,
        dati: richieste.ModificaRichiesta,
        response: Response,
        if_match: str | None = Header(default=None),
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> richieste.RichiestaDettaglio:
        """Priorita, scadenza e passaggio `bozza` -> `da_pianificare` (genera le occorrenze, nessuna
        confermata). If-Match = versione della richiesta."""
        versione = account.versione_da_if_match(if_match)
        servizio = richieste_o_503()
        async with servizio.scrittura(sede.sessione, richieste.A_MODIFICA) as conn:
            attore = await sedi.verifica_in(conn, sede, orologio())  # TOCTOU: nella transazione
            esito = await servizio.modifica(conn, attore, sede.site_id, request_id, dati, versione)
        con_etag_numero(response, esito.version)
        return esito

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/requests/{request_id}/occurrences",
        response_model=richieste.ElencoOccorrenze,
        tags=["richieste"],
        operation_id="richieste_occorrenze",
        responses={k: v for k, v in ERRORI_RICHIESTE.items() if k in (401, 403, 404, 409, 422, 503)},
    )
    async def richieste_occorrenze(
        request_id: uuid.UUID,
        cursor: uuid.UUID | None = None,
        limit: int = Query(default=50, ge=1, le=richieste.LIMITE_PAGINA),
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> richieste.ElencoOccorrenze:
        """Occorrenze della richiesta (da pianificare) con posti e dotazioni, per data."""
        servizio = richieste_o_503()
        async with servizio.scrittura(sede.sessione, richieste.A_OCCORRENZE) as conn:
            attore = await sedi.verifica_in(conn, sede, orologio())  # TOCTOU: nella transazione
            return await servizio.occorrenze(
                conn, attore, sede.site_id, request_id, cursore=cursor, limite=limit
            )

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/requests/{request_id}/duplicate-check",
        response_model=richieste.EsitoDuplicati,
        tags=["richieste"],
        operation_id="richieste_controllo_duplicati",
        responses={k: v for k, v in ERRORI_RICHIESTE.items() if k in (401, 403, 404, 409, 503)},
    )
    async def richieste_controllo_duplicati(
        request_id: uuid.UUID, sede: sedi.SedeAttiva = guardia_sede
    ) -> richieste.EsitoDuplicati:
        """AVVISO non bloccante di duplicato funzionale (stesso paziente, prestazione e data nella sede): solo
        id e date, al piu 50. Non scrive e non vincola la scelta."""
        servizio = richieste_o_503()
        async with servizio.scrittura(sede.sessione, richieste.A_DUPLICATI) as conn:
            attore = await sedi.verifica_in(conn, sede, orologio())  # TOCTOU: nella transazione
            return await servizio.controllo_duplicati(conn, attore, sede.site_id, request_id)

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/requests/{request_id}/retry-planning",
        response_model=pianificazione.PianRiesame,
        status_code=202,
        tags=["pianificazione"],
        operation_id="pianificazione_riprova",
        responses={k: v for k, v in ERRORI_RICHIESTE.items() if k in (401, 403, 404, 409, 503)},
    )
    async def pianificazione_riprova(
        request_id: uuid.UUID, sede: sedi.SedeAttiva = guardia_sede
    ) -> pianificazione.PianRiesame:
        """Chiede il riesame della sede (W-LIF-003): asincrono, deduplicato, non conferma nulla."""
        servizio = pianificazione_o_503()
        tenant = sede.sessione.tenant_id
        async with servizio.scrittura(sede.sessione, pianificazione.A_RIPROVA) as conn:
            attore = await sedi.verifica_in(conn, sede, orologio())  # TOCTOU: nella transazione
            await servizio.riprova(conn, attore, sede.site_id, request_id)
            situazione = await riesame_job.situazione(conn, tenant, sede.site_id)
        dsn = settings.database_url
        if dsn is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        try:
            invio = await asyncio.to_thread(riesame_job.accoda, dsn, tenant, situazione, orologio())
        except jobs.AziendaNonAttiva:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE) from None
        async with servizio.scrittura(sede.sessione, pianificazione.A_RIPROVA) as conn:
            stato = await riesame_job.stato_job(conn, tenant, invio.job_id)
        return pianificazione.PianRiesame.model_validate(
            {"job_id": invio.job_id, "new": invio.nuovo, "state": stato}
        )

    # --- Pianificazione: ricerca di slot, proposte, conferma atomica (W-HUB-006, W-HUB-011, W-LIF-002,
    # W-HUB-028, W-VIS-003, W-LIF-001; PER-023, PER-024; API-011; DEC-94..98). Rotte `S`: guardia di sede
    # (Operatore 403 prima di leggere), 404 uniforme fra sedi e aziende, nessun costo esposto. ---

    def pianificazione_o_503() -> pianificazione.ServizioPianificazione:
        if servizio_pianificazione is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_pianificazione

    def conferma_o_503() -> conferma.ServizioConferma:
        if servizio_conferma is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_conferma

    def conflitti_o_503() -> conflitti_operativi.ServizioConflitti:
        if servizio_conflitti is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_conflitti

    def agenda_o_503() -> agenda.ServizioAgenda:
        if servizio_agenda is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_agenda

    def rettifiche_o_503() -> rettifiche.ServizioRettifiche:
        return rettifiche.ServizioRettifiche(conferma_o_503(), agenda_o_503().ricalcola)

    def sincronizzazione_o_503() -> sincronizzazione.ServizioSincronizzazione:
        if servizio_sincronizzazione is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_sincronizzazione

    def visite_o_503() -> visite.ServizioVisite:
        if servizio_visite is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_visite

    ERRORI_PIANIFICAZIONE: dict[int | str, dict[str, Any]] = {
        k: v for k, v in ERRORI_ACCOUNT.items() if k in (401, 403, 404, 409, 412, 422, 428, 503)
    }
    ERRORI_PIANIFICAZIONE[409] = {"model": conferma.ConfProblema, "description": "Conflitto"}

    def erroripian(*codici: int) -> dict[int | str, dict[str, Any]]:
        return {k: v for k, v in ERRORI_PIANIFICAZIONE.items() if k in codici}

    def erroriconf(*codici: int) -> dict[int | str, dict[str, Any]]:
        return {k: v for k, v in ERRORI_ACCOUNT.items() if k in codici}

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/planning/slot-searches",
        response_model=pianificazione.PianRicerca,
        tags=["pianificazione"],
        operation_id="pianificazione_ricerca_crea",
        responses=erroripian(401, 403, 404, 409, 422, 503),
    )
    async def pianificazione_ricerca_crea(
        dati: pianificazione.RicercaSlotIn, sede: sedi.SedeAttiva = guardia_sede
    ) -> pianificazione.PianRicerca:
        """Ricerca SINCRONA di slot per un'occorrenza (cinque visibili piu
        continuazione) o di una serie per una
        richiesta. Non cambia lo stato delle occorrenze e non occupa risorse: le proposte sono proiezioni."""
        return await pianificazione_o_503().cerca(
            sede, dati, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/planning/urgent-searches",
        response_model=pianificazione.PianRicerca,
        tags=["pianificazione"],
        operation_id="pianificazione_ricerca_urgente",
        responses=erroripian(401, 403, 404, 409, 422, 503),
    )
    async def pianificazione_ricerca_urgente(
        dati: pianificazione.RicercaUrgenteIn, sede: sedi.SedeAttiva = guardia_sede
    ) -> pianificazione.PianRicerca:
        """Ricerca SINCRONA per un'occorrenza di una richiesta urgente: prima le squadre sul territorio,
        anche con un ritardo ammesso delle visite successive, poi la sede. Tre proposte per volta; le altre
        con `GET slot-searches/{id}`. Nessuna visita si sposta senza conferma. Se la richiesta non e urgente:
        409 `richiesta_non_urgente`. Senza proposte si prova a liberare un giro ordinario non ancora partito:
        `reorganization_search_id` porta agli scenari, che spostano visite solo con una conferma."""
        esito = await pianificazione_o_503().cerca(
            sede, dati, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )
        if esito.proposals:
            return esito
        livello, trovati = await scenari_o_503().riorganizza(
            sede, dati.occurrence_id, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )
        return esito.model_copy(
            update={
                "levels": [*(x for x in esito.levels if x.level != livello.level), livello],
                "reorganization_search_id": trovati.id if trovati is not None else None,
            }
        )

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/planning/slot-searches/{search_id}",
        response_model=pianificazione.PianRicerca,
        tags=["pianificazione"],
        operation_id="pianificazione_ricerca_leggi",
        responses=erroripian(401, 403, 404, 409, 503),
    )
    async def pianificazione_ricerca_leggi(
        search_id: uuid.UUID,
        cursor: int = Query(default=0, ge=0, le=1000),
        limit: int = Query(default=5, ge=1, le=pianificazione.LIMITE_PAGINA),
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> pianificazione.PianRicerca:
        """Una ricerca gia fatta: esito e proposte da `cursor` (continuazione legata allo snapshot)."""
        return await pianificazione_o_503().leggi_ricerca(sede, search_id, cursor, limit)

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/planning/proposals",
        response_model=pianificazione.PianElencoProposte,
        tags=["pianificazione"],
        operation_id="pianificazione_proposte_elenco",
        responses=erroripian(401, 403, 404, 409, 503),
    )
    async def pianificazione_proposte_elenco(
        occurrence_id: uuid.UUID | None = None,
        request_id: uuid.UUID | None = None,
        cursor: uuid.UUID | None = None,
        limit: int = Query(default=50, ge=1, le=pianificazione.LIMITE_PAGINA),
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> pianificazione.PianElencoProposte:
        """Proposte della SEDE CORRENTE, dalla piu recente (stato derivato, nessun costo)."""
        return await pianificazione_o_503().elenco_proposte(
            sede, occorrenza=occurrence_id, richiesta=request_id, cursore=cursor, limite=limit
        )

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/planning/proposals/{proposal_id}",
        response_model=pianificazione.PianProposta,
        tags=["pianificazione"],
        operation_id="pianificazione_proposta_dettaglio",
        responses=erroripian(401, 403, 404, 409, 503),
    )
    async def pianificazione_proposta_dettaglio(
        proposal_id: uuid.UUID, response: Response, sede: sedi.SedeAttiva = guardia_sede
    ) -> pianificazione.PianProposta:
        """Dettaglio con ETag = digest (l'`If-Match` della conferma). Altra sede o azienda: 404 uniforme."""
        p = await pianificazione_o_503().proposta(sede, proposal_id)
        response.headers["ETag"] = f'"{p.digest}"'
        return p

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/planning/proposals/{proposal_id}/confirm",
        response_model=conferma.ConfEsito,
        tags=["pianificazione"],
        operation_id="pianificazione_proposta_conferma",
        responses=ERRORI_PIANIFICAZIONE,
    )
    async def pianificazione_proposta_conferma(
        proposal_id: uuid.UUID,
        dati: conferma.ConfRichiesta,
        response: Response,
        idempotency_key: str | None = Header(default=None),
        if_match: str | None = Header(default=None),
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> conferma.ConfEsito:
        """Conferma ATOMICA (tutto o niente sulla selezione). `Idempotency-Key` (UUID) e `If-Match` = digest
        sono obbligatori (428); verifica col paziente per OGNI occorrenza (422). Stessa chiave e corpo: stato
        corrente con `Idempotent-Replayed`; corpo diverso: 409 `chiave_riutilizzata`."""
        chiave = richieste.chiave_idempotenza(idempotency_key)
        digest = conferma.digest_da_if_match(if_match)
        esito, replica = await conferma_o_503().conferma(
            sede, proposal_id, digest, chiave, dati, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )
        if replica:
            response.headers["Idempotent-Replayed"] = "true"
        return esito

    # --- Scenari di riorganizzazione, ritardi e controlli (W-STA-004, W-STA-010, W-VEH-005, W-OPT-014,
    # W-HUB-034; PER-023, PER-024; DEC-136..140). Calcolare non cambia nessuna visita: solo la conferma. ---

    def scenari_o_503() -> scenari_servizio.ServizioScenari:
        if servizio_scenari is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_scenari

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/planning/scenario-searches",
        response_model=scenari_servizio.SceRicerca,
        tags=["pianificazione"],
        operation_id="scenari_ricerca_crea",
        responses=erroripian(401, 403, 404, 409, 422, 503),
    )
    async def scenari_ricerca_crea(
        dati: scenari_servizio.SceRicercaIn,
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> scenari_servizio.SceRicerca:
        """Fino a tre scenari diversi per i giri delle visite date, con visite ripristinate e irrisolte.
        Con `replaced_operator_id` e `substitute_operator_id` si prova solo quella sostituzione. Nessuna
        visita cambia. Se tutte vanno gia bene: 409 `nessuna_visita_da_sistemare`."""
        return await scenari_o_503().cerca(sede, dati, lambda conn: sedi.verifica_in(conn, sede, orologio()))

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/planning/scenario-searches",
        response_model=scenari_servizio.SceElenco,
        tags=["pianificazione"],
        operation_id="scenari_ricerche_elenco",
        responses=erroripian(401, 403, 404, 409, 503),
    )
    async def scenari_ricerche_elenco(
        visit_id: uuid.UUID | None = None,
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> scenari_servizio.SceElenco:
        """Le ultime ricerche di scenari della sede, anche quelle dei controlli programmati."""
        return await scenari_o_503().elenco(
            sede, visit_id, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/planning/scenario-searches/{search_id}",
        response_model=scenari_servizio.SceRicerca,
        tags=["pianificazione"],
        operation_id="scenari_ricerca_leggi",
        responses=erroripian(401, 403, 404, 409, 503),
    )
    async def scenari_ricerca_leggi(
        search_id: uuid.UUID,
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> scenari_servizio.SceRicerca:
        """Una ricerca gia fatta: gli scenari non piu validi risultano `superata`."""
        return await scenari_o_503().leggi(
            sede, search_id, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/planning/scenarios/{scenario_id}/confirm",
        response_model=scenari_servizio.SceEsito,
        tags=["pianificazione"],
        operation_id="scenari_conferma",
        responses=ERRORI_PIANIFICAZIONE,
    )
    async def scenari_conferma(
        scenario_id: uuid.UUID,
        dati: scenari_servizio.SceConferma,
        response: Response,
        idempotency_key: str | None = Header(default=None),
        if_match: str | None = Header(default=None),
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> scenari_servizio.SceEsito:
        """Applica TUTTO lo scenario o niente, dopo la rivalidazione sotto lock. `If-Match` = `digest`
        dello scenario. Verifica col paziente per ogni cambio con `patient_verification_required`."""
        chiave = richieste.chiave_idempotenza(idempotency_key)
        digest = conferma.digest_da_if_match(if_match)
        esito, replica = await scenari_o_503().conferma(
            sede, scenario_id, digest, chiave, dati, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )
        if replica:
            response.headers["Idempotent-Replayed"] = "true"
        return esito

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/visits/{visit_id}/delays",
        response_model=ritardi_giro.RitEsito,
        tags=["visite"],
        operation_id="visite_ritardo_registra",
        responses=erroripian(401, 403, 404, 409, 422, 503),
    )
    async def visite_ritardo_registra(
        visit_id: uuid.UUID,
        dati: ritardi_giro.NuovoRitardo,
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> ritardi_giro.RitEsito:
        """Segnala quando la visita comincia e finisce davvero: ricalcola gli orari previsti del giro
        e, solo oltre la tolleranza o con un turno a rischio, cerca gli scenari. L'orario concordato non
        cambia. Una segnalazione che non cambia nessun orario (`changed` falso) non rifa niente."""
        return await ritardi_giro.ServizioRitardi(scenari_o_503()).registra(
            sede, visit_id, dati, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/planning/checks",
        response_model=controlli.ConEsito,
        tags=["pianificazione"],
        operation_id="controlli_crea",
        responses=erroripian(401, 403, 404, 409, 422, 503),
    )
    async def controlli_crea(
        dati: controlli.ConRichiesta,
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> controlli.ConEsito:
        """Controlla adesso le visite di un giorno: aggiorna le segnalazioni e prepara gli scenari. Se
        dall'ultimo controllo non e cambiato niente risponde con quello (`repeated`)."""
        return await controlli.ServizioControlli(scenari_o_503()).controlla(
            sede, dati, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/planning/checks",
        response_model=controlli.ConElenco,
        tags=["pianificazione"],
        operation_id="controlli_elenco",
        responses=erroripian(401, 403, 404, 409, 503),
    )
    async def controlli_elenco(
        service_date: date | None = None,
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> controlli.ConElenco:
        """Gli ultimi controlli della sede, programmati e chiesti a mano."""
        return await controlli.ServizioControlli(scenari_o_503()).elenco(
            sede, service_date, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )

    # --- Modifica assistita di UNA visita e assegnazione manuale (W-HUB-009, W-HUB-003, W-REQ-009, W-HUB-030;
    # PER-023, PER-024; DEC-105). Nessuna rotta accetta piu visite insieme (W-HUB-005). ---

    def modifiche_o_503() -> modifiche.ServizioModifiche:
        return modifiche.ServizioModifiche(conferma_o_503())

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/planning/manual-previews",
        response_model=modifiche.ManAnteprima,
        tags=["pianificazione"],
        operation_id="pianificazione_anteprima_manuale",
        responses=erroripian(401, 403, 404, 409, 422, 503),
    )
    async def pianificazione_anteprima_manuale(
        dati: modifiche.ManAnteprimaIn, response: Response, sede: sedi.SedeAttiva = guardia_sede
    ) -> modifiche.ManAnteprima:
        """Anteprima di una modifica: effetti, violazioni, risorse compatibili e fino a tre alternative.
        Non applica nulla. `id` ed ETag (digest) solo se si puo confermare."""
        p = await modifiche_o_503().anteprima(
            sede, dati, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )
        if p.digest is not None:
            response.headers["ETag"] = f'"{p.digest}"'
        return p

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/planning/manual-previews/{preview_id}/confirm",
        response_model=modifiche.ManEsito,
        tags=["pianificazione"],
        operation_id="pianificazione_anteprima_manuale_conferma",
        responses=ERRORI_PIANIFICAZIONE,
    )
    async def pianificazione_anteprima_manuale_conferma(
        preview_id: uuid.UUID,
        dati: modifiche.ManConferma,
        response: Response,
        idempotency_key: str | None = Header(default=None),
        if_match: str | None = Header(default=None),
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> modifiche.ManEsito:
        """Conferma ATOMICA dopo la rivalidazione sotto lock: risorse vecchie liberate e nuove occupate
        insieme. Nessuna violazione si puo forzare (409 `proposta_non_valida`)."""
        chiave = richieste.chiave_idempotenza(idempotency_key)
        digest = conferma.digest_da_if_match(if_match)
        esito, replica = await modifiche_o_503().conferma(
            sede, preview_id, digest, chiave, dati, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )
        if replica:
            response.headers["Idempotent-Replayed"] = "true"
        return esito

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/planning/conflicts",
        response_model=conflitti_operativi.OpElencoConflitti,
        tags=["pianificazione"],
        operation_id="conflitti_elenco",
        responses=erroriconf(401, 403, 404, 409, 422, 503),
    )
    async def conflitti_elenco(
        state: conflitti_operativi.Stato | Literal["tutti"] = "aperto",
        cause: conflitti_operativi.Causa | None = None,
        visit_id: uuid.UUID | None = None,
        cursor: uuid.UUID | None = None,
        limit: int = Query(default=50, ge=1, le=conflitti_operativi.LIMITE_PAGINA),
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> conflitti_operativi.OpElencoConflitti:
        """Conflitti operativi della SEDE CORRENTE, dal piu recente (predefinito: solo quelli aperti)."""
        return await conflitti_o_503().elenco(
            sede,
            stato=None if state == "tutti" else state,
            causa=cause,
            visita=visit_id,
            cursore=cursor,
            limite=limit,
        )

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/planning/conflicts/{conflict_id}/search-remedies",
        response_model=conflitti_operativi.OpRimedi,
        tags=["pianificazione"],
        operation_id="conflitti_cerca_rimedi",
        responses=erroriconf(401, 403, 404, 409, 503),
    )
    async def conflitti_cerca_rimedi(
        conflict_id: uuid.UUID, sede: sedi.SedeAttiva = guardia_sede
    ) -> conflitti_operativi.OpRimedi:
        """Fino a tre rimedi verificati adesso, solo in anteprima: nessuna scrittura, la scelta resta a chi
        approva. Nessun rimedio: lista vuota con i motivi."""
        return await conflitti_o_503().rimedi(
            sede, conflict_id, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/planning/conflicts/{conflict_id}/verify",
        response_model=conflitti_operativi.OpConflitto,
        tags=["pianificazione"],
        operation_id="conflitti_verifica",
        responses=erroriconf(401, 403, 404, 409, 412, 428, 503),
    )
    async def conflitti_verifica(
        conflict_id: uuid.UUID,
        response: Response,
        if_match: str | None = Header(default=None),
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> conflitti_operativi.OpConflitto:
        """Verifica amministrativa (`If-Match` = versione). Visita ancora non fattibile o scadenza: 409
        `conflitto_non_risolto`. Non cambia la visita."""
        versione = account.versione_da_if_match(if_match)
        c = await conflitti_o_503().verifica(
            sede, conflict_id, versione, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )
        con_etag_numero(response, c.version)
        return c

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/sync-conflicts",
        response_model=sincronizzazione.SincConflitti,
        tags=["visite"],
        operation_id="sync_conflitti_elenco",
        responses=erroriconf(401, 403, 404, 409, 422, 503),
    )
    async def sync_conflitti_elenco(
        state: Literal["aperto", "controllato"] = "aperto", sede: sedi.SedeAttiva = guardia_sede
    ) -> sincronizzazione.SincConflitti:
        """Registrazioni arrivate dai telefoni che il server non ha applicato: la visita non e cambiata,
        l'ufficio le controlla (PER-028). Al piu 100, dalla piu recente."""
        return await sincronizzazione_o_503().elenco(sede, state)

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/sync-conflicts/{conflict_id}/review",
        response_model=sincronizzazione.SincConflitto,
        tags=["visite"],
        operation_id="sync_conflitto_controlla",
        responses=erroriconf(401, 403, 404, 409, 422, 503),
    )
    async def sync_conflitto_controlla(
        conflict_id: uuid.UUID,
        dati: sincronizzazione.SincControllo,
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> sincronizzazione.SincConflitto:
        """Segna controllata una registrazione, valida o non valida, una volta sola (PER-027). Non cambia la
        visita. Gia controllata: 409 `registrazione_gia_controllata`."""
        return await sincronizzazione_o_503().controlla(
            sede, conflict_id, dati, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )

    def mezzi_o_503() -> mezzi_in_giro.ServizioMezziInGiro:
        if servizio_mezzi is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_mezzi

    def correzioni_o_503() -> correzioni_domicilio.ServizioCorrezioni:
        if servizio_correzioni is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_correzioni

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/fleet-map",
        response_model=mezzi_in_giro.MapMappa,
        tags=["veicoli"],
        operation_id="mezzi_mappa",
        responses=erroriconf(401, 403, 404, 503),
    )
    async def mezzi_mappa(sede: sedi.SedeAttiva = guardia_sede) -> mezzi_in_giro.MapMappa:
        """I mezzi della sede fuori adesso, con l'ultimo dato SIMULATO (PER-032). Un dato vecchio e
        marcato, mai indovinato; la squadra e quella prevista, non dove si trovano le persone."""
        return await mezzi_o_503().mappa(sede)

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/address-proposals",
        response_model=correzioni_domicilio.CorProposte,
        tags=["pazienti"],
        operation_id="domicili_proposte",
        responses=erroriconf(401, 403, 404, 422, 503),
    )
    async def domicili_proposte(
        state: correzioni_domicilio.StatoProposta = "in_attesa", sede: sedi.SedeAttiva = guardia_sede
    ) -> correzioni_domicilio.CorProposte:
        """Correzioni dell'indirizzo proposte dagli operatori (PER-037, PER-021): al piu 100, prima le
        piu recenti."""
        return await correzioni_o_503().elenco(sede, state)

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/address-proposals/{proposal_id}/approve",
        response_model=correzioni_domicilio.CorProposta,
        tags=["pazienti"],
        operation_id="domicilio_proposta_approva",
        responses=erroriconf(401, 403, 404, 409, 412, 422, 428, 503),
    )
    async def domicilio_proposta_approva(
        proposal_id: uuid.UUID,
        dati: correzioni_domicilio.CorApprova,
        sede: sedi.SedeAttiva = guardia_sede,
        if_match: str | None = Header(default=None),
    ) -> correzioni_domicilio.CorProposta:
        """Corregge l'anagrafica del paziente (`If-Match` = la sua versione). Le visite gia concordate non
        cambiano: sono in `future_visits`. Senza un punto: 422 `coordinate_mancanti`. Gia decisa: 409
        `proposta_gia_decisa`."""
        versione = account.versione_da_if_match(if_match)
        return await correzioni_o_503().decidi(
            sede, proposal_id, versione, dati, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/address-proposals/{proposal_id}/reject",
        response_model=correzioni_domicilio.CorProposta,
        tags=["pazienti"],
        operation_id="domicilio_proposta_rifiuta",
        responses=erroriconf(401, 403, 404, 409, 422, 503),
    )
    async def domicilio_proposta_rifiuta(
        proposal_id: uuid.UUID, sede: sedi.SedeAttiva = guardia_sede
    ) -> correzioni_domicilio.CorProposta:
        """Lascia l'indirizzo com'e. Una volta sola: poi 409 `proposta_gia_decisa`."""
        return await correzioni_o_503().decidi(
            sede, proposal_id, None, None, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )

    def notifiche_o_503() -> notifiche.ServizioNotifiche:
        if servizio_notifiche is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_notifiche

    def profilo_o_503() -> profilo.ServizioProfilo:
        if servizio_profilo is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_profilo

    def messaggi_o_503() -> messaggi.ServizioMessaggi:
        if servizio_messaggi is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_messaggi

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/conversations",
        response_model=messaggi.MesElenco,
        tags=["messaggi"],
        operation_id="messaggi_elenco",
        responses=erroriconf(401, 403, 404, 409, 422, 503),
    )
    async def messaggi_elenco(
        operator: Annotated[uuid.UUID | None, Query(description="Solo quelle con questo operatore")] = None,
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> messaggi.MesElenco:
        """Le conversazioni della sede che chi chiede puo leggere: il canale di ogni operatore (PER-042) e
        le PROPRIE individuali (PER-043). Quelle individuali dei colleghi non compaiono, nemmeno nei conti."""
        return await messaggi_o_503().elenco(sede, operator)

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/conversations/messages",
        response_model=messaggi.MesInviato,
        tags=["messaggi"],
        operation_id="messaggi_invia",
        responses=erroriconf(401, 403, 404, 409, 422, 503),
    )
    async def messaggi_invia(
        dati: messaggi.MesInvia, sede: sedi.SedeAttiva = guardia_sede
    ) -> messaggi.MesInviato:
        """Scrive a un operatore, nel canale della sede o da solo. Lo stesso `client_message_id` non
        duplica. Account chiuso o operatore che non lavora piu qui: 409 `destinatario_non_attivo`. Un
        messaggio inviato non si modifica e non si cancella."""
        return await messaggi_o_503().invia(sede, dati, lambda conn: sedi.verifica_in(conn, sede, orologio()))

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/conversations/{conversation_id}/messages",
        response_model=messaggi.MesPagina,
        tags=["messaggi"],
        operation_id="messaggi_conversazione",
        responses=erroriconf(401, 403, 404, 409, 422, 503),
    )
    async def messaggi_conversazione(
        conversation_id: uuid.UUID, before: PrimaDi = None, sede: sedi.SedeAttiva = guardia_sede
    ) -> messaggi.MesPagina:
        """Gli ultimi 50 messaggi, o i 50 prima di `before`. Leggere non li segna come letti."""
        return await messaggi_o_503().leggi(sede, conversation_id, before)

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/conversations/{conversation_id}/read-cursor",
        status_code=status.HTTP_204_NO_CONTENT,
        tags=["messaggi"],
        operation_id="messaggi_letti",
        responses=erroriconf(401, 403, 404, 409, 422, 503),
    )
    async def messaggi_letti(
        conversation_id: uuid.UUID, dati: messaggi.MesLetto, sede: sedi.SedeAttiva = guardia_sede
    ) -> None:
        """Letti da chi chiede fino a `last_seen_sequence`; non torna indietro. Vale solo per lui."""
        await messaggi_o_503().letto(
            sede, conversation_id, dati, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )

    def file_o_503() -> allegati_messaggi.ServizioFile:
        if servizio_file is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_file

    async def file_ricevuto(request: Request, nome: str) -> allegati_messaggi.Preparato:
        """Corpo grezzo, letto solo fino al limite; controllo e pulizia in un thread. I rifiuti del
        contenuto si danno dopo il permesso."""
        tipo = request.headers.get("content-type", "").partition(";")[0].strip().lower()
        grezzo: bytes | None
        try:
            grezzo = await marchio.leggi_corpo_limitato(request, formati_file.MAX_BYTE)
        except marchio.LogoNonValido:
            grezzo = None
        except marchio.RichiestaInterrotta:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "richiesta_interrotta") from None
        return await run_in_threadpool(allegati_messaggi.prepara, nome, tipo, grezzo)

    CORPO_FILE: dict[str, Any] = {
        "requestBody": {
            "required": True,
            "content": {tipo: {"schema": BINARIO} for tipo in formati_file.ESTENSIONI},
        }
    }
    CONTENUTO_FILE: dict[int | str, dict[str, Any]] = {
        200: {"description": "Il file", "content": {"application/octet-stream": {"schema": BINARIO}}}
    }

    def risposta_file(x: allegati_messaggi.Contenuto) -> Response:
        return Response(x.dati, media_type=x.tipo, headers=x.intestazioni())

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/files",
        response_model=allegati_messaggi.FilCaricato,
        tags=["messaggi"],
        operation_id="messaggi_file_carica",
        responses={
            **erroriconf(401, 403, 404, 409, 422, 503),
            400: {"model": errori.Problema, "description": "Invio interrotto"},
        },
        openapi_extra=CORPO_FILE,
    )
    async def messaggi_file_carica(
        request: Request,
        background: BackgroundTasks,
        client_file_id: uuid.UUID,
        nome: NomeFile,
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> allegati_messaggi.FilCaricato:
        """Carica un file da allegare a un messaggio o a un annuncio (PER-051): JPEG, PNG, PDF, `.docx` o
        `.xlsx`, al piu 10 MB, corpo grezzo. Dalle foto si tolgono i dati nascosti. Lo stesso
        `client_file_id` non duplica. Rifiuti: 422 con campo `file`. Se non si manda entro un giorno si
        cancella."""
        file = await file_ricevuto(request, nome)
        x = await file_o_503().carica(
            sede, client_file_id, file, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )
        background.add_task(file_o_503().pulisci_in_sottofondo, sede.sessione)
        return x

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/files/{client_file_id}/check",
        response_model=allegati_messaggi.FilCaricato,
        tags=["messaggi"],
        operation_id="messaggi_file_controlla",
        responses=erroriconf(401, 403, 404, 409, 422, 503),
    )
    async def messaggi_file_controlla(
        client_file_id: uuid.UUID, sede: sedi.SedeAttiva = guardia_sede
    ) -> allegati_messaggi.FilCaricato:
        """A che punto e un proprio file; se l'antivirus non aveva risposto, ci riprova. 404: va mandato."""
        return await file_o_503().controlla(
            sede, client_file_id, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/files/{file_id}/content",
        response_class=Response,
        tags=["messaggi"],
        operation_id="messaggi_file_apri",
        responses={**CONTENUTO_FILE, **erroriconf(401, 403, 404, 409, 422, 503)},
    )
    async def messaggi_file_apri(
        file_id: uuid.UUID, background: BackgroundTasks, sede: sedi.SedeAttiva = guardia_sede
    ) -> Response:
        """Il contenuto, a chi puo leggere il messaggio o l'annuncio che lo contiene, ogni volta."""
        x = await file_o_503().apri(sede, file_id)
        background.add_task(file_o_503().pulisci_in_sottofondo, sede.sessione)
        return risposta_file(x)

    def annunci_o_503() -> annunci.ServizioAnnunci:
        if servizio_annunci is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_annunci

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/announcements",
        response_model=annunci.AnnElenco,
        tags=["annunci"],
        operation_id="annunci_elenco",
        responses=erroriconf(401, 403, 404, 409, 422, 503),
    )
    async def annunci_elenco(
        state: annunci.Stato = "attivi", before: AnnunciPrima = None, sede: sedi.SedeAttiva = guardia_sede
    ) -> annunci.AnnElenco:
        """Gli annunci della sede (PER-048): tutti quelli attivi, o quelli archiviati a pagine di 20."""
        return await annunci_o_503().elenco(sede, state, before)

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/announcements",
        response_model=annunci.AnnVoce,
        tags=["annunci"],
        operation_id="annunci_pubblica",
        responses=erroriconf(401, 403, 404, 409, 422, 503),
    )
    async def annunci_pubblica(
        dati: annunci.AnnPubblica, sede: sedi.SedeAttiva = guardia_sede
    ) -> annunci.AnnVoce:
        """Pubblica un annuncio per gli operatori che lavorano nella sede (PER-047). Lo stesso
        `client_announcement_id` non duplica. Un annuncio pubblicato non si modifica: si archivia. Con 50
        annunci attivi: 409 `troppi_annunci_attivi`."""
        return await annunci_o_503().pubblica(
            sede, dati, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/announcements/{announcement_id}/archive",
        response_model=annunci.AnnVoce,
        tags=["annunci"],
        operation_id="annunci_archivia",
        responses=erroriconf(401, 403, 404, 409, 422, 503),
    )
    async def annunci_archivia(
        announcement_id: uuid.UUID, dati: annunci.AnnArchivia, sede: sedi.SedeAttiva = guardia_sede
    ) -> annunci.AnnVoce:
        """Toglie l'annuncio da quelli attivi (PER-047). Non lo cancella e non si torna indietro. Gia
        archiviato, o scaduto: 409 `annuncio_gia_archiviato`."""
        return await annunci_o_503().archivia(
            sede, announcement_id, dati, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/announcements/{announcement_id}/views",
        response_model=annunci.AnnAperture,
        tags=["annunci"],
        operation_id="annunci_aperture",
        responses=erroriconf(401, 403, 404, 409, 422, 503),
    )
    async def annunci_aperture(
        announcement_id: uuid.UUID, sede: sedi.SedeAttiva = guardia_sede
    ) -> annunci.AnnAperture:
        """Quali operatori hanno aperto l'annuncio e quando (PER-049). Aperto non vuol dire capito."""
        return await annunci_o_503().aperture(sede, announcement_id)

    def urgenze_o_503() -> urgenze_chat.ServizioUrgenze:
        if servizio_urgenze is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_urgenze

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/chat/dashboard",
        response_model=urgenze_chat.UrgQuadro,
        tags=["messaggi"],
        operation_id="messaggi_quadro",
        responses=erroriconf(401, 403, 404, 409, 422, 503),
    )
    async def messaggi_quadro(sede: sedi.SedeAttiva = guardia_sede) -> urgenze_chat.UrgQuadro:
        """Quante urgenze aspettano, quante sono in carico, che cosa c'e da leggere e le conversazioni con
        novita (PER-046). Solo cio che chi chiede puo leggere."""
        return await urgenze_o_503().quadro(sede)

    def ricerca_o_503() -> ricerca_comunicazioni.ServizioRicerca:
        if servizio_ricerca is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_ricerca

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/chat/search",
        response_model=ricerca_comunicazioni.CerPagina,
        tags=["messaggi"],
        operation_id="messaggi_cerca",
        responses=erroriconf(401, 403, 404, 409, 422, 503),
    )
    async def messaggi_cerca(
        q: ParoleCercate = "",
        kind: DoveCercare = None,
        operator: uuid.UUID | None = None,
        da: GiornoDa = None,
        a: GiornoA = None,
        attachment: ricerca_comunicazioni.Allegato | None = None,
        urgent: ricerca_comunicazioni.Urgente | None = None,
        cursor: CursoreRicerca = None,
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> ricerca_comunicazioni.CerPagina:
        """L'archivio di messaggi e annunci della sede e la ricerca nel testo, nei nomi e nel contenuto degli
        allegati, scansioni comprese (PER-046). Solo cio che chi chiede puo leggere; il contenuto dei file
        con PER-051. A pagine di 25, dal piu recente."""
        filtri = ricerca_comunicazioni.CerFiltri(q, kind, operator, da, a, attachment, urgent, cursor)
        return await ricerca_o_503().cerca(sede, filtri)

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/chat/urgent-cases",
        response_model=urgenze_chat.UrgElenco,
        tags=["messaggi"],
        operation_id="messaggi_urgenze",
        responses=erroriconf(401, 403, 404, 409, 422, 503),
    )
    async def messaggi_urgenze(
        state: Annotated[Literal["aperte", "risolte"], Query()] = "aperte",
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> urgenze_chat.UrgElenco:
        """I messaggi urgenti della sede con responsabile e storia (PER-042) e chi e disponibile adesso."""
        return await urgenze_o_503().elenco(sede, state)

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/chat/urgent-cases/{case_id}/claim",
        response_model=urgenze_chat.UrgVoce,
        tags=["messaggi"],
        operation_id="messaggi_urgenza_prendi",
        responses=erroriconf(401, 403, 404, 409, 422, 503),
    )
    async def messaggi_urgenza_prendi(
        case_id: uuid.UUID, dati: urgenze_chat.UrgPrendi, sede: sedi.SedeAttiva = guardia_sede
    ) -> urgenze_chat.UrgVoce:
        """Prende in carico un'urgenza in attesa: se due persone provano insieme ci riesce una sola, all'altra
        409 `urgenza_gia_presa`. Chi si e detto non disponibile: 409 `non_disponibile`."""
        return await urgenze_o_503().prendi(
            sede, case_id, dati, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/chat/urgent-cases/{case_id}/reassign",
        response_model=urgenze_chat.UrgVoce,
        tags=["messaggi"],
        operation_id="messaggi_urgenza_passa",
        responses=erroriconf(401, 403, 404, 409, 422, 503),
    )
    async def messaggi_urgenza_passa(
        case_id: uuid.UUID, dati: urgenze_chat.UrgPassa, sede: sedi.SedeAttiva = guardia_sede
    ) -> urgenze_chat.UrgVoce:
        """La passa a una persona dell'ufficio disponibile adesso, anche a se. Se non lo e, 409."""
        return await urgenze_o_503().passa(
            sede, case_id, dati, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/chat/urgent-cases/{case_id}/resolve",
        response_model=urgenze_chat.UrgVoce,
        tags=["messaggi"],
        operation_id="messaggi_urgenza_risolvi",
        responses=erroriconf(401, 403, 404, 409, 422, 503),
    )
    async def messaggi_urgenza_risolvi(
        case_id: uuid.UUID, dati: urgenze_chat.UrgRisolvi, sede: sedi.SedeAttiva = guardia_sede
    ) -> urgenze_chat.UrgVoce:
        """La chiude chi l'ha in carico, dicendo com'e finita: lo legge anche l'operatore."""
        return await urgenze_o_503().risolvi(
            sede, case_id, dati, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )

    @app.put(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/admin-presence/self",
        response_model=urgenze_chat.UrgIo,
        tags=["messaggi"],
        operation_id="messaggi_presenza",
        responses=erroriconf(401, 403, 404, 409, 422, 503),
    )
    async def messaggi_presenza(
        dati: urgenze_chat.UrgPresenza, sede: sedi.SedeAttiva = guardia_sede
    ) -> urgenze_chat.UrgIo:
        """L'hub e aperto, da quanto non si usa, e se la persona si dice non disponibile per le urgenze:
        allora le sue passano a un collega. Non cambia la sessione di accesso."""
        return await urgenze_o_503().presenza(
            sede, dati, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )

    @app.get(
        "/api/v1/tenants/{tenant_id}/notifications",
        response_model=notifiche.NotCentro,
        tags=["avvisi"],
        operation_id="avvisi_centro",
        responses=erroriconf(401, 403, 404, 422, 503),
    )
    async def avvisi_centro(
        state: notifiche.Stato = "aperto",
        origin: Annotated[uuid.UUID | None, Query(description="Solo gli avvisi nati in questa sede")] = None,
        severity: notifiche.Gravita | None = None,
        category: notifiche.Categoria | None = None,
        visit: uuid.UUID | None = None,
        unread: bool = False,
        sessione: realtime.Sessione = identita_tenant,
    ) -> notifiche.NotCentro:
        """Gli avvisi di TUTTE le sedi autorizzate (PER-041), i piu gravi prima. Non da diritti in piu:
        per aprire cio che riguarda un'altra sede si passa prima a quella sede."""
        return await notifiche_o_503().centro(
            sessione,
            stato=state,
            sede=origin,
            gravita_=severity,
            categoria=category,
            visita=visit,
            solo_da_leggere=unread,
        )

    @app.post(
        "/api/v1/tenants/{tenant_id}/notifications/{notification_id}/read",
        status_code=status.HTTP_204_NO_CONTENT,
        tags=["avvisi"],
        operation_id="avviso_letto",
        responses=erroriconf(401, 403, 404, 422, 503),
    )
    async def avviso_letto(
        notification_id: uuid.UUID, dati: notifiche.NotLetto, sessione: realtime.Sessione = identita_tenant
    ) -> None:
        """Letto da chi chiede, fino a `last_at`. Non risolve niente: il problema resta aperto per tutti."""
        await notifiche_o_503().letto(sessione, notification_id, dati)

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/notifications/{notification_id}/resolve",
        response_model=notifiche.NotAvviso,
        tags=["avvisi"],
        operation_id="avviso_risolvi",
        responses=erroriconf(401, 403, 404, 409, 422, 503),
    )
    async def avviso_risolvi(
        notification_id: uuid.UUID, sede: sedi.SedeAttiva = guardia_sede
    ) -> notifiche.NotAvviso:
        """Chiude una segnalazione di cui l'ufficio si e occupato. Un conflitto, una registrazione o un
        passaggio si chiudono da soli quando sono sistemati: 409 `avviso_si_chiude_da_solo`."""
        return await notifiche_o_503().risolvi(
            sede, notification_id, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/visits",
        response_model=visite.VisElenco,
        tags=["visite"],
        operation_id="visite_elenco",
        responses=erroripian(401, 403, 404, 409, 422, 503),
    )
    async def visite_elenco(
        da: Annotated[date, Query(alias="from")],
        a: Annotated[date, Query(alias="to")],
        cursor: uuid.UUID | None = None,
        limit: int = Query(default=100, ge=1, le=visite.LIMITE_PAGINA),
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> visite.VisElenco:
        """Visite confermate della SEDE CORRENTE con inizio concordato nei giorni locali `[from, to]`."""
        return await visite_o_503().elenco(sede, da=da, a=a, cursore=cursor, limite=limit)

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/visits/{visit_id}",
        response_model=visite.VisDettaglio,
        tags=["visite"],
        operation_id="visite_dettaglio",
        responses=erroripian(401, 403, 404, 409, 503),
    )
    async def visite_dettaglio(
        visit_id: uuid.UUID, response: Response, sede: sedi.SedeAttiva = guardia_sede
    ) -> visite.VisDettaglio:
        """Dettaglio (accordo, verifica, blocco, assegnazioni, revisioni); ETag = versione."""
        d = await visite_o_503().dettaglio(sede, visit_id)
        con_etag_numero(response, d.version)
        return d

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/visits/{visit_id}/notes",
        response_model=note_visita.NotNote,
        tags=["visite"],
        operation_id="visite_note",
        responses=erroripian(401, 403, 404, 409, 503),
    )
    async def visite_note(visit_id: uuid.UUID, sede: sedi.SedeAttiva = guardia_sede) -> note_visita.NotNote:
        """Nota interna (solo con PER-026) e istruzioni per l'operatore, con chi le ha scritte e quando."""
        return await note_visita.ServizioNote(visite_o_503()).leggi(sede, visit_id)

    @app.patch(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/visits/{visit_id}/notes",
        response_model=note_visita.NotNote,
        tags=["visite"],
        operation_id="visite_nota_modifica",
        responses=erroripian(401, 403, 404, 409, 422, 503),
    )
    async def visite_nota_modifica(
        visit_id: uuid.UUID, dati: note_visita.NotModifica, sede: sedi.SedeAttiva = guardia_sede
    ) -> note_visita.NotNote:
        """Salva una revisione nuova di una delle due note (PER-026), anche a visita cominciata. Se un altro
        ha salvato dopo `observed_revision`: 409 `nota_cambiata`."""
        return await note_visita.ServizioNote(visite_o_503()).modifica(
            conferma_o_503(), sede, visit_id, dati, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/visits/{visit_id}/recovery",
        response_model=recupero_visita.RecEsito,
        tags=["visite"],
        operation_id="visite_recupero",
        responses=erroripian(401, 403, 404, 409, 503),
    )
    async def visite_recupero(
        visit_id: uuid.UUID, sede: sedi.SedeAttiva = guardia_sede
    ) -> recupero_visita.RecEsito:
        """Chiede il recupero in giornata di una visita non eseguita: nasce un'occorrenza in attesa, da adesso
        a fine giornata. Non prenota niente: si cerca e si conferma come sempre.
        Ripetuta: lo stesso recupero."""
        return await recupero_visita.recupera(
            conferma_o_503(), sede, visit_id, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/visits/{visit_id}/actual-time-corrections/preview",
        response_model=rettifiche.RetAnteprima,
        tags=["visite"],
        operation_id="visite_orari_anteprima",
        responses=erroripian(401, 403, 404, 409, 422, 503),
    )
    async def visite_orari_anteprima(
        visit_id: uuid.UUID, dati: rettifiche.RetOrari, sede: sedi.SedeAttiva = guardia_sede
    ) -> rettifiche.RetAnteprima:
        """Che cosa cambierebbe correggendo gli orari veri di una visita completata: durata, ritardo e
        altre visite della squadra che si sovrappongono (PER-027). Non scrive niente."""
        return await rettifiche_o_503().anteprima(
            sede, visit_id, dati, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/visits/{visit_id}/actual-time-corrections",
        response_model=rettifiche.RetEsito,
        tags=["visite"],
        operation_id="visite_orari_rettifica",
        responses=erroripian(401, 403, 404, 409, 422, 503),
    )
    async def visite_orari_rettifica(
        visit_id: uuid.UUID, dati: rettifiche.RetRettifica, sede: sedi.SedeAttiva = guardia_sede
    ) -> rettifiche.RetEsito:
        """Corregge gli orari veri di una visita completata, con un motivo (PER-027). Quelli di prima
        restano nello storico. Se intanto sono cambiati: 409 `esecuzione_cambiata`."""
        return await rettifiche_o_503().rettifica(
            sede, visit_id, dati, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/visits/{visit_id}/reopen",
        response_model=rettifiche.RetEsito,
        tags=["visite"],
        operation_id="visite_riapri",
        responses=erroripian(401, 403, 404, 409, 422, 503),
    )
    async def visite_riapri(
        visit_id: uuid.UUID, dati: rettifiche.RiaRiapertura, sede: sedi.SedeAttiva = guardia_sede
    ) -> rettifiche.RetEsito:
        """Riporta in corso una visita completata per errore (PER-027): arrivo e inizio restano, la fine di
        prima resta solo nello storico. La squadra non deve essere gia passata a un'altra visita."""
        return await rettifiche_o_503().riapri(
            sede, visit_id, dati, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/planning/assignment-notices/{notice_id}",
        response_model=consegne.ConPassaggio,
        tags=["pianificazione"],
        operation_id="passaggio_dettaglio",
        responses=erroripian(401, 403, 404, 409, 503),
    )
    async def passaggio_dettaglio(
        notice_id: uuid.UUID, sede: sedi.SedeAttiva = guardia_sede
    ) -> consegne.ConPassaggio:
        """Una visita passata ad altri o annullata: chi l'aveva, chi l'ha, e se chi l'aveva e stato
        avvisato (PER-028)."""
        return await consegne.ServizioConsegne(visite_o_503()).leggi(sede, notice_id)

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/planning/assignment-notices/{notice_id}/verify-communication",
        response_model=consegne.ConPassaggio,
        tags=["pianificazione"],
        operation_id="passaggio_verifica",
        responses=erroripian(401, 403, 404, 409, 422, 503),
    )
    async def passaggio_verifica(
        notice_id: uuid.UUID, dati: consegne.ConVerifica, sede: sedi.SedeAttiva = guardia_sede
    ) -> consegne.ConPassaggio:
        """Dichiara di avere avvisato chi aveva la visita prima (PER-024), poi la rivaluta: solo se e ancora
        fattibile la squadra nuova puo cominciarla. Con una sua registrazione da controllare: 409
        `registrazione_da_controllare`."""
        return await consegne.ServizioConsegne(visite_o_503()).verifica(
            conferma_o_503(), sede, notice_id, dati, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/visits/{visit_id}/history",
        response_model=storico.PaginaStorico,
        tags=["visite"],
        operation_id="visite_storia",
        responses=erroripian(401, 403, 404, 409, 422, 503),
    )
    async def visite_storia(
        visit_id: uuid.UUID,
        cursor: Annotated[str | None, Query(pattern=storico.CURSORE)] = None,
        limit: int = Query(default=50, ge=1, le=storico.LIMITE_PAGINA),
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> storico.PaginaStorico:
        """Storia della visita (conferma, modifiche con prima e dopo, annullamento, rettifiche), dal piu
        recente. Sola lettura: nessuna rotta la modifica (W-HUB-012)."""
        return await storico_o_503().di_visita(sede, visit_id, cursor, limit)

    # --- Pagina iniziale, ricerca e dati personali dell'hub (W-HUB-001, 010, 011, 014, 015, 018; PER-028,
    # PER-039, PER-040; DEC-112..115). Bozze, viste e disposizione sono dell'autore nella sede: nessuna rotta
    # le mostra, le condivide o le passa a un altro account. ---

    def cruscotto_o_503() -> cruscotto.ServizioCruscotto:
        if servizio_cruscotto is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_cruscotto

    def personale_o_503() -> hub_personale.ServizioHubPersonale:
        if servizio_personale is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_personale

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/dashboard",
        response_model=cruscotto.CruQuadro,
        tags=["hub"],
        operation_id="hub_quadro",
        responses=erroriconf(401, 403, 404, 409, 503),
    )
    async def hub_quadro(sede: sedi.SedeAttiva = guardia_sede) -> cruscotto.CruQuadro:
        """Quadro operativo di oggi nella sede corrente, uguale per ogni Amministrativo. Gli avvisi aperti ci
        sono sempre, qualunque sia la disposizione salvata. Nessuna statistica e nessuna misura di persone."""
        return await cruscotto_o_503().quadro(sede)

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/search",
        response_model=cruscotto.RicEsito,
        tags=["hub"],
        operation_id="hub_ricerca",
        responses=erroriconf(401, 403, 404, 409, 422, 503),
    )
    async def hub_ricerca(
        q: Annotated[str, Query(min_length=2, max_length=80)],
        limit: int = Query(default=cruscotto.RISULTATI, ge=1, le=cruscotto.RISULTATI_MASSIMI),
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> cruscotto.RicEsito:
        """Ricerca testuale semplice nella sede corrente: pazienti, visite, operatori e veicoli, ciascuno solo
        se l'account puo consultarlo (`null` altrimenti). Nessun suggerimento automatico."""
        return await cruscotto_o_503().cerca(sede, q, limit)

    # --- Esportazioni operative (W-HUB-013; PER-039; DEC-209..211): nessuna copia sul server ---

    def esportazioni_o_503() -> esportazioni.ServizioEsportazioni:
        if servizio_esportazioni is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_esportazioni

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/exports",
        response_model=esportazioni.EspElenchi,
        tags=["esportazioni"],
        operation_id="esportazioni_elenchi",
        responses=erroriconf(401, 403, 404, 409, 503),
    )
    async def esportazioni_elenchi(sede: sedi.SedeAttiva = guardia_sede) -> esportazioni.EspElenchi:
        """Che cosa si puo esportare da questa sede, con quali colonne e filtri."""
        return await esportazioni_o_503().elenchi(sede, lambda conn: sedi.verifica_in(conn, sede, orologio()))

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/exports",
        response_class=Response,
        tags=["esportazioni"],
        operation_id="esportazioni_file",
        responses={
            **erroriconf(401, 403, 404, 409, 422, 503),
            200: {
                "description": "Il file nel formato chiesto",
                "content": {t: {"schema": BINARIO} for t in documento.TIPI.values()},
            },
        },
    )
    async def esportazioni_file(
        dati: esportazioni.EspRichiesta, sede: sedi.SedeAttiva = guardia_sede
    ) -> Response:
        """Prepara e consegna subito un elenco della sede attiva: PDF, Excel o CSV. Sul server non resta
        copia; il registro di sicurezza dice chi, che elenco e in che formato. Nessun invio."""
        contenuto, tipo, nome = await esportazioni_o_503().file(
            sede, dati, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )
        return Response(
            contenuto,
            media_type=tipo,
            headers={
                "Content-Disposition": f'attachment; filename="{nome}"',
                "X-Content-Type-Options": "nosniff",
                "Cache-Control": "no-store",
            },
        )

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/export-templates",
        response_model=esportazioni.EspModelli,
        tags=["esportazioni"],
        operation_id="esportazioni_modelli",
        responses=erroriconf(401, 403, 404, 409, 503),
    )
    async def esportazioni_modelli(sede: sedi.SedeAttiva = guardia_sede) -> esportazioni.EspModelli:
        """I propri modelli di esportazione, uguali in ogni propria sede, in ordine di nome."""
        return await esportazioni_o_503().modelli(sede, lambda conn: sedi.verifica_in(conn, sede, orologio()))

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/export-templates",
        response_model=esportazioni.EspModello,
        status_code=status.HTTP_201_CREATED,
        tags=["esportazioni"],
        operation_id="esportazioni_modello_crea",
        responses=erroriconf(401, 403, 404, 409, 422, 503),
    )
    async def esportazioni_modello_crea(
        dati: esportazioni.EspModelloScelte, sede: sedi.SedeAttiva = guardia_sede
    ) -> esportazioni.EspModello:
        """Salva un modello personale: solo le scelte. Non prepara nessun file."""
        return await esportazioni_o_503().crea_modello(
            sede, dati, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )

    @app.patch(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/export-templates/{template_id}",
        response_model=esportazioni.EspModello,
        tags=["esportazioni"],
        operation_id="esportazioni_modello_cambia",
        responses=erroriconf(401, 403, 404, 409, 412, 422, 428, 503),
    )
    async def esportazioni_modello_cambia(
        template_id: uuid.UUID,
        dati: esportazioni.EspModelloScelte,
        if_match: str | None = Header(default=None),
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> esportazioni.EspModello:
        """Sostituisce un proprio modello (`If-Match` = versione)."""
        versione = account.versione_da_if_match(if_match)
        return await esportazioni_o_503().cambia_modello(
            sede, template_id, versione, dati, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )

    @app.delete(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/export-templates/{template_id}",
        status_code=status.HTTP_204_NO_CONTENT,
        tags=["esportazioni"],
        operation_id="esportazioni_modello_elimina",
        responses=erroriconf(401, 403, 404, 409, 412, 428, 503),
    )
    async def esportazioni_modello_elimina(
        template_id: uuid.UUID,
        if_match: str | None = Header(default=None),
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> None:
        """Elimina un proprio modello (`If-Match` = versione)."""
        versione = account.versione_da_if_match(if_match)
        await esportazioni_o_503().togli_modello(
            sede, template_id, versione, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/dashboard-preference",
        response_model=hub_personale.CruDisposizioneUscita,
        tags=["hub"],
        operation_id="hub_disposizione",
        responses=erroriconf(401, 403, 404, 409, 503),
    )
    async def hub_disposizione(
        response: Response, sede: sedi.SedeAttiva = guardia_sede
    ) -> hub_personale.CruDisposizioneUscita:
        """Disposizione dei riquadri dell'autore in questa sede; ETag = versione (0 = mai salvata)."""
        d = await personale_o_503().disposizione(sede)
        con_etag_numero(response, d.version)
        return d

    @app.put(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/dashboard-preference",
        response_model=hub_personale.CruDisposizioneUscita,
        tags=["hub"],
        operation_id="hub_disposizione_salva",
        responses=erroriconf(401, 403, 404, 409, 412, 422, 428, 503),
    )
    async def hub_disposizione_salva(
        dati: hub_personale.CruDisposizione,
        response: Response,
        if_match: str | None = Header(default=None),
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> hub_personale.CruDisposizioneUscita:
        """Salva ordine, visibilita e larghezza dei riquadri (`If-Match` = versione, 0 la prima volta)."""
        versione = account.versione_da_if_match(if_match)
        d = await personale_o_503().salva_disposizione(
            sede, versione, dati, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )
        con_etag_numero(response, d.version)
        return d

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/drafts",
        response_model=hub_personale.BozElenco,
        tags=["hub"],
        operation_id="hub_bozze_elenco",
        responses=erroriconf(401, 403, 404, 409, 422, 503),
    )
    async def hub_bozze_elenco(
        visit_id: uuid.UUID | None = None, sede: sedi.SedeAttiva = guardia_sede
    ) -> hub_personale.BozElenco:
        """Le bozze dell'autore in questa sede, dalla piu recente. `stale` = la visita e cambiata dopo."""
        return await personale_o_503().bozze(sede, visit_id)

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/drafts",
        response_model=hub_personale.BozDettaglio,
        status_code=status.HTTP_201_CREATED,
        tags=["hub"],
        operation_id="hub_bozze_crea",
        responses=erroriconf(401, 403, 404, 409, 422, 503),
    )
    async def hub_bozze_crea(
        dati: hub_personale.BozCrea, response: Response, sede: sedi.SedeAttiva = guardia_sede
    ) -> hub_personale.BozDettaglio:
        """Salva una bozza personale. Non riserva risorse e non cambia nulla nella pianificazione."""
        b = await personale_o_503().crea_bozza(
            sede, dati, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )
        con_etag_numero(response, b.version)
        return b

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/drafts/{draft_id}",
        response_model=hub_personale.BozDettaglio,
        tags=["hub"],
        operation_id="hub_bozze_dettaglio",
        responses=erroriconf(401, 403, 404, 409, 503),
    )
    async def hub_bozze_dettaglio(
        draft_id: uuid.UUID, response: Response, sede: sedi.SedeAttiva = guardia_sede
    ) -> hub_personale.BozDettaglio:
        """Una bozza dell'autore, per riprenderla. Di un altro account: 404."""
        b = await personale_o_503().bozza(sede, draft_id)
        con_etag_numero(response, b.version)
        return b

    @app.patch(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/drafts/{draft_id}",
        response_model=hub_personale.BozDettaglio,
        tags=["hub"],
        operation_id="hub_bozze_salva",
        responses=erroriconf(401, 403, 404, 409, 412, 422, 428, 503),
    )
    async def hub_bozze_salva(
        draft_id: uuid.UUID,
        dati: hub_personale.BozSalva,
        response: Response,
        if_match: str | None = Header(default=None),
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> hub_personale.BozDettaglio:
        """Aggiorna la bozza (`If-Match` = versione della bozza)."""
        versione = account.versione_da_if_match(if_match)
        b = await personale_o_503().salva_bozza(
            sede, draft_id, versione, dati, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )
        con_etag_numero(response, b.version)
        return b

    @app.delete(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/drafts/{draft_id}",
        status_code=status.HTTP_204_NO_CONTENT,
        tags=["hub"],
        operation_id="hub_bozze_elimina",
        responses=erroriconf(401, 403, 404, 409, 503),
    )
    async def hub_bozze_elimina(draft_id: uuid.UUID, sede: sedi.SedeAttiva = guardia_sede) -> None:
        """Scarta una bozza dell'autore."""
        await personale_o_503().elimina_bozza(
            sede, draft_id, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/saved-views",
        response_model=hub_personale.VisteElenco,
        tags=["hub"],
        operation_id="hub_viste_elenco",
        responses=erroriconf(401, 403, 404, 409, 422, 503),
    )
    async def hub_viste_elenco(
        section: Literal["visite"] = "visite", sede: sedi.SedeAttiva = guardia_sede
    ) -> hub_personale.VisteElenco:
        """Le viste salvate dell'autore in questa sede."""
        return await personale_o_503().viste(sede, section)

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/saved-views",
        response_model=hub_personale.VistaSalvata,
        status_code=status.HTTP_201_CREATED,
        tags=["hub"],
        operation_id="hub_viste_crea",
        responses=erroriconf(401, 403, 404, 409, 422, 503),
    )
    async def hub_viste_crea(
        dati: hub_personale.VistaCrea, response: Response, sede: sedi.SedeAttiva = guardia_sede
    ) -> hub_personale.VistaSalvata:
        """Salva (o duplica) una vista: filtri con date relative o fisse, colonne e ordine."""
        v = await personale_o_503().crea_vista(
            sede, dati, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )
        con_etag_numero(response, v.version)
        return v

    @app.patch(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/saved-views/{view_id}",
        response_model=hub_personale.VistaSalvata,
        tags=["hub"],
        operation_id="hub_viste_modifica",
        responses=erroriconf(401, 403, 404, 409, 412, 422, 428, 503),
    )
    async def hub_viste_modifica(
        view_id: uuid.UUID,
        dati: hub_personale.VistaModifica,
        response: Response,
        if_match: str | None = Header(default=None),
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> hub_personale.VistaSalvata:
        """Rinomina o cambia una vista (`If-Match` = versione); una sola predefinita per autore e sede."""
        versione = account.versione_da_if_match(if_match)
        v = await personale_o_503().modifica_vista(
            sede, view_id, versione, dati, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )
        con_etag_numero(response, v.version)
        return v

    @app.delete(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/saved-views/{view_id}",
        status_code=status.HTTP_204_NO_CONTENT,
        tags=["hub"],
        operation_id="hub_viste_elimina",
        responses=erroriconf(401, 403, 404, 409, 503),
    )
    async def hub_viste_elimina(view_id: uuid.UUID, sede: sedi.SedeAttiva = guardia_sede) -> None:
        """Elimina una vista dell'autore."""
        await personale_o_503().elimina_vista(
            sede, view_id, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/edit-presence",
        response_model=hub_personale.PreEsito,
        tags=["hub"],
        operation_id="hub_presenza",
        responses=erroriconf(401, 403, 404, 409, 422, 503),
    )
    async def hub_presenza(
        dati: hub_personale.PreRichiesta, sede: sedi.SedeAttiva = guardia_sede
    ) -> hub_personale.PreEsito:
        """Dice agli altri che si sta modificando una visita o una richiesta e restituisce chi altro lo sta
        facendo. Solo informativo: non blocca nessuno e scade da solo (W-HUB-011)."""
        return await personale_o_503().presenza(
            sede, dati, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )

    # --- Annullamento, ricorrenze e trasferimento delle richieste (W-HUB-008, W-HUB-007, W-HUB-024,
    # W-HUB-032; PER-025, PER-022, PER-038; DEC-106..108). Nessuna rotta cerca slot o crea proposte. ---

    ERRORI_VARIAZIONI: dict[int | str, dict[str, Any]] = {
        k: v for k, v in ERRORI_ACCOUNT.items() if k in (401, 403, 404, 409, 412, 422, 428, 503)
    }

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/visits/{visit_id}/cancel",
        response_model=annullamenti.AnnEsito,
        tags=["visite"],
        operation_id="visite_annulla",
        responses=ERRORI_VARIAZIONI,
    )
    async def visite_annulla(
        visit_id: uuid.UUID,
        dati: annullamenti.AnnRichiesta,
        if_match: str | None = Header(default=None),
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> annullamenti.AnnEsito:
        """Annulla UNA visita confermata non ancora cominciata, col motivo (`If-Match` = versione della
        visita). Definitivo: libera le risorse e chiude i conflitti; non propone ne sposta altro."""
        versione = account.versione_da_if_match(if_match)
        return await annullamenti.ServizioAnnullamenti(conferma_o_503()).visita(
            sede, visit_id, versione, dati.reason_code, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/requests/{request_id}/occurrences/{occurrence_id}/cancel",
        response_model=annullamenti.AnnEsito,
        tags=["richieste"],
        operation_id="richieste_occorrenza_annulla",
        responses=ERRORI_VARIAZIONI,
    )
    async def richieste_occorrenza_annulla(
        request_id: uuid.UUID,
        occurrence_id: uuid.UUID,
        dati: annullamenti.AnnRichiesta,
        if_match: str | None = Header(default=None),
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> annullamenti.AnnEsito:
        """Annulla UNA occorrenza non ancora confermata, col motivo (`If-Match` = versione
        dell'occorrenza). Le altre occorrenze e la regola non cambiano. Confermata: 409, si annulla la
        visita."""
        versione = account.versione_da_if_match(if_match)
        return await annullamenti.ServizioAnnullamenti(conferma_o_503()).occorrenza(
            sede,
            request_id,
            occurrence_id,
            versione,
            dati.reason_code,
            lambda conn: sedi.verifica_in(conn, sede, orologio()),
        )

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/recurrences/{recurrence_id}/preview-change",
        response_model=serie.SerAnteprima,
        tags=["richieste"],
        operation_id="ricorrenze_anteprima",
        responses={k: v for k, v in ERRORI_VARIAZIONI.items() if k not in (412, 428)},
    )
    async def ricorrenze_anteprima(
        recurrence_id: uuid.UUID,
        dati: serie.SerAnteprimaIn,
        response: Response,
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> serie.SerAnteprima:
        """Effetti di una modifica o del termine della ricorrenza, senza scrivere: occorrenze nuove, tolte
        e uguali, visite confermate toccate o preservate, date saltate. ETag = `digest`."""
        a = await serie.ServizioSerie(conferma_o_503()).anteprima(
            sede, recurrence_id, dati, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )
        response.headers["ETag"] = f'"{a.digest}"'
        return a

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/recurrences/{recurrence_id}/apply-change",
        response_model=serie.SerEsito,
        tags=["richieste"],
        operation_id="ricorrenze_modifica",
        responses=ERRORI_VARIAZIONI,
    )
    async def ricorrenze_modifica(
        recurrence_id: uuid.UUID,
        dati: serie.SerCambio,
        if_match: str | None = Header(default=None),
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> serie.SerEsito:
        """Applica la modifica vista nell'anteprima (`If-Match` = `digest`, 412 se qualcosa e cambiato). Le
        visite confermate restano come sono."""
        digest = conferma.digest_da_if_match(if_match)
        return await serie.ServizioSerie(conferma_o_503()).applica(
            sede, recurrence_id, dati, digest, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/recurrences/{recurrence_id}/terminate",
        response_model=serie.SerEsito,
        tags=["richieste"],
        operation_id="ricorrenze_termina",
        responses=ERRORI_VARIAZIONI,
    )
    async def ricorrenze_termina(
        recurrence_id: uuid.UUID,
        dati: serie.SerTermine,
        if_match: str | None = Header(default=None),
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> serie.SerEsito:
        """Termina la ricorrenza da una data futura, col motivo (`If-Match` = `digest` dell'anteprima).
        Definitivo: annulla anche le visite confermate da quella data, elencate nell'anteprima."""
        digest = conferma.digest_da_if_match(if_match)
        return await serie.ServizioSerie(conferma_o_503()).termina(
            sede, recurrence_id, dati, digest, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/requests/{request_id}/transfer",
        response_model=trasferimento_richieste.TrsEsito,
        tags=["richieste"],
        operation_id="richieste_trasferisci",
        responses=ERRORI_VARIAZIONI,
    )
    async def richieste_trasferisci(
        request_id: uuid.UUID,
        dati: trasferimento_richieste.TrsRichiesta,
        if_match: str | None = Header(default=None),
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> trasferimento_richieste.TrsEsito:
        """Passa la richiesta a un'altra sede della stessa azienda (`If-Match` = versione). Con una visita
        confermata: 409. La destinazione la deve prendere in carico."""
        versione = account.versione_da_if_match(if_match)
        return await trasferimento_richieste.ServizioTrasferimentoRichieste(conferma_o_503()).trasferisci(
            sede, request_id, versione, dati, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/request-transfers",
        response_model=trasferimento_richieste.TrsElenco,
        tags=["richieste"],
        operation_id="richieste_trasferimenti",
        responses={k: v for k, v in ERRORI_VARIAZIONI.items() if k not in (412, 428)},
    )
    async def richieste_trasferimenti(
        direction: Literal["in", "out"] = "in",
        state: trasferimento_richieste.TrsStato | None = None,
        cursor: uuid.UUID | None = None,
        limit: int = Query(default=50, ge=1, le=trasferimento_richieste.LIMITE_PAGINA),
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> trasferimento_richieste.TrsElenco:
        """Arrivi (`in`) o partenze (`out`) della sede corrente, dal piu recente. Nessun dato del paziente."""
        return await trasferimento_richieste.ServizioTrasferimentoRichieste(conferma_o_503()).elenco(
            sede, direction, state, cursor, limit, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/request-transfers/{transfer_id}/claim",
        response_model=trasferimento_richieste.TrsEsito,
        tags=["richieste"],
        operation_id="richieste_prendi_in_carico",
        responses={k: v for k, v in ERRORI_VARIAZIONI.items() if k not in (412, 428)},
    )
    async def richieste_prendi_in_carico(
        transfer_id: uuid.UUID, sede: sedi.SedeAttiva = guardia_sede
    ) -> trasferimento_richieste.TrsEsito:
        """La sede di destinazione prende in carico la richiesta arrivata, una volta sola: da qui si
        pianifica."""
        return await trasferimento_richieste.ServizioTrasferimentoRichieste(conferma_o_503()).prendi(
            sede, transfer_id, lambda conn: sedi.verifica_in(conn, sede, orologio())
        )

    # --- Veicoli: anagrafica e calendario (W-VEH-002; HCM-08 r.122-124). Rotte `S`: guardia di sede,
    # permesso `operativo.risorse.gestire` (PER-031) sulla sede, scritture con `verifica_in` nella propria
    # transazione. ---

    def veicoli_o_503() -> veicoli.ServizioVeicoli:
        if servizio_veicoli is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_veicoli

    ERRORI_VEICOLI: dict[int | str, dict[str, Any]] = {
        k: v for k, v in ERRORI_ACCOUNT.items() if k in (401, 403, 404, 409, 412, 422, 428, 503)
    }

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/vehicles",
        response_model=veicoli.ElencoVeicoli,
        tags=["veicoli"],
        operation_id="veicoli_elenco",
        responses={k: v for k, v in ERRORI_VEICOLI.items() if k in (401, 403, 404, 409, 422, 503)},
    )
    async def veicoli_elenco(
        stato: Annotated[veicoli.Stato | None, Query(alias="status")] = None,
        da: Annotated[datetime | None, Query(alias="from")] = None,
        a: Annotated[datetime | None, Query(alias="to")] = None,
        available: bool | None = None,
        cursor: uuid.UUID | None = None,
        limit: int = Query(default=50, ge=1, le=veicoli.LIMITE_PAGINA),
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> veicoli.ElencoVeicoli:
        """Veicoli della sede (filtro di stato). Con la finestra `from`/`to` (entrambi, con fuso, al piu 62
        giorni) ogni veicolo riporta `available` (attivo e nessuna indisponibilita nella finestra) e i blocchi
        che la toccano: e il calendario della sede. `available=true|false` filtra e richiede la finestra."""
        if (da is not None and da.tzinfo is None) or (a is not None and a.tzinfo is None):
            raise account.RichiestaNonValida(
                veicoli.M_FINESTRA, None, {sede.site_id}, veicoli.CH_RISORSE, "from"
            )
        return await veicoli_o_503().elenco(
            sede, stato=stato, da=da, a=a, disponibili=available, cursore=cursor, limite=limit
        )

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/vehicles",
        response_model=veicoli.VeicoloDettaglio,
        status_code=status.HTTP_201_CREATED,
        tags=["veicoli"],
        operation_id="veicoli_crea",
        responses={k: v for k, v in ERRORI_VEICOLI.items() if k in (401, 403, 404, 409, 422, 503)},
    )
    async def veicoli_crea(
        dati: veicoli.CreaVeicolo, response: Response, sede: sedi.SedeAttiva = guardia_sede
    ) -> veicoli.VeicoloDettaglio:
        """Crea un veicolo attivo nella sede (immutabile). Codice obbligatorio e immutabile; targa
        facoltativa, normalizzata. Entrambi unici nell'azienda: duplicato 409 `codice_veicolo_esistente` o
        `targa_esistente`, mai col valore."""
        servizio = veicoli_o_503()
        async with servizio.scrittura(sede.sessione, veicoli.A_CREA) as conn:
            attore = await sedi.verifica_in(
                conn, sede, orologio()
            )  # TOCTOU: nella transazione della scrittura
            creato = await servizio.crea(conn, attore, sede.site_id, dati)
        con_etag_numero(response, creato.version)
        response.headers["Location"] = (
            f"/api/v1/tenants/{sede.sessione.tenant_id}/sites/{sede.site_id}/vehicles/{creato.id}"
        )
        return creato

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/vehicles/{vehicle_id}",
        response_model=veicoli.VeicoloDettaglio,
        tags=["veicoli"],
        operation_id="veicoli_dettaglio",
        responses={k: v for k, v in ERRORI_VEICOLI.items() if k in (401, 403, 404, 409, 503)},
    )
    async def veicoli_dettaglio(
        vehicle_id: uuid.UUID, response: Response, sede: sedi.SedeAttiva = guardia_sede
    ) -> veicoli.VeicoloDettaglio:
        """Dettaglio con `version` (ETag), indisponibilita in corso o future ed eventi (solo codici e UUID).
        Veicolo di un'altra sede o di un'altra azienda: 404 uniforme."""
        dettaglio = await veicoli_o_503().dettaglio(sede, vehicle_id)
        con_etag_numero(response, dettaglio.version)
        return dettaglio

    @app.patch(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/vehicles/{vehicle_id}",
        response_model=veicoli.VeicoloDettaglio,
        tags=["veicoli"],
        operation_id="veicoli_modifica",
        responses=ERRORI_VEICOLI,
    )
    async def veicoli_modifica(
        vehicle_id: uuid.UUID,
        dati: veicoli.ModificaVeicolo,
        response: Response,
        if_match: str | None = Header(default=None),
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> veicoli.VeicoloDettaglio:
        """Targa (normalizzata, unica; `null` la toglie) e/o stato. Codice e sede non cambiano; If-Match =
        versione."""
        versione = account.versione_da_if_match(if_match)
        servizio = veicoli_o_503()
        async with servizio.scrittura(sede.sessione, veicoli.A_MODIFICA) as conn:
            attore = await sedi.verifica_in(
                conn, sede, orologio()
            )  # TOCTOU: nella transazione della scrittura
            esito = await servizio.modifica(conn, attore, sede.site_id, vehicle_id, dati, versione)
        con_etag_numero(response, esito.version)
        return esito

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/vehicles/{vehicle_id}/unavailability",
        response_model=veicoli.ElencoIndisponibilita,
        tags=["veicoli"],
        operation_id="veicoli_indisponibilita_elenco",
        responses={k: v for k, v in ERRORI_VEICOLI.items() if k in (401, 403, 404, 409, 422, 503)},
    )
    async def veicoli_indisponibilita_elenco(
        vehicle_id: uuid.UUID,
        da: Annotated[datetime | None, Query(alias="from")] = None,
        a: Annotated[datetime | None, Query(alias="to")] = None,
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> veicoli.ElencoIndisponibilita:
        """Indisponibilita che toccano la finestra (default: da 30 giorni fa a 90 giorni da adesso; al piu 120
        giorni), anche annullate, in ordine di inizio."""
        if (da is not None and da.tzinfo is None) or (a is not None and a.tzinfo is None):
            raise account.RichiestaNonValida(
                veicoli.M_FINESTRA, None, {sede.site_id}, veicoli.CH_RISORSE, "from"
            )
        return await veicoli_o_503().elenco_indisponibilita(sede, vehicle_id, da, a)

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/vehicles/{vehicle_id}/unavailability",
        response_model=veicoli.Indisponibilita,
        status_code=status.HTTP_201_CREATED,
        tags=["veicoli"],
        operation_id="veicoli_indisponibilita_crea",
        responses={k: v for k, v in ERRORI_VEICOLI.items() if k in (401, 403, 404, 409, 422, 503)},
    )
    async def veicoli_indisponibilita_crea(
        vehicle_id: uuid.UUID, dati: veicoli.NuovaIndisponibilita, sede: sedi.SedeAttiva = guardia_sede
    ) -> veicoli.Indisponibilita:
        """Registra subito un'indisponibilita (manutenzione, guasto, preparazione, altro): inizio assente o
        passato = adesso, fine assente = senza fine nota. Nessun If-Match: il fatto reale non aspetta."""
        servizio = veicoli_o_503()
        async with servizio.scrittura(sede.sessione, veicoli.A_INDISPONIBILITA_CREA) as conn:
            attore = await sedi.verifica_in(
                conn, sede, orologio()
            )  # TOCTOU: nella transazione della scrittura
            return await servizio.crea_indisponibilita(conn, attore, sede.site_id, vehicle_id, dati)

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/vehicles/{vehicle_id}/unavailability/{unavailability_id}/end",
        response_model=veicoli.Indisponibilita,
        tags=["veicoli"],
        operation_id="veicoli_indisponibilita_termina",
        responses={k: v for k, v in ERRORI_VEICOLI.items() if k in (401, 403, 404, 409, 422, 503)},
    )
    async def veicoli_indisponibilita_termina(
        vehicle_id: uuid.UUID,
        unavailability_id: uuid.UUID,
        dati: veicoli.FineIndisponibilita | None = None,
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> veicoli.Indisponibilita:
        """Prima dell'inizio annulla (o accorcia, con una fine dopo l'inizio); dopo l'inizio chiude adesso o
        alla fine indicata (futura, prima della fine attuale). Concluso, annullato o gia terminato: 409."""
        servizio = veicoli_o_503()
        async with servizio.scrittura(sede.sessione, veicoli.A_INDISPONIBILITA_TERMINA) as conn:
            attore = await sedi.verifica_in(
                conn, sede, orologio()
            )  # TOCTOU: nella transazione della scrittura
            return await servizio.termina_indisponibilita(
                conn,
                attore,
                sede.site_id,
                vehicle_id,
                unavailability_id,
                dati or veicoli.FineIndisponibilita(),
            )

    # --- Rientro del mezzo in sede (W-VEH-007, DEC-75): l'Amministrativo lo registra dall'hub. ---

    def rientri_o_503() -> veicoli_rientri.ServizioRientri:
        if servizio_rientri is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_rientri

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/vehicles/{vehicle_id}/returns",
        response_model=veicoli_rientri.ElencoRientri,
        tags=["veicoli"],
        operation_id="veicoli_rientro_elenco",
        responses={k: v for k, v in ERRORI_VEICOLI.items() if k in (401, 403, 404, 409, 503)},
    )
    async def veicoli_rientro_elenco(
        vehicle_id: uuid.UUID, sede: sedi.SedeAttiva = guardia_sede
    ) -> veicoli_rientri.ElencoRientri:
        """Ultimi rientri registrati del veicolo (al piu 50), dal piu recente, con la preparazione nata."""
        servizio = rientri_o_503()
        async with servizio.scrittura(sede.sessione, veicoli_rientri.A_RIENTRO_ELENCO) as conn:
            attore = await sedi.verifica_in(conn, sede, orologio())
            return await servizio.elenco_rientri(conn, attore, sede.site_id, vehicle_id)

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/vehicles/{vehicle_id}/returns",
        response_model=veicoli_rientri.Rientro,
        status_code=status.HTTP_201_CREATED,
        tags=["veicoli"],
        operation_id="veicoli_rientro_registra",
        responses={k: v for k, v in ERRORI_VEICOLI.items() if k in (401, 403, 404, 409, 422, 503)},
    )
    async def veicoli_rientro_registra(
        vehicle_id: uuid.UUID,
        dati: veicoli_rientri.NuovoRientro | None = None,
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> veicoli_rientri.Rientro:
        """Registra il rientro reale del mezzo in sede (adesso o fino a 24 ore fa). Preparazione assente = il
        parametro della sede (DEC-63): se finisce dopo adesso il mezzo resta indisponibile fino alla sua fine.
        Nessun If-Match: il fatto reale non aspetta."""
        servizio = rientri_o_503()
        async with servizio.scrittura(sede.sessione, veicoli_rientri.A_RIENTRO_REGISTRA) as conn:
            attore = await sedi.verifica_in(
                conn, sede, orologio()
            )  # TOCTOU: nella transazione della scrittura
            return await servizio.registra_rientro(
                conn, attore, sede.site_id, vehicle_id, dati or veicoli_rientri.NuovoRientro()
            )

    # --- Turni spezzati e pause (W-STA-005; HCM-08 r.131-132 `S/shifts`). Rotte `S`: guardia di sede,
    # PER-030 `operativo.turni.importare` sulla sede, scritture con `verifica_in` nella propria
    # transazione. ---

    def turni_o_503() -> turni.ServizioTurni:
        if servizio_turni is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_turni

    ERRORI_TURNI: dict[int | str, dict[str, Any]] = {
        k: v for k, v in ERRORI_ACCOUNT.items() if k in (401, 403, 404, 409, 422, 503)
    }

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/shifts",
        response_model=turni.ElencoTurni,
        tags=["turni"],
        operation_id="turni_elenco",
        responses=ERRORI_TURNI,
    )
    async def turni_elenco(
        da: Annotated[date, Query(alias="from")],
        a: Annotated[date, Query(alias="to")],
        operator_id: uuid.UUID | None = None,
        include_superseded: bool = False,
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> turni.ElencoTurni:
        """Turni della sede nei giorni `[from, to]` (date locali della sede, estremi compresi, al piu
        62 giorni): revisioni correnti con segmenti di lavoro e pause; `include_superseded=true` aggiunge
        lo storico. Un giorno senza revisione non ha turno (nessun turno standard)."""
        return await turni_o_503().elenco(sede, da=da, a=a, operatore=operator_id, storico=include_superseded)

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/shifts",
        response_model=turni.Turno,
        status_code=status.HTTP_201_CREATED,
        tags=["turni"],
        operation_id="turni_crea",
        responses=ERRORI_TURNI,
    )
    async def turni_crea(dati: turni.NuovoTurno, sede: sedi.SedeAttiva = guardia_sede) -> turni.Turno:
        """Prima revisione (manuale) del turno di un operatore in un giorno: segmenti `lavoro` e `pausa` in
        ore locali della sede. Turno gia presente: 409 `turno_esistente` (si modifica con PATCH)."""
        servizio = turni_o_503()
        async with servizio.scrittura(sede.sessione, turni.A_CREA) as conn:
            attore = await sedi.verifica_in(
                conn, sede, orologio()
            )  # TOCTOU: nella transazione della scrittura
            return await servizio.crea(conn, attore, sede.site_id, dati)

    @app.patch(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/shifts/{shift_id}",
        response_model=turni.Turno,
        tags=["turni"],
        operation_id="turni_modifica",
        responses=ERRORI_TURNI,
    )
    async def turni_modifica(
        shift_id: uuid.UUID, dati: turni.ModificaTurno, sede: sedi.SedeAttiva = guardia_sede
    ) -> turni.Turno:
        """Nuova revisione che sostituisce `{shift_id}` (anche per aggiungere una pausa manuale; lista vuota =
        giorno senza turno). `{shift_id}` non piu corrente: 409 `revisione_superata`. Segmenti identici:
        nessuna nuova revisione."""
        servizio = turni_o_503()
        async with servizio.scrittura(sede.sessione, turni.A_MODIFICA) as conn:
            attore = await sedi.verifica_in(
                conn, sede, orologio()
            )  # TOCTOU: nella transazione della scrittura
            return await servizio.modifica(conn, attore, sede.site_id, shift_id, dati)

    # --- Turni da Excel (W-STA-003, W-STA-015; HCM-08 r.135-138 `S/shift-imports`, DEC-78). Stesso
    # permesso dei turni manuali; il file si legge nella richiesta e non si conserva. Regole in
    # `turni_import`. ---

    def import_turni_o_503() -> turni_import.ServizioImportTurni:
        if servizio_import_turni is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_import_turni

    ERRORI_IMPORT_TURNI: dict[int | str, dict[str, Any]] = {
        **ERRORI_TURNI,
        400: {"model": errori.Problema, "description": "Caricamento interrotto"},
    }

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/shift-imports/template",
        response_model=None,
        response_class=Response,
        tags=["turni"],
        operation_id="turni_import_modello",
        responses={
            **ERRORI_TURNI,
            200: {
                "description": "Modello standard (.xlsx)",
                "content": {xlsx.TIPO_XLSX: {"schema": BINARIO}},
            },
        },
    )
    async def turni_import_modello(sede: sedi.SedeAttiva = guardia_sede) -> Response:
        """Modello standard scaricabile: una riga per segmento con codice operatore, data, inizio, fine e tipo
        (`lavoro` o `pausa`), ore locali della sede."""
        dati = await import_turni_o_503().modello(sede)
        return Response(
            dati,
            media_type=xlsx.TIPO_XLSX,
            headers={
                "Content-Disposition": f'attachment; filename="{turni_import.NOME_MODELLO}"',
                "X-Content-Type-Options": "nosniff",
                "Cache-Control": "no-store",
            },
        )

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/shift-imports",
        response_model=turni_import.Importazione,
        status_code=status.HTTP_201_CREATED,
        tags=["turni"],
        operation_id="turni_import_anteprima",
        responses=ERRORI_IMPORT_TURNI,
        openapi_extra={"requestBody": {"required": True, "content": {xlsx.TIPO_XLSX: {"schema": BINARIO}}}},
    )
    async def turni_import_anteprima(
        request: Request,
        coverage_start: date,
        coverage_end: date,
        mapping_id: uuid.UUID | None = None,
        mapping_version: int | None = Query(default=None, ge=1),
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> turni_import.Importazione:
        """Carica un file `.xlsx` (corpo grezzo, al piu 2 MB e 5.000 righe) per la sede del percorso e il
        periodo `[coverage_start, coverage_end]` (date locali, al piu 62 giorni, da oggi): anteprima con
        errori bloccanti e variazioni. Il file non si conserva. Rifiuti del file: 422 con campo `file`
        (`file_non_xlsx`, `file_danneggiato`, `file_con_macro`, `file_troppo_grande`, `troppe_righe`,
        `intestazione_mancante`, `file_vuoto`). `mapping_id` con `mapping_version` (entrambi o nessuno):
        formato proprio attivo dell'azienda alla versione vista dall'utente (W-CFG-008, HCM-08:134;
        inesistente o disattivato: 422 `formato_non_disponibile`; versione non piu corrente: 409
        `formato_cambiato`), altrimenti il modello standard."""
        servizio = import_turni_o_503()
        grezzo: bytes | None
        try:
            grezzo = await marchio.leggi_corpo_limitato(request, turni_import.MAX_BYTE)
        except marchio.LogoNonValido:
            grezzo = None  # oltre il limite: 422 `file_troppo_grande` dopo il controllo del permesso
        except marchio.RichiestaInterrotta:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "richiesta_interrotta") from None
        lettore: Callable[[bytes], list[turni_import.RigaFile]] = turni_import.leggi_file
        formato: tuple[uuid.UUID, int] | None = None
        if (mapping_id is None) != (mapping_version is None):
            campo = "mapping_version" if mapping_version is None else "mapping_id"
            raise account.RichiestaNonValida("formato_incompleto", None, {sede.site_id}, "", campo)
        if mapping_id is not None and mapping_version is not None:
            definizione = await formati_o_503().per_caricamento(sede, mapping_id, mapping_version)
            lettore = functools.partial(turni_formati.leggi_con_formato, definizione=definizione)
            formato = (mapping_id, mapping_version)
        # lettura del file in un thread, prima della transazione e del lock di sede
        letto = await run_in_threadpool(turni_import.analizza, grezzo, lettore, formato)
        async with servizio.turni.scrittura(sede.sessione, turni_import.A_ANTEPRIMA) as conn:
            attore = await sedi.verifica_in(conn, sede, orologio())  # TOCTOU
            if formato is not None:  # stesso formato e versione fino al commit del lotto
                await turni_formati.ServizioFormati.per_import(conn, attore, *formato, sede.site_id)
            return await servizio.anteprima(conn, attore, sede.site_id, coverage_start, coverage_end, letto)

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/shift-imports/{import_id}",
        response_model=turni_import.Importazione,
        tags=["turni"],
        operation_id="turni_import_leggi",
        responses=ERRORI_TURNI,
    )
    async def turni_import_leggi(
        import_id: uuid.UUID, sede: sedi.SedeAttiva = guardia_sede
    ) -> turni_import.Importazione:
        """Stato dell'importazione: in anteprima errori e variazioni ricalcolati sullo stato attuale (`stale`
        se i turni del perimetro sono cambiati); confermata: conteggi delle revisioni create."""
        return await import_turni_o_503().leggi(sede, import_id)

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/shift-imports/{import_id}/confirm",
        response_model=turni_import.Importazione,
        tags=["turni"],
        operation_id="turni_import_conferma",
        responses=ERRORI_TURNI,
    )
    async def turni_import_conferma(
        import_id: uuid.UUID, dati: turni_import.ConfermaImport, sede: sedi.SedeAttiva = guardia_sede
    ) -> turni_import.Importazione:
        """Conferma esplicita: l'import sostituisce tutti i turni della sede nel periodo (prevale su import
        precedenti e modifiche manuali, con storico). `base` diversa o turni cambiati: 409
        `anteprima_superata`; errori: 422 `import_con_errori`; turni tolti senza `accept_removals`: 422
        `rimozioni_da_accettare`. Conferma ripetuta: stesso esito."""
        servizio = import_turni_o_503()
        async with servizio.turni.scrittura(sede.sessione, turni_import.A_CONFERMA) as conn:
            attore = await sedi.verifica_in(conn, sede, orologio())  # TOCTOU
            return await servizio.conferma(conn, attore, sede.site_id, import_id, dati)

    # --- Formati Excel propri (W-CFG-008; HCM-08 r.133-134 `T/shift-import-mappings`, D13 = DEC-67).
    # Lettura D/A; scrittura D o A delegato con PER-055 su tutte le sedi. Regole in `turni_formati`. ---

    def formati_o_503() -> turni_formati.ServizioFormati:
        if servizio_formati is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_formati

    ERRORI_FORMATI: dict[int | str, dict[str, Any]] = {
        k: v for k, v in ERRORI_ACCOUNT.items() if k in (401, 403, 404, 409, 412, 422, 428, 503)
    }

    @app.get(
        "/api/v1/tenants/{tenant_id}/shift-import-mappings",
        response_model=turni_formati.ElencoFormati,
        tags=["turni"],
        operation_id="formati_excel_elenco",
        responses={k: v for k, v in ERRORI_FORMATI.items() if k in (401, 403, 503)},
    )
    async def formati_excel_elenco(
        sessione: realtime.Sessione = identita_tenant,
    ) -> turni_formati.ElencoFormati:
        """Formati Excel propri dell'azienda (attivi e disattivati), con la definizione corrente."""
        return await formati_o_503().elenco(sessione)

    @app.post(
        "/api/v1/tenants/{tenant_id}/shift-import-mappings",
        response_model=turni_formati.Formato,
        status_code=status.HTTP_201_CREATED,
        tags=["turni"],
        operation_id="formati_excel_crea",
        responses=ERRORI_FORMATI,
    )
    async def formati_excel_crea(
        dati: turni_formati.NuovoFormato,
        response: Response,
        sessione: realtime.Sessione = identita_tenant,
    ) -> turni_formati.Formato:
        """Nuovo formato (versione 1): struttura `righe` o `calendario` con le lettere delle colonne. Nome gia
        usato: 409 `formato_esistente`."""
        creato = await formati_o_503().crea(sessione, dati)
        con_etag_numero(response, creato.revision)
        return creato

    @app.patch(
        "/api/v1/tenants/{tenant_id}/shift-import-mappings/{mapping_id}",
        response_model=turni_formati.Formato,
        tags=["turni"],
        operation_id="formati_excel_modifica",
        responses=ERRORI_FORMATI,
    )
    async def formati_excel_modifica(
        mapping_id: uuid.UUID,
        dati: turni_formati.ModificaFormato,
        response: Response,
        if_match: str | None = Header(default=None),
        sessione: realtime.Sessione = identita_tenant,
    ) -> turni_formati.Formato:
        """Nome, attivo e/o definizione; una definizione diversa crea una nuova versione (le precedenti
        restano per i lotti gia importati). If-Match = `revision` (cresce a ogni modifica, anche del nome)."""
        revisione = account.versione_da_if_match(if_match)
        modificato = await formati_o_503().modifica(sessione, mapping_id, revisione, dati)
        con_etag_numero(response, modificato.revision)
        return modificato

    # --- Sede principale e trasferimenti (W-STA-002; HCM-08 API-008 `site-assignments`, DEC-72). Rotte `S`:
    # guardia di sede, PER-029 sulla sede del percorso (e su entrambe le sedi per il trasferimento diretto),
    # scritture con `verifica_in` nella propria transazione; dopo il commit i WebSocket dell'Operatore
    # trasferito si rivalutano (`rivaluta_ws`). ---

    def trasferimenti_o_503() -> trasferimenti.ServizioTrasferimenti:
        if servizio_trasferimenti is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_trasferimenti

    async def dopo_trasferimento(sessione: realtime.Sessione, effetti: trasferimenti.Effetti) -> None:
        # insieme, non in fila: a code ferme ogni avviso puo aspettare fino a 4 s
        await asyncio.gather(*(rivaluta_ws(sessione, conto) for conto in effetti.account_ids))

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/operators/{operator_id}/site-assignments",
        response_model=trasferimenti.ElencoAssegnazioni,
        tags=["trasferimenti"],
        operation_id="trasferimenti_assegnazioni_elenco",
        responses={k: v for k, v in ERRORI_OPERATORI.items() if k in (401, 403, 404, 409, 503)},
    )
    async def trasferimenti_assegnazioni_elenco(
        operator_id: uuid.UUID, sede: sedi.SedeAttiva = guardia_sede
    ) -> trasferimenti.ElencoAssegnazioni:
        """Le assegnazioni temporanee dell'operatore che toccano la sede (come origine o destinazione)."""
        return await trasferimenti_o_503().elenco_assegnazioni(sede, operator_id)

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/operators/{operator_id}/site-assignments",
        response_model=trasferimenti.AssegnazionePubblica,
        status_code=status.HTTP_201_CREATED,
        tags=["trasferimenti"],
        operation_id="trasferimenti_assegnazione_crea",
        responses={k: v for k, v in ERRORI_OPERATORI.items() if k in (401, 403, 404, 409, 422, 503)},
    )
    async def trasferimenti_assegnazione_crea(
        operator_id: uuid.UUID,
        dati: trasferimenti.NuovaAssegnazione,
        response: Response,
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> trasferimenti.AssegnazionePubblica:
        """Trasferimento DIRETTO dell'operatore della sede a un'altra sede della stessa azienda, a tempo (fine
        obbligatoria). Serve PER-029 su entrambe le sedi (403 senza effetti). Sovrapposizione: 409; operatore
        non attivo: 422; inizio passato: parte da adesso."""
        servizio = trasferimenti_o_503()
        async with servizio.scrittura(sede.sessione, trasferimenti.A_ASSEGNAZIONE_CREA) as conn:
            attore = await sedi.verifica_in(conn, sede, orologio())  # TOCTOU
            creata, effetti = await servizio.assegna(conn, attore, sede.site_id, operator_id, dati)
        await dopo_trasferimento(sede.sessione, effetti)
        con_etag_numero(response, creata.version)
        return creata

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/operators/{operator_id}/site-assignments/{assignment_id}/end",
        response_model=trasferimenti.AssegnazionePubblica,
        tags=["trasferimenti"],
        operation_id="trasferimenti_assegnazione_termina",
        responses=ERRORI_OPERATORI,
    )
    async def trasferimenti_assegnazione_termina(
        operator_id: uuid.UUID,
        assignment_id: uuid.UUID,
        response: Response,
        if_match: str | None = Header(default=None),
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> trasferimenti.AssegnazionePubblica:
        """Fine anticipata (assegnazione iniziata) o annullamento (non ancora iniziata). Chi gestisce
        l'origine O la destinazione. If-Match = versione dell'assegnazione."""
        versione = account.versione_da_if_match(if_match)
        servizio = trasferimenti_o_503()
        async with servizio.scrittura(sede.sessione, trasferimenti.A_ASSEGNAZIONE_TERMINA) as conn:
            attore = await sedi.verifica_in(conn, sede, orologio())  # TOCTOU
            esito, effetti = await servizio.termina(
                conn, attore, sede.site_id, operator_id, assignment_id, versione
            )
        await dopo_trasferimento(sede.sessione, effetti)
        con_etag_numero(response, esito.version)
        return esito

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/transfer-requests",
        response_model=trasferimenti.ElencoRichieste,
        tags=["trasferimenti"],
        operation_id="trasferimenti_richieste_elenco",
        responses={k: v for k, v in ERRORI_OPERATORI.items() if k in (401, 403, 404, 409, 422, 503)},
    )
    async def trasferimenti_richieste_elenco(
        direction: trasferimenti.Direzione | None = None,
        state: trasferimenti.StatoRichiesta | None = None,
        cursor: uuid.UUID | None = None,
        limit: int = Query(default=50, ge=1, le=trasferimenti.LIMITE_PAGINA),
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> trasferimenti.ElencoRichieste:
        """Richieste di trasferimento della sede: `in` = in arrivo (la sede e l'origine), `out` = in uscita
        (la sede e la destinazione). `scaduta` e calcolato dal periodo."""
        return await trasferimenti_o_503().elenco_richieste(
            sede, direzione=direction, stato=state, cursore=cursor, limite=limit
        )

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/transfer-requests",
        response_model=trasferimenti.RichiestaPubblica,
        status_code=status.HTTP_201_CREATED,
        tags=["trasferimenti"],
        operation_id="trasferimenti_richiesta_crea",
        responses={k: v for k, v in ERRORI_OPERATORI.items() if k in (401, 403, 404, 409, 422, 503)},
    )
    async def trasferimenti_richiesta_crea(
        dati: trasferimenti.NuovaRichiesta, response: Response, sede: sedi.SedeAttiva = guardia_sede
    ) -> trasferimenti.RichiestaPubblica:
        """La sede (destinazione) chiede a un'altra sede della stessa azienda un operatore preciso
        (`operator_id`) oppure una figura (`qualification_id`) per un periodo con fine obbligatoria."""
        servizio = trasferimenti_o_503()
        async with servizio.scrittura(sede.sessione, trasferimenti.A_RICHIESTA_CREA) as conn:
            attore = await sedi.verifica_in(conn, sede, orologio())  # TOCTOU
            creata = await servizio.crea_richiesta(conn, attore, sede.site_id, dati)
        con_etag_numero(response, creata.version)
        return creata

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/transfer-requests/{request_id}/accept",
        response_model=trasferimenti.EsitoAccettazione,
        tags=["trasferimenti"],
        operation_id="trasferimenti_richiesta_accetta",
        responses=ERRORI_OPERATORI,
    )
    async def trasferimenti_richiesta_accetta(
        request_id: uuid.UUID,
        response: Response,
        dati: trasferimenti.AccettaRichiesta | None = None,
        if_match: str | None = Header(default=None),
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> trasferimenti.EsitoAccettazione:
        """L'origine accetta: crea l'assegnazione nella stessa transazione. Per una richiesta di figura
        indica `operator_id` (attivo, della sede, qualificato per tutto il periodo: 422 altrimenti).
        If-Match = versione della richiesta."""
        versione = account.versione_da_if_match(if_match)
        servizio = trasferimenti_o_503()
        async with servizio.scrittura(sede.sessione, trasferimenti.A_RICHIESTA_ACCETTA) as conn:
            attore = await sedi.verifica_in(conn, sede, orologio())  # TOCTOU
            esito, effetti = await servizio.accetta(
                conn, attore, sede.site_id, request_id, dati or trasferimenti.AccettaRichiesta(), versione
            )
        await dopo_trasferimento(sede.sessione, effetti)
        con_etag_numero(response, esito.request.version)
        return esito

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/transfer-requests/{request_id}/reject",
        response_model=trasferimenti.RichiestaPubblica,
        tags=["trasferimenti"],
        operation_id="trasferimenti_richiesta_rifiuta",
        responses=ERRORI_OPERATORI,
    )
    async def trasferimenti_richiesta_rifiuta(
        request_id: uuid.UUID,
        response: Response,
        if_match: str | None = Header(default=None),
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> trasferimenti.RichiestaPubblica:
        """L'origine rifiuta (nessun motivo). If-Match = versione della richiesta."""
        versione = account.versione_da_if_match(if_match)
        servizio = trasferimenti_o_503()
        async with servizio.scrittura(sede.sessione, trasferimenti.A_RICHIESTA_RIFIUTA) as conn:
            attore = await sedi.verifica_in(conn, sede, orologio())  # TOCTOU
            esito = await servizio.rifiuta(conn, attore, sede.site_id, request_id, versione)
        con_etag_numero(response, esito.version)
        return esito

    @app.post(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/transfer-requests/{request_id}/withdraw",
        response_model=trasferimenti.RichiestaPubblica,
        tags=["trasferimenti"],
        operation_id="trasferimenti_richiesta_ritira",
        responses=ERRORI_OPERATORI,
    )
    async def trasferimenti_richiesta_ritira(
        request_id: uuid.UUID,
        response: Response,
        if_match: str | None = Header(default=None),
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> trasferimenti.RichiestaPubblica:
        """La destinazione ritira la propria richiesta. If-Match = versione della richiesta."""
        versione = account.versione_da_if_match(if_match)
        servizio = trasferimenti_o_503()
        async with servizio.scrittura(sede.sessione, trasferimenti.A_RICHIESTA_RITIRA) as conn:
            attore = await sedi.verifica_in(conn, sede, orologio())  # TOCTOU
            esito = await servizio.ritira(conn, attore, sede.site_id, request_id, versione)
        con_etag_numero(response, esito.version)
        return esito

    @app.get(
        "/api/v1/tenants/{tenant_id}/sites/{site_id}/transfer-candidates",
        response_model=trasferimenti.ElencoCandidati,
        tags=["trasferimenti"],
        operation_id="trasferimenti_candidati_elenco",
        responses={k: v for k, v in ERRORI_OPERATORI.items() if k in (401, 403, 404, 409, 422, 503)},
    )
    async def trasferimenti_candidati_elenco(
        origin_site_id: uuid.UUID,
        qualification_id: uuid.UUID | None = None,
        cursor: uuid.UUID | None = None,
        limit: int = Query(default=50, ge=1, le=trasferimenti.LIMITE_PAGINA),
        sede: sedi.SedeAttiva = guardia_sede,
    ) -> trasferimenti.ElencoCandidati:
        """Candidati al trasferimento verso la sede: operatori ATTIVI della sede di origine con SOLI id,
        codice, nome, cognome e qualifiche (esposizione fra sedi voluta da DEC-72)."""
        return await trasferimenti_o_503().candidati(
            sede, origin_site_id, qualifica=qualification_id, cursore=cursor, limite=limit
        )

    @app.get(
        "/api/v1/tenants/{tenant_id}/accounts",
        response_model=account.PaginaAccount,
        tags=["account"],
        operation_id="account_elenco",
        responses=ERRORI_ACCOUNT,
    )
    async def account_elenco(
        stato: Annotated[account.Stato | None, Query(alias="status")] = None,
        site_id: uuid.UUID | None = None,
        cursor: uuid.UUID | None = None,
        limit: int = Query(default=50, ge=1, le=account.LIMITE_PAGINA),
        sessione: realtime.Sessione = identita_tenant,
    ) -> account.PaginaAccount:
        """Account visibili all'attore (D o A), filtrabili per stato e sede; mai credenziali."""
        servizio = servizio_o_503()
        return await servizio.elenca(sessione, stato, site_id, cursor, limit)

    @app.post(
        "/api/v1/tenants/{tenant_id}/accounts",
        response_model=account.CreazioneAccount,
        status_code=status.HTTP_201_CREATED,
        tags=["account"],
        operation_id="account_crea",
        responses=ERRORI_ACCOUNT,
    )
    async def account_crea(
        dati: account.CreaAccount,
        response: Response,
        sessione: realtime.Sessione = identita_tenant,
    ) -> account.CreazioneAccount:
        """Creazione manuale: password temporanea mostrata una sola volta, nessun invito automatico."""
        servizio = servizio_o_503()
        creato = await servizio.crea(sessione, dati)
        con_etag(response, creato.account)
        response.headers["Location"] = f"/api/v1/tenants/{sessione.tenant_id}/accounts/{creato.account.id}"
        return creato

    @app.get(
        "/api/v1/tenants/{tenant_id}/accounts/{account_id}",
        response_model=account.AccountPubblico,
        tags=["account"],
        operation_id="account_dettaglio",
        responses=ERRORI_ACCOUNT,
    )
    async def account_dettaglio(
        account_id: uuid.UUID,
        response: Response,
        sessione: realtime.Sessione = identita_tenant,
    ) -> account.AccountPubblico:
        servizio = servizio_o_503()
        trovato = await servizio.leggi(sessione, account_id)
        con_etag(response, trovato)
        return trovato

    @app.patch(
        "/api/v1/tenants/{tenant_id}/accounts/{account_id}",
        response_model=account.AccountPubblico,
        tags=["account"],
        operation_id="account_modifica",
        responses=ERRORI_ACCOUNT,
    )
    async def account_modifica(
        account_id: uuid.UUID,
        dati: account.ModificaAccount,
        response: Response,
        if_match: str | None = Header(default=None),
        sessione: realtime.Sessione = identita_tenant,
    ) -> account.AccountPubblico:
        """Nome e sedi; If-Match obbligatorio. Il ruolo non si cambia (403)."""
        servizio = servizio_o_503()
        versione = account.versione_da_if_match(if_match)
        modificato = await servizio.modifica(sessione, account_id, dati, versione)
        con_etag(response, modificato)
        if (
            dati.site_ids is not None
        ):  # le sedi tolte riducono gli ambiti: i WebSocket dell'account si rivalutano
            await rivaluta_ws(sessione, account_id)
        return modificato

    async def cambia_stato(
        sessione: realtime.Sessione,
        account_id: uuid.UUID,
        azione: account.Azione,
        motivo: account.MotivoStato | None,
        response: Response,
        if_match: str | None,
    ) -> account.EsitoStato:
        servizio = servizio_o_503()
        versione = account.versione_da_if_match(if_match)
        esito = await servizio.cambia_stato(sessione, account_id, azione, versione, motivo)
        con_etag(response, esito.account)
        if azione is not account.Azione.RIATTIVA:  # dopo il commit: i WebSocket dell'account si chiudono
            await revoca_account_dopo_commit(sessione.tenant_id, account_id)
        return esito

    @app.post(
        "/api/v1/tenants/{tenant_id}/accounts/{account_id}/suspend",
        response_model=account.EsitoStato,
        tags=["account"],
        operation_id="account_sospendi",
        responses=ERRORI_ACCOUNT,
    )
    async def account_sospendi(
        account_id: uuid.UUID,
        motivo: account.MotivoStato,
        response: Response,
        if_match: str | None = Header(default=None),
        sessione: realtime.Sessione = identita_tenant,
    ) -> account.EsitoStato:
        """Sospensione con motivo: revoca gli accessi dalla richiesta successiva e analizza gli impatti."""
        return await cambia_stato(sessione, account_id, account.Azione.SOSPENDI, motivo, response, if_match)

    @app.post(
        "/api/v1/tenants/{tenant_id}/accounts/{account_id}/reactivate",
        response_model=account.EsitoStato,
        tags=["account"],
        operation_id="account_riattiva",
        responses=ERRORI_ACCOUNT,
    )
    async def account_riattiva(
        account_id: uuid.UUID,
        response: Response,
        if_match: str | None = Header(default=None),
        sessione: realtime.Sessione = identita_tenant,
    ) -> account.EsitoStato:
        """Riattivazione di un account sospeso: non riabilita le sessioni precedenti."""
        return await cambia_stato(sessione, account_id, account.Azione.RIATTIVA, None, response, if_match)

    @app.post(
        "/api/v1/tenants/{tenant_id}/accounts/{account_id}/deactivate",
        response_model=account.EsitoStato,
        tags=["account"],
        operation_id="account_disattiva",
        responses=ERRORI_ACCOUNT,
    )
    async def account_disattiva(
        account_id: uuid.UUID,
        motivo: account.MotivoStato,
        response: Response,
        if_match: str | None = Header(default=None),
        sessione: realtime.Sessione = identita_tenant,
    ) -> account.EsitoStato:
        """Disattivazione con motivo: terminale, conserva lo storico."""
        return await cambia_stato(sessione, account_id, account.Azione.DISATTIVA, motivo, response, if_match)

    @app.post(
        "/api/v1/tenants/{tenant_id}/accounts/{account_id}/reset-password",
        response_model=account.ReimpostazionePassword,
        tags=["account"],
        operation_id="account_reset_password",
        responses=ERRORI_ACCOUNT,
    )
    async def account_reset_password(
        account_id: uuid.UUID,
        response: Response,
        if_match: str | None = Header(default=None),
        sessione: realtime.Sessione = identita_tenant,
    ) -> account.ReimpostazionePassword:
        """Reset manuale: password temporanea mostrata una volta, cambio obbligatorio, sessioni revocate."""
        servizio = servizio_o_503()
        versione = account.versione_da_if_match(if_match)
        esito = await servizio.reset_password(sessione, account_id, versione)
        con_etag(response, esito.account)
        # dopo il commit: le connessioni dell'account si chiudono su tutte le repliche (revisione avanzata)
        await revoca_account_dopo_commit(sessione.tenant_id, account_id)
        return esito

    @app.post(
        "/api/v1/tenants/{tenant_id}/accounts/{account_id}/reset-totp",
        response_model=account.AccountPubblico,
        tags=["account"],
        operation_id="account_reset_totp",
        responses=ERRORI_ACCOUNT,
    )
    async def account_reset_totp(
        account_id: uuid.UUID,
        dati: account.RichiestaResetTotp,
        response: Response,
        background: BackgroundTasks,
        if_match: str | None = Header(default=None),
        sessione: realtime.Sessione = identita_tenant,
    ) -> account.AccountPubblico:
        """Reset del secondo fattore perso (PER-014): solo D e A, con la dichiarazione che l'identita e stata
        verificata. Elimina il TOTP, revoca le sessioni dell'account (la revisione avanza) e avvisa l'email
        verificata, se c'e. Non tocca password, stato, ruolo, ambiti o deleghe."""
        servizio = servizio_o_503()
        versione = account.versione_da_if_match(if_match)
        esito = await servizio.reset_totp(sessione, account_id, versione, dati)
        con_etag(response, esito.account)
        await revoca_account_dopo_commit(sessione.tenant_id, account_id)
        if (
            esito.email is not None and servizio_recupero is not None
        ):  # dopo la risposta: mai nella transazione
            avviso = recupero.ServizioRecupero.avviso_reset_totp(
                sessione.tenant_id, esito.email, esito.username
            )
            background.add_task(servizio_recupero.consegna, avviso)
        return esito.account

    # --- Permessi individuali e deleghe (W-SEC-001; solo la Direzione) ---

    def con_etag_versione(response: Response, versione: int) -> None:
        response.headers["ETag"] = f'"{versione}"'

    @app.get(
        "/api/v1/tenants/{tenant_id}/accounts/{account_id}/permissions",
        response_model=permessi.VistaPermessi,
        tags=["permessi"],
        operation_id="permessi_lettura",
        responses=ERRORI_LETTURA,
    )
    async def permessi_lettura(
        account_id: uuid.UUID,
        response: Response,
        sessione: realtime.Sessione = identita_tenant,
    ) -> permessi.VistaPermessi:
        """Permessi di base del ruolo, eccezioni e deleghe attive di un account, limitati alle sedi del D."""
        vista = await permessi_o_503().leggi(sessione, account_id)
        con_etag_versione(response, vista.version)
        return vista

    @app.put(
        "/api/v1/tenants/{tenant_id}/accounts/{account_id}/permission-exceptions",
        response_model=permessi.VistaPermessi,
        tags=["permessi"],
        operation_id="permessi_eccezioni_sostituisci",
        responses=ERRORI_ACCOUNT,
    )
    async def permessi_eccezioni_sostituisci(
        account_id: uuid.UUID,
        dati: permessi.SostituisciEccezioni,
        response: Response,
        if_match: str | None = Header(default=None),
        sessione: realtime.Sessione = identita_tenant,
    ) -> permessi.VistaPermessi:
        """Sostituisce l'insieme delle eccezioni attive (solo deny: DEC-32); If-Match obbligatorio."""
        servizio = permessi_o_503()
        versione = account.versione_da_if_match(if_match)
        esito = await servizio.sostituisci_eccezioni(sessione, account_id, dati, versione)
        con_etag_versione(response, esito.vista.version)
        if esito.ridotto:  # dopo il commit: ambiti dei WebSocket ridotti
            await rivaluta_ws(sessione, account_id)
        return esito.vista

    @app.put(
        "/api/v1/tenants/{tenant_id}/accounts/{account_id}/delegations",
        response_model=permessi.VistaPermessi,
        tags=["permessi"],
        operation_id="permessi_deleghe_sostituisci",
        responses=ERRORI_ACCOUNT,
    )
    async def permessi_deleghe_sostituisci(
        account_id: uuid.UUID,
        dati: permessi.SostituisciDeleghe,
        response: Response,
        if_match: str | None = Header(default=None),
        sessione: realtime.Sessione = identita_tenant,
    ) -> permessi.VistaPermessi:
        """Sostituisce l'insieme delle deleghe attive (GDPR e configurazione, per sede, solo ad A)."""
        servizio = permessi_o_503()
        versione = account.versione_da_if_match(if_match)
        esito = await servizio.sostituisci_deleghe(sessione, account_id, dati, versione)
        con_etag_versione(response, esito.vista.version)
        if esito.ridotto:
            await rivaluta_ws(sessione, account_id)
        return esito.vista

    # --- Sessioni di altri account (W-SEC-006; solo D e A, chiavi sessioni.*.gestire) ---

    def altrui_o_503() -> sessioni_altrui.ServizioSessioniAltrui:
        if servizio_altrui is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_altrui

    @app.get(
        "/api/v1/tenants/{tenant_id}/accounts/{account_id}/sessions",
        response_model=sessioni_altrui.ElencoSessioniAccount,
        tags=["sessioni"],
        operation_id="sessioni_account_elenco",
        responses=ERRORI_LETTURA,
    )
    async def sessioni_account_elenco(
        account_id: uuid.UUID, sessione: realtime.Sessione = identita_tenant
    ) -> sessioni_altrui.ElencoSessioniAccount:
        """Sessioni attive di un altro account gestibile (famiglia di sistema, attivita), senza segreti."""
        return await altrui_o_503().elenca(sessione, account_id)

    @app.delete(
        "/api/v1/tenants/{tenant_id}/accounts/{account_id}/sessions/{session_id}",
        status_code=status.HTTP_204_NO_CONTENT,
        tags=["sessioni"],
        operation_id="sessioni_account_revoca",
        responses=ERRORI_LETTURA,
    )
    async def sessioni_account_revoca(
        account_id: uuid.UUID, session_id: uuid.UUID, sessione: realtime.Sessione = identita_tenant
    ) -> Response:
        """Revoca una sessione di un altro account; le altre sessioni dello stesso account continuano.
        Sessione di un altro account, scaduta o gia chiusa: 404 uniforme. Niente If-Match."""
        await altrui_o_503().revoca(sessione, account_id, session_id)
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @app.post(
        "/api/v1/tenants/{tenant_id}/accounts/{account_id}/sessions/revoke-all",
        response_model=sessioni.Revocate,
        tags=["sessioni"],
        operation_id="sessioni_account_revoca_tutte",
        responses=ERRORI_LETTURA,
    )
    async def sessioni_account_revoca_tutte(
        account_id: uuid.UUID, sessione: realtime.Sessione = identita_tenant
    ) -> sessioni.Revocate:
        """Revoca tutte le sessioni attive di un altro account: risposta con il numero di sessioni chiuse."""
        return await altrui_o_503().revoca_tutte(sessione, account_id)

    # --- Dispositivi di altri account (W-SEC-007; solo D e A, chiave sessioni.ordinari.gestire) ---

    def dispositivi_o_503() -> dispositivi_altrui.ServizioDispositiviAltrui:
        if servizio_dispositivi is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_dispositivi

    @app.get(
        "/api/v1/tenants/{tenant_id}/accounts/{account_id}/devices",
        response_model=dispositivi_altrui.ElencoDispositiviAccount,
        tags=["sessioni"],
        operation_id="dispositivi_account_elenco",
        responses=ERRORI_LETTURA,
    )
    async def dispositivi_account_elenco(
        account_id: uuid.UUID, sessione: realtime.Sessione = identita_tenant
    ) -> dispositivi_altrui.ElencoDispositiviAccount:
        """Dispositivi di un operatore gestibile, con lo stato del wipe. Mai l'id dell'installazione."""
        return await dispositivi_o_503().elenca(sessione, account_id)

    @app.post(
        "/api/v1/tenants/{tenant_id}/accounts/{account_id}/devices/{device_id}/revoke",
        response_model=dispositivi_altrui.DispositivoAccount,
        tags=["sessioni"],
        operation_id="dispositivi_account_revoca",
        responses=ERRORI_LETTURA,
    )
    async def dispositivi_account_revoca(
        account_id: uuid.UUID,
        device_id: uuid.UUID,
        dati: dispositivi_altrui.RichiestaRevocaDispositivo,
        sessione: realtime.Sessione = identita_tenant,
    ) -> dispositivi_altrui.DispositivoAccount:
        """Revoca il dispositivo di un operatore (motivo `admin`) con le sessioni legate e i titoli offline.
        Idempotente: ripetuta, 200 con lo stesso stato. Dispositivo di un altro account: 404 uniforme."""
        return await dispositivi_o_503().revoca(sessione, account_id, device_id, dati)

    @app.post(
        "/api/v1/tenants/{tenant_id}/accounts/{account_id}/devices/{device_id}/wipe",
        response_model=dispositivi_altrui.DispositivoAccount,
        tags=["sessioni"],
        operation_id="dispositivi_account_wipe",
        responses=ERRORI_LETTURA,
    )
    async def dispositivi_account_wipe(
        account_id: uuid.UUID,
        device_id: uuid.UUID,
        dati: dispositivi_altrui.RichiestaWipeDispositivo,
        sessione: realtime.Sessione = identita_tenant,
    ) -> dispositivi_altrui.DispositivoAccount:
        """Chiede la cancellazione remota del telefono di un operatore (chiave `dispositivo.wipe`, motivazione
        e conferma del rischio). Revoca il dispositivo e i titoli; le sessioni legate restano ma limitate al
        solo wipe fino alla conferma (DEC-43). Non annullabile; ripetuta, 200 con lo stesso stato."""
        return await dispositivi_o_503().wipe(sessione, account_id, device_id, dati)

    # --- Statistiche della Direzione (W-REP-001/002; HCM-08 API-015; PER-057, mai delegabile) ---

    def statistiche_o_503() -> statistiche.ServizioStatistiche:
        if servizio_statistiche is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_statistiche

    async def solo_direzione_statistiche(sessione: realtime.Sessione = identita_tenant) -> None:
        await statistiche_o_503().verifica_direzione(sessione)

    @app.get(
        "/api/v1/tenants/{tenant_id}/reporting/metrics",
        response_model=statistiche.RepRegistro,
        tags=["statistiche"],
        operation_id="statistiche_indicatori",
        responses=ERRORI_LETTURA,
    )
    async def statistiche_indicatori(
        sessione: realtime.Sessione = identita_tenant,
    ) -> statistiche.RepRegistro:
        """Gli indicatori disponibili, come si calcolano, con quali filtri, e le sedi fra cui scegliere."""
        return await statistiche_o_503().definizioni(sessione)

    def report_o_503() -> statistiche_report.ServizioReport:
        if servizio_report is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_report

    @app.post(
        "/api/v1/tenants/{tenant_id}/reporting/queries",
        response_model=statistiche_report.RepCalcolato,
        tags=["statistiche"],
        operation_id="statistiche_interroga",
        dependencies=[Depends(solo_direzione_statistiche)],
        responses={
            **ERRORI_LETTURA,
            202: {
                "model": statistiche_report.RepLavoro,
                "description": "Calcolo lungo, messo in coda: si segue con `query_id`",
            },
        },
    )
    async def statistiche_interroga(
        dati: statistiche.RepDomanda, sessione: realtime.Sessione = identita_tenant
    ) -> Any:
        """Calcola gli indicatori adesso, per un periodo e una o piu sedi del proprio mandato.
        Un dato che non si puo calcolare ha `value` nullo e il motivo in `quality`, mai zero.
        Con `comparison` si aggiungono le `parts`: un altro periodo, le sedi una per una
        o l'andamento nel tempo. Una domanda lunga va in coda e risponde 202. Il risultato resta
        a disposizione di chi l'ha chiesto per poco tempo; una domanda nuova si ricalcola sempre."""
        esito = await report_o_503().chiedi(sessione, dati)
        if isinstance(esito, statistiche_report.RepLavoro):
            return JSONResponse(esito.model_dump(mode="json"), status.HTTP_202_ACCEPTED)
        return esito

    @app.get(
        "/api/v1/tenants/{tenant_id}/reporting/queries/{query_id}",
        response_model=statistiche_report.RepLavoro,
        tags=["statistiche"],
        operation_id="statistiche_calcolo",
        responses=ERRORI_LETTURA,
    )
    async def statistiche_calcolo(
        query_id: uuid.UUID, sessione: realtime.Sessione = identita_tenant
    ) -> statistiche_report.RepLavoro:
        """A che punto e un calcolo di chi chiama e, se e pronto, il risultato.
        404 se e scaduto o se una delle sue sedi non e piu nel mandato."""
        return await report_o_503().leggi(sessione, query_id)

    @app.post(
        "/api/v1/tenants/{tenant_id}/reporting/exports",
        response_model=statistiche_report.RepLavoro,
        status_code=status.HTTP_202_ACCEPTED,
        tags=["statistiche"],
        operation_id="statistiche_report_prepara",
        dependencies=[Depends(solo_direzione_statistiche)],
        responses=ERRORI_LETTURA,
    )
    async def statistiche_report_prepara(
        dati: statistiche_report.RepReport, sessione: realtime.Sessione = identita_tenant
    ) -> Any:
        """Prepara un report con un nome, in coda a bassa priorita. Solo a richiesta: nessun invio."""
        return await report_o_503().chiedi(sessione, dati.query, dati.label)

    @app.get(
        "/api/v1/tenants/{tenant_id}/reporting/exports",
        response_model=statistiche_report.RepElenco,
        tags=["statistiche"],
        operation_id="statistiche_report_elenco",
        responses=ERRORI_LETTURA,
    )
    async def statistiche_report_elenco(
        sessione: realtime.Sessione = identita_tenant,
    ) -> statistiche_report.RepElenco:
        """I report chiesti da poco da chi chiama, pronti o in preparazione. Dopo si cancellano da soli."""
        return await report_o_503().elenco(sessione)

    @app.get(
        "/api/v1/tenants/{tenant_id}/reporting/exports/{query_id}/file",
        response_class=Response,
        tags=["statistiche"],
        operation_id="statistiche_report_file",
        responses={
            **ERRORI_LETTURA,
            409: ERRORI_ACCOUNT[409],
            200: {
                "description": "Il file nel formato chiesto",
                "content": {t: {"schema": BINARIO} for t in documento.TIPI.values()},
            },
        },
    )
    async def statistiche_report_file(
        query_id: uuid.UUID, format: documento.Formato, sessione: realtime.Sessione = identita_tenant
    ) -> Response:
        """Il file di un calcolo pronto: PDF, Excel o CSV con gli stessi numeri. Vale anche per le domande
        fatte dalla pagina. Ruolo e sedi si ricontrollano a ogni file."""
        dati, tipo, nome = await report_o_503().file(sessione, query_id, format)
        return Response(
            dati,
            media_type=tipo,
            headers={
                "Content-Disposition": f'attachment; filename="{nome}"',
                "X-Content-Type-Options": "nosniff",
                "Cache-Control": "no-store",
            },
        )

    @app.get(
        "/api/v1/tenants/{tenant_id}/reporting/templates",
        response_model=statistiche_report.RepModelli,
        tags=["statistiche"],
        operation_id="statistiche_modelli",
        responses=ERRORI_LETTURA,
    )
    async def statistiche_modelli(
        sessione: realtime.Sessione = identita_tenant,
    ) -> statistiche_report.RepModelli:
        """I modelli di report di chi chiama, in ordine di nome."""
        return await report_o_503().modelli(sessione)

    @app.post(
        "/api/v1/tenants/{tenant_id}/reporting/templates",
        response_model=statistiche_report.RepModello,
        status_code=status.HTTP_201_CREATED,
        tags=["statistiche"],
        operation_id="statistiche_modello_crea",
        dependencies=[Depends(solo_direzione_statistiche)],
        responses={**ERRORI_LETTURA, 409: ERRORI_ACCOUNT[409]},
    )
    async def statistiche_modello_crea(
        dati: statistiche_report.RepModelloScelte, sessione: realtime.Sessione = identita_tenant
    ) -> statistiche_report.RepModello:
        """Salva un modello personale: solo le scelte. Non prepara nessun report."""
        return await report_o_503().crea_modello(sessione, dati)

    @app.patch(
        "/api/v1/tenants/{tenant_id}/reporting/templates/{template_id}",
        response_model=statistiche_report.RepModello,
        tags=["statistiche"],
        operation_id="statistiche_modello_cambia",
        dependencies=[Depends(solo_direzione_statistiche)],
        responses=ERRORI_ACCOUNT,
    )
    async def statistiche_modello_cambia(
        template_id: uuid.UUID,
        dati: statistiche_report.RepModelloScelte,
        if_match: str | None = Header(default=None),
        sessione: realtime.Sessione = identita_tenant,
    ) -> statistiche_report.RepModello:
        """Sostituisce nome, scelte e formato di un proprio modello (`If-Match` = versione)."""
        versione = account.versione_da_if_match(if_match)
        return await report_o_503().cambia_modello(sessione, template_id, versione, dati)

    @app.delete(
        "/api/v1/tenants/{tenant_id}/reporting/templates/{template_id}",
        status_code=status.HTTP_204_NO_CONTENT,
        tags=["statistiche"],
        operation_id="statistiche_modello_elimina",
        responses=ERRORI_ACCOUNT,
    )
    async def statistiche_modello_elimina(
        template_id: uuid.UUID,
        if_match: str | None = Header(default=None),
        sessione: realtime.Sessione = identita_tenant,
    ) -> None:
        """Elimina un proprio modello (`If-Match` = versione)."""
        versione = account.versione_da_if_match(if_match)
        await report_o_503().togli_modello(sessione, template_id, versione)

    @app.get(
        "/api/v1/tenants/{tenant_id}/reporting/dashboard-preference",
        response_model=statistiche_cruscotto.RepDisposizioneUscita,
        tags=["statistiche"],
        operation_id="statistiche_disposizione",
        responses=ERRORI_LETTURA,
    )
    async def statistiche_disposizione(
        response: Response, sessione: realtime.Sessione = identita_tenant
    ) -> statistiche_cruscotto.RepDisposizioneUscita:
        """Gruppi da vedere, ordine e viste salvate di chi chiede; ETag = versione (0 = mai salvata)."""
        d = await statistiche_cruscotto.ServizioDisposizione(statistiche_o_503()).leggi(sessione)
        con_etag_numero(response, d.version)
        return d

    @app.put(
        "/api/v1/tenants/{tenant_id}/reporting/dashboard-preference",
        response_model=statistiche_cruscotto.RepDisposizioneUscita,
        tags=["statistiche"],
        operation_id="statistiche_disposizione_salva",
        dependencies=[Depends(solo_direzione_statistiche)],
        responses=ERRORI_ACCOUNT,
    )
    async def statistiche_disposizione_salva(
        dati: statistiche_cruscotto.RepDisposizione,
        response: Response,
        if_match: str | None = Header(default=None),
        sessione: realtime.Sessione = identita_tenant,
    ) -> statistiche_cruscotto.RepDisposizioneUscita:
        """Sostituisce la propria disposizione e le proprie viste (`If-Match` = versione, 0 all'inizio)."""
        versione = account.versione_da_if_match(if_match)
        servizio = statistiche_cruscotto.ServizioDisposizione(statistiche_o_503())
        d = await servizio.salva(sessione, versione, dati)
        con_etag_numero(response, d.version)
        return d

    # --- Tariffe per costi e ricavi stimati (W-REP-005; HCM-08 API-015; PER-058, mai delegabile) ---

    def tariffe_o_503() -> tariffe.ServizioTariffe:
        if servizio_tariffe is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_tariffe

    async def solo_direzione_tariffe(sessione: realtime.Sessione = identita_tenant) -> None:
        await tariffe_o_503().verifica(sessione)

    @app.get(
        "/api/v1/tenants/{tenant_id}/reporting/rates",
        response_model=tariffe.TarElenco,
        tags=["statistiche"],
        operation_id="tariffe_elenco",
        responses=ERRORI_LETTURA,
    )
    async def tariffe_elenco(sessione: realtime.Sessione = identita_tenant) -> tariffe.TarElenco:
        """Costo orario per qualifica e per persona, costo al chilometro e ricavo per prestazione,
        con tutte le date e le correzioni. Solo la Direzione di tutte le sedi."""
        return await tariffe_o_503().elenco(sessione)

    @app.post(
        "/api/v1/tenants/{tenant_id}/reporting/rates",
        response_model=tariffe.TarVoce,
        status_code=status.HTTP_201_CREATED,
        tags=["statistiche"],
        operation_id="tariffe_imposta",
        dependencies=[Depends(solo_direzione_tariffe)],
        responses={k: v for k, v in ERRORI_ACCOUNT.items() if k not in (412, 428)},
    )
    async def tariffe_imposta(
        dati: tariffe.TarNuova, sessione: realtime.Sessione = identita_tenant
    ) -> tariffe.TarVoce:
        """Una tariffa da una data in poi; `value` nullo = da quel giorno nessuna tariffa.
        `replaces` dice quale tariffa in vigore si sostituisce, con la stessa data o con un'altra (la data si
        sposta); se e cambiata, o se la data nuova e gia occupata, 409. Una data passata, nuova o vecchia,
        chiede `correction_reason`."""
        return await tariffe_o_503().imposta(sessione, dati)

    # --- Registro di sicurezza e alert (W-SEC-009; HCM-08 API-024; solo la Direzione, PER-060) ---

    def sicurezza_o_503() -> sicurezza.ServizioSicurezza:
        if servizio_sicurezza is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_sicurezza

    # Il ruolo si controlla in una dipendenza, che FastAPI risolve PRIMA di validare query e corpo:
    # A e O ricevono 403 con audit anche con parametri malformati, mai un 422 che nasconda la negazione.
    async def solo_direzione_consulta(sessione: realtime.Sessione = identita_tenant) -> None:
        await sicurezza_o_503().verifica_direzione(sessione, sicurezza.A_CONSULTAZIONE)

    async def solo_direzione_risolve(sessione: realtime.Sessione = identita_tenant) -> None:
        await sicurezza_o_503().verifica_direzione(sessione, sicurezza.A_RISOLVI, "alert")

    @app.get(
        "/api/v1/tenants/{tenant_id}/security/audit",
        response_model=sicurezza.PaginaEventiAudit,
        tags=["sicurezza"],
        operation_id="sicurezza_audit_elenco",
        dependencies=[Depends(solo_direzione_consulta)],
        responses=ERRORI_LETTURA,
    )
    async def sicurezza_audit_elenco(
        da: Annotated[datetime, Query(alias="from")],
        a: Annotated[datetime, Query(alias="to")],
        action_code: Annotated[str | None, Query(pattern=sicurezza.CODICE)] = None,
        outcome: Literal["consentito", "negato"] | None = None,
        scope_site_id: uuid.UUID | None = None,
        target_type: Annotated[str | None, Query(pattern=sicurezza.TIPO)] = None,
        target_ref: uuid.UUID | None = None,
        actor_ref: uuid.UUID | None = None,
        cursor: Annotated[str | None, Query(pattern=sicurezza.CURSORE)] = None,
        limit: int = Query(default=50, ge=1, le=sicurezza.LIMITE_PAGINA),
        sessione: realtime.Sessione = identita_tenant,
    ) -> sicurezza.PaginaEventiAudit:
        """Eventi del registro di sicurezza della propria azienda (solo Direzione): periodo obbligatorio
        (massimo 31 giorni), filtri per azione, esito, sede, bersaglio e attore, paginazione a chiave."""
        return await sicurezza_o_503().eventi(
            sessione,
            da,
            a,
            azione=action_code,
            esito=outcome,
            sede=scope_site_id,
            tipo_bersaglio=target_type,
            bersaglio=target_ref,
            attore_ref=actor_ref,
            cursore=cursor,
            limite=limit,
        )

    @app.get(
        "/api/v1/tenants/{tenant_id}/security/alerts",
        response_model=sicurezza.PaginaAvvisi,
        tags=["sicurezza"],
        operation_id="sicurezza_avvisi_elenco",
        dependencies=[Depends(solo_direzione_consulta)],
        responses=ERRORI_LETTURA,
    )
    async def sicurezza_avvisi_elenco(
        state: Literal["aperto", "risolto"] | None = None,
        cursor: Annotated[str | None, Query(pattern=sicurezza.CURSORE)] = None,
        limit: int = Query(default=50, ge=1, le=sicurezza.LIMITE_PAGINA),
        sessione: realtime.Sessione = identita_tenant,
    ) -> sicurezza.PaginaAvvisi:
        """Avvisi deterministici di sicurezza (solo Direzione), dal piu recente."""
        return await sicurezza_o_503().avvisi(sessione, state, cursor, limit)

    @app.post(
        "/api/v1/tenants/{tenant_id}/security/alerts/{alert_id}/resolve",
        response_model=sicurezza.AvvisoPubblico,
        tags=["sicurezza"],
        operation_id="sicurezza_avviso_risolvi",
        dependencies=[Depends(solo_direzione_risolve)],
        responses=ERRORI_RISOLVI,
    )
    async def sicurezza_avviso_risolvi(
        alert_id: uuid.UUID,
        dati: sicurezza.RisoluzioneAvviso,
        sessione: realtime.Sessione = identita_tenant,
    ) -> sicurezza.AvvisoPubblico:
        """Risolve un avviso aperto con un codice fisso (una volta sola, poi 409). Non toglie alcun blocco
        tecnico, come la limitazione dei tentativi di accesso."""
        return await sicurezza_o_503().risolvi(sessione, alert_id, dati.resolution_code)

    # --- Cancellazione lecita dell'account (W-HIS-002; PER-062/063; DEC-50): solo la Direzione ---

    def cancellazione_o_503() -> cancellazione_account.ServizioCancellazioneAccount:
        if servizio_cancellazione is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_cancellazione

    async def privacy_account(
        sessione: realtime.Sessione,
        account_id: uuid.UUID,
        azione: Literal["anonimizza", "limita"],
        dati: cancellazione_account.RichiestaPrivacyAccount,
        response: Response,
        if_match: str | None,
    ) -> cancellazione_account.EsitoPrivacyAccount:
        servizio = cancellazione_o_503()
        versione = account.versione_da_if_match(if_match)
        funzione = servizio.anonimizza if azione == "anonimizza" else servizio.limita
        esito = await funzione(sessione, account_id, dati, versione)
        response.headers["ETag"] = f'"{esito.version}"'
        if esito.applied:  # dopo il commit: i WebSocket dell'account si chiudono
            try:
                await hub.revoca_account(sessione.tenant_id, account_id)
            except Exception as exc:  # lo stato e gia committato: la risposta non deve fallire
                osservabilita.log().warning("account.revoca_ws_fallita", errore=exc.__class__.__name__)
        return esito

    @app.post(
        "/api/v1/tenants/{tenant_id}/accounts/{account_id}/anonymize",
        response_model=cancellazione_account.EsitoPrivacyAccount,
        tags=["privacy"],
        operation_id="account_anonimizza",
        responses=ERRORI_ACCOUNT,
    )
    async def account_anonimizza(
        account_id: uuid.UUID,
        dati: cancellazione_account.RichiestaPrivacyAccount,
        response: Response,
        if_match: str | None = Header(default=None),
        sessione: realtime.Sessione = identita_tenant,
    ) -> cancellazione_account.EsitoPrivacyAccount:
        """Anonimizza un account in modo irreversibile (DEC-50): username, email e nome non tornano, sessioni
        e dispositivi chiusi, credenziali cancellate; resta l'id opaco. Solo Direzione, mai su se stessa;
        409 con un blocco legale attivo. Ripetuta: 200 con `applied: false`. If-Match obbligatorio."""
        return await privacy_account(sessione, account_id, "anonimizza", dati, response, if_match)

    @app.post(
        "/api/v1/tenants/{tenant_id}/accounts/{account_id}/restrict",
        response_model=cancellazione_account.EsitoPrivacyAccount,
        tags=["privacy"],
        operation_id="account_limita",
        responses=ERRORI_ACCOUNT,
    )
    async def account_limita(
        account_id: uuid.UUID,
        dati: cancellazione_account.RichiestaPrivacyAccount,
        response: Response,
        if_match: str | None = Header(default=None),
        sessione: realtime.Sessione = identita_tenant,
    ) -> cancellazione_account.EsitoPrivacyAccount:
        """Limita il trattamento: accesso bloccato (sospeso, non riattivabile), dati conservati. Solo
        Direzione, mai su se stessa. La revoca della limitazione non e prevista (residuo)."""
        return await privacy_account(sessione, account_id, "limita", dati, response, if_match)

    # --- Strumenti GDPR delegabili (W-SEC-011; HCM-08 API-024; PER-061/062/063; DEC-51) ---

    def esportazione_o_503() -> privacy_export.ServizioEsportazione:
        if servizio_esportazione is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_esportazione

    @app.post(
        "/api/v1/tenants/{tenant_id}/privacy/exports",
        response_model=privacy_export.EsportazioneAccount,
        tags=["privacy"],
        operation_id="privacy_export_crea",
        responses=ERRORI_ACCOUNT,
    )
    async def privacy_export_crea(
        dati: privacy_export.RichiestaEsportazione,
        response: Response,
        sessione: realtime.Sessione = identita_tenant,
    ) -> privacy_export.EsportazioneAccount:
        """Esporta i dati dell'account indicato (Direzione, o Amministrativo con delega privacy sulle sedi
        dell'account). Lo scopo e un codice da elenco chiuso. Il risultato e il corpo della risposta: non si
        salva ne si mette in cache (`no-store`). Mai sul proprio account ne, per l'Amministrativo, su un
        account della Direzione. Ogni esportazione e un evento `privacy.export.account` (alert sulle
        esportazioni ripetute)."""
        esito = await esportazione_o_503().esporta(sessione, dati)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Pragma"] = "no-cache"
        return esito

    @app.post(
        "/api/v1/tenants/{tenant_id}/privacy/actions/preview",
        response_model=cancellazione_account.AnteprimaAzione,
        status_code=status.HTTP_201_CREATED,
        tags=["privacy"],
        operation_id="privacy_azione_anteprima",
        responses=ERRORI_ACCOUNT,
    )
    async def privacy_azione_anteprima(
        dati: cancellazione_account.RichiestaAnteprima,
        response: Response,
        sessione: realtime.Sessione = identita_tenant,
    ) -> cancellazione_account.AnteprimaAzione:
        """Anteprima di un'azione privacy (anonimizza o limita) senza alcun effetto: verifica ruolo, delega,
        sede, blocco legale e la regola DEC-51. Monouso, valida 15 minuti, solo per chi l'ha chiesta."""
        anteprima = await cancellazione_o_503().anteprima(sessione, dati)
        response.headers["Cache-Control"] = "no-store"
        return anteprima

    @app.post(
        "/api/v1/tenants/{tenant_id}/privacy/actions/{preview_id}/confirm",
        response_model=cancellazione_account.EsitoPrivacyAccount,
        tags=["privacy"],
        operation_id="privacy_azione_conferma",
        responses=ERRORI_ACCOUNT,
    )
    async def privacy_azione_conferma(
        preview_id: uuid.UUID,
        response: Response,
        sessione: realtime.Sessione = identita_tenant,
    ) -> cancellazione_account.EsitoPrivacyAccount:
        """Conferma un'anteprima: ricontrolla tutto con lo stato di adesso (una delega revocata nel frattempo
        non produce effetti), la consuma e applica con la stessa funzione della rotta della Direzione.
        Anteprima di un'altra persona o assente: 404; scaduta o gia usata: 409."""
        esito = await cancellazione_o_503().conferma(sessione, preview_id)
        response.headers["ETag"] = f'"{esito.version}"'
        response.headers["Cache-Control"] = "no-store"
        if esito.applied:
            try:
                await hub.revoca_account(sessione.tenant_id, esito.account_id)
            except Exception as exc:  # lo stato e gia committato: la risposta non deve fallire
                osservabilita.log().warning("account.revoca_ws_fallita", errore=exc.__class__.__name__)
        return esito

    # --- Blocco legale di conservazione (W-HIS-003; HCM-08 API-024; DEC-49: solo la Direzione) ---

    def blocco_legale_o_503() -> blocco_legale.ServizioBloccoLegale:
        if servizio_blocco_legale is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_blocco_legale

    # Nessuna dipendenza di ruolo dedicata (la guardia DEC-31 di `test_tenant_percorso` ne ammette un elenco
    # chiuso): il servizio controlla il ruolo come primo atto, prima di ogni lettura. Un corpo o una query
    # malformati restano un 422 che precede il 403 (residuo dichiarato nel README di M03).
    @app.get(
        "/api/v1/tenants/{tenant_id}/retention/legal-holds",
        response_model=blocco_legale.PaginaBlocchiLegali,
        tags=["conservazione"],
        operation_id="blocco_legale_elenco",
        responses=ERRORI_LETTURA,
    )
    async def blocco_legale_elenco(
        state: Literal["attivo", "rilasciato"] | None = None,
        category: conservazione.Categoria | None = None,
        cursor: Annotated[str | None, Query(pattern=sicurezza.CURSORE)] = None,
        limit: int = Query(default=50, ge=1, le=blocco_legale.LIMITE_PAGINA),
        sessione: realtime.Sessione = identita_tenant,
    ) -> blocco_legale.PaginaBlocchiLegali:
        """Blocchi di conservazione della propria azienda (solo Direzione), dal piu recente."""
        return await blocco_legale_o_503().elenca(sessione, state, category, cursor, limit)

    @app.post(
        "/api/v1/tenants/{tenant_id}/retention/legal-holds",
        response_model=blocco_legale.BloccoLegalePubblico,
        status_code=status.HTTP_201_CREATED,
        tags=["conservazione"],
        operation_id="blocco_legale_crea",
        responses=ERRORI_RISOLVI,
    )
    async def blocco_legale_crea(
        dati: blocco_legale.NuovoBloccoLegale, sessione: realtime.Sessione = identita_tenant
    ) -> blocco_legale.BloccoLegalePubblico:
        """Impone un blocco di conservazione su un riferimento (categoria e UUID) con un motivo da elenco
        chiuso. Solo Direzione, non delegabile; con mandato parziale solo su oggetti delle proprie sedi
        (403 altrimenti). Un solo blocco attivo per riferimento (409)."""
        return await blocco_legale_o_503().crea(sessione, dati)

    @app.post(
        "/api/v1/tenants/{tenant_id}/retention/legal-holds/{hold_id}/release",
        response_model=blocco_legale.BloccoLegalePubblico,
        tags=["conservazione"],
        operation_id="blocco_legale_rilascia",
        responses=ERRORI_RISOLVI,
    )
    async def blocco_legale_rilascia(
        hold_id: uuid.UUID,
        dati: blocco_legale.RilascioBloccoLegale | None = None,
        sessione: realtime.Sessione = identita_tenant,
    ) -> blocco_legale.BloccoLegalePubblico:
        """Toglie un blocco (non si cancella: resta come storia). Una volta sola: la seconda e 409. Blocco
        assente, di altra azienda o fuori mandato: 404 uniforme."""
        return await blocco_legale_o_503().rilascia(sessione, hold_id)

    # --- Storico operativo di sede (W-LIF-008; HCM-08 `GET S/operational-history`; PER-028) ---

    def storico_o_503() -> storico.ServizioStorico:
        if servizio_storico is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_storico

    # Come per l'audit: il ruolo si controlla in una dipendenza, prima della validazione della query
    # (l'operatore riceve 403 con audit anche con parametri malformati).
    async def solo_storico_consultabile(sessione: realtime.Sessione = identita_tenant) -> None:
        await storico_o_503().verifica_ruolo(sessione)

    @app.get(
        "/api/v1/tenants/{tenant_id}/operational-history",
        response_model=storico.PaginaStorico,
        tags=["storico"],
        operation_id="storico_operativo_elenco",
        dependencies=[Depends(solo_storico_consultabile)],
        responses=ERRORI_LETTURA,
    )
    async def storico_operativo_elenco(
        da: Annotated[datetime, Query(alias="from")],
        a: Annotated[datetime, Query(alias="to")],
        site_id: uuid.UUID | None = None,
        aggregate_type: storico.TipoAggregato | None = None,
        aggregate_id: uuid.UUID | None = None,
        event_type: Annotated[str | None, Query(pattern=storico.CODICE)] = None,
        actor_ref: uuid.UUID | None = None,
        patient_id: uuid.UUID | None = None,
        operator_id: uuid.UUID | None = None,
        vehicle_id: uuid.UUID | None = None,
        labels: bool = False,
        cursor: Annotated[str | None, Query(pattern=storico.CURSORE)] = None,
        limit: int = Query(default=50, ge=1, le=storico.LIMITE_PAGINA),
        sessione: realtime.Sessione = identita_tenant,
    ) -> storico.PaginaStorico:
        """Storico operativo delle sedi dell'attore (Direzione e Amministrativo; l'Operatore no): periodo
        obbligatorio (massimo 31 giorni), filtri per sede, aggregato, evento, attore, paziente, operatore e
        veicolo, paginazione a chiave. `labels=true` aggiunge i nomi degli id citati (i
        pazienti solo con PER-021).
        Non e l'audit di sicurezza. Una sede fuori ambito non rivela nulla (pagina vuota)."""
        return await storico_o_503().elenco(
            sessione,
            da,
            a,
            sede=site_id,
            tipo_aggregato=aggregate_type,
            aggregato=aggregate_id,
            tipo_evento=event_type,
            attore_ref=actor_ref,
            cursore=cursor,
            limite=limit,
            paziente=patient_id,
            operatore=operator_id,
            veicolo=vehicle_id,
            con_nomi=labels,
        )

    # Rettifica (W-HIS-001; PER-027): l'unica scrittura sullo storico da parte di un utente. Nessuna rotta
    # modifica o cancella un evento. Ruolo controllato prima della validazione del corpo.
    async def solo_rettifica_consentita(sessione: realtime.Sessione = identita_tenant) -> None:
        await storico_o_503().verifica_ruolo_rettifica(sessione)

    @app.post(
        "/api/v1/tenants/{tenant_id}/operational-history/{event_id}/corrections",
        response_model=storico.EventoStoricoPubblico,
        status_code=status.HTTP_201_CREATED,
        tags=["storico"],
        operation_id="storico_operativo_rettifica",
        dependencies=[Depends(solo_rettifica_consentita)],
        responses=ERRORI_RISOLVI,
    )
    async def storico_operativo_rettifica(
        event_id: uuid.UUID,
        dati: storico.RichiestaRettifica,
        sessione: realtime.Sessione = identita_tenant,
    ) -> storico.EventoStoricoPubblico:
        """Rettifica di un evento di una visita: crea un NUOVO evento `rettifica` con codice motivo e stato
        minimo, l'originale resta identico. Direzione e Amministrativo sulla sede dell'evento (chiave
        `operativo.visita.rettificare`); l'Operatore no. Una sola rettifica per evento, mai di una rettifica
        (409). Evento di un'altra azienda o di una sede fuori ambito: 404."""
        return await storico_o_503().rettifica(sessione, event_id, dati)

    # --- Accesso (W-SEC-003; HCM-08 API-006; DEC-35). `POST /auth/login` e la sola rotta con un campo
    # d'azienda (`company_code` nel corpo, risolto lato server). Le altre non hanno parametri d'azienda: la
    # ricavano dalla sfida (titolo opaco emesso e autenticato dal server) o dal ticket.

    def auth_o_503() -> autenticazione.ServizioAutenticazione:
        if servizio_auth is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_auth

    def origine_di(request: Request) -> str:
        return request.client.host if request.client else ""

    def dispositivo_di(request: Request) -> str:
        """Etichetta del dispositivo (W-SEC-006): solo la famiglia del sistema operativo, da un vocabolario
        fisso. Lo User-Agent grezzo non si salva, non si espone e non si scrive nei log."""
        return sessioni.etichetta_dispositivo(request.headers.get("user-agent"))

    def sessione_me(
        request: Request, authorization: Annotated[str | None, Header()] = None
    ) -> realtime.Sessione:
        """Identita delle rotte `/me/*`: solo il ticket (l'azienda e quella del ticket)."""
        sessione = sessione_da_richiesta(request)
        if sessione.account_id is None:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED)
        return sessione

    identita_me = Depends(sessione_me)

    async def chiudi_ws(sessione: realtime.Sessione) -> None:
        """Dopo il commit: la revisione e avanzata, le connessioni aperte dell'account si chiudono. Gli altri
        processi chiudono quelle con la revisione vecchia: chi si ricollega subito non si interrompe."""
        if sessione.account_id is None:
            return
        await asyncio.gather(
            diffondi(
                {"t": str(sessione.tenant_id), "k": "permessi", "a": str(sessione.account_id)},
                "account.revoca_non_diffusa",
            ),
            hub.revoca_account(sessione.tenant_id, sessione.account_id),
        )

    def sessioni_o_503() -> sessioni.ServizioSessioni:
        if servizio_sessioni is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_sessioni

    async def chiudi_ws_locali(
        t: uuid.UUID,
        sessione_id: str | None,
        account_id: uuid.UUID | None,
        tranne: str | None,
        frame: str = realtime.FRAME_REVOCA,
    ) -> None:
        """Chiude i WebSocket di questa replica: una sessione, oppure le altre sessioni di un account."""
        if sessione_id is not None:
            await hub.revoca_sessione(t, sessione_id, frame)
        elif account_id is not None:
            await hub.revoca_account(t, account_id, tranne=tranne)

    async def diffondi_revoca(
        t: uuid.UUID,
        sessione_id: str | None,
        account_id: uuid.UUID | None,
        tranne: str | None,
        frame: str = realtime.FRAME_REVOCA,
    ) -> None:
        """Dopo il commit di una revoca: chiude i socket di questo processo e avvisa gli altri.
        Senza broker restano il ricontrollo periodico del WebSocket e la verifica a ogni richiesta."""
        messaggio = {"t": str(t)}
        if frame == realtime.FRAME_WIPE:
            messaggio["k"] = "wipe"
        if sessione_id is not None:
            messaggio["s"] = sessione_id
        if account_id is not None:
            messaggio["a"] = str(account_id)
        if tranne is not None:
            messaggio["x"] = tranne
        await asyncio.gather(
            diffondi(messaggio, "sessione.revoca_non_diffusa"),
            chiudi_ws_locali(t, sessione_id, account_id, tranne, frame),
        )

    async def azienda_cambiata(t: uuid.UUID, attiva: bool) -> None:
        """Dopo il commit di una disattivazione o riattivazione (W-CFG-009): svuota le cache dell'azienda e
        chiude TUTTI i WebSocket dell'azienda su questa replica e, col broker, sulle altre (`hcm.revoche`,
        solo l'id opaco dell'azienda). Senza broker le altre repliche chiudono al ricontrollo periodico del
        WebSocket (che rilegge stato e revisione dell'azienda): residuo dichiarato (DoR, W-CFG-009)."""
        del attiva  # in entrambi i casi le connessioni aperte non valgono piu (nuova revisione di accesso)
        cache_locale.invalida_tenant(t)
        await asyncio.gather(
            diffondi({"t": str(t), "k": "azienda"}, "azienda.revoca_non_diffusa"), hub.revoca_azienda(t)
        )

    if servizio_piattaforma is not None:
        servizio_piattaforma.dopo_cambio_stato = azienda_cambiata
    if servizio_sessioni is not None:
        servizio_sessioni.notifica = diffondi_revoca
    if servizio_titolo is not None:
        servizio_titolo.notifica = diffondi_revoca

    async def revoca_account_dopo_commit(t: uuid.UUID, account_id: uuid.UUID) -> None:
        """Dopo il commit di un avanzamento di `auth_revision` (reset della password o del TOTP, recupero):
        chiude i WebSocket dell'account su questa replica e sulle altre (`hcm.revoche`). Mai un errore verso
        il chiamante: lo stato e gia committato e ogni richiesta rilegge la revisione."""
        try:
            await diffondi_revoca(t, None, account_id, None)
        except Exception as exc:
            osservabilita.log().warning("account.revoca_ws_fallita", errore=exc.__class__.__name__)

    def esito_pubblico(
        request: Request, response: Response, esito: autenticazione.EsitoAccesso
    ) -> autenticazione.EsitoAccessoPubblico:
        """Client web: ticket e refresh solo nei cookie (mai nel corpo); client Android: nel corpo."""
        web = modalita_web(request)
        t = esito.ticket
        if web and t is not None and t.sessione_id is not None:
            imposta_cookie(
                response, t.valore, t.scade_il, orologio(), t.refresh, t.sessione_scade_il, t.sessione_id
            )
        return esito.pubblico(web)

    def ticket_pubblico(
        request: Request, response: Response, esito: autenticazione.TicketPubblico
    ) -> autenticazione.TicketPubblico:
        """Dopo un'operazione che avanza la revisione: nuovo ticket (nel cookie per il client web)."""
        if con_cookie(request) and esito.ticket is not None:
            imposta_cookie(response, esito.ticket, esito.ticket_expires_at, orologio())
            return autenticazione.TicketPubblico(ticket=None, ticket_expires_at=esito.ticket_expires_at)
        return esito

    @app.post(
        "/api/v1/auth/login",
        response_model=autenticazione.EsitoAccessoPubblico,
        tags=["auth"],
        operation_id="auth_login",
        responses=ERRORI_ACCESSO,
    )
    async def auth_login(
        request: Request, response: Response, dati: autenticazione.RichiestaLogin
    ) -> autenticazione.EsitoAccessoPubblico:
        """Primo passo dell'accesso (DEC-35): codice azienda, username e password. Esito: ticket, oppure la
        sfida `password_change_required` o `totp_required`. Ogni rifiuto (anche azienda ignota o disattivata)
        e lo stesso 401 `credenziali_non_valide`; i tentativi sono limitati (429)."""
        web = modalita_web(request)
        if web:
            controlla_origine(request)
        esito = await auth_o_503().accedi(
            dati.company_code,
            dati.username,
            dati.password,
            origine_di(request),
            "web" if web else "android",
            dispositivo_di(request),
        )
        return esito_pubblico(request, response, esito)

    @app.post(
        "/api/v1/auth/totp/verify",
        response_model=autenticazione.EsitoAccessoPubblico,
        tags=["auth"],
        operation_id="auth_totp_verify",
        responses=ERRORI_ACCESSO,
    )
    async def auth_totp_verify(
        request: Request, response: Response, dati: autenticazione.RichiestaTotp
    ) -> autenticazione.EsitoAccessoPubblico:
        """Secondo passo con la sfida `totp_required`: codice TOTP, sfida monouso a 5 tentativi."""
        web = modalita_web(request)
        if web:
            controlla_origine(request)
        esito = await auth_o_503().verifica_totp(
            dati.challenge,
            dati.code,
            origine_di(request),
            "web" if web else "android",
            dispositivo_di(request),
        )
        return esito_pubblico(request, response, esito)

    @app.post(
        "/api/v1/auth/password/initial-change",
        response_model=autenticazione.EsitoAccessoPubblico,
        tags=["auth"],
        operation_id="auth_password_initial_change",
        responses=ERRORI_ACCESSO,
    )
    async def auth_password_initial_change(
        request: Request, response: Response, dati: autenticazione.RichiestaCambioIniziale
    ) -> autenticazione.EsitoAccessoPubblico:
        """Cambio obbligatorio (primo accesso o reset) con la sfida `password_change_required`; poi, se il
        TOTP e attivo, la sfida `totp_required`."""
        web = modalita_web(request)
        if web:
            controlla_origine(request)
        esito = await auth_o_503().cambio_iniziale(
            dati.challenge, dati.new_password, "web" if web else "android", dispositivo_di(request)
        )
        return esito_pubblico(request, response, esito)

    @app.post(
        "/api/v1/me/password/change",
        response_model=autenticazione.TicketPubblico,
        tags=["auth"],
        operation_id="me_password_change",
        responses=ERRORI_ME,
    )
    async def me_password_change(
        request: Request,
        response: Response,
        dati: autenticazione.RichiestaCambioPassword,
        sessione: realtime.Sessione = identita_me,
    ) -> autenticazione.TicketPubblico:
        """Cambio della propria password: verifica la corrente, applica la politica, revoca le sessioni."""
        esito = await auth_o_503().cambia_password(
            sessione, dati.current_password, dati.new_password, origine_di(request)
        )
        await chiudi_ws(sessione)
        return ticket_pubblico(request, response, esito)

    @app.post(
        "/api/v1/me/totp/setup",
        response_model=autenticazione.ConfigurazioneTotp,
        tags=["auth"],
        operation_id="me_totp_setup",
        responses=ERRORI_ME,
    )
    async def me_totp_setup(sessione: realtime.Sessione = identita_me) -> autenticazione.ConfigurazioneTotp:
        """Segreto e URI di configurazione, mostrati una sola volta; il TOTP non e attivo fino alla prova."""
        return await auth_o_503().totp_setup(sessione)

    @app.post(
        "/api/v1/me/totp/activate",
        response_model=autenticazione.TicketPubblico,
        tags=["auth"],
        operation_id="me_totp_activate",
        responses=ERRORI_ME,
    )
    async def me_totp_activate(
        request: Request,
        response: Response,
        dati: autenticazione.RichiestaTotpAttiva,
        sessione: realtime.Sessione = identita_me,
    ) -> autenticazione.TicketPubblico:
        """Attiva il TOTP con password corrente e prova del primo codice; le altre sessioni cessano."""
        esito = await auth_o_503().totp_attiva(
            sessione, dati.current_password, dati.code, origine_di(request)
        )
        await chiudi_ws(sessione)
        return ticket_pubblico(request, response, esito)

    @app.post(
        "/api/v1/me/totp/disable",
        response_model=autenticazione.TicketPubblico,
        tags=["auth"],
        operation_id="me_totp_disable",
        responses=ERRORI_ME,
    )
    async def me_totp_disable(
        request: Request,
        response: Response,
        dati: autenticazione.RichiestaTotpDisattiva,
        sessione: realtime.Sessione = identita_me,
    ) -> autenticazione.TicketPubblico:
        """Disattiva il proprio TOTP con password corrente e codice valido; le altre sessioni cessano."""
        esito = await auth_o_503().totp_disattiva(
            sessione, dati.current_password, dati.code, origine_di(request)
        )
        await chiudi_ws(sessione)
        return ticket_pubblico(request, response, esito)

    # --- Recupero dell'accesso e verifica dell'email (W-SEC-005; DEC-38). `POST /auth/recovery/start` e, con
    # il login, la sola rotta con un `company_code` nel corpo; `recovery/complete` e `email/verification/*`
    # ricavano l'azienda dal token (MAC verificato prima di ogni contesto) o dal ticket.

    def recupero_o_503() -> recupero.ServizioRecupero:
        if servizio_recupero is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio_recupero

    @app.post(
        "/api/v1/auth/recovery/start",
        response_model=recupero.StatoAccettato,
        status_code=status.HTTP_202_ACCEPTED,
        tags=["auth"],
        operation_id="auth_recovery_start",
        responses=ERRORI_RECUPERO,
    )
    async def auth_recovery_start(
        request: Request, dati: recupero.RichiestaRecuperoAvvio, background: BackgroundTasks
    ) -> recupero.StatoAccettato:
        """«Ho dimenticato la password» (DEC-38): codice azienda ed email. Risposta sempre uguale (202), che
        l'azienda, l'email o l'account esistano o no, siano idonei o no; l'email, se dovuta, parte dopo la
        risposta. L'unico altro esito e il 429 della limitazione (come il login)."""
        servizio = recupero_o_503()
        web = modalita_web(request)
        if web:
            controlla_origine(request)
        invio = await servizio.avvia(
            dati.company_code, dati.email, origine_di(request), "web" if web else "android"
        )
        if invio is not None:
            background.add_task(servizio.consegna, invio)
        return recupero.StatoAccettato(status="accepted")

    @app.post(
        "/api/v1/auth/recovery/complete",
        response_model=recupero.PasswordCambiata,
        tags=["auth"],
        operation_id="auth_recovery_complete",
        responses=ERRORI_RECUPERO,
    )
    async def auth_recovery_complete(
        request: Request, dati: recupero.RichiestaRecuperoCompleta
    ) -> recupero.PasswordCambiata:
        """Nuova password con il link ricevuto per email (e il codice TOTP se attivo). Non apre una sessione:
        l'accesso richiede un login. Le sessioni precedenti dell'account cessano. 401 uniforme per ogni link
        non valido; 422 senza consumare il link se la password o il codice TOTP mancano o non valgono."""
        servizio = recupero_o_503()
        web = modalita_web(request)
        if web:
            controlla_origine(request)
        esito = await servizio.completa(
            dati.token, dati.new_password, dati.totp_code, origine_di(request), "web" if web else "android"
        )
        await revoca_account_dopo_commit(esito.tenant_id, esito.account_id)
        return recupero.PasswordCambiata(status="password_changed")

    @app.post(
        "/api/v1/me/email/verification/start",
        response_model=recupero.StatoAccettato,
        status_code=status.HTTP_202_ACCEPTED,
        tags=["auth"],
        operation_id="me_email_verification_start",
        responses={
            **ERRORI_ME,
            403: {"model": errori.Problema, "description": "Password corrente non valida"},
        },
    )
    async def me_email_verification_start(
        request: Request,
        dati: recupero.RichiestaEmailAvvio,
        background: BackgroundTasks,
        sessione: realtime.Sessione = identita_me,
    ) -> recupero.StatoAccettato:
        """Chiede la verifica di un indirizzo email per il proprio account (serve la password corrente).
        Risposta uguale anche se l'indirizzo e gia di un altro account. Conta solo dopo il link."""
        servizio = recupero_o_503()
        invio = await servizio.avvia_verifica(
            sessione, dati.email, dati.current_password, origine_di(request),
            "web" if modalita_web(request) else "android",
        )  # fmt: skip
        if invio is not None:
            background.add_task(servizio.consegna, invio)
        return recupero.StatoAccettato(status="accepted")

    @app.post(
        "/api/v1/me/email/verification/complete",
        response_model=recupero.EmailVerificata,
        tags=["auth"],
        operation_id="me_email_verification_complete",
        responses=ERRORI_RECUPERO,
    )
    async def me_email_verification_complete(
        request: Request, dati: recupero.RichiestaEmailCompleta, background: BackgroundTasks
    ) -> recupero.EmailVerificata:
        """Conferma l'indirizzo con il link ricevuto per email (basta il token, anche da un altro
        dispositivo). Non cambia la revisione dell'account; i link di recupero pendenti cadono; 409 se
        l'indirizzo e nel frattempo di un altro account."""
        servizio = recupero_o_503()
        web = modalita_web(request)
        if web:
            controlla_origine(request)
        avviso = await servizio.completa_verifica(dati.token, "web" if web else "android")
        if avviso is not None:
            background.add_task(servizio.consegna, avviso)
        return recupero.EmailVerificata(status="verified")

    @app.post(
        "/api/v1/auth/refresh",
        response_model=autenticazione.EsitoAccessoPubblico,
        tags=["auth"],
        operation_id="auth_refresh",
        responses={
            **ERRORI_ACCESSO,
            403: {"model": errori.Problema, "description": "Origin o token CSRF non validi (client web)"},
        },
    )
    async def auth_refresh(
        request: Request, response: Response, dati: sessioni.RichiestaRefresh | None = None
    ) -> autenticazione.EsitoAccessoPubblico:
        """Rinnovo del ticket con rotazione del refresh token (W-SEC-004). Client web: refresh nel cookie
        HttpOnly, Origin e `X-CSRF-Token` obbligatori (403 altrimenti). Client Android: refresh nel corpo.
        Ogni altro rifiuto (token alterato, scaduto, revocato, riusato, account non attivo) e lo stesso 401.
        Il client deve fare un solo rinnovo alla volta: il token precedente vale una volta sola per 60 s."""
        servizio = sessioni_o_503()
        web = modalita_web(request)
        if web:
            token = request.cookies.get(sessioni.COOKIE_REFRESH, "")
            letto = servizio.leggi_refresh(token)
            controlla_origine(request)
            if letto is not None:
                controlla_csrf(request, letto.sessione_id)
        else:
            token = (dati.refresh_token if dati else None) or ""
        t = await servizio.rinnova(token, "web" if web else "android")
        if web:
            imposta_cookie(
                response, t.valore, t.scade_il, orologio(), t.refresh, t.sessione_scade_il, t.sessione_id
            )
        return autenticazione.EsitoAccesso(ticket=t).pubblico(web)

    @app.post(
        "/api/v1/auth/logout",
        status_code=status.HTTP_204_NO_CONTENT,
        tags=["auth"],
        operation_id="auth_logout",
        responses={403: {"model": errori.Problema, "description": "Origin o token CSRF non validi (web)"}},
    )
    async def auth_logout(request: Request, dati: sessioni.RichiestaRefresh | None = None) -> Response:
        """Revoca la sessione corrente (idempotente: 204 anche senza sessione o gia revocata) e, per il client
        web, cancella i cookie. Funziona anche con il ticket scaduto, purche il refresh sia valido."""
        servizio = sessioni_o_503()
        risposta = Response(status_code=status.HTTP_204_NO_CONTENT)
        if modalita_web(request):
            ticket = request.cookies.get(sessioni.COOKIE_ACCESSO, "")
            refresh = request.cookies.get(sessioni.COOKIE_REFRESH, "")
            sessione = autorizzazione.verifica_ticket(ticket) if ticket else None
            letto = servizio.leggi_refresh(refresh) if refresh else None
            sid = (
                identita.id_sessione(sessione)
                if sessione is not None
                else (letto.sessione_id if letto else None)
            )
            if sid is not None:
                controlla_csrf(request, sid)
            if sessione is not None and sessione.account_id is not None:
                await servizio.logout(sessione)
            elif letto is not None:
                await servizio.logout_da_refresh(refresh)
            cancella_cookie(risposta)
            return risposta
        header = request.headers.get("authorization")
        sessione = None
        if header is not None:
            ticket = header.removeprefix("Bearer ").strip()
            sessione = autorizzazione.verifica_ticket(ticket) if ticket else None
        if sessione is not None and sessione.account_id is not None:
            await servizio.logout(sessione)
        elif dati is not None and dati.refresh_token:
            await servizio.logout_da_refresh(dati.refresh_token)
        return risposta

    @app.get(
        "/api/v1/me",
        response_model=sessioni.ProfiloPubblico,
        tags=["auth"],
        operation_id="me_profilo",
        responses={401: ERRORI_ME[401], 503: ERRORI_ME[503]},
    )
    async def me_profilo(sessione: realtime.Sessione = identita_me) -> sessioni.ProfiloPubblico:
        """Chi e l'utente autenticato (letto dal database): ruolo, nome, sedi e sessione corrente."""
        return await sessioni_o_503().profilo(sessione)

    @app.post(
        "/api/v1/me/context",
        response_model=sedi.ContestoPubblico,
        tags=["auth"],
        operation_id="me_contesto_imposta",
        responses={
            401: ERRORI_ME[401],
            403: {"model": errori.Problema, "description": "Solo Direzione e Amministrativo"},
            404: {"model": errori.Problema, "description": "Sede non disponibile (anche di altra azienda)"},
            503: ERRORI_ME[503],
        },
    )
    async def me_contesto_imposta(
        dati: sedi.RichiestaContesto, sessione: realtime.Sessione = identita_me
    ) -> sedi.ContestoPubblico:
        """Seleziona la sede operativa attiva della sessione corrente (hub D/A, REQ-HUB-016). Non amplia i
        permessi: la sede deve stare nell'ambito dell'account; vale solo per questa sessione."""
        return await sedi_o_503().imposta_contesto(sessione, dati.site_id)

    @app.get(
        "/api/v1/me/checklists/daily",
        response_model=checklist.ChecklistDelGiorno,
        tags=["checklist"],
        operation_id="me_checklist_giorno",
        responses={k: v for k, v in ERRORI_CHECKLIST.items() if k in (401, 403, 422, 503)},
    )
    async def me_checklist_giorno(
        service_date: date | None = None, sessione: realtime.Sessione = identita_me
    ) -> checklist.ChecklistDelGiorno:
        """La checklist propria del giorno (predefinito: oggi; da ieri a 7 giorni avanti) per la sede in cui
        l'Operatore lavora: dotazione propria, checklist della sede ed extra, una voce per tipo."""
        return await checklist_o_503().mia_del_giorno(sessione, service_date)

    @app.get(
        "/api/v1/me/visits/{visit_id}",
        response_model=visite.VisMiaDettaglio,
        tags=["visite"],
        operation_id="me_visita_dettaglio",
        responses={
            401: ERRORI_ME[401],
            403: {"model": errori.Problema, "description": "Solo il ruolo Operatore"},
            404: {"model": errori.Problema, "description": "Visita non disponibile (anche se altrui)"},
            503: ERRORI_ME[503],
        },
    )
    async def me_visita_dettaglio(
        visit_id: uuid.UUID, sessione: realtime.Sessione = identita_me
    ) -> visite.VisMiaDettaglio:
        """Dettaglio operativo della visita per l'Operatore ASSEGNATO nella revisione corrente (PER-033); ogni
        altro caso e un 404 uniforme. Nessuna nota interna, nessun margine. `actions`: cio che si puo
        registrare adesso."""
        return await visite_o_503().mia(sessione, visit_id)

    @app.get(
        "/api/v1/me/agenda",
        response_model=agenda.AgeAgenda,
        tags=["visite"],
        operation_id="me_agenda",
        responses={
            401: ERRORI_ME[401],
            403: {"model": errori.Problema, "description": "Solo il ruolo Operatore"},
            422: ERRORI_ME[422],
            503: ERRORI_ME[503],
        },
    )
    async def me_agenda(
        da: Annotated[date, Query(alias="from")],
        a: Annotated[date, Query(alias="to")],
        keep: Annotated[bool, Query(description="Il telefono conserva questa risposta")] = False,
        known_as_of: Annotated[
            AwareDatetime | None,
            Query(description="`as_of` dell'ultima agenda che il telefono ha conservato"),
        ] = None,
        sessione: realtime.Sessione = identita_me,
    ) -> agenda.AgeAgenda:
        """Le visite confermate assegnate all'Operatore, giorni locali compresi: al piu 42 giorni per volta,
        da 31 giorni fa a 90 giorni avanti. Una visita confermata compare subito. Con `keep`
        l'ufficio sa che cosa e arrivato al telefono: lo conferma `known_as_of` nella richiesta dopo."""
        return await agenda_o_503().agenda(sessione, da, a, keep, known_as_of)

    ERRORI_OPERATORE: dict[int | str, dict[str, Any]] = {
        401: ERRORI_ME[401],
        403: {"model": errori.Problema, "description": "Solo il ruolo Operatore"},
        422: ERRORI_ME[422],
        503: ERRORI_ME[503],
    }

    @app.get(
        "/api/v1/me/notifications",
        response_model=notifiche.NotMiei,
        tags=["avvisi"],
        operation_id="me_avvisi",
        responses=ERRORI_OPERATORE,
    )
    async def me_avvisi(sessione: realtime.Sessione = identita_me) -> notifiche.NotMiei:
        """Gli avvisi dell'Operatore degli ultimi 14 giorni: nessun nome e nessun indirizzo. `on_shift` dice
        se l'app puo richiamare l'attenzione adesso."""
        return await notifiche_o_503().miei(sessione)

    @app.post(
        "/api/v1/me/notifications/{notification_id}/read",
        status_code=status.HTTP_204_NO_CONTENT,
        tags=["avvisi"],
        operation_id="me_avviso_letto",
        responses={
            **ERRORI_OPERATORE,
            404: {"model": errori.Problema, "description": "Avviso non disponibile (anche se altrui)"},
        },
    )
    async def me_avviso_letto(
        notification_id: uuid.UUID, dati: notifiche.NotLetto, sessione: realtime.Sessione = identita_me
    ) -> None:
        """Letto fino a `last_at`: una novita arrivata dopo resta da leggere."""
        await notifiche_o_503().mio_letto(sessione, notification_id, dati)

    ERRORI_CONVERSAZIONE: dict[int | str, dict[str, Any]] = {
        **ERRORI_OPERATORE,
        404: {"model": errori.Problema, "description": "Conversazione non disponibile (anche se altrui)"},
    }

    @app.get(
        "/api/v1/me/conversations",
        response_model=messaggi.MesMie,
        tags=["messaggi"],
        operation_id="me_conversazioni",
        responses=ERRORI_OPERATORE,
    )
    async def me_conversazioni(sessione: realtime.Sessione = identita_me) -> messaggi.MesMie:
        """Le conversazioni dell'Operatore nella sede in cui lavora ADESSO e a chi puo scrivere. Si scrive
        con il comando `chat.message_sent` di `POST /me/sync/commands`."""
        return await messaggi_o_503().mie(sessione)

    @app.get(
        "/api/v1/me/conversations/{conversation_id}/messages",
        response_model=messaggi.MesPagina,
        tags=["messaggi"],
        operation_id="me_conversazione",
        responses=ERRORI_CONVERSAZIONE,
    )
    async def me_conversazione(
        conversation_id: uuid.UUID, before: PrimaDi = None, sessione: realtime.Sessione = identita_me
    ) -> messaggi.MesPagina:
        """Gli ultimi 50 messaggi, o i 50 prima di `before`."""
        return await messaggi_o_503().mia(sessione, conversation_id, before)

    @app.post(
        "/api/v1/me/conversations/{conversation_id}/read-cursor",
        status_code=status.HTTP_204_NO_CONTENT,
        tags=["messaggi"],
        operation_id="me_conversazione_letta",
        responses=ERRORI_CONVERSAZIONE,
    )
    async def me_conversazione_letta(
        conversation_id: uuid.UUID, dati: messaggi.MesLetto, sessione: realtime.Sessione = identita_me
    ) -> None:
        """Letti fino a `last_seen_sequence`. Non e una conferma di aver capito."""
        await messaggi_o_503().mia_letta(sessione, conversation_id, dati)

    @app.get(
        "/api/v1/me/chat/search",
        response_model=ricerca_comunicazioni.CerPagina,
        tags=["messaggi"],
        operation_id="me_messaggi_cerca",
        responses=ERRORI_OPERATORE,
    )
    async def me_messaggi_cerca(
        q: ParoleCercate = "",
        kind: DoveCercare = None,
        da: GiornoDa = None,
        a: GiornoA = None,
        attachment: ricerca_comunicazioni.Allegato | None = None,
        urgent: ricerca_comunicazioni.Urgente | None = None,
        cursor: CursoreRicerca = None,
        sessione: realtime.Sessione = identita_me,
    ) -> ricerca_comunicazioni.CerPagina:
        """La stessa ricerca nelle conversazioni dell'Operatore e negli annunci della sede in cui lavora
        ADESSO. Degli annunci solo l'inizio: il testo si legge aprendoli."""
        filtri = ricerca_comunicazioni.CerFiltri(q, kind, None, da, a, attachment, urgent, cursor)
        return await ricerca_o_503().cerca_mie(sessione, filtri)

    ERRORI_FILE: dict[int | str, dict[str, Any]] = {
        **ERRORI_OPERATORE,
        404: {"model": errori.Problema, "description": "File non disponibile (anche se altrui)"},
    }

    @app.post(
        "/api/v1/me/files",
        response_model=allegati_messaggi.FilCaricato,
        tags=["messaggi"],
        operation_id="me_file_carica",
        responses={
            **ERRORI_OPERATORE,
            400: {"model": errori.Problema, "description": "Invio interrotto"},
            409: {"model": errori.Problema, "description": "Stesso id con dati diversi, o troppi file"},
        },
        openapi_extra=CORPO_FILE,
    )
    async def me_file_carica(
        request: Request,
        background: BackgroundTasks,
        client_file_id: uuid.UUID,
        nome: NomeFile,
        sessione: realtime.Sessione = identita_me,
    ) -> allegati_messaggi.FilCaricato:
        """Carica un file da allegare a un messaggio, prima di mandarlo con `chat.message_sent`. Stesse regole
        della rotta di sede."""
        file = await file_ricevuto(request, nome)
        x = await file_o_503().carica_mio(sessione, client_file_id, file)
        background.add_task(file_o_503().pulisci_in_sottofondo, sessione)
        return x

    @app.post(
        "/api/v1/me/files/{client_file_id}/check",
        response_model=allegati_messaggi.FilCaricato,
        tags=["messaggi"],
        operation_id="me_file_controlla",
        responses=ERRORI_FILE,
    )
    async def me_file_controlla(
        client_file_id: uuid.UUID, sessione: realtime.Sessione = identita_me
    ) -> allegati_messaggi.FilCaricato:
        """A che punto e un proprio file. 404: va mandato."""
        return await file_o_503().controlla_mio(sessione, client_file_id)

    @app.get(
        "/api/v1/me/files/{file_id}/content",
        response_class=Response,
        tags=["messaggi"],
        operation_id="me_file_apri",
        responses={**CONTENUTO_FILE, **ERRORI_FILE},
    )
    async def me_file_apri(
        file_id: uuid.UUID, background: BackgroundTasks, sessione: realtime.Sessione = identita_me
    ) -> Response:
        """Il contenuto, se il messaggio o l'annuncio si puo leggere ADESSO."""
        x = await file_o_503().apri_mio(sessione, file_id)
        background.add_task(file_o_503().pulisci_in_sottofondo, sessione)
        return risposta_file(x)

    ERRORI_ANNUNCIO: dict[int | str, dict[str, Any]] = {
        **ERRORI_OPERATORE,
        404: {
            "model": errori.Problema,
            "description": "Annuncio non disponibile (anche se di un'altra sede)",
        },
    }

    @app.get(
        "/api/v1/me/announcements",
        response_model=annunci.AnnMiei,
        tags=["annunci"],
        operation_id="me_annunci",
        responses=ERRORI_OPERATORE,
    )
    async def me_annunci(
        state: annunci.Stato = "attivi",
        before: AnnunciPrima = None,
        sessione: realtime.Sessione = identita_me,
    ) -> annunci.AnnMiei:
        """Gli annunci della sede in cui l'Operatore lavora ADESSO: tutti quelli attivi, o quelli archiviati
        a pagine di 20. Sola lettura: non si risponde."""
        return await annunci_o_503().miei(sessione, state, before)

    @app.get(
        "/api/v1/me/announcements/{announcement_id}",
        response_model=annunci.AnnMioTesto,
        tags=["annunci"],
        operation_id="me_annuncio",
        responses=ERRORI_ANNUNCIO,
    )
    async def me_annuncio(
        announcement_id: uuid.UUID, sessione: realtime.Sessione = identita_me
    ) -> annunci.AnnMioTesto:
        """Il testo intero. Non lo segna come aperto."""
        return await annunci_o_503().mio(sessione, announcement_id)

    @app.post(
        "/api/v1/me/announcements/{announcement_id}/view",
        status_code=status.HTTP_204_NO_CONTENT,
        tags=["annunci"],
        operation_id="me_annuncio_aperto",
        responses=ERRORI_ANNUNCIO,
    )
    async def me_annuncio_aperto(
        announcement_id: uuid.UUID, dati: annunci.AnnAperto, sessione: realtime.Sessione = identita_me
    ) -> None:
        """L'Operatore ha aperto l'annuncio, anche senza rete. Conta la prima volta, una sola per persona.
        Non e una conferma di aver capito."""
        await annunci_o_503().aperto(sessione, announcement_id, dati)

    @app.get(
        "/api/v1/me/profile",
        response_model=profilo.ProProfilo,
        tags=["profilo"],
        operation_id="me_profilo_operatore",
        responses=ERRORI_OPERATORE,
    )
    async def me_profilo_operatore(sessione: realtime.Sessione = identita_me) -> profilo.ProProfilo:
        """Nome, codice, qualifiche, sede principale e di adesso, trasferimenti in corso o in arrivo."""
        return await profilo_o_503().profilo(sessione)

    @app.get(
        "/api/v1/me/shifts",
        response_model=profilo.ProTurni,
        tags=["profilo"],
        operation_id="me_turni",
        responses=ERRORI_OPERATORE,
    )
    async def me_turni(
        da: Annotated[date, Query(alias="from")],
        a: Annotated[date, Query(alias="to")],
        sessione: realtime.Sessione = identita_me,
    ) -> profilo.ProTurni:
        """I turni di chi chiede, al piu 42 giorni per volta, e quando risulta assente (mai perche)."""
        return await profilo_o_503().turni(sessione, da, a)

    @app.post(
        "/api/v1/me/visits/{visit_id}/events",
        response_model=agenda.AgeEsito,
        tags=["visite"],
        operation_id="me_visita_registra",
        responses={
            401: ERRORI_ME[401],
            403: {"model": errori.Problema, "description": "Solo il ruolo Operatore"},
            404: {"model": errori.Problema, "description": "Visita non disponibile (anche se altrui)"},
            409: {"model": errori.Problema, "description": "Stato della visita incompatibile con l'azione"},
            422: ERRORI_ME[422],
            503: ERRORI_ME[503],
        },
    )
    async def me_visita_registra(
        visit_id: uuid.UUID, dati: agenda.AgeEvento, sessione: realtime.Sessione = identita_me
    ) -> agenda.AgeEsito:
        """Arrivo, inizio, fine, interruzione o visita non eseguita (PER-034), per tutta la squadra. L'ora e
        quella del server. Idempotente per `client_event_id`. 409: `visita_cambiata`, `azione_non_ammessa`,
        `giro_non_partito`, `registrazione_scaduta`, `altra_visita_aperta`, `evento_duplicato`."""
        return await agenda_o_503().registra(sessione, visit_id, dati)

    @app.post(
        "/api/v1/me/visits/{visit_id}/detail-opened",
        status_code=status.HTTP_204_NO_CONTENT,
        tags=["visite"],
        operation_id="me_visita_aperta",
        responses={
            401: ERRORI_ME[401],
            403: {"model": errori.Problema, "description": "Solo il ruolo Operatore"},
            404: {"model": errori.Problema, "description": "Visita non disponibile (anche se altrui)"},
            409: {"model": errori.Problema, "description": "La visita e cambiata ancora"},
            422: ERRORI_ME[422],
            503: ERRORI_ME[503],
        },
    )
    async def me_visita_aperta(
        visit_id: uuid.UUID, dati: agenda.AgeAperto, sessione: realtime.Sessione = identita_me
    ) -> Response:
        """L'operatore ha aperto il dettaglio mostrato (`revision`): la visita non e piu «modificata» per lui.
        Cambiata ancora nel frattempo: 409 `visita_cambiata`, il segno resta."""
        await agenda_o_503().aperta(sessione, visit_id, dati)
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @app.post(
        "/api/v1/me/sync/commands",
        response_model=sincronizzazione.SincRisposta,
        tags=["offline"],
        operation_id="me_sync_comandi",
        responses={
            401: ERRORI_ME[401],
            403: {"model": errori.Problema, "description": "Solo il ruolo Operatore"},
            409: {"model": errori.Problema, "description": "Serve prima l'handshake da questo telefono"},
            422: ERRORI_ME[422],
            503: ERRORI_ME[503],
        },
    )
    async def me_sync_comandi(
        dati: sincronizzazione.SincInvio, sessione: realtime.Sessione = identita_me
    ) -> sincronizzazione.SincRisposta:
        """Registrazioni fatte sul telefono, con o senza rete, nell'ordine in cui sono avvenute: un esito per
        ognuna. Idempotente per `client_event_id`. Cio che non si puo applicare resta conservato per l'ufficio
        (`conflict`): la visita non cambia da sola."""
        return await sincronizzazione_o_503().invia(sessione, dati)

    @app.post(
        "/api/v1/me/checklists/{checklist_id}/events",
        response_model=checklist.EsitoSpunta,
        tags=["checklist"],
        operation_id="me_checklist_spunta",
        responses=ERRORI_CHECKLIST,
    )
    async def me_checklist_spunta(
        checklist_id: uuid.UUID, dati: checklist.NuovaSpunta, sessione: realtime.Sessione = identita_me
    ) -> checklist.EsitoSpunta:
        """Spunta di una voce: disponibile o non disponibile (la mancanza e segnalata all'Amministrativo
        negli esiti della sede). Idempotente per `client_event_id`; `item_revision` diversa: 409
        `voce_cambiata`; voce non piu pertinente: 409 `voce_non_pertinente`."""
        return await checklist_o_503().spunta(sessione, checklist_id, dati)

    @app.post(
        "/api/v1/me/sync/handshake",
        response_model=titolo_offline.EsitoHandshake,
        tags=["offline"],
        operation_id="me_sync_handshake",
        responses={
            401: ERRORI_ME[401],
            403: {"model": errori.Problema, "description": "Solo il ruolo Operatore con il client Android"},
            404: {"model": errori.Problema, "description": "Titolo non disponibile (anche se altrui)"},
            503: ERRORI_ME[503],
        },
    )
    async def me_sync_handshake(
        dati: titolo_offline.RichiestaHandshake, sessione: realtime.Sessione = identita_me
    ) -> titolo_offline.EsitoHandshake:
        """Handshake di sincronizzazione (O, Android): stato del titolo offline presentato e nuovi titoli,
        uno per sede nell'ambito, solo se sessione, account, azienda e dispositivo sono validi. Un titolo
        scaduto o revocato non si riattiva mai: ne nasce uno nuovo. L'azienda e quella della sessione."""
        return await titolo_o_503().handshake(sessione, dati)

    @app.post(
        "/api/v1/me/sync/wipe-ack",
        response_model=titolo_offline.EsitoConfermaWipe,
        tags=["offline"],
        operation_id="me_sync_wipe_conferma",
        responses={
            401: ERRORI_ME[401],
            403: {"model": errori.Problema, "description": "Solo il ruolo Operatore"},
            404: {"model": errori.Problema, "description": "Dispositivo non disponibile (anche se altrui)"},
            409: {"model": errori.Problema, "description": "Wipe non richiesto o non ancora consegnato"},
            422: ERRORI_ME[422],
            503: ERRORI_ME[503],
        },
    )
    async def me_sync_wipe_conferma(
        dati: titolo_offline.RichiestaConfermaWipe, sessione: realtime.Sessione = identita_me
    ) -> titolo_offline.EsitoConfermaWipe:
        """Conferma della cancellazione remota (DEC-43): solo la sessione legata al dispositivo con wipe
        consegnato. L'esito (`completo` o `parziale_pendenti` con il numero di attivita in attesa) e
        dichiarato dal dispositivo. Poi si chiudono le sessioni legate. Ripetuta: 200 con la prima."""
        return await titolo_o_503().conferma_wipe(sessione, dati)

    @app.get(
        "/api/v1/me/sessions",
        response_model=sessioni.ElencoSessioni,
        tags=["auth"],
        operation_id="me_sessioni",
        responses={401: ERRORI_ME[401], 503: ERRORI_ME[503]},
    )
    async def me_sessioni(sessione: realtime.Sessione = identita_me) -> sessioni.ElencoSessioni:
        """Le proprie sessioni attive (mai quelle di altri account), senza segreti."""
        return await sessioni_o_503().elenco(sessione)

    @app.post(
        "/api/v1/me/sessions/revoke-others",
        response_model=sessioni.Revocate,
        tags=["auth"],
        operation_id="me_sessioni_revoca_altre",
        responses={401: ERRORI_ME[401], 503: ERRORI_ME[503]},
    )
    async def me_sessioni_revoca_altre(sessione: realtime.Sessione = identita_me) -> sessioni.Revocate:
        """Revoca tutte le proprie sessioni tranne quella corrente."""
        return await sessioni_o_503().revoca_altre(sessione)

    @app.delete(
        "/api/v1/me/sessions/{session_id}",
        status_code=status.HTTP_204_NO_CONTENT,
        tags=["auth"],
        operation_id="me_sessione_revoca",
        responses={
            401: ERRORI_ME[401],
            404: {"model": errori.Problema, "description": "Sessione non disponibile (anche se altrui)"},
            503: ERRORI_ME[503],
        },
    )
    async def me_sessione_revoca(
        session_id: uuid.UUID, sessione: realtime.Sessione = identita_me
    ) -> Response:
        """Revoca una propria sessione. Sessione di un altro account, inesistente o gia chiusa: stesso 404."""
        await sessioni_o_503().revoca_una(sessione, session_id)
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    async def sorveglia_sessione(sessione: realtime.Sessione) -> None:
        """Rilegge la sessione dal database a intervalli: se non vale piu (revocata, scaduta in assoluto,
        revisione cambiata, account non attivo) o non si riesce a verificarla, chiude i suoi socket. Se vale,
        toglie gli ambiti che l'account non ha piu: cosi una riduzione arriva anche se il broker era fermo."""
        while True:
            await asyncio.sleep(realtime.INTERVALLO_RICONTROLLO)
            try:
                attore = await attore_attuale(sessione)
                valida = sessione.account_id is None or attore is not None
            except identita.SessioneLimitata:  # DEC-43: non e un guasto di verifica, e un wipe richiesto
                await hub.revoca_sessione(sessione.tenant_id, sessione.id, realtime.FRAME_WIPE)
                return
            except Exception as exc:
                osservabilita.log().warning("ws.ricontrollo_fallito", errore=exc.__class__.__name__)
                valida = False  # fail closed
            if not valida:
                await hub.revoca_sessione(sessione.tenant_id, sessione.id)
                return
            if attore is not None:
                await hub.rivaluta_account(
                    sessione.tenant_id,
                    attore.account_id,
                    functools.partial(permessi.ambito_consentito, attore),
                    attore.revisione,
                    sessione.id,
                )

    @app.websocket("/api/v1/ws")
    async def ws(websocket: WebSocket) -> None:
        """WebSocket (HCM-08 API-023), legato alla sessione (W-SEC-004). Mai il ticket nell'URL (1008).
        Web: cookie `__Host-hcm_at` con Origin obbligatorio e in lista. Android: intestazione Authorization.
        La sessione si rilegge dal database ogni 60 s: revoca, scadenza assoluta o revisione chiudono il
        socket (1008)."""
        origine = websocket.headers.get("origin")
        header = websocket.headers.get("authorization")
        if "ticket" in websocket.query_params:
            await websocket.close(code=1008)
            return
        if header is not None:
            ticket = header.removeprefix("Bearer ").strip()
        else:
            ticket = websocket.cookies.get(sessioni.COOKIE_ACCESSO, "")
            if ticket and origine is None:  # cookie senza Origin: richiesta non del nostro browser
                await websocket.close(code=1008)
                return
        sessione = autorizzazione.verifica_ticket(ticket) if ticket else None
        if (origine is not None and origine not in settings.origini_ws) or sessione is None:
            await websocket.close(code=1008)
            return
        attore_ws: identita.Attore | None = None
        try:
            if sessione.account_id is not None:
                attore_ws = await attore_attuale(sessione)
                if attore_ws is None:
                    await websocket.close(code=1008)
                    return
        except identita.SessioneLimitata:  # DEC-43: una sessione limitata dal wipe non apre WebSocket
            await websocket.close(code=1008)
            return
        await websocket.accept()
        c = hub.aggiungi(websocket, sessione, asyncio.current_task())
        if attore_ws is not None and attore_ws.confine is not None and sessione.account_id is not None:
            # W-STA-002: confine di sede
            pianifica_confine(sessione.tenant_id, sessione.account_id, attore_ws.confine)
        sorvegliante = asyncio.create_task(sorveglia_sessione(sessione))
        try:
            while True:
                msg = await websocket.receive_json()
                ambito = str(msg.get("ambito", ""))[:64]
                if msg.get("tipo") == "unsubscribe":
                    c.ambiti.pop(ambito, None)
                    continue
                if msg.get("tipo") != "subscribe" or not await ambito_ammesso(sessione, ambito):
                    await websocket.send_json({"kind": "error", "codice": "sottoscrizione_rifiutata"})
                    continue
                dopo = msg.get("dopo")
                async with c.lock:  # gli eventi in diretta aspettano la fine del recupero
                    # I2: nuova verifica sotto il lock, subito prima di aggiungere. `rivaluta_account` ha lo
                    # stesso lock dopo il commit di una riduzione: o questa verifica vede la riduzione, o la
                    # rivalutazione vede l'ambito appena aggiunto (nessuna finestra fra le due).
                    if not await ambito_ammesso(sessione, ambito):
                        await websocket.send_json({"kind": "error", "codice": "sottoscrizione_rifiutata"})
                        continue
                    c.ambiti[ambito] = int(dopo) if isinstance(dopo, int) and dopo >= 0 else 0
                    await websocket.send_json({"kind": "subscribed", "ambito": ambito})
                    if isinstance(dopo, int) and engine is not None:
                        lista = await realtime.eventi_dopo(
                            engine, sessione.tenant_id, ambito, c.ambiti[ambito]
                        )
                        for e in lista:
                            await hub.invia(c, e)
                        if len(lista) >= realtime.LIMITE_RECUPERO:
                            await websocket.send_json({"kind": "resync_required", "ambito": ambito})
        except WebSocketDisconnect:
            pass
        except asyncio.CancelledError:
            if not c.staccata:  # staccata dall'hub: la connessione si chiude qui, senza errore
                raise
        except identita.SessioneLimitata:  # il wipe e stato chiesto a socket aperto
            await hub.revoca_sessione(sessione.tenant_id, sessione.id, realtime.FRAME_WIPE)
        finally:
            sorvegliante.cancel()
            hub.rimuovi(c)

    return app
