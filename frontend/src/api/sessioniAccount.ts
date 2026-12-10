// Sessioni e dispositivi di un altro account (W-CFG-003 passo 3; HCM-09 UI-ADM-03). Tipi solo dal contratto OpenAPI.
// Il server e autoritativo (ruolo, ambito, deny, 404 uniforme): nessuna azione e data per riuscita prima della risposta.
import type { components } from "@hcm/api-types";
import { azione, type EsitoAzione } from "./account";
import type { Client } from "./client";

export type SessioneAltrui = components["schemas"]["SessioneAccount"];
export type DispositivoAltrui = components["schemas"]["DispositivoAccount"];
export type StatoWipe = components["schemas"]["StatoWipe"];
export type MotivoDispositivo = components["schemas"]["RichiestaRevocaDispositivo"]["reason_code"];

export interface ElencoConTroncamento<T> {
  items: T[];
  /** Il server ha limitato l'elenco: ce ne sono altri non mostrati. */
  troncato: boolean;
}

export async function sessioniAccount(client: Client, tenantId: string, id: string, signal?: AbortSignal): Promise<EsitoAzione<ElencoConTroncamento<SessioneAltrui>>> {
  const e = await azione(() =>
    client.GET("/api/v1/tenants/{tenant_id}/accounts/{account_id}/sessions", {
      params: { path: { tenant_id: tenantId, account_id: id } },
      ...(signal ? { signal } : {}),
    }),
  );
  return e.tipo === "ok" ? { tipo: "ok", dati: { items: e.dati.items, troncato: e.dati.truncated } } : e;
}

export const revocaSessioneAccount = (client: Client, tenantId: string, id: string, sessionId: string) =>
  azione(() =>
    client.DELETE("/api/v1/tenants/{tenant_id}/accounts/{account_id}/sessions/{session_id}", {
      params: { path: { tenant_id: tenantId, account_id: id, session_id: sessionId } },
    }),
  );

export async function revocaTutteAccount(client: Client, tenantId: string, id: string): Promise<EsitoAzione<number>> {
  const e = await azione(() =>
    client.POST("/api/v1/tenants/{tenant_id}/accounts/{account_id}/sessions/revoke-all", {
      params: { path: { tenant_id: tenantId, account_id: id } },
    }),
  );
  return e.tipo === "ok" ? { tipo: "ok", dati: e.dati.revoked } : e;
}

export async function dispositiviAccount(client: Client, tenantId: string, id: string, signal?: AbortSignal): Promise<EsitoAzione<ElencoConTroncamento<DispositivoAltrui>>> {
  const e = await azione(() =>
    client.GET("/api/v1/tenants/{tenant_id}/accounts/{account_id}/devices", {
      params: { path: { tenant_id: tenantId, account_id: id } },
      ...(signal ? { signal } : {}),
    }),
  );
  return e.tipo === "ok" ? { tipo: "ok", dati: { items: e.dati.items, troncato: e.dati.truncated } } : e;
}

export const revocaDispositivo = (client: Client, tenantId: string, id: string, deviceId: string, motivo: MotivoDispositivo) =>
  azione(() =>
    client.POST("/api/v1/tenants/{tenant_id}/accounts/{account_id}/devices/{device_id}/revoke", {
      params: { path: { tenant_id: tenantId, account_id: id, device_id: deviceId } },
      body: { reason_code: motivo },
    }),
  );

/** Il riconoscimento del rischio e un letterale `true` del contratto: la UI lo invia solo dopo la dichiarazione spuntata. */
export const richiediWipe = (client: Client, tenantId: string, id: string, deviceId: string, motivo: MotivoDispositivo) =>
  azione(() =>
    client.POST("/api/v1/tenants/{tenant_id}/accounts/{account_id}/devices/{device_id}/wipe", {
      params: { path: { tenant_id: tenantId, account_id: id, device_id: deviceId } },
      body: { reason_code: motivo, unsynced_risk_acknowledged: true },
    }),
  );
