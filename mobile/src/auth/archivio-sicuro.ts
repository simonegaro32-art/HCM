import * as SecureStore from "expo-secure-store";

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
