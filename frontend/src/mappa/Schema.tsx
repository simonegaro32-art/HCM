// Disegno dei mezzi, della sede e delle visite. È un aiuto a colpo d'occhio: tutto quello che c'è qui è scritto anche nelle tabelle
// sotto, che bastano da sole a chi usa la tastiera o un lettore di schermo (UI-PR-04).
import type { Mappa, Mezzo } from "./api";
import { ALTEZZA, disegna, LARGHEZZA } from "./schema";

/** Le tappe hanno il numero solo per il mezzo scelto: con tutti i mezzi insieme i numeri si ripeterebbero. */
export default function Schema({ mappa, scelto, descrizione }: { mappa: Mappa; scelto: Mezzo | undefined; descrizione: string }) {
  const mezzi = scelto ? [scelto] : mappa.vehicles;
  const sede = mappa.site_coordinates;
  const d = disegna([
    ...(sede ? [sede] : []),
    ...mezzi.flatMap((m) => [...(m.signal ? [m.signal.coordinates] : []), ...(m.route?.stops ?? []).flatMap((t) => (t.coordinates ? [t.coordinates] : []))]),
  ]);
  if (!d) return <p>Nessun punto da disegnare: mancano le coordinate della sede e delle visite. Vedi l'elenco qui sotto.</p>;
  const s = sede ? d.dove(sede) : null;
  return (
    <figure className="mappa">
      <svg viewBox={`0 0 ${LARGHEZZA} ${ALTEZZA}`} role="img" aria-label={descrizione}>
        {mezzi.map((m) => {
          // senza coordinate di una tappa la linea la salta: l'elenco lo dice
          const tappe = (m.route?.stops ?? []).flatMap((t) => (t.coordinates ? [d.dove(t.coordinates)] : []));
          const giro = s ? [s, ...tappe, s] : tappe;
          return giro.length > 1 ? <polyline key={m.vehicle_id} className="mappa-giro" points={giro.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(" ")} /> : null;
        })}
        {mezzi.flatMap((m) => (m.route?.stops ?? []).map((t, i) => {
          if (!t.coordinates) return null;
          const p = d.dove(t.coordinates);
          return (
            <g key={`${m.vehicle_id}-${t.visit_id}`} className={t.execution_state === "completata" ? "mappa-visita mappa-fatta" : "mappa-visita"}>
              <circle cx={p.x} cy={p.y} r={scelto ? 13 : 7} />
              {scelto && <text x={p.x} y={p.y} dy="0.35em" textAnchor="middle">{i + 1}</text>}
            </g>
          );
        }))}
        {s && <g className="mappa-sede"><rect x={s.x - 11} y={s.y - 11} width={22} height={22} /><text x={s.x} y={s.y} dy="0.35em" textAnchor="middle">S</text></g>}
        {mezzi.map((m) => {
          if (!m.signal) return null;
          const p = d.dove(m.signal.coordinates);
          const aSinistra = p.x > LARGHEZZA * 0.75;
          return (
            <g key={m.vehicle_id} className={m.signal.stale ? "mappa-mezzo mappa-vecchio" : "mappa-mezzo"}>
              <path d={`M${p.x} ${p.y - 13}l13 13l-13 13l-13 -13z`} />
              <text x={p.x + (aSinistra ? -19 : 19)} y={p.y - 14} textAnchor={aSinistra ? "end" : "start"}>{m.code}{m.signal.stale ? " (?)" : ""}</text>
            </g>
          );
        })}
        <g className="mappa-scala">
          <path d={`M16 ${ALTEZZA - 22}v8h${d.scala.lunga.toFixed(1)}v-8`} />
          <text x={20} y={ALTEZZA - 22}>{d.scala.testo}</text>
          <path d={`M${LARGHEZZA - 24} 44v-24m-6 8l6 -8l6 8`} />
          <text x={LARGHEZZA - 24} y={60} textAnchor="middle">N</text>
        </g>
      </svg>
      <figcaption>
        Quadrato con la S: la sede. Rombo pieno: ultima posizione del mezzo. Rombo tratteggiato con (?): segnale vecchio, il mezzo può essere altrove. Cerchi: le visite{scelto ? ", numerate in ordine" : ""}; quelli pieni sono completate.
        Le linee uniscono le tappe in ordine, non sono le strade.
      </figcaption>
    </figure>
  );
}
