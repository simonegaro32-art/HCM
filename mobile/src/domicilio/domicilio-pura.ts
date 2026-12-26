/**
 * Correzione dell'indirizzo proposta da chi è sul posto (W-OPS-012, REQ-OPS-012, DEC-167). Logica pura. Si propone un indirizzo, un
 * punto o tutti e due, anche senza rete; la sede decide. Il punto non viene mai preso di nascosto: lo scrive l'operatore, oppure è la
 * posizione di prova che ha scelto lui.
 */
import { NOTA_MASSIMA, notaPulita, type Correzione, type Indirizzo, type Punto } from "../agenda/agenda-pura";
import { distanzaM, testoDistanza } from "../mappa/mappa-pura";

export const TIPO_CORREZIONE = "address.correction_proposed";

export interface PropostaIndirizzo {
  testo?: { street: string; civic: string; city: string; postal_code?: string | undefined } | undefined;
  punto?: (Punto & { origine: "segno" | "telefono" }) | undefined;
  nota?: string | undefined;
}
/** Che cosa c'è scritto nei campi. */
export interface Bozza { street: string; civic: string; city: string; postal_code: string; punto: string; origine: "segno" | "telefono"; nota: string }

/** Oltre, quasi certamente i due numeri sono scambiati. */
const LONTANO_M = 100_000;
const pulito = (t: string) => t.trim().replace(/\s+/g, " ");

export const bozzaDa = (a: Indirizzo, c: Correzione | null | undefined): Bozza => ({
  street: c?.street ?? a.street, civic: c?.civic ?? a.civic, city: c?.city ?? a.city, postal_code: c?.postal_code ?? a.postal_code ?? "",
  // la nuova prende il posto di quella che la sede deve ancora guardare: il punto già segnalato non si perde
  punto: c?.state === "in_attesa" && c.coordinates ? scriviPunto(c.coordinates) : "", origine: "segno", nota: "",
});

/** «45.4642, 9.1900», come li copia Google Maps: prima nord, poi est. Va bene anche «45,4642 9,1900». */
export function leggiPunto(t: string): Punto | null {
  const m = /^\s*\(?\s*(-?\d{1,2}(?:[.,]\d+)?)\s*(?:,\s+|,(?=-?\d+\.)|;\s*|\s+)(-?\d{1,3}(?:[.,]\d+)?)\s*\)?\s*$/.exec(t);
  if (m === null) return null;
  const [y, x] = [m[1]!, m[2]!].map((n) => Number(n.replace(",", "."))) as [number, number];
  return Math.abs(y) <= 90 && Math.abs(x) <= 180 ? { x, y } : null;
}
export const scriviPunto = (p: Punto) => `${p.y.toFixed(6)}, ${p.x.toFixed(6)}`;

/** La proposta pronta, oppure che cosa manca. Ciò che è uguale a prima non si manda. */
export function preparaProposta(b: Bozza, a: Indirizzo, adesso?: Punto | null): { proposta: PropostaIndirizzo } | { manca: string } {
  const t = { street: pulito(b.street), civic: pulito(b.civic), city: pulito(b.city), postal_code: pulito(b.postal_code) };
  if (!t.street || !t.civic || !t.city) return { manca: "Servono via, numero civico e città." };
  const punto = b.punto.trim() === "" ? undefined : leggiPunto(b.punto);
  if (punto === null) return { manca: "Il punto non si legge. Scrivi due numeri separati da una virgola, per esempio 45.4642, 9.1900." };
  const lontano = punto && adesso ? distanzaM(punto, adesso) : 0;
  if (lontano > LONTANO_M) return { manca: `Il punto è a ${testoDistanza(lontano)} dall'indirizzo di adesso. Controlla: prima il numero nord, poi quello est.` };
  const cambiato = t.street !== a.street || t.civic !== a.civic || t.city !== a.city || t.postal_code !== (a.postal_code ?? "");
  if (!cambiato && punto === undefined) return { manca: "È uguale all'indirizzo di adesso: cambia qualcosa, oppure indica il punto." };
  // il CAP lasciato com'era non vale per un'altra città
  const cap = t.city.toLowerCase() !== a.city.toLowerCase() && t.postal_code === (a.postal_code ?? "") ? "" : t.postal_code;
  return { proposta: { testo: cambiato ? { ...t, postal_code: cap || undefined } : undefined, punto: punto && { ...punto, origine: b.origine }, nota: b.nota } };
}

/** Il contenuto del comando: solo testo, il server rilegge i numeri. */
export function contenutoCorrezione(r: PropostaIndirizzo): Record<string, string> {
  const nota = notaPulita(r.nota)?.slice(0, NOTA_MASSIMA);
  return {
    ...(r.testo ? { street: r.testo.street, civic: r.testo.civic, city: r.testo.city, ...(r.testo.postal_code ? { postal_code: r.testo.postal_code } : {}) } : {}),
    ...(r.punto ? { east: r.punto.x.toFixed(6), north: r.punto.y.toFixed(6), source: r.punto.origine } : {}),
    ...(nota ? { note: nota } : {}),
  };
}
/** La correzione come si vedrà quando la sede l'avrà ricevuta. */
export function correzioneDa(p: Readonly<Record<string, string>>): Correzione {
  return {
    street: p["street"] ?? null, civic: p["civic"] ?? null, city: p["city"] ?? null, postal_code: p["postal_code"] ?? null, state: "in_attesa",
    coordinates: p["east"] !== undefined && p["north"] !== undefined ? { x: Number(p["east"]), y: Number(p["north"]) } : null,
  };
}
export function testoCorrezione(c: Correzione): string {
  const dove = c.street !== null ? `${c.street} ${c.civic ?? ""}`.trim() + (c.city !== null ? `, ${c.city}` : "") : "un punto diverso sulla mappa";
  return c.state === "approvata" ? `La sede ha corretto l'indirizzo del paziente: ${dove}.` : `Avete segnalato un altro indirizzo: ${dove}. La sede deve ancora controllarlo.`;
}
export function testoProposta(come: "inviata" | "in_attesa" | "in_corso"): string {
  const fatto = "Fatto: correzione salvata.";
  if (come === "in_corso") return `${fatto} Invio alla sede in corso…`;
  return come === "in_attesa" ? `${fatto} È salvata sul telefono e parte da sola appena c'è rete.` : `${fatto} La sede l'ha ricevuta e la controlla.`;
}
