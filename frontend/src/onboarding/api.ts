// Chiamate dell'onboarding guidato (W-CFG-010, UI-CFG-01). Tipi solo dal contratto OpenAPI. Il server e autoritativo:
// minimi, permessi e completamento li decide lui (DEC-69, DEC-70); il client non deduce nulla e rilegge dopo ogni rifiuto.
import type { components } from "@hcm/api-types";
import type { Client } from "../api/client";
import { prova, type Esito } from "../cataloghi/api";

export type Onboarding = components["schemas"]["Onboarding"];
export type PassoSalvabile = components["schemas"]["SalvaPasso"]["current_step"];
export type { Esito };

const ifMatch = (versione: number) => `"${versione}"`;
const path = (tenantId: string) => ({ tenant_id: tenantId });

export function leggiOnboarding(client: Client, tenantId: string, segnale?: AbortSignal) {
  return prova<Onboarding>(() =>
    client.GET("/api/v1/tenants/{tenant_id}/onboarding", { params: { path: path(tenantId) }, ...(segnale ? { signal: segnale } : {}) }),
  );
}

export function salvaPasso(client: Client, tenantId: string, versione: number, passo: PassoSalvabile) {
  return prova<Onboarding>(() =>
    client.PUT("/api/v1/tenants/{tenant_id}/onboarding/progress", {
      params: { path: path(tenantId), header: { "if-match": ifMatch(versione) } },
      body: { current_step: passo },
    }),
  );
}

export function confermaParametri(client: Client, tenantId: string, versione: number) {
  return prova<Onboarding>(() =>
    client.POST("/api/v1/tenants/{tenant_id}/onboarding/parameters/confirm", {
      params: { path: path(tenantId), header: { "if-match": ifMatch(versione) } },
    }),
  );
}

export function completaOnboarding(client: Client, tenantId: string, versione: number) {
  return prova<Onboarding>(() =>
    client.POST("/api/v1/tenants/{tenant_id}/onboarding/complete", {
      params: { path: path(tenantId), header: { "if-match": ifMatch(versione) } },
    }),
  );
}
