// Chiamate della pagina «Sedi» (W-STA-002, UI-CFG-02, rotte di W-CFG-002). Tipi solo dal contratto OpenAPI.
import type { components } from "@hcm/api-types";
import type { Client } from "../api/client";
import { ifMatch, prova } from "../operatori/api";

export type SedeElenco = components["schemas"]["SedePubblica"];
export type SedeDettaglio = components["schemas"]["SedeDettaglio"];
export type CreaSede = components["schemas"]["CreaSede"];
export type ModificaSede = components["schemas"]["ModificaSede"];

export const elencoSediAzienda = (client: Client, tenantId: string, segnale?: AbortSignal) =>
  prova<components["schemas"]["ElencoSedi"]>(() =>
    client.GET("/api/v1/tenants/{tenant_id}/sites", { params: { path: { tenant_id: tenantId } }, ...(segnale ? { signal: segnale } : {}) }),
  );

export const leggiSede = (client: Client, tenantId: string, siteId: string, segnale?: AbortSignal) =>
  prova<SedeDettaglio>(() =>
    client.GET("/api/v1/tenants/{tenant_id}/sites/{site_id}", { params: { path: { tenant_id: tenantId, site_id: siteId } }, ...(segnale ? { signal: segnale } : {}) }),
  );

export const creaSede = (client: Client, tenantId: string, corpo: CreaSede) =>
  prova<SedeDettaglio>(() => client.POST("/api/v1/tenants/{tenant_id}/sites", { params: { path: { tenant_id: tenantId } }, body: corpo }));

export const modificaSede = (client: Client, tenantId: string, siteId: string, versione: number, corpo: ModificaSede) =>
  prova<SedeDettaglio>(() =>
    client.PATCH("/api/v1/tenants/{tenant_id}/sites/{site_id}", {
      params: { path: { tenant_id: tenantId, site_id: siteId }, header: { "if-match": ifMatch(versione) } },
      body: corpo,
    }),
  );
