// Esportazioni operative della sede e loro modelli (W-HUB-013; HCM-08 `S/exports`, `S/export-templates`; DEC-209…211). Tipi solo dal
// contratto OpenAPI.
import type { components } from "@hcm/api-types";
import { ifMatch, prova, type Problema } from "../operatori/api";
import { controllaDate, giorniDi, PERIODI as PERIODI_STATISTICHE } from "../statistiche/api";
import { FORMATI, type Formato } from "../statistiche/reportApi";
import { piuGiorni } from "../veicoli/calendario";
import type { Luogo } from "./api";
import { testoErroreHub } from "./testi";

type S = components["schemas"];
export type Elenco = S["EspElenco"];
export type Elenchi = S["EspElenchi"];
export type Modello = S["EspModello"];
export type ModelloInutile = S["EspModelloInutile"];
export type ScelteModello = S["EspModelloScelte"];
export type Filtro = Elenco["filters"][number];
export type Periodo = NonNullable<ScelteModello["period"]> | "date";

const RADICE = "/api/v1/tenants/{tenant_id}/sites/{site_id}";
const dove = (l: Luogo) => ({ tenant_id: l.tenantId, site_id: l.siteId });
export const leggiElenchi = (l: Luogo, signal: AbortSignal) => prova<Elenchi>(() => l.client.GET(`${RADICE}/exports`, { params: { path: dove(l) }, signal }));
export const leggiModelli = (l: Luogo, signal?: AbortSignal) => prova<S["EspModelli"]>(() => l.client.GET(`${RADICE}/export-templates`, { params: { path: dove(l) }, ...(signal ? { signal } : {}) }));
export const creaModello = (l: Luogo, body: ScelteModello) => prova<Modello>(() => l.client.POST(`${RADICE}/export-templates`, { params: { path: dove(l) }, body }));
export const cambiaModello = (l: Luogo, m: Modello, body: ScelteModello) =>
  prova<Modello>(() => l.client.PATCH(`${RADICE}/export-templates/{template_id}`, { params: { path: { ...dove(l), template_id: m.id }, header: { "if-match": ifMatch(m.version) } }, body }));
export const togliModello = (l: Luogo, m: { id: string; version: number }) =>
  prova<true>(async () => {
    const r = await l.client.DELETE(`${RADICE}/export-templates/{template_id}`, { params: { path: { ...dove(l), template_id: m.id }, header: { "if-match": ifMatch(m.version) } } });
    return { ...r, data: r.response.ok ? true : undefined };
  });
export const chiediFile = (l: Luogo, body: S["EspRichiesta"]) =>
  prova<Blob>(() => l.client.POST(`${RADICE}/exports`, { params: { path: dove(l) }, body, parseAs: "blob" }) as Promise<{ data?: unknown; error?: unknown; response: Response }>);

// --- Scelte --------------------------------------------------------------------------------------------------------------------

const testoPeriodo = (v: string) => PERIODI_STATISTICHE.find((p) => p.valore === v)!.testo;
export const PERIODI: { valore: Periodo; testo: string }[] = [
  { valore: "oggi", testo: "Oggi" }, { valore: "ultimi_7", testo: testoPeriodo("ultimi_7") }, { valore: "prossimi_7", testo: "Prossimi 7 giorni, oggi compreso" },
  { valore: "questo_mese", testo: testoPeriodo("questo_mese") }, { valore: "mese_scorso", testo: testoPeriodo("mese_scorso") }, { valore: "date", testo: testoPeriodo("date") },
];
export interface Scelte { elenco: Elenco["dataset"]; periodo: Periodo; da: string; a: string; filtri: Partial<Record<Filtro, string>>; colonne: string[]; formato: Formato }

/** Primo e ultimo giorno, compresi, nel calendario della sede. */
export function giorniScelti(s: Scelte, oggi: string): { da: string; a: string } {
  if (s.periodo === "date") return { da: s.da, a: s.a };
  if (s.periodo === "oggi") return { da: oggi, a: oggi };
  return s.periodo === "prossimi_7" ? { da: oggi, a: piuGiorni(oggi, 6) } : giorniDi(s.periodo, oggi);
}
export const partenza = (e: Elenco, formato: Formato = "pdf"): Scelte => ({ elenco: e.dataset, periodo: "oggi", da: "", a: "", filtri: {}, colonne: e.columns.filter((c) => c.default).map((c) => c.key), formato });

/** Colonne di un modello che qui non si possono leggere: aggiornandolo restano, perché in un'altra sede possono servire. */
export const nonViste = (m: Modello, e: Elenco) => m.columns.filter((k) => !e.columns.some((c) => c.key === k));
/** Mette o toglie una colonna senza cambiare l'ordine delle altre: la nuova va dopo quelle che di solito la precedono. */
export function metti(colonne: string[], chiave: string, si: boolean, e: Elenco): string[] {
  if (!si) return colonne.filter((k) => k !== chiave);
  const posto = (k: string) => e.columns.findIndex((c) => c.key === k);
  const i = Math.max(0, ...colonne.map((k, n) => (posto(k) < posto(chiave) ? n + 1 : 0)));
  return [...colonne.slice(0, i), chiave, ...colonne.slice(i)];
}
export function sposta(colonne: string[], i: number, di: 1 | -1): string[] {
  const n = [...colonne];
  [n[i], n[i + di]] = [n[i + di]!, n[i]!];
  return n;
}
/** Le scelte di un modello; `tolte`: colonne che non si possono più leggere. */
export function scelteDa(m: Modello, e: Elenco): { scelte: Scelte; tolte: number } {
  const colonne = m.columns.filter((k) => e.columns.some((c) => c.key === k));
  const filtri = Object.fromEntries(Object.entries(m.filters ?? {}).filter(([, v]) => v != null)) as Scelte["filtri"];
  return { scelte: { elenco: m.dataset, periodo: e.needs_period ? (m.period ?? "date") : "oggi", da: "", a: "", filtri, colonne, formato: m.format }, tolte: m.columns.length - colonne.length };
}
/** Che cosa manca per scaricare, o niente. */
export function manca(s: Scelte, e: Elenco, limiti: Elenchi, oggi: string | null): string | undefined {
  if (!s.colonne.length) return "Errore: scegli almeno una colonna.";
  if (s.formato === "pdf" && s.colonne.length > limiti.max_pdf_columns) return `Errore: in un PDF entrano al massimo ${limiti.max_pdf_columns} colonne. Togline qualcuna o scegli Excel o CSV.`;
  if (!e.needs_period || oggi === null) return undefined;
  const g = giorniScelti(s, oggi);
  return controllaDate(g.da, g.a, limiti.max_days);
}
const pieni = <T extends object>(f: T) => Object.fromEntries(Object.entries(f).filter(([, v]) => v)) as T;
export function richiesta(s: Scelte, e: Elenco, oggi: string): S["EspRichiesta"] {
  const g = giorniScelti(s, oggi);
  return { dataset: s.elenco, columns: s.colonne, format: s.formato, filters: pieni(s.filtri) as S["EspFiltri"], ...(e.needs_period ? { period_start: g.da, period_end: g.a } : {}) };
}
/** Operatore e veicolo sono di una sede: il modello, che vale in tutte, non li ricorda. */
export function corpoModello(s: Scelte, e: Elenco, label: string, sopra?: Modello): ScelteModello {
  const { operator_id: _o, vehicle_id: _v, ...filtri } = s.filtri;
  return { label, dataset: s.elenco, columns: [...s.colonne, ...(sopra ? nonViste(sopra, e) : [])], format: s.formato, filters: pieni(filtri) as S["EspFiltriModello"], period: e.needs_period && s.periodo !== "date" ? s.periodo : null };
}
/** Come il server: in un CSV sede e filtri si vedono solo da qui. */
export function nomeFile(s: Scelte, e: Elenco, oggi: string, sede: string): string {
  const g = giorniScelti(s, oggi);
  return `${s.elenco}_${sede.replace(/[^A-Za-z0-9-]/g, "-")}_${e.needs_period ? `${g.da}_${g.a}` : oggi}${Object.values(s.filtri).some(Boolean) ? "_filtrato" : ""}.${s.formato}`;
}
export function riassunto(m: Modello, e: Elenco): string {
  const periodo = !e.needs_period ? "com'è adesso" : m.period ? PERIODI.find((p) => p.valore === m.period)!.testo.toLowerCase() : "date da scegliere";
  const filtri = Object.values(m.filters ?? {}).filter((v) => v != null).length;
  return `${e.label}; ${periodo}; ${m.columns.length === 1 ? "una colonna" : `${m.columns.length} colonne`}${filtri ? `; ${filtri === 1 ? "un filtro" : `${filtri} filtri`}` : ""}; ${FORMATI.find((f) => f.valore === m.format)!.testo}.`;
}

const stringi = (e: Elenco) => (e.needs_period ? "Scegli un periodo più breve o aggiungi un filtro." : e.filters.length ? "Aggiungi un filtro." : "Questo elenco non si può ridurre: avvisa chi gestisce il programma.");
export function testoErroreFile(p: Problema, e: Elenco): string {
  const codice = p.campi[0]?.codice;
  if (codice === "troppe_righe") return `Errore: ci sono più di ${e.max_rows.toLocaleString("it-IT", { useGrouping: true })} righe e il file sarebbe incompleto, quindi non è stato preparato. ${stringi(e)}`;
  if (p.code === "esportazioni_occupate") return "Attenzione: si stanno già preparando altri file. Riprova tra qualche secondo.";
  if (p.code === "esportazione_troppo_lenta") return `Errore: serve troppo tempo. ${stringi(e)}`;
  if (p.stato === 403) return "Errore: il tuo accesso non consente più di esportare questi dati. Ricarica la pagina per vedere che cosa puoi esportare.";
  return testoErroreHub(p, "La preparazione del file");
}
