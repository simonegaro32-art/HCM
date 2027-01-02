import { portaAperta } from "./aiuti-porta";
import { describe, expect, it } from "vitest";

import { type Biometria, SOGLIA_BACKGROUND_MS } from "../src/auth/biometria-pura";
import {
  type ArchivioIdentita,
  GestoreAccesso,
  MSG_ACCESSO_NON_RIUSCITO,
  MSG_RETE,
  MSG_SBLOCCO_FALLITO,
  MSG_SESSIONE_TERMINATA,
  type Identita,
} from "../src/auth/gestore-pura";
import type { ArchivioRefresh } from "../src/auth/sessione-pura";
import { type Ambito, type Archivio, ArchivioMemoria, Coda, type Voce } from "../src/sync/coda";

const BASE = "https://api.prova";
const PWD = "password-di-prova";
const AZ = "AZ-PROVA";
const UT = "operatore.prova";
const IDENT: Identita = { tenantId: "t-1", accountId: "a-1" };

class Mem implements ArchivioRefresh, ArchivioIdentita {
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

class BioFinta implements Biometria {
  attivaPref = false;
  hardware = true;
  esito = true;
  sblocchi = 0;
  erroreLettura = false;
  /** Se impostata, `sblocca` ed `attiva` aspettano questa promessa (per simulare il prompt aperto). */
  attesa: Promise<void> | null = null;
  disponibile() {
    return this.hardware;
  }
  async abilitata() {
    if (this.erroreLettura) throw new Error("lettura");
    return this.attivaPref;
  }
  async attiva() {
    await this.attesa;
    if (!this.esito) throw new Error("annullata");
    this.attivaPref = true;
  }
  async disattiva() {
    this.attivaPref = false;
  }
  async sblocca() {
    this.sblocchi += 1;
    await this.attesa;
    return this.esito;
  }
}

const json = (stato: number, corpo: unknown = {}) =>
  new Response(JSON.stringify(corpo), { status: stato, headers: { "content-type": "application/json" } });

interface Opz {
  totp?: boolean;
  cambio?: boolean;
}

function serverFinto(o: Opz = {}) {
  const s = {
    rete: true,
    refreshValido: true,
    chiamate: [] as { url: string; corpo: string; client: string | null }[],
    ticketEmessi: 0,
  };
  const impl = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const r = new Request(input, init);
    const url = new URL(r.url).pathname;
    s.chiamate.push({ url, corpo: await r.clone().text(), client: r.headers.get("X-HCM-Client") });
    if (!s.rete) throw new TypeError("rete assente");
    const corpo = r.method === "POST" ? ((await r.clone().json().catch(() => ({}))) as Record<string, string>) : {};
    const autenticato = () => {
      s.ticketEmessi += 1;
      return json(200, { status: "authenticated", ticket: "T-" + s.ticketEmessi, refresh_token: "R-" + s.ticketEmessi });
    };
    if (url === "/api/v1/auth/login") {
      if (corpo["company_code"] !== AZ || corpo["username"] !== UT || corpo["password"] !== PWD) return json(401);
      if (o.cambio === true) return json(200, { status: "password_change_required", challenge: "C-CAMBIO" });
      if (o.totp === true) return json(200, { status: "totp_required", challenge: "C-TOTP" });
      return autenticato();
    }
    if (url === "/api/v1/auth/totp/verify") {
      return corpo["challenge"] === "C-TOTP" && corpo["code"] === "123456" ? autenticato() : json(401);
    }
    if (url === "/api/v1/auth/refresh") {
      if (!s.refreshValido) return json(401);
      s.ticketEmessi += 1;
      return json(200, { ticket: "T-" + s.ticketEmessi, refresh_token: "R-" + s.ticketEmessi });
    }
    if (url === "/api/v1/auth/logout") return new Response(null, { status: 204 });
    if (url === "/api/v1/me") return json(200, { tenant_id: IDENT.tenantId, account_id: IDENT.accountId });
    return json(404);
  }) as unknown as typeof fetch;
  return { s, impl };
}

function nuovo(o: Opz = {}, pendenti = 0) {
  const srv = serverFinto(o);
  const refresh = new Mem();
  const identita = new Mem();
  const bio = new BioFinta();
  let t = 1_000_000;
  let m = 5_000;
  const g = new GestoreAccesso({
    baseUrl: BASE,
    archivio: refresh,
    identita,
    biometria: bio,
    contaPendenti: async () => pendenti,
    fetchImpl: srv.impl,
    ora: () => t,
    monotono: () => m,
  });
  return {
    g,
    srv,
    refresh,
    identita,
    bio,
    /** Avanzano insieme orologio di sistema e tempo monotono. */
    avanza: (ms: number) => {
      t += ms;
      m += ms;
    },
    /** Sposta solo l'orologio di sistema (manomissione). */
    spostaOrologio: (ms: number) => (t += ms),
  };
}

async function conSessione(o: Opz & { pendenti?: number } = {}) {
  const x = nuovo(o, o.pendenti ?? 0);
  x.refresh.valore = "R-0";
  x.identita.valore = JSON.stringify(IDENT);
  return x;
}

/** Archivio in memoria che registra ogni scrittura (inserisci/aggiorna/rimuovi). */
function archivioSpia() {
  const base = new ArchivioMemoria();
  const mutazioni: string[] = [];
  const archivio: Archivio = {
    inserisci: async (v: Voce) => {
      mutazioni.push("inserisci:" + v.id);
      return base.inserisci(v);
    },
    elenca: () => base.elenca(),
    aggiorna: async (v: Voce) => {
      mutazioni.push("aggiorna:" + v.id);
      return base.aggiorna(v);
    },
    aggiornaSe: async (v: Voce, atteso: Voce["stato"]) => {
      mutazioni.push("aggiorna:" + v.id);
      return base.aggiornaSe(v, atteso);
    },
    rimuovi: async (id: string) => {
      mutazioni.push("rimuovi:" + id);
      return base.rimuovi(id);
    },
    rimuoviSe: async (id: string, atteso: Voce["stato"]) => {
      mutazioni.push("rimuovi:" + id);
      return base.rimuoviSe(id, atteso);
    },
    tieniConfermata: (v, ricevuta) => base.tieniConfermata(v, ricevuta),
    rimettiConfermate: async (a, r) => {
      mutazioni.push("rimetti");
      return base.rimettiConfermate(a, r);
    },
    scordaConfermate: (primaDi) => base.scordaConfermate(primaDi),
  };
  return { archivio, mutazioni };
}

/** Gestore con coda finta collegata: `contaPendenti` legge la coda dell'account. */
async function conCoda() {
  const { archivio, mutazioni } = archivioSpia();
  const coda = new Coda({ porta: portaAperta(), ambito: IDENT, archivio, nuovoId: () => "v1" });
  await coda.accoda("evento", { n: 1 });
  mutazioni.length = 0;
  const srv = serverFinto();
  const refresh = new Mem();
  const identita = new Mem();
  const bio = new BioFinta();
  let t = 1_000_000;
  const g = new GestoreAccesso({
    baseUrl: BASE,
    archivio: refresh,
    identita,
    biometria: bio,
    contaPendenti: async () => (await coda.pendenti()).length,
    fetchImpl: srv.impl,
    ora: () => t,
    monotono: () => t,
  });
  const avanza = (ms: number) => (t += ms);
  refresh.valore = "R-0";
  identita.valore = JSON.stringify(IDENT);
  return { g, srv, refresh, identita, bio, coda, mutazioni, avanza };
}

describe("avvio con sessione persistente", () => {
  it("con refresh valido entra senza chiedere la password e ruota il refresh", async () => {
    const x = await conSessione();
    await x.g.avvia();
    expect(x.g.corrente).toMatchObject({ fase: "attiva", verificata: true, identita: IDENT });
    expect(x.refresh.valore).toBe("R-1");
    expect(x.srv.s.chiamate.map((c) => c.url)).toEqual(["/api/v1/auth/refresh"]);
  });

  it("senza refresh va all'Accesso", async () => {
    const x = nuovo();
    await x.g.avvia();
    expect(x.g.corrente).toMatchObject({ fase: "accesso", passo: "credenziali", avviso: null });
  });

  it("401 sul rinnovo: Sessione terminata, refresh e identità svuotati, coda conservata", async () => {
    const x = await conSessione();
    const { archivio, mutazioni } = archivioSpia();
    const coda = new Coda({ porta: portaAperta(), ambito: IDENT, archivio, nuovoId: () => "v1" });
    await coda.accoda("evento", { n: 1 });
    mutazioni.length = 0;
    x.srv.s.refreshValido = false;
    await x.g.avvia();
    expect(x.g.corrente).toMatchObject({ fase: "accesso", avviso: MSG_SESSIONE_TERMINATA });
    expect(x.refresh.valore).toBeNull();
    expect(x.identita.valore).toBeNull();
    expect(x.g.sessione.autenticata).toBe(false);
    expect(await coda.pendenti()).toHaveLength(1);
    expect(mutazioni).toEqual([]); // nessuna rimozione né aggiornamento della coda
  });

  it("rete assente: resta nell'app, sessione non verificata, refresh conservato", async () => {
    const x = await conSessione();
    x.srv.s.rete = false;
    await x.g.avvia();
    expect(x.g.corrente).toMatchObject({ fase: "attiva", verificata: false });
    expect(x.refresh.valore).toBe("R-0");
    x.srv.s.rete = true;
    await x.g.verifica();
    expect(x.g.corrente).toMatchObject({ fase: "attiva", verificata: true });
  });

  it("un 401 a sessione in corso riporta all'Accesso", async () => {
    const x = await conSessione();
    await x.g.avvia();
    x.srv.s.refreshValido = false;
    expect(await x.g.sessione.rinnova()).toBe(false);
    expect(x.g.corrente).toMatchObject({ fase: "accesso", avviso: MSG_SESSIONE_TERMINATA });
    expect(x.refresh.valore).toBeNull();
  });
});

describe("accesso con credenziali", () => {
  it("tre campi, nessun TOTP: ticket solo a login completato; refresh e identità salvati", async () => {
    const x = nuovo();
    await x.g.avvia();
    await x.g.accedi(AZ, UT, PWD);
    expect(x.g.corrente).toMatchObject({ fase: "attiva", identita: IDENT, verificata: true, biometriaAttiva: false });
    expect(x.refresh.valore).toBe("R-1");
    expect(JSON.parse(x.identita.valore ?? "null")).toEqual(IDENT);
    expect(x.srv.s.chiamate[0]?.client).toBe("android");
  });

  it("con TOTP: prima la sfida, nessun ticket né refresh; poi il codice completa", async () => {
    const x = nuovo({ totp: true });
    await x.g.avvia();
    await x.g.accedi(AZ, UT, PWD);
    expect(x.g.corrente).toMatchObject({ fase: "accesso", passo: "totp" });
    expect(x.g.sessione.autenticata).toBe(false);
    expect(x.refresh.valore).toBeNull();
    await x.g.inviaTotp("000000");
    expect(x.g.corrente).toMatchObject({ fase: "accesso", passo: "totp" });
    expect(x.refresh.valore).toBeNull();
    await x.g.inviaTotp("123456");
    expect(x.g.corrente).toMatchObject({ fase: "attiva", identita: IDENT });
    expect(x.refresh.valore).toBe("R-1");
  });

  it("errore uniforme: azienda, utente o password sbagliati danno lo stesso messaggio", async () => {
    const messaggi = new Set<string | null>();
    for (const [a, u, p] of [
      ["SBAGLIATA", UT, PWD],
      [AZ, "altro.utente", PWD],
      [AZ, UT, PWD + "-errata"],
    ] as const) {
      const x = nuovo();
      await x.g.avvia();
      await x.g.accedi(a, u, p);
      const s = x.g.corrente;
      messaggi.add(s.fase === "accesso" ? s.errore : "no");
      expect(x.refresh.valore).toBeNull();
    }
    expect([...messaggi]).toEqual([MSG_ACCESSO_NON_RIUSCITO]);
  });

  it("campi vuoti: stesso errore, nessuna chiamata di rete", async () => {
    const x = nuovo();
    await x.g.avvia();
    await x.g.accedi(AZ, "", PWD);
    expect(x.g.corrente).toMatchObject({ fase: "accesso", errore: MSG_ACCESSO_NON_RIUSCITO });
    expect(x.srv.s.chiamate).toHaveLength(0);
  });

  it("rete assente in accesso: messaggio di rete, niente ticket", async () => {
    const x = nuovo();
    await x.g.avvia();
    x.srv.s.rete = false;
    await x.g.accedi(AZ, UT, PWD);
    expect(x.g.corrente).toMatchObject({ fase: "accesso", errore: MSG_RETE });
    expect(x.g.sessione.autenticata).toBe(false);
  });

  it("password_change_required: solo avviso, nessun ticket, nessun refresh salvato", async () => {
    const x = nuovo({ cambio: true });
    await x.g.avvia();
    await x.g.accedi(AZ, UT, PWD);
    const s = x.g.corrente;
    expect(s).toMatchObject({ fase: "accesso", passo: "cambio_password" });
    expect(s.fase === "accesso" && s.avviso).toContain("cambiare la password");
    expect(x.g.sessione.autenticata).toBe(false);
    expect(x.refresh.valore).toBeNull();
    expect(x.srv.s.chiamate.map((c) => c.url)).toEqual(["/api/v1/auth/login"]);
  });
});

describe("logout", () => {
  it("impedito se ci sono operazioni in attesa: sessione e refresh restano", async () => {
    const x = await conSessione({ pendenti: 2 });
    await x.g.avvia();
    const e = await x.g.esci();
    expect(e).toMatchObject({ ok: false });
    expect(!e.ok && e.messaggio).toContain("2 registrazioni");
    expect(x.g.corrente.fase).toBe("attiva");
    expect(x.refresh.valore).not.toBeNull();
    expect(x.srv.s.chiamate.some((c) => c.url.endsWith("/logout"))).toBe(false);
  });

  it("senza pendenti: revoca sul server, svuota refresh e identità, torna all'Accesso", async () => {
    const x = await conSessione();
    await x.g.avvia();
    expect(await x.g.esci()).toEqual({ ok: true });
    expect(x.g.corrente).toMatchObject({ fase: "accesso", passo: "credenziali" });
    expect(x.refresh.valore).toBeNull();
    expect(x.identita.valore).toBeNull();
    expect(x.srv.s.chiamate.some((c) => c.url.endsWith("/logout"))).toBe(true);
  });

  it("se non si possono contare i pendenti il logout resta bloccato", async () => {
    const x = await conSessione();
    const g = new GestoreAccesso({
      baseUrl: BASE,
      archivio: x.refresh,
      identita: x.identita,
      biometria: x.bio,
      contaPendenti: async () => {
        throw new Error("db");
      },
      fetchImpl: x.srv.impl,
    });
    await g.avvia();
    expect((await g.esci()).ok).toBe(false);
    expect(x.refresh.valore).not.toBeNull();
  });
});

describe("coda legata all'account", () => {
  const A: Ambito = { tenantId: "t-1", accountId: "a-1" };
  const B: Ambito = { tenantId: "t-1", accountId: "a-2" };

  it("le voci di un altro account non si mostrano, non si contano e non si inviano", async () => {
    const archivio = new ArchivioMemoria();
    let n = 0;
    const nuovoId = () => `id-${++n}`;
    const codaA = new Coda({ porta: portaAperta(), ambito: A, archivio, nuovoId });
    const codaB = new Coda({ porta: portaAperta(), ambito: B, archivio, nuovoId });
    await codaA.accoda("evento", { di: "A" });
    await codaB.accoda("evento", { di: "B" });
    await archivio.inserisci({
      id: "vecchia", tenantId: null, accountId: null, tipo: "prova", dati: "{}", creata: 1,
      tentativi: 0, prossimoTentativo: 0, stato: "in_attesa", motivo: null,
    });
    expect((await codaA.pendenti()).map((v) => v.id)).toEqual(["id-1"]);
    const inviati: string[] = [];
    await codaA.sincronizza({
      async invia(voci) {
        inviati.push(...voci.map((v) => v.id));
        return voci.map((v) => ({ id: v.id, esito: "applicato" as const }));
      },
    });
    expect(inviati).toEqual(["id-1"]);
    expect(await codaB.pendenti()).toHaveLength(1);
    expect((await archivio.elenca()).map((v) => v.id).sort()).toEqual(["id-2", "vecchia"]);
  });
});

describe("biometria facoltativa", () => {
  it("è disattiva per default: l'avvio non la chiede", async () => {
    const x = await conSessione();
    await x.g.avvia();
    expect(x.bio.sblocchi).toBe(0);
    expect(x.g.corrente).toMatchObject({ fase: "attiva", biometriaAttiva: false });
  });

  it("si attiva solo su richiesta; un'attivazione annullata la lascia disattiva", async () => {
    const x = await conSessione();
    await x.g.avvia();
    x.bio.esito = false;
    expect(await x.g.attivaBiometria()).toBe(false);
    expect(x.bio.attivaPref).toBe(false);
    x.bio.esito = true;
    expect(await x.g.attivaBiometria()).toBe(true);
    expect(x.g.corrente).toMatchObject({ biometriaAttiva: true });
  });

  it("attiva: avvio a freddo con sblocco riuscito entra senza password", async () => {
    const x = await conSessione();
    x.bio.attivaPref = true;
    await x.g.avvia();
    expect(x.bio.sblocchi).toBe(1);
    expect(x.g.corrente).toMatchObject({ fase: "attiva", verificata: true });
  });

  it("attiva: sblocco fallito o annullato -> login completo, coda e server intatti", async () => {
    const x = await conCoda();
    x.bio.attivaPref = true;
    x.bio.esito = false;
    await x.g.avvia();
    expect(x.mutazioni).toEqual([]); // coda intatta: nessuna rimozione né aggiornamento
    expect(await x.coda.pendenti()).toHaveLength(1);
    expect(x.g.sessione.autenticata).toBe(false);
    expect(x.g.corrente).toMatchObject({ fase: "accesso", passo: "credenziali", errore: MSG_SBLOCCO_FALLITO });
    expect(x.refresh.valore).toBeNull();
    expect(x.srv.s.chiamate).toHaveLength(0); // nessuna chiamata al server: né rinnovo né logout
    expect(x.bio.attivaPref).toBe(false);
  });

  it("ripresa: sotto 5 minuti nessuno sblocco, da 5 minuti sì", async () => {
    const x = await conSessione();
    await x.g.avvia();
    await x.g.attivaBiometria();
    x.g.suBackground();
    x.avanza(SOGLIA_BACKGROUND_MS - 1);
    await x.g.suRipresa();
    expect(x.bio.sblocchi).toBe(0);
    x.g.suBackground();
    x.avanza(SOGLIA_BACKGROUND_MS);
    await x.g.suRipresa();
    expect(x.bio.sblocchi).toBe(1);
    expect(x.g.corrente.fase).toBe("attiva");
    x.bio.esito = false;
    x.g.suBackground();
    x.avanza(SOGLIA_BACKGROUND_MS);
    await x.g.suRipresa();
    expect(x.g.corrente).toMatchObject({ fase: "accesso", errore: MSG_SBLOCCO_FALLITO });
  });
});

describe("biometria: orologio manomesso", () => {
  async function attiva() {
    const x = await conSessione();
    await x.g.avvia();
    await x.g.attivaBiometria();
    return x;
  }

  it("orologio di sistema spostato indietro: lo sblocco serve comunque", async () => {
    const x = await attiva();
    x.g.suBackground();
    x.avanza(SOGLIA_BACKGROUND_MS + 1_000); // passa il tempo reale
    x.spostaOrologio(-(SOGLIA_BACKGROUND_MS + 60_000)); // l'utente riporta indietro l'ora: delta di sistema negativo
    await x.g.suRipresa();
    expect(x.bio.sblocchi).toBe(1);
  });

  it("orologio indietro con poco tempo reale trascorso: serve lo sblocco (delta negativo)", async () => {
    const x = await attiva();
    x.g.suBackground();
    x.avanza(1_000);
    x.spostaOrologio(-10_000);
    await x.g.suRipresa();
    expect(x.bio.sblocchi).toBe(1);
  });

  it("orologio di sistema fermo ma tempo monotono oltre soglia: serve lo sblocco", async () => {
    const x = await attiva();
    x.g.suBackground();
    x.avanza(SOGLIA_BACKGROUND_MS);
    x.spostaOrologio(-SOGLIA_BACKGROUND_MS); // il sistema sembra non essere passato
    // delta sistema = 0 (non negativo, sotto soglia), delta monotono = soglia
    await x.g.suRipresa();
    expect(x.bio.sblocchi).toBe(1);
  });

  it("assenza breve con orologi coerenti: nessuno sblocco", async () => {
    const x = await attiva();
    x.g.suBackground();
    x.avanza(SOGLIA_BACKGROUND_MS - 1);
    await x.g.suRipresa();
    expect(x.bio.sblocchi).toBe(0);
  });
});

describe("biometria: fail closed e chiusura locale", () => {
  it("errore nel leggere la preferenza: Accesso, nessuna chiamata al server", async () => {
    const x = await conSessione();
    x.bio.erroreLettura = true;
    await x.g.avvia();
    expect(x.g.corrente).toMatchObject({ fase: "accesso", errore: MSG_SBLOCCO_FALLITO });
    expect(x.g.sessione.autenticata).toBe(false);
    expect(x.refresh.valore).toBeNull();
    expect(x.srv.s.chiamate).toHaveLength(0);
  });

  it("errore nel leggere la preferenza alla ripresa: Accesso, ticket azzerato", async () => {
    const x = await conSessione();
    await x.g.avvia();
    expect(x.g.sessione.autenticata).toBe(true);
    x.bio.erroreLettura = true;
    x.g.suBackground();
    await x.g.suRipresa();
    expect(x.g.corrente).toMatchObject({ fase: "accesso", errore: MSG_SBLOCCO_FALLITO });
    expect(x.g.sessione.autenticata).toBe(false);
  });

  it("ripresa con sblocco fallito: il ticket in memoria è azzerato", async () => {
    const x = await conSessione();
    await x.g.avvia();
    await x.g.attivaBiometria();
    expect(x.g.sessione.autenticata).toBe(true);
    x.bio.esito = false;
    x.g.suBackground();
    x.avanza(SOGLIA_BACKGROUND_MS);
    const chiamate = x.srv.s.chiamate.length;
    await x.g.suRipresa();
    expect(x.g.corrente.fase).toBe("accesso");
    expect(x.g.sessione.autenticata).toBe(false);
    expect(x.srv.s.chiamate).toHaveLength(chiamate); // nessuna chiamata al server
  });

  it("ripresa con sblocco fallito: coda intatta", async () => {
    const x = await conCoda();
    await x.g.avvia();
    await x.g.attivaBiometria();
    x.bio.esito = false;
    x.g.suBackground();
    x.avanza(SOGLIA_BACKGROUND_MS);
    await x.g.suRipresa();
    expect(x.g.corrente.fase).toBe("accesso");
    expect(x.mutazioni).toEqual([]);
    expect(await x.coda.pendenti()).toHaveLength(1);
  });
});

describe("biometria: nuovo accesso", () => {
  it("401, poi login: preferenza assente e stato off", async () => {
    const x = await conSessione();
    x.bio.attivaPref = true;
    await x.g.avvia();
    expect(x.g.corrente.fase).toBe("attiva");
    x.srv.s.refreshValido = false;
    await x.g.sessione.rinnova(); // 401
    expect(x.g.corrente).toMatchObject({ fase: "accesso", avviso: MSG_SESSIONE_TERMINATA });
    expect(x.bio.attivaPref).toBe(false);
    x.srv.s.refreshValido = true;
    await x.g.accedi(AZ, UT, PWD);
    expect(x.g.corrente).toMatchObject({ fase: "attiva", biometriaAttiva: false });
    expect(x.bio.attivaPref).toBe(false);
  });

  it("login con preferenza rimasta attiva: il nuovo login la disattiva", async () => {
    const x = nuovo();
    x.bio.attivaPref = true;
    await x.g.avvia();
    await x.g.accedi(AZ, UT, PWD);
    expect(x.g.corrente).toMatchObject({ fase: "attiva", biometriaAttiva: false });
    expect(x.bio.attivaPref).toBe(false);
  });
});

describe("corse con cambio di sessione", () => {
  it("401 durante il prompt biometrico alla ripresa: resta Accesso", async () => {
    const x = await conSessione();
    await x.g.avvia();
    await x.g.attivaBiometria();
    let rilascia!: () => void;
    x.bio.attesa = new Promise<void>((ok) => (rilascia = ok));
    x.g.suBackground();
    x.avanza(SOGLIA_BACKGROUND_MS);
    const ripresa = x.g.suRipresa();
    await Promise.resolve();
    await new Promise((ok) => setTimeout(ok, 0));
    expect(x.g.corrente.fase).toBe("sblocco");
    x.srv.s.refreshValido = false;
    await x.g.sessione.rinnova(); // 401 mentre il prompt è aperto
    expect(x.g.corrente).toMatchObject({ fase: "accesso", avviso: MSG_SESSIONE_TERMINATA });
    rilascia();
    await ripresa;
    expect(x.g.corrente).toMatchObject({ fase: "accesso", avviso: MSG_SESSIONE_TERMINATA });
    expect(x.g.sessione.autenticata).toBe(false);
  });

  it("verifica che finisce durante lo sblocco non mostra Home", async () => {
    const x = await conSessione();
    await x.g.avvia();
    await x.g.attivaBiometria();
    let rilascia!: () => void;
    // il rinnovo parte (retry "Riprova verifica") mentre la ripresa apre il prompt
    x.bio.attesa = new Promise<void>((ok) => (rilascia = ok));
    x.g.suBackground();
    x.avanza(SOGLIA_BACKGROUND_MS);
    const ripresa = x.g.suRipresa();
    await new Promise((ok) => setTimeout(ok, 0));
    expect(x.g.corrente.fase).toBe("sblocco");
    await x.g.verifica(); // termina durante "sblocco"
    expect(x.g.corrente.fase).toBe("sblocco");
    x.bio.esito = false;
    rilascia();
    await ripresa;
    expect(x.g.corrente.fase).toBe("accesso");
  });

  it("attivazione biometria in corso e 401: non resta alcuna preferenza né stato Home", async () => {
    const x = await conSessione();
    await x.g.avvia();
    let rilascia!: () => void;
    x.bio.attesa = new Promise<void>((ok) => (rilascia = ok));
    const att = x.g.attivaBiometria();
    await new Promise((ok) => setTimeout(ok, 0));
    x.srv.s.refreshValido = false;
    await x.g.sessione.rinnova();
    rilascia();
    expect(await att).toBe(false);
    expect(x.g.corrente.fase).toBe("accesso");
    expect(x.bio.attivaPref).toBe(false);
  });
});

describe("completamento accesso con errori", () => {
  it("errore nel salvataggio: Accesso uniforme, inCorso false, sessione chiusa", async () => {
    const x = nuovo();
    const identita = new Mem();
    identita.salva = async () => {
      throw new Error("archivio");
    };
    const g = new GestoreAccesso({
      baseUrl: BASE,
      archivio: x.refresh,
      identita,
      biometria: x.bio,
      contaPendenti: async () => 0,
      fetchImpl: x.srv.impl,
    });
    await g.avvia();
    await g.accedi(AZ, UT, PWD);
    expect(g.corrente).toMatchObject({ fase: "accesso", errore: MSG_ACCESSO_NON_RIUSCITO, inCorso: false });
    expect(g.sessione.autenticata).toBe(false);
    expect(x.refresh.valore).toBeNull();
    expect(x.srv.s.chiamate.some((c) => c.url.endsWith("/logout"))).toBe(true);
  });

  it("errore nell'archivio del refresh: Accesso uniforme, inCorso false", async () => {
    const x = nuovo();
    x.refresh.salva = async () => {
      throw new Error("keystore");
    };
    await x.g.avvia();
    await x.g.accedi(AZ, UT, PWD);
    expect(x.g.corrente).toMatchObject({ fase: "accesso", errore: MSG_ACCESSO_NON_RIUSCITO, inCorso: false });
    expect(x.g.sessione.autenticata).toBe(false);
  });
});
