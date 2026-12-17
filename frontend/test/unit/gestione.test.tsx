// Passo 2 (parte hub) di W-CFG-003: UI-ADM-01 elenco e creazione, UI-ADM-02 dettaglio, UI-ADM-04 permessi e deleghe.
// Fetch finto, nessuna rete, nessun dato reale. Il server finto risponde come il contratto (If-Match, 403, 409, 412, 428, 422).
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import App from "../../src/App";
import { avviaGestione, idAccount, IO, PWD_TEMP, type OpzioniGestione } from "./servitoreGestione";
import { PWD, sedeA, sedeB } from "./servitore";

afterEach(() => {
  cleanup();
  localStorage.clear();
  sessionStorage.clear();
  vi.restoreAllMocks();
});

const scrivi = (etichetta: string | RegExp, valore: string) => fireEvent.change(screen.getByLabelText(etichetta), { target: { value: valore } });
const clic = (nome: string | RegExp) => fireEvent.click(screen.getByRole("button", { name: nome }));

async function entra(opz: Partial<OpzioniGestione> = {}, pagina: "Account" | "Permessi e deleghe" | null = "Account") {
  const s = avviaGestione({ sedi: [sedeA, sedeB], ...opz });
  render(<App client={s.client} />);
  await screen.findByRole("button", { name: "Accedi" });
  scrivi("Codice azienda", "AZ1");
  scrivi("Nome utente", "utente.prova");
  scrivi("Password", PWD);
  clic("Accedi");
  await screen.findByRole("button", { name: "Il mio account" });
  if (pagina) {
    clic(pagina);
    if (pagina === "Account") await screen.findByRole("heading", { name: "Elenco degli account" });
  }
  return s;
}
async function apriDettaglio(nome: string) {
  fireEvent.click(await screen.findByRole("button", { name: `Apri ${nome}` }));
  await screen.findByRole("heading", { name: `Dettaglio account: ${nome}` });
  // Le sessioni del dettaglio arrivano dopo il titolo: si aspetta la fine delle letture (test stabili sotto carico).
  await waitFor(() => expect(screen.queryByText(/^Lettura (delle sessioni|dei dispositivi)…$/)).toBeNull());
}
function nessunSegreto(...segreti: string[]) {
  const tutto = JSON.stringify({ ...localStorage }) + JSON.stringify({ ...sessionStorage });
  for (const s of segreti) expect(tutto).not.toContain(s);
}

// --- Menu: il server decide, ma le voci seguono il ruolo del profilo ---

test("menu: la Direzione vede Account e Permessi e deleghe, l'Amministrativo solo Account, l'Operatore nessuna", async () => {
  await entra({ ruolo: "D", sedi: [sedeA] }, null);
  expect(screen.getByRole("button", { name: "Account" })).toBeTruthy();
  expect(screen.getByRole("button", { name: "Permessi e deleghe" })).toBeTruthy();
  cleanup();
  await entra({ ruolo: "A", sedi: [sedeA] }, null);
  expect(screen.getByRole("button", { name: "Account" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Permessi e deleghe" })).toBeNull();
  cleanup();
  await entra({ ruolo: "O", sedi: [sedeA] }, null);
  expect(screen.queryByRole("button", { name: "Account" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Permessi e deleghe" })).toBeNull();
});

// --- UI-ADM-01: elenco ---

test("elenco: stati, ruoli e sedi, filtro per stato dal server, ricerca sugli account caricati", async () => {
  const s = await entra();
  const tabella = within(await screen.findByRole("table", { name: "Account che puoi gestire" }));
  const riga = (nome: string) => within(tabella.getByText(nome).closest("tr") as HTMLElement);
  expect(riga("Anna Verdi").getByText("Amministrativo")).toBeTruthy();
  expect(riga("Anna Verdi").getByText("Attivo")).toBeTruthy();
  expect(riga("Anna Verdi").getByText("Sede Alfa")).toBeTruthy();
  expect(riga("Omar Neri").getByText("In attesa")).toBeTruthy();
  expect(riga("Sara Bianchi").getByText("Sospeso")).toBeTruthy();
  expect(riga("Dario Gialli").getByText("Disattivato")).toBeTruthy();
  expect(screen.getByText(/Elenco aggiornato alle/)).toBeTruthy();
  // Filtro per stato: lo decide il server.
  scrivi("Stato", "sospeso");
  await waitFor(() => expect(screen.queryByText("Anna Verdi")).toBeNull());
  expect(screen.getByText("Sara Bianchi")).toBeTruthy();
  expect(s.fetchFinto.mock.calls.some(([i]) => String((i as Request).url).includes("status=sospeso"))).toBe(true);
  // Ricerca: solo sugli account gia caricati.
  scrivi("Stato", "");
  await screen.findByText("Anna Verdi");
  scrivi("Cerca per nome o nome utente", "neri");
  expect(screen.queryByText("Anna Verdi")).toBeNull();
  expect(screen.getByText("Omar Neri")).toBeTruthy();
  scrivi("Cerca per nome o nome utente", "nessuno-qui");
  expect(screen.getByText(/Nessun account corrisponde alla ricerca/)).toBeTruthy();
});

test("elenco: stato vuoto, errore con «Riprova» e pagine successive", async () => {
  const vuoto = await entra({ paginaDa: 2 });
  await screen.findByText("Anna Verdi");
  expect(screen.queryByText("Sara Bianchi")).toBeNull();
  clic("Carica altri account");
  await screen.findByText("Sara Bianchi");
  expect(vuoto.registro.filter((c) => c.metodo === "GET" && c.percorso === "/").length).toBe(2);
  cleanup();
  // Errore del server: messaggio chiaro e nuovo tentativo.
  const e = await entra({ elencoInErrore: 503 });
  expect((await screen.findByRole("alert")).textContent).toContain("non è disponibile");
  expect(e.registro.length).toBe(1);
  clic("Riprova");
  await waitFor(() => expect(e.registro.length).toBe(2));
});

test("elenco: senza account il testo dice cosa fare", async () => {
  const s = avviaGestione({ sedi: [sedeA] });
  s.conti.length = 0;
  render(<App client={s.client} />);
  await screen.findByRole("button", { name: "Accedi" });
  scrivi("Codice azienda", "AZ1");
  scrivi("Nome utente", "utente.prova");
  scrivi("Password", PWD);
  clic("Accedi");
  fireEvent.click(await screen.findByRole("button", { name: "Account" }));
  expect(await screen.findByText(/Nessun account ancora\. Creane uno con «Nuovo account»/)).toBeTruthy();
});

// --- UI-ADM-01: creazione ---

async function compilaNuovo(username = "luca.rossi", nome = "Luca Rossi") {
  clic("Nuovo account");
  await screen.findByRole("heading", { name: "Nuovo account" });
  scrivi("Nome utente", username);
  scrivi("Nome e cognome", nome);
  fireEvent.click(screen.getByLabelText(/Sede Alfa/));
}

test("creazione: la password temporanea si vede una sola volta, con l'avviso di consegna separata, e non si salva", async () => {
  const spie = (["log", "info", "warn", "error", "debug"] as const).map((m) => vi.spyOn(console, m).mockImplementation(() => {}));
  const s = await entra();
  await compilaNuovo();
  clic("Crea account");
  const riquadro = await screen.findByRole("region", { name: /password temporanea/i });
  expect(within(riquadro).getByText(PWD_TEMP).tagName).toBe("CODE");
  expect(riquadro.textContent).toContain("canale diverso");
  expect(riquadro.textContent).toContain("solo ora e non può essere riletta");
  expect(within(riquadro).getByText("luca.rossi")).toBeTruthy();
  expect(s.chiamateA("POST", "/")[0]?.corpo).toEqual({ username: "luca.rossi", display_name: "Luca Rossi", role_code: "operatore", site_ids: [sedeA.id] });
  nessunSegreto(PWD_TEMP);
  // Chiudendo il riquadro la password sparisce e non viene mai riletta dal server.
  clic("Chiudi e dimentica la password");
  expect(screen.queryByText(PWD_TEMP)).toBeNull();
  await screen.findByText("Luca Rossi"); // l'elenco si rilegge dal server
  expect(document.body.textContent).not.toContain(PWD_TEMP);
  nessunSegreto(PWD_TEMP);
  expect(JSON.stringify(spie.flatMap((x) => x.mock.calls))).not.toContain(PWD_TEMP);
});

test("creazione: la Direzione sceglie tra tre ruoli, l'Amministrativo solo tra due", async () => {
  await entra({ ruolo: "D" });
  clic("Nuovo account");
  const ruoli = () => within(screen.getByLabelText("Ruolo")).getAllByRole("option").map((o) => o.textContent);
  expect(ruoli()).toEqual(["Direzione", "Amministrativo", "Operatore"]);
  cleanup();
  await entra({ ruolo: "A" });
  clic("Nuovo account");
  expect(ruoli()).toEqual(["Amministrativo", "Operatore"]);
});

test("creazione: nome utente non valido (422) e già esistente (409) con testi chiari; nessuna sede non parte", async () => {
  const s = await entra();
  clic("Nuovo account");
  await screen.findByRole("heading", { name: "Nuovo account" });
  scrivi("Nome utente", "Luca Rossi!");
  scrivi("Nome e cognome", "Luca Rossi");
  clic("Crea account");
  expect((await screen.findByRole("alert")).textContent).toBe("Errore: scegli almeno una sede.");
  expect(s.chiamateA("POST", "/").length).toBe(0);
  fireEvent.click(screen.getByLabelText(/Sede Alfa/));
  clic("Crea account");
  await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("lettere minuscole, numeri"));
  expect(screen.getByRole("alert").textContent).not.toContain("value_error");
  scrivi("Nome utente", "anna.verdi");
  clic("Crea account");
  await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("esiste già un account con questo nome utente"));
  // Il modulo resta compilato: nessuna perdita di dati.
  expect((screen.getByLabelText("Nome e cognome") as HTMLInputElement).value).toBe("Luca Rossi");
});

test("creazione: 403 senza dettagli e 401 riporta all'accesso", async () => {
  const s = await entra({ ruolo: "A" });
  s.forzati.set("POST elenco", 403);
  await compilaNuovo();
  clic("Crea account");
  expect((await screen.findByRole("alert")).textContent).toBe("Errore: il tuo accesso non consente questa operazione.");
  s.forzati.set("POST elenco", 401);
  clic("Crea account");
  expect((await screen.findByRole("alert")).textContent).toContain("Sessione scaduta");
  expect(screen.getByRole("button", { name: "Accedi" })).toBeTruthy();
});

// --- UI-ADM-02: dettaglio ---

test("dettaglio: dati, ruolo non modificabile, modifica con If-Match della versione letta", async () => {
  const s = await entra();
  await apriDettaglio("Anna Verdi");
  expect(screen.getByText("Il ruolo non si può cambiare", { exact: false })).toBeTruthy();
  expect(screen.queryByLabelText("Ruolo")).toBeNull(); // nessun campo per cambiare ruolo
  expect(screen.getByText("anna.verdi")).toBeTruthy();
  // Nessuna modifica: non parte nulla.
  clic("Salva modifiche");
  expect((await screen.findByRole("alert")).textContent).toContain("non hai cambiato nulla");
  expect(s.chiamateA("PATCH", `/${idAccount(1)}`).length).toBe(0);
  scrivi("Nome e cognome", "Anna Verdi Rossi");
  fireEvent.click(screen.getByLabelText(/Sede Beta/));
  clic("Salva modifiche");
  expect((await screen.findByRole("status")).textContent).toBe("Fatto: dati salvati.");
  const c = s.chiamateA("PATCH", `/${idAccount(1)}`)[0]!;
  expect(c.ifMatch).toBe('"3"');
  expect(c.corpo).toEqual({ display_name: "Anna Verdi Rossi", site_ids: [sedeA.id, sedeB.id] });
  expect(screen.getByRole("heading", { name: "Dettaglio account: Anna Verdi Rossi" })).toBeTruthy();
});

test("dettaglio: modifica con versione superata (412) ricarica i dati e avvisa; 428 uguale", async () => {
  const s = await entra();
  await apriDettaglio("Anna Verdi");
  s.conti[1]!.display_name = "Anna V. (cambiato da un collega)";
  s.conti[1]!.version = 7; // qualcun altro ha modificato nel frattempo
  scrivi("Nome e cognome", "Anna Verdi Nuova");
  clic("Salva modifiche");
  const avviso = (await screen.findByRole("alert")).textContent ?? "";
  expect(avviso).toContain("sono cambiati nel frattempo");
  expect(avviso).toContain("ricaricati");
  // Dati ricaricati dal server, non quelli scritti dall'utente.
  await screen.findByRole("heading", { name: "Dettaglio account: Anna V. (cambiato da un collega)" });
  expect((screen.getByLabelText("Nome e cognome") as HTMLInputElement).value).toBe("Anna V. (cambiato da un collega)");
  // Riprova con la versione nuova: riesce.
  scrivi("Nome e cognome", "Anna Verdi Nuova");
  clic("Salva modifiche");
  await screen.findByText("Fatto: dati salvati.");
  expect(s.chiamateA("PATCH", `/${idAccount(1)}`).at(-1)?.ifMatch).toBe('"7"');
  // 428: stesso trattamento.
  s.forzati.set(`PATCH ${idAccount(1)}`, 428);
  scrivi("Nome e cognome", "Altro nome");
  clic("Salva modifiche");
  expect((await screen.findByRole("alert")).textContent).toContain("sono cambiati nel frattempo");
});

test("dettaglio: 403 senza dettagli sulla modifica; account non più disponibile (404) con ritorno all'elenco", async () => {
  const s = await entra();
  await apriDettaglio("Anna Verdi");
  s.forzati.set(`PATCH ${idAccount(1)}`, 403);
  scrivi("Nome e cognome", "Altro");
  clic("Salva modifiche");
  expect((await screen.findByRole("alert")).textContent).toBe("Errore: il tuo accesso non consente questa operazione.");
  clic("Torna all'elenco");
  s.forzati.set(`GET ${idAccount(2)}`, 404); // sparito o fuori ambito nel frattempo
  fireEvent.click(await screen.findByRole("button", { name: "Apri Omar Neri" }));
  expect((await screen.findByRole("alert")).textContent).toContain("non è più disponibile");
  clic("Torna all'elenco");
  await screen.findByText("Omar Neri");
});

test("dettaglio del proprio account: rimanda a «Il mio account» senza azioni di gestione", async () => {
  const s = await entra();
  await apriDettaglio("Utente Prova");
  expect(screen.getByText(/Questo è il tuo account/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Sospendi account" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Disattiva account" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Reimposta password" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Salva modifiche" })).toBeNull();
  clic("Vai a Il mio account");
  await screen.findByRole("heading", { name: "Il mio account" });
  expect(s.registro.some((c) => c.metodo !== "GET")).toBe(false);
});

test("sospensione: conferma con le conseguenze, motivo obbligatorio, poi riattivazione con conferma", async () => {
  const s = await entra();
  await apriDettaglio("Anna Verdi");
  clic("Sospendi account");
  const conferma = within(screen.getByRole("group", { name: "Sospendere l'account?" }));
  expect(conferma.getByText(/non può più usare l'hub né l'app/)).toBeTruthy();
  // Nessuna chiamata prima della conferma; il pulsante resta spento finche manca il motivo.
  expect((conferma.getByRole("button", { name: "Conferma: sospendi account" }) as HTMLButtonElement).disabled).toBe(true);
  expect(s.chiamateA("POST", `/${idAccount(1)}/suspend`).length).toBe(0);
  fireEvent.change(conferma.getByLabelText("Motivo"), { target: { value: "verifica_sicurezza" } });
  fireEvent.change(conferma.getByLabelText("Nota"), { target: { value: "Controllo in corso" } });
  fireEvent.click(conferma.getByRole("button", { name: "Conferma: sospendi account" }));
  await screen.findByText(/Fatto: account sospeso\./);
  const c = s.chiamateA("POST", `/${idAccount(1)}/suspend`)[0]!;
  expect(c.ifMatch).toBe('"3"');
  expect(c.corpo).toEqual({ reason_code: "verifica_sicurezza", reason_note: "Controllo in corso" });
  expect(screen.getByText(/Sospeso \(non può accedere, si può riattivare\)/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Sospendi account" })).toBeNull();
  // Riattivazione: anch'essa con conferma.
  clic("Riattiva account");
  expect(s.chiamateA("POST", `/${idAccount(1)}/reactivate`).length).toBe(0);
  fireEvent.click(within(screen.getByRole("group", { name: "Riattivare l'account?" })).getByRole("button", { name: "Conferma: riattiva account" }));
  await screen.findByText("Fatto: account riattivato.");
  expect(s.chiamateA("POST", `/${idAccount(1)}/reactivate`)[0]?.ifMatch).toBe('"4"');
  expect(screen.getByText(/Attivo \(può accedere\)/)).toBeTruthy();
});

test("sospensione: se lo stato è cambiato (409) i dati si ricaricano e l'avviso lo dice; Annulla non invia", async () => {
  const s = await entra();
  await apriDettaglio("Anna Verdi");
  clic("Sospendi account");
  clic("Annulla");
  expect(screen.queryByRole("group", { name: "Sospendere l'account?" })).toBeNull();
  clic("Sospendi account");
  const g = within(screen.getByRole("group", { name: "Sospendere l'account?" }));
  fireEvent.change(g.getByLabelText("Motivo"), { target: { value: "assenza_prolungata" } });
  s.conti[1]!.status = "sospeso"; // un collega l'ha già sospesa (stessa versione: il server dà 409)
  fireEvent.click(g.getByRole("button", { name: "Conferma: sospendi account" }));
  expect((await screen.findByRole("alert")).textContent).toContain("non consente la sospensione");
  await screen.findByText(/Sospeso \(/);
});

test("disattivazione: definitiva, con conferma che lo dice; poi nessuna azione possibile", async () => {
  const s = await entra();
  await apriDettaglio("Omar Neri");
  clic("Disattiva account");
  const g = within(screen.getByRole("group", { name: "Disattivare l'account?" }));
  expect(g.getByText(/L'operazione è definitiva/)).toBeTruthy();
  fireEvent.change(g.getByLabelText("Motivo"), { target: { value: "fine_rapporto" } });
  fireEvent.click(g.getByRole("button", { name: "Conferma: disattiva account definitivamente" }));
  await screen.findByText("Fatto: account disattivato.");
  expect(s.chiamateA("POST", `/${idAccount(2)}/deactivate`)[0]?.corpo).toEqual({ reason_code: "fine_rapporto" });
  expect(screen.getByText(/non si può più modificare né riattivare/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Riattiva account" })).toBeNull();
});

test("reset password: password temporanea mostrata una volta, mai in storage, dimenticata alla chiusura", async () => {
  const spie = (["log", "info", "warn", "error", "debug"] as const).map((m) => vi.spyOn(console, m).mockImplementation(() => {}));
  const s = await entra();
  await apriDettaglio("Anna Verdi");
  clic("Reimposta password");
  expect(s.chiamateA("POST", `/${idAccount(1)}/reset-password`).length).toBe(0);
  expect(screen.getByText(/tutte le sessioni dell'account vengono chiuse/)).toBeTruthy();
  clic("Conferma: reimposta password");
  const riquadro = await screen.findByRole("region", { name: /password temporanea/i });
  expect(within(riquadro).getByText(PWD_TEMP)).toBeTruthy();
  expect(riquadro.textContent).toContain("canale diverso");
  expect(s.chiamateA("POST", `/${idAccount(1)}/reset-password`)[0]?.ifMatch).toBe('"3"');
  nessunSegreto(PWD_TEMP);
  clic("Chiudi e dimentica la password");
  expect(screen.queryByText(PWD_TEMP)).toBeNull();
  expect(JSON.stringify(spie.flatMap((x) => x.mock.calls))).not.toContain(PWD_TEMP);
});

test("reset della verifica in due passaggi: serve motivo e dichiarazione; 409 se non è attiva", async () => {
  const s = await entra();
  await apriDettaglio("Anna Verdi");
  clic("Reimposta verifica in due passaggi");
  const g = within(screen.getByRole("group", { name: "Reimpostare la verifica in due passaggi?" }));
  const conferma = g.getByRole("button", { name: "Conferma: reimposta verifica in due passaggi" }) as HTMLButtonElement;
  expect(conferma.disabled).toBe(true);
  fireEvent.change(g.getByLabelText("Motivo"), { target: { value: "dispositivo_perso" } });
  expect(conferma.disabled).toBe(true); // manca la dichiarazione
  fireEvent.click(g.getByLabelText(/Ho verificato l'identità/));
  fireEvent.click(conferma);
  await screen.findByText(/verifica in due passaggi eliminata/);
  expect(s.chiamateA("POST", `/${idAccount(1)}/reset-totp`)[0]?.corpo).toEqual({ reason_code: "dispositivo_perso", identity_verified: true });
  // Seconda volta: l'account non ha più il TOTP, il server risponde 409 e l'hub lo spiega.
  clic("Reimposta verifica in due passaggi");
  const g2 = within(screen.getByRole("group", { name: "Reimpostare la verifica in due passaggi?" }));
  fireEvent.change(g2.getByLabelText("Motivo"), { target: { value: "dispositivo_perso" } });
  fireEvent.click(g2.getByLabelText(/Ho verificato l'identità/));
  fireEvent.click(g2.getByRole("button", { name: "Conferma: reimposta verifica in due passaggi" }));
  expect((await screen.findByRole("alert")).textContent).toContain("non ha la verifica in due passaggi attiva");
});

test("restrizione del trattamento: solo per la Direzione, con conferma che dice che non si revoca", async () => {
  const s = await entra();
  await apriDettaglio("Anna Verdi");
  clic("Limita il trattamento");
  const g = within(screen.getByRole("group", { name: "Limitare il trattamento dei dati dell'account?" }));
  expect(g.getByText(/non si potrà riattivare/)).toBeTruthy();
  fireEvent.change(g.getByLabelText("Motivo"), { target: { value: "obbligo_legale" } });
  fireEvent.click(g.getByRole("button", { name: "Conferma: limita il trattamento" }));
  await screen.findByText("Fatto: trattamento limitato, accesso bloccato.");
  expect(s.chiamateA("POST", `/${idAccount(1)}/restrict`)[0]?.corpo).toEqual({ reason_code: "obbligo_legale" });
  cleanup();
  await entra({ ruolo: "A" });
  await apriDettaglio("Anna Verdi");
  expect(screen.queryByRole("button", { name: "Limita il trattamento" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Permessi e deleghe" })).toBeNull();
});

test("sessione scaduta (401) durante un'azione: si torna all'accesso e non resta nulla a schermo", async () => {
  const s = await entra();
  await apriDettaglio("Anna Verdi");
  s.forzati.set(`POST reset-password`, 401);
  clic("Reimposta password");
  clic("Conferma: reimposta password");
  expect((await screen.findByRole("alert")).textContent).toContain("Sessione scaduta");
  expect(screen.queryByText("Anna Verdi")).toBeNull();
});

// --- UI-ADM-04: permessi e deleghe ---

async function apriPermessi(nome: string, opz: Partial<OpzioniGestione> = {}) {
  const s = await entra(opz, "Permessi e deleghe");
  fireEvent.click(await screen.findByRole("button", { name: `Permessi di ${nome}` }));
  await screen.findByRole("heading", { name: new RegExp(`Permessi di ${nome}`) });
  return s;
}

test("permessi: baseline del ruolo, spiegazione dei limiti non delegabili, nessuna voce vietata", async () => {
  await apriPermessi("Anna Verdi");
  const base = within(screen.getByRole("table", { name: "Permessi di base del ruolo Amministrativo" }));
  expect(base.getByText("configurazione.parametri").closest("tr")!.textContent).toContain("Solo con delega");
  expect(base.getByText("configurazione.parametri").closest("tr")!.textContent).toContain("Sì, con delega");
  expect(base.getByText("statistiche.consultare").closest("tr")!.textContent).toContain("No");
  expect(base.queryByText("vietato.storico.alterare")).toBeNull();
  const testo = screen.getByText(/Statistiche, audit di sicurezza, concessione di deleghe/).textContent ?? "";
  expect(testo).toContain("non sono delegabili");
  expect(testo).toContain("mai aggiungerne");
});

test("deleghe: concessione di configurazione sulla sede A con conferma e If-Match, poi revoca", async () => {
  const s = await apriPermessi("Anna Verdi");
  scrivi("Tipo di delega", "configurazione");
  scrivi("Sede della delega", sedeA.id);
  clic("Concedi delega");
  // Nessuna chiamata prima della conferma, che spiega la portata.
  expect(s.chiamateA("PUT", `/${idAccount(1)}/delegations`).length).toBe(0);
  const g = within(screen.getByRole("group", { name: "Concedere questa delega?" }));
  expect(g.getByText(/I valori aziendali restano alla Direzione/)).toBeTruthy();
  fireEvent.click(g.getByRole("button", { name: "Conferma: concedi delega" }));
  expect((await screen.findByRole("status")).textContent).toBe("Fatto: delega concessa.");
  const c = s.chiamateA("PUT", `/${idAccount(1)}/delegations`)[0]!;
  expect(c.ifMatch).toBe('"1"');
  expect(c.corpo).toEqual({ delegations: [{ kind: "configurazione", site_id: sedeA.id }] });
  const tab = within(screen.getByRole("table", { name: "Deleghe attive di questo account" }));
  expect(tab.getByText(/Configurazione della sede/)).toBeTruthy();
  expect(tab.getByText("Sede Alfa (SA)")).toBeTruthy();
  // Delega GDPR sulla sede B: la lista invia entrambe, con la versione nuova.
  scrivi("Tipo di delega", "gdpr");
  scrivi("Sede della delega", sedeB.id);
  clic("Concedi delega");
  fireEvent.click(within(screen.getByRole("group", { name: "Concedere questa delega?" })).getByRole("button", { name: "Conferma: concedi delega" }));
  await screen.findByText("Fatto: delega concessa.");
  const c2 = s.chiamateA("PUT", `/${idAccount(1)}/delegations`)[1]!;
  expect(c2.ifMatch).toBe('"2"');
  expect(c2.corpo).toEqual({ delegations: [{ kind: "configurazione", site_id: sedeA.id }, { kind: "gdpr", site_id: sedeB.id }] });
  // Revoca con conferma che dice che vale subito.
  clic("Revoca delega di configurazione Sede Alfa (SA)");
  expect(s.chiamateA("PUT", `/${idAccount(1)}/delegations`).length).toBe(2);
  const r = within(screen.getByRole("group", { name: "Revocare questa delega?" }));
  expect(r.getByText(/anche con la sessione già aperta/)).toBeTruthy();
  fireEvent.click(r.getByRole("button", { name: "Conferma: revoca delega" }));
  await screen.findByText("Fatto: delega revocata.");
  expect(s.chiamateA("PUT", `/${idAccount(1)}/delegations`)[2]?.corpo).toEqual({ delegations: [{ kind: "gdpr", site_id: sedeB.id }] });
  expect(within(screen.getByRole("table", { name: "Deleghe attive di questo account" })).queryByText(/Configurazione della sede/)).toBeNull();
});

test("deleghe: una delega già attiva non si ripete; operatori e Direzione non hanno deleghe", async () => {
  const s = await apriPermessi("Anna Verdi");
  scrivi("Tipo di delega", "gdpr");
  scrivi("Sede della delega", sedeA.id);
  clic("Concedi delega");
  fireEvent.click(within(screen.getByRole("group", { name: "Concedere questa delega?" })).getByRole("button", { name: "Conferma: concedi delega" }));
  await screen.findByText("Fatto: delega concessa.");
  scrivi("Tipo di delega", "gdpr");
  scrivi("Sede della delega", sedeA.id);
  clic("Concedi delega");
  expect((await screen.findByRole("alert")).textContent).toContain("già attiva");
  expect(s.chiamateA("PUT", `/${idAccount(1)}/delegations`).length).toBe(1);
  clic("Torna all'elenco");
  fireEvent.click(await screen.findByRole("button", { name: "Permessi di Omar Neri" }));
  await screen.findByText(/Le deleghe si danno solo agli Amministrativi/);
});

test("deleghe: versione superata (412) ricarica e avvisa, nessuna delega concessa a metà", async () => {
  const s = await apriPermessi("Anna Verdi");
  s.permessi.set(idAccount(1), { version: 5, exceptions: [], delegations: [] }); // un'altra Direzione ha già modificato
  scrivi("Tipo di delega", "configurazione");
  scrivi("Sede della delega", sedeA.id);
  clic("Concedi delega");
  fireEvent.click(within(screen.getByRole("group", { name: "Concedere questa delega?" })).getByRole("button", { name: "Conferma: concedi delega" }));
  expect((await screen.findByRole("alert")).textContent).toContain("sono cambiati nel frattempo");
  expect(screen.queryByRole("group", { name: "Concedere questa delega?" })).toBeNull();
  // La riprova usa la versione ricaricata.
  scrivi("Tipo di delega", "configurazione");
  scrivi("Sede della delega", sedeA.id);
  clic("Concedi delega");
  fireEvent.click(within(screen.getByRole("group", { name: "Concedere questa delega?" })).getByRole("button", { name: "Conferma: concedi delega" }));
  await screen.findByText("Fatto: delega concessa.");
  expect(s.chiamateA("PUT", `/${idAccount(1)}/delegations`).at(-1)?.ifMatch).toBe('"5"');
});

test("eccezioni: si può solo togliere un permesso (deny), con conferma; rimozione con conferma", async () => {
  const s = await apriPermessi("Anna Verdi");
  // Nell'elenco dei permessi da togliere non compaiono quelli già assenti («No», «Solo con delega») né i vietati.
  const opzioni = within(screen.getByLabelText("Permesso da togliere")).getAllByRole("option").map((o) => o.textContent);
  expect(opzioni).toEqual(["Scegli un permesso", "Operatività: operativo.calendario.consultare", "Operatività: operativo.piano.confermare"]);
  expect(screen.queryByRole("option", { name: /allow|aggiungi/i })).toBeNull();
  scrivi("Permesso da togliere", "operativo.piano.confermare");
  clic("Togli permesso");
  expect(s.chiamateA("PUT", `/${idAccount(1)}/permission-exceptions`).length).toBe(0);
  const g = within(screen.getByRole("group", { name: "Togliere questo permesso?" }));
  expect(g.getByText(/anche se il suo ruolo lo prevede/)).toBeTruthy();
  fireEvent.click(g.getByRole("button", { name: "Conferma: togli permesso" }));
  await screen.findByText("Fatto: permesso tolto.");
  const c = s.chiamateA("PUT", `/${idAccount(1)}/permission-exceptions`)[0]!;
  expect(c.ifMatch).toBe('"1"');
  expect(c.corpo).toEqual({ exceptions: [{ effect: "deny", permission_key: "operativo.piano.confermare", site_id: null }] });
  const tab = within(screen.getByRole("table", { name: "Permessi tolti a questo account" }));
  expect(tab.getByText("Tutte le sedi")).toBeTruthy();
  clic("Rimuovi eccezione operativo.piano.confermare");
  fireEvent.click(within(screen.getByRole("group", { name: "Rimuovere l'eccezione?" })).getByRole("button", { name: "Conferma: rimuovi eccezione" }));
  await screen.findByText("Fatto: eccezione rimossa.");
  expect(s.chiamateA("PUT", `/${idAccount(1)}/permission-exceptions`)[1]?.corpo).toEqual({ exceptions: [] });
  expect(screen.getByText(/Nessuna eccezione/)).toBeTruthy();
});

test("eccezioni: il 422 del server ha un testo comprensibile e senza codici", async () => {
  const s = await apriPermessi("Anna Verdi");
  // Permesso con valore «Solo con delega»: l'hub non lo offre, ma se il server lo rifiutasse il testo è chiaro.
  s.conti[1]!.role_code = "operatore"; // il server finto lo considera senza il permesso di base
  scrivi("Permesso da togliere", "operativo.piano.confermare");
  clic("Togli permesso");
  fireEvent.click(within(screen.getByRole("group", { name: "Togliere questo permesso?" })).getByRole("button", { name: "Conferma: togli permesso" }));
  const testo = (await screen.findByRole("alert")).textContent ?? "";
  expect(testo).toContain("non si può togliere");
  expect(testo).not.toContain("deny_non_ammesso");
});

test("permessi: il proprio account si consulta ma non si modifica", async () => {
  const s = await entra({}, "Permessi e deleghe");
  fireEvent.click(await screen.findByRole("button", { name: "Permessi di Utente Prova" }));
  await screen.findByText(/Non puoi modificare i tuoi permessi/);
  expect(screen.queryByRole("button", { name: "Togli permesso" })).toBeNull();
  expect(s.registro.some((c) => c.metodo === "PUT")).toBe(false);
});

test("permessi: l'Amministrativo che arriva alla pagina riceve 403 senza dettagli e nessuna modifica", async () => {
  // La voce di menu non c'è per l'Amministrativo; qui si forza la richiesta per provare che decide il server.
  const s = avviaGestione({ sedi: [sedeA], ruolo: "A" });
  const { default: Permessi } = await import("../../src/gestione/Permessi");
  const profilo = {
    account_id: IO, tenant_id: "11111111-1111-4111-8111-111111111111", tenant_name: "Azienda Prova", role: "amministrativo", display_name: "A",
    site_ids: [sedeA.id], sites: [sedeA], context_site_id: null, session_id: null, totp_active: false, recovery_email_verified: false,
  };
  s.stato.autenticato = true;
  const scaduta = vi.fn();
  render(<Permessi client={s.client} profilo={profilo} sessioneScaduta={scaduta} accountIniziale={idAccount(1)} />);
  const alert = await screen.findByRole("alert");
  expect(alert.textContent).toBe("Errore: il tuo accesso non consente questa operazione.");
  expect(screen.queryByRole("button", { name: "Concedi delega" })).toBeNull();
  expect(s.registro.some((c) => c.metodo === "PUT")).toBe(false);
  expect(scaduta).not.toHaveBeenCalled();
});

test("permessi: 403 sulla concessione (A) mostra l'avviso e non cambia nulla", async () => {
  const s = await apriPermessi("Anna Verdi");
  s.forzati.set("PUT delegations", 403);
  scrivi("Tipo di delega", "gdpr");
  scrivi("Sede della delega", sedeA.id);
  clic("Concedi delega");
  fireEvent.click(within(screen.getByRole("group", { name: "Concedere questa delega?" })).getByRole("button", { name: "Conferma: concedi delega" }));
  expect((await screen.findByRole("alert")).textContent).toBe("Errore: il tuo accesso non consente questa operazione.");
  expect(screen.getByText("Nessuna delega attiva.")).toBeTruthy();
});

test("dal dettaglio account la Direzione apre direttamente i permessi di quell'account", async () => {
  await entra();
  await apriDettaglio("Anna Verdi");
  clic("Apri permessi e deleghe di questo account");
  await screen.findByRole("heading", { name: /Permessi di Anna Verdi/ });
  expect(screen.getByRole("heading", { name: "Permessi e deleghe", level: 1 })).toBeTruthy();
});

test("nessuna password, nome utente o dato dell'account in storage o console durante tutto il giro", async () => {
  const spie = (["log", "info", "warn", "error", "debug"] as const).map((m) => vi.spyOn(console, m).mockImplementation(() => {}));
  await entra();
  await compilaNuovo("giro.completo", "Giro Completo");
  clic("Crea account");
  await screen.findByText(PWD_TEMP);
  clic("Chiudi e dimentica la password");
  await apriDettaglio("Giro Completo");
  clic("Reimposta password");
  clic("Conferma: reimposta password");
  await screen.findByText(PWD_TEMP);
  nessunSegreto(PWD_TEMP, "giro.completo", "Giro Completo", PWD);
  expect(JSON.stringify(spie.flatMap((x) => x.mock.calls))).not.toContain(PWD_TEMP);
});
