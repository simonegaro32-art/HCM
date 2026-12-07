import * as SecureStore from "expo-secure-store";

import type { Biometria } from "./biometria-pura";

const CANCELLO = "hcm.biometria.cancello.v1";
const PREFERENZA = "hcm.biometria.attiva.v1";
const BASE: SecureStore.SecureStoreOptions = { keychainAccessible: SecureStore.WHEN_UNLOCKED_THIS_DEVICE_ONLY };
const PROTETTO: SecureStore.SecureStoreOptions = {
  ...BASE,
  requireAuthentication: true,
  authenticationPrompt: "Sblocca HCM",
};

/** Elemento-cancello nell'archivio sicuro: il valore non è un segreto, conta l'autenticazione per leggerlo. */
export const biometriaSicura: Biometria = {
  disponibile: () => SecureStore.canUseBiometricAuthentication(),
  async abilitata() {
    return (await SecureStore.getItemAsync(PREFERENZA, BASE)) === "1";
  },
  async attiva() {
    if (!SecureStore.canUseBiometricAuthentication()) throw new Error("biometria non disponibile");
    await SecureStore.setItemAsync(CANCELLO, "1", PROTETTO);
    await SecureStore.setItemAsync(PREFERENZA, "1", BASE);
  },
  async disattiva() {
    await SecureStore.deleteItemAsync(PREFERENZA, BASE);
    try {
      await SecureStore.deleteItemAsync(CANCELLO, BASE);
    } catch {
      /* cancello già invalidato dal sistema (es. nuova biometria registrata) */
    }
  },
  async sblocca() {
    try {
      return (await SecureStore.getItemAsync(CANCELLO, PROTETTO)) === "1";
    } catch {
      return false; // annullato, bloccato, biometria cambiata o non disponibile
    }
  },
};
