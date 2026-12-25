// Chiamate della modifica assistita (W-HUB-009, W-HUB-003, UI-VIS-02/03): anteprima (non applica nulla) e conferma.
// Tipi solo dal contratto OpenAPI. Il server e autoritativo: nessuna modifica e data per fatta prima della risposta 200.
import type { components } from "@hcm/api-types";
import type { Client } from "../api/client";
import { prova } from "../operatori/api";

export type Anteprima = components["schemas"]["ManAnteprima"];
export type CorpoAnteprima = components["schemas"]["ManAnteprimaIn"];
export type CorpoModifica = components["schemas"]["ManConferma"];
export type EsitoModifica = components["schemas"]["ManEsito"];
export type CampoModifica = Anteprima["changed_fields"][number];
export type MotivoModifica = NonNullable<CorpoModifica["reason_code"]>;

const sede = (tenantId: string, siteId: string) => ({ tenant_id: tenantId, site_id: siteId });

export const chiediAnteprima = (client: Client, tenantId: string, siteId: string, corpo: CorpoAnteprima) =>
  prova<Anteprima>(() =>
    client.POST("/api/v1/tenants/{tenant_id}/sites/{site_id}/planning/manual-previews", { params: { path: sede(tenantId, siteId) }, body: corpo }),
  );

export const confermaModifica = (client: Client, tenantId: string, siteId: string, id: string, digest: string, corpo: CorpoModifica, chiave: string) =>
  prova<EsitoModifica>(() =>
    client.POST("/api/v1/tenants/{tenant_id}/sites/{site_id}/planning/manual-previews/{preview_id}/confirm", {
      params: { path: { ...sede(tenantId, siteId), preview_id: id }, header: { "idempotency-key": chiave, "if-match": `"${digest}"` } },
      body: corpo,
    }),
  );
