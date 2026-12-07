/**
 * W-OFF-002 (REQ-OFF-002, CA-OFF-002-01; DEC-30): revoca alla riconnessione nell'app.
 * Gestore e coda veri, server e trasporto finti che scrivono nello stesso registro delle chiamate.
 */
import { DatabaseSync } from "node:sqlite";
import { describe, expect, it } from "vitest";

import { MSG_REVOCATO } from "../src/auth/porta-offline-pura";
import { type ArchivioInstallazione, type ArchivioTitolo, GestoreAccesso, type Identita } from "../src/auth/gestore-pura";
import type { Biometria } from "../src/auth/biometria-pura";
import type { ArchivioRefresh } from "../src/auth/sessione-pura";
import { MIGRAZIONI } from "../src/db/schema";
import { ArchivioMemoria, AzioneNegata, Coda, type Porta, type Trasporto, type Voce } from "../src/sync/coda";
import { ArchivioOperazioneMemoria } from "../src/sync/operazione-aperta";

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

type Modo = "ok" | "rete" | "revocato" | "assente" | "device_revoked" | 401 | 403;

function setup() {
  const s = { modo: "ok" as Modo, refreshOk: true, grant: "g1", log: [] as string[], suRevocaFallisce: false };
  const impl = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(new Request(input, init).url).pathname;
    if (url === "/api/v1/auth/refresh") return s.refreshOk ? json(200, { ticket: "T", refresh_token: "R" }) : json(401);
    if (url === "/api/v1/me/sync/handshake") {
      s.log.push("handshake");
      if (s.modo === "rete") throw new TypeError("rete");
      if (s.modo === 401 || s.modo === 403) return json(s.modo);
      return json(200, {
        server_time: iso(T0),
        presented_grant_status: s.modo === "revocato" || s.modo === "assente" ? s.modo : "valido",
        device_revoked: s.modo === "device_revoked",
        offline_grant_expires_at: iso(T0 + 8 * ORA),
        grants: [{ id: s.grant, site_id: "s1", issued_at: iso(T0), expires_at: iso(T0 + 8 * ORA) }],
      });
    }
    if (url === "/api/v1/auth/login") return json(200, { status: "authenticated", ticket: "T", refresh_token: "R" });
    if (url === "/api/v1/auth/logout") return new Response(null, { status: 204 });
    if (url === "/api/v1/me") return json(200, { tenant_id: IDENT.tenantId, account_id: IDENT.accountId });
    return json(404);
  }) as unknown as typeof fetch;
  const refresh = new Mem();
  const ident = new Mem();
  const archivio = new ArchivioMemoria();
  const operazioni = new ArchivioOperazioneMemoria();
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
    titolo: { archivio: new TitoliMem(), installazione: new Inst(), nuovoUuid: () => `uuid-${++n}` },
    fetchImpl: impl,
    ora: () => T0,
    monotono: () => 1000,
  });
  const porta: Porta = {
    vista: () => g.vistaPorta(),
    istanti: () => g.istantiCorrenti(),
    oraServerStimata: () => g.oraServerStimata(),
    grantId: () => g.grantCorrente(),
    handshakeRiuscito: () => g.handshakeRiuscito,
    operazioni,
  };
  const coda = (ambito: Identita = IDENT) => new Coda({ archivio, porta, ambito, nuovoId: () => `v${++id}` });
  const trasporto: Trasporto = {
    invia: async (voci) => {
      s.log.push("invia");
      return voci.map((v) => ({ id: v.id, esito: "applicato" as const }));
    },
  };
  refresh.valore = "R0";
  ident.valore = JSON.stringify(IDENT);
  return { g, s, archivio, coda, trasporto, operazioni };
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
    it(`${nome}: tutto chiuso, voci da_verificare conservate e mai inviate`, async () => {
      const x = await avviatoOk();
      const c = x.coda();
      await c.apriOperazione();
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
      await expect(c.chiudiOperazione()).rejects.toBeInstanceOf(AzioneNegata);
      expect(await c.pendenti()).toHaveLength(0);
      expect(await c.nonInviate()).toBe(3);
      // Il marcatore dell'operazione aperta resta.
      expect(await x.operazioni.leggi(IDENT)).not.toBeNull();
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
    x.s.modo = "revocato";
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
    x.s.modo = "revocato";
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

describe("dopo la revoca un titolo nuovo non rimette in invio le da_verificare", () => {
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

  it("grant nuovo dopo un nuovo accesso: titolo valido, ma le da_verificare restano tali e non partono", async () => {
    const x = await avviatoOk();
    const c = x.coda();
    await c.apriOperazione();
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
    expect((await c2.sincronizza(x.trasporto)).inviate).toBe(0);
    expect(x.s.log).not.toContain("invia");
    expect(statiVoci(await x.archivio.elenca())).toEqual(["da_verificare", "da_verificare"]);
    // L'operazione la cui apertura è da verificare non si chiude dal telefono.
    await expect(c2.chiudiOperazione()).rejects.toMatchObject({ motivo: "revocato" });
    expect(await c2.operazioneDaVerificare()).toBe(true);
    // Un evento nuovo, col titolo nuovo, è una voce nuova e ordinaria.
    await c2.accoda("prova", { nuovo: true });
    expect((await c2.sincronizza(x.trasporto)).confermate).toBe(1);
    expect((await c2.daVerificare()).length).toBe(2);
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
    expect((await c.sincronizza(x.trasporto)).inviate).toBe(0);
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
      "Accesso revocato: le operazioni non inviate restano sul telefono e saranno verificate dall'amministrativo.",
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
    expect(MIGRAZIONI).toHaveLength(4);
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
