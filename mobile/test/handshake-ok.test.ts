import { describe, expect, it } from "vitest";

import { ArchivioMemoria, Coda, type Porta } from "../src/sync/coda";
import type { Biometria } from "../src/auth/biometria-pura";
import { type ArchivioInstallazione, type ArchivioTitolo, GestoreAccesso, type Identita } from "../src/auth/gestore-pura";
import type { ArchivioRefresh } from "../src/auth/sessione-pura";

const BASE = "https://api.prova";
const T0 = Date.parse("2026-12-07T10:00:00Z");
const ORA = 3_600_000;
const IDENT: Identita = { tenantId: "t-1", accountId: "a-1" };
const iso = (ms: number) => new Date(ms).toISOString();
const json = (stato: number, corpo: unknown = {}) =>
  new Response(JSON.stringify(corpo), { status: stato, headers: { "content-type": "application/json" } });

class Mem implements ArchivioRefresh {
  valore: string | null = null;
  async leggi() {
    return this.valore;
  }
  async salva(v: string) {
    this.valore = v;
  }
  async cancella() {
    this.valore = null;
  }
}
class TitoliMem implements ArchivioTitolo {
  m = new Map<string, string>();
  fallisciSalva = false;
  k = (i: Identita) => `${i.tenantId}/${i.accountId}`;
  async leggi(i: Identita) {
    return this.m.get(this.k(i)) ?? null;
  }
  async salva(i: Identita, v: string) {
    if (this.fallisciSalva) throw new Error("disco pieno");
    this.m.set(this.k(i), v);
  }
  async cancella(i: Identita) {
    this.m.delete(this.k(i));
  }
}
class Inst implements ArchivioInstallazione {
  v: string | null = null;
  async leggi() {
    return this.v;
  }
  async salva(v: string) {
    this.v = v;
  }
}
const bio: Biometria = {
  disponibile: () => false,
  abilitata: async () => false,
  attiva: async () => undefined,
  disattiva: async () => undefined,
  sblocca: async () => true,
};

type Modo = "ok" | "rete" | number | "json_non_valido" | "json_non_risposta";

function setup() {
  const s = { modo: "ok" as Modo, refreshOk: true, attesa: null as Promise<void> | null, handshake: 0, ripristino: null as object | null, ripresi: [] as unknown[], guasto: false };
  const impl = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(new Request(input, init).url).pathname;
    if (url === "/api/v1/auth/refresh") {
      if (!s.refreshOk) return json(401);
      return json(200, { ticket: "T", refresh_token: "R" });
    }
    if (url === "/api/v1/me/sync/handshake") {
      s.handshake += 1;
      if (s.attesa) await s.attesa;
      if (s.modo === "rete") throw new TypeError("rete");
      if (typeof s.modo === "number") return json(s.modo);
      if (s.modo === "json_non_valido") return new Response("non json", { status: 200 });
      if (s.modo === "json_non_risposta") return json(200, { server_time: "no" });
      return json(200, {
        server_time: iso(T0),
        presented_grant_status: "assente",
        device_revoked: false,
        offline_grant_expires_at: iso(T0 + 8 * ORA),
        restore: s.ripristino,
        grants: [{ id: "g1", site_id: "s1", issued_at: iso(T0), expires_at: iso(T0 + 8 * ORA) }],
      });
    }
    if (url === "/api/v1/auth/login")
      return json(200, { status: "authenticated", ticket: "T", refresh_token: "R" });
    if (url === "/api/v1/auth/logout") return new Response(null, { status: 204 });
    if (url === "/api/v1/me") return json(200, { tenant_id: IDENT.tenantId, account_id: IDENT.accountId });
    return json(404);
  }) as unknown as typeof fetch;
  const refresh = new Mem();
  const ident = new Mem();
  const titoli = new TitoliMem();
  let n = 0;
  const g: GestoreAccesso = new GestoreAccesso({
    baseUrl: BASE,
    archivio: refresh,
    identita: ident,
    biometria: bio,
    contaPendenti: async () => 0,
    suRipristino: async (i, r) => {
      if (s.guasto) throw new Error("disco pieno");
      s.ripresi.push([i.accountId, r, g.handshakeRiuscito]);
    },
    titolo: { archivio: titoli, installazione: new Inst(), nuovoUuid: () => `uuid-${++n}` },
    fetchImpl: impl,
    ora: () => T0,
    monotono: () => 1000,
  });
  refresh.valore = "R0";
  ident.valore = JSON.stringify(IDENT);
  return { g, s, titoli };
}

async function avviatoOk() {
  const x = setup();
  await x.g.avvia();
  expect(x.g.handshakeRiuscito).toBe(true);
  return x;
}

describe("handshakeRiuscito sul GestoreAccesso vero", () => {
  it("false all'avvio, true dopo un 200 valido", async () => {
    const x = setup();
    expect(x.g.handshakeRiuscito).toBe(false);
    await x.g.avvia();
    expect(x.g.handshakeRiuscito).toBe(true);
  });

  it("server ripristinato: le registrazioni tornano in coda PRIMA che l'invio si riapra (SY-10)", async () => {
    const x = setup();
    x.s.ripristino = { recovered_to: iso(T0 - 2 * ORA), reopened_at: iso(T0 - ORA) };
    x.s.guasto = true;
    await x.g.avvia();
    expect(x.g.handshakeRiuscito).toBe(false); // non riuscito a rimetterle: niente parte prima di loro
    x.s.guasto = false;
    await x.g.handshake();
    expect(x.s.ripresi).toEqual([[IDENT.accountId, { da: T0 - 2 * ORA - 5 * 60_000, a: T0 - ORA }, false]]);
    expect(x.g.handshakeRiuscito).toBe(true);
  });

  const casi: [string, Modo][] = [
    ["rete assente", "rete"],
    ["403", 403],
    ["404", 404],
    ["422", 422],
    ["5xx", 503],
    ["JSON non valido", "json_non_valido"],
    ["risposta non riconosciuta", "json_non_risposta"],
  ];
  for (const [nome, modo] of casi) {
    it(`torna false dopo ${nome} (e a inizio tentativo)`, async () => {
      const x = await avviatoOk();
      x.s.modo = modo;
      await x.g.handshake();
      expect(x.g.handshakeRiuscito).toBe(false);
    });
  }

  it("false all'inizio di un nuovo tentativo, finché non risponde il server", async () => {
    const x = await avviatoOk();
    let sblocca!: () => void;
    x.s.attesa = new Promise<void>((r) => (sblocca = r));
    const p = x.g.handshake();
    await Promise.resolve();
    await Promise.resolve();
    expect(x.g.handshakeRiuscito).toBe(false);
    sblocca();
    await p;
    expect(x.g.handshakeRiuscito).toBe(true);
  });

  it("false dopo 401 (sessione terminata)", async () => {
    const x = await avviatoOk();
    x.s.modo = 401;
    x.s.refreshOk = false;
    await x.g.handshake();
    expect(x.g.handshakeRiuscito).toBe(false);
    expect(x.g.corrente.fase).toBe("accesso");
  });

  it("false dopo logout", async () => {
    const x = await avviatoOk();
    expect((await x.g.esci()).ok).toBe(true);
    expect(x.g.handshakeRiuscito).toBe(false);
  });

  it("false dopo un nuovo login, finché l'handshake non riesce", async () => {
    const x = await avviatoOk();
    await x.g.esci();
    x.s.modo = "rete";
    await x.g.accedi("AZ", "u", "p");
    await x.g.attendiHandshakeInCorso();
    expect(x.g.corrente.fase).toBe("attiva");
    expect(x.g.handshakeRiuscito).toBe(false);
    x.s.modo = "ok";
    await x.g.handshake();
    expect(x.g.handshakeRiuscito).toBe(true);
  });

  it("false dopo suReteAssente", async () => {
    const x = await avviatoOk();
    x.g.suReteAssente();
    expect(x.g.handshakeRiuscito).toBe(false);
  });

  it("scrittura del titolo fallita: handshakeOk resta false", async () => {
    const x = setup();
    x.titoli.fallisciSalva = true;
    await x.g.avvia();
    expect(x.g.handshakeRiuscito).toBe(false);
    const porta: Porta = {
      vista: () => x.g.vistaPorta(),
      istanti: () => x.g.istantiCorrenti(),
      handshakeRiuscito: () => x.g.handshakeRiuscito,
    };
    const coda = new Coda({ archivio: new ArchivioMemoria(), porta, ambito: IDENT, nuovoId: () => "v1" });
    const invii: number[] = [];
    const esito = await coda.sincronizza({ invia: async (v) => (invii.push(v.length), []) });
    expect(esito.bloccato).toBe(true);
    expect(invii).toEqual([]);
    x.titoli.fallisciSalva = false;
    await x.g.handshake();
    expect(x.g.handshakeRiuscito).toBe(true);
  });

  it("corsa: suReteAssente mentre l'handshake è in volo non lo riabilita", async () => {
    const x = await avviatoOk();
    let sblocca!: () => void;
    x.s.attesa = new Promise<void>((r) => (sblocca = r));
    const p = x.g.handshake();
    await Promise.resolve();
    await Promise.resolve();
    x.g.suReteAssente();
    sblocca();
    await p;
    expect(x.g.handshakeRiuscito).toBe(false);
    x.s.attesa = null;
    await x.g.handshake();
    expect(x.g.handshakeRiuscito).toBe(true);
  });
});
