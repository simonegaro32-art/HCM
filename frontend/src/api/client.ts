// Client API tipizzato dal contratto OpenAPI (W-ARC-003, CA-ARC-003-01). I tipi si rigenerano con
// `npm run genera-tipi`; un test confronta il file con il contratto, così non possono divergere.
// L'hub non decide i permessi: mostra solo ciò che il backend restituisce. 401/403 = accesso negato.
import createClient from "openapi-fetch";
import type { components, paths } from "@hcm/api-types";
import { creaSessioneWeb, type OpzioniSessione } from "./sessione";

export type Evento = components["schemas"]["EventoPubblico"];

export function creaClient(baseUrl: string, fetchImpl?: typeof fetch) {
  return createClient<paths>(fetchImpl ? { baseUrl, fetch: fetchImpl } : { baseUrl });
}

/** Client con la sessione web (W-SEC-004): cookie HttpOnly, CSRF e un solo rinnovo alla volta. */
export function creaClientConSessione(baseUrl: string, opzioni: Omit<OpzioniSessione, "baseUrl"> = {}) {
  const sessione = creaSessioneWeb({ baseUrl, ...opzioni });
  return { client: creaClient(baseUrl, sessione.fetch), sessione };
}

export type Client = ReturnType<typeof creaClient>;

export type EsitoEventi =
  | { tipo: "ok"; eventi: Evento[]; cursore: number }
  | { tipo: "negato"; codice: 401 | 403 }
  | { tipo: "errore"; codice: number };

/** Recupero eventi (HCM-08 API-022). Il ticket arriverà dal login in M03. */
export async function eventi(client: Client, ambito: string, dopo: number, ticket?: string, segnale?: AbortSignal): Promise<EsitoEventi> {
  const { data, response } = await client.GET("/api/v1/eventi", {
    params: {
      query: { ambito, dopo },
      header: ticket ? { authorization: `Bearer ${ticket}` } : {},
    },
    ...(segnale ? { signal: segnale } : {}),
  });
  if (response.status === 401 || response.status === 403) return { tipo: "negato", codice: response.status };
  if (!data) return { tipo: "errore", codice: response.status };
  return { tipo: "ok", eventi: data.eventi, cursore: data.cursore };
}

export async function pronto(client: Client): Promise<boolean> {
  const { data } = await client.GET("/health/ready");
  return data?.status === "ok";
}
