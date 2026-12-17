// Pagina «Turni» (W-STA-005, HCM-09 UI-RES-04): calendario settimanale nel fuso della sede con intervalli e pause,
// giorno senza turno lasciato vuoto, inserimento di un turno spezzato, pausa manuale con nuova revisione, rimozione,
// errori del server (409, 422 con la riga) e 403 che chiude la pagina.
// Fetch finto, orologio fisso (solo Date), nessuna rete, dati sintetici.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { creaClient } from "../../src/api/client";
import { ProviderSede, type ContestoSede } from "../../src/contesto/sede";
import Turni from "../../src/pagine/Turni";
import { righeDaTurno } from "../../src/turni/Editor";
import { json, problema, sedeA, TENANT } from "./servitore";

const ADESSO = "2026-12-14T09:00:00Z"; // lunedi, 10:00 a Roma
const OP = "d0000000-0000-4000-8000-000000000001";
const ATTORE = "22222222-2222-4222-8222-222222222222";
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

type Seg = { kind: "lavoro" | "pausa"; start: string; end: string };
const utc = (giorno: string, ora: string) => new Date(Date.parse(`${giorno}T${ora === "24:00" ? "00:00" : ora}:00+01:00`) + (ora === "24:00" ? 86400000 : 0)).toISOString();

/** Normalizzazione minima come il server: pause tolte dal lavoro (casi semplici dei test). */
function normalizza(giorno: string, segs: Seg[]) {
  const lavori = segs.filter((s) => s.kind === "lavoro").sort((a, b) => a.start.localeCompare(b.start));
  const pause = segs.filter((s) => s.kind === "pausa");
  const fuori: Seg[] = [];
  for (const l of lavori) {
    let cur = l.start;
    for (const p of pause.filter((p) => p.start > l.start && p.end < l.end).sort((a, b) => a.start.localeCompare(b.start))) {
      fuori.push({ kind: "lavoro", start: cur, end: p.start }, p);
      cur = p.end;
    }
    fuori.push({ kind: "lavoro", start: cur, end: l.end });
  }
  return fuori.map((s) => ({ kind: s.kind, starts_at: utc(giorno, s.start), ends_at: utc(giorno, s.end), local_start: s.start, local_end: s.end }));
}

function servitore(opz: { senzaPermesso?: boolean; forza?: Record<string, () => Response> } = {}) {
  const turni: Record<string, unknown>[] = [
    { id: "t-1", operator_id: OP, site_id: sedeA.id, service_date: "2026-12-15", revision_no: 1, source_kind: "manuale", import_batch_id: null, supersedes_id: null, created_by: ATTORE, created_at: ADESSO, superseded_at: null, current: true, work_minutes: 465, segments: normalizza("2026-12-15", [{ kind: "lavoro", start: "08:00", end: "12:00" }, { kind: "pausa", start: "10:00", end: "10:15" }, { kind: "lavoro", start: "15:00", end: "19:00" }]) },
  ];
  const chiamate: { metodo: string; percorso: string; corpo?: Record<string, unknown>; query: string }[] = [];
  let n = 1;
  const fetchFinto = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const r = input instanceof Request ? input : new Request(input, init);
    const url = new URL(r.url);
    const corpo = ["POST", "PATCH"].includes(r.method) ? ((await r.clone().json()) as Record<string, unknown>) : undefined;
    chiamate.push({ metodo: r.method, percorso: url.pathname, query: url.search, ...(corpo ? { corpo } : {}) });
    const chiave = `${r.method} ${url.pathname}`;
    if (opz.forza?.[chiave]) return opz.forza[chiave]!();
    if (chiave === `GET ${base}/operators`) {
      return json(200, { items: [{ id: OP, code: "OP-001", first_name: "Giulia", last_name: "Bianchi", main_site_id: sedeA.id, status: "attivo", status_reason_code: null, driving_eligible: true, account_id: null, qualifications: [], equipment: [], missing_equipment: [], version: 1, effective_site_id: sedeA.id, transfer: "none" }], next_cursor: null, as_of: ADESSO });
    }
    if (chiave === `GET ${base}/shifts`) {
      if (opz.senzaPermesso) return problema(403, "permesso_negato");
      const da = url.searchParams.get("from")!, a = url.searchParams.get("to")!;
      return json(200, { items: turni.filter((t) => t.current && String(t.service_date) >= da && String(t.service_date) <= a), window_from: da, window_to: a, timezone: "Europe/Rome" });
    }
    if (chiave === `POST ${base}/shifts`) {
      const c = corpo as { operator_id: string; service_date: string; segments: Seg[] };
      n += 1;
      const t = { ...turni[0]!, id: `t-${n}`, service_date: c.service_date, revision_no: 1, supersedes_id: null, segments: normalizza(c.service_date, c.segments) };
      turni.push(t);
      return json(201, t);
    }
    const m = /\/shifts\/([^/]+)$/.exec(url.pathname);
    if (r.method === "PATCH" && m) {
      const prec = turni.find((t) => t.id === m[1]);
      if (!prec || !prec.current) return problema(409, "revisione_superata");
      const c = corpo as { segments: Seg[] };
      prec.current = false;
      n += 1;
      const t = { ...prec, id: `t-${n}`, current: true, revision_no: Number(prec.revision_no) + 1, supersedes_id: prec.id, segments: normalizza(String(prec.service_date), c.segments) };
      turni.push(t);
      return json(200, t);
    }
    return problema(404, "non_trovato");
  });
  return { fetchFinto, chiamate, turni };
}

function monta(opz: Parameters<typeof servitore>[0] = {}) {
  const s = servitore(opz);
  const suNegato = vi.fn();
  const contesto: ContestoSede = { tenantId: TENANT, accountId: ATTORE, sede: sedeA, leggiBozza: () => "", scriviBozza: () => undefined, sessioneScaduta: vi.fn(), sedeNonValida: vi.fn() };
  render(<ProviderSede value={contesto}><Turni client={creaClient("http://api.prova", s.fetchFinto)} suNegato={suNegato} /></ProviderSede>);
  return { ...s, suNegato };
}
const clic = (n: string | RegExp) => fireEvent.click(screen.getByRole("button", { name: n }));
const scrivi = (etichetta: string | RegExp, valore: string) => fireEvent.change(screen.getByLabelText(etichetta), { target: { value: valore } });
const ultima = (s: ReturnType<typeof monta>, metodo: string) => s.chiamate.filter((c) => c.metodo === metodo).at(-1)!;

test("calendario: settimana da lunedi, turno spezzato con pausa, giorni senza turno vuoti", async () => {
  const s = monta();
  const riga = within((await screen.findByRole("rowheader", { name: "Giulia Bianchi (OP-001)" })).closest("tr") as HTMLElement);
  expect(riga.getByText(/08:00–10:00, pausa 10:00–10:15, 10:15–12:00, 15:00–19:00/)).toBeTruthy();
  expect(riga.getAllByText("—")).toHaveLength(6);
  const q = new URLSearchParams(s.chiamate.find((c) => c.percorso === `${base}/shifts`)!.query);
  expect([q.get("from"), q.get("to")]).toEqual(["2026-12-14", "2026-12-20"]);
});

test("inserire un turno spezzato e poi aggiungere una pausa manuale: nuova revisione", async () => {
  const s = monta();
  await screen.findByRole("rowheader", { name: /OP-001/ });
  clic(/Inserisci turno di Giulia Bianchi \(OP-001\) del mer/);
  expect(screen.getByRole("heading", { name: /Turno di Giulia Bianchi.*16\/12/ })).toBe(document.activeElement);
  clic("Aggiungi lavoro");
  scrivi("Fine della riga 1", "12:00");
  scrivi("Inizio della riga 2", "15:00");
  scrivi("Fine della riga 2", "00:00");
  clic("Salva turno");
  await screen.findByText(/Fatto: turno di Giulia Bianchi \(OP-001\) del mer 16\/12 salvato \(revisione 1\)/);
  expect(screen.getByRole("heading", { name: "Calendario dei turni" })).toBe(document.activeElement);
  expect(ultima(s, "POST").corpo).toEqual({ operator_id: OP, service_date: "2026-12-16", segments: [{ kind: "lavoro", start: "08:00", end: "12:00" }, { kind: "lavoro", start: "15:00", end: "24:00" }] });
  await screen.findByText(/08:00–12:00, 15:00–24:00/);
  clic(/Modifica turno di Giulia Bianchi \(OP-001\) del mer/);
  clic("Aggiungi pausa");
  clic("Salva turno");
  await screen.findByText(/salvato \(revisione 2\)/);
  expect(ultima(s, "PATCH").corpo).toEqual({ segments: [{ kind: "lavoro", start: "08:00", end: "12:00" }, { kind: "lavoro", start: "15:00", end: "24:00" }, { kind: "pausa", start: "12:00", end: "12:30" }] });
});

test("la modifica riparte dagli orari pieni e si puo togliere il turno del giorno", async () => {
  const s = monta();
  await screen.findByRole("rowheader", { name: /OP-001/ });
  clic(/Modifica turno di Giulia Bianchi \(OP-001\) del mar/);
  expect((screen.getByLabelText("Inizio della riga 1") as HTMLInputElement).value).toBe("08:00");
  expect((screen.getByLabelText("Fine della riga 1") as HTMLInputElement).value).toBe("12:00");
  expect((screen.getByLabelText("Tipo della riga 3") as HTMLSelectElement).value).toBe("pausa");
  clic("Togli il turno di questo giorno");
  await screen.findByText(/salvato \(revisione 2\)/);
  expect(ultima(s, "PATCH").corpo).toEqual({ segments: [] });
  await screen.findByText("Nessun turno");
});

test("errori del server: riga indicata, modifica concorrente, 403 chiude la pagina", async () => {
  const s = monta({ forza: { [`POST ${base}/shifts`]: () => json(422, { code: "richiesta_non_valida", field_errors: [{ field: "segments.1", code: "pausa_fuori_lavoro" }] }) } });
  await screen.findByRole("rowheader", { name: /OP-001/ });
  clic(/Inserisci turno di Giulia Bianchi \(OP-001\) del gio/);
  clic("Aggiungi pausa");
  clic("Salva turno");
  expect((await screen.findByRole("alert")).textContent).toBe("Errore: Una pausa deve stare dentro un intervallo di lavoro. (riga 2)");
  expect(s.chiamate.filter((c) => c.metodo === "POST")).toHaveLength(1);
  cleanup();
  const t = monta({ forza: { [`PATCH ${base}/shifts/t-1`]: () => problema(409, "revisione_superata") } });
  await screen.findByRole("rowheader", { name: /OP-001/ });
  clic(/Modifica turno di Giulia Bianchi \(OP-001\) del mar/);
  clic("Salva turno");
  expect((await screen.findByRole("alert")).textContent).toMatch(/modificato da un'altra persona/);
  expect(t.turni).toHaveLength(1);
  cleanup();
  const u = monta({ senzaPermesso: true });
  await waitFor(() => expect(u.suNegato).toHaveBeenCalled());
  expect(screen.getByText(/non consente di gestire i turni/)).toBeTruthy();
});

const s2 = (kind: "lavoro" | "pausa", local_start: string, local_end: string) => ({ kind, local_start, local_end, starts_at: "", ends_at: "" });
const turnoDi = (...segments: ReturnType<typeof s2>[]) => ({ segments }) as unknown as Parameters<typeof righeDaTurno>[0];

test("righeDaTurno: pause (anche contigue) rimesse dentro il loro intervallo, mezzanotte mostrata come 00:00", () => {
  expect(righeDaTurno(undefined)).toEqual([{ kind: "lavoro", start: "08:00", end: "14:00" }]);
  expect(righeDaTurno(turnoDi(s2("lavoro", "08:00", "10:00"), s2("pausa", "10:00", "10:30"), s2("pausa", "10:30", "11:00"), s2("lavoro", "11:00", "14:00"), s2("lavoro", "20:00", "24:00")))).toEqual([
    { kind: "lavoro", start: "08:00", end: "14:00" },
    { kind: "lavoro", start: "20:00", end: "00:00" },
    { kind: "pausa", start: "10:00", end: "10:30" },
    { kind: "pausa", start: "10:30", end: "11:00" },
  ]);
  expect(righeDaTurno(turnoDi(s2("lavoro", "08:00", "12:00"), s2("lavoro", "15:00", "19:00")))).toEqual([
    { kind: "lavoro", start: "08:00", end: "12:00" },
    { kind: "lavoro", start: "15:00", end: "19:00" },
  ]);
});

test("turno di un operatore non più in elenco: mostrato e si può togliere", async () => {
  const s = monta();
  s.turni.push({ ...s.turni[0]!, id: "t-x", operator_id: "d0000000-0000-4000-8000-000000000009", service_date: "2026-12-17" });
  fireEvent.click(await screen.findByRole("button", { name: "Ricarica" }));
  const riga = within((await screen.findByRole("rowheader", { name: "Operatore non più in elenco 1" })).closest("tr") as HTMLElement);
  expect(riga.getByText(/08:00–10:00/)).toBeTruthy();
  expect(riga.getAllByRole("button")).toHaveLength(1);
  clic(/Modifica turno di Operatore non più in elenco 1/);
  clic("Togli il turno di questo giorno");
  await screen.findByText(/salvato \(revisione 2\)/);
  expect(ultima(s, "PATCH").percorso).toMatch(/\/shifts\/t-x$/);
});
