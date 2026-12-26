/**
 * Indirizzo del server HCM. Vuoto = non configurato: l'accesso fallisce con un messaggio, mai verso un default.
 * Expo inserisce nel bundle solo `process.env.EXPO_PUBLIC_*` scritto con il punto: niente parentesi quadre.
 */
export const URL_API: string = (process.env.EXPO_PUBLIC_HCM_API_URL ?? "").replace(/\/+$/, "");

/**
 * Posizione di PROVA (DEC-168): solo nell'APK di prova si può dire a mano «sono qui», per vedere come l'app suggerisce l'arrivo.
 * Nessun GPS: quello vero resta spento finché non c'è la verifica giuridica (SV-27).
 */
export const POSIZIONE_PROVA: boolean = process.env.EXPO_PUBLIC_HCM_POSIZIONE_PROVA === "1";
