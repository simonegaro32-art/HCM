// Pianificazione dal dettaglio richiesta (W-HUB-006, UI-REQ-05/07): ricerca slot (5 + «Altri slot»), «Altre date», esiti
// spiegati, serie, anteprima e conferma con verifica col paziente per occorrenza, Idempotency-Key riusata nei retry,
// If-Match = digest, 409/412 con «Aggiorna proposta», esito del server distinto dalla proposta. Fetch finto, nessuna rete.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { creaClient } from "../../src/api/client";
import { ProviderSede, type ContestoSede } from "../../src/contesto/sede";
import Richieste from "../../src/pagine/Richieste";
import { aOraLocale } from "../../src/richieste/modello";
import { altriSlot, cercaSlot, confermaProposta } from "../../src/richieste/pianApi";
import { costruisciConferma, erroreVerifica, operatoriDellaSerie, selezioneRimasta, verificaVuota, type Bozze } from "../../src/richieste/pianModello";
import { motiviScarto, serveAggiornare, spiegaEsito, testoErrorePian, testoRiesame } from "../../src/richieste/pianTesti";
import { problema, sedeA, TENANT } from "./servitore";
import { creaServitoreRichieste, R2, type OpzioniRichieste } from "./servitoreRichieste";

const consoleSpia = () => (["log", "info", "warn", "error", "debug"] as const).map((m) => vi.spyOn(console, m).mockImplementation(() => undefined));
beforeEach(() => { consoleSpia(); });
afterEach(() => { cleanup(); vi.restoreAllMocks(); localStorage.clear(); sessionStorage.clear(); });

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const O1 = "f0000000-0000-4000-8000-000000000001";
const O2 = "f0000000-0000-4000-8000-000000000002";
const O3 = "f0000000-0000-4000-8000-000000000003";
const ADESSO = Date.parse("2026-12-14T09:00:00Z");
const cambio = (o: string, inizio: string) => ({ occurrence_id: o, proposed_start: inizio, proposed_end: inizio.replace("T08", "T09"), duration_s: 1800, vehicle_id: "b1000000-0000-4000-8000-000000000001", planned_departure: inizio, planned_return: inizio, assignments: [] });

async function apri(opz: OpzioniRichieste = {}) {
  const s = creaServitoreRichieste({ priorita: "ordinaria", ...opz });
  const contesto: ContestoSede = { tenantId: TENANT, accountId: "22222222-2222-4222-8222-222222222222", sede: sedeA, leggiBozza: () => "", scriviBozza: () => undefined, sessioneScaduta: vi.fn(), sedeNonValida: vi.fn() };
  render(<ProviderSede value={contesto}><Richieste client={creaClient("http://api.prova", s.fetchFinto)} suNegato={vi.fn()} /></ProviderSede>);
  const riga = (await screen.findAllByText("Marco Verdi"))[0]!.closest("tr") as HTMLElement;
  fireEvent.click(within(riga).getByRole("button", { name: /^Apri la richiesta/ }));
  await screen.findByRole("heading", { name: /^Richiesta di / });
  await screen.findByRole("table", { name: /Occorrenze della richiesta/ });
  return s;
}
const clic = (n: string | RegExp) => fireEvent.click(screen.getByRole("button", { name: n }));
const cerca = async (data = "21/12/2026") => { clic(new RegExp(`^Cerca slot per il ${data}`)); await screen.findByRole("heading", { name: /^Risultato della ricerca/ }); };
const POST = (s: { chiamate: { metodo: string; percorso: string }[] }, fine: string) => s.chiamate.filter((c) => c.metodo === "POST" && c.percorso.endsWith(fine));

describe("modello e testi", () => {
  const bozzaOk = { canale: "telefono", esito: "accettato", quando: "2026-12-14T09:50" } as const;
  const cambi = [cambio(O2, "2026-12-23T08:00:00Z"), cambio(O1, "2026-12-21T08:00:00Z"), cambio(O3, "2026-12-28T08:00:00Z")];

  test("corpo: solo le occorrenze spuntate, in ordine di data, una verifica ciascuna con l'istante nel fuso della sede", () => {
    const bozze: Bozze = { [O1]: { ...bozzaOk }, [O2]: { ...bozzaOk, canale: "di_persona" } };
    const r = costruisciConferma(cambi, new Set([O2, O1]), bozze, "Europe/Rome", ADESSO);
    expect(r.ok).toBe(true);
    if (!r.ok) return;
    expect(r.corpo.selected_occurrence_ids).toEqual([O1, O2]);
    expect(r.corpo.patient_verifications.map((v) => [v.occurrence_id, v.channel, v.outcome, v.declared_at])).toEqual([
      [O1, "telefono", "accettato", "2026-12-14T09:50:00+01:00"], [O2, "di_persona", "accettato", "2026-12-14T09:50:00+01:00"],
    ]);
  });

  test("errori per occorrenza: manca canale, esito non accettato, futuro, oltre 72 ore; nessuna selezione", () => {
    const bozze: Bozze = {
      [O1]: verificaVuota(),
      [O2]: { canale: "telefono", esito: "rifiutato", quando: "2026-12-14T09:50" },
      [O3]: { ...bozzaOk, quando: "2026-12-14T11:00" },
    };
    const r = costruisciConferma(cambi, new Set([O1, O2, O3]), bozze, "Europe/Rome", ADESSO);
    expect(r.ok).toBe(false);
    if (r.ok) return;
    expect(Object.keys(r.errori).sort()).toEqual([O1, O2, O3]);
    expect(r.errori[O1]).toMatch(/canale/);
    expect(r.errori[O2]).toMatch(/non ha accettato/);
    expect(r.errori[O3]).toMatch(/futuro/);
    expect(erroreVerifica({ ...bozzaOk, quando: "2026-12-10T09:00" }, "Europe/Rome", ADESSO)).toMatch(/72 ore/);
    expect(erroreVerifica({ ...bozzaOk, quando: "" }, "Europe/Rome", ADESSO)).toMatch(/data e ora/);
    const vuota = costruisciConferma(cambi, new Set(), {}, "Europe/Rome", ADESSO);
    expect(vuota.ok).toBe(false);
  });

  test("selezione dopo l'aggiornamento: restano solo le occorrenze ancora nella proposta", () => {
    expect([...selezioneRimasta(new Set([O1, O2]), [cambio(O2, "2026-12-23T08:00:00Z"), cambio(O3, "2026-12-28T08:00:00Z")])]).toEqual([O2]);
  });

  test("esiti spiegati in italiano semplice e senza codici tecnici", () => {
    expect(spiegaEsito("DATA_UNAVAILABLE", false)).toMatch(/coordinate della sede/);
    expect(spiegaEsito("DATA_UNAVAILABLE", false)).toMatch(/servizio dei tempi di viaggio non risponde.*già confermate restano/);
    expect(spiegaEsito("TIME_LIMIT_FEASIBLE", true)).toMatch(/5 secondi/);
    expect(spiegaEsito("TIME_LIMIT_NO_SOLUTION", false)).toMatch(/cerca di nuovo/);
    expect(spiegaEsito("SEARCH_EXHAUSTED_SUBDOMAIN", false)).toMatch(/nessuno è libero/);
    expect(spiegaEsito("SEARCH_EXHAUSTED_SUBDOMAIN", true)).toBeUndefined();
    expect(spiegaEsito("FEASIBLE", true)).toBeUndefined();
    expect(spiegaEsito("OPTIMAL", true, true)).toBeUndefined();
    expect(spiegaEsito("INFEASIBLE_PROVEN", false, true)).toMatch(/nemmeno da sola/);
    expect(spiegaEsito("SEARCH_EXHAUSTED_SUBDOMAIN", false, true)).toMatch(/non insieme alle altre/);
    expect(spiegaEsito("SEARCH_EXHAUSTED_SUBDOMAIN", false, true, { cambio_mezzo: 4 })).toMatch(/cambiasse veicolo.*Cambia a mano/);
    // un guasto non e mai «impossibile»
    expect(spiegaEsito("ERROR", false)).toMatch(/Non vuol dire che non ci siano orari/);
    expect(motiviScarto({ fuori_turno: 2, sovrapposizione: 5 })).toEqual(["gli operatori hanno già un altro impegno (5 orari)", "nessun operatore in turno in quell'orario (2 orari)"]);
  });

  test("errori del server: 412/409 chiedono «Aggiorna proposta», 422 e 503 dicono cosa fare, nessun codice tecnico", () => {
    const p = (stato: number, code: string, campi: { campo: string; codice: string }[] = []) => ({ stato, code, campi });
    expect(testoErrorePian(p(412, "versione_diversa"), "La conferma")).toMatch(/Aggiorna proposta/);
    expect(testoErrorePian(p(409, "proposta_superata"), "La conferma")).toMatch(/superata/);
    expect(testoErrorePian(p(409, "conflitto_concorrente"), "La conferma")).toMatch(/Nessuna visita è stata creata/);
    expect(testoErrorePian(p(422, "richiesta_non_valida", [{ campo: "patient_verifications", codice: "verifica_paziente_fuori_finestra" }]), "La conferma")).toMatch(/72 ore/);
    expect(testoErrorePian(p(503, "servizio_non_disponibile"), "La conferma")).toMatch(/non è stato eseguito/);
    expect(serveAggiornare(p(412, ""))).toBe(true);
    expect(serveAggiornare(p(403, ""))).toBe(false);
    for (const [st, c] of [[403, ""], [404, ""], [409, "proposta_non_valida"], [422, "x"]] as const) expect(testoErrorePian(p(st, c), "La conferma")).not.toMatch(/proposta_non_valida|verifica_paziente/);
  });
});

describe("api", () => {
  test("conferma: If-Match = digest tra virgolette, Idempotency-Key come data; ricerca e altri slot col contratto", async () => {
    const s = creaServitoreRichieste();
    const client = creaClient("http://api.prova", s.fetchFinto);
    const r = await cercaSlot(client, TENANT, sedeA.id, { occurrenceId: O1 }, true);
    expect(r.tipo).toBe("ok");
    expect(POST(s, "/slot-searches")[0]).toMatchObject({});
    expect(s.chiamate.find((c) => c.percorso.endsWith("/slot-searches"))!.corpo).toEqual({ occurrence_id: O1, include_alternative_dates: true });
    if (r.tipo !== "ok") return;
    const altri = await altriSlot(client, TENANT, sedeA.id, r.dati.id, r.dati.next_cursor!);
    expect(altri.tipo === "ok" && altri.dati.proposals.length).toBe(2);
    expect(s.chiamate.at(-1)!.query).toBe("?cursor=5&limit=5");
    await altriSlot(client, TENANT, sedeA.id, r.dati.id, r.dati.next_cursor!, 3); // per un'urgenza
    expect(s.chiamate.at(-1)!.query).toBe("?cursor=5&limit=3");
    const p = r.dati.proposals[0]!;
    const c = await confermaProposta(client, TENANT, sedeA.id, p.id, p.digest, { selected_occurrence_ids: [O1], patient_verifications: [{ occurrence_id: O1, channel: "telefono", outcome: "accettato", declared_at: "2026-12-14T09:50:00Z" }] }, "11111111-1111-4111-8111-111111111111");
    expect(c.tipo).toBe("ok");
    const ultima = s.chiamate.at(-1)!;
    expect(ultima.ifMatch).toBe(`"${p.digest}"`);
    expect(ultima.chiave).toBe("11111111-1111-4111-8111-111111111111");
  });
});

describe("ricerca slot", () => {
  test("«Cerca slot» mostra 5 slot, «Altri slot» ne aggiunge altri senza perdere i primi; nessuna conferma prima della scelta", async () => {
    const s = await apri();
    await cerca();
    expect(POST(s, "/slot-searches")).toHaveLength(1);
    expect(s.chiamate.find((c) => c.percorso.endsWith("/slot-searches"))!.corpo).toEqual({ occurrence_id: O1, include_alternative_dates: false });
    expect(screen.getAllByRole("button", { name: /^Anteprima e conferma dello slot/ })).toHaveLength(5);
    expect(screen.getByText(/Questa è solo una proposta: non è ancora una visita/)).toBeTruthy();
    clic("Altri slot");
    await waitFor(() => expect(screen.getAllByRole("button", { name: /^Anteprima e conferma dello slot/ })).toHaveLength(7));
    expect(screen.queryByRole("button", { name: "Altri slot" })).toBeNull();
    expect(s.chiamate.some((c) => c.percorso.endsWith("/confirm"))).toBe(false);
    expect(screen.getByText(/21\/12\/2026, 09:00–09:30/)).toBeTruthy();
  });

  test("DATA_UNAVAILABLE: spiega che mancano le coordinate, nessuno slot", async () => {
    await apri({ pian: { classe: "DATA_UNAVAILABLE" } });
    await cerca();
    expect(screen.getByText(/coordinate della sede/).textContent).toContain("Attenzione");
    expect(screen.queryByRole("button", { name: /^Anteprima/ })).toBeNull();
    expect(screen.queryByText(/DATA_UNAVAILABLE/)).toBeNull();
  });

  test("SEARCH_EXHAUSTED_SUBDOMAIN: spiega i motivi di scarto; TIME_LIMIT: dice che si puo riprovare", async () => {
    await apri({ pian: { classe: "SEARCH_EXHAUSTED_SUBDOMAIN", codici: ["fuori_turno", "qualifica_mancante"] } });
    await cerca();
    expect(screen.getByText(/nessuno è libero in quel giorno/)).toBeTruthy();
    expect(screen.getByText(/nessun operatore in turno in quell'orario; manca un operatore con la qualifica richiesta/)).toBeTruthy();
    cleanup();
    await apri({ pian: { classe: "TIME_LIMIT_NO_SOLUTION" } });
    await cerca();
    expect(screen.getByText(/dopo 5 secondi senza trovare un orario/)).toBeTruthy();
  });

  test("«Altre date»: nuova ricerca con le date alternative, mostrate come indicazione e non confermabili", async () => {
    const s = await apri({ pian: { alternative: [{ service_date: "2026-12-22", first_start: "2026-12-22T08:00:00Z", slots_count: 4 }] } });
    await cerca();
    clic("Altre date");
    await screen.findByRole("heading", { name: "Date alternative" });
    expect(s.chiamate.filter((c) => c.percorso.endsWith("/slot-searches") && c.metodo === "POST").map((c) => c.corpo)).toEqual([
      { occurrence_id: O1, include_alternative_dates: false }, { occurrence_id: O1, include_alternative_dates: true },
    ]);
    const riga = within(screen.getByRole("table", { name: /Date vicine/ })).getByText("22/12/2026").closest("tr") as HTMLElement;
    expect(within(riga).getByText("09:00")).toBeTruthy();
    expect(within(riga).getByText("4")).toBeTruthy();
    expect(screen.getByText(/non si confermano da qui/)).toBeTruthy();
  });

  test("«Proponi per la serie»: una proposta con tutte le occorrenze e quelle senza slot con i motivi", async () => {
    const s = await apri({ pian: { scoperte: [{ occurrence_id: O3, result_class: "SEARCH_EXHAUSTED_SUBDOMAIN", codes: { sovrapposizione: 3, fuori_turno: 1 } }] } });
    clic("Proponi per la serie");
    await screen.findByRole("heading", { name: /^Risultato della ricerca per tutta la serie/ });
    expect(s.chiamate.find((c) => c.percorso.endsWith("/slot-searches"))!.corpo).toEqual({ request_id: R2, include_alternative_dates: false });
    expect(screen.getByText("Proposta per la serie: 3 occorrenze")).toBeTruthy();
    expect(screen.getByText(/gli operatori hanno già un altro impegno \(3 orari\); nessun operatore in turno/)).toBeTruthy();
    expect(screen.getByText(/non insieme alle altre visite proposte/)).toBeTruthy();
  });

  test("serie oltre i turni caricati: chi ci va, date senza turni in una riga sola e non fra gli impossibili", async () => {
    await apri({ pian: { scoperte: [
      { occurrence_id: O2, result_class: "DATA_UNAVAILABLE", codes: { turni_mancanti: 9 } },
      { occurrence_id: O3, result_class: "DATA_UNAVAILABLE", codes: { turni_mancanti: 9 } },
    ] } });
    clic("Proponi per la serie");
    await screen.findByRole("heading", { name: /^Risultato della ricerca per tutta la serie/ });
    expect(screen.getByText(/^Chi ci va: .+ \(3 visite\)/)).toBeTruthy();
    expect(screen.getByText("Turni non ancora caricati").closest("p")!.textContent).toMatch(/queste 2 occorrenze: \d\d\/12\/2026 \(prestazione 1\), \d\d\/12\/2026/);
    expect(screen.queryByText(/non è stato trovato nessuno slot/)).toBeNull();
    expect(screen.queryByText(/coordinate della sede/)).toBeNull();
  });

  test("nessun turno per quel giorno: non parla di viaggi ne di impossibilita", async () => {
    await apri({ pian: { classe: "DATA_UNAVAILABLE", codici: ["turni_mancanti"] } });
    await cerca();
    expect(screen.getByText(/la sede non ha ancora nessun turno/).textContent).toContain("carica i turni");
    expect(screen.queryByText(/coordinate della sede/)).toBeNull();
    clic("Proponi per la serie");
    expect(await screen.findByText(/per alcune date la sede non ha ancora i turni/)).toBeTruthy();
    // se mancano anche i tempi di viaggio la spiegazione resta quella dei viaggi
    expect(spiegaEsito("DATA_UNAVAILABLE", false, false, { turni_mancanti: 1, dati_non_disponibili: 1 })).toMatch(/coordinate della sede/);
    expect(motiviScarto({ turni_mancanti: 2 })).toEqual(["turni di quel giorno non ancora caricati"]);
  });

  test("chi va alla serie: conta le visite per persona, dal piu presente", () => {
    const a = (...ids: string[]) => ({ assignments: ids.map((operator_id) => ({ operator_id })) }) as never;
    expect(operatoriDellaSerie([a("x", "y"), a("y"), a("z")], { x: "Bianchi", y: "Verdi" })).toEqual([
      { id: "y", nome: "Verdi", visite: 2 }, { id: "x", nome: "Bianchi", visite: 1 }, { id: "z", nome: "operatore non in elenco", visite: 1 },
    ]);
  });

  test("guasto del calcolo per la serie: lo dice e non parla di impossibilita", async () => {
    await apri({ pian: { classe: "INFEASIBLE_PROVEN" } });
    clic("Proponi per la serie");
    expect(await screen.findByText(/Nessuna visita della serie si può proporre in automatico/)).toBeTruthy();
    cleanup();
    await apri({ pian: { classe: "ERROR" } });
    clic("Proponi per la serie");
    expect(await screen.findByText(/Attenzione: Il calcolo non è riuscito/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Anteprima e conferma/ })).toBeNull();
  });

  test("errori: 403 e rete spiegati, nessun dato in console o storage", async () => {
    await apri({ forza: {} });
    cleanup();
    await apri({ senzaPermesso: false, forza: { [`POST /api/v1/tenants/${TENANT}/sites/${sedeA.id}/planning/slot-searches`]: () => problema(403, "non_consentito") } });
    clic(/^Cerca slot per il 21\/12\/2026/);
    expect((await screen.findByText(/non consente questa operazione/)).textContent).toContain("Errore");
    cleanup();
    await apri({ forza: { [`POST /api/v1/tenants/${TENANT}/sites/${sedeA.id}/planning/slot-searches`]: () => { throw new TypeError("rete"); } } });
    clic(/^Cerca slot per il 21\/12\/2026/);
    expect((await screen.findByText(/server non raggiungibile/)).textContent).toContain("Attenzione");
    expect(localStorage.length + sessionStorage.length).toBe(0);
  });
});

describe("anteprima e conferma", () => {
  const unOraFa = () => aOraLocale(new Date(Date.now() - 3600_000).toISOString(), "Europe/Rome");
  const compila = (nome: string, quando = unOraFa()) => {
    fireEvent.change(screen.getByLabelText(new RegExp(`^Canale della verifica, ${nome}`)), { target: { value: "telefono" } });
    fireEvent.change(screen.getByLabelText(new RegExp(`^Esito della verifica, ${nome}`)), { target: { value: "accettato" } });
    fireEvent.change(screen.getByLabelText(new RegExp(`^Quando hai sentito il paziente, ${nome}`)), { target: { value: quando } });
  };
  async function anteprimaSerie(opz: OpzioniRichieste = {}) {
    const s = await apri(opz);
    clic("Proponi per la serie");
    await screen.findByRole("heading", { name: /^Risultato della ricerca per tutta la serie/ });
    clic("Anteprima e conferma della serie");
    await screen.findByRole("heading", { name: /^Anteprima e conferma della proposta/ });
    return s;
  }

  test("conferma parziale: 2 su 3 spuntate, verifica per ciascuna, esito del server solo dopo la risposta", async () => {
    let rilascia: () => void = () => undefined;
    const attesa = new Promise<void>((r) => { rilascia = r; });
    const s = await anteprimaSerie({ pian: { attesaConferma: attesa } });
    // prima della risposta: proposta non confermata, nessun esito
    expect(screen.getByText("Non confermata")).toBeTruthy();
    fireEvent.click(screen.getByLabelText(/^Conferma l'occorrenza del 28\/12\/2026/));
    expect(screen.queryByLabelText(/^Canale della verifica, 28\/12\/2026/)).toBeNull();
    compila("21/12/2026");
    compila("23/12/2026");
    clic("Conferma le visite");
    await waitFor(() => expect(screen.getByRole("button", { name: "Conferma in corso…" })).toBeTruthy());
    expect((screen.getByRole("button", { name: "Conferma in corso…" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.queryByRole("heading", { name: "Esito del server" })).toBeNull();
    expect(screen.queryByText(/Fatto: il server ha confermato/)).toBeNull();
    rilascia();
    expect((await screen.findAllByText(/Fatto: il server ha confermato 2 visite/)).length).toBeGreaterThan(0);
    expect(screen.getByRole("heading", { name: "Esito del server" })).toBeTruthy();
    expect(screen.getByText("Confermata dal server")).toBeTruthy();
    expect(screen.getByText(/Le occorrenze non spuntate restano da pianificare/)).toBeTruthy();
    const c = s.chiamate.find((x) => x.percorso.endsWith("/confirm"))!;
    expect(c.chiave).toMatch(UUID);
    expect(c.ifMatch).toMatch(/^"[0-9a-f]{64}"$/);
    expect((c.corpo as { selected_occurrence_ids: string[] }).selected_occurrence_ids).toEqual([O1, O2]);
    expect((c.corpo as { patient_verifications: unknown[] }).patient_verifications).toHaveLength(2);
    expect(s.confermate).toEqual([{ proposta: expect.any(String), occorrenze: [O1, O2] }]);
  });

  test("verifica mancante o non accettata: errore per occorrenza, nessuna chiamata di conferma", async () => {
    const s = await anteprimaSerie();
    compila("21/12/2026");
    fireEvent.change(screen.getByLabelText(/^Canale della verifica, 23\/12\/2026/), { target: { value: "altro" } });
    fireEvent.change(screen.getByLabelText(/^Esito della verifica, 23\/12\/2026/), { target: { value: "non_raggiunto" } });
    clic("Conferma le visite");
    expect(await screen.findByText(/non ha accettato questa data/)).toBeTruthy();
    expect(screen.getAllByText(/Scegli il canale/).length).toBeGreaterThan(0);
    expect(s.chiamate.some((c) => c.percorso.endsWith("/confirm"))).toBe(false);
  });

  test("rete: il retry riusa la stessa Idempotency-Key e non dichiara nulla; con un corpo diverso la chiave cambia", async () => {
    let n = 0;
    const url = `POST /api/v1/tenants/${TENANT}/sites/${sedeA.id}/planning/proposals/`;
    const s = await apri({ forza: new Proxy({}, { get: (_t, k: string) => (k.startsWith(url) && k.endsWith("/confirm") && n++ === 0 ? () => { throw new TypeError("rete"); } : undefined) }) as never });
    await cerca();
    clic("Anteprima e conferma dello slot 1");
    await screen.findByRole("heading", { name: /^Anteprima e conferma/ });
    compila("21/12/2026");
    clic("Conferma le visite");
    expect((await screen.findByText(/Non sappiamo se la conferma è arrivata/)).textContent).toContain("Attenzione");
    expect(screen.queryByRole("heading", { name: "Esito del server" })).toBeNull();
    clic("Conferma le visite");
    await screen.findByRole("heading", { name: "Esito del server" });
    const chiavi = s.chiamate.filter((c) => c.percorso.endsWith("/confirm")).map((c) => c.chiave);
    expect(chiavi).toHaveLength(2);
    expect(chiavi[0]).toBe(chiavi[1]);
    expect(chiavi[0]).toMatch(UUID);
  });

  test("errore del server: la conferma può essere arrivata, non si dice «non eseguita» e il nuovo invio usa la stessa chiave", async () => {
    const errori = [503, 500];
    const url = `POST /api/v1/tenants/${TENANT}/sites/${sedeA.id}/planning/proposals/`;
    const s = await apri({ forza: new Proxy({}, { get: (_t, k: string) => (k.startsWith(url) && k.endsWith("/confirm") && errori.length > 0 ? () => problema(errori.shift()!, "servizio_non_disponibile") : undefined) }) as never });
    await cerca();
    clic("Anteprima e conferma dello slot 1");
    await screen.findByRole("heading", { name: /^Anteprima e conferma/ });
    compila("21/12/2026");
    clic("Conferma le visite");
    await screen.findByText(/Non sappiamo se la conferma è arrivata/);
    expect(screen.queryByText(/non è stato eseguito/)).toBeNull();
    clic("Conferma le visite");
    await waitFor(() => expect(s.chiamate.filter((c) => c.percorso.endsWith("/confirm"))).toHaveLength(2));
    await screen.findByText(/Non sappiamo se la conferma è arrivata/);
    clic("Conferma le visite");
    await screen.findByRole("heading", { name: "Esito del server" });
    const chiavi = s.chiamate.filter((c) => c.percorso.endsWith("/confirm")).map((c) => c.chiave);
    expect(chiavi).toHaveLength(3);
    expect(new Set(chiavi).size).toBe(1);
  });

  test("dopo un invio incerto, «risorse occupate» non dice che nessuna visita è stata creata", async () => {
    const errori = [problema(503, "servizio_non_disponibile"), problema(409, "conflitto_concorrente")];
    const url = `POST /api/v1/tenants/${TENANT}/sites/${sedeA.id}/planning/proposals/`;
    const s = await apri({ forza: new Proxy({}, { get: (_t, k: string) => (k.startsWith(url) && k.endsWith("/confirm") && errori.length > 0 ? () => errori.shift()! : undefined) }) as never });
    await cerca();
    clic("Anteprima e conferma dello slot 1");
    await screen.findByRole("heading", { name: /^Anteprima e conferma/ });
    compila("21/12/2026");
    clic("Conferma le visite");
    await screen.findByText(/Non sappiamo se la conferma è arrivata/);
    // i campi sono fermi: si può solo rimandare lo stesso invio, oppure chiudere e rileggere
    expect((screen.getByLabelText(/^Conferma l'occorrenza del 21\/12\/2026/) as HTMLInputElement).closest("fieldset")!.disabled).toBe(true);
    expect(screen.getByRole("button", { name: "Chiudi e rileggi" })).toBeTruthy();
    clic("Conferma le visite");
    await waitFor(() => expect(s.chiamate.filter((c) => c.percorso.endsWith("/confirm"))).toHaveLength(2));
    await screen.findByText(/Non sappiamo se la conferma è arrivata/);
    expect(screen.queryByText(/Nessuna visita è stata creata/)).toBeNull();
    expect(screen.queryByRole("button", { name: "Aggiorna proposta" })).toBeNull();
    clic("Conferma le visite");
    await screen.findByRole("heading", { name: "Esito del server" });
    expect(new Set(s.chiamate.filter((c) => c.percorso.endsWith("/confirm")).map((c) => c.chiave)).size).toBe(1);
  });

  test("412: «Aggiorna proposta» rilegge, la chiave cambia, la selezione resta e la conferma riesce", async () => {
    const s = await anteprimaSerie();
    compila("21/12/2026");
    compila("23/12/2026");
    compila("28/12/2026");
    // la proposta cambia sul server dopo la lettura: il digest dell'If-Match non coincide piu
    const prop = [...s.proposte.values()][0]!;
    const vecchio = prop.digest;
    prop.digest = "f".repeat(64);
    clic("Conferma le visite");
    expect((await screen.findByText(/la proposta è cambiata dopo che l'hai letta/)).textContent).toContain("Errore");
    expect(screen.queryByRole("heading", { name: "Esito del server" })).toBeNull();
    expect(screen.getByText("Non confermata")).toBeTruthy();
    clic("Aggiorna proposta");
    await screen.findByText(/Proposta aggiornata: controlla gli slot e conferma di nuovo/);
    expect(screen.queryByRole("button", { name: "Aggiorna proposta" })).toBeNull();
    expect((screen.getByLabelText(/^Conferma l'occorrenza del 21\/12\/2026/) as HTMLInputElement).checked).toBe(true);
    clic("Conferma le visite");
    await screen.findByRole("heading", { name: "Esito del server" });
    const conf = s.chiamate.filter((c) => c.percorso.endsWith("/confirm"));
    expect(conf.map((c) => c.ifMatch)).toEqual([`"${vecchio}"`, `"${"f".repeat(64)}"`]);
    expect(conf[0]!.chiave).not.toBe(conf[1]!.chiave);
  });

  test("409 proposta_non_valida: le occorrenze rifiutate dal server sono elencate e la proposta resta non confermata", async () => {
    await anteprimaSerie({ pian: { violazioni: [O2] } });
    compila("21/12/2026");
    compila("23/12/2026");
    compila("28/12/2026");
    clic("Conferma le visite");
    expect((await screen.findByText(/non è più valida. Nessuna visita è stata creata, nemmeno per le occorrenze che vanno ancora bene/)).textContent).toContain("Errore");
    expect(screen.getByText(/Occorrenza del 23\/12\/2026 \(prestazione 1\): non è più possibile: gli operatori hanno già un altro impegno/)).toBeTruthy();
    expect(screen.getByText("Non confermata")).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "Esito del server" })).toBeNull();
    expect(screen.getByRole("button", { name: "Aggiorna proposta" })).toBeTruthy();
  });

  test("409 gia confermata e proposta superata dopo l'aggiornamento: la conferma resta spenta", async () => {
    const s = await anteprimaSerie();
    compila("21/12/2026");
    compila("23/12/2026");
    compila("28/12/2026");
    const prop = [...s.proposte.values()][0]!;
    prop.state = "superata";
    clic("Conferma le visite");
    expect((await screen.findByText(/la proposta è superata/)).textContent).toContain("Errore");
    clic("Aggiorna proposta");
    await screen.findByText(/questa proposta è superata/);
    expect((screen.getByRole("button", { name: "Conferma le visite" }) as HTMLButtonElement).disabled).toBe(true);
  });

  test("slot singolo: conferma di una occorrenza, la richiesta e riletta e il messaggio resta", async () => {
    const s = await apri();
    await cerca();
    clic("Anteprima e conferma dello slot 2");
    await screen.findByRole("heading", { name: /^Anteprima e conferma della proposta 2/ });
    compila("21/12/2026");
    fireEvent.click(screen.getByRole("button", { name: "Usa l'ora attuale per 21/12/2026 (prestazione 1)" }));
    expect((screen.getByLabelText(/^Quando hai sentito il paziente, 21\/12\/2026/) as HTMLInputElement).value).toMatch(/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/);
        clic("Conferma le visite");
    expect((await screen.findAllByText(/Fatto: il server ha confermato 1 visita/)).length).toBeGreaterThan(0);
    await waitFor(() => expect(within(screen.getByRole("table", { name: /Occorrenze della richiesta/ })).getAllByRole("row")).toHaveLength(3));
    expect(s.confermate).toHaveLength(1);
    expect(POST(s, "/confirm")).toHaveLength(1);
  });

  test("durante l'invio gli altri pulsanti di pianificazione sono spenti e l'esito ricarica comunque il dettaglio", async () => {
    let rilascia: () => void = () => undefined;
    const attesa = new Promise<void>((r) => { rilascia = r; });
    const s = await anteprimaSerie({ pian: { attesaConferma: attesa } });
    compila("21/12/2026");
    compila("23/12/2026");
    compila("28/12/2026");
    clic("Conferma le visite");
    await screen.findByRole("button", { name: "Conferma in corso…" });
    for (const n of [/^Cerca slot per il/, "Proponi per la serie", /^Anteprima e conferma/, "Altre date", "Altri slot"]) {
      for (const b of screen.queryAllByRole("button", { name: n })) expect((b as HTMLButtonElement).disabled).toBe(true);
    }
    const letture = () => s.chiamate.filter((c) => c.metodo === "GET" && c.percorso.endsWith("/occurrences")).length;
    const prima = letture();
    rilascia();
    await screen.findByRole("heading", { name: "Esito del server" });
    await waitFor(() => expect(letture()).toBeGreaterThan(prima));
    expect(screen.getAllByText(/Fatto: il server ha confermato 3 visite/).length).toBeGreaterThan(0);
  });

  test("controllo locale fallito: campi con aria-invalid collegati all'errore e focus sul primo non valido", async () => {
    const s = await anteprimaSerie();
    compila("23/12/2026");
    clic("Conferma le visite");
    const canale = screen.getByLabelText(/^Canale della verifica, 21\/12\/2026/) as HTMLSelectElement;
    await waitFor(() => expect(document.activeElement).toBe(canale));
    expect(canale.getAttribute("aria-invalid")).toBe("true");
    const id = canale.getAttribute("aria-describedby")!;
    expect(document.getElementById(id)?.textContent).toMatch(/Scegli il canale/);
    expect(screen.getByLabelText(/^Canale della verifica, 23\/12\/2026/).getAttribute("aria-invalid")).toBeNull();
    expect(s.chiamate.some((c) => c.percorso.endsWith("/confirm"))).toBe(false);
  });

  test("«Aggiorna proposta» scopre che e gia confermata: richiesta e occorrenze riletta, nessuna visita mostrata", async () => {
    const s = await anteprimaSerie();
    compila("21/12/2026");
    compila("23/12/2026");
    compila("28/12/2026");
    const prop = [...s.proposte.values()][0]!;
    prop.digest = "e".repeat(64);
    clic("Conferma le visite");
    await screen.findByText(/la proposta è cambiata dopo che l'hai letta/);
    prop.state = "confermata";
    const letture = () => s.chiamate.filter((c) => c.metodo === "GET" && c.percorso.endsWith("/occurrences")).length;
    const prima = letture();
    clic("Aggiorna proposta");
    await screen.findByText(/questa proposta risulta già confermata/);
    await waitFor(() => expect(letture()).toBeGreaterThan(prima));
    expect(screen.queryByText(/Fatto: il server ha confermato/)).toBeNull();
    expect(screen.queryByRole("heading", { name: "Esito del server" })).toBeNull();
  });
});

describe("esito del riesame, scadenze e fattibilita della visita (W-LIF-003/004/005, W-VIS-002)", () => {
  const VISITA = { visit_id: "f2000000-0000-4000-8000-000000000001", agreed_start: "2026-12-21T08:00:00Z", feasibility_state: "non_fattibile", reason_codes: ["fermo_dopo_conferma"], evaluated_at: "2026-12-14T09:00:00Z" };
  const misto = (i: number) =>
    i === 0 ? { planning_state: "confermata", visit: VISITA }
    : i === 1 ? { planning_state: "non_pianificabile", pending_reasons: ["veicolo_indisponibile"], last_reviewed_at: "2026-12-14T08:30:00Z", deadline_at: "2026-12-23T11:00:00Z", deadline_state: "a_rischio" }
    : { deadline_at: "2026-12-28T11:00:00Z", deadline_state: "nei_termini" };
  const righe = () => within(screen.getByRole("table", { name: /Occorrenze della richiesta/ })).getAllByRole("row").slice(1) as HTMLElement[];

  test("richiesta pianificata in parte: visita confermata con la fattibilita di adesso, motivi e scadenza delle altre", async () => {
    await apri({ statoRichiesta: "parzialmente_pianificata", occorrenza: misto });
    const [a, b, c] = righe();
    expect(a!.textContent).toMatch(/Confermata per il 21\/12\/2026.*09:00/);
    expect(a!.textContent).toMatch(/Fattibilità di adesso: Non fattibile \(!\) \(Veicolo fermato dopo la conferma\)/);
    expect(within(a!).getAllByRole("button").map((x) => x.textContent)).toEqual(["Modifica", "Annulla"]); // niente «Cerca slot» su una visita
    expect(b!.textContent).toMatch(/Per ora non pianificabile.*Ultimo riesame.*nessun veicolo libero/);
    expect(b!.textContent).toMatch(/vicina \(!\)/);
    expect(within(b!).getByRole("button", { name: /^Cerca slot/ })).toBeTruthy();
    expect(c!.textContent).toMatch(/Da pianificare.*nei termini/);
    expect(screen.queryByText(/non_pianificabile|a_rischio|veicolo_indisponibile/)).toBeNull();
  });

  test("tutta pianificata: nessuna ricerca e nessun riesame; senza permesso sul calendario resta «Confermata»", async () => {
    await apri({ statoRichiesta: "pianificata", occorrenza: () => ({ planning_state: "confermata", visit: null }) });
    expect(screen.getByRole("heading", { name: "Occorrenze pianificate" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Cerca slot|Riesamina|Proponi per la serie/ })).toBeNull();
    expect(righe()[0]!.textContent).not.toMatch(/Fattibilità/);
  });

  test("«Riesamina»: dice che lavora in secondo piano, non che e finito; «Aggiorna le occorrenze» rilegge", async () => {
    const s = await apri({ occorrenza: misto, statoRichiesta: "parzialmente_pianificata" });
    clic("Riesamina");
    await screen.findByText(/Riesame chiesto: .* senza confermare nulla/);
    expect(POST(s, "/retry-planning")).toHaveLength(1);
    expect(screen.queryByText(/^Fatto/)).toBeNull();
    const prima = s.chiamate.filter((c) => c.percorso.endsWith("/occurrences")).length;
    clic("Aggiorna le occorrenze");
    await waitFor(() => expect(s.chiamate.filter((c) => c.percorso.endsWith("/occurrences")).length).toBe(prima + 1));
  });

  test("riesame gia fatto, in corso o fallito: testi diversi", () => {
    expect(testoRiesame({ new: false, state: "completato" })).toMatch(/già stato fatto/);
    expect(testoRiesame({ new: false, state: "in_esecuzione" })).toMatch(/già in corso/);
    expect(testoRiesame({ new: false, state: "fallito" })).toMatch(/^Attenzione/);
  });

  test("«Vedi le proposte»: mostra le proposte ancora valide del riesame e da li si apre l'anteprima di conferma", async () => {
    const s = await apri({ occorrenza: misto, statoRichiesta: "parzialmente_pianificata" });
    const run = "e1000000-0000-4000-8000-0000000000aa";
    s.nuovaProposta(run, 1, "slot", [s.cambio(O2, "2026-12-23", 0)]);
    s.nuovaProposta(run, 2, "slot", [s.cambio(O2, "2026-12-23", 1)]).state = "superata";
    clic(/^Vedi le proposte del riesame per il 23\/12\/2026/);
    await screen.findByRole("heading", { name: /^Proposte pronte per l'occorrenza del 23\/12\/2026/ });
    expect(screen.getAllByRole("button", { name: /^Anteprima e conferma della proposta/ })).toHaveLength(1);
    clic("Anteprima e conferma della proposta 1");
    await screen.findByRole("heading", { name: /^Anteprima e conferma della proposta 1/ });
    expect(s.chiamate.some((c) => c.percorso.endsWith("/confirm"))).toBe(false);
  });

  test("nessuna proposta valida: invita a cercare; errore del riesame spiegato", async () => {
    await apri({ occorrenza: misto, statoRichiesta: "parzialmente_pianificata", forza: { [`POST /api/v1/tenants/${TENANT}/sites/${sedeA.id}/requests/${R2}/retry-planning`]: () => problema(503, "servizio_non_disponibile") } });
    clic(/^Vedi le proposte/);
    await screen.findByText(/Nessuna proposta ancora valida/);
    clic("Riesamina");
    await screen.findByText(/Il riesame non è stato eseguito: riprova tra poco/);
  });
});
