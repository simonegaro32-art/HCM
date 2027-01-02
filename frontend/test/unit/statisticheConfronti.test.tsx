// «Statistiche»: confronti, andamento, pagina da disporre e viste salvate (W-REP-001, W-REP-006; DEC-202…204).
import type { components } from "@hcm/api-types";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";
import App from "../../src/App";
import { creaClient } from "../../src/api/client";
import { testoDifferenza } from "../../src/statistiche/api";
import { tacche } from "../../src/statistiche/Grafici";
import { altroPeriodo, PARTENZA, scelteDa, vistaDa } from "../../src/statistiche/scelte";
import { creaServitore, json, problema, sedeA } from "./servitore";
import { creaServitoreStatistiche, disposizioneStat, esitoStat, PANNELLI_STAT, SEDI_STAT } from "./servitoreStatistiche";

afterEach(cleanup);
type S = components["schemas"];
type Parte = S["RepParte"];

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
const apri = async () => {
  fireEvent.click(await screen.findByRole("button", { name: "Statistiche" }));
  await screen.findByRole("button", { name: "Calcola" });
};
const clic = (name: string | RegExp) => fireEvent.click(screen.getByRole("button", { name }));
const campo = (nome: string, value: string) => fireEvent.change(screen.getByLabelText(nome), { target: { value } });
const righe = (name: string | RegExp) => within(screen.getByRole("table", { name })).getAllByRole("row").map((r) => r.textContent);

const conta = (metric_key: string, value: number | null, sopra: Partial<S["RepMisura"]> = {}): S["RepMisura"] => ({ metric_key, measure: "count", unit: "visite", value, numerator: value, denominator: null, quality: { status: "complete" }, ...sopra });
const quota = (numerator: number, denominator: number): S["RepMisura"] => ({ metric_key: "KPI-VIS-09", measure: "rate", unit: "percento", value: denominator ? (100 * numerator) / denominator : null, numerator: denominator ? numerator : null, denominator, quality: denominator ? { status: "complete" } : { status: "not_applicable", reason: "zero_denominator" } });
const parte = (sopra: Partial<Parte>): Parte => ({ period_start: "2026-12-01", period_end: "2027-01-01", period_state: "concluso", site: null, results: [], differences: null, missing_rates: null, ...sopra });

test("l'altro periodo: mese intero prima, stessi giorni prima, anno prima, febbraio", () => {
  const p = (da: string, a: string, come: "precedente" | "anno_prima") => Object.values(altroPeriodo(da, a, come));
  expect(p("2027-03-01", "2027-04-01", "precedente")).toEqual(["2027-02-01", "2027-03-01"]);
  expect(p("2026-12-01", "2027-03-01", "precedente")).toEqual(["2026-09-01", "2026-12-01"]);
  expect(p("2027-01-05", "2027-01-12", "precedente")).toEqual(["2026-12-29", "2027-01-05"]);
  expect(p("2028-02-01", "2028-03-01", "anno_prima")).toEqual(["2027-02-01", "2027-03-01"]);
  expect(p("2028-02-29", "2028-03-01", "anno_prima")).toEqual(["2027-02-28", "2027-03-01"]);
  expect(p("2028-02-28", "2028-02-29", "anno_prima")).toEqual(["2027-02-28", "2027-03-01"]); // un giorno resta un giorno
  expect(p("2028-02-22", "2028-02-29", "anno_prima")).toEqual(["2027-02-22", "2027-03-01"]); // il 28 febbraio resta dentro
  expect(p("2029-02-01", "2029-03-01", "anno_prima")).toEqual(["2028-02-01", "2028-03-01"]); // il mese intero resta intero
});

test("le differenze hanno il segno e l'unità, e dicono perché mancano", () => {
  const d = (absolute: number | null, relative: number | null = null, reason: S["RepDifferenza"]["reason"] = null): S["RepDifferenza"] => ({ metric_key: "k", measure: "count", absolute, relative, reason });
  expect(testoDifferenza(d(12, 20), conta("k", 1))).toBe("+12 (+20,0%)");
  expect(testoDifferenza(d(-1234.5, -3.25), conta("k", 1, { unit: "euro" }))).toBe("-1.234,50 € (-3,3%)");
  expect(testoDifferenza(d(-2.04), quota(1, 2))).toBe("-2,0 punti");
  expect(testoDifferenza(d(0.001, 0), quota(1, 2))).toBe("Uguale");
  expect(testoDifferenza(d(null, null, "partial_total"), conta("k", 1))).toMatch(/totali è parziale/);
  expect(testoDifferenza(d(null, null, "period_not_finished"), conta("k", 1))).toMatch(/non è finito/);
});

test("le tacche del grafico sono tonde e comprendono lo zero", () => {
  expect(tacche(0, 95)).toEqual([0, 50, 100]);
  expect(tacche(0, 7)).toEqual([0, 2, 4, 6, 8]);
  expect(tacche(-30, 50)).toEqual([-40, -20, 0, 20, 40, 60]);
  expect(tacche(0, 0)[0]).toBe(0);
  expect(tacche(0, 0).length).toBeGreaterThan(1);
});

test("una vista torna com'era; se una sede o la prestazione non c'è più lo dice", () => {
  const s = { ...PARTENZA, mostra: "periodo" as const, periodo: "date" as const, da: "2026-01-01", a: "2026-01-31", confronta: "date" as const, altroDa: "2025-01-01", altroA: "2025-01-31", sedi: ["s1", "s2"], prestazione: "p1", tipo: "singola" };
  const v = vistaDa(s, "Mia", true);
  expect([v.period_end, v.compare_end, v.step, v.metric]).toEqual(["2026-02-01", "2025-02-01", null, null]);
  expect(scelteDa(v, ["s1", "s2", "s3"], ["p1"])).toEqual({ scelte: s, manca: false });
  expect(scelteDa(v, ["s1"], ["p1"])).toMatchObject({ manca: true, scelte: { sedi: ["s1"], prestazione: "p1" } });
  expect(scelteDa(v, ["s1", "s2"], [])).toMatchObject({ manca: true, scelte: { prestazione: "" } });
  expect(scelteDa(v, ["s1", "s2"], null)).toMatchObject({ manca: false, scelte: { prestazione: "p1" } }); // elenco non caricato
  // con le sedi tutte tolte, o con una sede sola, la pagina resta usabile
  expect(scelteDa(v, ["s9"], ["p1"])).toMatchObject({ manca: true, scelte: { sedi: null } });
  expect(scelteDa(vistaDa({ ...PARTENZA, mostra: "sedi" }, "Sedi", false), ["s1"], [])).toMatchObject({ manca: true, scelte: { mostra: "numeri" } });
});

test("confronto fra due periodi: domanda, due colonne, differenza a parole, durata diversa", async () => {
  const st = monta({ calcolo: () => json(200, esitoStat({
    results: [conta("KPI-VIS-04", 12), quota(8, 10)], period_start: "2026-12-01", period_end: "2027-01-01",
    parts: [parte({ period_start: "2026-11-01", period_end: "2026-12-01", results: [conta("KPI-VIS-04", 10), quota(0, 0)], differences: [{ metric_key: "KPI-VIS-04", measure: "count", absolute: 2, relative: 20, reason: null }, { metric_key: "KPI-VIS-09", measure: "rate", absolute: null, relative: null, reason: "missing_value" }] })],
  })) });
  await apri();
  campo("Che cosa vedere", "periodo");
  campo("Periodo", "date");
  campo("Primo giorno", "2026-12-01");
  campo("Ultimo giorno (compreso)", "2026-12-31");
  clic("Calcola");
  await waitFor(() => expect(st.domande).toHaveLength(1));
  expect(st.domande[0]?.comparison).toEqual({ kind: "periodo", period_start: "2026-11-01", period_end: "2026-12-01" });
  expect(st.domande[0]?.metrics).toContain("KPI-VIS-04");
  for (const mai of ["KPI-ECO-09", "KPI-RIS-06", "KPI-RIS-08", "KPI-RIS-09"]) expect(st.domande[0]?.metrics).not.toContain(mai);
  await screen.findByText(/Confronto con il periodo dal 01\/11\/2026 al 30\/11\/2026/);
  expect(screen.getByText(/non durano uguale: 31 giorni questo, 30 giorni l'altro/)).toBeTruthy();
  expect(righe("Come sono andate le visite")).toEqual(["IndicatoreQuesto periodoL'altro periodoDifferenza", "Visite completate1210+2 (+20,0%)", "Completate fra quelle chiuse80,0%8 su 10 visite chiuseNon calcolabileNessuna visita chiusa nel periodoNon calcolabile"]);
  campo("Confronta con", "date");
  expect(screen.getByText(/ancora quelli di prima/)).toBeTruthy();
  clic("Calcola");
  expect(screen.getByText(/scegli il primo e l'ultimo giorno\. Controlla il periodo con cui confronti/)).toBeTruthy();
  expect(st.domande).toHaveLength(1);
});

test("confronto fra sedi: una colonna per sede, il totale non è la media, il grafico ha gli stessi numeri", async () => {
  const st = monta({ calcolo: () => json(200, esitoStat({ results: [conta("KPI-VIS-04", 100), quota(95, 110)], parts: [parte({ site: SEDI_STAT[0]!, results: [conta("KPI-VIS-04", 90), quota(90, 100)] }), parte({ site: SEDI_STAT[1]!, results: [conta("KPI-VIS-04", null, { quality: { status: "unavailable" } }), quota(5, 10)] })] })) });
  await apri();
  campo("Che cosa vedere", "sedi");
  fireEvent.click(screen.getByLabelText("Sede B"));
  clic("Calcola");
  expect(screen.getByRole("alert").textContent).toMatch(/scegline almeno due/);
  fireEvent.click(screen.getByLabelText("Sede B"));
  clic("Calcola");
  await screen.findByText(/Una colonna per sede/);
  expect(st.domande[0]?.comparison).toEqual({ kind: "sedi" });
  expect(righe("Come sono andate le visite")[2]).toBe("Completate fra quelle chiuse90,0%90 su 100 visite chiuse50,0%5 su 10 visite chiuse86,4%95 su 110 visite chiuse");
  const barre = () => within(screen.getByRole("figure")).getAllByRole("listitem").map((x) => x.textContent);
  expect(barre()).toEqual(["Sede A90", expect.stringMatching(/^Sede BNon calcolabile/)]);
  expect(screen.getByRole("figure").querySelectorAll("rect.barra")).toHaveLength(1); // chi manca non ha una barra
  campo("Indicatore nel grafico", "KPI-VIS-09 rate");
  expect(barre()).toEqual(["Sede A90,0% 90 su 100 visite chiuse", "Sede B50,0% 5 su 10 visite chiuse"]);
});

test("andamento: un indicatore, la linea si interrompe dove manca, i pezzi non finiti si dicono", async () => {
  const mesi: [string, string, Parte["period_state"], S["RepMisura"]][] = [["2026-10-01", "2026-11-01", "concluso", quota(8, 10)], ["2026-11-01", "2026-12-01", "concluso", quota(0, 0)], ["2026-12-01", "2027-01-01", "concluso", quota(5, 10)], ["2027-01-01", "2027-02-01", "in_corso", quota(1, 1)], ["2027-02-01", "2027-02-10", "futuro", quota(0, 1)]];
  const st = monta({ calcolo: () => json(200, esitoStat({ results: [quota(14, 22)], parts: mesi.map(([period_start, period_end, period_state, m]) => parte({ period_start, period_end, period_state, results: [m] })) })) });
  await apri();
  campo("Che cosa vedere", "andamento");
  clic("Calcola");
  expect(screen.getByRole("alert").textContent).toMatch(/scegli l'indicatore/);
  const offerti = within(screen.getByLabelText("Indicatore da seguire")).getAllByRole("option").map((o) => o.textContent);
  expect(offerti).toContain("Operatori: Uso delle ore lavorabili");
  expect(offerti).not.toContain("Operatori: Ore impegnate effettive");
  campo("Indicatore da seguire", "KPI-RIS-05");
  campo("Priorità", "urgente");
  clic("Calcola");
  expect(screen.getByRole("alert").textContent).toMatch(/non dipende dai filtri/);
  expect(st.domande).toHaveLength(0);
  campo("Priorità", "");
  campo("Indicatore da seguire", "KPI-VIS-09");
  clic("Calcola");
  await screen.findByRole("img", { name: /Completate fra quelle chiuse/ });
  expect(st.domande[0]).toMatchObject({ metrics: ["KPI-VIS-09"], comparison: { kind: "andamento", step: "mese" } });
  const figura = screen.getByRole("figure");
  expect(figura.querySelector("path.linea")?.getAttribute("d")?.match(/[ML]/g)).toEqual(["M", "M", "L"]);
  expect(figura.querySelectorAll("circle")).toHaveLength(3); // il pezzo vuoto e quello futuro non si disegnano
  expect(figura.querySelectorAll("circle.punto-aperto")).toHaveLength(1);
  expect(righe("Andamento").slice(1)).toEqual([
    "ottobre 202680,0%8 su 10 visite chiuse", "novembre 2026Non calcolabileNessuna visita chiusa nel periodo", "dicembre 202650,0%5 su 10 visite chiuse", "gennaio 2027 Non ancora finito100,0%1 su 1 visita chiusa",
    "dal 01/02/2027 al 09/02/2027 Non ancora cominciato0,0%0 su 1 visita chiusa", "Tutto il periodo63,6%14 su 22 visite chiuse",
  ]);
});

test("andamento: di un pezzo futuro si disegna solo la misura che è già prevista, mai uno zero che sembra un calo", async () => {
  const ore = (measure: "planned" | "actual", value: number) => conta("KPI-RIS-07", value, { measure, unit: "ore_persona" });
  const futura = parte({ period_start: "2027-02-01", period_end: "2027-03-01", period_state: "futuro", results: [ore("planned", 8), ore("actual", 0)] });
  monta({ calcolo: () => json(200, esitoStat({ results: [ore("planned", 18), ore("actual", 9)], parts: [parte({ results: [ore("planned", 10), ore("actual", 9)] }), futura] })) });
  await apri();
  campo("Che cosa vedere", "andamento");
  campo("Indicatore da seguire", "KPI-RIS-07");
  clic("Calcola");
  await screen.findByRole("table", { name: "Andamento" });
  expect(screen.getAllByRole("figure").map((f) => f.querySelectorAll("circle").length)).toEqual([2, 1]);
});

test("confronto fra periodi: si dice la tariffa che manca solo nell'altro periodo, e che qualche visita non ha un esito", async () => {
  const altro = parte({ results: [conta("KPI-VIS-08", 3)], differences: [{ metric_key: "KPI-VIS-08", measure: "count", absolute: -3, relative: -100, reason: null }], missing_rates: [{ kind: "chilometro", name: null }] });
  monta({ calcolo: () => json(200, esitoStat({ results: [conta("KPI-VIS-08", 0)], missing_rates: [], parts: [altro] })) });
  await apri();
  campo("Che cosa vedere", "periodo");
  clic("Calcola");
  await screen.findByText(/per completare i costi manca .*chilometr/);
  expect(screen.getByText(/per le date di tutti e due i periodi/)).toBeTruthy();
  expect(screen.getByText(/^Una visita senza un esito/)).toBeTruthy();
});

test("prestazioni non caricate: il filtro della vista si vede e si può togliere; un nome rifiutato si dice", async () => {
  const v = vistaDa({ ...PARTENZA, prestazione: "bbbbbbbb-0000-4000-8000-000000000009" }, "Mia", true);
  const st = monta({ prestazioni: () => problema(500, "errore"), disposizione: () => json(200, disposizioneStat({ views: [v], version: 4 })), scriviDisposizione: () => problema(422, "non_valido") });
  await apri();
  const scelta = screen.getByLabelText("Prestazione") as HTMLSelectElement;
  expect(scelta.selectedOptions[0]?.textContent).toMatch(/nome non caricato/);
  campo("Prestazione", "");
  clic("Calcola");
  await screen.findByRole("heading", { name: /^Dal / });
  expect(st.domande[0]?.filters?.service_id).toBeNull();
  clic("Salva questa vista");
  campo("Nome della vista", "Mia\u00a0  nuova ");
  clic("Salva vista");
  await screen.findByText(/la vista non è valida/);
  expect(st.scritture[0]?.corpo.views[1]?.label).toBe("Mia nuova");
});

test("l'altro periodo scelto a mano comprende il suo ultimo giorno; l'anno prima si chiede dal modulo", async () => {
  const st = monta({ calcolo: () => json(200, esitoStat({ parts: [parte({ differences: [] })] })) });
  await apri();
  campo("Che cosa vedere", "periodo");
  campo("Periodo", "date");
  campo("Primo giorno", "2026-12-01");
  campo("Ultimo giorno (compreso)", "2026-12-31");
  campo("Confronta con", "date");
  campo("Primo giorno dell'altro periodo", "2026-11-01");
  campo("Ultimo giorno dell'altro periodo (compreso)", "2026-11-30");
  clic("Calcola");
  await screen.findByRole("heading", { name: /^Dal / });
  campo("Confronta con", "anno_prima");
  clic("Calcola");
  await waitFor(() => expect(st.domande).toHaveLength(2));
  expect(st.domande.map((d) => d.comparison)).toEqual([{ kind: "periodo", period_start: "2026-11-01", period_end: "2026-12-01" }, { kind: "periodo", period_start: "2025-12-01", period_end: "2026-01-01" }]);
});

test("ogni salvataggio cambia solo ciò che si è cambiato: le altre viste e l'ordine restano", async () => {
  const [a, b, c] = [vistaDa({ ...PARTENZA, tipo: "singola" }, "A", true), vistaDa(PARTENZA, "B", false), vistaDa({ ...PARTENZA, priorita: "urgente" }, "C", false)];
  const panels = disposizioneStat().panels.slice().reverse();
  const st = monta({ disposizione: () => json(200, disposizioneStat({ panels, views: [a!, b!, c!], version: 7 })) });
  await apri();
  clic("Disponi la pagina");
  clic("Salva disposizione");
  await screen.findByText(/^Fatto: disposizione salvata/);
  expect(st.scritture[0]?.corpo).toEqual({ panels, views: [a, b, c] });
  campo("Viste salvate", "B");
  campo("Priorità", "ordinaria");
  clic("Salva questa vista");
  clic("Salva vista");
  await screen.findByText("Fatto: vista «B» aggiornata.");
  expect(st.scritture[1]?.corpo).toEqual({ panels, views: [a, { ...b, filters: { ...b!.filters, priority: "ordinaria" } }, c] });
  clic("Elimina vista");
  clic("Elimina");
  await screen.findByText("Fatto: vista «B» eliminata.");
  expect(st.scritture[2]?.corpo).toEqual({ panels, views: [a, c] });
  campo("Viste salvate", "C");
  clic("Salva questa vista");
  fireEvent.click(screen.getByLabelText("Apri le statistiche con questa vista"));
  clic("Salva vista");
  await screen.findByText("Fatto: vista «C» aggiornata.");
  expect(st.scritture[3]?.corpo).toEqual({ panels, views: [{ ...a, is_default: false }, { ...c, is_default: true }] });
});

test("troppe parti: il messaggio dice che cosa cambiare", async () => {
  monta({ calcolo: () => json(422, { type: "x", title: "x", status: 422, code: "richiesta_non_valida", field_errors: [{ field: "comparison", code: "confronto_troppo_lungo" }] }) });
  await apri();
  campo("Che cosa vedere", "sedi");
  clic("Calcola");
  await screen.findByText(/troppe parti da confrontare/);
});

test("disporre la pagina: ordine e gruppi nascosti valgono per le tabelle e per ciò che si chiede", async () => {
  const st = monta();
  await apri();
  clic("Disponi la pagina");
  clic("Sposta su Perché le visite non sono state completate");
  for (const g of PANNELLI_STAT.filter((x) => !["esiti", "mezzi", "motivi"].includes(x))) {
    const nome = { domanda: "Richieste e prestazioni", puntualita: "Puntualità", durata: "Durata", attesa: "Attesa", urgenze: "Urgenze", continuita: "Continuità", operatori: "Operatori", viaggi: "Viaggi", costi: "Costi dei giri del periodo", margini: "Costi, ricavi e margini delle visite" }[g as "domanda"];
    fireEvent.click(screen.getByLabelText(nome));
  }
  clic("Salva disposizione");
  await screen.findByText(/disposizione salvata/);
  expect(st.scritture[0]?.versione).toBe('"0"');
  expect(st.scritture[0]?.corpo.panels.filter((p) => p.visible).map((p) => p.panel)).toEqual(["esiti", "mezzi", "motivi"]);
  expect(st.scritture[0]?.corpo.panels.at(-2)?.panel).toBe("motivi");
  expect(screen.queryByRole("button", { name: "Salva disposizione" })).toBeNull();
  clic("Calcola");
  await screen.findByRole("table", { name: "Mezzi" });
  expect(st.domande[0]?.metrics).toEqual(["KPI-VIS-04", "KPI-VIS-09", "KPI-RIS-09", "KPI-RIS-11", "KPI-RIS-13"]);
  expect(screen.getAllByRole("table").map((t) => within(t).getByRole("caption").textContent)).toEqual(["Come sono andate le visite", "Mezzi", "Motivi"]);
  clic("Disponi la pagina");
  for (const nome of ["Come sono andate le visite", "Mezzi", "Perché le visite non sono state completate"]) fireEvent.click(screen.getByLabelText(nome));
  expect(screen.getByRole("alert").textContent).toMatch(/lascia almeno un gruppo/);
  expect((screen.getByRole("button", { name: "Salva disposizione" }) as HTMLButtonElement).disabled).toBe(true);
});

test("viste: si salva, si apre, si sostituisce, si elimina; quella predefinita si apre da sola", async () => {
  const st = monta();
  await apri();
  campo("Priorità", "urgente");
  clic("Salva questa vista");
  clic("Salva vista");
  expect(screen.getByRole("alert").textContent).toMatch(/scrivi un nome/);
  campo("Nome della vista", " Urgenze ");
  clic("Salva vista");
  await screen.findByText("Fatto: vista «Urgenze» salvata.");
  expect(st.scritture[0]?.corpo.views).toMatchObject([{ label: "Urgenze", is_default: false, period: "mese_scorso", show: "numeri", site_ids: null, filters: { priority: "urgente" } }]);
  expect(st.domande).toHaveLength(0);
  campo("Viste salvate", "");
  campo("Priorità", "");
  campo("Viste salvate", "Urgenze");
  expect((screen.getByLabelText("Priorità") as HTMLSelectElement).value).toBe("urgente");
  campo("Viste salvate", "");
  clic("Salva questa vista");
  campo("Nome della vista", "urgenze");
  clic("Salva vista");
  expect(screen.getByRole("alert").textContent).toMatch(/hai già una vista/);
  campo("Viste salvate", "Urgenze");
  campo("Tipo di richiesta", "singola");
  clic("Salva questa vista");
  fireEvent.click(screen.getByLabelText("Apri le statistiche con questa vista"));
  clic("Salva vista");
  await screen.findByText("Fatto: vista «Urgenze» aggiornata.");
  expect(st.scritture[1]).toMatchObject({ versione: '"1"', corpo: { views: [{ label: "Urgenze", is_default: true, filters: { priority: "urgente", kind: "singola" } }] } });
  clic("Elimina vista");
  clic("Elimina");
  await screen.findByText("Fatto: vista «Urgenze» eliminata.");
  expect(st.scritture[2]?.corpo.views).toEqual([]);
  cleanup();
  const v = vistaDa({ ...PARTENZA, mostra: "andamento", indicatore: "KPI-VIS-09", sedi: [SEDI_STAT[0]!.id, "via"] }, "Mia", true);
  monta({ disposizione: () => json(200, disposizioneStat({ views: [v], version: 4 })) });
  await apri();
  expect((screen.getByLabelText("Viste salvate") as HTMLSelectElement).value).toBe("Mia");
  expect((screen.getByLabelText("Indicatore da seguire") as HTMLSelectElement).value).toBe("KPI-VIS-09");
  expect(screen.getByRole("alert").textContent).toMatch(/non c'è più/);
});

test("disposizione non letta o cambiata altrove: si dice, e non si sovrascrive", async () => {
  const st = monta({ disposizione: () => problema(500, "errore") });
  await apri();
  expect(screen.getByRole("alert").textContent).toMatch(/non si sono caricate/);
  for (const name of ["Disponi la pagina", "Salva questa vista"]) expect(screen.queryByRole("button", { name })).toBeNull();
  clic("Calcola"); // i numeri si vedono lo stesso
  await screen.findByRole("table", { name: "Mezzi" });
  expect(st.scritture).toHaveLength(0);
  cleanup();
  let letta = disposizioneStat();
  const altrove = monta({ disposizione: () => json(200, letta), scriviDisposizione: () => problema(412, "versione_diversa") });
  await apri();
  letta = disposizioneStat({ version: 3, views: [vistaDa(PARTENZA, "Altrove", false)] });
  clic("Salva questa vista");
  campo("Nome della vista", "Mia");
  clic("Salva vista");
  await screen.findByText(/in un'altra finestra/);
  expect(within(screen.getByLabelText("Viste salvate")).getByRole("option", { name: "Altrove" })).toBeTruthy();
  clic("Salva vista");
  await waitFor(() => expect(altrove.scritture).toHaveLength(2));
  expect(altrove.scritture[1]).toMatchObject({ versione: '"3"', corpo: { views: [{ label: "Altrove" }, { label: "Mia" }] } });
});
