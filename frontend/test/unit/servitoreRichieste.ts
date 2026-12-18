// Server finto delle richieste (W-REQ-003): risponde come il contratto OpenAPI (Idempotency-Key obbligatoria con ricevuta,
// If-Match = version con 412/428, 422 con codici fissi, 403, 404 uniforme, duplicate-check, occorrenze generate al passaggio a
// `da_pianificare`) e registra le chiamate. Pazienti e catalogo si appoggiano ai server finti gia esistenti. Dati sintetici
// inventati, nessuna rete.
import { vi } from "vitest";
import { canonico } from "../../src/richieste/api";
import { json, problema, sedeA, TENANT } from "./servitore";
import { creaServitoreCataloghi, ID as CAT } from "./servitoreCataloghi";
import { creaServitorePazienti, P1, P2 } from "./servitorePazienti";

export const ADESSO = "2026-12-14T09:00:00Z";
export { CAT, P1, P2 };
export const R1 = "e0000000-0000-4000-8000-000000000001";
export const R2 = "e0000000-0000-4000-8000-000000000002";
export const R3 = "e0000000-0000-4000-8000-000000000003";

type Corpo = Record<string, unknown>;
interface Riga { line_no: number; kind: string; requested_date: string | null; service_id: string; service_revision_id: string; service_name: string; authorized_duration_s: number; window: { start: string; end: string; mode: string }; recurrence: Corpo | null; extra_roles: { qualification_id: string; count: number }[]; extra_equipment: { equipment_type_id: string }[]; occurrences: number }
interface Occ { id: string; line_no: number; occurrence_key: string; intended_date: string; window_start: string; window_end: string; planning_state: string; role_slots: unknown[]; equipment: unknown[] }
interface Ric { id: string; patient_id: string; patient_display: string | null; priority: string; intake_at: string; deadline: string | null; state: string; version: number; created_at: string; lines: Riga[]; occ: Occ[] }

export interface OpzioniRichieste {
  vuoto?: boolean;
  senzaPermesso?: boolean;
  /** Il server non manda il nome del paziente (senza PER-021). */
  senzaNomi?: boolean;
  pagina?: number;
  /** Duplicati restituiti da duplicate-check. */
  duplicati?: { request_id: string; line_no: number; date: string }[];
  forza?: Record<string, () => Response>;
}

const riga = (n: number, over: Partial<Riga> = {}): Riga => ({
  line_no: n, kind: "singola", requested_date: "2026-12-21", service_id: CAT.med, service_revision_id: "d0000000-0000-4000-8000-000000000001", service_name: "Medicazione", authorized_duration_s: 1800,
  window: { start: "08:00", end: "12:00", mode: "inizio" }, recurrence: null, extra_roles: [], extra_equipment: [], occurrences: 1, ...over,
});

function date(rec: { weekdays: number[]; start_date: string; end_date?: string | null; occurrence_count?: number | null }): string[] {
  const out: string[] = [];
  const d = new Date(`${rec.start_date}T00:00:00Z`);
  for (let i = 0; i < 400; i++) {
    const iso = d.toISOString().slice(0, 10);
    if (rec.end_date && iso > rec.end_date) break;
    if (rec.occurrence_count && out.length >= rec.occurrence_count) break;
    if (rec.weekdays.includes(d.getUTCDay() === 0 ? 7 : d.getUTCDay())) out.push(iso);
    d.setUTCDate(d.getUTCDate() + 1);
  }
  return out;
}

export function creaServitoreRichieste(opz: OpzioniRichieste = {}) {
  const base = `/api/v1/tenants/${TENANT}/sites/${sedeA.id}/requests`;
  const pazienti = creaServitorePazienti();
  const cataloghi = creaServitoreCataloghi();
  const nomi: Record<string, string> = { [P1]: "Giulia Bianchi", [P2]: "Marco Verdi" };
  const richieste: Ric[] = opz.vuoto ? [] : [
    { id: R1, patient_id: P1, patient_display: "Giulia Bianchi", priority: "ordinaria", intake_at: "2026-12-14T08:30:00Z", deadline: null, state: "bozza", version: 1, created_at: ADESSO, lines: [riga(1)], occ: [] },
    { id: R2, patient_id: P2, patient_display: "Marco Verdi", priority: "urgente", intake_at: "2026-12-13T08:30:00Z", deadline: "2026-12-30T09:00:00Z", state: "da_pianificare", version: 2, created_at: ADESSO, lines: [riga(1, { kind: "ricorrente", requested_date: null, recurrence: { weekdays: [1, 3], start_date: "2026-12-21", end_date: null, occurrence_count: 3 }, occurrences: 3 })], occ: [] },
    { id: R3, patient_id: P1, patient_display: "Giulia Bianchi", priority: "ordinaria", intake_at: "2026-12-12T08:30:00Z", deadline: null, state: "bozza", version: 1, created_at: ADESSO, lines: [riga(1)], occ: [] },
  ];
  for (const r of richieste) if (r.state === "da_pianificare") genera(r);
  const ricevute = new Map<string, { impronta: string; id: string }>();
  const chiamate: { metodo: string; percorso: string; ifMatch: string | null; chiave: string | null; corpo?: Corpo; query: string }[] = [];
  let n = 0;

  function genera(r: Ric) {
    r.occ = r.lines.flatMap((l) => (l.recurrence ? date(l.recurrence as never) : [l.requested_date ?? ""]).map((d, i) => ({
      id: `f0000000-0000-4000-8000-${String(r.lines.indexOf(l) * 1000 + i + 1).padStart(12, "0")}`, line_no: l.line_no, occurrence_key: `s:${d}`, intended_date: d,
      window_start: `${d}T07:00:00Z`, window_end: `${d}T11:00:00Z`, planning_state: "da_pianificare", role_slots: [{ slot_no: 1, qualification_id: CAT.inf, origin: "catalogo" }], equipment: [],
    })));
  }
  const vista = (r: Ric) => ({ id: r.id, patient_id: r.patient_id, patient_display: opz.senzaNomi ? null : r.patient_display, priority: r.priority, intake_at: r.intake_at, deadline: r.deadline, state: r.state, version: r.version, lines_count: r.lines.length });
  const dettaglio = (r: Ric) => ({ ...vista(r), created_at: r.created_at, lines: r.lines });
  const versione = (q: Request) => { const h = q.headers.get("if-match"); return h === null ? ("manca" as const) : Number(h.replace(/"/g, "")); };
  const non422 = (codice: string, campo = "lines", date?: string[]) => json(422, { type: "urn:hcm:errore:richiesta_non_valida", title: "Richiesta non valida", status: 422, code: "richiesta_non_valida", correlation_id: "c-1", field_errors: [{ field: campo, code: codice }], ...(date ? { dates: date } : {}) });

  const fetchFinto = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const r = input instanceof Request ? input : new Request(input, init);
    const url = new URL(r.url);
    const percorso = url.pathname;
    if (!percorso.startsWith(base)) {
      if (percorso.includes("/patients")) return pazienti.fetchFinto(r);
      return cataloghi.fetchFinto(r);
    }
    const corpo = ["POST", "PATCH"].includes(r.method) ? ((await r.clone().json().catch(() => undefined)) as Corpo | undefined) : undefined;
    chiamate.push({ metodo: r.method, percorso, ifMatch: r.headers.get("if-match"), chiave: r.headers.get("idempotency-key"), query: url.search, ...(corpo ? { corpo } : {}) });
    const chiave = `${r.method} ${percorso}`;
    const forzata = opz.forza?.[chiave];
    if (forzata) return forzata();
    if (opz.senzaPermesso) return problema(403, "permesso_negato");

    if (chiave === `GET ${base}`) {
      const st = url.searchParams.get("state");
      const pr = url.searchParams.get("priority");
      const lista = richieste.filter((x) => (!st || x.state === st) && (!pr || x.priority === pr)).sort((a, b) => b.intake_at.localeCompare(a.intake_at));
      const cur = url.searchParams.get("cursor");
      const da = cur ? lista.findIndex((p) => p.id === cur) + 1 : 0;
      const dim = opz.pagina ?? 100;
      const fetta = lista.slice(da, da + dim);
      return json(200, { items: fetta.map(vista), next_cursor: da + dim < lista.length ? fetta.at(-1)!.id : null, as_of: ADESSO });
    }
    if (chiave === `POST ${base}`) {
      const k = r.headers.get("idempotency-key");
      if (!k || !/^[0-9a-f-]{36}$/.test(k)) return problema(428, "chiave_mancante");
      const c = corpo as { patient_id: string; priority?: string; deadline?: string | null; lines: { service_id: string; requested_date?: string | null; recurrence?: Corpo | null; window: { start: string; end: string; mode: string }; authorized_duration_s?: number; extra_roles?: { qualification_id: string; count?: number }[]; extra_equipment?: { equipment_type_id: string }[] }[] };
      if ("site_id" in (corpo ?? {})) return non422("extra_forbidden", "sconosciuto");
      const impronta = canonico(corpo);
      const prec = ricevute.get(k);
      if (prec) return prec.impronta === impronta ? new Response(JSON.stringify(dettaglio(richieste.find((x) => x.id === prec.id)!)), { status: 201, headers: { "Content-Type": "application/json", "Idempotent-Replayed": "true" } }) : problema(409, "chiave_riutilizzata");
      if (!nomi[c.patient_id]) return problema(404, "risorsa_non_disponibile");
      for (const l of c.lines) {
        if (l.window.start === "03:00" && l.requested_date === "2026-03-29") return non422("finestra_inesistente", "lines", ["2026-03-29"]);
      }
      n += 1;
      const nuova: Ric = {
        id: `e0000000-0000-4000-8000-0000000001${String(n).padStart(2, "0")}`, patient_id: c.patient_id, patient_display: nomi[c.patient_id]!, priority: c.priority ?? "ordinaria", intake_at: ADESSO, deadline: c.deadline ?? null, state: "bozza", version: 1, created_at: ADESSO, occ: [],
        lines: c.lines.map((l, i) => riga(i + 1, {
          service_id: l.service_id, requested_date: l.requested_date ?? null, kind: l.recurrence ? "ricorrente" : "singola", window: l.window, authorized_duration_s: l.authorized_duration_s ?? 1800,
          recurrence: l.recurrence ? { end_date: null, occurrence_count: null, ...l.recurrence } : null, extra_roles: (l.extra_roles ?? []).map((x) => ({ qualification_id: x.qualification_id, count: x.count ?? 1 })), extra_equipment: l.extra_equipment ?? [],
          occurrences: l.recurrence ? date(l.recurrence as never).length : 1,
        })),
      };
      richieste.push(nuova);
      ricevute.set(k, { impronta, id: nuova.id });
      return json(201, dettaglio(nuova));
    }
    const m = /^\/([^/]+)(\/occurrences|\/duplicate-check)?$/.exec(percorso.slice(base.length));
    const q = m ? richieste.find((x) => x.id === m[1]) : undefined;
    if (!m || !q) return problema(404, "risorsa_non_disponibile");
    if (r.method === "GET" && m[2] === "/occurrences") return json(200, { items: q.occ, next_cursor: null });
    if (r.method === "POST" && m[2] === "/duplicate-check") return json(200, { duplicates: opz.duplicati ?? [], truncated: false });
    if (r.method === "GET" && !m[2]) return json(200, dettaglio(q));
    if (r.method === "PATCH" && !m[2]) {
      const ver = versione(r);
      if (ver === "manca") return problema(428, "precondizione_richiesta");
      if (ver !== q.version) return problema(412, "versione_diversa");
      const c = corpo as { priority?: string | null; deadline?: string | null; state?: string | null };
      if (c.deadline && c.deadline < ADESSO) return non422("scadenza_non_valida", "deadline");
      if (c.priority) q.priority = c.priority;
      if (c.deadline !== undefined) q.deadline = c.deadline;
      if (c.state === "da_pianificare") { q.state = "da_pianificare"; genera(q); }
      q.version += 1;
      return json(200, dettaglio(q));
    }
    return problema(404, "risorsa_non_disponibile");
  });

  return { fetchFinto, chiamate, richieste, ricevute };
}
