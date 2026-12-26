// Chiamate del centro avvisi (W-LIF-006, W-HUB-004, W-HUB-017). Tipi solo dal contratto OpenAPI. L'elenco riguarda tutte le sedi
// autorizzate, lo decide il server: un avviso non dà diritti in più sulla sede da cui arriva.
import type { components } from "@hcm/api-types";
import type { Client } from "../api/client";
import { prova } from "../operatori/api";

type S = components["schemas"];
/** Ogni quanto si rileggono gli avvisi, da qualunque pagina (VALORE PROVVISORIO). */
export const RILETTURA_AVVISI_MS = 30_000;
export type Centro = S["NotCentro"];
export type Avviso = S["NotAvviso"];
export interface Filtri { stato: Avviso["state"]; sede?: string | undefined; gravita?: Avviso["severity"] | undefined; categoria?: Avviso["category"] | undefined; visita?: string | undefined; daLeggere?: boolean }

export const leggiCentro = (client: Client, tenantId: string, f: Filtri, segnale?: AbortSignal) =>
  prova<Centro>(() =>
    client.GET("/api/v1/tenants/{tenant_id}/notifications", {
      params: {
        path: { tenant_id: tenantId },
        query: { state: f.stato, ...(f.sede ? { origin: f.sede } : {}), ...(f.gravita ? { severity: f.gravita } : {}), ...(f.categoria ? { category: f.categoria } : {}), ...(f.visita ? { visit: f.visita } : {}), ...(f.daLeggere ? { unread: true } : {}) },
      },
      ...(segnale ? { signal: segnale } : {}),
    }),
  );

/** Letto solo per chi lo chiede, e solo fino alla novità che ha davanti: il problema resta aperto. */
export const segnaLetto = (client: Client, tenantId: string, a: Pick<Avviso, "id" | "last_at">) =>
  prova<true>(async () => {
    const r = await client.POST("/api/v1/tenants/{tenant_id}/notifications/{notification_id}/read", { params: { path: { tenant_id: tenantId, notification_id: a.id } }, body: { last_at: a.last_at } });
    return r.response.status === 204 ? { data: true, response: r.response } : r;
  });

/** Chiude per tutti una segnalazione di cui ci si è occupati. Solo nella sede di lavoro. */
export const segnaGestito = (client: Client, tenantId: string, siteId: string, id: string) =>
  prova<Avviso>(() => client.POST("/api/v1/tenants/{tenant_id}/sites/{site_id}/notifications/{notification_id}/resolve", { params: { path: { tenant_id: tenantId, site_id: siteId, notification_id: id } } }));
