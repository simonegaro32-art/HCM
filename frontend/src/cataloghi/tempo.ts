// Conversione minuti (interfaccia) <-> secondi (API) per la durata delle prestazioni (W-CFG-007).
// Nell'interfaccia si scrivono minuti; il contratto OpenAPI vuole secondi interi (1-86400).

export const DURATA_MAX_S = 86400;

/** Legge i minuti scritti dall'utente ("45", "1,5") e ritorna i secondi interi, oppure il motivo del rifiuto. */
export function minutiInSecondi(testo: string): { secondi: number } | { errore: string } {
  const t = testo.trim();
  if (!/^\d{1,4}([.,]\d{1,2})?$/.test(t)) return { errore: "Scrivi la durata in minuti con numeri, per esempio 45." };
  const secondi = Math.round(Number(t.replace(",", ".")) * 60);
  if (secondi < 1) return { errore: "La durata deve essere di almeno 1 secondo." };
  if (secondi > DURATA_MAX_S) return { errore: "La durata non può superare 1440 minuti (24 ore)." };
  return { secondi };
}

/** Testo per il campo «minuti» a partire dai secondi dell'API (virgola decimale se non sono minuti interi). */
export function secondiInMinutiCampo(secondi: number): string {
  const m = secondi / 60;
  return Number.isInteger(m) ? String(m) : String(Math.round(m * 100) / 100).replace(".", ",");
}

/** Testo leggibile: «45 min», «1 min 30 s». */
export function secondiInParole(secondi: number): string {
  const m = Math.floor(secondi / 60);
  const s = secondi % 60;
  if (s === 0) return `${m} min`;
  return m === 0 ? `${s} s` : `${m} min ${s} s`;
}
