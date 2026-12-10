// Server finto dell'area Piattaforma (fetch finto, nessuna rete): risponde come il contratto OpenAPI e registra le
// chiamate, con le intestazioni e le credenziali effettivamente inviate.
import { vi } from "vitest";
import { json, problema } from "./servitore";

export const PWD_GP = "pwd-gp-di-prova";
export const TOTP_GP = "654321";
export const TICKET_GP = "ticket-gp-1";
export const REFRESH_GP = "refresh-gp-1";
export const TEMP_PWD = "Temp(Pw)\\9x";
export const SCADENZA = "2026-12-11T13:30:00+00:00";

export interface OpzioniGp {
  aziende?: { id: string; code: string; name: string; status: "attivo" | "disattivato"; created_at: string; version?: number }[];
  /** Stato per POST /tenants/{id}/activation (predefinito 200: stato cambiato, versione + 1). */
  stato?: number;
  /** Stato per POST /tenants (predefinito 201). */
  attiva?: number;
  /** Stato per POST /tenants/{id}/initial-credentials (predefinito 200). */
  rigenera?: number;
  /** Stato del login (predefinito sfida TOTP). */
  login?: number;
  /** Se true il ticket vale solo dopo un rinnovo: il primo GET /tenants riceve 401. */
  ticketScaduto?: boolean;
  /** Stato del rinnovo (predefinito 200). */
  rinnovo?: number;
  logout?: number;
}

export interface ChiamataGp { metodo: string; percorso: string; corpo?: Record<string, unknown>; autorizzazione: string | null; credenziali: RequestCredentials; ifMatch: string | null }

export function creaServitoreGp(o: OpzioniGp = {}) {
  const chiamate: ChiamataGp[] = [];
  let ticketScaduto = o.ticketScaduto ?? false;
  const fetchFinto = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const r = input instanceof Request ? input : new Request(input, init);
    const percorso = new URL(r.url).pathname;
    const corpo = r.method === "POST" ? ((await r.clone().json().catch(() => undefined)) as Record<string, unknown> | undefined) : undefined;
    chiamate.push({ metodo: r.method, percorso, ...(corpo ? { corpo } : {}), autorizzazione: r.headers.get("authorization"), credenziali: r.credentials, ifMatch: r.headers.get("if-match") });
    const chiave = `${r.method} ${percorso}`;
    const sessione = (ticket: string) => ({ ticket, ticket_expires_at: "2026-12-08T10:15:00+00:00", refresh_token: REFRESH_GP, session_expires_at: "2026-12-08T18:00:00+00:00", display_name: "Gestore Prova" });
    if (chiave === "POST /api/v1/platform/auth/login") {
      if (o.login && o.login !== 200) return problema(o.login, "x");
      if (corpo?.password !== PWD_GP) return problema(401, "credenziali_non_valide");
      return json(200, { status: "totp_required", challenge: "sfida-gp", challenge_expires_at: "2026-12-08T10:05:00+00:00" });
    }
    if (chiave === "POST /api/v1/platform/auth/totp/verify") {
      return corpo?.code === TOTP_GP && corpo.challenge === "sfida-gp" ? json(200, sessione(ticketScaduto ? "ticket-scaduto" : TICKET_GP)) : problema(401, "totp_non_valido");
    }
    if (chiave === "POST /api/v1/platform/auth/refresh") {
      if (o.rinnovo && o.rinnovo !== 200) return problema(o.rinnovo, "x");
      ticketScaduto = false;
      return json(200, sessione("ticket-gp-2"));
    }
    if (chiave === "POST /api/v1/platform/auth/logout") return o.logout === undefined || o.logout === 204 ? new Response(null, { status: 204 }) : problema(o.logout, "x");
    const atteso = ticketScaduto ? "ticket-gp-2" : ["Bearer ticket-gp-1", "Bearer ticket-gp-2"];
    const ok = r.headers.get("authorization");
    if (!ok || (ticketScaduto ? true : !(atteso as string[]).includes(ok))) return problema(401, "non_autenticato");
    if (chiave === "GET /api/v1/platform/tenants") return json(200, { items: o.aziende ?? [] });
    if (chiave === "POST /api/v1/platform/tenants") {
      if (o.attiva && o.attiva !== 201) return problema(o.attiva, "x");
      const c = corpo as { code: string; name: string; first_site: { code: string; name: string; timezone: string }; first_director: { username: string; display_name: string } };
      return json(201, {
        id: "99999999-0000-4000-8000-000000000001", code: c.code, name: c.name, status: "attivo", created_at: "2026-12-08T10:00:00+00:00",
        first_site: { id: "99999999-0000-4000-8000-000000000002", ...c.first_site },
        first_director: { id: "99999999-0000-4000-8000-000000000003", ...c.first_director, temporary_password: TEMP_PWD, temp_expires_at: SCADENZA },
      });
    }
    if (/^POST \/api\/v1\/platform\/tenants\/[^/]+\/initial-credentials$/.test(chiave)) {
      if (o.rigenera && o.rigenera !== 200) return problema(o.rigenera, "x");
      return json(200, { temporary_password: TEMP_PWD, temp_expires_at: SCADENZA });
    }
    const stato = /^POST \/api\/v1\/platform\/tenants\/([^/]+)\/activation$/.exec(chiave);
    if (stato) {
      if (o.stato && o.stato !== 200) return problema(o.stato, "x");
      const az = (o.aziende ?? []).find((a) => a.id === stato[1]);
      if (!az) return problema(404, "x");
      az.status = corpo?.active ? "attivo" : "disattivato";
      az.version = (az.version ?? 1) + 1;
      return json(200, { ...az });
    }
    return problema(404, "x");
  });
  return { fetchFinto, chiamate, conteggio: (m: string, p: string) => chiamate.filter((c) => c.metodo === m && c.percorso === p).length };
}
