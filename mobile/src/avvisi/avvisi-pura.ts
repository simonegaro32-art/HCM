/**
 * Avvisi della sede per l'operatore (W-APP-008, W-LIF-006, DEC-162). Logica pura: lettura di `GET /me/notifications`, ordine e testi.
 *
 * Il server non manda nomi né indirizzi: qui si dice che cosa è cambiato, per quando e in quale sede. Un avviso non cambia nulla:
 * porta alla visita, se è ancora dell'operatore. Letto vale per lui solo e solo fino alla novità che ha davanti.
 */
import { giornoLungo, oggiIn, ora } from "../agenda/date-pura";
import { chiama, type Fetch } from "../rete-pura";

export type Gravita = "urgente" | "importante" | "informativa";
export interface Avviso {
  id: string; site_name: string; timezone: string; category: string; code: string; severity: Gravita;
  starts_at: string | null;
  /** Solo se la visita è ancora sua. */
  visit_id: string | null;
  last_at: string;
  read: boolean;
}
export interface Avvisi { items: Avviso[]; /** Ce ne sono altri: qui i più importanti. */ truncated?: boolean; unread_count: number; on_shift: boolean; /** Da quando è in turno, senza interruzioni. Assente nelle copie salvate da una versione di prima. */ on_shift_since?: string | null; as_of: string }

const istante = (v: unknown): v is string => typeof v === "string" && !Number.isNaN(Date.parse(v));
const GRAVITA = new Set<unknown>(["urgente", "importante", "informativa"]);

export function validaAvvisi(corpo: unknown): Avvisi | null {
  if (typeof corpo !== "object" || corpo === null) return null;
  const c = corpo as Record<string, unknown>;
  if (!Array.isArray(c["items"]) || typeof c["on_shift"] !== "boolean" || typeof c["unread_count"] !== "number" || (c["truncated"] !== undefined && typeof c["truncated"] !== "boolean") || !istante(c["as_of"])) return null;
  if (c["on_shift_since"] !== undefined && c["on_shift_since"] !== null && !istante(c["on_shift_since"])) return null;
  const buono = (c["items"] as unknown[]).every((v) => {
    if (typeof v !== "object" || v === null) return false;
    const x = v as Record<string, unknown>;
    return (
      ["id", "site_name", "timezone", "category", "code"].every((k) => typeof x[k] === "string") && GRAVITA.has(x["severity"]) && istante(x["last_at"]) && typeof x["read"] === "boolean" &&
      (x["starts_at"] === null || istante(x["starts_at"])) && (x["visit_id"] === null || typeof x["visit_id"] === "string")
    );
  });
  return buono ? (corpo as Avvisi) : null;
}

const CLIENT = { "X-HCM-Client": "android" };
export async function leggiAvvisi(fetch: Fetch, base: string): Promise<{ tipo: "ok"; dati: Avvisi } | { tipo: "rete" } | { tipo: "errore"; stato: number }> {
  const x = await chiama(fetch, `${base}/api/v1/me/notifications`, { headers: CLIENT });
  if (x === null) return { tipo: "rete" };
  const dati = x.r.ok ? validaAvvisi(x.corpo) : null;
  return dati === null ? { tipo: "errore", stato: x.r.status } : { tipo: "ok", dati };
}
/** `false`: la sede non l'ha saputo, si ridirà. */
export async function segnaLetto(fetch: Fetch, base: string, id: string, last_at: string): Promise<boolean> {
  const x = await chiama(fetch, `${base}/api/v1/me/notifications/${encodeURIComponent(id)}/read`, { method: "POST", headers: { ...CLIENT, "content-type": "application/json" }, body: JSON.stringify({ last_at }) });
  return x !== null && (x.r.ok || x.r.status === 404);
}

/** Con i segni di lettura fatti sul telefono; prima quelli urgenti da leggere, poi dal più recente come li manda il server. */
export function conLetti(a: Avvisi, letti: ReadonlyMap<string, string>): Avviso[] {
  const tutti = a.items.map((x) => (x.read || letti.get(x.id) !== x.last_at ? x : { ...x, read: true }));
  const primi = (x: Avviso) => !x.read && x.severity === "urgente";
  return [...tutti.filter(primi), ...tutti.filter((x) => !primi(x))];
}

/** La striscia: solo in turno e solo per ciò che cambia il lavoro (REQ-APP-008). */
export function testoBanda(avvisi: readonly Avviso[], turno: boolean): string | null {
  const nuovi = avvisi.filter((a) => !a.read && a.severity !== "informativa");
  if (!turno || nuovi[0] === undefined) return null;
  return nuovi.length === 1 ? `${titoloAvviso(nuovi[0])}.` : `${nuovi.length} avvisi da leggere. ${titoloAvviso(nuovi[0])}.`;
}

/**
 * La striscia dei messaggi e degli annunci da leggere (W-CHT-013, W-CHT-015, DEC-189): solo in turno, anche durante una visita o una
 * pausa. Fuori turno niente, nemmeno per ciò che è urgente. `primaDelTurno`: sono arrivati tutti prima che cominciasse, o prima della sua seconda parte.
 */
export function testoNovita(messaggi: number, annunci: number, primaDelTurno: boolean, turno: boolean): string | null {
  if (!turno || messaggi + annunci === 0) return null;
  const parti = [messaggi > 0 ? `${messaggi} ${messaggi === 1 ? "messaggio" : "messaggi"}` : "", annunci > 0 ? `${annunci} ${annunci === 1 ? "annuncio" : "annunci"}` : ""].filter((x) => x !== "");
  return `${primaDelTurno ? "Arrivati prima di questo turno: " : ""}${parti.join(" e ")} da leggere.`;
}

// --- Testi -------------------------------------------------------------------------------------------------------------

const TITOLI: Record<string, string> = {
  visita_assegnata: "Hai una visita nuova", visita_tolta: "Una visita non è più tua", visita_annullata: "Visita annullata: non andare", visita_spostata: "Visita spostata", visita_modificata: "Visita modificata",
  visita_riaperta: "Visita riaperta: va chiusa di nuovo", istruzioni_cambiate: "Istruzioni della sede cambiate", ritardo_segnalato: "Orario previsto cambiato",
  registrazione_accettata: "Registrazione controllata: è valida", registrazione_non_accettata: "Registrazione controllata: non è valida",
  domicilio_corretto: "La sede ha corretto l'indirizzo che hai segnalato", domicilio_non_corretto: "La sede non ha accettato l'indirizzo che hai segnalato",
};
export const titoloAvviso = (a: Pick<Avviso, "code">) => TITOLI[a.code] ?? "Novità dalla sede";
export const testoGravita = (g: Gravita) => (g === "urgente" ? "Urgente" : g === "importante" ? "Importante" : null);
const ARGOMENTI: Record<string, string> = { visita: "Visite", istruzioni: "Istruzioni", ritardo: "Orari", registrazione: "Registrazioni", domicilio: "Indirizzi" };
export const testoArgomento = (c: string) => ARGOMENTI[c] ?? "Altro";

/** «Per la visita di oggi alle 09:00», nell'ora della sede. */
export function perQuando(a: Pick<Avviso, "starts_at" | "timezone">, adesso: number): string | null {
  if (a.starts_at === null) return null;
  const giorno = oggiIn(a.timezone, Date.parse(a.starts_at));
  return `Per la visita ${giorno === oggiIn(a.timezone, adesso) ? "di oggi" : `di ${giornoLungo(giorno)}`} alle ${ora(a.starts_at, a.timezone)}`;
}
export const arrivato = (a: Pick<Avviso, "last_at" | "timezone">, adesso: number) => {
  const giorno = oggiIn(a.timezone, Date.parse(a.last_at));
  return `${giorno === oggiIn(a.timezone, adesso) ? "Oggi" : giornoLungo(giorno)} alle ${ora(a.last_at, a.timezone)}`;
};
