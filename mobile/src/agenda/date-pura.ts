/** Giorni civili `AAAA-MM-GG` e ore nel fuso della sede. Solo calcolo, nessun modulo nativo. */

export const FUSO_PREDEFINITO = "Europe/Rome"; // finché nessuna visita dice il fuso della sua sede
const GIORNI = ["lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica"] as const;
export const GIORNI_BREVI = ["lun", "mar", "mer", "gio", "ven", "sab", "dom"] as const;
const MESI = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre", "ottobre", "novembre", "dicembre"] as const;

/** Il giorno di calendario non ha fuso: si calcola sempre in UTC. */
const utc = (giorno: string) => new Date(`${giorno}T00:00:00Z`);
const testo = (d: Date) => d.toISOString().slice(0, 10);
export const piuGiorni = (giorno: string, n: number) => testo(new Date(utc(giorno).getTime() + n * 86_400_000));
/** 0 = lunedì. */
export const giornoSettimana = (giorno: string) => (utc(giorno).getUTCDay() + 6) % 7;
export const lunedi = (giorno: string) => piuGiorni(giorno, -giornoSettimana(giorno));
export const primoDelMese = (giorno: string) => `${giorno.slice(0, 7)}-01`;
/** Primo giorno del mese a distanza di `n` mesi. */
export function piuMesi(giorno: string, n: number): string {
  const d = utc(primoDelMese(giorno));
  d.setUTCMonth(d.getUTCMonth() + n);
  return testo(d);
}
export const giorniDa = (inizio: string, quanti: number) => Array.from({ length: quanti }, (_, i) => piuGiorni(inizio, i));

export const giornoLungo = (giorno: string) => `${GIORNI[giornoSettimana(giorno)]!} ${Number(giorno.slice(8))} ${MESI[Number(giorno.slice(5, 7)) - 1]!}`;
export const meseLungo = (giorno: string) => `${MESI[Number(giorno.slice(5, 7)) - 1]!} ${giorno.slice(0, 4)}`;

export function oggiIn(fuso: string, adesso: number): string {
  const parti = new Intl.DateTimeFormat("en-GB", { timeZone: fuso, year: "numeric", month: "2-digit", day: "2-digit" }).formatToParts(adesso);
  const p = (t: string) => parti.find((x) => x.type === t)?.value ?? "";
  return `${p("year")}-${p("month")}-${p("day")}`;
}
export const ora = (iso: string | number, fuso: string) =>
  new Intl.DateTimeFormat("en-GB", { timeZone: fuso, hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).format(typeof iso === "string" ? Date.parse(iso) : iso);
