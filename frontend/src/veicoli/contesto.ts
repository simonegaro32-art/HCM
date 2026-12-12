import type { Client } from "../api/client";
import type { Esito } from "../operatori/api";

/** Quello che la pagina «Veicoli» condivide con elenco, dettaglio e modulo di creazione. */
export interface ContestoVeicoli {
  client: Client;
  tenantId: string;
  siteId: string;
  fuso: string;
  /** 401 (esce) e sede non valida (torna alla scelta): ritorna il testo da mostrare. */
  fallimento(e: Exclude<Esito<unknown>, { tipo: "ok" }>, azione: string): string;
  /** La lettura dell'elenco da 403: manca il permesso sulla sede, la pagina si chiude e la voce di menu si nasconde. */
  suNegato(): void;
}
