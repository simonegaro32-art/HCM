// Chiamate della pagina «Veicoli» (W-VEH-002, HCM-09 UI-RES-06/07). Tipi solo dal contratto OpenAPI. Il server e
// autoritativo: nessuna azione e data per riuscita prima della risposta e nessun permesso e dedotto dal client.
import type { components } from "@hcm/api-types";
import type { Client } from "../api/client";
import { ifMatch, prova, type Esito } from "../operatori/api";

export type Veicolo = components["schemas"]["VeicoloPubblico"];
export type VeicoloDettaglio = components["schemas"]["VeicoloDettaglio"];
export type Indisponibilita = components["schemas"]["Indisponibilita"];
export type EventoVeicolo = components["schemas"]["EventoVeicolo"];
export type Motivo = Indisponibilita["reason_code"];
export type Rientro = components["schemas"]["Rientro"];
export type StatoVeicolo = Veicolo["status"];

const sede = (tenantId: string, siteId: string) => ({ tenant_id: tenantId, site_id: siteId });

export interface FiltriVeicoli {
  stato?: StatoVeicolo | undefined;
  /** Finestra del calendario [da, a) in ISO con fuso. */
  da: string;
  a: string;
  cursore?: string | undefined;
}

export interface PaginaVeicoli { items: Veicolo[]; next: string | null; asOf: string }

export async function elencoVeicoli(client: Client, tenantId: string, siteId: string, f: FiltriVeicoli, segnale?: AbortSignal): Promise<Esito<PaginaVeicoli>> {
  const query = { limit: 50, from: f.da, to: f.a, ...(f.stato ? { status: f.stato } : {}), ...(f.cursore ? { cursor: f.cursore } : {}) };
  const e = await prova<components["schemas"]["ElencoVeicoli"]>(() =>
    client.GET("/api/v1/tenants/{tenant_id}/sites/{site_id}/vehicles", { params: { path: sede(tenantId, siteId), query }, ...(segnale ? { signal: segnale } : {}) }),
  );
  return e.tipo === "ok" ? { tipo: "ok", dati: { items: e.dati.items, next: e.dati.next_cursor, asOf: e.dati.as_of } } : e;
}

export const leggiVeicolo = (client: Client, tenantId: string, siteId: string, id: string, segnale?: AbortSignal) =>
  prova<VeicoloDettaglio>(() =>
    client.GET("/api/v1/tenants/{tenant_id}/sites/{site_id}/vehicles/{vehicle_id}", {
      params: { path: { ...sede(tenantId, siteId), vehicle_id: id } },
      ...(segnale ? { signal: segnale } : {}),
    }),
  );

export const creaVeicolo = (client: Client, tenantId: string, siteId: string, corpo: { code: string; plate?: string | null }) =>
  prova<VeicoloDettaglio>(() => client.POST("/api/v1/tenants/{tenant_id}/sites/{site_id}/vehicles", { params: { path: sede(tenantId, siteId) }, body: corpo }));

export const modificaVeicolo = (client: Client, tenantId: string, siteId: string, id: string, versione: number, corpo: { plate?: string | null; status?: StatoVeicolo }) =>
  prova<VeicoloDettaglio>(() =>
    client.PATCH("/api/v1/tenants/{tenant_id}/sites/{site_id}/vehicles/{vehicle_id}", {
      params: { path: { ...sede(tenantId, siteId), vehicle_id: id }, header: { "if-match": ifMatch(versione) } },
      body: corpo,
    }),
  );

export const registraFermo = (client: Client, tenantId: string, siteId: string, id: string, corpo: { reason_code: Motivo; starts_at?: string; ends_at?: string }) =>
  prova<Indisponibilita>(() =>
    client.POST("/api/v1/tenants/{tenant_id}/sites/{site_id}/vehicles/{vehicle_id}/unavailability", {
      params: { path: { ...sede(tenantId, siteId), vehicle_id: id } },
      body: corpo,
    }),
  );

export const terminaFermo = (client: Client, tenantId: string, siteId: string, id: string, fermo: string, fine?: string) =>
  prova<Indisponibilita>(() =>
    client.POST("/api/v1/tenants/{tenant_id}/sites/{site_id}/vehicles/{vehicle_id}/unavailability/{unavailability_id}/end", {
      params: { path: { ...sede(tenantId, siteId), vehicle_id: id, unavailability_id: fermo } },
      body: fine ? { ends_at: fine } : {},
    }),
  );

// Rientro del mezzo in sede (W-VEH-007, DEC-75): registrato dall'Amministrativo fino all'app (M08), poi come riserva.
export const leggiRientri = (client: Client, tenantId: string, siteId: string, id: string, segnale?: AbortSignal) =>
  prova<components["schemas"]["ElencoRientri"]>(() =>
    client.GET("/api/v1/tenants/{tenant_id}/sites/{site_id}/vehicles/{vehicle_id}/returns", {
      params: { path: { ...sede(tenantId, siteId), vehicle_id: id } },
      ...(segnale ? { signal: segnale } : {}),
    }),
  );

export const registraRientro = (client: Client, tenantId: string, siteId: string, id: string, corpo: { returned_at?: string; preparation_minutes?: number }) =>
  prova<Rientro>(() =>
    client.POST("/api/v1/tenants/{tenant_id}/sites/{site_id}/vehicles/{vehicle_id}/returns", {
      params: { path: { ...sede(tenantId, siteId), vehicle_id: id } },
      body: corpo,
    }),
  );
