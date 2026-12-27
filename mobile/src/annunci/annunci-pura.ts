/**
 * Annunci della sede (W-CHT-010, W-CHT-011, W-CHT-012, W-CHT-014; DEC-178…180). Logica pura: letture e testi.
 *
 * Solo lettura: non si risponde e non si conferma niente. Quelli attivi stanno sul telefono con il testo intero, l'archivio si legge
 * con la rete. Aprirne uno si dice alla sede, anche ore dopo: vuol dire «aperto», non «capito».
 */
import { giornoLungo, oggiIn } from "../agenda/date-pura";
import { validaAllegati, type Allegato } from "../file/file-pura";
import { chiama, type Fetch } from "../rete-pura";
import { leggi, type Letto } from "../messaggi/messaggi-pura";

export interface Annuncio {
  id: string; title: string; preview: string; author_name: string; published_at: string;
  /** Mezzanotte dopo l'ultimo giorno: da lì è in archivio, anche se il telefono non ha rete. */
  expires_at: string | null;
  archived_at: string | null;
  /** La prima volta che l'operatore l'ha aperto, da qualunque telefono. */
  opened_at: string | null;
  /** Assente nelle copie salvate da una versione di prima. */
  attachments?: Allegato[];
}
export interface AnnuncioIntero extends Annuncio { body: string }
export interface Annunci { site: { site_id: string; site_name: string; timezone: string } | null; items: Annuncio[]; /** Solo l'archivio: ce ne sono di più vecchi. */ has_more: boolean; /** Può aprire i file allegati. */ can_attach?: boolean; as_of: string }

type Oggetto = Record<string, unknown>;
const oggetto = (v: unknown): v is Oggetto => typeof v === "object" && v !== null;
const istante = (v: unknown): v is string => typeof v === "string" && !Number.isNaN(Date.parse(v));
const testi = (x: Oggetto, ...k: string[]) => k.every((y) => typeof x[y] === "string");
const annuncio = (x: unknown): x is Oggetto =>
  oggetto(x) && testi(x, "id", "title", "preview", "author_name") && istante(x["published_at"]) && ["expires_at", "archived_at", "opened_at"].every((k) => x[k] === null || istante(x[k])) && validaAllegati(x["attachments"]);
export function validaAnnunci(d: unknown): Annunci | null {
  if (!oggetto(d) || !Array.isArray(d["items"]) || typeof d["has_more"] !== "boolean" || !istante(d["as_of"])) return null;
  if (d["can_attach"] !== undefined && typeof d["can_attach"] !== "boolean") return null;
  if (d["site"] !== null && !(oggetto(d["site"]) && testi(d["site"], "site_id", "site_name", "timezone"))) return null;
  return d["items"].every(annuncio) ? (d as unknown as Annunci) : null;
}
export const validaIntero = (d: unknown): AnnuncioIntero | null => (annuncio(d) && testi(d, "body") ? (d as unknown as AnnuncioIntero) : null);

const RADICE = "/api/v1/me/announcements";
export const leggiAnnunci = (fetch: Fetch, base: string): Promise<Letto<Annunci>> => leggi(fetch, `${base}${RADICE}`, validaAnnunci);
export const leggiArchivio = (fetch: Fetch, base: string, prima?: string): Promise<Letto<Annunci>> =>
  leggi(fetch, `${base}${RADICE}?state=archiviati${prima === undefined ? "" : `&before=${encodeURIComponent(prima)}`}`, validaAnnunci);
export const leggiAnnuncio = (fetch: Fetch, base: string, id: string): Promise<Letto<AnnuncioIntero>> => leggi(fetch, `${base}${RADICE}/${encodeURIComponent(id)}`, validaIntero);
/** La rilettura dell'inizio dell'archivio non toglie le pagine già caricate; se non si toccano più, si riparte dall'inizio. */
export function unisciArchivio(prima: { voci: Annuncio[]; altri: boolean } | null, dati: Annunci): { voci: Annuncio[]; altri: boolean } {
  const nuovi = new Set(dati.items.map((a) => a.id));
  if (prima === null || !prima.voci.some((a) => nuovi.has(a.id))) return { voci: dati.items, altri: dati.has_more };
  return { voci: [...dati.items, ...prima.voci.filter((a) => !nuovi.has(a.id))], altri: prima.altri };
}
/** `rete`, `no`: la sede non l'ha saputo, si ridirà. `rifiutato`: in quel momento l'annuncio non era per lui; ripeterlo non serve. */
export async function segnaAperto(fetch: Fetch, base: string, id: string, quando: string): Promise<"si" | "no" | "rete" | "rifiutato"> {
  const x = await chiama(fetch, `${base}${RADICE}/${encodeURIComponent(id)}/view`, { method: "POST", headers: { "X-HCM-Client": "android", "content-type": "application/json" }, body: JSON.stringify({ opened_at: quando }) });
  return x === null ? "rete" : x.r.ok ? "si" : x.r.status === 404 || x.r.status === 422 ? "rifiutato" : "no";
}

export const scaduto = (a: Pick<Annuncio, "expires_at">, adesso: number): boolean => a.expires_at !== null && Date.parse(a.expires_at) <= adesso;

const giorno = (iso: string | number, fuso: string) => giornoLungo(oggiIn(fuso, typeof iso === "number" ? iso : Date.parse(iso)));
/** «Anna Ufficio, lunedì 14 dicembre» e fino a quando vale, nei giorni della sede. */
export const firma = (a: Pick<Annuncio, "author_name" | "published_at">, fuso: string): string => `${a.author_name}, ${giorno(a.published_at, fuso)}`;
export function validita(a: Pick<Annuncio, "expires_at" | "archived_at">, fuso: string, adesso: number): string | null {
  if (a.archived_at !== null || scaduto(a, adesso)) return "In archivio: non vale più.";
  return a.expires_at === null ? null : `Vale fino a ${giorno(Date.parse(a.expires_at) - 1, fuso)} compreso.`;
}
