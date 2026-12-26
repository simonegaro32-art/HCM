// Ondata 6 di M07 nell'hub: scenari a confronto e conferma (W-STA-004, W-HUB-005), assenza (W-STA-004), sostituzione (W-STA-010),
// guasto (W-VEH-005), ritardi (W-OPT-014) e controlli (W-HUB-034). UI-RES-03, UI-RES-07. Fetch finto, nessuna rete.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, test, vi } from "vitest";
import { creaClient } from "../../src/api/client";
import { ProviderSede, type ContestoSede } from "../../src/contesto/sede";
import Controlli, { ultimi } from "../../src/hub/Controlli";
import DettaglioVisita from "../../src/hub/DettaglioVisita";
import Assenze from "../../src/operatori/Assenze";
import type { ContestoOperatori } from "../../src/operatori/contesto";
import Conflitti from "../../src/pagine/Conflitti";
import { visiteColpite, type Controllo } from "../../src/scenari/api";
import Scenari, { type Avvio, type ContestoScenari } from "../../src/scenari/Scenari";
import { spiegaNessuno, testoErroreScenari } from "../../src/scenari/testi";
import { conflitto, creaServitoreConflitti } from "./servitoreConflitti";
import { json, problema, sedeA, TENANT } from "./servitore";
import { NOMI, OPA, OPB, VEA, VEB, VIS } from "./datiVisite";
import { O1, RICERCA, ricerca, SC1, SC2, V2, VISITE } from "./datiScenari";
import { creaServitoreScenari, type OpzioniScenari } from "./servitoreScenari";

afterEach(() => { cleanup(); vi.restoreAllMocks(); });
const FUSO = "Europe/Rome";
const clic = (n: string | RegExp) => fireEvent.click(screen.getByRole("button", { name: n }));
const scrivi = (n: string | RegExp, v: string) => fireEvent.change(screen.getByLabelText(n), { target: { value: v } });
const ctxDi = (f: typeof fetch): ContestoScenari => ({ client: creaClient("http://api.prova", f), tenantId: TENANT, siteId: sedeA.id, fuso: FUSO, fallimento: () => "Errore: problema." });
const CERCA: Avvio = { t: "cerca", corpo: { visit_ids: [VIS, V2] } };

function monta(opz: OpzioniScenari = {}, avvio: Avvio = CERCA) {
  const s = creaServitoreScenari(opz);
  const p = { suConfermato: vi.fn(), suChiudi: vi.fn(), suInvio: vi.fn() };
  render(<Scenari ctx={ctxDi(s.fetchFinto as typeof fetch)} avvio={avvio} {...p} />);
  return { ...s, ...p };
}
const riga = (tabella: HTMLElement, nome: string) => within(within(tabella).getByRole("rowheader", { name: nome }).closest("tr")!).getAllByRole("cell").map((c) => c.textContent);

describe("scenari a confronto", () => {
  test("stesse voci per tutti, nomi dei pazienti da sentire, nessuna scrittura prima della conferma", async () => {
    const s = monta();
    const t = await screen.findByRole("table", { name: /Scenari a confronto/ });
    expect(riga(t, "Visite sistemate")).toEqual(["2", "1"]);
    expect(riga(t, "Visite che restano da sistemare")).toEqual(["0", "1 (!)"]);
    expect(riga(t, "Pazienti da sentire")).toEqual(["0", "1"]);
    expect(riga(t, "Cambi di veicolo da approvare")).toEqual(["0", "1"]);
    expect(await screen.findByText(/^Rosa Bianchi, Medicazione, 21\/12\/2026.*Operatore fuori turno$/)).toBeTruthy();
    expect(s.dopo("/planning/scenario-searches")[0]!.corpo).toEqual({ visit_ids: [VIS, V2] });
    expect(s.chiamate.some((c) => c.coda.endsWith("/confirm"))).toBe(false);
  });

  test("scenario che cambia solo la squadra: niente telefonate, serve il motivo; il corpo parte con digest e chiave", async () => {
    const s = monta();
    await screen.findByRole("table", { name: /Scenari a confronto/ });
    clic("Vedi lo scenario 1");
    const t = screen.getByRole("table", { name: /prima e dopo/ });
    await waitFor(() => expect(within(t).getAllByText(/Prima: Anna Neri/)).toHaveLength(2));
    expect(within(t).getAllByText("Bruno Gialli")).toHaveLength(2);
    expect(screen.getByText(/non serve sentire i pazienti/)).toBeTruthy();
    expect(screen.getByText(/Si aggiorna anche il giro di un'altra visita/)).toBeTruthy();
    clic("Conferma lo scenario");
    expect(screen.getByText("Errore: Scegli il motivo della riorganizzazione.")).toBeTruthy();
    expect(s.chiamate.some((c) => c.coda.endsWith("/confirm"))).toBe(false);
    scrivi("Motivo della riorganizzazione", "indisponibilita_risorsa");
    clic("Conferma lo scenario");
    await waitFor(() => expect(s.suConfermato).toHaveBeenCalledTimes(1));
    expect(s.suConfermato.mock.calls[0]![0]).toBe("Fatto: riorganizzazione confermata (revisione n. 9 del calendario). 2 visite sistemate.");
    const c = s.dopo(`/planning/scenarios/${SC1}/confirm`)[0]!;
    expect(c).toMatchObject({ ifMatch: '"d1"', corpo: { reason_code: "indisponibilita_risorsa", patient_verifications: [], approved_vehicle_changes: [] } });
    expect(c.chiave).toMatch(/^[0-9a-f-]{36}$/);
  });

  test("orario cambiato e cambio di mezzo: verifica del paziente e approvazione obbligatorie; l'irrisolta si dice prima e dopo", async () => {
    const s = monta();
    await screen.findByRole("table", { name: /Scenari a confronto/ });
    await screen.findByText(/^Marco Verdi/);
    clic("Vedi lo scenario 2");
    expect(screen.getByText(/queste visite restano confermate com'erano ma non si possono fare/)).toBeTruthy();
    expect(screen.getByRole("group", { name: "Verifica con Rosa Bianchi: 21/12/2026, 10:15–10:45" })).toBeTruthy();
    scrivi("Motivo della riorganizzazione", "esigenza_operativa");
    clic("Conferma lo scenario");
    expect(screen.getByText(/Approva ogni cambio di veicolo/)).toBeTruthy();
    expect(screen.getByText("Errore: Scegli il canale della verifica col paziente.")).toBeTruthy();
    fireEvent.click(screen.getByLabelText(/Approvo il cambio di veicolo in sede: Bruno Gialli.*MEZZO-2/));
    scrivi("Come hai sentito il paziente", "telefono");
    scrivi("Risposta del paziente", "rifiutato");
    clic("Conferma lo scenario");
    expect(screen.getByText(/Senza il sì di questo paziente lo scenario non si può confermare/)).toBeTruthy();
    expect(s.chiamate.some((c) => c.coda.endsWith("/confirm"))).toBe(false);
    scrivi("Risposta del paziente", "accettato");
    clic("Usa l'ora attuale");
    clic("Conferma lo scenario");
    await waitFor(() => expect(s.suConfermato).toHaveBeenCalled());
    expect(s.suConfermato.mock.calls[0]![0]).toContain("Attenzione: 1 visita resta da sistemare.");
    expect(s.dopo(`/planning/scenarios/${SC2}/confirm`)[0]!.corpo).toMatchObject({
      patient_verifications: [{ occurrence_id: O1, channel: "telefono", outcome: "accettato" }], approved_vehicle_changes: [{ operator_id: OPB, other_vehicle_id: VEB }],
    });
  });

  test("risposta persa: tutto bloccato, si ripete con la stessa chiave; chiudendo si rilegge", async () => {
    const s = monta({ forza: { [`POST /planning/scenarios/${SC1}/confirm`]: [() => Promise.reject(new TypeError("rete")), () => problema(503, "servizio_non_disponibile")] } });
    await screen.findByRole("table", { name: /Scenari a confronto/ });
    clic("Vedi lo scenario 1");
    scrivi("Motivo della riorganizzazione", "altro");
    clic("Conferma lo scenario");
    await screen.findByText(/Non sappiamo se la conferma è arrivata/);
    expect(screen.getByRole("group", { name: /Motivo e accordo/ }).hasAttribute("disabled")).toBe(true);
    clic("Conferma lo scenario");
    await waitFor(() => expect(s.dopo(`/planning/scenarios/${SC1}/confirm`)).toHaveLength(2));
    const [a, b] = s.dopo(`/planning/scenarios/${SC1}/confirm`);
    expect(a!.chiave).toBe(b!.chiave);
    await waitFor(() => expect(screen.getByRole<HTMLButtonElement>("button", { name: "Chiudi e rileggi" }).disabled).toBe(false));
    clic("Chiudi e rileggi");
    expect(s.suChiudi).toHaveBeenCalledWith(true);
    expect(s.suConfermato).not.toHaveBeenCalled();
  });

  test("scenario superato: nessuna conferma da ripetere, si cerca di nuovo", async () => {
    const s = monta({ forza: { [`POST /planning/scenarios/${SC1}/confirm`]: [() => problema(409, "proposta_superata")] } });
    await screen.findByRole("table", { name: /Scenari a confronto/ });
    clic("Vedi lo scenario 1");
    scrivi("Motivo della riorganizzazione", "altro");
    clic("Conferma lo scenario");
    await screen.findByText(/lo scenario non è più valido.*Nessuna visita è cambiata/);
    expect(screen.queryByRole("button", { name: "Conferma lo scenario" })).toBeNull();
    clic("Cerca di nuovo");
    await waitFor(() => expect(s.dopo("/planning/scenario-searches")).toHaveLength(2));
  });

  test("nessuno scenario: dice perché e che cosa fare; niente da sistemare non è un errore", async () => {
    monta({ ricerca: ricerca({ scenarios: [], result_class: "SEARCH_EXHAUSTED_SUBDOMAIN", diagnostic_codes: ["qualifica_mancante"] }) });
    await screen.findByRole("heading", { name: "Nessuno scenario trovato" });
    expect(screen.getByText(/nessuna di queste visite si può sistemare.*Motivi: Qualifica mancante\./)).toBeTruthy();
    cleanup();
    monta({ forza: { "POST /planning/scenario-searches": [() => problema(409, "nessuna_visita_da_sistemare")] } });
    expect((await screen.findByRole("alert")).textContent).toMatch(/^Attenzione: adesso nessuna di queste visite/);
    expect(spiegaNessuno({ result_class: "DATA_UNAVAILABLE" })).toContain("viaggi");
    expect(testoErroreScenari({ stato: 403, code: "permesso_negato", campi: [] } as never, "x")).toContain("accesso non consente");
  });

  test("ricerca già fatta dal server: scenari scaduti non si aprono; una visita illeggibile si dice", async () => {
    const r = ricerca();
    const s = monta({ ricerca: { ...r, scenarios: r.scenarios.map((x) => ({ ...x, state: "superata" as const })) }, hub: { visite: [VISITE[0]!] } }, { t: "leggi", id: RICERCA });
    await screen.findByText(/questi scenari sono scaduti/);
    expect(screen.queryByRole("button", { name: /Vedi lo scenario/ })).toBeNull();
    expect(await screen.findByText(/Visita non leggibile con il tuo accesso/)).toBeTruthy();
    clic("Cerca di nuovo");
    await waitFor(() => expect(s.dopo("/planning/scenario-searches")[0]!.corpo).toEqual({ visit_ids: [VIS, V2] }));
  });
});

describe("visite in corso, errori e risposte incerte", () => {
  test("una visita già cominciata resta com'è: non è fra quelle da sistemare, né prima né dopo la conferma", async () => {
    const r = ricerca();
    const s = monta({ ricerca: { ...r, scenarios: [{ ...r.scenarios[0]!, changes: r.scenarios[0]!.changes.slice(0, 1), unresolved: [{ visit_id: V2, reason_codes: ["gia_iniziata"] }] }] } });
    const t = await screen.findByRole("table", { name: /Scenari a confronto/ });
    expect(riga(t, "Visite che restano da sistemare")).toEqual(["0"]);
    clic("Vedi lo scenario 1");
    expect(screen.getByText("Già cominciate, restano come sono:")).toBeTruthy();
    expect(screen.queryByText(/non si possono fare/)).toBeNull();
    scrivi("Motivo della riorganizzazione", "altro");
    clic("Conferma lo scenario");
    await waitFor(() => expect(s.suConfermato).toHaveBeenCalled());
    expect(s.suConfermato.mock.calls[0]![0]).not.toContain("da sistemare");
  });

  test("se la nuova ricerca fallisce si può riprovare", async () => {
    const s = monta({ forza: { "POST /planning/scenario-searches": [() => Promise.reject(new TypeError("rete"))] } }, { t: "leggi", id: RICERCA });
    await screen.findByRole("table", { name: /Scenari a confronto/ });
    clic("Cerca di nuovo");
    await screen.findByRole("alert");
    clic("Cerca di nuovo");
    await screen.findByRole("table", { name: /Scenari a confronto/ });
    expect(s.dopo("/planning/scenario-searches").map((x) => x.corpo)).toEqual([{ visit_ids: [VIS, V2] }, { visit_ids: [VIS, V2] }]);
  });
});

describe("assenza di un operatore", () => {
  const montaA = (opz: OpzioniScenari) => {
    const s = creaServitoreScenari(opz);
    render(<Assenze ctx={ctxDi(s.fetchFinto as typeof fetch) as ContestoOperatori} operatoreId={OPA} />);
    return s;
  };
  test("si registra subito, dice quante visite non si fanno più e porta agli scenari", async () => {
    const s = montaA({ colpite: [VIS, V2] });
    await screen.findByText(/Nessuna assenza negli ultimi 30 giorni/);
    scrivi("Assente fino al (facoltativo)", "2026-12-22T20:00");
    clic("Registra assenza");
    await screen.findByText(/^Fatto: assenza registrata dal 14\/12\/2026.* al 22\/12\/2026/);
    expect(s.dopo(`/operators/${OPA}/unavailability`)[0]!.corpo).toEqual({ reason_code: "assenza_imprevista", ends_at: "2026-12-22T20:00:00+01:00" });
    expect(screen.getByText(/2 visite confermate non si possono più fare come sono senza questo operatore\. Nessuna è stata cambiata/)).toBeTruthy();
    expect(screen.getByRole("rowheader", { name: "Assenza imprevista" })).toBeTruthy();
    clic("Cerca come riorganizzarle");
    await screen.findByRole("table", { name: /Scenari a confronto/ });
    expect(s.dopo("/planning/scenario-searches")[0]!.corpo).toEqual({ visit_ids: [VIS, V2] });
  });
  test("conferma senza risposta: chiudendo non si dice più che nessuna visita è cambiata, e si rilegge", async () => {
    const s = montaA({ colpite: [VIS, V2], forza: { [`POST /planning/scenarios/${SC1}/confirm`]: [() => Promise.reject(new TypeError("rete"))] } });
    await screen.findByText(/Nessuna assenza negli ultimi 30 giorni/);
    clic("Registra assenza");
    await screen.findByText(/Nessuna è stata cambiata/);
    clic("Cerca come riorganizzarle");
    await screen.findByRole("table", { name: /Scenari a confronto/ });
    clic("Vedi lo scenario 1");
    scrivi("Motivo della riorganizzazione", "altro");
    clic("Conferma lo scenario");
    await screen.findByText(/Non sappiamo se la conferma è arrivata/);
    const letture = s.dopo(`/operators/${OPA}/unavailability`, "GET").length;
    clic("Chiudi e rileggi");
    expect(await screen.findByText(/potrebbe essere già stata confermata/)).toBeTruthy();
    expect(screen.queryByText(/Nessuna è stata cambiata/)).toBeNull();
    await waitFor(() => expect(s.dopo(`/operators/${OPA}/unavailability`, "GET").length).toBeGreaterThan(letture));
  });
  test("nessuna visita colpita; chiusura; errori in parole semplici", async () => {
    const s = montaA({ forza: { [`POST /operators/${OPA}/unavailability`]: [() => json(422, { status: 422, code: "validazione", field_errors: [{ field: "ends_at", code: "periodo_non_valido" }] })] } });
    await screen.findByText(/Nessuna assenza negli ultimi 30 giorni/);
    scrivi("Assente dal (facoltativo)", "2026-12-22T20:00");
    scrivi("Assente fino al (facoltativo)", "2026-12-22T08:00");
    clic("Registra assenza");
    expect(screen.getByText("Errore: la fine deve essere dopo l'inizio.")).toBeTruthy();
    expect(s.dopo(`/operators/${OPA}/unavailability`)).toHaveLength(0);
    scrivi("Assente dal (facoltativo)", "");
    clic("Registra assenza");
    await screen.findByText("Errore: problema.");
    clic("Registra assenza");
    await screen.findByText("Nessuna visita confermata è diventata da sistemare.");
    clic("Chiudi assenza adesso");
    await screen.findByText("Fatto: assenza chiusa adesso.");
    expect(await screen.findByText("Conclusa")).toBeTruthy();
  });
});

describe("dettaglio della visita", () => {
  function montaV(opz: OpzioniScenari = {}) {
    const s = creaServitoreScenari(opz);
    const suCambiata = vi.fn();
    render(<DettaglioVisita ctx={ctxDi(s.fetchFinto as typeof fetch)} id={VIS} nomi={NOMI} vai={vi.fn()} suChiudi={vi.fn()} suCambiata={suCambiata} />);
    return { ...s, suCambiata };
  }
  test("ritardo assorbito: la fine segue l'inizio, serve il motivo, l'orario concordato resta", async () => {
    const s = montaV();
    fireEvent.click(await screen.findByRole("button", { name: "Segnala un ritardo" }));
    expect(screen.getByLabelText<HTMLInputElement>("Fine prevista").value).toBe("2026-12-21T09:30");
    scrivi("Inizio previsto", "2026-12-21T09:10");
    expect(screen.getByLabelText<HTMLInputElement>("Fine prevista").value).toBe("2026-12-21T09:40");
    clic("Segnala il ritardo");
    expect(screen.getByText("Errore: scegli il motivo.")).toBeTruthy();
    scrivi("Motivo del ritardo", "traffico");
    clic("Segnala il ritardo");
    await screen.findByRole("heading", { name: "Fatto: orari aggiornati" });
    const c = s.dopo(`/visits/${VIS}/delays`);
    expect(c).toHaveLength(1);
    expect(c[0]!.corpo).toMatchObject({ expected_start: "2026-12-21T09:10:00+01:00", expected_end: "2026-12-21T09:40:00+01:00", reason: "traffico" });
    expect(screen.queryByRole("button", { name: "Cerca come riorganizzare" })).toBeNull();
    expect(s.suCambiata).toHaveBeenCalled();
  });
  test("rete persa: ripetere usa lo stesso id; ritardo grave: gli scenari del server sono già pronti", async () => {
    const orario = (id: string, stato: "orario_mancato" | "rischio_turno") => ({ visit_id: id, expected_start: "2026-12-21T10:00:00Z", expected_end: "2026-12-21T10:30:00Z", state: stato, delay_minutes: 60 });
    const s = montaV({ ritardo: { outcome: "rischio_turno", reorganization_needed: true, visits: [orario(VIS, "orario_mancato"), orario(V2, "rischio_turno")], scenario_search: ricerca() }, forza: { [`POST /visits/${VIS}/delays`]: [() => Promise.reject(new TypeError("rete"))] } });
    fireEvent.click(await screen.findByRole("button", { name: "Segnala un ritardo" }));
    scrivi("Motivo del ritardo", "imprevisto");
    clic("Segnala il ritardo");
    await screen.findByText("Errore: problema.");
    clic("Segnala il ritardo");
    await screen.findByRole("table", { name: /Scenari a confronto/ });
    const [a, b] = s.dopo(`/visits/${VIS}/delays`);
    expect(a!.corpo!["client_event_id"]).toBe(b!.corpo!["client_event_id"]);
    expect(s.dopo("/planning/scenario-searches")).toHaveLength(0);
    expect(screen.getAllByText(/Turno a rischio \(!\)/).length).toBeGreaterThan(0);
  });
  test("sostituzione: chi esce e chi entra vanno al server, che risponde con uno scenario", async () => {
    const s = montaV();
    fireEvent.click(await screen.findByRole("button", { name: "Sostituisci una persona" }));
    clic("Controlla la sostituzione");
    expect(screen.getByText("Errore: scegli chi entra.")).toBeTruthy();
    expect(within(screen.getByLabelText("Chi entra")).queryByText("Anna Neri")).toBeNull();
    scrivi("Chi entra", OPB);
    clic("Controlla la sostituzione");
    await screen.findByRole("heading", { name: "Risultato della sostituzione" });
    await waitFor(() => expect(s.dopo("/planning/scenario-searches")[0]!.corpo).toEqual({ visit_ids: [VIS], replaced_operator_id: OPA, substitute_operator_id: OPB }));
  });
  test("ritardo già segnalato: si vede accanto all'orario concordato", async () => {
    montaV({ hub: { visite: [{ ...VISITE[0]!, delay: { expected_start: "2026-12-21T08:20:00Z", expected_end: "2026-12-21T08:50:00Z", state: "orario_mancato", return_to_site_possible: false } }] } });
    expect(await screen.findByText(/comincerà alle 09:20 e finirà alle 09:50\. Orario mancato \(!\)/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Riorganizza il giro" })).toBeTruthy();
  });
});

const controllo = (n: number, giorno: string, over: Partial<Controllo> = {}): Controllo => ({ id: `ae000000-0000-4000-8000-${String(n).padStart(12, "0")}`, service_date: giorno, kind: "giorno_prima", started_at: "2026-12-14T06:00:00Z", visits_checked: 4, visits_to_fix: 2, pending_occurrences: 1, scenario_search_id: RICERCA, ...over });
describe("controlli del programma", () => {
  test("un controllo per giorno, da oggi in poi; si aprono le proposte; il controllo a mano dice com'è andato", async () => {
    const items = [controllo(3, "2026-12-15"), controllo(2, "2026-12-15", { visits_to_fix: 9 }), controllo(1, "2026-12-13")];
    expect(ultimi(items, "2026-12-14").map((c) => c.id)).toEqual([items[0]!.id]);
    const s = creaServitoreScenari({ hub: { controlli: items }, controllo: { repeated: true } });
    const suCambiato = vi.fn();
    render(<Controlli ctx={ctxDi(s.fetchFinto as typeof fetch)} oggi="2026-12-14" lettura="a" suCambiato={suCambiato} />);
    const t = await screen.findByRole("table", { name: /L'ultimo controllo di ogni giorno/ });
    expect(riga(t, "15/12/2026").slice(1, 4)).toEqual(["4", "2 (!)", "1"]);
    clic("Vedi come sistemare le visite del 15/12/2026");
    await screen.findByRole("table", { name: /Scenari a confronto/ });
    clic("Controlla domani");
    await screen.findByText("Fatto: dall'ultimo controllo non è cambiato niente, vale quello. Giorno 15/12/2026: nessuna visita da sistemare.");
    expect(s.dopo("/planning/checks")[0]!.corpo).toEqual({ service_date: "2026-12-15" });
    expect(suCambiato).toHaveBeenCalledTimes(1);
  });
  test("senza permesso il riquadro non c'è", async () => {
    const s = creaServitoreScenari({ forza: { "GET /planning/checks": [() => problema(403, "permesso_negato")] } });
    render(<Controlli ctx={ctxDi(s.fetchFinto as typeof fetch)} oggi="2026-12-14" lettura="a" suCambiato={vi.fn()} />);
    await waitFor(() => expect(screen.queryByRole("heading")).toBeNull());
  });
});

describe("conflitti e guasti", () => {
  test("più visite non fattibili si riorganizzano insieme (CA-HUB-005-01)", async () => {
    const c = creaServitoreConflitti({ conflitti: [conflitto(1), conflitto(2), conflitto(3, { feasibility_state: "da_verificare" })] });
    const corpi: unknown[] = [];
    const f = vi.fn(async (i: RequestInfo | URL, init?: RequestInit) => {
      const r = i instanceof Request ? i : new Request(i, init);
      if (r.url.endsWith("/planning/scenario-searches")) { corpi.push(await r.json()); return json(200, ricerca()); }
      return c.fetchFinto(r);
    });
    const contesto: ContestoSede = { tenantId: TENANT, accountId: OPA, sede: sedeA, leggiBozza: () => "", scriviBozza: () => undefined, sessioneScaduta: vi.fn(), sedeNonValida: vi.fn() };
    render(<ProviderSede value={contesto}><Conflitti client={creaClient("http://api.prova", f)} /></ProviderSede>);
    fireEvent.click(await screen.findByRole("button", { name: "Riorganizza insieme le 2 visite non fattibili" }));
    await screen.findByRole("table", { name: /Scenari a confronto/ });
    expect(corpi).toEqual([{ visit_ids: [conflitto(1).visit_id, conflitto(2).visit_id] }]);
  });
  test("visite colpite da un fermo: quelle del veicolo e quelle nate adesso; lettura fallita = non si sa", async () => {
    const vecchio = "2026-12-14T07:00:00Z";
    const c = creaServitoreConflitti({ pagina: 2, conflitti: [conflitto(1, { vehicle_id: VEA, last_seen_at: vecchio }), conflitto(2, { vehicle_id: VEB, last_seen_at: vecchio }), conflitto(3, { vehicle_id: null, last_seen_at: "2026-12-14T09:00:01Z" }), conflitto(4, { vehicle_id: VEA, feasibility_state: "fattibile" })] });
    const client = creaClient("http://api.prova", c.fetchFinto);
    expect(await visiteColpite(client, TENANT, sedeA.id, VEA, "2026-12-14T09:00:00Z")).toEqual([conflitto(1).visit_id, conflitto(3).visit_id]);
    const giu = creaClient("http://api.prova", vi.fn(async () => problema(503, "servizio_non_disponibile")));
    expect(await visiteColpite(giu, TENANT, sedeA.id, VEA, vecchio)).toBeNull();
  });
});

