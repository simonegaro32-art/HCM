// Testi dei trasferimenti (W-STA-002): italiano semplice, cosa e successo e cosa fare, mai nomi o valori inviati.
import type { Problema } from "../operatori/api";
import { testoProblema } from "../operatori/testi";
import type { Assegnazione, StatoRichiesta } from "./api";

export const STATO_RICHIESTA: Record<StatoRichiesta, string> = {
  in_attesa: "In attesa", accettata: "Accettata", rifiutata: "Rifiutata", ritirata: "Ritirata", scaduta: "Scaduta",
};

export const testoPeriodo = (a: Pick<Assegnazione, "state" | "ended_early">) =>
  a.state === "programmata" ? "Programmato" : a.state === "in_corso" ? "In corso" : a.state === "annullata" ? "Annullato" : a.ended_early ? "Chiuso in anticipo" : "Concluso";

const CAMPO_422: Record<string, string> = {
  operatore_non_idoneo: "La persona scelta non può essere trasferita: non è attiva, non è di quella sede o non ha la qualifica per tutto il periodo. Scegline un'altra.",
  qualifica_non_disponibile: "La qualifica non è più disponibile. Ricarica la pagina e scegli di nuovo.",
  periodo_non_valido: "Il periodo non è valido: la fine deve essere dopo l'inizio e non può essere già passata.",
  sede_non_valida: "La sede scelta non è valida: scegli un'altra sede della stessa azienda.",
};

/** Testo per un errore del server nei trasferimenti: i codici propri prima, poi quelli comuni della pagina Operatori. */
export function testoTrasferimento(p: Problema, azione: string): string {
  if (p.stato === 403) return "Errore: il tuo accesso non consente questa operazione. Serve poter gestire gli operatori della sede interessata.";
  if (p.stato === 412 || p.stato === 428) return "Errore: l'elemento è stato modificato da un'altra persona nel frattempo. Abbiamo ricaricato i dati: controlla e riprova.";
  if (p.stato === 409) {
    if (p.code === "periodo_sovrapposto") return "Errore: nel periodo scelto l'operatore ha già un altro trasferimento. Scegli un altro periodo.";
    if (p.code === "richiesta_scaduta") return "Errore: la richiesta è scaduta perché il periodo è già finito. Non si può più decidere: chiedi un nuovo trasferimento.";
    if (p.code === "transizione_non_valida") return "Errore: l'elemento è già stato deciso, ritirato, chiuso o annullato. Abbiamo ricaricato i dati.";
  }
  if (p.stato === 422) {
    const noto = p.campi.map((c) => CAMPO_422[c.codice]).find(Boolean);
    if (noto) return `Errore: ${noto}`;
  }
  if (p.stato === 404) return "Errore: la persona, la richiesta o la sede non sono più disponibili. Abbiamo ricaricato i dati: controlla e riprova.";
  return testoProblema(p, azione);
}

export const DIRETTO_NEGATO = "Errore: per trasferire subito serve poter gestire gli operatori di entrambe le sedi. Se non puoi, chiedi il trasferimento alla sede di destinazione con una richiesta.";
export const ORA_INESISTENTE = "Errore: l'ora scelta non esiste nel fuso della sede (cambio dell'ora legale). Scegli un'altra ora.";
export const PERIODO_INCOMPLETO = "Errore: scrivi inizio e fine del periodo.";
export const FINE_PRIMA_INIZIO = "Errore: la fine deve essere dopo l'inizio.";
