/**
 * Segnalazioni alla sede (W-APP-007, W-STA-012, DEC-163): un imprevisto o la fine anticipata del turno. Sono informazioni: nessuna
 * telefonata e nessuna visita cambia da qui. Si salvano sul telefono e partono da sole, come ogni altra registrazione.
 */
export type Categoria = "traffico" | "mezzo" | "attrezzatura" | "accesso" | "sicurezza" | "altro";
export type MotivoFine = "motivo_personale" | "mezzo" | "altro";
export type Segnalazione =
  | { tipo: "imprevisto"; categoria: Categoria; nota?: string | undefined; visita?: string | undefined }
  | { tipo: "fine_turno"; motivo: MotivoFine; nota?: string | undefined };

export const TIPO_IMPREVISTO = "incident.reported";
export const TIPO_FINE_TURNO = "shift.ended_early";
export const eSegnalazione = (tipo: string) => tipo === TIPO_IMPREVISTO || tipo === TIPO_FINE_TURNO;

export const CATEGORIE: Record<Categoria, string> = {
  traffico: "Traffico o strada chiusa", mezzo: "Problema col veicolo", attrezzatura: "Problema con l'attrezzatura", accesso: "Non riesco ad arrivare o a entrare", sicurezza: "Non mi sento al sicuro", altro: "Altro",
};
export const MOTIVI_FINE: Record<MotivoFine, string> = { motivo_personale: "Motivo personale", mezzo: "Problema col veicolo", altro: "Altro" };

export const tipoDi = (r: Segnalazione) => (r.tipo === "imprevisto" ? TIPO_IMPREVISTO : TIPO_FINE_TURNO);
export function contenuto(r: Segnalazione, nota: string | undefined): Record<string, string> {
  return {
    ...(r.tipo === "imprevisto" ? { category: r.categoria, ...(r.visita !== undefined ? { visit_id: r.visita } : {}) } : { reason: r.motivo }),
    ...(nota !== undefined ? { note: nota } : {}),
  };
}
/** Che cosa si era segnalato, dal contenuto della voce salvata. */
export function descriviSegnalazione(tipo: string, payload: Readonly<Record<string, string>> | undefined, alle: string): string {
  if (tipo === TIPO_FINE_TURNO) return `Turno finito prima${alle}`;
  const c = CATEGORIE[payload?.["category"] as Categoria];
  return `Imprevisto${alle}${c === undefined ? "" : `: ${c}`}`;
}
export function testoSegnalata(tipo: Segnalazione["tipo"], come: "inviata" | "in_attesa" | "in_corso"): string {
  const fatto = tipo === "imprevisto" ? "Fatto: imprevisto segnalato." : "Fatto: fine turno segnalata.";
  if (come === "in_corso") return `${fatto} Invio alla sede in corso…`;
  if (come === "in_attesa") return `${fatto} È salvata sul telefono e parte da sola appena c'è rete. Se è urgente, chiama la sede.`;
  return tipo === "imprevisto" ? `${fatto} La sede l'ha ricevuta.` : `${fatto} La sede l'ha ricevuta e decide che cosa fare delle visite che restano.`;
}
