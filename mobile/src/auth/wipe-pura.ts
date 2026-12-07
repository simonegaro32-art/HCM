/**
 * Cancellazione remota dei dati dal telefono (W-SEC-007 parte app; REQ-SEC-007, DEC-43, DEC-44) e controllo del
 * blocco schermo (DEC-45). Logica pura: rete, archivi e attese sono iniettati, nessun modulo nativo.
 *
 * Regole del wipe (DEC-44):
 * - le voci della coda non inviate NON si cancellano: restano nel DB cifrato e passano a "da_verificare";
 *   le voci in conflitto restano come sono e sono contate (regola in `contaNelWipe`: in attesa della scelta del
 *   titolare, cambiabile con una riga);
 * - si cancellano marcatore dell'operazione aperta, titolo offline, marcatura di revoca, preferenze
 *   dell'account (biometria) e, DOPO la conferma del server, le credenziali di sessione;
 * - si conserva l'identificativo dell'installazione (`app_instance_id`) e la chiave del DB;
 * - l'esito dichiarato al server è `completo` (nessuna voce rimasta) o `parziale_pendenti` con il numero;
 * - un flag su disco permette di riprendere il wipe all'avvio, senza ripetere l'effetto (tutti i passi sono idempotenti).
 */
import type { Archivio, Voce } from "../sync/coda";

/** Motivo scritto sulle voci marcate dal wipe. */
export const MOTIVO_WIPE = "cancellazione remota: da verificare dall'amministrativo";

/** Tetto del contratto (RichiestaConfermaWipe.pending_count). */
export const MAX_PENDENTI_DICHIARABILI = 10_000;

/** Attese tra i tentativi dell'ack nello stesso giro (ms). Provvisorio: poi l'utente può riprovare. */
export const PAUSE_ACK_MS: readonly number[] = [1_000, 3_000, 10_000];

export type EsitoWipe = "completo" | "parziale_pendenti";

/**
 * Flag di ripresa, sul disco sicuro.
 * - `in_corso`: pulizia locale non ancora completa (si riprende dall'inizio, è idempotente);
 * - `da_confermare`: pulizia completa, ack non ancora confermato dal server (credenziali ancora presenti);
 * - `ack_perso`: ack non confermato e sessione persa (401): credenziali già cancellate, il flusso si chiude al
 *   primo handshake riuscito con `wipe=null`, qualunque `device_revoked` (dopo DEC-46 il nuovo accesso dà false) (W4).
 *   Un nuovo wipe ignora questo flag e rifà sempre la pulizia completa.
 */
export interface FlagWipe {
  readonly fase: "in_corso" | "da_confermare" | "ack_perso";
  readonly esito?: EsitoWipe;
  readonly pendenti?: number;
}

export interface ArchivioFlagWipe {
  leggi(): Promise<FlagWipe | null>;
  salva(flag: FlagWipe): Promise<void>;
  cancella(): Promise<void>;
}

/** Legge il flag salvato; qualunque forma sconosciuta vale "pulizia da rifare" (fail closed, idempotente). */
export function leggiFlag(grezzo: string | null): FlagWipe | null {
  if (grezzo === null) return null;
  try {
    const v = JSON.parse(grezzo) as Record<string, unknown>;
    const pend = v["pendenti"];
    if (v["fase"] === "da_confermare" || v["fase"] === "ack_perso") {
      if ((v["esito"] === "completo" || v["esito"] === "parziale_pendenti") && typeof pend === "number" && Number.isInteger(pend) && pend >= 0) {
        return { fase: v["fase"], esito: v["esito"], pendenti: pend };
      }
      return { fase: "in_corso" };
    }
    return { fase: "in_corso" };
  } catch {
    return { fase: "in_corso" };
  }
}

/** Marca "da_verificare" ogni voce non inviata (di qualunque account) e le tiene cifrate. Idempotente. */
export async function marcaPendentiWipe(voci: Archivio): Promise<void> {
  for (const v of await voci.elenca()) {
    if (v.stato !== "in_attesa") continue;
    const nuova: Voce = { ...v, stato: "da_verificare", motivo: MOTIVO_WIPE };
    await voci.aggiornaSe(nuova, "in_attesa");
  }
}

/**
 * REGOLA UNICA sulle voci rimaste dopo il wipe: `true` = la voce resta sul telefono e va dichiarata al server.
 * Oggi restano e si contano tutte, comprese quelle in `conflitto` (già note al server, ma non si perdono): scelta
 * provvisoria, in attesa della scelta del titolare. Per escluderle: `return v.stato !== "conflitto";`.
 */
export function contaNelWipe(_v: Voce): boolean {
  return true;
}

/** Voci rimaste sul telefono secondo `contaNelWipe`: è il numero da dichiarare al server. */
export async function contaVociTenute(voci: Archivio): Promise<number> {
  return (await voci.elenca()).filter(contaNelWipe).length;
}

export function esitoDaConteggio(tenute: number): { esito: EsitoWipe; pendenti: number } {
  const n = Math.min(Math.max(0, Math.trunc(tenute)), MAX_PENDENTI_DICHIARABILI);
  return { esito: n === 0 ? "completo" : "parziale_pendenti", pendenti: n };
}

// --- Conferma al server ---------------------------------------------------------------------------

export type EsitoConferma = "confermato" | "sessione_persa" | "rete" | "rifiutato";

export interface OpzioniConferma {
  readonly fetchSessione: typeof fetch;
  readonly baseUrl: string;
  readonly appInstanceId: string;
  readonly esito: EsitoWipe;
  readonly pendenti: number;
  readonly attendi: (ms: number) => Promise<void>;
  readonly pause?: readonly number[];
}

/**
 * POST /api/v1/me/sync/wipe-ack con ritentativi. 200 -> confermato. 401 (dopo il rinnovo già tentato dalla sessione)
 * -> `sessione_persa`, senza altri tentativi. Rete assente, 429 e 5xx si ritentano con le pause; gli altri 4xx
 * (es. 409 "non ancora consegnato") sono `rifiutato` e non si ritentano nello stesso giro.
 */
export async function inviaConferma(o: OpzioniConferma): Promise<EsitoConferma> {
  const pause = o.pause ?? PAUSE_ACK_MS;
  let ultimo: EsitoConferma = "rete";
  for (let i = 0; i <= pause.length; i += 1) {
    if (i > 0) await o.attendi(pause[i - 1] ?? 0);
    let r: Response;
    try {
      r = await o.fetchSessione(`${o.baseUrl}/api/v1/me/sync/wipe-ack`, {
        method: "POST",
        headers: { "content-type": "application/json", "X-HCM-Client": "android" },
        body: JSON.stringify({ app_instance_id: o.appInstanceId, result: o.esito, pending_count: o.pendenti }),
      });
    } catch {
      ultimo = "rete";
      continue;
    }
    if (r.status === 401) return "sessione_persa";
    if (r.ok) {
      try {
        const corpo = (await r.json()) as { status?: unknown };
        if (corpo.status === "confermato") return "confermato";
      } catch {
        /* corpo non valido: non è una conferma */
      }
      ultimo = "rifiutato";
      continue;
    }
    if (r.status === 429 || r.status >= 500) {
      ultimo = "rete";
      continue;
    }
    return "rifiutato";
  }
  return ultimo;
}

// --- Segnali dal server -----------------------------------------------------------------------------

/** `true` se la risposta 403 porta il codice `dispositivo_in_cancellazione` (RFC 9457, campo `code`). */
export async function eInCancellazione(r: Response): Promise<boolean> {
  if (r.status !== 403) return false;
  try {
    return ((await r.clone().json()) as { code?: unknown }).code === "dispositivo_in_cancellazione";
  } catch {
    return false;
  }
}

/** Rotte che una sessione limitata può usare: un 403 su queste non rimanda all'handshake. */
export function rottaDelWipe(percorso: string): boolean {
  return percorso === "/api/v1/me/sync/handshake" || percorso === "/api/v1/me/sync/wipe-ack";
}

export type FrameWs = "wipe_richiesto" | "sessione_revocata" | "altro";

/** Classifica un frame WebSocket (testo JSON o oggetto): `device_wipe_requested` è distinto da `session_revoked`. */
export function classificaFrame(grezzo: unknown): FrameWs {
  let v: unknown = grezzo;
  if (typeof grezzo === "string") {
    try {
      v = JSON.parse(grezzo);
    } catch {
      return "altro";
    }
  }
  const kind = typeof v === "object" && v !== null ? (v as { kind?: unknown }).kind : undefined;
  if (kind === "device_wipe_requested") return "wipe_richiesto";
  if (kind === "session_revoked") return "sessione_revocata";
  return "altro";
}

// --- Vista e testi ----------------------------------------------------------------------------------

export type PassoWipe = "in_corso" | "conferma" | "riprova" | "concluso";

export interface VistaWipe {
  readonly passo: PassoWipe;
  /** Voci rimaste sul telefono, cifrate, da verificare. */
  readonly pendenti: number;
  /** Per `concluso`: il server ha confermato; per `riprova`: nulla. */
  readonly confermato: boolean;
  readonly errore: string | null;
}

export const MSG_WIPE_IN_CORSO = "Sto cancellando i dati di HCM da questo telefono. Non chiudere l'app.";
export const MSG_WIPE_CONFERMA = "Dati cancellati. Sto avvisando il server.";
export const MSG_WIPE_ERRORE_LOCALE =
  "Non sono riuscito a cancellare tutti i dati. Riprova. Finché non finisce, l'app resta chiusa.";
export const MSG_WIPE_ERRORE_RETE =
  "Dati cancellati, ma il server non è raggiungibile. Collega il telefono alla rete e riprova.";
export const MSG_WIPE_ERRORE_RIFIUTO =
  "Dati cancellati, ma il server non ha accettato la conferma. Riprova più tardi o chiama l'amministrativo.";
export const MSG_WIPE_SESSIONE_PERSA =
  "I dati sono stati cancellati, ma non è arrivata la conferma al server. Alla prossima apertura dovrai accedere di nuovo.";

export function titoloWipe(v: VistaWipe): string {
  return v.passo === "concluso" ? "Dati cancellati da questo telefono" : "Cancellazione dei dati";
}

export function testoWipe(v: VistaWipe): string {
  switch (v.passo) {
    case "in_corso":
      return MSG_WIPE_IN_CORSO;
    case "conferma":
      return MSG_WIPE_CONFERMA;
    case "riprova":
      return v.errore ?? MSG_WIPE_ERRORE_LOCALE;
    default:
      return v.confermato ? "L'amministrazione ha chiesto di cancellare i dati di HCM da questo telefono. È stato fatto." : MSG_WIPE_SESSIONE_PERSA;
  }
}

/** Frase sul rischio (CA-SEC-007-01): voci non inviate rimaste sul telefono. `null` se non ce ne sono. */
export function testoPendentiWipe(pendenti: number): string | null {
  if (pendenti <= 0) return null;
  return pendenti === 1
    ? "1 operazione non era ancora stata inviata. Resta sul telefono, protetta da cifratura, e la controllerà l'amministrativo."
    : `${pendenti} operazioni non erano ancora state inviate. Restano sul telefono, protette da cifratura, e le controllerà l'amministrativo.`;
}

// --- Blocco schermo (DEC-45) ------------------------------------------------------------------------

export type EsitoBlocco = "presente" | "assente";

/**
 * Livello di `expo-local-authentication` (`SecurityLevel`: 0 nessuno, 1 PIN/sequenza/password, 2-3 biometria).
 * Fail closed: qualunque valore diverso da un intero >= 1 vale "assente".
 */
export function valutaBloccoSchermo(livello: unknown): EsitoBlocco {
  return typeof livello === "number" && Number.isInteger(livello) && livello >= 1 ? "presente" : "assente";
}

export const MSG_BLOCCO_SCHERMO_TITOLO = "Serve il blocco schermo";
export const MSG_BLOCCO_SCHERMO =
  "Per proteggere i dati dei pazienti questo telefono deve avere un blocco schermo: PIN, sequenza, password o codice. Aprire le impostazioni del telefono, impostare il blocco schermo e tornare qui.";
export const MSG_BLOCCO_SCHERMO_ANCORA_ASSENTE = "Il blocco schermo non risulta ancora impostato.";
