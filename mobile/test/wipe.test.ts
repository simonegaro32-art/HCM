/**
 * W-SEC-007 parte app (REQ-SEC-007, CA-SEC-007-01; DEC-43, DEC-44, DEC-45): esecutore del wipe, ripresa, conferma con
 * ritentativi, ack perso (W4), 403 dispositivo_in_cancellazione, frame WebSocket e blocco schermo.
 * Gestore, coda e archivi veri in memoria; server finto.
 */
import { describe, expect, it } from "vitest";

import { GestoreAccesso, type ArchivioInstallazione, type ArchivioRevocaPendente, type ArchivioTitolo, type Identita, type StatoSessione } from "../src/auth/gestore-pura";
import type { Biometria } from "../src/auth/biometria-pura";
import type { ArchivioRefresh } from "../src/auth/sessione-pura";
import {
  MOTIVO_WIPE,
  MSG_WIPE_ERRORE_RETE,
  MSG_WIPE_ERRORE_RIFIUTO,
  classificaFrame,
  contaNelWipe,
  contaVociTenute,
  esitoDaConteggio,
  leggiFlag,
  marcaPendentiWipe,
  testoPendentiWipe,
  valutaBloccoSchermo,
  type ArchivioFlagWipe,
  type FlagWipe,
} from "../src/auth/wipe-pura";
import { ArchivioMarchioMemoria, type ArchivioMarchio } from "../src/marchio/marchio-pura";
import { ArchivioMemoria, type Voce } from "../src/sync/coda";
import { ArchivioCopieMemoria, cancellaCopie, senzaCopie } from "../src/lavoro/copia-pura";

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
  fallisceCancella = false;
  async leggi() {
    return this.valore;
  }
  async salva(v: string) {
    this.valore = v;
  }
  async cancella() {
    if (this.fallisceCancella) throw new Error("arresto");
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
class RevMem implements ArchivioRevocaPendente {
  m = new Set<string>();
  k = (i: Identita) => `${i.tenantId}/${i.accountId}`;
  async leggi(i: Identita) {
    return this.m.has(this.k(i));
  }
  async imposta(i: Identita) {
    this.m.add(this.k(i));
  }
  async cancella(i: Identita) {
    this.m.delete(this.k(i));
  }
}
class FlagMem implements ArchivioFlagWipe {
  v: FlagWipe | null = null;
  fallisceSalva = false;
  fallisceLeggi = false;
  async leggi() {
    if (this.fallisceLeggi) throw new Error("illeggibile");
    return this.v;
  }
  async salva(f: FlagWipe) {
    if (this.fallisceSalva) throw new Error("disco pieno");
    this.v = f;
  }
  async cancella() {
    this.v = null;
  }
}

interface Persistenti {
  refresh: Mem;
  ident: Mem;
  voci: ArchivioMemoria;
  copie: ArchivioCopieMemoria;
  titoli: TitoliMem;
  inst: Inst;
  rev: RevMem;
  flag: FlagMem;
}
type RispostaAck = 200 | 401 | 409 | 503 | "rete";

const nuovoS = () => ({
  wipe: "richiesto" as "richiesto" | null,
  deviceRevoked: true,
  /** Eseguito alla prima lettura del conteggio: simula una voce inserita in volo. */
  inVolo: null as (() => Promise<void>) | null,
  refresh: "ok" as "ok" | 401,
  /** Risposte successive dell'ack; esaurite, l'ultima si ripete. */
  ack: [200] as RispostaAck[],
  log: [] as string[],
  acks: [] as Record<string, unknown>[],
  bloccoLivello: 1 as number | "errore",
  marcaFallisce: false,
  biometriaDisattivata: 0,
  attese: [] as number[],
});

function setup(prev?: { p: Persistenti; s: ReturnType<typeof nuovoS> }, opzioni: { conBlocco?: boolean; marchio?: ArchivioMarchio } = {}) {
  const s = prev?.s ?? nuovoS();
  let nAck = 0;
  const impl = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const req = new Request(input, init);
    const url = new URL(req.url).pathname;
    s.log.push(url);
    if (url === "/api/v1/auth/refresh") return s.refresh === "ok" ? json(200, { ticket: "T", refresh_token: "R" }) : json(401);
    if (url === "/api/v1/me/sync/handshake") {
      return json(200, {
        server_time: iso(T0),
        presented_grant_status: "assente",
        device_revoked: s.deviceRevoked,
        offline_grant_expires_at: null,
        wipe: s.wipe,
        grants: s.wipe === "richiesto" ? [] : [{ id: "g1", site_id: "s1", issued_at: iso(T0), expires_at: iso(T0 + 8 * ORA) }],
      });
    }
    if (url === "/api/v1/me/sync/wipe-ack") {
      s.acks.push(JSON.parse(await req.text()) as Record<string, unknown>);
      const r = s.ack[Math.min(nAck++, s.ack.length - 1)];
      if (r === 401) s.refresh = 401; // sessione scaduta nel frattempo: anche il rinnovo prende 401
      if (r === "rete") throw new TypeError("rete");
      if (r === 200) return json(200, { status: "confermato", acknowledged_at: iso(T0), result: "completo", pending_count: 0 });
      return json(r ?? 503);
    }
    if (url === "/api/v1/auth/login") return json(200, { status: "authenticated", ticket: "T", refresh_token: "R" });
    if (url === "/api/v1/me") return json(200, { tenant_id: IDENT.tenantId, account_id: IDENT.accountId });
    if (url === "/api/v1/me/altro") return json(403, { type: "x", title: "x", status: 403, code: "dispositivo_in_cancellazione", correlation_id: "c" });
    if (url === "/api/v1/me/altro2") return json(403, { type: "x", title: "x", status: 403, code: "permesso_negato", correlation_id: "c" });
    return json(404);
  }) as unknown as typeof fetch;
  const p: Persistenti = prev?.p ?? {
    refresh: new Mem(),
    ident: new Mem(),
    voci: new ArchivioMemoria(),
    copie: new ArchivioCopieMemoria(),
    titoli: new TitoliMem(),
    inst: new Inst(),
    rev: new RevMem(),
    flag: new FlagMem(),
  };
  const bio: Biometria = {
    disponibile: () => false,
    abilitata: async () => false,
    attiva: async () => undefined,
    disattiva: async () => {
      s.biometriaDisattivata += 1;
    },
    sblocca: async () => true,
  };
  let n = 0;
  const contaMarca = { n: 0 };
  const g: GestoreAccesso = new GestoreAccesso({
    baseUrl: BASE,
    archivio: p.refresh,
    identita: p.ident,
    biometria: bio,
    contaPendenti: async () => 0,
    titolo: { archivio: p.titoli, revocaPendente: p.rev, installazione: p.inst, nuovoUuid: () => `00000000-0000-4000-8000-00000000000${++n}` },
    wipe: {
      flag: p.flag,
      marcaPendenti: async () => {
        contaMarca.n += 1;
        if (s.marcaFallisce) throw new Error("db non pronto");
        await marcaPendentiWipe(p.voci);
      },
      contaTenute: async () => {
        const n = await contaVociTenute(p.voci);
        const f = s.inVolo;
        s.inVolo = null;
        if (f !== null) await f();
        return n;
      },
      cancellaDati: async (i) => {
        await cancellaCopie(p.copie, opzioni.marchio ?? { cancellaTutto: async () => undefined }, { cancellaRicevuti: async () => undefined }); // la stessa funzione di stato.tsx
        if (i !== null) {
          await p.titoli.cancella(i);
          await p.rev.cancella(i);
        }
      },
      attendi: async (ms) => {
        s.attese.push(ms);
      },
    },
    ...(opzioni.conBlocco === true
      ? {
          bloccoSchermo: async () => {
            if (s.bloccoLivello === "errore") throw new Error("non disponibile");
            return s.bloccoLivello;
          },
        }
      : {}),
    fetchImpl: impl,
    ora: () => T0,
    monotono: () => 1000,
  });
  if (prev === undefined) {
    p.refresh.valore = "R0";
    p.ident.valore = JSON.stringify(IDENT);
  }
  return { g, s, p, contaMarca };
}

let idVoce = 0;
const voce = (id: string, stato: Voce["stato"], i: Identita | null = IDENT): Voce => ({
  id,
  tenantId: i?.tenantId ?? null,
  accountId: i?.accountId ?? null,
  tipo: "prova",
  dati: JSON.stringify({ n: ++idVoce, nota: "contenuto cifrato nel DB" }),
  creata: T0 + idVoce,
  tentativi: 0,
  prossimoTentativo: 0,
  stato,
  motivo: stato === "conflitto" ? "versione diversa" : null,
});

const fase = (g: GestoreAccesso): StatoSessione["fase"] => g.corrente.fase;
const vista = (g: GestoreAccesso) => (g.corrente.fase === "wipe" ? g.corrente.vista : null);

describe("wipe: esecuzione (DEC-44)", () => {
  it("completo: nessuna voce, tutto cancellato tranne app_instance_id; credenziali dopo l'ack; schermata finale", async () => {
    const x = setup();
    await x.p.inst.salva("00000000-0000-4000-8000-0000000000aa");
    await x.p.titoli.salva(IDENT, "{\"titolo\":1}");
    await x.p.rev.imposta(IDENT);
    await x.p.copie.salva(IDENT, { tipo: "visita", chiave: "v1", dati: "{}", letta: T0 });
    await x.g.avvia();

    expect(vista(x.g)).toEqual({ passo: "concluso", pendenti: 0, confermato: true, errore: null });
    expect(x.s.acks).toEqual([{ app_instance_id: "00000000-0000-4000-8000-0000000000aa", result: "completo", pending_count: 0 }]);
    expect(x.p.inst.v).toBe("00000000-0000-4000-8000-0000000000aa"); // conservato
    expect(x.p.titoli.m.size).toBe(0);
    expect(x.p.rev.m.size).toBe(0);
    expect(x.p.copie.righe.size).toBe(0);
    expect(x.s.biometriaDisattivata).toBeGreaterThan(0);
    expect(x.p.refresh.valore).toBeNull(); // credenziali cancellate dopo l'ack
    expect(x.p.ident.valore).toBeNull();
    expect(x.p.flag.v).toBeNull();

    x.g.chiudiWipe();
    expect(x.g.corrente).toMatchObject({ fase: "accesso", passo: "credenziali" });
  });

  it("il wipe cancella anche la copia locale di logo e nome dell'azienda (W-CFG-005)", async () => {
    const marchio = new ArchivioMarchioMemoria();
    await marchio.salva(IDENT.tenantId, { nome: "Casa Serena", hash: "abc", logoBase64: "iVBORw0K" });
    await marchio.salva("t-2", { nome: "Altra", hash: null, logoBase64: null });
    const x = setup(undefined, { marchio });
    await x.g.avvia();
    expect(vista(x.g)).toMatchObject({ passo: "concluso", confermato: true });
    expect(marchio.righe.size).toBe(0);
  });

  it("parziale: le voci non inviate restano cifrate, da_verificare, con dati intatti; ack con il numero", async () => {
    const x = setup();
    await x.p.voci.inserisci(voce("v1", "in_attesa"));
    await x.p.voci.inserisci(voce("v2", "in_attesa", ALTRO)); // altro account sullo stesso telefono
    await x.p.voci.inserisci(voce("v3", "da_verificare"));
    await x.p.voci.inserisci(voce("v4", "conflitto"));
    await x.p.voci.inserisci(voce("v5", "in_attesa", null)); // senza proprietario (prima della migrazione 2)
    const prima = new Map((await x.p.voci.elenca()).map((v) => [v.id, v]));
    await x.g.avvia();

    expect(x.s.acks).toEqual([{ app_instance_id: expect.any(String), result: "parziale_pendenti", pending_count: 5 }]);
    const dopo = await x.p.voci.elenca();
    expect(dopo.map((v) => [v.id, v.stato])).toEqual([
      ["v1", "da_verificare"],
      ["v2", "da_verificare"],
      ["v3", "da_verificare"],
      ["v4", "conflitto"],
      ["v5", "da_verificare"],
    ]);
    for (const v of dopo) expect(v.dati).toBe(prima.get(v.id)?.dati);
    expect(dopo.find((v) => v.id === "v1")?.motivo).toBe(MOTIVO_WIPE);
    expect(vista(x.g)).toMatchObject({ passo: "concluso", pendenti: 5, confermato: true });
  });

  it("nessun titolo nuovo e nessuna revoca ordinaria: il wipe prende il posto dell'handshake normale", async () => {
    const x = setup();
    await x.g.avvia();
    expect(x.g.handshakeRiuscito).toBe(false);
    expect(x.p.titoli.m.size).toBe(0);
  });

  it("una pulizia locale che fallisce non manda nessun ack e lascia riprovare (mai 'completo' a metà)", async () => {
    const x = setup();
    x.s.marcaFallisce = true;
    await x.g.avvia();
    expect(vista(x.g)?.passo).toBe("riprova");
    expect(x.s.acks).toEqual([]);
    expect(x.p.flag.v).toEqual({ fase: "in_corso" });
    expect(x.p.refresh.valore).not.toBeNull();
    x.s.marcaFallisce = false;
    await x.g.riprovaWipe();
    expect(vista(x.g)).toMatchObject({ passo: "concluso", confermato: true });
    expect(x.s.acks).toHaveLength(1);
  });
});

describe("wipe: ripresa dopo la chiusura dell'app", () => {
  it("flag in_corso: all'avvio il wipe riparte PRIMA di rinnovo e handshake, senza biometria né altro", async () => {
    const x = setup();
    x.s.marcaFallisce = true;
    await x.p.voci.inserisci(voce("v1", "in_attesa"));
    await x.g.avvia(); // "app chiusa a metà"
    x.s.log.length = 0;
    x.s.marcaFallisce = false;
    x.s.wipe = null; // il server non lo ripropone: conta solo il flag locale
    const y = setup({ p: x.p, s: x.s });
    await y.g.avvia();
    expect(x.s.log[0]).not.toBe("/api/v1/me/sync/handshake");
    expect(x.s.log).not.toContain("/api/v1/me/sync/handshake");
    expect(x.s.acks).toEqual([{ app_instance_id: expect.any(String), result: "parziale_pendenti", pending_count: 1 }]);
    expect((await x.p.voci.elenca())[0]?.stato).toBe("da_verificare");
    expect(vista(y.g)).toMatchObject({ passo: "concluso", confermato: true });
  });

  it("flag da_confermare: si rifà solo l'ack, la pulizia non si ripete", async () => {
    const x = setup();
    x.s.ack = ["rete"]; // tutti i tentativi falliscono: l'app resta in "riprova"
    await x.p.voci.inserisci(voce("v1", "in_attesa"));
    await x.g.avvia();
    expect(vista(x.g)).toMatchObject({ passo: "riprova", errore: MSG_WIPE_ERRORE_RETE });
    expect(x.p.flag.v).toEqual({ fase: "da_confermare", esito: "parziale_pendenti", pendenti: 1 });
    expect(x.s.acks).toHaveLength(4); // 1 + 3 ritentativi

    x.s.ack = [200];
    x.s.acks.length = 0;
    const y = setup({ p: x.p, s: x.s });
    await y.g.avvia();
    expect(y.contaMarca.n).toBe(0); // niente seconda pulizia
    expect(x.s.acks).toEqual([{ app_instance_id: expect.any(String), result: "parziale_pendenti", pending_count: 1 }]);
    expect(vista(y.g)).toMatchObject({ passo: "concluso", confermato: true });
  });

  it("flag da_confermare senza credenziali: l'ack era già stato dato; il flag si chiude e si va all'Accesso", async () => {
    const x = setup();
    x.p.flag.v = { fase: "da_confermare", esito: "completo", pendenti: 0 };
    x.p.refresh.valore = null;
    x.p.ident.valore = null;
    await x.g.avvia();
    expect(x.p.flag.v).toBeNull();
    expect(x.s.acks).toEqual([]);
    expect(fase(x.g)).toBe("accesso");
  });

  it("lettura del flag in errore: fail closed, la pulizia riparte (come un flag in_corso)", async () => {
    const x = setup();
    x.p.flag.fallisceLeggi = true;
    x.s.wipe = null; // il server non lo propone: conta solo il flag illeggibile
    await x.g.avvia();
    expect(x.contaMarca.n).toBeGreaterThan(0);
    expect(fase(x.g)).toBe("wipe");
  });

  it("arresto fra dimenticaLocalmente e identita.cancella: alla ripresa niente ack ripetuto, identità orfana tolta", async () => {
    const x = setup();
    x.p.ident.fallisceCancella = true;
    await x.g.avvia();
    expect(x.s.acks).toHaveLength(1);
    expect(x.p.refresh.valore).toBeNull();
    expect(x.p.ident.valore).not.toBeNull();
    expect(x.p.flag.v).toMatchObject({ fase: "da_confermare" });

    x.p.ident.fallisceCancella = false;
    x.s.wipe = null;
    const y = setup({ p: x.p, s: x.s });
    await y.g.avvia();
    expect(x.s.acks).toHaveLength(1);
    expect(x.p.flag.v).toBeNull();
    expect(x.p.ident.valore).toBeNull();
    expect(fase(y.g)).toBe("accesso");
  });

  it("voce inserita in volo fra marcatura e conteggio: marcata e contata", async () => {
    const x = setup();
    await x.p.voci.inserisci(voce("v1", "in_attesa"));
    x.s.inVolo = () => x.p.voci.inserisci(voce("v2", "in_attesa"));
    await x.g.avvia();
    expect((await x.p.voci.elenca()).map((v) => v.stato)).toEqual(["da_verificare", "da_verificare"]);
    expect(x.s.acks).toEqual([{ app_instance_id: expect.any(String), result: "parziale_pendenti", pending_count: 2 }]);
  });

  it("403 dispositivo_in_cancellazione con input Request con corpo: il percorso è letto prima dell'invio", async () => {
    const x = setup();
    x.s.wipe = null;
    x.s.deviceRevoked = false;
    await x.g.avvia();
    x.s.log.length = 0;
    x.s.wipe = "richiesto";
    const r = await x.g.sessione.fetch(new Request(`${BASE}/api/v1/me/altro`, { method: "POST", body: "{}" }));
    expect(r.status).toBe(403);
    await x.g.attendiHandshakeInCorso();
    expect(x.s.log).toContain("/api/v1/me/sync/handshake");
  });

  it("flag illeggibile o sconosciuto: pulizia da rifare (idempotente)", () => {
    expect(leggiFlag("non json")).toEqual({ fase: "in_corso" });
    expect(leggiFlag("{\"fase\":\"x\"}")).toEqual({ fase: "in_corso" });
    expect(leggiFlag("{\"fase\":\"da_confermare\"}")).toEqual({ fase: "in_corso" });
    expect(leggiFlag(null)).toBeNull();
    expect(leggiFlag(JSON.stringify({ fase: "ack_perso", esito: "completo", pendenti: 0 }))).toEqual({ fase: "ack_perso", esito: "completo", pendenti: 0 });
  });
});

describe("wipe: conferma al server", () => {
  it("ritenta con attese crescenti su errori di rete e 5xx, poi conferma", async () => {
    const x = setup();
    x.s.ack = ["rete", 503, 200];
    await x.g.avvia();
    expect(x.s.acks).toHaveLength(3);
    expect(x.s.attese).toEqual([1_000, 3_000]);
    expect(vista(x.g)).toMatchObject({ passo: "concluso", confermato: true });
  });

  it("rifiuto 409 (non ancora consegnato): nessun ritentativo, messaggio chiaro, credenziali ancora presenti", async () => {
    const x = setup();
    x.s.ack = [409];
    await x.g.avvia();
    expect(x.s.acks).toHaveLength(1);
    expect(vista(x.g)).toMatchObject({ passo: "riprova", errore: MSG_WIPE_ERRORE_RIFIUTO });
    expect(x.p.refresh.valore).not.toBeNull();
  });

  it("W4, ack con 401 dopo rinnovo rifiutato: logout locale, accesso alla prossima apertura, flusso chiuso al handshake senza ripetere il wipe", async () => {
    const x = setup();
    await x.p.voci.inserisci(voce("v1", "in_attesa"));
    x.s.ack = [401];
    await x.g.avvia();
    expect(vista(x.g)).toMatchObject({ passo: "concluso", confermato: false, pendenti: 1 });
    expect(x.p.refresh.valore).toBeNull();
    expect(x.p.ident.valore).toBeNull();
    expect(x.p.flag.v).toMatchObject({ fase: "ack_perso" });
    expect(x.s.acks).toHaveLength(1); // 401: nessun ritentativo

    // Alla prossima apertura: serve l'accesso (non il wipe).
    x.s.acks.length = 0;
    x.s.wipe = null;
    x.s.refresh = "ok";
    const y = setup({ p: x.p, s: x.s });
    await y.g.avvia();
    expect(y.g.corrente).toMatchObject({ fase: "accesso" });
    expect(x.p.flag.v).toMatchObject({ fase: "ack_perso" });

    // Nuovo accesso: handshake con wipe=null; dopo DEC-46 il server dà device_revoked=false (riga nuova): il flusso
    // si chiude comunque, nessun nuovo wipe.
    x.s.deviceRevoked = false;
    await y.g.accedi("az", "op", "password-di-prova");
    await y.g.attendiHandshakeInCorso();
    expect(x.p.flag.v).toBeNull();
    expect(x.s.acks).toEqual([]);
    expect(fase(y.g)).toBe("attiva");
    expect((await x.p.voci.elenca()).map((v) => v.stato)).toEqual(["da_verificare"]);
  });

  it("W4, ack con 401 anche dopo un rinnovo riuscito: stesso esito", async () => {
    const x = setup();
    x.s.ack = [401];
    await x.g.avvia();
    expect(vista(x.g)).toMatchObject({ passo: "concluso", confermato: false });
    expect(x.p.flag.v).toMatchObject({ fase: "ack_perso" });
    expect(x.p.refresh.valore).toBeNull();
  });

  it("ack_perso si chiude anche con device_revoked=true (server non aggiornato): qualunque handshake con wipe=null", async () => {
    const x = setup();
    x.p.flag.v = { fase: "ack_perso", esito: "completo", pendenti: 0 };
    x.p.refresh.valore = null;
    x.p.ident.valore = null;
    x.s.wipe = null;
    x.s.deviceRevoked = true;
    const y = setup({ p: x.p, s: x.s });
    await y.g.avvia();
    await y.g.accedi("az", "op", "password-di-prova");
    await y.g.attendiHandshakeInCorso();
    expect(x.p.flag.v).toBeNull();
    expect(x.s.acks).toEqual([]);
  });

  it("secondo wipe con ack_perso e flag.salva che fallisce: pulizia rifatta, mai un ack con esito vecchio", async () => {
    const x = setup();
    await x.p.voci.inserisci(voce("v1", "in_attesa"));
    x.p.flag.v = { fase: "ack_perso", esito: "completo", pendenti: 0 }; // vecchio wipe: esito/conteggio obsoleti
    x.p.refresh.valore = null;
    x.p.ident.valore = null;
    x.p.flag.fallisceSalva = true;
    const y = setup({ p: x.p, s: x.s });
    await y.g.avvia();
    await y.g.accedi("az", "op", "password-di-prova"); // handshake: wipe=richiesto
    await y.g.attendiHandshakeInCorso();
    expect(vista(y.g)).toMatchObject({ passo: "riprova" });
    expect(x.s.acks).toEqual([]); // nessun ack col vecchio "completo"
    expect(y.contaMarca.n).toBe(0); // il flag in_corso non si è salvato: nessuna pulizia
    x.p.flag.fallisceSalva = false;
    await y.g.riprovaWipe();
    expect(x.s.acks).toEqual([{ app_instance_id: expect.any(String), result: "parziale_pendenti", pending_count: 1 }]);
    expect(vista(y.g)).toMatchObject({ passo: "concluso", confermato: true });
  });

  it("un secondo wipe richiesto dopo un ack perso riparte da zero", async () => {
    const x = setup();
    x.p.flag.v = { fase: "ack_perso", esito: "completo", pendenti: 0 };
    x.p.refresh.valore = null;
    x.p.ident.valore = null;
    const y = setup({ p: x.p, s: x.s });
    await y.g.avvia();
    await y.g.accedi("az", "op", "password-di-prova"); // handshake: wipe=richiesto (nuova richiesta)
    await y.g.attendiHandshakeInCorso();
    expect(vista(y.g)).toMatchObject({ passo: "concluso", confermato: true });
    expect(x.s.acks).toHaveLength(1);
  });
});

describe("403 dispositivo_in_cancellazione e frame WebSocket (DEC-43)", () => {
  async function attivo() {
    const x = setup();
    x.s.wipe = null;
    x.s.deviceRevoked = false;
    await x.g.avvia();
    expect(fase(x.g)).toBe("attiva");
    x.s.log.length = 0;
    return x;
  }

  it("403 con quel codice su una rotta ordinaria: nuovo handshake, che porta il wipe", async () => {
    const x = await attivo();
    x.s.wipe = "richiesto";
    x.s.deviceRevoked = true;
    const r = await x.g.sessione.fetch(`${BASE}/api/v1/me/altro`);
    expect(r.status).toBe(403);
    await x.g.attendiHandshakeInCorso();
    await Promise.resolve();
    expect(x.s.log).toContain("/api/v1/me/sync/handshake");
    expect(fase(x.g)).toBe("wipe");
    expect(vista(x.g)).toMatchObject({ passo: "concluso", confermato: true });
  });

  it("403 con un altro codice non rifà l'handshake", async () => {
    const x = await attivo();
    await x.g.sessione.fetch(`${BASE}/api/v1/me/altro2`);
    await x.g.attendiHandshakeInCorso();
    expect(x.s.log).toEqual(["/api/v1/me/altro2"]);
  });

  it("frame device_wipe_requested: rinnovo e handshake, non logout", async () => {
    const x = await attivo();
    x.s.wipe = "richiesto";
    x.s.deviceRevoked = true;
    expect(await x.g.suFrameWs(JSON.stringify({ kind: "device_wipe_requested" }))).toBe("wipe_richiesto");
    expect(x.s.log.slice(0, 2)).toEqual(["/api/v1/auth/refresh", "/api/v1/me/sync/handshake"]);
    expect(x.s.log).not.toContain("/api/v1/auth/logout");
    expect(vista(x.g)).toMatchObject({ passo: "concluso", confermato: true });
  });

  it("frame wipe senza wipe sul server (handshake wipe=null): resta attiva, nessun logout", async () => {
    const x = await attivo();
    await x.g.suFrameWs({ kind: "device_wipe_requested" });
    expect(fase(x.g)).toBe("attiva");
    expect(x.s.acks).toEqual([]);
  });

  it("session_revoked e frame sconosciuti non toccano il wipe né fanno chiamate", async () => {
    const x = await attivo();
    expect(await x.g.suFrameWs({ kind: "session_revoked" })).toBe("sessione_revocata");
    expect(await x.g.suFrameWs("non json")).toBe("altro");
    expect(await x.g.suFrameWs({ kind: "altro" })).toBe("altro");
    expect(x.s.log).toEqual([]);
    expect(fase(x.g)).toBe("attiva");
  });

  it("classificazione dei frame", () => {
    expect(classificaFrame('{"kind":"device_wipe_requested"}')).toBe("wipe_richiesto");
    expect(classificaFrame('{"kind":"session_revoked"}')).toBe("sessione_revocata");
    expect(classificaFrame(null)).toBe("altro");
    expect(classificaFrame(42)).toBe("altro");
  });
});

describe("blocco schermo (DEC-45)", () => {
  it("assente all'avvio: area dati chiusa, nessun rinnovo né handshake; presente dopo il retry: si prosegue", async () => {
    const x = setup(undefined, { conBlocco: true });
    x.s.bloccoLivello = 0;
    x.s.wipe = null;
    x.s.deviceRevoked = false;
    await x.g.avvia();
    expect(x.g.corrente).toMatchObject({ fase: "blocco_schermo", errore: null });
    expect(x.s.log).toEqual([]);

    await x.g.riprovaBloccoSchermo(); // ancora assente
    expect(x.g.corrente).toMatchObject({ fase: "blocco_schermo", errore: expect.stringContaining("non risulta ancora") });
    expect(x.s.log).toEqual([]);

    x.s.bloccoLivello = 1;
    await x.g.riprovaBloccoSchermo();
    expect(fase(x.g)).toBe("attiva");
    expect(x.s.log).toContain("/api/v1/me/sync/handshake");
  });

  it("presente: nessun ostacolo; errore nel leggere il livello: vale assente (fail closed)", async () => {
    const x = setup(undefined, { conBlocco: true });
    x.s.wipe = null;
    x.s.deviceRevoked = false;
    await x.g.avvia();
    expect(fase(x.g)).toBe("attiva");

    const y = setup(undefined, { conBlocco: true });
    y.s.bloccoLivello = "errore";
    await y.g.avvia();
    expect(fase(y.g)).toBe("blocco_schermo");
  });

  it("blocco rimosso mentre l'app è in background: alla ripresa si richiude l'area dati", async () => {
    const x = setup(undefined, { conBlocco: true });
    x.s.wipe = null;
    x.s.deviceRevoked = false;
    await x.g.avvia();
    x.g.suBackground();
    x.s.bloccoLivello = 0;
    await x.g.suRipresa();
    expect(fase(x.g)).toBe("blocco_schermo");
  });

  it("dopo un nuovo accesso senza blocco schermo l'area dati non si apre", async () => {
    const x = setup(undefined, { conBlocco: true });
    x.p.refresh.valore = null;
    x.p.ident.valore = null;
    x.s.bloccoLivello = 0;
    await x.g.avvia();
    expect(fase(x.g)).toBe("accesso");
    await x.g.accedi("az", "op", "password-di-prova");
    expect(fase(x.g)).toBe("blocco_schermo");
  });

  it("un wipe richiesto ha la precedenza sul blocco schermo mancante (ripresa all'avvio)", async () => {
    const x = setup(undefined, { conBlocco: true });
    x.s.bloccoLivello = 0;
    x.p.flag.v = { fase: "in_corso" };
    await x.g.avvia();
    expect(fase(x.g)).toBe("wipe");
  });

  it("valutazione del livello", () => {
    expect(valutaBloccoSchermo(0)).toBe("assente");
    expect(valutaBloccoSchermo(1)).toBe("presente");
    expect(valutaBloccoSchermo(2)).toBe("presente");
    expect(valutaBloccoSchermo(3)).toBe("presente");
    expect(valutaBloccoSchermo(-1)).toBe("assente");
    expect(valutaBloccoSchermo(undefined)).toBe("assente");
    expect(valutaBloccoSchermo("1")).toBe("assente");
    expect(valutaBloccoSchermo(Number.NaN)).toBe("assente");
  });
});

describe("pure: conteggio e testi", () => {
  it("esito dichiarato", () => {
    expect(esitoDaConteggio(0)).toEqual({ esito: "completo", pendenti: 0 });
    expect(esitoDaConteggio(3)).toEqual({ esito: "parziale_pendenti", pendenti: 3 });
    expect(esitoDaConteggio(99_999)).toEqual({ esito: "parziale_pendenti", pendenti: 10_000 });
    expect(esitoDaConteggio(-4)).toEqual({ esito: "completo", pendenti: 0 });
  });
  it("frase sul rischio solo con voci rimaste", () => {
    expect(testoPendentiWipe(0)).toBeNull();
    expect(testoPendentiWipe(1)).toContain("1 operazione");
    expect(testoPendentiWipe(4)).toContain("4 operazioni");
  });
  it("regola unica sulle voci in conflitto (in attesa della scelta del titolare): restano e si contano", async () => {
    const m = new ArchivioMemoria();
    await m.inserisci(voce("c", "conflitto"));
    await marcaPendentiWipe(m);
    expect((await m.elenca())[0]?.stato).toBe("conflitto");
    expect(contaNelWipe(voce("c", "conflitto"))).toBe(true);
    expect(await contaVociTenute(m)).toBe(1);
  });
  it("marcatura idempotente: due volte lo stesso risultato", async () => {
    const m = new ArchivioMemoria();
    await m.inserisci(voce("a", "in_attesa"));
    await marcaPendentiWipe(m);
    const una = await m.elenca();
    await marcaPendentiWipe(m);
    expect(await m.elenca()).toEqual(una);
  });
});

describe("copie sul telefono fuori dall'account (DEC-149)", () => {
  it("si tolgono all'accesso e in cancellazione, non mentre si lavora", () => {
    expect(["accesso", "wipe", "attiva", "sblocco", "blocco_schermo", "avvio"].filter(senzaCopie)).toEqual(["accesso", "wipe"]);
  });
  it("se una cancellazione non riesce l'altra si fa lo stesso, e l'errore si sa", async () => {
    const copie = new ArchivioCopieMemoria();
    await copie.salva({ tenantId: "t", accountId: "a" }, { tipo: "visita", chiave: "v", dati: "{}", letta: 1 });
    const rotto = { cancellaTutto: async () => Promise.reject(new Error("db")) };
    await expect(cancellaCopie(copie, rotto, { cancellaRicevuti: async () => undefined })).rejects.toThrow("db");
    expect(copie.righe.size).toBe(0);
  });
});
