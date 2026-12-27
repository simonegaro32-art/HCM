/**
 * Foto e file dal telefono (W-CHT-003, W-CHT-010; CA-CHT-003-01, lato telefono; DEC-181…184): coda, copia locale e invio veri; server
 * finto che tiene i file per `client_file_id`, come quello vero. Dati sintetici.
 */
import { readFileSync } from "node:fs";
import path from "node:path";
import { DatabaseSync } from "node:sqlite";

import type { SQLiteDatabase } from "expo-sqlite";
import { beforeEach, describe, expect, it } from "vitest";

import type { Annuncio } from "../src/annunci/annunci-pura";
import { MIGRAZIONI } from "../src/db/schema";
import { ArchivioFileSqlite } from "../src/file/archivio-sqlite";
import {
  ArchivioFileMemoria, BYTE_MASSIMI, nomeFoto, nomePer, nonAmmesso, peso, SPAZIO_RICEVUTI, statoInUscita, testoRifiuto, tipoDi, tipoVero, validaAllegati, type Allegato, type ArchivioFile, type FileInUscita, type FileScelto,
} from "../src/file/file-pura";
import { ArchivioCopieMemoria, cancellaCopie } from "../src/lavoro/copia-pura";
import { conFilePronti, Lavoro, messaggiCon, NonPossibile } from "../src/lavoro/lavoro-pura";
import { inBreve, testoStato, type Destinatario, type MessaggioChat } from "../src/messaggi/messaggi-pura";
import { ATTESA_FILE_MS, ATTESA_MS, attesaPer } from "../src/rete-pura";
import { ArchivioMemoria, Coda } from "../src/sync/coda";
import { trasportoHttp } from "../src/sync/trasporto";
import { portaDiProva, T0 } from "./aiuti-porta";

const AMBITO = { tenantId: "t-1", accountId: "a-1" };
const SEDE: Destinatario = { tipo: "sede" };
const iso = (ms: number) => new Date(ms).toISOString();
const pdf = (nome = "Piano.pdf", n = 4): FileScelto => ({ nome, tipo: "application/pdf", dati: new Uint8Array(n).fill(7) });

interface Comando { client_event_id: string; type: string; target_id: string; occurred_at: string; payload: Record<string, string> }
interface Tenuto { nome: string; tipo: string; dati: Uint8Array; stato: "pronto" | "in_verifica" | "rifiutato" }

class Server {
  rete = true;
  file = new Map<string, Tenuto>();
  caricati: string[] = [];
  chiesti: string[] = [];
  scaricati: string[] = [];
  invii: string[] = [];
  messaggi: MessaggioChat[] = [];
  annunci: Annuncio[] = [];
  contenuti = new Map<string, Uint8Array>();
  arrivano: Tenuto["stato"] = "pronto";
  /** Risposta al caricamento al posto di quella normale. */
  rifiuta: { stato: number; corpo: unknown } | null = null;
  perdiRisposta = false;
  statoContenuto = 200;
  puoFile = true;
  lenta: (() => void) | null = null;

  readonly fetch = async (u: string, i?: RequestInit): Promise<Response> => {
    if (!this.rete) throw new TypeError("rete");
    const url = new URL(u);
    const json = (stato: number, corpo: unknown = {}) => new Response(stato === 204 ? null : JSON.stringify(corpo), { status: stato });
    const perdi = () => {
      if (!this.perdiRisposta) return;
      this.perdiRisposta = false;
      throw new TypeError("rete");
    };
    const p = url.pathname.replace("/api/v1/me", "");
    if (p === "/agenda") return json(200, { items: [], truncated: false, as_of: iso(T0) });
    const site = { site_id: "s-1", site_name: "Alfa", timezone: "Europe/Rome" };
    if (p === "/announcements") return json(200, { site, items: this.annunci, has_more: false, can_attach: this.puoFile, as_of: iso(T0) });
    if (/^\/announcements\/[^/]+$/.test(p)) return json(200, { ...this.annunci.find((a) => p.endsWith(a.id)), body: "testo" });
    if (p === "/conversations") {
      const x = this.messaggi.at(-1);
      const items = x === undefined ? [] : [{ id: "c-1", kind: "sede", site_id: "s-1", office_account_id: null, office_name: null, last_sequence: x.sequence, read_sequence: 0, unread_count: 0, last_message: { author_side: x.author_side, author_name: x.author_name, preview: x.body, sent_at: x.sent_at, attachment_count: x.attachments!.length }, can_write: true }];
      return json(200, { site, site_channel: true, can_attach: this.puoFile, items, people: [], unread_count: 0, as_of: iso(T0) });
    }
    if (p === "/conversations/c-1/messages") return json(200, { items: this.messaggi, has_more: false });
    const m = /^\/files(?:\/([^/]+)\/(check|content))?$/.exec(p);
    if (m) {
      if (m[2] === "content") {
        this.scaricati.push(m[1]!);
        const dati = this.contenuti.get(m[1]!);
        return this.statoContenuto !== 200 || dati === undefined ? json(this.statoContenuto === 200 ? 404 : this.statoContenuto) : new Response(dati as unknown as BodyInit, { status: 200 });
      }
      const id = m[1] ?? url.searchParams.get("client_file_id")!;
      if (m[2] === "check") {
        this.chiesti.push(id);
        const f = this.file.get(id);
        return f === undefined ? json(404) : json(200, { state: f.stato });
      }
      this.caricati.push(id);
      this.lenta?.();
      if (this.rifiuta !== null) return json(this.rifiuta.stato, this.rifiuta.corpo);
      const h = new Headers(i?.headers);
      this.file.set(id, { nome: decodeURIComponent(h.get("X-HCM-File-Name")!), tipo: h.get("content-type")!, dati: i?.body as unknown as Uint8Array, stato: this.arrivano });
      perdi();
      return json(200, { state: this.arrivano });
    }
    if (p === "/sync/commands") {
      const { commands } = JSON.parse(String(i?.body)) as { commands: Comando[] };
      const results = commands.map((c) => {
        this.invii.push(c.payload["body"] ?? c.type);
        const r = (outcome: string, code: string | null = null) => ({ client_event_id: c.client_event_id, outcome, code });
        if (c.type !== "chat.message_sent") return r("applied");
        if (this.messaggi.some((x) => x.client_message_id === c.client_event_id)) return r("duplicate");
        const ids = c.payload["attachments"]?.split(",") ?? [];
        if (ids.some((x) => this.file.get(x)?.stato !== "pronto")) return r("dependency_pending", "allegato_non_pronto");
        const attachments = ids.map((x): Allegato => {
          const f = this.file.get(x)!;
          this.contenuti.set(`f-${x}`, f.dati);
          return { id: `f-${x}`, name: f.nome, media_type: f.tipo, size_bytes: f.dati.length, client_file_id: x };
        });
        const n = this.messaggi.length + 1;
        this.messaggi.push({ id: `m-${n}`, sequence: n, author_side: "operatore", author_name: "Ada Finta", mine: true, body: c.payload["body"]!, written_at: c.occurred_at, sent_at: c.occurred_at, client_message_id: c.client_event_id, attachments });
        return r("applied");
      });
      perdi();
      return json(200, { results });
    }
    return json(404);
  };
}

let server: Server;
let archivio: ArchivioMemoria;
let copie: ArchivioCopieMemoria;
let file: ArchivioFileMemoria;
let p: ReturnType<typeof portaDiProva>;
let attiva: boolean;
let errori: string[];
let n = 0;

function nuovo(): Lavoro {
  const lavoro: Lavoro = new Lavoro({
    ambito: AMBITO, file, nuovoId: () => `x${++n}`,
    coda: new Coda({ archivio, porta: p.porta, ambito: AMBITO, nuovoId: () => `v${++n}`, ora: () => p.stato.sistema, suConferma: (v) => lavoro.confermata(v), pronta: (v) => conFilePronti(lavoro.istantanea(), v) }),
    copie, trasporto: trasportoHttp("http://x", server.fetch), fetch: server.fetch, base: "http://x", vista: p.porta.vista, istanti: p.porta.istanti, oraServerStimata: () => p.stato.sistema,
    handshakeRiuscito: () => p.stato.handshake,
    ricontrolla: async () => { p.stato.handshake = server.rete; },
    suReteAssente: () => { p.stato.handshake = false; },
    attiva: () => attiva, suErrore: (dove) => errori.push(dove),
  });
  return lavoro;
}
/** Un giro e tutto ciò che fa partire in sottofondo. */
async function tutto(l: Lavoro) {
  await l.giro();
  await l.mandaFile();
  await l.invia();
  await l.scaricaAnnunci();
  await l.aggiorna();
}
const righe = (l: Lavoro) => messaggiCon(l.istantanea(), SEDE).map((r) => [r.testo, r.stato, r.file.map((x) => (x.da === "sede" ? x.f.name : `${x.f.nome} ${x.f.stato}`)).join()]);
const allegato = (id: string, byte = 4): Allegato => ({ id, name: `${id}.pdf`, media_type: "application/pdf", size_bytes: byte, client_file_id: null });
const annuncio = (id: string, ...attachments: Allegato[]): Annuncio => ({ id, title: id, preview: "", author_name: "Anna", published_at: iso(T0), expires_at: null, archived_at: null, opened_at: null, attachments });

beforeEach(() => {
  server = new Server();
  archivio = new ArchivioMemoria();
  copie = new ArchivioCopieMemoria();
  file = new ArchivioFileMemoria();
  p = portaDiProva();
  attiva = true;
  errori = [];
});

describe("mandare un PDF senza rete (CA-CHT-003-01)", () => {
  it("si salva col messaggio, sopravvive al riavvio, parte da solo: prima il file, poi il messaggio, una volta sola", async () => {
    const l = nuovo();
    await tutto(l);
    server.rete = false;
    await l.scrivi(SEDE, "s-1", "Ecco il piano", false, [pdf("Piano è.pdf")]);
    await tutto(l);
    expect(righe(l)).toEqual([["Ecco il piano", "attesa", "Piano è.pdf mandato"]]);
    expect(testoStato(messaggiCon(l.istantanea(), SEDE)[0]!, "Europe/Rome")).toContain("dopo i suoi file");
    const m = nuovo();
    await m.giro();
    expect(righe(m)).toEqual([["Ecco il piano", "attesa", "Piano è.pdf mandato"]]);
    expect((await m.apriInUscita(m.istantanea().inUscita!.keys().next().value!)).tipo).toBe("ok");
    server.rete = true;
    p.avanza(60_000);
    await tutto(m);
    expect(righe(m)).toEqual([["Ecco il piano", "sede", "Piano è.pdf"]]);
    expect([server.caricati.length, server.chiesti.length, server.messaggi.length]).toEqual([1, 1, 1]);
    expect([...server.file.values()][0]).toMatchObject({ nome: "Piano è.pdf", tipo: "application/pdf", dati: pdf().dati });
    await tutto(m); // la sede lo ha ridato: sul telefono non resta la copia di partenza
    expect([file.uscita.size, m.istantanea().inUscita!.size]).toEqual([0, 0]);
    expect(errori).toEqual([]);
  });

  it("risposta persa dopo il caricamento: si chiede e non si rimanda; risposta persa dopo il messaggio: nessun doppione", async () => {
    const l = nuovo();
    await tutto(l);
    server.perdiRisposta = true;
    await l.scrivi(SEDE, "s-1", "", false, [pdf()]);
    await l.mandaFile();
    expect([...file.uscita.values()][0]!.f.stato).toBe("mandato");
    p.avanza(60_000);
    p.stato.handshake = true;
    await l.mandaFile();
    server.perdiRisposta = true;
    await l.invia();
    p.avanza(60_000);
    await tutto(l);
    expect([server.caricati.length, server.chiesti.length, server.messaggi.length]).toEqual([1, 1, 1]);
    expect(righe(l)).toEqual([["", "sede", "Piano.pdf"]]);
  });

  it("un file fermo non ferma le altre registrazioni", async () => {
    const l = nuovo();
    await tutto(l);
    server.rifiuta = { stato: 503, corpo: {} };
    await l.scrivi(SEDE, "s-1", "Con foto", false, [pdf()]);
    await l.scrivi(SEDE, "s-1", "Senza");
    await l.segnala({ tipo: "fine_turno", nota: "" } as Parameters<Lavoro["segnala"]>[0]);
    await tutto(l);
    expect(server.invii).toEqual(["Senza", "shift.ended_early"]);
    expect(l.istantanea().inAttesa).toMatchObject([{ tentativi: 0 }]);
    expect(errori).toContain("file_invio");
    server.rifiuta = null;
    p.avanza(5 * 60_000); // non si rispedisce tutto a ogni giro
    await tutto(l);
    expect(server.invii.at(-1)).toBe("Con foto");
  });

  it("antivirus della sede fermo: aspetta, dice che lo sta controllando, poi parte", async () => {
    const l = nuovo();
    await tutto(l);
    server.arrivano = "in_verifica";
    await l.scrivi(SEDE, "s-1", "a", false, [pdf()]);
    await tutto(l);
    expect(righe(l)).toEqual([["a", "attesa", "Piano.pdf in_verifica"]]);
    for (const f of server.file.values()) f.stato = "pronto";
    await tutto(l);
    expect([server.caricati.length, server.messaggi.length]).toEqual([1, 1]);
  });

  it("tolto dalla sede prima del messaggio: si rimanda da capo", async () => {
    const l = nuovo();
    await tutto(l);
    await l.scrivi(SEDE, "s-1", "a", false, [pdf()]);
    await l.mandaFile();
    await l.invia(); // finché il messaggio è in viaggio
    server.messaggi = [];
    const id = [...file.uscita.values()][0]!.f.id;
    await file.segna(AMBITO, id, "pronto", null);
    server.file.clear();
    const m = nuovo();
    await m.scrivi(SEDE, "s-1", "b", false, [pdf("b.pdf")]);
    await m.mandaFile();
    server.file.clear();
    await tutto(m);
    p.avanza(60_000);
    await tutto(m);
    expect(server.messaggi.map((x) => x.body)).toEqual(["b"]);
    expect(m.istantanea().inAttesa).toEqual([]);
  });
});

describe("file che non vanno", () => {
  it.each([
    [{ stato: 422, corpo: { field_errors: [{ field: "file", code: "file_con_macro" }] } }, "file_con_macro"],
    [{ stato: 422, corpo: {} }, "file_non_valido"],
    [{ stato: 403, corpo: { code: "non_consentito" } }, "permesso_negato"],
    [{ stato: 409, corpo: { code: "evento_duplicato" } }, "evento_duplicato"],
    [{ stato: 200, corpo: { state: "rifiutato" } }, "allegato_rifiutato"],
  ])("la sede dice di no (%j): il messaggio si ferma e si vede perché", async (rifiuta, codice) => {
    const l = nuovo();
    await tutto(l);
    server.rifiuta = rifiuta;
    await l.scrivi(SEDE, "s-1", "a", false, [pdf()]);
    p.avanza(1000);
    await l.scrivi(SEDE, "s-1", "dopo");
    await tutto(l);
    expect(messaggiCon(l.istantanea(), SEDE)).toMatchObject([{ testo: "a", stato: "respinto", codice }, { testo: "dopo", stato: "sede" }]);
    expect(server.caricati).toHaveLength(1);
    expect(testoRifiuto(codice)).not.toBe("");
  });

  it("troppi file in attesa o un errore passeggero: non è un rifiuto", async () => {
    const l = nuovo();
    await tutto(l);
    server.rifiuta = { stato: 409, corpo: { code: "troppi_file_in_attesa" } };
    await l.scrivi(SEDE, "s-1", "a", false, [pdf()]);
    await tutto(l);
    expect(righe(l)).toEqual([["a", "attesa", "Piano.pdf mandato"]]);
  });

  it("un file che non passa non ferma gli altri, si dice perché e non si rispedisce a ogni giro", async () => {
    const l = nuovo();
    await tutto(l);
    server.rete = false;
    await l.scrivi(SEDE, "s-1", "a", false, [pdf("1.pdf")]);
    p.avanza(1000);
    await l.scrivi(SEDE, "s-1", "b", false, [pdf("2.pdf")]);
    server.rete = true;
    const vera = file.contenutoInUscita.bind(file);
    const primo = [...file.uscita.values()].find((x) => x.f.nome === "1.pdf")!.f.id;
    file.contenutoInUscita = async (a, id) => (id === primo ? Promise.reject(new Error("disco")) : vera(a, id));
    await tutto(l);
    expect(righe(l).map((r) => r.slice(0, 2))).toEqual([["b", "sede"], ["a", "attesa"]]);
    const ferma = () => messaggiCon(l.istantanea(), SEDE).find((r) => r.testo === "a")!;
    expect(testoStato(ferma(), "Europe/Rome", l.istantanea().problemaFile)).toContain("il telefono non riesce a leggere il file");
    file.contenutoInUscita = vera;
    server.rifiuta = { stato: 503, corpo: {} };
    await tutto(l);
    await tutto(l);
    expect(server.caricati).toHaveLength(2);
    expect(testoStato(ferma(), "Europe/Rome", l.istantanea().problemaFile)).toContain("la sede ha un problema tecnico");
    server.rifiuta = null;
    await l.giro(true); // «Provare adesso»
    await tutto(l);
    expect(l.istantanea()).toMatchObject({ problemaFile: null, inAttesa: [] });
  });

  it("rete troppo lenta: si dice, e si riprova dopo qualche minuto", async () => {
    const l = nuovo();
    await tutto(l);
    let lenta = true;
    server.lenta = () => { if (lenta) { p.avanza(ATTESA_FILE_MS); throw new TypeError("tempo"); } };
    await l.scrivi(SEDE, "s-1", "a", false, [pdf()]);
    await tutto(l);
    await tutto(l);
    expect(server.caricati).toHaveLength(1);
    expect(l.istantanea().problemaFile).toBe("lento");
    lenta = false;
    p.avanza(5 * 60_000);
    await tutto(l);
    expect([l.istantanea().problemaFile, server.messaggi.length]).toEqual([null, 1]);
  });

  it("sparito dal telefono: si dice, non resta in attesa per sempre", async () => {
    const l = nuovo();
    await tutto(l);
    server.rete = false;
    await l.scrivi(SEDE, "s-1", "a", false, [pdf()]);
    file.uscita.clear();
    server.rete = true;
    const m = nuovo();
    await tutto(m);
    expect(messaggiCon(m.istantanea(), SEDE)).toMatchObject([{ stato: "respinto", codice: "file_mancante" }]);
  });

  it("file del telefono non leggibili: il messaggio aspetta, non si scarta", async () => {
    const l = nuovo();
    await tutto(l);
    server.rete = false;
    await l.scrivi(SEDE, "s-1", "a", false, [pdf()]);
    server.rete = true;
    const vera = file.inUscita.bind(file);
    file.inUscita = async () => Promise.reject(new Error("disco"));
    const m = nuovo();
    await tutto(m);
    expect(m.istantanea().inAttesa).toHaveLength(1);
    expect(server.messaggi).toEqual([]);
    expect(errori).toContain("file_lettura");
    file.inUscita = vera;
    await tutto(m);
    expect(server.messaggi).toHaveLength(1);
  });

  it("se il telefono non salva un file non resta niente a metà; urgente senza testo non si salva", async () => {
    const l = nuovo();
    await tutto(l);
    await expect(l.scrivi(SEDE, "s-1", "", true, [pdf()])).rejects.toBeInstanceOf(NonPossibile);
    const vera = file.aggiungi.bind(file);
    let volte = 0;
    file.aggiungi = async (...a: Parameters<ArchivioFile["aggiungi"]>) => (++volte === 2 ? Promise.reject(new Error("pieno")) : vera(...a));
    await expect(l.scrivi(SEDE, "s-1", "a", false, [pdf("1.pdf"), pdf("2.pdf")])).rejects.toThrow("pieno");
    expect([file.uscita.size, l.istantanea().inAttesa.length]).toEqual([0, 0]);
    expect(await l.scrivi(SEDE, "s-1", " ")).toBeNull();
  });

  it("prima di allegare si dice che cosa non passerebbe", () => {
    expect(tipoDi("a.PDF", "application/octet-stream")).toBe("application/pdf");
    expect(tipoDi("a.doc", "application/msword")).toBeNull();
    expect(tipoDi("senza", "image/png")).toBe("image/png");
    const jpeg = new Uint8Array([0xff, 0xd8, 0xff, 0xe0]);
    expect([tipoVero("IMG_1.heic", "image/heic", jpeg), tipoVero("a.heic", "image/heic", new Uint8Array(4)), tipoVero("a.pdf", null, new Uint8Array(4))]).toEqual(["image/jpeg", null, "application/pdf"]);
    const nome = (n: string, t: string) => nomePer(n, t, T0, "Europe/Rome");
    expect([nome("IMG_1.heic", "image/jpeg"), nome("a.JPG", "image/jpeg"), nome("Piano 1.2.pdf", "application/pdf")]).toEqual(["IMG_1.jpg", "a.JPG", "Piano 1.2.pdf"]);
    expect([nome("msf:12", "application/pdf"), nome("", "image/png")]).toEqual(["Documento 2026-12-07 11.00.pdf", "Foto 2026-12-07 11.00.png"]);
    expect([nonAmmesso(null, 3), nonAmmesso("application/pdf", 0), nonAmmesso("application/pdf", BYTE_MASSIMI + 1), nonAmmesso("application/pdf", BYTE_MASSIMI)]).toEqual(["file_tipo_non_ammesso", "file_vuoto", "file_troppo_grande", null]);
  });
});

describe("file ricevuti", () => {
  it("quelli degli annunci arrivano da soli e si aprono senza rete; con l'annuncio se ne vanno", async () => {
    server.annunci = [annuncio("n1", allegato("a")), annuncio("n2", allegato("b"))];
    server.contenuti.set("a", new Uint8Array(4)).set("b", new Uint8Array(4));
    const l = nuovo();
    await tutto(l);
    server.rete = false;
    const m = nuovo();
    await m.giro();
    expect((await m.apriFile(allegato("a"))).tipo).toBe("ok");
    expect(server.scaricati).toEqual(["a", "b"]);
    server.rete = true;
    server.annunci = server.annunci.slice(1);
    await tutto(m);
    expect([...file.arrivo.values()].map((x) => x.f.id)).toEqual(["b"]);
  });

  it("tolto il permesso si cancellano anche quelli già sul telefono; ridato, tornano", async () => {
    server.annunci = [annuncio("n1", allegato("a"))];
    server.contenuti.set("a", new Uint8Array(4));
    const l = nuovo();
    await tutto(l);
    expect(file.arrivo.size).toBe(1);
    server.puoFile = false;
    await tutto(l);
    expect(file.arrivo.size).toBe(0);
    expect((await l.apriFile(allegato("a"))).tipo).toBe("tolto");
    expect(server.scaricati).toEqual(["a"]);
    server.puoFile = true;
    await tutto(l);
    expect(server.scaricati).toEqual(["a", "a"]);
  });

  it("il più nuovo ha sempre posto; se il telefono non lo salva non si riscarica a ogni giro", async () => {
    const mezzo = SPAZIO_RICEVUTI / 2;
    for (const f of ["a", "b", "c", "d"]) server.contenuti.set(f, new Uint8Array(mezzo));
    server.annunci = [annuncio("n1", allegato("a", mezzo)), annuncio("n2", allegato("b", mezzo))];
    const l = nuovo();
    await tutto(l);
    server.annunci = [annuncio("n3", allegato("c", mezzo)), ...server.annunci];
    await tutto(l);
    await tutto(l);
    expect(server.scaricati).toEqual(["a", "b", "c"]);
    expect([...l.istantanea().ricevuti.keys()].sort()).toEqual(["a", "c"]);
    file.ricevi = async () => Promise.reject(new Error("pieno"));
    server.annunci = [annuncio("n4", allegato("d", mezzo)), ...server.annunci];
    await tutto(l);
    await tutto(l);
    expect(server.scaricati.filter((x) => x === "d")).toHaveLength(1);
  });

  it("negato una volta non si richiede a ogni giro; arrivato a metà non si conserva", async () => {
    server.annunci = [annuncio("n1", allegato("via"), allegato("corto", 9))];
    server.contenuti.set("corto", new Uint8Array(4));
    const l = nuovo();
    await tutto(l);
    await tutto(l);
    expect(server.scaricati.filter((x) => x === "via")).toHaveLength(1);
    expect(file.arrivo.size).toBe(0);
    expect((await l.apriFile(allegato("corto", 9))).tipo).toBe("errore");
    server.rete = false;
    expect((await l.apriFile(allegato("via"))).tipo).toBe("rete");
  });

  it("quelli dei messaggi restano dopo l'apertura e lasciano il posto a quelli nuovi; gli annunci no", async () => {
    const grande = SPAZIO_RICEVUTI / 2;
    const m = (k: number, f: Allegato): MessaggioChat => ({ id: `m${k}`, sequence: k, author_side: "ufficio", author_name: "Anna", mine: false, body: "", written_at: iso(T0), sent_at: iso(T0), client_message_id: null, attachments: [f] });
    server.annunci = [annuncio("n1", allegato("fisso", grande))];
    server.messaggi = [m(1, allegato("uno", grande)), m(2, allegato("due", grande)), m(3, allegato("tre", grande + 1))];
    for (const f of ["fisso", "uno", "due"]) server.contenuti.set(f, new Uint8Array(grande));
    server.contenuti.set("tre", new Uint8Array(grande + 1));
    const l = nuovo();
    await tutto(l);
    expect(server.scaricati).toEqual(["fisso"]); // quelli dei messaggi solo se li si apre
    for (const f of ["uno", "due"]) await l.apriFile(allegato(f, grande));
    expect([...l.istantanea().ricevuti.keys()]).toEqual(["fisso", "due"]);
    expect((await l.apriFile(allegato("tre", grande + 1))).tipo).toBe("ok"); // si vede, ma non c'è posto per tenerlo
    expect([...l.istantanea().ricevuti.keys()]).toEqual(["fisso", "due"]); // e per questo non si perde quello di prima
    expect((await l.apriFile(allegato("uno", grande))).tipo).toBe("ok");
    expect(file.arrivo.size).toBe(2);
  });

  it("da un annuncio in archivio si guarda e non si conserva; con la sessione cambiata non si scrive niente", async () => {
    server.contenuti.set("a", new Uint8Array(4));
    const l = nuovo();
    await tutto(l);
    expect((await l.apriFile(allegato("a"))).tipo).toBe("ok");
    expect(file.arrivo.size).toBe(0);
    server.annunci = [annuncio("n1", allegato("a"))];
    await l.aggiornaAnnunci();
    attiva = false;
    expect((await l.apriFile(allegato("a"))).tipo).toBe("errore");
    expect(file.arrivo.size).toBe(0);
  });
});

describe("dove stanno", () => {
  it("nel database cifrato, per account: uscendo si tolgono i ricevuti, con la cancellazione tutto", async () => {
    const d = new DatabaseSync(":memory:");
    for (const sql of MIGRAZIONI) d.exec(sql);
    type V = Parameters<ReturnType<typeof d.prepare>["run"]>;
    const db = {
      runAsync: async (q: string, v: V = [] as unknown as V) => d.prepare(q).run(...v),
      getAllAsync: async (q: string, v: V) => d.prepare(q).all(...v),
      getFirstAsync: async (q: string, v: V) => d.prepare(q).get(...v) ?? null,
    } as unknown as SQLiteDatabase;
    const a = new ArchivioFileSqlite(db);
    const altro = { ...AMBITO, accountId: "a-2" };
    const f: FileInUscita = { id: "x", nome: "Foto.jpg", tipo: "image/jpeg", byte: 3, stato: "nuovo", codice: null };
    await a.aggiungi(AMBITO, f, new Uint8Array([1, 2, 3]));
    await a.segna(AMBITO, "x", "rifiutato", "file_vuoto");
    await a.segna(altro, "x", "pronto", null);
    expect(await a.inUscita(AMBITO)).toEqual([{ ...f, stato: "rifiutato", codice: "file_vuoto" }]);
    expect(await a.contenutoInUscita(AMBITO, "x")).toEqual(new Uint8Array([1, 2, 3]));
    expect([await a.contenutoInUscita(altro, "x"), await a.inUscita(altro)]).toEqual([null, []]);
    for (const chi of [AMBITO, altro]) await a.ricevi(chi, { id: "r", byte: 1, arrivato: T0 }, new Uint8Array([9]));
    await a.tieniSolo(AMBITO);
    expect([await a.ricevuti(altro), await a.ricevuti(AMBITO)]).toEqual([[], [{ id: "r", byte: 1, arrivato: T0 }]]);
    expect(await a.contenutoRicevuto(AMBITO, "r")).toEqual(new Uint8Array([9]));
    await cancellaCopie(copie, { cancellaTutto: async () => undefined }, a);
    expect([(await a.ricevuti(AMBITO)).length, (await a.inUscita(AMBITO)).length]).toEqual([0, 1]);
    await a.cancellaTutto();
    expect(await a.inUscita(AMBITO)).toEqual([]);
  });
});

describe("permessi del telefono", () => {
  it("niente microfono e niente memoria condivisa: solo la fotocamera, quando serve", () => {
    const { expo } = JSON.parse(readFileSync(path.resolve(__dirname, "..", "app.json"), "utf8")) as { expo: { android: { blockedPermissions: string[] }; plugins: unknown[] } };
    for (const x of ["RECORD_AUDIO", "READ_EXTERNAL_STORAGE", "WRITE_EXTERNAL_STORAGE"]) expect(expo.android.blockedPermissions).toContain(`android.permission.${x}`);
    expect(expo.plugins).toContainEqual(["expo-image-picker", expect.objectContaining({ microphonePermission: false })]);
  });
});

describe("testi e tempi", () => {
  it("a parole", () => {
    expect([peso(200), peso(20_000), peso(1_500_000)]).toEqual(["meno di 1 KB", "20 KB", "1,4 MB"]);
    expect([inBreve("ciao", 0), inBreve("ciao", 2), inBreve("", 1)]).toEqual(["ciao", "ciao · 2 allegati", "1 allegato"]);
    expect(nomeFoto(T0, "Europe/Rome", "image/jpeg")).toBe("Foto 2026-12-07 11.00.jpg");
    expect(statoInUscita({ stato: "mandato", codice: null }, true)).toBe("Invio in corso");
    expect(statoInUscita({ stato: "rifiutato", codice: "file_vuoto" }, false)).toBe("Un file è vuoto.");
  });
  it("un file ha più tempo, il resto no; una copia di prima senza allegati vale ancora", () => {
    expect([attesaPer("https://a/api/v1/me/files?client_file_id=1"), attesaPer("https://a/api/v1/me/files/1/content"), attesaPer("https://a/api/v1/me/filesystem"), attesaPer("https://a/api/v1/me/agenda")]).toEqual([ATTESA_FILE_MS, ATTESA_FILE_MS, ATTESA_MS, ATTESA_MS]);
    expect([validaAllegati(undefined), validaAllegati([allegato("a")]), validaAllegati([{ id: 1 }])]).toEqual([true, true, false]);
  });
});
