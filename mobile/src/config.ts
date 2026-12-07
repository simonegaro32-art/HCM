/**
 * Indirizzo del server HCM. Vuoto = non configurato: l'accesso fallisce con un messaggio, mai verso un default.
 * Expo inserisce nel bundle solo `process.env.EXPO_PUBLIC_*` scritto con il punto: niente parentesi quadre.
 */
export const URL_API: string = (process.env.EXPO_PUBLIC_HCM_API_URL ?? "").replace(/\/+$/, "");
