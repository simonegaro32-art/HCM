// Controlli del programma (W-HUB-034, CA-HUB-034-01, DEC-139): il server ricontrolla da solo le visite il giorno prima e poco
// prima dell'inizio; qui si vede com'e andata, si chiede un controllo subito e si aprono le proposte. Nessuna visita cambia.
import { useCallback, useEffect, useId, useRef, useState } from "react";
import { Messaggio } from "../componenti/moduli";
import { dataIt } from "../richieste/testi";
import { controllaGiorno, elencoControlli, type Controllo } from "../scenari/api";
import Scenari from "../scenari/Scenari";
import { TIPO_CONTROLLO } from "../scenari/testi";
import { quandoSede } from "../trasferimenti/ora";
import type { ContestoHub } from "./contesto";

const domaniDi = (giorno: string) => new Date(Date.parse(`${giorno}T00:00:00Z`) + 86_400_000).toISOString().slice(0, 10);
/** L'ultimo controllo di ogni giorno ancora da venire, dal piu vicino. L'elenco arriva dal piu recente. */
export const ultimi = (items: Controllo[], oggi: string) =>
  items.filter((c, i) => c.service_date >= oggi && items.findIndex((x) => x.service_date === c.service_date) === i).sort((a, b) => (a.service_date < b.service_date ? -1 : 1));

/** `lettura` cambia a ogni rilettura della pagina: si rileggono anche i controlli. */
export default function Controlli({ ctx, oggi, lettura, suCambiato }: { ctx: ContestoHub; oggi: string; lettura: string; suCambiato(): void }) {
  const uid = useId();
  const [voci, setVoci] = useState<Controllo[] | null>(null);
  const [negato, setNegato] = useState(false);
  const [errore, setErrore] = useState<string | undefined>();
  const [fatto, setFatto] = useState<string | undefined>();
  const [occupato, setOccupato] = useState<string | null>(null);
  const [aperta, setAperta] = useState<string | null>(null);
  const [inInvio, setInInvio] = useState(false);
  const viva = useRef(true);
  const titolo = useRef<HTMLHeadingElement>(null);
  const l = useRef(ctx);
  l.current = ctx;
  useEffect(() => { viva.current = true; return () => { viva.current = false; }; }, []);

  const leggi = useCallback(async (s?: AbortSignal) => {
    const e = await elencoControlli(l.current, s);
    if (!viva.current || s?.aborted) return;
    if (e.tipo === "ok") { setVoci(e.dati.items); setErrore(undefined); return; }
    if (e.tipo === "problema" && e.problema.stato === 403) return setNegato(true);
    setErrore(l.current.fallimento(e, "La lettura dei controlli"));
  }, []);
  useEffect(() => {
    const c = new AbortController();
    void leggi(c.signal).catch(() => undefined);
    return () => c.abort();
  }, [leggi, lettura]);

  async function controlla(giorno: string) {
    if (occupato) return;
    setOccupato(giorno);
    setErrore(undefined);
    setFatto(undefined);
    setAperta(null);
    const e = await controllaGiorno(ctx, giorno);
    if (!viva.current) return;
    setOccupato(null);
    if (e.tipo !== "ok") return setErrore(ctx.fallimento(e, "Il controllo"));
    const x = e.dati;
    setFatto(`Fatto: ${x.repeated ? "dall'ultimo controllo non è cambiato niente, vale quello" : "controllo finito"}. Giorno ${dataIt(x.service_date)}: ${x.visits_to_fix === 0 ? "nessuna visita da sistemare" : x.visits_to_fix === 1 ? "una visita da sistemare" : `${x.visits_to_fix} visite da sistemare`}.`);
    suCambiato();
    await leggi();
  }

  if (negato) return null;
  const giorni = ultimi(voci ?? [], oggi);
  return (
    <section className="sezione" aria-labelledby={`${uid}-t`}>
      <h3 id={`${uid}-t`} tabIndex={-1} ref={titolo}>Controllo delle visite confermate</h3>
      <p className="aiuto">Il sistema le ricontrolla da solo il giorno prima e poco prima dell'inizio. Un controllo non cambia nessuna visita.</p>
      <Messaggio testo={fatto} tipo="ok" />
      <Messaggio testo={errore} />
      {!voci && !errore && <p role="status">Caricamento dei controlli…</p>}
      {voci && giorni.length === 0 && <p>Nessun controllo ancora fatto per oggi o per i prossimi giorni.</p>}
      {giorni.length > 0 && (
        <table>
          <caption>L'ultimo controllo di ogni giorno.</caption>
          <thead><tr><th scope="col">Giorno</th><th scope="col">Controllato</th><th scope="col" className="numero">Visite</th><th scope="col" className="numero">Da sistemare</th><th scope="col" className="numero">Da pianificare</th><th scope="col">Azioni</th></tr></thead>
          <tbody>{giorni.map((c) => (
            <tr key={c.id}>
              <th scope="row">{dataIt(c.service_date)}</th>
              <td>{quandoSede(c.started_at, ctx.fuso)}. {TIPO_CONTROLLO[c.kind]}</td>
              <td className="numero">{c.visits_checked}</td>
              <td className="numero">{c.visits_to_fix > 0 ? <strong>{c.visits_to_fix} (!)</strong> : 0}</td>
              <td className="numero">{c.pending_occurrences}</td>
              <td>{c.scenario_search_id ? <button type="button" disabled={inInvio} aria-label={`Vedi come sistemare le visite del ${dataIt(c.service_date)}`} onClick={() => { setFatto(undefined); setAperta(c.scenario_search_id); }}>Vedi come sistemarle</button> : "Nessuna"}</td>
            </tr>
          ))}</tbody>
        </table>
      )}
      <div className="azioni sezione">
        <button type="button" disabled={occupato !== null || inInvio} onClick={() => void controlla(oggi)}>{occupato === oggi ? "Controllo in corso…" : "Controlla oggi"}</button>
        <button type="button" disabled={occupato !== null || inInvio} onClick={() => void controlla(domaniDi(oggi))}>{occupato === domaniDi(oggi) ? "Controllo in corso…" : "Controlla domani"}</button>
      </div>
      {aperta && (
        <Scenari key={aperta} ctx={ctx} avvio={{ t: "leggi", id: aperta }} titolo="Sistemare le visite trovate dal controllo" suInvio={setInInvio}
          suConfermato={(testo) => { setAperta(null); setFatto(testo); titolo.current?.focus(); suCambiato(); }}
          suChiudi={(rileggi) => { setAperta(null); titolo.current?.focus(); if (rileggi) suCambiato(); }} />
      )}
    </section>
  );
}
