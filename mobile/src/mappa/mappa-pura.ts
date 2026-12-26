/**
 * Mappa del giorno (W-APP-004, DEC-168) e arrivo suggerito dalla vicinanza (W-OPS-011). Logica pura: conti e testi.
 *
 * La mappa è uno schema disegnato da noi, che funziona anche senza rete: sede, visite e giro nell'ordine della sede. Mostra solo il
 * proprio lavoro, mai la posizione dei colleghi, e non cambia l'ordine delle visite.
 */
import { azioniAmmesse, type Giro, type Punto, type Visita, type VoceAgenda } from "../agenda/agenda-pura";

const RAGGIO_TERRA_M = 6_371_000;
const rad = (g: number) => (g * Math.PI) / 180;
export function distanzaM(a: Punto, b: Punto): number {
  const h = Math.sin(rad(b.y - a.y) / 2) ** 2 + Math.cos(rad(a.y)) * Math.cos(rad(b.y)) * Math.sin(rad(b.x - a.x) / 2) ** 2;
  return 2 * RAGGIO_TERRA_M * Math.asin(Math.min(1, Math.sqrt(h)));
}
/** Dove si va davvero: il punto della correzione, se c'è. Con un altro indirizzo ma senza punto non si sa: quello vecchio è sbagliato. */
export function puntoVisita(v: Pick<VoceAgenda, "coordinates" | "address_proposal">): Punto | null {
  const c = v.address_proposal;
  return c?.coordinates ?? (c?.street ? null : (v.coordinates ?? null));
}

// --- Il disegno --------------------------------------------------------------------------------------------------------

const M_GRADO = 111_320;
/** Sotto questa ampiezza non si ingrandisce più: due case vicine non sembrano lontane. */
const METRI_MINIMI = 500;
export interface Disegno { dove(p: Punto): Punto; scala: { lunga: number; testo: string } }
/** Stessa scala nelle due direzioni, nord in alto. null senza punti. */
export function disegna(punti: readonly Punto[], larghezza: number, altezza: number, bordo: number): Disegno | null {
  if (punti.length === 0 || larghezza <= 2 * bordo || altezza <= 2 * bordo) return null;
  const [xs, ys] = [punti.map((p) => p.x), punti.map((p) => p.y)];
  const cx = (Math.min(...xs) + Math.max(...xs)) / 2;
  const cy = (Math.min(...ys) + Math.max(...ys)) / 2;
  const kx = M_GRADO * Math.cos(rad(cy));
  const perM = Math.min((larghezza - 2 * bordo) / Math.max((Math.max(...xs) - Math.min(...xs)) * kx, METRI_MINIMI), (altezza - 2 * bordo) / Math.max((Math.max(...ys) - Math.min(...ys)) * M_GRADO, METRI_MINIMI));
  const massimo = larghezza / 3 / perM;
  const base = 10 ** Math.floor(Math.log10(massimo));
  const metri = ([5, 2, 1].find((n) => n * base <= massimo) ?? 1) * base;
  return { dove: (p) => ({ x: larghezza / 2 + (p.x - cx) * kx * perM, y: altezza / 2 - (p.y - cy) * M_GRADO * perM }), scala: { lunga: metri * perM, testo: metri < 1000 ? `${metri} m` : `${metri / 1000} km` } };
}

// --- La giornata -------------------------------------------------------------------------------------------------------

export interface Tappa<T> { /** Lo stesso numero sulla mappa e nell'elenco. */ n: number; visita: T; viaggio: { travel_s: number; distance_m: number | null } | null }
export interface GiroDelGiorno<T> { giro: Giro | null; tappe: Tappa<T>[] }

/**
 * Le visite del giorno raggruppate nei giri, nell'ordine deciso dalla sede; in fondo quelle senza giro. I numeri si danno prima dei
 * filtri: una visita non cambia numero se se ne nascondono altre.
 */
export function giornata<T extends Pick<VoceAgenda, "id" | "agreed_start">>(giri: readonly Giro[], visite: readonly T[]): GiroDelGiorno<T>[] {
  const perId = new Map(visite.map((v) => [v.id, v]));
  let n = 0;
  const righe: GiroDelGiorno<T>[] = [];
  for (const giro of [...giri].sort((a, b) => Date.parse(a.departure) - Date.parse(b.departure))) {
    const tappe: Tappa<T>[] = [];
    for (const { visit_id, travel_s, distance_m } of giro.stops) {
      const visita = perId.get(visit_id);
      if (visita === undefined) continue;
      perId.delete(visit_id);
      tappe.push({ n: ++n, visita, viaggio: { travel_s, distance_m } });
    }
    if (tappe.length > 0) righe.push({ giro, tappe });
  }
  const sole = [...perId.values()].sort((a, b) => Date.parse(a.agreed_start) - Date.parse(b.agreed_start));
  if (sole.length > 0) righe.push({ giro: null, tappe: sole.map((visita) => ({ n: ++n, visita, viaggio: null })) });
  return righe;
}
/** Strada stimata di tutto il giorno, ritorni compresi. `metri` nullo se di un tratto non si sa. null senza giri. */
export function riepilogo(giorno: readonly GiroDelGiorno<unknown>[]): { secondi: number; metri: number | null } | null {
  const giri = giorno.flatMap((g) => (g.giro === null ? [] : [g.giro]));
  if (giri.length === 0) return null;
  const tratti = giri.flatMap((g) => [...g.stops, { travel_s: g.return_travel_s, distance_m: g.return_distance_m }]);
  return { secondi: tratti.reduce((t, x) => t + x.travel_s, 0), metri: tratti.some((x) => x.distance_m === null) ? null : tratti.reduce((t, x) => t + (x.distance_m ?? 0), 0) };
}

// --- Vicinanza ---------------------------------------------------------------------------------------------------------

/** Quanto vicino bisogna essere perché l'app chieda «siete arrivati?» (VALORE PROVVISORIO, DEC-168). */
export const VICINO_M = 150;
/**
 * La visita da cui si è a pochi passi e in cui si può registrare l'arrivo. Serve solo a suggerire: l'arrivo lo conferma sempre una
 * persona. Senza posizione, o se di una visita non si sa il punto, non si suggerisce nulla e la conferma a mano resta com'è.
 */
export function vicina<T extends Visita>(visite: readonly T[], dove: Punto | null, adesso: number): T | undefined {
  if (dove === null) return undefined;
  return visite
    .flatMap((v) => {
      const p = puntoVisita(v);
      const m = p === null ? Infinity : distanzaM(p, dove);
      return m <= VICINO_M && azioniAmmesse(v, adesso).includes("arrivo") ? [{ v, m }] : [];
    })
    .sort((a, b) => a.m - b.m || Date.parse(a.v.agreed_start) - Date.parse(b.v.agreed_start))[0]?.v;
}

// --- Testi -------------------------------------------------------------------------------------------------------------

export function testoDurata(s: number): string {
  const m = Math.max(1, Math.round(s / 60));
  const ore = Math.floor(m / 60);
  return ore === 0 ? `${m} min` : `${ore} h${m % 60 > 0 ? ` ${m % 60} min` : ""}`;
}
export const testoDistanza = (m: number) => (m < 950 ? `${Math.max(10, Math.round(m / 10) * 10)} m` : `${(m / 1000).toFixed(1).replace(".", ",")} km`);
export const testoTratto = (t: { travel_s: number; distance_m: number | null }) => (t.travel_s === 0 && (t.distance_m ?? 0) === 0 ? "Stesso posto della tappa prima" : `Circa ${testoDurata(t.travel_s)} di strada${t.distance_m === null ? "" : `, ${testoDistanza(t.distance_m)} in linea d'aria`}`);
export const testoRiepilogo = (r: { secondi: number; metri: number | null }) => `Strada stimata, ritorno compreso: ${testoDurata(r.secondi)}${r.metri === null ? "" : `, ${testoDistanza(r.metri)} in linea d'aria`}.`;
