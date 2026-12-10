// Chiamate dell'account: cambio password al primo accesso, recupero, «Il mio account» (W-CFG-003 passo 1; HCM-08).
// Tipi solo dal contratto OpenAPI. Il server e autoritativo: nessuna azione e data per riuscita prima della risposta.
// Password, token, segreto TOTP e codici non vanno MAI in storage, console o URL: vivono solo nello stato del componente.
import type { components } from "@hcm/api-types";
import type { Client } from "./client";
import type { EsitoPasso } from "./accesso";

export type SessionePropria = components["schemas"]["SessionePubblica"];
export type ConfigurazioneTotp = components["schemas"]["ConfigurazioneTotp"];

/** Esito comune delle azioni dell'account. `non_autenticato` = 401: per le rotte di sessione riporta all'accesso. */
export type EsitoAzione<T = undefined> =
  | { tipo: "ok"; dati: T }
  | { tipo: "non_autenticato" } // 401
  | { tipo: "negato" } // 403: password corrente non valida (/me/*) o Origin non ammesso
  | { tipo: "non_valida"; codici: string[]; campi: { campo: string; codice: string }[] } // 422: codici per campo, mai i valori
  | { tipo: "conflitto" } // 409
  | { tipo: "versione" } // 412 (If-Match superato) o 428 (If-Match mancante): si ricarica e si avvisa
  | { tipo: "non_trovata" } // 404
  | { tipo: "limite" } // 429
  | { tipo: "errore" } // 503 e altro
  | { tipo: "rete" };

interface Risposta<T> {
  data?: T | undefined;
  error?: unknown;
  response: Response;
}

export async function azione<T>(chiamata: () => Promise<Risposta<T>>): Promise<EsitoAzione<T>> {
  let r: Risposta<T>;
  try {
    r = await chiamata();
  } catch {
    return { tipo: "rete" };
  }
  const s = r.response.status;
  if (r.response.ok) return { tipo: "ok", dati: r.data as T };
  if (s === 401) return { tipo: "non_autenticato" };
  if (s === 403) return { tipo: "negato" };
  if (s === 404) return { tipo: "non_trovata" };
  if (s === 409) return { tipo: "conflitto" };
  if (s === 412 || s === 428) return { tipo: "versione" };
  if (s === 429) return { tipo: "limite" };
  if (s === 422) {
    const campi = (r.error as { field_errors?: { field?: string; code?: string }[] } | undefined)?.field_errors ?? [];
    return {
      tipo: "non_valida",
      codici: campi.map((c) => String(c.code ?? "")).filter(Boolean),
      campi: campi.map((c) => ({ campo: String(c.field ?? ""), codice: String(c.code ?? "") })),
    };
  }
  return { tipo: "errore" };
}

// --- Testi degli errori (italiano semplice; mai il valore inviato) ---

const PASSWORD: Record<string, string> = {
  password_troppo_corta: "La password deve avere almeno 12 caratteri.",
  password_troppo_lunga: "La password può avere al massimo 1024 caratteri.",
  string_too_long: "La password può avere al massimo 1024 caratteri.",
  password_caratteri_non_ammessi: "La password contiene caratteri non ammessi.",
  password_comune: "Questa password è troppo comune o prevedibile. Scegline un'altra.",
  password_contiene_username: "La password non può contenere il tuo nome utente.",
  totp_richiesto: "Inserisci il codice di verifica della tua app.",
  password_uguale_alla_precedente: "La nuova password deve essere diversa da quella attuale.",
};

/** Testo per un 422 sulla nuova password: il primo codice noto, altrimenti un invito generico. */
export function testoPasswordNonValida(codici: string[]): string {
  const noto = codici.map((c) => PASSWORD[c]).find(Boolean);
  return `Errore: ${noto ?? "i dati inseriti non sono validi. Controllali e riprova."}`;
}

export const TESTO_LIMITE = "Attenzione: troppi tentativi. Attendi qualche minuto e riprova.";
export const TESTO_ERRORE = "Errore: il servizio non è disponibile in questo momento. Riprova tra poco.";
export const TESTO_RETE = "Attenzione: server non raggiungibile. Controlla la connessione e riprova.";

/** Testo comune per gli esiti che non dipendono dalla schermata; `undefined` se serve un testo specifico. */
export function testoComune(e: EsitoAzione<unknown>): string | undefined {
  if (e.tipo === "limite") return TESTO_LIMITE;
  if (e.tipo === "rete") return TESTO_RETE;
  if (e.tipo === "errore") return TESTO_ERRORE;
  return undefined;
}

// --- Accesso: cambio password obbligatorio e recupero (rotte senza sessione) ---

/** `POST /auth/password/initial-change`: completa l'accesso oppure chiede il TOTP, come il login. */
export async function cambioPasswordIniziale(
  client: Client,
  challenge: string,
  new_password: string,
): Promise<EsitoPasso | { tipo: "non_valida"; codici: string[] } | { tipo: "scaduta" }> {
  const e = await azione(() => client.POST("/api/v1/auth/password/initial-change", { body: { challenge, new_password } }));
  if (e.tipo === "non_valida") return e;
  if (e.tipo === "non_autenticato" || e.tipo === "negato" || e.tipo === "conflitto") return { tipo: "scaduta" };
  if (e.tipo === "limite") return { tipo: "limite" };
  if (e.tipo === "rete") return { tipo: "rete" };
  if (e.tipo !== "ok") return { tipo: "errore" };
  const d = e.dati;
  if (d.status === "authenticated") return { tipo: "ok" };
  if (d.status === "totp_required" && d.challenge) return { tipo: "totp", challenge: d.challenge };
  return { tipo: "errore" };
}

/** `POST /auth/recovery/start`: il server risponde sempre 202; la UI non puo dire se l'account esiste. */
export const avviaRecupero = (client: Client, company_code: string, email: string) =>
  azione(() => client.POST("/api/v1/auth/recovery/start", { body: { company_code, email } }));

/** `POST /auth/recovery/complete`: 401 uniforme = link non valido, scaduto, gia usato o codice TOTP errato. */
export const completaRecupero = (client: Client, token: string, new_password: string, totp_code?: string) =>
  azione(() =>
    client.POST("/api/v1/auth/recovery/complete", { body: { token, new_password, ...(totp_code ? { totp_code } : {}) } }),
  );

/** `POST /me/email/verification/complete`: basta il token del link, anche da un altro dispositivo. */
export const completaVerificaEmail = (client: Client, token: string) =>
  azione(() => client.POST("/api/v1/me/email/verification/complete", { body: { token } }));

// --- «Il mio account» (sessione aperta) ---

export const cambiaPassword = (client: Client, current_password: string, new_password: string) =>
  azione(() => client.POST("/api/v1/me/password/change", { body: { current_password, new_password } }));

export const configuraTotp = (client: Client) => azione(() => client.POST("/api/v1/me/totp/setup", {}));

export const attivaTotp = (client: Client, current_password: string, code: string) =>
  azione(() => client.POST("/api/v1/me/totp/activate", { body: { current_password, code } }));

export const disattivaTotp = (client: Client, current_password: string, code: string) =>
  azione(() => client.POST("/api/v1/me/totp/disable", { body: { current_password, code } }));

export const avviaVerificaEmail = (client: Client, email: string, current_password: string) =>
  azione(() => client.POST("/api/v1/me/email/verification/start", { body: { email, current_password } }));

export async function sessioniProprie(client: Client, signal?: AbortSignal): Promise<EsitoAzione<SessionePropria[]>> {
  const e = await azione(() => client.GET("/api/v1/me/sessions", signal ? { signal } : {}));
  return e.tipo === "ok" ? { tipo: "ok", dati: e.dati.items } : e;
}

export const revocaSessione = (client: Client, id: string) =>
  azione(() => client.DELETE("/api/v1/me/sessions/{session_id}", { params: { path: { session_id: id } } }));

export async function revocaAltre(client: Client): Promise<EsitoAzione<number>> {
  const e = await azione(() => client.POST("/api/v1/me/sessions/revoke-others", {}));
  return e.tipo === "ok" ? { tipo: "ok", dati: e.dati.revoked } : e;
}
