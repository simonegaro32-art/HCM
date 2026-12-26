// Server finto di scenari, assenze, ritardi e controlli (ondata 6 di M07). Dati sintetici, nessuna rete.
import type { components } from "@hcm/api-types";
import { vi } from "vitest";
import type { Ricerca } from "../../src/scenari/api";
import { RICERCA, ricerca, TS, VISITE } from "./datiScenari";
import { NOMI, OPA, VIS } from "./datiVisite";
import { json, problema, sedeA, TENANT } from "./servitore";
import { creaHub, type OpzioniHub } from "./servitoreHub";

type S = components["schemas"];
export interface OpzioniScenari {
  ricerca?: Ricerca;
  hub?: OpzioniHub;
  assenze?: S["Assenza"][];
  colpite?: string[];
  ritardo?: Partial<S["RitEsito"]>;
  controllo?: Partial<S["ConEsito"]>;
  /** Risposte forzate, consumate in ordine: chiave "METODO /coda" (la coda dopo la sede). */
  forza?: Record<string, (() => Response | Promise<Response>)[]>;
}
export interface ChiamataS { metodo: string; coda: string; corpo?: Record<string, unknown>; ifMatch: string | null; chiave: string | null }

export function creaServitoreScenari(opz: OpzioniScenari = {}) {
  const radice = `/api/v1/tenants/${TENANT}/sites/${sedeA.id}`;
  const hub = creaHub({ visite: VISITE, ...opz.hub });
  const chiamate: ChiamataS[] = [];
  const assenze = [...(opz.assenze ?? [])];
  const r0 = opz.ricerca ?? ricerca();
  const fetchFinto = vi.fn(async (i: RequestInfo | URL, init?: RequestInit) => {
    const r = i instanceof Request ? i : new Request(i, init);
    const coda = new URL(r.url).pathname.slice(radice.length);
    const corpo = r.method === "GET" ? undefined : ((await r.clone().json().catch(() => undefined)) as Record<string, unknown> | undefined);
    chiamate.push({ metodo: r.method, coda, ifMatch: r.headers.get("if-match"), chiave: r.headers.get("idempotency-key"), ...(corpo ? { corpo } : {}) });
    const forzata = opz.forza?.[`${r.method} ${coda}`]?.shift();
    if (forzata) return forzata();
    if (coda === "/operators") return json(200, { items: Object.entries(NOMI.operatori).map(([id, n]) => ({ id, first_name: n.split(" ")[0], last_name: n.split(" ")[1] })), next_cursor: null, as_of: TS });
    if (coda === "/vehicles") return json(200, { items: Object.entries(NOMI.veicoli).map(([id, code]) => ({ id, code })), next_cursor: null, as_of: TS });
    if (coda === "/planning/scenario-searches" && r.method === "POST") return json(200, r0);
    if (coda === `/planning/scenario-searches/${RICERCA}`) return json(200, r0);
    const c = /^\/planning\/scenarios\/([^/]+)\/confirm$/.exec(coda);
    if (c) {
      const s = r0.scenarios.find((x) => x.id === c[1]);
      if (!s) return problema(404, "scenario_non_disponibile");
      if (r.headers.get("if-match") !== `"${s.digest}"`) return problema(412, "digest_diverso");
      return json(200, { scenario_id: s.id, schedule_revision_id: RICERCA, revision_no: 9, revalidated: false, visits: s.changes.map((x) => ({ visit_id: x.visit_id, occurrence_id: x.change.occurrence_id })), unresolved_visit_ids: s.unresolved.map((x) => x.visit_id) });
    }
    if (/^\/visits\/[^/]+\/delays$/.test(coda)) {
      const b = corpo as { expected_start: string; expected_end: string };
      return json(200, { outcome: "assorbito", changed: true, reorganization_needed: false, scenario_search: null, visits: [{ visit_id: VIS, expected_start: b.expected_start, expected_end: b.expected_end, state: "assorbito", delay_minutes: 10 }], ...opz.ritardo });
    }
    if (coda === "/planning/checks" && r.method === "POST") return json(200, { id: "ae000000-0000-4000-8000-000000000001", service_date: corpo!["service_date"], kind: "manuale", started_at: TS, visits_checked: 3, visits_to_fix: 0, pending_occurrences: 0, scenario_search_id: null, repeated: false, ...opz.controllo });
    const a = /^\/operators\/([^/]+)\/unavailability(?:\/([^/]+)\/end)?$/.exec(coda);
    if (a) {
      if (r.method === "GET") return json(200, { items: assenze });
      if (a[2]) { const x = assenze.find((y) => y.id === a[2])!; Object.assign(x, x.state === "programmata" ? { state: "annullata" } : { state: "conclusa", ends_at: TS, ended_early: true }); return json(200, x); }
      const n: S["Assenza"] = { id: `af000000-0000-4000-8000-${String(assenze.length + 1).padStart(12, "0")}`, operator_id: a[1]!, reason_code: corpo!["reason_code"] as S["Assenza"]["reason_code"], starts_at: (corpo!["starts_at"] as string) ?? TS, ends_at: (corpo!["ends_at"] as string) ?? null, state: "in_corso", ended_early: false, created_by: OPA, created_at: TS };
      assenze.unshift(n);
      return json(201, { ...n, affected_visit_ids: opz.colpite ?? [] });
    }
    return (await hub.risposta(r)) ?? problema(404, "non_trovato");
  });
  return { fetchFinto, chiamate, hub, dopo: (coda: string, metodo = "POST") => chiamate.filter((x) => x.metodo === metodo && x.coda === coda) };
}
