import type { Destinatario } from "./messaggi/messaggi-pura";

export type Rotte = {
  Principale: undefined;
  Visita: { id: string };
  /** Proporre alla sede l'indirizzo corretto di una visita. */
  Indirizzo: { id: string };
  Coda: undefined;
  Avvisi: undefined;
  /** La sezione Chat aperta da una visita: «indietro» riporta alla visita. */
  Messaggi: undefined;
  /** Messaggi con tutto l'ufficio, o con una persona sola. */
  Conversazione: { con: Destinatario };
  /** Cercare nei propri messaggi e negli annunci. */
  Ricerca: undefined;
  /** Annunci della sede: elenco e archivio, poi uno intero. */
  Annunci: undefined;
  Annuncio: { id: string };
  Segnala: { tipo: "imprevisto" | "fine_turno"; /** La visita da cui si segnala. */ visita?: string };
};

export type RotteAccesso = {
  Accesso: undefined;
};
