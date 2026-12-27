/**
 * Messaggi con l'ufficio (W-CHT-001, W-CHT-002, W-CHT-004, W-CHT-014, W-CHT-019; DEC-172…175). Logica pura: letture,
 * unione con ciò che è ancora sul telefono, testi.
 *
 * Si scrive a qualcuno, non «in una conversazione»: così si comincia anche senza rete. Il messaggio parte con la coda, come ogni
 * registrazione. Il server manda solo la sede in cui si lavora adesso.
 */
import { giornoLungo, oggiIn, ora } from "../agenda/date-pura";
import { quantiAllegati, TESTO_PROBLEMA, validaAllegati, type Allegato, type FileInUscita, type ProblemaFile } from "../file/file-pura";
import { chiama, type Fetch } from "../rete-pura";

export const TIPO_MESSAGGIO = "chat.message_sent";
export const TESTO_MASSIMO = 2000;
/** Quanti messaggi per conversazione restano sul telefono (VALORE PROVVISORIO). */
export const MESSAGGI_SUL_TELEFONO = 50;

export type Lato = "operatore" | "ufficio";
/** Un messaggio urgente: nessuno l'ha ancora preso, qualcuno se ne occupa, o è risolto e si legge com'è finita. */
export interface Urgenza { state: "in_attesa" | "in_carico" | "risolta"; assigned_name: string | null; outcome: string | null }
export interface MessaggioChat {
  id: string; sequence: number; author_side: Lato; author_name: string; mine: boolean; body: string; written_at: string; sent_at: string;
  /** Solo per i propri: l'id della voce della coda. */
  client_message_id: string | null;
  /** Com'era alla lettura; assente nelle copie salvate da una versione di prima. */
  urgent?: Urgenza | null;
  /** Assente nelle copie salvate da una versione di prima. */
  attachments?: Allegato[];
}
export interface Pagina { items: MessaggioChat[]; has_more: boolean }
export interface Conversazione {
  id: string; kind: "sede" | "individuale"; site_id: string; office_account_id: string | null; office_name: string | null; last_sequence: number; read_sequence: number; unread_count: number;
  last_message: { author_side: Lato; author_name: string; preview: string; sent_at: string; attachment_count?: number };
  can_write: boolean;
  /** Tutte quelle aperte e le ultime risolte: cambiano senza un messaggio nuovo. */
  urgent_cases?: (Urgenza & { message_id: string })[];
}
export interface Persona { account_id: string; name: string }
export interface Chat { site: { site_id: string; site_name: string; timezone: string } | null; /** Può scrivere a tutto l'ufficio. */ site_channel: boolean; /** Può segnare un messaggio come urgente. */ can_mark_urgent?: boolean; /** Può allegare e aprire file. */ can_attach?: boolean; items: Conversazione[]; people: Persona[]; unread_count: number; as_of: string }

/** A chi si scrive: tutto l'ufficio della sede, o una persona sola. */
export type Destinatario = { tipo: "sede" } | { tipo: "individuale"; id: string; nome: string };
export const chiaveDi = (d: Destinatario) => (d.tipo === "sede" ? "sede" : d.id);
export const conversazioneCon = (c: Chat, d: Destinatario) => c.items.find((x) => (d.tipo === "sede" ? x.kind === "sede" : x.kind === "individuale" && x.office_account_id === d.id));

// --- Lettura -----------------------------------------------------------------------------------------------------------

type Oggetto = Record<string, unknown>;
const oggetto = (v: unknown): v is Oggetto => typeof v === "object" && v !== null;
const istante = (v: unknown): v is string => typeof v === "string" && !Number.isNaN(Date.parse(v));
const testi = (x: Oggetto, ...k: string[]) => k.every((y) => typeof x[y] === "string");
const testoONulla = (v: unknown) => v === null || typeof v === "string";
const numeri = (x: Oggetto, ...k: string[]) => k.every((y) => Number.isInteger(x[y]));
const lato = (v: unknown) => v === "operatore" || v === "ufficio";

const urgenza = (v: unknown) => oggetto(v) && (v["state"] === "in_attesa" || v["state"] === "in_carico" || v["state"] === "risolta") && testoONulla(v["assigned_name"]) && testoONulla(v["outcome"]);
const urgenze = (v: unknown) => v === undefined || (Array.isArray(v) && v.every((u) => urgenza(u) && testi(u as Oggetto, "message_id")));
const conversazione = (x: unknown) =>
  oggetto(x) && testi(x, "id", "site_id") && (x["kind"] === "sede" || (x["kind"] === "individuale" && testi(x, "office_account_id"))) && testoONulla(x["office_name"]) && numeri(x, "last_sequence", "read_sequence", "unread_count") &&
  typeof x["can_write"] === "boolean" && urgenze(x["urgent_cases"]) && oggetto(x["last_message"]) && lato(x["last_message"]["author_side"]) && testi(x["last_message"], "author_name", "preview") && istante(x["last_message"]["sent_at"]);
export function validaChat(d: unknown): Chat | null {
  if (!oggetto(d) || !Array.isArray(d["items"]) || !Array.isArray(d["people"]) || typeof d["site_channel"] !== "boolean" || !numeri(d, "unread_count") || !istante(d["as_of"])) return null;
  if (["can_mark_urgent", "can_attach"].some((k) => d[k] !== undefined && typeof d[k] !== "boolean")) return null;
  if (d["site"] !== null && !(oggetto(d["site"]) && testi(d["site"], "site_id", "site_name", "timezone"))) return null;
  return d["items"].every(conversazione) && d["people"].every((p) => oggetto(p) && testi(p, "account_id", "name")) ? (d as unknown as Chat) : null;
}
const messaggio = (x: unknown) =>
  oggetto(x) && testi(x, "id", "author_name", "body") && numeri(x, "sequence") && lato(x["author_side"]) && typeof x["mine"] === "boolean" && istante(x["written_at"]) && istante(x["sent_at"]) && testoONulla(x["client_message_id"]) && (x["urgent"] === undefined || x["urgent"] === null || urgenza(x["urgent"])) && validaAllegati(x["attachments"]);
export function validaPagina(d: unknown): Pagina | null {
  return oggetto(d) && Array.isArray(d["items"]) && typeof d["has_more"] === "boolean" && d["items"].every(messaggio) ? (d as unknown as Pagina) : null;
}

const CLIENT = { "X-HCM-Client": "android" };
export type Letto<T> = { tipo: "ok"; dati: T } | { tipo: "rete" } | { tipo: "errore"; stato: number };
export async function leggi<T>(fetch: Fetch, url: string, valida: (d: unknown) => T | null): Promise<Letto<T>> {
  const x = await chiama(fetch, url, { headers: CLIENT });
  if (x === null) return { tipo: "rete" };
  const dati = x.r.ok ? valida(x.corpo) : null;
  return dati === null ? { tipo: "errore", stato: x.r.status } : { tipo: "ok", dati };
}
export const leggiChat = (fetch: Fetch, base: string) => leggi(fetch, `${base}/api/v1/me/conversations`, validaChat);
export const leggiPagina = (fetch: Fetch, base: string, id: string, prima?: number) =>
  leggi(fetch, `${base}/api/v1/me/conversations/${encodeURIComponent(id)}/messages${prima === undefined ? "" : `?before=${prima}`}`, validaPagina);
/** `false`: la sede non l'ha saputo, si ridirà. */
export async function segnaLetti(fetch: Fetch, base: string, id: string, fino: number): Promise<boolean> {
  const x = await chiama(fetch, `${base}/api/v1/me/conversations/${encodeURIComponent(id)}/read-cursor`, { method: "POST", headers: { ...CLIENT, "content-type": "application/json" }, body: JSON.stringify({ last_seen_sequence: fino }) });
  return x !== null && (x.r.ok || x.r.status === 404);
}

/** Ciò che c'è già più una pagina appena letta, in ordine e senza doppioni. Se in mezzo manca qualcosa resta solo la più nuova. */
export function unisci(prima: Pagina | undefined, nuova: Pagina): Pagina {
  if (prima === undefined || prima.items.length === 0) return nuova;
  if (nuova.items.length === 0) return prima;
  const [vecchi, recenti] = prima.items[0]!.sequence <= nuova.items[0]!.sequence ? [prima, nuova] : [nuova, prima];
  if (ultimoNumero(vecchi) + 1 < recenti.items[0]!.sequence) return recenti;
  const tutti = new Map([...prima.items, ...nuova.items].map((m) => [m.sequence, m]));
  return { items: [...tutti.values()].sort((a, b) => a.sequence - b.sequence), has_more: vecchi.has_more };
}
export const ultimoNumero = (p: Pagina | undefined): number => p?.items.at(-1)?.sequence ?? 0;
/** La parte che si conserva sul telefono. */
export const daConservare = (p: Pagina): Pagina => ({ items: p.items.slice(-MESSAGGI_SUL_TELEFONO), has_more: p.has_more || p.items.length > MESSAGGI_SUL_TELEFONO });

/** Quanti da leggere, contando ciò che si è appena letto qui e la sede non sa ancora. */
export function daLeggere(c: Conversazione, letto: number | undefined, p: Pagina | undefined): number {
  if (letto === undefined || letto <= c.read_sequence) return c.unread_count;
  if (letto >= c.last_sequence) return 0;
  return Math.min(c.unread_count, p?.items.filter((m) => m.author_side === "ufficio" && m.sequence > letto).length ?? c.unread_count);
}

/** Fra quelli da leggere ce ne sono di più vecchi dei messaggi caricati: finché non si caricano non sono letti. */
export const mancano = (c: Conversazione, p: Pagina | undefined): boolean =>
  p?.has_more === true && c.unread_count > 0 && p.items.filter((m) => m.author_side === "ufficio" && m.sequence > c.read_sequence).length < c.unread_count;

// --- Scrivere ----------------------------------------------------------------------------------------------------------

/** Il testo come lo salva la sede; `null` se è vuoto. */
export function testoPulito(t: string): string | null {
  // eslint-disable-next-line no-control-regex
  const x = t.replace(/\r\n?/g, "\n").replace(/[\u0000-\u0008\u000b-\u001f\u007f-\u009f]/g, "").trim();
  return x === "" ? null : x.slice(0, TESTO_MASSIMO);
}
export const contenutoMessaggio = (d: Destinatario, sede: string, testo: string, urgente = false, file: readonly string[] = []): { target_id: string; payload: Record<string, string> } => ({
  target_id: d.tipo === "sede" ? sede : d.id, payload: { kind: d.tipo, site_id: sede, body: testo, ...(urgente && d.tipo === "sede" ? { urgent: "true" } : {}), ...(file.length > 0 ? { attachments: file.join() } : {}) }, // urgente solo a tutto l'ufficio: chiunque deve poterla prendere
});

/** Gli id dei file di un messaggio che è ancora una registrazione. */
export const fileDi = (payload: Readonly<Record<string, string>> | undefined): string[] => payload?.["attachments"]?.split(",") ?? [];

// --- Ciò che si vede ---------------------------------------------------------------------------------------------------

/** `sede`: la sede l'ha preso. `attesa`: è ancora sul telefono. `respinto`: non è partito e non partirà. */
export type StatoRiga = "sede" | "attesa" | "respinto";
export interface Riga { chiave: string; mio: boolean; autore: string; testo: string; quando: string; scritto: string; stato: StatoRiga; codice?: string | undefined; file: FileDiRiga[]; /** `nota`: la sede non ha ancora detto a che punto è. */ urgente?: Urgenza | "nota" }
/** `sede`: si apre dalla sede. `telefono`: è un file scelto qui, che la sede non ha ancora dato indietro. */
export type FileDiRiga = { da: "sede"; f: Allegato } | { da: "telefono"; f: FileInUscita };
export interface Locale { id: string; target_id: string; occurred_at: string; payload: Readonly<Record<string, string>>; stato: StatoRiga; codice?: string | undefined }

const conUrgenza = (u: Urgenza | "nota" | null) => (u === null ? {} : { urgente: u });
/** L'elenco delle conversazioni è più nuovo dei messaggi salvati, e ha tutte quelle aperte: una che non c'è più è risolta. */
function urgenzaDi(m: MessaggioChat, c: Conversazione | undefined): Urgenza | null {
  if (m.urgent === undefined || m.urgent === null) return null;
  const adesso = c?.urgent_cases?.find((u) => u.message_id === m.id);
  if (adesso !== undefined) return adesso;
  return c?.urgent_cases !== undefined && m.sequence <= c.last_sequence && m.urgent.state !== "risolta" ? { state: "risolta", assigned_name: null, outcome: null } : m.urgent;
}

/** Ciò che la sede conosce, nel suo ordine, poi i propri messaggi che quella lettura non comprende ancora. Uno non accettato sta
 * dove è stato scritto: in fondo sembrerebbe sempre l'ultimo. */
export function righe(d: Destinatario, sede: string, p: Pagina | undefined, locali: readonly Locale[], c?: Conversazione, file: ReadonlyMap<string, FileInUscita> = new Map()): Riga[] {
  const noti = new Set(p?.items.map((m) => m.client_message_id));
  const miei = locali.filter((l) => l.payload["kind"] === d.tipo && l.payload["site_id"] === sede && (d.tipo === "sede" || l.target_id === d.id) && !noti.has(l.id));
  const tutte = [
    ...(p?.items ?? []).map((m): Riga => ({ chiave: m.id, mio: m.mine, autore: m.mine ? "Tu" : m.author_name, testo: m.body, quando: m.sent_at, scritto: m.written_at, stato: "sede", file: (m.attachments ?? []).map((f) => ({ da: "sede", f })), ...conUrgenza(urgenzaDi(m, c)) })),
    ...miei.map((l): Riga => ({ chiave: l.id, mio: true, autore: "Tu", testo: l.payload["body"] ?? "", quando: l.occurred_at, scritto: l.occurred_at, stato: l.stato, codice: l.codice, file: fileDi(l.payload).flatMap((id) => (file.has(id) ? [{ da: "telefono" as const, f: file.get(id)! }] : [])), ...conUrgenza(l.payload["urgent"] === "true" ? "nota" : null) })),
  ];
  const viste = tutte.filter((r) => r.stato !== "respinto");
  for (const r of tutte.filter((x) => x.stato === "respinto")) {
    const i = viste.findIndex((v) => v.stato !== "respinto" && Date.parse(v.quando) > Date.parse(r.quando));
    viste.splice(i < 0 ? viste.length : i, 0, r);
  }
  return viste;
}

/** Nell'elenco delle conversazioni: il testo, o quanti file se non c'è altro. */
export const inBreve = (testo: string, allegati: number): string => [testo, allegati > 0 ? quantiAllegati(allegati) : ""].filter((x) => x !== "").join(" · ");

export const titoloDi = (d: Destinatario) => (d.tipo === "sede" ? "Ufficio della sede" : d.nome);
export const chiLegge = (d: Destinatario, sede: string) =>
  d.tipo === "sede" ? `Lo legge tutto l'ufficio della sede ${sede}. Gli altri operatori no.` : `Lo leggete solo tu e ${d.nome}. Il resto dell'ufficio no.`;

export function quandoRiga(iso: string, fuso: string, adesso: number): string {
  const giorno = oggiIn(fuso, Date.parse(iso));
  return `${giorno === oggiIn(fuso, adesso) ? "" : `${giornoLungo(giorno)}, `}${ora(iso, fuso)}`;
}
/** Sotto a un messaggio: dove si trova, sempre a parole. Niente «letto»: la sede non dice chi l'ha aperto. */
export function testoStato(r: Riga, fuso: string, problema: ProblemaFile | null = null): string | null {
  const conFile = r.file.some((x) => x.da === "telefono" && x.f.stato !== "pronto");
  if (r.stato === "attesa" && conFile && problema !== null) return `In attesa: ${TESTO_PROBLEMA[problema]}`;
  if (r.stato === "attesa") return conFile ? "In attesa: parte da solo, dopo i suoi file, appena c'è rete." : "In attesa: parte da solo appena c'è rete.";
  if (r.stato === "respinto") return "Non inviato: la sede non ce l'ha.";
  if (Date.parse(r.quando) - Date.parse(r.scritto) > 120_000) return `Scritto ${oggiIn(fuso, Date.parse(r.scritto)) === oggiIn(fuso, Date.parse(r.quando)) ? "alle " : ""}${quandoRiga(r.scritto, fuso, Date.parse(r.quando))}, inviato quando è tornata la rete.`;
  return r.mio ? "Inviato" : null;
}

/** A che punto è un messaggio urgente. Finché è sul telefono nessuno lo sa: si dice di telefonare. */
export function testoUrgenza(r: Riga): string | null {
  if (r.urgente === undefined) return null;
  if (r.stato === "attesa") return "Urgente, ma l'ufficio non l'ha ancora ricevuto. Se non puoi aspettare, telefona.";
  if (r.stato === "respinto") return "Urgente: l'ufficio non l'ha ricevuto. Telefona.";
  if (r.urgente === "nota") return "Urgente: l'ufficio l'ha ricevuto.";
  const chi = r.urgente.assigned_name;
  if (r.urgente.state === "in_attesa") return "Urgente: nessuno se ne occupa ancora. Se non puoi aspettare, telefona.";
  if (r.urgente.state === "in_carico") return `Urgente: se ne occupa ${chi ?? "l'ufficio"}.`;
  return `Urgente, risolto${chi === null ? "" : ` da ${chi}`}${r.urgente.outcome === null ? "." : `: ${r.urgente.outcome}`}`;
}
/** Nell'elenco: le urgenze ancora aperte. Le dice la sede, anche se il messaggio non è fra quelli sul telefono. */
export function urgenzeAperte(c: Conversazione | undefined, righe: readonly Riga[]): string | null {
  const tutte = c?.urgent_cases ?? righe.flatMap((r) => (r.stato === "sede" && typeof r.urgente === "object" ? [r.urgente] : []));
  const di = (stato: Urgenza["state"]) => tutte.filter((u) => u.state === stato).length;
  const [attesa, carico] = [di("in_attesa"), di("in_carico")];
  return attesa > 0 ? `${attesa} ${attesa === 1 ? "urgente che aspetta" : "urgenti che aspettano"}` : carico > 0 ? `${carico} ${carico === 1 ? "urgente" : "urgenti"} in carico all'ufficio` : null;
}
/** Che cosa parte. `negato`: era segnato urgente ma nel frattempo non si può più: non deve partire come normale credendolo urgente. */
export const comeParte = (segnato: boolean, puo: boolean): "urgente" | "normale" | "negato" => (segnato ? (puo ? "urgente" : "negato") : "normale");
