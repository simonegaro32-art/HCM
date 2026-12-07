import { describe, expect, it } from "vitest";

import type { Biometria } from "../src/auth/biometria-pura";
import {
  type ArchivioInstallazione,
  type ArchivioTitolo,
  GestoreAccesso,
  type Identita,
  MSG_SESSIONE_TERMINATA,
} from "../src/auth/gestore-pura";
import {
  applicaHandshake,
  leggiRisposta,
  testoTitolo,
  TOLLERANZA_OROLOGIO_MS,
  valutaTitolo,
} from "../src/auth/titolo-offline-pura";
import type { ArchivioRefresh } from "../src/auth/sessione-pura";
import { ArchivioMemoria, Coda } from "../src/sync/coda";

const BASE = "https://api.prova";
const T0 = Date.parse("2026-12-07T10:00:00Z");
const MIN = 60_000;
const ORA = 60 * MIN;
const IDENT: Identita = { tenantId: "t-1", accountId: "a-1" };
const ALTRO: Identita = { tenantId: "t-1", accountId: "a-2" };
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
  k = (i: Identita) => `${i.tenantId}/${i.accountId}`;
  async leggi(i: Identita) {
    return this.m.get(this.k(i)) ?? null;
  }
  async salva(i: Identita, v: string) {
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

interface Hs {
  stato: number;
  corpo: (adesso: number, richiesta: Record<string, unknown>) => unknown;
  rete: boolean;
  attesa: Promise<void> | null;
}

function setup(o: { identita?: Identita; pendenti?: () => Promise<number> } = {}) {
  const identita = o.identita ?? IDENT;
  const t = { sistema: T0, monotono: 1000 };
  const srv = {
    refreshValido: true,
    chiamate: [] as { url: string; corpo: Record<string, unknown> }[],
    hs: {
      stato: 200,
      rete: true,
      attesa: null,
      corpo: (adesso: number) => ({
        server_time: iso(adesso),
        scope_revision: 1,
        presented_grant_status: "assente",
        device_revoked: false,
        offline_grant_expires_at: iso(adesso + 8 * ORA),
        grants: [{ id: "g1", site_id: "s1", issued_at: iso(adesso), expires_at: iso(adesso + 8 * ORA) }],
      }),
    } as Hs,
    refreshN: 0,
  };
  const impl = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const r = new Request(input, init);
    const url = new URL(r.url).pathname;
    const corpo = r.method === "POST" ? ((await r.clone().json().catch(() => ({}))) as Record<string, unknown>) : {};
    srv.chiamate.push({ url, corpo });
    if (url === "/api/v1/auth/refresh") {
      if (!srv.hs.rete) throw new TypeError("rete");
      if (!srv.refreshValido) return json(401);
      srv.refreshN += 1;
      return json(200, { ticket: "T" + srv.refreshN, refresh_token: "R" + srv.refreshN });
    }
    if (url === "/api/v1/me/sync/handshake") {
      if (!srv.hs.rete) throw new TypeError("rete");
      if (srv.hs.attesa) await srv.hs.attesa;
      if (srv.hs.stato !== 200) return json(srv.hs.stato);
      return json(200, srv.hs.corpo(t.sistema, corpo));
    }
    if (url === "/api/v1/auth/logout") return new Response(null, { status: 204 });
    if (url === "/api/v1/me") return json(200, { tenant_id: identita.tenantId, account_id: identita.accountId });
    return json(404);
  }) as unknown as typeof fetch;
  const refresh = new Mem();
  const ident = new Mem();
  const titoli = new TitoliMem();
  const inst = new Inst();
  const memoria = new ArchivioMemoria();
  const coda = new Coda({ ambito: identita, archivio: memoria, nuovoId: () => "v1" });
  let n = 0;
  const g = new GestoreAccesso({
    baseUrl: BASE,
    archivio: refresh,
    identita: ident,
    biometria: bio,
    contaPendenti: o.pendenti ?? (async () => 0),
    titolo: { archivio: titoli, installazione: inst, nuovoUuid: () => `uuid-${++n}` },
    fetchImpl: impl,
    ora: () => t.sistema,
    monotono: () => t.monotono,
  });
  refresh.valore = "R0";
  ident.valore = JSON.stringify(identita);
  return {
    g,
    srv,
    refresh,
    titoli,
    inst,
    coda,
    identita,
    avanza: (ms: number) => {
      t.sistema += ms;
      t.monotono += ms;
    },
    indietro: (ms: number) => {
      t.sistema -= ms;
    },
    handshakes: () => srv.chiamate.filter((c) => c.url === "/api/v1/me/sync/handshake"),
  };
}

describe("titolo offline: stati e regole pure", () => {
  const ora = (sistema: number, monotono = 0) => ({ sistema, monotono });
  const titolo = (extra = {}) => ({
    versione: 1 as const,
    grants: [{ id: "g1", siteId: "s1", expiresAt: T0 + ORA }],
    expiresAt: T0 + ORA,
    serverTime: T0,
    ricevutoSistema: T0,
    ricevutoMonotono: 0,
    revocato: false,
    scartati: [] as string[],
    ...extra,
  });

  it("quattro stati distinti", () => {
    expect(valutaTitolo(null, ora(T0)).stato).toBe("assente");
    expect(valutaTitolo(titolo(), ora(T0 + MIN)).stato).toBe("valido");
    expect(valutaTitolo(titolo(), ora(T0 + ORA)).stato).toBe("scaduto"); // >= expires_at
    expect(valutaTitolo(titolo({ revocato: true }), ora(T0 + MIN)).stato).toBe("revocato");
  });

  it("orologio indietro oltre 2 minuti: scaduto; entro 2 minuti: valido", () => {
    expect(valutaTitolo(titolo(), ora(T0 - TOLLERANZA_OROLOGIO_MS - 1)).stato).toBe("scaduto");
    expect(valutaTitolo(titolo(), ora(T0 - TOLLERANZA_OROLOGIO_MS)).stato).toBe("valido");
  });

  it("il tempo monotono non si può aggirare spostando l'orologio avanti o indietro", () => {
    // stesso avvio: 2 ore di tempo monotono ma orologio di sistema fermo -> scaduto
    expect(valutaTitolo(titolo(), ora(T0, 2 * ORA)).stato).toBe("scaduto");
  });

  it("testi in italiano per ogni stato", () => {
    expect(testoTitolo({ stato: "scaduto", scadeIlLocale: null })).toBe("Lavoro offline scaduto: collegati a internet");
    expect(testoTitolo({ stato: "revocato", scadeIlLocale: null })).toBe("Lavoro offline revocato");
    expect(testoTitolo({ stato: "non_disponibile", scadeIlLocale: null })).toBe(
      "Lavoro offline non disponibile per questo accesso",
    );
    expect(testoTitolo({ stato: "valido", scadeIlLocale: T0 })).toMatch(/^Lavoro offline consentito fino alle \d\d:\d\d$/);
  });

  it("un titolo scaduto non si riattiva col solo ripresentarsi dello stesso grant; solo uno nuovo lo sostituisce", () => {
    const scaduto = titolo({ expiresAt: T0 + MIN, grants: [{ id: "g1", siteId: "s1", expiresAt: T0 + MIN }] });
    const adesso = ora(T0 + 5 * MIN);
    const stessoGrant = leggiRisposta({
      server_time: iso(T0 + 5 * MIN),
      presented_grant_status: "scaduto",
      device_revoked: false,
      grants: [{ id: "g1", site_id: "s1", issued_at: iso(T0), expires_at: iso(T0 + 9 * ORA) }],
    })!;
    const dopo = applicaHandshake(scaduto, stessoGrant, adesso, true);
    expect(valutaTitolo(dopo, adesso).stato).toBe("scaduto");
    const nuovo = leggiRisposta({
      server_time: iso(T0 + 5 * MIN),
      presented_grant_status: "scaduto",
      device_revoked: false,
      grants: [{ id: "g2", site_id: "s1", issued_at: iso(T0), expires_at: iso(T0 + 9 * ORA) }],
    })!;
    expect(valutaTitolo(applicaHandshake(scaduto, nuovo, adesso, true), adesso).stato).toBe("valido");
  });

  it("il client non estende mai la scadenza di un titolo valido", () => {
    const adesso = ora(T0 + MIN);
    const r = leggiRisposta({
      server_time: iso(T0 + MIN),
      presented_grant_status: "valido",
      device_revoked: false,
      grants: [{ id: "g1", site_id: "s1", issued_at: iso(T0), expires_at: iso(T0 + 20 * ORA) }],
    })!;
    expect(applicaHandshake(titolo(), r, adesso, true)!.expiresAt).toBe(T0 + ORA);
  });

  it("risposta malformata: ignorata", () => {
    expect(leggiRisposta({ server_time: "no" })).toBeNull();
    expect(leggiRisposta(null)).toBeNull();
  });
});

describe("handshake nel gestore", () => {
  it("all'avvio online: UUID di installazione stabile, titolo valido salvato per tenant+account", async () => {
    const x = setup();
    await x.g.avvia();
    expect(x.g.titolo.stato).toBe("valido");
    expect(x.handshakes()).toHaveLength(1);
    expect(x.handshakes()[0]!.corpo).toEqual({ app_instance_id: "uuid-1" });
    expect(x.titoli.m.has("t-1/a-1")).toBe(true);
    await x.g.handshake();
    expect(x.handshakes()[1]!.corpo["app_instance_id"]).toBe("uuid-1");
    expect(x.handshakes()[1]!.corpo["grant_id"]).toBe("g1");
    expect(x.inst.v).toBe("uuid-1");
  });

  it("la riconnessione non riattiva un titolo scaduto: serve un grant nuovo", async () => {
    const x = setup();
    await x.g.avvia();
    x.avanza(9 * ORA);
    expect(x.g.titolo.stato).toBe("scaduto");
    x.srv.hs.corpo = (a) => ({
      server_time: iso(a),
      scope_revision: 1,
      presented_grant_status: "scaduto",
      device_revoked: false,
      offline_grant_expires_at: null,
      grants: [{ id: "g1", site_id: "s1", issued_at: iso(a), expires_at: iso(a + ORA) }],
    });
    await x.g.suRiconnessione();
    expect(x.g.titolo.stato).toBe("scaduto");
    x.srv.hs.corpo = (a) => ({
      server_time: iso(a),
      scope_revision: 1,
      presented_grant_status: "scaduto",
      device_revoked: false,
      offline_grant_expires_at: iso(a + ORA),
      grants: [{ id: "g2", site_id: "s1", issued_at: iso(a), expires_at: iso(a + ORA) }],
    });
    await x.g.suRiconnessione();
    expect(x.g.titolo.stato).toBe("valido");
  });

  it("orologio indietro oltre 2 minuti -> scaduto", async () => {
    const x = setup();
    await x.g.avvia();
    x.indietro(3 * MIN);
    expect(x.g.titolo.stato).toBe("scaduto");
  });

  it("revocato dal server -> revocato anche se non scaduto, e niente nuovi titoli", async () => {
    const x = setup();
    await x.g.avvia();
    x.srv.hs.corpo = (a) => ({
      server_time: iso(a),
      scope_revision: 2,
      presented_grant_status: "revocato",
      device_revoked: false,
      offline_grant_expires_at: iso(a + ORA),
      grants: [{ id: "g9", site_id: "s1", issued_at: iso(a), expires_at: iso(a + ORA) }],
    });
    await x.g.handshake();
    expect(x.g.titolo.stato).toBe("revocato");
    expect(testoTitolo(x.g.titolo)).toBe("Lavoro offline revocato");
  });

  it("device_revoked -> revocato", async () => {
    const x = setup();
    await x.g.avvia();
    x.srv.hs.corpo = (a) => ({
      server_time: iso(a),
      scope_revision: 2,
      presented_grant_status: "valido",
      device_revoked: true,
      offline_grant_expires_at: null,
      grants: [],
    });
    await x.g.handshake();
    expect(x.g.titolo.stato).toBe("revocato");
  });

  it("rete assente: stato locale invariato (valido resta valido, scaduto resta scaduto)", async () => {
    const x = setup();
    await x.g.avvia();
    x.srv.hs.rete = false;
    await x.g.handshake();
    expect(x.g.titolo.stato).toBe("valido");
    x.avanza(9 * ORA);
    await x.g.handshake();
    expect(x.g.titolo.stato).toBe("scaduto");
  });

  it("403: non disponibile, nessuna ripetizione di richieste", async () => {
    const x = setup();
    x.srv.hs.stato = 403;
    await x.g.avvia();
    expect(x.g.titolo.stato).toBe("non_disponibile");
    expect(x.g.corrente.fase).toBe("attiva"); // l'app per D/A non si rompe
    await x.g.suRiconnessione();
    await x.g.handshake();
    expect(x.handshakes()).toHaveLength(1);
    expect(x.titoli.m.size).toBe(0);
  });

  it("401 (refresh rifiutato): Accesso, coda conservata, titolo locale revocato", async () => {
    const x = setup();
    await x.coda.accoda("evento", { n: 1 });
    await x.g.avvia();
    expect(x.g.titolo.stato).toBe("valido");
    x.srv.hs.stato = 401;
    x.srv.refreshValido = false;
    await x.g.handshake();
    expect(x.g.corrente).toMatchObject({ fase: "accesso", avviso: MSG_SESSIONE_TERMINATA });
    expect((await x.coda.pendenti()).length).toBe(1);
    const salvato = JSON.parse(x.titoli.m.get("t-1/a-1")!);
    expect(salvato.revocato).toBe(true);
    expect(salvato.grants).toEqual([]);
  });

  it("401 sull'handshake anche con refresh valido: sessione terminata, titolo revocato", async () => {
    const x = setup();
    await x.g.avvia();
    x.srv.hs.stato = 401;
    await x.g.handshake();
    expect(x.g.corrente.fase).toBe("accesso");
    expect(JSON.parse(x.titoli.m.get("t-1/a-1")!).revocato).toBe(true);
  });

  it("logout: titolo revocato su disco; un altro account non vede quello del precedente", async () => {
    const x = setup();
    await x.g.avvia();
    expect((await x.g.esci()).ok).toBe(true);
    expect(JSON.parse(x.titoli.m.get("t-1/a-1")!).revocato).toBe(true);
    expect(x.g.titolo.stato).toBe("assente");
    // altro account sullo stesso dispositivo
    const y = setup({ identita: ALTRO });
    y.titoli.m = x.titoli.m;
    y.inst.v = x.inst.v;
    y.srv.hs.stato = 500;
    await y.g.avvia();
    expect(y.g.titolo.stato).toBe("assente");
    expect(y.inst.v).toBe("uuid-1"); // installazione condivisa, non legata all'account
  });

  it("stesso account dopo il logout: il vecchio grant non si riattiva, uno nuovo sì", async () => {
    const x = setup();
    await x.g.avvia();
    await x.g.esci();
    const y = setup();
    y.titoli.m = x.titoli.m;
    await y.g.avvia(); // il server ripresenta g1
    expect(y.g.titolo.stato).toBe("revocato");
    y.srv.hs.corpo = (a) => ({
      server_time: iso(a),
      scope_revision: 1,
      presented_grant_status: "assente",
      device_revoked: false,
      offline_grant_expires_at: iso(a + ORA),
      grants: [{ id: "g2", site_id: "s1", issued_at: iso(a), expires_at: iso(a + ORA) }],
    });
    await y.g.handshake();
    expect(y.g.titolo.stato).toBe("valido");
  });

  it("handshake in volo durante logout/401: nessuna scrittura dopo", async () => {
    const x = setup();
    await x.g.avvia();
    const prima = x.titoli.m.get("t-1/a-1");
    let sblocca!: () => void;
    x.srv.hs.attesa = new Promise<void>((r) => (sblocca = r));
    x.srv.hs.corpo = (a) => ({
      server_time: iso(a),
      scope_revision: 3,
      presented_grant_status: "valido",
      device_revoked: false,
      offline_grant_expires_at: iso(a + 4 * ORA),
      grants: [{ id: "g-nuovo", site_id: "s1", issued_at: iso(a), expires_at: iso(a + 4 * ORA) }],
    });
    const volo = x.g.handshake();
    await x.g.esci();
    sblocca();
    await volo;
    expect(x.g.titolo.stato).toBe("assente");
    const dopo = JSON.parse(x.titoli.m.get("t-1/a-1")!);
    expect(dopo.revocato).toBe(true);
    expect(dopo.grants).toEqual([]);
    expect(prima).not.toBe(x.titoli.m.get("t-1/a-1"));
    expect(x.titoli.m.get("t-1/a-1")).not.toContain("g-nuovo");
  });
});
