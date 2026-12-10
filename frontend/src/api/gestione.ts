// Chiamate della gestione degli account e dei permessi (W-CFG-003 passo 2; HCM-09 UI-ADM-01, 02, 04). Tipi solo dal
// contratto OpenAPI. Il server e autoritativo: nessuna azione e data per riuscita prima della risposta e nessun permesso
// e dedotto dal client. Le password temporanee (DEC-53) arrivano una sola volta: vivono solo nello stato del componente.
import type { components } from "@hcm/api-types";
import { azione, type EsitoAzione } from "./account";
import type { Client } from "./client";

export type AccountPubblico = components["schemas"]["AccountPubblico"];
export type CreazioneAccount = components["schemas"]["CreazioneAccount"];
export type ReimpostazionePassword = components["schemas"]["ReimpostazionePassword"];
export type EsitoStato = components["schemas"]["EsitoStato"];
export type EsitoPrivacyAccount = components["schemas"]["EsitoPrivacyAccount"];
export type VistaPermessi = components["schemas"]["VistaPermessi"];
export type VoceBaseline = components["schemas"]["VoceBaseline"];
export type DelegaPubblica = components["schemas"]["DelegaPubblica"];
export type EccezionePubblica = components["schemas"]["EccezionePubblica"];
export type VoceDelega = components["schemas"]["VoceDelega"];
export type StatoAccount = AccountPubblico["status"];
export type RuoloAccount = AccountPubblico["role_code"];
export type TipoDelega = VoceDelega["kind"];
export type MotivoPrivacy = components["schemas"]["RichiestaPrivacyAccount"]["reason_code"];

/** Il numero di versione va in If-Match tra virgolette, come lo restituisce il server. */
const ifMatch = (versione: number) => `"${versione}"`;

export interface PaginaAccount {
  items: AccountPubblico[];
  next: string | null;
}

export async function elencoAccount(
  client: Client,
  tenantId: string,
  filtri: { stato?: StatoAccount; cursore?: string } = {},
  signal?: AbortSignal,
): Promise<EsitoAzione<PaginaAccount>> {
  const e = await azione(() =>
    client.GET("/api/v1/tenants/{tenant_id}/accounts", {
      params: {
        path: { tenant_id: tenantId },
        query: { limit: 100, ...(filtri.stato ? { status: filtri.stato } : {}), ...(filtri.cursore ? { cursor: filtri.cursore } : {}) },
      },
      ...(signal ? { signal } : {}),
    }),
  );
  return e.tipo === "ok" ? { tipo: "ok", dati: { items: e.dati.items, next: e.dati.next_cursor } } : e;
}

export const creaAccount = (client: Client, tenantId: string, corpo: components["schemas"]["CreaAccount"]) =>
  azione(() => client.POST("/api/v1/tenants/{tenant_id}/accounts", { params: { path: { tenant_id: tenantId } }, body: corpo }));

export const leggiAccount = (client: Client, tenantId: string, id: string, signal?: AbortSignal) =>
  azione(() =>
    client.GET("/api/v1/tenants/{tenant_id}/accounts/{account_id}", {
      params: { path: { tenant_id: tenantId, account_id: id } },
      ...(signal ? { signal } : {}),
    }),
  );

export const modificaAccount = (
  client: Client,
  tenantId: string,
  id: string,
  versione: number,
  corpo: components["schemas"]["ModificaAccount"],
) =>
  azione(() =>
    client.PATCH("/api/v1/tenants/{tenant_id}/accounts/{account_id}", {
      params: { path: { tenant_id: tenantId, account_id: id }, header: { "if-match": ifMatch(versione) } },
      body: corpo,
    }),
  );

export type CambioStato =
  | { azione: "suspend" | "deactivate"; motivo: string; nota?: string }
  | { azione: "reactivate" };

export function cambiaStato(client: Client, tenantId: string, id: string, versione: number, c: CambioStato) {
  const params = { path: { tenant_id: tenantId, account_id: id }, header: { "if-match": ifMatch(versione) } };
  if (c.azione === "reactivate") {
    return azione(() => client.POST("/api/v1/tenants/{tenant_id}/accounts/{account_id}/reactivate", { params }));
  }
  const body = { reason_code: c.motivo, ...(c.nota ? { reason_note: c.nota } : {}) };
  return azione(() =>
    c.azione === "suspend"
      ? client.POST("/api/v1/tenants/{tenant_id}/accounts/{account_id}/suspend", { params, body })
      : client.POST("/api/v1/tenants/{tenant_id}/accounts/{account_id}/deactivate", { params, body }),
  );
}

export const reimpostaPassword = (client: Client, tenantId: string, id: string, versione: number) =>
  azione(() =>
    client.POST("/api/v1/tenants/{tenant_id}/accounts/{account_id}/reset-password", {
      params: { path: { tenant_id: tenantId, account_id: id }, header: { "if-match": ifMatch(versione) } },
    }),
  );

export const reimpostaTotp = (client: Client, tenantId: string, id: string, versione: number, motivo: string, identitaVerificata: true) =>
  azione(() =>
    client.POST("/api/v1/tenants/{tenant_id}/accounts/{account_id}/reset-totp", {
      params: { path: { tenant_id: tenantId, account_id: id }, header: { "if-match": ifMatch(versione) } },
      body: { reason_code: motivo, identity_verified: identitaVerificata },
    }),
  );

export const limitaTrattamento = (client: Client, tenantId: string, id: string, versione: number, motivo: MotivoPrivacy) =>
  azione(() =>
    client.POST("/api/v1/tenants/{tenant_id}/accounts/{account_id}/restrict", {
      params: { path: { tenant_id: tenantId, account_id: id }, header: { "if-match": ifMatch(versione) } },
      body: { reason_code: motivo },
    }),
  );

// --- Permessi e deleghe (solo Direzione: il server decide) ---

export const leggiPermessi = (client: Client, tenantId: string, id: string, signal?: AbortSignal) =>
  azione(() =>
    client.GET("/api/v1/tenants/{tenant_id}/accounts/{account_id}/permissions", {
      params: { path: { tenant_id: tenantId, account_id: id } },
      ...(signal ? { signal } : {}),
    }),
  );

export const sostituisciEccezioni = (
  client: Client,
  tenantId: string,
  id: string,
  versione: number,
  exceptions: components["schemas"]["VoceEccezione"][],
) =>
  azione(() =>
    client.PUT("/api/v1/tenants/{tenant_id}/accounts/{account_id}/permission-exceptions", {
      params: { path: { tenant_id: tenantId, account_id: id }, header: { "if-match": ifMatch(versione) } },
      body: { exceptions },
    }),
  );

export const sostituisciDeleghe = (client: Client, tenantId: string, id: string, versione: number, delegations: VoceDelega[]) =>
  azione(() =>
    client.PUT("/api/v1/tenants/{tenant_id}/accounts/{account_id}/delegations", {
      params: { path: { tenant_id: tenantId, account_id: id }, header: { "if-match": ifMatch(versione) } },
      body: { delegations },
    }),
  );
