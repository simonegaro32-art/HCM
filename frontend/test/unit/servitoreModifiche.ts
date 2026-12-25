// Server finto della modifica assistita: anteprima (non applica nulla), conferma con If-Match = digest, ricevuta per chiave,
// motivo, verifica col paziente e cambi di veicolo richiesti come dal server vero. Dati sintetici, nessuna rete.
import { vi } from "vitest";
import type { Anteprima, CorpoAnteprima, CorpoModifica } from "../../src/richieste/modApi";
import type { Cambio } from "../../src/richieste/pianApi";
import { json, problema, sedeA, TENANT } from "./servitore";
import { creaHub, visita, type OpzioniHub } from "./servitoreHub";

import { NOMI, OCC, OPA, OPB, POSTO, VEA, VEB, VIS } from "./datiVisite";
export { NOMI, OCC, OPA, OPB, POSTO, VEA, VEB, VIS };

export const accordo = (over: Partial<Cambio> = {}): Cambio => ({
  occurrence_id: OCC, proposed_start: "2026-12-21T08:00:00Z", proposed_end: "2026-12-21T08:30:00Z", duration_s: 1800, vehicle_id: VEA,
  planned_departure: "2026-12-21T07:40:00Z", planned_return: "2026-12-21T08:50:00Z",
  assignments: [{ occurrence_role_slot_id: POSTO, operator_id: OPA, member_role: "conducente" }], ...over,
});

export interface OpzioniModifiche {
  /** Violazioni per operatore o veicolo scelto. */
  violazioni?: Record<string, string[]>;
  cambioMezzo?: boolean;
  domicilioCambiato?: boolean;
  attrezzature?: string[];
  /** Altre visite dello stesso giro toccate dalla modifica. */
  coinvolte?: string[];
  /** Ora prevista dopo la modifica, se c'e un ritardo gia approvato. */
  prevista?: string;
  /** Giro proposto: le altre visite gia confermate. */
  altreTappe?: Cambio["other_stops"];
  alternative?: Anteprima["alternatives"];
  /** Accordo attuale della visita: una funzione, per simulare un collega che la cambia. */
  attuale?: () => Cambio;
  doppioCambio?: boolean;
  /** Bozze, presenza e lettura della visita (server finto dell'hub). */
  hub?: OpzioniHub;
  forzaConferma?: (() => Response | Promise<Response>)[];
  forzaAnteprima?: (() => Response | Promise<Response>)[];
}

export function creaServitoreModifiche(opz: OpzioniModifiche = {}) {
  const base = `/api/v1/tenants/${TENANT}/sites/${sedeA.id}/planning/manual-previews`;
  const anteprime: CorpoAnteprima[] = [];
  const conferme: { id: string; corpo: CorpoModifica; chiave: string | null; ifMatch: string | null }[] = [];
  const viste = new Map<string, Anteprima>();
  let n = 0;
  const hub = creaHub({ visite: [visita()], ...opz.hub });
  const fetchFinto = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const r = input instanceof Request ? input : new Request(input, init);
    const percorso = new URL(r.url).pathname;
    if (percorso === base) {
      const c = (await r.json()) as CorpoAnteprima;
      anteprime.push(c);
      const forzata = opz.forzaAnteprima?.shift();
      if (forzata) return forzata();
      const visita = !!c.visit_id;
      const ora = opz.attuale?.() ?? accordo();
      const prima = visita ? ora : null;
      const inizio = c.start ? new Date(c.start).toISOString().replace(".000", "") : accordo().proposed_start;
      const durata = c.duration_s ?? 1800;
      const dopo = accordo({ proposed_start: inizio, proposed_end: new Date(Date.parse(inizio) + durata * 1000).toISOString(), duration_s: durata, vehicle_id: c.vehicle_id ?? ora.vehicle_id, assignments: c.assignments ?? ora.assignments, ...(opz.altreTappe ? { other_stops: opz.altreTappe } : {}) });
      const campi: Anteprima["changed_fields"] = !visita ? [] : [
        ...(Date.parse(inizio) !== Date.parse(accordo().proposed_start) ? ["start" as const] : []), ...(durata !== 1800 ? ["duration" as const] : []),
        ...(dopo.vehicle_id !== ora.vehicle_id ? ["vehicle" as const] : []), ...(dopo.assignments[0]!.operator_id !== ora.assignments[0]!.operator_id ? ["operators" as const] : []),
        ...(c.use_current_address ? ["address" as const] : []),
      ];
      const violazioni = [dopo.vehicle_id, ...dopo.assignments.map((a) => a.operator_id)].flatMap((x) => opz.violazioni?.[x] ?? []);
      const ok = violazioni.length === 0 && (!visita || campi.length > 0);
      n += 1;
      const a: Anteprima = {
        id: ok ? `d2000000-0000-4000-8000-${String(n).padStart(12, "0")}` : null, digest: ok ? String(n).padStart(64, "0") : null, expires_at: ok ? "2026-12-14T09:15:00Z" : null,
        visit_id: c.visit_id ?? null, occurrence_id: OCC, request_id: "e0000000-0000-4000-8000-000000000002", window_start: "2026-12-21T07:00:00Z", window_end: "2026-12-21T11:00:00Z",
        feasible: violazioni.length === 0, violations: violazioni, current: prima, proposed: dopo, expected_start: opz.prevista ?? null, address_changed: opz.domicilioCambiato ?? false, changed_fields: campi,
        patient_verification_required: !visita || campi.some((x) => ["start", "duration", "address"].includes(x)), missing_equipment: opz.attrezzature ?? [],
        vehicle_changes: opz.cambioMezzo && dopo.vehicle_id === VEB ? [{ operator_id: OPA, other_vehicle_id: VEA, other_departure: "2026-12-21T10:00:00Z", other_return: "2026-12-21T11:00:00Z" }, ...(opz.doppioCambio ? [{ operator_id: OPA, other_vehicle_id: VEA, other_departure: "2026-12-21T06:00:00Z", other_return: "2026-12-21T07:00:00Z" }] : [])] : [],
        alternatives: violazioni.length ? (opz.alternative ?? []) : [], compatible_vehicle_ids: [VEA, VEB], compatible_operators: [{ occurrence_role_slot_id: POSTO, operator_ids: [OPA, OPB] }], driver_ids: [OPA, OPB], affected_visit_ids: opz.coinvolte ?? [], as_of: "2026-12-14T09:00:00Z",
      };
      if (a.id) viste.set(a.id, a);
      return json(200, a);
    }
    const m = new RegExp(`^${base}/([^/]+)/confirm$`).exec(percorso);
    const dellHub = m ? undefined : await hub.risposta(r);
    if (dellHub) return dellHub;
    if (!m) return json(200, percorso.includes("/equipment") ? { items: [] } : { items: [], next_cursor: null });
    const corpo = (await r.json()) as CorpoModifica;
    conferme.push({ id: m[1]!, corpo, chiave: r.headers.get("idempotency-key"), ifMatch: r.headers.get("if-match") });
    const forzata = opz.forzaConferma?.shift();
    if (forzata) return forzata();
    const a = viste.get(m[1]!);
    if (!a) return problema(404, "anteprima_non_disponibile");
    if (r.headers.get("if-match") !== `"${a.digest}"`) return problema(412, "digest_diverso");
    if (a.visit_id && !corpo.reason_code) return problema(422, "motivo_mancante");
    if (a.patient_verification_required !== !!corpo.patient_verification) return problema(422, "verifica_paziente_mancante");
    if (a.vehicle_changes.some((c) => !corpo.approved_vehicle_changes?.some((x) => x.operator_id === c.operator_id && x.other_vehicle_id === c.other_vehicle_id))) return problema(409, "cambio_mezzo_da_approvare");
    return json(200, { preview_id: a.id, visit_id: a.visit_id ?? VIS, occurrence_id: OCC, schedule_revision_id: "f1000000-0000-4000-8000-000000000001", revision_no: 7, revalidated: false });
  });
  return { fetchFinto, anteprime, conferme, base };
}
