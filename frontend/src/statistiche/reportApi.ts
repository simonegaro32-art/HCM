// File e modelli di report delle statistiche (W-REP-007; HCM-08 API-015; DEC-205…208). Tipi solo dal contratto OpenAPI.
import type { components } from "@hcm/api-types";
import type { Client } from "../api/client";
import { salvaFile } from "../api/salvaFile";
import { ifMatch, prova, type Esito, type Problema } from "../operatori/api";
import { data, PERIODI, piuGiorni, testoErroreStatistiche, type Domanda, type Lavoro } from "./api";
import { CONFRONTA, MOSTRA, PASSI, type Vista } from "./scelte";

type S = components["schemas"];
export type Modello = S["RepModello"];
export type ModelloInutile = S["RepModelloInutile"];
export type ScelteModello = S["RepModelloScelte"];
export type Formato = ScelteModello["format"];

const RADICE = "/api/v1/tenants/{tenant_id}/reporting";
const dove = (tenantId: string) => ({ tenant_id: tenantId });
export const leggiModelli = (client: Client, tenantId: string, segnale?: AbortSignal) =>
  prova<S["RepModelli"]>(() => client.GET(`${RADICE}/templates`, { params: { path: dove(tenantId) }, ...(segnale ? { signal: segnale } : {}) }));
export const creaModello = (client: Client, tenantId: string, corpo: ScelteModello) =>
  prova<Modello>(() => client.POST(`${RADICE}/templates`, { params: { path: dove(tenantId) }, body: corpo }));
export const cambiaModello = (client: Client, tenantId: string, m: Modello, corpo: ScelteModello) =>
  prova<Modello>(() => client.PATCH(`${RADICE}/templates/{template_id}`, { params: { path: { ...dove(tenantId), template_id: m.id }, header: { "if-match": ifMatch(m.version) } }, body: corpo }));
export const togliModello = (client: Client, tenantId: string, m: { id: string; version: number }) =>
  prova<true>(async () => {
    const r = await client.DELETE(`${RADICE}/templates/{template_id}`, { params: { path: { ...dove(tenantId), template_id: m.id }, header: { "if-match": ifMatch(m.version) } } });
    return { ...r, data: r.response.ok ? true : undefined };
  });
export const leggiReport = (client: Client, tenantId: string, segnale?: AbortSignal) =>
  prova<S["RepElenco"]>(() => client.GET(`${RADICE}/exports`, { params: { path: dove(tenantId) }, ...(segnale ? { signal: segnale } : {}) }));
export const preparaReport = (client: Client, tenantId: string, label: string, query: Domanda) =>
  prova<Lavoro>(() => client.POST(`${RADICE}/exports`, { params: { path: dove(tenantId) }, body: { label, query } }));

export const FORMATI: { valore: Formato; testo: string }[] = [{ valore: "pdf", testo: "PDF" }, { valore: "xlsx", testo: "Excel" }, { valore: "csv", testo: "CSV" }];
export const nomeFormato = (f: Formato) => FORMATI.find((x) => x.valore === f)?.testo ?? f;

/** Scarica il file e lo salva. `da`, `dopo`: il periodo, con la fine esclusa, per il nome del file. */
export async function scarica(client: Client, tenantId: string, r: { id: string; da: string; dopo: string }, format: Formato): Promise<Esito<true>> {
  const e = await prova<Blob>(() => client.GET(`${RADICE}/exports/{query_id}/file`, { params: { path: { ...dove(tenantId), query_id: r.id }, query: { format } }, parseAs: "blob" }) as Promise<{ data?: unknown; error?: unknown; response: Response }>);
  if (e.tipo !== "ok") return e;
  salvaFile(e.dati, `statistiche_${r.da}_${piuGiorni(r.dopo, -1)}.${format}`);
  return { tipo: "ok", dati: true };
}
export const testoErroreFile = (p: Problema) => (p.stato === 404 ? "Errore: questi numeri non sono più disponibili. Rifai il calcolo, poi scarica il file." : p.stato === 403 ? testoErroreStatistiche(p) : "Errore: il file non si è scaricato. Riprova tra poco.");

/** «15:40», o «15:40 del 03/01/2027» se non è oggi. */
export function oraFino(iso: string, fuso: string, adesso = new Date()): string {
  const d = new Date(iso);
  const giorno = (x: Date) => new Intl.DateTimeFormat("en-CA", { timeZone: fuso, year: "numeric", month: "2-digit", day: "2-digit" }).format(x);
  const ora = new Intl.DateTimeFormat("it-IT", { hour: "2-digit", minute: "2-digit", timeZone: fuso }).format(d);
  return giorno(d) === giorno(adesso) ? ora : `${ora} del ${data(giorno(d))}`;
}

const minuscola = (t: string) => t.charAt(0).toLowerCase() + t.slice(1);
const testo = <T extends string>(elenco: { valore: T; testo: string }[], v: T | null | undefined) => minuscola(elenco.find((x) => x.valore === v)?.testo ?? "");
/** Che cosa c'è in un modello, in una riga. */
export function riassunto(v: Vista, sedi: { id: string; name: string }[], indicatore: string | undefined): string {
  const periodo = v.period === "date" && v.period_start && v.period_end ? `dal ${data(v.period_start)} al ${data(piuGiorni(v.period_end, -1))}` : testo(PERIODI, v.period);
  const mostra = v.show === "periodo" ? `confronto con ${v.compare === "date" && v.compare_start && v.compare_end ? `il periodo dal ${data(v.compare_start)} al ${data(piuGiorni(v.compare_end, -1))}` : testo(CONFRONTA, v.compare)}`
    : v.show === "andamento" ? `andamento di «${indicatore ?? "un indicatore"}», ${testo(PASSI, v.step)}` : testo(MOSTRA, v.show);
  const quali = v.site_ids ? v.site_ids.map((id) => sedi.find((s) => s.id === id)?.name ?? "una sede non più disponibile").join(", ") : "tutte le sedi";
  const filtri = [v.filters?.service_id, v.filters?.priority, v.filters?.kind].filter(Boolean).length;
  return `${mostra.charAt(0).toUpperCase()}${mostra.slice(1)}; ${periodo}; ${quali}${filtri ? `; ${filtri === 1 ? "un filtro" : `${filtri} filtri`}` : ""}.`;
}
