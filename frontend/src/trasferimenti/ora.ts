// Ora locale della sede (W-STA-002): i periodi dei trasferimenti si scrivono nell'ora della sede attiva e partono al
// server con l'offset di quel fuso. Nessuna libreria: solo Intl. Il server resta autoritativo sul periodo.

const FORMA = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})$/;

function parti(istante: number, fuso: string) {
  const f = new Intl.DateTimeFormat("en-CA", { timeZone: fuso, hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit" });
  const v: Record<string, number> = {};
  for (const p of f.formatToParts(new Date(istante))) if (p.type !== "literal") v[p.type] = Number(p.value);
  return v as { year: number; month: number; day: number; hour: number; minute: number; second: number };
}

/** Scarto del fuso (ms, positivo a est di Greenwich) all'istante dato. */
function scarto(istante: number, fuso: string): number {
  const t = Math.floor(istante / 1000) * 1000;
  const p = parti(t, fuso);
  return Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute, p.second) - t;
}

const due = (n: number) => String(n).padStart(2, "0");

export type OraLocale = { tipo: "ok"; iso: string; istante: number } | { tipo: "errore"; motivo: "mancante" | "inesistente" };

/**
 * Da «AAAA-MM-GGTHH:MM» (valore di un campo datetime-local) all'istante nel fuso della sede, scritto con l'offset di
 * quel fuso (es. 2026-12-20T08:00:00+01:00). Un'ora che nel fuso non esiste (salto dell'ora legale) e rifiutata; un'ora
 * che si ripete (fine dell'ora legale) vale la prima volta.
 */
export function daOraLocale(valore: string, fuso: string): OraLocale {
  const m = FORMA.exec(valore);
  if (!m) return { tipo: "errore", motivo: "mancante" };
  const [a, me, g, h, mi] = m.slice(1).map(Number) as [number, number, number, number, number];
  const muro = Date.UTC(a, me - 1, g, h, mi);
  const giorno = 86_400_000;
  const candidati = [...new Set([muro - scarto(muro - giorno, fuso), muro - scarto(muro + giorno, fuso)])].filter((t) => {
    const p = parti(t, fuso);
    return Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute) === muro;
  });
  if (candidati.length === 0) return { tipo: "errore", motivo: "inesistente" };
  const istante = Math.min(...candidati);
  const minuti = Math.round(scarto(istante, fuso) / 60_000);
  const segno = minuti < 0 ? "-" : "+";
  const abs = Math.abs(minuti);
  return { tipo: "ok", istante, iso: `${m[0]}:00${segno}${due(Math.floor(abs / 60))}:${due(abs % 60)}` };
}

/** Data e ora di un istante nel fuso della sede (es. «20/12/2026, 08:00»). */
export const quandoSede = (iso: string, fuso: string) =>
  new Intl.DateTimeFormat("it-IT", { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit", timeZone: fuso }).format(new Date(iso));
