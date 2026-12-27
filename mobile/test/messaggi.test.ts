/**
 * Messaggi con l'ufficio dal telefono (W-CHT-001, W-CHT-002, W-CHT-014, W-CHT-019, W-CHT-004; DEC-174, DEC-175): coda, copia locale
 * e invio veri; server finto che assegna i numeri e riconosce i doppioni, come quello vero. Dati sintetici.
 */
import { beforeEach, describe, expect, it } from "vitest";

import { ArchivioFileMemoria } from "../src/file/file-pura";
import { ArchivioCopieMemoria } from "../src/lavoro/copia-pura";
import { chatDaLeggere, daLeggereCon, Lavoro, messaggiCon, NonPossibile } from "../src/lavoro/lavoro-pura";
import {
  chiLegge, comeParte, daConservare, quandoRiga, testoPulito, testoStato, testoUrgenza, unisci, urgenzeAperte, validaChat, validaPagina, type Chat, type Conversazione, type Destinatario, type MessaggioChat, type Pagina, type Riga, type Urgenza,
} from "../src/messaggi/messaggi-pura";
import { ArchivioMemoria, AzioneNegata, Coda } from "../src/sync/coda";
import { trasportoHttp } from "../src/sync/trasporto";
import { portaDiProva, T0 } from "./aiuti-porta";

const AMBITO = { tenantId: "t-1", accountId: "a-1" };
const iso = (ms: number) => new Date(ms).toISOString();
const SEDE: Destinatario = { tipo: "sede" };
const ANNA: Destinatario = { tipo: "individuale", id: "u-anna", nome: "Anna Ufficio" };

const APERTA: Urgenza = { state: "in_attesa", assigned_name: null, outcome: null };

interface Comando { client_event_id: string; type: string; target_id: string; occurred_at: string; payload: Record<string, string>; to_review?: boolean }
interface Tenuta { id: string; sede: string; con: string | null; messaggi: MessaggioChat[]; letto: number }

class Server {
  rete = true;
  stato = 200;
  sede = "s-1";
  tutte: Tenuta[] = [];
  letture: { id: string; fino: number }[] = [];
  pagine: string[] = [];
  invii: Comando[] = [];
  rifiuta: string | null = null;
  perdiRisposta = false;
  statoPagine = 200;
  elenchi = 0;
  /** I casi che l'elenco porta con sé, per id del messaggio. */
  urgenze = new Map<string, Urgenza>();
  vecchia = false;
  adesso = () => T0;

  di(sede: string, con: string | null): Tenuta {
    let c = this.tutte.find((x) => x.sede === sede && x.con === con);
    if (c === undefined) this.tutte.push((c = { id: `c-${this.tutte.length + 1}`, sede, con, messaggi: [], letto: 0 }));
    return c;
  }
  ufficio(testo: string, con: string | null = null): void {
    this.metti(this.di("s-1", con), { author_side: "ufficio", author_name: "Anna Ufficio", mine: false, body: testo, client_message_id: null, written_at: iso(this.adesso()) });
  }
  metti(c: Tenuta, m: Omit<MessaggioChat, "id" | "sequence" | "sent_at">): void {
    const sequence = c.messaggi.length + 1;
    c.messaggi.push({ ...m, id: `${c.id}-${sequence}`, sequence, sent_at: iso(this.adesso()) });
  }

  readonly fetch = async (u: string, i?: RequestInit): Promise<Response> => {
    if (!this.rete) throw new TypeError("rete");
    const url = new URL(u);
    const json = (stato: number, corpo: unknown = {}) => new Response(stato === 204 ? null : JSON.stringify(corpo), { status: stato });
    if (url.pathname === "/api/v1/me/agenda") return json(200, { items: [], truncated: false, as_of: iso(T0) });
    if (url.pathname === "/api/v1/me/conversations") {
      this.elenchi += 1;
      if (this.stato !== 200) return json(this.stato);
      const items = this.tutte.filter((c) => c.sede === this.sede && c.messaggi.length > 0).map((c): Conversazione => {
        const x = c.messaggi.at(-1)!;
        return {
          id: c.id, kind: c.con === null ? "sede" : "individuale", site_id: c.sede, office_account_id: c.con, office_name: c.con === null ? null : "Anna Ufficio", last_sequence: x.sequence, read_sequence: c.letto,
          unread_count: c.messaggi.filter((m) => m.sequence > c.letto && m.author_side === "ufficio").length, last_message: { author_side: x.author_side, author_name: x.author_name, preview: x.body, sent_at: x.sent_at }, can_write: true,
          ...(this.vecchia ? {} : { urgent_cases: [...this.urgenze].map(([message_id, u]) => ({ message_id, ...u })) }),
        };
      });
      return json(200, { site: { site_id: this.sede, site_name: `Sede ${this.sede}`, timezone: "Europe/Rome" }, site_channel: true, items, people: [{ account_id: "u-anna", name: "Anna Ufficio" }], unread_count: 0, as_of: iso(T0) } satisfies Chat);
    }
    const m = /^\/api\/v1\/me\/conversations\/([^/]+)\/(messages|read-cursor)$/.exec(url.pathname);
    if (m) {
      const c = this.tutte.find((x) => x.id === m[1] && x.sede === this.sede);
      if (c === undefined) return json(404);
      if (m[2] === "read-cursor") {
        const fino = (JSON.parse(String(i?.body)) as { last_seen_sequence: number }).last_seen_sequence;
        this.letture.push({ id: c.id, fino });
        c.letto = Math.max(c.letto, fino);
        return json(204);
      }
      this.pagine.push(c.id);
      if (this.statoPagine !== 200) return json(this.statoPagine);
      const visti = c.messaggi.filter((x) => x.sequence < Number(url.searchParams.get("before") ?? Infinity));
      return json(200, { items: visti.slice(-50), has_more: visti.length > 50 } satisfies Pagina);
    }
    if (url.pathname === "/api/v1/me/sync/commands") {
      const { commands } = JSON.parse(String(i?.body)) as { commands: Comando[] };
      this.invii.push(...commands);
      const results = commands.map((c) => {
        const no = c.to_review ? "telefono_revocato" : (this.rifiuta ?? (c.payload["site_id"] === this.sede ? null : "conversazione_non_disponibile"));
        if (no !== null) return { client_event_id: c.client_event_id, outcome: "rejected", code: no };
        const dove = this.di(c.payload["site_id"]!, c.payload["kind"] === "sede" ? null : c.target_id);
        if (dove.messaggi.some((x) => x.client_message_id === c.client_event_id)) return { client_event_id: c.client_event_id, outcome: "duplicate", code: null };
        this.metti(dove, { author_side: "operatore", author_name: "Ada Finta", mine: true, body: c.payload["body"]!, client_message_id: c.client_event_id, written_at: c.occurred_at, urgent: c.payload["urgent"] === "true" ? APERTA : null });
        if (c.payload["urgent"] === "true") this.urgenze.set(dove.messaggi.at(-1)!.id, APERTA);
        return { client_event_id: c.client_event_id, outcome: "applied", code: null };
      });
      if (this.perdiRisposta) {
        this.perdiRisposta = false;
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
let attiva: boolean;
let errori: string[];
let n = 0;

function nuovo(): Lavoro {
  const lavoro: Lavoro = new Lavoro({
    ambito: AMBITO, file: new ArchivioFileMemoria(), nuovoId: () => crypto.randomUUID(),
    coda: new Coda({ archivio, porta: p.porta, ambito: AMBITO, nuovoId: () => `v${++n}`, ora: () => p.stato.sistema, suConferma: (v) => lavoro.confermata(v) }),
    copie, trasporto: trasportoHttp("http://x", server.fetch), fetch: server.fetch, base: "http://x", vista: p.porta.vista, istanti: p.porta.istanti, oraServerStimata: () => p.stato.sistema,
    handshakeRiuscito: () => p.stato.handshake,
    ricontrolla: async () => { p.stato.handshake = server.rete; },
    suReteAssente: () => { p.stato.handshake = false; },
    attiva: () => attiva, suErrore: (dove) => errori.push(dove),
  });
  return lavoro;
}
const visti = (l: Lavoro, d: Destinatario = SEDE) => messaggiCon(l.istantanea(), d).map((r) => [r.testo, r.stato]);
const copieDi = (tipo: string) => [...copie.righe.values()].filter((r) => r.copia.tipo === tipo).map((r) => r.copia);

beforeEach(() => {
  server = new Server();
  server.adesso = () => p.stato.sistema;
  archivio = new ArchivioMemoria();
  copie = new ArchivioCopieMemoria();
  p = portaDiProva();
  attiva = true;
  errori = [];
});

describe("scrivere senza rete (CA-CHT-019-01, lato telefono)", () => {
  it("si salva, sopravvive al riavvio, parte da solo una volta sola con l'ora vera, anche se la risposta si perde", async () => {
    server.ufficio("Buongiorno");
    const l = nuovo();
    await l.giro();
    expect(visti(l)).toEqual([["Buongiorno", "sede"]]);
    server.rete = false;
    p.avanza(60_000);
    await l.scrivi(SEDE, "s-1", "  Il citofono non va  ");
    await l.scrivi(ANNA, "s-1", "Solo per te");
    await l.invia();
    expect(visti(l)).toEqual([["Buongiorno", "sede"], ["Il citofono non va", "attesa"]]);
    expect(visti(l, ANNA)).toEqual([["Solo per te", "attesa"]]); // comincia anche una conversazione che non c'era
    const m = nuovo();
    await m.giro();
    expect(visti(m)).toEqual([["Buongiorno", "sede"], ["Il citofono non va", "attesa"]]);
    p.avanza(3 * 3_600_000);
    server.rete = true;
    server.perdiRisposta = true;
    await m.giro();
    p.avanza(60_000);
    await m.giro();
    expect(visti(m)).toEqual([["Buongiorno", "sede"], ["Il citofono non va", "sede"]]);
    expect(visti(m, ANNA)).toEqual([["Solo per te", "sede"]]);
    expect(server.di("s-1", null).messaggi).toHaveLength(2);
    const riga = messaggiCon(m.istantanea(), SEDE)[1]!;
    expect(riga.scritto).toBe(iso(T0 + 60_000));
    expect(testoStato(riga, "Europe/Rome")).toBe("Scritto alle 11:01, inviato quando è tornata la rete.");
    expect(m.istantanea().inviate).toEqual([]); // ormai è fra quelli letti dalla sede
    expect(errori).toEqual([]);
  });

  it("appena confermato resta visibile una volta sola, prima e dopo la rilettura", async () => {
    const l = nuovo();
    await l.giro();
    await l.scrivi(SEDE, "s-1", "Ciao");
    server.stato = 503; // la sede l'ha preso, ma la rilettura non riesce
    await l.invia();
    expect(visti(l)).toEqual([["Ciao", "sede"]]);
    expect(l.istantanea().problemaChat).toBe("errore");
    server.stato = 200;
    await l.aggiornaChat();
    expect(visti(l)).toEqual([["Ciao", "sede"]]);
    expect(l.istantanea().problemaChat).toBeNull();
  });

  it("non accettato: resta scritto che non è partito, anche dopo «Ho capito»", async () => {
    const l = nuovo();
    await l.giro();
    server.rifiuta = "destinatario_non_attivo";
    const id = await l.scrivi(ANNA, "s-1", "Ci sei?");
    await l.invia();
    expect(messaggiCon(l.istantanea(), ANNA)).toMatchObject([{ testo: "Ci sei?", stato: "respinto", codice: "destinatario_non_attivo" }]);
    await l.hoCapito(id!);
    expect(l.istantanea().daControllare).toEqual([]);
    expect(visti(l, ANNA)).toEqual([["Ci sei?", "respinto"]]);
    expect(copieDi("respinta")).toHaveLength(1);
    p.avanza(49 * 3_600_000); // dopo due giorni non resta nemmeno sul telefono
    await l.giro();
    expect([visti(l, ANNA), copieDi("respinta")]).toEqual([[], []]);
  });

  it("non accettato: resta dove è stato scritto, non sembra l'ultimo", async () => {
    server.ufficio("Prima");
    const l = nuovo();
    await l.giro();
    p.avanza(60_000);
    server.rifiuta = "destinatario_non_attivo";
    await l.scrivi(SEDE, "s-1", "Fermo");
    await l.invia();
    server.rifiuta = null;
    p.avanza(60_000);
    server.ufficio("Dopo");
    await l.giro();
    server.rete = false;
    await l.scrivi(SEDE, "s-1", "In coda");
    expect(visti(l)).toEqual([["Prima", "sede"], ["Fermo", "respinto"], ["Dopo", "sede"], ["In coda", "attesa"]]);
  });

  it("rimasto sul telefono a una revoca: non sembra in viaggio", async () => {
    const l = nuovo();
    await l.giro();
    server.rete = false;
    await l.scrivi(SEDE, "s-1", "Vecchio");
    await l.coda.marcaDaVerificare();
    await l.rileggiCoda();
    expect(messaggiCon(l.istantanea(), SEDE)).toMatchObject([{ testo: "Vecchio", stato: "respinto", codice: undefined }]);
  });

  it("vuoto non si salva; senza titolo offline nemmeno; caratteri che la sede rifiuta si tolgono prima", async () => {
    const l = nuovo();
    await l.giro();
    expect(await l.scrivi(SEDE, "s-1", " \n ")).toBeNull();
    p.stato.titolo = null;
    await expect(l.scrivi(SEDE, "s-1", "x")).rejects.toBeInstanceOf(AzioneNegata);
    expect(l.istantanea().inAttesa).toEqual([]);
    expect(testoPulito("a\u0000b\r\nc\u001b\td")).toBe("ab\nc\td");
    expect(testoPulito("z".repeat(3000))).toHaveLength(2000);
  });
});

describe("messaggi urgenti (CA-CHT-004-01, lato telefono)", () => {
  const ultimo = (l: Lavoro) => testoUrgenza(messaggiCon(l.istantanea(), SEDE).at(-1)!);
  const aperte = (l: Lavoro) => urgenzeAperte(l.istantanea().chat!.dati.items[0], messaggiCon(l.istantanea(), SEDE));
  it("un'urgenza aperta si conta anche se il messaggio non è più fra gli ultimi sul telefono", async () => {
    const l = nuovo();
    await l.giro();
    await l.scrivi(SEDE, "s-1", "Uno", true);
    await l.invia();
    for (let i = 1; i <= 60; i += 1) server.ufficio(`m${i}`);
    const m = nuovo();
    copie.righe.clear();
    await m.giro();
    expect(messaggiCon(m.istantanea(), SEDE).some((r) => r.urgente !== undefined)).toBe(false);
    expect(aperte(m)).toBe("1 urgente che aspetta");
  });
  it("scritto senza rete non sembra ricevuto; poi si vede chi se ne occupa e com'è finita, senza messaggi nuovi", async () => {
    server.ufficio("Buongiorno");
    const l = nuovo();
    await l.giro();
    server.rete = false;
    await l.scrivi(SEDE, "s-1", "La porta è chiusa", true);
    expect(ultimo(l)).toContain("non l'ha ancora ricevuto");
    expect(ultimo(l)).toContain("telefona");
    const m = nuovo(); // anche dopo un riavvio resta urgente
    await m.giro();
    server.rete = true;
    await m.giro();
    expect(server.invii.at(-1)!.payload).toEqual({ kind: "sede", site_id: "s-1", body: "La porta è chiusa", urgent: "true" });
    expect(ultimo(m)).toContain("nessuno se ne occupa ancora");
    expect(aperte(m)).toBe("1 urgente che aspetta");
    const [id] = [...server.urgenze.keys()];
    const lette = server.pagine.length;
    server.urgenze.set(id!, { state: "in_carico", assigned_name: "Anna Ufficio", outcome: null });
    await m.giro();
    expect(ultimo(m)).toBe("Urgente: se ne occupa Anna Ufficio.");
    server.urgenze.set(id!, { state: "risolta", assigned_name: "Anna Ufficio", outcome: "Apre la figlia" });
    await m.giro();
    expect(ultimo(m)).toBe("Urgente, risolto da Anna Ufficio: Apre la figlia");
    expect(aperte(m)).toBeNull();
    server.urgenze.clear(); // risolta da tempo: l'elenco non la porta più
    await m.giro();
    expect(ultimo(m)).toBe("Urgente, risolto.");
    expect(server.pagine).toHaveLength(lette);
  });

  it("urgente solo a tutto l'ufficio; un messaggio normale non lo diventa", async () => {
    const l = nuovo();
    await l.giro();
    await l.scrivi(ANNA, "s-1", "Solo a te", true);
    await l.scrivi(SEDE, "s-1", "Normale");
    await l.invia();
    expect(server.invii.map((c) => "urgent" in c.payload)).toEqual([false, false]);
    expect(ultimo(l)).toBeNull();
  });

  it("tolto il permesso mentre si scrive, un urgente non parte come normale", () => {
    expect([comeParte(true, true), comeParte(true, false), comeParte(false, true), comeParte(false, false)]).toEqual(["urgente", "negato", "normale", "normale"]);
  });

  it("non accettato: si dice di telefonare; confermato ma non riletto: solo che è arrivato", async () => {
    const l = nuovo();
    await l.giro();
    server.rifiuta = "permesso_negato";
    await l.scrivi(SEDE, "s-1", "Uno", true);
    await l.invia();
    expect(ultimo(l)).toBe("Urgente: l'ufficio non l'ha ricevuto. Telefona.");
    server.rifiuta = null;
    server.statoPagine = 503;
    p.avanza(60_000);
    await l.scrivi(SEDE, "s-1", "Due", true);
    await l.invia();
    expect(ultimo(l)).toBe("Urgente: l'ufficio l'ha ricevuto.");
  });

  it("con dati salvati da una versione di prima non inventa uno stato", async () => {
    server.vecchia = true;
    const l = nuovo();
    await l.giro();
    await l.scrivi(SEDE, "s-1", "Uno", true);
    await l.invia();
    await l.giro();
    expect(ultimo(l)).toContain("nessuno se ne occupa ancora"); // com'era alla lettura
  });
});

describe("leggere", () => {
  it("da leggere finché non si guarda; senza rete la lettura si ricorda e si dice alla sede dopo", async () => {
    server.ufficio("Uno");
    server.ufficio("Due", "u-anna");
    const l = nuovo();
    await l.giro();
    expect([chatDaLeggere(l.istantanea()), daLeggereCon(l.istantanea(), SEDE)]).toEqual([2, 1]);
    server.rete = false;
    await l.chatLetta(SEDE);
    expect(chatDaLeggere(l.istantanea())).toBe(1);
    const m = nuovo();
    await m.giro();
    expect(chatDaLeggere(m.istantanea())).toBe(1); // anche dopo un riavvio
    server.rete = true;
    server.ufficio("Tre");
    await m.giro();
    expect(server.letture).toEqual([{ id: "c-1", fino: 1 }]);
    expect(daLeggereCon(m.istantanea(), SEDE)).toBe(1); // quello arrivato dopo resta da leggere
    await m.giro();
    expect(m.istantanea().chatLette.size).toBe(0);
    await m.chatLetta(SEDE);
    await m.chatLetta(SEDE);
    expect(server.letture).toHaveLength(2);
  });

  it("si scaricano solo le conversazioni con novità; se i messaggi non arrivano lo si dice", async () => {
    server.ufficio("Uno");
    const l = nuovo();
    await l.giro();
    await l.giro();
    expect(server.pagine).toEqual(["c-1"]);
    server.ufficio("Due");
    server.statoPagine = 500;
    await l.giro();
    expect(l.istantanea().problemaChat).toBe("errore");
    expect(visti(l)).toEqual([["Uno", "sede"]]);
    server.statoPagine = 200;
    await l.giro();
    expect(l.istantanea().problemaChat).toBeNull();
    expect(visti(l)).toHaveLength(2);
  });

  it("tornato dopo molti messaggi: non sono letti finché non si caricano tutti", async () => {
    for (let i = 1; i <= 60; i += 1) server.ufficio(`m${i}`);
    const l = nuovo();
    await l.giro();
    await l.chatLetta(SEDE);
    expect([server.letture.length, daLeggereCon(l.istantanea(), SEDE)]).toEqual([0, 60]);
    await l.precedenti(SEDE);
    await l.chatLetta(SEDE);
    expect(server.letture).toEqual([{ id: "c-1", fino: 60 }]);
    expect(daLeggereCon(l.istantanea(), SEDE)).toBe(0);
  });

  it("i precedenti si chiedono e non restano sul telefono", async () => {
    for (let i = 1; i <= 60; i += 1) server.ufficio(`m${i}`);
    const l = nuovo();
    await l.giro();
    expect(visti(l)).toHaveLength(50);
    expect(await l.precedenti(SEDE)).toBe(true);
    expect(visti(l)).toHaveLength(60);
    server.ufficio("m61");
    await l.giro();
    expect(visti(l)).toHaveLength(61);
    expect((JSON.parse(copieDi("chat_messaggi")[0]!.dati) as Pagina).items).toHaveLength(50);
    server.rete = false;
    const m = nuovo();
    await m.giro();
    expect(visti(m)).toHaveLength(50);
    expect(await m.precedenti(SEDE)).toBe(false);
  });
});

describe("sede e permesso (CA-CHT-014-01)", () => {
  it("con un trasferimento la conversazione di prima si toglie dal telefono e al ritorno si ritrova", async () => {
    server.ufficio("Dalla prima sede");
    const l = nuovo();
    await l.giro();
    server.rete = false;
    await l.scrivi(SEDE, "s-1", "Scritto prima di partire");
    server.rete = true;
    server.sede = "s-2";
    p.avanza(60_000);
    await l.giro();
    expect(visti(l)).toEqual([]);
    expect(copieDi("chat_messaggi")).toEqual([]);
    expect(l.istantanea().daControllare).toHaveLength(1); // non è finito alla sede sbagliata, e si sa
    await expect(l.scrivi(SEDE, "s-1", "x")).rejects.toBeInstanceOf(NonPossibile);
    server.sede = "s-1";
    await l.giro();
    expect(visti(l)).toEqual([["Dalla prima sede", "sede"], ["Scritto prima di partire", "respinto"]]);
  });

  it("anche i propri messaggi appena confermati si tolgono dal telefono cambiando sede", async () => {
    const l = nuovo();
    await l.giro();
    server.statoPagine = 503; // confermato, ma non ancora riletto dalla sede
    await l.scrivi(SEDE, "s-1", "Confermato");
    await l.invia();
    expect(copieDi("inviata")).toHaveLength(1);
    server.sede = "s-2";
    p.avanza(1000);
    await l.giro();
    expect(copieDi("inviata")).toEqual([]);
  });

  it("senza più il permesso non resta niente da leggere", async () => {
    server.ufficio("Uno");
    const l = nuovo();
    await l.giro();
    server.rete = false;
    await l.chatLetta(SEDE);
    server.rete = true;
    server.stato = 403;
    await l.giro();
    expect(l.istantanea()).toMatchObject({ chat: null, problemaChat: "negato" });
    expect(["chat", "chat_messaggi", "chat_letto"].flatMap(copieDi)).toEqual([]);
  });

  it("senza permesso non si richiede a ogni giro: molti rifiuti farebbero un avviso di sicurezza", async () => {
    server.stato = 403;
    const l = nuovo();
    for (let i = 0; i < 10; i += 1) {
      await l.giro();
      p.avanza(30_000);
    }
    expect(server.elenchi).toBe(1);
    server.rete = false;
    await l.giro();
    server.rete = true;
    await l.giro();
    expect(l.istantanea().problemaChat).toBe("negato"); // non «senza rete» quando la rete c'è
    await l.aggiornaChat(true); // lo chiede la persona
    expect(server.elenchi).toBe(2);
    server.stato = 200;
    p.avanza(10 * 60_000);
    await l.giro();
    await l.giro();
    expect(server.elenchi).toBe(4);
    expect(l.istantanea().problemaChat).toBeNull();
  });

  it("a sessione cambiata non si scrive nulla", async () => {
    server.ufficio("Uno");
    const l = nuovo();
    await l.avvia();
    const giro = l.aggiornaChat();
    attiva = false;
    await giro;
    expect(copie.righe.size).toBe(0);
  });
});

describe("pezzi puri", () => {
  const m = (sequence: number): MessaggioChat => ({ id: `m${sequence}`, sequence, author_side: "ufficio", author_name: "A", mine: false, body: "x", written_at: iso(T0), sent_at: iso(T0), client_message_id: null });
  const pagina = (da: number, a: number, has_more = false): Pagina => ({ items: Array.from({ length: a - da + 1 }, (_, i) => m(da + i)), has_more });
  it("unisce senza doppioni e mai con un buco in mezzo", () => {
    const num = (x: Pagina) => x.items.map((y) => y.sequence);
    expect(num(unisci(pagina(3, 5, true), pagina(1, 2)))).toEqual([1, 2, 3, 4, 5]);
    expect(unisci(pagina(3, 5, true), pagina(1, 2)).has_more).toBe(false);
    expect(num(unisci(pagina(1, 5), pagina(4, 7, true)))).toEqual([1, 2, 3, 4, 5, 6, 7]);
    expect(unisci(pagina(1, 5), pagina(20, 22, true))).toMatchObject({ has_more: true, items: [{ sequence: 20 }, {}, {}] });
    expect(daConservare(pagina(1, 60))).toMatchObject({ has_more: true });
  });
  it("una risposta che non torna non si mostra", () => {
    expect(validaPagina(pagina(1, 2))).not.toBeNull();
    expect(validaPagina({ items: [{ ...m(1), body: 3 }], has_more: false })).toBeNull();
    expect(validaPagina({ items: [{ ...m(1), urgent: APERTA }], has_more: false })).not.toBeNull();
    expect(validaPagina({ items: [{ ...m(1), urgent: { ...APERTA, state: "boh" } }], has_more: false })).toBeNull();
    const riga = { chiave: "x", mio: true, autore: "Tu", testo: "x", quando: iso(T0), scritto: iso(T0), stato: "sede", file: [] } satisfies Riga;
    const presa = { ...APERTA, state: "in_carico" as const };
    expect(urgenzeAperte(undefined, [{ ...riga, urgente: presa }, { ...riga, urgente: presa }])).toBe("2 urgenti in carico all'ufficio");
    expect(validaChat({ site: null, site_channel: false, items: [], people: [], unread_count: 0, as_of: iso(T0) })).not.toBeNull();
    expect(validaChat({ site: null, site_channel: false, items: [{}], people: [], unread_count: 0, as_of: iso(T0) })).toBeNull();
  });
  it("dice chi legge e quando", () => {
    const tardi = { chiave: "x", mio: true, autore: "Tu", testo: "x", quando: iso(T0), scritto: iso(T0 - 86_400_000), stato: "sede" as const, file: [] };
    expect(testoStato(tardi, "Europe/Rome")).toMatch(/^Scritto .*6 .*11:00, inviato quando/);
    expect(chiLegge(SEDE, "Alfa")).toContain("tutto l'ufficio della sede Alfa");
    expect(chiLegge(ANNA, "Alfa")).toContain("solo tu e Anna Ufficio");
    expect(quandoRiga(iso(T0), "Europe/Rome", T0)).toBe("11:00");
    expect(quandoRiga(iso(T0 - 86_400_000), "Europe/Rome", T0)).toMatch(/6.*11:00/);
  });
});
