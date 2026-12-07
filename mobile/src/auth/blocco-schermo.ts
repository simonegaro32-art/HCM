import { getEnrolledLevelAsync } from "expo-local-authentication";

/**
 * Livello di blocco schermo del telefono (DEC-45): 0 nessuno, 1 PIN/sequenza/password, 2-3 biometria.
 * Non apre nessuna richiesta di autenticazione e non legge dati biometrici. La decisione è in `valutaBloccoSchermo`.
 */
export const livelloBloccoSchermo = (): Promise<number> => getEnrolledLevelAsync();
