// Conti della mappa schematica: dai gradi al disegno, con la stessa scala nelle due direzioni e il nord in alto. Nessuna libreria,
// nessuna mappa di sfondo da un servizio esterno: si vedono distanze e direzioni, non le strade.
import type { Punto } from "./api";

export const LARGHEZZA = 800;
export const ALTEZZA = 480;
const BORDO = 48;
const KM_GRADO = 111.32;
/** Sotto questa ampiezza si disegna comunque almeno mezzo chilometro: due case vicine non sembrano lontane. */
const KM_MINIMI = 0.5;

export interface Disegno {
  dove(p: Punto): { x: number; y: number };
  /** Barra della scala: lunghezza nel disegno e che cosa vale. */
  scala: { lunga: number; testo: string };
}

/** null senza punti: non c'è nulla da disegnare. */
export function disegna(punti: Punto[]): Disegno | null {
  if (!punti.length) return null;
  const xs = punti.map((p) => p.x);
  const ys = punti.map((p) => p.y);
  const cx = (Math.min(...xs) + Math.max(...xs)) / 2;
  const cy = (Math.min(...ys) + Math.max(...ys)) / 2;
  const kx = KM_GRADO * Math.cos((cy * Math.PI) / 180);
  const larga = Math.max((Math.max(...xs) - Math.min(...xs)) * kx, KM_MINIMI);
  const alta = Math.max((Math.max(...ys) - Math.min(...ys)) * KM_GRADO, KM_MINIMI);
  const perKm = Math.min((LARGHEZZA - 2 * BORDO) / larga, (ALTEZZA - 2 * BORDO) / alta);
  const km = passo((LARGHEZZA / 4) / perKm);
  return {
    dove: (p) => ({ x: LARGHEZZA / 2 + (p.x - cx) * kx * perKm, y: ALTEZZA / 2 - (p.y - cy) * KM_GRADO * perKm }),
    scala: { lunga: km * perKm, testo: km < 1 ? `${Math.round(km * 1000)} m` : `${km} km` },
  };
}

/** Il numero tondo (1, 2 o 5 per una potenza di dieci) più grande che ci sta. */
function passo(massimo: number): number {
  const base = 10 ** Math.floor(Math.log10(massimo));
  return ([5, 2, 1].find((n) => n * base <= massimo) ?? 1) * base;
}
