// Testi della pagina «Pazienti»: italiano semplice. Gli errori dicono cosa e successo e cosa fare, senza codici tecnici
// e senza riportare nome, telefono o indirizzo del paziente (UI-PR-05).
import type { Problema } from "../operatori/api";

export const AVVISO_NOTE = "Niente dati clinici: scrivi solo come arrivare e come entrare (per esempio «suonare due volte»). Al massimo 500 caratteri.";
export const AVVISO_OMONIMI = "Esiste già un paziente con lo stesso nome in questa sede. I due pazienti restano separati: controlla che non sia un doppione. Nulla viene unito in automatico.";
export const AVVISO_PROVA = "Stima di prova: i candidati sono dati sintetici inventati, non una posizione reale. Scegline uno oppure scrivi le coordinate a mano.";
export const MAX_PAROLE = 5;
export const QUALITA: { valore: "manuale" | "alta" | "media" | "bassa"; testo: string }[] = [
  { valore: "manuale", testo: "Inserita a mano" },
  { valore: "alta", testo: "Stima alta" },
  { valore: "media", testo: "Stima media" },
  { valore: "bassa", testo: "Stima bassa" },
];
export const testoQualita = (q: string | null) => (q === null ? "Non indicata" : (QUALITA.find((x) => x.valore === q)?.testo ?? q));

const PER_CAMPO: Record<string, string> = {
  first_name: "Il nome è obbligatorio (fino a 100 caratteri).",
  last_name: "Il cognome è obbligatorio (fino a 100 caratteri).",
  phone: "Il telefono è obbligatorio (da 3 a 30 caratteri).",
  street: "La via è obbligatoria (fino a 120 caratteri).",
  civic: "Il civico è obbligatorio (fino a 20 caratteri).",
  city: "La città è obbligatoria (fino a 80 caratteri).",
  postal_code: "Il CAP non è valido (da 2 a 10 caratteri).",
  contact_name: "Il nome del referente non è valido (fino a 100 caratteri).",
  contact_phone: "Il telefono del referente non è valido (da 3 a 30 caratteri).",
  floor: "Il piano non è valido (fino a 20 caratteri).",
  parking: "Il parcheggio non è valido (fino a 100 caratteri).",
  intercom: "Il citofono non è valido (fino a 50 caratteri).",
  access_notes: "Le note d'accesso non sono valide (al massimo 500 caratteri).",
  coordinates: "Le coordinate non sono valide: est da -180 a 180, nord da -90 a 90.",
  east: "La coordinata est non è valida: da -180 a 180.",
  north: "La coordinata nord non è valida: da -90 a 90.",
  geocode_quality: "Scegli la qualità delle coordinate dall'elenco.",
};

/** Campo del modulo a cui si riferisce un errore 422: l'ultimo pezzo del percorso («address.street» = «street»). */
export const campoDi = (campo: string) => campo.split(".").filter((x) => x && x !== "body").at(-1) ?? "";
export const testoCampo = (campo: string) => PER_CAMPO[campoDi(campo)];

export function testoProblema(p: Problema, azione: string): string {
  if (p.stato === 403) return "Errore: il tuo accesso non consente questa operazione su questa sede.";
  if (p.stato === 412 || p.stato === 428) return "Errore: qualcuno ha modificato il paziente: ricarica. Abbiamo ricaricato i dati: controlla e riprova.";
  if (p.stato === 404 && p.code === "paziente_non_disponibile") return "Errore: paziente non trovato. Torna all'elenco e controlla.";
  if (p.stato === 422) {
    const t = p.campi.map((c) => testoCampo(c.campo)).find(Boolean);
    return t ? `Errore: ${t}` : "Errore: i dati inseriti non sono validi. Controllali e riprova.";
  }
  if (p.stato === 404) return "Errore: paziente non trovato. Torna all'elenco e controlla.";
  if (p.stato === 409) return "Errore: lo stato è cambiato nel frattempo. Ricarica la pagina e riprova.";
  if (p.stato === 503) return `Errore: il servizio non è disponibile. ${azione} non è stato eseguito: riprova tra poco.`;
  return `Errore: ${azione} non è riuscito. Riprova.`;
}

export const TESTO_RETE = (azione: string) => `Attenzione: server non raggiungibile. ${azione} non è stato eseguito: riprova tra poco.`;
