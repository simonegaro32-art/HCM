/**
 * Cercare nei propri messaggi e negli annunci (W-CHT-020; DEC-185…187). Logica pura: lettura, pagine, testi. Solo con la rete: nel
 * telefono restano gli ultimi messaggi, e una ricerca lì sembrerebbe completa senza esserlo. Parole e risultati non si conservano.
 */
import { validaAllegati, type Allegato } from "../file/file-pura";
import type { Fetch } from "../rete-pura";
import { leggi, type Destinatario, type Letto, type Urgenza } from "./messaggi-pura";

export const PAROLE_MASSIME = 80; // caratteri

export interface Trovato {
  id: string; kind: "sede" | "individuale" | "annuncio"; office_account_id: string | null; office_name: string | null; title: string | null; body: string; /** `body` è solo l'inizio. */ preview: boolean; /** Un annuncio archiviato o scaduto. */ archived_at: string | null;
  author_name: string; mine: boolean; sent_at: string; urgent: Urgenza | null; attachments: Allegato[]; /** Nel contenuto di quali file. */ found_in_files: string[];
}
export interface Risultati { items: Trovato[]; next_cursor: string | null; searches_files: boolean; pending_files: number; partial_files: number; unreadable_files: number }

type Oggetto = Record<string, unknown>;
const oggetto = (v: unknown): v is Oggetto => typeof v === "object" && v !== null;
const testi = (x: Oggetto, ...k: string[]) => k.every((y) => typeof x[y] === "string");
const vero = (x: Oggetto, ...k: string[]) => k.every((y) => typeof x[y] === "boolean");
const trovato = (x: unknown) =>
  oggetto(x) && testi(x, "id", "body", "author_name", "sent_at") && !Number.isNaN(Date.parse(x["sent_at"] as string)) && vero(x, "preview", "mine") && (x["archived_at"] === null || testi(x, "archived_at")) &&
  (x["kind"] === "sede" || (x["kind"] === "individuale" && testi(x, "office_account_id")) || (x["kind"] === "annuncio" && testi(x, "title"))) &&
  validaAllegati(x["attachments"]) && Array.isArray(x["found_in_files"]);
export const validaRisultati = (d: unknown): Risultati | null =>
  oggetto(d) && Array.isArray(d["items"]) && d["items"].every(trovato) && (d["next_cursor"] === null || testi(d, "next_cursor")) && vero(d, "searches_files") && ["pending_files", "partial_files", "unreadable_files"].every((k) => Number.isInteger(d[k])) ? (d as unknown as Risultati) : null;

export const cerca = (fetch: Fetch, base: string, parole: string, cursore?: string): Promise<Letto<Risultati>> =>
  leggi(fetch, `${base}/api/v1/me/chat/search?q=${encodeURIComponent(parole.trim())}${cursore === undefined ? "" : `&cursor=${encodeURIComponent(cursore)}`}`, validaRisultati);

/** La pagina dopo si aggiunge, senza doppioni. */
export function accoda(prima: Risultati, dopo: Risultati): Risultati {
  const visti = new Set(prima.items.map((x) => x.id));
  return { ...dopo, items: [...prima.items, ...dopo.items.filter((x) => !visti.has(x.id))] };
}

export const conversazioneDi = (x: Trovato): Destinatario | null =>
  x.kind === "sede" ? { tipo: "sede" } : x.kind === "individuale" && x.office_account_id !== null ? { tipo: "individuale", id: x.office_account_id, nome: x.office_name ?? "Ufficio" } : null;
export const titoloTrovato = (x: Trovato): string => (x.kind === "annuncio" ? `Annuncio: ${x.title}` : x.kind === "sede" ? "Ufficio della sede" : (x.office_name ?? "Ufficio"));
export function trovatoDentro(x: Trovato): string | null {
  const nomi = x.attachments.filter((f) => x.found_in_files.includes(f.id)).map((f) => f.name);
  return nomi.length === 0 ? null : `Trovato dentro ${nomi.length === 1 ? "il file" : "i file"} ${nomi.join(", ")}.`;
}

/** Che cosa la ricerca non ha potuto guardare: si dice sempre. */
export function nonGuardati(r: Risultati): string | null {
  if (!r.searches_files) return "Il tuo accesso non consente gli allegati: la ricerca guarda solo i testi e i nomi dei file.";
  const dalNome = (n: number) => (n === 1 ? "1 file si trova solo dal nome" : `${n} file si trovano solo dal nome`);
  const frasi = [
    r.pending_files > 0 ? `${dalNome(r.pending_files)}: la sede non ha ancora letto che cosa c'è scritto. Riprova più tardi.` : "",
    r.partial_files > 0 ? `${r.partial_files === 1 ? "1 file è stato letto" : `${r.partial_files} file sono stati letti`} solo in parte: una parola potrebbe essere nel resto.` : "",
    r.unreadable_files > 0 ? `${dalNome(r.unreadable_files)}: non si riesce a leggere che cosa c'è scritto.` : "",
  ].filter((x) => x !== "");
  return frasi.length === 0 ? null : frasi.join(" ");
}

export const PERCHE_NO = {
  rete: "Si cerca solo con la rete. Riprova quando c'è connessione.",
  negato: "Il tuo accesso non consente di cercare nei messaggi. Se ti serve qualcosa, chiama la sede.",
  parole: "Scrivi da una a otto parole, con lettere o numeri.",
  errore: "Ricerca non riuscita. Riprova più tardi.",
} as const;
export const perche = (e: Exclude<Letto<unknown>, { tipo: "ok" }>): keyof typeof PERCHE_NO => (e.tipo === "rete" ? "rete" : e.stato === 403 ? "negato" : e.stato === 422 ? "parole" : "errore");
