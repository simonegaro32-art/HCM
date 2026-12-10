// Testi in italiano della gestione degli account e dei permessi (UI-ADM-01, 02, 04). Nessun codice tecnico verso
// l'utente nei messaggi di errore e mai il valore inviato.
import { testoComune, type EsitoAzione } from "../api/account";
import type { MotivoPrivacy, RuoloAccount, StatoAccount, TipoDelega } from "../api/gestione";
import type { MotivoDispositivo } from "../api/sessioniAccount";

export const STATI: Record<StatoAccount, string> = {
  in_attesa: "In attesa",
  attivo: "Attivo",
  sospeso: "Sospeso",
  disattivato: "Disattivato",
};

export const SPIEGAZIONE_STATI: Record<StatoAccount, string> = {
  in_attesa: "creato, la persona non ha ancora scelto la sua password",
  attivo: "può accedere",
  sospeso: "non può accedere, si può riattivare",
  disattivato: "non può accedere, definitivo",
};

export const RUOLI: Record<RuoloAccount, string> = {
  direzione: "Direzione",
  amministrativo: "Amministrativo",
  operatore: "Operatore",
};

export const TIPI_DELEGA: Record<TipoDelega, string> = {
  gdpr: "Strumenti GDPR (esportazione, rettifica, cancellazione)",
  configurazione: "Configurazione della sede (parametri, dati della sede)",
};

/** Catalogo provvisorio dei motivi (API-TBD-01 aperto): il server accetta qualunque codice ben formato. */
export const MOTIVI_SOSPENSIONE = [
  { valore: "assenza_prolungata", testo: "Assenza prolungata" },
  { valore: "verifica_sicurezza", testo: "Verifica di sicurezza in corso" },
  { valore: "richiesta_responsabile", testo: "Richiesta del responsabile" },
];
export const MOTIVI_DISATTIVAZIONE = [
  { valore: "fine_rapporto", testo: "Fine del rapporto di lavoro" },
  { valore: "account_duplicato", testo: "Account duplicato o creato per errore" },
  { valore: "richiesta_responsabile", testo: "Richiesta del responsabile" },
];
export const MOTIVI_TOTP = [
  { valore: "dispositivo_perso", testo: "Telefono perso o rubato" },
  { valore: "dispositivo_sostituito", testo: "Telefono sostituito" },
  { valore: "app_non_disponibile", testo: "App di autenticazione non più disponibile" },
];
export const MOTIVI_DISPOSITIVO: { valore: MotivoDispositivo; testo: string }[] = [
  { valore: "dispositivo_perso", testo: "Telefono perso" },
  { valore: "dispositivo_rubato", testo: "Telefono rubato" },
  { valore: "compromissione_sospetta", testo: "Sospetta compromissione" },
  { valore: "cessazione_uso", testo: "Il telefono non viene più usato" },
];
export const MOTIVI_PRIVACY: { valore: MotivoPrivacy; testo: string }[] = [
  { valore: "richiesta_interessato", testo: "Richiesta dell'interessato" },
  { valore: "obbligo_legale", testo: "Obbligo di legge" },
  { valore: "fine_rapporto", testo: "Fine del rapporto" },
  { valore: "decisione_titolare", testo: "Decisione del titolare" },
];

export const AVVISO_NOTA = "Facoltativa. Non scrivere dati di pazienti o altri dati personali.";

export const TESTO_403 = "Errore: il tuo accesso non consente questa operazione.";
export const TESTO_VERSIONE =
  "Attenzione: i dati sono cambiati nel frattempo (qualcun altro li ha modificati). Li abbiamo ricaricati: controlla e ripeti l'operazione.";

const CAMPI: Record<string, string> = {
  username: "Il nome utente deve avere da 3 a 64 caratteri: lettere minuscole, numeri, punto, trattino e trattino basso, e iniziare con una lettera o un numero.",
  display_name: "Il nome deve avere da 1 a 120 caratteri e non contenere caratteri speciali.",
  site_ids: "Scegli almeno una sede (al massimo 50).",
  role_code: "Scegli un ruolo valido.",
  reason_code: "Scegli un motivo dall'elenco.",
  reason_note: "La nota può avere al massimo 500 caratteri e nessun carattere speciale.",
  identity_verified: "Conferma di aver verificato l'identità della persona.",
  permission_key: "Questo permesso non si può togliere: il ruolo non lo ha di base o non è modificabile.",
  site_id: "Scegli una sede valida.",
  kind: "Scegli un tipo di delega valido.",
};

/** Testo di un 422: il primo campo noto, altrimenti un invito generico. Mai il valore inviato. */
export function testoCampi(campi: { campo: string; codice: string }[]): string {
  const noto = campi.map((c) => CAMPI[c.campo]).find(Boolean);
  return `Errore: ${noto ?? "i dati inseriti non sono validi. Controllali e riprova."}`;
}

/** Messaggio per un esito non riuscito. 403 senza dettagli; 412/428 chiedono di ricaricare. */
export function testoErrore(
  e: EsitoAzione<unknown>,
  specifici: { conflitto?: string; nonTrovata?: string } = {},
): string {
  switch (e.tipo) {
    case "negato":
      return TESTO_403;
    case "versione":
      return TESTO_VERSIONE;
    case "non_trovata":
      return specifici.nonTrovata ?? "Errore: l'elemento non è più disponibile. Torna all'elenco e ricarica.";
    case "conflitto":
      return specifici.conflitto ?? "Attenzione: lo stato attuale non consente questa operazione. Ricarica e riprova.";
    case "non_valida":
      return testoCampi(e.campi);
    default:
      return testoComune(e) ?? "Errore: operazione non riuscita. Riprova.";
  }
}

// --- Permessi di base (HCM-04 §3.1) ---

export const VALORI_PERMESSO: Record<string, string> = {
  S: "Sì",
  C: "Sì, con condizioni",
  P: "Solo per i propri dati",
  "A*": "Sì, entro il proprio mandato",
  Dg: "Solo con delega",
  "-": "No",
};

const AREE: Record<string, string> = {
  account: "Account",
  recupero: "Account",
  sessioni: "Sessioni",
  secondo_fattore: "Account",
  permessi: "Permessi",
  deleghe: "Deleghe",
  dispositivo: "Dispositivi",
  sicurezza: "Sicurezza",
  credenziali: "Account",
  operativo: "Operatività",
  configurazione: "Configurazione",
  statistiche: "Statistiche",
  audit_sicurezza: "Audit di sicurezza",
  gdpr: "Privacy (GDPR)",
  conservazione: "Conservazione",
};

export const areaDelPermesso = (chiave: string) => AREE[chiave.split(".")[0] ?? ""] ?? "Altro";

/** Un permesso «Solo con delega» o «No» non ha nulla da togliere (il server decide comunque). */
export const negabile = (valore: string) => valore !== "-" && valore !== "Dg";
