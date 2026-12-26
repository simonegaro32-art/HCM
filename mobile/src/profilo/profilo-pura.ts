/**
 * Profilo e turni dell'operatore (W-APP-006, DEC-164). Logica pura: `GET /me/profile`, `GET /me/shifts`, periodi e testi. Sola
 * lettura: i dati li cambia la sede. Nessun mezzo e nessun conteggio del lavoro svolto (REQ-APP-006, REQ-APP-012).
 */
import { giorniDa, lunedi, oggiIn, ora, piuGiorni, piuMesi, primoDelMese } from "../agenda/date-pura";
import { chiama, type Fetch } from "../rete-pura";

export interface SedeProfilo { id: string; name: string; timezone: string }
export interface Trasferimento { site_name: string; timezone: string; starts_at: string; ends_at: string; current: boolean }
export interface Operatore { code: string; first_name: string; last_name: string; qualifications: string[]; main_site: SedeProfilo; current_site: SedeProfilo; transfers: Trasferimento[] }
/** `operator` assente: l'accesso non è ancora collegato a un operatore. */
export interface Profilo { username: string; operator: Operatore | null }
export interface Segmento { kind: "lavoro" | "pausa"; starts_at: string; ends_at: string }
export interface Turno { service_date: string; site_name: string; timezone: string; segments: Segmento[] }
export interface Assenza { starts_at: string; ends_at: string | null }
export interface Turni { items: Turno[]; absences: Assenza[]; timezone: string }

type Oggetto = Record<string, unknown>;
const oggetto = (v: unknown): v is Oggetto => typeof v === "object" && v !== null && !Array.isArray(v);
const istante = (v: unknown): v is string => typeof v === "string" && !Number.isNaN(Date.parse(v));
const testi = (o: Oggetto, ...k: string[]) => k.every((x) => typeof o[x] === "string");
const elenco = (v: unknown, buono: (x: Oggetto) => boolean): boolean => Array.isArray(v) && v.every((x) => oggetto(x) && buono(x));

export function validaProfilo(c: unknown): Profilo | null {
  if (!oggetto(c) || !testi(c, "username")) return null;
  const o = c["operator"];
  const sede = (s: unknown) => oggetto(s) && testi(s, "id", "name", "timezone");
  const buono =
    o === null ||
    (oggetto(o) && testi(o, "code", "first_name", "last_name") && Array.isArray(o["qualifications"]) && o["qualifications"].every((q) => typeof q === "string") && sede(o["main_site"]) && sede(o["current_site"]) &&
      elenco(o["transfers"], (t) => testi(t, "site_name", "timezone") && istante(t["starts_at"]) && istante(t["ends_at"]) && typeof t["current"] === "boolean"));
  return buono ? (c as unknown as Profilo) : null;
}
export function validaTurni(c: unknown): Turni | null {
  if (!oggetto(c) || !testi(c, "timezone")) return null;
  const buono =
    elenco(c["items"], (t) => testi(t, "site_name", "timezone") && /^\d{4}-\d{2}-\d{2}$/.test(String(t["service_date"])) && elenco(t["segments"], (s) => (s["kind"] === "lavoro" || s["kind"] === "pausa") && istante(s["starts_at"]) && istante(s["ends_at"]))) &&
    elenco(c["absences"], (a) => istante(a["starts_at"]) && (a["ends_at"] === null || istante(a["ends_at"])));
  return buono ? (c as unknown as Turni) : null;
}

export type EsitoLettura<T> = { tipo: "ok"; dati: T } | { tipo: "rete" } | { tipo: "errore"; stato: number };
async function leggi<T>(fetch: Fetch, url: string, valida: (c: unknown) => T | null): Promise<EsitoLettura<T>> {
  const x = await chiama(fetch, url, { headers: { "X-HCM-Client": "android" } });
  if (x === null) return { tipo: "rete" };
  const dati = x.r.ok ? valida(x.corpo) : null;
  return dati === null ? { tipo: "errore", stato: x.r.status } : { tipo: "ok", dati };
}
export const leggiProfilo = (fetch: Fetch, base: string) => leggi(fetch, `${base}/api/v1/me/profile`, validaProfilo);
export const leggiTurni = (fetch: Fetch, base: string, da: string, a: string) => leggi(fetch, `${base}/api/v1/me/shifts?from=${da}&to=${a}`, validaTurni);

// --- Periodi -----------------------------------------------------------------------------------------------------------

export type Periodo = "oggi" | "settimana" | "mese";
/** Che cosa si tiene sul telefono: dal lunedì in cui comincia il mese, 42 giorni (il massimo del server). Comprende sempre la settimana. */
export function finestraTurni(oggi: string): { da: string; a: string } {
  const da = lunedi(primoDelMese(oggi));
  return { da, a: piuGiorni(da, 41) };
}
export function giorniPeriodo(p: Periodo, oggi: string): string[] {
  if (p === "oggi") return [oggi];
  if (p === "settimana") return giorniDa(lunedi(oggi), 7);
  const primo = primoDelMese(oggi);
  const fine = piuMesi(oggi, 1);
  return giorniDa(primo, 31).filter((g) => g < fine);
}

// --- Testi -------------------------------------------------------------------------------------------------------------

/** «08:00–14:00, pausa 12:00–12:30». Le pause stanno fra parentesi di lavoro: si dicono, non si sommano. */
export function orarioTurno(t: Turno): string {
  const s = [...t.segments].sort((a, b) => Date.parse(a.starts_at) - Date.parse(b.starts_at));
  if (s.length === 0) return "senza orario";
  const tra = (a: string, b: string) => `${ora(a, t.timezone)}–${ora(b, t.timezone)}`;
  const pezzi: { da: string; a: string }[] = []; // lavoro e pause attaccati formano un pezzo solo
  for (const x of s) {
    const ultimo = pezzi.at(-1);
    if (ultimo !== undefined && Date.parse(x.starts_at) <= Date.parse(ultimo.a)) ultimo.a = Date.parse(x.ends_at) > Date.parse(ultimo.a) ? x.ends_at : ultimo.a;
    else pezzi.push({ da: x.starts_at, a: x.ends_at });
  }
  const pause = s.filter((x) => x.kind === "pausa").map((x) => tra(x.starts_at, x.ends_at));
  return `${pezzi.map((x) => tra(x.da, x.a)).join(" e ")}${pause.length > 0 ? `, pausa ${pause.join(" e ")}` : ""}`;
}
/** Il turno in cui si è adesso, pause comprese. */
export function turnoDiAdesso(t: Turni, adesso: number): { fine: string; timezone: string } | null {
  for (const x of t.items) {
    if (!x.segments.some((s) => Date.parse(s.starts_at) <= adesso && adesso < Date.parse(s.ends_at))) continue;
    if (t.absences.some((a) => Date.parse(a.starts_at) <= adesso && (a.ends_at === null || adesso < Date.parse(a.ends_at)))) return null;
    const fine = x.segments.filter((s) => s.kind === "lavoro").map((s) => s.ends_at).sort((a, b) => Date.parse(a) - Date.parse(b)).at(-1);
    return fine === undefined ? null : { fine, timezone: x.timezone };
  }
  return null;
}
const RISPOSTA_FRESCA_MS = 2 * 60_000;
/** In turno: vale la risposta della sede finché è fresca; poi, senza rete, resta ferma mentre l'ora va avanti e valgono i turni sul telefono. */
export const inTurno = (secondoLaSede: boolean, alle: number, t: Turni | null, adesso: number): boolean =>
  secondoLaSede && (adesso - alle < RISPOSTA_FRESCA_MS || t === null || turnoDiAdesso(t, adesso) !== null);
/** Le assenze di quel giorno, nell'ora della sede. */
export function assenzeDel(t: Turni, giorno: string): string[] {
  return t.absences.flatMap((a) => {
    const da = oggiIn(t.timezone, Date.parse(a.starts_at));
    const al = a.ends_at === null ? null : oggiIn(t.timezone, Date.parse(a.ends_at) - 1);
    if (giorno < da || (al !== null && giorno > al)) return [];
    const mezzanotte = a.ends_at !== null && oggiIn(t.timezone, Date.parse(a.ends_at)) !== giorno;
    const inizia = da === giorno && ora(a.starts_at, t.timezone) !== "00:00" ? `dalle ${ora(a.starts_at, t.timezone)}` : "";
    const finisce = a.ends_at !== null && !mezzanotte ? `alle ${ora(a.ends_at, t.timezone)}` : "";
    return [inizia === "" && finisce === "" ? "Assente tutto il giorno" : `Assente ${[inizia, finisce === "" ? "in poi" : inizia === "" ? `fino ${finisce}` : finisce].join(" ").trim()}`];
  });
}
