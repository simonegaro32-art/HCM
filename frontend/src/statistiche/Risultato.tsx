// Il risultato di un calcolo sul periodo (UI-REP-01, UI-REP-02, UI-REP-04): un gruppo per volta, nell'ordine scelto da chi guarda. Ogni numero
// dice su quanti fatti è calcolato; un dato che manca si dice a parole. Nessun calcolo qui.
import { Fragment, useMemo } from "react";
import { Messaggio } from "../componenti/moduli";
import { MOTIVI_ESECUZIONE } from "../hub/testi";
import { testoMotivoAnnulla } from "../richieste/varTesti";
import {
  ESITI, euro, GRUPPI, gruppoDi, mancaSempre, NASCOSTO, nomeRiga, ore, percento, PERCHE_MANCA, SENZA_FILTRI, suCheCosa, suVisite, testoMancanti, valore, visiteNote,
  type Definizione, type EsitoStatistiche, type Gruppo, type Misura, type PerPrestazione, type Qualifica,
} from "./api";
import { Barre } from "./Grafici";
import type { Pannello } from "./scelte";

const testoMotivo = (esito: string, codice: string) => {
  const t = esito === "annullata" ? testoMotivoAnnulla(codice) : ((MOTIVI_ESECUZIONE as Record<string, string>)[codice] ?? "motivo non indicato");
  return t.charAt(0).toUpperCase() + t.slice(1);
};

export interface Riga { m: Misura; d: Definizione }
/** Le righe di un gruppo che hanno un senso, e i nomi di ciò che il programma non può dare in nessun periodo. */
export function righeDi(gruppo: Gruppo, misure: Misura[], perChiave: Map<string, Definizione>): { righe: Riga[]; mancano: { motivo: string; titolo: string; perche: string; nomi: string[] }[] } {
  const tutte = misure.flatMap((m) => { const d = perChiave.get(m.metric_key); return d && gruppoDi(m, d) === gruppo ? [{ m, d }] : []; });
  // con un filtro sulle visite questi gruppi non hanno numeri: lo dice una frase sola, sotto
  const righe = tutte.filter(({ m }) => !mancaSempre(m) && !(SENZA_FILTRI.includes(gruppo) && m.quality.reason === "filter_not_supported"));
  const mancano = PERCHE_MANCA.flatMap((p) => { const nomi = tutte.filter(({ m }) => mancaSempre(m) && m.quality.reason === p.motivo).map(({ m, d }) => nomeRiga(m, d)); return nomi.length ? [{ ...p, nomi }] : []; });
  return { righe, mancano };
}
export const FRASE_COSTI = "I costi sono stime: il piano confermato per le tariffe che hai inserito. Non sono paghe, fatture o contabilità.";
export const FRASE_MARGINI = "Qui c'è tutto il costo delle visite con appuntamento nel periodo, anche se il giro comincia prima o finisce dopo. Per questo i numeri possono essere diversi da quelli dei giri.";
export const FRASE_FILTRI = "Operatori, mezzi, viaggi e costi dei giri non dipendono da prestazione, priorità o tipo di richiesta: togli i filtri per vederli.";
/** Gli esiti delle visite, in barre: quelli di `KPI-VIS-04`…`08`, che insieme fanno le visite confermate. */
const IN_BARRE = ["KPI-VIS-04", "KPI-VIS-05", "KPI-VIS-06", "KPI-VIS-07", "KPI-VIS-08"];

export default function Risultato({ esito, definizioni, pannelli, filtrato }: { esito: EsitoStatistiche; definizioni: Definizione[]; pannelli: Pannello[]; filtrato: boolean }) {
  const perChiave = useMemo(() => new Map(definizioni.map((d) => [d.metric_key, d])), [definizioni]);
  return (
    <>
      {pannelli.filter((p) => p.visible).map(({ panel: gruppo }) => {
        if (gruppo === "motivi") return esito.reasons && <PerMotivo key={gruppo} righe={esito.reasons} />;
        const titolo = GRUPPI.find((g) => g.gruppo === gruppo)?.titolo ?? "";
        const { righe, mancano } = righeDi(gruppo, esito.results, perChiave);
        if (righe.length === 0 && mancano.length === 0) return null;
        return (
          <Fragment key={gruppo}>
            {gruppo === "costi" && righe.length > 0 && <p>{FRASE_COSTI}</p>}
            {gruppo === "margini" && righe.length > 0 && <p>{FRASE_MARGINI}</p>}
            {gruppo === "margini" && righe.length > 0 && esito.missing_rates && <Mancanti {...testoMancanti(esito.missing_rates)} />}
            {gruppo === "esiti" && esito.results.some((m) => m.metric_key === "KPI-VIS-03" && m.value) && (
              <Barre titolo="Esiti delle visite confermate" righe={righe.filter(({ m }) => IN_BARRE.includes(m.metric_key)).map(({ m, d }) => ({ nome: nomeRiga(m, d), valore: m.value, testo: valore(m) }))} />
            )}
            {righe.length > 0 && (
              <div className="tabella-statistiche">
                <table>
                  <caption>{titolo}</caption>
                  <thead><tr><th scope="col">Indicatore</th><th scope="col" className="numero">Valore</th><th scope="col">Su che cosa è calcolato</th></tr></thead>
                  <tbody>
                    {righe.map(({ m, d }, i) => (
                      <tr key={`${m.metric_key}-${m.measure}`}>
                        <th scope="row">{nomeRiga(m, d)}{righe[i - 1]?.d !== d && <p className="aiuto">{d.definition}</p>}</th>
                        <td className="numero">{valore(m)}</td>
                        <td>{suCheCosa(m)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            {mancano.map((x) => <p key={x.motivo} className="aiuto">{x.titolo}: {x.nomi.map((t) => t.charAt(0).toLowerCase() + t.slice(1)).join(", ")}. {x.perche}</p>)}
            {gruppo === "margini" && esito.services && <PerPrestazioni righe={esito.services} definizione={perChiave.get("KPI-ECO-09")?.definition} />}
            {gruppo === "operatori" && esito.qualifications && <PerQualifica righe={esito.qualifications} definizione={perChiave.get("KPI-RIS-08")?.definition} />}
          </Fragment>
        );
      })}
      {filtrato && <p>{FRASE_FILTRI}</p>}
    </>
  );
}


function PerMotivo({ righe }: { righe: NonNullable<EsitoStatistiche["reasons"]> }) {
  return (
    <>
      <h3>Perché le visite non sono state completate</h3>
      {righe.length === 0 ? <p>Nessuna visita annullata, interrotta o non eseguita nel periodo.</p> : (
        <div className="tabella-statistiche">
          <table>
            <caption>Motivi</caption>
            <thead><tr><th scope="col">Esito</th><th scope="col">Motivo</th><th scope="col" className="numero">Visite</th><th scope="col" className="numero">Parte di quell'esito</th></tr></thead>
            <tbody>
              {righe.map((r) => (
                <tr key={`${r.outcome}-${r.reason_code}`}>
                  <th scope="row">{ESITI[r.outcome]}</th><td>{testoMotivo(r.outcome, r.reason_code)}</td><td className="numero">{r.count.toLocaleString("it-IT")}</td>
                  <td className="numero">{r.share.toLocaleString("it-IT", { minimumFractionDigits: 1, maximumFractionDigits: 1 })}%</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

/** Il numero, o perché non c'è: quello di una persona sola non si mostra, né quello che lo farebbe ricavare. */
const cella = (q: Qualifica, campo: Qualifica["hidden"][number], scrivi: (x: number | null) => string) => (q.hidden.includes(campo) ? NASCOSTO : scrivi(q[campo]));

function PerQualifica({ righe, definizione }: { righe: Qualifica[]; definizione: string | undefined }) {
  if (righe.length === 0) return <p>Nessuna qualifica con ore lavorabili o visite nel periodo.</p>;
  return (
    <>
      <div className="tabella-statistiche">
        <table>
          <caption>Operatori per qualifica</caption>
          <thead>
            <tr>
              <th scope="col">Qualifica</th><th scope="col" className="numero">Persone</th><th scope="col" className="numero">Ore lavorabili</th><th scope="col" className="numero">Parte impegnata</th>
              <th scope="col" className="numero">Ore di visita previste</th><th scope="col" className="numero">Ore di visita svolte</th>
            </tr>
          </thead>
          <tbody>
            {righe.map((q, i) => (
              <tr key={`${q.name}-${i}`}>
                <th scope="row">{q.name}</th><td className="numero">{q.people.toLocaleString("it-IT")}</td>
                <td className="numero">{cella(q, "available_hours", ore)}</td><td className="numero">{cella(q, "saturation", percento)}</td><td className="numero">{cella(q, "planned_service_hours", ore)}</td>
                <td className="numero">{cella(q, "actual_service_hours", ore)}{visiteNote(q) && <span className="aiuto">{visiteNote(q)}</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="aiuto">{definizione}</p>
      {righe.some((q) => q.hidden.length > 0) && <p className="aiuto">«Non mostrato»: il numero riguarda una persona sola, o permetterebbe di ricavare quello di una persona sola.</p>}
    </>
  );
}

export function Mancanti({ costi, ricavi }: { costi: string; ricavi: string }) {
  return (
    <>
      {costi && <Messaggio testo={`Attenzione: per completare i costi manca ${costi}. Inseriscilo da «Tariffe per costi e ricavi».`} />}
      {ricavi && <p>Senza un ricavo, tutto il periodo o in parte: {ricavi}. Il margine non conta quelle visite.</p>}
    </>
  );
}

function PerPrestazioni({ righe, definizione }: { righe: PerPrestazione[]; definizione: string | undefined }) {
  if (righe.length === 0) return <p>Nessuna visita chiusa nel periodo, quindi niente costi per prestazione.</p>;
  const cellaSoldi = (valore: string, note: number, tutte: number) => <td className="numero">{valore}{note > 0 && suVisite(note, tutte) && <span className="aiuto">{suVisite(note, tutte)}</span>}</td>;
  return (
    <>
      <div className="tabella-statistiche prestazioni">
        <table>
          <caption>Per prestazione</caption>
          <thead>
            <tr>
              <th scope="col">Prestazione</th><th scope="col" className="numero">Visite completate</th><th scope="col" className="numero">Costo medio</th><th scope="col" className="numero">Ricavo</th>
              <th scope="col" className="numero">Margine</th><th scope="col" className="numero">Margine in percentuale</th><th scope="col" className="numero">Costo delle visite non riuscite</th>
            </tr>
          </thead>
          <tbody>
            {righe.map((p, i) => (
              <tr key={`${p.name}-${i}`}>
                <th scope="row">{p.name}</th><td className="numero">{p.completed.toLocaleString("it-IT")}</td>
                {cellaSoldi(euro(p.mean_cost), p.cost_count, p.completed)}{cellaSoldi(euro(p.revenue), p.revenue_count, p.completed)}{cellaSoldi(euro(p.margin), p.margin_count, p.completed)}
                <td className="numero">{percento(p.margin_rate)}</td>
                {p.unproductive === 0 ? <td className="numero">Nessuna</td> : cellaSoldi(euro(p.unproductive_cost), p.unproductive_count, p.unproductive)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="aiuto">{definizione}</p>
    </>
  );
}
