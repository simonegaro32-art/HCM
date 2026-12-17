// Importa turni da Excel (W-STA-003, HCM-09 UI-RES-05): modello scaricabile, caricamento con il periodo, anteprima con
// errori bloccanti (nessuna conferma), variazioni con chi perde turni (casella obbligatoria), conferma con la base
// dell'anteprima, anteprima superata (409) e periodo non valido. Fetch finto, orologio fisso (solo Date), dati sintetici.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { creaClient } from "../../src/api/client";
import Importa from "../../src/turni/Importa";
import type { ContestoTurni } from "../../src/turni/contesto";
import { json, problema, sedeA, TENANT } from "./servitore";

const ADESSO = "2026-12-14T09:00:00Z"; // lunedi, 10:00 a Roma
const OP = "d0000000-0000-4000-8000-000000000001";
const OP2 = "d0000000-0000-4000-8000-000000000002";
const ID = "e0000000-0000-4000-8000-000000000001";
const BASE = "b".repeat(64);
const base = `/api/v1/tenants/${TENANT}/sites/${sedeA.id}`;

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date(ADESSO));
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
});

function importazione(extra: Record<string, unknown> = {}) {
  return {
    id: ID, site_id: sedeA.id, status: "anteprima", coverage_start: "2026-12-14", coverage_end: "2026-12-20", timezone: "Europe/Rome",
    created_at: ADESSO, expires_at: ADESSO, confirmed_at: null, row_count: 3, error_count: 0, base: BASE, stale: false, errors: [],
    errors_truncated: false, changes: [], new_count: 0, replaced_count: 0, removed_count: 0, unchanged_count: 0, ...extra,
  };
}

function servitore(anteprima: () => Response, confermata?: () => Response) {
  const chiamate: { metodo: string; percorso: string; query: string; tipo: string | null; corpo?: unknown }[] = [];
  const fetchFinto = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const r = input instanceof Request ? input : new Request(input, init);
    const url = new URL(r.url);
    const json_ = r.headers.get("content-type")?.includes("json");
    const corpo = r.method === "POST" && json_ ? await r.clone().json() : undefined;
    chiamate.push({ metodo: r.method, percorso: url.pathname, query: url.search, tipo: r.headers.get("content-type"), ...(corpo ? { corpo } : {}) });
    const chiave = `${r.method} ${url.pathname}`;
    if (chiave === `GET ${base}/shift-imports/template`) return new Response("PK", { status: 200, headers: { "Content-Type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" } });
    if (chiave === `POST ${base}/shift-imports`) return anteprima();
    if (chiave === `POST ${base}/shift-imports/${ID}/confirm`) return (confermata ?? (() => json(200, importazione({ status: "confermato", new_count: 1, removed_count: 1, changes: [] }))))();
    if (chiave === `GET ${base}/operators`) {
      return json(200, { items: [{ id: OP, code: "OP-001", first_name: "Giulia", last_name: "Bianchi", main_site_id: sedeA.id, status: "attivo", status_reason_code: null, driving_eligible: true, account_id: null, qualifications: [], equipment: [], missing_equipment: [], version: 1, effective_site_id: sedeA.id, transfer: "none" }], next_cursor: null, as_of: ADESSO });
    }
    return problema(404, "non_trovato");
  });
  return { fetchFinto, chiamate };
}

function monta(s: ReturnType<typeof servitore>) {
  const suConfermato = vi.fn();
  const suNegato = vi.fn();
  const ctx: ContestoTurni = {
    client: creaClient("http://api.prova", s.fetchFinto), tenantId: TENANT, siteId: sedeA.id, fuso: "Europe/Rome",
    fallimento: (e) => (e.tipo === "problema" ? `Errore: ${e.problema.code}` : "Errore: rete"), suNegato,
  };
  render(<Importa ctx={ctx} suConfermato={suConfermato} />);
  return { suConfermato, suNegato };
}

const clic = (n: string | RegExp) => fireEvent.click(screen.getByRole("button", { name: n }));
function scegliFile() {
  const file = new File([new Uint8Array([0x50, 0x4b, 3, 4])], "turni.xlsx", { type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" });
  fireEvent.change(screen.getByLabelText(/File Excel/), { target: { files: [file] } });
}

test("modello scaricabile e caricamento con periodo: il corpo è il file grezzo", async () => {
  const s = servitore(() => json(201, importazione({ new_count: 1, changes: [{ operator_id: OP, service_date: "2026-12-15", action: "nuovo", work_minutes_before: 0, work_minutes_after: 240 }] })));
  URL.createObjectURL = vi.fn(() => "blob:x");
  URL.revokeObjectURL = vi.fn();
  monta(s);
  clic("Scarica il modello");
  await waitFor(() => expect(URL.createObjectURL).toHaveBeenCalled());
  clic("Carica e controlla");
  expect((await screen.findByRole("alert")).textContent).toMatch(/scegli il file/);
  expect(s.chiamate.some((c) => c.percorso === `${base}/shift-imports`)).toBe(false);
  scegliFile();
  clic("Carica e controlla");
  const tabella = await screen.findByRole("table", { name: "Cosa cambia" });
  const carico = s.chiamate.find((c) => c.metodo === "POST")!;
  expect(carico.tipo).toBe("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet");
  const q = new URLSearchParams(carico.query);
  expect([q.get("coverage_start"), q.get("coverage_end")]).toEqual(["2026-12-14", "2026-12-20"]);
  expect(await within(tabella).findByText("Giulia Bianchi (OP-001)")).toBeTruthy();
  expect(within(tabella).getByText("nuovo turno")).toBeTruthy();
  expect(within(tabella).getByText("4:00")).toBeTruthy();
});

test("righe con errori: elenco con numero di riga e nessuna conferma", async () => {
  const s = servitore(() => json(201, importazione({ error_count: 2, errors: [{ row: 3, code: "pausa_fuori_lavoro" }, { row: 5, code: "operatore_sconosciuto" }] })));
  monta(s);
  scegliFile();
  clic("Carica e controlla");
  const tabella = await screen.findByRole("table", { name: "Righe con errori" });
  expect(within(tabella).getByText("la pausa non sta dentro un intervallo di lavoro")).toBeTruthy();
  expect(within(tabella).getByText("5")).toBeTruthy();
  expect(screen.getByRole("alert").textContent).toMatch(/2 righe su 3 hanno errori/);
  expect(screen.queryByRole("button", { name: "Conferma importazione" })).toBeNull();
});

test("chi perde turni: casella obbligatoria, poi conferma con base e accept_removals", async () => {
  const s = servitore(() =>
    json(201, importazione({
      new_count: 1, removed_count: 1,
      changes: [
        { operator_id: OP, service_date: "2026-12-15", action: "nuovo", work_minutes_before: 0, work_minutes_after: 240 },
        { operator_id: OP2, service_date: "2026-12-16", action: "tolto", work_minutes_before: 480, work_minutes_after: 0 },
      ],
    })),
  );
  const m = monta(s);
  scegliFile();
  clic("Carica e controlla");
  await screen.findByRole("table", { name: "Cosa cambia" });
  expect(await screen.findByText("Operatore non più in elenco")).toBeTruthy();
  const conferma = screen.getByRole("button", { name: "Conferma importazione" }) as HTMLButtonElement;
  expect(conferma.disabled).toBe(true);
  fireEvent.click(screen.getByLabelText(/1 turni verranno tolti/));
  expect(conferma.disabled).toBe(false);
  clic("Conferma importazione");
  await screen.findByText(/Fatto: turni importati dal 2026-12-14 al 2026-12-20/);
  const c = s.chiamate.find((x) => x.percorso.endsWith("/confirm"))!;
  expect(c.corpo).toEqual({ base: BASE, accept_removals: true });
  expect(m.suConfermato).toHaveBeenCalledTimes(1);
});

test("anteprima superata alla conferma e periodo non valido: messaggi chiari", async () => {
  const s = servitore(
    () => json(201, importazione({ new_count: 1, changes: [{ operator_id: OP, service_date: "2026-12-15", action: "nuovo", work_minutes_before: 0, work_minutes_after: 60 }] })),
    () => problema(409, "anteprima_superata"),
  );
  const m = monta(s);
  scegliFile();
  clic("Carica e controlla");
  await screen.findByRole("table", { name: "Cosa cambia" });
  clic("Conferma importazione");
  expect((await screen.findByRole("alert")).textContent).toBe("Errore: anteprima_superata");
  expect(m.suConfermato).not.toHaveBeenCalled();
});

test("periodo rifiutato dal server: testo sul periodo; 403: la pagina si chiude", async () => {
  let risposta = () => json(422, { type: "x", title: "x", status: 422, code: "richiesta_non_valida", correlation_id: "c", field_errors: [{ field: "coverage_end", code: "finestra_non_valida" }] });
  const s = servitore(() => risposta());
  const m = monta(s);
  scegliFile();
  clic("Carica e controlla");
  expect((await screen.findByRole("alert")).textContent).toMatch(/da 1 a 62 giorni/);
  risposta = () => problema(403, "permesso_negato");
  clic("Carica e controlla");
  await waitFor(() => expect(m.suNegato).toHaveBeenCalled());
});
