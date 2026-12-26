// Mappa dei mezzi e indirizzi da controllare (W-VEH-009, W-OPS-009, W-OPS-010, W-OPS-012): posizione sempre detta simulata, segnale
// vecchio mai «è qui», tabella uguale al disegno, rientro in ritardo, correzione decisa dall'ufficio con la versione del paziente.
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import App from "../../src/App";
import { creaClient } from "../../src/api/client";
import { RILETTURA_MAPPA_MS } from "../../src/mappa/api";
import { ALTEZZA, disegna, LARGHEZZA } from "../../src/mappa/schema";
import { dettaglio } from "../../src/avvisi/testi";
import { testoRientro } from "../../src/mappa/testi";
import { creaServitore, problema, sedeA, sedeB, type Opzioni } from "./servitore";
import { avviso, mappa, proposta, visita } from "./servitoreHub";

afterEach(() => { cleanup(); vi.useRealTimers(); });

function avvia(hub: NonNullable<Opzioni["hub"]>, opz: Partial<Opzioni> = {}) {
  const s = creaServitore({ sedi: [sedeA, sedeB], autenticato: true, contesto: sedeA.id, hub, ...opz });
  render(<App client={creaClient("http://api.prova", s.fetchFinto)} />);
  return s;
}
const clic = (nome: RegExp | string) => fireEvent.click(screen.getByRole("button", { name: nome }));
const apri = async (nome: RegExp | string) => fireEvent.click(await screen.findByRole("button", { name: nome }));
const chiamate = (s: ReturnType<typeof avvia>, metodo: string, coda: string) => s.hub.chiamate.filter((c) => c.metodo === metodo && c.coda.includes(coda));

test("schema: stessa scala nelle due direzioni, nord in alto, tutto dentro il foglio", () => {
  expect(disegna([])).toBeNull();
  const punti = [{ x: 9, y: 45 }, { x: 9.1, y: 45.1 }, { x: 9.05, y: 45.02 }];
  const d = disegna(punti)!;
  for (const p of punti.map(d.dove)) { expect(p.x).toBeGreaterThanOrEqual(40); expect(p.x).toBeLessThanOrEqual(LARGHEZZA - 40); expect(p.y).toBeGreaterThanOrEqual(40); expect(p.y).toBeLessThanOrEqual(ALTEZZA - 40); }
  const [o, nord, est] = [d.dove({ x: 9, y: 45 }), d.dove({ x: 9, y: 45.05 }), d.dove({ x: 9 + 0.05 / Math.cos((45.05 * Math.PI) / 180), y: 45 })];
  expect(nord.y).toBeLessThan(o.y);
  expect(est.x).toBeGreaterThan(o.x);
  expect(o.y - nord.y).toBeCloseTo(est.x - o.x, 3);
  // la barra vale davvero quello che c'è scritto: 5 centesimi di grado sono 5,566 km
  const km = Number.parseFloat(d.scala.testo);
  expect(d.scala.testo).toMatch(/^\d+ km$/);
  expect(d.scala.lunga / km).toBeCloseTo((o.y - nord.y) / 5.566, 1);
  // un punto solo non divide per zero
  expect(disegna([{ x: 9, y: 45 }])!.dove({ x: 9, y: 45 })).toEqual({ x: LARGHEZZA / 2, y: ALTEZZA / 2 });
});

test("la mappa dice che è una simulazione, chi è in ritardo e quale segnale non vale più; la tabella basta da sola", async () => {
  avvia({ mappa: mappa(), visite: [visita()] });
  await apri("Mappa dei mezzi");
  const elenco = within(await screen.findByRole("region", { name: "Elenco dei mezzi" }));
  expect(screen.getByText("Posizione simulata (prova).")).toBeTruthy();
  expect(screen.getByText(/Mezzi in elenco:/).textContent).toBe("Mezzi in elenco: 3. In ritardo: 1. Aggiornato alle 10:05.");
  const uno = elenco.getByRole("row", { name: /MEZZO-1/ }).textContent!;
  expect(uno).toContain("Neri Anna");
  expect(uno).toContain("Ricevuto alle 10:04");
  expect(uno).toContain("Attenzione: previsto alle 10:00, atteso alle 10:40. Il mezzo deve ripartire alle 10:30: quell'uscita è a rischio");
  expect(elenco.getByRole("row", { name: /MEZZO-2/ }).textContent).toContain("ultimo segnale alle 09:30, più vecchio di 10 minuti. Il mezzo può essere altrove");
  expect(elenco.getByRole("row", { name: /MEZZO-3/ }).textContent).toContain("Nessun segnale ricevuto: posizione sconosciuta");
  const disegno = screen.getByRole("img", { name: /Schema con la sede Sede Alfa e 3 mezzi/ });
  expect(disegno.querySelectorAll(".mappa-mezzo")).toHaveLength(2); // chi non ha segnale non si disegna
  expect(disegno.querySelectorAll(".mappa-vecchio")).toHaveLength(1);
  expect(disegno.textContent).not.toMatch(/Paziente|Neri/);
  const giro2 = screen.getByRole("region", { name: "Giro del mezzo MEZZO-2" }).textContent;
  expect(giro2).toContain("Senza coordinate: non è sulla mappa.");
  expect(giro2).toContain("Nome non visibile");
});

test("si sceglie un mezzo e si apre la visita", async () => {
  const s = avvia({ mappa: mappa(), visite: [visita()] });
  await apri("Mappa dei mezzi");
  fireEvent.change(await screen.findByLabelText("Mezzo da mostrare"), { target: { value: mappa().vehicles[0]!.vehicle_id } });
  expect(screen.getByRole("img", { name: /il mezzo MEZZO-1/ }).textContent).toContain("12"); // le tappe hanno il numero
  expect(screen.queryByRole("region", { name: "Giro del mezzo MEZZO-2" })).toBeNull();
  clic("Apri la visita 2 del mezzo MEZZO-1");
  await waitFor(() => expect(chiamate(s, "GET", "/visits/c6000000-0000-4000-8000-000000000002").length).toBeGreaterThan(0));
});

test("si rilegge da sola; se la rete manca restano i dati di prima, e lo si dice; senza mezzi lo si spiega", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const hub: NonNullable<Opzioni["hub"]> = { mappa: mappa({ vehicles: [] }) };
  avvia(hub);
  await apri("Mappa dei mezzi");
  await screen.findByText(/Nessun mezzo fuori in questo momento/);
  hub.mappa = mappa();
  await act(() => vi.advanceTimersByTimeAsync(RILETTURA_MAPPA_MS));
  await screen.findByRole("region", { name: "Elenco dei mezzi" });
  hub.forza = { "GET /fleet-map": [() => Promise.reject(new TypeError("rete"))] };
  await act(() => vi.advanceTimersByTimeAsync(RILETTURA_MAPPA_MS));
  expect((await screen.findByRole("alert")).textContent).toContain("Qui sotto vedi i dati di prima.");
  expect(screen.getByRole("region", { name: "Elenco dei mezzi" })).toBeTruthy();
});

test("senza permesso le due pagine lo dicono e le voci spariscono dal menu", async () => {
  avvia({ forza: { "GET /fleet-map": [() => problema(403, "permesso_negato")], "GET /address-proposals": [() => problema(403, "permesso_negato")] } });
  await apri("Mappa dei mezzi");
  expect((await screen.findByRole("alert")).textContent).toContain("non consente di vedere la mappa");
  clic("Indirizzi da controllare");
  expect((await screen.findByText(/non consente di controllare gli indirizzi/))).toBeTruthy();
  clic("Torna al lavoro");
  expect(screen.queryByRole("button", { name: "Mappa dei mezzi" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Indirizzi da controllare" })).toBeNull();
});

test("correggere: si vede prima e dopo, si conferma con la versione del paziente, e si dicono le visite da ricontrollare", async () => {
  const p = proposta();
  const s = avvia({ proposte: [p] });
  await apri("Indirizzi da controllare");
  const voce = within(await screen.findByRole("article", { name: "Rosa Bianchi" }));
  expect(voce.getByRole("row", { name: /^Indirizzo/ }).textContent).toBe("IndirizzoVia Prova 1, 20100 MilanoVia Prova 10, 20100 Milano");
  expect(voce.getByText(/a 1,4 km da quello di adesso/)).toBeTruthy();
  expect(voce.getByText("Nota: Il cancello è dietro")).toBeTruthy();
  clic("Controlla e correggi l'indirizzo");
  expect(chiamate(s, "POST", "/address-proposals")).toHaveLength(0);
  clic("Conferma la correzione");
  await screen.findByText("Fatto: l'indirizzo di Rosa Bianchi è corretto.");
  const c = chiamate(s, "POST", "/approve")[0]!;
  expect(c.ifMatch).toBe('"3"');
  expect(c.corpo).toEqual({}); // il punto è quello proposto: lo sa il server
  expect(screen.getByRole("button", { name: "Apri la visita del 21/12/2026, 09:00" })).toBeTruthy();
  await screen.findByText(/Nessun indirizzo da controllare/);
});

test("senza punto non si corregge: lo si scrive a mano, con la virgola va bene", async () => {
  const s = avvia({ proposte: [proposta({ proposed: { ...proposta().proposed, coordinates: null }, coordinates_origin: null, distance_m: null, future_visits: [] })] });
  await apri("Indirizzi da controllare");
  await screen.findByText("Non indicato: va aggiunto prima di correggere");
  clic("Controlla e correggi l'indirizzo");
  clic("Conferma la correzione");
  expect(screen.getByText("Errore: Scrivi un numero da -180 a 180.")).toBeTruthy();
  expect(chiamate(s, "POST", "/approve")).toHaveLength(0);
  fireEvent.change(screen.getByLabelText("Coordinata est"), { target: { value: "9,21" } });
  fireEvent.change(screen.getByLabelText("Coordinata nord"), { target: { value: "45.48" } });
  clic("Conferma la correzione");
  await screen.findByText(/Fatto: l'indirizzo/);
  expect(chiamate(s, "POST", "/approve")[0]!.corpo).toEqual({ coordinates: { east: 9.21, north: 45.48 }, geocode_quality: "manuale" });
});

test("il paziente è cambiato mentre si guardava: si rilegge e il motivo resta scritto; poi si riesce", async () => {
  const p = proposta();
  avvia({ proposte: [p] });
  await apri("Indirizzi da controllare");
  await screen.findByRole("article", { name: "Rosa Bianchi" });
  clic("Controlla e correggi l'indirizzo");
  p.patient_version = 4;
  clic("Conferma la correzione");
  await screen.findByText(/la scheda del paziente è cambiata/);
  await screen.findByRole("button", { name: "Controlla e correggi l'indirizzo" }); // si ricomincia dai dati nuovi
  expect(screen.getByText(/la scheda del paziente è cambiata/)).toBeTruthy();
  clic("Controlla e correggi l'indirizzo");
  clic("Conferma la correzione");
  await screen.findByText(/Fatto: l'indirizzo/);
});

test("non accettare chiede conferma e la proposta passa nell'altro elenco; già decisa da altri lo si dice", async () => {
  const [a, b] = [proposta(), proposta({ id: "c8000000-0000-4000-8000-000000000002", patient_name: "Ugo Verdi" })];
  avvia({ proposte: [a, b] });
  await apri("Indirizzi da controllare");
  const ugo = within(await screen.findByRole("article", { name: "Ugo Verdi" }));
  fireEvent.click(ugo.getByRole("button", { name: "Non accettare" }));
  b.state = "approvata";
  clic("Conferma: non accettare");
  await screen.findByText(/se n'è già occupata un'altra persona/);
  await waitFor(() => expect(screen.queryByRole("article", { name: "Ugo Verdi" })).toBeNull());
  clic("Non accettare");
  clic("Conferma: non accettare");
  await screen.findByText(/Fatto: correzione non accettata/);
  fireEvent.change(screen.getByLabelText("Mostra"), { target: { value: "rifiutata" } });
  expect(within(await screen.findByRole("article", { name: "Rosa Bianchi" })).queryByRole("button")).toBeNull();
});

test("dagli avvisi si arriva alla mappa e agli indirizzi, con gli orari del rientro", async () => {
  const mezzo = avviso(1, { category: "mezzo", code: "rientro_in_ritardo", severity: "urgente", can_resolve: false, report: null, operator_id: null, operator_name: null, vehicle_code: "MEZZO-1", visits: [], count: 1, vehicle_return: { planned_return: "2026-12-14T09:00:00Z", expected_return: "2026-12-14T09:40:00Z", next_departure: "2026-12-14T09:30:00Z", overdue: false } });
  const casa = avviso(2, { category: "domicilio", code: "domicilio_da_controllare", can_resolve: false, report: null });
  avvia({ avvisi: [mezzo, casa], mappa: mappa(), proposte: [proposta()] });
  await apri(/^Avvisi/);
  const r = await screen.findByRole("row", { name: /Rientro in ritardo/ });
  expect(r.textContent).toContain("Veicolo MEZZO-1 · Rientro previsto il 14/12/2026, 10:00, atteso il 14/12/2026, 10:40 · Deve ripartire il 14/12/2026, 10:30");
  fireEvent.click(within(r).getByRole("button", { name: "Vedi la mappa dei mezzi" }));
  await screen.findByRole("region", { name: "Elenco dei mezzi" });
  clic(/^Avvisi/);
  await apri("Controlla l'indirizzo");
  await screen.findByRole("article", { name: "Rosa Bianchi" });
});

test("un rientro mai registrato non ha un'ora attesa negli avvisi", () => {
  const a = avviso(1, { category: "mezzo", code: "rientro_in_ritardo", report: null, vehicle_code: "MEZZO-1", visits: [], count: 1, vehicle_return: { planned_return: "2026-12-14T09:00:00Z", expected_return: "2026-12-14T09:40:00Z", next_departure: null, overdue: true } });
  expect(dettaglio(a)).toContain("Rientro previsto il 14/12/2026, 10:00, non risulta rientrato");
  expect(dettaglio(a)).not.toContain("10:40");
});

test("il punto trovato con la ricerca di prova tiene la sua qualità; ritoccato a mano diventa manuale", async () => {
  const candidati = () => Response.json({ candidates: [{ street: "Via Prova", civic: "10", city: "Milano", postal_code: null, coordinates: { east: 9.3, north: 45.5 }, geocode_quality: "alta" }], source: "finta" });
  for (const ritocca of [false, true]) {
    const s = avvia({ proposte: [proposta()], forza: { "POST /addresses/geocode": [candidati] } });
    await apri("Indirizzi da controllare");
    await screen.findByRole("article", { name: "Rosa Bianchi" });
    clic("Controlla e correggi l'indirizzo");
    clic("Cerca le coordinate (prova)");
    fireEvent.click(await screen.findByRole("button", { name: "Usa il punto 1" }));
    if (ritocca) fireEvent.change(screen.getByLabelText("Coordinata est"), { target: { value: "9.31" } });
    clic("Conferma la correzione");
    await screen.findByText(/Fatto: l'indirizzo/);
    expect(chiamate(s, "POST", "/approve")[0]!.corpo).toEqual({ coordinates: { east: ritocca ? 9.31 : 9.3, north: 45.5 }, geocode_quality: ritocca ? "manuale" : "alta" });
    cleanup();
  }
});

test("un punto segnalato per l'indirizzo di prima avvisa chi decide", async () => {
  avvia({ proposte: [proposta({ address_changed: false, visit_address: "Via Vecchia 3, Milano" })] });
  await apri("Indirizzi da controllare");
  expect((await screen.findByRole("article", { name: "Rosa Bianchi" })).textContent).toContain("la visita era in Via Vecchia 3, Milano");
});

test("il server che non risponde si dice: i punti non sembrano di adesso", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const hub: NonNullable<Opzioni["hub"]> = { mappa: mappa() };
  avvia(hub);
  await apri("Mappa dei mezzi");
  await screen.findByRole("region", { name: "Elenco dei mezzi" });
  hub.forza = { "GET /fleet-map": [1, 2].map(() => () => new Promise<Response>(() => undefined)) };
  await act(() => vi.advanceTimersByTimeAsync(2 * RILETTURA_MAPPA_MS));
  expect((await screen.findByRole("alert")).textContent).toContain("il server non risponde");
});

test("fra i corretti restano da controllare le visite con l'indirizzo di prima", async () => {
  avvia({ proposte: [proposta({ state: "approvata" })] });
  await apri("Indirizzi da controllare");
  fireEvent.change(await screen.findByLabelText("Mostra"), { target: { value: "approvata" } });
  const voce = within(await screen.findByRole("article", { name: "Rosa Bianchi" }));
  expect(voce.getByRole("button", { name: "Apri la visita del 21/12/2026, 09:00" })).toBeTruthy();
});

test("un mezzo che doveva essere tornato non ha un'ora attesa inventata", () => {
  const g = { planned_return: "2026-12-14T09:00:00Z", expected_return: "2026-12-14T09:40:00Z", next_departure: null, late: true, conflict: false } as Parameters<typeof testoRientro>[0];
  const m = { as_of: "2026-12-14T09:40:00Z", timezone: "Europe/Rome" } as Parameters<typeof testoRientro>[1];
  expect(testoRientro(g, m)).toBe("Attenzione, in ritardo: era previsto alle 10:00, non risulta rientrato");
});
