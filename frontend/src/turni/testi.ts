// Testi della pagina «Turni»: italiano semplice. «Turno» = orario di lavoro di un operatore in un giorno; «pausa» = sosta
// dentro un intervallo di lavoro. Gli errori dicono cosa fare, senza codici tecnici e senza nomi.
import type { Problema } from "../operatori/api";

const PER_CODICE: Record<string, string> = {
  turno_non_disponibile: "Questo turno non è più disponibile in questa sede. Ricarica il calendario.",
  operatore_non_disponibile: "Quel giorno l'operatore non lavora per questa sede. Controlla i trasferimenti.",
  turno_esistente: "Per questo giorno c'è già un turno, inserito da un'altra persona. Ricarica il calendario e modificalo.",
  revisione_superata: "Il turno è stato modificato da un'altra persona nel frattempo. Ricarica il calendario e riprova.",
  sede_non_effettiva: "In quegli orari l'operatore è trasferito in un'altra sede. Cambia gli orari o controlla i trasferimenti.",
  operatore_non_attivo: "L'operatore non è attivo: non si possono inserire turni.",
  giorno_non_ammesso: "Si possono inserire turni solo da oggi in avanti.",
  finestra_non_valida: "Il periodo del calendario non è valido. Ricarica la pagina.",
  fine_prima_inizio: "In una riga la fine non è dopo l'inizio.",
  lavori_sovrapposti: "Due intervalli di lavoro si sovrappongono.",
  pause_sovrapposte: "Due pause si sovrappongono.",
  pausa_fuori_lavoro: "Una pausa deve stare dentro un intervallo di lavoro.",
  pausa_al_bordo: "Una pausa non può iniziare o finire insieme al lavoro: in quel caso cambia l'orario di lavoro.",
  ora_inesistente: "Quell'ora non esiste quel giorno per il passaggio all'ora legale.",
};

export function testoProblema(p: Problema, azione: string): string {
  if (p.stato === 403) return "Errore: il tuo accesso non consente di gestire i turni di questa sede.";
  const campo = p.stato === 422 ? p.campi.map((c) => {
    const testo = PER_CODICE[c.codice];
    const riga = /^segments\.(\d+)$/.exec(c.campo);
    return testo && riga ? `${testo} (riga ${Number(riga[1]) + 1})` : testo;
  }).find(Boolean) : undefined;
  if (campo) return `Errore: ${campo}`;
  const noto = PER_CODICE[p.code];
  if (noto) return `Errore: ${noto}`;
  if (p.stato === 422) return "Errore: gli orari inseriti non sono validi. Controllali e riprova.";
  if (p.stato === 404) return "Errore: l'elemento non è più disponibile. Ricarica il calendario.";
  if (p.stato === 409) return "Errore: la situazione è cambiata nel frattempo. Ricarica il calendario e riprova.";
  if (p.stato === 503) return `Errore: il servizio non è disponibile. ${azione} non è stato eseguito: riprova tra poco.`;
  return `Errore: ${azione} non è riuscito. Riprova.`;
}

export const TESTO_RETE = (azione: string) => `Attenzione: server non raggiungibile. ${azione} non è stato eseguito: riprova tra poco.`;
