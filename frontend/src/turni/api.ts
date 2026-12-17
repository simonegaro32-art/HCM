// Chiamate della pagina «Turni» (W-STA-005, HCM-09 UI-RES-04). Tipi solo dal contratto OpenAPI. Il server e
// autoritativo: normalizza i segmenti, decide se il turno e ammesso e conserva lo storico delle revisioni.
import type { components } from "@hcm/api-types";
import type { Client } from "../api/client";
import { elencoOperatori, prova, type Esito, type Operatore } from "../operatori/api";

export type Turno = components["schemas"]["Turno"];
export type SegmentoIngresso = components["schemas"]["SegmentoIngresso"];
export type TipoSegmento = SegmentoIngresso["kind"];

const sede = (tenantId: string, siteId: string) => ({ tenant_id: tenantId, site_id: siteId });

/** Turni correnti della sede nei giorni [da, a] (date locali AAAA-MM-GG, estremi compresi). */
export const elencoTurni = (client: Client, tenantId: string, siteId: string, da: string, a: string, segnale?: AbortSignal) =>
  prova<components["schemas"]["ElencoTurni"]>(() =>
    client.GET("/api/v1/tenants/{tenant_id}/sites/{site_id}/shifts", {
      params: { path: sede(tenantId, siteId), query: { from: da, to: a } },
      ...(segnale ? { signal: segnale } : {}),
    }),
  );

export const creaTurno = (client: Client, tenantId: string, siteId: string, operatorId: string, giorno: string, segmenti: SegmentoIngresso[]) =>
  prova<Turno>(() =>
    client.POST("/api/v1/tenants/{tenant_id}/sites/{site_id}/shifts", {
      params: { path: sede(tenantId, siteId) },
      body: { operator_id: operatorId, service_date: giorno, segments: segmenti },
    }),
  );

/** Nuova revisione che sostituisce `id` (lista vuota = nessun turno quel giorno). */
export const modificaTurno = (client: Client, tenantId: string, siteId: string, id: string, segmenti: SegmentoIngresso[]) =>
  prova<Turno>(() =>
    client.PATCH("/api/v1/tenants/{tenant_id}/sites/{site_id}/shifts/{shift_id}", {
      params: { path: { ...sede(tenantId, siteId), shift_id: id } },
      body: { segments: segmenti },
    }),
  );

/** Operatori attivi della sede (al piu 10 pagine da 50): sono le righe del calendario. `troncato` = ce ne sono altri. */
export async function operatoriSede(client: Client, tenantId: string, siteId: string, segnale?: AbortSignal): Promise<Esito<{ items: Operatore[]; troncato: boolean }>> {
  const tutti: Operatore[] = [];
  let cursore: string | undefined;
  for (let i = 0; i < 10; i += 1) {
    const e = await elencoOperatori(client, tenantId, siteId, { stato: "attivo", cursore }, segnale);
    if (e.tipo !== "ok") return e;
    tutti.push(...e.dati.items);
    if (!e.dati.next) return { tipo: "ok", dati: { items: tutti, troncato: false } };
    cursore = e.dati.next;
  }
  return { tipo: "ok", dati: { items: tutti, troncato: true } };
}

// --- Turni da Excel (W-STA-003, HCM-09 UI-RES-05, DEC-78) ---

export type Importazione = components["schemas"]["Importazione"];
export const TIPO_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
export const MAX_FILE_BYTE = 2 * 1024 * 1024; // aiuto locale: decide il server (D9, provvisorio)

/** Il modello standard `.xlsx`, scaricato con il client autenticato. */
export async function scaricaModello(client: Client, tenantId: string, siteId: string): Promise<Esito<Blob>> {
  return prova<Blob>(() =>
    client.GET("/api/v1/tenants/{tenant_id}/sites/{site_id}/shift-imports/template", {
      params: { path: sede(tenantId, siteId) },
      parseAs: "blob",
    }),
  );
}

/** Carica il file per il periodo [da, a] con il modello standard o un formato proprio (W-CFG-008): il server lo legge subito e
 * restituisce l'anteprima (il file non si conserva). */
export const caricaImport = (client: Client, tenantId: string, siteId: string, da: string, a: string, file: Blob, formato?: { id: string; version: number }) =>
  prova<Importazione>(async () => {
    const byte = await file.arrayBuffer();
    return client.POST("/api/v1/tenants/{tenant_id}/sites/{site_id}/shift-imports", {
      params: { path: sede(tenantId, siteId), query: { coverage_start: da, coverage_end: a, ...(formato ? { mapping_id: formato.id, mapping_version: formato.version } : {}) } },
      body: byte as unknown as string, // corpo grezzo .xlsx
      bodySerializer: (b: unknown) => b as BodyInit,
      headers: { "Content-Type": TIPO_XLSX },
    });
  });

export const confermaImport = (client: Client, tenantId: string, siteId: string, imp: Importazione, accettaRimozioni: boolean) =>
  prova<Importazione>(() =>
    client.POST("/api/v1/tenants/{tenant_id}/sites/{site_id}/shift-imports/{import_id}/confirm", {
      params: { path: { ...sede(tenantId, siteId), import_id: imp.id } },
      body: { base: imp.base, accept_removals: accettaRimozioni },
    }),
  );
