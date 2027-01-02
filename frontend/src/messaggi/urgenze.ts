// Messaggi urgenti e disponibilità dell'ufficio (W-CHT-004…007; DEC-175…177): chiamate e testi. Chi è disponibile lo decide il server.
import type { components } from "@hcm/api-types";
import type { Luogo } from "../hub/api";
import { prova, type Problema } from "../operatori/api";
import { quandoSede } from "../trasferimenti/ora";
import type { MessaggioChat } from "./api";
import { testoErroreMessaggi } from "./testi";

type S = components["schemas"];
export type Urgenza = S["UrgVoce"];
export type ElencoUrgenze = S["UrgElenco"];
export type Io = S["UrgIo"];
export type Quadro = S["UrgQuadro"];
type Dove = Pick<Luogo, "client" | "tenantId" | "siteId">;
/** Il segnale dell'hub aperto; il server aspetta tre minuti prima di pensare che sia chiuso (VALORE PROVVISORIO). */
export const SEGNALE_MS = 60_000;
export const ESITO_MASSIMO = 500;
/** L'ora di arrivo è presa poco prima del salvataggio: un elenco letto in mezzo non ha ancora l'urgenza, e non vuol dire che è risolta. */
const MARGINE_MS = 60_000;

const dove = ({ tenantId, siteId }: Pick<Dove, "tenantId" | "siteId">) => ({ tenant_id: tenantId, site_id: siteId });

export const leggiUrgenze = (l: Dove, stato: "aperte" | "risolte" = "aperte", segnale?: AbortSignal) =>
  prova<ElencoUrgenze>(() => l.client.GET("/api/v1/tenants/{tenant_id}/sites/{site_id}/chat/urgent-cases", { params: { path: dove(l), query: { state: stato } }, ...(segnale ? { signal: segnale } : {}) }));
export const leggiQuadro = (l: Dove, segnale?: AbortSignal) =>
  prova<Quadro>(() => l.client.GET("/api/v1/tenants/{tenant_id}/sites/{site_id}/chat/dashboard", { params: { path: dove(l) }, ...(segnale ? { signal: segnale } : {}) }));
export const mandaPresenza = (l: Dove, corpo: S["UrgPresenza"], segnale?: AbortSignal) =>
  prova<Io>(() => l.client.PUT("/api/v1/tenants/{tenant_id}/sites/{site_id}/admin-presence/self", { params: { path: dove(l) }, body: corpo, ...(segnale ? { signal: segnale } : {}) }));

const caso = (l: Dove, u: Urgenza) => ({ path: { ...dove(l), case_id: u.id } });
export const prendi = (l: Dove, u: Urgenza) =>
  prova<Urgenza>(() => l.client.POST("/api/v1/tenants/{tenant_id}/sites/{site_id}/chat/urgent-cases/{case_id}/claim", { params: caso(l, u), body: { version: u.version } }));
export const passa = (l: Dove, u: Urgenza, a: string) =>
  prova<Urgenza>(() => l.client.POST("/api/v1/tenants/{tenant_id}/sites/{site_id}/chat/urgent-cases/{case_id}/reassign", { params: caso(l, u), body: { version: u.version, to_account_id: a } }));
export const risolvi = (l: Dove, u: Urgenza, esito: string) =>
  prova<Urgenza>(() => l.client.POST("/api/v1/tenants/{tenant_id}/sites/{site_id}/chat/urgent-cases/{case_id}/resolve", { params: caso(l, u), body: { version: u.version, outcome: esito } }));

/** Cambia quando cambia una delle urgenze aperte con quell'operatore: allora la conversazione si rilegge. */
export const segno = (e: ElencoUrgenze | null, operatore: string) =>
  (e?.items ?? []).filter((u) => u.operator_id === operatore).map((u) => `${u.id}:${u.version}`).sort().join();

// --- Testi -------------------------------------------------------------------------------------------------------------

const chi = (u: Pick<Urgenza, "assigned_name" | "assigned_to_me">) => (u.assigned_to_me ? "te" : (u.assigned_name ?? "un collega"));

export function statoUrgenza(u: Pick<Urgenza, "state" | "assigned_name" | "assigned_to_me"> & Partial<Pick<Urgenza, "passed_to_me" | "left_without">>): string {
  if (u.state === "risolta") return `Risolta da ${chi(u)}`;
  if (u.state === "in_attesa") return u.left_without ? "In attesa: chi l'aveva in carico non è più disponibile" : "In attesa: nessuno l'ha ancora presa in carico";
  return u.passed_to_me ? "In carico a te: ti è stata passata" : `In carico a ${chi(u)}`;
}

/** Sul messaggio, nella conversazione. Le aperte arrivano ogni pochi secondi: una che non c'è più è stata risolta. */
export function statoNelMessaggio(m: Pick<MessaggioChat, "id" | "urgent">, aperte: ElencoUrgenze | null): string | null {
  if (!m.urgent) return null;
  const adesso = aperte?.items.find((u) => u.message_id === m.id);
  if (adesso) return `Urgente. ${statoUrgenza(adesso)}.`;
  if (m.urgent.state === "risolta") return `Urgente. ${statoUrgenza(m.urgent)}: ${m.urgent.outcome ?? ""}`;
  return aperte && !aperte.truncated && Date.parse(aperte.as_of) - Date.parse(m.urgent.opened_at) > MARGINE_MS ? "Urgente. Risolta." : `Urgente. ${statoUrgenza(m.urgent)}.`;
}

const PASSI: Record<Urgenza["history"][number]["kind"], (h: Urgenza["history"][number]) => string> = {
  aperta: () => "Arrivata",
  presa: (h) => `Presa in carico da ${h.to_name ?? "un collega"}`,
  assegnata: (h) => `Affidata a ${h.to_name ?? "un collega"} da ${h.by_name ?? "un collega"}`,
  passata: (h) => `Passata da ${h.from_name ?? "un collega"} a ${h.to_name ?? "un collega"}; l'ha deciso ${h.by_name ?? "un collega"}`,
  passata_da_sola: (h) => `Passata da sola a ${h.to_name ?? "un collega"}: ${h.from_name ?? "chi l'aveva"} non era più disponibile`,
  rimasta_senza: (h) => `Rimasta senza responsabile: ${h.from_name ?? "chi l'aveva"} non era più disponibile e non c'era nessun altro`,
  risolta: (h) => `Risolta da ${h.by_name ?? "un collega"}`,
};
export const passaggio = (h: Urgenza["history"][number], fuso: string) => `${quandoSede(h.occurred_at, fuso)}: ${PASSI[h.kind](h)}`;

export const inAttesa = (n: number) => (n === 1 ? "1 urgente da prendere in carico" : `${n} urgenti da prendere in carico`);

export function testoDisponibile(io: Io): string {
  if (io.unavailable) return "non disponibile";
  return io.available ? "disponibile" : "in pausa: l'hub è fermo da un po'";
}

export function testoErroreUrgenze(p: Problema, azione: string): string {
  switch (p.code) {
    case "urgenza_gia_presa": return "Errore: se ne sta già occupando un'altra persona. L'elenco è aggiornato.";
    case "urgenza_cambiata": return "Errore: intanto l'urgenza è cambiata. Guarda com'è adesso e riprova.";
    case "urgenza_non_in_carico": return "Errore: la può risolvere solo chi l'ha in carico.";
    case "urgenza_gia_risolta": return "Errore: è già stata risolta. L'elenco è aggiornato.";
    case "non_disponibile": return "Errore: risulti non disponibile per le urgenze. Torna disponibile in Impostazioni, Il mio profilo, e riprova.";
    case "collega_non_disponibile": return "Errore: questa persona non è più disponibile. Scegline un'altra.";
  }
  if (p.stato === 404) return "Errore: l'urgenza non è più disponibile.";
  if (p.stato === 422) return `Errore: il testo non è valido. Scrivi da 1 a ${ESITO_MASSIMO} caratteri.`;
  return testoErroreMessaggi(p, azione);
}
