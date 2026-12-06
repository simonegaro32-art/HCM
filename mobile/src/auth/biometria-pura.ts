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

export interface ContestoSblocco {
  readonly abilitata: boolean;
  /** Millisecondi epoch di quando l'app è andata in background; `null` se è un avvio a freddo. */
  readonly inBackgroundDa: number | null;
  readonly ora: number;
}

/** Avvio a freddo (`inBackgroundDa` nullo) o ripresa dopo almeno 5 minuti: serve lo sblocco. */
export function serveSblocco(c: ContestoSblocco): boolean {
  if (!c.abilitata) return false;
  if (c.inBackgroundDa === null) return true;
  return c.ora - c.inBackgroundDa >= SOGLIA_BACKGROUND_MS;
}
