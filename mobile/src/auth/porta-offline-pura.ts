/**
 * Porta del lavoro offline (W-OFF-001, REQ-OFF-001, CA-OFF-001-01; DEC-28, DEC-29, DEC-41). Logica pura.
 *
 * Decide se si può registrare qualcosa, in base al titolo offline locale (W-OFF-003):
 * - "nuova" (una visita ancora da fare, una voce della checklist) richiede SEMPRE un titolo `valido`, anche con la rete (V1);
 * - "aperta" (una visita su cui si è già arrivati): con titolo valido è consentita; a titolo scaduto si può ancora portarla a
 *   termine, entro TETTO_CHIUSURA_MS dalla scadenza, contati sull'ora del server stimata (V2, DEC-41); con titolo revocato,
 *   assente o non disponibile, o con orologio indietro, è negata (V3).
 * La scadenza non cancella mai nulla: la porta decide solo se accodare.
 */
import {
  oraStimata,
  orologioIndietro,
  type Istanti,
  type StatoTitolo,
  type TitoloLocale,
} from "./titolo-offline-pura";

/** Tetto (V2, DEC-41) per portare a termine una visita aperta dopo la scadenza del titolo. Unico punto da cambiare. */
export const TETTO_CHIUSURA_MS = 2 * 60 * 60 * 1000;

export type TipoAzione = "nuova" | "aperta";

export type MotivoNegato = "scaduto" | "revocato" | "assente" | "non_disponibile" | "orologio_indietro" | "oltre_tetto" | "grant_mancante";

export type DecisionePorta =
  | { readonly esito: "consenti" }
  | { readonly esito: "solo_chiusura" }
  | { readonly esito: "nega"; readonly motivo: MotivoNegato };

/** Ciò che serve alla porta: lo stato del titolo e, se c'è, il titolo stesso (per scadenza e grant). */
export interface VistaPorta {
  readonly stato: StatoTitolo;
  readonly titolo: TitoloLocale | null;
}

const nega = (motivo: MotivoNegato): DecisionePorta => ({ esito: "nega", motivo });

export function puoOperare(vista: VistaPorta, tipo: TipoAzione, istanti: Istanti): DecisionePorta {
  if (vista.stato === "valido") return { esito: "consenti" };
  if (vista.stato !== "scaduto") return nega(vista.stato);
  const t = vista.titolo;
  if (t === null || t.revocato) return nega("assente");
  if (orologioIndietro(t, istanti)) return nega("orologio_indietro");
  if (tipo === "nuova") return nega("scaduto");
  return oraStimata(t, istanti) - t.expiresAt <= TETTO_CHIUSURA_MS ? { esito: "solo_chiusura" } : nega("oltre_tetto");
}

/** Il contenuto della coda si mostra solo con titolo valido (V5); altrimenti solo i conteggi. */
export function puoMostrareContenuto(vista: VistaPorta): boolean {
  return vista.stato === "valido";
}

/** Gli invii partono solo dopo un handshake riuscito nella stessa connessione (V4) e senza revoca. */
export function puoInviare(handshakeRiuscito: boolean, vista: VistaPorta): boolean {
  return handshakeRiuscito && vista.stato !== "revocato" && vista.stato !== "non_disponibile";
}

/** Messaggi in parole per le azioni negate (UI-PR: niente codici). */
export function testoNegato(motivo: MotivoNegato): string {
  switch (motivo) {
    case "scaduto":
      return "Il lavoro offline è scaduto: collegati a internet per continuare.";
    case "revocato":
      return "Il lavoro offline è stato revocato: contatta l'amministrativo.";
    case "non_disponibile":
      return "Il lavoro offline non è disponibile per questo accesso.";
    case "orologio_indietro":
      return "L'ora del telefono non è corretta: controllala e collegati a internet.";
    case "oltre_tetto":
      return "Il tempo per terminare l'operazione dopo la scadenza è finito. L'operazione resta da verificare con l'amministrativo.";
    case "grant_mancante":
      return "Il lavoro offline non è pronto: collegati a internet.";
    default:
      return "Il lavoro offline non è ancora disponibile: collegati a internet.";
  }
}

/** Testo in Home con accesso revocato (W-OFF-002, DEC-30): i pendenti restano sul telefono, decide l'amministrativo. */
export const MSG_REVOCATO =
  "Accesso revocato: le registrazioni non inviate restano sul telefono e saranno verificate dall'amministrativo.";

/** Titolo locale revocato senza `device_revoked` (401, 403, grant non più valido): nessuna colpa del lavoro svolto. */
export const MSG_LAVORO_OFFLINE_NON_VALIDO = "Lavoro offline non valido: collegati a internet e accedi di nuovo.";
