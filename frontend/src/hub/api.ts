// Chiamate dell'hub amministrativo (ondata 7 di M06): quadro, visite, storia, ricerca, bozze, viste e presenza (W-HUB-001, 002,
// 010, 011, 012, 014, 015). Tipi solo dal contratto OpenAPI. La sede arriva SOLO dal percorso; il server decide i permessi.
import type { components } from "@hcm/api-types";
import type { Client } from "../api/client";
import { ifMatch, prova, type Esito } from "../operatori/api";

type S = components["schemas"];
export type Quadro = S["CruQuadro"];
export type Riquadro = S["CruRiquadro"];
export type Disposizione = S["CruDisposizioneUscita"];
export type Visita = S["VisRiga"];
export type VisitaDettaglio = S["VisDettaglio"];
export type Bozza = S["BozVoce"];
export type BozzaDettaglio = S["BozDettaglio"];
export type CorpoBozza = S["BozCrea"];
export type Vista = S["VistaSalvata"];
export type CorpoVista = S["VistaModifica"];
export type Evento = S["EventoStoricoPubblico"];
export type PaginaStoria = S["PaginaStorico"];
export type Risultati = S["RicEsito"];
export type Altro = S["PreAltro"];
export type NoteVisita = S["NotNote"];
export type TestoNota = S["NotTesto"];
export type TipoNota = S["NotModifica"]["kind"];

export type Orari = S["RetOrari"];
export type AnteprimaOrari = S["RetAnteprima"];
export type MotivoRettifica = S["RetRettifica"]["reason_code"];
export type MotivoRiapertura = S["RiaRiapertura"]["reason_code"];
export type Passaggio = S["VisPassaggio"];
export type Canale = S["ConVerifica"]["channel"];

const SEDE = "/api/v1/tenants/{tenant_id}/sites/{site_id}" as const;
/** Dove si lavora: arriva dal contesto della sede attiva. */
export interface Luogo { client: Client; tenantId: string; siteId: string }
const path = (l: Luogo) => ({ tenant_id: l.tenantId, site_id: l.siteId });
const con = (s?: AbortSignal) => (s ? { signal: s } : {});

/** 204 senza corpo: `prova` vuole un dato, qui basta l'esito. */
const vuoto = (p: Promise<{ error?: unknown; response: Response }>) => prova<true>(async () => { const r = await p; return r.response.ok ? { data: true, response: r.response } : { error: r.error, response: r.response }; });

export const leggiQuadro = (l: Luogo, s?: AbortSignal) => prova<Quadro>(() => l.client.GET(`${SEDE}/dashboard`, { params: { path: path(l) }, ...con(s) }));
export const leggiDisposizione = (l: Luogo, s?: AbortSignal) => prova<Disposizione>(() => l.client.GET(`${SEDE}/dashboard-preference`, { params: { path: path(l) }, ...con(s) }));
export const salvaDisposizione = (l: Luogo, versione: number, panels: Riquadro[]) =>
  prova<Disposizione>(() => l.client.PUT(`${SEDE}/dashboard-preference`, { params: { path: path(l), header: { "if-match": ifMatch(versione) } }, body: { panels } }));

export const PAGINE_VISITE = 10;
export interface VisiteLette { items: Visita[]; asOf: string; /** Troppe visite: ne mancano alcune, e va detto. */ parziale: boolean }
/** Tutte le visite dei giorni locali [da, a]: calendario e tabella mostrano lo stesso insieme. */
export async function leggiVisite(l: Luogo, da: string, a: string, segnale?: AbortSignal): Promise<Esito<VisiteLette>> {
  const items: Visita[] = [];
  let cursore: string | null = null;
  let asOf = "";
  for (let i = 0; i < PAGINE_VISITE; i++) {
    const e: Esito<S["VisElenco"]> = await prova<S["VisElenco"]>(() =>
      l.client.GET(`${SEDE}/visits`, { params: { path: path(l), query: { from: da, to: a, limit: 100, ...(cursore ? { cursor: cursore } : {}) } }, ...con(segnale) }));
    if (e.tipo !== "ok") return e;
    asOf ||= e.dati.as_of;
    items.push(...e.dati.items.filter((n) => !items.some((x) => x.id === n.id)));
    cursore = e.dati.next_cursor;
    if (!cursore) break;
  }
  return { tipo: "ok", dati: { items, asOf, parziale: cursore !== null } };
}
export const leggiVisita = (l: Luogo, id: string, s?: AbortSignal) => prova<VisitaDettaglio>(() => l.client.GET(`${SEDE}/visits/{visit_id}`, { params: { path: { ...path(l), visit_id: id } }, ...con(s) }));
export const leggiStoria = (l: Luogo, id: string, cursore?: string, s?: AbortSignal) =>
  prova<PaginaStoria>(() => l.client.GET(`${SEDE}/visits/{visit_id}/history`, { params: { path: { ...path(l), visit_id: id }, query: cursore ? { cursor: cursore } : {} }, ...con(s) }));

export const leggiNote = (l: Luogo, id: string, s?: AbortSignal) => prova<NoteVisita>(() => l.client.GET(`${SEDE}/visits/{visit_id}/notes`, { params: { path: { ...path(l), visit_id: id } }, ...con(s) }));
export const salvaNota = (l: Luogo, id: string, corpo: S["NotModifica"]) => prova<NoteVisita>(() => l.client.PATCH(`${SEDE}/visits/{visit_id}/notes`, { params: { path: { ...path(l), visit_id: id } }, body: corpo }));
/** Nasce un'occorrenza in attesa nella stessa richiesta: niente si prenota da solo (DEC-156). */
export const chiediRecupero = (l: Luogo, id: string) => prova<S["RecEsito"]>(() => l.client.POST(`${SEDE}/visits/{visit_id}/recovery`, { params: { path: { ...path(l), visit_id: id } } }));

/** Correzione degli orari veri e riapertura (DEC-157, DEC-158). L'anteprima non scrive niente. */
export const anteprimaOrari = (l: Luogo, id: string, corpo: Orari) => prova<AnteprimaOrari>(() => l.client.POST(`${SEDE}/visits/{visit_id}/actual-time-corrections/preview`, { params: { path: { ...path(l), visit_id: id } }, body: corpo }));
export const correggiOrari = (l: Luogo, id: string, corpo: S["RetRettifica"]) => prova<S["RetEsito"]>(() => l.client.POST(`${SEDE}/visits/{visit_id}/actual-time-corrections`, { params: { path: { ...path(l), visit_id: id } }, body: corpo }));
export const riapriVisita = (l: Luogo, id: string, corpo: S["RiaRiapertura"]) => prova<S["RetEsito"]>(() => l.client.POST(`${SEDE}/visits/{visit_id}/reopen`, { params: { path: { ...path(l), visit_id: id } }, body: corpo }));
/** L'ufficio dichiara di avere parlato con chi non ha piu la visita (CON-02, DEC-159). */
export const verificaAvviso = (l: Luogo, passaggio: string, canale: Canale) => prova<S["ConPassaggio"]>(() => l.client.POST(`${SEDE}/planning/assignment-notices/{notice_id}/verify-communication`, { params: { path: { ...path(l), notice_id: passaggio } }, body: { channel: canale } }));

export interface FiltriStorico { da: string; a: string; evento?: string | undefined; operatore?: string | undefined; veicolo?: string | undefined; paziente?: string | undefined; autore?: string | undefined }
export const leggiStoricoSede = (l: Luogo, f: FiltriStorico, cursore?: string, s?: AbortSignal) =>
  prova<PaginaStoria>(() =>
    l.client.GET("/api/v1/tenants/{tenant_id}/operational-history", {
      params: {
        path: { tenant_id: l.tenantId },
        query: {
          from: f.da, to: f.a, site_id: l.siteId, labels: true, limit: 50,
          ...(f.evento ? { event_type: f.evento } : {}), ...(f.operatore ? { operator_id: f.operatore } : {}), ...(f.veicolo ? { vehicle_id: f.veicolo } : {}),
          ...(f.paziente ? { patient_id: f.paziente } : {}), ...(f.autore ? { actor_ref: f.autore } : {}), ...(cursore ? { cursor: cursore } : {}),
        },
      },
      ...con(s),
    }),
  );

/** Il testo cercato viaggia solo nella richiesta: mai nell'indirizzo della pagina, in console o negli archivi del browser. */
export const cerca = (l: Luogo, q: string, limite: number, s?: AbortSignal) => prova<Risultati>(() => l.client.GET(`${SEDE}/search`, { params: { path: path(l), query: { q, limit: limite } }, ...con(s) }));

export const elencoBozze = (l: Luogo, visita?: string, s?: AbortSignal) => prova<S["BozElenco"]>(() => l.client.GET(`${SEDE}/drafts`, { params: { path: path(l), query: visita ? { visit_id: visita } : {} }, ...con(s) }));
export const leggiBozza = (l: Luogo, id: string, s?: AbortSignal) => prova<BozzaDettaglio>(() => l.client.GET(`${SEDE}/drafts/{draft_id}`, { params: { path: { ...path(l), draft_id: id } }, ...con(s) }));
export const creaBozza = (l: Luogo, corpo: CorpoBozza) => prova<BozzaDettaglio>(() => l.client.POST(`${SEDE}/drafts`, { params: { path: path(l) }, body: corpo }));
export const salvaBozza = (l: Luogo, id: string, versione: number, corpo: S["BozSalva"]) =>
  prova<BozzaDettaglio>(() => l.client.PATCH(`${SEDE}/drafts/{draft_id}`, { params: { path: { ...path(l), draft_id: id }, header: { "if-match": ifMatch(versione) } }, body: corpo }));
export const eliminaBozza = (l: Luogo, id: string) => vuoto(l.client.DELETE(`${SEDE}/drafts/{draft_id}`, { params: { path: { ...path(l), draft_id: id } } }));

export const elencoViste = (l: Luogo, s?: AbortSignal) => prova<S["VisteElenco"]>(() => l.client.GET(`${SEDE}/saved-views`, { params: { path: path(l), query: { section: "visite" } }, ...con(s) }));
export const creaVista = (l: Luogo, corpo: CorpoVista) => prova<Vista>(() => l.client.POST(`${SEDE}/saved-views`, { params: { path: path(l) }, body: { ...corpo, section: "visite" } }));
export const salvaVista = (l: Luogo, id: string, versione: number, corpo: CorpoVista) =>
  prova<Vista>(() => l.client.PATCH(`${SEDE}/saved-views/{view_id}`, { params: { path: { ...path(l), view_id: id }, header: { "if-match": ifMatch(versione) } }, body: corpo }));
export const eliminaVista = (l: Luogo, id: string) => vuoto(l.client.DELETE(`${SEDE}/saved-views/{view_id}`, { params: { path: { ...path(l), view_id: id } } }));

export const segnalaPresenza = (l: Luogo, tipo: "visita" | "richiesta", id: string, azione: "apri" | "chiudi") =>
  prova<S["PreEsito"]>(() => l.client.POST(`${SEDE}/edit-presence`, { params: { path: path(l) }, body: { aggregate_type: tipo, aggregate_id: id, action: azione } }));
