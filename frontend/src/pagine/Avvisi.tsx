// Centro avvisi (W-LIF-006, W-HUB-004, W-HUB-017; DEC-162). Chi la usa: l'ufficio, per sapere che cosa richiede attenzione in tutte
// le sue sedi. Azione primaria: aprire ciò di cui parla l'avviso. Leggere non è risolvere: un avviso letto resta aperto finché il
// problema c'è. Per lavorare su un'altra sede si passa prima a quella sede, e lo dice il pulsante.
import { useCallback, useEffect, useId, useRef, useState } from "react";
import type { Client } from "../api/client";
import type { Sede } from "../api/accesso";
import { leggiCentro, RILETTURA_AVVISI_MS, segnaGestito, segnaLetto, type Avviso, type Centro, type Filtri } from "../avvisi/api";
import { CATEGORIE, daControllareAMano, dettaglio, GRAVITA, mete, testoErroreAvvisi, titolo } from "../avvisi/testi";
import { Messaggio, Selezione } from "../componenti/moduli";
import type { Meta } from "../hub/contesto";
import type { Esito } from "../operatori/api";
import { oraSede } from "../richieste/pianModello";
import { TESTO_RETE } from "../richieste/testi";
import { quandoSede } from "../trasferimenti/ora";

const PREDEFINITI: Filtri = { stato: "aperto" };

export default function Avvisi({ client, tenantId, attiva, fuso, inCorso, suConteggio, suApri, suNegato, suSedeDiversa, sessioneScaduta }: {
  client: Client; tenantId: string; attiva: Sede | null; /** Fuso in cui dire l'ora dell'aggiornamento. */ fuso: string; /** Cambio di sede in corso. */ inCorso: boolean;
  suConteggio(c: Centro): void;
  /** Passa alla sede dell'avviso, se serve, e apre la destinazione; senza destinazione cambia solo sede. False se il cambio non riesce. */
  suApri(sede: string, meta?: Meta): Promise<boolean>;
  /** La sede di lavoro non è più quella che si credeva. */ suSedeDiversa(): void;
  suNegato(): void; sessioneScaduta(): void;
}) {
  const uid = useId();
  const [filtri, setFiltri] = useState<Filtri>(PREDEFINITI);
  const [dati, setDati] = useState<Centro | null>(null);
  const [errore, setErrore] = useState<string | undefined>();
  const [fatto, setFatto] = useState<string | undefined>();
  const [erroreAzione, setErroreAzione] = useState<string | undefined>(); // la rilettura automatica non lo toglie
  const [negato, setNegato] = useState(false);
  const [invio, setInvio] = useState(false);
  const [daChiudere, setDaChiudere] = useState<string | undefined>();
  const [giro, setGiro] = useState(0);
  const viva = useRef(true);
  const h = useRef<HTMLHeadingElement>(null);
  const su = useRef({ suConteggio, suNegato, sessioneScaduta });
  su.current = { suConteggio, suNegato, sessioneScaduta };
  useEffect(() => { viva.current = true; return () => { viva.current = false; }; }, []);

  const spiega = useCallback((e: Exclude<Esito<unknown>, { tipo: "ok" }>, azione: string): string => {
    if (e.tipo === "scaduta") { su.current.sessioneScaduta(); return "Sessione scaduta. Accedi di nuovo."; }
    return e.tipo === "rete" ? TESTO_RETE(azione) : testoErroreAvvisi(e.problema, azione);
  }, []);

  useEffect(() => {
    let c = new AbortController();
    const leggi = () => {
      c.abort(); // una risposta vecchia non copre una nuova
      c = new AbortController();
      const { signal } = c;
      leggiCentro(client, tenantId, filtri, signal).then((e) => {
        if (signal.aborted) return;
        if (e.tipo === "ok") { setDati(e.dati); setErrore(undefined); su.current.suConteggio(e.dati); return; }
        if (e.tipo === "problema" && e.problema.stato === 403) { setDati(null); setNegato(true); su.current.suNegato(); return; }
        setErrore(spiega(e, "L'aggiornamento degli avvisi"));
      }, () => undefined);
    };
    leggi();
    const t = setInterval(leggi, RILETTURA_AVVISI_MS);
    return () => { clearInterval(t); c.abort(); };
  }, [client, tenantId, filtri, giro, spiega]);

  const cambia = (f: Partial<Filtri>) => { setFatto(undefined); setErroreAzione(undefined); setDaChiudere(undefined); setDati(null); setFiltri((x) => ({ ...x, ...f })); };

  async function letto(a: Avviso) {
    if (invio) return;
    setInvio(true);
    setFatto(undefined);
    setErroreAzione(undefined);
    const e = await segnaLetto(client, tenantId, a);
    if (!viva.current) return;
    setInvio(false);
    if (e.tipo !== "ok") return setErroreAzione(spiega(e, "Il segno di lettura"));
    setFatto("Fatto: avviso segnato come letto. Resta aperto finché il problema c'è.");
    h.current?.focus();
    setGiro((n) => n + 1);
  }
  async function gestito(a: Avviso) {
    if (invio) return;
    setInvio(true);
    setFatto(undefined);
    setErroreAzione(undefined);
    const e = await segnaGestito(client, tenantId, a.site_id, a.id);
    if (!viva.current) return;
    setInvio(false);
    setDaChiudere(undefined);
    h.current?.focus();
    if (e.tipo === "ok") setFatto("Fatto: avviso chiuso per tutti.");
    else setErroreAzione(spiega(e, "La chiusura dell'avviso"));
    if (e.tipo === "problema" && e.problema.code === "contesto_sede_diverso") return suSedeDiversa(); // cambiata in un'altra finestra: torna il pulsante per passarci
    if (e.tipo === "ok" || (e.tipo === "problema" && e.problema.stato !== 409)) setGiro((n) => n + 1);
    else if (e.tipo === "problema") setDati((d) => d && (e.problema.code === "avviso_gia_risolto" ? { ...d, items: d.items.filter((x) => x.id !== a.id) } : d));
  }
  async function apri(a: Avviso, meta?: Meta) {
    if (invio) return;
    setInvio(true);
    setFatto(undefined);
    setErroreAzione(undefined);
    if (meta && !a.read && a.state === "aperto") await segnaLetto(client, tenantId, a).catch(() => undefined); // se non riesce resta da leggere
    const ok = viva.current && (await suApri(a.site_id, meta));
    if (!viva.current) return;
    setInvio(false);
    if (!ok) setErroreAzione(`Errore: il cambio alla sede ${a.site_name} non è riuscito. Riprova.`);
    else if (!meta) { setFatto(`Fatto: adesso lavori nella sede ${a.site_name}.`); h.current?.focus(); }
  }

  if (negato) {
    return (
      <section aria-labelledby={`${uid}-t`}>
        <h2 id={`${uid}-t`}>Avvisi</h2>
        <Messaggio testo="Errore: il tuo accesso non consente di vedere gli avvisi. Se ti servono, chiedilo alla Direzione." />
      </section>
    );
  }
  const righe = dati?.items ?? [];
  const chiusi = filtri.stato === "risolto";
  const filtrato = Boolean(filtri.sede || filtri.gravita || filtri.categoria || filtri.daLeggere || chiusi);
  const fermo = invio || inCorso;
  return (
    <section aria-labelledby={`${uid}-t`}>
      <h2 id={`${uid}-t`} tabIndex={-1} ref={h}>Avvisi di tutte le tue sedi</h2>
      <p>Che cosa richiede attenzione, prima le cose urgenti. Un avviso letto resta aperto finché il problema c'è: quasi tutti si chiudono da soli quando è sistemato.</p>
      {dati && <p>Aperti: <strong>{dati.open_count}</strong>. Da leggere: <strong>{dati.unread_count}</strong>. Urgenti: <strong>{dati.urgent_count}</strong>. Aggiornato alle {oraSede(dati.as_of, fuso)}.</p>}
      <form role="search" aria-label="Filtri degli avvisi" onSubmit={(e) => e.preventDefault()}>
        <fieldset className="filtri" disabled={fermo}>
          <legend>Filtri</legend>
          <Selezione id={`${uid}-st`} etichetta="Stato" valore={filtri.stato} suCambio={(v) => cambia({ stato: v === "risolto" ? "risolto" : "aperto" })} opzioni={[{ valore: "aperto", testo: "Aperti" }, { valore: "risolto", testo: "Chiusi" }]} />
          <Selezione id={`${uid}-se`} etichetta="Sede" valore={filtri.sede ?? ""} suCambio={(v) => cambia({ sede: v || undefined })} vuota="Tutte le mie sedi"
            opzioni={(dati?.sites ?? (attiva ? [{ site_id: attiva.id, site_name: attiva.name, open_count: 0 }] : [])).map((s) => ({ valore: s.site_id, testo: `${s.site_name}${s.open_count ? ` (${s.open_count})` : ""}` }))} />
          <Selezione id={`${uid}-gr`} etichetta="Gravità" valore={filtri.gravita ?? ""} suCambio={(v) => cambia({ gravita: (v || undefined) as Filtri["gravita"] })} vuota="Tutte" opzioni={(Object.keys(GRAVITA) as Avviso["severity"][]).map((valore) => ({ valore, testo: GRAVITA[valore] }))} />
          <Selezione id={`${uid}-ca`} etichetta="Argomento" valore={filtri.categoria ?? ""} suCambio={(v) => cambia({ categoria: CATEGORIE.find((c) => c.valore === v)?.valore })} vuota="Tutti" opzioni={CATEGORIE} />
          <div className="campo"><label><input type="checkbox" checked={filtri.daLeggere ?? false} onChange={(e) => cambia({ daLeggere: e.target.checked })} /> Solo da leggere</label></div>
          <div className="azioni">
            <button type="button" disabled={!filtrato} onClick={() => { setDati(null); setFatto(undefined); setErroreAzione(undefined); setFiltri(PREDEFINITI); }}>Togli i filtri</button>
            <button type="button" onClick={() => { setFatto(undefined); setErroreAzione(undefined); setGiro((n) => n + 1); }}>Aggiorna l'elenco</button>
          </div>
        </fieldset>
      </form>
      <Messaggio testo={fatto} tipo="ok" />
      <Messaggio testo={erroreAzione} />
      <Messaggio testo={errore} />
      {!dati && !errore && <p role="status">Caricamento degli avvisi…</p>}
      {dati && righe.length === 0 && <p role="status">{filtrato ? "Nessun avviso corrisponde ai filtri. Cambia i filtri o toglili." : "Nessun avviso aperto: per ora non c'è nulla da sistemare."}</p>}
      {dati?.truncated && <p>Qui vedi i primi {righe.length}. Usa i filtri per trovare gli altri.</p>}
      {righe.length > 0 && (
        <div className="scorrevole" role="region" aria-label="Elenco degli avvisi" tabIndex={0}>
          <table>
            <caption>{chiusi ? "Avvisi chiusi, dal più recente." : "Avvisi aperti, prima i più gravi."}</caption>
            <thead><tr><th scope="col">Gravità</th><th scope="col">Avviso</th><th scope="col">Sede</th><th scope="col">{chiusi ? "Chiuso il" : "Ultima novità"}</th><th scope="col">Azioni</th></tr></thead>
            <tbody>{righe.map((a) => {
              const altrove = a.site_id !== attiva?.id;
              const idRiga = `${uid}-a-${a.id}`;
              return (
                <tr key={a.id}>
                  <td>{GRAVITA[a.severity]}{!a.read && !chiusi ? <><br /><strong>Da leggere</strong></> : null}</td>
                  <th scope="row" id={idRiga}>
                    {titolo(a)}
                    <div className="aiuto">{dettaglio(a)}</div>
                    {daControllareAMano(a) && <div><strong>{daControllareAMano(a)}</strong></div>}
                    {a.report?.note && <div className="aiuto testo-libero">Nota: {a.report.note}</div>}
                    {a.report && Date.parse(a.report.received_at) - Date.parse(a.report.occurred_at) > 120_000 && <div className="aiuto">Successo il {quandoSede(a.report.occurred_at, a.timezone)}, arrivato il {quandoSede(a.report.received_at, a.timezone)} quando è tornata la rete.</div>}
                  </th>
                  <td>{a.site_name}</td>
                  <td>{quandoSede(chiusi && a.resolved_at ? a.resolved_at : a.last_at, a.timezone)}</td>
                  <td>
                    {daChiudere === a.id ? (
                      <div className="azioni" role="group" aria-label={`Conferma: ${titolo(a)}`}>
                        <p>Te ne sei occupato? L'avviso si chiude per tutti.</p>
                        <button type="button" className="primaria" disabled={fermo} onClick={() => void gestito(a)}>{invio ? "Salvataggio in corso…" : "Conferma: è gestito"}</button>
                        <button type="button" disabled={fermo} onClick={() => setDaChiudere(undefined)}>Torna indietro</button>
                      </div>
                    ) : (
                      <div className="azioni">
                        {mete(a).map((m) => <button key={m.testo} type="button" disabled={fermo} aria-describedby={idRiga} onClick={() => void apri(a, m.meta)}>{m.testo}{altrove ? ` (passa alla sede ${a.site_name})` : ""}</button>)}
                        {!a.read && !chiusi && <button type="button" disabled={fermo} aria-describedby={idRiga} onClick={() => void letto(a)}>Segna come letto</button>}
                        {a.can_resolve && (altrove
                          ? <button type="button" disabled={fermo} aria-describedby={idRiga} onClick={() => void apri(a)}>Passa alla sede {a.site_name} per gestirlo</button>
                          : <button type="button" disabled={fermo} aria-describedby={idRiga} onClick={() => { setFatto(undefined); setDaChiudere(a.id); }}>Segna come gestito</button>)}
                      </div>
                    )}
                  </td>
                </tr>
              );
            })}</tbody>
          </table>
        </div>
      )}
    </section>
  );
}
