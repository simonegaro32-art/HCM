// Pagina «Formati Excel» (W-CFG-008, HCM-09 UI-CFG-05, DEC-79) e scelta del formato nell'import dei turni: elenco,
// nuovo formato a righe e a calendario (definizione inviata con le lettere in maiuscolo), modifica con If-Match, 412 che
// (revisione) ricarica, nome già usato, 403 che passa in sola lettura, solo i formati attivi nell'import con `mapping_id` e `mapping_version`.
// Fetch finto, dati sintetici.
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import type { Profilo } from "../../src/api/accesso";
import { creaClient } from "../../src/api/client";
import Formati from "../../src/pagine/Formati";
import Importa from "../../src/turni/Importa";
import type { ContestoTurni } from "../../src/turni/contesto";
import { json, problema, sedeA, TENANT } from "./servitore";

const F1 = "f0000000-0000-4000-8000-000000000001";
const F2 = "f0000000-0000-4000-8000-000000000002";
const T = `/api/v1/tenants/${TENANT}/shift-import-mappings`;
const ADESSO = "2026-12-14T09:00:00Z";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const RIGHE = { layout: "righe", first_data_row: 3, operator_code: "B", date: "A", start: "C", end: "D", kind: "E", work_values: ["L"], break_values: ["P"] };
const CAL = { layout: "calendario", operator_code: "A", date_row: 1, first_day_column: "B", last_day_column: "H", first_data_row: 2, empty_values: ["R"] };
const formato = (id: string, name: string, definition: unknown, extra: Record<string, unknown> = {}) => ({
  id, name, active: true, version: 1, revision: 1, layout: (definition as { layout: string }).layout, definition, created_at: ADESSO, updated_at: ADESSO, ...extra,
});

function servitore(risposte: Record<string, () => Response>) {
  const chiamate: { chiave: string; query: string; ifMatch: string | null; corpo?: unknown }[] = [];
  const fetchFinto = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const r = input instanceof Request ? input : new Request(input, init);
    const url = new URL(r.url);
    const chiave = `${r.method} ${url.pathname}`;
    const corpo = r.headers.get("content-type")?.includes("json") ? await r.clone().json() : undefined;
    chiamate.push({ chiave, query: url.search, ifMatch: r.headers.get("if-match"), ...(corpo ? { corpo } : {}) });
    return (risposte[chiave] ?? (() => problema(404, "non_trovato")))();
  });
  return { client: creaClient("http://api.prova", fetchFinto), chiamate };
}

const profilo = (role: string) => ({ tenant_id: TENANT, role }) as unknown as Profilo;
const clic = (n: string | RegExp) => fireEvent.click(screen.getByRole("button", { name: n }));
const scrivi = (etichetta: string | RegExp, v: string) => fireEvent.change(screen.getByLabelText(etichetta), { target: { value: v } });

test("elenco e nuovo formato a calendario: definizione con lettere in maiuscolo, poi ricarica", async () => {
  let elenco = [formato(F1, "Coop righe", RIGHE)];
  const s = servitore({
    [`GET ${T}`]: () => json(200, { items: elenco }),
    [`POST ${T}`]: () => {
      elenco = [...elenco, formato(F2, "Mensile", CAL)];
      return json(201, elenco[1]);
    },
  });
  render(<Formati client={s.client} profilo={profilo("direzione")} sessioneScaduta={vi.fn()} />);
  expect(await screen.findByText("Coop righe")).toBeTruthy();
  expect(screen.getByText(/codice in B, data in A, dalle C alle D, tipo in E/)).toBeTruthy();
  clic("Nuovo formato");
  scrivi("Nome del formato", "Mensile");
  fireEvent.click(screen.getByLabelText(/Calendario: una riga per operatore/));
  scrivi("Colonna codice operatore", "a");
  scrivi("Colonna dell'ultimo giorno", "h");
  scrivi(/Parole per «riposo»/, "R");
  clic("Salva formato");
  expect(await screen.findByText(/Fatto: formato «Mensile» creato/)).toBeTruthy();
  const post = s.chiamate.find((c) => c.chiave === `POST ${T}`);
  expect(post?.corpo).toEqual({ name: "Mensile", definition: CAL });
  expect(await screen.findByText("Mensile")).toBeTruthy();
});

test("modifica con If-Match; 412 ricarica e avvisa; nome già usato", async () => {
  let stato = 412;
  const s = servitore({
    [`GET ${T}`]: () => json(200, { items: [formato(F1, "Coop righe", RIGHE, { version: 2, revision: 3 })] }),
    [`PATCH ${T}/${F1}`]: () => (stato === 412 ? problema(412, "versione_diversa") : problema(409, "formato_esistente")),
  });
  render(<Formati client={s.client} profilo={profilo("amministrativo")} sessioneScaduta={vi.fn()} />);
  await screen.findByText("Coop righe");
  clic("Modifica Coop righe");
  expect((screen.getByLabelText("Prima riga con i dati") as HTMLInputElement).value).toBe("3");
  scrivi("Nome del formato", "Altro");
  clic("Salva formato");
  expect(await screen.findByText(/modificato da un'altra persona/)).toBeTruthy();
  const patch = s.chiamate.find((c) => c.chiave === `PATCH ${T}/${F1}`);
  expect(patch?.ifMatch).toBe('"3"');
  expect(patch?.corpo).toMatchObject({ name: "Altro", definition: RIGHE });
  stato = 409;
  clic("Modifica Coop righe");
  clic("Salva formato");
  expect(await screen.findByText(/Esiste già un formato con questo nome/)).toBeTruthy();
});

test("403 alla scrittura: la pagina passa in sola lettura", async () => {
  const s = servitore({
    [`GET ${T}`]: () => json(200, { items: [formato(F1, "Coop righe", RIGHE)] }),
    [`PATCH ${T}/${F1}`]: () => problema(403, "permesso_negato"),
  });
  render(<Formati client={s.client} profilo={profilo("amministrativo")} sessioneScaduta={vi.fn()} />);
  await screen.findByText("Coop righe");
  clic("Disattiva Coop righe");
  expect(await screen.findByText(/non consente di modificare i formati/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: /Disattiva/ })).toBeNull();
  expect(screen.queryByRole("button", { name: "Nuovo formato" })).toBeNull();
});

test("import: solo i formati attivi nell'elenco, il formato scelto va come mapping_id e la colonna si mostra", async () => {
  const base = `/api/v1/tenants/${TENANT}/sites/${sedeA.id}`;
  const s = servitore({
    [`GET ${T}`]: () => json(200, { items: [formato(F1, "Coop righe", RIGHE), formato(F2, "Vecchio", CAL, { active: false })] }),
    [`POST ${base}/shift-imports`]: () =>
      json(201, {
        id: F2, site_id: sedeA.id, status: "anteprima", coverage_start: "2026-12-14", coverage_end: "2026-12-20", timezone: "Europe/Rome",
        created_at: ADESSO, expires_at: ADESSO, confirmed_at: null, row_count: 2, error_count: 1, base: "b".repeat(64), stale: false,
        errors: [{ row: 4, column: "C", code: "ora_non_valida" }], errors_truncated: false, changes: [], new_count: 0, replaced_count: 0,
        removed_count: 0, unchanged_count: 0, mapping_id: F1, mapping_version: 1,
      }),
  });
  const ctx: ContestoTurni = { client: s.client, tenantId: TENANT, siteId: sedeA.id, fuso: "Europe/Rome", fallimento: () => "Errore", suNegato: vi.fn() };
  render(<Importa ctx={ctx} suConfermato={vi.fn()} />);
  const scelta = (await screen.findByLabelText("Formato del file")) as HTMLSelectElement;
  expect([...scelta.options].map((o) => o.text)).toEqual(["Modello standard", "Coop righe"]);
  fireEvent.change(scelta, { target: { value: F1 } });
  const file = new File([new Uint8Array([0x50, 0x4b, 3, 4])], "turni.xlsx");
  fireEvent.change(screen.getByLabelText(/File Excel/), { target: { files: [file] } });
  clic("Carica e controlla");
  await waitFor(() => expect(screen.getByText("Righe con errori")).toBeTruthy());
  expect(s.chiamate.find((c) => c.chiave === `POST ${base}/shift-imports`)?.query).toContain(`mapping_id=${F1}&mapping_version=1`);
  expect(screen.getByRole("cell", { name: "C" })).toBeTruthy();
});
