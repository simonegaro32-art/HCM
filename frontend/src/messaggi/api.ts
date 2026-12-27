// Messaggi con gli operatori (W-CHT-001, W-CHT-002, W-CHT-019). Tipi solo dal contratto OpenAPI. Che cosa si può leggere
// lo decide il server: le conversazioni individuali dei colleghi non arrivano nemmeno come numero.
import type { components } from "@hcm/api-types";
import type { Luogo } from "../hub/api";
import { prova } from "../operatori/api";

type S = components["schemas"];
export type Elenco = S["MesElenco"];
export type Conversazione = S["MesConversazione"];
export type MessaggioChat = S["MesMessaggio"];
export type Pagina = S["MesPagina"];
/** Con chi: resta la stessa prima e dopo il primo messaggio. */
export type Destinazione = Pick<S["MesInvia"], "kind" | "operator_id">;
/** Ogni quanto si rilegge, con la pagina aperta e dal menu (VALORI PROVVISORI). */
export const RILETTURA_CHAT_MS = 10_000;
export const RILETTURA_MENU_MS = 30_000;
export const TESTO_MASSIMO = 2000;

const dove = ({ tenantId, siteId }: Pick<Luogo, "tenantId" | "siteId">) => ({ tenant_id: tenantId, site_id: siteId });

export const leggiConversazioni = (l: Luogo, segnale?: AbortSignal, operatore?: string) =>
  prova<Elenco>(() => l.client.GET("/api/v1/tenants/{tenant_id}/sites/{site_id}/conversations", { params: { path: dove(l), query: operatore ? { operator: operatore } : {} }, ...(segnale ? { signal: segnale } : {}) }));

export const leggiMessaggi = (l: Luogo, id: string, prima?: number, segnale?: AbortSignal) =>
  prova<Pagina>(() =>
    l.client.GET("/api/v1/tenants/{tenant_id}/sites/{site_id}/conversations/{conversation_id}/messages", {
      params: { path: { ...dove(l), conversation_id: id }, query: prima ? { before: prima } : {} },
      ...(segnale ? { signal: segnale } : {}),
    }),
  );

export const inviaMessaggio = (l: Luogo, corpo: S["MesInvia"]) =>
  prova<S["MesInviato"]>(() => l.client.POST("/api/v1/tenants/{tenant_id}/sites/{site_id}/conversations/messages", { params: { path: dove(l) }, body: corpo }));

export const segnaLetti = (l: Luogo, id: string, fino: number) =>
  prova<true>(async () => {
    const r = await l.client.POST("/api/v1/tenants/{tenant_id}/sites/{site_id}/conversations/{conversation_id}/read-cursor", { params: { path: { ...dove(l), conversation_id: id } }, body: { last_seen_sequence: fino } });
    return r.response.status === 204 ? { data: true, response: r.response } : r;
  });

/** Il messaggio appena inviato si aggiunge solo se viene subito dopo quelli che si vedono: altrimenti in mezzo ce n'è uno da leggere. */
export function aggiungi(p: Pagina | null, m: MessaggioChat): Pagina | null {
  const ultimo = p?.items.at(-1)?.sequence ?? 0;
  return m.sequence === ultimo + 1 ? unisci(p, { items: [m], has_more: false }) : p;
}

/** Un messaggio che non è partito mentre si guardava altro: si dice finché non si riapre quella conversazione. */
export type Fermo = Destinazione & { nome: string; errore: string };
export function leggiFermi(testo: string): Fermo[] {
  return testo ? (JSON.parse(testo) as Fermo[]) : [];
}

export const stessa = (a: Destinazione, b: Destinazione) => a.kind === b.kind && a.operator_id === b.operator_id;

/** Fra quelli da leggere ce ne sono di più vecchi dei messaggi caricati: finché non si caricano non sono letti. */
export const mancano = (p: Pagina | null, daLeggere: number) =>
  p?.has_more === true && p.items.filter((m) => m.author_side === "operatore").length < daLeggere;

/** Mette insieme ciò che c'è e una pagina appena letta, senza doppioni e in ordine. Se in mezzo manca qualcosa tiene solo la pagina
 * più nuova: un buco non si vedrebbe. */
export function unisci(prima: Pagina | null, nuova: Pagina): Pagina {
  if (!prima || !prima.items.length) return nuova;
  if (!nuova.items.length) return prima;
  const [vecchi, recenti] = prima.items[0]!.sequence <= nuova.items[0]!.sequence ? [prima, nuova] : [nuova, prima];
  if (vecchi.items.at(-1)!.sequence + 1 < recenti.items[0]!.sequence) return recenti;
  // dello stesso messaggio vale la lettura più nuova: un'urgenza intanto può essere cambiata
  const tutti = new Map([...prima.items, ...nuova.items].map((m) => [m.sequence, m]));
  return { items: [...tutti.values()].sort((a, b) => a.sequence - b.sequence), has_more: vecchi.has_more };
}
