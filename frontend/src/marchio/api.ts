// Chiamate di «Logo e nome» (W-CFG-005, UI-CFG-02). Tipi solo dal contratto OpenAPI. Il server e autoritativo:
// nessuna modifica e data per riuscita prima della risposta, nessun permesso e dedotto dal client.
import type { components } from "@hcm/api-types";
import type { Client } from "../api/client";
import { prova, type Esito } from "../cataloghi/api";

export type Marchio = components["schemas"]["Marchio"];
export type { Esito };

export const MAX_LOGO_BYTE = 262144; // 256 KB: aiuto locale, la decisione e del server (TBD-23)

const ifMatch = (versione: number) => `"${versione}"`;
const path = (tenantId: string) => ({ tenant_id: tenantId });

export function leggiMarchio(client: Client, tenantId: string, segnale?: AbortSignal) {
  return prova<Marchio>(() => client.GET("/api/v1/tenants/{tenant_id}/branding", { params: { path: path(tenantId) }, ...(segnale ? { signal: segnale } : {}) }));
}

/** `nome` null o vuoto = torna al nome di registro. */
export function cambiaNome(client: Client, tenantId: string, versione: number, nome: string | null) {
  return prova<Marchio>(() =>
    client.PATCH("/api/v1/tenants/{tenant_id}/branding", {
      params: { path: path(tenantId), header: { "if-match": ifMatch(versione) } },
      body: { display_name: nome },
    }),
  );
}

export function caricaLogo(client: Client, tenantId: string, versione: number, file: Blob) {
  return prova<Marchio>(async () => {
    const byte = await file.arrayBuffer(); // al massimo 256 KB (controllo locale e del server)
    return client.PUT("/api/v1/tenants/{tenant_id}/branding/logo", {
      params: { path: path(tenantId), header: { "if-match": ifMatch(versione) } },
      body: byte as unknown as string, // corpo grezzo image/png
      bodySerializer: (b: unknown) => b as BodyInit,
      headers: { "Content-Type": "image/png" },
    });
  });
}

export function togliLogo(client: Client, tenantId: string, versione: number) {
  return prova<Marchio>(() =>
    client.DELETE("/api/v1/tenants/{tenant_id}/branding/logo", { params: { path: path(tenantId), header: { "if-match": ifMatch(versione) } } }),
  );
}

/** Scarica il logo con il client autenticato (il browser rivalida con ETag). Qualunque errore = nessun logo. */
export async function scaricaLogo(client: Client, tenantId: string, segnale?: AbortSignal): Promise<Blob | null> {
  try {
    const r = await client.GET("/api/v1/tenants/{tenant_id}/branding/logo", {
      params: { path: path(tenantId) },
      parseAs: "blob",
      ...(segnale ? { signal: segnale } : {}),
    });
    if (!r.response.ok) return null;
    const b = r.data as unknown as Blob | undefined;
    return b && b.size > 0 ? b : null;
  } catch {
    return null;
  }
}
