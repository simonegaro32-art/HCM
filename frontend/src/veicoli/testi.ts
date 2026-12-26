// Testi della pagina «Veicoli»: italiano semplice, stessa parola per la stessa cosa («fermo» = periodo in cui il veicolo
// non si usa). Gli errori dicono cosa e successo e cosa fare, senza codici tecnici e senza riportare codice o targa.
import type { Problema } from "../operatori/api";
import type { Motivo } from "./api";

export const CODICE_VEICOLO = /^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$/;
export const AIUTO_CODICE = "Lettere, numeri, punto, trattino o trattino basso; fino a 32 caratteri. Dopo la creazione non si può cambiare.";
export const AIUTO_TARGA = "Facoltativa. Da 2 a 10 lettere o numeri; spazi, punti e trattini si tolgono da soli. Non può essere uguale a quella di un altro veicolo dell'azienda.";

/** Elenco chiuso e provvisorio dei motivi di fermo (DEC-74): nessun testo libero. */
export const MOTIVI: { valore: Motivo; testo: string }[] = [
  { valore: "manutenzione", testo: "Manutenzione" },
  { valore: "guasto", testo: "Guasto" },
  { valore: "preparazione", testo: "Preparazione" },
  { valore: "altro", testo: "Altro" },
];
export const testoMotivo = (m: string) => MOTIVI.find((x) => x.valore === m)?.testo ?? m;
export const testoStato = (s: string) => (s === "attivo" ? "Attivo" : s === "non_attivo" ? "Non attivo" : s);
export const STATO_FERMO: Record<string, string> = { programmata: "Programmato", in_corso: "In corso", conclusa: "Concluso", annullata: "Annullato" };

const PER_CODICE: Record<string, string> = {
  veicolo_non_disponibile: "Questo veicolo non è più disponibile in questa sede. Torna all'elenco e controlla.",
  codice_veicolo_esistente: "Esiste già un veicolo con questo codice nell'azienda. Scegli un altro codice.",
  targa_esistente: "Questa targa è già registrata per un altro veicolo dell'azienda. Controlla la targa.",
  indisponibilita_non_disponibile: "Questo fermo non esiste più. Ricarica il veicolo e controlla.",
  transizione_non_valida: "Questo fermo è già concluso o annullato: non si può più cambiare.",
  stato_cambiato: "La situazione è cambiata nel frattempo. Ricarica il veicolo e riprova.",
  periodo_non_valido: "Il periodo non è valido: la fine deve essere dopo l'inizio e non nel passato, e non può allungare il fermo.",
  finestra_non_valida: "Il periodo del calendario non è valido. Ricarica la pagina.",
  rientro_squadra_non_valido: "Se la squadra è fuori con questo veicolo, scrivi quando sarà di nuovo in sede, in un'ora futura. Se nessuno è fuori, lascia vuoto.",
  rientro_non_valido: "L'ora del rientro non è valida: non può essere nel futuro né più di 24 ore fa.",
};

const PER_CAMPO: Record<string, string> = {
  code: "Il codice non è valido. " + AIUTO_CODICE,
  plate: "La targa non è valida. " + AIUTO_TARGA,
  reason_code: "Scegli un motivo dall'elenco.",
  ends_at: PER_CODICE["periodo_non_valido"]!,
  starts_at: PER_CODICE["periodo_non_valido"]!,
  crew_return_at: PER_CODICE["rientro_squadra_non_valido"]!,
  returned_at: PER_CODICE["rientro_non_valido"]!,
  preparation_minutes: "La preparazione va da 0 a 60 minuti.",
};

/** Testo per un errore del server. 428 e 412 hanno lo stesso rimedio: ricaricare. */
export function testoProblema(p: Problema, azione: string): string {
  if (p.stato === 403) return "Errore: il tuo accesso non consente questa operazione su questa sede.";
  if (p.stato === 412 || p.stato === 428) return "Errore: il veicolo è stato modificato da un'altra persona. Abbiamo ricaricato i dati: controlla e riprova.";
  const campo = p.stato === 422 ? p.campi.map((c) => PER_CODICE[c.codice] ?? PER_CAMPO[c.campo]).find(Boolean) : undefined;
  if (campo) return `Errore: ${campo}`;
  const noto = PER_CODICE[p.code];
  if (noto) return `Errore: ${noto}`;
  if (p.stato === 422) return "Errore: i dati inseriti non sono validi. Controllali e riprova.";
  if (p.stato === 404) return "Errore: l'elemento non è più disponibile. Torna all'elenco e controlla.";
  if (p.stato === 409) return "Errore: lo stato è cambiato nel frattempo. Ricarica la pagina e riprova.";
  if (p.stato === 503) return `Errore: il servizio non è disponibile. ${azione} non è stato eseguito: riprova tra poco.`;
  return `Errore: ${azione} non è riuscito. Riprova.`;
}

export const TESTO_RETE = (azione: string) => `Attenzione: server non raggiungibile. ${azione} non è stato eseguito: riprova tra poco.`;
