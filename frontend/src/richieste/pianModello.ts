// Modello dell'anteprima e conferma (UI-REQ-07): bozza della verifica col paziente per occorrenza, controlli locali
// (solo comodita: il server e autoritativo e rifiuta comunque) e corpo di `POST proposals/{id}/confirm`.
import { daOraLocale } from "../trasferimenti/ora";
import type { Cambio, Canale, CorpoConferma, EsitoVerifica, Impatto, Verifica, VerificaRitardo } from "./pianApi";

export const FINESTRA_PASSATO_MS = 72 * 3600 * 1000;
export const FINESTRA_FUTURO_MS = 5 * 60 * 1000;

export interface BozzaVerifica { canale: Canale | ""; esito: EsitoVerifica | ""; quando: string }
export const verificaVuota = (): BozzaVerifica => ({ canale: "", esito: "", quando: "" });
export type Bozze = Record<string, BozzaVerifica>;
export type ErrorePerOccorrenza = Record<string, string>;

const NON_ACCETTATA = "Il paziente non ha accettato questa data: togli la spunta, la visita non si può confermare.";
const RITARDO_NON_ACCETTATO = "Senza il sì di questo paziente la proposta non si può confermare: chiudi l'anteprima e scegline un'altra.";

/** Controllo di una verifica: il testo dell'errore, o `undefined` se va bene. */
export function erroreVerifica(v: BozzaVerifica | undefined, fuso: string, adesso: number, negata = NON_ACCETTATA): string | undefined {
  if (!v || !v.canale) return "Scegli il canale della verifica col paziente.";
  if (!v.esito) return "Scegli l'esito della verifica col paziente.";
  if (v.esito !== "accettato") return negata;
  const o = daOraLocale(v.quando, fuso);
  if (o.tipo !== "ok") return o.motivo === "inesistente" ? "Questa ora non esiste nel giorno scelto (cambio dell'ora legale)." : "Scrivi data e ora in cui hai sentito il paziente.";
  if (o.istante > adesso + FINESTRA_FUTURO_MS) return "L'ora della verifica è nel futuro: scrivi quando hai sentito il paziente.";
  if (o.istante < adesso - FINESTRA_PASSATO_MS) return "La verifica risale a più di 72 ore fa: senti di nuovo il paziente e scrivi l'ora nuova.";
  return undefined;
}

export type CorpoPronto = { ok: true; corpo: CorpoConferma } | { ok: false; errori: ErrorePerOccorrenza; generale?: string };

/** Corpo della conferma per le occorrenze spuntate: una verifica per ciascuna e una per ogni visita ritardata (bozza ed
 * errore stanno sotto l'id della visita), in ordine stabile (la stessa selezione da lo stesso corpo). */
export function costruisciConferma(cambi: Cambio[], selezione: ReadonlySet<string>, bozze: Bozze, fuso: string, adesso: number, impatti: Impatto[] = []): CorpoPronto {
  const scelte = cambi.filter((c) => selezione.has(c.occurrence_id)).sort((a, b) => (a.proposed_start < b.proposed_start ? -1 : a.proposed_start > b.proposed_start ? 1 : a.occurrence_id < b.occurrence_id ? -1 : 1));
  if (scelte.length === 0) return { ok: false, errori: {}, generale: "Spunta almeno una occorrenza da confermare." };
  const errori: ErrorePerOccorrenza = {};
  const verifiche: Verifica[] = [];
  for (const c of scelte) {
    const b = bozze[c.occurrence_id];
    const e = erroreVerifica(b, fuso, adesso);
    if (e || !b) { errori[c.occurrence_id] = e ?? "Manca la verifica col paziente."; continue; }
    const o = daOraLocale(b.quando, fuso);
    if (o.tipo === "ok" && b.canale && b.esito) verifiche.push({ occurrence_id: c.occurrence_id, channel: b.canale, outcome: b.esito, declared_at: o.iso });
  }
  const ritardi: VerificaRitardo[] = [];
  for (const i of impatti) {
    const b = bozze[i.visit_id];
    const e = erroreVerifica(b, fuso, adesso, RITARDO_NON_ACCETTATO);
    if (e || !b) { errori[i.visit_id] = e ?? "Manca la verifica col paziente."; continue; }
    const o = daOraLocale(b.quando, fuso);
    if (o.tipo === "ok" && b.canale && b.esito) ritardi.push({ visit_id: i.visit_id, channel: b.canale, outcome: b.esito, declared_at: o.iso });
  }
  if (Object.keys(errori).length) return { ok: false, errori };
  return { ok: true, corpo: { selected_occurrence_ids: scelte.map((c) => c.occurrence_id), patient_verifications: verifiche, ...(ritardi.length ? { affected_visit_verifications: ritardi } : {}) } };
}

/** Dopo «Aggiorna proposta»: la selezione resta solo per le occorrenze ancora presenti nella proposta nuova. */
export const selezioneRimasta = (vecchia: ReadonlySet<string>, nuovi: Cambio[]): Set<string> => new Set(nuovi.map((c) => c.occurrence_id).filter((id) => vecchia.has(id)));

const FMT_DATA = (fuso: string) => new Intl.DateTimeFormat("it-IT", { day: "2-digit", month: "2-digit", year: "numeric", timeZone: fuso });
const FMT_ORA = (fuso: string) => new Intl.DateTimeFormat("it-IT", { hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone: fuso });
/** «GG/MM/AAAA» di un istante nel fuso della sede. */
export const dataSede = (iso: string, fuso: string) => FMT_DATA(fuso).format(new Date(iso));
/** «HH:MM» di un istante nel fuso della sede. */
export const oraSede = (iso: string, fuso: string) => FMT_ORA(fuso).format(new Date(iso));
/** «GG/MM/AAAA, HH:MM–HH:MM» dell'intervallo di un cambio. */
export const intervallo = (c: Pick<Cambio, "proposed_start" | "proposed_end">, fuso: string) => `${dataSede(c.proposed_start, fuso)}, ${oraSede(c.proposed_start, fuso)}–${oraSede(c.proposed_end, fuso)}`;
const minuti = (n: number) => `${n} ${n === 1 ? "minuto" : "minuti"}`;
/** Che cosa cambia per una visita ritardata da un'urgenza: sempre rispetto all'orario concordato. */
export const testoImpatto = (i: Pick<Impatto, "agreed_start" | "expected_start" | "delay_minutes">, fuso: string) =>
  `La visita già confermata delle ${oraSede(i.agreed_start, fuso)} comincerebbe alle ${oraSede(i.expected_start, fuso)}, ${minuti(i.delay_minutes)} dopo l'orario concordato`;
/** Il ritardo approvato di una visita confermata; `undefined` se comincia all'orario concordato. */
export function ritardoPrevisto(v: { agreed_start: string; expected_start: string }, fuso: string): { ora: string; minuti: string } | undefined {
  const ms = Date.parse(v.expected_start) - Date.parse(v.agreed_start);
  return ms > 0 ? { ora: oraSede(v.expected_start, fuso), minuti: minuti(Math.ceil(ms / 60_000)) } : undefined;
}
/** Chi va alle visite di una proposta per la serie: nome e numero di visite, da chi ne fa di piu. */
export function operatoriDellaSerie(cambi: Pick<Cambio, "assignments">[], nomi: Record<string, string>): { id: string; nome: string; visite: number }[] {
  const conta = new Map<string, number>();
  for (const c of cambi) for (const id of new Set(c.assignments.map((a) => a.operator_id))) conta.set(id, (conta.get(id) ?? 0) + 1);
  return [...conta].map(([id, visite]) => ({ id, nome: nomi[id] ?? "operatore non in elenco", visite })).sort((a, b) => b.visite - a.visite || a.nome.localeCompare(b.nome, "it") || (a.id < b.id ? -1 : 1));
}
export const minutiDurata = (c: Pick<Cambio, "duration_s">) => Math.round(c.duration_s / 60);
/** Le visite gia confermate dello stesso giro, in parole; `undefined` se la visita ha un'uscita tutta sua. */
export function stessoGiro(c: Pick<Cambio, "other_stops">, fuso: string): string | undefined {
  const altre = c.other_stops ?? [];
  if (altre.length === 0) return undefined;
  const orari = altre.map((t) => `${oraSede(t.start, fuso)}–${oraSede(t.end, fuso)}`).join(", ");
  return altre.length === 1 ? `Nello stesso giro della visita già confermata delle ${orari}` : `Nello stesso giro di ${altre.length} visite già confermate (${orari})`;
}
/** Le altre visite NUOVE della stessa proposta che stanno nello stesso giro, in parole; `undefined` se non ce ne sono. */
export function giroProposto(c: Pick<Cambio, "same_route_occurrence_ids">, cambi: Pick<Cambio, "occurrence_id" | "proposed_start" | "proposed_end">[], fuso: string): string | undefined {
  const ids = new Set(c.same_route_occurrence_ids ?? []);
  const altre = cambi.filter((x) => ids.has(x.occurrence_id)).sort((a, b) => (a.proposed_start < b.proposed_start ? -1 : 1));
  if (altre.length === 0) return undefined;
  const orari = altre.map((x) => `${oraSede(x.proposed_start, fuso)}–${oraSede(x.proposed_end, fuso)}`).join(", ");
  return altre.length === 1 ? `Nello stesso giro di un'altra visita di questa proposta (${orari})` : `Nello stesso giro di altre ${altre.length} visite di questa proposta (${orari})`;
}
