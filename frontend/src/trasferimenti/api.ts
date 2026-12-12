// Chiamate dei trasferimenti tra sedi (W-STA-002, DEC-72/73). Tipi solo dal contratto OpenAPI: il server e autoritativo
// (permessi, sovrapposizioni, scadenza) e nessuna azione e data per riuscita prima della sua risposta.
import type { components } from "@hcm/api-types";
import type { Client } from "../api/client";
import { ifMatch, prova, type Esito } from "../operatori/api";

export type Assegnazione = components["schemas"]["AssegnazionePubblica"];
export type Richiesta = components["schemas"]["RichiestaPubblica"];
export type Candidato = components["schemas"]["Candidato"];
export type StatoRichiesta = Richiesta["state"];
export type DirezioneRichieste = "in" | "out";
export type NuovaAssegnazione = components["schemas"]["NuovaAssegnazione"];
export type NuovaRichiesta = components["schemas"]["NuovaRichiesta"];

const sede = (tenantId: string, siteId: string) => ({ tenant_id: tenantId, site_id: siteId });
const conSegnale = (segnale?: AbortSignal) => (segnale ? { signal: segnale } : {});

export const elencoAssegnazioni = (client: Client, tenantId: string, siteId: string, operatorId: string, segnale?: AbortSignal) =>
  prova<components["schemas"]["ElencoAssegnazioni"]>(() =>
    client.GET("/api/v1/tenants/{tenant_id}/sites/{site_id}/operators/{operator_id}/site-assignments", {
      params: { path: { ...sede(tenantId, siteId), operator_id: operatorId } },
      ...conSegnale(segnale),
    }),
  );

/** Trasferimento diretto: S e l'origine. Serve poter gestire entrambe le sedi (403 senza effetti). */
export const creaAssegnazione = (client: Client, tenantId: string, siteId: string, operatorId: string, corpo: NuovaAssegnazione) =>
  prova<Assegnazione>(() =>
    client.POST("/api/v1/tenants/{tenant_id}/sites/{site_id}/operators/{operator_id}/site-assignments", {
      params: { path: { ...sede(tenantId, siteId), operator_id: operatorId } },
      body: corpo,
    }),
  );

/** Fine anticipata (gia iniziato) o annullamento (non ancora iniziato): lo decide il server. If-Match = versione. */
export const terminaAssegnazione = (client: Client, tenantId: string, siteId: string, operatorId: string, assegnazioneId: string, versione: number) =>
  prova<Assegnazione>(() =>
    client.POST("/api/v1/tenants/{tenant_id}/sites/{site_id}/operators/{operator_id}/site-assignments/{assignment_id}/end", {
      params: { path: { ...sede(tenantId, siteId), operator_id: operatorId, assignment_id: assegnazioneId }, header: { "if-match": ifMatch(versione) } },
    }),
  );

export interface FiltriRichieste { direzione: DirezioneRichieste; stato?: StatoRichiesta | undefined; cursore?: string | undefined }
export interface PaginaRichieste { items: Richiesta[]; next: string | null; asOf: string }

export async function elencoRichieste(client: Client, tenantId: string, siteId: string, f: FiltriRichieste, segnale?: AbortSignal): Promise<Esito<PaginaRichieste>> {
  const query = { direction: f.direzione, limit: 50, ...(f.stato ? { state: f.stato } : {}), ...(f.cursore ? { cursor: f.cursore } : {}) };
  const e = await prova<components["schemas"]["ElencoRichieste"]>(() =>
    client.GET("/api/v1/tenants/{tenant_id}/sites/{site_id}/transfer-requests", { params: { path: sede(tenantId, siteId), query }, ...conSegnale(segnale) }),
  );
  return e.tipo === "ok" ? { tipo: "ok", dati: { items: e.dati.items, next: e.dati.next_cursor, asOf: e.dati.as_of } } : e;
}

export const creaRichiesta = (client: Client, tenantId: string, siteId: string, corpo: NuovaRichiesta) =>
  prova<Richiesta>(() => client.POST("/api/v1/tenants/{tenant_id}/sites/{site_id}/transfer-requests", { params: { path: sede(tenantId, siteId) }, body: corpo }));

/** Accetta (S = origine). Per una richiesta di figura serve `operatorId`; per una di persona e vietato. */
export const accettaRichiesta = (client: Client, tenantId: string, siteId: string, richiestaId: string, versione: number, operatorId?: string) =>
  prova<components["schemas"]["EsitoAccettazione"]>(() =>
    client.POST("/api/v1/tenants/{tenant_id}/sites/{site_id}/transfer-requests/{request_id}/accept", {
      params: { path: { ...sede(tenantId, siteId), request_id: richiestaId }, header: { "if-match": ifMatch(versione) } },
      ...(operatorId ? { body: { operator_id: operatorId } } : {}),
    }),
  );

/** Rifiuta (S = origine): nessun motivo (DEC-73 C). */
export const rifiutaRichiesta = (client: Client, tenantId: string, siteId: string, richiestaId: string, versione: number) =>
  prova<Richiesta>(() =>
    client.POST("/api/v1/tenants/{tenant_id}/sites/{site_id}/transfer-requests/{request_id}/reject", {
      params: { path: { ...sede(tenantId, siteId), request_id: richiestaId }, header: { "if-match": ifMatch(versione) } },
    }),
  );

/** Ritira (S = destinazione). */
export const ritiraRichiesta = (client: Client, tenantId: string, siteId: string, richiestaId: string, versione: number) =>
  prova<Richiesta>(() =>
    client.POST("/api/v1/tenants/{tenant_id}/sites/{site_id}/transfer-requests/{request_id}/withdraw", {
      params: { path: { ...sede(tenantId, siteId), request_id: richiestaId }, header: { "if-match": ifMatch(versione) } },
    }),
  );

export interface PaginaCandidati { items: Candidato[]; next: string | null }

/** Candidati della sede di origine: il server restituisce solo codice, nome e qualifiche degli operatori attivi (DEC-72). */
export async function elencoCandidati(client: Client, tenantId: string, siteId: string, origineId: string, cursore?: string, segnale?: AbortSignal): Promise<Esito<PaginaCandidati>> {
  const e = await prova<components["schemas"]["ElencoCandidati"]>(() =>
    client.GET("/api/v1/tenants/{tenant_id}/sites/{site_id}/transfer-candidates", {
      params: { path: sede(tenantId, siteId), query: { origin_site_id: origineId, limit: 50, ...(cursore ? { cursor: cursore } : {}) } },
      ...conSegnale(segnale),
    }),
  );
  return e.tipo === "ok" ? { tipo: "ok", dati: { items: e.dati.items, next: e.dati.next_cursor } } : e;
}
