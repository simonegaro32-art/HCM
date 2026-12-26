// Server finto delle richieste (W-REQ-003): risponde come il contratto OpenAPI (Idempotency-Key obbligatoria con ricevuta,
// If-Match = version con 412/428, 422 con codici fissi, 403, 404 uniforme, duplicate-check, occorrenze generate al passaggio a
// `da_pianificare`) e registra le chiamate. Pazienti e catalogo si appoggiano ai server finti gia esistenti. Dati sintetici
// inventati, nessuna rete.
import { vi } from "vitest";
import { canonico } from "../../src/richieste/api";
import { json, problema, sedeA, sedeB, TENANT } from "./servitore";
import { creaServitoreCataloghi, ID as CAT } from "./servitoreCataloghi";
import { creaServitorePazienti, P1, P2 } from "./servitorePazienti";

export const ADESSO = "2026-12-14T09:00:00Z";
export { CAT, P1, P2 };
export const R1 = "e0000000-0000-4000-8000-000000000001";
export const R2 = "e0000000-0000-4000-8000-000000000002";
export const RIC = "ab000000-0000-4000-8000-000000000001";
export const TRS = "ac000000-0000-4000-8000-000000000001";
export const R3 = "e0000000-0000-4000-8000-000000000003";

type Corpo = Record<string, unknown>;
interface Riga { line_no: number; kind: string; requested_date: string | null; service_id: string; service_revision_id: string; service_name: string; authorized_duration_s: number; window: { start: string; end: string; mode: string }; recurrence: Corpo | null; extra_roles: { qualification_id: string; count: number }[]; extra_equipment: { equipment_type_id: string }[]; occurrences: number }
interface Occ { id: string; line_no: number; occurrence_key: string; intended_date: string; window_start: string; window_end: string; planning_state: string; role_slots: unknown[]; equipment: unknown[]; pending_reasons?: string[]; deadline_at?: string | null; deadline_state?: string | null; last_reviewed_at?: string | null; visit?: unknown; version?: number; cancellation?: unknown }
interface Ric { id: string; patient_id: string; patient_display: string | null; priority: string; intake_at: string; deadline: string | null; state: string; version: number; created_at: string; pending_transfer_id?: string | null; lines: Riga[]; occ: Occ[] }

export interface OpzioniRichieste {
  vuoto?: boolean;
  senzaPermesso?: boolean;
  /** Il server non manda il nome del paziente (senza PER-021). */
  senzaNomi?: boolean;
  pagina?: number;
  /** Duplicati restituiti da duplicate-check. */
  duplicati?: { request_id: string; line_no: number; date: string }[];
  forza?: Record<string, () => Response>;
  /** Pianificazione (W-HUB-006): esito della ricerca, numero di slot, date alternative, scoperte. */
  pian?: OpzioniPian;
  /** Modifica le occorrenze generate (stato, motivi, scadenza, visita). */
  occorrenza?: (i: number) => Partial<Occ>;
  statoRichiesta?: string;
  /** Priorita della richiesta R2 (di norma urgente: «Cerca slot» usa la ricerca urgente). */
  priorita?: "ordinaria" | "urgente";
  riesame?: { new: boolean; state: string };
  /** Richiesta arrivata da un'altra sede e non ancora presa in carico. */
  inArrivo?: boolean;
  /** Regola terminata da questa data. */
  terminata?: string;
  /** Anteprima di una variazione della ricorrenza (parti che cambiano). */
  anteprimaSerie?: Corpo;
  sedi?: unknown[];
}
export interface OpzioniPian {
  classe?: "FEASIBLE" | "TIME_LIMIT_FEASIBLE" | "TIME_LIMIT_NO_SOLUTION" | "SEARCH_EXHAUSTED_SUBDOMAIN" | "DATA_UNAVAILABLE" | "OPTIMAL" | "INFEASIBLE_PROVEN" | "ERROR";
  slot?: number;
  /** Ricerca urgente: una proposta per voce, e i livelli guardati. */
  urgenti?: UrgenzaFinta[];
  /** La visita e entrata in un giro partito mentre si sentivano i pazienti. */
  partitoAllaConferma?: boolean;
  livelli?: Corpo[];
  /** Ricerca di scenari che fa posto all\'urgenza. */
  riorganizza?: string;
  codici?: string[];
  alternative?: { service_date: string; first_start: string; slots_count: number }[];
  /** Occorrenze della serie senza slot (id -> codici di scarto). */
  /** Occorrenze che il server non accetta piu alla conferma (409 `proposta_non_valida`). */
  violazioni?: string[];
  /** Se presente, la conferma risponde solo dopo questa promessa (per provare lo stato «in corso»). */
  attesaConferma?: Promise<void>;
  scoperte?: { occurrence_id: string; result_class: string; codes: Record<string, number> }[];
}
type Tipo = "slot" | "serie" | "urgente";
/** Parti di una proposta urgente: livello, visite ritardate, giro gia partito. */
export interface UrgenzaFinta { search_level: "territorio" | "sede"; urgent_impacts?: Corpo[]; route_in_progress?: boolean }
export interface PropostaFinta extends Partial<UrgenzaFinta> { id: string; run_id: string; rank: number; kind: Tipo; state: "disponibile" | "confermata" | "superata"; feasibility_result: "fattibile"; expires_at: string; digest: string; changes: CambioFinto[] }
export interface CambioFinto { occurrence_id: string; proposed_start: string; proposed_end: string; duration_s: number; vehicle_id: string; planned_departure: string; planned_return: string; assignments: { occurrence_role_slot_id: string; operator_id: string; member_role: "conducente" | "passeggero" }[] }
export const OP1 = "a1000000-0000-4000-8000-000000000001";
export const VEI1 = "b1000000-0000-4000-8000-000000000001";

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
    { id: R2, patient_id: P2, patient_display: "Marco Verdi", priority: opz.priorita ?? "urgente", intake_at: "2026-12-13T08:30:00Z", deadline: "2026-12-30T09:00:00Z", state: "da_pianificare", version: 2, created_at: ADESSO, lines: [riga(1, { kind: "ricorrente", requested_date: null, recurrence: { id: RIC, ended_from: opz.terminata ?? null, weekdays: [1, 3], start_date: "2026-12-21", end_date: null, occurrence_count: 3 }, occurrences: 3 })], occ: [], pending_transfer_id: opz.inArrivo ? TRS : null },
    { id: R3, patient_id: P1, patient_display: "Giulia Bianchi", priority: "ordinaria", intake_at: "2026-12-12T08:30:00Z", deadline: null, state: "bozza", version: 1, created_at: ADESSO, lines: [riga(1)], occ: [] },
  ];
  for (const r of richieste) if (r.state === "da_pianificare") { genera(r); r.state = opz.statoRichiesta ?? r.state; }
  const ricevute = new Map<string, { impronta: string; id: string }>();
  // pianificazione finta: ricerche, proposte e conferme (la conferma e atomica sulla selezione, If-Match = digest)
  const corse = new Map<string, { kind: Tipo; request_id: string; proposte: PropostaFinta[]; classe: string; codici: string[]; alternative: unknown[]; scoperte: unknown[] }>();
  const proposte = new Map<string, PropostaFinta>();
  const ricevuteConferma = new Map<string, { impronta: string; esito: unknown }>();
  const confermate: { proposta: string; occorrenze: string[] }[] = [];
  const cambio = (occ: string, giorno: string, k: number): CambioFinto => {
    const ora = 8 + Math.floor(k / 2);
    const inizio = `${giorno}T${String(ora).padStart(2, "0")}:${k % 2 ? "30" : "00"}:00Z`;
    const fine = k % 2 ? `${giorno}T${String(ora + 1).padStart(2, "0")}:00:00Z` : `${giorno}T${String(ora).padStart(2, "0")}:30:00Z`;
    return { occurrence_id: occ, proposed_start: inizio, proposed_end: fine, duration_s: 1800, vehicle_id: VEI1, planned_departure: `${giorno}T${String(ora - 1).padStart(2, "0")}:40:00Z`, planned_return: `${giorno}T${String(ora + 1).padStart(2, "0")}:10:00Z`, assignments: [{ occurrence_role_slot_id: `c1000000-0000-4000-8000-${occ.slice(-12)}`, operator_id: OP1, member_role: "conducente" }] };
  };
  let np = 0;
  const nuovaProposta = (run: string, rank: number, kind: Tipo, changes: CambioFinto[]): PropostaFinta => {
    np += 1;
    const p: PropostaFinta = { id: `d1000000-0000-4000-8000-${String(np).padStart(12, "0")}`, run_id: run, rank, kind, state: "disponibile", feasibility_result: "fattibile", expires_at: "2026-12-14T09:15:00Z", digest: `${"0".repeat(63)}${np % 10}`, changes };
    proposte.set(p.id, p);
    return p;
  };
  const chiamate: { metodo: string; percorso: string; ifMatch: string | null; chiave: string | null; corpo?: Corpo; query: string }[] = [];
  let n = 0;

  function genera(r: Ric) {
    r.occ = r.lines.flatMap((l) => (l.recurrence ? date(l.recurrence as never) : [l.requested_date ?? ""]).map((d, i) => ({
      id: `f0000000-0000-4000-8000-${String(r.lines.indexOf(l) * 1000 + i + 1).padStart(12, "0")}`, line_no: l.line_no, occurrence_key: `s:${d}`, intended_date: d,
      window_start: `${d}T07:00:00Z`, window_end: `${d}T11:00:00Z`, planning_state: "da_pianificare", role_slots: [{ slot_no: 1, qualification_id: CAT.inf, origin: "catalogo" }], equipment: [], version: 1, cancellation: null, ...opz.occorrenza?.(i),
    })));
  }
  const vista = (r: Ric) => ({ id: r.id, patient_id: r.patient_id, patient_display: opz.senzaNomi ? null : r.patient_display, priority: r.priority, intake_at: r.intake_at, deadline: r.deadline, state: r.state, version: r.version, lines_count: r.lines.length });
  const dettaglio = (r: Ric) => ({ ...vista(r), created_at: r.created_at, pending_transfer_id: r.pending_transfer_id ?? null, lines: r.lines });
  const versione = (q: Request) => { const h = q.headers.get("if-match"); return h === null ? ("manca" as const) : Number(h.replace(/"/g, "")); };
  const non422 = (codice: string, campo = "lines", date?: string[]) => json(422, { type: "urn:hcm:errore:richiesta_non_valida", title: "Richiesta non valida", status: 422, code: "richiesta_non_valida", correlation_id: "c-1", field_errors: [{ field: campo, code: codice }], ...(date ? { dates: date } : {}) });

  const fetchFinto = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const r = input instanceof Request ? input : new Request(input, init);
    const url = new URL(r.url);
    const percorso = url.pathname;
    const basePian = `/api/v1/tenants/${TENANT}/sites/${sedeA.id}/planning`;
    if (percorso.startsWith(basePian)) return pianificazione(r, url, percorso.slice(basePian.length));
    const S = `/api/v1/tenants/${TENANT}/sites/${sedeA.id}`;
    if (percorso === `/api/v1/tenants/${TENANT}/sites`) return json(200, { items: opz.sedi ?? [sedeA, sedeB] });
    const var_ = percorso.startsWith(`${S}/recurrences/`) || percorso.startsWith(`${S}/request-transfers`) || percorso.startsWith(`${S}/visits/`) || (percorso.startsWith(base) && /\/(cancel|transfer)$/.test(percorso));
    if (var_) return variazioni(r, url, percorso.slice(S.length));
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
          recurrence: l.recurrence ? { id: RIC, ended_from: null, end_date: null, occurrence_count: null, ...l.recurrence } : null, extra_roles: (l.extra_roles ?? []).map((x) => ({ qualification_id: x.qualification_id, count: x.count ?? 1 })), extra_equipment: l.extra_equipment ?? [],
          occurrences: l.recurrence ? date(l.recurrence as never).length : 1,
        })),
      };
      richieste.push(nuova);
      ricevute.set(k, { impronta, id: nuova.id });
      return json(201, dettaglio(nuova));
    }
    const m = /^\/([^/]+)(\/occurrences|\/duplicate-check|\/retry-planning)?$/.exec(percorso.slice(base.length));
    const q = m ? richieste.find((x) => x.id === m[1]) : undefined;
    if (!m || !q) return problema(404, "risorsa_non_disponibile");
    if (r.method === "GET" && m[2] === "/occurrences") return json(200, { items: q.occ, next_cursor: null });
    if (r.method === "POST" && m[2] === "/duplicate-check") return json(200, { duplicates: opz.duplicati ?? [], truncated: false });
    if (r.method === "POST" && m[2] === "/retry-planning") return json(202, { job_id: "f3000000-0000-4000-8000-000000000001", new: true, state: "in_coda", ...opz.riesame });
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

  const trasferimento = { id: TRS, request_id: R2, from_site_id: sedeB.id, to_site_id: sedeA.id, from_site_name: sedeB.name, to_site_name: sedeA.name, reason_code: "carico_di_lavoro", state: "in_attesa", transferred_at: ADESSO, claimed_at: null as string | null, priority: "urgente", deadline: null };
  /** Annullamenti, ricorrenze e trasferimenti (ondata 6): If-Match obbligatorio, digest = "a" ripetuto. */
  async function variazioni(r: Request, url: URL, resto: string): Promise<Response> {
    const corpo = r.method === "POST" ? ((await r.clone().json().catch(() => undefined)) as Corpo | undefined) : undefined;
    chiamate.push({ metodo: r.method, percorso: url.pathname, ifMatch: r.headers.get("if-match"), chiave: null, query: url.search, ...(corpo ? { corpo } : {}) });
    const forzata = opz.forza?.[`${r.method} ${url.pathname}`];
    if (forzata) return forzata();
    if (resto === "/request-transfers") return json(200, { items: url.searchParams.get("direction") === "out" ? [{ ...trasferimento, id: "ac000000-0000-4000-8000-000000000002", from_site_name: sedeA.name, to_site_name: sedeB.name, priority: null }] : opz.inArrivo ? [trasferimento] : [], next_cursor: null, as_of: ADESSO });
    const q = richieste.find((x) => x.id === R2)!;
    if (resto === `/request-transfers/${TRS}/claim`) {
      if (trasferimento.state !== "in_attesa") return problema(409, "trasferimento_gia_preso");
      Object.assign(trasferimento, { state: "presa_in_carico", claimed_at: ADESSO });
      q.pending_transfer_id = null;
      return json(200, trasferimento);
    }
    const anteprima = resto.endsWith("/preview-change");
    if (!anteprima && !r.headers.get("if-match")) return problema(428, "precondizione_richiesta");
    if (resto.endsWith("/cancel")) {
      const o = q.occ.find((x) => resto.includes(x.id) || resto.includes(String((x.visit as { visit_id?: string } | null)?.visit_id)))!;
      const versione = (o.visit as { version?: number } | null)?.version ?? o.version;
      if (r.headers.get("if-match") !== `"${versione}"`) return problema(412, "versione_diversa");
      const visita = (o.visit as { visit_id?: string } | null)?.visit_id ?? null;
      Object.assign(o, { planning_state: "annullata", visit: null, version: 9, cancellation: { reason_code: corpo!.reason_code, scope: "singola", cancelled_at: ADESSO, visit_id: visita } });
      if (q.occ.every((x) => x.planning_state === "annullata")) q.state = "annullata";
      return json(200, { occurrence_id: o.id, visit_id: visita, request_id: q.id, state: "annullata", reason_code: corpo!.reason_code, request_state: q.state });
    }
    if (resto.endsWith("/transfer")) {
      richieste.splice(richieste.indexOf(q), 1);
      return json(200, { ...trasferimento, from_site_id: sedeA.id, to_site_id: corpo!.to_site_id });
    }
    if (anteprima) {
      const kind = corpo!.occurrence ? "occorrenza" : corpo!.future ? "futuro" : "termine";
      return json(200, { recurrence_id: RIC, request_id: q.id, kind, digest: "a".repeat(64), from_date: "2026-12-23", added: [], removed: [], kept: 0, confirmed_visits: [], skipped_dates: [], as_of: ADESSO, ...opz.anteprimaSerie });
    }
    if (r.headers.get("if-match") !== `"${"a".repeat(64)}"`) return problema(412, "versione_diversa");
    return json(200, { recurrence_id: RIC, request_id: q.id, request_state: q.state, added: 2, cancelled: 1, cancelled_visits: resto.endsWith("/terminate") ? 1 : 0 });
  }

  async function pianificazione(r: Request, url: URL, resto: string): Promise<Response> {
    const corpo = r.method === "POST" ? ((await r.clone().json().catch(() => undefined)) as Corpo | undefined) : undefined;
    chiamate.push({ metodo: r.method, percorso: url.pathname, ifMatch: r.headers.get("if-match"), chiave: r.headers.get("idempotency-key"), query: url.search, ...(corpo ? { corpo } : {}) });
    const forzata = opz.forza?.[`${r.method} ${url.pathname}`];
    if (forzata) return forzata();
    if (opz.senzaPermesso) return problema(403, "non_consentito");
    const pv = opz.pian ?? {};
    const vista = (corsa: string, pagina: PropostaFinta[], next: number | null, alt: unknown[], scoperte: unknown[]) => {
      const c = corse.get(corsa)!;
      return { id: corsa, kind: c.kind, request_id: c.request_id, result_class: c.classe, diagnostic_codes: c.codici, reference_at: ADESSO, proposals: pagina, next_cursor: next, alternative_dates: alt, uncovered: scoperte };
    };
    if (resto === "/urgent-searches" && r.method === "POST") {
      const c = corpo as { occurrence_id: string };
      const ric = richieste.find((x) => x.occ.some((o) => o.id === c.occurrence_id));
      if (!ric) return problema(404, "risorsa_non_disponibile");
      if (ric.priority !== "urgente") return problema(409, "richiesta_non_urgente");
      const o = ric.occ.find((x) => x.id === c.occurrence_id)!;
      const corsa = `e1000000-0000-4000-8000-${String(corse.size + 1).padStart(12, "0")}`;
      const lista = (pv.urgenti ?? []).map((u, k) => Object.assign(nuovaProposta(corsa, k + 1, "urgente", [cambio(o.id, o.intended_date, k)]), { urgent_impacts: [], route_in_progress: false }, u));
      corse.set(corsa, { kind: "urgente", request_id: ric.id, proposte: lista, classe: pv.classe ?? "FEASIBLE", codici: pv.codici ?? [], alternative: [], scoperte: [] });
      return json(200, { ...vista(corsa, lista.slice(0, 3), lista.length > 3 ? 3 : null, [], []), levels: pv.livelli ?? [], reorganization_search_id: pv.riorganizza ?? null });
    }
    if (resto === "/slot-searches" && r.method === "POST") {
      const c = corpo as { occurrence_id?: string | null; request_id?: string | null; include_alternative_dates?: boolean };
      const ric = richieste.find((x) => x.id === c.request_id || x.occ.some((o) => o.id === c.occurrence_id));
      if (!ric) return problema(404, "risorsa_non_disponibile");
      const corsa = `e1000000-0000-4000-8000-${String(corse.size + 1).padStart(12, "0")}`;
      const classe = pv.classe ?? "FEASIBLE";
      const nessuno = classe === "DATA_UNAVAILABLE" || classe === "TIME_LIMIT_NO_SOLUTION" || classe === "SEARCH_EXHAUSTED_SUBDOMAIN" || classe === "INFEASIBLE_PROVEN" || classe === "ERROR";
      const kind = c.request_id ? "serie" : "slot";
      const lista: PropostaFinta[] = [];
      if (!nessuno && kind === "serie") lista.push(nuovaProposta(corsa, 1, "serie", ric.occ.map((o, i) => cambio(o.id, o.intended_date, i))));
      if (!nessuno && kind === "slot") {
        const o = ric.occ.find((x) => x.id === c.occurrence_id)!;
        for (let k = 0; k < (pv.slot ?? 7); k++) lista.push(nuovaProposta(corsa, k + 1, "slot", [cambio(o.id, o.intended_date, k)]));
      }
      corse.set(corsa, { kind, request_id: ric.id, proposte: lista, classe, codici: pv.codici ?? [], alternative: pv.alternative ?? [], scoperte: pv.scoperte ?? [] });
      const alt = c.include_alternative_dates || nessuno ? pv.alternative ?? [] : [];
      return json(200, vista(corsa, lista.slice(0, 5), lista.length > 5 ? 5 : null, alt, pv.scoperte ?? []));
    }
    if (resto === "/proposals" && r.method === "GET") {
      const occ = url.searchParams.get("occurrence_id")!;
      const items = [...proposte.values()].filter((p) => p.changes.some((c) => c.occurrence_id === occ)).map(({ changes, feasibility_result: _, ...p }) => ({ ...p, occurrence_ids: changes.map((c) => c.occurrence_id) }));
      return json(200, { items, next_cursor: null, as_of: ADESSO });
    }
    const ms = /^\/slot-searches\/([^/]+)$/.exec(resto);
    if (ms && r.method === "GET") {
      const c = corse.get(ms[1]!);
      if (!c) return problema(404, "risorsa_non_disponibile");
      const da = Number(url.searchParams.get("cursor") ?? 0);
      const dim = Number(url.searchParams.get("limit") ?? 5);
      return json(200, vista(ms[1]!, c.proposte.slice(da, da + dim), da + dim < c.proposte.length ? da + dim : null, [], []));
    }
    const mp = /^\/proposals\/([^/]+)(\/confirm)?$/.exec(resto);
    const prop = mp ? proposte.get(mp[1]!) : undefined;
    if (!mp || !prop) return problema(404, "risorsa_non_disponibile");
    if (r.method === "GET" && !mp[2]) return new Response(JSON.stringify(prop), { status: 200, headers: { "Content-Type": "application/json", ETag: `"${prop.digest}"` } });
    if (r.method === "POST" && mp[2]) {
      const chiave = r.headers.get("idempotency-key");
      if (pv.attesaConferma) await pv.attesaConferma;
      if (!chiave || !/^[0-9a-f-]{36}$/.test(chiave)) return problema(428, "precondizione_richiesta");
      const m = /^"([0-9a-f]+)"$/.exec(r.headers.get("if-match") ?? "");
      if (!m) return problema(428, "precondizione_richiesta");
      const c = corpo as { selected_occurrence_ids: string[]; patient_verifications: { occurrence_id: string; channel: string; outcome: string; declared_at: string }[] };
      const impronta = canonico({ c, d: m[1] });
      const prec = ricevuteConferma.get(chiave);
      if (prec) return prec.impronta === impronta ? new Response(JSON.stringify(prec.esito), { status: 200, headers: { "Content-Type": "application/json", "Idempotent-Replayed": "true" } }) : problema(409, "chiave_riutilizzata");
      if (m[1] !== prop.digest) return problema(412, "versione_diversa");
      if (prop.state === "confermata") return problema(409, "proposta_gia_confermata");
      if (prop.state === "superata") return problema(409, "proposta_superata");
      const sel = c.selected_occurrence_ids;
      if (sel.some((o) => !prop.changes.some((x) => x.occurrence_id === o))) return non422("selezione_non_valida", "selected_occurrence_ids");
      if (sel.some((o) => !c.patient_verifications.some((v) => v.occurrence_id === o))) return non422("verifica_paziente_mancante", "patient_verifications");
      if (c.patient_verifications.some((v) => v.outcome !== "accettato")) return non422("verifica_paziente_negativa", "patient_verifications");
      const viol = pv.violazioni;
      if (viol) return json(409, { type: "x", title: "x", status: 409, code: "proposta_non_valida", correlation_id: "c-1", violations: viol.map((o) => ({ occurrence_id: o, code: "sovrapposizione" })), revalidated: true });
      prop.state = "confermata";
      confermate.push({ proposta: prop.id, occorrenze: sel });
      const ric = richieste.find((x) => x.occ.some((o) => sel.includes(o.id)))!;
      ric.occ = ric.occ.filter((o) => !sel.includes(o.id));
      const esito = { proposal_id: prop.id, schedule_revision_id: "f1000000-0000-4000-8000-000000000001", revision_no: 1, revalidated: false, route_in_progress: pv.partitoAllaConferma ?? false, visits: sel.map((o, i) => ({ occurrence_id: o, visit_id: `f2000000-0000-4000-8000-${String(i + 1).padStart(12, "0")}` })) };
      ricevuteConferma.set(chiave, { impronta, esito });
      return json(200, esito);
    }
    return problema(404, "risorsa_non_disponibile");
  }

  return { fetchFinto, chiamate, richieste, ricevute, proposte, corse, confermate, nuovaProposta, cambio };
}
