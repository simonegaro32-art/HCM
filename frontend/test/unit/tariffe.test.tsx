// «Tariffe» (UI-REP-05, W-REP-005): importi con la virgola, passato solo con un motivo, chi sostituisce dice che cosa ha visto.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { creaClient } from "../../src/api/client";
import Tariffe from "../../src/statistiche/Tariffe";
import { leggiEuro, scriviEuro } from "../../src/statistiche/tariffeApi";
import { problema, TENANT } from "./servitore";
import { creaServitoreStatistiche, TARIFFE } from "./servitoreStatistiche";

afterEach(cleanup);

async function monta(risposte: Parameters<typeof creaServitoreStatistiche>[0] = {}) {
  const st = creaServitoreStatistiche(risposte);
  const finto = async (i: RequestInfo | URL, init?: RequestInit) => (await st.gestisci(i instanceof Request ? i : new Request(i, init))) ?? problema(404, "x");
  const suCambiate = vi.fn(), suTorna = vi.fn(), sessioneScaduta = vi.fn();
  render(<Tariffe client={creaClient("http://api.prova", finto as typeof fetch)} tenantId={TENANT} {...{ suCambiate, suTorna, sessioneScaduta }} />);
  return { ...st, suCambiate, suTorna, sessioneScaduta };
}
const campo = (nome: string, value: string) => fireEvent.change(screen.getByLabelText(nome), { target: { value } });
const salva = () => fireEvent.click(screen.getByRole("button", { name: "Salva tariffa" }));
const pronta = () => screen.findByRole("button", { name: "Salva tariffa" });

test("importi: la virgola sì, il punto delle migliaia no", () => {
  expect(["20,50", "20.5", " 7 €", "0", "0,4250"].map(leggiEuro)).toEqual(["20.50", "20.5", "7", "0", "0.4250"]);
  for (const no of ["", "1.000", "1.000,50", "-3", "abc", "1,23456", "100001", "1e3"]) expect(leggiEuro(no)).toBeUndefined();
  expect([scriviEuro("0.4250"), scriviEuro("1200"), scriviEuro(null)]).toEqual(["0,425 €", "1.200,00 €", "Nessuna"]);
});

test("l'elenco dice quanto vale oggi, da quando cambia e che cosa manca", async () => {
  await monta();
  await pronta();
  const righe = within(screen.getByRole("table", { name: "Costo orario per qualifica" })).getAllByRole("row").slice(1);
  expect(righe[0]?.textContent).toMatch(/^OSS20,50 €Dal 01\/12\/2026\. Dal 01\/02\/2027: 24,00 €/);
  expect(righe[0]?.textContent).toContain("Dal 01/12/2026: 99,00 €, sostituita");
  expect(righe[0]?.textContent).toContain("Correzione: l'importo era sbagliato");
  expect(righe[1]?.textContent).toContain("Da inserire");
  expect(screen.getByRole("row", { name: /^Medicazione/ }).textContent).toContain("Nessuna");
  expect(screen.getByText(/Nessuna persona ha un costo suo/)).toBeTruthy();
});

test("una tariffa nuova da oggi: nessun motivo, niente da sostituire", async () => {
  const st = await monta();
  await pronta();
  salva();
  expect(screen.getByRole("alert").textContent).toMatch(/scegli la qualifica/);
  fireEvent.click(screen.getByRole("button", { name: "Inserisci: Infermiere" }));
  campo("Euro all'ora", "1.000");
  salva();
  expect(screen.getByRole("alert").textContent).toMatch(/senza il punto delle migliaia/);
  campo("Euro all'ora", "28,40");
  salva();
  expect((await screen.findByText(/^Fatto:/)).textContent).toBe("Fatto: Infermiere, 28,40 € all'ora dal 02/01/2027.");
  expect(st.tariffe).toEqual([{ kind: "orario_qualifica", target_id: TARIFFE.items[1]?.target_id, value: "28.40", effective_from: "2027-01-02", replaces: null, correction_reason: null }]);
  expect(screen.getByRole("row", { name: /^Infermiere/ }).textContent).toContain("28,40 €Dal 02/01/2027");
  expect(st.suCambiate).toHaveBeenCalledOnce();
});

test("una data passata chiede il motivo e dice quale tariffa sostituisce", async () => {
  const st = await monta();
  await pronta();
  fireEvent.click(screen.getByRole("button", { name: "Cambia: OSS" }));
  campo("Vale dal giorno", "2026-12-01");
  campo("Euro all'ora", "21");
  expect(screen.getByText(/cambieranno anche le statistiche di periodi già finiti/)).toBeTruthy();
  expect(screen.getByText(/c'è già una tariffa \(20,50 €\)/)).toBeTruthy();
  salva();
  expect(screen.getByText(/Scegli perché lo correggi/)).toBeTruthy();
  expect(st.tariffe).toHaveLength(0);
  campo("Perché correggi il passato", "valore_sbagliato");
  salva();
  await screen.findByText(/^Fatto:/);
  expect(st.tariffe[0]).toMatchObject({ replaces: "r2", correction_reason: "valore_sbagliato", value: "21" });
});

test("una data sbagliata si sposta: la tariffa vecchia si indica e non vale più", async () => {
  const st = await monta();
  await pronta();
  fireEvent.click(screen.getByRole("button", { name: "Cambia: OSS" }));
  expect(screen.queryByLabelText("Perché correggi il passato")).toBeNull();
  campo("Sostituisce", "r2");
  campo("Euro all'ora", "20,50");
  expect(screen.getByText(/la tariffa dal 01\/12\/2026 \(20,50 €\) non varrà più/)).toBeTruthy();
  salva();
  expect(screen.getByText(/Scegli perché lo correggi/)).toBeTruthy();
  campo("Perché correggi il passato", "data_sbagliata");
  salva();
  await screen.findByText(/^Fatto:/);
  expect(st.tariffe).toEqual([expect.objectContaining({ replaces: "r2", effective_from: "2027-01-02", correction_reason: "data_sbagliata" })]);
});

test("il chilometro non ha una voce da scegliere; si può togliere la tariffa da un giorno", async () => {
  const st = await monta();
  await pronta();
  campo("Che cosa", "chilometro");
  expect(screen.queryByLabelText("Qualifica")).toBeNull();
  campo("Vale dal giorno", "2027-03-01");
  fireEvent.click(screen.getByLabelText("Da questo giorno nessuna tariffa"));
  salva();
  await screen.findByText(/nessuna tariffa dal 01\/03\/2027/);
  expect(st.tariffe[0]).toMatchObject({ kind: "chilometro", target_id: null, value: null, replaces: null });
});

test("cambiata da un'altra persona: niente di salvato, elenco riletto", async () => {
  let letture = 0;
  const st = await monta({ salva: () => problema(409, "conflitto"), tariffe: () => { letture += 1; return new Response(JSON.stringify(TARIFFE), { status: 200, headers: { "content-type": "application/json" } }); } });
  await pronta();
  campo("Che cosa", "chilometro");
  campo("Euro al chilometro", "0,5");
  salva();
  await screen.findByText(/questa tariffa è cambiata/);
  await waitFor(() => expect(letture).toBe(2));
  expect(st.suCambiate).not.toHaveBeenCalled();
  expect((screen.getByLabelText("Euro al chilometro") as HTMLInputElement).value).toBe("0,5");
});

test("risposta persa: non dice che non è salvata, e le statistiche si segnano da ricalcolare", async () => {
  let letture = 0;
  const st = await monta({
    salva: () => { throw new TypeError("rete"); },
    tariffe: () => { if (++letture === 2) throw new TypeError("rete"); return new Response(JSON.stringify(TARIFFE), { status: 200, headers: { "content-type": "application/json" } }); },
  });
  await pronta();
  campo("Che cosa", "chilometro");
  campo("Euro al chilometro", "0,5");
  salva();
  await screen.findByText(/non si sa se la tariffa è stata salvata/);
  expect(st.suCambiate).toHaveBeenCalledOnce();
  // anche la rilettura fallisce: il primo avviso resta, e si può riprovare
  const rileggi = await screen.findByRole("button", { name: "Rileggi l'elenco" });
  expect(screen.getByText(/non si sa se la tariffa è stata salvata.*può essere vecchio/)).toBeTruthy();
  fireEvent.click(rileggi);
  await waitFor(() => expect(screen.queryByRole("button", { name: "Rileggi l'elenco" })).toBeNull());
  expect(screen.queryByText(/non si sa se/)).toBeNull();
});

test("durante il salvataggio non si esce dalla pagina", async () => {
  let rispondi: (r: Response) => void = () => undefined;
  await monta({ salva: () => new Promise<Response>((r) => { rispondi = r; }) as unknown as Response });
  await pronta();
  campo("Che cosa", "chilometro");
  campo("Euro al chilometro", "0,5");
  salva();
  const torna = screen.getByRole("button", { name: "Torna alle statistiche" }) as HTMLButtonElement;
  await waitFor(() => expect(torna.disabled).toBe(true));
  await waitFor(() => { rispondi(problema(409, "conflitto")); expect(torna.disabled).toBe(false); });
  expect(screen.getByText(/questa tariffa è cambiata/)).toBeTruthy();
});

test("senza permesso, e ritorno alle statistiche", async () => {
  const st = await monta({ tariffe: () => problema(403, "permesso_negato") });
  await screen.findByText(/solo la Direzione di tutte le sedi/);
  fireEvent.click(screen.getByRole("button", { name: "Torna alle statistiche" }));
  expect(st.suTorna).toHaveBeenCalledOnce();
});
