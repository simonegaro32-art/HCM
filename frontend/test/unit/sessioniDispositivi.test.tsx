// Passo 3 di W-CFG-003: UI-ADM-03 «Sessioni e dispositivi» nel dettaglio di un account. Fetch finto, nessuna rete.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import App from "../../src/App";
import { avviaGestione, idAccount, ID_DISPOSITIVO, ID_SESSIONE, type OpzioniGestione } from "./servitoreGestione";
import { PWD, sedeA, sedeB } from "./servitore";
import { vaiA } from "./menu";

afterEach(() => {
  cleanup();
  localStorage.clear();
  sessionStorage.clear();
  vi.restoreAllMocks();
});

const scrivi = (etichetta: string | RegExp, valore: string) => fireEvent.change(screen.getByLabelText(etichetta), { target: { value: valore } });
const clic = (nome: string | RegExp) => fireEvent.click(screen.getByRole("button", { name: nome }));

async function entra(opz: Partial<OpzioniGestione> = {}) {
  const s = avviaGestione({ sedi: [sedeA, sedeB], ...opz });
  render(<App client={s.client} />);
  await screen.findByRole("button", { name: "Accedi" });
  scrivi("Codice azienda", "AZ1");
  scrivi("Nome utente", "utente.prova");
  scrivi("Password", PWD);
  clic("Accedi");
  await screen.findByRole("button", { name: "Impostazioni" });
  vaiA("account");
  await screen.findByRole("heading", { name: "Elenco degli account" });
  return s;
}
async function apriDettaglio(nome: string) {
  fireEvent.click(await screen.findByRole("button", { name: `Apri ${nome}` }));
  await screen.findByRole("heading", { name: `Dettaglio account: ${nome}` });
  const regione = await screen.findByRole("region", { name: "Sessioni e dispositivi" });
  await caricato();
  return regione;
}
/** La regione compare prima dei dati: si aspetta che le letture finiscano (issue dei test instabili sotto carico). */
async function caricato() {
  await waitFor(() => expect(screen.queryByText(/^Lettura (delle sessioni|dei dispositivi)…$/)).toBeNull());
}
const tabella = (regione: HTMLElement, titolo: RegExp) => within(regione).getByRole("table", { name: titolo });

test("elenco: sessioni con tipo, dispositivo, ultima attività e scadenza; dispositivi con stato del wipe", async () => {
  await entra();
  const r = await apriDettaglio("Omar Neri");
  const sess = tabella(r, /Sessioni attive/);
  expect(within(sess).getAllByRole("row")).toHaveLength(3); // intestazione + 2
  expect(within(sess).getByText("Telefono di servizio")).toBeTruthy();
  expect(within(sess).getByText("Senza nome")).toBeTruthy();
  expect(within(sess).getAllByText("App Android")).toHaveLength(2);
  for (const t of ["Tipo", "Dispositivo", "Ultima attività", "Scade il"]) expect(within(sess).getByRole("columnheader", { name: t })).toBeTruthy();
  const disp = tabella(r, /Telefoni registrati/);
  expect(within(disp).getByText("Attivo")).toBeTruthy();
  expect(within(disp).getByText("Nessuna richiesta")).toBeTruthy();
  expect(within(disp).getByText(/Revocato il .* dall'amministrazione/)).toBeTruthy();
  expect(within(disp).getByText(/Dati cancellati il .*3 attività non sincronizzate perse/)).toBeTruthy();
});

test("un account non Operatore ha le sessioni ma nessuna sezione dispositivi né wipe", async () => {
  const s = await entra();
  const r = await apriDettaglio("Anna Verdi");
  expect(within(tabella(r, /Sessioni attive/)).getByText("Firefox su Linux")).toBeTruthy();
  expect(within(tabella(r, /Sessioni attive/)).getByText("Browser")).toBeTruthy();
  expect(within(r).queryByRole("heading", { name: "Dispositivi" })).toBeNull();
  expect(within(r).queryByRole("button", { name: /Cancella i dati/ })).toBeNull();
  expect(s.registro.some((c) => c.percorso.endsWith("/devices"))).toBe(false);
});

test("stati vuoti: nessuna sessione e nessun dispositivo", async () => {
  await entra();
  const r = await apriDettaglio("Sara Bianchi");
  expect(within(r).getByText("Nessuna sessione attiva.")).toBeTruthy();
  expect(within(r).getByText("Nessun dispositivo registrato.")).toBeTruthy();
  expect((within(r).getByRole("button", { name: "Chiudi tutte le sessioni" }) as HTMLButtonElement).disabled).toBe(true);
});

test("elenco parziale: il server segnala il troncamento e la UI lo dice", async () => {
  await entra({ troncato: true });
  const r = await apriDettaglio("Omar Neri");
  expect(within(r).getByText(/elenco è parziale: ci sono altre sessioni/)).toBeTruthy();
  expect(within(r).getByText(/elenco è parziale: ci sono altri dispositivi/)).toBeTruthy();
});

test("revoca di una sessione: nulla parte prima della conferma, poi un DELETE e l'elenco si aggiorna", async () => {
  const s = await entra();
  const r = await apriDettaglio("Omar Neri");
  fireEvent.click(within(r).getByRole("button", { name: /Chiudi la sessione: App Android Telefono di servizio/ }));
  expect(s.registro.filter((c) => c.metodo === "DELETE")).toHaveLength(0);
  expect(within(r).getByText(/Le altre sessioni dell'account continuano/)).toBeTruthy();
  fireEvent.click(within(r).getByRole("button", { name: "Annulla" }));
  expect(s.registro.filter((c) => c.metodo === "DELETE")).toHaveLength(0);
  fireEvent.click(within(r).getByRole("button", { name: /Chiudi la sessione: App Android Telefono di servizio/ }));
  fireEvent.click(within(r).getByRole("button", { name: "Conferma: chiudi la sessione" }));
  await within(r).findByText("Fatto: sessione chiusa.");
  expect(s.registro.filter((c) => c.metodo === "DELETE").map((c) => c.percorso)).toEqual([`/${idAccount(2)}/sessions/${ID_SESSIONE(2)}`]);
  expect(within(tabella(r, /Sessioni attive/)).queryByText("Telefono di servizio")).toBeNull();
  expect(within(tabella(r, /Sessioni attive/)).getByText("Senza nome")).toBeTruthy();
});

test("sessione già chiusa (404): messaggio chiaro e elenco riletto", async () => {
  const s = await entra();
  const r = await apriDettaglio("Omar Neri");
  s.sessioni.get(idAccount(2))!.shift(); // chiusa da altri nel frattempo
  fireEvent.click(within(r).getByRole("button", { name: /Chiudi la sessione: App Android Telefono di servizio/ }));
  fireEvent.click(within(r).getByRole("button", { name: "Conferma: chiudi la sessione" }));
  await within(r).findByText(/la sessione non è più attiva/);
  await waitFor(() => expect(within(tabella(r, /Sessioni attive/)).queryByText("Telefono di servizio")).toBeNull());
});

test("chiudi tutte: conferma esplicita, un solo POST, esito col numero", async () => {
  const s = await entra();
  const r = await apriDettaglio("Omar Neri");
  fireEvent.click(within(r).getByRole("button", { name: "Chiudi tutte le sessioni" }));
  expect(s.registro.filter((c) => c.percorso.endsWith("revoke-all"))).toHaveLength(0);
  expect(within(r).getByText(/dovrà accedere di nuovo ovunque/)).toBeTruthy();
  fireEvent.click(within(r).getByRole("button", { name: "Conferma: chiudi tutte le sessioni" }));
  await within(r).findByText("Fatto: chiuse 2 sessioni.");
  expect(s.registro.filter((c) => c.metodo === "POST" && c.percorso === `/${idAccount(2)}/sessions/revoke-all`)).toHaveLength(1);
  expect(within(r).getByText("Nessuna sessione attiva.")).toBeTruthy();
});

test("doppio clic sulla conferma: parte una sola richiesta", async () => {
  const s = await entra();
  const r = await apriDettaglio("Omar Neri");
  fireEvent.click(within(r).getByRole("button", { name: "Chiudi tutte le sessioni" }));
  const conferma = within(r).getByRole("button", { name: "Conferma: chiudi tutte le sessioni" });
  fireEvent.click(conferma);
  fireEvent.click(conferma);
  await within(r).findByText(/Fatto: chiuse/);
  expect(s.registro.filter((c) => c.percorso.endsWith("revoke-all"))).toHaveLength(1);
});

test("revoca del dispositivo: motivo obbligatorio, conferma, POST con il codice del motivo", async () => {
  const s = await entra();
  const r = await apriDettaglio("Omar Neri");
  fireEvent.click(await within(r).findByRole("button", { name: /Revoca il dispositivo/ })); // attende il caricamento dei telefoni (in CI può arrivare dopo il dettaglio)
  const conferma = within(r).getByRole("button", { name: "Conferma: revoca il dispositivo" }) as HTMLButtonElement;
  expect(conferma.disabled).toBe(true);
  expect(within(r).getByText(/non è istantanea se il telefono è offline/)).toBeTruthy();
  fireEvent.change(within(r).getByLabelText("Motivo"), { target: { value: "dispositivo_perso" } });
  expect(conferma.disabled).toBe(false);
  fireEvent.click(conferma);
  await within(r).findByText("Fatto: dispositivo revocato.");
  const c = s.registro.filter((x) => x.percorso.endsWith("/revoke"));
  expect(c).toHaveLength(1);
  expect(c[0]?.corpo).toEqual({ reason_code: "dispositivo_perso" });
  expect(within(r).queryByRole("button", { name: /Revoca il dispositivo/ })).toBeNull(); // ora è revocato
});

test("wipe: avviso sui dati non sincronizzati e sulla revoca offline, motivo e dichiarazione obbligatori, poi lo stato «richiesto»", async () => {
  const s = await entra();
  const r = await apriDettaglio("Omar Neri");
  fireEvent.click(await within(r).findByRole("button", { name: /Cancella i dati sul dispositivo/ })); // attende il caricamento dei telefoni
  expect(s.registro.filter((c) => c.percorso.endsWith("/wipe"))).toHaveLength(0);
  expect(within(r).getByText(/attività non ancora sincronizzate .* vanno perse/)).toBeTruthy();
  expect(within(r).getByText(/non è istantanea: avviene solo quando si collega/)).toBeTruthy();
  expect(within(r).getByText(/non si può annullare/, { selector: "li" })).toBeTruthy();
  const conferma = within(r).getByRole("button", { name: "Conferma: cancella i dati sul telefono" }) as HTMLButtonElement;
  expect(conferma.disabled).toBe(true);
  fireEvent.change(within(r).getByLabelText("Motivo"), { target: { value: "dispositivo_rubato" } });
  expect(conferma.disabled).toBe(true); // manca la dichiarazione del rischio
  fireEvent.click(within(r).getByRole("checkbox", { name: /Ho capito che le attività non ancora sincronizzate andranno perse/ }));
  expect(conferma.disabled).toBe(false);
  fireEvent.click(conferma);
  fireEvent.click(conferma);
  await within(r).findByText(/Fatto: cancellazione richiesta\. I dati restano sul telefono finché non si collega/);
  const c = s.registro.filter((x) => x.percorso.endsWith("/wipe"));
  expect(c).toHaveLength(1);
  expect(c[0]?.percorso).toBe(`/${idAccount(2)}/devices/${ID_DISPOSITIVO(1)}/wipe`);
  expect(c[0]?.corpo).toEqual({ reason_code: "dispositivo_rubato", unsynced_risk_acknowledged: true });
  expect(within(tabella(r, /Telefoni registrati/)).getByText(/Richiesto il .*non l'ha ancora ricevuto/)).toBeTruthy();
  expect(within(r).queryByRole("button", { name: /Cancella i dati sul dispositivo/ })).toBeNull();
});

test("403 sulla lettura: testo senza dettagli e nessun elenco mostrato", async () => {
  const s = await entra();
  s.forzati.set("GET sessions", 403);
  const r = await apriDettaglio("Omar Neri");
  await within(r).findByText("Errore: il tuo accesso non consente questa operazione.");
  expect(within(r).queryByRole("table", { name: /Sessioni attive/ })).toBeNull();
  expect(within(r).getByRole("button", { name: "Riprova a leggere le sessioni" })).toBeTruthy();
});

test("403 sul wipe: testo senza dettagli, il pannello si chiude e il wipe non risulta richiesto", async () => {
  const s = await entra();
  const r = await apriDettaglio("Omar Neri");
  s.forzati.set("POST wipe", 403);
  fireEvent.click(await within(r).findByRole("button", { name: /Cancella i dati sul dispositivo/ })); // attende il caricamento dei telefoni
  fireEvent.change(within(r).getByLabelText("Motivo"), { target: { value: "cessazione_uso" } });
  fireEvent.click(within(r).getByRole("checkbox"));
  fireEvent.click(within(r).getByRole("button", { name: "Conferma: cancella i dati sul telefono" }));
  await within(r).findByText("Errore: il tuo accesso non consente questa operazione.");
  expect(within(r).queryByRole("button", { name: "Conferma: cancella i dati sul telefono" })).toBeNull();
  expect(within(tabella(r, /Telefoni registrati/)).getAllByText("Nessuna richiesta")).toHaveLength(1);
  expect(within(r).queryByText(/Fatto/)).toBeNull();
});

test("403 sulla revoca di tutte le sessioni e 503 sul wipe: messaggi tradotti, mai «Fatto»", async () => {
  const s = await entra();
  const r = await apriDettaglio("Omar Neri");
  s.forzati.set("POST revoke-all", 403);
  fireEvent.click(within(r).getByRole("button", { name: "Chiudi tutte le sessioni" }));
  fireEvent.click(within(r).getByRole("button", { name: "Conferma: chiudi tutte le sessioni" }));
  await within(r).findByText("Errore: il tuo accesso non consente questa operazione.");
  expect(within(r).queryByText(/Fatto/)).toBeNull();
  s.forzati.set("POST wipe", 503);
  fireEvent.click(await within(r).findByRole("button", { name: /Cancella i dati sul dispositivo/ })); // attende il caricamento dei telefoni
  fireEvent.change(within(r).getByLabelText("Motivo"), { target: { value: "dispositivo_perso" } });
  fireEvent.click(within(r).getByRole("checkbox"));
  fireEvent.click(within(r).getByRole("button", { name: "Conferma: cancella i dati sul telefono" }));
  await within(r).findByText(/il servizio non è disponibile/);
});

test("422 sul wipe: nessun codice tecnico verso l'utente", async () => {
  const s = await entra();
  const r = await apriDettaglio("Omar Neri");
  s.forzati.set("POST wipe", 422);
  fireEvent.click(await within(r).findByRole("button", { name: /Cancella i dati sul dispositivo/ })); // attende il caricamento dei telefoni
  fireEvent.change(within(r).getByLabelText("Motivo"), { target: { value: "dispositivo_perso" } });
  fireEvent.click(within(r).getByRole("checkbox"));
  fireEvent.click(within(r).getByRole("button", { name: "Conferma: cancella i dati sul telefono" }));
  const m = await within(r).findByRole("alert");
  expect(m.textContent).toMatch(/^Errore: /);
  expect(m.textContent).not.toMatch(/errore_forzato|literal_error|unsynced/);
});

test("401 durante una revoca: si torna all'accesso", async () => {
  const s = await entra();
  const r = await apriDettaglio("Omar Neri");
  s.forzati.set("POST revoke-all", 401);
  fireEvent.click(within(r).getByRole("button", { name: "Chiudi tutte le sessioni" }));
  fireEvent.click(within(r).getByRole("button", { name: "Conferma: chiudi tutte le sessioni" }));
  await screen.findByRole("button", { name: "Accedi" });
  expect(screen.getByText(/Sessione scaduta/)).toBeTruthy();
});

test("nessun dato di sessioni e dispositivi in storage o console", async () => {
  const spie = (["log", "info", "warn", "error", "debug"] as const).map((m) => vi.spyOn(console, m).mockImplementation(() => {}));
  await entra();
  const r = await apriDettaglio("Omar Neri");
  fireEvent.click(await within(r).findByRole("button", { name: "Chiudi tutte le sessioni" })); // i dati arrivano dopo la regione
  fireEvent.click(within(r).getByRole("button", { name: "Conferma: chiudi tutte le sessioni" }));
  await within(r).findByText(/Fatto: chiuse/);
  const tutto = JSON.stringify({ ...localStorage }) + JSON.stringify({ ...sessionStorage });
  for (const x of [ID_SESSIONE(2), ID_DISPOSITIVO(1), "Telefono di servizio"]) expect(tutto).not.toContain(x);
  for (const sp of spie) expect(sp).not.toHaveBeenCalled();
});
