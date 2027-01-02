// Messaggi urgenti e disponibilità nell'hub (W-CHT-004…007; CA-CHT-004-01…CA-CHT-007-01; DEC-175…177): si vedono da ogni pagina, un solo
// responsabile, si risolve dicendo com'è finita, si passa solo a chi è disponibile. Server finto, dati sintetici.
import { act, cleanup, fireEvent, render, renderHook, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import App from "../../src/App";
import { creaClient } from "../../src/api/client";
import type { ElencoUrgenze } from "../../src/messaggi/urgenze";
import { passaggio, statoNelMessaggio } from "../../src/messaggi/urgenze";
import { usePresenza, useUrgenze } from "../../src/messaggi/usoUrgenze";
import { creaServitore, problema, sedeA, type Opzioni } from "./servitore";
import { avviso, COLLEGA, conversazione, messaggio, urgenza, type OpzioniHub } from "./servitoreHub";
import { apriPagina, vaiA } from "./menu";

afterEach(() => { cleanup(); vi.useRealTimers(); });

function avvia(hub: OpzioniHub, opz: Partial<Opzioni> = {}) {
  const s = creaServitore({ sedi: [sedeA], autenticato: true, contesto: sedeA.id, hub, ...opz });
  render(<App client={creaClient("http://api.prova", s.fetchFinto)} />);
  return s;
}
type Server = ReturnType<typeof avvia>;
const clic = (nome: RegExp | string) => fireEvent.click(screen.getByRole("button", { name: nome }));
const apri = async (nome: RegExp | string) => fireEvent.click(await screen.findByRole("button", { name: nome }));
const zona = async () => within(await screen.findByRole("region", { name: "Messaggi urgenti" }));
const comandi = (s: Server) => s.hub.chiamate.filter((c) => c.metodo === "POST" && c.coda.startsWith("/chat/")).map((c) => [c.coda.split("/").at(-1), c.corpo]);
const segnali = (s: Server) => s.hub.chiamate.filter((c) => c.coda === "/admin-presence/self").map((c) => c.corpo!);
const MIA = { state: "in_carico", version: 2, assigned_name: "Utente Prova", assigned_to_me: true, claimed_at: "2026-12-14T08:01:00Z" } as const;

test("un'urgenza si vede da ogni pagina; presa in carico ha un solo responsabile; si risolve dicendo com'è finita", async () => {
  const u = urgenza(1);
  const s = avvia({ urgenze: [u], chat: [conversazione(1, [messaggio(1, "La porta è chiusa", { urgent: u })])] });
  await screen.findByRole("button", { name: "Messaggi (1 da leggere, 1 urgente)" });
  expect(screen.getByRole("alert").textContent).toContain("1 urgente da prendere in carico");
  clic("Apri i messaggi urgenti");
  const z = await zona();
  expect(z.getByText("In attesa: nessuno l'ha ancora presa in carico")).toBeTruthy();
  expect(z.queryByRole("button", { name: "Risolvi" })).toBeNull(); // prima si prende in carico
  clic("Prendi in carico");
  await z.findByText("In carico a te");
  expect(z.queryByRole("button", { name: "Prendi in carico" })).toBeNull();
  clic("Risolvi");
  const chiudi = screen.getByRole<HTMLButtonElement>("button", { name: "Segna come risolta" });
  expect(chiudi.disabled).toBe(true); // com'è finita è obbligatorio
  fireEvent.change(screen.getByLabelText(/^Com'è finita/), { target: { value: "  Ha aperto la figlia " } });
  fireEvent.click(chiudi);
  await z.findByText("Nessuna urgenza aperta in questa sede.");
  expect(comandi(s)).toEqual([["claim", { version: 1 }], ["resolve", { version: 2, outcome: "Ha aperto la figlia" }]]);
  clic("Mostra quelle risolte");
  const risolte = within(await screen.findByRole("list", { name: "Urgenze risolte" }));
  expect(risolte.getByText("Risolta da te")).toBeTruthy();
  expect(risolte.queryByRole("button", { name: "Affida a una persona" })).toBeNull();
  await screen.findByRole("button", { name: /^Messaggi( \(1 da leggere\))?$/ });
});

test("due persone insieme: a chi arriva dopo si dice che è già presa, e si vede da chi", async () => {
  const u = urgenza(1);
  avvia({ urgenze: [u] });
  await apri(/^Messaggi/);
  const z = await zona();
  await z.findByRole("button", { name: "Prendi in carico" });
  Object.assign(u, { state: "in_carico", version: 2, assigned_name: COLLEGA.name });
  clic("Prendi in carico");
  expect((await z.findByRole("alert")).textContent).toContain("se ne sta già occupando un'altra persona");
  await z.findByText("In carico a Collega Prova");
  expect(z.queryByRole("button", { name: "Risolvi" })).toBeNull();
});

test("si affida solo a chi è disponibile adesso; la storia dice chi l'ha deciso", async () => {
  const s = avvia({ urgenze: [urgenza(1, MIA)] });
  await apri(/^Messaggi/);
  const z = await zona();
  await apri("Affida a una persona");
  const scelta = z.getByLabelText<HTMLSelectElement>("Chi se ne occupa");
  expect([...scelta.options].map((o) => o.text)).toEqual(["Scegli fra chi è disponibile adesso", "Collega Prova"]); // non a sé: ce l'ha già
  fireEvent.change(scelta, { target: { value: COLLEGA.account_id } });
  clic("Conferma");
  await z.findByText("In carico a Collega Prova");
  expect(comandi(s)).toEqual([["reassign", { version: 2, to_account_id: COLLEGA.account_id }]]);
  expect(z.getByText(/Passata da Utente Prova a Collega Prova; l'ha deciso Utente Prova/)).toBeTruthy();
});

test("passata a me mentre lavoro altrove: lo dice l'avviso in ogni pagina", async () => {
  avvia({ urgenze: [urgenza(1, { ...MIA, passed_to_me: true })] });
  expect((await screen.findByRole("alert")).textContent).toContain("1 urgenza passata a te");
  clic("Apri i messaggi urgenti");
  await (await zona()).findByText("In carico a te: ti è stata passata");
});

test("arriva mentre si lavora in un'altra pagina: la striscia compare da sola", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const urgenze: NonNullable<OpzioniHub["urgenze"]> = [];
  const s = avvia({ urgenze });
  await screen.findByRole("button", { name: "Messaggi" });
  await waitFor(() => expect(segnali(s)).toHaveLength(1));
  expect(screen.queryByRole("alert")).toBeNull();
  urgenze.push(urgenza(1));
  await act(() => vi.advanceTimersByTimeAsync(30_000));
  expect((await screen.findByRole("alert")).textContent).toContain("1 urgente da prendere in carico");
  Object.assign(urgenze[0]!, { ...MIA, passed_to_me: true });
  await act(() => vi.advanceTimersByTimeAsync(30_000));
  await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("1 urgenza passata a te"));
});

test("chi può solo leggere non ha pulsanti; senza permesso le urgenze non ci sono e non si richiedono", async () => {
  avvia({ urgenze: [urgenza(1)], urgenzeA: { can_manage: false } });
  await apri(/^Messaggi/);
  const z = await zona();
  await z.findByText("La porta è chiusa");
  expect(z.queryByRole("button", { name: /Prendi|Risolvi|Affida/ })).toBeNull();
  cleanup();
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const no = () => problema(403, "permesso_negato");
  const s = avvia({ forza: { "GET /chat/urgent-cases": [no, no, no], "PUT /admin-presence/self": [no, no], "GET /chat/dashboard": [no, no, no] } });
  await apri(/^Messaggi$/);
  await screen.findByText("Scegli una conversazione per leggerla.");
  expect(screen.queryByRole("region", { name: "Messaggi urgenti" })).toBeNull();
  expect(screen.queryByText("Per le urgenze sei:")).toBeNull();
  await act(() => vi.advanceTimersByTimeAsync(1_000));
  s.hub.chiamate.length = 0;
  await act(() => vi.advanceTimersByTimeAsync(130_000));
  expect(s.hub.chiamate.filter((c) => c.coda.startsWith("/chat/") || c.coda.startsWith("/admin"))).toEqual([]);
});

test("se le urgenze non si leggono si dice, nel menu e nella pagina, e quelle di prima restano", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const forza: NonNullable<OpzioniHub["forza"]> = {};
  const s = avvia({ urgenze: [urgenza(1)], forza });
  await apri(/^Messaggi \(1 urgente\)/);
  const z = await zona();
  await z.findByText("La porta è chiusa");
  forza["GET /chat/urgent-cases"] = [() => problema(503, "servizio_non_disponibile")];
  await act(() => vi.advanceTimersByTimeAsync(10_000));
  expect((await z.findByRole("alert")).textContent).toContain("può essere vecchio");
  expect(z.getByText("La porta è chiusa")).toBeTruthy();
  await screen.findByRole("button", { name: "Messaggi (non aggiornati)" });
  await act(() => vi.advanceTimersByTimeAsync(10_000));
  await waitFor(() => expect(z.queryByRole("alert")).toBeNull());
  // server che non risponde: si dice al giro dopo, e dopo tre attese si riprova
  forza["GET /chat/urgent-cases"] = [() => new Promise<Response>(() => undefined)];
  await act(() => vi.advanceTimersByTimeAsync(20_000));
  expect((await z.findByRole("alert")).textContent).toContain("può essere vecchio");
  s.hub.chiamate.length = 0;
  await act(() => vi.advanceTimersByTimeAsync(20_000));
  await waitFor(() => expect(z.queryByRole("alert")).toBeNull());
});

test("il segnale dell'hub dice da quanto non si usa; tornati si sa subito; «non disponibile» lo decide la persona", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const s = avvia({});
  await apriPagina("mio");
  await screen.findByText("disponibile");
  expect(segnali(s)).toEqual([{ idle_seconds: 0 }]);
  await act(() => vi.advanceTimersByTimeAsync(180_000));
  expect(segnali(s).slice(-1)[0]!["idle_seconds"]).toBeGreaterThanOrEqual(179);
  const quanti = segnali(s).length;
  await act(() => vi.advanceTimersByTimeAsync(10_000));
  fireEvent.keyDown(document.body, { key: "a" });
  await waitFor(() => expect(segnali(s)).toHaveLength(quanti + 1));
  expect(segnali(s).at(-1)).toEqual({ idle_seconds: 0 });
  fireEvent.keyDown(document.body, { key: "a" }); // usarlo di continuo non manda un segnale ogni volta
  clic("Non sono disponibile");
  await screen.findByText("non disponibile");
  expect(segnali(s).at(-1)).toMatchObject({ unavailable: true });
  expect(segnali(s)).toHaveLength(quanti + 2);
  await act(() => vi.advanceTimersByTimeAsync(60_000));
  expect(segnali(s).at(-1)).not.toHaveProperty("unavailable"); // il segnale non cambia la scelta
  expect(screen.getByText("non disponibile")).toBeTruthy();
  vaiA("bozze"); // da ogni altra pagina lo si vede, ma solo quando non si è disponibili
  expect(screen.getByText("non disponibile").closest("[role=status]")).toBeTruthy();
  vaiA("mio");
  clic("Torna disponibile");
  await screen.findByText("disponibile");
});

test("«Non sono disponibile» non confermato: lo si dice finché non è risolto; server muto: non si resta in attesa per sempre", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const forza: NonNullable<OpzioniHub["forza"]> = {};
  avvia({ forza });
  await apriPagina("mio");
  await screen.findByText("disponibile");
  forza["PUT /admin-presence/self"] = [() => problema(503, "servizio_non_disponibile")];
  clic("Non sono disponibile");
  expect((await screen.findByText(/non è confermato/)).getAttribute("role")).toBe("alert");
  await act(() => vi.advanceTimersByTimeAsync(60_000)); // il segnale riuscito dice che è ancora disponibile: l'errore resta
  await screen.findByText("disponibile");
  expect(screen.getByText(/non è confermato/)).toBeTruthy();
  forza["PUT /admin-presence/self"] = [() => new Promise<Response>(() => undefined)];
  clic("Non sono disponibile");
  expect(screen.queryByText(/non è confermato/)).toBeNull();
  await act(() => vi.advanceTimersByTimeAsync(20_000));
  expect((await screen.findByText(/non è confermato/)).getAttribute("role")).toBe("alert");
  clic("Non sono disponibile");
  await screen.findByText("non disponibile");
  expect(screen.queryByText(/non è confermato/)).toBeNull();
  forza["PUT /admin-presence/self"] = [() => new Promise<Response>(() => undefined)];
  await act(() => vi.advanceTimersByTimeAsync(80_000));
  await screen.findByText("non aggiornato, il server non risponde");
});

test("risposta persa: non si dice che non è riuscito; le risolte non lette si riprovano; senza permesso niente zeri", async () => {
  const u = urgenza(1);
  const forza: NonNullable<OpzioniHub["forza"]> = {};
  avvia({ urgenze: [u], forza, riepilogo: { waiting_count: null, in_charge_count: null, mine_count: null, resolved_count: null } });
  await apri(/^Messaggi/);
  const z = await zona();
  await z.findByRole("button", { name: "Prendi in carico" });
  forza[`POST /chat/urgent-cases/${u.id}/claim`] = [() => Promise.reject(new TypeError("rete"))];
  clic("Prendi in carico");
  expect((await z.findByRole("alert")).textContent).toContain("Può essere già riuscito");
  await screen.findByText("Messaggi da leggere");
  expect(screen.queryByText("Urgenze in attesa")).toBeNull();
  await waitFor(() => expect(z.getByRole<HTMLButtonElement>("button", { name: "Prendi in carico" }).disabled).toBe(false));
  forza["GET /chat/urgent-cases"] = [() => problema(503, "servizio_non_disponibile")];
  clic("Mostra quelle risolte");
  await apri("Riprova");
  await z.findByText("Nessuna urgenza risolta negli ultimi 30 giorni.");
});

test("se il server non risponde non si dice «disponibile»", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const forza: NonNullable<OpzioniHub["forza"]> = {};
  avvia({ forza });
  await apriPagina("mio");
  await screen.findByText("disponibile");
  forza["PUT /admin-presence/self"] = [() => Promise.reject(new TypeError("rete"))];
  await act(() => vi.advanceTimersByTimeAsync(60_000));
  await screen.findByText("non aggiornato, il server non risponde");
  expect(screen.queryByText("disponibile")).toBeNull();
});

test("cambiando sede subito dopo «Non sono disponibile» lo stato resta quello della sede di adesso; uscendo non resta nulla a chi entra dopo", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const luogo = (siteId: string, client: ReturnType<typeof creaClient>) => ({ client, tenantId: "t", siteId });
  let rispondi = () => undefined as void;
  const visti: string[] = [];
  const client = creaClient("http://api.prova", async (r) => {
    const { url, method } = r as Request;
    const sede = /sites\/([^/]+)/.exec(url)![1]!;
    if (method !== "PUT") return problema(403, "permesso_negato");
    visti.push(sede);
    const non = ((await (r as Request).json()) as { unavailable?: boolean }).unavailable === true;
    if (non) await new Promise<void>((ok) => { rispondi = ok; });
    return new Response(JSON.stringify({ available: !non, unavailable: non }), { status: 200, headers: { "content-type": "application/json" } });
  });
  const niente = () => undefined;
  const { result, rerender } = renderHook(({ l }) => ({ p: usePresenza(l, niente, niente), u: useUrgenze(l, 30_000, niente) }), { initialProps: { l: luogo("a", client) as Parameters<typeof usePresenza>[0] } });
  await waitFor(() => expect(result.current.p.io?.available).toBe(true));
  void act(() => { void result.current.p.cambia(true); });
  rerender({ l: luogo("b", client) });
  await waitFor(() => expect(visti).toContain("b"));
  await waitFor(() => expect(result.current.p.io?.available).toBe(true));
  await act(async () => { rispondi(); await vi.advanceTimersByTimeAsync(50); });
  expect(result.current.p.io).toEqual({ available: true, unavailable: false });
  rerender({ l: null });
  const altro = creaClient("http://api.prova", async (r) => new Response(JSON.stringify((r as Request).method === "PUT" ? { available: true, unavailable: false } : { items: [], truncated: false }), { status: 200, headers: { "content-type": "application/json" } }));
  rerender({ l: luogo("b", altro) });
  expect(result.current.p.io).toBeNull();
  await waitFor(() => expect(result.current.u.urgenze).not.toBeNull()); // il rifiuto era dell'account di prima
});

test("riepilogo con il server lento: si aspetta la risposta invece di ricominciare", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const forza: NonNullable<OpzioniHub["forza"]> = { "GET /chat/dashboard": [() => new Promise<Response>(() => undefined)] };
  const s = avvia({ forza });
  await apri(/^Messaggi$/);
  await screen.findByText("Caricamento del riepilogo…");
  await act(() => vi.advanceTimersByTimeAsync(5_000));
  expect(s.hub.chiamate.filter((c) => c.coda === "/chat/dashboard")).toHaveLength(1);
  for (let i = 0; i < 5; i += 1) await act(() => vi.advanceTimersByTimeAsync(10_000)); // uno per volta: ogni rilettura deve ridisegnare
  await screen.findByText("Urgenze in attesa"); // abbandonata quella ferma, la nuova arriva
});

test("nella conversazione aperta lo stato segue l'urgenza, anche risolta da un collega", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const u = urgenza(1);
  const m = messaggio(1, "La porta è chiusa", { urgent: { ...u } });
  avvia({ urgenze: [u], chat: [conversazione(1, [m])] });
  await apri(/^Messaggi/);
  await (await zona()).findByText("La porta è chiusa");
  clic("Apri la conversazione");
  const f = within(await screen.findByRole("log"));
  await f.findByText("Urgente. In attesa: nessuno l'ha ancora presa in carico.");
  Object.assign(u, { state: "in_carico", version: 2, assigned_name: COLLEGA.name });
  await act(() => vi.advanceTimersByTimeAsync(10_000));
  await f.findByText("Urgente. In carico a Collega Prova.");
  Object.assign(u, { state: "risolta", version: 3, outcome: "Aperto dalla vicina" });
  m.urgent = { ...u };
  await act(() => vi.advanceTimersByTimeAsync(10_000));
  await f.findByText("Urgente. Risolta da Collega Prova: Aperto dalla vicina");
});

test("il riepilogo dice che cosa aspetta e porta alla conversazione; non misura le persone", async () => {
  const c = conversazione(1, [messaggio(1, "Il citofono non va")]);
  const { messaggi: _m, letti: _l, ...riga } = c;
  avvia({ chat: [c], urgenze: [urgenza(1), urgenza(2, MIA)], riepilogo: { unread_count: 1, unread_conversations: 1, conversations: [{ ...riga, last_sequence: 1, unread_count: 1, last_message: { author_side: "operatore", author_name: "Anna Neri", preview: "Il citofono non va", sent_at: "2026-12-14T08:00:02Z", attachment_count: 0 } }] } });
  await apri(/^Messaggi/);
  const r = within(await screen.findByRole("region", { name: "Riepilogo" }));
  const voci = async () => (await r.findAllByRole("definition")).map((x) => x.textContent);
  expect(await voci()).toEqual(["1", "1 (1 a te)", "0", "1"]);
  fireEvent.click(r.getByRole("button", { name: "Leggi Neri Anna, canale della sede (1)" }));
  await screen.findByRole("heading", { name: "Neri Anna: canale della sede" });
});

test("dal centro avvisi si arriva ai messaggi urgenti", async () => {
  avvia({ avvisi: [avviso(1, { category: "messaggio", code: "urgenza_senza_responsabile", report: null, visits: [] })], urgenze: [urgenza(1, { left_without: true, version: 3 })] });
  await apri(/^Avvisi/);
  await screen.findByText("Messaggio urgente rimasto senza responsabile");
  await apri("Vedi i messaggi urgenti");
  await (await zona()).findByText("In attesa: chi l'aveva in carico non è più disponibile");
});

test("stato sul messaggio: vale l'elenco aperto più nuovo; chi non c'è più è risolta, ma non se l'elenco è parziale o più vecchio", () => {
  const m = messaggio(1, "x", { urgent: urgenza(1) });
  const e = (over: Partial<ElencoUrgenze> = {}): ElencoUrgenze => ({ items: [], truncated: false, waiting_count: 0, mine_count: 0, people: [], can_manage: true, me: { available: true, unavailable: false }, as_of: "2026-12-14T09:00:00Z", ...over });
  expect(statoNelMessaggio(messaggio(1, "x"), e())).toBeNull();
  expect(statoNelMessaggio(m, e({ items: [urgenza(1, MIA)] }))).toBe("Urgente. In carico a te.");
  expect(statoNelMessaggio(m, e())).toBe("Urgente. Risolta.");
  const attesa = "Urgente. In attesa: nessuno l'ha ancora presa in carico.";
  expect(statoNelMessaggio(m, e({ truncated: true }))).toBe(attesa);
  expect(statoNelMessaggio(m, e({ as_of: "2026-12-14T08:00:30Z" }))).toBe(attesa);
  expect(statoNelMessaggio(m, null)).toBe(attesa);
  // chi ha deciso resta scritto anche quando è successo da solo
  expect(passaggio({ kind: "passata_da_sola", from_name: "A", to_name: "B", by_name: null, occurred_at: "2026-12-14T08:00:00Z" }, "Europe/Rome")).toContain("Passata da sola a B: A non era più disponibile");
});
