// Chiamate della pagina «Operatori» (W-STA-001, HCM-09 UI-RES-01/02). Tipi solo dal contratto OpenAPI. Il server e
// autoritativo: nessuna azione e data per riuscita prima della risposta e nessun permesso e dedotto dal client.
import type { components } from "@hcm/api-types";
import type { Client } from "../api/client";

export type Operatore = components["schemas"]["OperatorePubblico"];
export type OperatoreDettaglio = components["schemas"]["OperatoreDettaglio"];
export type OperatoreCreato = components["schemas"]["OperatoreCreato"];
export type AccountCollegato = components["schemas"]["AccountCollegato"];
export type EventoOperatore = components["schemas"]["EventoOperatore"];
export type CreaOperatore = components["schemas"]["CreaOperatore"];
export type NuovoAccountOperatore = components["schemas"]["NuovoAccountOperatore"];
export type ModificaOperatore = components["schemas"]["ModificaOperatore"];
export type MotivoNonAttivo = NonNullable<ModificaOperatore["reason_code"]>;

/** Una risposta del server che non e un successo: stato HTTP, codice del problema e campi non validi (mai valori). */
export interface Problema { stato: number; code: string; campi: { campo: string; codice: string }[]; /** Date ISO coinvolte (solo i 422 delle richieste: finestre inesistenti con l'ora legale). */ date?: string[]; /** Violazioni per occorrenza del 409 `proposta_non_valida` (solo codici e id). */ violazioni?: { occorrenza: string; codice: string }[]; /** 409/422 della conferma: il server ha ricontrollato sotto lock. */ ricalcolata?: boolean }

export type Esito<T> =
  | { tipo: "ok"; dati: T }
  | { tipo: "scaduta" } // 401
  | { tipo: "problema"; problema: Problema }
  | { tipo: "rete" };

interface Risposta { data?: unknown; error?: unknown; response: Response }

export async function prova<T>(chiamata: () => Promise<Risposta>): Promise<Esito<T>> {
  let r: Risposta;
  try {
    r = await chiamata();
  } catch (e) {
    if (e instanceof Error && e.name === "AbortError") throw e;
    return { tipo: "rete" };
  }
  const s = r.response.status;
  if (r.response.ok && r.data !== undefined) return { tipo: "ok", dati: r.data as T };
  if (s === 401) return { tipo: "scaduta" };
  const corpo = (r.error ?? {}) as { code?: unknown; field_errors?: { field?: unknown; code?: unknown }[]; dates?: unknown; violations?: { occurrence_id?: unknown; code?: unknown }[]; revalidated?: unknown };
  const date = Array.isArray(corpo.dates) ? corpo.dates.filter((d): d is string => typeof d === "string") : [];
  const violazioni = Array.isArray(corpo.violations)
    ? corpo.violations.filter((v) => typeof v?.occurrence_id === "string").map((v) => ({ occorrenza: String(v.occurrence_id), codice: String(v.code ?? "") }))
    : [];
  return {
    tipo: "problema",
    problema: {
      stato: s,
      code: typeof corpo.code === "string" ? corpo.code : "",
      campi: (corpo.field_errors ?? []).map((c) => ({ campo: String(c.field ?? ""), codice: String(c.code ?? "") })),
      ...(date.length ? { date } : {}),
      ...(violazioni.length ? { violazioni } : {}),
      ...(corpo.revalidated === true ? { ricalcolata: true } : {}),
    },
  };
}

export const ifMatch = (versione: number) => `"${versione}"`;
const sede = (tenantId: string, siteId: string) => ({ tenant_id: tenantId, site_id: siteId });

export interface FiltriElenco {
  stato?: "attivo" | "non_attivo" | undefined;
  qualificazione?: string | undefined;
  prestazione?: string | undefined;
  /** Giorno dell'idoneita (AAAA-MM-GG); vale solo con la prestazione. */
  giorno?: string | undefined;
  cursore?: string | undefined;
}

export interface PaginaOperatori { items: Operatore[]; next: string | null; asOf: string }

export async function elencoOperatori(client: Client, tenantId: string, siteId: string, f: FiltriElenco, segnale?: AbortSignal): Promise<Esito<PaginaOperatori>> {
  const query = {
    limit: 50,
    ...(f.stato ? { status: f.stato } : {}),
    ...(f.qualificazione ? { qualification_id: f.qualificazione } : {}),
    ...(f.prestazione ? { service_id: f.prestazione, ...(f.giorno ? { on: f.giorno } : {}) } : {}),
    ...(f.cursore ? { cursor: f.cursore } : {}),
  };
  const e = await prova<components["schemas"]["ElencoOperatori"]>(() =>
    client.GET("/api/v1/tenants/{tenant_id}/sites/{site_id}/operators", { params: { path: sede(tenantId, siteId), query }, ...(segnale ? { signal: segnale } : {}) }),
  );
  return e.tipo === "ok" ? { tipo: "ok", dati: { items: e.dati.items, next: e.dati.next_cursor, asOf: e.dati.as_of } } : e;
}

export const leggiOperatore = (client: Client, tenantId: string, siteId: string, id: string, segnale?: AbortSignal) =>
  prova<OperatoreDettaglio>(() =>
    client.GET("/api/v1/tenants/{tenant_id}/sites/{site_id}/operators/{operator_id}", {
      params: { path: { ...sede(tenantId, siteId), operator_id: id } },
      ...(segnale ? { signal: segnale } : {}),
    }),
  );

export const creaOperatore = (client: Client, tenantId: string, siteId: string, corpo: CreaOperatore) =>
  prova<OperatoreCreato>(() => client.POST("/api/v1/tenants/{tenant_id}/sites/{site_id}/operators", { params: { path: sede(tenantId, siteId) }, body: corpo }));

export const modificaOperatore = (client: Client, tenantId: string, siteId: string, id: string, versione: number, corpo: ModificaOperatore) =>
  prova<OperatoreDettaglio>(() =>
    client.PATCH("/api/v1/tenants/{tenant_id}/sites/{site_id}/operators/{operator_id}", {
      params: { path: { ...sede(tenantId, siteId), operator_id: id }, header: { "if-match": ifMatch(versione) } },
      body: corpo,
    }),
  );

export const sostituisciQualifiche = (client: Client, tenantId: string, siteId: string, id: string, versione: number, qualificationIds: string[]) =>
  prova<Operatore>(() =>
    client.PUT("/api/v1/tenants/{tenant_id}/sites/{site_id}/operators/{operator_id}/qualifications", {
      params: { path: { ...sede(tenantId, siteId), operator_id: id }, header: { "if-match": ifMatch(versione) } },
      body: { qualification_ids: qualificationIds },
    }),
  );

export const sostituisciDotazioni = (client: Client, tenantId: string, siteId: string, id: string, versione: number, equipmentTypeIds: string[]) =>
  prova<Operatore>(() =>
    client.PUT("/api/v1/tenants/{tenant_id}/sites/{site_id}/operators/{operator_id}/equipment", {
      params: { path: { ...sede(tenantId, siteId), operator_id: id }, header: { "if-match": ifMatch(versione) } },
      body: { equipment_type_ids: equipmentTypeIds },
    }),
  );

export const collegaAccount = (
  client: Client, tenantId: string, siteId: string, id: string, versione: number,
  corpo: { account_id: string } | { new_account: NuovoAccountOperatore },
) =>
  prova<AccountCollegato>(() =>
    client.POST("/api/v1/tenants/{tenant_id}/sites/{site_id}/operators/{operator_id}/account", {
      params: { path: { ...sede(tenantId, siteId), operator_id: id }, header: { "if-match": ifMatch(versione) } },
      body: corpo,
    }),
  );

// Sforamenti reali (W-STA-006, DEC-81): registrati dall'Amministrativo dall'hub; il tempo effettivo non si altera mai.
export type Sforamento = components["schemas"]["Sforamento"];
export type NuovoSforamento = components["schemas"]["NuovoSforamento"];
export type MotivoSforamento = NuovoSforamento["reason"];

export const leggiSforamenti = (client: Client, tenantId: string, siteId: string, id: string, segnale?: AbortSignal) =>
  prova<components["schemas"]["ElencoSforamenti"]>(() =>
    client.GET("/api/v1/tenants/{tenant_id}/sites/{site_id}/operators/{operator_id}/overruns", {
      params: { path: { ...sede(tenantId, siteId), operator_id: id } },
      ...(segnale ? { signal: segnale } : {}),
    }),
  );

export const registraSforamento = (client: Client, tenantId: string, siteId: string, id: string, corpo: NuovoSforamento) =>
  prova<Sforamento>(() =>
    client.POST("/api/v1/tenants/{tenant_id}/sites/{site_id}/operators/{operator_id}/overruns", {
      params: { path: { ...sede(tenantId, siteId), operator_id: id } },
      body: corpo,
    }),
  );

// Assenze (W-STA-004, DEC-136): il fatto si registra subito; nessuna visita cambia, il server dice quali non sono piu fattibili.
export type Assenza = components["schemas"]["Assenza"];
export type AssenzaRegistrata = components["schemas"]["AssenzaRegistrata"];
export type NuovaAssenza = components["schemas"]["NuovaAssenza"];

export const leggiAssenze = (client: Client, tenantId: string, siteId: string, id: string, segnale?: AbortSignal) =>
  prova<components["schemas"]["ElencoAssenze"]>(() =>
    client.GET("/api/v1/tenants/{tenant_id}/sites/{site_id}/operators/{operator_id}/unavailability", {
      params: { path: { ...sede(tenantId, siteId), operator_id: id } },
      ...(segnale ? { signal: segnale } : {}),
    }),
  );

export const registraAssenza = (client: Client, tenantId: string, siteId: string, id: string, corpo: NuovaAssenza) =>
  prova<AssenzaRegistrata>(() =>
    client.POST("/api/v1/tenants/{tenant_id}/sites/{site_id}/operators/{operator_id}/unavailability", { params: { path: { ...sede(tenantId, siteId), operator_id: id } }, body: corpo }),
  );

export const terminaAssenza = (client: Client, tenantId: string, siteId: string, id: string, assenza: string, fine?: string) =>
  prova<Assenza>(() =>
    client.POST("/api/v1/tenants/{tenant_id}/sites/{site_id}/operators/{operator_id}/unavailability/{unavailability_id}/end", {
      params: { path: { ...sede(tenantId, siteId), operator_id: id, unavailability_id: assenza } },
      body: fine ? { ends_at: fine } : {},
    }),
  );
