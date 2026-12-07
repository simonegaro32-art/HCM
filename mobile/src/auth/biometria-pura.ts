/**
 * Sblocco biometrico facoltativo (W-APP-011, REQ-APP-011). Logica pura.
 *
 * La biometria è DISATTIVA per default e la attiva solo l'utente. Se attiva, protegge l'accesso
 * locale: all'avvio a freddo e alla ripresa dopo 5 minuti in background si legge un elemento-cancello
 * dell'archivio sicuro con `requireAuthentication`. Non va mai al server e non sostituisce il TOTP.
 * Un fallimento o un annullamento non chiude la sessione sul server: l'app chiede l'accesso completo.
 */

/** Tempo in background oltre il quale, con la biometria attiva, si richiede lo sblocco. */
export const SOGLIA_BACKGROUND_MS = 5 * 60_000;

export interface Biometria {
  /** Il dispositivo ha una biometria forte registrata. */
  disponibile(): boolean;
  /** Preferenza dell'utente; `false` se mai attivata. */
  abilitata(): Promise<boolean>;
  /** Crea il cancello (chiede la biometria) e salva la preferenza; lancia se fallisce o è annullata. */
  attiva(): Promise<void>;
  /** Cancella cancello e preferenza. */
  disattiva(): Promise<void>;
  /** Legge il cancello chiedendo la biometria; `true` solo se l'utente si è autenticato. */
  sblocca(): Promise<boolean>;
}

/** Un istante letto con due orologi: ora di sistema (modificabile dall'utente) e tempo monotono. */
export interface Istante {
  /** Millisecondi epoch (`Date.now`). */
  readonly sistema: number;
  /** Millisecondi da un'origine arbitraria che non torna indietro (`performance.now`). */
  readonly monotono: number;
}

export interface ContestoSblocco {
  readonly abilitata: boolean;
  /** Istante in cui l'app è andata in background; `null` se è un avvio a freddo. */
  readonly inBackgroundDa: Istante | null;
  readonly ora: Istante;
}

/**
 * Avvio a freddo (`inBackgroundDa` nullo) o ripresa: serve lo sblocco se l'ora di sistema è tornata indietro
 * (orologio manomesso), se l'ora di sistema o il tempo monotono indicano almeno 5 minuti di assenza, o se il
 * tempo monotono è negativo (origine cambiata, es. riavvio del processo). Spostare l'orologio non basta.
 */
export function serveSblocco(c: ContestoSblocco): boolean {
  if (!c.abilitata) return false;
  if (c.inBackgroundDa === null) return true;
  const dSistema = c.ora.sistema - c.inBackgroundDa.sistema;
  const dMonotono = c.ora.monotono - c.inBackgroundDa.monotono;
  if (!Number.isFinite(dSistema) || !Number.isFinite(dMonotono)) return true;
  return dSistema < 0 || dSistema >= SOGLIA_BACKGROUND_MS || dMonotono < 0 || dMonotono >= SOGLIA_BACKGROUND_MS;
}
