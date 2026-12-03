import * as Crypto from "expo-crypto";
import * as SecureStore from "expo-secure-store";

import { chiaveValida, inEsadecimale } from "./chiave-pura";

const NOME = "hcm.db.chiave.v1";
// Su Android SecureStore cifra il valore con una chiave dell'Android Keystore.
// THIS_DEVICE_ONLY: la chiave non segue backup o migrazioni su altri dispositivi.
const OPZIONI: SecureStore.SecureStoreOptions = {
  keychainAccessible: SecureStore.WHEN_UNLOCKED_THIS_DEVICE_ONLY,
};

/** Legge la chiave del DB o, al primo avvio, ne crea una casuale da 256 bit. */
export async function chiaveDatabase(): Promise<string> {
  const esistente = await SecureStore.getItemAsync(NOME, OPZIONI);
  if (esistente !== null) {
    if (!chiaveValida(esistente)) throw new Error("chiave del database alterata");
    return esistente;
  }
  const nuova = inEsadecimale(await Crypto.getRandomBytesAsync(32));
  await SecureStore.setItemAsync(NOME, nuova, OPZIONI);
  return nuova;
}
