// Centro avvisi dell'hub (W-LIF-006, W-HUB-004, W-HUB-017): numero nel menu, tutte le sedi, letto diverso da risolto, chiusura a
// mano, passaggio di sede confermato dal server, cambi arrivati nel frattempo e permessi. Server finto, dati sintetici.
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import App from "../../src/App";
import { creaClient } from "../../src/api/client";
import { creaServitore, problema, sedeA, sedeB, TENANT, type Opzioni } from "./servitore";
import { avviso, RIC, visita } from "./servitoreHub";

afterEach(() => { cleanup(); vi.useRealTimers(); });

const CONFLITTO = { category: "conflitto", code: "conflitto_aperto", cause_code: "fermo_dopo_conferma", severity: "urgente", can_resolve: false, report: null, operator_id: null, operator_name: null, vehicle_code: "MEZZO-1" } as const;
const altrove = { site_id: sedeB.id, site_name: sedeB.name };

const CHIUDI = `POST /notifications/${avviso(1).id}/resolve`;

function avvia(hub: Opzioni["hub"], opz: Partial<Opzioni> = {}) {
  const s = creaServitore({ sedi: [sedeA, sedeB], autenticato: true, contesto: sedeA.id, hub: hub!, ...opz });
  render(<App client={creaClient("http://api.prova", s.fetchFinto)} />);
  return s;
}
const clic = (nome: RegExp | string) => fireEvent.click(screen.getByRole("button", { name: nome }));
const letture = (s: ReturnType<typeof avvia>) => s.hub.chiamate.filter((c) => c.coda.endsWith("/read"));
const riga = (nome: RegExp) => screen.findByRole("row", { name: nome });

test("il menu dice quanti avvisi sono da leggere in tutte le sedi; l'elenco li mostra con sede, gravità e argomento", async () => {
  avvia({ avvisi: [avviso(1, { ...CONFLITTO, count: 3, visits: [1, 2, 3].map((n) => ({ visit_id: `c6000000-0000-4000-8000-00000000000${n}`, request_id: null, starts_at: `2026-12-2${n}T08:00:00Z` })) }), avviso(2, altrove), avviso(3, { read: true })] });
  fireEvent.click(await screen.findByRole("button", { name: "Avvisi (2 da leggere, 1 urgente)" }));
  const c = within(await riga(/Veicolo fermato dopo la conferma/));
  expect(c.getByText("Urgente (!)")).toBeTruthy();
  expect(c.getByText("Veicolo MEZZO-1 · 3 visite, la prima del 21/12/2026, 09:00")).toBeTruthy();
  expect(c.queryByRole("button", { name: /gestito/ })).toBeNull(); // si chiude da solo
  const b = within(await riga(/Sede Beta/));
  expect(b.getByText("Traffico o strada chiusa · Neri Anna · Visita del 21/12/2026, 09:00")).toBeTruthy();
  expect(b.getByText("Nota: Strada chiusa")).toBeTruthy();
  expect(screen.getByText(/Aperti:/).textContent).toContain("Aperti: 3. Da leggere: 2. Urgenti: 1.");
});

test("letto non è risolto: il numero scende, l'avviso resta; una novità arrivata dopo resta da leggere", async () => {
  const a = avviso(1);
  const s = avvia({ avvisi: [a] });
  fireEvent.click(await screen.findByRole("button", { name: "Avvisi (1 da leggere)" }));
  await riga(/Imprevisto segnalato/);
  a.last_at = "2026-12-14T08:30:00Z"; // cambia mentre lo si guarda
  clic("Segna come letto");
  await waitFor(() => expect(letture(s)[0]?.corpo).toEqual({ last_at: "2026-12-14T08:00:05Z" }));
  await screen.findByText(/Fatto: avviso segnato come letto/);
  expect(screen.getByText("Da leggere")).toBeTruthy();
  clic("Segna come letto");
  await waitFor(() => expect(screen.queryByText("Da leggere")).toBeNull());
  expect(await riga(/Imprevisto segnalato/)).toBeTruthy();
  expect(screen.getByRole("button", { name: "Avvisi" })).toBeTruthy();
});

test("un imprevisto si chiude solo dopo la conferma, e poi si ritrova fra i chiusi", async () => {
  const s = avvia({ avvisi: [avviso(1)] });
  fireEvent.click(await screen.findByRole("button", { name: /^Avvisi/ }));
  await riga(/Imprevisto segnalato/);
  clic("Segna come gestito");
  expect(s.conteggio("POST", `/api/v1/tenants/${TENANT}/sites/${sedeA.id}/notifications/${avviso(1).id}/resolve`)).toBe(0);
  clic("Conferma: è gestito");
  await screen.findByText("Fatto: avviso chiuso per tutti.");
  await screen.findByText(/Nessun avviso aperto/);
  fireEvent.change(screen.getByLabelText("Stato"), { target: { value: "risolto" } });
  const r = within(await riga(/Imprevisto segnalato/));
  expect(r.queryByRole("button", { name: /gestito|letto/ })).toBeNull();
});

test("chiuso intanto da un'altra persona: lo si dice e sparisce dall'elenco", async () => {
  const a = avviso(1);
  avvia({ avvisi: [a] });
  fireEvent.click(await screen.findByRole("button", { name: /^Avvisi/ }));
  await riga(/Imprevisto segnalato/);
  a.state = "risolto";
  clic("Segna come gestito");
  clic("Conferma: è gestito");
  expect((await screen.findByRole("alert")).textContent).toContain("se n'è già occupata un'altra persona");
  expect(screen.queryByRole("row", { name: /Imprevisto segnalato/ })).toBeNull();
});

test("aprire la visita la segna come letta e la apre nella sua sede", async () => {
  const s = avvia({ avvisi: [avviso(1)], visite: [visita()] });
  fireEvent.click(await screen.findByRole("button", { name: /^Avvisi/ }));
  await riga(/Imprevisto segnalato/);
  clic("Apri la visita");
  expect(await screen.findByRole("heading", { name: /Visita del 21\/12\/2026, 09:00/ })).toBeTruthy();
  expect(letture(s)).toHaveLength(1);
  expect(s.conteggio("POST", "/api/v1/me/context")).toBe(0);
  // e nella visita si vede che cosa ha segnalato l'operatore
  expect(await screen.findByText(/Traffico o strada chiusa · Neri Anna, il 14\/12\/2026, 09:00\. Nota: Strada chiusa/)).toBeTruthy();
});

test("avviso di un'altra sede: il pulsante lo dice, la sede cambia solo dopo la risposta del server", async () => {
  const s = avvia({ avvisi: [avviso(1, { ...altrove, category: "trasferimento", code: "richiesta_trasferita", can_resolve: false, report: null, visits: [{ visit_id: null, request_id: RIC, starts_at: null }], request_id: RIC })] });
  fireEvent.click(await screen.findByRole("button", { name: /^Avvisi/ }));
  await riga(/Richiesta arrivata da un'altra sede/);
  clic("Apri la richiesta (passa alla sede Sede Beta)");
  await waitFor(() => expect(s.stato.contesto).toBe(sedeB.id));
  expect(await screen.findByText("Sede Beta (SB)")).toBeTruthy();
  await waitFor(() => expect(s.chiamate.some((c) => c.percorso.includes(`/sites/${sedeB.id}/requests/${RIC}`))).toBe(true));
});

test("un imprevisto di un'altra sede si gestisce solo dopo essere passati a quella sede", async () => {
  const s = avvia({ avvisi: [avviso(1, altrove)] });
  fireEvent.click(await screen.findByRole("button", { name: /^Avvisi/ }));
  await riga(/Imprevisto segnalato/);
  expect(screen.queryByRole("button", { name: "Segna come gestito" })).toBeNull();
  clic("Passa alla sede Sede Beta per gestirlo");
  await screen.findByText("Fatto: adesso lavori nella sede Sede Beta.");
  expect(letture(s)).toHaveLength(0);
  expect(screen.getByRole("button", { name: "Segna come gestito" })).toBeTruthy();
});

test("cambio di sede non riuscito: nessuna destinazione aperta e lo si dice", async () => {
  // la sede dell'avviso non è più fra quelle note a questa pagina
  avvia({ avvisi: [avviso(1, altrove)] }, { sedi: [sedeA] });
  fireEvent.click(await screen.findByRole("button", { name: /^Avvisi/ }));
  await riga(/Imprevisto segnalato/);
  clic("Apri la visita (passa alla sede Sede Beta)");
  expect((await screen.findByRole("alert")).textContent).toContain("il cambio alla sede Sede Beta non è riuscito");
  expect(screen.getByText("Sede Alfa (SA)")).toBeTruthy();
});

test("i filtri arrivano al server e si tolgono insieme", async () => {
  const s = avvia({ avvisi: [avviso(1), avviso(2, { ...CONFLITTO, ...altrove })] });
  fireEvent.click(await screen.findByRole("button", { name: /^Avvisi/ }));
  await riga(/Imprevisto segnalato/);
  fireEvent.change(screen.getByLabelText("Sede"), { target: { value: sedeB.id } });
  fireEvent.change(screen.getByLabelText("Gravità"), { target: { value: "urgente" } });
  fireEvent.change(screen.getByLabelText("Argomento"), { target: { value: "conflitto" } });
  fireEvent.click(screen.getByLabelText("Solo da leggere"));
  await riga(/Veicolo fermato/);
  expect(screen.queryByRole("row", { name: /Imprevisto/ })).toBeNull();
  const q = s.hub.chiamate.filter((c) => c.coda === "/notifications").at(-1)!.query;
  expect(Object.fromEntries(q)).toEqual({ state: "aperto", origin: sedeB.id, severity: "urgente", category: "conflitto", unread: "true" });
  clic("Togli i filtri");
  await riga(/Imprevisto segnalato/);
});

test("il numero si rilegge da solo; se la lettura non riesce non resta un numero vecchio", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const avvisi = [avviso(1)];
  const forza: Record<string, (() => Response)[]> = {};
  avvia({ avvisi, forza });
  await screen.findByRole("button", { name: "Avvisi (1 da leggere)" });
  avvisi.push(avviso(2));
  await act(() => vi.advanceTimersByTimeAsync(30_000));
  await screen.findByRole("button", { name: "Avvisi (2 da leggere)" });
  forza["GET /notifications"] = [() => problema(503, "x")];
  await act(() => vi.advanceTimersByTimeAsync(30_000));
  await screen.findByRole("button", { name: "Avvisi (non aggiornati)" });
  await act(() => vi.advanceTimersByTimeAsync(30_000));
  await screen.findByRole("button", { name: "Avvisi (2 da leggere)" });
});

test("permesso negato: la voce sparisce; all'operatore non si chiede nulla", async () => {
  const s = avvia({ forza: { "GET /notifications": [() => problema(403, "permesso_negato")] } });
  await waitFor(() => expect(s.hub.chiamate.some((c) => c.coda === "/notifications")).toBe(true));
  await screen.findByRole("button", { name: "Impostazioni" });
  await waitFor(() => expect(screen.queryByRole("button", { name: /^Avvisi/ })).toBeNull());
  cleanup();
  const o = avvia({}, { ruolo: "O", contesto: null });
  await screen.findByRole("button", { name: "Impostazioni" });
  expect(screen.queryByRole("button", { name: /^Avvisi/ })).toBeNull();
  expect(o.hub.chiamate).toHaveLength(0);
});

test("la lettura non riesce: lo si dice e i dati di prima restano; nessun avviso è uno stato chiaro", async () => {
  avvia({ avvisi: [] });
  fireEvent.click(await screen.findByRole("button", { name: "Avvisi" }));
  await screen.findByText(/Nessun avviso aperto/);
  cleanup();
  const forza: Record<string, (() => Response)[]> = {};
  avvia({ avvisi: [avviso(1)], forza });
  fireEvent.click(await screen.findByRole("button", { name: /^Avvisi/ }));
  await riga(/Imprevisto segnalato/);
  forza["GET /notifications"] = [() => problema(503, "x")];
  clic("Aggiorna l'elenco");
  expect((await screen.findByRole("alert")).textContent).toContain("il servizio non è disponibile");
  expect(screen.getByRole("row", { name: /Imprevisto segnalato/ })).toBeTruthy();
});

test("una fine turno che non ha segnato le visite lo dice; quella che le ha segnate no", async () => {
  const fine: Parameters<typeof avviso>[1] = { code: "turno_finito_prima", visits: [] };
  const report = avviso(1).report!;
  avvia({ avvisi: [avviso(1, { ...fine, report: { ...report, reason_code: "mezzo" } }), avviso(2, { ...fine, report: { ...report, reason_code: "motivo_personale", operator_absent: true } })] });
  fireEvent.click(await screen.findByRole("button", { name: /^Avvisi/ }));
  expect(within(await riga(/Problema col veicolo/)).getByText(/non risulta assente e le sue visite non sono state segnate/)).toBeTruthy();
  expect(within(await riga(/Motivo personale/)).queryByText(/non risulta assente/)).toBeNull();
});

test("se la chiusura non riesce, l'errore resta anche dopo la rilettura dell'elenco", async () => {
  const s = avvia({ avvisi: [avviso(1)], forza: { [CHIUDI]: [() => problema(503, "servizio_non_disponibile")] } });
  fireEvent.click(await screen.findByRole("button", { name: /^Avvisi/ }));
  await riga(/Imprevisto segnalato/);
  const prima = s.conteggio("GET", `/api/v1/tenants/${TENANT}/notifications`);
  clic("Segna come gestito");
  clic("Conferma: è gestito");
  await screen.findByRole("alert");
  await waitFor(() => expect(s.conteggio("GET", `/api/v1/tenants/${TENANT}/notifications`)).toBeGreaterThan(prima));
  await act(async () => { await Promise.resolve(); });
  expect(screen.getByRole("alert").textContent).toMatch(/Errore/);
});

test("sede cambiata in un'altra finestra: lo si dice e si può ripassare alla sede dell'avviso", async () => {
  const s = avvia({ avvisi: [avviso(1)], forza: { [CHIUDI]: [() => problema(409, "contesto_sede_diverso")] } });
  fireEvent.click(await screen.findByRole("button", { name: /^Avvisi/ }));
  await riga(/Imprevisto segnalato/);
  clic("Segna come gestito");
  clic("Conferma: è gestito");
  fireEvent.click(await screen.findByRole("button", { name: "Passa alla sede Sede Alfa per gestirlo" }));
  await screen.findByText("Fatto: adesso lavori nella sede Sede Alfa.");
  expect(s.conteggio("POST", "/api/v1/me/context")).toBe(1);
  expect(screen.getByRole("button", { name: "Segna come gestito" })).toBeTruthy();
});
