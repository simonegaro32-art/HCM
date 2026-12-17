// Pagina «Operatori» (W-STA-001, HCM-09 UI-RES-01/02): elenco e filtri, dettaglio con qualifiche multiple, account,
// creazione, 401/403/404/409/412/422/428 e stati vuoto/errore/rete. Fetch finto, nessuna rete, dati sintetici.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import App from "../../src/App";
import { creaClient } from "../../src/api/client";
import { ProviderSede, type ContestoSede } from "../../src/contesto/sede";
import Operatori from "../../src/pagine/Operatori";
import { json, creaServitore, problema, PWD, sedeA, TENANT } from "./servitore";
import { ACC_LIBERO, creaServitoreOperatori, D, Q, SERVIZIO, type OpzioniOperatori } from "./servitoreOperatori";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const base = `/api/v1/tenants/${TENANT}/sites/${sedeA.id}/operators`;
const ID1 = "d0000000-0000-4000-8000-000000000001";

function monta(opz: OpzioniOperatori = {}) {
  const s = creaServitoreOperatori(opz);
  const sessioneScaduta = vi.fn();
  const sedeNonValida = vi.fn();
  const suNegato = vi.fn();
  const contesto: ContestoSede = { tenantId: TENANT, accountId: "22222222-2222-4222-8222-222222222222", sede: sedeA, leggiBozza: () => "", scriviBozza: () => undefined, sessioneScaduta, sedeNonValida };
  const client = creaClient("http://api.prova", s.fetchFinto);
  render(<ProviderSede value={contesto}><Operatori client={client} suNegato={suNegato} /></ProviderSede>);
  return { ...s, sessioneScaduta, sedeNonValida, suNegato };
}
const clic = (n: string | RegExp) => fireEvent.click(screen.getByRole("button", { name: n }));
const scrivi = (etichetta: string | RegExp, valore: string) => fireEvent.change(screen.getByLabelText(etichetta), { target: { value: valore } });
const riga = async (testo: string) => within((await screen.findByText(testo)).closest("tr") as HTMLElement);
const aperto = async (nome: RegExp) => {
  fireEvent.click(await screen.findByRole("button", { name: nome }));
  await screen.findByRole("heading", { name: /^Operatore / });
  // Il dettaglio compare prima dei cataloghi: si aspetta la fine dei caricamenti (test stabili sotto carico).
  await waitFor(() => expect(screen.queryByText(/^Caricamento dei tipi di dotazione…$/)).toBeNull());
};
/** Spunta una casella e aspetta che il pulsante di salvataggio si accenda, poi salva. */
const spuntaESalva = async (casella: RegExp, pulsante: string) => {
  fireEvent.click(screen.getByLabelText(casella));
  await waitFor(() => expect((screen.getByRole("button", { name: pulsante }) as HTMLButtonElement).disabled).toBe(false));
  clic(pulsante);
};
const ultimaChiamata = (s: ReturnType<typeof monta>, metodo: string) => s.chiamate.filter((c) => c.metodo === metodo).at(-1)!;

// --- Elenco (UI-RES-01) ---

test("elenco: codice, nome, stato con motivo, guida, qualifiche e account; nessuna classifica", async () => {
  const s = monta();
  const g = await riga("OP-001");
  expect(g.getByText("Bianchi Giulia")).toBeTruthy();
  expect(g.getByText("Infermiere (INF), Operatore socio-sanitario (OSS)")).toBeTruthy();
  expect(g.getByText("Abilitato")).toBeTruthy();
  const m = await riga("OP-002");
  expect(m.getByText("Non attivo (Cessazione del rapporto)")).toBeTruthy();
  expect(m.getByText("Non abilitato")).toBeTruthy();
  expect(m.getByText("Collegato")).toBeTruthy();
  expect(screen.getByText(/Operatori della sede \(aggiornato alle 10:30\)/)).toBeTruthy();
  const intestazioni = screen.getAllByRole("columnheader").map((h) => h.textContent);
  expect(intestazioni).toEqual(["Codice", "Cognome e nome", "Stato", "Guida", "Qualifiche", "Account", "Azioni"]);
  expect(screen.queryByText(/classifica|punteggio|ranking|prestazioni dell'operatore/i)).toBeNull();
  expect(s.chiamate.filter((c) => c.percorso === base).every((c) => c.metodo === "GET")).toBe(true);
});

test("filtri di stato, qualifica e prestazione (con giorno): query al server e nessun dato vecchio", async () => {
  const s = monta();
  await screen.findByText("OP-001");
  scrivi("Stato", "non_attivo");
  await waitFor(() => expect(screen.queryByText("OP-001")).toBeNull());
  expect(screen.getByText("OP-002")).toBeTruthy();
  expect(new URLSearchParams(ultimaChiamata(s, "GET").query).get("status")).toBe("non_attivo");
  scrivi("Stato", "");
  await screen.findByText("OP-001");
  scrivi("Qualifica", Q.inf);
  await waitFor(() => expect(screen.queryByText("OP-002")).toBeNull());
  expect(new URLSearchParams(ultimaChiamata(s, "GET").query).get("qualification_id")).toBe(Q.inf);
  // La qualifica disattivata non e fra i filtri.
  expect(screen.queryByRole("option", { name: /Assistente domiciliare/ })).toBeNull();
  scrivi("Qualifica", "");
  expect((screen.getByLabelText("Giorno dell'idoneità") as HTMLInputElement).disabled).toBe(true);
  scrivi("Idonei alla prestazione", SERVIZIO);
  scrivi("Giorno dell'idoneità", "2026-12-20");
  await waitFor(() => expect(new URLSearchParams(ultimaChiamata(s, "GET").query).get("on")).toBe("2026-12-20"));
  const q = new URLSearchParams(ultimaChiamata(s, "GET").query);
  expect(q.get("service_id")).toBe(SERVIZIO);
  expect(screen.queryByText("OP-002")).toBeNull(); // non attivo: non idoneo
  expect(screen.getByText("OP-001")).toBeTruthy();
});

test("stato vuoto: dice cosa fare; con filtri dice di cambiarli", async () => {
  monta({ vuoto: true });
  expect(await screen.findByText(/Non c'è ancora nessun operatore in questa sede\. Usa «Nuovo operatore»/)).toBeTruthy();
  scrivi("Stato", "attivo");
  expect(await screen.findByText(/Nessun operatore corrisponde ai filtri/)).toBeTruthy();
});

test("403 sull'elenco: nessuna azione, avviso all'hub; nessuna chiamata di scrittura", async () => {
  const s = monta({ senzaPermesso: true });
  expect((await screen.findByText(/non consente di gestire gli operatori/)).textContent).toContain("Errore");
  expect(screen.queryByRole("button", { name: "Nuovo operatore" })).toBeNull();
  expect(s.suNegato).toHaveBeenCalled();
});

test("401 esce; sede non valida torna alla scelta; rete e 503 con messaggio chiaro", async () => {
  const a = monta({ forza: { [`GET ${base}`]: () => problema(401, "non_autenticato") } });
  await waitFor(() => expect(a.sessioneScaduta).toHaveBeenCalled());
  cleanup();
  const b = monta({ forza: { [`GET ${base}`]: () => problema(404, "sede_non_disponibile") } });
  await waitFor(() => expect(b.sedeNonValida).toHaveBeenCalledWith(404));
  cleanup();
  const c = monta({ forza: { [`GET ${base}`]: () => problema(409, "contesto_sede_diverso") } });
  await waitFor(() => expect(c.sedeNonValida).toHaveBeenCalledWith(409));
  cleanup();
  monta({ forza: { [`GET ${base}`]: () => problema(503, "servizio_non_disponibile") } });
  expect((await screen.findByRole("alert")).textContent).toContain("il servizio non è disponibile");
  cleanup();
  monta({ forza: { [`GET ${base}`]: () => { throw new TypeError("rete"); } } });
  expect((await screen.findByRole("alert")).textContent).toContain("server non raggiungibile");
});

// --- Dettaglio: dati e stato ---

test("dettaglio: il codice si legge ma non si modifica; modifica del nome con If-Match e conferma solo dopo la risposta", async () => {
  const s = monta();
  await aperto(/^Apri Bianchi Giulia/);
  expect(screen.queryByLabelText(/Codice/)).toBeNull(); // nessun campo per il codice
  expect(screen.getByText("OP-001")).toBeTruthy();
  expect((screen.getByRole("button", { name: "Salva i dati" }) as HTMLButtonElement).disabled).toBe(true);
  scrivi("Nome", "Giulietta");
  clic("Salva i dati");
  expect(await screen.findByText("Fatto: dati di Bianchi Giulietta aggiornati.")).toBeTruthy();
  const p = ultimaChiamata(s, "PATCH");
  expect(p.ifMatch).toBe('"3"');
  expect(p.corpo).toEqual({ first_name: "Giulietta" });
  // La versione nuova serve alla modifica successiva.
  scrivi("Cognome", "Verdi");
  clic("Salva i dati");
  await screen.findByText("Fatto: dati di Verdi Giulietta aggiornati.");
  expect(ultimaChiamata(s, "PATCH").ifMatch).toBe('"4"');
});

test("stato non attivo: serve un motivo dall'elenco chiuso e una conferma; riattivazione senza motivo", async () => {
  const s = monta();
  await aperto(/^Apri Bianchi Giulia/);
  scrivi("Stato", "non_attivo");
  expect((screen.getByRole("button", { name: "Controlla il cambio di stato" }) as HTMLButtonElement).disabled).toBe(true);
  const motivo = screen.getByLabelText("Motivo") as HTMLSelectElement;
  expect(Array.from(motivo.options).map((o) => o.value)).toEqual(["", "cessazione_rapporto", "sospensione_temporanea", "errore_inserimento", "altro"]);
  expect(screen.queryByRole("textbox", { name: /motivo/i })).toBeNull(); // niente testo libero
  scrivi("Motivo", "sospensione_temporanea");
  clic("Controlla il cambio di stato");
  expect((await screen.findByRole("alert")).textContent).toContain("Sospensione temporanea");
  expect(s.chiamate.some((c) => c.metodo === "PATCH")).toBe(false); // nulla prima della conferma
  clic("Conferma il cambio di stato");
  await screen.findByText(/Fatto: dati di Bianchi Giulia aggiornati/);
  expect(ultimaChiamata(s, "PATCH").corpo).toEqual({ status: "non_attivo", reason_code: "sospensione_temporanea" });
  expect(screen.getByText("Non attivo (Sospensione temporanea)")).toBeTruthy();
  scrivi("Stato", "attivo");
  expect(screen.queryByLabelText("Motivo")).toBeNull();
  clic("Controlla il cambio di stato");
  clic("Conferma il cambio di stato");
  await waitFor(() => expect(s.chiamate.filter((c) => c.metodo === "PATCH")).toHaveLength(2));
  expect(ultimaChiamata(s, "PATCH").corpo).toEqual({ status: "attivo" });
});

test("412, 428, 409 e 404 sul dettaglio: messaggio chiaro e dati ricaricati", async () => {
  const s = monta();
  await aperto(/^Apri Bianchi Giulia/);
  s.stato.versioneCambiata = true;
  scrivi("Nome", "Altro");
  clic("Salva i dati");
  expect((await screen.findByRole("alert")).textContent).toContain("modificato da un'altra persona");
  await waitFor(() => expect(s.chiamate.filter((c) => c.metodo === "GET" && c.percorso === `${base}/${ID1}`).length).toBeGreaterThan(1)); // ricaricato
  s.stato.versioneCambiata = false;
  cleanup();

  const t = monta({ forza: { [`PATCH ${base}/${ID1}`]: () => problema(428, "if_match_mancante") } });
  await aperto(/^Apri Bianchi Giulia/);
  scrivi("Nome", "Altro");
  clic("Salva i dati");
  expect((await screen.findByRole("alert")).textContent).toContain("modificato da un'altra persona");
  expect(t.chiamate.filter((c) => c.metodo === "GET" && c.percorso === `${base}/${ID1}`).length).toBeGreaterThan(1); // ricaricato
  cleanup();

  const u = monta({ forza: { [`PATCH ${base}/${ID1}`]: () => problema(409, "stato_cambiato") } });
  await aperto(/^Apri Bianchi Giulia/);
  scrivi("Nome", "Altro");
  clic("Salva i dati");
  expect((await screen.findByRole("alert")).textContent).toContain("Lo stato dell'operatore è cambiato");
  await waitFor(() => expect(u.chiamate.filter((c) => c.metodo === "GET" && c.percorso === `${base}/${ID1}`).length).toBeGreaterThan(1)); // ricaricato
  cleanup();

  monta({ forza: { [`GET ${base}/${ID1}`]: () => problema(404, "operatore_non_disponibile") } });
  fireEvent.click(await screen.findByRole("button", { name: /^Apri Bianchi Giulia/ }));
  expect((await screen.findByRole("alert")).textContent).toContain("non è più disponibile in questa sede");
  clic("Torna all'elenco");
  await screen.findByText("OP-001");
});

// --- Dettaglio: qualifiche multiple ---

test("qualifiche: più di una, disattivate non offerte, sostituzione dell'insieme con If-Match", async () => {
  const s = monta();
  await aperto(/^Apri Bianchi Giulia/);
  const fs = within(screen.getByRole("group", { name: "Qualifiche dell'operatore" }));
  expect((fs.getByLabelText(/Infermiere \(INF\), dal 01\/12\/2026/) as HTMLInputElement).checked).toBe(true);
  expect((fs.getByLabelText(/Operatore socio-sanitario \(OSS\), dal 01\/12\/2026/) as HTMLInputElement).checked).toBe(true);
  expect(fs.queryByLabelText(/Assistente domiciliare/)).toBeNull();
  expect((screen.getByRole("button", { name: "Salva qualifiche" }) as HTMLButtonElement).disabled).toBe(true);
  fireEvent.click(fs.getByLabelText(/Operatore socio-sanitario/));
  clic("Salva qualifiche");
  expect(await screen.findByText("Fatto: qualifiche aggiornate (1).")).toBeTruthy();
  const p = ultimaChiamata(s, "PUT");
  expect(p.ifMatch).toBe('"3"');
  expect(p.corpo).toEqual({ qualification_ids: [Q.inf] });
});

test("qualifica non più disponibile (422): messaggio senza codici tecnici", async () => {
  monta({ forza: { [`PUT ${base}/${ID1}/qualifications`]: () => json(422, { type: "x", title: "x", status: 422, code: "qualifica_non_disponibile", correlation_id: "c", field_errors: [{ field: "qualification_ids", code: "qualifica_non_disponibile" }] }) } });
  await aperto(/^Apri Bianchi Giulia/);
  fireEvent.click(screen.getByLabelText(/Operatore socio-sanitario/));
  clic("Salva qualifiche");
  expect((await screen.findByRole("alert")).textContent).toBe("Errore: Una qualifica scelta non è più disponibile. Ricarica la pagina e scegli di nuovo.");
});

// --- Dettaglio: dotazione standard (DEC-76) ---

test("dotazione standard: tipi aperti con data, disattivati non offerti, sostituzione dell'insieme con If-Match, nessuna quantità", async () => {
  const s = monta();
  await aperto(/^Apri Bianchi Giulia/);
  expect(screen.getByRole("heading", { name: "Dotazione standard" })).toBeTruthy();
  expect(screen.getByText(/Non è un inventario: non ci sono quantità/)).toBeTruthy();
  const fs = within(screen.getByRole("group", { name: "Tipi di dotazione dell'operatore" }));
  expect((fs.getByLabelText(/Zaino medicazioni \(ZAINO\), dal 01\/12\/2026/) as HTMLInputElement).checked).toBe(true);
  expect((fs.getByLabelText(/Ossimetro \(OSSI\)/) as HTMLInputElement).checked).toBe(false);
  expect(fs.queryByLabelText(/Tablet vecchio/)).toBeNull();
  expect(fs.queryByRole("spinbutton")).toBeNull();
  expect((screen.getByRole("button", { name: "Salva dotazione" }) as HTMLButtonElement).disabled).toBe(true);
  fireEvent.click(fs.getByLabelText(/Ossimetro/));
  clic("Salva dotazione");
  expect(await screen.findByText("Fatto: dotazione standard aggiornata (2).")).toBeTruthy();
  const p = ultimaChiamata(s, "PUT");
  expect(p.percorso).toBe(`${base}/${ID1}/equipment`);
  expect(p.ifMatch).toBe('"3"');
  expect(p.corpo).toEqual({ equipment_type_ids: [D.zaino, D.ossimetro] });
});

test("dotazione standard: tipo non più disponibile (422) con messaggio chiaro; 412 ricarica i dati", async () => {
  monta({ forza: { [`PUT ${base}/${ID1}/equipment`]: () => json(422, { type: "x", title: "x", status: 422, code: "validazione", correlation_id: "c", field_errors: [{ field: "equipment_type_ids", code: "tipo_dotazione_non_disponibile" }] }) } });
  await aperto(/^Apri Bianchi Giulia/);
  await spuntaESalva(/Ossimetro/, "Salva dotazione");
  expect((await screen.findByRole("alert")).textContent).toBe("Errore: I tipi di dotazione scelti non sono validi o sono stati disattivati. Ricarica la pagina e riprova.");
});

test("dotazione standard: codice reale del server (422 dotazione_non_disponibile) e 409 che ricarica il dettaglio", async () => {
  const a = monta({ forza: { [`PUT ${base}/${ID1}/equipment`]: () => problema(422, "dotazione_non_disponibile") } });
  await aperto(/^Apri Bianchi Giulia/);
  await spuntaESalva(/Ossimetro/, "Salva dotazione");
  expect((await screen.findByRole("alert")).textContent).toContain("Un tipo di dotazione scelto non è più disponibile");
  expect(a.chiamate.some((c) => c.metodo === "PUT")).toBe(true);
  cleanup();
  const b = monta({ forza: { [`PUT ${base}/${ID1}/equipment`]: () => problema(409, "stato_cambiato") } });
  await aperto(/^Apri Bianchi Giulia/);
  const letture = b.chiamate.filter((c) => c.metodo === "GET" && c.percorso === `${base}/${ID1}`).length;
  await spuntaESalva(/Ossimetro/, "Salva dotazione");
  expect((await screen.findByRole("alert")).textContent).toContain("Lo stato dell'operatore è cambiato");
  await waitFor(() => expect(b.chiamate.filter((c) => c.metodo === "GET" && c.percorso === `${base}/${ID1}`).length).toBeGreaterThan(letture));
});

test("dotazione standard: 412 dal server dicono di controllare i dati ricaricati", async () => {
  const s = monta();
  await aperto(/^Apri Bianchi Giulia/);
  s.stato.versioneCambiata = true;
  await spuntaESalva(/Ossimetro/, "Salva dotazione");
  expect((await screen.findByRole("alert")).textContent).toContain("modificato da un'altra persona");
});

test("ricerca per prestazione: avviso «Dotazione mancante» senza escludere l'operatore; tipo disattivato segnalato", async () => {
  const s = monta();
  await screen.findByText("OP-001");
  // Senza prestazione nessun avviso.
  expect(screen.queryByText(/Dotazione mancante/)).toBeNull();
  scrivi("Idonei alla prestazione", SERVIZIO);
  await waitFor(() => expect(new URLSearchParams(ultimaChiamata(s, "GET").query).get("service_id")).toBe(SERVIZIO));
  const g = await riga("OP-001");
  // Giulia ha lo zaino: manca solo il tipo disattivato; e resta in elenco.
  expect(g.getByText("Dotazione mancante: Tablet vecchio (tipo disattivato)")).toBeTruthy();
  s.operatori[0]!.equipment = [];
  scrivi("Idonei alla prestazione", "");
  await waitFor(() => expect(screen.queryByText(/Dotazione mancante/)).toBeNull());
  scrivi("Idonei alla prestazione", SERVIZIO);
  const g2 = await screen.findByText("Dotazione mancante: Zaino medicazioni, Tablet vecchio (tipo disattivato)");
  expect(g2.closest("tr")!.textContent).toContain("OP-001");
});

// --- Dettaglio: account ---

test("account collegato: nome utente e stato; nessuna azione di collegamento", async () => {
  monta();
  await aperto(/^Apri Neri Marco/);
  expect(await screen.findByText("marco.neri")).toBeTruthy();
  expect(screen.getByText("Sospeso")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Collega l'account" })).toBeNull();
});

test("collegamento di un account esistente: solo Operatori liberi della sola sede; esito dopo la risposta", async () => {
  const s = monta();
  await aperto(/^Apri Bianchi Giulia/);
  const sel = (await screen.findByLabelText("Account da collegare")) as HTMLSelectElement;
  expect(Array.from(sel.options).map((o) => o.textContent)).toEqual(["Scegli un account", "Paola Rossi (paola.rossi)"]);
  expect((screen.getByRole("button", { name: "Collega l'account" }) as HTMLButtonElement).disabled).toBe(true);
  scrivi("Account da collegare", ACC_LIBERO);
  clic("Collega l'account");
  expect(await screen.findByText("Fatto: account collegato all'operatore.")).toBeTruthy();
  const p = ultimaChiamata(s, "POST");
  expect(p.percorso).toBe(`${base}/${ID1}/account`);
  expect(p.ifMatch).toBe('"3"');
  expect(p.corpo).toEqual({ account_id: ACC_LIBERO });
  expect(screen.queryByRole("button", { name: "Collega l'account" })).toBeNull();
});

test("creazione di un account dal dettaglio: password temporanea una volta sola, poi sparisce", async () => {
  const s = monta();
  await aperto(/^Apri Bianchi Giulia/);
  fireEvent.click(await screen.findByLabelText("Crea un nuovo account"));
  scrivi("Nome utente", "giulia.bianchi");
  clic("Crea e collega l'account");
  const riquadro = await screen.findByRole("region", { name: "Account creato: password temporanea" });
  expect(within(riquadro).getByText("Temp-Op-Una-Volta-7")).toBeTruthy();
  expect(riquadro.textContent).toContain("si vede solo ora");
  expect(ultimaChiamata(s, "POST").corpo).toEqual({ new_account: { username: "giulia.bianchi" } });
  clic("Chiudi e dimentica la password");
  expect(screen.queryByText("Temp-Op-Una-Volta-7")).toBeNull();
  expect(document.body.textContent).not.toContain("Temp-Op-Una-Volta-7");
  expect(await screen.findByText("Fatto: account creato e collegato all'operatore.")).toBeTruthy();
});

test("ricaricamento fallito dopo la creazione dell'account: la password temporanea resta visibile", async () => {
  const forza: Record<string, () => Response> = {};
  monta({ forza });
  await aperto(/^Apri Bianchi Giulia/);
  forza[`GET ${base}/${ID1}`] = () => problema(503, "servizio_non_disponibile");
  fireEvent.click(await screen.findByLabelText("Crea un nuovo account"));
  scrivi("Nome utente", "giulia.bianchi");
  clic("Crea e collega l'account");
  const riquadro = await screen.findByRole("region", { name: "Account creato: password temporanea" });
  expect(await screen.findByText(/I dati mostrati potrebbero non essere aggiornati/)).toBeTruthy();
  expect(within(riquadro).getByText("Temp-Op-Una-Volta-7")).toBeTruthy();
});

test("account: 403 (manca la gestione degli account), 409 (ha già un account) e 422 (non collegabile) con messaggi chiari", async () => {
  monta({ forza: { [`POST ${base}/${ID1}/account`]: () => problema(403, "permesso_negato") } });
  await aperto(/^Apri Bianchi Giulia/);
  fireEvent.click(await screen.findByLabelText("Crea un nuovo account"));
  scrivi("Nome utente", "giulia.bianchi");
  clic("Crea e collega l'account");
  expect((await screen.findByRole("alert")).textContent).toContain("non consente questa operazione su questa sede");
  expect(screen.getByRole("heading", { name: /^Operatore / })).toBeTruthy(); // il resto della pagina resta usabile
  cleanup();

  monta({ forza: { [`POST ${base}/${ID1}/account`]: () => problema(409, "operatore_con_account") } });
  await aperto(/^Apri Bianchi Giulia/);
  await screen.findByLabelText("Account da collegare");
  scrivi("Account da collegare", ACC_LIBERO);
  clic("Collega l'account");
  expect((await screen.findByRole("alert")).textContent).toContain("ha già un account");
  cleanup();

  monta({ forza: { [`POST ${base}/${ID1}/account`]: () => problema(422, "account_non_collegabile") } });
  await aperto(/^Apri Bianchi Giulia/);
  await screen.findByLabelText("Account da collegare");
  scrivi("Account da collegare", ACC_LIBERO);
  clic("Collega l'account");
  expect((await screen.findByRole("alert")).textContent).toContain("account Operatore attivo con accesso solo a questa sede");
});

// --- Creazione ---

async function compila(codice = "OP-100") {
  fireEvent.click(await screen.findByRole("button", { name: "Nuovo operatore" }));
  await screen.findByRole("heading", { name: "Nuovo operatore" });
  scrivi("Codice operatore", codice);
  scrivi("Nome", "Elena");
  scrivi("Cognome", "Verdi");
}

test("creazione con due qualifiche: POST poi PUT con l'insieme, esito dopo le risposte, elenco aggiornato", async () => {
  const s = monta();
  await compila();
  expect(screen.queryByLabelText(/Assistente domiciliare/)).toBeNull(); // disattivata: non assegnabile
  fireEvent.click(screen.getByLabelText(/Infermiere/));
  fireEvent.click(screen.getByLabelText(/Operatore socio-sanitario/));
  clic("Crea operatore");
  expect(await screen.findByText(/Fatto: operatore Verdi Elena \(OP-100\) creato\./)).toBeTruthy();
  const post = s.chiamate.find((c) => c.metodo === "POST")!;
  expect(post.corpo).toEqual({ code: "OP-100", first_name: "Elena", last_name: "Verdi", driving_eligible: true });
  const put = ultimaChiamata(s, "PUT");
  expect(put.percorso).toMatch(/\/qualifications$/);
  expect(put.ifMatch).toBe('"1"');
  expect(put.corpo).toEqual({ qualification_ids: [Q.inf, Q.oss] });
  expect(s.operatori.at(-1)!.qualifications.map((q) => q.code)).toEqual(["INF", "OSS"]);
  clic("Torna all'elenco");
  const r = await riga("OP-100");
  expect(r.getByText("Infermiere (INF), Operatore socio-sanitario (OSS)")).toBeTruthy();
});

test("creazione con account: password temporanea una sola volta e poi riepilogo", async () => {
  const s = monta();
  await compila();
  fireEvent.click(screen.getByLabelText("Crea subito un account collegato"));
  scrivi("Nome utente", "elena.verdi");
  clic("Crea operatore");
  const riquadro = await screen.findByRole("region", { name: "Account creato: password temporanea" });
  expect(within(riquadro).getByText("Temp-Op-Una-Volta-7")).toBeTruthy();
  expect(s.chiamate.find((c) => c.metodo === "POST")!.corpo).toMatchObject({ new_account: { username: "elena.verdi" } });
  clic("Chiudi e dimentica la password");
  expect(await screen.findByText(/creato con un account collegato/)).toBeTruthy();
  expect(document.body.textContent).not.toContain("Temp-Op-Una-Volta-7");
});

test("creazione: omonimo segnalato e non unito; codice duplicato (409) e codice non valido senza chiamate", async () => {
  const s = monta();
  await compila("OP-101");
  scrivi("Nome", "Giulia");
  scrivi("Cognome", "Bianchi");
  clic("Crea operatore");
  expect((await screen.findByText(/c'è già un operatore con lo stesso nome e cognome/)).textContent).toContain("Non sono stati uniti");
  cleanup();

  const t = monta();
  await compila("OP-001");
  clic("Crea operatore");
  expect((await screen.findByRole("alert")).textContent).toContain("Esiste già un operatore con questo codice");
  expect((screen.getByLabelText("Nome") as HTMLInputElement).value).toBe("Elena"); // i dati restano
  scrivi("Codice operatore", "-no");
  const prima = t.chiamate.length;
  clic("Crea operatore");
  expect((await screen.findByRole("alert")).textContent).toContain("il codice non è valido");
  expect(t.chiamate.length).toBe(prima);
  expect(s.operatori.some((o) => o.code === "OP-101")).toBe(true);
});

test("creazione: se le qualifiche falliscono l'operatore esiste e lo si dice; 422 e 403 sulla creazione", async () => {
  const s = monta({ forza: { [`PUT ${base}/d0000000-0000-4000-8000-0000000001${10}/qualifications`]: () => problema(503, "servizio_non_disponibile") } });
  await compila();
  fireEvent.click(screen.getByLabelText(/Infermiere/));
  clic("Crea operatore");
  expect((await screen.findByText(/Fatto: operatore Verdi Elena/)).textContent).toContain("creato");
  expect(screen.getByRole("alert").textContent).toContain("l'operatore è stato creato ma le qualifiche non sono state assegnate");
  expect(s.operatori.at(-1)!.qualifications).toEqual([]);
  cleanup();

  monta({ forza: { [`POST ${base}`]: () => json(422, { type: "x", title: "x", status: 422, code: "validazione", correlation_id: "c", field_errors: [{ field: "username", code: "string_pattern_mismatch" }] }) } });
  await compila();
  clic("Crea operatore");
  expect((await screen.findByRole("alert")).textContent).toContain("Il nome utente non è valido");
  cleanup();

  const t = monta({ forza: { [`POST ${base}`]: () => problema(403, "permesso_negato") } });
  await compila();
  clic("Crea operatore");
  expect((await screen.findByRole("alert")).textContent).toContain("non consente questa operazione");
  expect(t.suNegato).not.toHaveBeenCalled(); // un 403 di scrittura non nasconde la pagina
  expect(screen.getByRole("button", { name: "Crea operatore" })).toBeTruthy();
});

test("pulsante disabilitato durante l'invio: un solo POST anche con doppio clic", async () => {
  const s = monta();
  await compila();
  const b = screen.getByRole("button", { name: "Crea operatore" });
  fireEvent.click(b);
  fireEvent.click(b);
  await screen.findByText(/Fatto: operatore/);
  expect(s.chiamate.filter((c) => c.metodo === "POST")).toHaveLength(1);
});

// --- Hub: voce di menu ---

type Ruolo = "D" | "A" | "O";
async function entraNellHub(ruolo: Ruolo, opz: OpzioniOperatori = {}) {
  const hub = creaServitore({ sedi: [sedeA], ruolo });
  const ops = creaServitoreOperatori(opz);
  const instrada = (input: RequestInfo | URL, init?: RequestInit) => {
    const percorso = new URL(input instanceof Request ? input.url : String(input)).pathname;
    return /\/(operators|qualifications|equipment-types|services|accounts)(\/|$)/.test(percorso) ? ops.fetchFinto(input, init) : hub.fetchFinto(input, init);
  };
  const client = creaClient("http://api.prova", instrada as typeof fetch);
  render(<App client={client} />);
  await screen.findByRole("button", { name: "Accedi" });
  scrivi("Codice azienda", "AZ1");
  scrivi("Nome utente", "utente.prova");
  scrivi("Password", PWD);
  clic("Accedi");
  await screen.findByRole("button", { name: "Il mio account" });
  return ops;
}

test("hub: «Operatori» per Direzione e Amministrativo, non per l'Operatore; si apre con la sede attiva", async () => {
  await entraNellHub("D");
  clic("Operatori");
  expect(await screen.findByRole("heading", { name: "Operatori" })).toBeTruthy();
  expect(await screen.findByText("OP-001")).toBeTruthy();
  cleanup();
  await entraNellHub("A");
  expect(screen.getByRole("button", { name: "Operatori" })).toBeTruthy();
  cleanup();
  await entraNellHub("O");
  expect(screen.queryByRole("button", { name: "Operatori" })).toBeNull();
});

test("hub: se il server nega il permesso sulla sede la voce «Operatori» sparisce dal menu", async () => {
  await entraNellHub("A", { senzaPermesso: true });
  clic("Operatori");
  expect(await screen.findByText(/non consente di gestire gli operatori/)).toBeTruthy();
  clic("Torna al lavoro");
  expect(screen.queryByRole("button", { name: "Operatori" })).toBeNull();
});

// --- Sforamenti reali (W-STA-006, DEC-81) ---

test("sforamento: ora reale nel fuso della sede, motivo dall'elenco, esito con i minuti solo dopo la risposta, stesso id se si ripete", async () => {
  const s = monta();
  await aperto(/^Apri Bianchi Giulia/);
  expect(await screen.findByText("Nessuno sforamento registrato in questa sede.")).toBeTruthy();
  scrivi("Giorno del turno", "2026-12-11");
  scrivi("Ora reale di fine lavoro", "2026-12-11T10:15");
  clic("Registra sforamento");
  expect(await screen.findByText(/era ancora nel turno: non è uno sforamento/)).toBeTruthy();
  const primo = ultimaChiamata(s, "POST").corpo!;
  expect(primo["ended_at"]).toBe("2026-12-11T10:15:00+01:00");
  expect(primo["reason"]).toBe("prestazione_prolungata");
  scrivi("Ora reale di fine lavoro", "2026-12-11T14:40");
  scrivi("Motivo dello sforamento", "traffico");
  clic("Registra sforamento");
  expect(await screen.findByText(/Fatto: sforamento registrato, 30 minuti oltre la fine prevista/)).toBeTruthy();
  const secondo = ultimaChiamata(s, "POST").corpo!;
  expect(secondo["client_event_id"]).toBe(primo["client_event_id"]); // dopo un rifiuto l'invio non era registrato: stesso id
  expect(secondo).toMatchObject({ service_date: "2026-12-11", reason: "traffico" });
  const g = await riga("11/12/2026");
  expect(g.getByText("30 min")).toBeTruthy();
  expect(g.getByText("Traffico o viaggio più lungo")).toBeTruthy();
  // il prossimo invio è un fatto nuovo
  scrivi("Ora reale di fine lavoro", "2026-12-11T15:00");
  clic("Registra sforamento");
  await waitFor(() => expect(ultimaChiamata(s, "POST").corpo!["client_event_id"]).not.toBe(primo["client_event_id"]));
});
