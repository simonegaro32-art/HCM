import { describe, expect, it, vi } from "vitest";

import { type ArchivioRefresh, SessioneMobile } from "../src/auth/sessione-pura";

const BASE = "https://api.prova";

class ArchivioMemoria implements ArchivioRefresh {
  valore: string | null = null;
  async leggi() {
    return this.valore;
  }
  async salva(refresh: string) {
    this.valore = refresh;
  }
  async cancella() {
    this.valore = null;
  }
}

const json = (stato: number, corpo: unknown = {}) =>
  new Response(JSON.stringify(corpo), { status: stato, headers: { "content-type": "application/json" } });

function server() {
  const chiamate: { url: string; auth: string | null; corpo: string }[] = [];
  let generazione = 1;
  let ticketValido = "T1";
  const impl = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const r = new Request(input, init);
    const url = new URL(r.url).pathname;
    chiamate.push({ url, auth: r.headers.get("Authorization"), corpo: await r.clone().text() });
    if (url === "/api/v1/auth/refresh") {
      generazione += 1;
      ticketValido = `T${generazione}`;
      return json(200, { ticket: ticketValido, refresh_token: `R${generazione}` });
    }
    if (url === "/api/v1/auth/logout") return new Response(null, { status: 204 });
    return r.headers.get("Authorization") === `Bearer ${ticketValido}` ? json(200, { ok: true }) : json(401);
  }) as unknown as typeof fetch;
  return { impl, chiamate, scadiTicket: () => (ticketValido = "scaduto") };
}

describe("sessione mobile (refresh nell'archivio sicuro, un solo rinnovo)", () => {
  it("l'avvio salva il refresh nell'archivio e tiene il ticket in memoria; le richieste portano il Bearer", async () => {
    const s = server();
    const archivio = new ArchivioMemoria();
    const sessione = new SessioneMobile({ baseUrl: BASE, archivio, fetchImpl: s.impl });
    await sessione.avvia({ ticket: "T1", refresh_token: "R1" });
    expect(archivio.valore).toBe("R1");
    expect((await sessione.fetch(`${BASE}/api/v1/me`)).status).toBe(200);
    expect(s.chiamate[0]?.auth).toBe("Bearer T1");
  });

  it("401 concorrenti: un solo rinnovo (mutex), il nuovo refresh si salva, un solo nuovo tentativo", async () => {
    const s = server();
    const archivio = new ArchivioMemoria();
    const sessione = new SessioneMobile({ baseUrl: BASE, archivio, fetchImpl: s.impl });
    await sessione.avvia({ ticket: "T1", refresh_token: "R1" });
    s.scadiTicket();
    const risposte = await Promise.all([1, 2, 3, 4].map((n) => sessione.fetch(`${BASE}/api/v1/me?n=${n}`)));
    expect(risposte.map((r) => r.status)).toEqual([200, 200, 200, 200]);
    expect(s.chiamate.filter((c) => c.url === "/api/v1/auth/refresh")).toHaveLength(1);
    expect(JSON.parse(s.chiamate.find((c) => c.url === "/api/v1/auth/refresh")?.corpo ?? "{}")).toEqual({
      refresh_token: "R1",
    });
    expect(archivio.valore).toBe("R2");
  });

  it("refresh rifiutato (401): archivio svuotato, interfaccia avvisata, nessun ciclo", async () => {
    const scaduta = vi.fn();
    const archivio = new ArchivioMemoria();
    const impl = (async () => json(401)) as unknown as typeof fetch;
    const sessione = new SessioneMobile({ baseUrl: BASE, archivio, fetchImpl: impl, suSessioneScaduta: scaduta });
    await sessione.avvia({ ticket: "T1", refresh_token: "R1" });
    expect((await sessione.fetch(`${BASE}/api/v1/me`)).status).toBe(401);
    expect(scaduta).toHaveBeenCalledTimes(1);
    expect(archivio.valore).toBeNull();
    expect(sessione.autenticata).toBe(false);
  });

  it("rete assente nel rinnovo: il refresh resta nell'archivio e non si esce", async () => {
    const scaduta = vi.fn();
    const archivio = new ArchivioMemoria();
    let n = 0;
    const impl = (async (input: RequestInfo | URL) => {
      n += 1;
      if (new URL(new Request(input).url).pathname.endsWith("/refresh")) throw new TypeError("rete");
      return json(401);
    }) as unknown as typeof fetch;
    const sessione = new SessioneMobile({ baseUrl: BASE, archivio, fetchImpl: impl, suSessioneScaduta: scaduta });
    await sessione.avvia({ ticket: "T1", refresh_token: "R1" });
    expect((await sessione.fetch(`${BASE}/api/v1/me`)).status).toBe(401);
    expect(archivio.valore).toBe("R1");
    expect(scaduta).not.toHaveBeenCalled();
    expect(n).toBe(2);
  });

  it("senza refresh non si tenta nessun rinnovo", async () => {
    const s = server();
    const sessione = new SessioneMobile({ baseUrl: BASE, archivio: new ArchivioMemoria(), fetchImpl: s.impl });
    expect(await sessione.rinnova()).toBe(false);
    expect(s.chiamate).toHaveLength(0);
  });

  it("logout: revoca col refresh anche a ticket scaduto e svuota l'archivio; ripetuto non fallisce", async () => {
    const s = server();
    const archivio = new ArchivioMemoria();
    const sessione = new SessioneMobile({ baseUrl: BASE, archivio, fetchImpl: s.impl });
    await sessione.avvia({ ticket: "T1", refresh_token: "R1" });
    await sessione.esci();
    expect(JSON.parse(s.chiamate[0]?.corpo ?? "{}")).toEqual({ refresh_token: "R1" });
    expect(archivio.valore).toBeNull();
    await sessione.esci();
    expect(s.chiamate.filter((c) => c.url === "/api/v1/auth/logout")).toHaveLength(2);
  });
});
