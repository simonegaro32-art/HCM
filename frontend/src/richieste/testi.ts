// Testi della pagina «Richieste»: italiano semplice. Gli errori dicono cosa e successo e cosa fare, senza codici tecnici
// e senza riportare nome, telefono o indirizzo del paziente (UI-PR-05).
import type { Problema } from "../operatori/api";

export const STATI: { valore: "bozza" | "da_pianificare" | "parzialmente_pianificata" | "pianificata" | "annullata"; testo: string }[] = [
  { valore: "bozza", testo: "Bozza" },
  { valore: "da_pianificare", testo: "Da pianificare" },
  { valore: "parzialmente_pianificata", testo: "Pianificata in parte" },
  { valore: "pianificata", testo: "Pianificata" },
  { valore: "annullata", testo: "Annullata" },
];
export const PRIORITA: { valore: "ordinaria" | "urgente"; testo: string }[] = [
  { valore: "ordinaria", testo: "Ordinaria" },
  { valore: "urgente", testo: "Urgente" },
];
export const testoStato = (s: string) => STATI.find((x) => x.valore === s)?.testo ?? s;
export const testoPriorita = (p: string) => PRIORITA.find((x) => x.valore === p)?.testo ?? p;
export const GIORNI: { n: number; testo: string; breve: string }[] = [
  { n: 1, testo: "lunedì", breve: "Lun" },
  { n: 2, testo: "martedì", breve: "Mar" },
  { n: 3, testo: "mercoledì", breve: "Mer" },
  { n: 4, testo: "giovedì", breve: "Gio" },
  { n: 5, testo: "venerdì", breve: "Ven" },
  { n: 6, testo: "sabato", breve: "Sab" },
  { n: 7, testo: "domenica", breve: "Dom" },
];
export const testoGiorni = (g: number[]) => g.slice().sort((a, b) => a - b).map((n) => GIORNI.find((x) => x.n === n)?.breve ?? String(n)).join(", ");
export const testoModo = (m: string) => (m === "inizio" ? "l'arrivo cade nella finestra" : "tutta la prestazione sta nella finestra");

export const SENZA_NOME = "Nome non visibile con il tuo accesso";
export const AVVISO_PIANIFICAZIONE = "Dopo l'invio le prestazioni non si modificano più; di una ricorrenza si cambiano solo date e orari. Le occorrenze risultano «da pianificare»: nessuna proposta e nessuna conferma di visita parte da qui.";
export const AVVISO_DUPLICATI = "Esiste già una richiesta per lo stesso paziente, la stessa prestazione e la stessa data. È solo un avviso: puoi inviare lo stesso, se la richiesta è voluta.";
export const AVVISO_PIU_DUPLICATI = "L'elenco dei possibili duplicati è stato accorciato: ce ne possono essere altri.";
export const TESTO_RETE = (azione: string) => `Attenzione: server non raggiungibile. ${azione} non è stato eseguito: riprova tra poco.`;

/** Codici fissi dei 422 (campo `field_errors[].code`) in testo chiaro. Nessun valore ricevuto viene riportato. */
const PER_CODICE: Record<string, string> = {
  arco_troppo_lungo: "La ripetizione copre più di 366 giorni. Accorcia il periodo o riduci il numero di occorrenze.",
  troppe_occorrenze: "La ripetizione genera più di 200 occorrenze. Riduci i giorni o accorcia il periodo.",
  fine_prima_dell_inizio: "La data di fine è prima della data di inizio.",
  nessuna_occorrenza: "Con questi giorni nel periodo scelto non cade nessuna data. Cambia i giorni o il periodo.",
  finestra_inesistente: "L'orario scelto non esiste in almeno una delle date (cambio dell'ora legale). Cambia la finestra oraria.",
  finestra_troppo_corta: "La finestra è più corta della durata della prestazione in almeno una delle date. Allarga la finestra o accorcia la durata.",
  data_mancante: "Per una prestazione singola serve la data.",
  richiesta_oltre_limite: "La richiesta è troppo grande (troppe occorrenze o troppi posti in totale). Dividila in più richieste.",
  scadenza_non_valida: "La scadenza deve essere una data e un'ora future.",
  prestazione_non_disponibile: "Una prestazione non è più disponibile nel catalogo. Ricarica la pagina e scegli di nuovo.",
  qualifica_non_disponibile: "Una qualifica non è più disponibile nel catalogo. Ricarica la pagina e scegli di nuovo.",
  dotazione_non_disponibile: "Una attrezzatura non è più disponibile nel catalogo. Ricarica la pagina e scegli di nuovo.",
};
const PER_CAMPO: Record<string, string> = {
  patient_id: "Scegli il paziente.",
  lines: "Controlla le righe: manca qualcosa o un valore non è valido.",
  deadline: "La scadenza non è valida.",
  priority: "Scegli la priorità: ordinaria o urgente.",
};
const PER_FORMA: Record<string, string> = {
  too_short: "Serve almeno una riga.",
  too_long: "Ci sono troppe righe, posti o attrezzature: la richiesta supera il limite.",
};

export const testoCodice422 = (codice: string, campo: string): string | undefined => PER_CODICE[codice] ?? PER_FORMA[codice] ?? PER_CAMPO[campo.split(".").filter((x) => x && x !== "body")[0] ?? ""];

/** Date ISO (AAAA-MM-GG) -> «GG/MM/AAAA». */
export const dataIt = (iso: string) => iso.split("-").reverse().join("/");
const ELENCO_DATE_MAX = 5;

/** Testo di un errore dell'API. `date`: le date coinvolte in un 422 (campo `dates`), mostrate in modo breve. */
export function testoProblema(p: Problema, azione: string): string {
  const date = p.date;
  if (p.stato === 403) return "Errore: il tuo accesso non consente questa operazione su questa sede.";
  if (p.stato === 412) return "Errore: qualcuno ha modificato la richiesta nel frattempo. Ricarica la richiesta e riprova.";
  if (p.stato === 428) return "Errore: manca la versione della richiesta. Ricarica la pagina e riprova.";
  if (p.stato === 409 && p.code === "trasferimento_in_attesa") return "Errore: la richiesta è arrivata da un'altra sede: prima prendila in carico.";
  if (p.stato === 409 && p.code === "chiave_riutilizzata") return "Errore: questo invio non coincide con uno precedente già registrato. Ricarica l'elenco per vedere se la richiesta esiste, poi riprova.";
  if (p.stato === 409) return "Errore: lo stato è cambiato nel frattempo. Ricarica la richiesta e riprova.";
  if (p.stato === 404) return "Errore: richiesta o paziente non trovati in questa sede. Torna all'elenco e controlla.";
  if (p.stato === 422) {
    const t = p.campi.map((c) => testoCodice422(c.codice, c.campo)).find(Boolean);
    const d = date && date.length ? ` Date coinvolte: ${date.slice(0, ELENCO_DATE_MAX).map(dataIt).join(", ")}${date.length > ELENCO_DATE_MAX ? ` e altre ${date.length - ELENCO_DATE_MAX}` : ""}.` : "";
    return t ? `Errore: ${t}${d}` : "Errore: i dati inseriti non sono validi. Controllali e riprova.";
  }
  if (p.stato === 503) return `Errore: il servizio non è disponibile. ${azione} non è stato eseguito: riprova tra poco.`;
  return `Errore: ${azione} non è riuscito. Riprova.`;
}
