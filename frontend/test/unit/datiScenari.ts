// Due scenari di prova: il primo cambia solo la squadra, il secondo sposta una visita (serve il paziente), chiede un cambio di
// mezzo e ne lascia una irrisolta. Senza vitest: li usano anche le prove nel browser. Dati sintetici.
import type { components } from "@hcm/api-types";
import type { Ricerca } from "../../src/scenari/api";
import { OPA, OPB, POSTO, VEA, VEB, VIS } from "./datiVisite";
import { visita, type Visita } from "./servitoreHub";

type S = components["schemas"];
export const V2 = "f2000000-0000-4000-8000-000000000002";
export const V3 = "f2000000-0000-4000-8000-000000000003";
export const O1 = "f0000000-0000-4000-8000-000000000001";
export const O2 = "f0000000-0000-4000-8000-000000000002";
export const RICERCA = "ac000000-0000-4000-8000-000000000001";
export const TS = "2026-12-14T09:00:00Z";
export const SC1 = "ad000000-0000-4000-8000-000000000001";
export const SC2 = "ad000000-0000-4000-8000-000000000002";

const cambio = (occ: string, inizio: string, operatore: string, veicolo: string): S["PianCambio"] => ({
  occurrence_id: occ, proposed_start: inizio, proposed_end: new Date(Date.parse(inizio) + 1_800_000).toISOString(), duration_s: 1800, vehicle_id: veicolo, planned_departure: "2026-12-21T07:40:00Z", planned_return: "2026-12-21T11:00:00Z",
  assignments: [{ occurrence_role_slot_id: POSTO, operator_id: operatore, member_role: "conducente" }],
});
const una = (over: Partial<S["SceCambio"]>): S["SceCambio"] => ({
  visit_id: VIS, change: cambio(O1, "2026-12-21T08:00:00Z", OPB, VEA), previous_start: "2026-12-21T08:00:00Z", previous_vehicle_id: VEA, previous_operator_ids: [OPA],
  start_changed: false, vehicle_changed: false, operators_changed: true, patient_verification_required: false, ...over,
});
export const ricerca = (over: Partial<Ricerca> = {}): Ricerca => ({
  id: RICERCA, source: "richiesta", reference_at: TS, result_class: "FEASIBLE", diagnostic_codes: [],
  affected: [{ visit_id: VIS, reason_codes: ["fuori_turno"] }, { visit_id: V2, reason_codes: ["fuori_turno"] }],
  scenarios: [
    {
      id: SC1, rank: 1, state: "disponibile", digest: "d1", expires_at: "2026-12-14T09:15:00Z", unresolved: [], affected_visit_ids: [V3], vehicle_changes: [],
      changes: [una({}), una({ visit_id: V2, change: cambio(O2, "2026-12-21T10:00:00Z", OPB, VEA), previous_start: "2026-12-21T10:00:00Z" })],
    },
    {
      id: SC2, rank: 2, state: "disponibile", digest: "d2", expires_at: "2026-12-14T09:15:00Z", affected_visit_ids: [], unresolved: [{ visit_id: V2, reason_codes: ["qualifica_mancante"] }],
      vehicle_changes: [{ occurrence_id: O1, operator_id: OPB, other_vehicle_id: VEB, other_departure: "2026-12-21T11:30:00Z", other_return: "2026-12-21T12:30:00Z" }],
      changes: [una({ change: cambio(O1, "2026-12-21T09:15:00Z", OPB, VEB), start_changed: true, vehicle_changed: true, patient_verification_required: true })],
    },
  ],
  ...over,
});
export const VISITE: Visita[] = [
  visita({ feasibility_state: "non_fattibile", feasibility_reasons: ["fuori_turno"] }),
  visita({ id: V2, occurrence_id: O2, patient_name: "Marco Verdi", agreed_start: "2026-12-21T10:00:00Z" }),
];
