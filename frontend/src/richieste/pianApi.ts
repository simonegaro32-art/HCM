// Chiamate della pianificazione (W-HUB-006, UI-REQ-05/07): ricerca slot, altri slot, lettura e conferma di una proposta.
// Tipi solo dal contratto OpenAPI. Il server e autoritativo: nessuna proposta e data per confermata prima della risposta
// 200 della conferma. La sede arriva SOLO dal percorso.
import type { components } from "@hcm/api-types";
import type { Client } from "../api/client";
import { prova, type Esito } from "../operatori/api";

export type Ricerca = components["schemas"]["PianRicerca"];
export type Proposta = components["schemas"]["PianProposta"];
export type Cambio = components["schemas"]["PianCambio"];
export type DataAlternativa = components["schemas"]["PianDataAlternativa"];
export type Scoperta = components["schemas"]["PianScoperta"];
export type Impatto = components["schemas"]["PianImpatto"];
export type LivelloCercato = components["schemas"]["PianLivello"];
export type VerificaRitardo = components["schemas"]["ConfVerificaRitardo"];
export type ClasseRisultato = Ricerca["result_class"];
export type Verifica = components["schemas"]["ConfVerifica"];
export type CorpoConferma = components["schemas"]["ConfRichiesta"];
export type EsitoConferma = components["schemas"]["ConfEsito"];
export type Canale = Verifica["channel"];
export type EsitoVerifica = Verifica["outcome"];

const sede = (tenantId: string, siteId: string) => ({ tenant_id: tenantId, site_id: siteId });
const P = "/api/v1/tenants/{tenant_id}/sites/{site_id}/planning";

/** UNA occorrenza (slot) oppure UNA richiesta (serie). `altreDate`: chiede anche le date alternative (solo nella risposta). */
export const cercaSlot = (client: Client, tenantId: string, siteId: string, bersaglio: { occurrenceId: string } | { requestId: string }, altreDate: boolean) =>
  prova<Ricerca>(() =>
    client.POST(`${P}/slot-searches` as "/api/v1/tenants/{tenant_id}/sites/{site_id}/planning/slot-searches", {
      params: { path: sede(tenantId, siteId) },
      body: { ...("occurrenceId" in bersaglio ? { occurrence_id: bersaglio.occurrenceId } : { request_id: bersaglio.requestId }), include_alternative_dates: altreDate },
    }),
  );

/** UNA occorrenza di una richiesta urgente: prima le squadre in giro, anche ritardando chi viene dopo, poi la sede. */
export const cercaUrgente = (client: Client, tenantId: string, siteId: string, occorrenza: string, altreDate: boolean) =>
  prova<Ricerca>(() =>
    client.POST("/api/v1/tenants/{tenant_id}/sites/{site_id}/planning/urgent-searches", {
      params: { path: sede(tenantId, siteId) },
      body: { occurrence_id: occorrenza, include_alternative_dates: altreDate },
    }),
  );

/** Pagina successiva degli slot conservati di una ricerca (`cursore` = `next_cursor` della risposta precedente). */
export const altriSlot = (client: Client, tenantId: string, siteId: string, ricerca: string, cursore: number, limite = 5) =>
  prova<Ricerca>(() =>
    client.GET("/api/v1/tenants/{tenant_id}/sites/{site_id}/planning/slot-searches/{search_id}", {
      params: { path: { ...sede(tenantId, siteId), search_id: ricerca }, query: { cursor: cursore, limit: limite } },
    }),
  );

export const leggiProposta = (client: Client, tenantId: string, siteId: string, id: string) =>
  prova<Proposta>(() =>
    client.GET("/api/v1/tenants/{tenant_id}/sites/{site_id}/planning/proposals/{proposal_id}", { params: { path: { ...sede(tenantId, siteId), proposal_id: id } } }),
  );

/** Proposte ancora disponibili per un'occorrenza (per esempio quelle del riesame automatico), complete di orari: al piu tre. */
export async function proposteDisponibili(client: Client, tenantId: string, siteId: string, occorrenza: string): Promise<Esito<Proposta[]>> {
  const e = await prova<components["schemas"]["PianElencoProposte"]>(() =>
    client.GET("/api/v1/tenants/{tenant_id}/sites/{site_id}/planning/proposals", { params: { path: sede(tenantId, siteId), query: { occurrence_id: occorrenza } } }),
  );
  if (e.tipo !== "ok") return e;
  const scelte = e.dati.items.filter((p) => (p.kind === "slot" || p.kind === "urgente") && p.state === "disponibile").sort((a, b) => a.rank - b.rank).slice(0, 3);
  const lette = await Promise.all(scelte.map((p) => leggiProposta(client, tenantId, siteId, p.id)));
  const dati: Proposta[] = [];
  for (const x of lette) {
    if (x.tipo !== "ok") return x;
    if (x.dati.state === "disponibile") dati.push(x.dati);
  }
  return { tipo: "ok", dati };
}

/** If-Match = digest della proposta tra virgolette (ETag). La chiave idempotente la decide il chiamante (una per invio). */
export const confermaProposta = (client: Client, tenantId: string, siteId: string, id: string, digest: string, corpo: CorpoConferma, chiave: string) =>
  prova<EsitoConferma>(() =>
    client.POST("/api/v1/tenants/{tenant_id}/sites/{site_id}/planning/proposals/{proposal_id}/confirm", {
      params: { path: { ...sede(tenantId, siteId), proposal_id: id }, header: { "idempotency-key": chiave, "if-match": `"${digest}"` } },
      body: corpo,
    }),
  );
