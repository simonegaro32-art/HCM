// Testi di annullamenti, ricorrenze e trasferimenti delle richieste: italiano semplice, senza codici tecnici. Gli errori
// dicono che cosa e successo e che cosa fare; nessun valore ricevuto viene riportato.
import type { Problema } from "../operatori/api";
import { testoCodice422, TESTO_RETE } from "./testi";
import type { AnteprimaSerie, MotivoAnnulla, MotivoTrasferimento } from "./varApi";

/** Elenchi chiusi del contratto: un motivo nuovo senza testo non compila. */
const ANNULLA: Record<MotivoAnnulla, string> = {
  richiesta_paziente: "Lo chiede il paziente",
  errore_inserimento: "Inserita per errore",
  decisione_aziendale: "Decisione dell'azienda",
  altro: "Altro",
};
const TRASFERISCI: Record<MotivoTrasferimento, string> = {
  competenza_territoriale: "La zona è di un'altra sede",
  carico_di_lavoro: "Troppo lavoro in questa sede",
  errore_di_sede: "Inserita nella sede sbagliata",
  altro: "Altro",
};
const opzioni = <T extends string>(t: Record<T, string>) => (Object.keys(t) as T[]).map((valore) => ({ valore, testo: t[valore] }));
export const MOTIVI_ANNULLA = opzioni(ANNULLA);
export const MOTIVI_TRASFERISCI = opzioni(TRASFERISCI);
export const testoMotivoAnnulla = (m: string) => (m === "ricorrenza_modificata" ? "sostituita da una modifica della ricorrenza" : (ANNULLA[m as MotivoAnnulla] ?? "motivo non indicato").toLowerCase());
export const testoMotivoTrasferisci = (m: MotivoTrasferimento) => TRASFERISCI[m];

export const SALTATA: Record<AnteprimaSerie["skipped_dates"][number]["reason"], string> = {
  visita_confermata: "c'è già una visita confermata, che resta com'è",
  gia_annullata: "è stata annullata a mano e non si ricrea",
  gia_spostata: "l'occorrenza di quel giorno è già stata spostata",
};

const PER_CODICE: Record<string, string> = {
  visita_non_modificabile: "la visita è già annullata, già partita o conclusa.",
  occorrenza_non_annullabile: "questa occorrenza è già annullata.",
  occorrenza_gia_confermata: "questa occorrenza nel frattempo è diventata una visita confermata: ricarica la richiesta e lavora sulla visita.",
  ricorrenza_terminata: "la ricorrenza è già terminata. Per ricominciare serve una nuova richiesta.",
  ricorrenza_non_modificabile: "questa ricorrenza non si può cambiare in questo momento: la richiesta è ancora una bozza.",
  trasferimento_in_attesa: "la richiesta è arrivata da un'altra sede: prima prendila in carico.",
  richiesta_non_trasferibile: "si trasferisce solo una richiesta senza visite confermate e non annullata.",
  conflitto_concorrente: "un'altra operazione sta usando gli stessi dati. Riprova tra poco.",
  data_non_ammessa: "la data non va bene. Un cambio da una data in avanti e il termine partono almeno da domani; una singola occorrenza non si sposta nel passato.",
  data_gia_presente: "in quel giorno c'è già un'altra occorrenza di questa ricorrenza.",
  nessuna_variazione: "con questi dati non cambia nulla.",
  nessuna_occorrenza: "alla richiesta non resterebbe nessuna occorrenza. Se vuoi chiuderla, usa «Termina la ricorrenza».",
  richiesta_oltre_limite: "la richiesta avrebbe troppe occorrenze. Accorcia il periodo o riduci i giorni.",
  sede_non_valida: "scegli un'altra sede, con lo stesso fuso orario di questa.",
};

/** In tutti questi casi il server non ha cambiato nulla: lo si dice. */
export function testoErroreVar(p: Problema, azione: string): string {
  if (p.stato === 403) return "Errore: il tuo accesso non consente questa operazione su questa sede.";
  if (p.code === "trasferimento_gia_preso") return "Attenzione: la richiesta risulta già presa in carico.";
  const t = p.campi.map((c) => PER_CODICE[c.codice]).find(Boolean) ?? PER_CODICE[p.code];
  if (t) return `Errore: ${t} Nulla è cambiato.`;
  if (p.stato === 422) {
    const n = p.campi.map((c) => testoCodice422(c.codice, c.campo)).find(Boolean);
    return n ? `Errore: ${n}` : "Errore: i dati inseriti non sono validi. Controllali e riprova.";
  }
  if (p.stato === 412 || p.stato === 428 || p.stato === 409) return "Errore: nel frattempo qualcosa è cambiato. Nulla è stato applicato: ricarica e controlla di nuovo.";
  if (p.stato === 404) return "Errore: questi dati non sono più disponibili in questa sede. Ricarica la pagina.";
  if (p.stato === 503) return `Errore: il servizio non è disponibile. ${azione} non è stato eseguito: riprova tra poco.`;
  return `Errore: ${azione} non è riuscito. Riprova.`;
}

export { TESTO_RETE };
/** Un comando senza risposta potrebbe essere arrivato: mai dire che nulla e cambiato. */
export const TESTO_INCERTO = "Attenzione: il server non ha risposto. Non sappiamo se il comando è arrivato. Puoi ripeterlo (non ha un secondo effetto) oppure chiudere: la pagina rilegge i dati dal server.";
export const TESTO_FORSE_FATTO = "Attenzione: il primo comando potrebbe essere già arrivato. Chiudi: la pagina rilegge i dati dal server e vedi com'è andata.";
/** Risposta a un comando. `silenzio`: un invio precedente e rimasto senza risposta, quindi un rifiuto puo voler dire che
 * quello era arrivato e non si puo dire che nulla e cambiato. */
export function testoComando(p: Problema, azione: string, silenzio: boolean): string {
  if (!silenzio || p.stato === 403) return testoErroreVar(p, azione);
  return p.stato >= 500 ? TESTO_INCERTO : TESTO_FORSE_FATTO;
}
