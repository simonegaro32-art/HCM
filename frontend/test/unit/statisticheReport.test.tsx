// «Statistiche»: calcoli in coda, file, approfondimento dei numeri e pagina «Report» con i modelli (W-REP-007, W-REP-009; REQ-REP-006; DEC-205…208).
import type { components } from "@hcm/api-types";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import App from "../../src/App";
import { creaClient } from "../../src/api/client";
import { RITMO } from "../../src/statistiche/api";
import { oraFino, riassunto } from "../../src/statistiche/reportApi";
import { passoPer } from "../../src/statistiche/scelte";
import { creaServitore, json, problema, sedeA } from "./servitore";
import { CALCOLO, creaServitoreStatistiche, esitoStat, lavoroStat, modelloStat, SEDI_STAT } from "./servitoreStatistiche";

type S = components["schemas"];
let salvati: string[] = [];
beforeEach(() => {
  RITMO.ms = 5;
  salvati = [];
  URL.createObjectURL = vi.fn(() => "blob:prova");
  URL.revokeObjectURL = vi.fn();
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) { salvati.push(this.download); });
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); RITMO.ms = 2000; });

function monta(risposte: Parameters<typeof creaServitoreStatistiche>[0] = {}) {
  const st = creaServitoreStatistiche(risposte);
  const s = creaServitore({ sedi: [sedeA], autenticato: true, contesto: sedeA.id, ruolo: "D" });
  const fetchFinto = async (i: RequestInfo | URL, init?: RequestInit) => {
    const r = i instanceof Request ? i : new Request(i, init);
    return (await st.gestisci(r)) ?? s.fetchFinto(r);
  };
  render(<App client={creaClient("http://api.prova", fetchFinto as typeof fetch)} />);
  return st;
}
const apri = async () => { fireEvent.click(await screen.findByRole("button", { name: "Statistiche" })); await screen.findByRole("button", { name: "Calcola" }); };
const clic = (name: string | RegExp) => fireEvent.click(screen.getByRole("button", { name }));
const campo = (nome: string, value: string) => fireEvent.change(screen.getByLabelText(nome), { target: { value } });
const inCoda = () => json(202, lavoroStat({ state: "in_attesa", result: null }));
const SEDE_B = SEDI_STAT[1]!;
const parte = (sopra: Partial<S["RepParte"]>): S["RepParte"] => ({ period_start: "2026-12-01", period_end: "2027-01-01", period_state: "concluso", site: null, results: esitoStat().results, differences: null, missing_rates: null, ...sopra });

test("un calcolo lungo si aspetta, anche se una risposta va persa, e poi i numeri compaiono", async () => {
  const stati = [() => json(200, lavoroStat({ state: "in_corso", result: null })), () => problema(503, "servizio_non_disponibile"), () => json(200, lavoroStat())];
  monta({ calcolo: inCoda, stato: () => stati.shift()!() });
  RITMO.ms = 60;
  await apri();
  clic("Calcola");
  expect(await screen.findByText(/È un calcolo lungo/)).toBeTruthy();
  expect(screen.getByRole("button", { name: "Calcolo in corso…" }).hasAttribute("disabled")).toBe(true);
  expect(await screen.findByText("1.095", { selector: "td" })).toBeTruthy();
  expect(screen.queryByText(/È un calcolo lungo/)).toBeNull();
  expect(stati).toHaveLength(0);
});

test("un calcolo lungo che non riesce dice che cosa fare; si può anche smettere di aspettare", async () => {
  const errori: [S["RepLavoro"]["error"], RegExp][] = [["troppo_lento", /periodo più breve o meno sedi/], ["non_consentito", /non è più disponibile/], ["non_riuscito", /non è riuscito/]];
  let quale: S["RepLavoro"]["error"] = null;
  const st = monta({ calcolo: inCoda, stato: () => json(200, lavoroStat({ state: quale ? "fallito" : "in_attesa", error: quale, result: null })) });
  await apri();
  for (const [error, testo] of errori) {
    quale = error;
    clic("Calcola");
    expect((await screen.findByText(testo)).getAttribute("role")).toBe("alert");
  }
  quale = null;
  clic("Calcola");
  await screen.findByText(/È un calcolo lungo/);
  clic("Non aspettare");
  expect(screen.getByRole("button", { name: "Calcola" }).hasAttribute("disabled")).toBe(false);
  expect(screen.queryByRole("alert")).toBeNull();
  expect(st.domande).toHaveLength(4);
});

test("sotto al titolo si scaricano i tre file del calcolo; se è scaduto lo dice", async () => {
  let scaduto = false;
  const st = monta({ file: () => (scaduto ? problema(404, "calcolo_non_disponibile") : new Response("x", { status: 200 })) });
  await apri();
  clic("Calcola");
  await screen.findByRole("button", { name: "Scarica PDF" });
  for (const f of ["PDF", "Excel", "CSV"]) {
    clic(`Scarica ${f}`);
    await waitFor(() => expect(screen.getByRole("button", { name: `Scarica ${f}` }).hasAttribute("disabled")).toBe(false));
  }
  expect(st.scaricati).toEqual(["pdf", "xlsx", "csv"].map((f) => `${CALCOLO} ${f}`));
  expect(salvati).toEqual(["pdf", "xlsx", "csv"].map((f) => `statistiche_2026-12-01_2026-12-31.${f}`));
  expect(screen.getByText(/Puoi scaricarlo fino alle 11:30/)).toBeTruthy();
  scaduto = true;
  clic("Scarica PDF");
  expect(await screen.findByText(/Rifai il calcolo/)).toBeTruthy();
  expect(salvati).toHaveLength(3);
});

test("approfondire: dal numero alle sedi, da una sede ai suoi numeri, e indietro senza ricalcolare", async () => {
  const st = monta({ calcolo: (d) => json(200, esitoStat({
    sites: d.site_ids?.length === 1 ? [SEDE_B] : SEDI_STAT, query_id: `calcolo-${d.site_ids?.length}-${d.comparison?.kind ?? "no"}`,
    parts: d.comparison?.kind === "sedi" ? SEDI_STAT.map((site) => parte({ site })) : null,
  })) });
  await apri();
  clic("Calcola");
  await screen.findByRole("heading", { name: "Approfondisci" });
  const voci = within(screen.getByLabelText("Numero")).getAllByRole("option").map((o) => o.textContent);
  expect(voci).toContain("Come sono andate le visite: Visite completate");
  expect(voci.join()).not.toMatch(/Mezzi disponibili|Per qualifica/); // ciò che non ha un valore, o non si confronta
  campo("Numero", "KPI-VIS-16");
  clic("Vedi sede per sede");
  await screen.findByText(/Una colonna per sede/);
  expect(st.domande[1]).toMatchObject({ period_start: "2026-12-01", period_end: "2027-01-01", comparison: { kind: "sedi" } });
  expect((screen.getByLabelText("Indicatore nel grafico") as HTMLSelectElement).value).toBe("KPI-VIS-16 mean"); // il numero da cui si arriva
  expect((screen.getByLabelText("Che cosa vedere") as HTMLSelectElement).value).toBe("sedi");
  campo("Sede", SEDE_B.id);
  clic("Vedi i numeri di questa sede");
  await screen.findByText(/^Sede: Sede B\./);
  expect(st.domande[2]).toMatchObject({ site_ids: [SEDE_B.id] });
  expect(st.domande[2]!.comparison).toBeUndefined();
  clic("Torna ai numeri di prima");
  expect(screen.getByText(/Una colonna per sede/)).toBeTruthy();
  clic("Torna ai numeri di prima");
  expect(screen.queryByText(/Una colonna per sede/)).toBeNull();
  expect(screen.queryByRole("button", { name: "Torna ai numeri di prima" })).toBeNull();
  expect(screen.queryByText(/hai cambiato le scelte/)).toBeNull(); // il modulo torna quello di quei numeri
  expect(st.domande).toHaveLength(3);
});

test("approfondire nel tempo: il passo entra nel grafico, da un giorno si aprono i suoi numeri", async () => {
  const st = monta({ calcolo: (d) => json(200, esitoStat({
    results: d.comparison ? esitoStat().results.slice(0, 1) : esitoStat().results,
    parts: d.comparison?.kind === "andamento" ? [parte({ period_end: "2026-12-02" }), parte({ period_start: "2026-12-02", period_end: "2026-12-03" })] : null,
  })) });
  await apri();
  clic("Calcola");
  await screen.findByRole("heading", { name: "Approfondisci" });
  clic("Vedi nel tempo");
  await screen.findByLabelText("Parte del periodo");
  expect(st.domande[1]).toMatchObject({ metrics: ["KPI-VIS-04"], comparison: { kind: "andamento", step: "giorno" } });
  campo("Parte del periodo", "2026-12-02");
  clic("Vedi i numeri di questo periodo");
  await waitFor(() => expect(st.domande).toHaveLength(3));
  expect(st.domande[2]).toMatchObject({ period_start: "2026-12-02", period_end: "2026-12-03" });
  expect([passoPer("2026-12-01", "2027-01-01"), passoPer("2026-12-01", "2027-01-02"), passoPer("2026-01-01", "2026-07-30"), passoPer("2026-01-01", "2027-01-01")]).toEqual(["giorno", "settimana", "settimana", "mese"]);
});

test("un approfondimento che non si può fare lo dice lì accanto e lascia tutto com'era", async () => {
  let giri = 0;
  const st = monta({ calcolo: () => (giri++ ? problema(503, "statistiche_occupate") : json(200, esitoStat())) });
  await apri();
  campo("Tipo di richiesta", "singola");
  clic("Calcola");
  await screen.findByRole("heading", { name: "Approfondisci" });
  campo("Numero", "KPI-ECO-07"); // i costi dei giri non dipendono dal filtro
  clic("Vedi nel tempo");
  const gruppo = screen.getByRole("group", { name: "Approfondisci" });
  expect((await within(gruppo).findByRole("alert")).textContent).toMatch(/non dipende dai filtri/);
  expect(st.domande).toHaveLength(1);
  clic("Vedi sede per sede");
  await waitFor(() => expect(within(gruppo).getByRole("alert").textContent).toMatch(/un'altra statistica è in corso/));
  expect((screen.getByLabelText("Che cosa vedere") as HTMLSelectElement).value).toBe("numeri");
  expect(screen.queryByText(/hai cambiato le scelte/)).toBeNull();
});

test("smettere di aspettare un approfondimento lascia le scelte dei numeri che si vedono", async () => {
  let giri = 0;
  monta({ calcolo: () => (giri++ ? inCoda() : json(200, esitoStat())), stato: () => json(200, lavoroStat({ state: "in_attesa", result: null })) });
  await apri();
  clic("Calcola");
  await screen.findByRole("heading", { name: "Approfondisci" });
  clic("Vedi sede per sede");
  await screen.findByText(/È un calcolo lungo/);
  clic("Non aspettare");
  await waitFor(() => expect((screen.getByLabelText("Che cosa vedere") as HTMLSelectElement).value).toBe("numeri"));
  expect(screen.queryByText(/hai cambiato le scelte/)).toBeNull();
});

test("il calcolo lasciato andare si ritrova chiedendo gli stessi numeri; una rete che manca non dice che non è stato fatto", async () => {
  let stato = () => json(200, lavoroStat({ state: "in_attesa", result: null }));
  const st = monta({ calcolo: inCoda, stato: () => stato() });
  await apri();
  clic("Calcola");
  await screen.findByText(/È un calcolo lungo/);
  clic("Non aspettare");
  expect(screen.getByText(/va avanti da solo/)).toBeTruthy();
  stato = () => problema(503, "servizio_non_disponibile");
  clic("Calcola");
  expect(await screen.findByText(/Il calcolo va avanti lo stesso/)).toBeTruthy();
  stato = () => json(200, lavoroStat());
  clic("Calcola");
  expect(await screen.findByText("1.095", { selector: "td" })).toBeTruthy();
  expect(st.domande).toHaveLength(1); // sempre lo stesso lavoro
  clic("Calcola");
  await waitFor(() => expect(st.domande).toHaveLength(2)); // finito quello, i numeri si rifanno dai dati di adesso
  // lasciato e poi scaduto: si rifà, invece di dire che non c'è più
  await waitFor(() => expect(screen.getByRole("button", { name: "Calcola" }).hasAttribute("disabled")).toBe(false));
  stato = () => json(200, lavoroStat({ state: "in_attesa", result: null }));
  clic("Calcola");
  await screen.findByText(/È un calcolo lungo/);
  clic("Non aspettare");
  let letti = 0;
  stato = () => (letti++ ? json(200, lavoroStat()) : problema(404, "calcolo_non_disponibile"));
  clic("Calcola");
  await waitFor(() => expect(st.domande).toHaveLength(4));
  await waitFor(() => expect(letti).toBe(2));
  expect(screen.queryByText(/non è più disponibile/)).toBeNull();
});

test("un modello che non si può più usare si può eliminare; gli altri errori dicono la causa vera", async () => {
  let risposta = () => problema(500, "errore");
  const rotto = { id: "eeeeeeee-0000-4000-8000-000000000009", version: 2, label: "Vecchio" };
  const st = monta({ modelli: () => json(200, { items: [], unusable: [rotto] }), scriviModello: () => risposta() });
  await apriReport();
  expect(await screen.findByText(/Non si può più usare/)).toBeTruthy();
  expect(screen.queryByText(/Non hai ancora modelli/)).toBeNull();
  clic("Elimina: Vecchio");
  expect(await screen.findByText(/non si è eliminato/)).toBeTruthy();
  clic("Salva un modello");
  campo("Nome del modello", "Nuovo");
  clic("Salva modello");
  expect(await screen.findByText("Errore: il modello non si è salvato. Riprova tra poco.")).toBeTruthy();
  risposta = () => problema(409, "troppi_modelli");
  clic("Salva modello");
  expect(await screen.findByText(/hai già 20 modelli/)).toBeTruthy();
  risposta = () => new Response(null, { status: 204 });
  clic("Annulla");
  clic("Elimina: Vecchio");
  expect(await screen.findByText("Fatto: modello «Vecchio» eliminato.")).toBeTruthy();
  expect(st.modelli.at(-1)).toMatchObject({ metodo: "DELETE", versione: '"2"' });
});

const apriReport = async () => { await apri(); clic("Report"); await screen.findByRole("heading", { name: "Modelli" }); };

test("salvare un modello dalle scelte della pagina; nome vuoto, nome già usato", async () => {
  let occupato = true;
  const st = monta({ scriviModello: () => (occupato ? problema(409, "conflitto_risorsa") : json(201, modelloStat())), modelli: () => json(200, { items: occupato ? [] : [modelloStat()] }) });
  await apri();
  campo("Che cosa vedere", "sedi");
  campo("Periodo", "ultimi_7");
  clic("Report");
  expect(await screen.findByText(/Non hai ancora modelli/)).toBeTruthy();
  clic("Salva un modello");
  expect(screen.getByText(/Scelte della pagina Statistiche: confronto fra le sedi; ultimi 7 giorni, oggi escluso; tutte le sedi\./)).toBeTruthy();
  clic("Salva modello");
  expect(screen.getByRole("alert").textContent).toMatch(/scrivi un nome/);
  campo("Nome del modello", "  Ogni   settimana ");
  campo("Formato", "csv");
  clic("Salva modello");
  expect((await screen.findByText(/hai già un modello con questo nome/)).getAttribute("role")).toBe("alert");
  occupato = false;
  clic("Salva modello");
  expect(await screen.findByText("Fatto: modello «Ogni settimana» salvato.")).toBeTruthy();
  expect(st.modelli[1]).toMatchObject({ metodo: "POST", corpo: { format: "csv", view: { label: "Ogni settimana", show: "sedi", period: "ultimi_7", period_start: null, site_ids: null } } });
  expect(st.modelli[1]!.corpo!.panels).toHaveLength(13);
  expect(await screen.findByRole("heading", { name: "Mensile" })).toBeTruthy();
  expect(st.preparati).toHaveLength(0); // salvare non prepara niente
});

test("preparare un report per un altro periodo, seguirlo e scaricarlo nel formato del modello", async () => {
  const report = [[], [lavoroStat({ label: "Mensile", state: "in_attesa", result: null })], [lavoroStat({ label: "Mensile", state: "in_corso", result: null })], [lavoroStat({ label: "Mensile", result: null })]];
  const st = monta({ modelli: () => json(200, { items: [modelloStat()] }), report: () => json(200, { items: report.length > 1 ? report.shift() : report[0] }) });
  await apriReport();
  expect(await screen.findByText("I numeri del periodo; mese scorso; tutte le sedi. Excel.")).toBeTruthy();
  expect(await screen.findByText("Nessun report nell'ultima ora.")).toBeTruthy();
  clic("Prepara: Mensile");
  campo("Periodo", "date");
  campo("Primo giorno", "2026-11-01");
  campo("Ultimo giorno (compreso)", "2026-10-30");
  clic("Prepara il report");
  expect(screen.getByRole("alert").textContent).toMatch(/viene prima del primo/);
  campo("Ultimo giorno (compreso)", "2026-11-30");
  clic("Prepara il report");
  expect(await screen.findByText(/è in preparazione\. Lo trovi qui sotto/)).toBeTruthy();
  expect(st.preparati).toHaveLength(1);
  expect(st.preparati[0]).toMatchObject({ label: "Mensile", query: { period_start: "2026-11-01", period_end: "2026-12-01" } });
  // i gruppi sono quelli del modello, non quelli della pagina
  expect(st.preparati[0]!.query.metrics).toEqual(["KPI-VIS-04", "KPI-VIS-09", "KPI-ECO-07", "KPI-ECO-02"]);
  const scarica = await screen.findAllByRole("button", { name: /^Scarica .*: Mensile, dal 01\/12\/2026$/ });
  expect(scarica.map((b) => b.textContent)).toEqual(["Scarica Excel", "Scarica PDF", "Scarica CSV"]);
  fireEvent.click(scarica[0]!);
  await waitFor(() => expect(salvati).toEqual(["statistiche_2026-12-01_2026-12-31.xlsx"]));
  expect(report).toHaveLength(1);
});

test("modificare ed eliminare un modello portano la versione; se è cambiato altrove si rilegge", async () => {
  let cambiato = false;
  const st = monta({ modelli: () => json(200, { items: [modelloStat(cambiato ? { version: 9, format: "pdf" } : {})] }), scriviModello: (r, c) => (cambiato ? problema(412, "versione_diversa") : c ? json(200, modelloStat({ ...c, version: 4 })) : new Response(null, { status: r.method === "DELETE" ? 204 : 200 })) });
  await apriReport();
  await screen.findByRole("heading", { name: "Mensile" });
  clic("Modifica: Mensile");
  campo("Nome del modello", "Di fine mese");
  clic("Salva modello");
  await screen.findByText("Fatto: modello «Di fine mese» salvato.");
  expect(st.modelli[0]).toMatchObject({ metodo: "PATCH", versione: '"3"', corpo: { format: "xlsx", panels: ["esiti", "costi"], view: { label: "Di fine mese", show: "numeri" } } });
  clic("Elimina: Mensile");
  fireEvent.click(within(screen.getByRole("group", { name: "Elimina il modello Mensile" })).getByRole("button", { name: "Elimina" }));
  await screen.findByText("Fatto: modello «Mensile» eliminato.");
  expect(st.modelli[1]).toMatchObject({ metodo: "DELETE", versione: '"3"' });
  cambiato = true;
  clic("Modifica: Mensile");
  clic("Salva modello");
  expect(await screen.findByText(/è cambiato o non c'è più/)).toBeTruthy();
  expect(await screen.findByText(/tutte le sedi\. PDF\./)).toBeTruthy();
});

test("report non riusciti, coda piena, elenco che non si aggiorna", async () => {
  let rotto = false;
  monta({
    modelli: () => json(200, { items: [modelloStat({ view: { ...modelloStat().view, site_ids: ["zzz"] } })] }), prepara: () => problema(503, "statistiche_occupate"),
    report: () => (rotto ? problema(500, "errore") : json(200, { items: [lavoroStat({ label: "Lungo", state: "fallito", error: "troppo_lento", result: null })] })),
  });
  await apriReport();
  expect(await screen.findByText(/servirebbe troppo tempo/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: /^Scarica/ })).toBeNull();
  clic("Prepara: Mensile");
  expect(screen.getByText(/una sede o una prestazione che non c'è più.*per tutte le tue sedi/)).toBeTruthy();
  clic("Prepara il report");
  expect(await screen.findByText(/un'altra statistica è in corso/)).toBeTruthy();
  rotto = true;
  clic("Torna alle statistiche");
  clic("Report");
  expect(await screen.findByText(/non si è aggiornato/)).toBeTruthy();
  expect(screen.getByRole("button", { name: "Aggiorna" })).toBeTruthy();
});

test("testi: fino a che ora, e che cosa c'è in un modello", () => {
  expect(oraFino("2027-01-01T10:30:00Z", "Europe/Rome", new Date("2027-01-01T09:00:00Z"))).toBe("11:30");
  expect(oraFino("2027-01-01T23:10:00Z", "Europe/Rome", new Date("2027-01-01T22:30:00Z"))).toBe("00:10 del 02/01/2027");
  const v = modelloStat().view;
  expect(riassunto({ ...v, show: "periodo", compare: "anno_prima", site_ids: [SEDE_B.id, "x"], filters: { service_id: "p", priority: "urgente", kind: null } }, SEDI_STAT, undefined)).toBe("Confronto con lo stesso periodo dell'anno prima; mese scorso; Sede B, una sede non più disponibile; 2 filtri.");
  expect(riassunto({ ...v, show: "andamento", step: "mese", period: "date", period_start: "2026-01-01", period_end: "2027-01-01" }, SEDI_STAT, "Visite completate")).toBe("Andamento di «Visite completate», ogni mese; dal 01/01/2026 al 31/12/2026; tutte le sedi.");
});
