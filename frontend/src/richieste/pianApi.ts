// Chiamate della pianificazione (W-HUB-006, UI-REQ-05/07): ricerca slot, altri slot, lettura e conferma di una proposta.
// Tipi solo dal contratto OpenAPI. Il server e autoritativo: nessuna proposta e data per confermata prima della risposta
// 200 della conferma. La sede arriva SOLO dal percorso.
import type { components } from "@hcm/api-types";
import type { Client } from "../api/client";
import { prova } from "../operatori/api";

export type Ricerca = components["schemas"]["PianRicerca"];
export type Proposta = components["schemas"]["PianProposta"];
export type Cambio = components["schemas"]["PianCambio"];
export type DataAlternativa = components["schemas"]["PianDataAlternativa"];
export type Scoperta = components["schemas"]["PianScoperta"];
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

/** Pagina successiva degli slot conservati di una ricerca (`cursore` = `next_cursor` della risposta precedente). */
export const altriSlot = (client: Client, tenantId: string, siteId: string, ricerca: string, cursore: number) =>
  prova<Ricerca>(() =>
    client.GET("/api/v1/tenants/{tenant_id}/sites/{site_id}/planning/slot-searches/{search_id}", {
      params: { path: { ...sede(tenantId, siteId), search_id: ricerca }, query: { cursor: cursore, limit: 5 } },
    }),
  );

export const leggiProposta = (client: Client, tenantId: string, siteId: string, id: string) =>
  prova<Proposta>(() =>
    client.GET("/api/v1/tenants/{tenant_id}/sites/{site_id}/planning/proposals/{proposal_id}", { params: { path: { ...sede(tenantId, siteId), proposal_id: id } } }),
  );

/** If-Match = digest della proposta tra virgolette (ETag). La chiave idempotente la decide il chiamante (una per invio). */
export const confermaProposta = (client: Client, tenantId: string, siteId: string, id: string, digest: string, corpo: CorpoConferma, chiave: string) =>
  prova<EsitoConferma>(() =>
    client.POST("/api/v1/tenants/{tenant_id}/sites/{site_id}/planning/proposals/{proposal_id}/confirm", {
      params: { path: { ...sede(tenantId, siteId), proposal_id: id }, header: { "idempotency-key": chiave, "if-match": `"${digest}"` } },
      body: corpo,
    }),
  );
