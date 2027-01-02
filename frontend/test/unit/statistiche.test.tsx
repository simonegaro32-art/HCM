// «Statistiche» (UI-REP-01/02): chi la vede, che cosa si chiede al server, e che un dato mancante non diventi mai uno zero.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";
import App from "../../src/App";
import { creaClient } from "../../src/api/client";
import { controllaDate, giorniDi, oggiIn } from "../../src/statistiche/api";
import { creaServitore, json, problema, sedeA } from "./servitore";
import { creaServitoreStatistiche, esitoStat, SEDI_STAT } from "./servitoreStatistiche";

afterEach(cleanup);

function monta(risposte: Parameters<typeof creaServitoreStatistiche>[0] = {}, ruolo: "D" | "A" = "D") {
  const st = creaServitoreStatistiche(risposte);
  const s = creaServitore({ sedi: [sedeA], autenticato: true, contesto: sedeA.id, ruolo });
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
const premi = () => fireEvent.click(screen.getByRole("button", { name: "Calcola" }));
const campo = (nome: string, value: string) => fireEvent.change(screen.getByLabelText(nome), { target: { value } });
const riga = (nome: RegExp) => screen.getByRole("row", { name: nome }).textContent;

test("periodi: mese scorso a cavallo d'anno, febbraio bisestile, oggi nel fuso della sede", () => {
  expect(giorniDi("mese_scorso", "2027-01-01")).toEqual({ da: "2026-12-01", a: "2026-12-31" });
  expect(giorniDi("questo_mese", "2028-02-10")).toEqual({ da: "2028-02-01", a: "2028-02-29" });
  expect(giorniDi("ultimi_7", "2027-03-03")).toEqual({ da: "2027-02-24", a: "2027-03-02" });
  expect(oggiIn("Europe/Rome", new Date("2026-12-31T23:30:00Z"))).toBe("2027-01-01");
  expect(controllaDate("2027-01-02", "2027-01-01", 366)).toMatch(/prima del primo/);
  expect(controllaDate("", "2027-01-01", 366)).toMatch(/scegli/);
  expect(controllaDate("2027-01-01", "2028-01-01", 366)).toBeUndefined();
  expect(controllaDate("2027-01-01", "2028-01-02", 366)).toMatch(/366/);
});

test("l'Amministrativo non ha la voce", async () => {
  monta({}, "A");
  await screen.findByRole("button", { name: "Il mio account" });
  expect(screen.queryByRole("button", { name: "Statistiche" })).toBeNull();
});

test("la domanda porta la fine esclusa, le sedi scelte e i filtri", async () => {
  const st = monta();
  await apri();
  campo("Periodo", "date");
  campo("Primo giorno", "2026-12-10");
  campo("Ultimo giorno (compreso)", "2026-12-31");
  campo("Priorità", "urgente");
  campo("Prestazione", "bbbbbbbb-0000-4000-8000-000000000001");
  campo("Tipo di richiesta", "ricorrente");
  fireEvent.click(screen.getByLabelText("Sede B"));
  premi();
  await waitFor(() => expect(st.domande).toHaveLength(1));
  expect(st.domande[0]).toEqual({
    period_start: "2026-12-10", period_end: "2027-01-01", site_ids: [SEDI_STAT[0]?.id],
    filters: { service_id: "bbbbbbbb-0000-4000-8000-000000000001", priority: "urgente", kind: "ricorrente" },
  });
});

test("numeri con il loro conto; un dato che manca è detto a parole, mai zero", async () => {
  monta({ calcolo: () => json(200, esitoStat({ missing_rates: [] })) });
  await apri();
  premi();
  await screen.findByRole("heading", { name: "Dal 01/12/2026 al 31/12/2026" });
  expect(riga(/^Visite completate/)).toContain("1.095");
  expect(riga(/^Completate fra/)).toContain("86,4%95 su 110 visite chiuse. Dato parziale: 1 visita non ha ancora un esito");
  expect(riga(/^Ritardo medio/)).toContain("Non calcolabileNessuna visita cominciata nel periodo");
  expect(riga(/^Durata media/)).toContain("31,3 minMedia su 4 visite completate. Dato parziale: 2 visite non hanno ancora un esito");
  expect(riga(/^Urgenze richieste/)).toContain("Non calcolabileRiguarda solo le urgenze: togli il filtro «Ordinaria»");
  expect(riga(/^Stesso operatore/)).toContain("75,0%3 su 4 visite confrontabili. Dato parziale: 2 non si possono confrontare");
  const motivi = within(screen.getByRole("table", { name: "Motivi" })).getAllByRole("row").slice(1).map((r) => r.textContent);
  expect(motivi).toEqual(["AnnullataLo chiede il paziente266,7%", "AnnullataSostituita da una modifica della ricorrenza133,3%", "Non eseguitaPaziente assente1100,0%"]);
  expect(screen.getByText(/Sedi: Sede A, Sede B\. Nessun filtro\. Dati aggiornati alle 10:30 del 01\/01\/2027/)).toBeTruthy();
  expect(screen.queryByRole("alert")).toBeNull();
});

test("operatori, mezzi e viaggi: previsto e mancante a parole, mai uno zero né il numero di una persona", async () => {
  monta();
  await apri();
  premi();
  await screen.findByRole("table", { name: "Viaggi" });
  const tabella = (name: string) => within(screen.getByRole("table", { name })).getAllByRole("row").slice(1).map((r) => r.textContent);
  expect(riga(/^Uso delle ore lavorabili/)).toContain("61,5%4,0 ore su 6,5");
  expect(riga(/^Ore di visita svolte/)).toContain("1,0 oreDato parziale: si conoscono 3 visite su 5");
  expect(tabella("Mezzi")).toHaveLength(2);
  expect(riga(/^Mezzi usati/)).toContain("2");
  expect(riga(/^Ore impegnate con il mezzo fermo/)).toContain("0,0 ore");
  expect(tabella("Viaggi")).toHaveLength(1);
  expect(riga(/^Chilometri previsti/)).toContain("1.234,6 kmDato parziale: 8 tratte su 10 hanno i chilometri");
  expect(screen.getByText(/^Non misurati: chilometri effettivi\. Il programma non segue/)).toBeTruthy();
  expect(screen.getByText(/^Non calcolabili: mezzi disponibili\. Servono gli orari/)).toBeTruthy();
  expect(tabella("Operatori per qualifica")).toEqual(["OSS3120,0 ore45,3%30,0 ore12,5 ore (si conoscono 20 visite su 24)", "Fisioterapista1Non mostratoNon mostrato0,0 oreNon calcolabile (si conoscono 0 visite su 2)"]);
  expect(screen.getByText(/^«Non mostrato»: il numero riguarda una persona sola/)).toBeTruthy();
  expect(screen.queryByText(/togli i filtri per vederli/)).toBeNull();
});

test("con un filtro sulle visite operatori e mezzi lasciano il posto a una frase", async () => {
  const senza = esitoStat().results.map((m) => (m.metric_key.startsWith("KPI-VIS") ? m : { ...m, value: null, numerator: null, denominator: null, quality: { status: "not_applicable" as const, reason: "filter_not_supported" as const } }));
  monta({ calcolo: () => json(200, esitoStat({ filters: { kind: "singola" }, results: senza, qualifications: null })) });
  await apri();
  premi();
  await screen.findByText(/togli i filtri per vederli/);
  for (const name of ["Operatori", "Mezzi", "Viaggi", "Operatori per qualifica"]) expect(screen.queryByRole("table", { name })).toBeNull();
});

test("dati insufficienti e periodo futuro si dicono a parole", async () => {
  const manca = (metric_key: string, reason: "pending_outcome" | "insufficient_coverage") => ({
    metric_key, measure: "rate" as const, unit: "percento" as const, value: null, numerator: null, denominator: 0, quality: { status: "unavailable" as const, reason, valid_count: 0, expected_count: 3 },
  });
  monta({ calcolo: () => json(200, esitoStat({ period_state: "futuro", results: [manca("KPI-VIS-09", "pending_outcome"), manca("KPI-VIS-22", "insufficient_coverage")] })) });
  await apri();
  premi();
  await screen.findByText(/il periodo non è ancora cominciato/);
  expect(riga(/^Completate fra/)).toContain("Non calcolabileDati insufficienti: 3 visite non hanno ancora un esito");
  expect(riga(/^Stesso operatore/)).toContain("Non calcolabileDati insufficienti: nessuna delle 3 visite si può confrontare");
});

test("periodo in corso e filtri cambiati dopo il calcolo si dicono", async () => {
  monta({ calcolo: () => json(200, esitoStat({ period_state: "in_corso", reasons: [] })) });
  await apri();
  premi();
  await screen.findByText(/il periodo non è ancora finito/);
  expect(screen.getByText(/Nessuna visita annullata, interrotta/)).toBeTruthy();
  campo("Tipo di richiesta", "singola");
  expect(screen.getByText(/ancora quelli di prima/)).toBeTruthy();
  campo("Tipo di richiesta", "");
  expect(screen.queryByText(/ancora quelli di prima/)).toBeNull();
});

test("errori: nessuna sede, periodo rovesciato, troppo lento, sede tolta, rete, sessione finita", async () => {
  let risposta: () => Response = () => problema(503, "statistiche_troppo_lente");
  const st = monta({ calcolo: () => risposta() });
  await apri();
  for (const s of ["Sede A", "Sede B"]) fireEvent.click(screen.getByLabelText(s));
  premi();
  expect((await screen.findByRole("alert")).textContent).toMatch(/almeno una sede/);
  fireEvent.click(screen.getByLabelText("Sede A"));
  campo("Periodo", "date");
  campo("Ultimo giorno (compreso)", "2020-01-01");
  premi();
  expect(screen.getByRole("alert").textContent).toMatch(/viene prima/);
  campo("Ultimo giorno (compreso)", "20270-05-05"); // il campo accetta anni di sei cifre: la pagina resta in piedi
  premi();
  expect(screen.getByRole("alert").textContent).toMatch(/controlla l'anno/);
  expect(st.domande).toHaveLength(0);
  campo("Periodo", "mese_scorso");
  premi();
  await screen.findByText(/richiede troppo tempo/);
  risposta = () => problema(404, "risorsa_non_disponibile");
  premi();
  await screen.findByText(/non è più disponibile/);
  risposta = () => { throw new TypeError("rete"); };
  premi();
  await screen.findByText(/connessione|rete|server/i);
  risposta = () => problema(401, "non_autenticato");
  await waitFor(() => expect(screen.getByRole("button", { name: "Calcola" })).toBeTruthy());
  premi();
  await screen.findByLabelText(/Password/);
});

test("registro negato o prestazioni non caricate", async () => {
  monta({ registro: () => problema(403, "ruolo_non_consentito") });
  fireEvent.click(await screen.findByRole("button", { name: "Statistiche" }));
  await screen.findByText(/le vede solo la Direzione/);
  cleanup();
  monta({ prestazioni: () => problema(500, "errore") });
  await apri();
  expect(screen.getByRole("alert").textContent).toMatch(/elenco delle prestazioni non si è caricato/);
});

test("costi e margini: euro con i centesimi, che cosa manca, il ricavo facoltativo a parte", async () => {
  monta();
  await apri();
  premi();
  await screen.findByRole("table", { name: "Costi dei giri del periodo" });
  expect(riga(/^Costo diretto stimato/)).toContain("1.249,80 €Dato parziale: 3 su 10 giri, perché mancano delle tariffe");
  expect(riga(/^Costo delle visite/)).toContain("0,00 €Nessun giro nel periodo");
  expect(riga(/^Costo logistico medio/)).toContain("9,90 €Su 2 visite completate");
  expect(riga(/^Margine diretto stimato/)).toContain("-8,46 €Dato parziale: 1 su 2 visite completate, perché mancano delle tariffe");
  expect(riga(/^Margine in percentuale/)).toContain("Non calcolabileIl ricavo è zero");
  const righe = within(screen.getByRole("table", { name: "Per prestazione" })).getAllByRole("row").slice(1).map((r) => r.textContent);
  expect(righe).toEqual(["Medicazione216,60 €25,00 € (su 1 visita di 2)8,40 € (su 1 visita di 2)33,6%Nessuna", "Prelievo1Non calcolabileNon calcolabileNon calcolabileNon calcolabile12,00 € (su 1 visita di 2)"]);
  expect(screen.getByRole("alert").textContent).toMatch(/per completare i costi manca il costo orario di OSS; il costo al chilometro\. Inseriscilo/);
  expect(screen.getByText(/^Senza un ricavo, tutto il periodo o in parte: Prelievo\. /)).toBeTruthy();
});
