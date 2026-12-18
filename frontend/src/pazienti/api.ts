// Chiamate della pagina «Pazienti» (W-REQ-001, HCM-09 UI-REQ-01). Tipi solo dal contratto OpenAPI. Il server e
// autoritativo: nessuna azione e data per riuscita prima della risposta e nessun permesso e dedotto dal client.
import type { components } from "@hcm/api-types";
import type { Client } from "../api/client";
import { ifMatch, prova, type Esito } from "../operatori/api";

export type PazienteRiga = components["schemas"]["PazienteRiga"];
export type PazienteDettaglio = components["schemas"]["PazienteDettaglio"];
export type Indirizzo = components["schemas"]["Indirizzo"];
export type Domicilio = components["schemas"]["Domicilio"];
export type Candidato = components["schemas"]["CandidatoGeocodifica"];
export type EsitoGeocodifica = components["schemas"]["EsitoGeocodifica"];
export type Qualita = NonNullable<Domicilio["geocode_quality"]>;

const sede = (tenantId: string, siteId: string) => ({ tenant_id: tenantId, site_id: siteId });

export interface PaginaPazienti { items: PazienteRiga[]; next: string | null; asOf: string }

/** La ricerca (`q`) viaggia nella richiesta GET: mai nell'URL della pagina, mai in console o nel browser. */
export async function elencoPazienti(client: Client, tenantId: string, siteId: string, q: string, cursore?: string, segnale?: AbortSignal): Promise<Esito<PaginaPazienti>> {
  const query = { limit: 50, ...(q ? { q } : {}), ...(cursore ? { cursor: cursore } : {}) };
  const e = await prova<components["schemas"]["ElencoPazienti"]>(() =>
    client.GET("/api/v1/tenants/{tenant_id}/sites/{site_id}/patients", { params: { path: sede(tenantId, siteId), query }, ...(segnale ? { signal: segnale } : {}) }),
  );
  return e.tipo === "ok" ? { tipo: "ok", dati: { items: e.dati.items, next: e.dati.next_cursor, asOf: e.dati.as_of } } : e;
}

export const leggiPaziente = (client: Client, tenantId: string, siteId: string, id: string, segnale?: AbortSignal) =>
  prova<PazienteDettaglio>(() =>
    client.GET("/api/v1/tenants/{tenant_id}/sites/{site_id}/patients/{patient_id}", {
      params: { path: { ...sede(tenantId, siteId), patient_id: id } },
      ...(segnale ? { signal: segnale } : {}),
    }),
  );

export const leggiStorico = (client: Client, tenantId: string, siteId: string, id: string, segnale?: AbortSignal) =>
  prova<components["schemas"]["ElencoIndirizzi"]>(() =>
    client.GET("/api/v1/tenants/{tenant_id}/sites/{site_id}/patients/{patient_id}/addresses", {
      params: { path: { ...sede(tenantId, siteId), patient_id: id } },
      ...(segnale ? { signal: segnale } : {}),
    }),
  );

export const creaPaziente = (client: Client, tenantId: string, siteId: string, corpo: components["schemas"]["CreaPaziente"]) =>
  prova<PazienteDettaglio>(() => client.POST("/api/v1/tenants/{tenant_id}/sites/{site_id}/patients", { params: { path: sede(tenantId, siteId) }, body: corpo }));

export const modificaPaziente = (client: Client, tenantId: string, siteId: string, id: string, versione: number, corpo: components["schemas"]["ModificaPaziente"]) =>
  prova<PazienteDettaglio>(() =>
    client.PATCH("/api/v1/tenants/{tenant_id}/sites/{site_id}/patients/{patient_id}", {
      params: { path: { ...sede(tenantId, siteId), patient_id: id }, header: { "if-match": ifMatch(versione) } },
      body: corpo,
    }),
  );

/** Geocodifica FINTA (DEC-88): candidati sintetici, nessun servizio esterno. */
export const geocodifica = (client: Client, tenantId: string, siteId: string, corpo: components["schemas"]["RichiestaGeocodifica"]) =>
  prova<EsitoGeocodifica>(() => client.POST("/api/v1/tenants/{tenant_id}/sites/{site_id}/addresses/geocode", { params: { path: sede(tenantId, siteId) }, body: corpo }));
