import type { Trasporto } from "./coda";

/**
 * Il server non espone ancora l'endpoint di sincronizzazione (arriva con i
 * pacchetti funzionali). Fino ad allora ogni invio fallisce come un errore di
 * rete e le voci restano in coda, cifrate sul dispositivo.
 */
export const trasportoNonDisponibile: Trasporto = {
  async invia() {
    throw new Error("endpoint di sincronizzazione non ancora disponibile");
  },
};
