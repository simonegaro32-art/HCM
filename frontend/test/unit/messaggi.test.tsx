// Messaggi dell'hub (W-CHT-001, W-CHT-002, W-CHT-008, W-CHT-009, W-CHT-016, W-CHT-017, W-CHT-019): numero nel menu, chi legge prima di scrivere,
// letto solo dopo averlo visto, invio senza doppioni, testo in sospeso per persona, sola lettura. Server finto, dati sintetici.
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import App from "../../src/App";
import { creaClient } from "../../src/api/client";
import { aggiungi, unisci } from "../../src/messaggi/api";
import { OPB } from "./datiVisite";
import { creaServitore, problema, sedeA, type Opzioni } from "./servitore";
import { conversazione, messaggio, type OpzioniHub } from "./servitoreHub";
import { haPagina, vaiA } from "./menu";

afterEach(() => { cleanup(); vi.useRealTimers(); });

function avvia(hub: Opzioni["hub"], opz: Partial<Opzioni> = {}) {
  const s = creaServitore({ sedi: [sedeA], autenticato: true, contesto: sedeA.id, hub: hub!, ...opz });
  render(<App client={creaClient("http://api.prova", s.fetchFinto)} />);
  return s;
}
type Server = ReturnType<typeof avvia>;
const clic = (nome: RegExp | string) => fireEvent.click(screen.getByRole("button", { name: nome }));
const apri = async (nome: RegExp) => fireEvent.click(await screen.findByRole("button", { name: nome }));
const foglio = () => within(screen.getByRole("log"));
const inviati = (s: Server) => s.hub.chiamate.filter((c) => c.metodo === "POST" && c.coda === "/conversations/messages");
const letture = (s: Server) => s.hub.chiamate.filter((c) => c.coda.endsWith("/read-cursor"));
const scrivi = (testo: string) => fireEvent.change(screen.getByLabelText(/^Messaggio per/), { target: { value: testo } });

test("il menu dice quanti sono da leggere; aperta la conversazione si segnano letti e si risponde", async () => {
  const c = conversazione(1, [messaggio(1, "Il citofono non va"), messaggio(2, "Suono?", { written_at: "2026-12-14T07:00:00Z" })]);
  const s = avvia({ chat: [c] });
  await apri(/^Messaggi \(2 da leggere\)$/);
  expect(letture(s)).toHaveLength(0);
  await apri(/Neri Anna.*2 da leggere/);
  await waitFor(() => expect(foglio().getByText("Il citofono non va")).toBeTruthy());
  expect(screen.getByText("Lo leggono Neri Anna e tutto l'ufficio della sede Sede Alfa. Gli altri operatori no.")).toBeTruthy();
  expect(foglio().getByText(/Scritto il 14\/12\/2026, 08:00, arrivato quando è tornata la rete/)).toBeTruthy();
  await waitFor(() => expect(c.letti).toBe(2));
  await screen.findByRole("button", { name: "Messaggi" });
  await screen.findByRole("button", { name: /Neri Anna.*Senza risposta/ });
  scrivi("  Chiama il vicino ");
  clic("Invia");
  await waitFor(() => expect(foglio().getByText("Chiama il vicino")).toBeTruthy());
  expect(foglio().getByText("Tu")).toBeTruthy();
  expect(inviati(s)[0]!.corpo).toMatchObject({ kind: "sede", operator_id: c.operator_id, body: "Chiama il vicino" });
  expect((screen.getByLabelText(/^Messaggio per/) as HTMLTextAreaElement).value).toBe("");
  // nessun modo di cambiare, cancellare o telefonare
  expect(screen.queryByRole("button", { name: /^(modifica|elimina|cancella|chiama|telefona)/i })).toBeNull();
  expect(document.querySelector('a[href^="tel:"]')).toBeNull();
});

test("nuova conversazione solo fra due: si sceglie chi legge prima di scrivere", async () => {
  const s = avvia({ chat: [] });
  await apri(/^Messaggi$/);
  await screen.findByText(/Nessun messaggio in questa sede/);
  clic("Scrivi a un operatore");
  expect((screen.getByRole("button", { name: "Apri la conversazione" }) as HTMLButtonElement).disabled).toBe(true);
  fireEvent.change(screen.getByLabelText("Operatore"), { target: { value: screen.getByRole<HTMLOptionElement>("option", { name: "Neri Anna" }).value } });
  fireEvent.click(screen.getByLabelText("Solo io e l'operatore"));
  clic("Apri la conversazione");
  await screen.findByText("Lo leggete solo tu e Neri Anna. I colleghi e la Direzione no.");
  scrivi("Tutto bene?");
  clic("Invia");
  await waitFor(() => expect(foglio().getByText("Tutto bene?")).toBeTruthy());
  await screen.findByRole("button", { name: /Neri Anna.*Solo voi due.*Tutto bene\?/ });
  expect(inviati(s)).toHaveLength(1);
});

test("caduta la rete si riprova con lo stesso invio: nessun doppione; un testo diverso è un altro invio", async () => {
  const c = conversazione(1, [messaggio(1, "Ciao")]);
  const s = avvia({ chat: [c], forza: { "POST /conversations/messages": [() => Promise.reject(new TypeError("rete")), () => Promise.reject(new TypeError("rete"))] } });
  await apri(/^Messaggi/);
  await apri(/Neri Anna/);
  scrivi("Arrivo");
  clic("Invia");
  expect((await screen.findByRole("alert")).textContent).toContain("non arriverà due volte");
  clic("Invia");
  await waitFor(() => expect(inviati(s)).toHaveLength(2));
  await waitFor(() => expect((screen.getByRole("button", { name: "Invia" }) as HTMLButtonElement).disabled).toBe(false));
  scrivi("Arrivo subito");
  clic("Invia");
  await waitFor(() => expect(foglio().getByText("Arrivo subito")).toBeTruthy());
  const [a, b, d] = inviati(s).map((x) => x.corpo!["client_message_id"]);
  expect(a).toBe(b);
  expect(d).not.toBe(a);
  expect(screen.queryByRole("alert")).toBeNull();
});

test("lo stesso tentativo resta lo stesso anche cambiando conversazione prima di riprovare", async () => {
  const s = avvia({ chat: [conversazione(1, [messaggio(1, "Uno")]), conversazione(2, [messaggio(1, "Due")], { operator_id: OPB, operator_name: "Gialli Bruno" })], forza: { "POST /conversations/messages": [() => Promise.reject(new TypeError("rete"))] } });
  await apri(/^Messaggi/);
  await apri(/Neri Anna/);
  scrivi("Arrivo");
  clic("Invia");
  await screen.findByRole("alert");
  await apri(/Gialli Bruno/);
  await apri(/Neri Anna/);
  clic("Invia");
  await waitFor(() => expect(foglio().getByText("Arrivo")).toBeTruthy());
  scrivi("Arrivo");
  await waitFor(() => expect((screen.getByRole("button", { name: "Invia" }) as HTMLButtonElement).disabled).toBe(false));
  clic("Invia");
  await waitFor(() => expect(inviati(s)).toHaveLength(3));
  const [a, b, d] = inviati(s).map((x) => x.corpo!["client_message_id"]);
  expect(a).toBe(b);
  expect(d).not.toBe(a); // arrivato il primo, lo stesso testo riscritto è un messaggio nuovo
});

test("se mentre si risponde ne arriva un altro, si vede: non si perde la storia e non si segna letto alla cieca", async () => {
  const c = conversazione(1, [messaggio(1, "Uno")]);
  avvia({ chat: [c] });
  await apri(/^Messaggi/);
  await apri(/Neri Anna/);
  await waitFor(() => expect(foglio().getByText("Uno")).toBeTruthy());
  c.messaggi.push(messaggio(2, "Arrivato nel frattempo"));
  scrivi("Rispondo");
  clic("Invia");
  await waitFor(() => expect(foglio().getAllByRole("listitem").map((x) => x.querySelector(".testo-libero")!.textContent)).toEqual(["Uno", "Arrivato nel frattempo", "Rispondo"]));
});

test("chi rilegge più in alto è avvisato dei messaggi nuovi, che restano da leggere finché non scende", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const c = conversazione(1, [messaggio(1, "Uno")]);
  avvia({ chat: [c] });
  await apri(/^Messaggi/);
  await apri(/Neri Anna/);
  await waitFor(() => expect(c.letti).toBe(1));
  const f = screen.getByRole("log");
  Object.defineProperties(f, { scrollHeight: { value: 1000, configurable: true }, clientHeight: { value: 200, configurable: true } });
  f.scrollTop = 0;
  fireEvent.scroll(f);
  c.messaggi.push(messaggio(2, "Due"));
  await act(() => vi.advanceTimersByTimeAsync(10_000));
  const giu = await screen.findByRole("button", { name: "Ci sono messaggi nuovi: vai in fondo" });
  await act(() => vi.advanceTimersByTimeAsync(10_000));
  expect(c.letti).toBe(1);
  fireEvent.click(giu);
  await waitFor(() => expect(c.letti).toBe(2));
  expect(f.scrollTop).toBe(1000);
});

test("server lento: si aspetta la risposta e si dice, senza ricominciare ogni volta", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const forza: NonNullable<OpzioniHub["forza"]> = {};
  const s = avvia({ chat: [conversazione(1, [messaggio(1, "Uno")])], forza });
  await screen.findByRole("button", { name: /^Messaggi \(1/ });
  let rispondi = (_: Response) => undefined as void;
  forza["GET /conversations"] = [() => new Promise<Response>((ok) => { rispondi = ok; })];
  await apri(/^Messaggi/);
  await screen.findByText("Caricamento dei messaggi…");
  s.hub.chiamate.length = 0;
  await act(() => vi.advanceTimersByTimeAsync(12_000));
  expect((await screen.findByRole("alert")).textContent).toContain("si riprova da solo");
  expect(s.hub.chiamate.filter((x) => x.coda === "/conversations")).toHaveLength(0);
  rispondi(problema(503, "servizio_non_disponibile"));
  await act(() => vi.advanceTimersByTimeAsync(10_000));
  await screen.findByRole("button", { name: /Neri Anna/ });
  expect(screen.queryByRole("alert")).toBeNull();
});

test("tolto il permesso a pagina aperta, si smette di chiedere", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const forza: NonNullable<OpzioniHub["forza"]> = {};
  const s = avvia({ chat: [conversazione(1, [messaggio(1, "Uno")])], forza });
  await apri(/^Messaggi/);
  await screen.findByRole("button", { name: /Neri Anna/ });
  forza["GET /conversations"] = [() => problema(403, "permesso_negato")];
  await act(() => vi.advanceTimersByTimeAsync(10_000));
  await screen.findByText(/il tuo accesso non consente di leggere i messaggi/);
  s.hub.chiamate.length = 0;
  await act(() => vi.advanceTimersByTimeAsync(60_000));
  expect(s.hub.chiamate.filter((x) => x.coda === "/conversations")).toHaveLength(0);
});

test("fuori dalle più recenti, la conversazione scelta si cerca: non si dice che è vuota", async () => {
  avvia({ chatLimite: 1, chat: [conversazione(1, [messaggio(1, "Vecchio")]), conversazione(2, [messaggio(1, "Nuovo", { sent_at: "2026-12-15T08:00:00Z" })], { operator_id: OPB, operator_name: "Gialli Bruno" })] });
  await apri(/^Messaggi/);
  await screen.findByText(/^Qui vedi 1 conversazioni/);
  clic("Scrivi a un operatore");
  fireEvent.change(screen.getByLabelText("Operatore"), { target: { value: screen.getByRole<HTMLOptionElement>("option", { name: "Neri Anna" }).value } });
  clic("Apri la conversazione");
  await waitFor(() => expect(foglio().getByText("Vecchio")).toBeTruthy());
});

test("arrivato ma con la risposta persa: lo si vede, il campo si svuota e lo stesso testo riscritto parte davvero", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const c = conversazione(1, [messaggio(1, "Uno")]);
  const forza: NonNullable<OpzioniHub["forza"]> = {};
  const s = avvia({ chat: [c], forza });
  await apri(/^Messaggi/);
  await apri(/Neri Anna/);
  await waitFor(() => expect(foglio().getByText("Uno")).toBeTruthy());
  forza["POST /conversations/messages"] = [() => {
    c.messaggi.push(messaggio(2, "Ok", { author_side: "ufficio", mine: true, client_message_id: inviati(s)[0]!.corpo!["client_message_id"] as string }));
    return Promise.reject(new TypeError("rete"));
  }];
  scrivi("Ok");
  clic("Invia");
  await screen.findByRole("alert");
  await act(() => vi.advanceTimersByTimeAsync(10_000));
  await waitFor(() => expect((screen.getByLabelText(/^Messaggio per/) as HTMLTextAreaElement).value).toBe(""));
  expect(screen.queryByRole("alert")).toBeNull();
  scrivi("Ok");
  clic("Invia");
  await waitFor(() => expect(foglio().getAllByText("Ok")).toHaveLength(2));
});

test("da leggere più di una pagina: non sono letti finché non si caricano i più vecchi", async () => {
  const c = conversazione(1, Array.from({ length: 60 }, (_, i) => messaggio(i + 1, `m${i + 1}.`)));
  avvia({ chat: [c] });
  await apri(/^Messaggi/);
  await apri(/Neri Anna/);
  await screen.findByText(/messaggi da leggere anche più indietro/);
  expect(c.letti).toBe(0);
  const f = screen.getByRole("log");
  Object.defineProperties(f, { scrollHeight: { value: 1000, configurable: true }, clientHeight: { value: 200, configurable: true } });
  f.scrollTop = 0;
  fireEvent.scroll(f);
  clic("Mostra i messaggi precedenti");
  await waitFor(() => expect(foglio().getAllByRole("listitem")).toHaveLength(60));
  expect(c.letti).toBe(0);
  f.scrollTop = 800;
  fireEvent.scroll(f);
  await waitFor(() => expect(c.letti).toBe(60));
});

test("rifiutato dal server: il testo resta nel campo e si dice", async () => {
  avvia({ chat: [conversazione(1, [messaggio(1, "Uno")])], forza: { "POST /conversations/messages": [() => problema(409, "destinatario_non_attivo")] } });
  await apri(/^Messaggi/);
  await apri(/Neri Anna/);
  await waitFor(() => expect(foglio().getByText("Uno")).toBeTruthy());
  scrivi("Ci sei?");
  clic("Invia");
  expect((await screen.findByRole("alert")).textContent).toContain("Il messaggio non è partito");
  expect((screen.getByLabelText(/^Messaggio per/) as HTMLTextAreaElement).value).toBe("Ci sei?");
  expect(foglio().getAllByRole("listitem")).toHaveLength(1);
});

test("non partito mentre si guardava altro: lo si dice e si torna lì", async () => {
  let cade = () => undefined as void;
  avvia({ chat: [conversazione(1, [messaggio(1, "Uno")]), conversazione(2, [messaggio(1, "Due")], { operator_id: OPB, operator_name: "Gialli Bruno" })], forza: { "POST /conversations/messages": [() => new Promise<Response>((_, no) => { cade = () => no(new TypeError("rete")); })] } });
  await apri(/^Messaggi/);
  await apri(/Neri Anna/);
  scrivi("Importante");
  clic("Invia");
  await screen.findByRole("button", { name: "Invio in corso…" });
  await apri(/Gialli Bruno/);
  cade();
  await screen.findByText(/il messaggio per Neri Anna .* potrebbe non essere partito/);
  clic("Riapri la conversazione con Neri Anna");
  expect((await screen.findByRole("alert")).textContent).toContain("non arriverà due volte");
  clic("Invia");
  await waitFor(() => expect(foglio().getByText("Importante")).toBeTruthy());
  expect(screen.queryByText(/potrebbe non essere partito/)).toBeNull();
});

test("si torna prima che l'invio finisca: arrivato, il campo si svuota e non nasce un doppione", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const c = conversazione(1, [messaggio(1, "Uno")]);
  let arriva = () => undefined as void;
  const forza: NonNullable<OpzioniHub["forza"]> = {};
  const s = avvia({ chat: [c, conversazione(2, [messaggio(1, "Due")], { operator_id: OPB, operator_name: "Gialli Bruno" })], forza });
  forza["POST /conversations/messages"] = [() => new Promise<Response>((si) => {
    arriva = () => {
      const m = messaggio(2, "Lento", { author_side: "ufficio", mine: true, client_message_id: inviati(s)[0]!.corpo!["client_message_id"] as string });
      c.messaggi.push(m);
      si(new Response(JSON.stringify({ conversation_id: c.id, message: m }), { status: 200, headers: { "content-type": "application/json" } }));
    };
  })];
  await apri(/^Messaggi/);
  await apri(/Neri Anna/);
  scrivi("Lento");
  clic("Invia");
  await screen.findByRole("button", { name: "Invio in corso…" });
  await apri(/Gialli Bruno/);
  await apri(/Neri Anna/);
  expect((screen.getByLabelText(/^Messaggio per/) as HTMLTextAreaElement).value).toBe("Lento");
  arriva();
  await act(() => vi.advanceTimersByTimeAsync(10_000));
  await waitFor(() => expect((screen.getByLabelText(/^Messaggio per/) as HTMLTextAreaElement).value).toBe(""));
  expect(foglio().getAllByText("Lento")).toHaveLength(1);
});

test("con la finestra nascosta non si segna letto; tornati, sì; se non riesce si riprova", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const c = conversazione(1, [messaggio(1, "Uno")]);
  const forza: NonNullable<OpzioniHub["forza"]> = {};
  avvia({ chat: [c], forza });
  await apri(/^Messaggi/);
  await apri(/Neri Anna/);
  await waitFor(() => expect(c.letti).toBe(1));
  const vista = vi.spyOn(document, "visibilityState", "get").mockReturnValue("hidden");
  c.messaggi.push(messaggio(2, "Due"));
  await act(() => vi.advanceTimersByTimeAsync(20_000));
  expect(foglio().getByText("Due")).toBeTruthy();
  expect(c.letti).toBe(1);
  vista.mockRestore();
  forza[`POST /conversations/${c.id}/read-cursor`] = [() => problema(503, "servizio_non_disponibile")];
  fireEvent(document, new Event("visibilitychange"));
  await act(() => vi.advanceTimersByTimeAsync(10_000));
  await waitFor(() => expect(c.letti).toBe(2));
});

test("il testo in sospeso resta alla sua persona, anche cambiando pagina", async () => {
  avvia({ chat: [conversazione(1, [messaggio(1, "Uno")]), conversazione(2, [messaggio(1, "Due")], { operator_id: OPB, operator_name: "Gialli Bruno" })] });
  await apri(/^Messaggi/);
  await apri(/Neri Anna/);
  scrivi("Per Anna");
  await apri(/Gialli Bruno/);
  expect((screen.getByLabelText("Messaggio per Gialli Bruno") as HTMLTextAreaElement).value).toBe("");
  vaiA("inizio");
  await apri(/^Messaggi/);
  await apri(/Neri Anna/);
  expect((screen.getByLabelText("Messaggio per Neri Anna") as HTMLTextAreaElement).value).toBe("Per Anna");
});

test("chi non può più ricevere si rilegge soltanto; chi lavora altrove legge al ritorno", async () => {
  avvia({ chat: [conversazione(1, [messaggio(1, "Uno")], { can_write: false }), conversazione(2, [messaggio(1, "Due")], { operator_id: OPB, operator_name: "Gialli Bruno", operator_here: false })] });
  await apri(/^Messaggi/);
  await apri(/Neri Anna/);
  await screen.findByText(/Neri Anna non può ricevere messaggi in questa sede/);
  expect(screen.queryByRole("button", { name: "Invia" })).toBeNull();
  await apri(/Gialli Bruno/);
  await screen.findByText(/adesso lavora in un'altra sede: leggerà questo messaggio quando torna qui/);
  expect(screen.getByRole("button", { name: "Invia" })).toBeTruthy();
});

test("fuori turno l'ufficio sa che l'app non lo segnala, ma scrive lo stesso; in turno non si dice niente", async () => {
  avvia({ chat: [conversazione(1, [messaggio(1, "Uno")], { on_shift: false }), conversazione(2, [messaggio(1, "Due")], { operator_id: OPB, operator_name: "Gialli Bruno" })] });
  await apri(/^Messaggi/);
  await apri(/Neri Anna/);
  await screen.findByText(/Neri Anna adesso non è in turno, quindi l'app non lo segnala/);
  expect(screen.getByRole("button", { name: "Invia" })).toBeTruthy();
  await apri(/Gialli Bruno/);
  await screen.findByLabelText("Messaggio per Gialli Bruno");
  expect(screen.queryByText(/non è in turno/)).toBeNull();
});

test("un messaggio nuovo arriva da solo; se l'aggiornamento non riesce lo si dice e il numero non mente", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const c = conversazione(1, [messaggio(1, "Uno")]);
  const s = avvia({ chat: [c], forza: { "GET /conversations": [] } });
  await apri(/^Messaggi/);
  await apri(/Neri Anna/);
  await waitFor(() => expect(foglio().getByText("Uno")).toBeTruthy());
  c.messaggi.push(messaggio(2, "Due"));
  await act(() => vi.advanceTimersByTimeAsync(10_000));
  await waitFor(() => expect(foglio().getByText("Due")).toBeTruthy());
  await waitFor(() => expect(c.letti).toBe(2));
  vaiA("inizio");
  s.hub.chiamate.length = 0;
  c.messaggi.push(messaggio(3, "Tre"));
  await act(() => vi.advanceTimersByTimeAsync(30_000));
  await screen.findByRole("button", { name: "Messaggi (1 da leggere)" });
});

test("errore del server nel menu e nella pagina; senza permesso la voce sparisce", async () => {
  const rotto = () => problema(503, "servizio_non_disponibile");
  avvia({ chat: [], forza: { "GET /conversations": [rotto, rotto] } });
  await apri(/^Messaggi \(non aggiornati\)$/);
  expect((await screen.findByRole("alert")).textContent).toContain("riprova tra poco");
  cleanup();
  const n = avvia({ forza: { "GET /conversations": [() => problema(403, "permesso_negato")] } });
  await waitFor(() => expect(n.hub.chiamate.some((c) => c.coda === "/conversations")).toBe(true));
  await act(async () => { await new Promise((r) => setTimeout(r, 20)); });
  expect(haPagina("messaggi")).toBe(false);
  expect(haPagina("annunci")).toBe(true);
  expect(screen.getByRole("button", { name: /^Messaggi/ }).textContent).toBe("Messaggi"); // nessun numero da aggiornare
});

test("cinquanta alla volta, i precedenti si chiedono", async () => {
  const c = conversazione(1, Array.from({ length: 60 }, (_, i) => messaggio(i + 1, `m${i + 1}.`)));
  const forza: NonNullable<OpzioniHub["forza"]> = {};
  avvia({ chat: [c], forza });
  await apri(/^Messaggi/);
  await apri(/Neri Anna/);
  await waitFor(() => expect(foglio().getAllByRole("listitem")).toHaveLength(50));
  forza[`GET /conversations/${c.id}/messages`] = [() => problema(503, "servizio_non_disponibile")];
  clic("Mostra i messaggi precedenti");
  expect((await screen.findByRole("alert")).textContent).toContain("riprova tra poco");
  clic("Mostra i messaggi precedenti");
  await waitFor(() => expect(foglio().getAllByRole("listitem")).toHaveLength(60));
  expect(screen.queryByRole("alert")).toBeNull();
  expect(foglio().getAllByRole("listitem")[0]!.textContent).toContain("m1.");
  expect(screen.queryByRole("button", { name: "Mostra i messaggi precedenti" })).toBeNull();
});

test("unisci: in ordine, senza doppioni e mai con un buco in mezzo", () => {
  const p = (da: number, a: number, has_more = false) => ({ items: Array.from({ length: a - da + 1 }, (_, i) => messaggio(da + i, "x")), has_more });
  const n = (x: ReturnType<typeof unisci>) => x.items.map((m) => m.sequence);
  expect(n(unisci(null, p(1, 2)))).toEqual([1, 2]);
  expect(unisci(p(3, 5, true), p(1, 2))).toMatchObject({ has_more: false });
  expect(n(unisci(p(3, 5, true), p(1, 2)))).toEqual([1, 2, 3, 4, 5]);
  expect(n(unisci(p(1, 5), p(4, 8, true)))).toEqual([1, 2, 3, 4, 5, 6, 7, 8]);
  const buco = unisci(p(1, 5), p(20, 22, true));
  expect(n(buco)).toEqual([20, 21, 22]);
  expect(buco.has_more).toBe(true);
  // il messaggio appena inviato: solo se è il successivo
  expect(n(aggiungi(p(1, 5), messaggio(6, "x"))!)).toEqual([1, 2, 3, 4, 5, 6]);
  expect(n(aggiungi(p(1, 5), messaggio(7, "x"))!)).toEqual([1, 2, 3, 4, 5]);
  expect(aggiungi(null, messaggio(3, "x"))).toBeNull();
});
