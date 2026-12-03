/** Funzioni pure per la chiave del DB locale cifrato (testabili senza dispositivo). */

const ESADECIMALE_256 = /^[0-9a-f]{64}$/;

export function inEsadecimale(byte: Uint8Array): string {
  return Array.from(byte, (b) => b.toString(16).padStart(2, "0")).join("");
}

export function chiaveValida(chiave: string): boolean {
  return ESADECIMALE_256.test(chiave);
}

/**
 * Istruzione PRAGMA per SQLCipher con chiave grezza a 256 bit (niente derivazione
 * da password). La chiave è validata: nessun altro testo entra nell'istruzione.
 */
export function pragmaChiave(chiave: string): string {
  if (!chiaveValida(chiave)) throw new Error("chiave del database non valida");
  return `PRAGMA key = "x'${chiave}'";`;
}
