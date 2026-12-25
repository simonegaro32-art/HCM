// Modello del calendario e della tabella delle visite (W-HUB-002, W-HUB-015): un solo insieme di visite, date e filtri
// condivisi. Le date di una vista salvata sono relative a oggi (o fisse), sempre nel fuso della sede.
import { lunedi, oggiSede, piuGiorni } from "../veicoli/calendario";
import type { CorpoVista, Vista, Visita } from "./api";
import { COLONNE, SENZA_PAZIENTE, STATO_VISITA, testoFattibilita } from "./testi";

export type Filtri = CorpoVista["filters"];
export type Colonna = CorpoVista["columns"][number];
export type Ordine = CorpoVista["sort"];
export interface Impostazioni {
  layout: "giorno" | "settimana";
  /** Primo giorno mostrato (il lunedi per la settimana). */
  data: string;
  stato: "" | Visita["confirmation_state"];
  fattibilita: "" | Visita["feasibility_state"];
  priorita: "" | Visita["priority"];
  operatore: string;
  veicolo: string;
  /** Solo per la ricerca in pagina: non si salva (potrebbe essere un nome). */
  testo: string;
  colonne: Colonna[];
  ordine: { column: Colonna; direction: "asc" | "desc" };
}
export const TUTTE = Object.keys(COLONNE) as Colonna[];
const MASSIMO = 52;
const giorni = (a: string, b: string) => Math.round((Date.parse(b) - Date.parse(a)) / 86_400_000);
const inizioDi = (layout: Impostazioni["layout"], data: string) => (layout === "settimana" ? lunedi(data) : data);

export const partenza = (adesso: number, fuso: string): Impostazioni => ({
  layout: "settimana", data: lunedi(oggiSede(adesso, fuso)), stato: "confermata", fattibilita: "", priorita: "", operatore: "", veicolo: "", testo: "",
  colonne: TUTTE.filter((c) => c !== "durata"), ordine: { column: "inizio", direction: "asc" },
});
export const intervalloDi = (i: Pick<Impostazioni, "layout" | "data">) => ({ da: i.data, a: i.layout === "settimana" ? piuGiorni(i.data, 6) : i.data });
export const giorniDi = (i: Pick<Impostazioni, "layout" | "data">) => (i.layout === "settimana" ? Array.from({ length: 7 }, (_, n) => piuGiorni(i.data, n)) : [i.data]);
export const sposta = (i: Impostazioni, verso: 1 | -1): Impostazioni => ({ ...i, data: piuGiorni(i.data, verso * (i.layout === "settimana" ? 7 : 1)) });
export const conLayout = (i: Impostazioni, layout: Impostazioni["layout"], oggi: string): Impostazioni => {
  const { da, a } = intervalloDi(i);
  // dalla settimana che contiene oggi si passa a oggi, non al lunedi
  return { ...i, layout, data: inizioDi(layout, layout === "giorno" && oggi >= da && oggi <= a ? oggi : i.data) };
};
export const conData = (i: Impostazioni, data: string): Impostazioni => ({ ...i, data: inizioDi(i.layout, data) });

/** Da vista salvata a impostazioni: una data relativa si ricalcola su OGGI. */
export function daVista(v: Pick<Vista, "filters" | "columns" | "sort">, adesso: number, fuso: string): Impostazioni {
  const f = v.filters;
  const layout = f.layout ?? "settimana";
  const scarto = f.offset ?? 0;
  const base = inizioDi(layout, f.fixed_date ?? oggiSede(adesso, fuso));
  return {
    layout, data: f.fixed_date ? base : piuGiorni(base, scarto * (layout === "settimana" ? 7 : 1)),
    stato: f.confirmation ?? "", fattibilita: f.feasibility ?? "", priorita: f.priority ?? "", operatore: f.operator_id ?? "", veicolo: f.vehicle_id ?? "", testo: "",
    colonne: v.columns, ordine: { column: v.sort.column ?? "inizio", direction: v.sort.direction ?? "asc" },
  };
}

/** Scarto da oggi in giorni o settimane; null se la data e troppo lontana per una vista relativa. */
export function scartoDi(i: Pick<Impostazioni, "layout" | "data">, adesso: number, fuso: string): number | null {
  const oggi = inizioDi(i.layout, oggiSede(adesso, fuso));
  const n = Math.round(giorni(oggi, i.data) / (i.layout === "settimana" ? 7 : 1));
  return Math.abs(n) <= MASSIMO ? n : null;
}
export function testoScarto(layout: Impostazioni["layout"], n: number): string {
  if (layout === "giorno") return n === 0 ? "oggi" : n === 1 ? "domani" : n === -1 ? "ieri" : n > 0 ? `tra ${n} giorni` : `${-n} giorni fa`;
  return n === 0 ? "questa settimana" : n === 1 ? "la prossima settimana" : n === -1 ? "la settimana scorsa" : n > 0 ? `tra ${n} settimane` : `${-n} settimane fa`;
}

export function corpoVista(i: Impostazioni, nome: string, predefinita: boolean, relativa: boolean, adesso: number, fuso: string): CorpoVista {
  const n = relativa ? scartoDi(i, adesso, fuso) : null;
  return {
    label: nome, is_default: predefinita, columns: i.colonne, sort: i.ordine,
    filters: {
      layout: i.layout, ...(n === null ? { offset: 0, fixed_date: i.data } : { offset: n }),
      ...(i.stato ? { confirmation: i.stato } : {}), ...(i.fattibilita ? { feasibility: i.fattibilita } : {}), ...(i.priorita ? { priority: i.priorita } : {}),
      ...(i.operatore ? { operator_id: i.operatore } : {}), ...(i.veicolo ? { vehicle_id: i.veicolo } : {}),
    },
  };
}

export const nomeOperatori = (v: Visita) => v.operators.map((o) => o.name).join(", ");
const contiene = (v: Visita, testo: string) => {
  const dove = `${v.patient_name ?? ""} ${v.service_name} ${nomeOperatori(v)} ${v.vehicle?.code ?? ""}`.toLocaleLowerCase("it");
  return testo.toLocaleLowerCase("it").split(/\s+/).filter(Boolean).every((p) => dove.includes(p));
};
export const passa = (v: Visita, i: Impostazioni): boolean =>
  (!i.stato || v.confirmation_state === i.stato) && (!i.fattibilita || (v.confirmation_state === "confermata" && v.feasibility_state === i.fattibilita)) && (!i.priorita || v.priority === i.priorita)
  && (!i.operatore || v.operators.some((o) => o.id === i.operatore)) && (!i.veicolo || v.vehicle?.id === i.veicolo) && (!i.testo.trim() || contiene(v, i.testo));

const chiave: Record<Colonna, (v: Visita) => string | number> = {
  inizio: (v) => Date.parse(v.agreed_start), durata: (v) => v.duration_s, paziente: (v) => v.patient_name ?? SENZA_PAZIENTE, prestazione: (v) => v.service_name, operatori: nomeOperatori,
  veicolo: (v) => v.vehicle?.code ?? "", priorita: (v) => (v.priority === "urgente" ? 0 : 1), stato: (v) => STATO_VISITA[v.confirmation_state], fattibilita: testoFattibilita,
};
export function ordina(righe: Visita[], o: Impostazioni["ordine"]): Visita[] {
  const f = chiave[o.column];
  const verso = o.direction === "asc" ? 1 : -1;
  return righe.slice().sort((x, y) => {
    const [a, b] = [f(x), f(y)];
    const c = typeof a === "number" && typeof b === "number" ? a - b : String(a).localeCompare(String(b), "it", { numeric: true });
    return c * verso || Date.parse(x.agreed_start) - Date.parse(y.agreed_start) || (x.id < y.id ? -1 : 1);
  });
}
