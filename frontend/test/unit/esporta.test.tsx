// «Esporta» (W-HUB-013, CA-HUB-013-01, GX-HUB-013): scelte, file, modelli, permessi ed errori. Server finto, dati sintetici. Orologio fermo
// al 14/12/2026, un lunedi.
import type { components } from "@hcm/api-types";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { creaClient } from "../../src/api/client";
import { ProviderSede, type ContestoSede } from "../../src/contesto/sede";
import Esporta from "../../src/hub/Esporta";
import { giorniScelti, manca, partenza, PERIODI } from "../../src/hub/esportaApi";
import { OPA, VEA } from "./datiVisite";
import { json, problema, sedeA, TENANT } from "./servitore";

type S = components["schemas"];
const SVC = "c0000000-0000-4000-8000-000000000001";
const M1 = "ef000000-0000-4000-8000-000000000001";
const col = (key: string, label: string, base = true) => ({ key, label, default: base });
const VISITE: S["EspElenco"] = { dataset: "visite", label: "Visite", needs_period: true, max_rows: 5000, note: "", filters: ["visit_state", "priority", "service_id", "operator_id", "vehicle_id"],
  columns: [col("inizio", "Inizio concordato"), col("paziente", "Paziente"), col("telefono", "Telefono", false), col("stato", "Stato")] };
const PAZIENTI: S["EspElenco"] = { dataset: "pazienti", label: "Pazienti", needs_period: false, max_rows: 20000, note: "I pazienti della sede.", filters: [], columns: [col("cognome", "Cognome"), col("nome", "Nome")] };
const modello = (over: Partial<S["EspModello"]> = {}): S["EspModello"] => ({ id: M1, version: 3, label: "Urgenti di oggi", dataset: "visite", columns: ["inizio", "stato"], format: "csv", filters: { priority: "urgente", service_id: SVC }, period: "prossimi_7", ...over });

beforeEach(() => { vi.useFakeTimers({ toFake: ["Date"], now: Date.parse("2026-12-14T09:00:00Z") }); });
afterEach(() => { cleanup(); vi.useRealTimers(); vi.restoreAllMocks(); });

interface Opz { elenchi?: S["EspElenco"][]; modelli?: S["EspModello"][]; inutili?: S["EspModelloInutile"][]; forza?: Record<string, (() => Response | Promise<Response>)[]>; cataloghiGiu?: boolean }
function monta(opz: Opz = {}) {
  const chiamate: { che: string; corpo?: Record<string, unknown>; ifMatch: string | null }[] = [];
  const modelli = opz.modelli ?? [];
  const nomi: string[] = [];
  URL.createObjectURL = vi.fn(() => "blob:prova");
  URL.revokeObjectURL = vi.fn();
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) { nomi.push(this.download); });
  const finto = vi.fn(async (i: RequestInfo | URL, init?: RequestInit) => {
    const r = i instanceof Request ? i : new Request(i, init);
    const p = new URL(r.url).pathname;
    const che = `${r.method} ${p.split("/").slice(p.includes("/sites/") ? 7 : 5)[0]}`;
    if (che.includes("export")) {
      const corpo = r.method === "POST" || r.method === "PATCH" ? ((await r.clone().json()) as Record<string, unknown>) : undefined;
      chiamate.push({ che, ...(corpo ? { corpo } : {}), ifMatch: r.headers.get("if-match") });
      const voluta = opz.forza?.[che]?.shift();
      if (voluta) return voluta();
      if (che === "GET exports") return json(200, { items: opz.elenchi ?? [VISITE, PAZIENTI], max_days: 366, max_pdf_columns: 8 });
      if (che === "POST exports") return new Response("byte", { status: 200, headers: { "Content-Type": "application/pdf" } });
      if (che === "GET export-templates") return json(200, { items: [...modelli], unusable: opz.inutili ?? [] });
      if (che === "POST export-templates") { const m = { ...corpo, id: `ef000000-0000-4000-8000-00000000001${modelli.length}`, version: 1 } as S["EspModello"]; modelli.push(m); return json(201, m); }
      if (che === "DELETE export-templates") { modelli.splice(modelli.findIndex((m) => p.endsWith(m.id)), 1); return new Response(null, { status: 204 }); }
      const k = modelli.findIndex((m) => p.endsWith(m.id));
      modelli[k] = { ...modelli[k]!, ...corpo, version: modelli[k]!.version + 1 };
      return json(200, modelli[k]);
    }
    if (p.endsWith("/operators")) return json(200, { items: [{ id: OPA, first_name: "Anna", last_name: "Neri" }], next_cursor: null, as_of: "x" });
    if (p.endsWith("/vehicles")) return json(200, { items: [{ id: VEA, code: "MEZZO-1" }], next_cursor: null, as_of: "x" });
    if (opz.cataloghiGiu) return problema(503, "servizio_non_disponibile");
    if (p.endsWith("/services")) return json(200, { items: [{ id: SVC, name: "Medicazione" }] });
    return json(200, { items: [] });
  });
  const scaduta = vi.fn();
  const sedeNonValida = vi.fn();
  const contesto: ContestoSede = { tenantId: TENANT, accountId: "x", sede: sedeA, leggiBozza: () => "", scriviBozza: () => undefined, sessioneScaduta: scaduta, sedeNonValida };
  const montato = render(<ProviderSede value={contesto}><Esporta client={creaClient("http://hub.test", finto)} /></ProviderSede>);
  return { ...montato, chiamate, nomi, scaduta, sedeNonValida, modelli, corpi: (che: string) => chiamate.filter((c) => c.che === che) };
}
const scegli = (etichetta: string, v: string) => fireEvent.change(screen.getByLabelText(etichetta), { target: { value: v } });
const premi = (nome: string | RegExp) => fireEvent.click(screen.getByRole("button", { name: nome }));
const pronta = () => screen.findByRole("button", { name: "Scarica il file" });

test("periodi: giorni compresi, calcolati sul calendario della sede", () => {
  const s = (periodo: (typeof PERIODI)[number]["valore"]) => giorniScelti({ ...partenza(VISITE), periodo, da: "2026-01-01", a: "2026-01-02" }, "2026-12-14");
  expect(PERIODI.map((p) => Object.values(s(p.valore)).join(" "))).toEqual([
    "2026-12-14 2026-12-14", "2026-12-07 2026-12-13", "2026-12-14 2026-12-20", "2026-12-01 2026-12-31", "2026-11-01 2026-11-30", "2026-01-01 2026-01-02",
  ]);
});

test("prima di chiedere: almeno una colonna, al massimo otto in un PDF, date giuste", () => {
  const limiti = { items: [], max_days: 366, max_pdf_columns: 2 };
  const s = partenza(VISITE);
  expect(manca({ ...s, colonne: [] }, VISITE, limiti, null)).toContain("almeno una colonna");
  expect(manca(s, VISITE, limiti, null)).toContain("al massimo 2 colonne");
  expect(manca({ ...s, formato: "xlsx" }, VISITE, limiti, "2026-12-14")).toBeUndefined();
  expect(manca({ ...s, formato: "csv", periodo: "date", da: "2026-12-14", a: "2026-12-13" }, VISITE, limiti, "2026-12-14")).toContain("prima del primo");
  expect(manca({ ...s, formato: "csv", periodo: "date", da: "2025-01-01", a: "2026-12-13" }, VISITE, limiti, "2026-12-14")).toContain("366");
});

test("CA-HUB-013-01: filtri, colonne scelte e formato arrivano al server e il file si salva col suo nome", async () => {
  const x = monta();
  await pronta();
  await screen.findByRole("option", { name: "Medicazione" });
  await screen.findByRole("option", { name: "Anna Neri" });
  expect((screen.getByLabelText("Telefono") as HTMLInputElement).checked).toBe(false);
  scegli("Periodo", "prossimi_7");
  expect(screen.getByText("Dal 14/12/2026 al 20/12/2026.")).toBeTruthy();
  scegli("Stato della visita", "da_eseguire");
  scegli("Prestazione", SVC);
  scegli("Operatore", OPA);
  fireEvent.click(screen.getByLabelText("Stato"));
  fireEvent.click(screen.getByLabelText("Telefono"));
  scegli("Formato", "xlsx");
  premi("Scarica il file");
  expect((await screen.findByText(/^Fatto: il file è pronto/)).textContent).toContain("Cancellalo");
  expect(x.corpi("POST exports").map((c) => c.corpo)).toEqual([{
    dataset: "visite", columns: ["inizio", "paziente", "telefono"], format: "xlsx", filters: { visit_state: "da_eseguire", service_id: SVC, operator_id: OPA }, period_start: "2026-12-14", period_end: "2026-12-20",
  }]);
  expect(x.nomi).toEqual(["visite_SA_2026-12-14_2026-12-20_filtrato.xlsx"]);
  scegli("Priorità", "urgente"); // il «Fatto» era del file di prima
  expect(screen.queryByText(/^Fatto/)).toBeNull();
});

test("un elenco senza periodo: niente date nella richiesta, filtri e colonne dell'elenco di prima spariscono", async () => {
  const x = monta();
  await pronta();
  scegli("Priorità", "urgente");
  scegli("Elenco", "pazienti");
  expect(screen.queryByLabelText("Periodo")).toBeNull();
  expect(screen.queryByText("Filtri")).toBeNull();
  expect(screen.getByText("I pazienti della sede.")).toBeTruthy();
  premi("Scarica il file");
  await screen.findByText(/^Fatto/);
  expect(x.corpi("POST exports")[0]?.corpo).toEqual({ dataset: "pazienti", columns: ["cognome", "nome"], format: "pdf", filters: {} });
  expect(x.nomi).toEqual(["pazienti_SA_2026-12-14.pdf"]);
});

test("date a mano sbagliate o nessuna colonna: si spiega e non parte niente", async () => {
  const x = monta();
  await pronta();
  scegli("Periodo", "date");
  expect((screen.getByLabelText("Primo giorno") as HTMLInputElement).value).toBe("2026-12-14");
  scegli("Ultimo giorno (compreso)", "2026-12-01");
  premi("Scarica il file");
  expect((await screen.findByRole("alert")).textContent).toContain("viene prima del primo");
  for (const c of ["Inizio concordato", "Paziente", "Stato"]) fireEvent.click(screen.getByLabelText(c));
  premi("Scarica il file");
  expect((await screen.findByRole("alert")).textContent).toContain("almeno una colonna");
  expect(x.corpi("POST exports")).toEqual([]);
});

test("file non riuscito: ogni motivo dice che cosa fare e niente si salva", async () => {
  const troppe = () => json(422, { type: "x", title: "t", status: 422, code: "richiesta_non_valida", correlation_id: "c", field_errors: [{ field: "period_end", code: "troppe_righe" }] });
  const x = monta({ forza: { "POST exports": [troppe, () => problema(503, "esportazioni_occupate"), () => problema(503, "esportazione_troppo_lenta"), () => problema(403, "permesso_negato"), () => Promise.reject(new TypeError("rete")), () => problema(401, "sessione_scaduta"), () => problema(409, "contesto_sede_diverso")] } });
  await pronta();
  for (const atteso of ["più di 5.000 righe", "Riprova tra qualche secondo", "serve troppo tempo", "non consente più di esportare", "server non raggiungibile", "Sessione scaduta"]) {
    premi("Scarica il file");
    await waitFor(() => expect(screen.getByRole("alert").textContent).toContain(atteso));
  }
  expect(x.scaduta).toHaveBeenCalledOnce();
  await pronta();
  premi("Scarica il file");
  await waitFor(() => expect(x.sedeNonValida).toHaveBeenCalledWith(409));
  expect(x.nomi).toEqual([]);
});

test("durante la preparazione non si chiede due volte; cambiando sede il file di quella di prima non si salva", async () => {
  let consegna: (r: Response) => void = () => undefined;
  const x = monta({ forza: { "POST exports": [() => new Promise<Response>((si) => { consegna = si; })] } });
  fireEvent.click(await pronta());
  const attesa = await screen.findByRole("button", { name: "Preparazione del file…" });
  expect((attesa as HTMLButtonElement).disabled).toBe(true);
  expect(screen.getByLabelText("Priorità").matches(":disabled")).toBe(true); // le scelte restano quelle del file
  await waitFor(() => expect(x.corpi("POST exports")).toHaveLength(1));
  x.unmount();
  await act(async () => { consegna(new Response("byte", { status: 200 })); await new Promise((si) => setTimeout(si, 20)); });
  expect(x.nomi).toEqual([]);
});

test("GX-HUB-013: si salva un modello senza operatore né veicolo, si riusa, si aggiorna e si elimina", async () => {
  const x = monta();
  await pronta();
  await screen.findByText(/Non ne hai ancora/);
  await screen.findByRole("option", { name: "Anna Neri" });
  scegli("Periodo", "mese_scorso");
  scegli("Priorità", "urgente");
  scegli("Operatore", OPA);
  premi("Salva come nuovo modello");
  premi("Salva modello");
  expect((await screen.findByRole("alert")).textContent).toContain("scrivi un nome");
  scegli("Nome del modello", "  Urgenti   del mese ");
  premi("Salva modello");
  await screen.findByText("Fatto: modello «Urgenti del mese» salvato, senza operatore, veicolo e date precise: si scelgono ogni volta.");
  expect(x.corpi("POST export-templates")[0]?.corpo).toEqual({ label: "Urgenti del mese", dataset: "visite", columns: ["inizio", "paziente", "stato"], format: "pdf", filters: { priority: "urgente" }, period: "mese_scorso" });
  expect(x.corpi("POST exports")).toEqual([]); // salvare non prepara niente

  scegli("Elenco", "pazienti");
  premi("Usa: Urgenti del mese");
  expect((screen.getByLabelText("Periodo") as HTMLSelectElement).value).toBe("mese_scorso");
  expect((screen.getByLabelText("Operatore") as HTMLSelectElement).value).toBe("");
  scegli("Periodo", "date"); // le date precise non si ricordano
  premi("Aggiorna il modello «Urgenti del mese»");
  await screen.findByText(/«Urgenti del mese» salvato/);
  const patch = x.corpi("PATCH export-templates")[0]!;
  expect([patch.ifMatch, patch.corpo?.period]).toEqual(['"1"', null]);
  expect(await screen.findByText(/date da scegliere/)).toBeTruthy();

  premi("Elimina: Urgenti del mese");
  fireEvent.click(within(screen.getByRole("group", { name: "Elimina il modello Urgenti del mese" })).getByRole("button", { name: "Elimina modello" }));
  await screen.findByText("Fatto: modello «Urgenti del mese» eliminato.");
  expect(x.corpi("DELETE export-templates")[0]?.ifMatch).toBe('"2"');
  await screen.findByText(/Non ne hai ancora/);
});

test("l'ordine delle colonne si cambia, resta aggiungendone una e arriva al server", async () => {
  const x = monta();
  await pronta();
  premi("Sposta su Stato");
  premi("Sposta su Stato");
  expect((screen.getByRole("button", { name: "Sposta su Stato" }) as HTMLButtonElement).disabled).toBe(true);
  fireEvent.click(screen.getByLabelText("Telefono"));
  premi("Sposta giù Inizio concordato");
  premi("Scarica il file");
  await screen.findByText(/^Fatto/);
  expect(x.corpi("POST exports")[0]?.corpo?.["columns"]).toEqual(["stato", "paziente", "inizio", "telefono"]);
});

test("aggiornando un modello le colonne che qui non si vedono restano; un elenco troppo lungo senza filtri non li consiglia", async () => {
  const x = monta({ modelli: [modello({ columns: ["inizio", "indirizzo", "stato"] })], forza: { "POST exports": [() => json(422, { status: 422, code: "richiesta_non_valida", field_errors: [{ field: "dataset", code: "troppe_righe" }] })] } });
  fireEvent.click(await screen.findByRole("button", { name: "Usa: Urgenti di oggi" }));
  fireEvent.click(screen.getByLabelText("Stato"));
  premi("Aggiorna il modello «Urgenti di oggi»");
  await screen.findByText(/^Fatto: modello/);
  expect(x.corpi("PATCH export-templates")[0]?.corpo?.["columns"]).toEqual(["inizio", "indirizzo"]);
  scegli("Elenco", "pazienti");
  premi("Scarica il file");
  const testo = (await screen.findByRole("alert")).textContent;
  expect(testo).toContain("più di 20.000 righe");
  expect(testo).not.toContain("filtro");
});

test("modello con una colonna vietata, un elenco vietato, o da buttare: si dice, e il filtro attivo resta visibile", async () => {
  monta({ cataloghiGiu: true, modelli: [modello({ columns: ["inizio", "indirizzo"] }), modello({ id: "ef000000-0000-4000-8000-000000000002", label: "Chat", dataset: "comunicazioni", columns: ["testo"], filters: {} })], inutili: [{ id: "ef000000-0000-4000-8000-000000000003", version: 1, label: "Vecchio" }] });
  await pronta();
  fireEvent.click(await screen.findByRole("button", { name: "Usa: Urgenti di oggi" }));
  expect(screen.getByText(/aveva una colonna che non puoi vedere/)).toBeTruthy();
  expect((screen.getByLabelText("Prestazione") as HTMLSelectElement).selectedOptions[0]?.textContent).toContain("nome non disponibile");
  expect(screen.getByText(/prestazioni e qualifiche non si sono caricate/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Usa: Chat" })).toBeNull();
  expect(screen.getByText(/In questa sede non puoi esportare questo elenco/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Usa: Vecchio" })).toBeNull();
  expect(screen.getByRole("button", { name: "Elimina: Vecchio" })).toBeTruthy();
});

test("modello cambiato altrove, nome già usato, tetto raggiunto", async () => {
  const x = monta({ modelli: [modello()], forza: { "PATCH export-templates": [() => problema(412, "versione_diversa")], "POST export-templates": [() => problema(409, "nome_usato"), () => problema(409, "troppi_modelli")] } });
  fireEvent.click(await screen.findByRole("button", { name: "Usa: Urgenti di oggi" }));
  premi("Aggiorna il modello «Urgenti di oggi»");
  await screen.findByText(/è cambiato o non c'è più/);
  expect(x.corpi("GET export-templates")).toHaveLength(2);
  premi("Salva come nuovo modello");
  scegli("Nome del modello", "Urgenti di oggi");
  premi("Salva modello");
  await screen.findByText(/hai già un modello con questo nome/);
  premi("Salva modello");
  await screen.findByText(/hai già 20 modelli/);
});

test("nessun elenco consentito, o lettura non riuscita: niente modulo, e si può riprovare", async () => {
  const x = monta({ elenchi: [] });
  await screen.findByText(/non consente di esportare/);
  expect(screen.queryByRole("button", { name: "Scarica il file" })).toBeNull();
  x.unmount();
  monta({ forza: { "GET exports": [() => problema(503, "servizio_non_disponibile")] } });
  expect((await screen.findByRole("alert")).textContent).toContain("non è disponibile");
  premi("Riprova");
  await pronta();
});
