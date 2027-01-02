// «Il mio profilo» (DEC-220): uscita, disponibilita per le urgenze e impostazioni del proprio account, in un posto solo.
import type { ComponentProps } from "react";
import type { Presenza } from "../messaggi/usoUrgenze";
import { testoDisponibile } from "../messaggi/urgenze";
import { NOMI } from "../testi/parole";
import Account from "./Account";

export default function Profilo({ nome, presenza, suEsci, ...account }: ComponentProps<typeof Account> & { nome: string; presenza: Presenza | null; suEsci(): void }) {
  return (
    <>
      <h1>{NOMI.mio}</h1>
      <div className="riga-profilo">
        <p>Sei entrato come <strong>{nome}</strong>.</p>
        <button type="button" onClick={suEsci}>Esci</button>
      </div>
      {presenza && (presenza.io || presenza.errore) && (
        <section className="riga-profilo" aria-labelledby="titolo-disponibilita">
          <div>
            <h2 id="titolo-disponibilita">Disponibilità per le urgenze</h2>
            <p>Per le urgenze sei: <strong>{presenza.errore || !presenza.io ? "non aggiornato, il server non risponde" : testoDisponibile(presenza.io)}</strong></p>
          </div>
          {presenza.io && <button type="button" disabled={presenza.inCorso} onClick={() => void presenza.cambia(!presenza.io!.unavailable)}>{presenza.io.unavailable ? "Torna disponibile" : "Non sono disponibile"}</button>}
        </section>
      )}
      <Account {...account} />
    </>
  );
}
