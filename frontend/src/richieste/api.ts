// Chiamate della pagina «Richieste» (W-REQ-003, HCM-09 UI-REQ-02/03/04). Tipi solo dal contratto OpenAPI. Il server e
// autoritativo: nessuna azione e data per riuscita prima della risposta e nessun permesso e dedotto dal client. La sede
// arriva SOLO dal percorso (mai nel corpo).
import type { components } from "@hcm/api-types";
import type { Client } from "../api/client";
import { ifMatch, prova, type Esito } from "../operatori/api";

export type RichiestaRiga = components["schemas"]["RichiestaRiga"];
export type RichiestaDettaglio = components["schemas"]["RichiestaDettaglio"];
export type RigaUscita = components["schemas"]["RigaUscita"];
export type CreaRichiesta = components["schemas"]["CreaRichiesta"];
export type NuovaRiga = components["schemas"]["NuovaRiga"];
export type Occorrenza = components["schemas"]["OccorrenzaUscita"];
export type EsitoDuplicati = components["schemas"]["EsitoDuplicati"];
export type Stato = RichiestaRiga["state"];
export type Priorita = RichiestaRiga["priority"];

const sede = (tenantId: string, siteId: string) => ({ tenant_id: tenantId, site_id: siteId });
const BASE = "/api/v1/tenants/{tenant_id}/sites/{site_id}/requests" as const;
const DETT = "/api/v1/tenants/{tenant_id}/sites/{site_id}/requests/{request_id}" as const;

export interface FiltriRichieste { stato?: Stato | undefined; priorita?: Priorita | undefined }
export interface PaginaRichieste { items: RichiestaRiga[]; next: string | null; asOf: string }

export async function elencoRichieste(client: Client, tenantId: string, siteId: string, f: FiltriRichieste, cursore?: string, segnale?: AbortSignal): Promise<Esito<PaginaRichieste>> {
  const query = { limit: 50, ...(f.stato ? { state: f.stato } : {}), ...(f.priorita ? { priority: f.priorita } : {}), ...(cursore ? { cursor: cursore } : {}) };
  const e = await prova<components["schemas"]["ElencoRichiesteServizio"]>(() =>
    client.GET(BASE, { params: { path: sede(tenantId, siteId), query }, ...(segnale ? { signal: segnale } : {}) }),
  );
  return e.tipo === "ok" ? { tipo: "ok", dati: { items: e.dati.items, next: e.dati.next_cursor, asOf: e.dati.as_of } } : e;
}

export const leggiRichiesta = (client: Client, tenantId: string, siteId: string, id: string, segnale?: AbortSignal) =>
  prova<RichiestaDettaglio>(() =>
    client.GET(DETT, { params: { path: { ...sede(tenantId, siteId), request_id: id } }, ...(segnale ? { signal: segnale } : {}) }),
  );

export interface PaginaOccorrenze { items: Occorrenza[]; next: string | null }
export async function leggiOccorrenze(client: Client, tenantId: string, siteId: string, id: string, cursore?: string, segnale?: AbortSignal): Promise<Esito<PaginaOccorrenze>> {
  const e = await prova<components["schemas"]["ElencoOccorrenze"]>(() =>
    client.GET(`${DETT}/occurrences`, {
      params: { path: { ...sede(tenantId, siteId), request_id: id }, query: { limit: 100, ...(cursore ? { cursor: cursore } : {}) } },
      ...(segnale ? { signal: segnale } : {}),
    }),
  );
  return e.tipo === "ok" ? { tipo: "ok", dati: { items: e.dati.items, next: e.dati.next_cursor } } : e;
}

/** Forma canonica di un corpo (chiavi ordinate): due corpi uguali danno la stessa stringa, qualunque sia l'ordine delle chiavi. */
export function canonico(v: unknown): string {
  if (Array.isArray(v)) return `[${v.map(canonico).join(",")}]`;
  if (v && typeof v === "object") {
    const o = v as Record<string, unknown>;
    return `{${Object.keys(o).filter((k) => o[k] !== undefined).sort().map((k) => `${JSON.stringify(k)}:${canonico(o[k])}`).join(",")}}`;
  }
  return JSON.stringify(v) ?? "null";
}

export interface GestoreChiave {
  /** Chiave per questo corpo: la stessa se il corpo e identico a quello dell'ultimo invio, nuova se e cambiato. */
  per(corpo: unknown): string;
  /** Dopo un esito definitivo (creata) il prossimo invio e un'operazione nuova. */
  azzera(): void;
}
/** Idempotency-Key (DEC-93): una `crypto.randomUUID()` per invio, riusata nei retry dello stesso corpo, rinnovata se il corpo cambia. */
export function creaGestoreChiave(genera: () => string = () => crypto.randomUUID()): GestoreChiave {
  let ultimo: { impronta: string; chiave: string } | null = null;
  return {
    per(corpo) {
      const impronta = canonico(corpo);
      if (!ultimo || ultimo.impronta !== impronta) ultimo = { impronta, chiave: genera() };
      return ultimo.chiave;
    },
    azzera() { ultimo = null; },
  };
}

export const creaRichiesta = (client: Client, tenantId: string, siteId: string, corpo: CreaRichiesta, chiave: string) =>
  prova<RichiestaDettaglio>(() =>
    client.POST(BASE, { params: { path: sede(tenantId, siteId), header: { "idempotency-key": chiave } }, body: corpo }),
  );

export type Riesame = components["schemas"]["PianRiesame"];
/** Chiede il riesame automatico della sede: lavora in secondo piano, propone soltanto e non conferma nulla. */
export const chiediRiesame = (client: Client, tenantId: string, siteId: string, id: string) =>
  prova<Riesame>(() => client.POST(`${DETT}/retry-planning`, { params: { path: { ...sede(tenantId, siteId), request_id: id } } }));

export const controllaDuplicati = (client: Client, tenantId: string, siteId: string, id: string) =>
  prova<EsitoDuplicati>(() => client.POST(`${DETT}/duplicate-check`, { params: { path: { ...sede(tenantId, siteId), request_id: id } } }));

export const modificaRichiesta = (client: Client, tenantId: string, siteId: string, id: string, versione: number, corpo: components["schemas"]["ModificaRichiesta"]) =>
  prova<RichiestaDettaglio>(() =>
    client.PATCH(DETT, {
      params: { path: { ...sede(tenantId, siteId), request_id: id }, header: { "if-match": ifMatch(versione) } },
      body: corpo,
    }),
  );

/** Passaggio bozza -> da_pianificare (genera le occorrenze; nessuna proposta, nessuna conferma). */
export const inviaPerPianificazione = (client: Client, tenantId: string, siteId: string, id: string, versione: number) =>
  modificaRichiesta(client, tenantId, siteId, id, versione, { state: "da_pianificare" });
