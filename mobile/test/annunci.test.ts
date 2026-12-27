/**
 * Annunci della sede sul telefono (W-CHT-010, W-CHT-011, W-CHT-012, W-CHT-014; DEC-178…180): lettura senza rete, prima apertura detta
 * una volta sola, scadenza e cambio di sede. Copia locale e lavoro veri, server finto. Dati sintetici.
 */
import { beforeEach, describe, expect, it } from "vitest";

import { firma, unisciArchivio, validaAnnunci, validaIntero, validita, type Annuncio, type AnnuncioIntero, type Annunci } from "../src/annunci/annunci-pura";
import { ArchivioFileMemoria } from "../src/file/file-pura";
import { ArchivioCopieMemoria } from "../src/lavoro/copia-pura";
import { annunciNuovi, annunciVisti, Lavoro } from "../src/lavoro/lavoro-pura";
import { ArchivioMemoria, Coda } from "../src/sync/coda";
import { trasportoHttp } from "../src/sync/trasporto";
import { portaDiProva, T0 } from "./aiuti-porta";

const AMBITO = { tenantId: "t-1", accountId: "a-1" };
const ORA = 3_600_000;
const iso = (ms: number) => new Date(ms).toISOString();

class Server {
  rete = true;
  stato = 200;
  statoTesti = 200;
  statoAperture = 204;
  perdiRisposta = false;
  sede = "s-1";
  tutti: (AnnuncioIntero & { sede: string })[] = [];
  aperture: { id: string; quando: string }[] = [];
  testiLetti: string[] = [];
  elenchi = 0;
  adesso = () => T0;

  annuncio(id: string, altro: Partial<AnnuncioIntero & { sede: string }> = {}): void {
    this.tutti.unshift({ id, sede: "s-1", title: `Titolo ${id}`, preview: `Testo ${id}`, body: `Testo ${id} intero`, author_name: "Anna Ufficio", published_at: iso(T0 - ORA), expires_at: null, archived_at: null, opened_at: null, ...altro });
  }
  di(id: string) { return this.tutti.find((a) => a.id === id)!; }

  readonly fetch = async (u: string, i?: RequestInit): Promise<Response> => {
    if (!this.rete) throw new TypeError("rete");
    const url = new URL(u);
    const json = (stato: number, corpo: unknown = {}) => new Response(stato === 204 ? null : JSON.stringify(corpo), { status: stato });
    const m = /^\/api\/v1\/me\/announcements(?:\/([^/]+)(\/view)?)?$/.exec(url.pathname);
    if (!m) return json(404);
    if (this.stato !== 200) return json(this.stato);
    const via = (a: Annuncio) => a.archived_at !== null || (a.expires_at !== null && Date.parse(a.expires_at) <= this.adesso());
    if (m[1] === undefined) {
      this.elenchi += 1;
      const archivio = url.searchParams.get("state") === "archiviati";
      const righe = this.tutti.filter((a) => a.sede === this.sede && via(a) === archivio);
      const da = righe.findIndex((a) => a.id === url.searchParams.get("before")) + 1;
      const items = (archivio ? righe.slice(da, da + 20) : righe).map(({ body: _b, sede: _s, ...a }) => a);
      return json(200, { site: { site_id: this.sede, site_name: `Sede ${this.sede}`, timezone: "Europe/Rome" }, items, has_more: archivio && righe.length > da + 20, unread_count: 0, as_of: iso(this.adesso()) });
    }
    const a = this.tutti.find((x) => x.id === m[1]);
    if (m[2] !== undefined) {
      const quando = (JSON.parse(String(i?.body)) as { opened_at: string }).opened_at;
      this.aperture.push({ id: m[1], quando });
      if (this.statoAperture !== 204) return json(this.statoAperture);
      if (a === undefined) return json(404);
      if (a.opened_at === null || quando < a.opened_at) a.opened_at = quando;
      if (this.perdiRisposta) { this.perdiRisposta = false; throw new TypeError("rete"); }
      return json(204);
    }
    this.testiLetti.push(m[1]);
    if (this.statoTesti !== 200) return json(this.statoTesti);
    if (a === undefined || a.sede !== this.sede) return json(404);
    return json(200, a);
  };
}

let server: Server;
let archivio: ArchivioMemoria;
let copie: ArchivioCopieMemoria;
let p: ReturnType<typeof portaDiProva>;
let errori: string[];

function nuovo(sue = copie): Lavoro {
  const lavoro: Lavoro = new Lavoro({
    ambito: AMBITO, file: new ArchivioFileMemoria(), nuovoId: () => crypto.randomUUID(),
    coda: new Coda({ archivio, porta: p.porta, ambito: AMBITO, nuovoId: () => "v", ora: () => p.stato.sistema, suConferma: (v) => lavoro.confermata(v) }),
    copie: sue, trasporto: trasportoHttp("http://x", server.fetch), fetch: server.fetch, base: "http://x", vista: p.porta.vista, istanti: p.porta.istanti, oraServerStimata: () => p.stato.sistema,
    handshakeRiuscito: () => p.stato.handshake,
    ricontrolla: async () => { p.stato.handshake = server.rete; },
    suReteAssente: () => { p.stato.handshake = false; },
    attiva: () => true, suErrore: (dove) => errori.push(dove),
  });
  return lavoro;
}
const copieDi = (tipo: string) => [...copie.righe.values()].filter((r) => r.copia.tipo === tipo).map((r) => r.copia.chiave);
const attivi = (l: Lavoro) => annunciVisti(l.istantanea(), l.adesso()).attivi.map((a) => a.id);
const nuovi = (l: Lavoro) => annunciNuovi(l.istantanea(), l.adesso());
const voce = (l: Lavoro, id: string) => l.istantanea().annunci!.dati.items.find((a) => a.id === id)!;

beforeEach(() => {
  server = new Server();
  server.adesso = () => p.stato.sistema;
  archivio = new ArchivioMemoria();
  copie = new ArchivioCopieMemoria();
  p = portaDiProva();
  errori = [];
});

describe("leggere senza rete (CA-CHT-010-01)", () => {
  it("il testo è già sul telefono; aprirlo senza rete si dice dopo, una volta, con l'ora vera, anche dopo un riavvio", async () => {
    server.annuncio("uno");
    server.annuncio("due");
    await nuovo().aggiornaAnnunci();
    server.rete = false;
    const l = nuovo();
    await l.avvia();
    await l.aggiornaAnnunci();
    expect(attivi(l)).toEqual(["due", "uno"]);
    expect(l.istantanea().testiAnnunci.get("uno")).toBe("Testo uno intero");
    expect(l.istantanea().problemaAnnunci).toBe("rete");
    expect(server.aperture).toEqual([]); // scaricarlo non è aprirlo
    expect(nuovi(l)).toBe(2);
    p.avanza(60_000);
    const quando = iso(l.adesso());
    await l.annuncioAperto(voce(l, "uno"));
    p.avanza(60_000);
    await l.annuncioAperto(voce(l, "uno")); // riaperto: vale la prima
    expect(nuovi(l)).toBe(1);

    const m = nuovo();
    await m.avvia();
    expect(nuovi(m)).toBe(1);
    p.avanza(3 * ORA);
    server.rete = true;
    await m.aggiornaAnnunci();
    await m.aggiornaAnnunci();
    await m.aggiornaAnnunci();
    expect(server.aperture).toEqual([{ id: "uno", quando }]);
    expect(voce(m, "uno").opened_at).toBe(quando);
    expect([m.istantanea().annunciAperti.size, copieDi("annuncio_aperto"), nuovi(m)]).toEqual([0, [], 1]);
    expect(errori).toEqual([]);
  });

  it("i testi si scaricano una volta; uno che manca si dice e si ritenta", async () => {
    for (let i = 0; i < 6; i += 1) server.annuncio(`a${i}`);
    server.statoTesti = 500;
    const l = nuovo();
    await l.aggiornaAnnunci();
    expect(l.istantanea().problemaAnnunci).toBe("errore");
    server.statoTesti = 200;
    await l.aggiornaAnnunci();
    expect([l.istantanea().problemaAnnunci, l.istantanea().testiAnnunci.size]).toEqual([null, 6]);
    server.testiLetti = [];
    await l.aggiornaAnnunci();
    expect(server.testiLetti).toEqual([]);
  });
});

describe("prima apertura (CA-CHT-011-01)", () => {
  it("con la rete la sede lo sa subito; la risposta persa si ripete con la stessa ora", async () => {
    server.annuncio("uno");
    const l = nuovo();
    await l.aggiornaAnnunci();
    server.perdiRisposta = true;
    await l.annuncioAperto(voce(l, "uno"));
    const quando = server.di("uno").opened_at;
    expect(quando).toBe(iso(l.adesso()));
    expect(copieDi("annuncio_aperto")).toEqual(["uno"]);
    p.avanza(60_000);
    await l.aggiornaAnnunci();
    expect([server.di("uno").opened_at, copieDi("annuncio_aperto"), server.aperture.length]).toEqual([quando, [], 1]);
  });

  it("due telefoni: vale la prima apertura, anche se arriva dopo; l'altro telefono non lo mostra più da leggere", async () => {
    server.annuncio("uno");
    const [a, b] = [nuovo(), nuovo(new ArchivioCopieMemoria())];
    await a.aggiornaAnnunci();
    await b.aggiornaAnnunci();
    server.rete = false;
    const prima = iso(a.adesso());
    await a.annuncioAperto(voce(a, "uno"));
    p.avanza(ORA);
    server.rete = true;
    await b.annuncioAperto(voce(b, "uno"));
    expect(server.di("uno").opened_at).not.toBe(prima);
    await a.aggiornaAnnunci();
    expect(server.di("uno").opened_at).toBe(prima);
    await a.aggiornaAnnunci();
    await b.aggiornaAnnunci();
    expect([nuovi(a), nuovi(b), a.istantanea().annunciAperti.size, b.istantanea().annunciAperti.size]).toEqual([0, 0, 0, 0]);
    await b.annuncioAperto(voce(b, "uno")); // già detto
    expect(server.aperture).toHaveLength(2);
  });

  it("un'apertura che la sede rifiuta non resta appesa: riaprendolo adesso conta", async () => {
    server.annuncio("uno");
    const l = nuovo();
    await l.aggiornaAnnunci();
    server.rete = false;
    await l.annuncioAperto(voce(l, "uno")); // in quel momento lavorava in un'altra sede, e il telefono non lo sapeva
    server.rete = true;
    server.statoAperture = 404;
    await l.aggiornaAnnunci();
    expect([copieDi("annuncio_aperto"), nuovi(l)]).toEqual([[], 1]);
    server.statoAperture = 204;
    p.avanza(ORA);
    await l.annuncioAperto(voce(l, "uno"));
    expect(server.di("uno").opened_at).toBe(iso(l.adesso()));
  });

  it("un errore della sede non perde l'apertura; un orologio indietro non la mette prima della pubblicazione", async () => {
    server.annuncio("uno", { published_at: iso(T0 + 5 * ORA) });
    const l = nuovo();
    await l.aggiornaAnnunci();
    server.statoAperture = 500;
    await l.annuncioAperto(voce(l, "uno"));
    expect(copieDi("annuncio_aperto")).toEqual(["uno"]);
    server.statoAperture = 204;
    await l.aggiornaAnnunci();
    expect(server.di("uno").opened_at).toBe(iso(T0 + 5 * ORA));
  });
});

describe("scadenza, archivio e cambio di sede (CA-CHT-012-01, CA-CHT-014-01)", () => {
  it("quello scaduto non vale più anche senza rete; quello archiviato sparisce con il suo testo alla prima lettura", async () => {
    server.annuncio("scade", { expires_at: iso(T0 + ORA) });
    server.annuncio("resta");
    const l = nuovo();
    await l.aggiornaAnnunci();
    server.rete = false;
    p.avanza(ORA);
    expect(attivi(l)).toEqual(["resta"]);
    expect(annunciVisti(l.istantanea(), l.adesso()).scaduti.map((a) => a.id)).toEqual(["scade"]);
    expect(nuovi(l)).toBe(1);
    server.rete = true;
    server.di("resta").archived_at = iso(l.adesso());
    await l.aggiornaAnnunci();
    expect([attivi(l), copieDi("annuncio_testo"), l.istantanea().testiAnnunci.size]).toEqual([[], [], 0]);
  });

  it("l'archivio si legge a pagine e non resta sul telefono", async () => {
    for (let i = 0; i < 21; i += 1) server.annuncio(`v${i}`, { archived_at: iso(T0) });
    const l = nuovo();
    await l.aggiornaAnnunci();
    const uno = await l.archivioAnnunci();
    if (uno.tipo !== "ok") throw new Error("non letto");
    expect([uno.dati.items.length, uno.dati.has_more]).toEqual([20, true]);
    const due = await l.archivioAnnunci(uno.dati.items.at(-1)!.id);
    expect(due.tipo === "ok" && due.dati.items.map((a) => a.id)).toEqual(["v0"]);
    expect(await l.annuncioIntero("v0")).toMatchObject({ tipo: "ok", dati: { body: "Testo v0 intero" } });
    expect(copieDi("annuncio_testo")).toEqual([]);
    server.rete = false;
    expect(await l.archivioAnnunci()).toEqual({ tipo: "rete" });
  });

  it("rileggere l'inizio dell'archivio aggiunge i nuovi e tiene le pagine già caricate", () => {
    const voci = (...ids: string[]) => ids.map((id) => ({ id, title: "T", preview: "P", author_name: "A", published_at: iso(T0), expires_at: null, archived_at: iso(T0), opened_at: null }));
    const pagina = (has_more: boolean, ...ids: string[]) => ({ site: null, items: voci(...ids), has_more, as_of: iso(T0) });
    const ids = (x: ReturnType<typeof unisciArchivio>) => [x.voci.map((a) => a.id).join(""), x.altri];
    expect(ids(unisciArchivio(null, pagina(true, "c", "b")))).toEqual(["cb", true]);
    expect(ids(unisciArchivio({ voci: voci("c", "b", "a"), altri: false }, pagina(true, "d", "c")))).toEqual(["dcba", false]);
    expect(ids(unisciArchivio({ voci: voci("b", "a"), altri: false }, pagina(true, "f", "e")))).toEqual(["fe", true]); // in mezzo ne mancherebbero
  });

  it("al cambio di sede i testi di prima spariscono, ma l'apertura fatta senza rete arriva lo stesso", async () => {
    server.annuncio("vecchia");
    server.annuncio("nuova", { sede: "s-2" });
    const l = nuovo();
    await l.aggiornaAnnunci();
    server.rete = false;
    await l.annuncioAperto(voce(l, "vecchia"));
    server.sede = "s-2";
    server.rete = true;
    await l.aggiornaAnnunci();
    expect([attivi(l), copieDi("annuncio_testo"), copieDi("annuncio_aperto")]).toEqual([["nuova"], ["nuova"], []]);
    expect(server.di("vecchia").opened_at).not.toBeNull();
  });
});

it("senza permesso gli annunci spariscono dal telefono e si riprova di rado; aggiornando a mano subito", async () => {
  server.annuncio("uno");
  const l = nuovo();
  await l.aggiornaAnnunci();
  server.statoAperture = 500;
  await l.annuncioAperto(voce(l, "uno"));
  server.statoAperture = 204;
  server.stato = 403;
  await l.aggiornaAnnunci();
  expect(copieDi("annuncio_aperto")).toEqual(["uno"]); // da dire se il permesso torna
  expect([l.istantanea().annunci, l.istantanea().problemaAnnunci, copieDi("annunci"), copieDi("annuncio_testo")]).toEqual([null, "negato", [], []]);
  server.stato = 200;
  server.elenchi = 0;
  p.avanza(60_000);
  await l.aggiornaAnnunci();
  expect(server.elenchi).toBe(0);
  await l.aggiornaAnnunci(true);
  expect([attivi(l), l.istantanea().problemaAnnunci]).toEqual([["uno"], null]);
  expect(server.di("uno").opened_at).not.toBeNull();
});

describe("testi e risposte", () => {
  const a: Annuncio = { id: "x", title: "T", preview: "P", author_name: "Anna Ufficio", published_at: "2026-12-14T09:00:00Z", expires_at: "2026-12-24T23:00:00Z", archived_at: null, opened_at: null };
  it("la validità finisce l'ultimo giorno della sede, compreso", () => {
    expect(firma(a, "Europe/Rome")).toBe("Anna Ufficio, lunedì 14 dicembre");
    expect(validita(a, "Europe/Rome", Date.parse(a.published_at))).toBe("Vale fino a giovedì 24 dicembre compreso.");
    expect(validita(a, "Europe/Rome", Date.parse(a.expires_at!))).toBe("In archivio: non vale più.");
    expect(validita({ expires_at: null, archived_at: null }, "Europe/Rome", 0)).toBeNull();
    expect(validita({ expires_at: null, archived_at: a.published_at }, "Europe/Rome", 0)).toBe("In archivio: non vale più.");
  });
  it("una risposta senza la forma giusta non passa per buona", () => {
    const buona: Annunci = { site: null, items: [a], has_more: false, as_of: a.published_at };
    expect(validaAnnunci(buona)).toBe(buona);
    for (const x of [null, [], { ...buona, items: null }, { ...buona, site: {} }, { ...buona, as_of: "ieri" }, { ...buona, items: [{ ...a, expires_at: undefined }] }, { ...buona, items: [{ ...a, title: 3 }] }]) expect(validaAnnunci(x)).toBeNull();
    expect(validaIntero(a)).toBeNull();
    expect(validaIntero({ ...a, body: "B" })).toMatchObject({ body: "B" });
  });
});
