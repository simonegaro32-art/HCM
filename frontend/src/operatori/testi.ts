// Testi della pagina «Operatori»: italiano semplice, stessa parola per la stessa cosa. Gli errori dicono cosa e successo
// e cosa fare, senza codici tecnici e senza mai riportare nomi o valori inviati (UI-PR-05).
import type { MotivoNonAttivo, Problema } from "./api";

export const CODICE_OPERATORE = /^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$/;
export const AIUTO_CODICE = "Lettere, numeri, punto, trattino o trattino basso; fino a 32 caratteri. Dopo la creazione non si può cambiare.";

/** Elenco chiuso dei motivi (provvisorio, scelta del titolare ancora aperta): nessun testo libero. */
export const MOTIVI: { valore: MotivoNonAttivo; testo: string }[] = [
  { valore: "cessazione_rapporto", testo: "Cessazione del rapporto" },
  { valore: "sospensione_temporanea", testo: "Sospensione temporanea" },
  { valore: "errore_inserimento", testo: "Errore di inserimento" },
  { valore: "altro", testo: "Altro" },
];
export const testoMotivo = (m: string | null | undefined) => MOTIVI.find((x) => x.valore === m)?.testo ?? "";
export const testoStato = (s: string) => (s === "attivo" ? "Attivo" : s === "non_attivo" ? "Non attivo" : s);

const PER_CODICE: Record<string, string> = {
  operatore_non_disponibile: "Questo operatore non è più disponibile in questa sede. Torna all'elenco e controlla.",
  codice_operatore_esistente: "Esiste già un operatore con questo codice. Scegli un altro codice.",
  account_non_disponibile: "L'account scelto non è disponibile. Scegline un altro o creane uno nuovo.",
  account_non_collegabile: "Questo account non si può collegare: deve essere un account Operatore attivo con accesso solo a questa sede.",
  account_gia_collegato: "Questo account è già collegato a un altro operatore.",
  operatore_con_account: "Questo operatore ha già un account. Per collegarne un altro, disattiva prima quello attuale dalla pagina Account.",
  qualifica_non_disponibile: "Una qualifica scelta non è più disponibile. Ricarica la pagina e scegli di nuovo.",
  dotazione_non_disponibile: "Un tipo di dotazione scelto non è più disponibile. Ricarica la pagina e scegli di nuovo.",
  tipo_dotazione_non_disponibile: "Un tipo di dotazione scelto non è più disponibile. Ricarica la pagina e scegli di nuovo.",
  prestazione_non_disponibile: "La prestazione scelta non è più disponibile. Sceglierne un'altra o togli il filtro.",
  stato_cambiato: "Lo stato dell'operatore è cambiato nel frattempo. Controlla i dati aggiornati e riprova.",
  versione_diversa: "L'operatore è stato modificato da un'altra persona. Abbiamo ricaricato i dati: controlla e riprova.",
  permesso_negato: "Il tuo accesso non consente questa operazione su questa sede.",
};

const PER_CAMPO: Record<string, string> = {
  code: "Il codice non è valido. " + AIUTO_CODICE,
  first_name: "Il nome non è valido: da 1 a 120 caratteri.",
  last_name: "Il cognome non è valido: da 1 a 120 caratteri.",
  username: "Il nome utente non è valido: da 3 a 64 caratteri, lettere minuscole, numeri, punto, trattino e trattino basso.",
  display_name: "Il nome visualizzato non è valido: da 1 a 120 caratteri.",
  reason_code: "Scegli un motivo dall'elenco.",
  qualification_ids: "Le qualifiche scelte non sono valide. Ricarica la pagina e riprova.",
  equipment_type_ids: "I tipi di dotazione scelti non sono validi o sono stati disattivati. Ricarica la pagina e riprova.",
  account_id: "L'account scelto non è valido.",
};

/** Testo per un errore del server. 428 (If-Match mancante) e 412 (versione superata) hanno lo stesso rimedio: ricaricare. */
export function testoProblema(p: Problema, azione: string): string {
  if (p.stato === 403) return PER_CODICE["permesso_negato"]!;
  if (p.stato === 412 || p.stato === 428) return `Errore: ${PER_CODICE["versione_diversa"]!}`;
  const noto = PER_CODICE[p.code];
  if (noto) return `Errore: ${noto}`;
  if (p.stato === 422) {
    const campo = p.campi.map((c) => PER_CAMPO[c.campo]).find(Boolean);
    return `Errore: ${campo ?? "i dati inseriti non sono validi. Controllali e riprova."}`;
  }
  if (p.stato === 404) return "Errore: l'elemento non è più disponibile. Torna all'elenco e controlla.";
  if (p.stato === 409) return "Errore: lo stato è cambiato nel frattempo. Ricarica la pagina e riprova.";
  if (p.stato === 503) return `Errore: il servizio non è disponibile. ${azione} non è stato eseguito: riprova tra poco.`;
  return `Errore: ${azione} non è riuscito. Riprova.`;
}

/** Avviso per un operatore che non ha la dotazione richiesta dalla prestazione: solo segnalazione, mai esclusione. */
export const testoDotazioneMancante = (m: { label: string; type_active: boolean }[]) =>
  `Dotazione mancante: ${m.map((x) => (x.type_active ? x.label : `${x.label} (tipo disattivato)`)).join(", ")}`;

export const AIUTO_USERNAME_OPERATORE = "Da 3 a 64 caratteri: lettere minuscole, numeri, punto, trattino e trattino basso. Non si cambia dopo.";
export const TESTO_RETE = (azione: string) => `Attenzione: server non raggiungibile. ${azione} non è stato eseguito: riprova tra poco.`;
