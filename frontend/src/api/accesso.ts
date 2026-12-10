// Chiamate di accesso, profilo e sede (W-HUB-016, HCM-08). Tipi solo dal contratto OpenAPI. L'API e autoritativa:
// la UI non da per riuscita un'azione prima della risposta e non deduce permessi che il server non ha concesso.
import type { components } from "@hcm/api-types";
import type { Client } from "./client";

export type Profilo = components["schemas"]["ProfiloPubblico"];
export type Sede = components["schemas"]["SedePubblica"];

export type EsitoPasso =
  | { tipo: "ok" }
  | { tipo: "totp"; challenge: string }
  | { tipo: "cambio_password"; challenge: string }
  | { tipo: "rifiutato" } // 401/422: mai quale campo e sbagliato
  | { tipo: "limite" } // 429
  | { tipo: "errore" } // 503 e altro
  | { tipo: "rete" };

type Esito<T> = { tipo: "ok"; dati: T } | { tipo: "stato"; codice: number } | { tipo: "rete" } | { tipo: "annullata" };

/** Esegue la richiesta; una rete assente o una richiesta annullata non sono eccezioni per la UI. */
async function prova<T>(chiamata: () => Promise<{ data?: T | undefined; response: Response }>): Promise<Esito<T>> {
  try {
    const { data, response } = await chiamata();
    return data !== undefined && response.ok ? { tipo: "ok", dati: data } : { tipo: "stato", codice: response.status };
  } catch (e) {
    return e instanceof Error && e.name === "AbortError" ? { tipo: "annullata" } : { tipo: "rete" };
  }
}

function daEsitoAccesso(e: Esito<components["schemas"]["EsitoAccessoPubblico"]>): EsitoPasso {
  if (e.tipo === "rete" || e.tipo === "annullata") return { tipo: "rete" };
  if (e.tipo === "stato") {
    if (e.codice === 401 || e.codice === 422) return { tipo: "rifiutato" };
    return e.codice === 429 ? { tipo: "limite" } : { tipo: "errore" };
  }
  const d = e.dati;
  if (d.status === "authenticated") return { tipo: "ok" };
  if (d.status === "totp_required" && d.challenge) return { tipo: "totp", challenge: d.challenge };
  if (d.status === "password_change_required" && d.challenge) return { tipo: "cambio_password", challenge: d.challenge };
  return { tipo: "errore" };
}

export async function accedi(client: Client, company_code: string, username: string, password: string): Promise<EsitoPasso> {
  return daEsitoAccesso(await prova(() => client.POST("/api/v1/auth/login", { body: { company_code, username, password } })));
}

export async function verificaTotp(client: Client, challenge: string, code: string): Promise<EsitoPasso> {
  return daEsitoAccesso(await prova(() => client.POST("/api/v1/auth/totp/verify", { body: { challenge, code } })));
}

export type EsitoProfilo =
  | { tipo: "ok"; profilo: Profilo }
  | { tipo: "non_autenticato" }
  | { tipo: "errore" };

export async function leggiProfilo(client: Client, signal?: AbortSignal): Promise<EsitoProfilo | { tipo: "annullata" }> {
  const e = await prova(() => client.GET("/api/v1/me", signal ? { signal } : {}));
  if (e.tipo === "annullata") return e;
  if (e.tipo === "ok") return { tipo: "ok", profilo: e.dati };
  return e.tipo === "stato" && e.codice === 401 ? { tipo: "non_autenticato" } : { tipo: "errore" };
}

export type EsitoSedi = { tipo: "ok"; sedi: Sede[] } | { tipo: "non_autenticato" } | { tipo: "errore" };

export async function elencoSedi(client: Client, tenantId: string, signal?: AbortSignal): Promise<EsitoSedi> {
  const e = await prova(() =>
    client.GET("/api/v1/tenants/{tenant_id}/sites", { params: { path: { tenant_id: tenantId } }, ...(signal ? { signal } : {}) }),
  );
  if (e.tipo === "ok") return { tipo: "ok", sedi: e.dati.items };
  return e.tipo === "stato" && e.codice === 401 ? { tipo: "non_autenticato" } : { tipo: "errore" };
}

export type EsitoContesto =
  | { tipo: "ok"; siteId: string }
  | { tipo: "non_autenticato" }
  | { tipo: "vietato" } // 403: il ruolo non puo cambiare sede
  | { tipo: "non_trovata" } // 404: sede fuori ambito
  | { tipo: "errore" };

export async function impostaSede(client: Client, siteId: string): Promise<EsitoContesto> {
  const e = await prova(() => client.POST("/api/v1/me/context", { body: { site_id: siteId } }));
  if (e.tipo === "ok") return { tipo: "ok", siteId: e.dati.site_id };
  if (e.tipo === "stato") {
    if (e.codice === 401) return { tipo: "non_autenticato" };
    if (e.codice === 403) return { tipo: "vietato" };
    if (e.codice === 404) return { tipo: "non_trovata" };
  }
  return { tipo: "errore" };
}

/** Logout: riuscito solo con 204. Altrimenti la sessione sul server puo restare valida e la UI deve dirlo. */
export async function esci(client: Client): Promise<{ ok: boolean }> {
  try {
    const { response } = await client.POST("/api/v1/auth/logout", {});
    return { ok: response.status === 204 };
  } catch {
    return { ok: false };
  }
}
