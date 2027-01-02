// Hub amministrativo (ondata 7 di M06): pagina iniziale, visite, viste, ricerca, storico, bozze e presenza. Server finto, dati
// sintetici. Orologio fermo al 14/12/2026, un lunedi.
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { creaClient } from "../../src/api/client";
import { Suspense, useState } from "react";
import Lavoro, { type PaginaLavoro } from "../../src/componenti/Lavoro";
import { ProviderSede, type ContestoSede } from "../../src/contesto/sede";
import { testoEvento, testoValore } from "../../src/hub/testi";
import { corpoVista, daVista, ordina, partenza, passa, scartoDi } from "../../src/hub/vista";
import { daRiprendere, daSalvare } from "../../src/richieste/modModello";
import type { Meta } from "../../src/hub/contesto";
import { NOMI as PAROLE } from "../../src/testi/parole";
import { json, problema, sedeA, TENANT } from "./servitore";
import { creaHub, evento, IO, PAZ, RIC, visita, type OpzioniHub } from "./servitoreHub";
import { NOMI, OPA, OPB, VEA, VEB, VIS } from "./datiVisite";

const ADESSO = Date.parse("2026-12-14T09:00:00Z");
const FUSO = "Europe/Rome";
const V2 = "f2000000-0000-4000-8000-000000000002";
beforeEach(() => { vi.useFakeTimers({ toFake: ["Date"], now: ADESSO }); });
afterEach(() => { cleanup(); vi.useRealTimers(); });

/** Il pezzo di App che serve qui: una pagina alla volta; «vai» verso una visita apre Visite, il resto esce. */
const DA_PROVARE: PaginaLavoro[] = ["inizio", "visite", "cerca", "storico", "esporta", "bozze"];
function Pagine({ client, vai }: { client: ReturnType<typeof creaClient>; vai: (m: Meta) => void }) {
  const [x, setX] = useState<{ p: PaginaLavoro; visita?: { id: string; bozza?: string | undefined }; n: number }>({ p: "inizio", n: 0 });
  const [fermo, setFermo] = useState(false);
  return (
    <>
      <nav aria-label="Menu di prova">{DA_PROVARE.map((p) => <button key={p} type="button" disabled={fermo} onClick={() => setX({ p, n: x.n + 1 })}>{PAROLE[p]}</button>)}</nav>
      <Suspense><Lavoro key={`${x.p}-${x.n}`} client={client} pagina={x.p} visita={x.visita} suInvio={setFermo} vai={(m) => (m.t === "visita" ? setX({ p: "visite", visita: m, n: x.n + 1 }) : vai(m))} /></Suspense>
    </>
  );
}

function monta(opz: OpzioniHub = {}) {
  const hub = creaHub(opz);
  const vai = vi.fn();
  const scaduta = vi.fn();
  const finto = vi.fn(async (i: RequestInfo | URL, init?: RequestInit) => {
    const r = i instanceof Request ? i : new Request(i, init);
    const h = await hub.risposta(r);
    if (h) return h;
    const p = new URL(r.url).pathname;
    if (p.endsWith("/operators")) return json(200, { items: [{ id: OPA, first_name: "Anna", last_name: "Neri" }, { id: OPB, first_name: "Bruno", last_name: "Gialli" }], next_cursor: null, as_of: "x" });
    if (p.endsWith("/vehicles")) return json(200, { items: [{ id: VEA, code: "MEZZO-1" }, { id: VEB, code: "MEZZO-2" }], next_cursor: null, as_of: "x" });
    return problema(404, "non_trovato");
  });
  const contesto: ContestoSede = { tenantId: TENANT, accountId: IO, sede: sedeA, leggiBozza: () => "", scriviBozza: () => undefined, sessioneScaduta: scaduta, sedeNonValida: vi.fn() };
  render(<ProviderSede value={contesto}><Pagine client={creaClient("http://hub.test", finto)} vai={vai} /></ProviderSede>);
  const pagina = (p: PaginaLavoro) => fireEvent.click(within(screen.getByRole("navigation", { name: "Menu di prova" })).getByRole("button", { name: PAROLE[p] }));
  return { ...hub, vai, scaduta, pagina };
}
const settimana = [visita({ agreed_start: "2026-12-14T08:00:00Z" }), visita({ id: V2, agreed_start: "2026-12-15T10:00:00Z", patient_name: "Ugo Verdi", feasibility_state: "non_fattibile", feasibility_reasons: ["veicolo_indisponibile"], open_conflicts: 1, operators: [{ id: OPB, name: "Bruno Gialli" }], operator_ids: [OPB], vehicle: { id: VEB, code: "MEZZO-2" }, priority: "urgente" })];

test("modello: una vista relativa segue la data di oggi, una fissa no", () => {
  const base = partenza(ADESSO, FUSO);
  expect(base.data).toBe("2026-12-14");
  const prossima = { ...base, data: "2026-12-21" };
  expect(scartoDi(prossima, ADESSO, FUSO)).toBe(1);
  const rel = corpoVista(prossima, "V", false, true, ADESSO, FUSO);
  expect(rel.filters.fixed_date).toBeUndefined();
  const dopo = ADESSO + 14 * 86_400_000;
  expect(daVista(rel as never, dopo, FUSO).data).toBe("2027-01-04");
  expect(daVista(corpoVista(prossima, "V", false, false, ADESSO, FUSO) as never, dopo, FUSO).data).toBe("2026-12-21");
  // la domenica sera appartiene ancora alla settimana del lunedi prima; il testo cercato non si salva
  expect(partenza(Date.parse("2026-12-20T22:30:00Z"), FUSO).data).toBe("2026-12-14");
  expect(partenza(Date.parse("2026-12-20T23:30:00Z"), FUSO).data).toBe("2026-12-21");
  expect(JSON.stringify(corpoVista({ ...base, testo: "Rosa" }, "V", false, true, ADESSO, FUSO))).not.toContain("Rosa");
});

test("modello: filtri e ordine; un'annullata non risponde al filtro di fattibilita", () => {
  const b = { ...partenza(ADESSO, FUSO), stato: "" as const };
  expect(settimana.filter((v) => passa(v, { ...b, operatore: OPB })).map((v) => v.id)).toEqual([V2]);
  expect(settimana.filter((v) => passa(v, { ...b, testo: "verdi MEZZO-2" })).map((v) => v.id)).toEqual([V2]);
  expect(passa(visita({ confirmation_state: "annullata" }), { ...b, fattibilita: "fattibile" })).toBe(false);
  expect(ordina(settimana, { column: "priorita", direction: "asc" })[0]!.id).toBe(V2);
  expect(ordina(settimana, { column: "paziente", direction: "desc" })[0]!.id).toBe(V2);
});

test("modello della bozza: si salvano solo i campi toccati, cosi riprenderla non annulla il lavoro di un collega", () => {
  const prima = { inizio: "2026-12-21T09:00", minuti: "30", veicolo: VEA, operatori: { p: OPA }, conducente: "p", domicilio: false };
  const mia = { ...prima, minuti: "45" };
  const salvata = daSalvare(mia, prima);
  expect(salvata).toEqual({ inizio: "", minuti: "45", veicolo: "", operatori: {}, conducente: "", domicilio: false });
  const adesso = { ...prima, inizio: "2026-12-21T11:00", operatori: { p: OPB } };
  expect(daRiprendere(salvata, adesso)).toEqual({ ...adesso, minuti: "45" });
});

test("testi dello storico: nomi, ore della sede e niente codici sconosciuti", () => {
  expect(testoValore("inizio", "2026-12-21t08:00z", {}, FUSO)).toContain("09:00");
  expect(testoValore("veicolo", VEA, NOMI.veicoli, FUSO)).toBe("MEZZO-1");
  expect(testoValore("veicolo", VEA, {}, FUSO)).toBe("non visibile con il tuo accesso");
  expect(testoValore("durata_s", "2700", {}, FUSO)).toBe("45 min");
  expect(testoEvento({ event_type: "visita.qualcosa_di_nuovo", aggregate_type: "visita" })).toBe("Altro evento su visita");
});

test("pagina iniziale: avvisi in cima, riepilogo coerente, apre la visita e porta fuori", async () => {
  const s = monta({
    visite: settimana,
    quadro: {
      alerts_total: 12, alerts: [{ id: "a1", visit_id: V2, request_id: null, cause_code: "veicolo_indisponibile", detected_at: "2026-12-14T08:00:00Z", agreed_start: "2026-12-15T10:00:00Z" }],
      visits: { total: 5, not_feasible: 1, to_check: 1, completed: 0, in_progress: 0, ready: 3, not_done: [], not_done_total: 0 }, to_schedule: { total: 3, urgent: 1, items: [{ occurrence_id: "o1", request_id: RIC, service_name: "Prelievo", priority: "urgente", intended_date: "2026-12-16", deadline_at: "2026-12-15T09:00:00Z", deadline_state: "a_rischio" }] },
      operators: [{ id: OPA, name: "Anna Neri", shift_start: "2026-12-14T07:00:00Z", shift_end: "2026-12-14T13:00:00Z" }], vehicles: null,
    },
  });
  const avvisi = await screen.findByRole("region", { name: /Da sistemare \(12 conflitti aperti\)/ });
  expect(within(avvisi).getByText("Qui ne vedi 1 su 12.")).toBeTruthy();
  const riepilogo = screen.getByRole("region", { name: "Riepilogo di oggi" });
  expect(riepilogo.textContent).toContain("Da fare, senza problemi noti: 3");
  expect(within(screen.getByRole("region", { name: "Veicoli della sede" })).getByText(/non consente di vedere/)).toBeTruthy();
  expect(screen.getByRole("region", { name: "Operatori in turno oggi" }).textContent).toContain("08:00–14:00");
  fireEvent.click(within(avvisi).getByRole("button", { name: "Vedi tutti i conflitti" }));
  expect(s.vai).toHaveBeenLastCalledWith({ t: "conflitti" });
  fireEvent.click(screen.getByRole("button", { name: "Prelievo del 16/12/2026" }));
  expect(s.vai).toHaveBeenLastCalledWith({ t: "richiesta", id: RIC });
  fireEvent.click(within(avvisi).getByRole("button", { name: /^Apri la visita/ }));
  expect(await screen.findByRole("heading", { name: /Visita del .*Ugo Verdi/ })).toBeTruthy();
});

test("pagina iniziale: un aggiornamento fallito lo dice e tiene l'ora dei dati; 403 toglie i dati", async () => {
  monta({ forza: { "GET /dashboard": [() => json(200, { day: "2026-12-14", as_of: "2026-12-14T09:00:00Z", alerts_total: 0, alerts: [], visits: { total: 7, not_feasible: 0, to_check: 0, completed: 0, in_progress: 0, ready: 7, not_done: [], not_done_total: 0 }, to_schedule: null, operators: null, vehicles: null, phone_records_to_check: 0, to_inform: [] }), () => { throw new TypeError("rete"); }, () => problema(403, "permesso_negato")] } });
  await screen.findByRole("region", { name: "Riepilogo di oggi" });
  const aggiorna = () => screen.getByRole("button", { name: "Aggiorna adesso" });
  await waitFor(() => expect((aggiorna() as HTMLButtonElement).disabled).toBe(false));
  fireEvent.click(aggiorna());
  expect(await screen.findByText(/Dati delle 10:00: l'ultimo aggiornamento non è riuscito/)).toBeTruthy();
  expect(screen.getByRole("region", { name: "Riepilogo di oggi" }).textContent).toContain("7");
  fireEvent.click(aggiorna());
  expect(await screen.findByText(/il tuo accesso non consente/)).toBeTruthy();
  expect(screen.queryByRole("region", { name: "Riepilogo di oggi" })).toBeNull();
});

test("eseguite sul posto: il quadro avvisa di quelle non eseguite, il dettaglio dice chi, quando e perché e ferma le modifiche", async () => {
  const chiusa = visita({ id: V2, execution_state: "non_eseguita", feasibility_state: "non_fattibile", open_conflicts: 1, execution: { arrived_at: "2026-12-21T08:05:00Z", started_at: null, ended_at: null, closed_at: "2026-12-21T08:20:00Z", reason_code: "paziente_assente", revision: 1, corrected: false, reopened_at: null } });
  const passo = (event_type: "arrivo" | "non_eseguita", occurred_at: string) => ({ id: `e-${event_type}`, event_type, occurred_at, received_at: event_type === "arrivo" ? "2026-12-21T09:10:00Z" : occurred_at, operator_id: OPA, operator_name: "Neri Anna", reason_code: event_type === "arrivo" ? null : ("paziente_assente" as const), note: event_type === "arrivo" ? null : "Nessuno risponde", invalidated: false });
  const s = monta({
    visite: [chiusa], esecuzione: [passo("arrivo", "2026-12-21T08:05:00Z"), passo("non_eseguita", "2026-12-21T08:20:00Z")],
    quadro: { day: "2026-12-21", phone_records_to_check: 2, visits: { total: 3, not_feasible: 0, to_check: 0, completed: 1, in_progress: 1, ready: 0, not_done_total: 1, not_done: [{ visit_id: V2, agreed_start: "2026-12-21T08:00:00Z", service_name: "Medicazione", execution_state: "non_eseguita", reason_code: "paziente_assente", closed_at: "2026-12-21T08:20:00Z" }] } },
  });
  const avviso = await screen.findByRole("region", { name: "Visite non eseguite o interrotte oggi (1)" });
  expect(avviso.textContent).toContain("Non eseguita (!) alle 09:20: Medicazione, prevista alle 09:00. Paziente assente.");
  const riepilogo = screen.getByRole("region", { name: "Riepilogo di oggi" }).textContent;
  expect(riepilogo).toContain("Completate: 1");
  expect(riepilogo).toContain("Da fare, senza problemi noti: 0");
  const telefono = screen.getByRole("region", { name: "Registrazioni dal telefono da controllare (2)" });
  fireEvent.click(within(telefono).getByRole("button", { name: "Controlla le registrazioni" }));
  expect(s.vai).toHaveBeenLastCalledWith({ t: "conflitti" });
  s.vai.mockClear();
  fireEvent.click(within(avviso).getByRole("button", { name: /^Apri la visita/ }));
  const fatti = await screen.findByRole("table", { name: /Che cosa è successo sul posto/ });
  expect(within(fatti).getByRole("row", { name: /Arrivo/ }).textContent).toContain("(senza rete, arrivato il 21/12/2026, 10:10)");
  expect(within(fatti).getByRole("row", { name: /Non eseguita/ }).textContent).not.toContain("senza rete");
  expect(within(fatti).getByRole("row", { name: /Non eseguita .*09:20 Neri Anna Paziente assente\. Nessuno risponde/ })).toBeTruthy();
  expect(screen.getByText(/Niente si riprogramma da solo: senti il paziente/)).toBeTruthy();
  for (const nome of ["Modifica la visita", "Annulla la visita", "Segnala un ritardo"]) expect(screen.queryByRole("button", { name: nome })).toBeNull();
  // chiusa sul posto: i problemi di fattibilita di prima non chiedono piu niente
  expect(screen.queryByText(/c'è un problema aperto/)).toBeNull();
  expect(screen.getAllByText("Visita conclusa").length).toBeGreaterThan(0);
  expect(s.vai).not.toHaveBeenCalled();
});

test("quadro: chi va avvisato, con il blocco della squadra nuova; da li si apre la visita", async () => {
  monta({ visite: [visita({ id: V2 })], quadro: { to_inform: [{ notice_id: "h1", visit_id: V2, agreed_start: "2026-12-21T08:00:00Z", operator_name: "Gialli Bruno", cause: "riassegnata", blocking: true }] } });
  const zona = await screen.findByRole("region", { name: "Operatori da avvisare" });
  expect(zona.textContent).toContain("Gialli Bruno: visita del 21/12/2026, 09:00, affidata ad altri. La squadra nuova non può cominciare (!).");
  fireEvent.click(within(zona).getByRole("button", { name: /^Apri la visita/ }));
  expect(await screen.findByRole("heading", { name: /Visita del/ })).toBeTruthy();
});

test("personalizzare: nasconde, sposta e salva; un'altra finestra viene segnalata; si ripristina", async () => {
  const s = monta();
  await screen.findByRole("region", { name: "Veicoli della sede" });
  fireEvent.click(screen.getByRole("button", { name: "Personalizza i riquadri" }));
  fireEvent.click(screen.getByRole("checkbox", { name: "Mostra Veicoli della sede" }));
  fireEvent.click(screen.getByRole("button", { name: "Sposta su Visite di oggi" }));
  fireEvent.click(screen.getByRole("button", { name: "Salva la disposizione" }));
  expect(await screen.findByText(/disposizione salvata/)).toBeTruthy();
  expect(screen.queryByRole("region", { name: "Veicoli della sede" })).toBeNull();
  expect(s.disposizione().panels.map((p) => p.panel).slice(0, 3)).toEqual(["riepilogo", "visite", "da_pianificare"]);
  expect(screen.getByRole("region", { name: "Da sistemare" })).toBeTruthy(); // gli avvisi non si nascondono
  fireEvent.click(screen.getByRole("button", { name: "Personalizza i riquadri" }));
  fireEvent.click(screen.getByRole("button", { name: "Ripristina quella normale" }));
  expect(await screen.findByRole("region", { name: "Veicoli della sede" })).toBeTruthy();
});

test("visita ritardata da un'urgenza: accanto al concordato c'e quando comincia davvero, in calendario, tabella e dettaglio", async () => {
  const s = monta({ visite: [visita({ agreed_start: "2026-12-14T08:00:00Z", expected_start: "2026-12-14T08:08:00Z" }), visita({ id: V2, agreed_start: "2026-12-15T10:00:00Z", patient_name: "Ugo Verdi" })] });
  s.pagina("visite");
  const cal = await screen.findByRole("region", { name: "Calendario" });
  expect(within(cal).getAllByText(/^Prevista alle/).map((x) => x.textContent)).toEqual(["Prevista alle 09:08"]);
  expect(within(screen.getByRole("region", { name: "Tabella" })).getAllByText(/prevista alle 09:08/)).toHaveLength(1);
  fireEvent.click(within(cal).getByRole("button", { name: /Rosa Bianchi/ }));
  await screen.findByRole("heading", { name: /Visita del .*Rosa Bianchi/ });
  expect(screen.getByText("Orario previsto:").parentElement!.textContent).toContain("09:08, 8 minuti dopo il concordato");
});

test("visite: calendario e tabella mostrano le stesse visite, filtri e scelta sono comuni", async () => {
  const s = monta({ visite: settimana });
  s.pagina("visite");
  const cal = await screen.findByRole("region", { name: "Calendario" });
  const tab = screen.getByRole("region", { name: "Tabella" });
  const nomi = (e: HTMLElement) => within(e).getAllByRole("button", { name: /^Apri la visita/ }).map((b) => /, (\w+ \w+)/.exec(b.getAttribute("aria-label")!)![1]);
  expect(nomi(cal)).toEqual(["Rosa Bianchi", "Ugo Verdi"]);
  expect(nomi(tab)).toEqual(nomi(cal));
  expect(within(cal).getAllByRole("heading", { level: 4 })).toHaveLength(7);
  expect(s.chiamate.find((c) => c.coda === "/visits")!.query.get("from")).toBe("2026-12-14");
  fireEvent.change(screen.getByLabelText("Operatore"), { target: { value: OPA } });
  expect(nomi(cal)).toEqual(["Rosa Bianchi"]);
  expect(nomi(tab)).toEqual(["Rosa Bianchi"]);
  expect(screen.getByText(/i filtri nascondono una visita con un problema/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Togli i filtri e mostrale" }));
  expect(nomi(cal)).toHaveLength(2);
  fireEvent.click(within(tab).getByRole("button", { name: /Ugo Verdi/ }));
  expect(within(cal).getByRole("button", { name: /Ugo Verdi/ }).getAttribute("aria-pressed")).toBe("true");
  const titolo = await screen.findByRole("heading", { name: /Visita del .*Ugo Verdi/ });
  await waitFor(() => expect(document.activeElement).toBe(titolo));
  fireEvent.change(screen.getByLabelText("Mostra"), { target: { value: "giorno" } });
  await waitFor(() => expect(s.chiamate.filter((c) => c.coda === "/visits").at(-1)!.query.get("to")).toBe("2026-12-14"));
});

test("visite: la storia mostra prima, dopo, motivo e autore; nessun comando per cambiarla", async () => {
  const s = monta({ visite: settimana, storia: [evento()] });
  s.pagina("visite");
  fireEvent.click(within(await screen.findByRole("region", { name: "Tabella" })).getByRole("button", { name: /Rosa Bianchi/ }));
  const tabella = await screen.findByRole("table", { name: /Che cosa è successo/ });
  expect(tabella.textContent).toContain("Visita modificata");
  expect(tabella.textContent).toContain("Veicolo: prima MEZZO-1, dopo MEZZO-2");
  expect(tabella.textContent).toContain("Utente Prova");
  expect(within(tabella).queryAllByRole("button")).toHaveLength(0);
});

test("visite: un caricamento fallito non lascia sotto le date nuove i dati vecchi", async () => {
  const s = monta({ visite: settimana, forza: { "GET /visits": [() => json(200, { items: settimana, next_cursor: null, as_of: "2026-12-14T09:00:00Z" }), () => { throw new TypeError("rete"); }] } });
  s.pagina("visite");
  await screen.findByRole("region", { name: "Tabella" });
  fireEvent.click(screen.getByRole("button", { name: "Settimana dopo" }));
  await waitFor(() => expect(s.chiamate.filter((c) => c.coda === "/visits")).toHaveLength(2));
  expect(await screen.findByText(/server non raggiungibile/)).toBeTruthy();
  expect(screen.queryByRole("region", { name: "Tabella" })).toBeNull();
});

test("viste: salva, rinomina, nome gia usato, predefinita al ritorno, elimina senza toccare le visite", async () => {
  const s = monta({ visite: settimana });
  s.pagina("visite");
  await screen.findByRole("region", { name: "Tabella" });
  fireEvent.change(screen.getByLabelText("Operatore"), { target: { value: OPB } });
  const salva = (nome: string) => {
    fireEvent.click(screen.getByRole("button", { name: "Salva come nuova vista" }));
    fireEvent.change(screen.getByLabelText("Nome della vista"), { target: { value: nome } });
    fireEvent.click(screen.getByRole("button", { name: "Salva la vista" }));
  };
  salva("Solo Bruno");
  expect(await screen.findByText("Fatto: vista «Solo Bruno» salvata.")).toBeTruthy();
  expect(s.viste[0]).toMatchObject({ filters: { layout: "settimana", offset: 0, operator_id: OPB, confirmation: "confermata" } });
  salva("Solo Bruno");
  expect(await screen.findByText(/Hai già una vista con questo nome/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Annulla" }));
  fireEvent.click(screen.getByRole("button", { name: "Aprila sempre all'inizio" }));
  expect(await screen.findByText(/si aprirà da sola/)).toBeTruthy();
  s.pagina("inizio");
  s.pagina("visite");
  await screen.findByRole("region", { name: "Tabella" });
  expect((screen.getByLabelText("Operatore") as HTMLSelectElement).value).toBe(OPB);
  expect((screen.getByLabelText("Vista") as HTMLSelectElement).value).toBe(s.viste[0]!.id);
  fireEvent.click(screen.getByRole("button", { name: "Elimina" }));
  fireEvent.click(screen.getByRole("button", { name: "Elimina la vista" }));
  expect(await screen.findByText(/Nessuna visita è cambiata/)).toBeTruthy();
  expect(s.viste).toHaveLength(0);
  expect(s.chiamate.some((c) => c.metodo !== "GET" && c.coda.startsWith("/visits"))).toBe(false);
});

test("cerca: solo premendo Cerca, gruppi vietati assenti, risultati apribili, piu risultati", async () => {
  const s = monta({ ricerca: { patients: { items: [{ id: PAZ, first_name: "Rosa", last_name: "Bianchi", phone: "0600000" }], has_more: true }, visits: { items: [], has_more: false }, operators: null, vehicles: null } });
  s.pagina("cerca");
  const campo = await screen.findByLabelText("Che cosa cerchi");
  fireEvent.change(campo, { target: { value: "b" } });
  fireEvent.click(within(screen.getByRole("search")).getByRole("button", { name: "Cerca" }));
  expect(await screen.findByText(/almeno 2 caratteri/)).toBeTruthy();
  fireEvent.change(campo, { target: { value: "  bian  rosa " } });
  expect(s.chiamate.some((c) => c.coda === "/search")).toBe(false);
  fireEvent.submit(campo.closest("form")!);
  fireEvent.click(await screen.findByRole("button", { name: "Bianchi Rosa" }));
  expect(s.vai).toHaveBeenLastCalledWith({ t: "paziente", id: PAZ });
  expect(s.chiamate.find((c) => c.coda === "/search")!.query.get("q")).toBe("bian rosa");
  expect(screen.queryByRole("heading", { name: "Operatori" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Mostra più risultati" }));
  await waitFor(() => expect(s.chiamate.filter((c) => c.coda === "/search").at(-1)!.query.get("limit")).toBe("50"));
  expect(window.location.href).not.toContain("bian");
});

test("storico della sede: periodo nel fuso della sede, limite di 31 giorni, solo lettura", async () => {
  const s = monta({ storia: [evento()] });
  s.pagina("storico");
  const tabella = await screen.findByRole("table", { name: /Eventi della sede/ });
  expect(tabella.textContent).toContain("Rosa Bianchi");
  const c = s.chiamate.find((x) => x.coda === "/operational-history")!;
  expect(c.query.get("from")).toBe("2026-12-07T23:00:00.000Z");
  expect(c.query.get("to")).toBe("2026-12-14T23:00:00.000Z");
  expect(c.query.get("labels")).toBe("true");
  fireEvent.change(screen.getByLabelText("Dal giorno"), { target: { value: "2026-11-01" } });
  fireEvent.click(screen.getByRole("button", { name: "Mostra lo storico" }));
  expect(await screen.findByText(/al massimo 31 giorni/)).toBeTruthy();
  expect(s.chiamate.filter((x) => x.coda === "/operational-history")).toHaveLength(1);
});

test("bozze: elenco, avviso se la visita e cambiata, riprende e scarta solo dopo conferma", async () => {
  const b = { id: "ee100000-0000-4000-8000-000000000001", kind: "modifica_visita" as const, visit_id: VIS, request_id: RIC, base_version: 1, patient_name: "Rosa Bianchi", agreed_start: "2026-12-21T08:00:00Z", stale: true, created_at: "2026-12-14T08:00:00Z", updated_at: "2026-12-14T08:30:00Z", version: 2, new_request: null, visit_change: { inizio: "", minuti: "45", veicolo: "", operatori: {}, conducente: "", domicilio: false } };
  const s = monta({ bozze: [b], visite: settimana });
  s.pagina("bozze");
  expect(await screen.findByText(/la visita è cambiata dopo la bozza/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: /^Scarta: Modifica/ }));
  expect(s.bozze).toHaveLength(1);
  fireEvent.click(screen.getByRole("button", { name: "Tienila" }));
  fireEvent.click(screen.getByRole("button", { name: /^Scarta: Modifica/ }));
  fireEvent.click(screen.getByRole("button", { name: "Scarta la bozza" }));
  expect(await screen.findByText(/bozza scartata/)).toBeTruthy();
  expect(s.bozze).toHaveLength(0);
});

test("sessione scaduta su una pagina dell'hub: si esce", async () => {
  const s = monta({ forza: { "GET /dashboard": [() => problema(401, "non_autenticato")] } });
  await waitFor(() => expect(s.scaduta).toHaveBeenCalled());
  await act(async () => undefined);
});

test("viste: «Aggiorna questa vista» salva e lascia a video quello che si vede", async () => {
  const s = monta({ visite: settimana });
  fireEvent.click(await screen.findByRole("button", { name: "Visite" }));
  fireEvent.click(await screen.findByRole("button", { name: "Salva come nuova vista" }));
  fireEvent.change(screen.getByLabelText("Nome della vista"), { target: { value: "Mia" } });
  fireEvent.click(screen.getByRole("button", { name: "Salva la vista" }));
  await screen.findByText("Fatto: vista «Mia» salvata.");
  fireEvent.change(screen.getByLabelText("Operatore"), { target: { value: OPB } });
  fireEvent.click(screen.getByRole("button", { name: "Aggiorna questa vista" }));
  await screen.findByText(/aggiornata con quello che vedi/);
  expect(s.viste[0]).toMatchObject({ filters: { operator_id: OPB } });
  expect((screen.getByLabelText("Operatore") as HTMLSelectElement).value).toBe(OPB);
});
