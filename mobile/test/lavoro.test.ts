/**
 * Il lavoro senza rete (W-OPS-007, W-ARC-009, W-APP-010, W-APP-005, W-APP-009): coda, copia locale, invio e proiezione veri; server
 * finto che applica ogni comando una sola volta, come quello vero. Dati sintetici.
 */
import { DatabaseSync } from "node:sqlite";
import type { SQLiteDatabase } from "expo-sqlite";
import { beforeEach, describe, expect, it } from "vitest";

import type { Agenda, StatoEsecuzione, Visita } from "../src/agenda/agenda-pura";
import { statoDopo } from "../src/agenda/agenda-pura";
import { MIGRAZIONI } from "../src/db/schema";
import { ArchivioCopieSqlite } from "../src/lavoro/archivio-sqlite";
import { ArchivioFileMemoria } from "../src/file/file-pura";
import { ArchivioCopieMemoria } from "../src/lavoro/copia-pura";
import { azioneDi, altraAperta, esitoVoce, Lavoro, NonPossibile, proietta, proiettaChecklist, schedaVecchia } from "../src/lavoro/lavoro-pura";
import { ArchivioMemoria, AzioneNegata, Coda, type Voce } from "../src/sync/coda";
import { conLimite } from "../src/rete-pura";
import { HandshakeRichiesto, trasportoHttp } from "../src/sync/trasporto";
import { portaDiProva, T0, titolo } from "./aiuti-porta";

const AMBITO = { tenantId: "t-1", accountId: "a-1" };
const ORA = 3_600_000;
const iso = (ms: number) => new Date(ms).toISOString();

function visita(id: string, x: Partial<Visita> = {}): Visita {
  return {
    id, site_id: "s-1", site_name: "Sede sintetica", timezone: "Europe/Rome", service_date: "2026-12-07", agreed_start: iso(T0), expected_start: iso(T0), delay: null, duration_s: 1800,
    patient_name: "Paziente Finto", service_name: "Prelievo", priority: "ordinaria", operators: [{ id: "o1", name: "Ada Finta" }], vehicle: null, execution_state: "da_eseguire", execution: null,
    revision: "r1", modified: false, version: 1, confirmation_state: "confermata", execution_events: [], actions_from: iso(T0 - ORA), actions_until: iso(T0 + 14 * ORA), agreement_revision: 1, equipment: [],
    address: { street: "Via Prova", civic: "1", city: "Città Finta", postal_code: null, floor: null, lift: null, parking: null, intercom: null, access_notes: null, contact_name: null, contact_phone: null },
    ...x,
  };
}

interface Comando { to_review?: boolean; client_event_id: string; type: string; target_id: string; occurred_at: string; payload: Record<string, string> }

class Server {
  rete = true;
  statoAgenda = 200;
  statoChecklist = 200;
  statoVisita = 200;
  statoInvio = 200;
  visite = new Map<string, Visita>();
  spunte = new Map<string, string>();
  applicati = new Map<string, Comando>();
  invii: Comando[][] = [];
  conflitti = new Map<string, string>(); // tipo del comando -> codice
  perdiRisposta = 0;
  handshakeRichiesto = false;
  aperture: string[] = [];
  /** `known_as_of` di ogni lettura dell'agenda che il telefono conserva. */
  noti: (string | null)[] = [];
  letture = 0;
  log: string[] = [];
  /** Se c'è, la prossima lettura dell'agenda aspetta: la risposta però è quella di quando è partita. */
  trattieni: Promise<void> | null = null;
  trattieniChecklist: Promise<void> | null = null;

  readonly fetch = async (u: string, i?: RequestInit): Promise<Response> => {
    if (!this.rete) throw new TypeError("rete");
    const url = new URL(u);
    const json = (stato: number, corpo: unknown = {}) => new Response(stato === 204 ? null : JSON.stringify(corpo), { status: stato });
    if (url.pathname === "/api/v1/me/agenda") {
      this.log.push("agenda");
      expect(url.searchParams.get("keep")).toBe("true");
      this.noti.push(url.searchParams.get("known_as_of"));
      if (this.statoAgenda !== 200) return json(this.statoAgenda);
      const items = [...this.visite.values()].map((v) => ({ ...v, address: "Via Prova 1", city: v.address.city }));
      const corpo: Agenda = { items, truncated: false, as_of: iso(T0).replace("000Z", `${String(++this.letture).padStart(3, "0")}Z`) };
      const r = json(200, corpo);
      const attesa = this.trattieni;
      this.trattieni = null;
      if (attesa !== null) await attesa;
      return r;
    }
    const aperta = /^\/api\/v1\/me\/visits\/([^/]+)\/detail-opened$/.exec(url.pathname);
    if (aperta) {
      const v = this.visite.get(aperta[1]!);
      this.aperture.push(aperta[1]!);
      if (v?.revision !== (JSON.parse(String(i?.body)) as { revision: string }).revision) return json(409, { code: "visita_cambiata" });
      this.visite.set(v.id, { ...v, modified: false });
      return json(204);
    }
    const una = /^\/api\/v1\/me\/visits\/([^/]+)$/.exec(url.pathname);
    if (una) {
      this.log.push(`visita ${una[1]}`);
      if (this.statoVisita !== 200) return json(this.statoVisita);
      const v = this.visite.get(una[1]!);
      if (v === undefined) return json(404);
      const { coordinates: _c, address_proposal: _p, ...scheda } = v; // come il server: punto e correzione stanno solo nell'agenda
      return json(200, scheda);
    }
    if (url.pathname === "/api/v1/me/checklists/daily") {
      if (this.statoChecklist !== 200) return json(this.statoChecklist);
      if (this.trattieniChecklist !== null) await this.trattieniChecklist;
      const items = ["i1", "i2"].map((id) => ({ item_id: id, equipment_type_id: id, label: `Borsa ${id}`, origins: [], status: this.spunte.get(id) ?? "non_controllato", last_checked_at: null, revision: 1 }));
      return json(200, { service_date: "2026-12-07", checklists: [{ checklist_id: "c1", site_id: "s1", site_name: "Sede", service_date: "2026-12-07", items }] });
    }
    if (url.pathname === "/api/v1/me/sync/commands") {
      this.log.push("invio");
      if (this.statoInvio !== 200) return json(this.statoInvio);
      if (this.handshakeRichiesto) return json(409, { code: "handshake_richiesto" });
      const { commands } = JSON.parse(String(i?.body)) as { commands: Comando[] };
      this.invii.push(commands);
      const results = commands.map((c) => {
        const conflitto = this.conflitti.get(c.type);
        if (conflitto !== undefined) return { client_event_id: c.client_event_id, outcome: "conflict", code: conflitto };
        if (this.applicati.has(c.client_event_id)) return { client_event_id: c.client_event_id, outcome: "duplicate", code: null };
        this.applicati.set(c.client_event_id, c);
        const v = this.visite.get(c.target_id);
        const azione = azioneDi({ tipo: c.type } as Voce);
        if (v && azione) this.visite.set(v.id, { ...v, execution_state: statoDopo(v.execution_state, azione)!, version: v.version + 1 });
        if (c.payload["item_id"]) this.spunte.set(c.payload["item_id"], c.payload["status"]!);
        return { client_event_id: c.client_event_id, outcome: "applied", code: null };
      });
      if (this.perdiRisposta > 0) {
        this.perdiRisposta -= 1;
        throw new TypeError("rete");
      }
      return json(200, { results });
    }
    return json(404);
  };
}

let server: Server;
let archivio: ArchivioMemoria;
let copie: ArchivioCopieMemoria;
let p: ReturnType<typeof portaDiProva>;
let sessione: { attiva: boolean };
let errori: string[];
let n = 0;
/** Quanto il telefono è indietro rispetto al server. */
let sfasamento = 0;

function nuovo(): Lavoro {
  const lavoro: Lavoro = new Lavoro({
    ambito: AMBITO, file: new ArchivioFileMemoria(), nuovoId: () => crypto.randomUUID(),
    coda: new Coda({ archivio, porta: p.porta, ambito: AMBITO, nuovoId: () => `v${++n}`, ora: () => p.stato.sistema, suConferma: (v) => lavoro.confermata(v) }),
    copie,
    trasporto: trasportoHttp("http://x", server.fetch),
    fetch: server.fetch,
    base: "http://x",
    vista: p.porta.vista,
    istanti: p.porta.istanti,
    oraServerStimata: () => p.stato.titolo === null ? null : p.stato.sistema + sfasamento,
    handshakeRiuscito: () => p.stato.handshake,
    ricontrolla: async () => {
      server.log.push("handshake");
      if (!server.rete) return;
      server.handshakeRichiesto = false;
      p.stato.handshake = true;
    },
    suReteAssente: () => {
      p.stato.handshake = false;
    },
    attiva: () => sessione.attiva,
    suErrore: (dove) => errori.push(dove),
  });
  return lavoro;
}
const stato = (l: Lavoro, id: string): StatoEsecuzione => proietta(l.istantanea(), l.istantanea().visite.get(id)!).execution_state;

beforeEach(() => {
  server = new Server();
  server.visite.set("v-a", visita("v-a"));
  server.visite.set("v-b", visita("v-b"));
  archivio = new ArchivioMemoria();
  copie = new ArchivioCopieMemoria();
  p = portaDiProva();
  sessione = { attiva: true };
  errori = [];
  sfasamento = 0;
});

describe("indirizzo sbagliato, senza rete (CA-OPS-012-01, lato telefono)", () => {
  it("si salva, ci si va subito, sopravvive al riavvio e parte una volta sola; se la sede dice di no torna quello di prima", async () => {
    const l = nuovo();
    await l.giro();
    server.rete = false;
    const id = await l.proponiIndirizzo("v-a", { punto: { x: 9.2, y: 45.47, origine: "segno" }, nota: "cancello dietro" });
    await l.invia();
    expect(esitoVoce(l.istantanea(), id)).toEqual({ tipo: "in_attesa" });
    const m = nuovo();
    await m.giro();
    const vista = () => proietta(m.istantanea(), m.istantanea().visite.get("v-a")!);
    expect(vista()).toMatchObject({ inAttesa: 1, execution_state: "da_eseguire", address: { street: "Via Prova", civic: "1" }, address_proposal: { street: null, coordinates: { x: 9.2, y: 45.47 }, state: "in_attesa" } });
    await m.registra("v-a", { azione: "arrivo" }); // la correzione non ferma il lavoro
    server.rete = true;
    server.perdiRisposta = 1;
    await m.giro();
    p.avanza(1_000);
    await m.giro();
    expect(m.istantanea().inAttesa).toHaveLength(0);
    expect([...server.applicati.values()].map((c) => c.type)).toEqual(["address.correction_proposed", "visit.arrival_confirmed"]);
    const proposta = { street: null, civic: null, city: null, coordinates: { x: 9.2, y: 45.47 }, state: "approvata" as const };
    server.visite.set("v-a", { ...server.visite.get("v-a")!, address_proposal: proposta });
    p.avanza(1_000);
    await m.giro();
    expect(vista().address_proposal).toEqual(proposta);
    expect(m.istantanea().inviate.filter((i) => i.voce.tipo === "address.correction_proposed")).toEqual([]);
    const letture = server.log.filter((x) => x === "visita v-a").length;
    p.avanza(1_000);
    await m.giro();
    expect(server.log.filter((x) => x === "visita v-a")).toHaveLength(letture); // la scheda uguale non si riscarica
    server.visite.set("v-a", { ...server.visite.get("v-a")!, address_proposal: null });
    expect(server.applicati.get(id)).toMatchObject({ target_id: "v-a", payload: { east: "9.200000", north: "45.470000", source: "segno", note: "cancello dietro" } });
    p.avanza(1_000);
    await m.giro(); // la sede non la mostra più: rifiutata
    expect(vista().address_proposal ?? null).toBeNull();
    expect(errori).toEqual([]);
  });
  it("respinta dalla sede: non resta come se valesse, e l'operatore lo legge", async () => {
    server.conflitti.set("address.correction_proposed", "non_assegnata");
    const l = nuovo();
    await l.giro();
    const id = await l.proponiIndirizzo("v-a", { testo: { street: "Via Nuova", civic: "2", city: "Città Finta" } });
    await l.invia();
    expect(esitoVoce(l.istantanea(), id)).toEqual({ tipo: "respinta", codice: "non_assegnata" });
    const v = proietta(l.istantanea(), l.istantanea().visite.get("v-a")!);
    expect(v.address_proposal ?? null).toBeNull();
    expect(v.daControllare).toHaveLength(1);
  });
  it("di una visita che non è più sua non si propone nulla", async () => {
    const l = nuovo();
    await l.giro();
    await expect(l.proponiIndirizzo("altrui", { punto: { x: 9, y: 45, origine: "segno" } })).rejects.toBeInstanceOf(NonPossibile);
    expect(l.istantanea().inAttesa).toHaveLength(0);
  });
});

describe("una giornata senza rete (CA-OPS-007-01, CA-ARC-009-01, CA-APP-010-01)", () => {
  it("arrivo, inizio e fine senza rete, app riavviata, invio in ordine con l'ora in cui sono avvenuti, niente doppioni", async () => {
    server.visite.set("v-a", visita("v-a", { instructions: "Suonare due volte" }));
    const l = nuovo();
    await l.giro();
    server.rete = false;
    const ore: string[] = [];
    for (const azione of ["arrivo", "inizio", "fine"] as const) {
      ore.push(iso(p.stato.sistema));
      const id = await l.registra("v-a", { azione });
      await l.invia();
      expect(esitoVoce(l.istantanea(), id)).toEqual({ tipo: "in_attesa" });
      p.avanza(10 * 60_000);
    }
    expect(stato(l, "v-a")).toBe("completata");

    // L'app si riavvia, ancora senza rete: agenda, stato e registrazioni si ritrovano dal telefono.
    const m = nuovo();
    await m.giro();
    const s = m.istantanea();
    expect(s.problema).toBe("rete");
    expect(s.agenda?.dati.items.map((v) => v.id)).toEqual(["v-a", "v-b"]);
    expect(proietta(s, s.visite.get("v-a")!)).toMatchObject({ execution_state: "completata", inAttesa: 3, instructions: "Suonare due volte" });
    expect(proietta(s, { dati: s.agenda!.dati.items[0]!, alle: s.agenda!.alle }).execution_state).toBe("completata");
    await m.registra("v-b", { azione: "arrivo" }); // la prima è chiusa sul telefono: si può arrivare alla seconda

    // Torna la rete, ma la prima risposta si perde: il reinvio usa gli stessi id.
    server.rete = true;
    server.perdiRisposta = 1;
    server.log = [];
    await m.giro();
    expect(server.log[0]).toBe("handshake"); // V4
    await m.giro();
    expect(m.istantanea().inAttesa).toHaveLength(0);
    expect(server.applicati.size).toBe(4);
    expect(server.invii.map((i) => i.map((c) => c.client_event_id))).toEqual([server.invii[0]!.map((c) => c.client_event_id), server.invii[0]!.map((c) => c.client_event_id)]);
    expect(server.invii[0]!.slice(0, 3).map((c) => c.occurred_at)).toEqual(ore);
    expect(server.invii[0]!.map((c) => [c.type, c.target_id])).toEqual([["visit.arrival_confirmed", "v-a"], ["visit.started", "v-a"], ["visit.completed", "v-a"], ["visit.arrival_confirmed", "v-b"]]);
    expect(stato(m, "v-a")).toBe("completata");
    expect(proietta(m.istantanea(), m.istantanea().visite.get("v-a")!).inAttesa).toBe(0);
    expect(errori).toEqual([]);
  });

  it("se il telefono non riesce a salvare, la registrazione non c'è e non si vede come fatta; poi si riprova", async () => {
    const l = nuovo();
    await l.giro();
    const inserisci = archivio.inserisci.bind(archivio);
    archivio.inserisci = () => Promise.reject(new Error("disco pieno"));
    await expect(l.registra("v-a", { azione: "arrivo" })).rejects.toThrow("disco pieno");
    expect(stato(l, "v-a")).toBe("da_eseguire");
    expect(l.istantanea().inAttesa).toHaveLength(0);
    await l.giro();
    expect(server.applicati.size).toBe(0);
    archivio.inserisci = inserisci;
    await l.registra("v-a", { azione: "arrivo" });
    await l.giro();
    expect([...server.applicati.values()].map((c) => c.type)).toEqual(["visit.arrival_confirmed"]);
  });

  it("una conferma resta nota anche se l'app si chiude prima della rilettura e la rete sparisce", async () => {
    const l = nuovo();
    await l.giro();
    await l.registra("v-a", { azione: "arrivo" });
    p.avanza(1_000);
    server.statoAgenda = 500; // inviata, ma i dati non si rileggono
    await l.invia();
    expect(l.istantanea().inAttesa).toHaveLength(0);
    expect(stato(l, "v-a")).toBe("arrivata");
    server.rete = false;
    const m = nuovo();
    await m.avvia();
    expect(stato(m, "v-a")).toBe("arrivata");
    await expect(m.registra("v-a", { azione: "arrivo" })).rejects.toBeInstanceOf(NonPossibile);
  });

  it("una lettura partita prima della conferma non riporta indietro lo stato", async () => {
    const l = nuovo();
    await l.giro();
    p.avanza(1_000);
    let via: () => void = () => {};
    server.trattieni = new Promise((ok) => (via = ok));
    const lettura = l.aggiorna(); // risposta vecchia, ancora in viaggio
    await new Promise((ok) => setTimeout(ok, 0));
    p.avanza(1_000);
    await l.registra("v-a", { azione: "arrivo" });
    const invio = l.invia();
    await new Promise((ok) => setTimeout(ok, 5));
    via();
    await Promise.all([lettura, invio]);
    const s = l.istantanea();
    expect(proietta(s, { dati: s.agenda!.dati.items[0]!, alle: s.agenda!.alle }).execution_state).toBe("arrivata");
    expect(stato(l, "v-a")).toBe("arrivata");
  });

  it("ciò che si registra durante un invio parte nello stesso giro", async () => {
    const l = nuovo();
    await l.giro();
    await l.registra("v-a", { azione: "arrivo" });
    const primo = l.invia();
    await l.registra("v-a", { azione: "inizio" });
    await Promise.all([primo, l.invia()]);
    expect(server.applicati.size).toBe(2);
  });

  it("il server chiede l'handshake: si rifà e l'invio riparte da solo, una volta sola", async () => {
    const l = nuovo();
    await l.giro();
    server.handshakeRichiesto = true;
    await l.registra("v-a", { azione: "arrivo" });
    await l.invia();
    expect(server.applicati.size).toBe(1);
    expect(server.log.filter((x) => x === "handshake")).toHaveLength(1);
  });
});

describe("che cosa si può registrare", () => {
  it("due tocchi rapidi fanno una sola registrazione", async () => {
    const l = nuovo();
    await l.giro();
    const e = await Promise.allSettled([l.registra("v-a", { azione: "arrivo" }), l.registra("v-a", { azione: "arrivo" })]);
    expect(e.map((x) => x.status)).toEqual(["fulfilled", "rejected"]);
    expect(await archivio.elenca()).toHaveLength(1);
  });

  it("una visita alla volta; una aperta dimenticata da tempo non ferma", async () => {
    const l = nuovo();
    await l.giro();
    await l.registra("v-a", { azione: "arrivo" });
    await expect(l.registra("v-b", { azione: "arrivo" })).rejects.toMatchObject({ codice: "altra_visita_aperta" });
    await l.invia();
    server.visite.set("v-a", visita("v-a", { execution_state: "arrivata", version: 3, actions_until: iso(T0 - 1) }));
    const m = nuovo();
    await m.giro();
    expect(altraAperta(m.istantanea(), "v-b", T0)).toBe(false);
  });

  it("a titolo scaduto si vede e si chiude solo la visita aperta; oltre le due ore più nulla; niente si cancella", async () => {
    const l = nuovo();
    await l.giro();
    await l.registra("v-a", { azione: "arrivo" });
    server.rete = false;
    p.avanza(3 * 60_000);
    expect(l.visibilita()).toBe("tutto");
    p.stato.titolo = titolo({ expiresAt: p.stato.sistema });
    expect(l.visibilita()).toBe("solo_aperta");
    await expect(l.registra("v-b", { azione: "non_eseguita", motivo: "altro" })).rejects.toBeInstanceOf(AzioneNegata);
    await l.registra("v-a", { azione: "inizio" });
    p.avanza(2 * ORA + 1);
    expect(l.visibilita()).toBe("nulla");
    await expect(l.registra("v-a", { azione: "fine" })).rejects.toMatchObject({ motivo: "oltre_tetto" });
    expect(await archivio.elenca()).toHaveLength(2);
  });

  it("con il titolo revocato non si vede più nulla, nemmeno ciò che si è appena letto", async () => {
    const l = nuovo();
    await l.giro();
    p.stato.titolo = titolo({ revocato: true });
    expect(l.visibilita()).toBe("nulla");
  });

  it("la nota e il motivo partono; l'accordo e la versione sono quelli visti", async () => {
    const l = nuovo();
    await l.giro();
    await l.registra("v-a", { azione: "non_eseguita", motivo: "altro", nota: "  cancello   chiuso " });
    await l.invia();
    expect(server.invii[0]![0]).toMatchObject({ schema_version: 1, type: "visit.not_performed", observed_version: 1, agreement_revision: 1, payload: { reason: "altro", note: "cancello chiuso" } });
  });
});

describe("registrazioni non accettate", () => {
  it("restano finché non si leggono, lo stato torna quello della sede, e non bloccano la visita dopo", async () => {
    const l = nuovo();
    await l.giro();
    await l.registra("v-a", { azione: "arrivo" });
    await l.registra("v-a", { azione: "inizio" });
    server.conflitti.set("visit.completed", "ora_non_valida");
    const id = await l.registra("v-a", { azione: "fine" });
    await l.invia();
    expect(esitoVoce(l.istantanea(), id)).toEqual({ tipo: "respinta", codice: "ora_non_valida" });
    expect(stato(l, "v-a")).toBe("in_corso");
    expect(proietta(l.istantanea(), l.istantanea().visite.get("v-a")!).daControllare.map((v) => v.id)).toEqual([id]);
    // chiusa dal telefono, da controllare in ufficio: si può andare avanti, prima e dopo «Ho capito»
    expect(altraAperta(l.istantanea(), "v-b", T0)).toBe(false);
    await l.hoCapito(id);
    expect(l.istantanea().daControllare).toHaveLength(0);
    expect(esitoVoce(l.istantanea(), id)).toEqual({ tipo: "respinta", codice: "ora_non_valida" }); // mai «fatto»
    expect(await archivio.elenca()).toHaveLength(0);
    const m = nuovo();
    await m.avvia();
    expect(altraAperta(m.istantanea(), "v-b", T0)).toBe(false);
  });
});

describe("dopo una revoca, una cancellazione o un'attesa", () => {
  it("rimaste sul telefono a una cancellazione: con il nuovo accesso arrivano in sede segnate, e l'operatore lo legge", async () => {
    const l = nuovo();
    await l.giro();
    await l.registra("v-a", { azione: "arrivo" });
    await l.coda.marcaDaVerificare();
    p.stato.titolo = null; // cancellato: nessun titolo, non parte niente
    const m = nuovo();
    await m.giro();
    expect(server.invii).toEqual([]);
    p.stato.titolo = titolo();
    server.conflitti.set("visit.arrival_confirmed", "telefono_revocato");
    await m.giro();
    expect(server.invii.map((i) => i.map((c) => c.to_review))).toEqual([[true]]);
    expect(m.istantanea().daVerificare).toHaveLength(0);
    expect(m.istantanea().daControllare.map((v) => v.motivo)).toEqual(["conflitto: telefono_revocato"]);
    expect(await m.coda.nonInviate()).toBe(0); // si può uscire
    server.conflitti.clear();
    await m.registra("v-a", { azione: "arrivo" }); // e la visita si può riprendere
    await m.invia();
    expect(server.invii.at(-1)!.map((c) => c.to_review)).toEqual([undefined]);
  });

  it("ciò che si registra durante la rilettura parte subito, senza aspettare il giro dopo", async () => {
    const l = nuovo();
    await l.giro();
    let via: () => void = () => {};
    server.trattieniChecklist = new Promise((ok) => (via = ok));
    await l.registra("v-a", { azione: "arrivo" });
    const primo = l.invia();
    await new Promise((ok) => setTimeout(ok, 5)); // inviata: adesso si rilegge
    expect(server.applicati.size).toBe(1);
    await l.registra("v-a", { azione: "inizio" });
    const secondo = l.invia();
    await new Promise((ok) => setTimeout(ok, 5));
    expect(server.applicati.size).toBe(2);
    via();
    await Promise.all([primo, secondo]);
    expect(l.istantanea().inAttesa).toHaveLength(0);
  });

  it("«Provare adesso» non aspetta il prossimo tentativo", async () => {
    const l = nuovo();
    await l.giro();
    await l.registra("v-a", { azione: "arrivo" });
    server.perdiRisposta = 1;
    await l.invia();
    p.stato.handshake = true; // il controllo dell'accesso è già riuscito: resta solo l'attesa
    await l.giro();
    expect(l.istantanea().inAttesa).toHaveLength(1);
    await l.giro(true);
    expect(l.istantanea().inAttesa).toHaveLength(0);
  });

  it("una sede arrivata dopo l'ultimo controllo fa chiedere un titolo nuovo, una volta sola", async () => {
    const l = nuovo();
    await l.giro();
    expect(server.log).not.toContain("handshake");
    server.visite.set("v-c", visita("v-c", { site_id: "s-2" }));
    await l.giro();
    await l.giro();
    expect(server.log.filter((x) => x === "handshake")).toHaveLength(1);
  });

  it("se la sessione cambia mentre arriva la conferma, la registrazione resta in coda", async () => {
    const l = nuovo();
    await l.giro();
    await l.registra("v-a", { azione: "arrivo" });
    sessione.attiva = false;
    const [v] = await archivio.elenca();
    await expect(l.confermata(v!)).rejects.toThrow();
    expect(await archivio.elenca()).toHaveLength(1);
  });

  it("ora del telefono riportata indietro: le letture nuove valgono e una conferma resta visibile, anche dopo un riavvio", async () => {
    const l = nuovo();
    await l.giro();
    p.stato.sistema -= 30 * 60_000;
    p.stato.titolo = titolo({ ricevutoSistema: p.stato.sistema, serverTime: p.stato.sistema }); // il controllo dell'accesso è stato rifatto
    for (const x of [nuovo(), l]) {
      await x.avvia();
      server.visite.set("v-a", visita("v-a", { revision: `r-${n}`, equipment: [`nuova ${n}`] }));
      p.avanza(1);
      expect(await x.leggi("v-a")).toBe("ok");
      expect(x.istantanea().visite.get("v-a")!.dati.equipment).toEqual([`nuova ${n}`]);
      n += 1;
    }
    server.statoAgenda = 500;
    await l.registra("v-a", { azione: "arrivo" });
    p.avanza(1);
    await l.invia();
    expect(stato(l, "v-a")).toBe("arrivata");
  });

  it("ora del telefono corretta in avanti: prima di tutto si richiede l'ora al server", async () => {
    const l = nuovo();
    await l.giro();
    p.stato.sistema += 10 * 60_000; // solo l'orologio, non il tempo passato
    server.log = [];
    await l.giro();
    expect(server.log[0]).toBe("handshake");
  });

  it("dati appena letti: vale l'orologio che è andato più avanti", async () => {
    const l = nuovo();
    await l.giro();
    p.stato.titolo = null;
    expect(l.visibilita()).toBe("tutto");
    p.stato.sistema += 3 * 60_000; // telefono in riposo: il tempo monotono è rimasto fermo
    expect(l.visibilita()).toBe("nulla");
  });
});

describe("copia locale", () => {
  it("una visita dei giorni passati aperta sullo schermo non sparisce al giro dopo, e non resta nella copia", async () => {
    const l = nuovo();
    await l.giro();
    const vecchia = visita("v-vecchia", { service_date: "2026-12-02" });
    server.visite.set(vecchia.id, vecchia);
    await l.leggi(vecchia.id);
    server.visite.delete(vecchia.id); // l'agenda di questi giorni non la contiene
    await l.giro();
    expect(l.istantanea().visite.has(vecchia.id)).toBe(true);
    expect([...copie.righe.keys()].some((k) => k.includes(vecchia.id))).toBe(false);
  });

  it("agenda che non risponde bene: la checklist si legge lo stesso; se è lei a non andare lo si sa", async () => {
    server.statoAgenda = 500;
    const l = nuovo();
    await l.giro();
    expect(l.istantanea()).toMatchObject({ problema: "errore", problemaChecklist: null });
    expect(l.istantanea().checklist?.dati.checklists).toHaveLength(1);
    server.statoAgenda = 200;
    server.statoChecklist = 503;
    await l.giro();
    expect(l.istantanea()).toMatchObject({ problema: null, problemaChecklist: "errore" });
    server.rete = false;
    await l.giro();
    expect(l.istantanea()).toMatchObject({ problema: "rete", problemaChecklist: "rete" });
  });

  it("una visita tolta sparisce anche dal telefono; se ha registrazioni in attesa resta fino all'esito", async () => {
    const l = nuovo();
    await l.giro();
    server.rete = false;
    await l.registra("v-a", { azione: "arrivo" });
    server.rete = true;
    server.visite.clear();
    p.stato.handshake = false;
    server.perdiRisposta = 1;
    server.conflitti.set("visit.arrival_confirmed", "non_assegnata");
    await l.giro();
    expect([...l.istantanea().visite.keys()]).toEqual(["v-a"]);
    expect([...copie.righe.values()].filter((r) => r.copia.tipo === "visita").map((r) => r.copia.chiave)).toEqual(["v-a"]);
    await l.giro();
    await l.giro();
    expect(l.istantanea().visite.size).toBe(0);
    expect(l.istantanea().daControllare).toHaveLength(1);
    expect([...copie.righe.values()].filter((r) => r.copia.tipo === "visita")).toEqual([]);
  });

  it("si rileggono solo le visite cambiate", async () => {
    const l = nuovo();
    await l.giro();
    server.log = [];
    server.visite.set("v-b", visita("v-b", { revision: "r2", modified: true }));
    await l.giro();
    expect(server.log).toEqual(["agenda", "visita v-b"]);
  });

  it("permesso tolto: i dati si cancellano dal telefono, le registrazioni no", async () => {
    const l = nuovo();
    await l.giro();
    server.rete = false;
    await l.registra("v-a", { azione: "arrivo" });
    const inviata = (await archivio.elenca())[0]!;
    await l.confermata({ ...inviata, id: "gia-inviata" }); // può contenere una nota
    server.rete = true;
    p.stato.handshake = true;
    server.statoAgenda = 403;
    await l.aggiorna();
    // la checklist è un altro permesso: resta finché non è negata anche lei
    expect(l.istantanea()).toMatchObject({ agenda: null, problema: "negato", problemaChecklist: null });
    expect(l.istantanea().checklist).not.toBeNull();
    expect([...copie.righe.keys()]).toHaveLength(1);
    server.statoChecklist = 403;
    await l.aggiorna();
    expect(l.istantanea()).toMatchObject({ checklist: null, problemaChecklist: "negato" });
    expect(l.visibilita()).toBe("tutto"); // il titolo è valido, ma non c'è niente da mostrare
    expect(copie.righe.size).toBe(0);
    expect(await archivio.elenca()).toHaveLength(1);
  });

  it("se la sessione finisce durante una lettura non si scrive niente", async () => {
    const l = nuovo();
    let via: () => void = () => {};
    server.trattieni = new Promise((ok) => (via = ok));
    const giro = l.giro();
    await new Promise((ok) => setTimeout(ok, 5));
    sessione.attiva = false;
    via();
    await giro;
    expect(copie.righe.size).toBe(0);
    expect(l.istantanea().agenda).toBeNull();
  });

  it("se la sessione finisce durante la scrittura la riga si toglie", async () => {
    const vera = copie.salva.bind(copie);
    copie.salva = async (a, c) => {
      await vera(a, c);
      sessione.attiva = false;
    };
    await nuovo().giro();
    expect(copie.righe.size).toBe(0);
  });

  it("all'avvio le copie di un altro account si tolgono", async () => {
    await copie.salva({ tenantId: "t-1", accountId: "a-2" }, { tipo: "visita", chiave: "x", dati: "{}", letta: 1 });
    await nuovo().avvia();
    expect(copie.righe.size).toBe(0);
  });

  it("se la copia non si legge si lavora lo stesso con la rete, e l'errore si segnala", async () => {
    copie.leggi = async () => {
      throw new Error("disco");
    };
    const l = nuovo();
    await l.giro();
    expect(l.istantanea().agenda?.dati.items).toHaveLength(2);
    expect(errori).toEqual(["copia_lettura"]);
  });

  it("tabella vera: una riga per chiave, divisa per account; la coda sopravvive alla migrazione 6", async () => {
    const d = new DatabaseSync(":memory:");
    for (const sql of MIGRAZIONI.slice(0, 5)) d.exec(sql);
    d.exec("INSERT INTO coda_sync (id, tipo, dati, creata, prossimo_tentativo, stato, tenant_id, account_id) VALUES ('a','prova','{}',1,1,'in_attesa','t-1','a-1')");
    d.exec(MIGRAZIONI[5]!);
    expect(d.prepare("SELECT id FROM coda_sync").all()).toEqual([{ id: "a" }]);
    const db = {
      getAllAsync: async (q: string, x: never[]) => d.prepare(q).all(...x).map((r) => ({ ...r })),
      runAsync: async (q: string, x: never[] = []) => d.prepare(q).run(...x),
    } as unknown as SQLiteDatabase;
    const a = new ArchivioCopieSqlite(db);
    const altro = { tenantId: "t-1", accountId: "a-2" };
    await a.salva(AMBITO, { tipo: "visita", chiave: "v", dati: "1", letta: 1 });
    await a.salva(AMBITO, { tipo: "visita", chiave: "v", dati: "2", letta: 2 });
    await a.salva(altro, { tipo: "visita", chiave: "v", dati: "3", letta: 3 });
    expect(await a.leggi(AMBITO)).toEqual([{ tipo: "visita", chiave: "v", dati: "2", letta: 2 }]);
    await a.tieniSolo(AMBITO);
    expect(await a.leggi(altro)).toEqual([]);
    await a.rimuovi(AMBITO, "visita", "v");
    expect(await a.leggi(AMBITO)).toEqual([]);
    await a.salva(altro, { tipo: "agenda", chiave: "corrente", dati: "{}", letta: 3 });
    await a.cancellaTutto();
    expect(d.prepare("SELECT count(*) AS n FROM copia_locale").get()).toEqual({ n: 0 });
    d.close();
  });
});

describe("visita modificata (CA-APP-009-01)", () => {
  it("il segno sparisce quando la si apre, anche senza rete; la sede lo sa alla riconnessione", async () => {
    server.visite.set("v-a", visita("v-a", { revision: "r2", modified: true }));
    const l = nuovo();
    await l.giro();
    const vista = (x: Lavoro) => proietta(x.istantanea(), x.istantanea().visite.get("v-a")!);
    expect(vista(l).modified).toBe(true);
    server.rete = false;
    await l.vista("v-a", "r2");
    expect(vista(l).modified).toBe(false);
    const m = nuovo();
    await m.avvia();
    expect(vista(m).modified).toBe(false);
    server.rete = true;
    await m.giro();
    await m.giro();
    expect(server.aperture).toEqual(["v-a"]);
    expect(server.visite.get("v-a")!.modified).toBe(false);
    expect(m.istantanea().aperte.size).toBe(0);
  });

  it("se cambia ancora, torna «Modificata»", async () => {
    server.visite.set("v-a", visita("v-a", { revision: "r2", modified: true }));
    const l = nuovo();
    await l.giro();
    await l.vista("v-a", "r2");
    server.visite.set("v-a", visita("v-a", { revision: "r3", modified: true }));
    await l.giro();
    expect(proietta(l.istantanea(), l.istantanea().visite.get("v-a")!).modified).toBe(true);
  });
});

describe("che cosa è arrivato al telefono (CA-COM-001-01, DEC-160)", () => {
  const dette = () => server.noti.map((x) => (x === null ? null : Number(x.slice(20, 23))));
  it("alla lettura dopo dice l'ultima agenda salvata, uguale a com'è arrivata; dopo un riavvio ricomincia", async () => {
    const l = nuovo();
    await l.giro();
    await l.giro();
    await l.giro();
    expect(dette()).toEqual([null, 1, 2]);
    await nuovo().giro();
    expect(dette()).toEqual([null, 1, 2, null]);
  });
  it("non dice arrivato ciò che non ha salvato: archivio che non scrive, scheda non letta, risposta persa", async () => {
    const l = nuovo();
    const salva = copie.salva.bind(copie);
    copie.salva = async () => Promise.reject(new Error("disco pieno"));
    await l.giro();
    copie.salva = salva;
    server.visite.set("v-c", visita("v-c"));
    server.statoVisita = 500;
    await l.giro();
    server.statoVisita = 200;
    await l.giro();
    server.rete = false;
    await l.giro();
    server.rete = true;
    await l.giro();
    expect(dette()).toEqual([null, null, null, 3]);
  });
  it("agenda salvata ma una scheda no: non la dà per arrivata", async () => {
    const l = nuovo();
    const salva = copie.salva.bind(copie);
    copie.salva = async (a, c) => (c.tipo === "visita" ? Promise.reject(new Error("disco pieno")) : salva(a, c));
    await l.giro();
    await l.giro();
    copie.salva = salva;
    await l.giro(); // rilegge la scheda e la salva
    await l.giro();
    expect(dette()).toEqual([null, null, null, 3]);
  });
  it("con registrazioni ancora da mandare non conferma: la sede le deve ricevere prima di far cominciare altri", async () => {
    const l = nuovo();
    await l.giro();
    await l.registra("v-a", { azione: "arrivo" });
    server.statoInvio = 500;
    await l.giro();
    server.statoInvio = 200;
    await l.giro(true);
    await l.giro(true);
    const d = dette();
    expect(d.slice(0, 2)).toEqual([null, null]);
    expect(d.at(-1)).not.toBeNull();
  });
});

describe("visita passata da un'altra squadra (CON-02, CA-COM-002-01, DEC-159)", () => {
  it("finché la sede non ha avvisato chi l'aveva non si comincia, nemmeno senza rete; poi sì", async () => {
    server.visite.set("v-a", visita("v-a", { assignment_execution_state: "in_attesa_comunicazione" }));
    const l = nuovo();
    await l.giro();
    server.rete = false;
    await expect(l.registra("v-a", { azione: "arrivo" })).rejects.toBeInstanceOf(NonPossibile);
    await expect(l.registra("v-a", { azione: "non_eseguita", motivo: "paziente_assente" })).rejects.toBeInstanceOf(NonPossibile);
    server.rete = true;
    server.visite.set("v-a", visita("v-a", { assignment_execution_state: "eseguibile" })); // cambia solo questo
    await l.giro();
    await l.registra("v-a", { azione: "arrivo" });
    expect(stato(l, "v-a")).toBe("arrivata");
  });
});

describe("blocco arrivato con l'agenda ma scheda non riletta (DEC-159)", () => {
  it("non si comincia: vale quello che dice l'agenda", async () => {
    server.visite.set("v-a", visita("v-a", { assignment_execution_state: "eseguibile" }));
    const l = nuovo();
    await l.giro();
    p.avanza(1_000);
    server.visite.set("v-a", visita("v-a", { assignment_execution_state: "in_attesa_comunicazione" }));
    server.statoVisita = 500;
    await l.giro(true);
    server.rete = false;
    await expect(l.registra("v-a", { azione: "arrivo" })).rejects.toBeInstanceOf(NonPossibile);
  });
});

describe("riaperta o corretta dalla sede (CA-HUB-021-01, CA-HUB-022-01)", () => {
  const vera = (x: Partial<NonNullable<Visita["execution"]>> = {}) => ({ arrived_at: iso(T0), started_at: iso(T0), ended_at: iso(T0 + 60_000), closed_at: iso(T0 + 60_000), reason_code: null, revision: 3, corrected: false, reopened_at: null, ...x });
  it("una correzione degli orari si vede anche se lo stato resta lo stesso", async () => {
    server.visite.set("v-a", visita("v-a", { execution_state: "completata", execution: vera() }));
    const l = nuovo();
    await l.giro();
    server.visite.set("v-a", visita("v-a", { execution_state: "completata", execution: vera({ ended_at: iso(T0 + 120_000), revision: 4, corrected: true }) }));
    await l.giro();
    expect(l.istantanea().visite.get("v-a")!.dati.execution?.ended_at).toBe(iso(T0 + 120_000));
  });
  it("una fine salvata prima della riapertura non la richiude; una nuova sì", async () => {
    const aperta = vera({ ended_at: null, closed_at: null });
    server.visite.set("v-a", visita("v-a", { execution_state: "in_corso", execution: aperta }));
    const l = nuovo();
    await l.giro();
    server.rete = false;
    await l.registra("v-a", { azione: "fine" });
    expect(stato(l, "v-a")).toBe("completata");
    // la sede l'aveva già chiusa da un altro telefono e poi riaperta
    server.rete = true;
    server.statoInvio = 503;
    p.avanza(60_000);
    server.visite.set("v-a", visita("v-a", { execution_state: "in_corso", execution: { ...aperta, revision: 5, reopened_at: iso(p.stato.sistema) } }));
    await l.giro();
    expect(stato(l, "v-a")).toBe("in_corso");
    p.avanza(60_000);
    await l.registra("v-a", { azione: "fine" });
    expect(stato(l, "v-a")).toBe("completata");
  });
});

describe("checklist senza rete (DEC-151)", () => {
  it("la spunta si vede subito, resta segnata in attesa e parte da sola; vale l'ultima", async () => {
    const l = nuovo();
    await l.giro();
    server.rete = false;
    await l.spunta("c1", { item_id: "i1" }, "non_disponibile");
    p.avanza(1_000);
    await l.spunta("c1", { item_id: "i1" }, "disponibile");
    const v = proiettaChecklist(l.istantanea(), l.istantanea().checklist!);
    expect(v.checklists[0]!.items.map((i) => i.status)).toEqual(["disponibile", "non_controllato"]);
    expect([...v.inAttesa]).toEqual(["i1"]);
    server.rete = true;
    await l.giro();
    expect(server.spunte.get("i1")).toBe("disponibile");
    const dopo = proiettaChecklist(l.istantanea(), l.istantanea().checklist!);
    expect(dopo.checklists[0]!.items[0]!.status).toBe("disponibile");
    expect(dopo.inAttesa.size).toBe(0);
  });
});

describe("l'ora di una registrazione", () => {
  it("è quella del server stimata, non quella del telefono; se la stima torna indietro l'ordine resta", async () => {
    const l = nuovo();
    await l.giro();
    server.rete = false;
    sfasamento = 10 * 60_000;
    await l.spunta("c1", { item_id: "i1" }, "disponibile");
    await l.registra("v-a", { azione: "arrivo" });
    sfasamento = 9 * 60_000; // un nuovo controllo ha corretto la stima di un minuto
    await l.registra("v-a", { azione: "inizio" });
    const ore = (await archivio.elenca()).map((v) => (JSON.parse(v.dati) as { occurred_at: string }).occurred_at);
    expect(ore).toEqual(Array(3).fill(iso(p.stato.sistema + 10 * 60_000)));
  });
});

describe("errori che non si nascondono", () => {
  it("salvata ma coda non riletta: vale come salvata, una volta sola, e parte al giro dopo", async () => {
    const l = nuovo();
    await l.giro();
    const vera = archivio.elenca.bind(archivio);
    let guasti = 3; // le tre letture di `rileggiCoda`
    archivio.elenca = async () => {
      if ((await vera()).length > 0 && guasti-- > 0) throw new Error("SQLITE_BUSY");
      return vera();
    };
    const id = await l.registra("v-a", { azione: "arrivo" });
    expect(errori).toEqual(["coda_lettura"]);
    expect(l.istantanea().inAttesa.map((v) => v.id)).toEqual([id]);
    await expect(l.registra("v-a", { azione: "arrivo" })).rejects.toBeInstanceOf(NonPossibile);
    await l.giro();
    expect(server.applicati.size).toBe(1);
  });

  it("un errore di lettura all'avvio non ferma l'app fino al riavvio", async () => {
    const vera = archivio.elenca.bind(archivio);
    archivio.elenca = async () => {
      throw new Error("SQLITE_BUSY");
    };
    const l = nuovo();
    await l.giro();
    expect(errori).toEqual(["coda_lettura"]);
    archivio.elenca = vera;
    await l.giro();
    expect(l.istantanea()).toMatchObject({ pronta: true, problema: null });
  });

  it("il server risponde con un errore: si segnala e non si chiama «senza rete»", async () => {
    const l = nuovo();
    await l.giro();
    await l.registra("v-a", { azione: "arrivo" });
    server.statoInvio = 500;
    await l.giro();
    expect(l.istantanea()).toMatchObject({ invioFallito: true, problema: null });
    expect(errori).toEqual(["invio"]);
    server.statoInvio = 200;
    await l.giro(true);
    expect(l.istantanea()).toMatchObject({ invioFallito: false, inAttesa: [] });
  });

  it("una voce rovinata si mette da parte e le altre partono", async () => {
    const l = nuovo();
    await l.giro();
    await l.registra("v-a", { azione: "arrivo" });
    const [v] = await archivio.elenca();
    await archivio.aggiorna({ ...v!, dati: "{" });
    await l.spunta("c1", { item_id: "i1" }, "disponibile");
    await l.invia();
    expect(server.applicati.size).toBe(1);
    expect(l.istantanea().daControllare.map((x) => x.id)).toEqual([v!.id]);
  });

  it("agenda nuova ma scheda non arrivata: si dice di quando sono i dati", async () => {
    const l = nuovo();
    await l.giro();
    expect(schedaVecchia(l.istantanea(), "v-a")).toBeNull();
    server.visite.set("v-a", visita("v-a", { revision: "r2" }));
    server.statoVisita = 500;
    const lette = p.stato.sistema;
    p.avanza(60_000);
    await l.giro();
    expect(l.istantanea().problema).toBe("errore");
    expect(schedaVecchia(l.istantanea(), "v-a")).toBe(lette);
    server.statoVisita = 200;
    await l.giro();
    expect(schedaVecchia(l.istantanea(), "v-a")).toBeNull();
  });

  it("un orario previsto ricalcolato da solo aggiorna anche la scheda salvata", async () => {
    const l = nuovo();
    await l.giro();
    const delay = { expected_start: iso(T0 + 1_200_000), expected_end: iso(T0 + 3_000_000), state: "orario_mancato" as const, return_to_site_possible: true };
    server.visite.set("v-a", visita("v-a", { delay })); // stessa versione della visita
    server.statoVisita = 500;
    p.avanza(60_000);
    await l.giro();
    expect(schedaVecchia(l.istantanea(), "v-a")).not.toBeNull();
    server.statoVisita = 200;
    await l.giro();
    expect(l.istantanea().visite.get("v-a")!.dati.delay).toEqual(delay);
    expect(schedaVecchia(l.istantanea(), "v-a")).toBeNull();
  });
});

describe("limite di tempo su ogni chiamata della sessione", () => {
  it("una rete che non risponde mai diventa un errore, e la richiesta si ferma", async () => {
    let segnale: AbortSignal | null | undefined;
    const muta = conLimite((_u, i) => ((segnale = i?.signal), new Promise<Response>(() => {})), () => 10);
    await expect(muta(new Request("http://x/a"))).rejects.toThrow("in tempo");
    expect(segnale?.aborted).toBe(true);
    const c = new AbortController();
    const altra = conLimite((_u, i) => new Promise<Response>((_, no) => i?.signal?.addEventListener("abort", () => no(new Error("fermata")))), () => 10_000);
    const r = altra("http://x/b", { signal: c.signal });
    c.abort();
    await expect(r).rejects.toThrow("fermata");
  });
});

describe("trasporto", () => {
  const voce = (id: string, tipo = "visit.started") => ({ id, tipo, creata: 1, daVerificare: false, dati: { target_id: "v", occurred_at: iso(T0), payload: {} } });
  it("un comando che il server non sa leggere si trova da solo e non ferma gli altri", async () => {
    const f = async (_u: string, i?: RequestInit) => {
      const { commands } = JSON.parse(String(i?.body)) as { commands: Comando[] };
      if (commands.some((c) => c.client_event_id === "b")) return new Response("{}", { status: 422 });
      return new Response(JSON.stringify({ results: commands.map((c) => ({ client_event_id: c.client_event_id, outcome: "applied", code: null })) }));
    };
    expect(await trasportoHttp("http://x", f).invia([voce("a"), voce("b"), voce("c")])).toEqual([
      { id: "a", esito: "applicato" }, { id: "b", esito: "rifiutato", motivo: "comando_non_valido" }, { id: "c", esito: "applicato" },
    ]);
  });
  it("riprovabile, in attesa di un'altra o sconosciuto: si ritenta", async () => {
    const f = async () => new Response(JSON.stringify({ results: ["retryable", "dependency_pending", "boh"].map((outcome, k) => ({ client_event_id: `${k}`, outcome, code: null })) }));
    expect(await trasportoHttp("http://x", f).invia([voce("0"), voce("1"), voce("2")])).toEqual([{ id: "1", esito: "attesa", motivo: "sconosciuto" }]);
  });
  it("le voci di prova delle versioni vecchie non partono; errori del server e handshake sono distinti", async () => {
    let chiamate = 0;
    const f = async () => (chiamate++, new Response(JSON.stringify({ code: "handshake_richiesto" }), { status: 409 }));
    const t = trasportoHttp("http://x", f);
    expect(await t.invia([voce("a", "prova")])).toEqual([{ id: "a", esito: "rifiutato", motivo: "tipo_non_supportato" }]);
    expect(chiamate).toBe(0);
    await expect(t.invia([voce("a")])).rejects.toBeInstanceOf(HandshakeRichiesto);
    await expect(trasportoHttp("http://x", async () => new Response("{}", { status: 503 })).invia([voce("a")])).rejects.toThrow("503");
  });
});
