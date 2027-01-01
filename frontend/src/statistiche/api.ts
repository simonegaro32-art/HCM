// Statistiche della Direzione (W-REP-001, W-REP-002; HCM-08 API-015). Tipi solo dal contratto OpenAPI: nomi, definizioni e numeri li dà
// il server; qui si scelgono periodo e sedi e si scrivono i valori. Un dato che manca si dice a parole, mai con uno zero.
import type { components } from "@hcm/api-types";
import type { Client } from "../api/client";
import { prova, type Problema } from "../operatori/api";

type S = components["schemas"];
export type Registro = S["RepRegistro"];
export type Definizione = S["RepDefinizione"];
export type Domanda = S["RepDomanda"];
export type EsitoStatistiche = S["RepEsito"];
export type Misura = S["RepMisura"];
export type Gruppo = Definizione["group"];

const dove = (tenantId: string) => ({ tenant_id: tenantId });
export const leggiRegistro = (client: Client, tenantId: string, segnale?: AbortSignal) =>
  prova<Registro>(() => client.GET("/api/v1/tenants/{tenant_id}/reporting/metrics", { params: { path: dove(tenantId) }, ...(segnale ? { signal: segnale } : {}) }));
export const calcola = (client: Client, tenantId: string, corpo: Domanda, segnale?: AbortSignal) =>
  prova<EsitoStatistiche>(() => client.POST("/api/v1/tenants/{tenant_id}/reporting/queries", { params: { path: dove(tenantId) }, body: corpo, ...(segnale ? { signal: segnale } : {}) }));

// --- Periodi: giorni di calendario AAAA-MM-GG, senza ore né fusi ------------------------------------------------------------

export type Periodo = "mese_scorso" | "questo_mese" | "ultimi_7" | "date";
export const PERIODI: { valore: Periodo; testo: string }[] = [
  { valore: "mese_scorso", testo: "Mese scorso" }, { valore: "questo_mese", testo: "Questo mese" }, { valore: "ultimi_7", testo: "Ultimi 7 giorni, oggi escluso" }, { valore: "date", testo: "Scegli le date" },
];
const giorno = (d: Date) => d.toISOString().slice(0, 10);
const utc = (iso: string) => new Date(`${iso}T00:00:00Z`);
/** Una data che non si legge (il campo accetta anni di sei cifre) resta com'è: la ferma `controllaDate`. */
export const piuGiorni = (iso: string, n: number) => { const t = utc(iso).getTime() + n * 86_400_000; return Number.isNaN(t) ? iso : giorno(new Date(t)); };
const primoDelMese = (iso: string, mesi: number) => { const d = utc(iso); return giorno(new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + mesi, 1))); };
/** Oggi nel calendario della sede, non in quello del computer. */
export const oggiIn = (fuso: string, adesso = new Date()) => new Intl.DateTimeFormat("en-CA", { timeZone: fuso, year: "numeric", month: "2-digit", day: "2-digit" }).format(adesso);

/** Primo e ultimo giorno, tutti e due compresi. */
export function giorniDi(p: Exclude<Periodo, "date">, oggi: string): { da: string; a: string } {
  if (p === "mese_scorso") return { da: primoDelMese(oggi, -1), a: piuGiorni(primoDelMese(oggi, 0), -1) };
  if (p === "questo_mese") return { da: primoDelMese(oggi, 0), a: piuGiorni(primoDelMese(oggi, 1), -1) };
  return { da: piuGiorni(oggi, -7), a: piuGiorni(oggi, -1) };
}
export function controllaDate(da: string, a: string, massimo: number): string | undefined {
  if (!da || !a) return "Errore: scegli il primo e l'ultimo giorno.";
  if (![da, a].every((g) => /^2[01]\d\d-/.test(g))) return "Errore: controlla l'anno delle date.";
  if (a < da) return "Errore: l'ultimo giorno viene prima del primo.";
  if ((utc(a).getTime() - utc(da).getTime()) / 86_400_000 + 1 > massimo) return `Errore: il periodo può durare al massimo ${massimo} giorni.`;
  return undefined;
}
export const data = (iso: string) => iso.split("-").reverse().join("/");

// --- Testi ------------------------------------------------------------------------------------------------------------------

export const GRUPPI: { gruppo: Gruppo; titolo: string }[] = [
  { gruppo: "domanda", titolo: "Richieste e prestazioni" }, { gruppo: "esiti", titolo: "Come sono andate le visite" }, { gruppo: "puntualita", titolo: "Puntualità" }, { gruppo: "durata", titolo: "Durata" },
  { gruppo: "attesa", titolo: "Attesa" }, { gruppo: "urgenze", titolo: "Urgenze" }, { gruppo: "continuita", titolo: "Continuità" },
];
const MISURA: Record<string, string> = {
  "KPI-VIS-14 rate": "Visite in ritardo, in percentuale", "KPI-VIS-15 mean": "Anticipo medio", "KPI-VIS-20 count": "Urgenze richieste", "KPI-VIS-20 satisfied": "Urgenze completate", "KPI-VIS-20 rate": "Urgenze completate, in percentuale",
};
/** Nome della riga: quello del registro, salvo gli indicatori che danno più numeri. */
export const nomeRiga = (m: Misura, d: Definizione) => MISURA[`${m.metric_key} ${m.measure}`] ?? d.label;
/** Di che cosa sono fatti i rapporti: «60 su 80 prestazioni». */
const BASE: Record<string, [una: string, tante: string]> = {
  "KPI-VIS-10": ["prestazione", "prestazioni"], "KPI-VIS-11": ["prestazione", "prestazioni"], "KPI-VIS-18": ["prestazione completata", "prestazioni completate"], "KPI-VIS-20": ["urgenza", "urgenze"], "KPI-VIS-21": ["urgenza completata", "urgenze completate"],
  "KPI-VIS-09": ["visita chiusa", "visite chiuse"], "KPI-VIS-16": ["visita completata", "visite completate"], "KPI-VIS-17": ["visita completata", "visite completate"], "KPI-VIS-22": ["visita confrontabile", "visite confrontabili"],
};
const n = (x: number, cifre = 0) => x.toLocaleString("it-IT", { maximumFractionDigits: cifre, minimumFractionDigits: cifre, useGrouping: true });
const UNITA: Record<Misura["unit"], string> = { richieste: "", prestazioni: "", visite: "", percento: "%", minuti: " min", ore: " ore" };
export const valore = (m: Misura) => (m.value === null ? "Non calcolabile" : m.measure === "count" || m.measure === "satisfied" ? n(m.value) : `${n(m.value, 1)}${UNITA[m.unit]}`);

/** Accanto al numero: su quanti fatti è calcolato, o perché manca. */
export function suCheCosa(m: Misura): string {
  const q = m.quality;
  const [una, tante] = BASE[m.metric_key] ?? ["visita cominciata", "visite cominciate"];
  const fatti = (x: number) => `${n(x)} ${x === 1 ? una : tante}`;
  if (q.reason === "filter_not_supported") return "Riguarda solo le urgenze: togli il filtro «Ordinaria»";
  if (q.reason === "zero_denominator") return `Nessuna ${una} nel periodo`;
  const mancano = (q.expected_count ?? 0) - (q.valid_count ?? 0);
  const resta = q.reason === "pending_outcome" ? `${n(mancano)} ${mancano === 1 ? "visita non ha" : "visite non hanno"} ancora un esito` : `${n(mancano)} non si possono confrontare`;
  if (q.status === "unavailable" && q.reason === "pending_outcome") return `Dati insufficienti: ${resta}`;
  if (q.status === "unavailable") return `Dati insufficienti: nessuna delle ${n(q.expected_count ?? 0)} visite si può confrontare`;
  if (m.denominator === null || m.numerator === null) return "";
  const base = m.unit === "percento" ? `${n(m.numerator)} su ${fatti(m.denominator)}` : `Media su ${fatti(m.denominator)}`;
  return q.status === "partial" ? `${base}. Dato parziale: ${resta}` : base;
}

export const ESITI: Record<NonNullable<EsitoStatistiche["reasons"]>[number]["outcome"], string> = { annullata: "Annullata", interrotta: "Interrotta", non_eseguita: "Non eseguita" };
export const STATO_PERIODO: Record<EsitoStatistiche["period_state"], string | undefined> = {
  concluso: undefined,
  in_corso: "Attenzione: il periodo non è ancora finito, quindi i numeri cambieranno. Non confrontarlo con un periodo intero.",
  futuro: "Attenzione: il periodo non è ancora cominciato. Si vedono solo le visite e le prestazioni già previste.",
};

export function testoErroreStatistiche(p: Problema): string {
  if (p.code === "statistiche_troppo_lente") return "Errore: il calcolo richiede troppo tempo. Scegli un periodo più breve o meno sedi.";
  if (p.code === "statistiche_occupate") return "Errore: un'altra statistica è in corso. Riprova tra poco.";
  if (p.stato === 403) return "Errore: le statistiche le vede solo la Direzione.";
  if (p.stato === 404) return "Errore: una delle sedi o la prestazione scelta non è più disponibile. Ricarica la pagina.";
  if (p.stato === 422) return "Errore: periodo o filtri non validi. Controllali e riprova.";
  return "Errore: il calcolo non è riuscito. Riprova tra poco.";
}
