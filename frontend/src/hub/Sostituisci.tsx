// Sostituire una persona nel giro di una visita (W-STA-010, CA-STA-010-01): chi esce e chi entra. Il server prova quella sola
// sostituzione su tutto il giro, a orari e veicolo fermi, e la propone come uno scenario: nulla cambia prima della conferma.
import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { Selezione } from "../componenti/moduli";
import type { Nomi } from "../conflitti/api";
import type { CorpoRicerca } from "../scenari/api";
import Scenari, { type ContestoScenari } from "../scenari/Scenari";
import type { VisitaDettaglio } from "./api";

export default function Sostituisci({ ctx, visita: v, nomi, suFatto, suChiudi, suInvio }: {
  ctx: ContestoScenari; visita: VisitaDettaglio; nomi: Nomi; suFatto(testo: string): void; suChiudi(rileggi: boolean): void; suInvio(attivo: boolean): void;
}) {
  const uid = useId();
  const [esce, setEsce] = useState(v.operators.length === 1 ? v.operators[0]!.id : "");
  const [entra, setEntra] = useState("");
  const [errori, setErrori] = useState<{ esce?: string; entra?: string }>({});
  const [ricerca, setRicerca] = useState<{ corpo: CorpoRicerca; n: number } | null>(null);
  const titolo = useRef<HTMLHeadingElement>(null);
  useEffect(() => titolo.current?.focus(), []);
  const altri = Object.entries(nomi.operatori).filter(([id]) => !v.operators.some((o) => o.id === id)).map(([valore, testo]) => ({ valore, testo })).sort((a, b) => a.testo.localeCompare(b.testo, "it"));

  function cerca(ev: FormEvent) {
    ev.preventDefault();
    const err = { ...(esce ? {} : { esce: "scegli chi esce." }), ...(entra ? {} : { entra: "scegli chi entra." }) };
    setErrori(err);
    if (!esce || !entra) return document.getElementById(`${uid}-${esce ? "entra" : "esce"}`)?.focus();
    setRicerca((x) => ({ corpo: { visit_ids: [v.id], replaced_operator_id: esce, substitute_operator_id: entra }, n: (x?.n ?? 0) + 1 }));
  }
  return (
    <section className="anteprima" aria-labelledby={`${uid}-t`}>
      <h4 id={`${uid}-t`} tabIndex={-1} ref={titolo}>Sostituire una persona nel giro</h4>
      <form className="modulo modulo-largo" noValidate aria-labelledby={`${uid}-t`} onSubmit={cerca}>
        <p>Vale per tutte le visite del giro non ancora cominciate, agli stessi orari e con lo stesso veicolo.</p>
        <div className="filtri">
          <Selezione id={`${uid}-esce`} etichetta="Chi esce" valore={esce} vuota="Scegli la persona" errore={errori.esce} suCambio={(x) => { setEsce(x); setRicerca(null); }} opzioni={v.operators.map((o) => ({ valore: o.id, testo: o.name }))} />
          <Selezione id={`${uid}-entra`} etichetta="Chi entra" valore={entra} vuota="Scegli la persona" errore={errori.entra} suCambio={(x) => { setEntra(x); setRicerca(null); }} opzioni={altri} aiuto="Il server controlla turno, qualifica, guida e altri impegni." />
        </div>
        <div className="azioni sezione">
          <button type="submit" className="primaria">Controlla la sostituzione</button>
          <button type="button" onClick={() => suChiudi(false)}>Chiudi la sostituzione</button>
        </div>
      </form>
      {ricerca && <Scenari key={ricerca.n} ctx={ctx} avvio={{ t: "cerca", corpo: ricerca.corpo }} titolo="Risultato della sostituzione" suInvio={suInvio} suConfermato={suFatto} suChiudi={(rileggi) => (rileggi ? suChiudi(true) : setRicerca(null))} />}
    </section>
  );
}
