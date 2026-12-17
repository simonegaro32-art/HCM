// Settimana del calendario dei veicoli nel fuso della sede (UI-RES-06). Solo Intl, nessuna libreria; il server resta
// autoritativo su quali fermi toccano la finestra.
import { daOraLocale } from "../trasferimenti/ora";
import type { Indisponibilita } from "./api";

const due = (n: number) => String(n).padStart(2, "0");

/** Data di oggi (AAAA-MM-GG) nel fuso della sede. */
export function oggiSede(istante: number, fuso: string): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: fuso, year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date(istante));
}

/** Somma giorni a una data AAAA-MM-GG (calendario, senza fuso). */
export function piuGiorni(data: string, n: number): string {
  const [a, m, g] = data.split("-").map(Number) as [number, number, number];
  const d = new Date(Date.UTC(a, m - 1, g + n));
  return `${d.getUTCFullYear()}-${due(d.getUTCMonth() + 1)}-${due(d.getUTCDate())}`;
}

/** Lunedi della settimana che contiene la data. */
export function lunedi(data: string): string {
  const [a, m, g] = data.split("-").map(Number) as [number, number, number];
  const giorno = new Date(Date.UTC(a, m - 1, g)).getUTCDay(); // 0 = domenica
  return piuGiorni(data, giorno === 0 ? -6 : 1 - giorno);
}

/** Inizio del giorno locale della sede (istante in ms). La mezzanotte che non esiste (rara) passa all'una. */
export function inizioGiorno(data: string, fuso: string): number {
  const e = daOraLocale(`${data}T00:00`, fuso);
  if (e.tipo === "ok") return e.istante;
  const f = daOraLocale(`${data}T01:00`, fuso);
  return f.tipo === "ok" ? f.istante : Date.parse(`${data}T00:00:00Z`);
}

export interface Giorno { data: string; inizio: number; fine: number }

export function settimana(primo: string, fuso: string): Giorno[] {
  return Array.from({ length: 7 }, (_, i) => {
    const data = piuGiorni(primo, i);
    return { data, inizio: inizioGiorno(data, fuso), fine: inizioGiorno(piuGiorni(data, 1), fuso) };
  });
}

const ora = (istante: number, fuso: string) => new Intl.DateTimeFormat("it-IT", { hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone: fuso }).format(new Date(istante));

/** Parte di un fermo dentro un giorno: «tutto il giorno», «dalle 10:00», «fino alle 12:00» o «10:00–12:00». */
export function fasciaNelGiorno(f: Indisponibilita, g: Giorno, fuso: string): string | undefined {
  const da = Date.parse(f.starts_at);
  const a = f.ends_at ? Date.parse(f.ends_at) : Number.POSITIVE_INFINITY;
  if (!(da < g.fine && g.inizio < a)) return undefined;
  const inizia = da > g.inizio;
  const finisce = a < g.fine;
  if (!inizia && !finisce) return "tutto il giorno";
  if (inizia && !finisce) return `dalle ${ora(da, fuso)}`;
  if (!inizia && finisce) return `fino alle ${ora(a, fuso)}`;
  return `${ora(da, fuso)}–${ora(a, fuso)}`;
}

export const nomeGiorno = (data: string) =>
  new Intl.DateTimeFormat("it-IT", { weekday: "short", day: "2-digit", month: "2-digit", timeZone: "UTC" }).format(new Date(`${data}T12:00:00Z`));
