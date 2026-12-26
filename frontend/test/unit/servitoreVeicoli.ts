// Server finto dei veicoli (W-VEH-002, rientri W-VEH-007): risponde come il contratto OpenAPI (If-Match = version, 412/428, 409, 422, 403,
// 404) e registra le chiamate. Dati sintetici, nessuna rete.
import { vi } from "vitest";
import type { Conflitto } from "../../src/conflitti/api";
import { json, problema, sedeA, TENANT } from "./servitore";

export const ADESSO = "2026-12-14T09:00:00Z"; // lunedi, 10:00 a Roma
export const V1 = "e0000000-0000-4000-8000-000000000001";
export const V2 = "e0000000-0000-4000-8000-000000000002";
export const F1 = "f0000000-0000-4000-8000-000000000001";
const ATTORE = "22222222-2222-4222-8222-222222222222";

interface Fermo { id: string; vehicle_id: string; reason_code: string; source: "manuale" | "rientro"; starts_at: string; ends_at: string | null; state: string; ended_early: boolean; immobilized: boolean; crew_return_at: string | null; created_by: string; created_at: string }
interface Mezzo { id: string; code: string; plate: string | null; site_id: string; status: "attivo" | "non_attivo"; version: number }

export interface OpzioniVeicoli {
  vuoto?: boolean;
  senzaPermesso?: boolean;
  conflitti?: Conflitto[];
  forza?: Record<string, () => Response>;
}

export function creaServitoreVeicoli(opz: OpzioniVeicoli = {}) {
  const base = `/api/v1/tenants/${TENANT}/sites/${sedeA.id}/vehicles`;
  const veicoli: Mezzo[] = opz.vuoto ? [] : [
    { id: V1, code: "MEZZO-1", plate: "AB123CD", site_id: sedeA.id, status: "attivo", version: 2 },
    { id: V2, code: "MEZZO-2", plate: null, site_id: sedeA.id, status: "non_attivo", version: 1 },
  ];
  const fermi: Fermo[] = opz.vuoto ? [] : [
    { id: F1, vehicle_id: V1, reason_code: "manutenzione", source: "manuale", starts_at: "2026-12-15T07:00:00Z", ends_at: "2026-12-15T11:00:00Z", state: "programmata", ended_early: false, immobilized: false, crew_return_at: null, created_by: ATTORE, created_at: ADESSO },
  ];
  const rientri: { id: string; vehicle_id: string; returned_at: string; recorded_at: string; source: "hub"; recorded_by: string; preparation_minutes: number; preparation: Fermo | null }[] = [];
  const chiamate: { metodo: string; percorso: string; ifMatch: string | null; corpo?: Record<string, unknown>; query: string }[] = [];
  const attivi = (v: Mezzo) => fermi.filter((f) => f.vehicle_id === v.id && f.state !== "annullata");
  const tocca = (f: Fermo, da: number, a: number) => Date.parse(f.starts_at) < a && (f.ends_at === null || da < Date.parse(f.ends_at));
  const adesso = Date.parse(ADESSO);
  const pubblico = (v: Mezzo, da?: number, a?: number) => ({
    ...v,
    available_now: v.status === "attivo" && !attivi(v).some((f) => tocca(f, adesso, adesso + 1)),
    available: da === undefined || a === undefined ? null : v.status === "attivo" && !attivi(v).some((f) => tocca(f, da, a)),
    unavailability: da === undefined || a === undefined ? [] : attivi(v).filter((f) => tocca(f, da, a)),
  });
  const dettaglio = (v: Mezzo) => ({
    ...pubblico(v),
    unavailability: attivi(v).filter((f) => f.ends_at === null || Date.parse(f.ends_at) > adesso),
    events: [{ action: "creato", actor_account_id: ATTORE, created_at: "2026-12-01T09:00:00Z", status_after: "attivo", unavailability_id: null }],
  });
  const versione = (r: Request) => { const h = r.headers.get("if-match"); return h === null ? ("manca" as const) : Number(h.replace(/"/g, "")); };
  let n = 0;

  const fetchFinto = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const r = input instanceof Request ? input : new Request(input, init);
    const url = new URL(r.url);
    const percorso = url.pathname;
    const corpo = ["POST", "PATCH"].includes(r.method) ? ((await r.clone().json().catch(() => undefined)) as Record<string, unknown> | undefined) : undefined;
    chiamate.push({ metodo: r.method, percorso, ifMatch: r.headers.get("if-match"), query: url.search, ...(corpo ? { corpo } : {}) });
    const chiave = `${r.method} ${percorso}`;
    const forzata = opz.forza?.[chiave];
    if (forzata) return forzata();
    // visite colpite da un fermo: i conflitti aperti (qui uno, sul primo veicolo, se chiesto)
    if (percorso.endsWith("/planning/conflicts")) return json(200, { items: opz.conflitti ?? [], next_cursor: null, open_count: opz.conflitti?.length ?? 0, as_of: ADESSO });
    if (!percorso.startsWith(base)) return problema(404, "non_trovato");

    if (chiave === `GET ${base}`) {
      if (opz.senzaPermesso) return problema(403, "permesso_negato");
      const q = url.searchParams;
      const da = q.get("from") ? Date.parse(q.get("from")!) : undefined;
      const a = q.get("to") ? Date.parse(q.get("to")!) : undefined;
      const lista = veicoli.filter((v) => !q.get("status") || v.status === q.get("status"));
      return json(200, { items: lista.map((v) => pubblico(v, da, a)), next_cursor: null, as_of: ADESSO });
    }
    if (chiave === `POST ${base}`) {
      const c = corpo as { code: string; plate?: string | null };
      const targa = c.plate ? c.plate.replace(/[\s.-]/g, "").toUpperCase() : null;
      if (veicoli.some((v) => v.code.toLowerCase() === c.code.toLowerCase())) return problema(409, "codice_veicolo_esistente");
      if (targa && veicoli.some((v) => v.plate === targa)) return problema(409, "targa_esistente");
      n += 1;
      const nuovo: Mezzo = { id: `e0000000-0000-4000-8000-0000000001${n}0`, code: c.code, plate: targa, site_id: sedeA.id, status: "attivo", version: 1 };
      veicoli.push(nuovo);
      return json(201, dettaglio(nuovo));
    }
    const m = /^\/vehicles\/([^/]+)(\/unavailability(?:\/([^/]+)\/end)?|\/returns)?$/.exec(percorso.slice(base.length - "/vehicles".length));
    const v = m ? veicoli.find((x) => x.id === m[1]) : undefined;
    if (!m || !v) return problema(404, "veicolo_non_disponibile");
    if (r.method === "GET" && !m[2]) return json(200, dettaglio(v));
    if (r.method === "PATCH" && !m[2]) {
      const ver = versione(r);
      if (ver === "manca") return problema(428, "if_match_mancante");
      if (ver !== v.version) return problema(412, "versione_diversa");
      const c = corpo as { plate?: string | null; status?: "attivo" | "non_attivo" };
      if ("plate" in c) {
        const targa = c.plate ? c.plate.replace(/[\s.-]/g, "").toUpperCase() : null;
        if (targa && veicoli.some((x) => x !== v && x.plate === targa)) return problema(409, "targa_esistente");
        v.plate = targa;
      }
      if (c.status) v.status = c.status;
      v.version += 1;
      return json(200, dettaglio(v));
    }
    if (m[2] === "/returns" && r.method === "GET") return json(200, { items: rientri.filter((x) => x.vehicle_id === v.id).slice().reverse() });
    if (m[2] === "/returns" && r.method === "POST") {
      const c = (corpo ?? {}) as { returned_at?: string; preparation_minutes?: number };
      const quando = c.returned_at ? Date.parse(c.returned_at) : adesso;
      if (quando > adesso + 300_000 || quando < adesso - 86_400_000) return json(422, { type: "urn:hcm:errore:richiesta_non_valida", title: "Richiesta non valida", status: 422, code: "richiesta_non_valida", field_errors: [{ field: "returned_at", code: "rientro_non_valido" }] });
      const minuti = c.preparation_minutes ?? 15; // parametro della sede nel server finto
      n += 1;
      let prep: Fermo | null = null;
      if (minuti > 0 && quando + minuti * 60_000 > adesso) {
        prep = { id: `f0000000-0000-4000-8000-0000000002${n}0`, vehicle_id: v.id, reason_code: "preparazione", source: "rientro", starts_at: new Date(Math.max(quando, adesso)).toISOString(), ends_at: new Date(quando + minuti * 60_000).toISOString(), state: "in_corso", ended_early: false, immobilized: false, crew_return_at: null, created_by: ATTORE, created_at: ADESSO };
        fermi.push(prep);
      }
      const nuovo = { id: `a0000000-0000-4000-8000-0000000002${n}0`, vehicle_id: v.id, returned_at: new Date(quando).toISOString(), recorded_at: ADESSO, source: "hub" as const, recorded_by: ATTORE, preparation_minutes: minuti, preparation: prep };
      rientri.push(nuovo);
      return json(201, nuovo);
    }
    if (r.method === "POST" && m[2] === "/unavailability") {
      const c = corpo as { reason_code: string; starts_at?: string; ends_at?: string; immobilized?: boolean; crew_return_at?: string };
      if (c.immobilized && !c.crew_return_at) return json(422, { type: "about:blank", title: "x", status: 422, code: "validazione", correlation_id: "c", field_errors: [{ field: "crew_return_at", code: "rientro_squadra_non_valido" }] });
      n += 1;
      const inizio = c.starts_at && Date.parse(c.starts_at) > adesso ? new Date(Date.parse(c.starts_at)).toISOString() : ADESSO;
      const f: Fermo = { id: `f0000000-0000-4000-8000-0000000001${n}0`, vehicle_id: v.id, reason_code: c.reason_code, source: "manuale", starts_at: inizio, ends_at: c.ends_at ? new Date(Date.parse(c.ends_at)).toISOString() : null, state: inizio === ADESSO ? "in_corso" : "programmata", ended_early: false, immobilized: c.immobilized ?? false, crew_return_at: c.crew_return_at ?? null, created_by: ATTORE, created_at: ADESSO };
      fermi.push(f);
      return json(201, f);
    }
    if (r.method === "POST" && m[3]) {
      const f = fermi.find((x) => x.id === m[3] && x.vehicle_id === v.id);
      if (!f) return problema(404, "indisponibilita_non_disponibile");
      if (f.state === "annullata" || f.state === "conclusa") return problema(409, "transizione_non_valida");
      const fine = (corpo as { ends_at?: string } | undefined)?.ends_at;
      if (!fine && f.state === "programmata") f.state = "annullata";
      else { f.ends_at = fine ? new Date(Date.parse(fine)).toISOString() : ADESSO; f.ended_early = true; if (!fine) f.state = "conclusa"; }
      return json(200, f);
    }
    return problema(404, "non_trovato");
  });

  return { fetchFinto, chiamate, veicoli, fermi, rientri };
}
