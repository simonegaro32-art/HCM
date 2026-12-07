/**
 * Porta del lavoro offline (W-OFF-001, REQ-OFF-001, CA-OFF-001-01; DEC-28, DEC-29). Logica pura.
 *
 * Decide se un'azione è consentita in base al titolo offline locale (W-OFF-003) e all'operazione aperta:
 * - "evento" (registrazione di un evento di prova) e "apri" (nuova operazione) richiedono SEMPRE un titolo
 *   `valido`, anche con la rete (V1);
 * - "apri" è negata se esiste già un'operazione aperta per l'account (una sola per volta);
 * - "chiudi": con titolo valido è consentita; a titolo scaduto l'operazione aperta si può solo chiudere, entro
 *   TETTO_CHIUSURA_MS dalla scadenza, contati sull'ora del server stimata (V2, DEC-29); con titolo revocato,
 *   assente o non disponibile, o con orologio indietro, è negata e l'operazione resta "da verificare" (V3).
 * La scadenza non cancella mai nulla: la porta decide solo se accodare.
 */
import {
  oraStimata,
  orologioIndietro,
  type Istanti,
  type StatoTitolo,
  type TitoloLocale,
} from "./titolo-offline-pura";

/** Tetto provvisorio (V2) per chiudere un'operazione dopo la scadenza del titolo. Unico punto da cambiare. */
export const TETTO_CHIUSURA_MS = 2 * 60 * 60 * 1000;

export type TipoAzione = "evento" | "apri" | "chiudi";

export interface OperazioneAperta {
  readonly operazioneId: string;
  /** Ora del server stimata all'apertura (ms epoch). */
  readonly apertaIlServerStimato: number;
  /** Grant usato all'apertura, da riportare nella chiusura dopo la scadenza. */
  readonly apertaConGrantId: string;
}

export type MotivoNegato =
  | "scaduto"
  | "revocato"
  | "assente"
  | "non_disponibile"
  | "orologio_indietro"
  | "gia_aperta"
  | "nessuna_operazione"
  | "oltre_tetto"
  | "grant_mancante";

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

export function puoOperare(
  vista: VistaPorta,
  aperta: OperazioneAperta | null,
  tipo: TipoAzione,
  istanti: Istanti,
): DecisionePorta {
  if (tipo === "chiudi") {
    if (aperta === null) return nega("nessuna_operazione");
    if (vista.stato === "valido") return { esito: "consenti" };
    if (vista.stato !== "scaduto") return nega(vista.stato);
    const t = vista.titolo;
    if (t === null || t.revocato) return nega("assente");
    if (orologioIndietro(t, istanti)) return nega("orologio_indietro");
    const dallaScadenza = oraStimata(t, istanti) - t.expiresAt;
    return dallaScadenza <= TETTO_CHIUSURA_MS ? { esito: "solo_chiusura" } : nega("oltre_tetto");
  }
  if (vista.stato !== "valido") {
    const indietro = vista.stato === "scaduto" && vista.titolo !== null && orologioIndietro(vista.titolo, istanti);
    return nega(indietro ? "orologio_indietro" : vista.stato);
  }
  if (tipo === "apri" && aperta !== null) return nega("gia_aperta");
  return { esito: "consenti" };
}

/** Stato dell'operazione aperta per l'interfaccia. */
export type StatoOperazione = "nessuna" | "in_corso" | "solo_chiusura" | "da_verificare";

export function statoOperazione(vista: VistaPorta, aperta: OperazioneAperta | null, istanti: Istanti): StatoOperazione {
  if (aperta === null) return "nessuna";
  const d = puoOperare(vista, aperta, "chiudi", istanti);
  if (d.esito === "consenti") return "in_corso";
  return d.esito === "solo_chiusura" ? "solo_chiusura" : "da_verificare";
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
    case "gia_aperta":
      return "C'è già un'operazione aperta: terminala prima di avviarne un'altra.";
    case "nessuna_operazione":
      return "Non c'è nessuna operazione aperta da terminare.";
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
  "Accesso revocato: le operazioni non inviate restano sul telefono e saranno verificate dall'amministrativo.";

/** Titolo locale revocato senza `device_revoked` (401, 403, grant non più valido): nessuna colpa del lavoro svolto. */
export const MSG_LAVORO_OFFLINE_NON_VALIDO = "Lavoro offline non valido: collegati a internet e accedi di nuovo.";
