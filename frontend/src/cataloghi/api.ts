// Chiamate della pagina «Cataloghi» (W-CFG-007, UI-CFG-04). Tipi solo dal contratto OpenAPI. Il server e autoritativo:
// nessuna azione e data per riuscita prima della risposta, nessun permesso e dedotto dal client.
import type { components } from "@hcm/api-types";
import type { Client } from "../api/client";

export type Voce = components["schemas"]["VoceCatalogo"];
export type VoceDettaglio = components["schemas"]["VoceDettaglio"];
export type Prestazione = components["schemas"]["Prestazione"];
export type PrestazioneDettaglio = components["schemas"]["PrestazioneDettaglio"];
export type Revisione = components["schemas"]["RevisionePrestazione"];
export type BloccoRevisione = components["schemas"]["BloccoRevisione"];
export type EventoCatalogo = components["schemas"]["EventoCatalogo"];
export type Dipendenza = components["schemas"]["DipendenzaPrestazione"];
export type TipoVoce = "qualifiche" | "dotazioni";

export interface ErroreCampo { field: string; code: string }

export type Esito<T> =
  | { tipo: "ok"; dati: T }
  | { tipo: "scaduta" } // 401
  | { tipo: "negato" } // 403
  | { tipo: "non_trovato" } // 404
  | { tipo: "codice_esistente" } // 409
  | { tipo: "versione" } // 412 o 428: l'elemento e cambiato nel frattempo
  | { tipo: "non_valido"; errori: ErroreCampo[] } // 422
  | { tipo: "errore"; codice: number }
  | { tipo: "rete" };

export interface Risposta { data?: unknown; error?: unknown; response: Response }

export function classifica<T>(r: Risposta): Esito<T> {
  const s = r.response.status;
  if (r.response.ok && r.data !== undefined) return { tipo: "ok", dati: r.data as T };
  const corpo = (r.error ?? {}) as { code?: string; field_errors?: { field?: string; code?: string }[] };
  if (s === 401) return { tipo: "scaduta" };
  if (s === 403) return { tipo: "negato" };
  if (s === 404) return { tipo: "non_trovato" };
  if (s === 412 || s === 428) return { tipo: "versione" };
  if (s === 409) return corpo.code === "codice_esistente" ? { tipo: "codice_esistente" } : { tipo: "errore", codice: 409 };
  if (s === 422) {
    const errori = (corpo.field_errors ?? []).flatMap((e) => (e.code ? [{ field: e.field ?? "", code: e.code }] : []));
    return { tipo: "non_valido", errori };
  }
  return { tipo: "errore", codice: s };
}

export async function prova<T>(chiamata: () => Promise<Risposta>): Promise<Esito<T>> {
  try {
    return classifica<T>(await chiamata());
  } catch {
    return { tipo: "rete" };
  }
}

const ifMatch = (versione: number) => `"${versione}"`;
const path = (tenantId: string) => ({ tenant_id: tenantId });

export function elencoVoci(client: Client, tenantId: string, tipo: TipoVoce, segnale?: AbortSignal) {
  const opz = { params: { path: path(tenantId) }, ...(segnale ? { signal: segnale } : {}) };
  return prova<Voce[]>(async () => {
    const r = tipo === "qualifiche"
      ? await client.GET("/api/v1/tenants/{tenant_id}/qualifications", opz)
      : await client.GET("/api/v1/tenants/{tenant_id}/equipment-types", opz);
    return { data: r.data?.items, error: r.error, response: r.response };
  });
}

export function creaVoce(client: Client, tenantId: string, tipo: TipoVoce, code: string, label: string) {
  const opz = { params: { path: path(tenantId) }, body: { code, label } };
  return prova<Voce>(() =>
    tipo === "qualifiche"
      ? client.POST("/api/v1/tenants/{tenant_id}/qualifications", opz)
      : client.POST("/api/v1/tenants/{tenant_id}/equipment-types", opz),
  );
}

export function modificaVoce(client: Client, tenantId: string, tipo: TipoVoce, id: string, versione: number, corpo: { label?: string; active?: boolean }) {
  const header = { "if-match": ifMatch(versione) };
  return prova<Voce>(() =>
    tipo === "qualifiche"
      ? client.PATCH("/api/v1/tenants/{tenant_id}/qualifications/{qualification_id}", { params: { path: { ...path(tenantId), qualification_id: id }, header }, body: corpo })
      : client.PATCH("/api/v1/tenants/{tenant_id}/equipment-types/{equipment_type_id}", { params: { path: { ...path(tenantId), equipment_type_id: id }, header }, body: corpo }),
  );
}

export function dettaglioVoce(client: Client, tenantId: string, tipo: TipoVoce, id: string, segnale?: AbortSignal) {
  const s = segnale ? { signal: segnale } : {};
  return prova<VoceDettaglio>(() =>
    tipo === "qualifiche"
      ? client.GET("/api/v1/tenants/{tenant_id}/qualifications/{qualification_id}", { params: { path: { ...path(tenantId), qualification_id: id } }, ...s })
      : client.GET("/api/v1/tenants/{tenant_id}/equipment-types/{equipment_type_id}", { params: { path: { ...path(tenantId), equipment_type_id: id } }, ...s }),
  );
}

export function elencoPrestazioni(client: Client, tenantId: string, segnale?: AbortSignal) {
  return prova<Prestazione[]>(async () => {
    const r = await client.GET("/api/v1/tenants/{tenant_id}/services", { params: { path: path(tenantId) }, ...(segnale ? { signal: segnale } : {}) });
    return { data: r.data?.items, error: r.error, response: r.response };
  });
}

export function dettaglioPrestazione(client: Client, tenantId: string, id: string, segnale?: AbortSignal) {
  return prova<PrestazioneDettaglio>(() =>
    client.GET("/api/v1/tenants/{tenant_id}/services/{service_id}", { params: { path: { ...path(tenantId), service_id: id } }, ...(segnale ? { signal: segnale } : {}) }),
  );
}

export function creaPrestazione(client: Client, tenantId: string, code: string, name: string, revision: BloccoRevisione) {
  return prova<PrestazioneDettaglio>(() =>
    client.POST("/api/v1/tenants/{tenant_id}/services", { params: { path: path(tenantId) }, body: { code, name, revision } }),
  );
}

export function modificaPrestazione(client: Client, tenantId: string, id: string, versione: number, corpo: { name?: string; active?: boolean; revision?: BloccoRevisione }) {
  return prova<PrestazioneDettaglio>(() =>
    client.PATCH("/api/v1/tenants/{tenant_id}/services/{service_id}", {
      params: { path: { ...path(tenantId), service_id: id }, header: { "if-match": ifMatch(versione) } },
      body: corpo,
    }),
  );
}
