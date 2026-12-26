// Mezzi fuori adesso (W-OPS-009; DEC-165). Tipi solo dal contratto OpenAPI. La posizione è SIMULATA, lo dice il server.
import type { components } from "@hcm/api-types";
import { prova } from "../operatori/api";
import type { Luogo } from "../hub/api";

type S = components["schemas"];
export type Mappa = S["MapMappa"];
export type Mezzo = S["MapMezzo"];
export type Punto = S["MapPunto"];
/** Ogni quanto si rilegge la mappa (VALORE PROVVISORIO). */
export const RILETTURA_MAPPA_MS = 30_000;

export const leggiMappa = ({ client, tenantId, siteId }: Luogo, segnale?: AbortSignal) =>
  prova<Mappa>(() => client.GET("/api/v1/tenants/{tenant_id}/sites/{site_id}/fleet-map", { params: { path: { tenant_id: tenantId, site_id: siteId } }, ...(segnale ? { signal: segnale } : {}) }));
