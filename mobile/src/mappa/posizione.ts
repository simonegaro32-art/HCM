import { useSyncExternalStore } from "react";

import type { Punto } from "../agenda/agenda-pura";
import { POSIZIONE_PROVA } from "../config";

/**
 * La «porta» da cui l'app conosce la propria posizione (W-OPS-011, DEC-168). Oggi l'unica sorgente è quella di prova, scelta a mano e
 * attiva solo nell'APK di prova: altrove risponde sempre «non si sa». Resta solo in memoria: non si salva, non si invia da sola e si
 * dimentica uscendo. Una sorgente vera entrerebbe da qui, dopo la verifica giuridica (SV-27).
 */
let adesso: Punto | null = null;
const ascoltatori = new Set<() => void>();

export function mettiPosizioneDiProva(p: Punto | null): void {
  adesso = POSIZIONE_PROVA ? p : null;
  for (const f of [...ascoltatori]) f();
}
const iscrivi = (f: () => void) => {
  ascoltatori.add(f);
  return () => void ascoltatori.delete(f);
};
export const usePosizione = (): Punto | null => useSyncExternalStore(iscrivi, () => adesso);
