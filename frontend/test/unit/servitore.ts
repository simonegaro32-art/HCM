// Server finto dell'hub (fetch finto, nessuna rete): risponde come il contratto OpenAPI e registra le chiamate.
import { vi } from "vitest";
import type { components } from "@hcm/api-types";
import { creaHub, type OpzioniHub } from "./servitoreHub";

type Sede = components["schemas"]["SedePubblica"];
type Profilo = components["schemas"]["ProfiloPubblico"];

export const PWD = "pwd-di-prova";
export const CODICE_TOTP = "123456";
export const TENANT = "11111111-1111-4111-8111-111111111111";
export const sedeA: Sede = { id: "aaaaaaaa-0000-4000-8000-00000000000a", code: "SA", name: "Sede Alfa", timezone: "Europe/Rome" };
export const sedeB: Sede = { id: "bbbbbbbb-0000-4000-8000-00000000000b", code: "SB", name: "Sede Beta", timezone: "Europe/Rome" };

export interface Opzioni {
  sedi: Sede[];
  /** "O" = Operatore: nessuna sede nel profilo, 403 sul cambio sede. "A" = Amministrativo, "D" = Direzione (predefinito). */
  ruolo?: "D" | "A" | "O";
  /** Stato iniziale dei due booleani di GET /me. */
  totpAttivo?: boolean;
  emailVerificata?: boolean;
  totp?: boolean;
  autenticato?: boolean;
  contesto?: string | null;
  /** Pagina iniziale, visite e avvisi della sede. */
  hub?: OpzioniHub;
  /** Risposta per GET /eventi; predefinita: un evento col nome della sede attiva. */
  /** Stato del logout (predefinito 204). */
  logout?: number;
  eventi?: (richiesta: Request, contesto: string | null) => Response | Promise<Response>;
}

export const json = (stato: number, corpo: unknown) =>
  new Response(JSON.stringify(corpo), { status: stato, headers: { "Content-Type": "application/json" } });
export const problema = (stato: number, code: string) =>
  json(stato, { type: "about:blank", title: code, status: stato, code, correlation_id: "c-1" });

export function creaServitore(opzioni: Opzioni) {
  const stato = { autenticato: opzioni.autenticato ?? false, contesto: opzioni.contesto ?? null, totp: opzioni.totpAttivo ?? false, email: opzioni.emailVerificata ?? false };
  const chiamate: { metodo: string; percorso: string; corpo?: unknown }[] = [];
  const hub = creaHub(opzioni.hub); // pagina iniziale di una sede vuota
  const operatore = opzioni.ruolo === "O";
  const profilo = (): Profilo => ({
    account_id: "22222222-2222-4222-8222-222222222222",
    role: operatore ? "operatore" : opzioni.ruolo === "A" ? "amministrativo" : "direzione",
    display_name: "Utente Prova",
    site_ids: operatore ? [] : opzioni.sedi.map((s) => s.id),
    session_id: null,
    tenant_id: TENANT,
    tenant_name: "Azienda Prova",
    sites: operatore ? [] : opzioni.sedi,
    context_site_id: stato.contesto,
    totp_active: stato.totp,
    recovery_email_verified: stato.email,
  });
  const fetchFinto = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const r = input instanceof Request ? input : new Request(input, init);
    const percorso = new URL(r.url).pathname;
    const corpo = r.method === "POST" ? ((await r.clone().json().catch(() => undefined)) as Record<string, string> | undefined) : undefined;
    chiamate.push({ metodo: r.method, percorso, ...(corpo ? { corpo } : {}) });
    const chiave = `${r.method} ${percorso}`;
    if (chiave === "POST /api/v1/auth/login") {
      if (corpo?.password !== PWD) return problema(401, "credenziali_non_valide");
      if (opzioni.totp) return json(200, { status: "totp_required", challenge: "sfida-1" });
      stato.autenticato = true;
      return json(200, { status: "authenticated" });
    }
    if (chiave === "POST /api/v1/auth/totp/verify") {
      if (corpo?.code !== CODICE_TOTP) return problema(401, "totp_non_valido");
      stato.autenticato = true;
      return json(200, { status: "authenticated" });
    }
    if (chiave === "POST /api/v1/auth/logout") {
      if (opzioni.logout && opzioni.logout !== 204) return problema(opzioni.logout, "logout_non_riuscito");
      stato.autenticato = false;
      stato.contesto = null;
      return new Response(null, { status: 204 });
    }
    if (!stato.autenticato) return problema(401, "non_autenticato");
    if (chiave === "GET /api/v1/me") return json(200, profilo());
    if (chiave === `GET /api/v1/tenants/${TENANT}/sites`) return json(200, { items: operatore ? [] : opzioni.sedi });
    if (chiave === "POST /api/v1/me/context") {
      if (operatore) return problema(403, "ruolo_non_ammesso");
      const sede = opzioni.sedi.find((s) => s.id === corpo?.site_id);
      if (!sede) return problema(404, "sede_non_trovata");
      stato.contesto = sede.id;
      return json(200, { site_id: sede.id });
    }
    if (chiave === "GET /api/v1/eventi") {
      if (new URL(r.url).searchParams.get("ambito") !== `site:${stato.contesto}`) return problema(403, "ambito_negato");
      if (opzioni.eventi) return opzioni.eventi(r, stato.contesto);
      const nome = opzioni.sedi.find((s) => s.id === stato.contesto)?.name ?? "nessuna";
      return json(200, { eventi: [{ event_id: "1", event_type: `evento-${nome}`, aggregate_id: "a", aggregate_version: 1, occurred_at: "x", kind: "event" }], cursore: 1, completo: true });
    }
    return (await hub.risposta(r)) ?? problema(404, "non_trovato");
  });
  return { fetchFinto, chiamate, stato, hub, conteggio: (metodo: string, percorso: string) => chiamate.filter((c) => c.metodo === metodo && c.percorso === percorso).length };
}
