// Le scelte della pagina «Statistiche» (W-REP-001, W-REP-006; DEC-202…204): che cosa vedere, periodo, sedi e filtri. Una vista salvata è
// questo insieme con un nome: mai i numeri. Solo date di calendario, senza ore né fusi.
import type { components } from "@hcm/api-types";
import type { Client } from "../api/client";
import { ifMatch, prova } from "../operatori/api";
import { controllaDate, giorniDi, GRUPPI, oggiIn, piuGiorni, type Definizione, type Domanda, type Gruppo, type Periodo, type Registro } from "./api";

type S = components["schemas"];
export type Disposizione = S["RepDisposizioneUscita"];
export type Vista = Disposizione["views"][number];
export type Pannello = Disposizione["panels"][number];
export type Mostra = Vista["show"];
export type Confronta = NonNullable<Vista["compare"]>;
export type Passo = NonNullable<Vista["step"]>;

const PREFERENZA = "/api/v1/tenants/{tenant_id}/reporting/dashboard-preference";
export const leggiDisposizione = (client: Client, tenantId: string, segnale?: AbortSignal) =>
  prova<Disposizione>(() => client.GET(PREFERENZA, { params: { path: { tenant_id: tenantId } }, ...(segnale ? { signal: segnale } : {}) }));
export const salvaDisposizione = (client: Client, tenantId: string, versione: number, corpo: { panels: Pannello[]; views: Vista[] }) =>
  prova<Disposizione>(() => client.PUT(PREFERENZA, { params: { path: { tenant_id: tenantId }, header: { "if-match": ifMatch(versione) } }, body: corpo }));

export const MOSTRA: { valore: Mostra; testo: string }[] = [
  { valore: "numeri", testo: "I numeri del periodo" }, { valore: "periodo", testo: "Confronto con un altro periodo" }, { valore: "sedi", testo: "Confronto fra le sedi" }, { valore: "andamento", testo: "Andamento nel tempo" },
];
export const CONFRONTA: { valore: Confronta; testo: string }[] = [
  { valore: "precedente", testo: "Il periodo prima" }, { valore: "anno_prima", testo: "Lo stesso periodo dell'anno prima" }, { valore: "date", testo: "Scegli le date" },
];
export const PASSI: { valore: Passo; testo: string }[] = [{ valore: "giorno", testo: "Ogni giorno" }, { valore: "settimana", testo: "Ogni settimana" }, { valore: "mese", testo: "Ogni mese" }];

/** Le date sono comprese tutte e due, come le scrive chi usa la pagina; `sedi` nullo = tutte. */
export interface Scelte {
  mostra: Mostra; periodo: Periodo; da: string; a: string; confronta: Confronta; altroDa: string; altroA: string; passo: Passo; indicatore: string;
  sedi: string[] | null; prestazione: string; priorita: string; tipo: string;
}
export const PARTENZA: Scelte = {
  mostra: "numeri", periodo: "mese_scorso", da: "", a: "", confronta: "precedente", altroDa: "", altroA: "", passo: "mese", indicatore: "", sedi: null, prestazione: "", priorita: "", tipo: "",
};

const meseIntero = (da: string, dopo: string) => da.endsWith("-01") && dopo.endsWith("-01");
/** Stesso giorno, `n` mesi prima; se quel mese è più corto, il suo ultimo giorno. */
function mesiPrima(iso: string, n: number): string {
  const [anno = 0, mese = 1, giorno = 1] = iso.split("-").map(Number);
  const ultimo = new Date(Date.UTC(anno, mese - n, 0)).getUTCDate();
  return new Date(Date.UTC(anno, mese - 1 - n, Math.min(giorno, ultimo))).toISOString().slice(0, 10);
}
export const quantiGiorni = (da: string, dopo: string) => Math.round((Date.parse(dopo) - Date.parse(da)) / 86_400_000);

/** Il passo più fine che sta nel grafico: al massimo 31 punti, come il server. */
export const passoPer = (da: string, dopo: string): Passo => { const g = quantiGiorni(da, dopo); return g <= 31 ? "giorno" : g <= 30 * 7 ? "settimana" : "mese"; };

/** L'altro periodo, con la fine esclusa. Prima di un mese intero viene il mese intero prima; prima di dieci giorni, i dieci giorni prima. */
export function altroPeriodo(da: string, dopo: string, come: Exclude<Confronta, "date">): { period_start: string; period_end: string } {
  if (come === "anno_prima") {
    // si sposta l'ultimo giorno compreso, così il 28 febbraio resta dentro; un periodo che arriva a fine mese resta a fine mese
    return { period_start: mesiPrima(da, 12), period_end: dopo.endsWith("-01") ? mesiPrima(dopo, 12) : piuGiorni(mesiPrima(piuGiorni(dopo, -1), 12), 1) };
  }
  if (!meseIntero(da, dopo)) return { period_start: piuGiorni(da, -quantiGiorni(da, dopo)), period_end: da };
  const mesi = (Number(dopo.slice(0, 4)) - Number(da.slice(0, 4))) * 12 + Number(dopo.slice(5, 7)) - Number(da.slice(5, 7));
  return { period_start: mesiPrima(da, mesi), period_end: da };
}

export const giorniScelti = (s: Scelte, fuso: string) => (s.periodo === "date" ? { da: s.da, a: s.a } : giorniDi(s.periodo, oggiIn(fuso)));

/** Gli indicatori dei gruppi che si vedono; nullo = tutti. Le ore con il mezzo fermo stanno fra i mezzi ma vengono da una voce degli operatori. */
export function indicatoriVisti(items: Definizione[], pannelli: Pannello[], soloConfrontabili: boolean): string[] | null {
  const visti = new Set<string>(pannelli.filter((p) => p.visible).map((p) => p.panel));
  const si = (d: Definizione) => (d.metric_key === "KPI-VIS-19" ? visti.has("motivi") : visti.has(d.group) || (d.metric_key === "KPI-RIS-13" && visti.has("mezzi")));
  const tutti = visti.size === pannelli.length && !soloConfrontabili;
  return tutti ? null : items.filter((d) => si(d) && (d.comparable || !soloConfrontabili)).map((d) => d.metric_key);
}

/** Che cosa non va nelle scelte, o la domanda da mandare. */
export function componi(s: Scelte, registro: Registro, pannelli: Pannello[], fuso: string): { errore: string } | { domanda: Domanda } {
  const g = giorniScelti(s, fuso);
  const sedi = s.sedi ?? registro.sites.map((x) => x.id);
  const sbaglio = controllaDate(g.da, g.a, registro.max_days) ?? (sedi.length === 0 ? "Errore: scegli almeno una sede." : undefined);
  if (sbaglio) return { errore: sbaglio };
  const da = g.da, dopo = piuGiorni(g.a, 1);
  const filters = { service_id: s.prestazione || null, priority: (s.priorita || null) as "urgente" | null, kind: (s.tipo || null) as "singola" | null };
  const base = { period_start: da, period_end: dopo, site_ids: [...sedi].sort(), filters };
  const metrics = s.mostra === "andamento" ? [s.indicatore] : indicatoriVisti(registro.items, pannelli, s.mostra !== "numeri");
  if (metrics?.length === 0) return { errore: "Errore: i gruppi che vedi non hanno numeri per questa scelta. Mostrane altri con «Disponi la pagina»." };
  const domanda: Domanda = metrics ? { ...base, metrics } : base;
  if (s.mostra === "numeri") return { domanda };
  if (s.mostra === "sedi") return sedi.length < 2 ? { errore: "Errore: per confrontare le sedi scegline almeno due." } : { domanda: { ...domanda, comparison: { kind: "sedi" } } };
  if (s.mostra === "andamento") {
    const d = registro.items.find((x) => x.metric_key === s.indicatore);
    if (!d) return { errore: "Errore: scegli l'indicatore da seguire." };
    const attivi = Object.entries(filters).filter(([k, v]) => v && !(k === "priority" && v === "urgente" && d.group === "urgenze")).map(([k]) => k);
    if (attivi.some((k) => !(d.filters as string[]).includes(k))) return { errore: `Errore: «${d.label}» non dipende dai filtri che hai scelto. Toglili e riprova.` };
    return { domanda: { ...domanda, comparison: { kind: "andamento", step: s.passo } } };
  }
  if (s.confronta !== "date") return { domanda: { ...domanda, comparison: { kind: "periodo", ...altroPeriodo(da, dopo, s.confronta) } } };
  const male = controllaDate(s.altroDa, s.altroA, registro.max_days);
  return male ? { errore: `${male} Controlla il periodo con cui confronti.` } : { domanda: { ...domanda, comparison: { kind: "periodo", period_start: s.altroDa, period_end: piuGiorni(s.altroA, 1) } } };
}

// --- Viste --------------------------------------------------------------------------------------------------------------------

export function vistaDa(s: Scelte, label: string, predefinita: boolean): Vista {
  const due = s.mostra === "periodo", nel = s.mostra === "andamento", date = s.periodo === "date", altre = due && s.confronta === "date";
  return {
    label, is_default: predefinita, show: s.mostra, period: s.periodo, period_start: date ? s.da : null, period_end: date ? piuGiorni(s.a, 1) : null,
    compare: due ? s.confronta : null, compare_start: altre ? s.altroDa : null, compare_end: altre ? piuGiorni(s.altroA, 1) : null,
    step: nel ? s.passo : null, metric: nel ? s.indicatore : null, site_ids: s.sedi,
    filters: { service_id: s.prestazione || null, priority: (s.priorita || null) as "urgente" | null, kind: (s.tipo || null) as "singola" | null },
  };
}

/** Le scelte di una vista. Se delle sue sedi non ne resta nessuna valgono tutte, e con una sede sola non c'è confronto: senza, la pagina non
 *  avrebbe i comandi per uscirne. `manca`: una sede o la prestazione che ricordava non c'è più, quindi i numeri non sarebbero quelli di prima. */
export function scelteDa(v: Vista, sedi: string[], prestazioni: string[] | null): { scelte: Scelte; manca: boolean } {
  const restano = v.site_ids?.filter((x) => sedi.includes(x)) ?? null;
  const sola = v.show === "sedi" && sedi.length < 2;
  const servizio = v.filters?.service_id ?? "";
  const tolta = servizio !== "" && prestazioni !== null && !prestazioni.includes(servizio);
  return {
    manca: tolta || sola || (restano !== null && restano.length !== v.site_ids?.length),
    scelte: {
      ...PARTENZA, mostra: sola ? "numeri" : v.show, periodo: v.period, da: v.period_start ?? "", a: v.period_end ? piuGiorni(v.period_end, -1) : "",
      confronta: v.compare ?? PARTENZA.confronta, altroDa: v.compare_start ?? "", altroA: v.compare_end ? piuGiorni(v.compare_end, -1) : "",
      passo: v.step ?? PARTENZA.passo, indicatore: v.metric ?? "", sedi: restano?.length === 0 ? null : restano, prestazione: tolta ? "" : servizio, priorita: v.filters?.priority ?? "", tipo: v.filters?.kind ?? "",
    },
  };
}

export const NOME_PANNELLO = Object.fromEntries([...GRUPPI.map((g) => [g.gruppo, g.titolo]), ["motivi", "Perché le visite non sono state completate"]]) as Record<Gruppo | "motivi", string>;
