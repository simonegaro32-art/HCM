import type { Prestazione, Voce } from "../cataloghi/api";
import type { Client } from "../api/client";
import type { Sede } from "../api/accesso";
import type { Esito, Problema } from "./api";

/** Quello che la pagina «Operatori» condivide con elenco, dettaglio e modulo di creazione. */
export interface ContestoOperatori {
  client: Client;
  tenantId: string;
  siteId: string;
  fuso: string;
  /** Qualifiche e prestazioni dell'azienda (cataloghi): servono ai filtri e alla scelta delle qualifiche. */
  qualifiche: Voce[];
  prestazioni: Prestazione[];
  /** Tipi di dotazione dell'azienda (catalogo `equipment-types`): servono alla dotazione standard dell'operatore (DEC-76). */
  dotazioni: Voce[];
  dotazioniStato: "carico" | "ok" | "errore";
  cataloghi: "carico" | "ok" | "errore";
  /** Sedi dell'azienda nell'ambito di chi lavora (nomi nei trasferimenti, scelta della destinazione): vuote se non disponibili. */
  sedi: Sede[];
  sediStato: "carico" | "ok" | "errore";
  /** 401 (esce) e sede non valida (torna alla scelta): ritorna il testo da mostrare; `spiega` sostituisce il testo dei problemi. */
  fallimento(e: Exclude<Esito<unknown>, { tipo: "ok" }>, azione: string, spiega?: (p: Problema, azione: string) => string): string;
  /** La lettura dell'elenco da 403: manca il permesso sulla sede, la pagina si chiude e la voce di menu si nasconde. */
  suNegato(): void;
}

export const etichettaQualifica = (qualifiche: Voce[], id: string, predefinita: string) => qualifiche.find((q) => q.id === id)?.label ?? predefinita;
