// Server finto dei conflitti operativi (UI-VIS-11): elenco con filtri e contatore, rimedi solo in anteprima, verifica con
// If-Match = version (412/428) e 409 se il problema c'e ancora. Dati sintetici, nessuna rete.
import { vi } from "vitest";
import type { Conflitto, Registrazione, Rimedio } from "../../src/conflitti/api";
import { json, problema, sedeA, TENANT } from "./servitore";

export const ADESSO = "2026-12-14T09:00:00Z";
export const OPA = "a1000000-0000-4000-8000-000000000001";
export const VEA = "b1000000-0000-4000-8000-000000000001";
export const VEB = "b1000000-0000-4000-8000-000000000002";
export const RIC = "e0000000-0000-4000-8000-000000000002";
const OCC = "f0000000-0000-4000-8000-000000000001";

export const conflitto = (n: number, over: Partial<Conflitto> = {}): Conflitto => ({
  id: `c5000000-0000-4000-8000-${String(n).padStart(12, "0")}`, visit_id: `c6000000-0000-4000-8000-${String(n).padStart(12, "0")}`, occurrence_id: OCC, request_id: RIC,
  operator_id: null, vehicle_id: VEA, cause_code: "fermo_dopo_conferma", reason_codes: ["fermo_dopo_conferma", "veicolo_indisponibile"], source_kind: "fermo_veicolo", state: "aperto", occurrences: 1,
  detected_at: `2026-12-14T08:${String(59 - n).padStart(2, "0")}:00Z`, last_seen_at: "2026-12-14T08:59:00Z", resolved_at: null, resolved_by: null, resolution_code: null,
  feasibility_state: "non_fattibile", agreed_start: "2026-12-21T08:00:00Z", version: 1, ...over,
});
export const rimedio = (kind: Rimedio["kind"], veicolo = VEB, inizio = "2026-12-21T08:00:00Z"): Rimedio => ({
  kind,
  change: { occurrence_id: OCC, proposed_start: inizio, proposed_end: inizio.replace(":00:00Z", ":30:00Z"), duration_s: 1800, vehicle_id: veicolo, planned_departure: "2026-12-21T07:40:00Z", planned_return: "2026-12-21T08:50:00Z", assignments: [{ occurrence_role_slot_id: "c1000000-0000-4000-8000-000000000001", operator_id: OPA, member_role: "conducente" }] },
});

export const registrazione = (n: number, over: Partial<Registrazione> = {}): Registrazione => ({
  id: `c7000000-0000-4000-8000-${String(n).padStart(12, "0")}`, visit_id: `c6000000-0000-4000-8000-${String(n).padStart(12, "0")}`, agreed_start: "2026-12-14T07:00:00Z", service_name: "Prelievo",
  operator_id: OPA, operator_name: "Neri Anna", action: "arrivo", reason_code: null, note: null, occurred_at: "2026-12-14T07:05:00Z", received_at: "2026-12-14T08:30:00Z", code: "visita_cambiata",
  execution_state: "da_eseguire", state: "aperto", resolution: null, resolved_at: null, ...over,
});

export interface OpzioniConflitti { conflitti?: Conflitto[]; rimedi?: Rimedio[]; fattibile?: boolean; telefono?: Registrazione[]; pagina?: number; forza?: Record<string, () => Response | Promise<Response>> }

export function creaServitoreConflitti(opz: OpzioniConflitti = {}) {
  const radice = `/api/v1/tenants/${TENANT}/sites/${sedeA.id}`;
  const base = `${radice}/planning/conflicts`;
  const conflitti = opz.conflitti ?? [conflitto(1), conflitto(2, { visit_id: null, vehicle_id: null, cause_code: "scadenza_a_rischio", reason_codes: ["scadenza_a_rischio"], feasibility_state: null, agreed_start: null }), conflitto(3, { state: "risolto", resolution_code: "rivalutazione", resolved_at: ADESSO })];
  const chiamate: { metodo: string; percorso: string; query: string; ifMatch: string | null }[] = [];
  const fetchFinto = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const r = input instanceof Request ? input : new Request(input, init);
    const url = new URL(r.url);
    chiamate.push({ metodo: r.method, percorso: url.pathname, query: url.search, ifMatch: r.headers.get("if-match") });
    const forzata = opz.forza?.[`${r.method} ${url.pathname}`];
    if (forzata) return forzata();
    if (url.pathname === `${radice}/operators`) return json(200, { items: [{ id: OPA, first_name: "Anna", last_name: "Neri" }], next_cursor: null, as_of: ADESSO });
    if (url.pathname === `${radice}/vehicles`) {
      // due pagine: i nomi si leggono tutti
      return url.searchParams.get("cursor") ? json(200, { items: [{ id: VEB, code: "MEZZO-2" }], next_cursor: null, as_of: ADESSO }) : json(200, { items: [{ id: VEA, code: "MEZZO-1" }], next_cursor: VEA, as_of: ADESSO });
    }
    if (url.pathname === base && r.method === "GET") {
      const st = url.searchParams.get("state");
      const ca = url.searchParams.get("cause");
      const lista = conflitti.filter((c) => (st === "tutti" || c.state === st) && (!ca || c.cause_code === ca));
      const da = url.searchParams.get("cursor") ? lista.findIndex((c) => c.id === url.searchParams.get("cursor")) + 1 : 0;
      const dim = opz.pagina ?? 50;
      const fetta = lista.slice(da, da + dim);
      return json(200, { items: fetta, next_cursor: da + dim < lista.length ? fetta.at(-1)!.id : null, open_count: conflitti.filter((c) => c.state === "aperto").length, as_of: ADESSO });
    }
    if (url.pathname.startsWith(`${radice}/sync-conflicts`)) {
      const daVedere = (opz.telefono ?? []).filter((t) => t.state === "aperto");
      if (r.method === "GET") return json(200, { items: daVedere, open_count: daVedere.length, as_of: ADESSO });
      const t = (opz.telefono ?? []).find((x) => url.pathname.endsWith(`/${x.id}/review`));
      if (!t) return problema(404, "registrazione_non_disponibile");
      if (t.state !== "aperto") return problema(409, "registrazione_gia_controllata");
      Object.assign(t, { state: "controllato", resolution: ((await r.json()) as { resolution: string }).resolution, resolved_at: ADESSO });
      return json(200, t);
    }
    const m = /^\/([^/]+)\/(search-remedies|verify)$/.exec(url.pathname.slice(base.length));
    const c = m ? conflitti.find((x) => x.id === m[1]) : undefined;
    if (!m || !c) return problema(404, "risorsa_non_disponibile");
    if (c.state !== "aperto") return problema(409, "conflitto_chiuso");
    if (m[2] === "search-remedies") return json(200, { conflict_id: c.id, feasibility_state: opz.fattibile ? "fattibile" : c.feasibility_state, reason_codes: opz.fattibile ? [] : c.reason_codes, remedies: opz.rimedi ?? [], as_of: ADESSO });
    const h = r.headers.get("if-match");
    if (h === null) return problema(428, "precondizione_richiesta");
    if (h !== `"${c.version}"`) return problema(412, "versione_diversa");
    if (c.visit_id && !opz.fattibile) return problema(409, "conflitto_non_risolto");
    Object.assign(c, { state: "verificato", resolution_code: "verifica_amministrativa", resolved_at: ADESSO, version: c.version + 1 });
    return json(200, c);
  });
  return { fetchFinto, chiamate, conflitti, base };
}
