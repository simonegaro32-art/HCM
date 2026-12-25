// Il giro di una visita (W-OPT-007, UI-VIS-01): dalla sede, casa per casa, fino al rientro, con il tempo di strada di ogni
// tratto. Solo lettura. Di una visita annullata si vede il giro di allora, e lo si dice. Delle altre visite del giro si vede l'orario, mai il paziente: per quello si apre la visita.
import { oraSede } from "../richieste/pianModello";
import type { VisitaDettaglio } from "./api";

const strada = (viaggio: number | null, margine: number | null) =>
  viaggio === null ? "tempo di strada non calcolabile" : `${viaggio} min di strada${margine ? ` più ${margine} di margine` : ""}`;

export default function Giro({ giro, visita, fuso, fermo, annullata = false, suApri }: { giro: VisitaDettaglio["route_block"]; visita: string; fuso: string; fermo: boolean; annullata?: boolean; suApri(id: string): void }) {
  const n = giro.stops.length;
  return (
    <table>
      <caption>{annullata ? "Il giro com'era prima dell'annullamento (le altre visite possono essere cambiate)" : "Il giro"}: {n === 1 ? "solo questa visita, con partenza e rientro in sede" : `${n} visite di seguito, con lo stesso veicolo e la stessa squadra`}. I tempi di strada sono stimati.</caption>
      <thead><tr><th scope="col">Tappa</th><th scope="col">Ora</th><th scope="col">Per arrivarci</th></tr></thead>
      <tbody>
        <tr><th scope="row">Partenza dalla sede</th><td>{oraSede(giro.planned_departure, fuso)}</td><td>Punto di partenza</td></tr>
        {giro.stops.map((s, i) => {
          const attesa = i === 0 ? 0 : Math.max(0, Math.floor((Date.parse(s.start) - Date.parse(s.arrival)) / 60_000));
          return (
            <tr key={s.visit_id}>
              <th scope="row">{s.visit_id === visita ? "Questa visita" : `Un'altra visita`}
                {s.visit_id !== visita && <> <button type="button" disabled={fermo} aria-label={`Apri la visita delle ${oraSede(s.start, fuso)}`} onClick={() => suApri(s.visit_id)}>Apri</button></>}
              </th>
              <td>{oraSede(s.start, fuso)}–{oraSede(s.end, fuso)}</td>
              <td>{strada(s.travel_min, s.buffer_min)}{attesa > 0 && s.travel_min !== null ? `, poi ${attesa} min di attesa` : ""}</td>
            </tr>
          );
        })}
        <tr><th scope="row">Rientro in sede</th><td>{oraSede(giro.planned_return, fuso)}</td><td>{strada(giro.return_travel_min, giro.return_buffer_min)}</td></tr>
      </tbody>
    </table>
  );
}
