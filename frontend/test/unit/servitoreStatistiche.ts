// Server finto delle statistiche: registro e risposta nella forma del contratto, con i casi che l'hub deve saper dire.
import type { components } from "@hcm/api-types";
import { json, TENANT } from "./servitore";

type S = components["schemas"];
type Esito = S["RepEsito"];
export const SEDI_STAT = [{ id: "aaaaaaaa-0000-4000-8000-000000000001", name: "Sede A" }, { id: "aaaaaaaa-0000-4000-8000-000000000002", name: "Sede B" }];

const voce = (metric_key: string, group: S["RepDefinizione"]["group"], label: string): S["RepDefinizione"] => ({
  metric_key, group, label, version: "1.0.0", definition: `Definizione di ${label}.`, cohort: "appuntamento", basis: "actual", filters: group === "operatori" || group === "mezzi" || group === "viaggi" || group === "costi" ? [] : ["service_id", "priority", "kind"],
  comparable: !["KPI-ECO-09", "KPI-RIS-06", "KPI-RIS-08", "KPI-RIS-09"].includes(metric_key),
  forward_measures: metric_key === "KPI-RIS-07" ? ["planned"] : metric_key === "KPI-ECO-07" ? ["total"] : [],
});
export const REGISTRO_STAT: S["RepRegistro"] = {
  version: "1.0.0", max_days: 366, max_parts: 31, sites: SEDI_STAT,
  items: [voce("KPI-VIS-04", "esiti", "Visite completate"), voce("KPI-VIS-09", "esiti", "Completate fra quelle chiuse"), voce("KPI-VIS-13", "puntualita", "Ritardo medio all'inizio"), voce("KPI-VIS-16", "durata", "Durata media"), voce("KPI-VIS-20", "urgenze", "Urgenze richieste e completate"), voce("KPI-VIS-22", "continuita", "Stesso operatore della volta prima"),
    voce("KPI-ECO-07", "costi", "Costo diretto stimato"), voce("KPI-ECO-02", "costi", "Costo delle visite"), voce("KPI-LOG-10", "margini", "Costo logistico medio"), voce("KPI-ECO-11", "margini", "Margine diretto stimato"), voce("KPI-ECO-12", "margini", "Margine in percentuale"), voce("KPI-ECO-09", "margini", "Per prestazione"),
    voce("KPI-RIS-05", "operatori", "Uso delle ore lavorabili"), voce("KPI-RIS-06", "operatori", "Ore impegnate effettive"), voce("KPI-RIS-07", "operatori", "Ore di visita"), voce("KPI-RIS-08", "operatori", "Per qualifica"), voce("KPI-RIS-09", "mezzi", "Mezzi disponibili"), voce("KPI-RIS-11", "mezzi", "Uso dei mezzi"), voce("KPI-RIS-13", "operatori", "Impegni fuori disponibilità"), voce("KPI-LOG-01", "viaggi", "Chilometri")],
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
    misura("KPI-RIS-05", "planned_rate", "percento", 61.538, 4, 6.5, { status: "complete" }),
    misura("KPI-RIS-13", "people", "ore_persona", 1, 1, null, { status: "complete" }),
    misura("KPI-RIS-07", "actual", "ore_persona", 1, 1, null, { status: "partial", reason: "insufficient_coverage", valid_count: 3, expected_count: 5 }),
    misura("KPI-RIS-06", "actual", "ore_persona", null, null, null, { status: "unavailable", reason: "not_measured" }),
    misura("KPI-RIS-11", "count", "mezzi", 2, 2, null, { status: "complete" }),
    misura("KPI-RIS-13", "vehicles", "ore_mezzo", 0, 0, null, { status: "complete" }),
    misura("KPI-RIS-09", "count", "mezzi", null, null, null, { status: "unavailable", reason: "missing_data" }),
    misura("KPI-LOG-01", "planned", "km", 1234.56, 1234.56, null, { status: "partial", reason: "missing_data", valid_count: 8, expected_count: 10 }),
    misura("KPI-LOG-01", "actual", "km", null, null, null, { status: "unavailable", reason: "not_measured" }),
    misura("KPI-ECO-07", "total", "euro", 1249.8, 1249.8, null, { status: "partial", reason: "missing_rate", valid_count: 3, expected_count: 10 }),
    misura("KPI-ECO-02", "total", "euro", 0, 0, null, { status: "complete", valid_count: 0, expected_count: 0 }),
    misura("KPI-LOG-10", "mean", "euro_visita", 9.9, 19.8, 2, { status: "complete", valid_count: 2, expected_count: 2 }),
    misura("KPI-ECO-11", "total", "euro", -8.456, -8.456, null, { status: "partial", reason: "missing_rate", valid_count: 1, expected_count: 2 }),
    misura("KPI-ECO-12", "rate", "percento", null, null, 0, { status: "not_applicable", reason: "zero_denominator" }),
  ],
  services: [
    { name: "Medicazione", completed: 2, cost: 33.2, mean_cost: 16.6, cost_count: 2, revenue: 25, revenue_count: 1, margin: 8.4, margin_rate: 33.6, margin_count: 1, unproductive: 0, unproductive_cost: null, unproductive_count: 0 },
    { name: "Prelievo", completed: 1, cost: null, mean_cost: null, cost_count: 0, revenue: null, revenue_count: 0, margin: null, margin_rate: null, margin_count: 0, unproductive: 2, unproductive_cost: 12, unproductive_count: 1 },
  ],
  missing_rates: [{ kind: "chilometro", name: null }, { kind: "orario_qualifica", name: "OSS" }, { kind: "ricavo_prestazione", name: "Prelievo" }],
  qualifications: [
    { name: "OSS", people: 3, available_hours: 120, saturation: 45.25, planned_service_hours: 30, actual_service_hours: 12.5, actual_quality: { status: "partial", reason: "insufficient_coverage", valid_count: 20, expected_count: 24 }, hidden: [] },
    { name: "Fisioterapista", people: 1, available_hours: null, saturation: null, planned_service_hours: 0, actual_service_hours: null, actual_quality: { status: "unavailable", reason: "insufficient_coverage", valid_count: 0, expected_count: 2 }, hidden: ["available_hours", "saturation"] },
  ],
  reasons: [{ outcome: "annullata", reason_code: "richiesta_paziente", count: 2, share: 66.666 }, { outcome: "annullata", reason_code: "ricorrenza_modificata", count: 1, share: 33.333 }, { outcome: "non_eseguita", reason_code: "paziente_assente", count: 1, share: 100 }],
  parts: null,
  ...sopra,
});

export const PANNELLI_STAT = ["domanda", "esiti", "puntualita", "durata", "attesa", "urgenze", "continuita", "operatori", "mezzi", "viaggi", "costi", "margini", "motivi"] as const;
export const disposizioneStat = (sopra: Partial<S["RepDisposizioneUscita"]> = {}): S["RepDisposizioneUscita"] => ({ panels: PANNELLI_STAT.map((panel) => ({ panel, visible: true })), views: [], version: 0, ...sopra });

const revisione = (id: string, value: string | null, effective_from: string, sopra: Partial<S["TarRevisione"]> = {}): S["TarRevisione"] => ({ id, value, effective_from, correction_reason: null, created_at: "2026-12-01T09:00:00Z", superseded_at: null, ...sopra });
const Q = "cccccccc-0000-4000-8000-00000000000";
export const TARIFFE: S["TarElenco"] = {
  today: "2027-01-02", currency: "EUR",
  items: [
    { kind: "orario_qualifica", target_id: `${Q}1`, name: "OSS", active: true, revisions: [revisione("r3", "24.0000", "2027-02-01"), revisione("r2", "20.5000", "2026-12-01", { correction_reason: "valore_sbagliato" }), revisione("r1", "99.0000", "2026-12-01", { superseded_at: "2026-12-02T09:00:00Z" })] },
    { kind: "orario_qualifica", target_id: `${Q}2`, name: "Infermiere", active: true, revisions: [] },
    { kind: "chilometro", target_id: null, name: null, active: true, revisions: [revisione("k1", "0.4250", "2027-01-02")] },
    { kind: "ricavo_prestazione", target_id: `${Q}3`, name: "Medicazione", active: true, revisions: [revisione("m1", null, "2026-12-01")] },
    { kind: "orario_operatore", target_id: `${Q}4`, name: "Rossi Anna (OP1)", active: true, revisions: [] },
  ],
};

export function creaServitoreStatistiche(risposte: { registro?: () => Response; calcolo?: (corpo: S["RepDomanda"]) => Response | Promise<Response>; prestazioni?: () => Response; disposizione?: () => Response; scriviDisposizione?: (corpo: S["RepDisposizione"], versione: string | null) => Response; tariffe?: () => Response; salva?: (corpo: S["TarNuova"]) => Response } = {}) {
  const base = `/api/v1/tenants/${TENANT}`;
  const domande: S["RepDomanda"][] = [];
  const tariffe: S["TarNuova"][] = [];
  const scritture: { corpo: S["RepDisposizione"]; versione: string | null }[] = [];
  async function gestisci(r: Request): Promise<Response | undefined> {
    const percorso = new URL(r.url).pathname;
    if (r.method === "GET" && percorso === `${base}/reporting/metrics`) return risposte.registro?.() ?? json(200, REGISTRO_STAT);
    if (r.method === "GET" && percorso === `${base}/services`) return risposte.prestazioni?.() ?? json(200, { items: [{ id: "bbbbbbbb-0000-4000-8000-000000000001", code: "MED", name: "Medicazione", status: "attivo", version: 1 }] });
    if (r.method === "POST" && percorso === `${base}/reporting/queries`) {
      const corpo = (await r.clone().json()) as S["RepDomanda"];
      domande.push(corpo);
      return risposte.calcolo?.(corpo) ?? json(200, esitoStat());
    }
    if (r.method === "GET" && percorso === `${base}/reporting/dashboard-preference`) return risposte.disposizione?.() ?? json(200, disposizioneStat());
    if (r.method === "PUT" && percorso === `${base}/reporting/dashboard-preference`) {
      const corpo = (await r.clone().json()) as S["RepDisposizione"], versione = r.headers.get("if-match");
      scritture.push({ corpo, versione });
      return risposte.scriviDisposizione?.(corpo, versione) ?? json(200, { ...corpo, version: Number(versione?.replaceAll('"', "")) + 1 });
    }
    if (r.method === "GET" && percorso === `${base}/reporting/rates`) return risposte.tariffe?.() ?? json(200, TARIFFE);
    if (r.method === "POST" && percorso === `${base}/reporting/rates`) {
      const corpo = (await r.clone().json()) as S["TarNuova"];
      tariffe.push(corpo);
      const voce = TARIFFE.items.find((v) => v.kind === corpo.kind && v.target_id === (corpo.target_id ?? null));
      return risposte.salva?.(corpo) ?? json(201, { ...voce, revisions: [revisione("r9", String(corpo.value), corpo.effective_from), ...(voce?.revisions ?? [])] });
    }
    return undefined;
  }
  return { gestisci, domande, tariffe, scritture };
}
