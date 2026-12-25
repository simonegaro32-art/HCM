// Modello delle variazioni di una ricorrenza (UI-REQ-08): bozza del modulo, controlli locali (solo comodita: il server e
// autoritativo) e corpo dell'anteprima.
import type { Occorrenza, RigaUscita } from "./api";
import { minutiOra } from "./modello";
import { oraSede } from "./pianModello";
import type { CorpoAnteprimaSerie } from "./varApi";

export type Azione = { tipo: "occorrenza"; occorrenza: Occorrenza } | { tipo: "futuro" } | { tipo: "termine" };
export interface BozzaSerie { data: string; giorni: number[]; da: string; a: string; fineModo: "data" | "conteggio"; fine: string; conteggio: string }
export type ErroriSerie = Partial<Record<"data" | "giorni" | "da" | "a" | "fine", string>>;
const DATA = /^\d{4}-\d{2}-\d{2}$/;

/** Il giorno di domani nella sede (AAAA-MM-GG). */
export function domaniSede(fuso: string, adesso = Date.now()): string {
  const oggi = new Intl.DateTimeFormat("en-CA", { timeZone: fuso, year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date(adesso));
  const d = new Date(`${oggi}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + 1);
  return d.toISOString().slice(0, 10);
}

export function bozzaSerie(azione: Azione, riga: RigaUscita, fuso: string): BozzaSerie {
  const vuota = { data: "", giorni: riga.recurrence?.weekdays ?? [], da: riga.window.start, a: riga.window.end, fineModo: "data" as const, fine: "", conteggio: "" };
  if (azione.tipo !== "occorrenza") return vuota;
  const o = azione.occorrenza;
  const a = oraSede(o.window_end, fuso);
  return { ...vuota, data: o.intended_date, da: oraSede(o.window_start, fuso), a: a === "00:00" ? "24:00" : a };
}

export function corpoSerie(azione: Azione, b: BozzaSerie): { ok: true; corpo: CorpoAnteprimaSerie } | { ok: false; errori: ErroriSerie } {
  const e: ErroriSerie = {};
  if (!DATA.test(b.data)) e.data = "Scrivi la data.";
  if (azione.tipo === "termine") return e.data ? { ok: false, errori: e } : { ok: true, corpo: { termination: { from_date: b.data } } };
  const da = minutiOra(b.da, false);
  const a = minutiOra(b.a, true);
  if (da === null) e.da = "L'inizio della finestra va scritto come HH:MM, ogni 15 minuti (per esempio 08:15).";
  if (a === null) e.a = "La fine della finestra va scritta come HH:MM, ogni 15 minuti (24:00 per fine giornata).";
  else if (da !== null && a <= da) e.a = "La fine della finestra deve essere dopo l'inizio.";
  const window = { start: b.da, end: b.a };
  if (azione.tipo === "occorrenza") {
    return Object.keys(e).length ? { ok: false, errori: e } : { ok: true, corpo: { occurrence: { occurrence_id: azione.occorrenza.id, new_date: b.data, window } } };
  }
  if (b.giorni.length === 0) e.giorni = "Scegli almeno un giorno della settimana.";
  const n = /^\d+$/.test(b.conteggio.trim()) ? Number(b.conteggio.trim()) : 0;
  if (b.fineModo === "data" ? !DATA.test(b.fine) : n < 1 || n > 200) e.fine = b.fineModo === "data" ? "Scrivi la data di fine." : "Il numero di occorrenze va da 1 a 200.";
  else if (b.fineModo === "data" && DATA.test(b.data) && b.fine < b.data) e.fine = "La data di fine è prima della data da cui si cambia.";
  if (Object.keys(e).length) return { ok: false, errori: e };
  const fine = b.fineModo === "data" ? { end_date: b.fine } : { occurrence_count: n };
  return { ok: true, corpo: { future: { from_date: b.data, weekdays: b.giorni.slice().sort((x, y) => x - y), window, ...fine } } };
}
