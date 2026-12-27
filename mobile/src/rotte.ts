import type { Destinatario } from "./messaggi/messaggi-pura";

export type Rotte = {
  Principale: undefined;
  Visita: { id: string };
  /** Proporre alla sede l'indirizzo corretto di una visita. */
  Indirizzo: { id: string };
  Coda: undefined;
  Avvisi: undefined;
  /** Messaggi con tutto l'ufficio, o con una persona sola. */
  Conversazione: { con: Destinatario };
  Segnala: { tipo: "imprevisto" | "fine_turno"; /** La visita da cui si segnala. */ visita?: string };
};

export type RotteAccesso = {
  Accesso: undefined;
};
