// Scelta della sede (scelte provvisorie U4): con piu sedi la scelta e esplicita e il cambio parte solo dal
// pulsante di conferma. L'ultima sede NON si ricorda tra sessioni.
import { useState } from "react";
import type { Sede } from "../api/accesso";

export interface PropsSceltaSede {
  sedi: Sede[];
  attiva: Sede | null;
  avviso?: string | undefined;
  inCorso: boolean;
  suConferma: (sede: Sede) => void;
  suAnnulla?: (() => void) | undefined;
}

export default function SceltaSede({ sedi, attiva, avviso, inCorso, suConferma, suAnnulla }: PropsSceltaSede) {
  const [scelta, setScelta] = useState<string>("");
  const sede = sedi.find((s) => s.id === scelta);
  return (
    <section className="modulo" aria-labelledby="titolo-sede">
      <h2 id="titolo-sede">{attiva ? "Cambia sede" : "Scegli la sede"}</h2>
      {avviso && <p role="alert" className="messaggio attenzione">{avviso}</p>}
      {attiva && <p>Sede attiva: <strong>{attiva.name}</strong>. Cambiandola, i dati di questa sede vengono chiusi.</p>}
      {sedi.length === 0 ? (
        <p>Nessuna sede disponibile per questo accesso.</p>
      ) : (
        <form onSubmit={(e) => { e.preventDefault(); if (sede && !inCorso) suConferma(sede); }}>
          <fieldset>
            <legend>Sedi disponibili</legend>
            {sedi.map((s) => (
              <label key={s.id} className="opzione">
                <input type="radio" name="sede" value={s.id} checked={scelta === s.id} onChange={() => setScelta(s.id)} />
                {s.name} ({s.code})
              </label>
            ))}
          </fieldset>
          <div className="azioni">
            <button type="submit" className="primaria" disabled={!sede || inCorso}>
              {inCorso ? "Cambio sede in corso…" : sede ? `Conferma sede ${sede.name}` : "Conferma sede"}
            </button>
            {suAnnulla && <button type="button" disabled={inCorso} onClick={suAnnulla}>Annulla</button>}
          </div>
        </form>
      )}
    </section>
  );
}
