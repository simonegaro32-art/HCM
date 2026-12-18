// Pagina «Pazienti» (W-REQ-001, HCM-09 UI-REQ-01): elenco con ricerca e cursore, creazione con avviso omonimi, modifica con
// If-Match e 412, domicilio nuovo, geocodifica finta (DEC-88), storico in sola lettura, 403/404, privacy (URL, console,
// archivi del browser) e voce di menu. Fetch finto, nessuna rete, dati sintetici inventati.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import App from "../../src/App";
import { creaClient } from "../../src/api/client";
import { ProviderSede, type ContestoSede } from "../../src/contesto/sede";
import Pazienti from "../../src/pagine/Pazienti";
import { creaServitore, json, problema, PWD, sedeA, TENANT } from "./servitore";
import { creaServitorePazienti, type OpzioniPazienti } from "./servitorePazienti";

const consoleSpia = () => (["log", "info", "warn", "error", "debug"] as const).map((m) => vi.spyOn(console, m).mockImplementation(() => undefined));
let spie: ReturnType<typeof consoleSpia> = [];
beforeEach(() => { spie = consoleSpia(); });
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  localStorage.clear();
  sessionStorage.clear();
  window.history.replaceState(null, "", "/");
});


function monta(opz: OpzioniPazienti = {}) {
  const s = creaServitorePazienti(opz);
  const sessioneScaduta = vi.fn();
  const sedeNonValida = vi.fn();
  const suNegato = vi.fn();
  const contesto: ContestoSede = { tenantId: TENANT, accountId: "22222222-2222-4222-8222-222222222222", sede: sedeA, leggiBozza: () => "", scriviBozza: () => undefined, sessioneScaduta, sedeNonValida };
  render(<ProviderSede value={contesto}><Pazienti client={creaClient("http://api.prova", s.fetchFinto)} suNegato={suNegato} /></ProviderSede>);
  return { ...s, suNegato, sessioneScaduta };
}
const clic = (n: string | RegExp) => fireEvent.click(screen.getByRole("button", { name: n }));
const scrivi = (etichetta: string | RegExp, valore: string) => fireEvent.change(screen.getByLabelText(etichetta), { target: { value: valore } });
const riga = async (testo: string) => within((await screen.findByText(testo)).closest("tr") as HTMLElement);
const ultima = (s: { chiamate: { metodo: string; corpo?: Record<string, unknown> | undefined; ifMatch: string | null; query: string; percorso: string }[] }, metodo: string) => s.chiamate.filter((c) => c.metodo === metodo).at(-1)!;
async function apri(s: ReturnType<typeof monta>, cognome: string, nome: string) {
  await screen.findByText(cognome);
  clic(`Apri ${cognome} ${nome}`);
  await screen.findByRole("heading", { name: `Paziente ${cognome} ${nome}` });
  await waitFor(() => expect(s.chiamate.some((c) => c.percorso.endsWith("/addresses") && c.metodo === "GET")).toBe(true));
  await screen.findByText(/Storico del domicilio/);
}

test("elenco: cognome, nome e telefono; nessuno stato attivo/inattivo e nessun archivio; nessun dato in console", async () => {
  const s = monta();
  const r = await riga("Bianchi");
  expect(r.getByText("Giulia")).toBeTruthy();
  expect(r.getByText("3331112222")).toBeTruthy();
  expect(screen.getByText(/aggiornato alle 10:00/)).toBeTruthy();
  expect(screen.queryByText(/attivo|archivi(o|a)/i, { selector: "th, label, option, button" })).toBeNull();
  expect(screen.queryByLabelText("Stato")).toBeNull();
  expect(s.chiamate.map((c) => c.query)).toEqual(["?limit=50"]);
  for (const sp of spie) expect(sp).not.toHaveBeenCalled();
});

test("ricerca: le parole vanno al server, non nell'URL della pagina; piu di 5 parole non partono", async () => {
  const s = monta();
  await screen.findByText("Bianchi");
  scrivi(/Cerca per nome/, "bianchi 333");
  clic("Cerca");
  await waitFor(() => expect(screen.queryByText("Verdi")).toBeNull());
  expect(screen.getByText("Bianchi")).toBeTruthy();
  expect(new URLSearchParams(ultima(s, "GET").query).get("q")).toBe("bianchi 333");
  expect(window.location.search).toBe("");
  expect(window.location.href).not.toMatch(/bianchi/i);
  expect(JSON.stringify({ ...localStorage, ...sessionStorage })).not.toMatch(/bianchi/i);
  const n = s.chiamate.length;
  scrivi(/Cerca per nome/, "a b c d e f");
  clic("Cerca");
  expect(screen.getByText("Attenzione: scrivi al massimo 5 parole.")).toBeTruthy();
  expect(s.chiamate.length).toBe(n);
  scrivi(/Cerca per nome/, "zzzz");
  clic("Cerca");
  expect(await screen.findByText(/Nessun paziente corrisponde alla ricerca/)).toBeTruthy();
  clic("Togli la ricerca");
  await screen.findByText("Bianchi");
});

test("paginazione a cursore: mostra altri senza duplicare", async () => {
  const s = monta({ pagina: 2 });
  await screen.findByText("Bianchi");
  expect(screen.queryByText("Verdi")).toBeNull();
  clic("Mostra altri pazienti");
  await screen.findByText("Verdi");
  expect(screen.getAllByRole("row")).toHaveLength(4);
  expect(new URLSearchParams(ultima(s, "GET").query).get("cursor")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Mostra altri pazienti" })).toBeNull();
});

test("stato vuoto: dice cosa fare", async () => {
  monta({ vuoto: true });
  expect(await screen.findByText(/Non c'è ancora nessun paziente in questa sede/)).toBeTruthy();
});

test("403 sull'elenco: la pagina si chiude e l'hub nasconde la voce", async () => {
  const s = monta({ senzaPermesso: true });
  expect(await screen.findByText(/non consente di vedere i pazienti/)).toBeTruthy();
  expect(s.suNegato).toHaveBeenCalledTimes(1);
  expect(screen.queryByRole("button", { name: "Nuovo paziente" })).toBeNull();
});

test("creazione: solo i tre campi obbligatori, nessun campo clinico; errori sul campo senza chiamare il server", async () => {
  const s = monta();
  await screen.findByText("Bianchi");
  clic("Nuovo paziente");
  expect(await screen.findByRole("heading", { name: "Nuovo paziente" })).toBeTruthy();
  for (const vietato of [/codice fiscale/i, /nascita/i, /email/i, /diagnosi/i]) expect(screen.queryByLabelText(vietato)).toBeNull();
  clic("Crea paziente");
  expect(screen.getByRole("alert").textContent).toContain("controlla i campi segnalati");
  expect(screen.getByLabelText("Nome").getAttribute("aria-invalid")).toBe("true");
  expect(screen.getByText("Errore: Scrivi il nome.")).toBeTruthy();
  expect(s.chiamate.filter((c) => c.metodo === "POST")).toHaveLength(0);
  scrivi("Nome", "Luca");
  scrivi("Cognome", "Gialli");
  scrivi("Telefono", "3339998888");
  clic("Crea paziente");
  await screen.findByRole("heading", { name: "Paziente Gialli Luca" });
  expect(ultima(s, "POST").corpo).toEqual({ first_name: "Luca", last_name: "Gialli", phone: "3339998888" });
  expect(screen.getByText("Fatto: paziente creato.")).toBeTruthy();
  expect(screen.queryByText(/Esiste già un paziente con lo stesso nome/)).toBeNull();
});

test("creazione di un omonimo: avviso non bloccante, il paziente resta separato", async () => {
  const s = monta();
  await screen.findByText("Bianchi");
  clic("Nuovo paziente");
  await screen.findByRole("heading", { name: "Nuovo paziente" });
  scrivi("Nome", "giulia");
  scrivi("Cognome", "BIANCHI");
  scrivi("Telefono", "3330001111");
  clic("Crea paziente");
  await screen.findByRole("heading", { name: "Paziente BIANCHI giulia" });
  expect(screen.getByText(/Esiste già un paziente con lo stesso nome in questa sede/)).toBeTruthy();
  expect(s.pazienti).toHaveLength(4);
  expect(screen.getByRole("button", { name: "Salva anagrafica" })).toBeTruthy();
});

test("creazione con domicilio: coordinate a mano con qualita manuale e campi facoltativi nulli", async () => {
  const s = monta();
  await screen.findByText("Bianchi");
  clic("Nuovo paziente");
  await screen.findByRole("heading", { name: "Nuovo paziente" });
  scrivi("Nome", "Luca");
  scrivi("Cognome", "Gialli");
  scrivi("Telefono", "3339998888");
  fireEvent.click(screen.getByLabelText(/Aggiungi il domicilio/));
  scrivi(/^Via/, "Via Prova");
  scrivi(/^Civico/, "7");
  scrivi(/^Città/, "Cittaprova");
  scrivi("Coordinata est (facoltativo)", "100,5");
  scrivi("Coordinata nord (facoltativo)", "10.25");
  scrivi(/^Note d'accesso/, "Citofono guasto, bussare");
  expect(screen.getByText(/Niente dati clinici/)).toBeTruthy();
  clic("Crea paziente");
  await screen.findByRole("heading", { name: "Paziente Gialli Luca" });
  expect(ultima(s, "POST").corpo).toEqual({
    first_name: "Luca", last_name: "Gialli", phone: "3339998888",
    address: { street: "Via Prova", civic: "7", city: "Cittaprova", postal_code: null, coordinates: { east: 100.5, north: 10.25 }, geocode_quality: "manuale", contact_name: null, contact_phone: null, floor: null, lift: null, parking: null, intercom: null, access_notes: "Citofono guasto, bussare" },
  });
});

test("modifica dell'anagrafica: If-Match con la versione letta e messaggio solo dopo la risposta", async () => {
  const s = monta();
  await apri(s, "Bianchi", "Giulia");
  scrivi("Telefono", "3335556666");
  clic("Salva anagrafica");
  expect(screen.queryByText(/Fatto: anagrafica salvata/)).toBeNull();
  await screen.findByText("Fatto: anagrafica salvata.");
  const p = ultima(s, "PATCH");
  expect(p.ifMatch).toBe('"2"');
  expect(p.corpo).toEqual({ first_name: "Giulia", last_name: "Bianchi", phone: "3335556666" });
  expect((screen.getByLabelText("Telefono") as HTMLInputElement).value).toBe("3335556666");
  // La versione e avanzata: il salvataggio successivo usa la nuova.
  scrivi("Telefono", "3335557777");
  clic("Salva anagrafica");
  await waitFor(() => expect(s.chiamate.filter((c) => c.metodo === "PATCH")).toHaveLength(2));
  expect(ultima(s, "PATCH").ifMatch).toBe('"3"');
});

test("anagrafica poi domicilio: la versione viene dalla risposta, anche con lo storico ancora in lettura, e il domicilio non salvato resta", async () => {
  const s = monta();
  await apri(s, "Bianchi", "Giulia");
  const originale = s.fetchFinto.getMockImplementation()!;
  let sblocca: () => void = () => undefined;
  const attesa = new Promise<void>((r) => { sblocca = r; });
  s.fetchFinto.mockImplementation(async (url: RequestInfo | URL, init?: RequestInit) => {
    const richiesta = url instanceof Request ? url : null;
    const indirizzo = richiesta ? richiesta.url : String(url);
    const metodo = richiesta ? richiesta.method : (init?.method ?? "GET");
    if (new URL(indirizzo).pathname.endsWith("/addresses") && metodo === "GET") await attesa;
    return originale(url, init);
  });
  scrivi(/^Via/, "Via Non Salvata");
  scrivi("Telefono", "3335556666");
  clic("Salva anagrafica");
  await screen.findByText("Fatto: anagrafica salvata.");
  // lo storico non e ancora arrivato: i pulsanti restano disattivati, nessun invio con una versione vecchia
  const inCorso = screen.getAllByRole("button", { name: "Salvataggio in corso…" }) as HTMLButtonElement[];
  expect(inCorso).toHaveLength(2);
  expect(inCorso.every((b) => b.disabled)).toBe(true);
  expect((screen.getByLabelText(/^Via/) as HTMLInputElement).value).toBe("Via Non Salvata");
  sblocca();
  await waitFor(() => expect((screen.getByRole("button", { name: "Salva domicilio" }) as HTMLButtonElement).disabled).toBe(false));
  expect((screen.getByLabelText(/^Via/) as HTMLInputElement).value).toBe("Via Non Salvata");
  clic("Salva domicilio");
  await screen.findByText(/Fatto: domicilio salvato/);
  const ultimaPatch = ultima(s, "PATCH");
  expect(ultimaPatch.ifMatch).toBe('"3"');
  expect((ultimaPatch.corpo?.["address"] as Record<string, unknown>)["street"]).toBe("Via Non Salvata");
});

test("412: «qualcuno ha modificato il paziente nel frattempo» e i dati si ricaricano", async () => {
  const s = monta();
  await apri(s, "Bianchi", "Giulia");
  s.pazienti[0]!.version = 5; // un'altra persona ha salvato nel frattempo
  s.pazienti[0]!.phone = "3330000000";
  scrivi("Telefono", "3335556666");
  clic("Salva anagrafica");
  expect((await screen.findByRole("alert")).textContent).toContain("qualcuno ha modificato il paziente nel frattempo");
  await waitFor(() => expect((screen.getByLabelText("Telefono") as HTMLInputElement).value).toBe("3330000000"));
  expect(screen.queryByText(/Fatto:/)).toBeNull();
  clic("Salva anagrafica");
  await screen.findByText("Fatto: anagrafica salvata.");
  expect(ultima(s, "PATCH").ifMatch).toBe('"5"');
});

test("422 dal server: l'errore compare sul campo, senza riportare il valore", async () => {
  const s = monta();
  await apri(s, "Bianchi", "Giulia");
  scrivi("Nome", "   x");
  s.pazienti[0]!.first_name = "Giulia";
  s.fetchFinto.mockImplementationOnce(async () => json(422, { type: "x", title: "x", status: 422, code: "richiesta_non_valida", field_errors: [{ field: "body.first_name", code: "valore_non_valido" }] }));
  clic("Salva anagrafica");
  await waitFor(() => expect(screen.getByLabelText("Nome").getAttribute("aria-invalid")).toBe("true"));
  const campo = screen.getByLabelText("Nome");
  const errore = document.getElementById(campo.getAttribute("aria-describedby")!)!;
  expect(errore.textContent).toBe("Errore: Il nome è obbligatorio (fino a 100 caratteri).");
  expect(screen.getByRole("alert").textContent).toBe("Errore: Il nome è obbligatorio (fino a 100 caratteri).");
});

test("domicilio nuovo: il corrente passa nello storico e la versione del paziente avanza", async () => {
  const s = monta();
  await apri(s, "Bianchi", "Giulia");
  const via = screen.getByLabelText(/^Via/) as HTMLInputElement;
  expect(via.value).toBe("Via Nuova");
  fireEvent.change(via, { target: { value: "Via Ancora Nuova" } });
  scrivi("Parcheggio (facoltativo)", "Cortile");
  clic("Salva domicilio");
  await screen.findByText(/domicilio salvato \(il precedente resta nello storico\)/);
  const p = ultima(s, "PATCH");
  expect(p.ifMatch).toBe('"2"');
  const a = p.corpo!["address"] as Record<string, unknown>;
  expect(a).toMatchObject({ street: "Via Ancora Nuova", civic: "5", parking: "Cortile", lift: true, intercom: "Rossi", access_notes: "Suonare due volte", geocode_quality: "manuale" });
  expect(Object.keys(p.corpo!)).toEqual(["address"]);
  const tab = within(await screen.findByRole("table", { name: /Versioni del domicilio/ }));
  expect(tab.getAllByRole("row")).toHaveLength(4); // intestazione + 3 versioni
});

test("paziente senza domicilio: lo si aggiunge dal dettaglio", async () => {
  const s = monta();
  await apri(s, "Verdi", "Marco");
  expect(screen.getByText(/Nessun domicilio registrato/)).toBeTruthy();
  expect(screen.getByText("Nessun domicilio nello storico.")).toBeTruthy();
  scrivi(/^Via/, "Via Prova");
  scrivi(/^Civico/, "1");
  scrivi(/^Città/, "Cittaprova");
  clic("Salva domicilio");
  await screen.findByText("Fatto: domicilio salvato.");
  expect(ultima(s, "PATCH").ifMatch).toBe('"1"');
  expect(await screen.findByText("Attuale")).toBeTruthy();
});

test("domicilio: i campi obbligatori mancanti si segnalano sul campo e non partono", async () => {
  const s = monta();
  await apri(s, "Verdi", "Marco");
  scrivi(/^Via/, "Via Prova");
  scrivi("Coordinata est (facoltativo)", "200");
  clic("Salva domicilio");
  expect(screen.getByText("Errore: Scrivi il civico.")).toBeTruthy();
  expect(screen.getByText("Errore: Servono entrambe le coordinate, est e nord, oppure nessuna.")).toBeTruthy();
  expect(s.chiamate.filter((c) => c.metodo === "PATCH")).toHaveLength(0);
});

test("geocodifica finta: candidati dichiarati stima di prova, se ne sceglie uno; poi la modifica a mano torna «manuale»", async () => {
  const s = monta();
  await apri(s, "Verdi", "Marco");
  clic("Cerca le coordinate (prova)");
  expect(screen.getByText(/per cercare le coordinate scrivi prima via, civico e città/)).toBeTruthy();
  expect(s.chiamate.filter((c) => c.percorso.endsWith("/geocode"))).toHaveLength(0);
  scrivi(/^Via/, "Via Prova");
  scrivi(/^Civico/, "9");
  scrivi(/^Città/, "Cittaprova");
  clic("Cerca le coordinate (prova)");
  const gruppo = within(await screen.findByRole("group", { name: "Candidati della geocodifica di prova" }));
  expect(gruppo.getByText(/Stima di prova: i candidati sono dati sintetici/)).toBeTruthy();
  expect(gruppo.getAllByText(/\(stima di prova\)/)).toHaveLength(2);
  expect(ultima(s, "POST").corpo).toEqual({ street: "Via Prova", civic: "9", city: "Cittaprova" });
  fireEvent.click(gruppo.getByRole("button", { name: "Usa il candidato 1" }));
  expect((screen.getByLabelText("Coordinata est (facoltativo)") as HTMLInputElement).value).toBe("100.25");
  expect((screen.getByLabelText("Qualità delle coordinate") as HTMLSelectElement).value).toBe("alta");
  clic("Salva domicilio");
  await screen.findByText("Fatto: domicilio salvato.");
  expect((ultima(s, "PATCH").corpo!["address"] as Record<string, unknown>)["geocode_quality"]).toBe("alta");
  expect(await screen.findByText(/est 100.25, nord 10.75 \(Stima alta\)/)).toBeTruthy();
  // Coordinate scritte a mano dopo una stima: la qualita torna «manuale».
  scrivi("Coordinata nord (facoltativo)", "10.5");
  expect((screen.getByLabelText("Qualità delle coordinate") as HTMLSelectElement).value).toBe("manuale");
});

test("storico del domicilio: sola lettura, dalla piu recente, con attuale e precedente", async () => {
  const s = monta();
  await apri(s, "Bianchi", "Giulia");
  const tab = within(screen.getByRole("table", { name: /Versioni del domicilio, dalla più recente/ }));
  const righe = tab.getAllByRole("row").slice(1);
  expect(righe).toHaveLength(2);
  expect(within(righe[0]!).getByText(/Via Nuova 5, Cittaprova/)).toBeTruthy();
  expect(within(righe[0]!).getByText("Attuale")).toBeTruthy();
  expect(within(righe[1]!).getByText(/Via Vecchia 5/)).toBeTruthy();
  expect(within(righe[1]!).getByText("Precedente")).toBeTruthy();
  expect(within(righe[1]!).getByText(/est 100.5, nord 10.5 \(Inserita a mano\)/)).toBeTruthy();
  expect(tab.queryAllByRole("button")).toHaveLength(0);
  expect(tab.queryAllByRole("textbox")).toHaveLength(0);
});

test("404 uniforme: «paziente non trovato», senza nome o dati nel messaggio", async () => {
  const s = monta();
  await screen.findByText("Bianchi");
  s.fetchFinto.mockImplementation(async () => problema(404, "paziente_non_disponibile"));
  clic("Apri Bianchi Giulia");
  const msg = await screen.findByText(/paziente non trovato/);
  expect(msg.textContent).toBe("Errore: paziente non trovato. Torna all'elenco e controlla.");
  clic("Torna all'elenco");
  expect(s.suNegato).not.toHaveBeenCalled();
  expect(screen.queryByText(/Bianchi|Giulia/, { selector: "[role=alert], .messaggio" })).toBeNull();
});

test("server non raggiungibile: nessun «salvato» e messaggio generico senza dati personali", async () => {
  const s = monta();
  await apri(s, "Bianchi", "Giulia");
  s.fetchFinto.mockImplementationOnce(async () => { throw new TypeError("rete"); });
  clic("Salva anagrafica");
  const msg = await screen.findByText(/server non raggiungibile/);
  expect(msg.textContent).not.toMatch(/Bianchi|Giulia|333/);
  expect(screen.queryByText(/Fatto:/)).toBeNull();
  for (const sp of spie) expect(sp).not.toHaveBeenCalled();
});

// --- Voce di menu dell'hub ---

async function entra(ruolo: "D" | "O") {
  const s = creaServitore({ sedi: [sedeA], ruolo });
  render(<App client={creaClient("http://api.prova", s.fetchFinto)} />);
  await screen.findByRole("button", { name: "Accedi" });
  fireEvent.change(screen.getByLabelText("Codice azienda"), { target: { value: "AZ1" } });
  fireEvent.change(screen.getByLabelText("Nome utente"), { target: { value: "utente.prova" } });
  fireEvent.change(screen.getByLabelText("Password"), { target: { value: PWD } });
  clic("Accedi");
  await screen.findByRole("button", { name: "Il mio account" });
}

test("menu: la Direzione vede «Pazienti», l'Operatore no", async () => {
  await entra("D");
  expect(screen.getByRole("button", { name: "Pazienti" })).toBeTruthy();
  cleanup();
  await entra("O");
  expect(screen.queryByRole("button", { name: "Pazienti" })).toBeNull();
});
