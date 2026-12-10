// Chiamate della pagina «Parametri» (W-CFG-004, UI-CFG-03). Tipi solo dal contratto OpenAPI. Il server e
// autoritativo: nessuna azione e data per riuscita prima della risposta, nessun permesso e dedotto dal client.
import type { components } from "@hcm/api-types";
import type { Client } from "../api/client";

export type ParametroAzienda = components["schemas"]["ParametroAzienda"];
export type ParametroSede = components["schemas"]["ParametroSede"];
export type Definizione = components["schemas"]["DefinizionePubblica"];
export type Revisione = components["schemas"]["RevisionePubblica"];
export type Valore = boolean | number | string;

export type Esito<T> =
  | { tipo: "ok"; dati: T }
  | { tipo: "scaduta" } // 401
  | { tipo: "negato" } // 403
  | { tipo: "sede"; codice: 404 | 409 } // sede fuori ambito o contesto diverso: si torna alla scelta della sede
  | { tipo: "nessun_override" } // 409 `nessun_override`
  | { tipo: "versione" } // 412 (o 428): il valore e cambiato nel frattempo
  | { tipo: "non_valido"; codici: string[] } // 422: field_errors[].code
  | { tipo: "errore"; codice: number }
  | { tipo: "rete" };

interface Risposta {
  data?: unknown;
  error?: unknown;
  response: Response;
}

function classifica<T>(r: Risposta, conSede: boolean): Esito<T> {
  const s = r.response.status;
  if (r.response.ok && r.data !== undefined) return { tipo: "ok", dati: r.data as T };
  const corpo = (r.error ?? {}) as { code?: string; field_errors?: { code?: string }[] };
  if (s === 401) return { tipo: "scaduta" };
  if (s === 403) return { tipo: "negato" };
  if (s === 412 || s === 428) return { tipo: "versione" };
  if (s === 422) return { tipo: "non_valido", codici: (corpo.field_errors ?? []).flatMap((e) => (e.code ? [e.code] : [])).concat(corpo.code ? [corpo.code] : []) };
  if (s === 409 && corpo.code === "nessun_override") return { tipo: "nessun_override" };
  if (conSede && (s === 404 || s === 409)) return { tipo: "sede", codice: s };
  return { tipo: "errore", codice: s };
}

async function prova<T>(chiamata: () => Promise<Risposta>, conSede: boolean): Promise<Esito<T>> {
  try {
    return classifica<T>(await chiamata(), conSede);
  } catch {
    return { tipo: "rete" };
  }
}

const ifMatch = (n: number) => `"${n}"`;

export function elencoAzienda(client: Client, tenantId: string, segnale?: AbortSignal) {
  return prova<ParametroAzienda[]>(async () => {
    const r = await client.GET("/api/v1/tenants/{tenant_id}/parameters", { params: { path: { tenant_id: tenantId } }, ...(segnale ? { signal: segnale } : {}) });
    return { data: r.data?.items, error: r.error, response: r.response };
  }, false);
}

export function elencoSede(client: Client, tenantId: string, siteId: string, segnale?: AbortSignal) {
  return prova<ParametroSede[]>(async () => {
    const r = await client.GET("/api/v1/tenants/{tenant_id}/sites/{site_id}/parameters", {
      params: { path: { tenant_id: tenantId, site_id: siteId } },
      ...(segnale ? { signal: segnale } : {}),
    });
    return { data: r.data?.items, error: r.error, response: r.response };
  }, true);
}

export function impostaAzienda(client: Client, tenantId: string, chiave: string, revisione: number, valore: Valore, conferma: boolean) {
  return prova<ParametroAzienda>(
    () =>
      client.PUT("/api/v1/tenants/{tenant_id}/parameters/{key}", {
        params: { path: { tenant_id: tenantId, key: chiave }, header: { "if-match": ifMatch(revisione) } },
        body: { value: valore, confirm_outside_recommended: conferma },
      }),
    false,
  );
}

export function impostaSede(client: Client, tenantId: string, siteId: string, chiave: string, revisione: number, valore: Valore, conferma: boolean) {
  return prova<ParametroSede>(
    () =>
      client.PUT("/api/v1/tenants/{tenant_id}/sites/{site_id}/parameters/{key}", {
        params: { path: { tenant_id: tenantId, site_id: siteId, key: chiave }, header: { "if-match": ifMatch(revisione) } },
        body: { value: valore, confirm_outside_recommended: conferma },
      }),
    true,
  );
}

export function ripristinaSede(client: Client, tenantId: string, siteId: string, chiave: string, revisione: number) {
  return prova<ParametroSede>(
    () =>
      client.DELETE("/api/v1/tenants/{tenant_id}/sites/{site_id}/parameters/{key}", {
        params: { path: { tenant_id: tenantId, site_id: siteId, key: chiave }, header: { "if-match": ifMatch(revisione) } },
      }),
    true,
  );
}
