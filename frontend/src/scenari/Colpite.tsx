// Dopo un'assenza o un guasto: quante visite confermate non si possono piu fare e il passo per riorganizzarle (UI-RES-03/07).
// Registrare il fatto non ha cambiato nessuna visita: qui lo si dice e si propone di cercare gli scenari.
import { useEffect, useRef, useState } from "react";
import { VISITE_MASSIME } from "./api";
import Scenari, { type ContestoScenari } from "./Scenari";

const RILETTO = "Attenzione: la riorganizzazione potrebbe essere già stata confermata. Guarda le visite rimaste da sistemare nella pagina «Conflitti operativi».";

export default function Colpite({ ctx, visite, chi, suConfermato, suRileggi }: { ctx: ContestoScenari; /** `null`: non si e riusciti a leggerle. */ visite: string[] | null; chi: string; suConfermato(testo: string): void; /** Una conferma forse arrivata: la pagina rilegge e questo riquadro si toglie. */ suRileggi(testo: string): void }) {
  const [aperto, setAperto] = useState(false);
  const riga = useRef<HTMLParagraphElement>(null);
  useEffect(() => { riga.current?.focus(); }, []);
  if (visite === null) return <p ref={riga} tabIndex={-1} className="messaggio attenzione">Attenzione: non è stato possibile controllare le visite già confermate. Guarda la pagina «Conflitti operativi».</p>;
  if (visite.length === 0) return <p ref={riga} tabIndex={-1} role="status">Nessuna visita confermata è diventata da sistemare.</p>;
  return (
    <>
      <div className="messaggio attenzione">
        <p ref={riga} tabIndex={-1}>Attenzione: {visite.length === 1 ? "una visita confermata non si può più fare com'è" : `${visite.length} visite confermate non si possono più fare come sono`} senza {chi}. Nessuna è stata cambiata.</p>
        {visite.length > VISITE_MASSIME && <p>Si riorganizzano al massimo {VISITE_MASSIME} visite per volta: si parte dalle prime.</p>}
        {!aperto && <div className="azioni"><button type="button" onClick={() => setAperto(true)}>Cerca come riorganizzarle</button></div>}
      </div>
      {aperto && <Scenari ctx={ctx} avvio={{ t: "cerca", corpo: { visit_ids: visite.slice(0, VISITE_MASSIME) } }} suConfermato={suConfermato} suChiudi={(rileggi) => { if (rileggi) return suRileggi(RILETTO); setAperto(false); setTimeout(() => riga.current?.focus(), 0); }} />}
    </>
  );
}
