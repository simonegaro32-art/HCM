/**
 * Avvisi, segnalazioni, profilo e turni nell'app (W-APP-008, W-APP-007, W-STA-012, W-APP-006). Coda, copia locale e invio veri;
 * server finto. Dati sintetici.
 */
import { beforeEach, describe, expect, it } from "vitest";

import { conLetti, perQuando, testoBanda, titoloAvviso, validaAvvisi, type Avviso } from "../src/avvisi/avvisi-pura";
import { ArchivioFileMemoria } from "../src/file/file-pura";
import { ArchivioCopieMemoria } from "../src/lavoro/copia-pura";
import { avvisiVisti, esitoVoce, Lavoro, NonPossibile } from "../src/lavoro/lavoro-pura";
import { assenzeDel, finestraTurni, giorniPeriodo, orarioTurno, turnoAdesso, turnoDiAdesso, validaProfilo, validaTurni, type Turni } from "../src/profilo/profilo-pura";
import { descriviSegnalazione, TIPO_FINE_TURNO, TIPO_IMPREVISTO } from "../src/segnala/segnala-pura";
import { ArchivioMemoria, AzioneNegata, Coda } from "../src/sync/coda";
import { trasportoHttp } from "../src/sync/trasporto";
import { portaDiProva, T0 } from "./aiuti-porta";

const AMBITO = { tenantId: "t-1", accountId: "a-1" };
const iso = (ms: number) => new Date(ms).toISOString();
const avviso = (id: string, x: Partial<Avviso> = {}): Avviso => ({
  id, site_name: "Sede sintetica", timezone: "Europe/Rome", category: "visita", code: "visita_spostata", severity: "importante", starts_at: iso(T0 + 3_600_000), visit_id: "v-a", last_at: "2026-12-07T09:59:00.123456Z", read: false, ...x,
});
const PROFILO = {
  username: "ada", as_of: iso(T0),
  operator: { code: "OP-1", first_name: "Ada", last_name: "Finta", qualifications: ["Infermiera"], main_site: { id: "s-1", name: "Sede A", timezone: "Europe/Rome" }, current_site: { id: "s-2", name: "Sede B", timezone: "Europe/Rome" }, transfers: [{ site_name: "Sede B", timezone: "Europe/Rome", starts_at: iso(T0 - 1), ends_at: iso(T0 + 86_400_000), current: true }] },
};
const TURNI: Turni = {
  timezone: "Europe/Rome", absences: [],
  items: [{ service_date: "2026-12-07", site_name: "Sede B", timezone: "Europe/Rome", segments: [
    { kind: "lavoro", starts_at: "2026-12-07T07:00:00Z", ends_at: "2026-12-07T11:00:00Z" }, { kind: "pausa", starts_at: "2026-12-07T11:00:00Z", ends_at: "2026-12-07T11:30:00Z" }, { kind: "lavoro", starts_at: "2026-12-07T11:30:00Z", ends_at: "2026-12-07T13:00:00Z" },
  ] }],
};

interface Comando { client_event_id: string; type: string; target_id: string; occurred_at: string; payload: Record<string, string> }
let rete: boolean;
let statoAvvisi: number;
let statoProfilo: number;
let avvisi: Avviso[];
let visite: Record<string, unknown>[];
let letture: { id: string; last_at: string }[];
let comandi: Map<string, Comando>;
let doppi: number;
let perdi: number;
let chieste: string[];
let archivio: ArchivioMemoria;
let copie: ArchivioCopieMemoria;
let p: ReturnType<typeof portaDiProva>;
let n = 0;

const fetchFinto = async (u: string, i?: RequestInit): Promise<Response> => {
  if (!rete) throw new TypeError("rete");
  const url = new URL(u);
  const json = (corpo: unknown, stato = 200) => new Response(stato === 204 ? null : JSON.stringify(corpo), { status: stato });
  const via = url.pathname.replace("/api/v1/me", "");
  chieste.push(via);
  if (via === "/agenda") return json({ items: visite.map((v) => ({ ...v, address: "Via Prova 1", city: "Città Finta" })), truncated: false, as_of: iso(T0) });
  if (via.startsWith("/visits/")) return json(visite.find((v) => `/visits/${String(v["id"])}` === via) ?? {}, visite.length ? 200 : 404);
  if (via === "/checklists/daily") return json({ service_date: "2026-12-07", checklists: [] });
  if (via === "/notifications") return statoAvvisi === 200 ? json({ items: avvisi, unread_count: avvisi.filter((a) => !a.read).length, on_shift: true, as_of: iso(T0) }) : json({}, statoAvvisi);
  const letto = /^\/notifications\/([^/]+)\/read$/.exec(via);
  if (letto) {
    const { last_at } = JSON.parse(String(i?.body)) as { last_at: string };
    letture.push({ id: letto[1]!, last_at });
    avvisi = avvisi.map((a) => (a.id === letto[1] && a.last_at === last_at ? { ...a, read: true } : a));
    return json(null, 204);
  }
  if (via === "/profile") return json(PROFILO, statoProfilo);
  if (via === "/shifts") return json({ ...TURNI, as_of: iso(T0) }, statoProfilo);
  if (via === "/sync/commands") {
    const { commands } = JSON.parse(String(i?.body)) as { commands: Comando[] };
    const results = commands.map((c) => {
      const gia = comandi.has(c.client_event_id);
      if (gia) doppi += 1;
      comandi.set(c.client_event_id, c);
      return { client_event_id: c.client_event_id, outcome: gia ? "duplicate" : "applied", code: null };
    });
    if (perdi-- > 0) throw new TypeError("rete");
    return json({ results });
  }
  return json({}, 404);
};
function nuovo(): Lavoro {
  const l: Lavoro = new Lavoro({
    ambito: AMBITO, file: new ArchivioFileMemoria(), nuovoId: () => crypto.randomUUID(), copie, base: "http://x", fetch: fetchFinto, trasporto: trasportoHttp("http://x", fetchFinto), vista: p.porta.vista, istanti: p.porta.istanti, attiva: () => true,
    coda: new Coda({ archivio, porta: p.porta, ambito: AMBITO, nuovoId: () => `e${++n}`, ora: () => p.stato.sistema, suConferma: (v) => l.confermata(v) }),
    oraServerStimata: () => (p.stato.titolo === null ? null : p.stato.sistema), handshakeRiuscito: () => p.stato.handshake,
    ricontrolla: async () => { if (rete) p.stato.handshake = true; }, suReteAssente: () => { p.stato.handshake = false; },
  });
  return l;
}
beforeEach(() => {
  rete = true;
  statoAvvisi = statoProfilo = 200;
  [avvisi, visite, letture, comandi, doppi, perdi, chieste] = [[], [], [], new Map(), 0, 0, []];
  archivio = new ArchivioMemoria();
  copie = new ArchivioCopieMemoria();
  p = portaDiProva();
});
const daLeggere = (l: Lavoro) => avvisiVisti(l.istantanea()).filter((a) => !a.read).map((a) => a.id);

describe("centro avvisi (CA-APP-008-01)", () => {
  it("urgenti da leggere in cima, conteggio e collegamento; senza rete e dopo un riavvio si rivedono", async () => {
    avvisi = [avviso("a1"), avviso("a2", { read: true, severity: "urgente" }), avviso("a3", { severity: "urgente", code: "visita_annullata", visit_id: null })];
    await nuovo().giro();
    rete = false;
    const l = nuovo();
    await l.giro();
    const visti = avvisiVisti(l.istantanea());
    expect(visti.map((a) => a.id)).toEqual(["a3", "a1", "a2"]);
    expect(visti.map((a) => a.visit_id)).toEqual([null, "v-a", "v-a"]);
    expect(daLeggere(l)).toEqual(["a3", "a1"]);
    expect(l.istantanea().problemaAvvisi).toBe("rete");
  });

  it("letto senza rete: vale subito, resta dopo un riavvio e la sede lo sa quando torna la rete, una volta", async () => {
    avvisi = [avviso("a1")];
    const l = nuovo();
    await l.giro();
    rete = false;
    await l.avvisoLetto(avvisiVisti(l.istantanea())[0]!);
    const m = nuovo();
    await m.giro();
    expect(daLeggere(m)).toEqual([]);
    expect(letture).toEqual([]);
    rete = true;
    await m.giro();
    expect(letture).toEqual([{ id: "a1", last_at: "2026-12-07T09:59:00.123456Z" }]);
    await m.giro();
    await m.giro();
    expect(letture).toHaveLength(1);
    expect(m.istantanea().letti.size).toBe(0);
    expect(daLeggere(m)).toEqual([]);
  });

  it("una novità arrivata dopo la lettura è di nuovo da leggere, e il segno vecchio non parte più", async () => {
    avvisi = [avviso("a1")];
    const l = nuovo();
    await l.giro();
    rete = false;
    await l.avvisoLetto(avvisiVisti(l.istantanea())[0]!);
    rete = true;
    avvisi = [avviso("a1", { last_at: "2026-12-07T10:05:00.000001Z" })];
    await l.giro();
    expect(daLeggere(l)).toEqual(["a1"]);
    expect(letture).toEqual([]);
  });

  it("aprire la scheda di una visita segna letti solo i suoi avvisi", async () => {
    avvisi = [avviso("a1"), avviso("a2", { visit_id: "v-b" }), avviso("a3", { visit_id: null })];
    const l = nuovo();
    await l.giro();
    await l.avvisiDellaVisita("v-a");
    expect(daLeggere(l)).toEqual(["a2", "a3"]);
  });

  it("permesso tolto: gli avvisi spariscono anche dal telefono; un guasto lascia quelli di prima", async () => {
    avvisi = [avviso("a1")];
    const l = nuovo();
    await l.giro();
    statoAvvisi = 500;
    await l.giro();
    expect(daLeggere(l)).toEqual(["a1"]);
    expect(l.istantanea().problemaAvvisi).toBe("errore");
    statoAvvisi = 403;
    await l.giro();
    expect(l.istantanea()).toMatchObject({ avvisi: null, problemaAvvisi: "negato" });
    expect([...copie.righe.values()].some((r) => r.copia.tipo === "avvisi")).toBe(false);
  });

  it("testi senza dati personali; una risposta con una forma inattesa non si mostra", () => {
    expect(titoloAvviso({ code: "visita_annullata" })).toBe("Visita annullata: non andare");
    expect(titoloAvviso({ code: "novita_futura" })).toBe("Novità dalla sede");
    expect(perQuando(avviso("a"), T0)).toBe("Per la visita di oggi alle 12:00");
    expect(perQuando(avviso("a", { starts_at: "2026-12-08T08:00:00Z" }), T0)).toBe("Per la visita di martedì 8 dicembre alle 09:00");
    const buona = { items: [avviso("a")], unread_count: 1, on_shift: false, as_of: iso(T0) };
    expect(validaAvvisi(buona)).not.toBeNull();
    for (const guasta of [null, { ...buona, on_shift: "si" }, { ...buona, items: [{ ...avviso("a"), severity: "boh" }] }, { ...buona, items: [{ ...avviso("a"), last_at: "ieri" }] }]) expect(validaAvvisi(guasta)).toBeNull();
    expect(conLetti({ ...buona, items: [avviso("a")] }, new Map([["a", "altro"]]))[0]!.read).toBe(false);
  });
});

describe("segnalazioni (CA-APP-007-01, CA-STA-012-01)", () => {
  it("un imprevisto senza rete resta sul telefono e arriva una volta sola, anche se la risposta si perde", async () => {
    const l = nuovo();
    await l.giro();
    rete = false;
    const voce = await l.segnala({ tipo: "imprevisto", categoria: "traffico", nota: "  strada\n chiusa ", visita: "v-a" });
    await l.invia();
    expect(esitoVoce(l.istantanea(), voce)).toEqual({ tipo: "in_attesa" });
    const m = nuovo();
    rete = true;
    perdi = 1;
    await m.giro(true);
    await m.giro(true);
    expect([...comandi.values()]).toEqual([expect.objectContaining({ client_event_id: voce, target_id: voce, type: TIPO_IMPREVISTO, occurred_at: iso(T0), payload: { category: "traffico", note: "strada chiusa", visit_id: "v-a" } })]);
    expect(doppi).toBe(1);
    expect(esitoVoce(m.istantanea(), voce)).toEqual({ tipo: "inviata" });
  });

  it("la fine del turno non si segnala due volte finché la prima aspetta, né con una visita aperta; dopo un errore si può", async () => {
    visite = [{
      id: "v-a", site_id: "s-1", site_name: "S", timezone: "Europe/Rome", service_date: "2026-12-07", agreed_start: iso(T0), expected_start: iso(T0), delay: null, duration_s: 1800, patient_name: null, service_name: "Prelievo", priority: "ordinaria", operators: [], vehicle: null,
      execution_state: "arrivata", execution: null, revision: "r", modified: false, version: 1, confirmation_state: "confermata", execution_events: [], actions_from: iso(T0 - 1), actions_until: iso(T0 + 9e6), agreement_revision: 1, equipment: [],
      address: { street: "Via", civic: "1", city: "C", postal_code: null, floor: null, lift: null, parking: null, intercom: null, access_notes: null, contact_name: null, contact_phone: null },
    }];
    const l = nuovo();
    await l.giro();
    await expect(l.segnala({ tipo: "fine_turno", motivo: "altro" })).rejects.toEqual(new NonPossibile("visita_da_chiudere"));
    await l.segnala({ tipo: "imprevisto", categoria: "sicurezza" }); // un imprevisto invece sì
    rete = false;
    await l.registra("v-a", { azione: "inizio" });
    await l.registra("v-a", { azione: "fine" });
    await l.segnala({ tipo: "fine_turno", motivo: "motivo_personale" });
    await expect(l.segnala({ tipo: "fine_turno", motivo: "altro" })).rejects.toEqual(new NonPossibile("gia_segnalata"));
    rete = true;
    await l.giro(true);
    // l'ufficio può aver annullato la prima: dopo l'invio se ne può fare un'altra
    await l.segnala({ tipo: "fine_turno", motivo: "mezzo" });
    await l.giro(true);
    expect([...comandi.values()].map((c) => c.type)).toEqual([TIPO_IMPREVISTO, "visit.started", "visit.completed", TIPO_FINE_TURNO, TIPO_FINE_TURNO]);
    expect([...comandi.values()].at(-1)!.payload).toEqual({ reason: "mezzo" });
  });

  it("a titolo scaduto non si salva nulla e lo si dice", async () => {
    const l = nuovo();
    await l.giro();
    rete = false;
    p.avanza(25 * 3_600_000);
    await expect(l.segnala({ tipo: "imprevisto", categoria: "altro" })).rejects.toBeInstanceOf(AzioneNegata);
    expect(l.istantanea().inAttesa).toHaveLength(0);
  });

  it("nell'elenco delle registrazioni si legge che cosa si era segnalato", () => {
    expect(descriviSegnalazione(TIPO_IMPREVISTO, { category: "accesso" }, " alle 10:00")).toBe("Imprevisto alle 10:00: Non riesco ad arrivare o a entrare");
    expect(descriviSegnalazione(TIPO_IMPREVISTO, undefined, "")).toBe("Imprevisto");
    expect(descriviSegnalazione(TIPO_FINE_TURNO, { reason: "altro" }, " alle 10:00")).toBe("Turno finito prima alle 10:00");
  });
});

describe("profilo e turni (CA-APP-006-01)", () => {
  it("si leggono a ogni apertura del profilo, ogni 15 minuti dal giro automatico, e restano senza rete", async () => {
    const l = nuovo();
    await l.giro();
    await l.giro();
    expect(chieste.filter((x) => x === "/profile")).toHaveLength(1);
    await l.aggiornaProfilo();
    expect(chieste.filter((x) => x === "/shifts")).toHaveLength(2);
    p.avanza(16 * 60_000);
    await l.giro();
    expect(chieste.filter((x) => x === "/profile")).toHaveLength(3);
    rete = false;
    const m = nuovo();
    await m.giro();
    expect(m.istantanea()).toMatchObject({ problemaProfilo: "rete", profilo: { dati: { operator: { current_site: { name: "Sede B" } } } }, turni: { dati: { items: [{ service_date: "2026-12-07" }] }, finestra: { da: "2026-11-30", a: "2027-01-10" } } });
  });

  it("permesso tolto: profilo e turni si tolgono dal telefono", async () => {
    const l = nuovo();
    await l.giro();
    statoProfilo = 403;
    await l.aggiornaProfilo();
    expect(l.istantanea()).toMatchObject({ profilo: null, turni: null, problemaProfilo: "negato" });
    expect([...copie.righe.values()].map((r) => r.copia.tipo)).not.toContain("turni");
  });

  it("oggi, settimana e mese stanno sempre nei giorni letti", () => {
    for (const oggi of ["2026-12-07", "2027-01-31", "2027-02-01", "2028-02-29", "2026-08-31", "2026-05-31"]) {
      const f = finestraTurni(oggi);
      for (const g of [...giorniPeriodo("oggi", oggi), ...giorniPeriodo("settimana", oggi), ...giorniPeriodo("mese", oggi)]) expect(g >= f.da && g <= f.a, `${oggi} ${g}`).toBe(true);
    }
    expect(giorniPeriodo("mese", "2028-02-10")).toHaveLength(29);
    expect(giorniPeriodo("settimana", "2026-12-09")[0]).toBe("2026-12-07");
  });

  it("orari a parole, turno di adesso e assenze", () => {
    const t = TURNI.items[0]!;
    expect(orarioTurno(t)).toBe("08:00–14:00, pausa 12:00–12:30");
    expect(orarioTurno({ ...t, segments: [t.segments[2]!, t.segments[0]!] })).toBe("08:00–12:00 e 12:30–14:00");
    expect(turnoDiAdesso(TURNI, Date.parse("2026-12-07T11:10:00Z"))?.fine).toBe("2026-12-07T13:00:00Z");
    expect(turnoDiAdesso(TURNI, Date.parse("2026-12-07T13:00:00Z"))).toBeNull();
    const con = (starts_at: string, ends_at: string | null): Turni => ({ ...TURNI, absences: [{ starts_at, ends_at }] });
    expect(turnoDiAdesso(con("2026-12-07T10:00:00Z", null), Date.parse("2026-12-07T11:10:00Z"))).toBeNull();
    expect(assenzeDel(con("2026-12-07T10:00:00Z", "2026-12-07T13:00:00Z"), "2026-12-07")).toEqual(["Assente dalle 11:00 alle 14:00"]);
    expect(assenzeDel(con("2026-12-06T23:00:00Z", "2026-12-07T23:00:00Z"), "2026-12-07")).toEqual(["Assente tutto il giorno"]);
    const lunga = con("2026-12-06T10:00:00Z", "2026-12-08T09:00:00Z");
    expect(["2026-12-05", "2026-12-06", "2026-12-07", "2026-12-08", "2026-12-09"].map((g) => assenzeDel(lunga, g))).toEqual([[], ["Assente dalle 11:00 in poi"], ["Assente tutto il giorno"], ["Assente fino alle 10:00"], []]);
  });

  it("una forma inattesa non si mostra", () => {
    expect(validaProfilo(PROFILO)).not.toBeNull();
    expect(validaProfilo({ ...PROFILO, operator: { ...PROFILO.operator, qualifications: [1] } })).toBeNull();
    expect(validaProfilo({ username: "ada", operator: null })).not.toBeNull();
    expect(validaTurni({ ...TURNI, items: [{ ...TURNI.items[0]!, segments: [{ kind: "ferie", starts_at: iso(T0), ends_at: iso(T0) }] }] })).toBeNull();
  });
});

describe("in turno anche senza rete", () => {
  it("la risposta della sede resta ferma, l'ora no", () => {
    const durante = Date.parse("2026-12-07T10:00:00Z");
    const dopo = Date.parse("2026-12-07T13:30:00Z");
    const in_ = (on_shift: boolean, as_of: number, t: Turni | null, ora: number) => turnoAdesso({ on_shift, as_of: iso(as_of) }, t, ora).turno;
    expect([in_(true, 0, TURNI, durante), in_(true, 0, TURNI, dopo), in_(false, durante - 30_000, TURNI, durante), in_(true, 0, null, dopo), in_(true, dopo - 30_000, TURNI, dopo)]).toEqual([true, false, false, false, true]);
  });
  it("la striscia solo in turno e mai per una notizia informativa", () => {
    const letto = avviso("c", { read: true });
    expect(testoBanda([avviso("a"), letto], true)).toBe("Visita spostata.");
    expect(testoBanda([avviso("a"), avviso("b")], true)).toBe("2 avvisi da leggere. Visita spostata.");
    expect([testoBanda([avviso("a")], false), testoBanda([avviso("a", { severity: "informativa" }), letto], true)]).toEqual([null, null]);
  });
});
