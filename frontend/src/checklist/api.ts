// Chiamate della pagina «Checklist» (W-REQ-005, DEC-85). Tipi solo dal contratto OpenAPI. Il server e autoritativo:
// nessuna azione e data per riuscita prima della risposta e nessun permesso e dedotto dal client.
import type { components } from "@hcm/api-types";
import type { Client } from "../api/client";
import { prova } from "../operatori/api";

export type ChecklistStandard = components["schemas"]["ChecklistStandard"];
export type EsitiSede = components["schemas"]["EsitiSede"];
export type ChecklistOperatore = components["schemas"]["ChecklistOperatore"];
export type VoceChecklist = components["schemas"]["VoceChecklist"];
export type Extra = components["schemas"]["Extra"];

const sede = (tenantId: string, siteId: string) => ({ tenant_id: tenantId, site_id: siteId });
const segnaleDi = (s?: AbortSignal) => (s ? { signal: s } : {});

export const leggiStandard = (client: Client, tenantId: string, siteId: string, s?: AbortSignal) =>
  prova<ChecklistStandard>(() =>
    client.GET("/api/v1/tenants/{tenant_id}/sites/{site_id}/checklists/standard", { params: { path: sede(tenantId, siteId) }, ...segnaleDi(s) }),
  );

export const sostituisciStandard = (client: Client, tenantId: string, siteId: string, tipi: string[]) =>
  prova<ChecklistStandard>(() =>
    client.PUT("/api/v1/tenants/{tenant_id}/sites/{site_id}/checklists/standard", { params: { path: sede(tenantId, siteId) }, body: { equipment_type_ids: tipi } }),
  );

export const leggiEsiti = (client: Client, tenantId: string, siteId: string, giorno: string, s?: AbortSignal) =>
  prova<EsitiSede>(() =>
    client.GET("/api/v1/tenants/{tenant_id}/sites/{site_id}/checklists", { params: { path: sede(tenantId, siteId), query: { service_date: giorno } }, ...segnaleDi(s) }),
  );

export const aggiungiExtra = (client: Client, tenantId: string, siteId: string, corpo: { operator_id: string; equipment_type_id: string; service_date: string }) =>
  prova<Extra>(() => client.POST("/api/v1/tenants/{tenant_id}/sites/{site_id}/checklists/extras", { params: { path: sede(tenantId, siteId) }, body: corpo }));

/** 204 senza corpo: il successo si riconosce dallo stato. */
export async function rimuoviExtra(client: Client, tenantId: string, siteId: string, id: string) {
  return prova<true>(async () => {
    const r = await client.DELETE("/api/v1/tenants/{tenant_id}/sites/{site_id}/checklists/extras/{extra_id}", { params: { path: { ...sede(tenantId, siteId), extra_id: id } } });
    return r.response.status === 204 ? { ...r, data: true } : r;
  });
}
