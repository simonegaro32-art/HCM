// Modifica assistita (W-HUB-009, W-HUB-003, W-REQ-009, W-HUB-030, UI-VIS-02/03): prima l'anteprima, poi la conferma; nessun
// modo di forzare; verifica col paziente solo se cambia l'accordo; cambio di veicolo approvato uno per uno; retry sicuro.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { creaClient } from "../../src/api/client";
import { ProviderSede, type ContestoSede } from "../../src/contesto/sede";
import Conflitti from "../../src/pagine/Conflitti";
import Modifica, { type PropsModifica } from "../../src/richieste/Modifica";
import { bozzaDa, corpoAnteprima, riporta } from "../../src/richieste/modModello";
import { MOTIVI, testoBlocco, testoErroreModifica } from "../../src/richieste/modTesti";
import Richieste from "../../src/pagine/Richieste";
import type { Anteprima } from "../../src/richieste/modApi";
import { json, problema, sedeA, TENANT } from "./servitore";
import { conflitto, creaServitoreConflitti, rimedio } from "./servitoreConflitti";
import { creaServitoreRichieste } from "./servitoreRichieste";
import { accordo, creaServitoreModifiche, NOMI, OCC, OPA, OPB, POSTO, VEA, VEB, VIS, type OpzioniModifiche } from "./servitoreModifiche";

beforeEach(() => { for (const m of ["log", "info", "warn", "error", "debug"] as const) vi.spyOn(console, m).mockImplementation(() => undefined); });
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const clic = (n: string | RegExp) => fireEvent.click(screen.getByRole("button", { name: n }));
const scegli = (etichetta: string, valore: string) => fireEvent.change(screen.getByLabelText(etichetta), { target: { value: valore } });
function monta(opz: OpzioniModifiche = {}, prop: Partial<PropsModifica> = {}) {
  const s = creaServitoreModifiche(opz);
  const p = { suConfermata: vi.fn(), suChiudi: vi.fn(), suInvio: vi.fn(), fallimento: vi.fn(() => "gestito dalla pagina") };
  render(<Modifica ctx={{ client: creaClient("http://api.prova", s.fetchFinto), tenantId: TENANT, siteId: sedeA.id, fuso: "Europe/Rome", fallimento: p.fallimento }} bersaglio={{ visitId: VIS }} etichetta="21/12/2026 (prestazione 1)" nomi={NOMI} {...p} {...prop} />);
  return { ...s, ...p };
}
const pronta = () => screen.findByLabelText("Inizio");
const calcola = async (titolo: RegExp = /si può fare$/) => { clic("Calcola l'anteprima"); await screen.findByRole("heading", { name: titolo }); };

describe("modello e testi", () => {
  test("per una visita si mandano solo i campi cambiati; per un'occorrenza tutta l'assegnazione, senza durata", () => {
    const b = bozzaDa(accordo(), "Europe/Rome");
    expect(corpoAnteprima({ visitId: VIS }, accordo(), b, "Europe/Rome")).toEqual({ ok: true, corpo: { visit_id: VIS, use_current_address: false } });
    expect(corpoAnteprima({ visitId: VIS }, accordo(), { ...b, inizio: "2026-12-21T09:30", minuti: "45" }, "Europe/Rome")).toEqual({ ok: true, corpo: { visit_id: VIS, use_current_address: false, start: "2026-12-21T09:30:00+01:00", duration_s: 2700 } });
    expect(corpoAnteprima({ occurrenceId: OCC }, accordo(), { ...b, veicolo: VEB }, "Europe/Rome")).toEqual({ ok: true, corpo: { occurrence_id: OCC, start: "2026-12-21T08:00:00Z", vehicle_id: VEB, use_current_address: false, assignments: [{ occurrence_role_slot_id: POSTO, operator_id: OPA, member_role: "conducente" }] } });
    // una durata con i secondi non diventa una modifica solo perche la pagina mostra i minuti
    const strana = accordo({ duration_s: 1810 });
    expect(corpoAnteprima({ visitId: VIS }, strana, bozzaDa(strana, "Europe/Rome"), "Europe/Rome")).toEqual({ ok: true, corpo: { visit_id: VIS, use_current_address: false } });
  });

  test("errori: ora che non esiste, durata, stessa persona due volte; il ruolo di guida segue il posto", () => {
    const due = accordo({ assignments: [{ occurrence_role_slot_id: "p1", operator_id: OPA, member_role: "conducente" }, { occurrence_role_slot_id: "p2", operator_id: OPB, member_role: "passeggero" }] });
    const b = bozzaDa(due, "Europe/Rome");
    expect(corpoAnteprima({ visitId: VIS }, due, { ...b, inizio: "2027-03-28T02:30" }, "Europe/Rome")).toMatchObject({ ok: false, errori: { inizio: expect.stringMatching(/non esiste/) } });
    for (const m of ["", "0", "1441", "abc"]) expect(corpoAnteprima({ visitId: VIS }, due, { ...b, minuti: m }, "Europe/Rome")).toMatchObject({ ok: false, errori: { minuti: expect.any(String) } });
    expect(corpoAnteprima({ visitId: VIS }, due, { ...b, operatori: { p1: OPA, p2: OPA } }, "Europe/Rome")).toMatchObject({ ok: false, errori: { operatori: expect.stringMatching(/due posti/) } });
    const r = corpoAnteprima({ visitId: VIS }, due, { ...b, conducente: "p2" }, "Europe/Rome");
    expect(r.ok && r.corpo.assignments?.map((a) => a.member_role)).toEqual(["passeggero", "conducente"]);
  });

  test("testi senza codici tecnici", () => {
    for (const t of [...MOTIVI.map((m) => m.testo), testoBlocco("fuori_finestra"), testoBlocco("codice_nuovo"), testoErroreModifica({ stato: 409, code: "codice_nuovo", campi: [] } as never, "La conferma")]) expect(t).not.toMatch(/_/);
  });
});

describe("pannello", () => {
  test("cambio di operatore: elenco dei compatibili, prima e dopo, motivo obbligatorio, nessuna verifica col paziente", async () => {
    const s = monta();
    await pronta();
    expect(document.activeElement).toBe(screen.getByRole("heading", { name: /^Modifica della visita/ }));
    expect(s.anteprime).toEqual([{ visit_id: VIS, use_current_address: false }]);
    expect(screen.getByRole("heading", { name: "Anteprima: niente da cambiare" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^Conferma/ })).toBeNull();
    expect([...(screen.getByLabelText("Operatore") as HTMLSelectElement).options].map((o) => o.text)).toEqual(["Anna Neri", "Bruno Gialli"]);
    scegli("Operatore", OPB);
    expect(screen.getByText(/non corrispondono più all'anteprima/)).toBeTruthy();
    await calcola();
    const riga = within(screen.getByRole("table")).getByRole("row", { name: /^Operatori/ });
    expect(riga.textContent).toMatch(/Anna Neri.*Bruno Gialli/);
    expect(screen.getByText(/non serve sentire di nuovo il paziente/)).toBeTruthy();
    clic("Conferma la modifica");
    await screen.findByText(/Scegli il motivo della modifica/);
    expect(s.conferme).toEqual([]);
    scegli("Motivo della modifica", "indisponibilita_risorsa");
    clic("Conferma la modifica");
    await waitFor(() => expect(s.suConfermata).toHaveBeenCalledTimes(1));
    expect(s.conferme[0]).toMatchObject({ corpo: { reason_code: "indisponibilita_risorsa", patient_verification: null, approved_vehicle_changes: [] }, ifMatch: `"${"2".padStart(64, "0")}"` });
    expect(s.conferme[0]!.chiave).toMatch(UUID);
    expect(s.suInvio.mock.calls).toEqual([[true], [false]]);
  });

  test("non fattibile: dice perche, propone alternative e non offre mai la conferma", async () => {
    const s = monta({ violazioni: { [OPB]: ["qualifica_mancante"] }, alternative: [{ kind: "veicolo", change: accordo({ vehicle_id: VEB }) }] });
    await pronta();
    scegli("Operatore", OPB);
    await calcola(/così non si può fare/);
    expect(screen.getByText("Qualifica mancante")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^Conferma/ })).toBeNull();
    expect(screen.queryByText(/forza|ignora/i)).toBeNull();
    clic("Prova l'alternativa 1");
    await screen.findByRole("heading", { name: /si può fare$/ });
    expect(s.anteprime.at(-1)).toMatchObject({ visit_id: VIS, vehicle_id: VEB });
    expect((screen.getByLabelText("Veicolo") as HTMLSelectElement).value).toBe(VEB);
  });

  test("durata nuova: serve la verifica col paziente; un rifiuto non parte", async () => {
    const s = monta();
    await pronta();
    fireEvent.change(screen.getByLabelText("Durata in minuti"), { target: { value: "45" } });
    await calcola();
    scegli("Motivo della modifica", "richiesta_paziente");
    clic("Conferma la modifica");
    await screen.findByText(/controlla i campi segnati/);
    expect(document.activeElement).toBe(screen.getByLabelText("Come hai sentito il paziente"));
    scegli("Come hai sentito il paziente", "telefono");
    scegli("Risposta del paziente", "rifiutato");
    clic("Usa l'ora attuale");
    clic("Conferma la modifica");
    await screen.findByText(/Il paziente non ha accettato: la modifica/);
    expect(s.conferme).toEqual([]);
    scegli("Risposta del paziente", "accettato");
    clic("Conferma la modifica");
    await waitFor(() => expect(s.suConfermata).toHaveBeenCalled());
    expect(s.conferme[0]!.corpo.patient_verification).toMatchObject({ occurrence_id: OCC, channel: "telefono", outcome: "accettato" });
  });

  test("cambio di veicolo nel turno: si approva quello mostrato, uno per uno", async () => {
    const s = monta({ cambioMezzo: true, doppioCambio: true });
    await pronta();
    scegli("Veicolo", VEB);
    await calcola();
    scegli("Motivo della modifica", "esigenza_operativa");
    clic("Conferma la modifica");
    await screen.findByText(/Approva ogni cambio di veicolo/);
    expect(s.conferme).toEqual([]);
    fireEvent.click(screen.getByLabelText(/Approvo il cambio di veicolo in sede: Anna Neri.*MEZZO-1 \(11:00–12:00\)/));
    clic("Conferma la modifica");
    expect(s.conferme).toEqual([]); // l'altro cambio, stesso veicolo, non e ancora approvato
    fireEvent.click(screen.getByLabelText(/MEZZO-1 \(07:00–08:00\)/));
    clic("Conferma la modifica");
    await waitFor(() => expect(s.suConfermata).toHaveBeenCalled());
    expect(s.conferme[0]!.corpo.approved_vehicle_changes).toEqual([{ operator_id: OPA, other_vehicle_id: VEA }]);
  });

  test("domicilio cambiato: avviso, la visita resta com'e finche non lo si chiede; attrezzatura mancante segnalata ma non blocca", async () => {
    const s = monta({ domicilioCambiato: true, attrezzature: ["99000000-0000-4000-8000-000000000001"] });
    await pronta();
    expect(screen.getByText(/vale ancora per il domicilio di prima/)).toBeTruthy();
    fireEvent.click(screen.getByLabelText("Usa il domicilio nuovo per questa visita"));
    await calcola();
    expect(s.anteprime.at(-1)).toEqual({ visit_id: VIS, use_current_address: true });
    expect(screen.getByText("Cambia: domicilio.")).toBeTruthy();
    expect(screen.getByText(/nessuno della squadra ha questa attrezzatura/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Conferma la modifica" })).toBeTruthy();
  });

  test("rete persa: stessa chiave nel nuovo tentativo; 409: spiega, elenca e chiede di ricalcolare", async () => {
    const s = monta({ forzaConferma: [() => { throw new TypeError("rete"); }, () => json(409, { type: "x", title: "x", status: 409, code: "proposta_non_valida", correlation_id: "c", violations: [{ occurrence_id: OCC, code: "veicolo_indisponibile" }], revalidated: true })] });
    await pronta();
    scegli("Veicolo", VEB);
    await calcola();
    scegli("Motivo della modifica", "altro");
    clic("Conferma la modifica");
    await screen.findByText(/Non sappiamo se la conferma è arrivata/);
    expect((screen.getByLabelText("Motivo della modifica") as HTMLSelectElement).matches(":disabled")).toBe(true); // stesso invio, stessa chiave
    expect(screen.getByRole("button", { name: "Chiudi e rileggi" })).toBeTruthy();
    clic("Conferma la modifica");
    await screen.findByText(/il server ha ricontrollato la modifica/);
    expect(s.conferme[0]!.chiave).toBe(s.conferme[1]!.chiave);
    expect(screen.getByText("Veicolo non disponibile")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Conferma la modifica" })).toBeNull();
    expect(s.suConfermata).not.toHaveBeenCalled();
    await calcola();
    clic("Conferma la modifica"); // il motivo gia scelto resta
    await waitFor(() => expect(s.suConfermata).toHaveBeenCalled());
    expect(s.conferme[2]!.chiave).not.toBe(s.conferme[0]!.chiave);
  });

  test("orario nuovo dopo la verifica: il consenso dato per l'altro orario non vale piu; stesso orario: resta", async () => {
    monta();
    await pronta();
    const inizio = (v: string) => fireEvent.change(screen.getByLabelText("Inizio"), { target: { value: v } });
    inizio("2026-12-21T10:00");
    await calcola();
    scegli("Come hai sentito il paziente", "telefono");
    scegli("Risposta del paziente", "accettato");
    scegli("Veicolo", VEB);
    await calcola();
    expect((screen.getByLabelText("Risposta del paziente") as HTMLSelectElement).value).toBe("accettato");
    inizio("2026-12-21T11:00");
    await calcola();
    expect((screen.getByLabelText("Risposta del paziente") as HTMLSelectElement).value).toBe("");
  });

  test("ritardo gia approvato che resta: si dice l'ora vera, non solo quella concordata", async () => {
    monta({ prevista: "2026-12-21T09:20:00Z" });
    await screen.findByLabelText("Veicolo");
    scegli("Veicolo", VEB);
    await calcola();
    expect(screen.getByText(/la visita comincerà alle 10:20, più tardi dell'orario concordato/)).toBeTruthy();
  });

  test("rimedio non calcolato per rete persa: la prima anteprima non si puo confermare; si ricalcola col rimedio", async () => {
    // dati di viaggio cambiati: la prima lettura sarebbe confermabile da sola
    const prima: Anteprima = {
      id: "d2000000-0000-4000-8000-0000000000ff", digest: "f".repeat(64), expires_at: "2026-12-14T09:15:00Z", visit_id: VIS, occurrence_id: OCC, request_id: "e0000000-0000-4000-8000-000000000002", window_start: "2026-12-21T07:00:00Z", window_end: "2026-12-21T11:00:00Z",
      feasible: true, violations: [], current: accordo(), proposed: accordo(), address_changed: false, changed_fields: ["travel"], patient_verification_required: false, missing_equipment: [], vehicle_changes: [], alternatives: [], compatible_vehicle_ids: [VEA, VEB], compatible_operators: [], driver_ids: [OPA], affected_visit_ids: [], as_of: "2026-12-14T09:00:00Z",
    };
    const s = monta({ forzaAnteprima: [() => json(200, prima), () => { throw new TypeError("rete"); }] }, { da: accordo({ vehicle_id: VEB }) });
    await screen.findByText(/non corrispondono più all'anteprima/);
    expect((screen.getByLabelText("Veicolo") as HTMLSelectElement).value).toBe(VEB);
    expect(screen.queryByRole("button", { name: "Conferma la modifica" })).toBeNull();
    await calcola();
    expect(s.anteprime.at(-1)).toMatchObject({ vehicle_id: VEB });
  });

  test("un collega cambia l'operatore intanto: resta la sua scelta, qui solo l'orario; avviso", async () => {
    let attuale = accordo();
    const s = monta({ attuale: () => attuale });
    await pronta();
    fireEvent.change(screen.getByLabelText("Inizio"), { target: { value: "2026-12-21T10:00" } });
    attuale = accordo({ assignments: [{ occurrence_role_slot_id: POSTO, operator_id: OPB, member_role: "conducente" }] });
    await calcola();
    expect(screen.getByText(/qualcun altro ha cambiato questa visita/)).toBeTruthy();
    expect((screen.getByLabelText("Operatore") as HTMLSelectElement).value).toBe(OPB);
    clic("Calcola l'anteprima");
    await waitFor(() => expect(screen.queryByText(/qualcun altro ha cambiato/)).toBeNull());
    expect(s.anteprime.at(-1)).not.toHaveProperty("assignments");
  });

  test("due posti, uno cambiato per parte: resta la scelta del collega e l'anteprima che la annullava non e confermabile", async () => {
    const C = "a1000000-0000-4000-8000-000000000003", D = "a1000000-0000-4000-8000-000000000004";
    const due = (x: string, y: string) => accordo({ assignments: [{ occurrence_role_slot_id: "p1", operator_id: x, member_role: "conducente" }, { occurrence_role_slot_id: "p2", operator_id: y, member_role: "passeggero" }] });
    expect(riporta({ ...bozzaDa(due(OPA, OPB), "Europe/Rome"), operatori: { p1: C, p2: OPB } }, due(OPA, OPB), due(OPA, D), "Europe/Rome").operatori).toEqual({ p1: C, p2: D });
    let attuale = due(OPA, OPB);
    const s = monta({ attuale: () => attuale }, { da: due(C, OPB) });
    await screen.findByRole("heading", { name: /si può fare$/ });
    attuale = due(OPA, D);
    clic("Calcola l'anteprima");
    await screen.findByText(/qualcun altro ha cambiato questa visita/);
    expect(screen.queryByRole("button", { name: "Conferma la modifica" })).toBeNull();
    await calcola();
    expect(s.anteprime.at(-1)!.assignments?.map((x) => x.operator_id)).toEqual([C, D]);
    expect(screen.getByRole("button", { name: "Conferma la modifica" })).toBeTruthy();
  });

  test("domicilio nuovo tolto dopo la verifica: il consenso si chiede di nuovo", async () => {
    monta({ domicilioCambiato: true });
    await pronta();
    fireEvent.change(screen.getByLabelText("Inizio"), { target: { value: "2026-12-21T10:00" } });
    fireEvent.click(screen.getByLabelText("Usa il domicilio nuovo per questa visita"));
    await calcola();
    scegli("Risposta del paziente", "accettato");
    fireEvent.click(screen.getByLabelText("Usa il domicilio nuovo per questa visita"));
    await calcola();
    expect((screen.getByLabelText("Risposta del paziente") as HTMLSelectElement).value).toBe("");
  });

  test("esito incerto (500) e poi gia confermata: mai «nulla e cambiato»; chiudendo si rilegge", async () => {
    const s = monta({ forzaConferma: [() => problema(500, "errore_interno"), () => problema(409, "conflitto_concorrente"), () => problema(409, "proposta_gia_confermata")] });
    await pronta();
    scegli("Veicolo", VEB);
    await calcola();
    scegli("Motivo della modifica", "altro");
    clic("Conferma la modifica");
    await screen.findByText(/Non sappiamo se la conferma è arrivata/);
    expect(s.suInvio).toHaveBeenLastCalledWith(true); // il resto della pagina resta fermo
    clic("Conferma la modifica");
    await waitFor(() => expect(s.conferme).toHaveLength(2));
    await waitFor(() => expect((screen.getByRole("button", { name: "Conferma la modifica" }) as HTMLButtonElement).disabled).toBe(false));
    expect(screen.getByText(/Non sappiamo se la conferma è arrivata/)).toBeTruthy(); // le risorse occupate non dicono nulla del primo invio
    clic("Conferma la modifica");
    const m = await screen.findByText(/risulta già confermata/);
    expect(m.textContent).not.toMatch(/Nulla è cambiato/);
    clic("Chiudi e rileggi");
    expect(s.suChiudi).toHaveBeenCalledWith(true);
  });

  test("visita gia partita: lo dice e si puo solo chiudere o riprovare", async () => {
    const s = monta({ forzaAnteprima: [() => problema(409, "visita_non_modificabile")] });
    await screen.findByText(/già partita o conclusa/);
    expect(screen.queryByLabelText("Inizio")).toBeNull();
    expect(screen.getByRole("button", { name: "Riprova" })).toBeTruthy();
    clic("Chiudi senza cambiare");
    expect(s.suChiudi).toHaveBeenCalled();
  });

  test("occorrenza da assegnare a mano: parte dallo slot, senza durata ne motivo, con la verifica", async () => {
    const s = monta({}, { bersaglio: { occurrenceId: OCC }, da: accordo({ vehicle_id: VEB }) });
    await screen.findByRole("heading", { name: /si può fare$/ });
    expect(s.anteprime).toHaveLength(1);
    expect(s.anteprime[0]).toMatchObject({ occurrence_id: OCC, vehicle_id: VEB });
    expect(screen.queryByLabelText("Durata in minuti")).toBeNull();
    expect(screen.queryByLabelText("Motivo della modifica")).toBeNull();
    scegli("Come hai sentito il paziente", "telefono");
    scegli("Risposta del paziente", "accettato");
    clic("Usa l'ora attuale");
    clic("Conferma la visita");
    await waitFor(() => expect(s.suConfermata).toHaveBeenCalled());
    expect(s.conferme[0]!.corpo.reason_code).toBeNull();
  });
});

test("Conflitti: un rimedio si usa passando dall'anteprima e dalla conferma; poi l'elenco si rilegge", async () => {
  const c = conflitto(1, { visit_id: VIS });
  const a = creaServitoreConflitti({ conflitti: [c], rimedi: [rimedio("veicolo", VEB)] });
  const b = creaServitoreModifiche();
  const f = async (i: RequestInfo | URL, init?: RequestInit) => {
    const r = i instanceof Request ? i : new Request(i, init);
    if (!r.url.includes("/manual-previews")) return a.fetchFinto(r);
    const e = await b.fetchFinto(r);
    if (r.url.endsWith("/confirm") && e.status === 200) c.state = "risolto";
    return e;
  };
  const contesto: ContestoSede = { tenantId: TENANT, accountId: "22222222-2222-4222-8222-222222222222", sede: sedeA, leggiBozza: () => "", scriviBozza: () => undefined, sessioneScaduta: vi.fn(), sedeNonValida: vi.fn() };
  render(<ProviderSede value={contesto}><Conflitti client={creaClient("http://api.prova", f as typeof fetch)} /></ProviderSede>);
  fireEvent.click(await screen.findByRole("button", { name: /^Apri il conflitto/ }));
  fireEvent.click(await screen.findByRole("button", { name: "Cerca rimedi" }));
  fireEvent.click(await screen.findByRole("button", { name: "Usa il rimedio 1: altro veicolo" }));
  await screen.findByRole("heading", { name: /si può fare$/ });
  expect(b.anteprime).toEqual([{ visit_id: VIS, use_current_address: false }, { visit_id: VIS, use_current_address: false, vehicle_id: VEB }]);
  expect(b.conferme).toEqual([]);
  scegli("Motivo della modifica", "indisponibilita_risorsa");
  clic("Conferma la modifica");
  await screen.findByText(/^Fatto: visita modificata/);
  await screen.findByText(/Nessun conflitto aperto/);
});

test("Richieste: «Modifica», «Aggiorna il domicilio» e «Cambia a mano» aprono il pannello giusto; dopo la conferma si rilegge", async () => {
  const visita = { visit_id: VIS, agreed_start: "2026-12-21T08:00:00Z", feasibility_state: "fattibile", reason_codes: [], evaluated_at: "2026-12-14T09:00:00Z", address_changed: true };
  const a = creaServitoreRichieste({ priorita: "ordinaria", statoRichiesta: "parzialmente_pianificata", occorrenza: (i) => (i === 0 ? { planning_state: "confermata", visit: visita } : {}) });
  const b = creaServitoreModifiche({ domicilioCambiato: true });
  const f = async (i: RequestInfo | URL, init?: RequestInit) => {
    const r = i instanceof Request ? i : new Request(i, init);
    return r.url.includes("/manual-previews") ? b.fetchFinto(r) : a.fetchFinto(r);
  };
  const contesto: ContestoSede = { tenantId: TENANT, accountId: "22222222-2222-4222-8222-222222222222", sede: sedeA, leggiBozza: () => "", scriviBozza: () => undefined, sessioneScaduta: vi.fn(), sedeNonValida: vi.fn() };
  render(<ProviderSede value={contesto}><Richieste client={creaClient("http://api.prova", f as typeof fetch)} suNegato={vi.fn()} /></ProviderSede>);
  const riga = (await screen.findAllByText("Marco Verdi"))[0]!.closest("tr") as HTMLElement;
  fireEvent.click(within(riga).getByRole("button", { name: /^Apri la richiesta/ }));
  await screen.findByText(/Domicilio del paziente cambiato dopo la conferma/);
  clic(/^Modifica la visita del 21\/12\/2026/);
  await pronta();
  expect(b.anteprime.at(-1)).toEqual({ visit_id: VIS, use_current_address: false });
  clic("Chiudi senza cambiare");
  clic(/^Cerca slot per il 23\/12\/2026/);
  fireEvent.click(await screen.findByRole("button", { name: "Cambia a mano la proposta 1" }));
  await screen.findByRole("heading", { name: /^Assegnazione a mano/ });
  await waitFor(() => expect(b.anteprime.at(-1)).toMatchObject({ occurrence_id: "f0000000-0000-4000-8000-000000000002" }));
  await screen.findByRole("button", { name: "Conferma la visita" });
  clic("Chiudi senza cambiare");
  clic(/^Aggiorna il domicilio della visita del 21\/12\/2026/);
  await screen.findByText("Cambia: domicilio.");
  expect(b.anteprime.at(-1)).toEqual({ visit_id: VIS, use_current_address: true });
  scegli("Motivo della modifica", "correzione_dati");
  scegli("Come hai sentito il paziente", "telefono");
  scegli("Risposta del paziente", "accettato");
  clic("Usa l'ora attuale");
  const letture = () => a.chiamate.filter((c) => c.metodo === "GET" && c.percorso.endsWith("/occurrences")).length;
  const prima = letture();
  clic("Conferma la modifica");
  await screen.findByText(/^Fatto: visita modificata \(revisione n\. 7/);
  await waitFor(() => expect(letture()).toBeGreaterThan(prima));
});
