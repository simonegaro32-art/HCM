// Formati Excel propri dell'azienda (W-CFG-008, HCM-09 UI-CFG-05, DEC-79). Tipi solo dal contratto OpenAPI. Il server
// e autoritativo: valida la definizione, decide chi scrive (DEC-67) e crea una nuova versione quando cambia la struttura.
import type { components } from "@hcm/api-types";
import type { Client } from "../api/client";
import { ifMatch, prova } from "../operatori/api";

export type Formato = components["schemas"]["Formato"];
export type FormatoRighe = components["schemas"]["FormatoRighe"];
export type FormatoCalendario = components["schemas"]["FormatoCalendario"];
export type Definizione = FormatoRighe | FormatoCalendario;
export type ModificaFormato = components["schemas"]["ModificaFormato"];

const path = (tenantId: string) => ({ tenant_id: tenantId });

export async function elencoFormati(client: Client, tenantId: string, segnale?: AbortSignal) {
  const e = await prova<{ items: Formato[] }>(() =>
    client.GET("/api/v1/tenants/{tenant_id}/shift-import-mappings", { params: { path: path(tenantId) }, ...(segnale ? { signal: segnale } : {}) }),
  );
  return e.tipo === "ok" ? { tipo: "ok" as const, dati: e.dati.items } : e;
}

export const creaFormato = (client: Client, tenantId: string, name: string, definition: Definizione) =>
  prova<Formato>(() => client.POST("/api/v1/tenants/{tenant_id}/shift-import-mappings", { params: { path: path(tenantId) }, body: { name, definition } }));

export const modificaFormato = (client: Client, tenantId: string, f: Formato, corpo: ModificaFormato) =>
  prova<Formato>(() =>
    client.PATCH("/api/v1/tenants/{tenant_id}/shift-import-mappings/{mapping_id}", {
      params: { path: { ...path(tenantId), mapping_id: f.id }, header: { "if-match": ifMatch(f.revision) } },
      body: corpo,
    }),
  );
