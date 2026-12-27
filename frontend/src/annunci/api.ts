// Annunci di sede (W-CHT-010, W-CHT-011, W-CHT-012). Tipi solo dal contratto OpenAPI; che cosa si può fare lo decide il server.
import type { components } from "@hcm/api-types";
import type { Luogo } from "../hub/api";
import { prova, type Problema } from "../operatori/api";
import { quandoSede } from "../trasferimenti/ora";

type S = components["schemas"];
export type Annuncio = S["AnnVoce"];
export type ElencoAnnunci = S["AnnElenco"];
export type Aperture = S["AnnAperture"];
export type Stato = "attivi" | "archiviati";
export const RILETTURA_ANNUNCI_MS = 30_000;
export const TITOLO_MASSIMO = 120;
export const TESTO_MASSIMO = 4000;

const dove = ({ tenantId, siteId }: Pick<Luogo, "tenantId" | "siteId">) => ({ tenant_id: tenantId, site_id: siteId });
const RADICE = "/api/v1/tenants/{tenant_id}/sites/{site_id}/announcements";

export const leggiAnnunci = (l: Luogo, stato: Stato, prima?: string, segnale?: AbortSignal) =>
  prova<ElencoAnnunci>(() => l.client.GET(RADICE, { params: { path: dove(l), query: { state: stato, ...(prima ? { before: prima } : {}) } }, ...(segnale ? { signal: segnale } : {}) }));

export const pubblicaAnnuncio = (l: Luogo, corpo: S["AnnPubblica"]) =>
  prova<Annuncio>(() => l.client.POST(RADICE, { params: { path: dove(l) }, body: corpo }));

export const archiviaAnnuncio = (l: Luogo, a: Pick<Annuncio, "id" | "version">) =>
  prova<Annuncio>(() => l.client.POST(`${RADICE}/{announcement_id}/archive`, { params: { path: { ...dove(l), announcement_id: a.id } }, body: { observed_version: a.version } }));

export const leggiAperture = (l: Luogo, id: string, segnale?: AbortSignal) =>
  prova<Aperture>(() => l.client.GET(`${RADICE}/{announcement_id}/views`, { params: { path: { ...dove(l), announcement_id: id } }, ...(segnale ? { signal: segnale } : {}) }));

// --- Testi -------------------------------------------------------------------------------------------------------------

/** L'ultimo giorno in cui è attivo: la scadenza è la mezzanotte dopo. */
export const ultimoGiorno = (scade: string, fuso: string) => quandoSede(new Date(Date.parse(scade) - 1).toISOString(), fuso).slice(0, 10);

export function testoStato(a: Annuncio, fuso: string): string {
  if (a.archived_at) return a.expired ? `Scaduto: attivo fino al ${ultimoGiorno(a.expires_at ?? a.archived_at, fuso)} compreso` : `Archiviato il ${quandoSede(a.archived_at, fuso)}`;
  return a.expires_at ? `Attivo fino al ${ultimoGiorno(a.expires_at, fuso)} compreso` : "Attivo finché non lo archivi";
}

/** Quanti l'hanno aperto. Mai «letto» o «capito»: non lo sappiamo. */
export function testoAperture(a: Pick<Annuncio, "opened_count" | "not_opened_count">): string | undefined {
  if (typeof a.opened_count !== "number") return undefined;
  const si = a.opened_count === 0 ? "Nessun operatore l'ha ancora aperto" : a.opened_count === 1 ? "Aperto da 1 operatore" : `Aperto da ${a.opened_count} operatori`;
  const no = a.not_opened_count;
  if (typeof no !== "number" || a.opened_count === 0) return `${si}.`;
  return no === 0 ? `${si}: tutti quelli che adesso nella sede possono leggerlo.` : `${si}. ${no === 1 ? "Ne manca 1" : `Ne mancano ${no}`} fra chi adesso nella sede può leggerlo.`;
}

/** Minuti dopo: il telefono era senza rete e l'ora è la sua. */
export const apertoSenzaRete = (x: S["AnnApertura"]) => Date.parse(x.received_at) - Date.parse(x.first_opened_at) > 120_000;

/** Senza risposta, o con un errore del server, può essere riuscita lo stesso. */
export const esitoIncerto = (e: { tipo: string; problema?: { stato: number } }): boolean => e.tipo === "rete" || (e.tipo === "problema" && (e.problema?.stato ?? 0) >= 500);
export const PUBBLICA_INCERTO = "Attenzione: il server non ha confermato. L'annuncio potrebbe essere già pubblicato. Se il testo è lo stesso premi di nuovo Pubblica, non uscirà due volte; se vuoi cambiarlo, controlla prima l'elenco.";
export const ARCHIVIA_INCERTO = "Attenzione: il server non ha confermato. L'annuncio potrebbe essere già in archivio: controlla l'elenco.";
export function testoErroreAnnunci(p: Problema, azione: string): string {
  if (p.stato === 403) return "Errore: il tuo accesso non consente questa operazione.";
  if (p.code === "annuncio_gia_archiviato") return "Attenzione: l'annuncio era già in archivio, forse lo ha archiviato un collega.";
  if (p.code === "troppi_annunci_attivi") return "Errore: nella sede ci sono già 50 annunci attivi. Archiviane uno che non serve più, poi pubblica di nuovo: il testo resta qui.";
  if (p.code === "evento_duplicato") return "Errore: questo annuncio risulta già pubblicato con un testo diverso. Controlla l'elenco prima di riscriverlo.";
  if (p.code === "contesto_sede_diverso") return "Errore: la sede di lavoro è cambiata in un'altra finestra.";
  if (p.stato === 404) return "Errore: l'annuncio non è più disponibile.";
  if (p.stato === 422) return "Errore: controlla titolo, testo e ultimo giorno. Il giorno non può essere passato né oltre un anno da oggi.";
  if (p.stato === 503) return `Errore: il servizio non è disponibile. ${azione} non è riuscita: riprova tra poco.`;
  return `Errore: ${azione} non è riuscita. Riprova.`;
}
