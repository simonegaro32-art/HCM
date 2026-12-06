import { describe, expect, it, vi } from "vitest";

import { COOKIE_CSRF, creaSessioneWeb, type LucchettoFraSchede } from "../../src/api/sessione";

const BASE = "https://hub.prova";

type Registro = { url: string; metodo: string; intestazioni: Headers; credenziali: string }[];

/** `fetch` finto: risponde dalla coda, registra ogni richiesta. */
function finto(risposte: (url: string, n: number) => Response) {
  const registro: Registro = [];
  const impl = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const r = new Request(input, init);
    registro.push({ url: new URL(r.url).pathname, metodo: r.method, intestazioni: r.headers, credenziali: r.credentials });
    return risposte(new URL(r.url).pathname, registro.length);
  });
  return { impl: impl as unknown as typeof fetch, registro };
}

const json = (stato: number, corpo: unknown = {}) =>
  new Response(JSON.stringify(corpo), { status: stato, headers: { "content-type": "application/json" } });

describe("sessione web (cookie, CSRF, rinnovo)", () => {
  it("ogni richiesta porta le credenziali same-origin e il tipo di client; il CSRF solo se modifica", async () => {
    const { impl, registro } = finto(() => json(200));
    const s = creaSessioneWeb({ baseUrl: BASE, fetchImpl: impl, leggiCookie: (n) => (n === COOKIE_CSRF ? "tok" : undefined) });
    await s.fetch(`${BASE}/api/v1/me`);
    await s.fetch(`${BASE}/api/v1/me/sessions/revoke-others`, { method: "POST" });
    expect(registro[0]?.credenziali).toBe("same-origin");
    expect(registro[0]?.intestazioni.get("X-HCM-Client")).toBe("web");
    expect(registro[0]?.intestazioni.get("X-CSRF-Token")).toBeNull();
    expect(registro[1]?.intestazioni.get("X-CSRF-Token")).toBe("tok");
    expect(registro[1]?.intestazioni.get("Authorization")).toBeNull(); // nessun token in JavaScript
  });

  it("401: un solo rinnovo condiviso fra le richieste concorrenti, poi un solo nuovo tentativo", async () => {
    let rinnovato = false;
    const { impl, registro } = finto((url) => {
      if (url === "/api/v1/auth/refresh") {
        rinnovato = true;
        return json(200);
      }
      return rinnovato ? json(200, { ok: true }) : json(401);
    });
    const s = creaSessioneWeb({ baseUrl: BASE, fetchImpl: impl, leggiCookie: () => "tok" });
    const risposte = await Promise.all([1, 2, 3].map((n) => s.fetch(`${BASE}/api/v1/me?n=${n}`)));
    expect(risposte.map((r) => r.status)).toEqual([200, 200, 200]);
    expect(registro.filter((r) => r.url === "/api/v1/auth/refresh")).toHaveLength(1);
    expect(registro.filter((r) => r.url === "/api/v1/me")).toHaveLength(6); // 3 + 3 nuovi tentativi
  });

  it("rinnovo rifiutato: nessun ciclo, si avvisa l'interfaccia e resta il 401", async () => {
    const scaduta = vi.fn();
    const { impl, registro } = finto((url) => (url === "/api/v1/auth/refresh" ? json(401) : json(401)));
    const s = creaSessioneWeb({ baseUrl: BASE, fetchImpl: impl, suSessioneScaduta: scaduta, attesaRitentativoMs: 1 });
    const r = await s.fetch(`${BASE}/api/v1/me`);
    expect(r.status).toBe(401);
    expect(scaduta).toHaveBeenCalledTimes(1);
    expect(registro.map((x) => x.url)).toEqual(["/api/v1/me", "/api/v1/auth/refresh", "/api/v1/auth/refresh"]);
  });

  it("le rotte di accesso non innescano il rinnovo; il logout e idempotente", async () => {
    const { impl, registro } = finto(() => json(401));
    const s = creaSessioneWeb({ baseUrl: BASE, fetchImpl: impl, leggiCookie: () => "tok" });
    expect((await s.fetch(`${BASE}/api/v1/auth/login`, { method: "POST", body: "{}" })).status).toBe(401);
    expect(registro).toHaveLength(1);
    await s.esci();
    await s.esci();
    expect(registro.filter((r) => r.url === "/api/v1/auth/logout")).toHaveLength(2);
  });

  it("rete assente nel rinnovo: la richiesta fallisce senza uscire dalla sessione", async () => {
    const scaduta = vi.fn();
    let chiamate = 0;
    const impl = (async (input: RequestInfo | URL) => {
      chiamate += 1;
      if (new URL(new Request(input).url).pathname.endsWith("/refresh")) throw new TypeError("rete");
      return json(401);
    }) as unknown as typeof fetch;
    const s = creaSessioneWeb({ baseUrl: BASE, fetchImpl: impl, suSessioneScaduta: scaduta });
    expect((await s.fetch(`${BASE}/api/v1/me`)).status).toBe(401);
    expect(scaduta).not.toHaveBeenCalled();
    expect(chiamate).toBe(2);
  });

  it("il rinnovo passa dal lucchetto fra schede e la 403 non riporta all'accesso", async () => {
    const scaduta = vi.fn();
    let richieste = 0;
    const lucchetto: LucchettoFraSchede = (azione) => {
      richieste += 1;
      return azione();
    };
    const { impl } = finto((url) => (url === "/api/v1/auth/refresh" ? json(403) : json(401)));
    const s = creaSessioneWeb({ baseUrl: BASE, fetchImpl: impl, lucchetto, suSessioneScaduta: scaduta });
    expect((await s.fetch(`${BASE}/api/v1/me`)).status).toBe(401);
    expect(richieste).toBe(1);
    expect(scaduta).not.toHaveBeenCalled();
  });

  it("senza lucchetto un 401 del rinnovo tardivo si ritenta una volta prima di andare all'accesso", async () => {
    const scaduta = vi.fn();
    let rinnovi = 0;
    const { impl } = finto((url) => {
      if (url === "/api/v1/auth/refresh") return ++rinnovi === 1 ? json(401) : json(200);
      return rinnovi >= 2 ? json(200) : json(401);
    });
    const s = creaSessioneWeb({ baseUrl: BASE, fetchImpl: impl, suSessioneScaduta: scaduta, attesaRitentativoMs: 1 });
    expect((await s.fetch(`${BASE}/api/v1/me`)).status).toBe(200);
    expect(rinnovi).toBe(2);
    expect(scaduta).not.toHaveBeenCalled();
  });
});
