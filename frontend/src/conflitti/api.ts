// Chiamate della pagina «Conflitti operativi» (W-VIS-001, W-VIS-002, HCM-09 UI-VIS-11). Tipi solo dal contratto OpenAPI.
// Il server e autoritativo: un conflitto si chiude solo dopo la sua risposta. La sede arriva SOLO dal percorso.
import type { components } from "@hcm/api-types";
import type { Client } from "../api/client";
import { elencoOperatori, ifMatch, prova, type Esito } from "../operatori/api";
import { elencoVeicoli } from "../veicoli/api";

export type Conflitto = components["schemas"]["OpConflitto"];
export type Rimedi = components["schemas"]["OpRimedi"];
export type Rimedio = components["schemas"]["OpRimedio"];
export type Causa = Conflitto["cause_code"];
export type StatoConflitto = Conflitto["state"];
export type Fattibilita = NonNullable<Conflitto["feasibility_state"]>;

const sede = (tenantId: string, siteId: string) => ({ tenant_id: tenantId, site_id: siteId });

export interface FiltriConflitti { stato: StatoConflitto | "tutti"; causa?: Causa | undefined }
export interface PaginaConflitti { items: Conflitto[]; next: string | null; aperti: number; asOf: string }

export async function elencoConflitti(client: Client, tenantId: string, siteId: string, f: FiltriConflitti, opz: { cursore?: string; limite?: number; segnale?: AbortSignal } = {}): Promise<Esito<PaginaConflitti>> {
  const query = { state: f.stato, limit: opz.limite ?? 50, ...(f.causa ? { cause: f.causa } : {}), ...(opz.cursore ? { cursor: opz.cursore } : {}) };
  const e = await prova<components["schemas"]["OpElencoConflitti"]>(() =>
    client.GET("/api/v1/tenants/{tenant_id}/sites/{site_id}/planning/conflicts", { params: { path: sede(tenantId, siteId), query }, ...(opz.segnale ? { signal: opz.segnale } : {}) }),
  );
  return e.tipo === "ok" ? { tipo: "ok", dati: { items: e.dati.items, next: e.dati.next_cursor, aperti: e.dati.open_count, asOf: e.dati.as_of } } : e;
}

/** Al piu tre rimedi, verificati adesso dal server: solo un'anteprima, nulla viene salvato. */
export const cercaRimedi = (client: Client, tenantId: string, siteId: string, id: string) =>
  prova<Rimedi>(() =>
    client.POST("/api/v1/tenants/{tenant_id}/sites/{site_id}/planning/conflicts/{conflict_id}/search-remedies", { params: { path: { ...sede(tenantId, siteId), conflict_id: id } } }),
  );

export const segnaVerificato = (client: Client, tenantId: string, siteId: string, id: string, versione: number) =>
  prova<Conflitto>(() =>
    client.POST("/api/v1/tenants/{tenant_id}/sites/{site_id}/planning/conflicts/{conflict_id}/verify", {
      params: { path: { ...sede(tenantId, siteId), conflict_id: id }, header: { "if-match": ifMatch(versione) } },
    }),
  );

export interface Nomi { operatori: Record<string, string>; veicoli: Record<string, string> }
const PAGINE_NOMI = 10;

/** Nomi di operatori e codici dei veicoli della sede, solo per mostrarli: se una lettura non riesce restano vuoti. */
export async function leggiNomi(client: Client, tenantId: string, siteId: string, segnale: AbortSignal): Promise<Nomi> {
  const nomi: Nomi = { operatori: {}, veicoli: {} };
  const adesso = Date.now();
  const finestra = { da: new Date(adesso).toISOString(), a: new Date(adesso + 86_400_000).toISOString() };
  const operatori = async () => {
    let cursore: string | undefined;
    for (let i = 0; i < PAGINE_NOMI; i++) {
      const e = await elencoOperatori(client, tenantId, siteId, { cursore }, segnale);
      if (e.tipo !== "ok") return;
      for (const o of e.dati.items) nomi.operatori[o.id] = `${o.first_name} ${o.last_name}`;
      if (!e.dati.next) return;
      cursore = e.dati.next;
    }
  };
  const veicoli = async () => {
    let cursore: string | undefined;
    for (let i = 0; i < PAGINE_NOMI; i++) {
      const e = await elencoVeicoli(client, tenantId, siteId, { ...finestra, cursore }, segnale);
      if (e.tipo !== "ok") return;
      for (const v of e.dati.items) nomi.veicoli[v.id] = v.code;
      if (!e.dati.next) return;
      cursore = e.dati.next;
    }
  };
  await Promise.all([operatori(), veicoli()]);
  return nomi;
}

// --- Registrazioni fatte dal telefono senza rete, che la visita non poteva più accettare ------------------------------------------
export type Registrazioni = components["schemas"]["SincConflitti"];
export type Registrazione = components["schemas"]["SincConflitto"];

export const registrazioniDaControllare = (client: Client, tenantId: string, siteId: string, segnale?: AbortSignal) =>
  prova<Registrazioni>(() =>
    client.GET("/api/v1/tenants/{tenant_id}/sites/{site_id}/sync-conflicts", { params: { path: sede(tenantId, siteId), query: { state: "aperto" } }, ...(segnale ? { signal: segnale } : {}) }),
  );

/** Dice una volta sola se la registrazione era vera. La visita non cambia. */
export const controllaRegistrazione = (client: Client, tenantId: string, siteId: string, id: string, resolution: "valida" | "non_valida") =>
  prova<Registrazione>(() =>
    client.POST("/api/v1/tenants/{tenant_id}/sites/{site_id}/sync-conflicts/{conflict_id}/review", { params: { path: { ...sede(tenantId, siteId), conflict_id: id } }, body: { resolution } }),
  );
