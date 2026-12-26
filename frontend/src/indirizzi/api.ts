// Correzioni dell'indirizzo proposte dagli operatori (W-OPS-012; DEC-167). Tipi solo dal contratto OpenAPI.
import type { components } from "@hcm/api-types";
import type { Luogo } from "../hub/api";
import { ifMatch, prova, type Problema } from "../operatori/api";

type S = components["schemas"];
export type Proposta = S["CorProposta"];
export type Proposte = S["CorProposte"];
export type Approva = S["CorApprova"];

const dove = ({ tenantId, siteId }: Luogo) => ({ tenant_id: tenantId, site_id: siteId });

export const elencoProposte = (l: Luogo, stato: Proposta["state"], segnale?: AbortSignal) =>
  prova<Proposte>(() => l.client.GET("/api/v1/tenants/{tenant_id}/sites/{site_id}/address-proposals", { params: { path: dove(l), query: { state: stato } }, ...(segnale ? { signal: segnale } : {}) }));

/** `versione`: quella del paziente che si ha davanti. Se intanto è cambiato, il server rifiuta. */
export const approvaProposta = (l: Luogo, id: string, versione: number, corpo: Approva) =>
  prova<Proposta>(() => l.client.POST("/api/v1/tenants/{tenant_id}/sites/{site_id}/address-proposals/{proposal_id}/approve", { params: { path: { ...dove(l), proposal_id: id }, header: { "if-match": ifMatch(versione) } }, body: corpo }));

export const rifiutaProposta = (l: Luogo, id: string) =>
  prova<Proposta>(() => l.client.POST("/api/v1/tenants/{tenant_id}/sites/{site_id}/address-proposals/{proposal_id}/reject", { params: { path: { ...dove(l), proposal_id: id } } }));

export function testoErroreProposte(p: Problema, azione: string): string {
  if (p.stato === 403) return "Errore: il tuo accesso non consente questa operazione.";
  if (p.code === "proposta_gia_decisa") return "Errore: se n'è già occupata un'altra persona, oppure l'operatore ha mandato una correzione più nuova. L'elenco è aggiornato.";
  if (p.stato === 412) return "Errore: la scheda del paziente è cambiata mentre la guardavi. Controlla di nuovo i dati qui sotto e riprova.";
  if (p.code === "coordinate_mancanti") return "Errore: manca il punto sulla mappa. Scrivi le due coordinate oppure cercale.";
  if (p.code === "contesto_sede_diverso") return "Errore: la sede di lavoro è cambiata in un'altra finestra.";
  if (p.stato === 404) return "Errore: la proposta non è più disponibile. L'elenco è aggiornato.";
  if (p.stato === 503) return `Errore: il servizio non è disponibile. ${azione} non è riuscita: riprova tra poco.`;
  return `Errore: ${azione} non è riuscita. Riprova.`;
}
