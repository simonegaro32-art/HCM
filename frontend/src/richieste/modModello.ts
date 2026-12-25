// Modello della modifica assistita: bozza dei campi e corpo di `POST manual-previews`. Si mandano solo i campi cambiati
// rispetto a quelli di partenza (l'accordo della visita, o lo slot scelto per un'occorrenza): cosi un arrotondamento della
// pagina non diventa una modifica.
import { daOraLocale } from "../trasferimenti/ora";
import { aOraLocale } from "./modello";
import type { CorpoAnteprima } from "./modApi";
import type { Cambio } from "./pianApi";

/** Una visita confermata, oppure un'occorrenza da assegnare a mano partendo da uno slot. */
export type Bersaglio = { visitId: string } | { occurrenceId: string };

export interface BozzaModifica { inizio: string; minuti: string; veicolo: string; operatori: Record<string, string>; conducente: string; domicilio: boolean }

export const minuti = (c: Pick<Cambio, "duration_s">) => String(Math.round(c.duration_s / 60));
/** Posto (non persona) del conducente: resta giusto anche se si cambia chi occupa il posto. */
const postoConducente = (c: Cambio) => c.assignments.find((a) => a.member_role === "conducente")?.occurrence_role_slot_id ?? "";

export const bozzaDa = (c: Cambio, fuso: string, domicilio = false): BozzaModifica => ({
  inizio: aOraLocale(c.proposed_start, fuso),
  minuti: minuti(c),
  veicolo: c.vehicle_id,
  operatori: Object.fromEntries(c.assignments.map((a) => [a.occurrence_role_slot_id, a.operator_id])),
  conducente: postoConducente(c),
  domicilio,
});

const uguale = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);
/** Il giro puo cambiare per un'altra visita: non e una modifica di questa. */
const senzaGiro = ({ planned_departure: _p, planned_return: _r, joined_block_ids: _g, other_stops: _t, ...c }: Cambio) => c;
/** L'accordo di partenza e lo stesso (la fattibilita non conta). */
export const stessoAccordo = (a: Cambio, b: Cambio) => uguale(senzaGiro(a), senzaGiro(b));

/** La visita e cambiata mentre la si modificava: restano solo i campi toccati qui, gli altri seguono l'accordo nuovo. */
export function riporta(bozza: BozzaModifica, vecchio: Cambio, nuovo: Cambio, fuso: string): BozzaModifica {
  const v = bozzaDa(vecchio, fuso);
  const n = bozzaDa(nuovo, fuso);
  return {
    inizio: bozza.inizio === v.inizio ? n.inizio : bozza.inizio,
    minuti: bozza.minuti === v.minuti ? n.minuti : bozza.minuti,
    veicolo: bozza.veicolo === v.veicolo ? n.veicolo : bozza.veicolo,
    operatori: Object.fromEntries(Object.entries(n.operatori).map(([k, x]) => [k, bozza.operatori[k] && bozza.operatori[k] !== v.operatori[k] ? bozza.operatori[k] : x])), // posto per posto
    conducente: bozza.conducente === v.conducente ? n.conducente : bozza.conducente,
    domicilio: bozza.domicilio,
  };
}

/** La squadra e stata toccata (si manda intera). */
export const squadraToccata = (b: BozzaModifica, base: BozzaModifica) => b.conducente !== base.conducente || Object.entries(b.operatori).some(([k, x]) => base.operatori[k] !== x);

/** Nella bozza personale vanno solo i campi toccati: vuoto = come nella visita. Cosi riprenderla non annulla il lavoro altrui. */
export const daSalvare = (b: BozzaModifica, base: BozzaModifica): BozzaModifica => ({
  inizio: b.inizio === base.inizio ? "" : b.inizio,
  minuti: b.minuti === base.minuti ? "" : b.minuti,
  veicolo: b.veicolo === base.veicolo ? "" : b.veicolo,
  operatori: Object.fromEntries(Object.entries(b.operatori).filter(([k, x]) => base.operatori[k] !== x)),
  conducente: b.conducente === base.conducente ? "" : b.conducente,
  domicilio: b.domicilio,
});
export const daRiprendere = (d: BozzaModifica, base: BozzaModifica): BozzaModifica => ({
  inizio: d.inizio || base.inizio,
  minuti: d.minuti || base.minuti,
  veicolo: d.veicolo || base.veicolo,
  operatori: Object.fromEntries(Object.entries(base.operatori).map(([k, x]) => [k, d.operatori[k] || x])),
  conducente: d.conducente && d.conducente in base.operatori ? d.conducente : base.conducente,
  domicilio: d.domicilio,
});

export type Errori = Partial<Record<"inizio" | "minuti" | "operatori", string>>;
export type CorpoPronto = { ok: true; corpo: CorpoAnteprima } | { ok: false; errori: Errori };

/** Controlli di comodo (il server decide comunque) e corpo dell'anteprima. */
export function corpoAnteprima(b: Bersaglio, base: Cambio, bozza: BozzaModifica, fuso: string): CorpoPronto {
  const errori: Errori = {};
  const partenza = bozzaDa(base, fuso);
  let inizio = base.proposed_start;
  if (bozza.inizio !== partenza.inizio) {
    const o = daOraLocale(bozza.inizio, fuso);
    if (o.tipo === "ok") inizio = o.iso;
    else errori.inizio = o.motivo === "inesistente" ? "Questa ora non esiste nel giorno scelto (cambio dell'ora legale)." : "Scrivi data e ora di inizio.";
  }
  const m = /^\d{1,4}$/.test(bozza.minuti) ? Number(bozza.minuti) : 0;
  if (m < 1 || m > 1440) errori.minuti = "Scrivi la durata in minuti, da 1 a 1440.";
  const persone = Object.values(bozza.operatori);
  if (persone.some((p) => !p)) errori.operatori = "Scegli un operatore per ogni posto.";
  else if (new Set(persone).size !== persone.length) errori.operatori = "La stessa persona non può occupare due posti.";
  if (Object.keys(errori).length) return { ok: false, errori };
  const assignments = Object.entries(bozza.operatori).map(([posto, operatore]) => ({
    occurrence_role_slot_id: posto, operator_id: operatore, member_role: posto === bozza.conducente ? ("conducente" as const) : ("passeggero" as const),
  }));
  if ("occurrenceId" in b) return { ok: true, corpo: { occurrence_id: b.occurrenceId, start: inizio, vehicle_id: bozza.veicolo, assignments, use_current_address: false } };
  return {
    ok: true,
    corpo: {
      visit_id: b.visitId,
      use_current_address: bozza.domicilio,
      ...(inizio !== base.proposed_start ? { start: inizio } : {}),
      ...(bozza.minuti !== partenza.minuti ? { duration_s: m * 60 } : {}),
      ...(bozza.veicolo !== base.vehicle_id ? { vehicle_id: bozza.veicolo } : {}),
      ...(squadraToccata(bozza, partenza) ? { assignments } : {}),
    },
  };
}
