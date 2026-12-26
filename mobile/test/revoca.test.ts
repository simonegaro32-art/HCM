/**
 * W-OFF-002 (REQ-OFF-002, CA-OFF-002-01; DEC-30): revoca alla riconnessione nell'app.
 * Gestore e coda veri, server e trasporto finti che scrivono nello stesso registro delle chiamate.
 */
import { DatabaseSync } from "node:sqlite";
import { describe, expect, it } from "vitest";

import { MSG_LAVORO_OFFLINE_NON_VALIDO, MSG_REVOCATO } from "../src/auth/porta-offline-pura";
import { type ArchivioInstallazione, type ArchivioRevocaPendente, type ArchivioTitolo, GestoreAccesso, type Identita } from "../src/auth/gestore-pura";
import type { Biometria } from "../src/auth/biometria-pura";
import type { ArchivioRefresh } from "../src/auth/sessione-pura";
import { MIGRAZIONI } from "../src/db/schema";
import { ArchivioMemoria, AzioneNegata, Coda, type Porta, type Trasporto, type Voce } from "../src/sync/coda";

const BASE = "https://api.prova";
const T0 = Date.parse("2026-12-07T10:00:00Z");
const ORA = 3_600_000;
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

class FlagMem implements ArchivioRevocaPendente {
  m = new Set<string>();
  fallisceImposta = false;
  k = (i: Identita) => `${i.tenantId}/${i.accountId}`;
  async leggi(i: Identita) {
    return this.m.has(this.k(i));
  }
  async imposta(i: Identita) {
    if (this.fallisceImposta) throw new Error("archivio sicuro non scrivibile");
    this.m.add(this.k(i));
  }
  async cancella(i: Identita) {
    this.m.delete(this.k(i));
  }
}

/** Archivi che sopravvivono a un "riavvio" (nuovo gestore, stessi dati). */
interface Persistenti {
  refresh: Mem;
  ident: Mem;
  archivio: ArchivioMemoria;
  titoli: TitoliMem;
  inst: Inst;
  flag: FlagMem;
}

type Modo = "ok" | "rete" | "revocato" | "assente" | "device_revoked" | 401 | 403;

const nuovoS = () => ({
  modo: "ok" as Modo,
  refreshOk: true,
  refreshRete: false,
  refresh5xx: false,
  grant: "g1",
  /** Se valorizzato, i grant della risposta (stessa scadenza) al posto dell'unico `grant`. */
  grants: null as { id: string; site: string }[] | null,
  presentati: [] as (string | null)[],
  log: [] as string[],
  suRevocaFallisce: false,
});

function setup(prev?: { p: Persistenti; s: ReturnType<typeof nuovoS> }) {
  const s = prev?.s ?? nuovoS();
  const impl = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const req = new Request(input, init);
    const url = new URL(req.url).pathname;
    if (url === "/api/v1/auth/refresh") {
      if (s.refreshRete) throw new TypeError("rete");
      if (s.refresh5xx) return json(503);
      return s.refreshOk ? json(200, { ticket: "T", refresh_token: "R" }) : json(401);
    }
    if (url === "/api/v1/me/sync/handshake") {
      s.log.push("handshake");
      const richiesta = JSON.parse((await req.clone().text()) || "{}") as { grant_id?: string };
      s.presentati.push(richiesta.grant_id ?? null);
      if (s.modo === "rete") throw new TypeError("rete");
      if (s.modo === 401 || s.modo === 403) return json(s.modo);
      return json(200, {
        server_time: iso(T0),
        presented_grant_status: s.modo === "revocato" || s.modo === "assente" ? s.modo : "valido",
        device_revoked: s.modo === "device_revoked",
        offline_grant_expires_at: iso(T0 + 8 * ORA),
        grants: (s.grants ?? [{ id: s.grant, site: "s1" }]).map((g) => ({
          id: g.id,
          site_id: g.site,
          issued_at: iso(T0),
          expires_at: iso(T0 + 8 * ORA),
        })),
      });
    }
    if (url === "/api/v1/auth/login") return json(200, { status: "authenticated", ticket: "T", refresh_token: "R" });
    if (url === "/api/v1/auth/logout") return new Response(null, { status: 204 });
    if (url === "/api/v1/me") return json(200, { tenant_id: IDENT.tenantId, account_id: IDENT.accountId });
    return json(404);
  }) as unknown as typeof fetch;
  const p: Persistenti = prev?.p ?? {
    refresh: new Mem(),
    ident: new Mem(),
    archivio: new ArchivioMemoria(),
    titoli: new TitoliMem(),
    inst: new Inst(),
    flag: new FlagMem(),
  };
  const { refresh, ident, archivio } = p;
  let n = 0;
  let id = 0;
  const g: GestoreAccesso = new GestoreAccesso({
    baseUrl: BASE,
    archivio: refresh,
    identita: ident,
    biometria: bio,
    contaPendenti: async (i) => (await coda(i).nonInviate()),
    suRevoca: async (i) => {
      if (s.suRevocaFallisce) throw new Error("db non pronto");
      await coda(i).marcaDaVerificare();
    },
    titolo: { archivio: p.titoli, revocaPendente: p.flag, installazione: p.inst, nuovoUuid: () => `uuid-${++n}` },
    fetchImpl: impl,
    ora: () => T0,
    monotono: () => 1000,
  });
  const porta: Porta = {
    vista: () => g.vistaPorta(),
    istanti: () => g.istantiCorrenti(),
    handshakeRiuscito: () => g.handshakeRiuscito,
  };
  const coda = (ambito: Identita = IDENT) => new Coda({ archivio, porta, ambito, nuovoId: () => `v${++id}` });
  const trasporto: Trasporto = {
    invia: async (voci) => {
      s.log.push("invia");
      return voci.map((v) => ({ id: v.id, esito: "applicato" as const }));
    },
  };
  if (prev === undefined) {
    refresh.valore = "R0";
    ident.valore = JSON.stringify(IDENT);
  }
  return { g, s, p, archivio, coda, trasporto };
}

async function avviatoOk() {
  const x = setup();
  await x.g.avvia();
  expect(x.g.handshakeRiuscito).toBe(true);
  return x;
}

/** Ogni "invia" ha un "handshake" prima, e nessun invio avviene tra una caduta di rete e il handshake successivo. */
const statiVoci = (voci: readonly Voce[]) => voci.map((v) => v.stato);

describe("handshake sempre prima di ogni invio", () => {
  it("anche alla riconnessione automatica: nessun invio finché l'handshake non riesce", async () => {
    const x = await avviatoOk();
    const c = x.coda();
    await c.accoda("prova", { n: 1 });
    expect((await c.sincronizza(x.trasporto)).confermate).toBe(1);
    expect(x.s.log).toEqual(["handshake", "invia"]);

    await c.accoda("prova", { n: 2 });
    x.g.suReteAssente();
    expect((await c.sincronizza(x.trasporto)).bloccato).toBe(true);
    expect(x.s.log).toEqual(["handshake", "invia"]); // nessun invio senza handshake

    x.s.modo = "rete";
    await x.g.suRiconnessione(); // il server non risponde: l'handshake non riesce
    expect((await c.sincronizza(x.trasporto)).bloccato).toBe(true);
    expect(x.s.log).toEqual(["handshake", "invia", "handshake"]);

    x.s.modo = "ok";
    await x.g.suRiconnessione();
    expect((await c.sincronizza(x.trasporto)).confermate).toBe(1);
    expect(x.s.log).toEqual(["handshake", "invia", "handshake", "handshake", "invia"]);
  });

  it("senza sessione verificata la riconnessione non invia nulla prima del rinnovo e dell'handshake", async () => {
    const x = setup();
    x.s.modo = "ok";
    await x.g.suRiconnessione(); // stato "avvio": nessuna azione
    expect(x.s.log).toEqual([]);
    expect((await x.coda().sincronizza(x.trasporto)).bloccato).toBe(true);
    expect(x.s.log).toEqual([]);
  });
});

describe("revoca alla riconnessione: voci da_verificare", () => {
  const revoche: [string, Modo][] = [
    ["grant presentato revocato", "revocato"],
    ["grant presentato assente", "assente"],
    ["dispositivo revocato", "device_revoked"],
    ["403 sull'handshake", 403],
    ["401 sull'handshake (rinnovo riuscito)", 401],
  ];
  for (const [nome, modo] of revoche) {
    if (modo !== "device_revoked") continue; // regola A: solo `device_revoked` marca (le altre: vedi sotto)
    it(`${nome}: tutto chiuso, voci da_verificare conservate e mai inviate`, async () => {
      const x = await avviatoOk();
      const c = x.coda();
      await c.accoda("visit.arrival_confirmed", { target_id: "vis-1" }, { id: "vis-1", aperta: false });
      await c.accoda("prova", { n: 1 });
      await c.accoda("prova", { n: 2 });
      const prima = (await x.archivio.elenca()).map((v) => ({ id: v.id, dati: v.dati }));
      expect(prima).toHaveLength(3);

      // Offline il server revoca; alla riconnessione l'handshake è la prima chiamata e applica la revoca.
      x.g.suReteAssente();
      x.s.modo = modo;
      x.s.log.length = 0;
      await x.g.suRiconnessione();
      expect(x.s.log[0]).toBe("handshake");

      const dopo = await x.archivio.elenca();
      expect(dopo.map((v) => ({ id: v.id, dati: v.dati }))).toEqual(prima); // nulla cancellato né alterato
      expect(statiVoci(dopo)).toEqual(["da_verificare", "da_verificare", "da_verificare"]);
      expect(dopo.every((v) => v.motivo !== null)).toBe(true);

      // Né il trasporto ordinario né nuove azioni.
      const esito = await c.sincronizza(x.trasporto);
      expect(esito.inviate).toBe(0);
      expect(x.s.log).not.toContain("invia");
      await expect(c.accoda("prova", {})).rejects.toBeInstanceOf(AzioneNegata);
      await expect(c.accoda("visit.completed", { target_id: "vis-1" }, { id: "vis-1", aperta: true })).rejects.toBeInstanceOf(AzioneNegata);
      expect(await c.pendenti()).toHaveLength(0);
      expect(await c.nonInviate()).toBe(3);
    });
  }

  it("la porta non mostra il contenuto con la revoca (V5) e il logout resta impedito", async () => {
    const x = await avviatoOk();
    await x.coda().accoda("prova", {});
    x.s.modo = "device_revoked";
    await x.g.handshake();
    expect(x.g.titolo.stato).toBe("revocato");
    const r = await x.g.esci();
    expect(r.ok).toBe(false);
    expect(x.g.corrente.fase).toBe("attiva");
    expect(await x.archivio.elenca()).toHaveLength(1);
  });

  it("il logout è impedito anche con sole voci da_verificare (scelta restrittiva)", async () => {
    const x = await avviatoOk();
    await x.coda().accoda("prova", {});
    x.s.modo = "device_revoked";
    await x.g.handshake();
    expect(await x.coda().pendenti()).toHaveLength(0);
    expect((await x.g.esci()).ok).toBe(false);
  });

  it("voci di altri account e voci senza proprietario non si toccano né si inviano", async () => {
    const x = await avviatoOk();
    const altro = x.coda(ALTRO);
    await x.archivio.inserisci({
      id: "orfana", tenantId: null, accountId: null, tipo: "prova", dati: "{}", creata: 1, tentativi: 0,
      prossimoTentativo: 1, stato: "in_attesa", motivo: null,
    });
    // la porta è dell'account corrente: l'altro account inserisce direttamente
    await x.archivio.inserisci({
      id: "altrui", tenantId: ALTRO.tenantId, accountId: ALTRO.accountId, tipo: "prova", dati: "{}", creata: 2,
      tentativi: 0, prossimoTentativo: 2, stato: "in_attesa", motivo: null,
    });
    await x.coda().accoda("prova", {});
    x.s.modo = "device_revoked";
    await x.g.handshake();
    const per = new Map((await x.archivio.elenca()).map((v) => [v.id, v]));
    expect(per.get("orfana")?.stato).toBe("in_attesa");
    expect(per.get("altrui")?.stato).toBe("in_attesa");
    expect(per.get("altrui")?.motivo).toBeNull();
    expect((await altro.daVerificare()).length).toBe(0);
    expect((await x.coda().daVerificare()).length).toBe(1);
  });

  it("le voci in conflitto non cambiano stato", async () => {
    const x = await avviatoOk();
    await x.archivio.inserisci({
      id: "c1", tenantId: IDENT.tenantId, accountId: IDENT.accountId, tipo: "prova", dati: "{}", creata: 1,
      tentativi: 1, prossimoTentativo: 1, stato: "conflitto", motivo: "rifiutato: x",
    });
    await x.coda().accoda("prova", {});
    expect(await x.coda().marcaDaVerificare()).toBe(1);
    expect((await x.coda().conflitti()).map((v) => v.id)).toEqual(["c1"]);
    expect(await x.coda().marcaDaVerificare()).toBe(0); // idempotente
  });
});

describe("dopo la revoca le da_verificare partono solo con un titolo nuovo, segnate per l'ufficio (DEC-44, DEC-150)", () => {
  it("grant già scartato: il titolo resta revocato", async () => {
    const x = await avviatoOk();
    await x.coda().accoda("prova", {});
    x.s.modo = "revocato";
    await x.g.handshake();
    x.s.modo = "ok"; // il server ripresenta lo stesso id g1
    await x.g.handshake();
    expect(x.g.titolo.stato).not.toBe("valido");
    expect((await x.coda().sincronizza(x.trasporto)).inviate).toBe(0);
    expect(x.s.log).not.toContain("invia");
  });

  it("grant nuovo dopo un nuovo accesso: titolo valido, partono segnate, mai come registrazioni ordinarie", async () => {
    const x = await avviatoOk();
    const c = x.coda();
    await c.accoda("visit.arrival_confirmed", { target_id: "vis-1" }, { id: "vis-1", aperta: false });
    await c.accoda("prova", {});
    x.s.modo = "device_revoked";
    await x.g.handshake();
    // 401 sul rinnovo = sessione terminata, poi nuovo accesso (logout bloccato: si passa dalla sessione scaduta)
    x.s.refreshOk = false;
    x.s.modo = 401;
    await x.g.handshake();
    expect(x.g.corrente.fase).toBe("accesso");
    x.s.refreshOk = true;
    x.s.modo = "ok";
    x.s.grant = "g-nuovo";
    await x.g.accedi("AZ", "u", "p");
    await x.g.attendiHandshakeInCorso();
    expect(x.g.corrente.fase).toBe("attiva");
    expect(x.g.titolo.stato).toBe("valido");
    expect(x.g.handshakeRiuscito).toBe(true);

    const c2 = x.coda();
    x.s.log.length = 0;
    // La visita il cui arrivo è da verificare non si continua dal telefono, nemmeno col titolo nuovo; le altre sì.
    await expect(c2.accoda("visit.completed", { target_id: "vis-1" }, { id: "vis-1", aperta: true })).rejects.toMatchObject({ motivo: "revocato" });
    expect((await x.archivio.elenca()).length).toBe(2);
    // Un evento nuovo, col titolo nuovo, è una voce nuova e ordinaria.
    await c2.accoda("prova", { nuovo: true });
    const segnate: boolean[] = [];
    const r = await c2.sincronizza({ invia: async (voci) => (segnate.push(...voci.map((v) => v.daVerificare)), voci.map((v) => (v.daVerificare ? { id: v.id, esito: "conflitto", motivo: "telefono_revocato" } : { id: v.id, esito: "applicato" }))) });
    expect(segnate).toEqual([true, true, false]);
    expect(r).toMatchObject({ confermate: 1, conflitti: 2 });
    expect(statiVoci(await x.archivio.elenca())).toEqual(["conflitto", "conflitto"]);
  });
});

describe("regola A: senza device_revoked nessuna marcatura, le voci restano in_attesa", () => {
  async function conVoci() {
    const x = await avviatoOk();
    await x.coda().accoda("prova", { n: 1 });
    await x.coda().accoda("prova", { n: 2 });
    x.g.suReteAssente();
    x.s.log.length = 0;
    return x;
  }
  const tutteInAttesa = async (x: Awaited<ReturnType<typeof conVoci>>) =>
    expect(statiVoci(await x.archivio.elenca())).toEqual(["in_attesa", "in_attesa"]);

  it("401 sull'handshake con refresh fallito per rete: nessuna marcatura", async () => {
    const x = await conVoci();
    x.s.modo = 401;
    x.s.refreshRete = true;
    await x.g.suRiconnessione();
    await tutteInAttesa(x);
    expect(await x.coda().daVerificare()).toHaveLength(0);
    expect(x.g.handshakeRiuscito).toBe(false);
  });

  it("401 sull'handshake con refresh fallito per 5xx: nessuna marcatura", async () => {
    const x = await conVoci();
    x.s.modo = 401;
    x.s.refresh5xx = true;
    await x.g.suRiconnessione();
    await tutteInAttesa(x);
    expect(await x.coda().daVerificare()).toHaveLength(0);
  });

  it("refresh 401: Accesso, nessuna marcatura; dopo un nuovo accesso valido le voci partono", async () => {
    const x = await conVoci();
    x.s.modo = 401;
    x.s.refreshOk = false;
    await x.g.suRiconnessione();
    expect(x.g.corrente.fase).toBe("accesso");
    await tutteInAttesa(x);
    expect(x.g.titolo.stato).not.toBe("valido");

    x.s.modo = "ok";
    x.s.refreshOk = true;
    x.s.grant = "g-nuovo";
    await x.g.accedi("AZ", "u", "p");
    await x.g.attendiHandshakeInCorso();
    expect(x.g.corrente.fase).toBe("attiva");
    expect(x.g.handshakeRiuscito).toBe(true);
    const r = await x.coda().sincronizza(x.trasporto);
    expect(r.confermate).toBe(2);
    expect(x.s.log.filter((l) => l === "invia")).toHaveLength(1);
  });

  it("403 sull'handshake: nessuna marcatura, titolo non disponibile", async () => {
    const x = await conVoci();
    x.s.modo = 403;
    await x.g.suRiconnessione();
    await tutteInAttesa(x);
    expect(x.g.titolo.stato).toBe("non_disponibile");
    expect(x.g.dispositivoRevocato).toBe(false);
  });

  for (const modo of ["revocato", "assente"] as const) {
    it(`titolo presentato ${modo}: nessuna marcatura, titolo locale revocato, invio chiuso`, async () => {
      const x = await conVoci();
      x.s.modo = modo;
      await x.g.suRiconnessione();
      await tutteInAttesa(x);
      expect(x.g.titolo.stato).toBe("revocato");
      expect(x.g.dispositivoRevocato).toBe(false);
      expect((await x.coda().sincronizza(x.trasporto)).inviate).toBe(0);
      expect(x.s.log).not.toContain("invia");
      // Un handshake senza titolo presentato porta titoli nuovi e l'invio riparte.
      x.s.modo = "ok";
      x.s.grant = "g-2";
      await x.g.suRiconnessione();
      expect(x.s.presentati.at(-1)).toBeNull();
      expect((await x.coda().sincronizza(x.trasporto)).confermate).toBe(2);
    });
  }

  it("device_revoked marca e lo segnala; un successivo handshake senza revoca lo azzera", async () => {
    const x = await conVoci();
    x.s.modo = "device_revoked";
    await x.g.suRiconnessione();
    expect(statiVoci(await x.archivio.elenca())).toEqual(["da_verificare", "da_verificare"]);
    expect(x.g.dispositivoRevocato).toBe(true);
    x.s.modo = "ok";
    x.s.grant = "g-2";
    await x.g.suRiconnessione();
    expect(x.g.dispositivoRevocato).toBe(false);
  });

  it("i testi della Home sono distinti: il neutro non parla di revoca dell'accesso", () => {
    expect(MSG_LAVORO_OFFLINE_NON_VALIDO).toBe("Lavoro offline non valido: collegati a internet e accedi di nuovo.");
    expect(MSG_LAVORO_OFFLINE_NON_VALIDO).not.toContain("revocato");
  });
});

describe("R2: risposta persa, ripresentazione del titolo superseded", () => {
  it("il server dice revocato: nessuna marcatura; l'handshake successivo senza titolo presentato riparte", async () => {
    const x = await avviatoOk();
    await x.coda().accoda("prova", {});
    // La risposta del server (g-2, che sostituisce g1) va persa: il telefono conserva g1, già superseded.
    x.s.modo = "rete";
    await x.g.handshake();
    expect(x.s.presentati.at(-1)).toBe("g1");
    x.s.modo = "revocato"; // il server vede g1 superseded
    await x.g.handshake();
    expect(x.s.presentati.at(-1)).toBe("g1");
    expect(statiVoci(await x.archivio.elenca())).toEqual(["in_attesa"]);
    expect(x.g.titolo.stato).toBe("revocato");
    expect((await x.coda().sincronizza(x.trasporto)).bloccato).toBe(true);

    x.s.modo = "ok";
    x.s.grant = "g-3";
    await x.g.handshake();
    expect(x.s.presentati.at(-1)).toBeNull();
    expect(x.g.titolo.stato).toBe("valido");
    expect(x.g.handshakeRiuscito).toBe(true);
    expect((await x.coda().sincronizza(x.trasporto)).confermate).toBe(1);
  });
});

describe("R3: sede tolta, grant da presentare deterministico", () => {
  it("due sedi con la stessa scadenza: si presenta sempre lo stesso grant, a turno dopo ogni revoca, senza marcare", async () => {
    const x = await avviatoOk();
    await x.coda().accoda("prova", {});
    // L'ordine nella risposta non conta: a parità di scadenza vince l'id più piccolo.
    x.s.grants = [{ id: "g-sede-b", site: "s2" }, { id: "g-sede-a", site: "s1" }];
    await x.g.handshake();
    expect(x.g.grantCorrente()).toBe("g-sede-a");
    x.s.grants = [{ id: "g-sede-a", site: "s1" }, { id: "g-sede-b", site: "s2" }];
    expect(x.g.grantCorrente()).toBe("g-sede-a");

    // La sede s1 viene tolta: il server rifiuta il grant presentato (g-sede-a).
    x.s.modo = "revocato";
    await x.g.handshake();
    expect(x.s.presentati.at(-1)).toBe("g-sede-a");
    expect(statiVoci(await x.archivio.elenca())).toEqual(["in_attesa"]);
    expect(x.g.titolo.stato).toBe("revocato");

    // Nuovi titoli (solo s2): si presenta quello, e il server può revocarlo a sua volta senza marcare.
    x.s.modo = "ok";
    x.s.grants = [{ id: "g-sede-c", site: "s2" }];
    await x.g.handshake();
    expect(x.g.grantCorrente()).toBe("g-sede-c");
    x.s.modo = "revocato";
    await x.g.handshake();
    expect(x.s.presentati.at(-1)).toBe("g-sede-c");
    expect(statiVoci(await x.archivio.elenca())).toEqual(["in_attesa"]);
  });
});

describe("R4: scritture condizionali della coda", () => {
  const attesaTrasporto = () => {
    let sblocca!: () => void;
    const via = new Promise<void>((r) => (sblocca = r));
    return { via, sblocca };
  };

  it("istanza diversa: marcatura durante il giro, poi errore di rete, conflitto o ACK: la voce resta da_verificare", async () => {
    for (const esito of ["rete", "conflitto", "applicato", "assente"] as const) {
      const x = await avviatoOk();
      const c = x.coda();
      await c.accoda("prova", {});
      const { via, sblocca } = attesaTrasporto();
      const trasporto: Trasporto = {
        invia: async (voci) => {
          await via;
          if (esito === "rete") throw new Error("rete");
          if (esito === "assente") return [];
          return voci.map((v) => ({ id: v.id, esito, motivo: "m" }) as never);
        },
      };
      const giro = c.sincronizza(trasporto);
      await Promise.resolve();
      await x.coda().marcaDaVerificare(); // altra istanza: non attende il giro
      sblocca();
      await giro;
      const voci = await x.archivio.elenca();
      expect(voci.map((v) => v.stato)).toEqual(["da_verificare"]);
      expect(voci[0]!.motivo).toContain("accesso revocato");
    }
  });

  it("stessa istanza: la marcatura attende il giro in volo e il risultato finale è da_verificare", async () => {
    const x = await avviatoOk();
    const c = x.coda();
    await c.accoda("prova", {});
    const { via, sblocca } = attesaTrasporto();
    const giro = c.sincronizza({
      invia: async () => {
        await via;
        throw new Error("rete");
      },
    });
    await Promise.resolve();
    let marcate = -1;
    const marcatura = c.marcaDaVerificare().then((n) => (marcate = n));
    await new Promise((r) => setTimeout(r, 5));
    expect(marcate).toBe(-1); // ancora in attesa del giro
    sblocca();
    await giro;
    await marcatura;
    expect(marcate).toBe(1);
    expect(statiVoci(await x.archivio.elenca())).toEqual(["da_verificare"]);
  });

  it("senza concorrenza i percorsi ordinari restano invariati", async () => {
    const x = await avviatoOk();
    const c = x.coda();
    await c.accoda("prova", { n: 1 });
    await c.accoda("prova", { n: 2 });
    const r = await c.sincronizza({
      invia: async (voci) => [
        { id: voci[0]!.id, esito: "applicato" },
        { id: voci[1]!.id, esito: "conflitto", motivo: "x" },
      ],
    });
    expect(r).toMatchObject({ confermate: 1, conflitti: 1 });
    expect(statiVoci(await x.archivio.elenca())).toEqual(["conflitto"]);
  });
});

/** Che cosa parte: per ogni voce, se è segnata per l'ufficio. */
async function inviateSegnate(c: Coda): Promise<boolean[]> {
  const segnate: boolean[] = [];
  await c.sincronizza({ invia: async (voci) => (segnate.push(...voci.map((v) => v.daVerificare)), []) });
  return segnate;
}

describe("R5: marcatura in sospeso persistente", () => {
  it("suRevoca fallito, riavvio: il flag su disco blocca l'invio finché la marcatura non riesce", async () => {
    const x = await avviatoOk();
    await x.coda().accoda("prova", {});
    x.s.suRevocaFallisce = true;
    x.s.modo = "device_revoked";
    await x.g.handshake();
    expect(x.p.flag.m.size).toBe(1); // scritto prima del titolo revocato
    expect(JSON.parse([...x.p.titoli.m.values()][0]!).revocato).toBe(true);
    expect(statiVoci(await x.archivio.elenca())).toEqual(["in_attesa"]);

    // Riavvio: nuovo gestore, stessi archivi. Il server ora dà titoli nuovi e non segnala revoca.
    const y = setup({ p: x.p, s: x.s });
    y.s.modo = "ok";
    y.s.grant = "g-dopo";
    await y.g.avvia();
    expect(y.g.titolo.stato).toBe("valido");
    expect(y.g.handshakeRiuscito).toBe(false); // marcatura ancora fallita: invio chiuso
    expect((await y.coda().sincronizza(y.trasporto)).bloccato).toBe(true);
    expect(y.s.log).not.toContain("invia");

    // La marcatura riesce al tentativo successivo: voci da_verificare, flag cancellato; partono solo segnate.
    y.s.suRevocaFallisce = false;
    y.s.grant = "g-dopo-2";
    await y.g.handshake();
    expect(statiVoci(await y.archivio.elenca())).toEqual(["da_verificare"]);
    expect(y.p.flag.m.size).toBe(0);
    expect(y.g.handshakeRiuscito).toBe(true);
    expect(await inviateSegnate(y.coda())).toEqual([true]);
  });

  it("flag non scrivibile: il titolo revocato non si salva, l'invio resta chiuso e si ritenta", async () => {
    const x = await avviatoOk();
    await x.coda().accoda("prova", {});
    x.p.flag.fallisceImposta = true;
    x.s.modo = "device_revoked";
    await x.g.handshake();
    expect(x.g.handshakeRiuscito).toBe(false);
    expect(JSON.parse([...x.p.titoli.m.values()][0]!).revocato).toBe(false);
    expect((await x.coda().sincronizza(x.trasporto)).bloccato).toBe(true);
    x.p.flag.fallisceImposta = false;
    await x.g.handshake();
    expect(statiVoci(await x.archivio.elenca())).toEqual(["da_verificare"]);
  });
});

describe("marcatura in sospeso", () => {
  it("se la marcatura fallisce l'invio non si riabilita finché non riesce", async () => {
    const x = await avviatoOk();
    const c = x.coda();
    await c.accoda("prova", {});
    x.s.suRevocaFallisce = true;
    x.s.modo = "device_revoked";
    await x.g.handshake();
    expect(x.g.handshakeRiuscito).toBe(false);
    expect((await c.sincronizza(x.trasporto)).bloccato).toBe(true);

    // Il server ripresenta un grant nuovo: senza la marcatura, l'invio ripartirebbe con la voce in attesa.
    x.s.modo = "ok";
    x.s.grant = "g-2";
    await x.g.handshake();
    expect(x.g.handshakeRiuscito).toBe(false);
    expect((await c.sincronizza(x.trasporto)).bloccato).toBe(true);
    expect(x.s.log).not.toContain("invia");

    x.s.suRevocaFallisce = false;
    x.s.grant = "g-3";
    await x.g.handshake();
    expect(statiVoci(await x.archivio.elenca())).toEqual(["da_verificare"]);
    expect(x.g.handshakeRiuscito).toBe(true);
    expect(await inviateSegnate(c)).toEqual([true]);
  });

  it("la rete assente non è una revoca: nessuna voce cambia stato", async () => {
    const x = await avviatoOk();
    await x.coda().accoda("prova", {});
    x.s.modo = "rete";
    await x.g.handshake();
    expect(statiVoci(await x.archivio.elenca())).toEqual(["in_attesa"]);
  });
});

describe("testo in Home e migrazione locale 4", () => {
  it("il testo della revoca è quello concordato", () => {
    expect(MSG_REVOCATO).toBe(
      "Accesso revocato: le registrazioni non inviate restano sul telefono e saranno verificate dall'amministrativo.",
    );
  });

  it("la migrazione 4 conserva le voci esistenti e ammette da_verificare", () => {
    const db = new DatabaseSync(":memory:");
    for (const sql of MIGRAZIONI.slice(0, 3)) db.exec(sql);
    db.exec(
      `INSERT INTO coda_sync (id, tipo, dati, creata, tentativi, prossimo_tentativo, stato, motivo, tenant_id, account_id) VALUES
        ('a','prova','{}',1,0,1,'in_attesa',NULL,'t-1','a-1'),
        ('b','prova','{}',2,2,2,'conflitto','x','t-1','a-1'),
        ('c','prova','{}',3,0,3,'in_attesa',NULL,NULL,NULL)`,
    );
    expect(MIGRAZIONI).toHaveLength(6);
    db.exec(MIGRAZIONI[3]!);
    const righe = db.prepare("SELECT id, stato, motivo, tenant_id, account_id, tentativi FROM coda_sync ORDER BY creata").all();
    expect(righe).toEqual([
      { id: "a", stato: "in_attesa", motivo: null, tenant_id: "t-1", account_id: "a-1", tentativi: 0 },
      { id: "b", stato: "conflitto", motivo: "x", tenant_id: "t-1", account_id: "a-1", tentativi: 2 },
      { id: "c", stato: "in_attesa", motivo: null, tenant_id: null, account_id: null, tentativi: 0 },
    ]);
    db.exec("UPDATE coda_sync SET stato = 'da_verificare' WHERE id = 'a'");
    expect(() => db.exec("UPDATE coda_sync SET stato = 'altro' WHERE id = 'a'")).toThrow();
    const indici = db.prepare("SELECT name FROM sqlite_master WHERE type = 'index' AND tbl_name = 'coda_sync'").all().map((r) => r["name"]);
    expect(indici).toEqual(expect.arrayContaining(["coda_sync_ordine", "coda_sync_account"]));
    db.close();
  });
});
