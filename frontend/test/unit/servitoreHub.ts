// Server finto dell'hub amministrativo: pagina iniziale, visite, storia, ricerca, bozze, viste e presenza. Con stato, versioni e
// If-Match come il server vero. Dati sintetici, nessuna rete. Senza opzioni e una sede vuota: gli altri server finti lo usano
// per rispondere alle chiamate che ogni pagina di lavoro fa comunque.
import type { components } from "@hcm/api-types";
import { NOMI, OPA, POSTO, VEA, VEB, VIS } from "./datiVisite";

type S = components["schemas"];
export type Visita = S["VisRiga"];
export const RIC = "e0000000-0000-4000-8000-000000000002";
export const PAZ = "90000000-0000-4000-8000-000000000001";
export const IO = "22222222-2222-4222-8222-222222222222";

const json = (stato: number, corpo: unknown) => new Response(JSON.stringify(corpo), { status: stato, headers: { "Content-Type": "application/json" } });
const problema = (stato: number, code: string) => json(stato, { type: "about:blank", title: code, status: stato, code, correlation_id: "c-1" });

export const visita = (over: Partial<Visita> = {}): Visita => ({
  id: VIS, occurrence_id: "f0000000-0000-4000-8000-000000000001", request_id: RIC, patient_id: PAZ, patient_name: "Rosa Bianchi", service_name: "Medicazione", priority: "ordinaria",
  agreed_start: "2026-12-21T08:00:00Z", duration_s: 1800, confirmation_state: "confermata", feasibility_state: "fattibile", feasibility_reasons: [], open_conflicts: 0, address_changed: false,
  assignment_execution_state: "non_applicabile", execution_state: "da_eseguire", execution: null, delivery_state: "non_applicabile", operator_ids: [OPA], operators: [{ id: OPA, name: "Anna Neri" }], vehicle: { id: VEA, code: "MEZZO-1" }, version: 1, delay: null, expected_start: over.agreed_start ?? "2026-12-21T08:00:00Z", ...over,
});
export const evento = (over: Partial<S["EventoStoricoPubblico"]> = {}): S["EventoStoricoPubblico"] => ({
  id: "d1000000-0000-4000-8000-000000000001", site_id: "aaaaaaaa-0000-4000-8000-00000000000a", aggregate_type: "visita", aggregate_id: VIS, event_type: "visita.modificata", occurred_at: "2026-12-14T09:00:00Z",
  actor_account_id: IO, reason_code: "richiesta_paziente", correlation_id: "c", corrects_event_id: null, before_after_minimal: { before: { inizio: "2026-12-21t07:00z", veicolo: VEA }, after: { inizio: "2026-12-21t08:00z", veicolo: VEB } }, ...over,
} as S["EventoStoricoPubblico"]);

export const avviso = (n: number, over: Partial<S["NotAvviso"]> = {}): S["NotAvviso"] => ({
  id: `ab000000-0000-4000-8000-${String(n).padStart(12, "0")}`, site_id: "aaaaaaaa-0000-4000-8000-00000000000a", site_name: "Sede Alfa", timezone: "Europe/Rome", category: "segnalazione", code: "imprevisto_segnalato", cause_code: null, severity: "importante", state: "aperto",
  count: 1, occurrences: 1, visits: [{ visit_id: VIS, request_id: null, starts_at: "2026-12-21T08:00:00Z" }], operator_id: OPA, operator_name: "Neri Anna", vehicle_id: null, vehicle_code: null, request_id: null,
  report: { reason_code: "traffico", note: "Strada chiusa", occurred_at: "2026-12-14T08:00:00Z", received_at: "2026-12-14T08:00:05Z" }, first_at: "2026-12-14T08:00:05Z", last_at: "2026-12-14T08:00:05Z", read: false, can_resolve: true, resolved_at: null, ...over,
});

export interface OpzioniHub {
  /** Codice d'errore alla chiusura di un avviso. */
  chiusuraNegata?: [number, string];
  visite?: Visita[];
  quadro?: Partial<S["CruQuadro"]>;
  /** Che cosa hanno registrato gli operatori sulla visita aperta. */
  esecuzione?: S["VisEventoEsecuzione"][];
  storia?: S["EventoStoricoPubblico"][];
  /** Campi in piu del dettaglio aperto (recupero, modificabile). */
  dettaglio?: Partial<S["VisDettaglio"]>;
  note?: S["NotNote"];
  /** Ricerche di scenari gia fatte dal server. */
  ricerche?: S["SceRiga"][];
  /** Il giro della visita aperta; senza, un'uscita solo per lei. */
  giro?: Partial<S["VisBlocco"]>;
  ricerca?: S["RicEsito"];
  bozze?: S["BozDettaglio"][];
  viste?: S["VistaSalvata"][];
  altri?: S["PreAltro"][];
  controlli?: S["ConControllo"][];
  /** Avvisi di tutte le sedi: l'array cambia come farebbe il server. */
  avvisi?: S["NotAvviso"][];
  /** Risposte forzate, consumate in ordine: chiave "METODO /coda". */
  forza?: Record<string, (() => Response | Promise<Response>)[]>;
}

export function creaHub(opz: OpzioniHub = {}) {
  const bozze = opz.bozze ?? [];
  const viste = opz.viste ?? [];
  let disposizione: S["CruDisposizioneUscita"] = { panels: [], version: 0 };
  const chiamate: { metodo: string; coda: string; query: URLSearchParams; corpo?: Record<string, unknown>; ifMatch: string | null }[] = [];
  let n = 0;
  const id = () => `ee000000-0000-4000-8000-${String((n += 1)).padStart(12, "0")}`;
  const TS = "2026-12-14T09:05:00Z";
  const vuota = (): S["NotTesto"] => ({ body: null, revision: 0, editable: true, history: [] });
  const note: S["NotNote"] = opz.note ?? { internal: vuota(), instructions: vuota() };
  const voce = ({ new_request: _a, visit_change: _b, ...v }: S["BozDettaglio"]) => v;

  /** undefined: la rotta non e dell'hub. */
  async function risposta(r: Request): Promise<Response | undefined> {
    const u = new URL(r.url);
    const m = /\/(?:sites\/[^/]+\/)?(notifications|dashboard-preference|dashboard|visits|search|drafts|saved-views|edit-presence|operational-history|planning\/checks|planning\/assignment-notices|planning\/scenario-searches)(\/.*)?$/.exec(u.pathname);
    if (!m) return undefined;
    const coda = `/${m[1]}${m[2] ?? ""}`;
    const corpo = ["POST", "PATCH", "PUT"].includes(r.method) ? (JSON.parse((await r.clone().text()) || "{}") as Record<string, unknown>) : undefined;
    const ifMatch = r.headers.get("if-match");
    chiamate.push({ metodo: r.method, coda, query: u.searchParams, ifMatch, ...(corpo ? { corpo } : {}) });
    const forzata = opz.forza?.[`${r.method} ${coda}`]?.shift();
    if (forzata) return forzata();
    const figlio = m[2]?.slice(1);
    if (m[1] === "notifications") {
      const tutti = opz.avvisi ?? [];
      const q = u.searchParams;
      if (r.method === "GET") {
        const aperti = tutti.filter((x) => x.state === "aperto");
        const items = tutti.filter((x) => x.state === (q.get("state") ?? "aperto") && (!q.get("origin") || x.site_id === q.get("origin")) && (!q.get("severity") || x.severity === q.get("severity")) && (!q.get("category") || x.category === q.get("category")) && (q.get("unread") !== "true" || !x.read) && (!q.get("visit") || x.visits.some((v) => v.visit_id === q.get("visit"))));
        const sedi = [...new Map(tutti.map((x) => [x.site_id, x.site_name]))].map(([site_id, site_name]) => ({ site_id, site_name, open_count: aperti.filter((x) => x.site_id === site_id).length, unread_count: aperti.filter((x) => x.site_id === site_id && !x.read).length }));
        return json(200, { items, truncated: false, open_count: aperti.length, unread_count: aperti.filter((x) => !x.read).length, urgent_count: aperti.filter((x) => x.severity === "urgente").length, sites: sedi, as_of: TS } satisfies S["NotCentro"]);
      }
      const [quale, azione] = figlio!.split("/");
      const a = tutti.find((x) => x.id === quale);
      if (!a) return problema(404, "avviso_non_disponibile");
      if (azione === "read") { a.read = a.last_at <= (corpo!["last_at"] as string); return new Response(null, { status: 204 }); }
      if (opz.chiusuraNegata) return problema(...opz.chiusuraNegata);
      if (a.state !== "aperto") return problema(409, "avviso_gia_risolto");
      a.state = "risolto";
      a.can_resolve = false;
      a.resolved_at = TS;
      return json(200, a);
    }
    if (m[1] === "planning/checks") return json(200, { items: opz.controlli ?? [] });
    if (m[1] === "planning/scenario-searches") {
      if (figlio) return json(200, { id: figlio, source: "ritardo", reference_at: TS, result_class: "INFEASIBLE_PROVEN", diagnostic_codes: [], affected: [], scenarios: [] } satisfies S["SceRicerca"]);
      return r.method === "GET" ? json(200, { items: (opz.ricerche ?? []).filter((x) => x.affected_visit_ids.includes(u.searchParams.get("visit_id") ?? "")) }) : undefined;
    }
    if (m[1] === "dashboard") return json(200, { day: "2026-12-14", as_of: "2026-12-14T09:00:00Z", alerts_total: 0, alerts: [], visits: { total: 0, not_feasible: 0, to_check: 0, completed: 0, in_progress: 0, ready: 0, not_done: [], not_done_total: 0 }, to_schedule: { total: 0, urgent: 0, items: [] }, operators: [], vehicles: [], phone_records_to_check: 0, to_inform: [], ...opz.quadro });
    if (m[1] === "dashboard-preference") {
      if (r.method === "GET") return json(200, disposizione);
      if (ifMatch !== `"${disposizione.version}"`) return problema(412, "versione_superata");
      disposizione = { panels: corpo!["panels"] as S["CruRiquadro"][], version: disposizione.version + 1 };
      return json(200, disposizione);
    }
    if (m[1] === "visits") {
      const tutte = opz.visite ?? [];
      if (!figlio) return json(200, { items: tutte, next_cursor: null, as_of: "2026-12-14T09:00:00Z" });
      if (figlio.endsWith("/history")) return json(200, { items: opz.storia ?? [], next_cursor: null, labels: { [IO]: "Utente Prova", [VEA]: "MEZZO-1", [VEB]: "MEZZO-2", [VIS]: "Rosa Bianchi" } });
      if (figlio.endsWith("/recovery")) return !opz.dettaglio?.recoverable ? problema(409, "visita_non_recuperabile") : json(200, { request_id: RIC, occurrence_id: id(), created: true });
      if (figlio.endsWith("/notes")) {
        if (r.method === "GET") return json(200, note);
        const { kind, body, observed_revision: letta } = corpo as unknown as S["NotModifica"];
        const campo = kind === "interna" ? "internal" : "instructions";
        const ora = note[campo]!;
        if (letta !== ora.revision) return problema(409, "nota_cambiata");
        note[campo] = { ...ora, body, revision: letta + 1, history: [{ revision: letta + 1, body, author_name: "Utente Prova", created_at: TS }, ...ora.history] };
        return json(200, note);
      }
      const v = tutte.find((x) => x.id === figlio);
      if (!v) return problema(404, "visita_non_disponibile");
      return json(200, {
        ...v, agreement_revision_no: 1, confirmed_at: TS, service_revision_id: id(), cancellation: null, revisions: [], execution_events: opz.esecuzione ?? [], verification: { channel: "telefono", outcome: "accettato", declared_at: TS, verified_by: IO },
        address: { street: "Via Prova", civic: "1", city: "Roma", postal_code: null, access_notes: null, contact_name: null, contact_phone: null, floor: null, intercom: null, lift: null, parking: null },
        changeable: v.confirmation_state === "confermata" && !(opz.esecuzione ?? []).length, cancellable: v.confirmation_state === "confermata" && !(opz.esecuzione ?? []).length, recoverable: false, recovery: null, recovers_visit_id: null, execution_changes: [], deliveries: [], handovers: [], previous_registration: null, ...opz.dettaglio,
        assignments: v.operator_ids.map((o, i) => ({ occurrence_role_slot_id: POSTO, operator_id: o, member_role: i ? "passeggero" : "conducente" })),
        route_block: { vehicle_id: VEA, planned_departure: "2026-12-21T07:40:00Z", planned_return: "2026-12-21T08:50:00Z", return_travel_min: 15, return_buffer_min: 5, stops: [{ visit_id: v.id, travel_min: 15, buffer_min: 5, arrival: v.agreed_start, start: v.agreed_start, end: "2026-12-21T08:30:00Z" }], ...opz.giro },
      });
    }
    if (m[1] === "search") return json(200, opz.ricerca ?? { patients: { items: [], has_more: false }, visits: { items: [], has_more: false }, operators: { items: [], has_more: false }, vehicles: { items: [], has_more: false } });
    if (m[1] === "edit-presence") return json(200, { others: corpo!["action"] === "apri" ? (opz.altri ?? []) : [], expires_in_s: 90 });
    if (m[1] === "operational-history") return json(200, { items: opz.storia ?? [], next_cursor: null, labels: { [IO]: "Utente Prova", [VIS]: "Rosa Bianchi", ...NOMI.veicoli } });
    if (m[1] === "drafts") {
      if (!figlio && r.method === "GET") {
        const di = u.searchParams.get("visit_id");
        return json(200, { items: bozze.filter((b) => !di || b.visit_id === di).map(voce) });
      }
      if (r.method === "POST") {
        const nv = (corpo!["visit_id"] as string | undefined) ?? null;
        if (nv && bozze.some((b) => b.visit_id === nv)) return problema(409, "bozza_gia_presente");
        const b = { id: id(), kind: nv ? "modifica_visita" : "nuova_richiesta", visit_id: nv, request_id: null, base_version: (corpo!["base_version"] as number) ?? null, patient_name: null, agreed_start: null, stale: false, created_at: TS, updated_at: TS, version: 1, new_request: corpo!["new_request"] ?? null, visit_change: corpo!["visit_change"] ?? null } as S["BozDettaglio"];
        bozze.push(b);
        return json(201, b);
      }
      const i = bozze.findIndex((b) => b.id === figlio);
      if (i < 0) return problema(404, "bozza_non_disponibile");
      if (r.method === "GET") return json(200, bozze[i]);
      if (r.method === "DELETE") { bozze.splice(i, 1); return new Response(null, { status: 204 }); }
      if (ifMatch !== `"${bozze[i]!.version}"`) return problema(412, "versione_superata");
      bozze[i] = { ...bozze[i]!, ...corpo, version: bozze[i]!.version + 1 } as S["BozDettaglio"];
      return json(200, bozze[i]);
    }
    if (!figlio && r.method === "GET") return json(200, { items: viste });
    if (r.method === "POST") {
      if (viste.some((v) => v.label === corpo!["label"])) return problema(409, "vista_nome_usato");
      const v = { ...corpo, id: id(), version: 1 } as unknown as S["VistaSalvata"];
      viste.push(v);
      return json(201, v);
    }
    const i = viste.findIndex((v) => v.id === figlio);
    if (i < 0) return problema(404, "vista_non_disponibile");
    if (r.method === "DELETE") { viste.splice(i, 1); return new Response(null, { status: 204 }); }
    if (ifMatch !== `"${viste[i]!.version}"`) return problema(412, "versione_superata");
    viste[i] = { ...viste[i]!, ...corpo, version: viste[i]!.version + 1 } as S["VistaSalvata"];
    return json(200, viste[i]);
  }
  return { risposta, chiamate, note, bozze, viste, disposizione: () => disposizione };
}
