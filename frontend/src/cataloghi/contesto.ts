import type { Client } from "../api/client";
import type { Esito } from "./api";

/** Quello che la pagina «Cataloghi» condivide con le tre schede. */
export interface ContestoCataloghi {
  client: Client;
  tenantId: string;
  /** Solo per mostrare o nascondere i pulsanti: il server decide con 403. */
  puoScrivere: boolean;
  fuso?: string;
  /** Gestisce 401 (esce) e 403 (passa in sola lettura) e ritorna il testo da mostrare. */
  fallimento(e: Exclude<Esito<unknown>, { tipo: "ok" }>): string;
  /** Annuncio di un esito riuscito (area di stato della pagina). */
  annuncia(testo: string): void;
}

export const CODICE_VALIDO = /^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$/;
export const AIUTO_CODICE = "Lettere, numeri, punto, trattino o trattino basso; fino a 32 caratteri. Dopo la creazione non si può cambiare.";

export function controllaCodiceNome(codice: string, nome: string): string | undefined {
  if (!CODICE_VALIDO.test(codice)) return "Il codice deve avere da 1 a 32 caratteri: lettere, numeri, punto, trattino o trattino basso, e iniziare con una lettera o un numero.";
  return controllaNome(nome);
}

export function controllaNome(nome: string): string | undefined {
  const n = nome.trim();
  if (n.length === 0) return "Scrivi il nome.";
  if (n.length > 120) return "Il nome può avere al massimo 120 caratteri.";
  return undefined;
}
