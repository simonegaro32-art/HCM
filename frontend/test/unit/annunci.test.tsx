// Annunci dell'hub (W-CHT-010, W-CHT-011, W-CHT-012): pubblicare senza doppioni, bozza che resta, chi ha aperto, archivio, sola
// lettura senza permesso. Server finto, dati sintetici.
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import App from "../../src/App";
import { testoAperture, testoStato } from "../../src/annunci/api";
import { creaClient } from "../../src/api/client";
import { creaServitore, problema, sedeA, type Opzioni } from "./servitore";
import { annuncio } from "./servitoreHub";
import { apriPagina } from "./menu";

afterEach(() => { cleanup(); vi.useRealTimers(); });

function avvia(hub: Opzioni["hub"]) {
  const s = creaServitore({ sedi: [sedeA], autenticato: true, contesto: sedeA.id, hub: hub! });
  render(<App client={creaClient("http://api.prova", s.fetchFinto)} />);
  return s;
}
const clic = (nome: RegExp | string) => fireEvent.click(screen.getByRole("button", { name: nome }));
const apri = async (nome: RegExp | string) => fireEvent.click(await screen.findByRole("button", { name: nome }));
const scrivi = (campo: RegExp, testo: string) => fireEvent.change(screen.getByLabelText(campo), { target: { value: testo } });
const valore = (campo: RegExp) => (screen.getByLabelText(campo) as HTMLInputElement).value;
const pubblicati = (s: ReturnType<typeof avvia>) => s.hub.chiamate.filter((c) => c.metodo === "POST" && c.coda === "/announcements").map((c) => c.corpo!);
const rete = () => Promise.reject(new TypeError("rete"));

test("si pubblica con l'ultimo giorno; non si modifica e non si cancella", async () => {
  const s = avvia({ annunci: [] });
  await apriPagina("annunci");
  await screen.findByText("Nessun annuncio attivo in questa sede.");
  clic("Scrivi un annuncio");
  const invia = screen.getByRole("button", { name: "Pubblica l'annuncio" }) as HTMLButtonElement;
  scrivi(/^Titolo/, "Riunione");
  expect(invia.disabled).toBe(true);
  scrivi(/^Testo/, " Giovedì alle 15 ");
  scrivi(/^Ultimo giorno/, "2026-12-20");
  expect(screen.getByText(/Lo leggeranno tutti gli operatori che lavorano nella sede Sede Alfa/)).toBeTruthy();
  fireEvent.click(invia);
  await screen.findByText("Fatto: annuncio «Riunione» pubblicato.");
  const voce = within(await screen.findByRole("article", { name: "Riunione" }));
  expect(voce.getByText(/Attivo fino al 20\/12\/2026 compreso/)).toBeTruthy();
  expect(pubblicati(s)[0]).toMatchObject({ title: "Riunione", body: "Giovedì alle 15", last_day: "2026-12-20" });
  expect(screen.queryByRole("button", { name: /^(modifica|elimina|cancella)/i })).toBeNull();
  clic("Scrivi un annuncio");
  expect(valore(/^Titolo/)).toBe(""); // la bozza di prima non torna
});

test("caduta la rete la bozza resta, anche cambiando pagina, e riprovando non esce due volte", async () => {
  const s = avvia({ annunci: [], forza: { "POST /announcements": [rete, rete] } });
  await apriPagina("annunci");
  await apri("Scrivi un annuncio");
  scrivi(/^Titolo/, "Uno");
  scrivi(/^Testo/, "Testo");
  clic("Pubblica l'annuncio");
  expect((await screen.findByRole("alert")).textContent).toContain("non uscirà due volte");
  await apri(/^Messaggi/);
  await apriPagina("annunci");
  expect((await screen.findByRole("alert")).textContent).toContain("non uscirà due volte");
  expect(valore(/^Titolo/)).toBe("Uno");
  clic("Pubblica l'annuncio");
  await waitFor(() => expect(pubblicati(s)).toHaveLength(2));
  await screen.findByRole("alert");
  scrivi(/^Titolo/, "Due"); // un altro contenuto è un altro annuncio
  expect(screen.queryByRole("alert")).toBeNull();
  clic("Pubblica l'annuncio");
  await screen.findByText("Fatto: annuncio «Due» pubblicato.");
  const [a, b, c] = pubblicati(s).map((x) => x["client_announcement_id"]);
  expect(a).toBe(b);
  expect(pubblicati(s)[0]!["last_day"]).toBeNull();
  expect(c).not.toBe(a);
});

test("riprovando dopo una risposta persa, se intanto è finito in archivio lo si dice; l'archiviazione senza risposta resta incerta", async () => {
  const a = annuncio(3);
  avvia({ annunci: [a], forza: {
    "POST /announcements": [() => problema(502, "x"), () => new Response(JSON.stringify(annuncio(9, { title: "Uno", archived_at: "2026-12-14T08:30:00Z" })), { status: 200, headers: { "content-type": "application/json" } })],
    [`POST /announcements/${a.id}/archive`]: [rete],
  } });
  await apriPagina("annunci");
  await apri("Scrivi un annuncio");
  scrivi(/^Titolo/, "Uno");
  scrivi(/^Testo/, "Testo");
  clic("Pubblica l'annuncio");
  await screen.findByText(/potrebbe essere già pubblicato/);
  clic("Pubblica l'annuncio");
  await screen.findByText(/«Uno» era già stato pubblicato, e ora è in archivio/);
  expect(screen.queryByText(/^Fatto/)).toBeNull();
  clic("Attivi");
  await apri("Archivia");
  clic("Sì, archivia");
  await screen.findByText(/potrebbe essere già in archivio.*«Annuncio 3»/);
});

test("un rifiuto del server si spiega e il testo resta", async () => {
  avvia({ annunci: [], forza: { "POST /announcements": [() => problema(409, "troppi_annunci_attivi"), () => problema(422, "x")] } });
  await apriPagina("annunci");
  await apri("Scrivi un annuncio");
  scrivi(/^Titolo/, "Uno");
  scrivi(/^Testo/, "Testo");
  clic("Pubblica l'annuncio");
  await screen.findByText(/ci sono già 50 annunci attivi/);
  clic("Pubblica l'annuncio");
  await screen.findByText(/controlla titolo, testo e ultimo giorno/);
  expect(valore(/^Testo/)).toBe("Testo");
  clic("Butta via la bozza");
  expect(screen.queryByLabelText(/^Testo/)).toBeNull();
});

test("chi l'ha aperto: nomi e ore, con quelle arrivate dopo; mai «letto» o «capito»", async () => {
  const a = annuncio(1, { opened_count: 2, not_opened_count: 1 });
  avvia({ annunci: [a], apertureDi: { [a.id]: [
    { operator_name: "Neri Anna", first_opened_at: "2026-12-14T08:10:00Z", received_at: "2026-12-14T08:10:01Z" },
    { operator_name: "Gialli Bruno", first_opened_at: "2026-12-14T09:00:00Z", received_at: "2026-12-14T12:00:00Z" },
  ] }, forza: { [`GET /announcements/${a.id}/views`]: [rete] } });
  await apriPagina("annunci");
  await screen.findByText("Aperto da 2 operatori. Ne manca 1 fra chi adesso nella sede può leggerlo.");
  clic("Vedi chi l'ha aperto");
  await screen.findByRole("alert");
  clic("Riprova");
  expect((await screen.findByText("Neri Anna")).parentElement!.textContent).toBe("Neri Anna: 14/12/2026, 09:10");
  expect(screen.getByText("Gialli Bruno").parentElement!.textContent).toBe("Gialli Bruno: 14/12/2026, 10:00, senza rete (arrivato il 14/12/2026, 13:00)");
  expect(screen.getByText(/non se è stato letto fino in fondo o capito/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: /sollecit|ricorda/i })).toBeNull();
});

test("tolto il permesso, i nomi di chi l'ha aperto spariscono alla rilettura", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const a = annuncio(1, { opened_count: 1 });
  const hub: NonNullable<Opzioni["hub"]> = { annunci: [a], apertureDi: { [a.id]: [{ operator_name: "Neri Anna", first_opened_at: "2026-12-14T08:10:00Z", received_at: "2026-12-14T08:10:01Z" }] } };
  avvia(hub);
  await apriPagina("annunci");
  await apri("Vedi chi l'ha aperto");
  await screen.findByText("Neri Anna");
  hub.annunciA = { can_see_views: false };
  Object.assign(a, { opened_count: null, not_opened_count: null });
  await act(async () => { await vi.advanceTimersByTimeAsync(30_000); });
  await waitFor(() => expect(screen.queryByText("Neri Anna")).toBeNull());
});

test("archiviare chiede conferma; se un collega lo ha già fatto lo si dice", async () => {
  const [a, b] = [annuncio(1), annuncio(2)];
  const s = avvia({ annunci: [a, b] });
  await apriPagina("annunci");
  const voce = (n: number) => within(screen.getByRole("article", { name: `Annuncio ${n}` }));
  await screen.findByRole("article", { name: "Annuncio 1" });
  fireEvent.click(voce(1).getByRole("button", { name: "Archivia" }));
  fireEvent.click(voce(1).getByRole("button", { name: "Lascialo attivo" }));
  expect(s.hub.chiamate.filter((c) => c.metodo === "POST")).toHaveLength(0);
  fireEvent.click(voce(1).getByRole("button", { name: "Archivia" }));
  fireEvent.click(voce(1).getByRole("button", { name: "Sì, archivia" }));
  await screen.findByText(/«Annuncio 1» archiviato/);
  await waitFor(() => expect(screen.queryByRole("article", { name: "Annuncio 1" })).toBeNull());
  Object.assign(b, { version: 2, archived_at: "2026-12-14T08:30:00Z" }); // un collega
  fireEvent.click(voce(2).getByRole("button", { name: "Archivia" }));
  fireEvent.click(voce(2).getByRole("button", { name: "Sì, archivia" }));
  await screen.findByText(/era già in archivio/);
  await waitFor(() => expect(screen.queryByRole("article", { name: "Annuncio 2" })).toBeNull());
  expect(screen.getByText(/era già in archivio.*«Annuncio 2»/)).toBeTruthy(); // la voce non c'è più, il perché resta
  expect(document.activeElement?.tagName).toBe("H2");
  clic("Archivio");
  const chiuso = within(await screen.findByRole("article", { name: "Annuncio 1" }));
  expect(chiuso.getByText(/Archiviato il/)).toBeTruthy();
  expect(chiuso.queryByRole("button", { name: "Archivia" })).toBeNull();
});

test("cambiando elenco mentre si pubblica il modulo resta, e la conferma arriva", async () => {
  let rispondi: () => void = () => undefined;
  const attesa = new Promise<void>((ok) => { rispondi = ok; });
  const s = avvia({ annunci: [], forza: { "POST /announcements": [async () => { await attesa; return new Response(JSON.stringify(annuncio(7, { title: "Lento" })), { status: 200, headers: { "content-type": "application/json" } }); }] } });
  await apriPagina("annunci");
  await apri("Scrivi un annuncio");
  scrivi(/^Titolo/, "Lento");
  scrivi(/^Testo/, "Testo");
  clic("Pubblica l'annuncio");
  clic("Archivio");
  await screen.findByText("Nessun annuncio in archivio.");
  expect(screen.getByRole("button", { name: "Pubblicazione in corso…" })).toBeTruthy();
  await act(async () => rispondi());
  await screen.findByText("Fatto: annuncio «Lento» pubblicato.");
  expect(screen.getByRole("button", { name: "Attivi" }).getAttribute("aria-current")).toBe("page");
  expect(pubblicati(s)).toHaveLength(1);
});

test("l'archivio si legge a pagine, senza doppioni; rileggendo non perde righe e il pulsante non torna", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const annunci = Array.from({ length: 25 }, (_, i) => annuncio(i + 1, { archived_at: `2026-12-${String(i + 1).padStart(2, "0")}T08:00:00Z` }));
  avvia({ annunci });
  await apriPagina("annunci");
  await apri("Archivio");
  await waitFor(() => expect(screen.getAllByRole("article")).toHaveLength(20));
  clic("Mostra gli annunci precedenti");
  await waitFor(() => expect(screen.getAllByRole("article")).toHaveLength(25));
  annunci.push(annuncio(26, { archived_at: "2026-12-26T08:00:00Z" }));
  await act(async () => { await vi.advanceTimersByTimeAsync(30_000); });
  await waitFor(() => expect(screen.getAllByRole("article")).toHaveLength(26));
  expect(screen.queryByRole("button", { name: "Mostra gli annunci precedenti" })).toBeNull();
});

test("senza permesso di pubblicare o di vedere chi ha aperto restano solo i testi; senza permesso di leggere lo si dice", async () => {
  avvia({ annunci: [annuncio(1, { opened_count: null, not_opened_count: null })], annunciA: { can_publish: false, can_see_views: false } });
  await apriPagina("annunci");
  await screen.findByText("Testo 1");
  for (const nome of ["Scrivi un annuncio", "Archivia", "Vedi chi l'ha aperto"]) expect(screen.queryByRole("button", { name: nome })).toBeNull();
  expect(screen.queryByText(/Aperto da|Nessun operatore/)).toBeNull();
  cleanup();
  avvia({ forza: { "GET /announcements": [() => problema(403, "permesso_negato")] } });
  await apriPagina("annunci");
  await screen.findByText(/non consente di leggere gli annunci/);
});

test("se il server non risponde si dice, e gli annunci di prima restano", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const forza: Record<string, (() => Promise<Response>)[]> = {};
  avvia({ annunci: [annuncio(1)], forza });
  await apriPagina("annunci");
  await screen.findByText("Testo 1");
  forza["GET /announcements"] = [rete];
  await act(async () => { await vi.advanceTimersByTimeAsync(30_000); });
  expect((await screen.findByRole("alert")).textContent).toContain("Qui sotto vedi gli annunci di prima.");
  expect(screen.getByText("Testo 1")).toBeTruthy();
  await act(async () => { await vi.advanceTimersByTimeAsync(30_000); });
  await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
});

test("testi di stato e conteggi", () => {
  const f = "Europe/Rome";
  expect(testoStato(annuncio(1), f)).toBe("Attivo finché non lo archivi");
  expect(testoStato(annuncio(1, { expires_at: "2026-12-20T23:00:00Z" }), f)).toBe("Attivo fino al 20/12/2026 compreso");
  expect(testoStato(annuncio(1, { expires_at: "2026-12-20T23:00:00Z", archived_at: "2026-12-20T23:00:00Z", expired: true }), f)).toBe("Scaduto: attivo fino al 20/12/2026 compreso");
  const t = (o: number | null, n: number | null) => testoAperture({ opened_count: o, not_opened_count: n });
  expect(t(null, null)).toBeUndefined();
  expect(t(0, 3)).toBe("Nessun operatore l'ha ancora aperto.");
  expect(t(1, 0)).toBe("Aperto da 1 operatore: tutti quelli che adesso nella sede possono leggerlo.");
  expect(t(4, null)).toBe("Aperto da 4 operatori.");
});
