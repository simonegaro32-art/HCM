// Area Piattaforma (UI-GP-01, W-CFG-001): accesso GP con TOTP, creazione azienda con PDF nel browser, separazione dei
// ticket, errori uniformi. Fetch finto: nessuna rete, nessun dato reale. L07 su browser vero: NOT_RUN.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import App from "../../src/App";
import { creaClient } from "../../src/api/client";
import Radice from "../../src/Radice";
import { creaClienteGp } from "../../src/piattaforma/api";
import Piattaforma from "../../src/piattaforma/Piattaforma";
import { creaServitore, sedeA } from "./servitore";
import { creaServitoreGp, PWD_GP, TEMP_PWD, TOTP_GP, type OpzioniGp } from "./servitoreGp";

const AZIENDA = { id: "88888888-0000-4000-8000-000000000001", code: "AZ-OLD", name: "Azienda Vecchia", status: "attivo" as const, created_at: "2026-12-01T09:00:00+00:00" };
let scaricati: Blob[] = [];
let revocati: string[] = [];

beforeEach(() => {
  scaricati = [];
  revocati = [];
  URL.createObjectURL = vi.fn((b: Blob) => { scaricati.push(b); return `blob:prova/${scaricati.length}`; });
  URL.revokeObjectURL = vi.fn((u: string) => { revocati.push(u); });
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  localStorage.clear();
  sessionStorage.clear();
  window.location.hash = "";
});

const testoPdf = async (b: Blob) => Array.from(new Uint8Array(await b.arrayBuffer()), (x) => String.fromCharCode(x)).join("");
const scrivi = (etichetta: string, valore: string) => fireEvent.change(screen.getByLabelText(etichetta), { target: { value: valore } });

function avvia(o: OpzioniGp = {}) {
  const s = creaServitoreGp(o);
  const cliente = creaClienteGp("http://api.prova", s.fetchFinto);
  const montato = render(<Piattaforma cliente={cliente} />);
  return { ...s, ...montato };
}
async function entra(password = PWD_GP, codice = TOTP_GP, soloPassword = false) {
  await screen.findByRole("button", { name: "Accedi alla piattaforma" });
  scrivi("Nome utente", "gp.prova");
  scrivi("Password", password);
  fireEvent.click(screen.getByRole("button", { name: "Accedi alla piattaforma" }));
  if (soloPassword) return;
  await screen.findByLabelText("Codice di verifica");
  scrivi("Codice di verifica", codice);
  fireEvent.click(screen.getByRole("button", { name: "Verifica codice" }));
}
async function compilaECrea() {
  scrivi("Codice azienda", " AZ-NEW ");
  scrivi("Nome dell'azienda", "Azienda Nuova");
  scrivi("Codice della sede", "S1");
  scrivi("Nome della sede", "Sede Uno");
  scrivi("Nome utente della Direzione", "direzione.rossi");
  scrivi("Nome visualizzato della Direzione", "Mario Rossi");
  fireEvent.click(screen.getByRole("button", { name: "Crea azienda e scarica il PDF" }));
}

test("login GP: nome utente e password, poi TOTP obbligatorio, poi elenco con i soli metadati", async () => {
  const s = avvia({ aziende: [AZIENDA] });
  await entra();
  const riga = await screen.findByRole("row", { name: /AZ-OLD/ });
  expect(within(riga).getByText("Azienda Vecchia")).toBeTruthy();
  expect(within(riga).getByText("Attiva")).toBeTruthy();
  expect(within(riga).getByText("01/12/2026 10:00")).toBeTruthy(); // 09:00 UTC = 10:00 a Roma
  expect(s.chiamate.map((c) => `${c.metodo} ${c.percorso}`)).toEqual([
    "POST /api/v1/platform/auth/login", "POST /api/v1/platform/auth/totp/verify", "GET /api/v1/platform/tenants",
  ]);
  expect(s.chiamate[0]!.corpo).toEqual({ username: "gp.prova", password: PWD_GP }); // nessun codice azienda
  expect(s.chiamate[0]!.autorizzazione).toBeNull();
  expect(s.chiamate[2]!.autorizzazione).toBe("Bearer ticket-gp-1");
  expect(screen.getByText("Gestore Prova")).toBeTruthy();
});

test("password GP errata: messaggio uniforme, nessuna sfida TOTP; TOTP errato: resta alla verifica", async () => {
  const s = avvia();
  await entra("sbagliata", TOTP_GP, true);
  expect((await screen.findByRole("alert")).textContent).toContain("accesso non riuscito");
  expect(s.conteggio("POST", "/api/v1/platform/auth/totp/verify")).toBe(0);
  cleanup();
  const t = avvia();
  await entra(PWD_GP, "000000");
  expect((await screen.findByRole("alert")).textContent).toContain("codice non valido o scaduto");
  expect(t.conteggio("GET", "/api/v1/platform/tenants")).toBe(0);
});

test.each([[429, "troppi tentativi"], [503, "non è disponibile"]])("login GP con stato %i: messaggio chiaro", async (stato, frase) => {
  avvia({ login: stato });
  await entra(PWD_GP, TOTP_GP, true);
  expect((await screen.findByRole("alert")).textContent).toContain(frase);
});

test("elenco vuoto: stato vuoto che dice cosa fare", async () => {
  avvia({ aziende: [] });
  await entra();
  expect(await screen.findByText(/Nessuna azienda attivata/)).toBeTruthy();
});

test("creazione azienda: corpo dal contratto, PDF generato subito nel browser con le credenziali, password a schermo", async () => {
  const s = avvia({ aziende: [AZIENDA] });
  await entra();
  await screen.findByRole("row", { name: /AZ-OLD/ });
  await compilaECrea();
  const riquadro = await screen.findByRole("alertdialog");
  expect(within(riquadro).getByText(TEMP_PWD)).toBeTruthy();
  expect(riquadro.textContent).toContain("si vede solo ora");
  expect(riquadro.textContent).toContain("11/12/2026 14:30 (ora di Roma)");
  expect(s.chiamate.find((c) => c.metodo === "POST" && c.percorso === "/api/v1/platform/tenants")?.corpo).toEqual({
    code: "AZ-NEW", name: "Azienda Nuova",
    first_site: { code: "S1", name: "Sede Uno", timezone: "Europe/Rome" },
    first_director: { username: "direzione.rossi", display_name: "Mario Rossi" },
  });
  expect(scaricati).toHaveLength(1);
  const pdf = await testoPdf(scaricati[0]!);
  expect(scaricati[0]!.type).toBe("application/pdf");
  expect(pdf.startsWith("%PDF-1.4")).toBe(true);
  expect(pdf).toContain("(AZ-NEW) Tj");
  expect(pdf).toContain("(direzione.rossi) Tj");
  expect(pdf).toContain("(Temp\\(Pw\\)\\\\9x) Tj");
  expect(pdf).toContain("(11/12/2026 14:30 \\(ora di Roma\\)) Tj");
  expect(revocati).toEqual(["blob:prova/1"]);
});

test("riscarico del PDF finché il riquadro è aperto: nessuna nuova chiamata di rete; alla chiusura la password sparisce", async () => {
  const s = avvia();
  await entra();
  await screen.findByRole("button", { name: "Crea azienda e scarica il PDF" });
  await compilaECrea();
  await screen.findByRole("alertdialog");
  const prima = s.chiamate.length;
  fireEvent.click(screen.getByRole("button", { name: "Scarica di nuovo il PDF" }));
  expect(scaricati).toHaveLength(2);
  expect(await testoPdf(scaricati[1]!)).toContain("(Temp\\(Pw\\)\\\\9x) Tj");
  expect(s.chiamate.length).toBe(prima);
  fireEvent.click(screen.getByRole("button", { name: "Chiudi e dimentica la password" }));
  expect(screen.queryByRole("alertdialog")).toBeNull();
  expect(document.body.textContent).not.toContain(TEMP_PWD);
});

test("la password temporanea non finisce in localStorage, sessionStorage né cookie", async () => {
  avvia();
  await entra();
  await screen.findByRole("button", { name: "Crea azienda e scarica il PDF" });
  await compilaECrea();
  await screen.findByRole("alertdialog");
  const dump = JSON.stringify({ ...localStorage }) + JSON.stringify({ ...sessionStorage }) + document.cookie;
  expect(dump).not.toContain(TEMP_PWD);
  expect(dump).not.toContain("ticket-gp");
  expect(dump).not.toContain("refresh-gp");
  // Il modulo non conserva i dati dopo la creazione.
  expect((screen.getByLabelText("Codice azienda") as HTMLInputElement).value).toBe("");
});

test("creazione con 409: messaggio uniforme, nessun PDF, nessuna password", async () => {
  avvia({ attiva: 409 });
  await entra();
  await screen.findByRole("button", { name: "Crea azienda e scarica il PDF" });
  await compilaECrea();
  const avviso = await screen.findByRole("alert");
  expect(avviso.textContent).toContain("non è stato possibile creare l'azienda");
  expect(avviso.textContent).not.toMatch(/esiste|già in uso/);
  expect(scaricati).toHaveLength(0);
  expect(screen.queryByRole("alertdialog")).toBeNull();
});

test("rigenerazione: serve il nome utente per il PDF; il PDF contiene la nuova password", async () => {
  const s = avvia({ aziende: [AZIENDA] });
  await entra();
  fireEvent.click(await screen.findByRole("button", { name: "Rigenera credenziale di AZ-OLD" }));
  scrivi("Nome utente da riportare nel PDF", "direzione.bianchi");
  fireEvent.click(screen.getByRole("button", { name: "Rigenera e scarica il PDF" }));
  await screen.findByRole("alertdialog");
  expect(s.conteggio("POST", `/api/v1/platform/tenants/${AZIENDA.id}/initial-credentials`)).toBe(1);
  const pdf = await testoPdf(scaricati[0]!);
  expect(pdf).toContain("(AZ-OLD) Tj");
  expect(pdf).toContain("(direzione.bianchi) Tj");
  expect(pdf).toContain("(Temp\\(Pw\\)\\\\9x) Tj");
});

test("rigenerazione con 409 (la Direzione è già entrata): messaggio chiaro e nessun PDF", async () => {
  avvia({ aziende: [AZIENDA], rigenera: 409 });
  await entra();
  fireEvent.click(await screen.findByRole("button", { name: "Rigenera credenziale di AZ-OLD" }));
  scrivi("Nome utente da riportare nel PDF", "direzione.bianchi");
  fireEvent.click(screen.getByRole("button", { name: "Rigenera e scarica il PDF" }));
  expect((await screen.findByRole("alert")).textContent).toContain("ha già effettuato il primo accesso");
  expect(scaricati).toHaveLength(0);
});

test("401 sull'elenco con rinnovo riuscito: un solo nuovo tentativo col ticket nuovo, si resta nell'area", async () => {
  const s = avvia({ aziende: [AZIENDA], ticketScaduto: true });
  await entra();
  await screen.findByRole("row", { name: /AZ-OLD/ });
  const get = s.chiamate.filter((c) => c.metodo === "GET");
  expect(get.map((c) => c.autorizzazione)).toEqual(["Bearer ticket-scaduto", "Bearer ticket-gp-2"]);
  expect(s.conteggio("POST", "/api/v1/platform/auth/refresh")).toBe(1);
  expect(s.chiamate.find((c) => c.percorso.endsWith("/refresh"))?.corpo).toEqual({ refresh_token: "refresh-gp-1" });
});

test("401 con rinnovo rifiutato: si torna all'accesso con «Sessione scaduta» e nessun dato dell'area", async () => {
  avvia({ aziende: [AZIENDA], ticketScaduto: true, rinnovo: 401 });
  await entra();
  expect((await screen.findByRole("alert")).textContent).toContain("Sessione scaduta");
  expect(screen.getByRole("button", { name: "Accedi alla piattaforma" })).toBeTruthy();
  expect(screen.queryByText("Azienda Vecchia")).toBeNull();
});

test("401 sulla creazione: ritorno all'accesso, nessun PDF", async () => {
  avvia({ attiva: 401, rinnovo: 401 });
  await entra();
  await screen.findByRole("button", { name: "Crea azienda e scarica il PDF" });
  await compilaECrea();
  expect((await screen.findByRole("alert")).textContent).toContain("Sessione scaduta");
  expect(scaricati).toHaveLength(0);
});

test("uscita: logout con il ticket GP, poi accesso; se il server non conferma lo dice", async () => {
  const s = avvia({ logout: 503 });
  await entra();
  await screen.findByRole("button", { name: "Crea azienda e scarica il PDF" });
  fireEvent.click(screen.getByRole("button", { name: "Esci" }));
  expect((await screen.findByRole("alert")).textContent).toContain("Uscita non confermata");
  expect(s.chiamate.find((c) => c.percorso.endsWith("/logout"))?.autorizzazione).toBe("Bearer ticket-gp-1");
});

test("separazione: il ticket GP non va mai alle rotte d'azienda e il ticket d'azienda non va alle rotte GP", async () => {
  const gp = creaServitoreGp({ aziende: [] });
  const az = creaServitore({ sedi: [sedeA], autenticato: true });
  const clienteGp = creaClienteGp("http://api.prova", gp.fetchFinto);
  await clienteGp.accedi("gp.prova", PWD_GP);
  await clienteGp.verificaTotp("sfida-gp", TOTP_GP);
  await clienteGp.elenco();
  render(<App client={creaClient("http://api.prova", az.fetchFinto)} />);
  await screen.findByRole("heading", { name: /Oggi in sede/ });
  expect(az.fetchFinto.mock.calls.every(([i, n]) => !new Request(i as RequestInfo, n).headers.get("authorization"))).toBe(true);
  expect(az.chiamate.some((c) => c.percorso.startsWith("/api/v1/platform/"))).toBe(false);
  expect(gp.chiamate.every((c) => c.percorso.startsWith("/api/v1/platform/"))).toBe(true);
  // Le richieste GP non portano i cookie d'azienda.
  expect(gp.chiamate.every((c) => c.credenziali === "omit")).toBe(true);
});

test("i due accessi hanno stato separato: «#/piattaforma» apre l'accesso GP, non quello d'azienda", async () => {
  window.location.hash = "#/piattaforma";
  render(<Radice />);
  expect(await screen.findByRole("button", { name: "Accedi alla piattaforma" })).toBeTruthy();
  expect(screen.queryByLabelText("Codice azienda")).toBeNull();
});

test("senza hash si apre l'hub d'azienda, con il codice azienda", async () => {
  window.location.hash = "";
  vi.spyOn(globalThis, "fetch").mockImplementation(async () => new Response(JSON.stringify({ type: "x", title: "x", status: 401, code: "x", correlation_id: "c" }), { status: 401, headers: { "Content-Type": "application/json" } }));
  render(<Radice />);
  expect(await screen.findByLabelText("Codice azienda")).toBeTruthy();
  await waitFor(() => expect(screen.queryByText("Verifica dell'accesso…")).toBeNull());
});

// --- Riquadro credenziali: dialogo modale (G-M04) ---

test("riquadro: il focus parte dal titolo, Tab e Maiusc+Tab restano dentro, il resto della pagina è inerte", async () => {
  avvia({ aziende: [AZIENDA] });
  await entra();
  await screen.findByRole("row", { name: /AZ-OLD/ });
  await compilaECrea();
  const riquadro = await screen.findByRole("alertdialog");
  expect(riquadro.getAttribute("aria-modal")).toBe("true");
  const titolo = within(riquadro).getByRole("heading", { name: "Credenziali del primo accesso" });
  expect(document.activeElement).toBe(titolo);
  const scarica = within(riquadro).getByRole("button", { name: "Scarica di nuovo il PDF" });
  const chiudi = within(riquadro).getByRole("button", { name: "Chiudi e dimentica la password" });
  // Maiusc+Tab dal titolo e dal primo pulsante: si salta in fondo; Tab dall'ultimo: si torna al primo.
  fireEvent.keyDown(titolo, { key: "Tab", shiftKey: true });
  expect(document.activeElement).toBe(chiudi);
  fireEvent.keyDown(chiudi, { key: "Tab" });
  expect(document.activeElement).toBe(scarica);
  fireEvent.keyDown(scarica, { key: "Tab", shiftKey: true });
  expect(document.activeElement).toBe(chiudi);
  // Tab fra i due pulsanti resta al browser (nessun intervento): non si blocca il normale ordine.
  scarica.focus();
  const evento = new KeyboardEvent("keydown", { key: "Tab", bubbles: true, cancelable: true });
  scarica.dispatchEvent(evento);
  expect(evento.defaultPrevented).toBe(false);
  // Il resto della pagina non è raggiungibile: intestazione e contenuto fratelli sono inerti.
  expect(document.querySelector("header.intestazione")?.hasAttribute("inert")).toBe(true);
  expect(document.getElementById("gp-crea-azienda")?.closest("form")?.hasAttribute("inert")).toBe(true);
  expect(riquadro.hasAttribute("inert")).toBe(false);
  // Se il focus finisce fuori (es. un clic), rientra nel riquadro.
  document.getElementById("gp-codice")?.focus();
  expect(riquadro.contains(document.activeElement)).toBe(true);
});

test("riquadro: Esc chiude, dimentica la password e riporta il focus al pulsante di creazione", async () => {
  avvia({ aziende: [AZIENDA] });
  await entra();
  await screen.findByRole("row", { name: /AZ-OLD/ });
  const origine = screen.getByRole("button", { name: "Crea azienda e scarica il PDF" });
  scrivi("Codice azienda", "AZ-NEW");
  scrivi("Nome dell'azienda", "Azienda Nuova");
  scrivi("Codice della sede", "S1");
  scrivi("Nome della sede", "Sede Uno");
  scrivi("Nome utente della Direzione", "direzione.rossi");
  scrivi("Nome visualizzato della Direzione", "Mario Rossi");
  origine.focus();
  fireEvent.click(origine);
  const riquadro = await screen.findByRole("alertdialog");
  fireEvent.keyDown(riquadro, { key: "Escape" });
  expect(screen.queryByRole("alertdialog")).toBeNull();
  expect(document.body.textContent).not.toContain(TEMP_PWD);
  expect(document.activeElement).toBe(screen.getByRole("button", { name: "Crea azienda e scarica il PDF" }));
  expect(document.querySelector("[inert]")).toBeNull(); // la pagina torna utilizzabile
});

test("riquadro dopo la rigenerazione: la chiusura (pulsante) riporta il focus al pulsante di riga d'origine", async () => {
  avvia({ aziende: [AZIENDA] });
  await entra();
  fireEvent.click(await screen.findByRole("button", { name: "Rigenera credenziale di AZ-OLD" }));
  scrivi("Nome utente da riportare nel PDF", "direzione.bianchi");
  fireEvent.click(screen.getByRole("button", { name: "Rigenera e scarica il PDF" }));
  await screen.findByRole("alertdialog");
  fireEvent.click(screen.getByRole("button", { name: "Chiudi e dimentica la password" }));
  expect(screen.queryByRole("alertdialog")).toBeNull();
  // Il modulo di rigenerazione è sparito: il focus va al pulsante della riga, non resta sul corpo della pagina.
  expect(document.activeElement).toBe(screen.getByRole("button", { name: "Rigenera credenziale di AZ-OLD" }));
});
