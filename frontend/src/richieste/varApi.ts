// Chiamate delle variazioni (ondata 6 di M06): annullamento (W-HUB-008), modifica e termine di una ricorrenza (W-HUB-007,
// W-HUB-024) e trasferimento di una richiesta a un'altra sede (W-HUB-032). Tipi solo dal contratto OpenAPI. Il server e
// autoritativo: nulla e dato per fatto prima della risposta 200. Ripetere un comando non ha un secondo effetto (If-Match).
import type { components } from "@hcm/api-types";
import type { Client } from "../api/client";
import { ifMatch, prova } from "../operatori/api";

export type EsitoAnnulla = components["schemas"]["AnnEsito"];
export type MotivoAnnulla = components["schemas"]["AnnRichiesta"]["reason_code"];
export type AnteprimaSerie = components["schemas"]["SerAnteprima"];
export type CambioSerie = components["schemas"]["SerCambio"];
export type CorpoAnteprimaSerie = components["schemas"]["SerAnteprimaIn"];
export type EsitoSerie = components["schemas"]["SerEsito"];
export type Trasferimento = components["schemas"]["TrsRiga"];
export type EsitoTrasferimento = components["schemas"]["TrsEsito"];
export type MotivoTrasferimento = components["schemas"]["TrsRichiesta"]["reason_code"];

const sede = (tenantId: string, siteId: string) => ({ tenant_id: tenantId, site_id: siteId });
const S = "/api/v1/tenants/{tenant_id}/sites/{site_id}" as const;

export const annullaVisita = (client: Client, tenantId: string, siteId: string, visita: string, versione: number, motivo: MotivoAnnulla) =>
  prova<EsitoAnnulla>(() =>
    client.POST(`${S}/visits/{visit_id}/cancel`, { params: { path: { ...sede(tenantId, siteId), visit_id: visita }, header: { "if-match": ifMatch(versione) } }, body: { reason_code: motivo } }),
  );

export const annullaOccorrenza = (client: Client, tenantId: string, siteId: string, richiesta: string, occorrenza: string, versione: number, motivo: MotivoAnnulla) =>
  prova<EsitoAnnulla>(() =>
    client.POST(`${S}/requests/{request_id}/occurrences/{occurrence_id}/cancel`, {
      params: { path: { ...sede(tenantId, siteId), request_id: richiesta, occurrence_id: occorrenza }, header: { "if-match": ifMatch(versione) } },
      body: { reason_code: motivo },
    }),
  );

export const anteprimaSerie = (client: Client, tenantId: string, siteId: string, ricorrenza: string, corpo: CorpoAnteprimaSerie) =>
  prova<AnteprimaSerie>(() => client.POST(`${S}/recurrences/{recurrence_id}/preview-change`, { params: { path: { ...sede(tenantId, siteId), recurrence_id: ricorrenza } }, body: corpo }));

/** `digest`: quello dell'anteprima vista. Se qualcosa e cambiato il server risponde 412 e non applica nulla. */
export const applicaSerie = (client: Client, tenantId: string, siteId: string, ricorrenza: string, digest: string, corpo: CambioSerie) =>
  prova<EsitoSerie>(() =>
    client.POST(`${S}/recurrences/{recurrence_id}/apply-change`, { params: { path: { ...sede(tenantId, siteId), recurrence_id: ricorrenza }, header: { "if-match": `"${digest}"` } }, body: corpo }),
  );

export const terminaSerie = (client: Client, tenantId: string, siteId: string, ricorrenza: string, digest: string, da: string, motivo: MotivoAnnulla) =>
  prova<EsitoSerie>(() =>
    client.POST(`${S}/recurrences/{recurrence_id}/terminate`, {
      params: { path: { ...sede(tenantId, siteId), recurrence_id: ricorrenza }, header: { "if-match": `"${digest}"` } },
      body: { from_date: da, reason_code: motivo },
    }),
  );

export const trasferisciRichiesta = (client: Client, tenantId: string, siteId: string, richiesta: string, versione: number, destinazione: string, motivo: MotivoTrasferimento) =>
  prova<EsitoTrasferimento>(() =>
    client.POST(`${S}/requests/{request_id}/transfer`, {
      params: { path: { ...sede(tenantId, siteId), request_id: richiesta }, header: { "if-match": ifMatch(versione) } },
      body: { to_site_id: destinazione, reason_code: motivo },
    }),
  );

export const elencoTrasferimenti = (client: Client, tenantId: string, siteId: string, verso: "in" | "out", cursore?: string, segnale?: AbortSignal) =>
  prova<components["schemas"]["TrsElenco"]>(() =>
    client.GET(`${S}/request-transfers`, { params: { path: sede(tenantId, siteId), query: { direction: verso, limit: 50, ...(cursore ? { cursor: cursore } : {}) } }, ...(segnale ? { signal: segnale } : {}) }),
  );

export const prendiInCarico = (client: Client, tenantId: string, siteId: string, trasferimento: string) =>
  prova<EsitoTrasferimento>(() => client.POST(`${S}/request-transfers/{transfer_id}/claim`, { params: { path: { ...sede(tenantId, siteId), transfer_id: trasferimento } } }));
