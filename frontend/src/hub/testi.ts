// Testi dell'hub: italiano semplice, senza codici tecnici. Un evento o un campo che non conosciamo si dice «non previsto»,
// non si mostra il codice.
import { FATTIBILITA, testoCausa } from "../conflitti/testi";
import type { Problema } from "../operatori/api";
import { MOTIVI } from "../richieste/modTesti";
import { dataIt, testoPriorita, testoStato } from "../richieste/testi";
import { MOTIVI_ANNULLA, MOTIVI_TRASFERISCI } from "../richieste/varTesti";
import { quandoSede } from "../trasferimenti/ora";
import type { Canale, MotivoRettifica, MotivoRiapertura, Riquadro, Visita, VisitaDettaglio } from "./api";
import type { Colonna } from "./vista";

const PER_CODICE: Record<string, string> = {
  limite_raggiunto: "hai raggiunto il numero massimo. Elimina qualcosa che non ti serve più e riprova.",
  vista_nome_usato: "hai già una vista con questo nome. Scegline un altro.",
  visita_non_recuperabile: "si recupera solo una visita non eseguita, e solo nello stesso giorno. Chiudi e riapri la visita.",
  recupero_troppo_tardi: "la visita non sta più nel resto della giornata. Crea una nuova richiesta per un altro giorno.",
  bozza_gia_presente: "hai già una bozza per questa visita.",
  visita_non_completata: "si può fare solo su una visita completata. Chiudi e riapri la visita.",
  esecuzione_cambiata: "intanto gli orari della visita sono cambiati. Chiudi e riapri la visita, poi controlla di nuovo.",
  riapertura_scaduta: "il giro è finito da troppo tempo per riaprire la visita. Puoi ancora correggere gli orari.",
  squadra_gia_oltre: "la squadra è già andata a un'altra visita. Puoi correggere gli orari di questa.",
  risorse_non_disponibili: "una persona della squadra o il veicolo non è più disponibile. Puoi correggere gli orari.",
  passaggio_gia_chiuso: "non c'è più niente da comunicare a questo operatore. Chiudi e riapri la visita.",
  registrazione_da_controllare: "l'operatore di prima ha registrato qualcosa su questa visita. Guarda prima le registrazioni dal telefono nei conflitti operativi.",
};
export function testoErroreHub(p: Problema, azione: string): string {
  if (p.stato === 403) return "Errore: il tuo accesso non consente questa operazione su questa sede.";
  const t = PER_CODICE[p.code];
  if (t) return `Errore: ${t}`;
  if (p.stato === 412 || p.stato === 428) return "Errore: è cambiato in un'altra finestra. Ricarica e riprova.";
  if (p.stato === 404) return "Errore: non è più disponibile in questa sede.";
  if (p.stato === 409) return "Errore: lo stato è cambiato nel frattempo. Ricarica e riprova.";
  if (p.stato === 422) return "Errore: i dati inseriti non sono validi. Controllali e riprova.";
  if (p.stato === 503) return `Errore: il servizio non è disponibile. ${azione} non è stato eseguito: riprova tra poco.`;
  return `Errore: ${azione} non è riuscito. Riprova.`;
}

export const RIQUADRI: Record<Riquadro["panel"], string> = {
  riepilogo: "Riepilogo di oggi", visite: "Visite di oggi", da_pianificare: "Da pianificare", operatori: "Operatori in turno oggi", veicoli: "Veicoli della sede", bozze: "Le tue bozze",
};
export const COLONNE: Record<Colonna, string> = {
  inizio: "Data e ora", durata: "Durata (min)", paziente: "Paziente", prestazione: "Prestazione", operatori: "Operatori", veicolo: "Veicolo", priorita: "Priorità", stato: "Stato", fattibilita: "Fattibilità",
};
export const STATO_VISITA: Record<Visita["confirmation_state"], string> = { confermata: "Confermata", annullata: "Annullata" };
/** Che cosa e successo sul posto, detto dagli operatori con l'app (W-OPS-005, W-HUB-023). */
export const ESECUZIONE: Record<Visita["execution_state"], string> = {
  non_applicabile: "Non prevista", da_eseguire: "Da eseguire", arrivata: "Squadra arrivata", in_corso: "In corso", completata: "Completata", interrotta: "Interrotta (!)", non_eseguita: "Non eseguita (!)",
};
export const AZIONE_ESECUZIONE: Record<VisitaDettaglio["execution_events"][number]["event_type"], string> = {
  arrivo: "Arrivo", inizio: "Inizio", fine: "Fine", interruzione: "Interruzione", non_eseguita: "Non eseguita",
};
export const MOTIVI_ESECUZIONE: Record<NonNullable<VisitaDettaglio["execution_events"][number]["reason_code"]>, string> = {
  paziente_assente: "Paziente assente", contatto_non_riuscito: "Contatto non riuscito", paziente_rifiuta: "Il paziente ha rifiutato", accesso_impossibile: "Impossibile entrare", attrezzatura_mancante: "Attrezzatura mancante",
  paziente: "Causa legata al paziente", attrezzatura: "Problema con l'attrezzatura", operatore: "Problema di un operatore", ambiente: "Problema nell'ambiente", altro: "Altro motivo",
};
export const MOTIVI_RETTIFICA: { valore: MotivoRettifica; testo: string }[] = [
  { valore: "orario_sbagliato", testo: "Orario registrato sbagliato" }, { valore: "registrata_tardi", testo: "Registrata in ritardo" },
  { valore: "segnalata_da_operatore", testo: "Segnalato dall'operatore" }, { valore: "altro", testo: "Altro motivo" },
];
export const MOTIVI_RIAPERTURA: { valore: MotivoRiapertura; testo: string }[] = [
  { valore: "chiusa_per_errore", testo: "Chiusa per errore" }, { valore: "visita_non_finita", testo: "La visita non era finita" }, { valore: "altro", testo: "Altro motivo" },
];
export const CANALI: { valore: Canale; testo: string }[] = [{ valore: "telefono", testo: "Al telefono" }, { valore: "di_persona", testo: "Di persona" }, { valore: "altro", testo: "In altro modo" }];
/** Una modifica che il telefono di un operatore non ha ancora ricevuto. Una visita mai consegnata non e un problema da segnalare. */
export const NON_ARRIVATA = "Modifica non ancora arrivata al telefono";
export const chiusa = (v: Pick<Visita, "execution_state">) => v.execution_state === "completata" || v.execution_state === "interrotta" || v.execution_state === "non_eseguita";
/** Lo stato in una parola: annullata, confermata oppure cio che e gia successo sul posto. */
export const statoVisita = (v: Pick<Visita, "confirmation_state" | "execution_state">) =>
  v.confirmation_state === "annullata" || v.execution_state === "da_eseguire" || v.execution_state === "non_applicabile" ? STATO_VISITA[v.confirmation_state] : ESECUZIONE[v.execution_state];
export const testoFattibilita = (v: Pick<Visita, "confirmation_state" | "feasibility_state" | "execution_state">) =>
  v.confirmation_state === "annullata" ? "Non prevista" : chiusa(v) ? "Visita conclusa" : FATTIBILITA[v.feasibility_state];
/** Che cosa non e ancora arrivato a chi deve saperlo (DEC-159, DEC-160); niente quando va tutto bene. */
export const avvisoTelefoni = (v: Pick<Visita, "confirmation_state" | "execution_state" | "assignment_execution_state" | "delivery_state">) =>
  v.confirmation_state === "annullata" || chiusa(v) ? undefined
    : v.assignment_execution_state === "in_attesa_comunicazione" ? "Squadra ferma, operatore di prima da avvisare (!)"
      : v.delivery_state === "aggiornamento_non_consegnato" ? `${NON_ARRIVATA} (!)` : undefined;
export const SENZA_PAZIENTE = "Nome non visibile";
export const SCADENZA = { nei_termini: "Nei termini", a_rischio: "Scadenza vicina (!)", scaduta: "Scaduta (!)" } as const;

/** Eventi dello storico che una persona riconosce. Quelli delle visite vengono prima nel filtro. */
export const EVENTI: Record<string, string> = {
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
  rettifica: "Rettifica",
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
};
const OGGETTO: Record<string, string> = { visita: "visita", richiesta: "richiesta", paziente: "paziente", account_permessi: "account" };
export const testoEvento = (e: { event_type: string; aggregate_type: string }) => EVENTI[e.event_type] ?? `Altro evento su ${OGGETTO[e.aggregate_type] ?? "un elemento"}`;

const MOTIVI_NOTI: Record<string, string> = Object.fromEntries([...MOTIVI, ...MOTIVI_TRASFERISCI, ...MOTIVI_ANNULLA, ...MOTIVI_RETTIFICA, ...MOTIVI_RIAPERTURA].map((m) => [m.valore, m.testo]));
export const testoMotivo = (m: string) => MOTIVI_NOTI[m] ?? (MOTIVI_ESECUZIONE as Record<string, string>)[m] ?? "Motivo registrato";

const CAMPI: Record<string, string> = {
  stato: "Stato", state: "Stato", inizio: "Inizio", durata_s: "Durata", veicolo: "Veicolo", operatore: "Operatore", conducente: "Conducente", domicilio: "Domicilio",
  partenza: "Partenza dalla sede", rientro: "Rientro in sede", revisione: "Revisione del calendario", ampiezza: "Ampiezza", sede: "Sede", motivo: "Motivo", data: "Data", da: "Dalla data",
  occorrenze: "Occorrenze", occorrenza: "Occorrenza", motivi: "Motivi", priorita: "Priorità", priority: "Priorità", fattibilita: "Fattibilità", origine: "Controllata dopo", nota: "Testo cambiato", arrivo: "Arrivo", fine: "Fine", canale: "Avvisato",
};
/** Che cosa ha fatto ricontrollare una visita. */
const ORIGINI: Record<string, string> = {
  conferma: "una conferma", turno: "un cambio di turno", fermo_veicolo: "un fermo del veicolo", trasferimento: "un trasferimento", account: "un cambio dell'account",
  assenza_operatore: "un'assenza", ritardo_giro: "un ritardo", scenario: "una riorganizzazione",
};
export const testoCampo = (k: string) => CAMPI[k] ?? (/^operatore_\d$/.test(k) ? "Operatore" : "Altro dato");
const STATI_NOTI: Record<string, string> = { confermata: "confermata", annullata: "annullata", non_valutata: "non ancora controllata", fattibile: "fattibile", non_fattibile: "non fattibile", da_verificare: "da verificare", da_eseguire: "da eseguire", arrivata: "squadra arrivata", in_corso: "in corso", completata: "completata", interrotta: "interrotta", non_eseguita: "non eseguita" };
const ID = /^[0-9a-f]{8}-[0-9a-f]{4}-/;

/** Un valore dello storico in parole: nomi dagli id, ore nel fuso della sede, durata in minuti. */
export function testoValore(campo: string, valore: string, nomi: Record<string, string>, fuso: string): string {
  if (ID.test(valore)) return nomi[valore] ?? (campo === "domicilio" ? "un altro domicilio registrato" : "non visibile con il tuo accesso");
  if (campo === "durata_s" && /^\d+$/.test(valore)) return `${Math.round(Number(valore) / 60)} min`;
  if (/^\d{4}-\d{2}-\d{2}t/i.test(valore)) {
    const iso = valore.toUpperCase();
    return Number.isNaN(Date.parse(iso)) ? valore : quandoSede(iso, fuso);
  }
  if (/^\d{4}-\d{2}-\d{2}$/.test(valore)) return dataIt(valore);
  if (campo === "ampiezza") return valore === "termine" ? "con il termine della ricorrenza" : "solo questa visita";
  if (campo === "motivo") return testoMotivo(valore);
  if (campo === "motivi") return valore.split(".").map(testoCausa).join(", ");
  if (campo === "nota") return valore === "interna" ? "nota interna" : "istruzioni per l'operatore";
  if (campo === "canale") return CANALI.find((c) => c.valore === valore)?.testo.toLowerCase() ?? "in altro modo";
  if (campo === "origine") return ORIGINI[valore] ?? "un cambiamento di risorse";
  if (campo === "priority" || campo === "priorita") return testoPriorita(valore);
  if (campo === "stato" || campo === "state" || campo === "fattibilita") return STATI_NOTI[valore] ?? testoStato(valore);
  return valore;
}
