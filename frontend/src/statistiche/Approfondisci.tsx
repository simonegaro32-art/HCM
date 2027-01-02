// Approfondire un numero (REQ-REP-006, DEC-208): lo stesso numero nel tempo o sede per sede, oppure tutti i numeri di una sede o di un pezzo
// del periodo. Ogni passo è un calcolo nuovo sui fatti, e si torna indietro. Mai un elenco di visite o di persone.
import { useState } from "react";
import { Messaggio, Selezione } from "../componenti/moduli";
import { GRUPPI, mancaSempre, piuGiorni, type Definizione, type EsitoStatistiche } from "./api";
import { nomiPezzo } from "./Confronti";
import { passoPer, type Passo, type Scelte } from "./scelte";

interface Voce { valore: string; testo: string; passi: { testo: string; scelte: Partial<Scelte> }[] }

/** Dove si può andare da questa risposta. */
export function strade(esito: EsitoStatistiche, definizioni: Definizione[], passo: Passo | null): { etichetta: string; voci: Voce[] } {
  const parti = esito.parts ?? [];
  if (parti[0]?.site) return { etichetta: "Sede", voci: parti.map((x) => ({ valore: x.site?.id ?? "", testo: x.site?.name ?? "", passi: [{ testo: "Vedi i numeri di questa sede", scelte: { mostra: "numeri", sedi: [x.site?.id ?? ""] } }] })) };
  if (passo) {
    return { etichetta: "Parte del periodo", voci: parti.map((x) => ({ valore: x.period_start, testo: nomiPezzo(x, passo).nome, passi: [{ testo: "Vedi i numeri di questo periodo", scelte: { mostra: "numeri", periodo: "date", da: x.period_start, a: piuGiorni(x.period_end, -1) } }] })) };
  }
  const conNumeri = new Set(esito.results.filter((m) => !mancaSempre(m)).map((m) => m.metric_key));
  const voci = GRUPPI.flatMap((g) => definizioni.filter((d) => d.group === g.gruppo && d.comparable && conNumeri.has(d.metric_key)).map((d) => ({
    valore: d.metric_key, testo: `${g.titolo}: ${d.label}`,
    passi: [
      { testo: "Vedi nel tempo", scelte: { mostra: "andamento" as const, indicatore: d.metric_key, passo: passoPer(esito.period_start, esito.period_end) } },
      ...(esito.sites.length > 1 ? [{ testo: "Vedi sede per sede", scelte: { mostra: "sedi" as const, indicatore: d.metric_key } }] : []),
    ],
  })));
  return { etichetta: "Numero", voci };
}

export default function Approfondisci({ esito, definizioni, passo, inCorso, errore, suVai }: {
  esito: EsitoStatistiche; definizioni: Definizione[]; passo: Passo | null; inCorso: boolean; errore: string | undefined; suVai: (s: Partial<Scelte>) => void;
}) {
  const [scelto, setScelto] = useState("");
  const { etichetta, voci } = strade(esito, definizioni, passo);
  const voce = voci.find((v) => v.valore === scelto) ?? voci[0];
  if (!voce) return null;
  return (
    <div className="approfondisci" role="group" aria-labelledby="stat-approfondisci">
      <h3 id="stat-approfondisci">Approfondisci</h3>
      <div className="filtri">
        <Selezione id="stat-dove" etichetta={etichetta} valore={voce.valore} suCambio={setScelto} opzioni={voci} />
        <div className="azioni">{voce.passi.map((p) => <button key={p.testo} type="button" disabled={inCorso} onClick={() => suVai(p.scelte)}>{p.testo}</button>)}</div>
      </div>
      <Messaggio testo={errore} />
    </div>
  );
}
