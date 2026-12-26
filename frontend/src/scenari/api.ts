// Chiamate degli scenari di riorganizzazione, dei ritardi e dei controlli (W-STA-004, W-STA-010, W-OPT-014, W-HUB-034). Tipi
// solo dal contratto OpenAPI. Una ricerca non cambia nulla: il calendario cambia solo dopo la risposta 200 della conferma.
import type { components } from "@hcm/api-types";
import type { Client } from "../api/client";
import { elencoConflitti } from "../conflitti/api";
import { prova } from "../operatori/api";
import { leggiVisita, type Luogo } from "../hub/api";

type S = components["schemas"];
export type Ricerca = S["SceRicerca"];
export type Scenario = S["Scenario"];
export type CambioScenario = S["SceCambio"];
export type CorpoRicerca = S["SceRicercaIn"];
export type CorpoConferma = S["SceConferma"];
export type EsitoConferma = S["SceEsito"];
export type NuovoRitardo = S["NuovoRitardo"];
export type EsitoRitardo = S["RitEsito"];
export type StatoRitardo = EsitoRitardo["outcome"];
export type Controllo = S["ConControllo"];
export type EsitoControllo = S["ConEsito"];

const SEDE = "/api/v1/tenants/{tenant_id}/sites/{site_id}" as const;
const path = (l: Luogo) => ({ tenant_id: l.tenantId, site_id: l.siteId });
const con = (s?: AbortSignal) => (s ? { signal: s } : {});
/** Il server ne accetta al piu tante per ricerca. */
export const VISITE_MASSIME = 20;

export const cercaScenari = (l: Luogo, corpo: CorpoRicerca) => prova<Ricerca>(() => l.client.POST(`${SEDE}/planning/scenario-searches`, { params: { path: path(l) }, body: corpo }));
export const leggiScenari = (l: Luogo, id: string, s?: AbortSignal) =>
  prova<Ricerca>(() => l.client.GET(`${SEDE}/planning/scenario-searches/{search_id}`, { params: { path: { ...path(l), search_id: id } }, ...con(s) }));
/** La ricerca piu recente per questa visita, se ha ancora proposte: di solito l'ha fatta il server da solo dopo un ritardo. */
export async function scenariPronti(l: Luogo, visita: string, s?: AbortSignal): Promise<string | undefined> {
  const e = await prova<S["SceElenco"]>(() => l.client.GET(`${SEDE}/planning/scenario-searches`, { params: { path: path(l), query: { visit_id: visita } }, ...con(s) }));
  const ultima = e.tipo === "ok" ? e.dati.items[0] : undefined;
  return ultima && ultima.available_scenarios > 0 ? ultima.id : undefined;
}
export const confermaScenario = (l: Luogo, id: string, digest: string, corpo: CorpoConferma, chiave: string) =>
  prova<EsitoConferma>(() =>
    l.client.POST(`${SEDE}/planning/scenarios/{scenario_id}/confirm`, {
      params: { path: { ...path(l), scenario_id: id }, header: { "idempotency-key": chiave, "if-match": `"${digest}"` } },
      body: corpo,
    }));

export const segnalaRitardo = (l: Luogo, visita: string, corpo: NuovoRitardo) =>
  prova<EsitoRitardo>(() => l.client.POST(`${SEDE}/visits/{visit_id}/delays`, { params: { path: { ...path(l), visit_id: visita } }, body: corpo }));

export const elencoControlli = (l: Luogo, s?: AbortSignal) => prova<S["ConElenco"]>(() => l.client.GET(`${SEDE}/planning/checks`, { params: { path: path(l) }, ...con(s) }));
export const controllaGiorno = (l: Luogo, giorno: string) => prova<EsitoControllo>(() => l.client.POST(`${SEDE}/planning/checks`, { params: { path: path(l) }, body: { service_date: giorno } }));

/** Chi e quando, per le visite nominate dagli scenari. `null`: questa visita non si riesce a leggere. */
export type Visite = Record<string, { nome: string | null; inizio: string; prestazione: string } | null>;
const INSIEME = 6;
export async function leggiVisiteScenario(l: Luogo, ids: string[], s: AbortSignal): Promise<Visite> {
  const v: Visite = {};
  for (let i = 0; i < ids.length && !s.aborted; i += INSIEME)
    await Promise.all(ids.slice(i, i + INSIEME).map(async (id) => {
      const e = await leggiVisita(l, id, s);
      v[id] = e.tipo === "ok" ? { nome: e.dati.patient_name, inizio: e.dati.agreed_start, prestazione: e.dati.service_name } : null;
    }));
  return v;
}

/** Le visite con un conflitto aperto su questo veicolo, o nato con il fatto appena registrato. `null`: lettura non riuscita. */
export async function visiteColpite(client: Client, tenantId: string, siteId: string, veicolo: string, dal: string): Promise<string[] | null> {
  const ids = new Set<string>();
  let cursore: string | undefined;
  do {
    const e = await elencoConflitti(client, tenantId, siteId, { stato: "aperto" }, { limite: 100, ...(cursore ? { cursore } : {}) });
    if (e.tipo !== "ok") return null;
    for (const c of e.dati.items) if (c.visit_id && c.feasibility_state !== "fattibile" && (c.vehicle_id === veicolo || Date.parse(c.last_seen_at) >= Date.parse(dal))) ids.add(c.visit_id);
    cursore = e.dati.next ?? undefined;
  } while (cursore);
  return [...ids];
}
