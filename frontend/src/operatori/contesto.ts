import type { Prestazione, Voce } from "../cataloghi/api";
import type { Client } from "../api/client";
import type { Esito } from "./api";

/** Quello che la pagina «Operatori» condivide con elenco, dettaglio e modulo di creazione. */
export interface ContestoOperatori {
  client: Client;
  tenantId: string;
  siteId: string;
  fuso: string;
  /** Qualifiche e prestazioni dell'azienda (cataloghi): servono ai filtri e alla scelta delle qualifiche. */
  qualifiche: Voce[];
  prestazioni: Prestazione[];
  cataloghi: "carico" | "ok" | "errore";
  /** 401 (esce) e sede non valida (torna alla scelta): ritorna il testo da mostrare. */
  fallimento(e: Exclude<Esito<unknown>, { tipo: "ok" }>, azione: string): string;
  /** La lettura dell'elenco da 403: manca il permesso sulla sede, la pagina si chiude e la voce di menu si nasconde. */
  suNegato(): void;
}

export const etichettaQualifica = (qualifiche: Voce[], id: string, predefinita: string) => qualifiche.find((q) => q.id === id)?.label ?? predefinita;
