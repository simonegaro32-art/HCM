// Testi dell'onboarding guidato (W-CFG-010): italiano semplice, nessun codice tecnico verso l'utente.
import type { Esito, Onboarding } from "./api";

export type ChiavePasso = Onboarding["steps"][number]["key"];

export const TITOLI: Record<string, string> = {
  azienda: "Nome e logo",
  sedi: "Sedi",
  qualifiche: "Qualifiche",
  operatori: "Operatori",
  veicoli: "Veicoli",
  prestazioni: "Prestazioni",
  turni: "Turni",
  parametri: "Regole",
  verifica: "Verifica e completamento",
};

export const SPIEGAZIONI: Record<string, string> = {
  azienda: "Scegli il nome da mostrare e carica il logo dell'azienda. È facoltativo: puoi farlo anche dopo.",
  sedi: "Le sedi operative dell'azienda. La prima sede è stata creata all'attivazione dell'azienda.",
  qualifiche: "Le qualifiche degli operatori (per esempio infermiere, fisioterapista). Serve almeno una qualifica attiva.",
  operatori: "Gli operatori della sede scelta, con le loro qualifiche. Serve almeno un operatore attivo con una qualifica.",
  veicoli: "I veicoli della sede scelta. Serve almeno un veicolo attivo.",
  turni: "I turni degli operatori, a mano o da Excel. È facoltativo: puoi caricarli anche dopo.",
  prestazioni: "Le prestazioni che l'azienda offre, con durata e qualifiche richieste. Serve almeno una prestazione attiva.",
  parametri: "I parametri dell'azienda (margini di viaggio, orari dei controlli e simili). Controlla i valori e confermali: potrai cambiarli quando vuoi.",
  verifica: "Il server controlla che ci sia il minimo per lavorare. Quando è tutto pronto puoi completare: questa procedura guidata sparisce e resta l'hub normale.",
};

export const IN_ARRIVO = "In arrivo: si configureranno con una prossima versione dell'hub. Non servono per completare.";

/** Cosa manca, per ogni codice dei minimi (DEC-69). */
export const MANCANTI: Record<string, string> = {
  sedi_mancanti: "Manca una sede. Rivolgiti al gestore della piattaforma.",
  qualifica_mancante: "Manca almeno una qualifica attiva: aggiungila in «Prestazioni e qualifiche».",
  operatore_mancante: "Manca almeno un operatore attivo con una qualifica: aggiungilo in Operatori.",
  veicolo_mancante: "Manca almeno un veicolo attivo: aggiungilo in Veicoli.",
  prestazione_mancante: "Manca almeno una prestazione attiva: aggiungila in «Prestazioni e qualifiche».",
  parametri_non_confermati: "I parametri non sono ancora confermati dalla Direzione.",
};

/** Stato di un passo, sempre a parole (mai solo col colore). */
export function statoPasso(p: Onboarding["steps"][number]): string {
  if (!p.available) return "in arrivo";
  if (!p.required) return "facoltativo";
  return p.ready ? "fatto" : "da fare";
}

/** Testo per un esito non riuscito (il server non ha eseguito nulla). */
export function testoErrore(e: Exclude<Esito<unknown>, { tipo: "ok" }>): string {
  switch (e.tipo) {
    case "scaduta":
      return "La sessione è scaduta. Accedi di nuovo.";
    case "negato":
      return "Il tuo accesso non consente questa operazione.";
    case "versione":
      return "Qualcun altro ha cambiato la configurazione iniziale mentre lavoravi. Abbiamo ricaricato i dati: controlla e, se serve, riprova.";
    case "rete":
      return "Server non raggiungibile: nulla è stato salvato. Riprova tra poco.";
    default:
      return "Il server ha risposto in modo inatteso: nulla è stato salvato. Riprova tra poco.";
  }
}
