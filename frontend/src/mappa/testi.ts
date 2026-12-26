// Testi della mappa dei mezzi: italiano semplice, e mai «è qui» quando il dato è vecchio.
import { dataSede, oraSede } from "../richieste/pianModello";
import type { Mappa, Mezzo } from "./api";

type Giro = NonNullable<Mezzo["route"]>;
export type StatoTappa = Giro["stops"][number]["execution_state"];

export const STATO_TAPPA: Record<StatoTappa, string> = {
  non_applicabile: "Da fare", da_eseguire: "Da fare", arrivata: "Squadra arrivata", in_corso: "In corso", completata: "Completata", interrotta: "Interrotta", non_eseguita: "Non eseguita",
};

/** L'ora, e il giorno quando non è quello dell'aggiornamento: un mezzo può essere fuori da ieri. */
export const oraODi = (iso: string, m: Pick<Mappa, "as_of" | "timezone">) => {
  const giorno = dataSede(iso, m.timezone);
  return giorno === dataSede(m.as_of, m.timezone) ? oraSede(iso, m.timezone) : `${giorno}, ${oraSede(iso, m.timezone)}`;
};

export function testoSegnale(v: Mezzo, m: Mappa): string {
  if (!v.signal) return "Nessun segnale ricevuto: posizione sconosciuta";
  const ora = oraODi(v.signal.observed_at, m);
  return v.signal.stale ? `Attenzione: ultimo segnale alle ${ora}, più vecchio di ${m.stale_after_minutes} minuti. Il mezzo può essere altrove` : `Ricevuto alle ${ora}`;
}

export function testoRientro(g: Giro, m: Mappa): string {
  // con una visita ancora aperta l'ora attesa è «adesso»: non è una previsione
  const ore = g.expected_return !== g.planned_return && Date.parse(g.expected_return) <= Date.parse(m.as_of) ? `Era previsto alle ${oraODi(g.planned_return, m)}, non risulta rientrato` : g.expected_return === g.planned_return ? `Previsto alle ${oraODi(g.planned_return, m)}` : `Previsto alle ${oraODi(g.planned_return, m)}, atteso alle ${oraODi(g.expected_return, m)}`;
  if (g.conflict) return `Attenzione: ${ore[0]!.toLowerCase()}${ore.slice(1)}. ${g.next_departure ? `Il mezzo deve ripartire alle ${oraODi(g.next_departure, m)}: quell'uscita è a rischio` : "L'uscita dopo è a rischio"}`;
  return g.late ? `Attenzione, in ritardo: ${ore[0]!.toLowerCase()}${ore.slice(1)}` : ore;
}
