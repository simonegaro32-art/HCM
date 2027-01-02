"""Parole delle esportazioni operative (W-HUB-013): nei file non compaiono codici. Gli eventi dello storico si chiamano come nell'hub
(`frontend/src/hub/testi.ts`): una prova confronta i due elenchi."""

# ruff: noqa: E501 (testo lungo)
from __future__ import annotations

EVENTI: dict[str, str] = {
    "visita.confermata": "Visita confermata",
    "visita.modificata": "Visita modificata",
    "visita.operatori_cambiati": "Operatori cambiati",
    "visita.cambio_mezzo_approvato": "Cambio di veicolo approvato",
    "visita.fattibilita_cambiata": "Fattibilità cambiata",
    "visita.annullata": "Visita annullata",
    "visita.giro_aggiornato": "Giro aggiornato: stesso orario e stessa squadra, cambiano i tragitti",
    "visita.ritardo_approvato": "Ritardo per un'urgenza, approvato col paziente",
    "visita.orari_effettivi": "Orari effettivi registrati",
    "visita.arrivo_registrato": "Squadra arrivata dal paziente",
    "visita.iniziata": "Visita iniziata",
    "visita.completata": "Visita completata",
    "visita.interrotta": "Visita interrotta",
    "visita.non_eseguita": "Visita non eseguita",
    "visita.nota_cambiata": "Nota o istruzioni cambiate",
    "visita.recupero_chiesto": "Recupero in giornata chiesto",
    "visita.orari_rettificati": "Orari veri corretti dall'ufficio",
    "visita.riaperta": "Visita riaperta dall'ufficio",
    "visita.in_attesa_comunicazione": "In attesa: l'operatore di prima va avvisato",
    "visita.avviso_ricevuto": "Il telefono dell'operatore di prima ha ricevuto la modifica",
    "visita.comunicazione_verificata": "Operatore di prima avvisato dall'ufficio",
    "rettifica": "Rettifica",
    "richiesta.creata": "Richiesta creata",
    "richiesta.priorita_modificata": "Priorità della richiesta cambiata",
    "richiesta.scadenza_modificata": "Scadenza della richiesta cambiata",
    "richiesta.da_pianificare": "Richiesta inviata alla pianificazione",
    "richiesta.visite_confermate": "Visite confermate per la richiesta",
    "richiesta.trasferita": "Richiesta trasferita",
    "richiesta.arrivata": "Richiesta arrivata da un'altra sede",
    "richiesta.presa_in_carico": "Richiesta presa in carico",
    "richiesta.occorrenza_modificata": "Occorrenza spostata",
    "richiesta.recupero_chiesto": "Recupero in giornata aggiunto alla richiesta",
    "richiesta.occorrenza_annullata": "Occorrenza annullata",
    "richiesta.ricorrenza_modificata": "Ricorrenza cambiata",
    "richiesta.ricorrenza_terminata": "Ricorrenza terminata",
    "paziente.creato": "Paziente creato",
    "paziente.anagrafica_modificata": "Anagrafica del paziente modificata",
    "paziente.domicilio_registrato": "Domicilio del paziente registrato",
    "account.permessi_modificati": "Permessi di un account modificati",
}
MOTIVI: dict[str, str] = {
    "richiesta_paziente": "Lo chiede il paziente",
    "indisponibilita_risorsa": "Operatore o veicolo non disponibile",
    "esigenza_operativa": "Esigenza organizzativa",
    "correzione_dati": "Correzione di un dato sbagliato",
    "errore_inserimento": "Inserita per errore",
    "decisione_aziendale": "Decisione dell'azienda",
    "ricorrenza_modificata": "Sostituita da una modifica della ricorrenza",
    "competenza_territoriale": "La zona è di un'altra sede",
    "carico_di_lavoro": "Troppo lavoro in questa sede",
    "errore_di_sede": "Inserita nella sede sbagliata",
    "orario_sbagliato": "Orario registrato sbagliato",
    "registrata_tardi": "Registrata in ritardo",
    "segnalata_da_operatore": "Segnalato dall'operatore",
    "chiusa_per_errore": "Chiusa per errore",
    "visita_non_finita": "La visita non era finita",
    "paziente_assente": "Paziente assente",
    "contatto_non_riuscito": "Contatto non riuscito",
    "paziente_rifiuta": "Il paziente ha rifiutato",
    "accesso_impossibile": "Impossibile entrare",
    "attrezzatura_mancante": "Attrezzatura mancante",
    "paziente": "Causa legata al paziente",
    "attrezzatura": "Problema con l'attrezzatura",
    "operatore": "Problema di un operatore",
    "ambiente": "Problema nell'ambiente",
    "altro": "Altro",
}
MOTIVO_IGNOTO = "Motivo registrato"
OGGETTI = {"visita": "una visita", "richiesta": "una richiesta", "paziente": "un paziente", "account_permessi": "un account"}  # fmt: skip
STATI_VISITA = {
    "da_eseguire": "Da eseguire",
    "arrivata": "Squadra arrivata",
    "in_corso": "In corso",
    "completata": "Completata",
    "interrotta": "Interrotta",
    "non_eseguita": "Non eseguita",
    "annullata": "Annullata",
}
PRIORITA = {"ordinaria": "Ordinaria", "urgente": "Urgente"}
STATI = {"attivo": "Attivo", "non_attivo": "Non attivo"}
FERMI = {"manutenzione": "Manutenzione", "guasto": "Guasto", "preparazione": "Preparazione", "altro": "Altro"}
CANALI = {"sede": "Canale di sede", "annuncio": "Annuncio"}
URGENZE = {"in_attesa": "In attesa", "in_carico": "In carico", "risolta": "Risolta"}


def evento(tipo: str, oggetto: str) -> str:
    return EVENTI.get(tipo) or f"Altro evento su {OGGETTI.get(oggetto, 'un elemento')}"
