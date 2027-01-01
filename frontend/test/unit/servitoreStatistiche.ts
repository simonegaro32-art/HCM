// Server finto delle statistiche: registro e risposta nella forma del contratto, con i casi che l'hub deve saper dire.
import type { components } from "@hcm/api-types";
import { json, TENANT } from "./servitore";

type S = components["schemas"];
type Esito = S["RepEsito"];
export const SEDI_STAT = [{ id: "aaaaaaaa-0000-4000-8000-000000000001", name: "Sede A" }, { id: "aaaaaaaa-0000-4000-8000-000000000002", name: "Sede B" }];

const voce = (metric_key: string, group: S["RepDefinizione"]["group"], label: string): S["RepDefinizione"] => ({
  metric_key, group, label, version: "1.0.0", definition: `Definizione di ${label}.`, cohort: "appuntamento", basis: "actual", filters: ["service_id", "priority", "kind"],
});
export const REGISTRO_STAT: S["RepRegistro"] = {
  version: "1.0.0", max_days: 366, sites: SEDI_STAT,
  items: [voce("KPI-VIS-04", "esiti", "Visite completate"), voce("KPI-VIS-09", "esiti", "Completate fra quelle chiuse"), voce("KPI-VIS-13", "puntualita", "Ritardo medio all'inizio"), voce("KPI-VIS-16", "durata", "Durata media"), voce("KPI-VIS-20", "urgenze", "Urgenze richieste e completate"), voce("KPI-VIS-22", "continuita", "Stesso operatore della volta prima")],
};
const misura = (metric_key: string, measure: S["RepMisura"]["measure"], unit: S["RepMisura"]["unit"], value: number | null, numerator: number | null, denominator: number | null, quality: S["RepQualita"]): S["RepMisura"] =>
  ({ metric_key, measure, unit, value, numerator, denominator, quality });
export const esitoStat = (sopra: Partial<Esito> = {}): Esito => ({
  period_start: "2026-12-01", period_end: "2027-01-01", period_state: "concluso", data_as_of: "2027-01-01T09:30:00Z", metric_version: "1.0.0", sites: SEDI_STAT, filters: {},
  results: [
    misura("KPI-VIS-04", "count", "visite", 1095, 1095, null, { status: "complete" }),
    misura("KPI-VIS-09", "rate", "percento", 86.36363636, 95, 110, { status: "partial", reason: "pending_outcome", valid_count: 110, expected_count: 111 }),
    misura("KPI-VIS-13", "mean", "minuti", null, null, 0, { status: "not_applicable", reason: "zero_denominator", valid_count: 0, expected_count: 0 }),
    misura("KPI-VIS-16", "mean", "minuti", 31.25, 125, 4, { status: "partial", reason: "pending_outcome", valid_count: 4, expected_count: 6 }),
    misura("KPI-VIS-20", "count", "prestazioni", null, null, null, { status: "not_applicable", reason: "filter_not_supported" }),
    misura("KPI-VIS-22", "rate", "percento", 75, 3, 4, { status: "partial", reason: "insufficient_coverage", valid_count: 4, expected_count: 6 }),
  ],
  reasons: [{ outcome: "annullata", reason_code: "richiesta_paziente", count: 2, share: 66.666 }, { outcome: "annullata", reason_code: "ricorrenza_modificata", count: 1, share: 33.333 }, { outcome: "non_eseguita", reason_code: "paziente_assente", count: 1, share: 100 }],
  ...sopra,
});

export function creaServitoreStatistiche(risposte: { registro?: () => Response; calcolo?: (corpo: S["RepDomanda"]) => Response | Promise<Response>; prestazioni?: () => Response } = {}) {
  const base = `/api/v1/tenants/${TENANT}`;
  const domande: S["RepDomanda"][] = [];
  async function gestisci(r: Request): Promise<Response | undefined> {
    const percorso = new URL(r.url).pathname;
    if (r.method === "GET" && percorso === `${base}/reporting/metrics`) return risposte.registro?.() ?? json(200, REGISTRO_STAT);
    if (r.method === "GET" && percorso === `${base}/services`) return risposte.prestazioni?.() ?? json(200, { items: [{ id: "bbbbbbbb-0000-4000-8000-000000000001", code: "MED", name: "Medicazione", status: "attivo", version: 1 }] });
    if (r.method === "POST" && percorso === `${base}/reporting/queries`) {
      const corpo = (await r.clone().json()) as S["RepDomanda"];
      domande.push(corpo);
      return risposte.calcolo?.(corpo) ?? json(200, esitoStat());
    }
    return undefined;
  }
  return { gestisci, domande };
}
