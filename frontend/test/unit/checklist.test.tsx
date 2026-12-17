// Pagina «Checklist» (W-REQ-005, CA-REQ-005-01, DEC-85): esiti del giorno con le mancanze in evidenza (testo, non solo
// colore), checklist della sede, extra a un operatore, rimozione, errori spiegati, 403 che chiude la pagina.
// Fetch finto, orologio fisso (solo Date), nessuna rete, dati sintetici.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { creaClient } from "../../src/api/client";
import { ProviderSede, type ContestoSede } from "../../src/contesto/sede";
import Checklist from "../../src/pagine/Checklist";
import { json, problema, sedeA, TENANT } from "./servitore";

const ADESSO = "2026-12-14T09:00:00Z"; // lunedi, 10:00 a Roma
const OP1 = "c1000000-0000-4000-8000-000000000001";
const OP2 = "c1000000-0000-4000-8000-000000000002";
const BORSA = "e1000000-0000-4000-8000-000000000001";
const BOMBOLA = "e1000000-0000-4000-8000-000000000002";
const VECCHIO = "e1000000-0000-4000-8000-000000000003";
const EXTRA = "e2000000-0000-4000-8000-000000000001";

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date(ADESSO));
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
});

const base = `/api/v1/tenants/${TENANT}/sites/${sedeA.id}/checklists`;
const voce = (tipo: string, label: string, status: string, origins: string[], extra: string | null = null, controllata: string | null = null) => ({
  equipment_type_id: tipo, code: label.toUpperCase(), label, origins, status, last_checked_at: controllata, item_id: null, revision: 1, extra_id: extra,
});

function servitore(opz: { negato?: boolean; forza?: Record<string, () => Response> } = {}) {
  const chiamate: { metodo: string; percorso: string; corpo?: unknown; query: string }[] = [];
  let standard = [{ equipment_type_id: BORSA, code: "BORSA", label: "Borsa", type_active: true, since: "2026-12-01" }, { equipment_type_id: VECCHIO, code: "VECCHIO", label: "Vecchio", type_active: false, since: "2026-11-01" }];
  let conExtra = true;
  const esiti = () => ({
    site_id: sedeA.id, service_date: "2026-12-14", shortages: conExtra ? 1 : 0,
    operators: [
      { operator_id: OP1, code: "C001", first_name: "Ada", last_name: "Rossi", checklist_id: "x", shortages: conExtra ? 1 : 0, items: [
        voce(BORSA, "Borsa", "disponibile", ["standard_operatore", "standard_sede"], null, "2026-12-14T06:30:00Z"),
        ...(conExtra ? [voce(BOMBOLA, "Bombola", "non_disponibile", ["manuale"], EXTRA, "2026-12-14T06:31:00Z")] : []),
      ] },
      { operator_id: OP2, code: "C002", first_name: "Bruno", last_name: "Verdi", checklist_id: null, shortages: 0, items: [voce(BORSA, "Borsa", "non_controllato", ["standard_sede"])] },
    ],
  });
  const fetchFinto = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const r = input instanceof Request ? input : new Request(input, init);
    const url = new URL(r.url);
    const corpo = ["POST", "PUT"].includes(r.method) ? await r.clone().json().catch(() => undefined) : undefined;
    chiamate.push({ metodo: r.method, percorso: url.pathname, query: url.search, ...(corpo ? { corpo } : {}) });
    const chiave = `${r.method} ${url.pathname}`;
    if (opz.forza?.[chiave]) return opz.forza[chiave]!();
    if (chiave === `GET /api/v1/tenants/${TENANT}/equipment-types`) {
      return json(200, { items: [
        { id: BORSA, code: "BORSA", label: "Borsa", active: true, version: 1, used_by: [] },
        { id: BOMBOLA, code: "BOMBOLA", label: "Bombola", active: true, version: 1, used_by: [] },
        { id: VECCHIO, code: "VECCHIO", label: "Vecchio", active: false, version: 2, used_by: [] },
      ] });
    }
    if (opz.negato) return problema(403, "permesso_negato");
    if (chiave === `GET ${base}`) return json(200, esiti());
    if (chiave === `GET ${base}/standard`) return json(200, { site_id: sedeA.id, items: standard });
    if (chiave === `PUT ${base}/standard`) {
      const ids = (corpo as { equipment_type_ids: string[] }).equipment_type_ids;
      standard = standard.filter((v) => ids.includes(v.equipment_type_id));
      for (const id of ids) if (!standard.some((v) => v.equipment_type_id === id)) standard.push({ equipment_type_id: id, code: "X", label: id === BOMBOLA ? "Bombola" : "Borsa", type_active: true, since: "2026-12-14" });
      return json(200, { site_id: sedeA.id, items: standard });
    }
    if (chiave === `POST ${base}/extras`) return json(201, { id: EXTRA, site_id: sedeA.id, created_by: "a", created_at: ADESSO, ...(corpo as object) });
    if (chiave === `DELETE ${base}/extras/${EXTRA}`) { conExtra = false; return new Response(null, { status: 204 }); }
    return problema(404, "non_trovato");
  });
  return { fetchFinto, chiamate };
}

function monta(opz: Parameters<typeof servitore>[0] = {}) {
  const s = servitore(opz);
  const suNegato = vi.fn();
  const contesto: ContestoSede = { tenantId: TENANT, accountId: "22222222-2222-4222-8222-222222222222", sede: sedeA, leggiBozza: () => "", scriviBozza: () => undefined, sessioneScaduta: vi.fn(), sedeNonValida: vi.fn() };
  render(<ProviderSede value={contesto}><Checklist client={creaClient("http://api.prova", s.fetchFinto)} suNegato={suNegato} /></ProviderSede>);
  return { ...s, suNegato };
}
const ultima = (s: ReturnType<typeof monta>, metodo: string) => s.chiamate.filter((c) => c.metodo === metodo).at(-1)!;

test("esiti: mancanza in evidenza a parole, origini, ora del controllo nel fuso della sede, giorno di oggi della sede", async () => {
  const s = monta();
  expect(await screen.findByText("Attenzione: 1 attrezzatura mancante il 14/12/2026.")).toBeTruthy();
  const tabella = screen.getByRole("table");
  const bombola = within(within(tabella).getByText("Bombola").closest("tr") as HTMLElement);
  expect(bombola.getByText("Mancante")).toBeTruthy();
  expect(bombola.getByText("extra del giorno")).toBeTruthy();
  expect(bombola.getByText(/alle 07:31/)).toBeTruthy();
  expect(within(tabella).getByText("dotazione dell'operatore, checklist della sede")).toBeTruthy();
  expect(within(tabella).getByText("Non ancora controllata")).toBeTruthy();
  expect(new URLSearchParams(s.chiamate.find((c) => c.percorso === base)!.query).get("service_date")).toBe("2026-12-14");
});

test("checklist della sede: tipo disattivato visibile, salvataggio con l'insieme scelto", async () => {
  const s = monta();
  const casella = await screen.findByLabelText("Bombola");
  expect(screen.getByLabelText("Vecchio (tipo disattivato)")).toBeTruthy();
  expect((screen.getByLabelText("Borsa") as HTMLInputElement).checked).toBe(true);
  fireEvent.click(casella);
  fireEvent.click(screen.getByLabelText("Vecchio (tipo disattivato)"));
  fireEvent.click(screen.getByRole("button", { name: "Salva checklist della sede" }));
  expect(await screen.findByText(/checklist della sede salvata/)).toBeTruthy();
  expect(ultima(s, "PUT").corpo).toEqual({ equipment_type_ids: [BORSA, BOMBOLA] });
});

test("extra: si sceglie operatore e tipo, va al server col giorno; errore del server spiegato senza codici", async () => {
  const s = monta();
  await screen.findByText(/1 attrezzatura mancante/);
  fireEvent.click(screen.getByRole("button", { name: "Aggiungi extra" }));
  expect(await screen.findByText("Errore: scegli l'operatore e il tipo di dotazione.")).toBeTruthy();
  expect(s.chiamate.some((c) => c.metodo === "POST")).toBe(false);
  fireEvent.change(screen.getByLabelText("Operatore"), { target: { value: OP2 } });
  fireEvent.change(screen.getByLabelText("Tipo di dotazione"), { target: { value: BOMBOLA } });
  expect(within(screen.getByLabelText("Tipo di dotazione")).queryByText("Vecchio")).toBeNull(); // solo tipi attivi
  fireEvent.click(screen.getByRole("button", { name: "Aggiungi extra" }));
  expect(await screen.findByText(/extra aggiunto per il 14\/12\/2026/)).toBeTruthy();
  expect(ultima(s, "POST").corpo).toEqual({ operator_id: OP2, equipment_type_id: BOMBOLA, service_date: "2026-12-14" });
  cleanup();
  const s2 = monta({ forza: { [`POST ${base}/extras`]: () => problema(409, "extra_gia_presente") } });
  await screen.findByText(/1 attrezzatura mancante/);
  fireEvent.change(screen.getByLabelText("Operatore"), { target: { value: OP1 } });
  fireEvent.change(screen.getByLabelText("Tipo di dotazione"), { target: { value: BOMBOLA } });
  fireEvent.click(screen.getByRole("button", { name: "Aggiungi extra" }));
  expect(await screen.findByText("Errore: questo extra c'è già per quell'operatore e quel giorno.")).toBeTruthy();
  expect(s2.chiamate.filter((c) => c.metodo === "POST")).toHaveLength(1);
});

test("togliere un extra: DELETE e rilettura degli esiti", async () => {
  const s = monta();
  fireEvent.click(await screen.findByRole("button", { name: "Togli extra: Bombola" }));
  expect(await screen.findByText(/extra tolto/)).toBeTruthy();
  expect(ultima(s, "DELETE").percorso).toBe(`${base}/extras/${EXTRA}`);
  await waitFor(() => expect(screen.getByText("Nessuna attrezzatura segnata come mancante il 14/12/2026.")).toBeTruthy());
});

test("403 sugli esiti: la pagina si chiude e l'hub nasconde la voce", async () => {
  const s = monta({ negato: true });
  expect(await screen.findByText(/non consente di gestire le checklist/)).toBeTruthy();
  expect(s.suNegato).toHaveBeenCalled();
});
