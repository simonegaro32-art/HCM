// Pagina «Cataloghi» (W-CFG-007, UI-CFG-04): schede, sola lettura, conferma con dipendenze, revisioni, conversione
// minuti/secondi, 412/409/422/428/403/rete. Fetch finto, nessuna rete: ogni esito viene dalla risposta finta.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { components } from "@hcm/api-types";
import { afterEach, expect, test, vi } from "vitest";
import App from "../../src/App";
import { creaClient } from "../../src/api/client";
import { minutiInSecondi, secondiInMinutiCampo, secondiInParole } from "../../src/cataloghi/tempo";
import Cataloghi from "../../src/pagine/Cataloghi";
import { creaServitoreCataloghi, ID, type OpzioniCataloghi } from "./servitoreCataloghi";
import { avviaGestione } from "./servitoreGestione";
import { problema, PWD, sedeA, TENANT } from "./servitore";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

type Profilo = components["schemas"]["ProfiloPubblico"];
const profilo = (role: string): Profilo => ({
  account_id: "22222222-2222-4222-8222-222222222222", role, display_name: "Utente Prova", site_ids: [sedeA.id], session_id: null,
  tenant_id: TENANT, tenant_name: "Azienda Prova", sites: [sedeA], context_site_id: sedeA.id, totp_active: false, recovery_email_verified: false,
});

function monta(role = "direzione", opz: OpzioniCataloghi = {}) {
  const s = creaServitoreCataloghi(opz);
  const sessioneScaduta = vi.fn();
  const client = creaClient("http://api.prova", s.fetchFinto);
  render(<Cataloghi client={client} profilo={profilo(role)} sessioneScaduta={sessioneScaduta} fuso="Europe/Rome" />);
  return { ...s, sessioneScaduta };
}
const clic = (n: string | RegExp) => fireEvent.click(screen.getByRole("button", { name: n }));
const scrivi = (etichetta: string | RegExp, valore: string) => fireEvent.change(screen.getByLabelText(etichetta), { target: { value: valore } });
const riga = async (testo: string) => within((await screen.findByText(testo)).closest("tr") as HTMLElement);

// --- Conversione minuti <-> secondi ---

test("conversione: minuti scritti dall'utente diventano secondi interi dell'API e viceversa", () => {
  expect(minutiInSecondi("45")).toEqual({ secondi: 2700 });
  expect(minutiInSecondi(" 1,5 ")).toEqual({ secondi: 90 });
  expect(minutiInSecondi("0.25")).toEqual({ secondi: 15 });
  expect(minutiInSecondi("1440")).toEqual({ secondi: 86400 });
  for (const male of ["", "abc", "-5", "1e3", "1441", "0", "0,00", "12345"]) expect("errore" in minutiInSecondi(male), male).toBe(true);
  expect(secondiInMinutiCampo(2700)).toBe("45");
  expect(secondiInMinutiCampo(90)).toBe("1,5");
  expect(minutiInSecondi(secondiInMinutiCampo(95))).toEqual({ secondi: 95 });
  expect(secondiInParole(2700)).toBe("45 min");
  expect(secondiInParole(90)).toBe("1 min 30 s");
  expect(secondiInParole(20)).toBe("20 s");
});

// --- Elenchi e stati ---

test("qualifiche: codice, nome, stato e «usato da»; lettura senza chiamate di scrittura", async () => {
  const s = monta();
  const inf = await riga("INF");
  expect(inf.getByText("Infermiere")).toBeTruthy();
  expect(inf.getByText("Attivo")).toBeTruthy();
  expect(inf.getByText("Medicazione (MED)")).toBeTruthy();
  const oss = await riga("OSS");
  expect(oss.getByText("Nessuna prestazione")).toBeTruthy();
  expect(s.chiamate.every((c) => c.metodo === "GET")).toBe(true);
});

test("schede: Tipi di dotazione mostra anche i disattivati; Prestazioni mostra la revisione in uso", async () => {
  monta();
  await screen.findByText("INF");
  clic("Tipi di dotazione");
  const sol = await riga("SOL");
  expect(sol.getByText("Disattivato")).toBeTruthy();
  expect(sol.getByRole("button", { name: "Riattiva Sollevatore" })).toBeTruthy();
  clic("Prestazioni");
  const med = await riga("MED");
  expect(med.getByText(/30 min; ruoli: 1 × Infermiere/)).toBeTruthy();
});

test("stato vuoto: dice cosa fare (Direzione) o chi aggiunge (sola lettura); nessuna bozza d'esempio", async () => {
  monta("direzione", { vuoto: true });
  expect(await screen.findByText(/Non c'è ancora nessuna qualifica\. Usa il modulo/)).toBeTruthy();
  expect(screen.queryByText(/esempio/i)).toBeNull();
  cleanup();
  monta("amministrativo", { vuoto: true }); // DEC-67: anche l'Amministrativo (con delega su tutte le sedi) scrive
  expect(await screen.findByText(/Non c'è ancora nessuna qualifica\. Usa il modulo/)).toBeTruthy();
});

test("errore di caricamento: messaggio chiaro, senza codici tecnici", async () => {
  monta("direzione", { forza: { [`GET /api/v1/tenants/${TENANT}/qualifications`]: () => problema(503, "x") } });
  expect((await screen.findByRole("alert")).textContent).toContain("Risposta inattesa del server");
});

test("rete assente al caricamento", async () => {
  const fetchRotto = vi.fn(async () => { throw new TypeError("rete"); });
  render(<Cataloghi client={creaClient("http://api.prova", fetchRotto as unknown as typeof fetch)} profilo={profilo("direzione")} sessioneScaduta={() => {}} />);
  expect((await screen.findByRole("alert")).textContent).toContain("Server non raggiungibile");
});

// --- Permessi ---

test("Amministrativo senza delega su tutte le sedi: 403 alla scrittura, sola lettura, storico e dettaglio sì", async () => {
  const s = monta("amministrativo", { forza: { [`POST /api/v1/tenants/${TENANT}/qualifications`]: () => problema(403, "permesso_negato") } });
  await riga("INF");
  expect(screen.queryByText(/Sola lettura/)).toBeNull();
  scrivi("Codice", "LOG");
  scrivi("Nome", "Logopedista");
  clic("Aggiungi qualifica");
  await waitFor(() => expect(screen.getByText(/Sola lettura/)).toBeTruthy());
  for (const n of [/^Rinomina/, /^Disattiva/, /^Riattiva/, /^Aggiungi/]) expect(screen.queryByRole("button", { name: n })).toBeNull();
  expect(screen.queryByLabelText("Codice")).toBeNull();
  expect(screen.getByRole("button", { name: "Storico di Infermiere" })).toBeTruthy();
  clic("Prestazioni");
  await riga("MED");
  for (const n of [/^Modifica/, /^Rinomina/, /^Disattiva/, /^Aggiungi/]) expect(screen.queryByRole("button", { name: n })).toBeNull();
  expect(screen.getByRole("button", { name: "Dettaglio di Medicazione" })).toBeTruthy();
  expect(s.voci.qualifications.length).toBe(2);
});

test("Direzione con mandato parziale: il server risponde 403 alla scrittura e la pagina passa in sola lettura", async () => {
  const s = monta("direzione", { forza: { [`POST /api/v1/tenants/${TENANT}/qualifications`]: () => problema(403, "ruolo_non_ammesso") } });
  await riga("INF");
  expect(screen.queryByText(/Sola lettura/)).toBeNull();
  scrivi("Codice", "LOG");
  scrivi("Nome", "Logopedista");
  clic("Aggiungi qualifica");
  await waitFor(() => expect(screen.getByText(/non consente questa modifica/)).toBeTruthy());
  expect(screen.getByText(/Sola lettura/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: /^Rinomina/ })).toBeNull();
  expect(s.voci.qualifications.length).toBe(2);
});

test("menu: Direzione e Amministrativo vedono «Cataloghi», l'Operatore no", async () => {
  async function entra(ruolo: "D" | "A" | "O") {
    const s = avviaGestione({ sedi: [sedeA], ruolo });
    render(<App client={s.client} />);
    await screen.findByRole("button", { name: "Accedi" });
    scrivi("Codice azienda", "AZ1");
    scrivi("Nome utente", "utente.prova");
    scrivi("Password", PWD);
    clic("Accedi");
    await screen.findByRole("button", { name: "Il mio account" });
  }
  await entra("D");
  expect(screen.getByRole("button", { name: "Cataloghi" })).toBeTruthy();
  cleanup();
  await entra("A");
  expect(screen.getByRole("button", { name: "Cataloghi" })).toBeTruthy();
  cleanup();
  await entra("O");
  expect(screen.queryByRole("button", { name: "Cataloghi" })).toBeNull();
});

// --- Aggiungi, rinomina, disattiva, riattiva ---

test("aggiungi: validazione locale del codice, poi POST e riga solo dopo la risposta", async () => {
  const s = monta();
  await riga("INF");
  scrivi("Codice", "non valido!");
  scrivi("Nome", "Fisioterapista");
  clic("Aggiungi qualifica");
  expect(screen.getByText(/Il codice deve avere da 1 a 32 caratteri/)).toBeTruthy();
  expect(s.chiamateA("POST", "/qualifications").length).toBe(0);
  scrivi("Codice", "FKT");
  clic("Aggiungi qualifica");
  expect(await screen.findByText("Fisioterapista")).toBeTruthy();
  expect(s.chiamateA("POST", "/qualifications")[0]?.corpo).toEqual({ code: "FKT", label: "Fisioterapista" });
  expect(screen.getByText("Aggiunta: Fisioterapista (FKT).")).toBeTruthy();
});

test("aggiungi: codice già usato (409) dà un messaggio chiaro", async () => {
  monta();
  await riga("INF");
  scrivi("Codice", "inf");
  scrivi("Nome", "Altro");
  clic("Aggiungi qualifica");
  expect((await screen.findByRole("alert")).textContent).toContain("Questo codice è già usato");
});

test("rinomina: If-Match con la versione, codice non modificabile, il vecchio nome nello storico", async () => {
  const s = monta();
  await riga("OSS");
  clic("Rinomina Operatore socio-sanitario");
  const pannello = within(screen.getByRole("form", { name: /Rinomina di/ }));
  expect(pannello.queryByLabelText("Codice")).toBeNull(); // nel pannello il codice e solo testo, non un campo
  expect(pannello.getByText("OSS")).toBeTruthy();
  scrivi("Nuovo nome", "Operatore sociosanitario");
  clic("Salva il nuovo nome");
  expect(await screen.findByText("Operatore sociosanitario")).toBeTruthy();
  const p = s.chiamate.find((c) => c.metodo === "PATCH")!;
  expect(p.ifMatch).toBe('"1"');
  expect(p.corpo).toEqual({ label: "Operatore sociosanitario" });
  clic("Storico di Operatore sociosanitario");
  const st = await screen.findByRole("group", { name: /Storico di/ });
  expect(await within(st).findByText("Operatore socio-sanitario")).toBeTruthy(); // nome prima
  expect(within(st).getByText("Rinominato")).toBeTruthy();
});

test("disattiva un elemento in uso: mostra le prestazioni che lo usano e chiede conferma; nessuna chiamata prima", async () => {
  const s = monta();
  await riga("INF");
  clic("Disattiva Infermiere");
  const conferma = screen.getByRole("group", { name: /Conferma della disattivazione/ });
  expect(within(conferma).getByText(/richiesta da 1 prestazione/)).toBeTruthy();
  expect(within(conferma).getByRole("list", { name: "Prestazioni che la richiedono" }).textContent).toContain("Medicazione (MED)");
  expect(s.chiamateA("PATCH", "").length).toBe(0);
  fireEvent.click(within(conferma).getByRole("button", { name: "Conferma la disattivazione" }));
  const inf = await riga("INF");
  await waitFor(() => expect(inf.getByText("Disattivato")).toBeTruthy());
  expect(s.chiamate.find((c) => c.metodo === "PATCH")?.corpo).toEqual({ active: false });
  expect(screen.getByText(/Resta richiesta da 1 prestazioni/)).toBeTruthy();
});

test("disattiva un elemento non in uso e poi riattiva", async () => {
  monta();
  await riga("OSS");
  clic("Disattiva Operatore socio-sanitario");
  expect(screen.getByText(/Nessuna prestazione la richiede/)).toBeTruthy();
  clic("Conferma la disattivazione");
  await waitFor(async () => expect((await riga("OSS")).getByText("Disattivato")).toBeTruthy());
  clic("Riattiva Operatore socio-sanitario");
  await waitFor(async () => expect((await riga("OSS")).getByText("Attivo")).toBeTruthy());
});

test("412: i dati vengono ricaricati e l'utente è avvisato; 428: stesso trattamento", async () => {
  const s = monta();
  await riga("OSS");
  s.stato.versioneCambiata = true;
  clic("Disattiva Operatore socio-sanitario");
  clic("Conferma la disattivazione");
  expect((await screen.findByRole("alert")).textContent).toContain("Qualcun altro ha cambiato questo elemento");
  expect(s.chiamateA("GET", "/qualifications").length).toBeGreaterThanOrEqual(2); // ricaricato
  expect(screen.queryByRole("group", { name: /Conferma/ })).toBeNull();
  cleanup();
  monta("direzione", { forza: { [`PATCH /api/v1/tenants/${TENANT}/qualifications/${ID.oss}`]: () => problema(428, "if_match_mancante") } });
  await riga("OSS");
  clic("Disattiva Operatore socio-sanitario");
  clic("Conferma la disattivazione");
  expect((await screen.findByRole("alert")).textContent).toContain("Qualcun altro ha cambiato");
});

test("401 in scrittura: la pagina chiede di uscire; rete assente: nessuna conferma di salvataggio", async () => {
  const a = monta("direzione", { forza: { [`PATCH /api/v1/tenants/${TENANT}/qualifications/${ID.oss}`]: () => problema(401, "non_autenticato") } });
  await riga("OSS");
  clic("Disattiva Operatore socio-sanitario");
  clic("Conferma la disattivazione");
  await waitFor(() => expect(a.sessioneScaduta).toHaveBeenCalled());
  cleanup();
  const b = creaServitoreCataloghi();
  let giu = false;
  const fetchRete = vi.fn(async (i: RequestInfo | URL, init?: RequestInit) => {
    const r = i instanceof Request ? i : new Request(i, init);
    if (giu && r.method === "PATCH") throw new TypeError("rete");
    return b.fetchFinto(i, init);
  });
  render(<Cataloghi client={creaClient("http://api.prova", fetchRete as unknown as typeof fetch)} profilo={profilo("direzione")} sessioneScaduta={() => {}} />);
  await riga("OSS");
  giu = true;
  clic("Disattiva Operatore socio-sanitario");
  clic("Conferma la disattivazione");
  expect((await screen.findByRole("alert")).textContent).toContain("Server non raggiungibile");
  expect(screen.queryByText(/^Disattivata:/)).toBeNull();
  expect((await riga("OSS")).getByText("Attivo")).toBeTruthy();
});

// --- Prestazioni ---

async function apriNuovaPrestazione() {
  clic("Prestazioni");
  await riga("MED");
  clic("Aggiungi prestazione");
}

test("prestazione: crea con durata in minuti (secondi nell'API), ruoli e dotazione legata a un ruolo; i disattivati non si scelgono", async () => {
  const s = monta();
  await apriNuovaPrestazione();
  scrivi("Codice", "PRE");
  scrivi("Nome", "Prelievo");
  scrivi(/Durata/, "45");
  clic("Aggiungi ruolo");
  const qual = screen.getByLabelText("Qualifica del ruolo 1") as HTMLSelectElement;
  expect([...qual.options].map((o) => o.textContent)).toContain("Infermiere (INF)");
  fireEvent.change(qual, { target: { value: ID.inf } });
  scrivi("Numero di operatori del ruolo 1", "2");
  clic("Aggiungi dotazione");
  const tipo = screen.getByLabelText("Tipo della dotazione 1") as HTMLSelectElement;
  expect([...tipo.options].map((o) => o.textContent)).not.toContain("Sollevatore (SOL)"); // disattivato: non scegliibile
  fireEvent.change(tipo, { target: { value: ID.carr } });
  fireEvent.change(screen.getByLabelText("Ruolo della dotazione 1"), { target: { value: ID.inf } });
  clic("Controlla il riepilogo");
  const riepilogo = screen.getByRole("group", { name: "Riepilogo da confermare" });
  expect(riepilogo.textContent).toContain("45 min");
  expect(riepilogo.textContent).toContain("2 × Infermiere (INF)");
  expect(riepilogo.textContent).toContain("Carrozzina (CARR) per Infermiere (INF)");
  expect(s.chiamateA("POST", "/services").length).toBe(0);
  clic("Crea la prestazione");
  expect(await screen.findByText("Prestazione creata: Prelievo (PRE), revisione 1.")).toBeTruthy();
  expect(s.chiamateA("POST", "/services")[0]?.corpo).toEqual({
    code: "PRE", name: "Prelievo",
    revision: { duration_s: 2700, roles: [{ qualification_id: ID.inf, count: 2 }], equipment: [{ equipment_type_id: ID.carr, role_qualification_id: ID.inf }] },
  });
});

test("prestazione: errori locali (durata, ruolo senza qualifica, duplicato) e codice già usato (409)", async () => {
  const s = monta();
  await apriNuovaPrestazione();
  scrivi("Codice", "MED");
  scrivi("Nome", "Altra");
  scrivi(/Durata/, "tanto");
  clic("Controlla il riepilogo");
  expect(screen.getByRole("alert").textContent).toContain("Scrivi la durata in minuti");
  scrivi(/Durata/, "10");
  clic("Aggiungi ruolo");
  clic("Controlla il riepilogo");
  expect(screen.getByRole("alert").textContent).toContain("Scegli la qualifica");
  clic("Togli il ruolo 1");
  clic("Controlla il riepilogo");
  clic("Crea la prestazione");
  expect((await screen.findByRole("alert")).textContent).toContain("Questo codice è già usato");
  expect(s.prest.length).toBe(1);
});

test("modifica = nuova revisione: spiegazione, riepilogo, PATCH con If-Match, le revisioni precedenti restano nel dettaglio", async () => {
  const s = monta();
  clic("Prestazioni");
  await riga("MED");
  clic("Modifica Medicazione");
  expect(screen.getByText(/Salvare crea una/).textContent).toContain("Le revisioni precedenti restano consultabili");
  expect((screen.getByLabelText(/Durata/) as HTMLInputElement).value).toBe("30");
  scrivi(/Durata/, "40");
  clic("Controlla il riepilogo");
  expect(screen.getByRole("group", { name: "Riepilogo da confermare" }).textContent).toContain("revisione 2 di Medicazione");
  clic("Crea la nuova revisione");
  expect(await screen.findByText(/creata la revisione 2\. Le revisioni precedenti restano consultabili/)).toBeTruthy();
  const p = s.chiamate.find((c) => c.metodo === "PATCH")!;
  expect(p.ifMatch).toBe('"2"');
  expect((p.corpo as { revision: { duration_s: number } }).revision.duration_s).toBe(2400);
  clic("Dettaglio di Medicazione");
  const d = await screen.findByRole("group", { name: "Dettaglio di Medicazione" });
  const tab = await within(d).findByRole("table", { name: /Revisioni/ });
  await waitFor(() => expect(within(tab).getAllByRole("row").length).toBe(3)); // intestazione + 2 revisioni
  expect(tab.textContent).toContain("40 min");
  expect(tab.textContent).toContain("30 min");
});

test("422 del server su qualifica disattivata: testo chiaro, nessuna revisione creata", async () => {
  const s = monta();
  clic("Prestazioni");
  await riga("MED");
  clic("Modifica Medicazione");
  // La qualifica passa a disattivata nel frattempo (un altro utente): il client la ha ancora in elenco come attiva
  s.voci.qualifications[1]!.active = false;
  clic("Aggiungi ruolo");
  fireEvent.change(screen.getByLabelText("Qualifica del ruolo 2"), { target: { value: ID.oss } });
  clic("Controlla il riepilogo");
  clic("Crea la nuova revisione");
  expect((await screen.findByRole("alert")).textContent).toContain("Una delle qualifiche scelte è disattivata o non esiste più");
  expect(s.prest[0]!.revisions.length).toBe(1);
});

test("prestazione: rinomina con lo storico dei nomi (prima/dopo) e disattivazione", async () => {
  const s = monta();
  clic("Prestazioni");
  await riga("MED");
  clic("Rinomina Medicazione");
  scrivi("Nuovo nome", "Medicazione semplice");
  clic("Salva il nuovo nome");
  expect(await screen.findByText("Medicazione semplice")).toBeTruthy();
  expect(s.chiamate.find((c) => c.metodo === "PATCH")?.corpo).toEqual({ name: "Medicazione semplice" });
  clic("Dettaglio di Medicazione semplice");
  const d = await screen.findByRole("group", { name: /Dettaglio di/ });
  const eventi = await within(d).findByRole("table", { name: /Eventi/ });
  expect(eventi.textContent).toContain("Rinominato");
  expect(eventi.textContent).toContain("Medicazione"); // nome prima
  expect(eventi.textContent).toContain("Medicazione semplice"); // nome dopo
  fireEvent.click(within(d).getByRole("button", { name: "Chiudi il dettaglio" }));
  clic("Disattiva Medicazione semplice");
  await waitFor(async () => expect((await riga("MED")).getByText("Disattivato")).toBeTruthy());
});
