// Ondata 4 di M08 nel dettaglio della visita e nel quadro: correggere gli orari veri con anteprima, riaprire, chi va avvisato e che
// cosa e arrivato ai telefoni (W-HUB-021/022, W-OPS-008, W-COM-001/002; DEC-157…160). Dati sintetici, nessuna rete.
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, test, vi } from "vitest";
import type { components } from "@hcm/api-types";
import { creaClient } from "../../src/api/client";
import DettaglioVisita from "../../src/hub/DettaglioVisita";
import { avvisoTelefoni, testoErroreHub, testoEvento, testoValore } from "../../src/hub/testi";
import { json, problema, sedeA, TENANT } from "./servitore";
import { creaHub, visita, type OpzioniHub, type Visita } from "./servitoreHub";
import { NOMI, OPA, OPB, VIS } from "./datiVisite";

type S = components["schemas"];
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

function monta(over: Partial<Visita> = {}, opz: OpzioniHub = {}) {
  const hub = creaHub({ visite: [visita(over)], ...opz });
  const vai = vi.fn();
  const fetchFinto = vi.fn(async (i: RequestInfo | URL, init?: RequestInit) => (await hub.risposta(i instanceof Request ? i : new Request(i, init))) ?? json(200, { items: [], next_cursor: null }));
  render(<DettaglioVisita ctx={{ client: creaClient("http://api.prova", fetchFinto), tenantId: TENANT, siteId: sedeA.id, fuso: "Europe/Rome", fallimento: (e, a, spiega = testoErroreHub) => (e.tipo === "problema" ? spiega(e.problema, a) : "errore di rete") }} id={VIS} nomi={NOMI} vai={vai} suChiudi={vi.fn()} suCambiata={vi.fn()} />);
  return { hub, vai, inviate: () => hub.chiamate.filter((c) => c.metodo === "POST") };
}
const ORARI = { arrived_at: "2026-12-21T08:00:12.345Z", started_at: "2026-12-21T08:02:30Z", ended_at: "2026-12-21T08:32:45Z" };
const completata: Partial<Visita> = { execution_state: "completata", execution: { ...ORARI, closed_at: ORARI.ended_at, reason_code: null, revision: 3, corrected: false, reopened_at: null } };
const passo = (event_type: "inizio" | "fine", invalidated = false): S["VisEventoEsecuzione"] => ({ id: `e-${event_type}`, event_type, occurred_at: ORARI.ended_at, received_at: ORARI.ended_at, operator_id: OPA, operator_name: "Anna Neri", reason_code: null, note: null, invalidated });
const chiusaVera: OpzioniHub = { esecuzione: [passo("inizio"), passo("fine")] };
const anteprima = (over: Partial<S["RetAnteprima"]> = {}): S["RetAnteprima"] => ({ before: { times: ORARI, duration_s: 1815, start_delay_min: 3 }, after: { times: ORARI, duration_s: 2550, start_delay_min: 0 }, overlaps: [], ...over });
const RETTIFICA = `/visits/${VIS}/actual-time-corrections`;
const clic = (nome: string | RegExp) => fireEvent.click(screen.getByRole("button", { name: nome }));
const scrivi = (campo: string, value: string) => fireEvent.change(screen.getByLabelText(campo), { target: { value } });

describe("correggere gli orari veri", () => {
  const apri = async () => { fireEvent.click(await screen.findByRole("button", { name: "Correggi gli orari veri" })); };

  test("prima si vede che cosa cambia, poi si conferma: i campi non toccati tornano com'erano, con i secondi", async () => {
    const s = monta(completata, { ...chiusaVera, forza: { [`POST ${RETTIFICA}/preview`]: [() => json(200, anteprima())], [`POST ${RETTIFICA}`]: [() => json(200, { visit_id: VIS, execution_state: "completata", execution_revision: 4 })] } });
    await apri();
    expect(screen.getByLabelText<HTMLInputElement>("Fine").value).toBe("2026-12-21T09:32");
    scrivi("Fine", "2026-12-21T09:45");
    scrivi("Motivo", "orario_sbagliato");
    clic("Vedi che cosa cambia");
    const tabella = await screen.findByRole("table", { name: /Non è ancora cambiato niente/ });
    expect(within(tabella).getByRole("row", { name: /^Fine/ }).textContent).toContain("09:45");
    expect(within(tabella).getByRole("row", { name: /^Durata/ }).textContent).toBe("Durata30 min43 min");
    expect(within(tabella).getByRole("row", { name: /concordato/ }).textContent).toContain("3 min dopoall'ora concordata");
    expect(s.inviate().map((c) => c.coda)).toEqual([`${RETTIFICA}/preview`]);
    clic("Conferma la correzione");
    expect(await screen.findByText(/^Fatto: orari corretti/)).toBeTruthy();
    const corpo = s.inviate()[1]!.corpo!;
    expect(corpo).toEqual({ arrived_at: ORARI.arrived_at, started_at: ORARI.started_at, ended_at: "2026-12-21T09:45:00+01:00", observed_revision: 3, reason_code: "orario_sbagliato", note: null });
  });

  test("stesso minuto dell'arrivo o dell'inizio: si accetta, i secondi sono quelli del vicino", async () => {
    const s = monta(completata, { ...chiusaVera, forza: { [`POST ${RETTIFICA}/preview`]: [() => json(200, anteprima())] } });
    await apri();
    scrivi("Inizio", "2026-12-21T09:00");
    scrivi("Fine", "2026-12-21T09:00");
    scrivi("Motivo", "orario_sbagliato");
    clic("Vedi che cosa cambia");
    await screen.findByRole("table", { name: /Non è ancora cambiato niente/ });
    expect(s.inviate()[0]!.corpo).toMatchObject({ arrived_at: ORARI.arrived_at, started_at: ORARI.arrived_at, ended_at: ORARI.arrived_at });
  });
  test("campi sbagliati: lo dice sul campo e non chiede niente al server", async () => {
    const s = monta(completata, chiusaVera);
    await apri();
    scrivi("Fine", "2026-12-21T08:30");
    clic("Vedi che cosa cambia");
    expect(await screen.findByText("Errore: la fine non può essere prima dell'inizio.")).toBeTruthy();
    expect(screen.getByText("Errore: scegli il motivo.")).toBeTruthy();
    expect(document.activeElement).toBe(screen.getByLabelText("Fine"));
    scrivi("Fine", "2026-12-21T09:40");
    scrivi("Motivo", "altro");
    clic("Vedi che cosa cambia");
    expect(await screen.findByText(/serve una nota/)).toBeTruthy();
    expect(s.inviate()).toEqual([]);
  });

  test("un'altra visita negli stessi minuti e un avviso, non un divieto", async () => {
    monta(completata, { ...chiusaVera, forza: { [`POST ${RETTIFICA}/preview`]: [() => json(200, anteprima({ overlaps: [{ visit_id: "x", service_name: "Prelievo", arrived_at: "2026-12-21T08:40:00Z", ended_at: null }] }))] } });
    await apri();
    scrivi("Fine", "2026-12-21T09:45");
    scrivi("Motivo", "registrata_tardi");
    clic("Vedi che cosa cambia");
    expect(await screen.findByText(/^Prelievo, dal .*09:40 e ancora aperta/)).toBeTruthy();
    expect((screen.getByRole("button", { name: "Conferma la correzione" }) as HTMLButtonElement).disabled).toBe(false);
    clic("Torna agli orari");
    expect(screen.getByLabelText<HTMLInputElement>("Fine").value).toBe("2026-12-21T09:45");
  });

  test.each([
    ["esecuzione_cambiata", 409, /intanto gli orari della visita sono cambiati/],
    ["orario_futuro", 422, /la fine non può essere nel futuro/],
  ])("errore %s detto in parole", async (code, stato, testo) => {
    monta(completata, { ...chiusaVera, forza: { [`POST ${RETTIFICA}/preview`]: [() => problema(stato, code)] } });
    await apri();
    scrivi("Fine", "2026-12-21T09:45");
    scrivi("Motivo", "registrata_tardi");
    clic("Vedi che cosa cambia");
    expect(await screen.findByText(testo)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Conferma la correzione" })).toBeNull();
  });
});

describe("riaprire", () => {
  test("serve il motivo; poi la visita torna in corso", async () => {
    const s = monta(completata, { ...chiusaVera, forza: { [`POST /visits/${VIS}/reopen`]: [() => json(200, { visit_id: VIS, execution_state: "in_corso", execution_revision: 4 })] } });
    fireEvent.click(await screen.findByRole("button", { name: "Riapri la visita" }));
    clic("Riapri la visita");
    expect(await screen.findByText("Errore: scegli il motivo.")).toBeTruthy();
    expect(s.inviate()).toEqual([]);
    scrivi("Motivo", "chiusa_per_errore");
    clic("Riapri la visita");
    expect(await screen.findByText(/di nuovo in corso/)).toBeTruthy();
    expect(s.inviate()[0]!.corpo).toEqual({ observed_revision: 3, reason_code: "chiusa_per_errore", note: null });
  });
  test("la squadra e gia oltre: lo dice e propone la correzione", async () => {
    monta(completata, { ...chiusaVera, forza: { [`POST /visits/${VIS}/reopen`]: [() => problema(409, "squadra_gia_oltre")] } });
    fireEvent.click(await screen.findByRole("button", { name: "Riapri la visita" }));
    scrivi("Motivo", "visita_non_finita");
    clic("Riapri la visita");
    expect(await screen.findByText(/già andata a un'altra visita. Puoi correggere gli orari/)).toBeTruthy();
  });
  test("riaperta: la fine di prima resta e si dice che non vale; niente comandi sugli orari", async () => {
    monta({ execution_state: "in_corso", execution: { ...ORARI, ended_at: null, closed_at: null, reason_code: null, revision: 4, corrected: false, reopened_at: "2026-12-21T09:00:00Z" } }, {
      esecuzione: [passo("inizio"), passo("fine", true)],
      dettaglio: { execution_changes: [{ kind: "riapertura", changed_at: "2026-12-21T09:00:00Z", changed_by_name: "Carla Verdi", reason_code: "chiusa_per_errore", note: "Sentita la squadra", before: ORARI, after: { ...ORARI, ended_at: null } }] },
    });
    expect((await screen.findByRole("row", { name: /^Fine/ })).textContent).toContain("non vale più: visita riaperta");
    expect(screen.getByText(/Riaperta il .*10:00: la squadra deve chiuderla di nuovo/)).toBeTruthy();
    const cambi = within(screen.getByRole("table", { name: /Orari cambiati dall'ufficio/ })).getByRole("row", { name: /Visita riaperta/ }).textContent;
    expect(cambi).toContain("senza fine");
    expect(cambi).toContain("Chiusa per errore. Sentita la squadraCarla Verdi");
    expect(screen.queryByRole("button", { name: "Correggi gli orari veri" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Riapri la visita" })).toBeNull();
  });
});

describe("chi va avvisato", () => {
  const passaggio = (over: Partial<S["VisPassaggio"]> = {}): S["VisPassaggio"] => ({ id: "h-1", operator_id: OPB, operator_name: "Gialli Bruno", cause: "riassegnata", blocking: true, state: "aperto", created_at: "2026-12-21T07:00:00Z", informed_at: null, channel: null, verified_at: null, verified_by_name: null, ...over });
  const VERIFICA = "/planning/assignment-notices/h-1/verify-communication";
  const blocco: Partial<Visita> = { assignment_execution_state: "in_attesa_comunicazione" };

  test("la squadra nuova e ferma: si dice come si e parlato e solo dopo si sblocca", async () => {
    const s = monta(blocco, { dettaglio: { handovers: [passaggio()] }, forza: { [`POST ${VERIFICA}`]: [() => json(200, { assignment_execution_state: "eseguibile" })] } });
    const zona = await screen.findByRole("region", { name: "Da avvisare" });
    expect(zona.textContent).toContain("la squadra nuova non può cominciare");
    clic("Ho avvisato Gialli Bruno");
    expect(s.inviate()).toEqual([]);
    scrivi("Come", "di_persona");
    clic("Conferma: è avvisato");
    expect(await screen.findByText("Fatto: Gialli Bruno risulta avvisato. La squadra nuova può cominciare.")).toBeTruthy();
    expect(s.inviate().map((c) => [c.coda, c.corpo])).toEqual([[VERIFICA, { channel: "di_persona" }]]);
  });
  test("avvisato, ma poi arriva una sua registrazione: la squadra e ferma e si va a controllarla", async () => {
    const s = monta(blocco, { dettaglio: { previous_registration: "da_controllare", handovers: [passaggio({ state: "comunicato", channel: "telefono", verified_at: "2026-12-21T07:20:00Z", verified_by_name: "Carla Verdi" })] } });
    expect(await screen.findByText(/Chi aveva la visita prima ha registrato qualcosa/)).toBeTruthy();
    clic("Vedi le registrazioni dal telefono");
    expect(s.vai).toHaveBeenCalledWith({ t: "conflitti" });
  });
  test("registrazione gia ritenuta valida: non si rimanda all'elenco vuoto, si dice che resta solo l'annullamento", async () => {
    monta(blocco, { dettaglio: { previous_registration: "valida", handovers: [passaggio()] } });
    expect(await screen.findByText(/l'ha già cominciata.*puoi annullare la visita/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Vedi le registrazioni dal telefono" })).toBeNull();
  });
  test("l'operatore di prima ha registrato la visita: prima si guarda quella registrazione", async () => {
    const s = monta(blocco, { dettaglio: { handovers: [passaggio()] }, forza: { [`POST ${VERIFICA}`]: [() => problema(409, "registrazione_da_controllare")] } });
    fireEvent.click(await screen.findByRole("button", { name: "Ho avvisato Gialli Bruno" }));
    clic("Conferma: è avvisato");
    fireEvent.click(await screen.findByRole("button", { name: "Vedi le registrazioni dal telefono" }));
    expect(s.vai).toHaveBeenCalledWith({ t: "conflitti" });
  });
  test("dopo l'avviso non e piu fattibile: la squadra resta ferma e si dice che fare", async () => {
    monta({ assignment_execution_state: "non_fattibile", feasibility_state: "non_fattibile" }, { dettaglio: { handovers: [passaggio({ state: "comunicato", channel: "telefono", verified_at: "2026-12-21T07:20:00Z", verified_by_name: "Carla Verdi" })] } });
    expect(await screen.findByText(/la visita non è più fattibile. La squadra non può cominciarla/)).toBeTruthy();
    expect(screen.getByText(/avvisato al telefono da Carla Verdi il .*08:20/)).toBeTruthy();
    expect(screen.queryByRole("region", { name: "Da avvisare" })).toBeNull();
  });
  test("telefoni della squadra: arrivata, mai arrivata, modifica non arrivata", async () => {
    const d = (operator_id: string, operator_name: string, state: S["VisConsegna"]["state"], received_at: string | null, opened = false): S["VisConsegna"] => ({ operator_id, operator_name, state, received_at, opened });
    monta({}, { dettaglio: { deliveries: [d("1", "Uno", "consegnata", "2026-12-21T07:00:00Z", true), d("2", "Due", "non_consegnata", null), d("3", "Tre", "aggiornamento_non_consegnato", "2026-12-20T07:00:00Z")] } });
    const t = within(await screen.findByRole("table", { name: "La visita sui telefoni della squadra." }));
    expect(t.getByRole("row", { name: /^Uno/ }).textContent).toMatch(/Arrivata al telefono il 21\/12\/2026.*Sì$/);
    expect(t.getByRole("row", { name: /^Due/ }).textContent).toBe("DueNon ancora arrivata al telefonoNo");
    expect(t.getByRole("row", { name: /^Tre/ }).textContent).toContain("Modifica non ancora arrivata al telefono (!). Ha ancora quella del 20/12/2026");
  });
  test("nel calendario si segnalano il blocco e la modifica non arrivata, non la prima consegna", () => {
    expect(avvisoTelefoni(visita(blocco))).toMatch(/Squadra ferma/);
    expect(avvisoTelefoni(visita({ delivery_state: "aggiornamento_non_consegnato" }))).toMatch(/Modifica non ancora arrivata/);
    expect(avvisoTelefoni(visita({ delivery_state: "non_consegnata" }))).toBeUndefined();
    expect(avvisoTelefoni(visita({ ...completata, delivery_state: "aggiornamento_non_consegnato" }))).toBeUndefined();
  });
  test("storia: eventi e canale in parole", () => {
    expect(testoEvento({ event_type: "visita.comunicazione_verificata", aggregate_type: "visita" })).toBe("Operatore di prima avvisato dall'ufficio");
    expect(testoValore("canale", "di_persona", {}, "Europe/Rome")).toBe("di persona");
    expect(testoValore("motivo", "chiusa_per_errore", {}, "Europe/Rome")).toBe("Chiusa per errore");
  });
});
