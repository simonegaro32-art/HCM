import * as SecureStore from "expo-secure-store";

import type { ArchivioIdentita, ArchivioInstallazione, ArchivioRevocaPendente, ArchivioTitolo } from "./gestore-pura";
import type { ArchivioRefresh } from "./sessione-pura";
import { creaArchiviPerAmbito, type ContenitoreChiavi } from "./ambiti-pura";
import { leggiFlag, type ArchivioFlagWipe } from "./wipe-pura";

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

const contenitore: ContenitoreChiavi = {
  leggi: (k) => SecureStore.getItemAsync(k, OPZIONI),
  salva: (k, v) => SecureStore.setItemAsync(k, v, OPZIONI),
  cancella: (k) => SecureStore.deleteItemAsync(k, OPZIONI),
};
const perAmbito = creaArchiviPerAmbito(contenitore);

/** Titolo offline per tenant+account: un altro account non lo legge. Stesso archivio sicuro del refresh. */
export const archivioTitolo: ArchivioTitolo = perAmbito.titolo;

/** Wipe: titoli e marcature di revoca di tutti gli account del telefono (indice persistente, vedi ambiti-pura). */
export const cancellaTitoliERevoche = perAmbito.cancellaTutti;

const NOME_INSTALLAZIONE = "hcm.installazione.v1";

/** Identificativo dell'installazione (UUID casuale): non dipende dall'account e non lascia il dispositivo se non nell'handshake. */
export const archivioInstallazione: ArchivioInstallazione = {
  leggi: () => SecureStore.getItemAsync(NOME_INSTALLAZIONE, OPZIONI),
  salva: (v) => SecureStore.setItemAsync(NOME_INSTALLAZIONE, v, OPZIONI),
};

/** Marcatura in sospeso per tenant+account (W-OFF-002): sopravvive al riavvio. */
export const archivioRevocaPendente: ArchivioRevocaPendente = perAmbito.revoca;

const NOME_WIPE = "hcm.wipe.ripresa.v1";

/** Flag di ripresa del wipe (W-SEC-007): sopravvive alla chiusura dell'app; non contiene dati personali. */
export const archivioFlagWipe: ArchivioFlagWipe = {
  leggi: async () => leggiFlag(await SecureStore.getItemAsync(NOME_WIPE, OPZIONI)),
  salva: (f) => SecureStore.setItemAsync(NOME_WIPE, JSON.stringify(f), OPZIONI),
  cancella: () => SecureStore.deleteItemAsync(NOME_WIPE, OPZIONI),
};
