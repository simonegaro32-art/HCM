// Confronti e andamento (W-REP-006; STAT-012…014; DEC-202, DEC-203). Ogni colonna e ogni punto è un calcolo del server sui fatti di quel
// periodo o di quella sede; anche la differenza la dà il server, o dice perché non c'è. Nessun giudizio: né frecce, né meglio o peggio, né
// classifiche. Le sedi stanno in ordine di nome.
import { Fragment, useMemo, useState, type ReactNode } from "react";
import { Messaggio, Selezione } from "../componenti/moduli";
import { data, GRUPPI, mancaSempre, nomeRiga, piuGiorni, suCheCosa, testoDifferenza, testoMancanti, valore, valoreAsse, type Definizione, type EsitoStatistiche, type Misura } from "./api";
import { Barre, Linea } from "./Grafici";
import { FRASE_COSTI, FRASE_FILTRI, FRASE_MARGINI, Mancanti, righeDi, type Riga } from "./Risultato";
import { quantiGiorni, type Pannello, type Passo } from "./scelte";

type Parte = NonNullable<EsitoStatistiche["parts"]>[number];
interface Props { esito: EsitoStatistiche; definizioni: Definizione[]; pannelli: Pannello[]; filtrato: boolean }

const chiave = (m: { metric_key: string; measure: string }) => `${m.metric_key} ${m.measure}`;
export const dalAl = (x: { period_start: string; period_end: string }) => `dal ${data(x.period_start)} al ${data(piuGiorni(x.period_end, -1))}`;
const Cella = ({ m }: { m: Misura | undefined }) => <td className="numero">{m ? <>{valore(m)}{suCheCosa(m) && <span className="aiuto">{suCheCosa(m)}</span>}</> : "Non calcolabile"}</td>;

/** Una tabella per gruppo, nell'ordine scelto, con le colonne di chi chiama. */
function Gruppi({ esito, definizioni, pannelli, filtrato, colonne, celle }: Props & { colonne: string[]; celle: (r: Riga) => ReactNode }) {
  const perChiave = useMemo(() => new Map(definizioni.map((d) => [d.metric_key, d])), [definizioni]);
  return (
    <>
      {pannelli.filter((p) => p.visible).map(({ panel: gruppo }) => {
        if (gruppo === "motivi") return null;
        const { righe, mancano } = righeDi(gruppo, esito.results, perChiave);
        if (righe.length === 0 && mancano.length === 0) return null;
        return (
          <Fragment key={gruppo}>
            {gruppo === "costi" && righe.length > 0 && <p>{FRASE_COSTI}</p>}
            {gruppo === "margini" && righe.length > 0 && <p>{FRASE_MARGINI}</p>}
            {righe.length > 0 && (
              <div className="tabella-statistiche confronto">
                <table>
                  <caption>{GRUPPI.find((g) => g.gruppo === gruppo)?.titolo}</caption>
                  <thead><tr><th scope="col">Indicatore</th>{colonne.map((c, i) => <th key={i} scope="col" className="numero">{c}</th>)}</tr></thead>
                  <tbody>{righe.map((r) => <tr key={chiave(r.m)}><th scope="row">{nomeRiga(r.m, r.d)}</th>{celle(r)}</tr>)}</tbody>
                </table>
              </div>
            )}
            {mancano.map((x) => <p key={x.motivo} className="aiuto">{x.titolo}: {x.nomi.map((t) => t.charAt(0).toLowerCase() + t.slice(1)).join(", ")}. {x.perche}</p>)}
          </Fragment>
        );
      })}
      {filtrato && <p>{FRASE_FILTRI}</p>}
      <p className="aiuto">Motivi, qualifiche e prestazioni una per una si vedono con «I numeri del periodo», insieme a che cosa vuol dire ogni indicatore.</p>
    </>
  );
}

/** Le tariffe che mancano in tutto il confronto, una volta ciascuna: una può mancare solo nell'altro periodo. */
function TariffeMancanti({ esito }: { esito: EsitoStatistiche }) {
  const tutte = [esito.missing_rates, ...(esito.parts ?? []).map((x) => x.missing_rates)].flatMap((x) => x ?? []);
  const una = [...new Map(tutte.map((t) => [`${t.kind} ${t.name}`, t])).values()];
  if (una.length === 0) return null;
  return <><Mancanti {...testoMancanti(una)} />{esito.parts?.some((x) => x.differences) && <p>Una tariffa serve per le date di tutti e due i periodi.</p>}</>;
}
const SENZA_ESITO = "Una visita senza un esito non è ancora contata fra quelle completate, interrotte o non eseguite: registrarlo più tardi cambia questi numeri.";

export function DuePeriodi(p: Props) {
  const altro = p.esito.parts?.[0];
  const misure = useMemo(() => new Map(altro?.results.map((m) => [chiave(m), m])), [altro]);
  const diverse = useMemo(() => new Map(altro?.differences?.map((d) => [chiave(d), d])), [altro]);
  if (!altro) return null;
  const qui = quantiGiorni(p.esito.period_start, p.esito.period_end), li = quantiGiorni(altro.period_start, altro.period_end);
  return (
    <>
      <p>Confronto con il periodo {dalAl(altro)}. La differenza è questo periodo meno l'altro: non dice se è meglio o peggio.</p>
      {qui !== li && <p>I due periodi non durano uguale: {qui} {qui === 1 ? "giorno" : "giorni"} questo, {li} {li === 1 ? "giorno" : "giorni"} l'altro. I totali ne risentono.</p>}
      {altro.period_state !== "concluso" && <Messaggio testo="Attenzione: il periodo con cui confronti non è ancora finito. I suoi numeri cambieranno." />}
      {[misure, new Map(p.esito.results.map((m) => [chiave(m), m]))].some((x) => (x.get("KPI-VIS-08 count")?.value ?? 0) > 0) && <p>{SENZA_ESITO}</p>}
      <TariffeMancanti esito={p.esito} />
      <Gruppi {...p} colonne={["Questo periodo", "L'altro periodo", "Differenza"]} celle={({ m }) => {
        const d = diverse.get(chiave(m));
        return <><Cella m={m} /><Cella m={misure.get(chiave(m))} /><td className="numero">{d ? testoDifferenza(d, m) : "Non calcolabile"}</td></>;
      }} />
    </>
  );
}

export function FraSedi(p: Props & { /** L'indicatore da cui si arriva: il primo nel grafico. */ indicatore: string }) {
  const parti = useMemo(() => p.esito.parts ?? [], [p.esito]);
  const perSede = useMemo(() => parti.map((x) => new Map(x.results.map((m) => [chiave(m), m]))), [parti]);
  const perChiave = useMemo(() => new Map(p.definizioni.map((d) => [d.metric_key, d])), [p.definizioni]);
  const righe = p.pannelli.filter((x) => x.visible).flatMap(({ panel }) => (panel === "motivi" ? [] : righeDi(panel, p.esito.results, perChiave).righe));
  const [scelto, setScelto] = useState("");
  const r = righe.find((x) => chiave(x.m) === scelto) ?? righe.find((x) => x.m.metric_key === p.indicatore) ?? righe[0];
  return (
    <>
      <p>Una colonna per sede, in ordine di nome. «Tutte insieme» è calcolato sui fatti di tutte le sedi scelte: una percentuale non è la media delle sedi, e chi ha lavorato in due sedi conta una volta sola.</p>
      {r && (
        <>
          <div className="filtri"><Selezione id="stat-grafico" etichetta="Indicatore nel grafico" valore={chiave(r.m)} suCambio={setScelto} opzioni={righe.map((x) => ({ valore: chiave(x.m), testo: nomeRiga(x.m, x.d) }))} /></div>
          <Barre titolo={`${nomeRiga(r.m, r.d)}, sede per sede`} righe={parti.map((x, i) => { const m = perSede[i]?.get(chiave(r.m)); return { nome: x.site?.name ?? "", valore: m?.value ?? null, testo: m ? valore(m) : "Non calcolabile", nota: m ? suCheCosa(m) : "" }; })} />
        </>
      )}
      <TariffeMancanti esito={p.esito} />
      <Gruppi {...p} colonne={[...parti.map((x) => x.site?.name ?? ""), "Tutte insieme"]} celle={({ m }) => <>{perSede.map((x, i) => <Cella key={i} m={x.get(chiave(m))} />)}<Cella m={m} /></>} />
    </>
  );
}

const MESI = ["gen", "feb", "mar", "apr", "mag", "giu", "lug", "ago", "set", "ott", "nov", "dic"];
const MESI_INTERI = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre", "ottobre", "novembre", "dicembre"];
/** «ott 26» sotto al grafico, «ottobre 2026» in tabella; un pezzo più corto di un mese dice i suoi giorni. */
export function nomiPezzo(x: Parte, passo: Passo): { breve: string; nome: string } {
  const [anno = "", mese = "", giorno = ""] = x.period_start.split("-");
  if (passo === "giorno") return { breve: `${giorno}/${mese}`, nome: data(x.period_start) };
  const intero = passo === "mese" && giorno === "01" && x.period_end.endsWith("-01");
  return { breve: passo === "mese" ? `${MESI[Number(mese) - 1]} ${anno.slice(2)}` : `${giorno}/${mese}`, nome: intero ? `${MESI_INTERI[Number(mese) - 1]} ${anno}` : dalAl(x) };
}

export function Andamento({ esito, definizioni, passo }: { esito: EsitoStatistiche; definizioni: Definizione[]; passo: Passo }) {
  const parti = esito.parts ?? [];
  const perChiave = new Map(definizioni.map((d) => [d.metric_key, d]));
  const righe = esito.results.flatMap((m) => { const d = perChiave.get(m.metric_key); return d && !mancaSempre(m) ? [{ m, d }] : []; });
  const d = righe[0]?.d;
  if (!d) return <p>Questo indicatore non ha numeri nel periodo.</p>;
  const pezzi = parti.map((x) => ({ x, nomi: nomiPezzo(x, passo), misure: new Map(x.results.map((m) => [chiave(m), m])) }));
  return (
    <>
      <p>{d.label}. {d.definition}</p>
      {d.basis === "estimated" && <p>{FRASE_COSTI}</p>}
      {d.group === "esiti" && <p>{SENZA_ESITO}</p>}
      <TariffeMancanti esito={esito} />
      {righe.map((r) => (
        <Linea key={chiave(r.m)} titolo={nomeRiga(r.m, r.d)} scrivi={(v) => valoreAsse(v, r.m)} punti={pezzi.map(({ x, nomi, misure }) => {
          const m = misure.get(chiave(r.m));
          // di un pezzo che deve ancora cominciare si disegna solo ciò che è già previsto: uno zero sembrerebbe un calo
          const valoreP = x.period_state === "futuro" && !r.d.forward_measures.includes(r.m.measure) ? null : (m?.value ?? null);
          return { ...nomi, valore: valoreP, testo: m ? valore(m) : "Non calcolabile", aperto: x.period_state !== "concluso" || m?.quality.status === "partial" };
        })} />
      ))}
      <div className="tabella-statistiche confronto">
        <table>
          <caption>Andamento</caption>
          <thead><tr><th scope="col">Periodo</th>{righe.map((r) => <th key={chiave(r.m)} scope="col" className="numero">{nomeRiga(r.m, r.d)}</th>)}</tr></thead>
          <tbody>
            {pezzi.map(({ x, nomi, misure }) => (
              <tr key={x.period_start}><th scope="row">{nomi.nome}{x.period_state !== "concluso" && <span className="aiuto"> {x.period_state === "futuro" ? "Non ancora cominciato" : "Non ancora finito"}</span>}</th>{righe.map((r) => <Cella key={chiave(r.m)} m={misure.get(chiave(r.m))} />)}</tr>
            ))}
            <tr><th scope="row">Tutto il periodo</th>{righe.map((r) => <Cella key={chiave(r.m)} m={r.m} />)}</tr>
          </tbody>
        </table>
      </div>
      <p className="aiuto">«Tutto il periodo» è calcolato sui fatti, non sommando o facendo la media delle righe.</p>
    </>
  );
}
