// Chiamate dell'area Piattaforma (W-CFG-001, UI-GP-01). Tipi solo dal contratto OpenAPI. Il ticket del gestore
// piattaforma (GP) e una cosa DIVERSA dal ticket d'azienda: vive solo in memoria di questo modulo, mai nei cookie,
// nel localStorage o nello stato dell'hub d'azienda; le richieste vanno senza cookie (`credentials: omit`).
// L'API e autoritativa: la UI non da per riuscita un'azione prima della risposta.
import createClient from "openapi-fetch";
import type { components, paths } from "@hcm/api-types";

export type Azienda = components["schemas"]["AziendaMetadati"];
export type RichiestaAttivazione = components["schemas"]["RichiestaAttivazione"];
export type AziendaAttivata = components["schemas"]["AziendaAttivata"];
export type CredenzialiIniziali = components["schemas"]["CredenzialiIniziali"];
export type RichiestaStatoAzienda = components["schemas"]["RichiestaStatoAzienda"];
export type MotivoStato = RichiestaStatoAzienda["reason_code"];
type SessioneGp = components["schemas"]["SessioneGpPubblica"];

export type EsitoLoginGp =
  | { tipo: "sfida"; challenge: string }
  | { tipo: "rifiutato" } // 401/422: mai quale campo e sbagliato
  | { tipo: "limite" } // 429
  | { tipo: "errore" } // 503 e altro
  | { tipo: "rete" };

export type EsitoTotpGp = { tipo: "ok"; nome: string } | Exclude<EsitoLoginGp, { tipo: "sfida" }>;

/** Esito di una chiamata autenticata. `scaduta` = 401 anche dopo il rinnovo: serve un nuovo accesso. */
export type Esito<T> =
  | { tipo: "ok"; dati: T }
  | { tipo: "scaduta" }
  | { tipo: "conflitto" } // 409
  | { tipo: "non_valido" } // 422
  | { tipo: "limite" }
  | { tipo: "errore" }
  | { tipo: "rete" };

export interface ClienteGp {
  accedi(username: string, password: string): Promise<EsitoLoginGp>;
  verificaTotp(challenge: string, code: string): Promise<EsitoTotpGp>;
  elenco(): Promise<Esito<Azienda[]>>;
  attiva(corpo: RichiestaAttivazione): Promise<Esito<AziendaAttivata>>;
  rigenera(tenantId: string): Promise<Esito<CredenzialiIniziali>>;
  /** Disattiva o riattiva (UI-GP-02). `versione` = `version` dell'elenco, inviata come `If-Match`. */
  cambiaStato(tenantId: string, versione: number, corpo: RichiestaStatoAzienda): Promise<Esito<Azienda>>;
  esci(): Promise<{ ok: boolean }>;
  /** Dimentica ticket e refresh senza chiamare il server. */
  dimentica(): void;
}

const SENZA_TICKET = new Set(["/api/v1/platform/auth/login", "/api/v1/platform/auth/totp/verify", "/api/v1/platform/auth/refresh"]);

export function creaClienteGp(baseUrl: string, fetchImpl?: typeof fetch): ClienteGp {
  let ticket: string | null = null;
  let refresh: string | null = null;
  let rinnovo: Promise<boolean> | null = null;
  const base = (fetchImpl ?? globalThis.fetch).bind(globalThis);
  const fetchGp: typeof fetch = (input, init) => {
    const r = new Request(input, init);
    const intestazioni = new Headers(r.headers);
    if (ticket && !SENZA_TICKET.has(new URL(r.url).pathname)) intestazioni.set("Authorization", `Bearer ${ticket}`);
    return base(new Request(r, { headers: intestazioni, credentials: "omit" }));
  };
  const client = createClient<paths>({ baseUrl, fetch: fetchGp });

  function aperta(s: SessioneGp) {
    ticket = s.ticket;
    refresh = s.refresh_token;
  }
  const dimentica = () => { ticket = null; refresh = null; };

  async function prova<T>(chiamata: () => Promise<{ data?: T | undefined; response: Response }>): Promise<{ stato: number; dati?: T } | "rete"> {
    try {
      const { data, response } = await chiamata();
      return { stato: response.status, ...(data !== undefined && response.ok ? { dati: data } : {}) };
    } catch {
      return "rete";
    }
  }
  const daStato = (stato: number): "rifiutato" | "limite" | "errore" => (stato === 401 || stato === 422 ? "rifiutato" : stato === 429 ? "limite" : "errore");

  /** Un solo rinnovo alla volta; solo il 401 chiude la sessione (rete o 5xx non la buttano). */
  function rinnova(): Promise<boolean> {
    rinnovo ??= (async () => {
      const usato = refresh;
      if (!usato) return false;
      const r = await prova(() => client.POST("/api/v1/platform/auth/refresh", { body: { refresh_token: usato } }));
      if (r !== "rete" && r.dati) { aperta(r.dati); return true; }
      if (r !== "rete" && r.stato === 401) dimentica();
      return false;
    })().finally(() => { rinnovo = null; });
    return rinnovo;
  }

  async function autenticata<T>(chiamata: () => Promise<{ data?: T | undefined; response: Response }>): Promise<Esito<T>> {
    let r = await prova(chiamata);
    if (r !== "rete" && r.stato === 401 && (await rinnova())) r = await prova(chiamata); // un solo nuovo tentativo
    if (r === "rete") return { tipo: "rete" };
    if (r.dati !== undefined) return { tipo: "ok", dati: r.dati };
    if (r.stato === 401) { dimentica(); return { tipo: "scaduta" }; }
    if (r.stato === 409) return { tipo: "conflitto" };
    if (r.stato === 422) return { tipo: "non_valido" };
    return { tipo: r.stato === 429 ? "limite" : "errore" };
  }

  return {
    async accedi(username, password) {
      dimentica();
      const r = await prova(() => client.POST("/api/v1/platform/auth/login", { body: { username, password } }));
      if (r === "rete") return { tipo: "rete" };
      if (r.dati?.status === "totp_required") return { tipo: "sfida", challenge: r.dati.challenge };
      return { tipo: daStato(r.stato === 200 ? 500 : r.stato) };
    },
    async verificaTotp(challenge, code) {
      const r = await prova(() => client.POST("/api/v1/platform/auth/totp/verify", { body: { challenge, code } }));
      if (r === "rete") return { tipo: "rete" };
      if (r.dati) { aperta(r.dati); return { tipo: "ok", nome: r.dati.display_name }; }
      return { tipo: daStato(r.stato) };
    },
    elenco: async () => {
      const e = await autenticata(() => client.GET("/api/v1/platform/tenants"));
      return e.tipo === "ok" ? { tipo: "ok", dati: e.dati.items } : e;
    },
    attiva: (corpo) => autenticata(() => client.POST("/api/v1/platform/tenants", { body: corpo })),
    rigenera: (id) => autenticata(() => client.POST("/api/v1/platform/tenants/{id}/initial-credentials", { params: { path: { id } } })),
    cambiaStato: (id, versione, corpo) =>
      autenticata(() => client.POST("/api/v1/platform/tenants/{id}/activation", { params: { path: { id }, header: { "if-match": `"${versione}"` } }, body: corpo })),
    async esci() {
      let ok = false;
      try {
        const { response } = await client.POST("/api/v1/platform/auth/logout", {});
        ok = response.status === 204;
      } catch {
        ok = false;
      }
      dimentica();
      return { ok };
    },
    dimentica,
  };
}
