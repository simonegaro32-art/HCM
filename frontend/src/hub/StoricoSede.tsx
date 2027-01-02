// Storico operativo della sede (W-HUB-012, UI-VIS-10): chi ha fatto che cosa, quando e perche. Sola lettura: nessun
// comando per cambiare o togliere un evento. Il server mostra solo cio che l'accesso consente.
import { NOMI } from "../testi/parole";
import { useEffect, useId, useRef, useState } from "react";
import type { Client } from "../api/client";
import { Messaggio, Selezione } from "../componenti/moduli";
import { leggiNomi, type Nomi } from "../conflitti/api";
import { elencoPazienti, type PazienteRiga } from "../pazienti/api";
import { CampoR } from "../richieste/campi";
import { TESTO_RETE } from "../richieste/testi";
import { inizioGiorno, oggiSede, piuGiorni } from "../veicoli/calendario";
import { leggiStoricoSede, type Evento, type FiltriStorico } from "./api";
import { useHub } from "./contesto";
import Storia from "./Storia";
import { EVENTI } from "./testi";

export const GIORNI_MASSIMI = 31;
interface Campi { da: string; a: string; evento: string; operatore: string; veicolo: string; paziente: string; autore: string }

export default function StoricoSede({ client }: { client: Client }) {
  const ctx = useHub(client);
  const { tenantId, siteId, fuso, fallimento } = ctx;
  const uid = useId();
  const oggi = oggiSede(Date.now(), fuso);
  const [campi, setCampi] = useState<Campi>({ da: piuGiorni(oggi, -6), a: oggi, evento: "", operatore: "", veicolo: "", paziente: "", autore: "" });
  const [nomi, setNomi] = useState<Nomi>({ operatori: {}, veicoli: {} });
  const [autori, setAutori] = useState<Record<string, string>>({});
  const [q, setQ] = useState("");
  const [pazienti, setPazienti] = useState<PazienteRiga[] | null>(null);
  const [errPaz, setErrPaz] = useState<string | undefined>();
  const [errDate, setErrDate] = useState<string | undefined>();
  const [errore, setErrore] = useState<string | undefined>();
  const [carico, setCarico] = useState(false);
  const [esito, setEsito] = useState<{ eventi: Evento[]; etichette: Record<string, string>; seguente: string | null; filtri: FiltriStorico } | null>(null);
  const giro = useRef(0);
  const giroPaz = useRef(0);
  const viva = useRef(true);
  const ctxRef = useRef(ctx);
  ctxRef.current = ctx;

  async function leggi(f: FiltriStorico, cursore?: string) {
    const mio = ++giro.current;
    setCarico(true);
    setErrore(undefined);
    if (!cursore) setEsito(null);
    const e = await leggiStoricoSede(ctxRef.current, f, cursore);
    if (!viva.current || mio !== giro.current) return;
    setCarico(false);
    if (e.tipo !== "ok") return setErrore(ctxRef.current.fallimento(e, "La lettura dello storico"));
    const etichette = e.dati.labels ?? {};
    setEsito((x) => ({
      eventi: cursore && x ? [...x.eventi, ...e.dati.items.filter((n) => !x.eventi.some((y) => y.id === n.id))] : e.dati.items,
      etichette: cursore && x ? { ...x.etichette, ...etichette } : etichette, seguente: e.dati.next_cursor, filtri: f,
    }));
    setAutori((x) => { const n = { ...x }; for (const ev of e.dati.items) if (etichette[ev.actor_account_id]) n[ev.actor_account_id] = etichette[ev.actor_account_id]!; return n; });
  }
  const filtriDa = (c: Campi): FiltriStorico => ({
    da: new Date(inizioGiorno(c.da, fuso)).toISOString(), a: new Date(inizioGiorno(piuGiorni(c.a, 1), fuso)).toISOString(),
    evento: c.evento || undefined, operatore: c.operatore || undefined, veicolo: c.veicolo || undefined, paziente: c.paziente || undefined, autore: c.autore || undefined,
  });
  const primaLettura = useRef(() => void leggi(filtriDa(campi)));
  useEffect(() => {
    viva.current = true;
    const c = new AbortController();
    primaLettura.current();
    void leggiNomi(client, tenantId, siteId, c.signal).then((n) => { if (!c.signal.aborted) setNomi(n); }, () => undefined);
    return () => { viva.current = false; c.abort(); };
  }, [client, tenantId, siteId]);

  function cerca(c: Campi) {
    setErrDate(undefined);
    if (!c.da || !c.a) return setErrDate("Scrivi tutte e due le date.");
    if (c.a < c.da) return setErrDate("La data finale viene prima di quella iniziale.");
    if (piuGiorni(c.da, GIORNI_MASSIMI - 1) < c.a) return setErrDate(`Scegli un periodo di al massimo ${GIORNI_MASSIMI} giorni.`);
    // il server conta le ore: 31 giorni col ritorno all'ora solare durano un'ora in piu
    const f = filtriDa(c);
    if (Date.parse(f.a) - Date.parse(f.da) > GIORNI_MASSIMI * 86_400_000) return setErrDate("Nel periodo cambia l'ora legale e supera di un'ora il massimo: togli un giorno.");
    void leggi(f);
  }
  async function trovaPaziente() {
    const mio = ++giroPaz.current;
    setErrPaz(undefined);
    cambia({ paziente: "" }); // il filtro di prima non resta attivo senza vedersi
    setPazienti(null);
    const e = await elencoPazienti(client, tenantId, siteId, q.trim());
    if (!viva.current || mio !== giroPaz.current) return;
    if (e.tipo === "ok") setPazienti(e.dati.items);
    else setErrPaz(e.tipo === "rete" ? TESTO_RETE("La ricerca") : fallimento(e, "La ricerca del paziente"));
  }
  const cambia = (parte: Partial<Campi>) => setCampi((x) => ({ ...x, ...parte }));
  const opzioni = (o: Record<string, string>) => Object.entries(o).map(([valore, testo]) => ({ valore, testo })).sort((x, y) => x.testo.localeCompare(y.testo, "it"));

  return (
    <section aria-labelledby={`${uid}-t`}>
      <h2 id={`${uid}-t`}>{NOMI.storico}</h2>
      <p>Che cosa è cambiato, chi l'ha fatto, quando e perché. Lo storico si può solo leggere.</p>
      <form role="search" aria-label="Filtri dello storico" noValidate onSubmit={(e) => { e.preventDefault(); cerca(campi); }}>
        <fieldset className="filtri">
          <legend>Periodo e filtri</legend>
          <CampoR id={`${uid}-da`} etichetta="Dal giorno" tipo="date" valore={campi.da} suCambio={(v) => cambia({ da: v })} errore={errDate} />
          <CampoR id={`${uid}-a`} etichetta="Al giorno" tipo="date" valore={campi.a} suCambio={(v) => cambia({ a: v })} />
          <Selezione id={`${uid}-ev`} etichetta="Che cosa" valore={campi.evento} vuota="Tutto" suCambio={(v) => cambia({ evento: v })} opzioni={Object.entries(EVENTI).map(([valore, testo]) => ({ valore, testo }))} />
          <Selezione id={`${uid}-op`} etichetta="Operatore" valore={campi.operatore} vuota="Tutti" suCambio={(v) => cambia({ operatore: v })} opzioni={opzioni(nomi.operatori)} />
          <Selezione id={`${uid}-ve`} etichetta="Veicolo" valore={campi.veicolo} vuota="Tutti" suCambio={(v) => cambia({ veicolo: v })} opzioni={opzioni(nomi.veicoli)} />
          <Selezione id={`${uid}-au`} etichetta="Autore" valore={campi.autore} vuota="Tutti" suCambio={(v) => cambia({ autore: v })} opzioni={opzioni(autori)} aiuto="Chi compare negli eventi già letti." />
        </fieldset>
        <fieldset className="filtri">
          <legend>Paziente (facoltativo)</legend>
          <CampoR id={`${uid}-q`} etichetta="Cerca il paziente" valore={q} suCambio={setQ} />
          <div className="azioni"><button type="button" onClick={() => void trovaPaziente()}>Cerca paziente</button></div>
          {pazienti && (pazienti.length === 0 ? <p role="status">Nessun paziente trovato in questa sede.</p> : <Selezione id={`${uid}-pa`} etichetta="Paziente" valore={campi.paziente} vuota="Tutti" suCambio={(v) => cambia({ paziente: v })} opzioni={pazienti.map((p) => ({ valore: p.id, testo: `${p.last_name} ${p.first_name}` }))} />)}
        </fieldset>
        <Messaggio testo={errPaz} />
        <div className="azioni sezione"><button type="submit" className="primaria" disabled={carico}>{carico ? "Lettura in corso…" : "Mostra lo storico"}</button></div>
      </form>
      <Messaggio testo={errore} />
      {carico && !esito && <p role="status">Caricamento dello storico…</p>}
      {esito && esito.eventi.length === 0 && <p role="status">Nessun evento con questi filtri: allarga il periodo o toglili.</p>}
      {esito && esito.eventi.length > 0 && <div className="scorrevole" role="region" aria-label="Eventi" tabIndex={0}><Storia eventi={esito.eventi} nomi={esito.etichette} fuso={fuso} soggetto didascalia="Eventi della sede, dal più recente." /></div>}
      {esito?.seguente && <button type="button" disabled={carico} onClick={() => void leggi(esito.filtri, esito.seguente!)}>{carico ? "Caricamento…" : "Mostra altri eventi"}</button>}
    </section>
  );
}
