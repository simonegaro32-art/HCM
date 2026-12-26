export type Rotte = {
  Principale: undefined;
  Visita: { id: string };
  /** Proporre alla sede l'indirizzo corretto di una visita. */
  Indirizzo: { id: string };
  Coda: undefined;
  Avvisi: undefined;
  Segnala: { tipo: "imprevisto" | "fine_turno"; /** La visita da cui si segnala. */ visita?: string };
};

export type RotteAccesso = {
  Accesso: undefined;
};
