// Pagina «Conflitti operativi» (W-VIS-001, W-VIS-002, UI-VIS-11): elenco, filtri, dettaglio, rimedi in anteprima, verifica con
// conferma, errori, permesso negato, voce di menu col numero degli aperti. Fetch finto, nessuna rete.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import App from "../../src/App";
import { creaClient } from "../../src/api/client";
import { altriMotivi, CAUSE, testoCausa } from "../../src/conflitti/testi";
import { ProviderSede, type ContestoSede } from "../../src/contesto/sede";
import Conflitti from "../../src/pagine/Conflitti";
import { creaServitore, json, problema, sedeA, TENANT } from "./servitore";
import { conflitto, creaServitoreConflitti, OPA, registrazione, RIC, rimedio, type OpzioniConflitti } from "./servitoreConflitti";
import { creaServitoreRichieste } from "./servitoreRichieste";
import { haPagina, vaiA } from "./menu";

beforeEach(() => { for (const m of ["log", "info", "warn", "error", "debug"] as const) vi.spyOn(console, m).mockImplementation(() => undefined); });
afterEach(() => { cleanup(); vi.restoreAllMocks(); localStorage.clear(); sessionStorage.clear(); });

const clic = (n: string | RegExp) => fireEvent.click(screen.getByRole("button", { name: n }));
function monta(opz: OpzioniConflitti = {}) {
  const s = creaServitoreConflitti(opz);
  const prop = { suNegato: vi.fn(), suAperti: vi.fn(), suApriRichiesta: vi.fn(), suApriVisita: vi.fn() };
  const contesto: ContestoSede = { tenantId: TENANT, accountId: "22222222-2222-4222-8222-222222222222", sede: sedeA, leggiBozza: () => "", scriviBozza: () => undefined, sessioneScaduta: vi.fn(), sedeNonValida: vi.fn() };
  render(<ProviderSede value={contesto}><Conflitti client={creaClient("http://api.prova", s.fetchFinto)} {...prop} /></ProviderSede>);
  return { ...s, ...prop, contesto };
}
const apri = async (nome: RegExp) => { fireEvent.click(await screen.findByRole("button", { name: nome })); await screen.findByRole("heading", { name: /^Conflitto:/ }); };

test("elenco: solo gli aperti, causa, risorsa, visita confermata distinta dalla fattibilita, numero e ora di lettura", async () => {
  const s = monta();
  const riga = (await screen.findByRole("rowheader", { name: "Veicolo fermato dopo la conferma" })).closest("tr") as HTMLElement;
  await within(riga).findByText("Veicolo MEZZO-1");
  expect(within(riga).getByText(/Confermata per il 21\/12\/2026.*09:00/)).toBeTruthy();
  expect(within(riga).getByText("Non fattibile (!)")).toBeTruthy();
  expect(screen.getByRole("rowheader", { name: "Scadenza vicina" })).toBeTruthy();
  expect(screen.getAllByRole("row")).toHaveLength(3);
  expect(screen.getByRole("table", { name: /aggiornato alle 10:00/ })).toBeTruthy();
  expect(s.suAperti).toHaveBeenCalledWith(2);
  expect(s.chiamate.find((c) => c.percorso === s.base)!.query).toContain("state=aperto");
});

test("filtri: stato e causa vanno al server; vuoto coi filtri dice cosa fare; «Togli i filtri» torna agli aperti", async () => {
  const s = monta();
  await screen.findByRole("table");
  fireEvent.change(screen.getByLabelText("Stato"), { target: { value: "" } });
  await waitFor(() => expect(screen.getAllByRole("row")).toHaveLength(4));
  fireEvent.change(screen.getByLabelText("Causa"), { target: { value: "in_pausa" } });
  await screen.findByText(/Nessun conflitto corrisponde ai filtri/);
  expect(s.chiamate.at(-1)!.query).toMatch(/state=tutti.*cause=in_pausa/);
  expect(window.location.search).toBe("");
  clic("Togli i filtri");
  await waitFor(() => expect(screen.getAllByRole("row")).toHaveLength(3));
});

test("nessun conflitto: lo dice; altre pagine si aggiungono senza doppioni", async () => {
  monta({ conflitti: [] });
  await screen.findByText(/Nessun conflitto aperto in questa sede/);
  cleanup();
  monta({ conflitti: [1, 2, 3].map((n) => conflitto(n)), pagina: 2 });
  await waitFor(() => expect(screen.getAllByRole("row")).toHaveLength(3));
  clic("Mostra altri conflitti");
  await waitFor(() => expect(screen.getAllByRole("row")).toHaveLength(4));
  expect(screen.queryByRole("button", { name: "Mostra altri conflitti" })).toBeNull();
});

test("«Cerca rimedi»: anteprime con orari, veicolo e squadra; dice che nulla e salvato; per usarne una si passa dalla modifica assistita", async () => {
  const s = monta({ rimedi: [rimedio("veicolo"), rimedio("slot", undefined, "2026-12-21T09:00:00Z")] });
  await apri(/^Apri il conflitto: Veicolo fermato/);
  expect(document.activeElement).toBe(screen.getByRole("heading", { name: /^Conflitto:/ }));
  expect(screen.getByText(/La visita resta confermata/)).toBeTruthy();
  clic("Cerca rimedi");
  await screen.findByRole("heading", { name: "Rimedi trovati: 2" });
  expect(screen.getByText("Altro veicolo")).toBeTruthy();
  expect(screen.getByText("Altro orario")).toBeTruthy();
  await waitFor(() => expect(screen.getAllByText("Veicolo MEZZO-2")).toHaveLength(2));
  expect(screen.getAllByText("Equipaggio: Anna Neri (conducente)")).toHaveLength(2);
  expect(screen.getByText(/nulla è stato salvato e la visita non è cambiata/)).toBeTruthy();
  expect(screen.getAllByRole("button", { name: /^Usa il rimedio/ })).toHaveLength(2);
  expect(screen.queryByRole("button", { name: /^Conferma/ })).toBeNull();
  expect(s.chiamate.filter((c) => c.metodo === "POST").map((c) => c.percorso)).toEqual([`${s.base}/${s.conflitti[0]!.id}/search-remedies`]);
});

test("rimedi: nessuno con i motivi, oppure visita di nuovo fattibile", async () => {
  monta();
  await apri(/^Apri il conflitto: Veicolo fermato/);
  clic("Cerca rimedi");
  await screen.findByText(/non è stato trovato un altro veicolo, operatore o orario.*Motivi: Veicolo fermato dopo la conferma; Veicolo non disponibile/);
  cleanup();
  monta({ fattibile: true });
  await apri(/^Apri il conflitto: Veicolo fermato/);
  clic("Cerca rimedi");
  await screen.findByText(/adesso è fattibile così com'è/);
});

test("«Segna verificato»: chiede conferma, manda If-Match, dice «fatto» solo dopo la risposta e rilegge l'elenco", async () => {
  let libera: () => void = () => undefined;
  const attesa = new Promise<void>((r) => { libera = r; });
  const c = conflitto(1);
  const percorso = `/api/v1/tenants/${TENANT}/sites/${sedeA.id}/planning/conflicts/${c.id}/verify`;
  const s = monta({ conflitti: [c], fattibile: true, forza: { [`POST ${percorso}`]: async () => { await attesa; c.state = "verificato"; return json(200, c); } } });
  await apri(/^Apri il conflitto/);
  clic("Segna verificato");
  expect(s.chiamate.some((x) => x.metodo === "POST")).toBe(false);
  clic("Conferma la verifica");
  await screen.findByRole("button", { name: "Controllo in corso…" });
  expect((screen.getByRole("button", { name: /^Apri il conflitto/ }) as HTMLButtonElement).disabled).toBe(true);
  expect(screen.queryByText(/^Fatto/)).toBeNull();
  libera();
  await screen.findByText("Fatto: conflitto segnato come verificato.");
  expect(s.chiamate.find((x) => x.metodo === "POST")!.ifMatch).toBe('"1"');
  await screen.findByText(/Nessun conflitto aperto/);
  await waitFor(() => expect(s.suAperti).toHaveBeenLastCalledWith(0));
});

test("verifica rifiutata: il problema c'e ancora (409) o il conflitto e cambiato (412); resta aperto e nessun codice tecnico", async () => {
  const s = monta();
  await apri(/^Apri il conflitto: Veicolo fermato/);
  clic("Segna verificato");
  clic("Conferma la verifica");
  const e = await screen.findByText(/Errore: il problema c'è ancora/);
  expect(e.textContent).not.toMatch(/conflitto_non_risolto|409/);
  s.conflitti[0]!.version = 5;
  clic("Segna verificato");
  clic("Conferma la verifica");
  await screen.findByText(/è cambiato dopo che l'hai letto/);
  expect(s.conflitti[0]!.state).toBe("aperto");
  expect(screen.queryByText(/^Fatto/)).toBeNull();
});

test("scadenza: non si puo segnare come verificata, si apre la richiesta; conflitto di solo operatore: nessun rimedio", async () => {
  const s = monta({ conflitti: [conflitto(1, { visit_id: null, vehicle_id: null, cause_code: "scadenza_superata", reason_codes: ["scadenza_superata"], feasibility_state: null, agreed_start: null }), conflitto(2, { visit_id: null, occurrence_id: null, request_id: null, vehicle_id: null, operator_id: OPA, cause_code: "oltre_turno", reason_codes: ["oltre_turno"], feasibility_state: null, agreed_start: null })] });
  await apri(/Scadenza superata/);
  expect(screen.queryByRole("button", { name: "Segna verificato" })).toBeNull();
  clic("Apri la richiesta");
  expect(s.suApriRichiesta).toHaveBeenCalledWith(RIC);
  clic(/Lavoro oltre il turno/);
  await screen.findByRole("heading", { name: "Conflitto: Lavoro oltre il turno" });
  expect(screen.queryByRole("button", { name: "Cerca rimedi" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Apri la richiesta" })).toBeNull();
  expect(screen.getByRole("button", { name: "Segna verificato" })).toBeTruthy();
});

test("403: la pagina si chiude e la voce si nasconde; 503 e rete dicono cosa fare; 401 esce", async () => {
  const percorso = `GET /api/v1/tenants/${TENANT}/sites/${sedeA.id}/planning/conflicts`;
  const a = monta({ forza: { [percorso]: () => problema(403, "permesso_negato") } });
  await screen.findByText(/non consente di vedere i conflitti/);
  expect(a.suNegato).toHaveBeenCalledTimes(1);
  cleanup();
  monta({ forza: { [percorso]: () => problema(503, "servizio_non_disponibile") } });
  await screen.findByText(/il servizio non è disponibile/);
  expect(screen.queryByText(/Nessun conflitto aperto/)).toBeNull();
  cleanup();
  monta({ forza: { [percorso]: () => { throw new TypeError("rete"); } } });
  await screen.findByText(/server non raggiungibile/);
  cleanup();
  const d = monta({ forza: { [percorso]: () => problema(401, "non_autenticato") } });
  await waitFor(() => expect(d.contesto.sessioneScaduta).toHaveBeenCalled());
});

test("testi: ogni causa ha un testo senza trattini bassi; i motivi oltre alla causa non si ripetono", () => {
  for (const t of Object.values(CAUSE)) expect(t).not.toMatch(/_/);
  expect(testoCausa("codice_nuovo")).toBe("Motivo non previsto");
  expect(altriMotivi(conflitto(1))).toEqual(["Veicolo non disponibile"]);
});

// --- voce di menu dell'hub ---

async function hub(ruolo: "D" | "O", opz: OpzioniConflitti = {}, sedi = [sedeA]) {
  const s = creaServitore({ sedi, ruolo, autenticato: true, contesto: ruolo === "O" ? null : sedeA.id });
  const c = creaServitoreConflitti(opz);
  const q = creaServitoreRichieste();
  const f = async (i: RequestInfo | URL, init?: RequestInit) => {
    const r = i instanceof Request ? i : new Request(i, init);
    const p = new URL(r.url).pathname;
    return p.includes("/planning/conflicts") ? c.fetchFinto(r) : p.includes("/requests") ? q.fetchFinto(r) : s.fetchFinto(r);
  };
  render(<App client={creaClient("http://api.prova", f as typeof fetch)} />);
  await screen.findByRole("button", { name: "Impostazioni" });
  return c;
}

test("menu: numero degli aperti dal server; dal conflitto si apre la richiesta; l'Operatore non ha la voce e non la chiede", async () => {
  await hub("D");
  clic(await screen.findByRole("button", { name: "Visite con problemi (2 da sistemare)" }).then((b) => b.textContent!));
  await apri(/^Apri il conflitto: Veicolo fermato/);
  clic("Apri la richiesta");
  await screen.findByRole("heading", { name: "Richiesta di Marco Verdi" });
  vaiA("richieste"); // dal menu si torna all'elenco
  await screen.findByRole("heading", { name: "Elenco delle richieste" });
  cleanup();
  const o = await hub("O");
  expect(screen.queryByRole("button", { name: /^Visite con problemi/ })).toBeNull();
  expect(o.chiamate).toEqual([]);
});

test("menu: senza permesso la voce si nasconde; con un errore resta senza numero", async () => {
  const percorso = `GET /api/v1/tenants/${TENANT}/sites/${sedeA.id}/planning/conflicts`;
  const n = await hub("D", { forza: { [percorso]: () => problema(403, "permesso_negato") } });
  await waitFor(() => expect(screen.queryByRole("button", { name: /^Visite con problemi/ })).toBeNull());
  vaiA("mio"); // una sola negazione: non si richiede a ogni pagina
  await screen.findByRole("heading", { name: "Il mio profilo" });
  expect(n.chiamate).toHaveLength(1);
  cleanup();
  await hub("D", { forza: { [percorso]: () => problema(503, "x") } });
  expect(haPagina("conflitti")).toBe(true);
  expect(screen.getByRole("button", { name: "Visite con problemi" })).toBeTruthy(); // nome esatto: nessun numero
});

test("registrazioni dal telefono: perché sono da controllare, conferma esplicita, la visita non cambia; senza registrazioni niente sezione", async () => {
  const telefono = [registrazione(1), registrazione(2, { action: "non_eseguita", reason_code: "altro", note: "cancello chiuso", code: "non_assegnata" })];
  const s = monta({ telefono });
  const titolo = await screen.findByRole("heading", { name: "Registrazioni dal telefono da controllare (2)" });
  const zona = within(titolo.closest("section") as HTMLElement);
  expect(zona.getByText(/intanto la visita era stata cambiata/)).toBeTruthy();
  expect(zona.getByText(/Altro motivo. Nota: cancello chiuso/)).toBeTruthy();
  fireEvent.click(zona.getAllByRole("button", { name: /^Apri la visita: Arrivo/ })[0]!);
  expect(s.suApriVisita).toHaveBeenCalledWith(registrazione(1).visit_id);
  fireEvent.click(zona.getByRole("button", { name: /^È andata così: Arrivo/ }));
  expect(s.chiamate.filter((c) => c.metodo === "POST")).toEqual([]); // prima si conferma
  fireEvent.click(zona.getByRole("button", { name: "Conferma" }));
  await screen.findByText("Fatto: registrazione segnata come valida. La visita non è cambiata: se serve, aprila e decidi che cosa fare.");
  await screen.findByRole("heading", { name: "Registrazioni dal telefono da controllare (1)" });
  expect(s.chiamate.filter((c) => c.metodo === "POST").map((c) => c.percorso)).toEqual([`/api/v1/tenants/${TENANT}/sites/${sedeA.id}/sync-conflicts/${registrazione(1).id}/review`]);
  // il server ha ricevuto proprio la scelta fatta: non si può correggere
  expect(telefono.map((t) => t.resolution)).toEqual(["valida", null]);
  fireEvent.click(await screen.findByRole("button", { name: /^Non è andata così/ }));
  clic("Conferma");
  await screen.findByText("Fatto: registrazione segnata come non valida. La visita non è cambiata.");
  expect(telefono.map((t) => t.resolution)).toEqual(["valida", "non_valida"]);
  cleanup();
  monta();
  await screen.findByRole("table");
  expect(screen.queryByRole("heading", { name: /dal telefono/ })).toBeNull();
});

test("registrazioni dal telefono: se un'altra persona l'ha già controllata lo dice e rilegge", async () => {
  const r1 = registrazione(1);
  monta({ telefono: [r1] });
  fireEvent.click(await screen.findByRole("button", { name: /^Non è andata così/ }));
  r1.state = "controllato";
  clic("Conferma");
  await screen.findByText(/già stata controllata da un'altra persona/);
  await waitFor(() => expect(screen.queryByRole("button", { name: /^Non è andata così/ })).toBeNull());
});
