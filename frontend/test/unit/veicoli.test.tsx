// Pagina «Veicoli» (W-VEH-002, HCM-09 UI-RES-06/07): elenco con calendario settimanale dei fermi nel fuso della sede,
// targa facoltativa (DEC-74), dettaglio con fermi, registrazione, chiusura e annullamento, 403/409/412; rientro in sede
// con preparazione (W-VEH-007, DEC-75).
// Fetch finto, orologio fisso (solo Date), nessuna rete, dati sintetici.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { creaClient } from "../../src/api/client";
import { ProviderSede, type ContestoSede } from "../../src/contesto/sede";
import Veicoli from "../../src/pagine/Veicoli";
import { problema, sedeA, TENANT } from "./servitore";
import { conflitto } from "./servitoreConflitti";
import { ADESSO, creaServitoreVeicoli, F1, V1, type OpzioniVeicoli } from "./servitoreVeicoli";

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date(ADESSO));
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
});

const base = `/api/v1/tenants/${TENANT}/sites/${sedeA.id}/vehicles`;

function monta(opz: OpzioniVeicoli = {}) {
  const s = creaServitoreVeicoli(opz);
  const sessioneScaduta = vi.fn();
  const sedeNonValida = vi.fn();
  const suNegato = vi.fn();
  const contesto: ContestoSede = { tenantId: TENANT, accountId: "22222222-2222-4222-8222-222222222222", sede: sedeA, leggiBozza: () => "", scriviBozza: () => undefined, sessioneScaduta, sedeNonValida };
  render(<ProviderSede value={contesto}><Veicoli client={creaClient("http://api.prova", s.fetchFinto)} suNegato={suNegato} /></ProviderSede>);
  return { ...s, suNegato, sessioneScaduta };
}
const clic = (n: string | RegExp) => fireEvent.click(screen.getByRole("button", { name: n }));
const scrivi = (etichetta: string | RegExp, valore: string) => fireEvent.change(screen.getByLabelText(etichetta), { target: { value: valore } });
const fermo = (motivo: string) => within(screen.getAllByRole("rowheader", { name: motivo })[0]!.closest("tr") as HTMLElement);
const riga = async (testo: string) => within((await screen.findByText(testo)).closest("tr") as HTMLElement);
const ultima = (s: ReturnType<typeof monta>, metodo: string) => s.chiamate.filter((c) => c.metodo === metodo).at(-1)!;

test("elenco: settimana da lunedi nel fuso della sede, fermo con motivo e orari, giorni liberi, veicolo non attivo", async () => {
  const s = monta();
  const r1 = await riga("MEZZO-1");
  expect(r1.getByText("AB123CD")).toBeTruthy();
  expect(r1.getByText("Disponibile")).toBeTruthy();
  expect(r1.getByText("Fermo: Manutenzione, 08:00–12:00")).toBeTruthy(); // martedi, ora di Roma
  expect(r1.getAllByText("Libero")).toHaveLength(6);
  const r2 = await riga("MEZZO-2");
  expect(r2.getByText("Nessuna")).toBeTruthy();
  expect(r2.getByText("Non utilizzabile")).toBeTruthy();
  const q = new URLSearchParams(s.chiamate.find((c) => c.percorso === base)!.query);
  expect(q.get("from")).toBe("2026-12-13T23:00:00.000Z"); // lunedi 14/12 00:00 a Roma
  expect(q.get("to")).toBe("2026-12-20T23:00:00.000Z");
  expect(screen.getByText(/aggiornato alle 10:00/)).toBeTruthy();
});

test("settimana successiva: nuova finestra al server e nessun dato vecchio durante il caricamento", async () => {
  const s = monta();
  await screen.findByText("MEZZO-1");
  clic("Settimana successiva");
  expect(screen.queryByText("MEZZO-1")).toBeNull();
  await screen.findByText("MEZZO-1");
  expect(new URLSearchParams(ultima(s, "GET").query).get("from")).toBe("2026-12-20T23:00:00.000Z");
  expect((await riga("MEZZO-1")).getAllByText("Libero")).toHaveLength(7);
});

test("filtro di stato e stato vuoto", async () => {
  const s = monta();
  await screen.findByText("MEZZO-1");
  scrivi("Stato", "non_attivo");
  await waitFor(() => expect(screen.queryByText("MEZZO-1")).toBeNull());
  expect(screen.getByText("MEZZO-2")).toBeTruthy();
  expect(new URLSearchParams(ultima(s, "GET").query).get("status")).toBe("non_attivo");
  cleanup();
  monta({ vuoto: true });
  expect(await screen.findByText(/Non c'è ancora nessun veicolo/)).toBeTruthy();
});

test("403 sull'elenco: la pagina si chiude e l'hub nasconde la voce", async () => {
  const s = monta({ senzaPermesso: true });
  expect(await screen.findByText(/non consente di gestire i veicoli/)).toBeTruthy();
  expect(s.suNegato).toHaveBeenCalled();
  expect(screen.queryByRole("button", { name: "Nuovo veicolo" })).toBeNull();
});

test("nuovo veicolo senza targa e con targa duplicata (409 senza il valore)", async () => {
  const s = monta();
  await screen.findByText("MEZZO-1");
  clic("Nuovo veicolo");
  scrivi("Codice veicolo", "MEZZO-3");
  scrivi(/Targa \(facoltativa\)/, "ab 123-cd");
  clic("Crea veicolo");
  expect(await screen.findByText(/targa è già registrata/)).toBeTruthy();
  expect(screen.queryByText(/AB123CD/)).toBeNull();
  scrivi(/Targa \(facoltativa\)/, "");
  clic("Crea veicolo");
  expect(await screen.findByRole("heading", { name: "Veicolo MEZZO-3" })).toBeTruthy();
  expect(ultima(s, "POST").corpo).toEqual({ code: "MEZZO-3" });
});

test("dettaglio: registra un fermo senza fine (guasto da adesso), poi lo chiude adesso", async () => {
  const s = monta();
  fireEvent.click(await screen.findByRole("button", { name: "Apri MEZZO-1" }));
  await screen.findByRole("heading", { name: "Veicolo MEZZO-1" });
  scrivi("Motivo", "guasto");
  clic("Registra fermo");
  expect(await screen.findByText("Fatto: fermo registrato.")).toBeTruthy();
  expect(ultima(s, "POST").corpo).toEqual({ reason_code: "guasto", immobilized: false });
  const r = await waitFor(() => fermo("Guasto"));
  expect(r.getByText("Non nota")).toBeTruthy();
  expect(r.getByText("In corso")).toBeTruthy();
  fireEvent.click(r.getByRole("button", { name: "Chiudi adesso" }));
  expect(await screen.findByText("Fatto: fermo chiuso adesso.")).toBeTruthy();
  expect(ultima(s, "POST").corpo).toEqual({});
});

test("guasto sul posto: serve il rientro della squadra; poi dice le visite da riorganizzare (W-VEH-005)", async () => {
  const s = monta({ conflitti: [conflitto(1, { vehicle_id: null, last_seen_at: "2099-01-01T00:00:00Z" })] });
  fireEvent.click(await screen.findByRole("button", { name: "Apri MEZZO-1" }));
  await screen.findByRole("heading", { name: "Veicolo MEZZO-1" });
  expect(screen.queryByLabelText(/fermo sul posto/)).toBeNull();
  scrivi("Motivo", "guasto");
  fireEvent.click(screen.getByLabelText(/fermo sul posto/));
  expect(screen.queryByLabelText("Inizio (facoltativo)")).toBeNull();
  clic("Registra fermo");
  await screen.findByText(/Se la squadra è fuori con questo veicolo, scrivi quando sarà di nuovo in sede/);
  scrivi("Quando la squadra torna in sede", "2026-12-14T12:30");
  clic("Registra fermo");
  await screen.findByText(/una visita confermata non si può più fare com'è senza questo veicolo/);
  expect(ultima(s, "POST").corpo).toEqual({ reason_code: "guasto", immobilized: true, crew_return_at: "2026-12-14T12:30:00+01:00" });
  expect(screen.getByRole("rowheader", { name: "Guasto (fermo sul posto)" })).toBeTruthy();
  expect(screen.getByRole("button", { name: "Cerca come riorganizzarle" })).toBeTruthy();
});

test("dettaglio: fermo programmato con orari locali, annullamento e fine anticipata", async () => {
  const s = monta();
  fireEvent.click(await screen.findByRole("button", { name: "Apri MEZZO-1" }));
  await screen.findByRole("heading", { name: "Veicolo MEZZO-1" });
  scrivi(/Inizio \(facoltativo\)/, "2026-12-16T08:00");
  scrivi(/Fine \(facoltativa\)/, "2026-12-16T07:00");
  clic("Registra fermo");
  expect(await screen.findByText("Errore: la fine deve essere dopo l'inizio.")).toBeTruthy();
  scrivi(/Fine \(facoltativa\)/, "2026-12-16T18:00");
  clic("Registra fermo");
  await screen.findByText("Fatto: fermo registrato.");
  expect(ultima(s, "POST").corpo).toEqual({ reason_code: "manutenzione", immobilized: false, starts_at: "2026-12-16T08:00:00+01:00", ends_at: "2026-12-16T18:00:00+01:00" });
  // il fermo di martedi: fine anticipata alle 10:00, poi annullato
  const r = fermo("Manutenzione");
  fireEvent.change(r.getByLabelText("Nuova fine"), { target: { value: "2026-12-15T10:00" } });
  fireEvent.click(r.getByRole("button", { name: "Anticipa la fine" }));
  await screen.findByText("Fatto: fine del fermo anticipata.");
  expect(ultima(s, "POST").percorso).toBe(`${base}/${V1}/unavailability/${F1}/end`);
  expect(ultima(s, "POST").corpo).toEqual({ ends_at: "2026-12-15T10:00:00+01:00" });
  fireEvent.click(fermo("Manutenzione").getByRole("button", { name: "Annulla fermo" }));
  await screen.findByText("Fatto: fermo annullato.");
});

test("dettaglio: targa con If-Match, 412 ricarica i dati, togli targa, stato", async () => {
  const s = monta({ forza: {} });
  fireEvent.click(await screen.findByRole("button", { name: "Apri MEZZO-1" }));
  await screen.findByRole("heading", { name: "Veicolo MEZZO-1" });
  s.veicoli[0]!.version = 7; // modificato da un'altra persona
  scrivi(/^Targa$/, "ef 456 gh");
  clic("Salva targa");
  expect(await screen.findByText(/modificato da un'altra persona/)).toBeTruthy();
  expect(ultima(s, "PATCH").ifMatch).toBe('"2"');
  scrivi(/^Targa$/, "ef 456 gh");
  clic("Salva targa");
  expect(await screen.findByText("Fatto: targa salvata.")).toBeTruthy();
  expect(ultima(s, "PATCH")).toMatchObject({ ifMatch: '"7"', corpo: { plate: "ef 456 gh" } });
  clic("Togli targa");
  expect(await screen.findByText("Fatto: targa tolta.")).toBeTruthy();
  expect(ultima(s, "PATCH").corpo).toEqual({ plate: null });
  clic("Segna come non attivo");
  expect(await screen.findByText("Fatto: veicolo segnato come non attivo.")).toBeTruthy();
  expect(screen.getByText("Non utilizzabile: il veicolo non è attivo")).toBeTruthy();
});

test("rete assente e fermo gia concluso (409): messaggi chiari, nessun «fatto»", async () => {
  const s = monta({ forza: { [`POST ${base}/${V1}/unavailability/${F1}/end`]: () => problema(409, "transizione_non_valida") } });
  fireEvent.click(await screen.findByRole("button", { name: "Apri MEZZO-1" }));
  await screen.findByRole("heading", { name: "Veicolo MEZZO-1" });
  clic("Annulla fermo");
  expect(await screen.findByText(/già concluso o annullato/)).toBeTruthy();
  expect(screen.queryByText(/^Fatto:/)).toBeNull();
  s.fetchFinto.mockRejectedValueOnce(new TypeError("rete"));
  clic("Registra fermo");
  expect(await screen.findByText(/server non raggiungibile/)).toBeTruthy();
});

test("rientro in sede: preparazione dal parametro della sede, poi senza preparazione, ora non valida", async () => {
  const s = monta();
  fireEvent.click(await screen.findByRole("button", { name: "Apri MEZZO-1" }));
  await screen.findByRole("heading", { name: "Veicolo MEZZO-1" });
  expect(screen.getByText("Nessun rientro registrato.")).toBeTruthy();
  clic("Registra rientro");
  // preparazione vuota = parametro della sede (15 nel server finto): fermo «Preparazione» fino alle 10:15 di Roma
  expect(await screen.findByText(/Fatto: rientro registrato; il veicolo è in preparazione fino a .*10:15/)).toBeTruthy();
  expect(ultima(s, "POST").corpo).toEqual({});
  await waitFor(() => fermo("Preparazione (dopo il rientro)"));
  expect(screen.getByText("15 minuti")).toBeTruthy();
  // preparazione 0 indicata: subito utilizzabile
  scrivi("Preparazione in minuti (facoltativa)", "0");
  clic("Registra rientro");
  expect(await screen.findByText("Fatto: rientro registrato; il veicolo è subito utilizzabile.")).toBeTruthy();
  expect(ultima(s, "POST").corpo).toEqual({ preparation_minutes: 0 });
  // minuti fuori intervallo: nessuna chiamata
  const prima = s.chiamate.length;
  scrivi("Preparazione in minuti (facoltativa)", "75");
  clic("Registra rientro");
  expect(await screen.findByText("Errore: la preparazione va da 0 a 60 minuti.")).toBeTruthy();
  expect(s.chiamate.length).toBe(prima);
  // ora nel futuro: il server rifiuta, messaggio chiaro, nessun «fatto»
  scrivi("Preparazione in minuti (facoltativa)", "");
  scrivi("Ora del rientro (facoltativa)", "2026-12-14T12:00");
  clic("Registra rientro");
  expect(await screen.findByText("Errore: L'ora del rientro non è valida: non può essere nel futuro né più di 24 ore fa.")).toBeTruthy();
  expect(Date.parse(String(ultima(s, "POST").corpo?.["returned_at"]))).toBe(Date.parse("2026-12-14T11:00:00Z")); // 12:00 a Roma
});

test("lettura dei rientri non riuscita: avviso, mai «Nessun rientro registrato»", async () => {
  monta({ forza: { [`GET ${base}/${V1}/returns`]: () => problema(503, "servizio_non_disponibile") } });
  fireEvent.click(await screen.findByRole("button", { name: "Apri MEZZO-1" }));
  await screen.findByRole("heading", { name: "Veicolo MEZZO-1" });
  expect(await screen.findByText(/La lettura dei rientri/)).toBeTruthy();
  expect(screen.queryByText("Nessun rientro registrato.")).toBeNull();
});
