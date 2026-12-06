import * as SecureStore from "expo-secure-store";

import type { ArchivioIdentita } from "./gestore-pura";
import type { ArchivioRefresh } from "./sessione-pura";

const NOME = "hcm.sessione.refresh.v1";
// Android Keystore; THIS_DEVICE_ONLY: il refresh non segue backup o migrazioni su altri dispositivi.
const OPZIONI: SecureStore.SecureStoreOptions = {
  keychainAccessible: SecureStore.WHEN_UNLOCKED_THIS_DEVICE_ONLY,
};

export const archivioSicuro: ArchivioRefresh = {
  leggi: () => SecureStore.getItemAsync(NOME, OPZIONI),
  salva: (refresh) => SecureStore.setItemAsync(NOME, refresh, OPZIONI),
  cancella: () => SecureStore.deleteItemAsync(NOME, OPZIONI),
};

const NOME_IDENTITA = "hcm.sessione.identita.v1";

/** Identità minima dell'account (tenant_id, account_id: non segreti) per legare la coda anche offline. */
export const archivioIdentita: ArchivioIdentita = {
  leggi: () => SecureStore.getItemAsync(NOME_IDENTITA, OPZIONI),
  salva: (v) => SecureStore.setItemAsync(NOME_IDENTITA, v, OPZIONI),
  cancella: () => SecureStore.deleteItemAsync(NOME_IDENTITA, OPZIONI),
};
