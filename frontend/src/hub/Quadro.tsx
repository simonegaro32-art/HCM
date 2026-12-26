// Pagina iniziale della sede (W-HUB-001, UI-HOME-01…06). Chi la usa: l'Amministrativo quando apre l'hub o torna alla scrivania.
// Serve a capire che cosa sistemare adesso: gli avvisi stanno sempre in cima e non si possono nascondere; sotto, i riquadri
// che ognuno ordina per se. I dati si rileggono ogni minuto; se una rilettura non riesce, lo si dice e resta l'ora dei dati.
import { useCallback, useEffect, useId, useRef, useState } from "react";
import type { Client } from "../api/client";
import { Messaggio } from "../componenti/moduli";
import { testoCausa } from "../conflitti/testi";
import { oraSede, ritardoPrevisto } from "../richieste/pianModello";
import { dataIt } from "../richieste/testi";
import { quandoSede } from "../trasferimenti/ora";
import { elencoBozze, leggiDisposizione, leggiQuadro, leggiVisite, salvaDisposizione, type Bozza, type Disposizione, type Quadro as Dati, type Riquadro, type VisiteLette } from "./api";
import { useHub, type Vai } from "./contesto";
import Controlli from "./Controlli";
import { nomeOperatori, ordina } from "./vista";
import { chiusa, ESECUZIONE, MOTIVI_ESECUZIONE, RIQUADRI, SCADENZA, SENZA_PAZIENTE, statoVisita, testoFattibilita } from "./testi";

export const RILETTURA_MS = 60_000;
const PREDEFINITI: Riquadro[] = [
  { panel: "riepilogo", visible: true, wide: false }, { panel: "da_pianificare", visible: true, wide: false }, { panel: "visite", visible: true, wide: true },
  { panel: "operatori", visible: true, wide: false }, { panel: "veicoli", visible: true, wide: false }, { panel: "bozze", visible: true, wide: false },
];
/** Una disposizione salvata prima che nascesse un riquadro nuovo: quello nuovo si aggiunge in fondo. */
const complete = (p: Riquadro[]) => [...p, ...PREDEFINITI.filter((x) => !p.some((y) => y.panel === x.panel))];

export default function Quadro({ client, vai }: { client: Client; vai: Vai }) {
  const ctx = useHub(client);
  const { tenantId, siteId, fuso, fallimento } = ctx;
  const uid = useId();
  const [d, setD] = useState<Dati | null>(null);
  const [visite, setVisite] = useState<VisiteLette | null>(null);
  const [bozze, setBozze] = useState<Bozza[] | null>(null);
  const [errore, setErrore] = useState<string | undefined>();
  const [errVisite, setErrVisite] = useState<string | undefined>();
  const [errBozze, setErrBozze] = useState<string | undefined>();
  const [leggo, setLeggo] = useState(true);
  const [disposizione, setDisposizione] = useState<Disposizione | null>(null);
  const [errDisp, setErrDisp] = useState<string | undefined>();
  const [fatto, setFatto] = useState<string | undefined>();
  const [modulo, setModulo] = useState<Riquadro[] | null>(null);
  const [salvo, setSalvo] = useState(false);
  const inLettura = useRef(false);
  const apriModulo = useRef<HTMLButtonElement>(null);
  const viva = useRef(true);
  const segnaleRef = useRef<AbortSignal | undefined>(undefined);
  const ctxRef = useRef(ctx);
  ctxRef.current = ctx;

  const rileggi = useCallback(async (segnale?: AbortSignal) => {
    if (inLettura.current) return;
    inLettura.current = true;
    setLeggo(true);
    const l = ctxRef.current;
    try {
      const q = await leggiQuadro(l, segnale);
      if (segnale?.aborted) return;
      if (q.tipo !== "ok") {
        setErrore(l.fallimento(q, "L'aggiornamento della pagina iniziale"));
        // senza permesso o senza sede non restano dati vecchi a video
        if (q.tipo === "problema" && (q.problema.stato === 403 || q.problema.stato === 404)) { setD(null); setVisite(null); setBozze(null); }
        return;
      }
      setD(q.dati);
      setErrore(undefined);
      const [v, b] = await Promise.all([leggiVisite(l, q.dati.day, q.dati.day, segnale), elencoBozze(l, undefined, segnale)]);
      if (segnale?.aborted) return;
      if (v.tipo === "ok") { setVisite(v.dati); setErrVisite(undefined); } else setErrVisite(l.fallimento(v, "La lettura delle visite di oggi"));
      if (b.tipo === "ok") { setBozze(b.dati.items); setErrBozze(undefined); } else setErrBozze(l.fallimento(b, "La lettura delle bozze"));
    } finally {
      inLettura.current = false;
      if (!segnale?.aborted) setLeggo(false);
    }
  }, []);

  useEffect(() => {
    viva.current = true;
    const c = new AbortController();
    segnaleRef.current = c.signal;
    inLettura.current = false;
    const ora = () => void rileggi(c.signal).catch(() => undefined);
    ora();
    const t = setInterval(ora, RILETTURA_MS);
    void leggiDisposizione({ client, tenantId, siteId }, c.signal).then((e) => {
      if (c.signal.aborted) return;
      if (e.tipo === "ok") setDisposizione(e.dati);
      else if (e.tipo !== "problema" || e.problema.stato >= 500) setErrDisp("Attenzione: la tua disposizione dei riquadri non è stata letta. Vedi quella normale.");
    }, () => undefined);
    return () => { viva.current = false; clearInterval(t); c.abort(); };
  }, [client, tenantId, siteId, rileggi]);

  async function salva(panels: Riquadro[], testo: string) {
    if (salvo) return;
    setSalvo(true);
    setErrDisp(undefined);
    setFatto(undefined);
    const e = await salvaDisposizione(ctx, disposizione?.version ?? 0, panels);
    if (!viva.current) return;
    setSalvo(false);
    if (e.tipo === "ok") {
      setDisposizione(e.dati);
      setModulo(null);
      setFatto(testo);
      setTimeout(() => apriModulo.current?.focus(), 0);
      return;
    }
    setErrDisp(fallimento(e, "Il salvataggio della disposizione"));
    if (e.tipo === "problema" && e.problema.stato === 412) {
      const n = await leggiDisposizione(ctx);
      if (viva.current && n.tipo === "ok") { setDisposizione(n.dati); setErrDisp("Attenzione: avevi già cambiato la disposizione in un'altra finestra. Controlla i riquadri qui sotto e salva di nuovo."); }
    }
  }

  // una visita di un altro giorno può chiudersi oggi: allora si dice anche la data
  const quandoPrevista = (iso: string) => (new Date(iso).toLocaleDateString("en-CA", { timeZone: fuso }) === d?.day ? `alle ${oraSede(iso, fuso)}` : `il ${quandoSede(iso, fuso)}`);
  const riquadri = complete(disposizione?.panels.length ? disposizione.panels : PREDEFINITI);
  const sposta = (i: number, verso: 1 | -1) => setModulo((m) => {
    if (!m || !m[i + verso]) return m;
    const n = m.slice();
    [n[i], n[i + verso]] = [n[i + verso]!, n[i]!];
    return n;
  });
  const cambia = (i: number, parte: Partial<Riquadro>) => setModulo((m) => m && m.map((x, j) => (j === i ? { ...x, ...parte } : x)));

  const corpo = (p: Riquadro["panel"], dati: Dati) => {
    const nascosto = <p>Il tuo accesso non consente di vedere questi dati.</p>;
    if (p === "riepilogo") {
      return (
        <dl className="riepilogo">
          <div><dt>Visite confermate oggi:</dt> <dd>{dati.visits.total}</dd></div>
          <div><dt>Completate:</dt> <dd>{dati.visits.completed}</dd></div>
          <div><dt>In corso adesso:</dt> <dd>{dati.visits.in_progress}</dd></div>
          <div><dt>Da fare, senza problemi noti:</dt> <dd>{dati.visits.ready}</dd></div>
          <div><dt>Non fattibili:</dt> <dd>{dati.visits.not_feasible > 0 ? <strong>{dati.visits.not_feasible} (!)</strong> : 0}</dd></div>
          <div><dt>Da verificare:</dt> <dd>{dati.visits.to_check > 0 ? <strong>{dati.visits.to_check} (?)</strong> : 0}</dd></div>
        </dl>
      );
    }
    if (p === "visite") {
      if (errVisite) return <Messaggio testo={errVisite} />;
      if (!visite) return <p role="status">Caricamento delle visite…</p>;
      const righe = ordina(visite.items.filter((v) => v.confirmation_state === "confermata"), { column: "inizio", direction: "asc" });
      if (righe.length === 0) return <p>Nessuna visita confermata per oggi.</p>;
      return (
        <table>
          <caption>Visite confermate di oggi, in ordine di orario{visite.parziale ? " (elenco parziale)" : ""}.</caption>
          <thead><tr><th scope="col">Ora</th><th scope="col">Paziente</th><th scope="col">Prestazione</th><th scope="col">Operatori</th><th scope="col">Stato</th><th scope="col">Fattibilità</th><th scope="col">Azioni</th></tr></thead>
          <tbody>{righe.map((v) => (
            <tr key={v.id}>
              <th scope="row">{oraSede(v.agreed_start, fuso)}{ritardoPrevisto(v, fuso) ? ` (prevista alle ${ritardoPrevisto(v, fuso)!.ora})` : ""}{v.delay && !chiusa(v) && v.delay.state !== "assorbito" ? ` (in ritardo, alle ${oraSede(v.delay.expected_start, fuso)}) (!)` : ""}</th><td>{v.patient_name ?? SENZA_PAZIENTE}</td><td>{v.service_name}</td><td>{nomeOperatori(v)}</td><td>{statoVisita(v)}</td><td>{testoFattibilita(v)}</td>
              <td><button type="button" aria-label={`Apri la visita delle ${oraSede(v.agreed_start, fuso)}, ${v.patient_name ?? v.service_name}`} onClick={() => vai({ t: "visita", id: v.id })}>Apri</button></td>
            </tr>
          ))}</tbody>
        </table>
      );
    }
    if (p === "da_pianificare") {
      const x = dati.to_schedule;
      if (!x) return nascosto;
      if (x.total === 0) return <p>Nessuna occorrenza da pianificare.</p>;
      return (
        <>
          <p>In attesa: <strong>{x.total}</strong>{x.urgent > 0 ? <>, di cui urgenti <strong>{x.urgent} (!)</strong></> : ""}. Prima le più vicine alla scadenza.</p>
          <ul>{x.items.map((o) => (
            <li key={o.occurrence_id}>
              <button type="button" className="collegamento" onClick={() => vai({ t: "richiesta", id: o.request_id })}>{o.service_name} del {dataIt(o.intended_date)}</button>
              {o.priority === "urgente" ? " Urgente (!)." : ""} {SCADENZA[o.deadline_state]}: {quandoSede(o.deadline_at, fuso)}
            </li>
          ))}</ul>
          <div className="azioni"><button type="button" onClick={() => vai({ t: "richieste" })}>Vedi tutte le richieste</button></div>
        </>
      );
    }
    if (p === "operatori") {
      if (!dati.operators) return nascosto;
      if (dati.operators.length === 0) return <p>Nessun operatore in turno oggi. I turni si inseriscono nella pagina Turni.</p>;
      return <ul>{dati.operators.map((o) => <li key={`${o.id}-${o.shift_start}`}><button type="button" className="collegamento" onClick={() => vai({ t: "operatore", id: o.id })}>{o.name}</button> {oraSede(o.shift_start, fuso)}–{oraSede(o.shift_end, fuso)}</li>)}</ul>;
    }
    if (p === "veicoli") {
      if (!dati.vehicles) return nascosto;
      if (dati.vehicles.length === 0) return <p>Nessun veicolo attivo nella sede.</p>;
      return <ul>{dati.vehicles.map((v) => <li key={v.id}><button type="button" className="collegamento" onClick={() => vai({ t: "veicolo", id: v.id })}>{v.code}</button> {v.unavailable ? "Fermo adesso (!)" : "Utilizzabile"}</li>)}</ul>;
    }
    if (errBozze) return <Messaggio testo={errBozze} />;
    if (!bozze) return <p role="status">Caricamento delle bozze…</p>;
    if (bozze.length === 0) return <p>Nessuna bozza da riprendere.</p>;
    return (
      <ul>{bozze.map((b) => (
        <li key={b.id}>
          <button type="button" className="collegamento" onClick={() => vai(b.kind === "nuova_richiesta" ? { t: "nuova", bozza: b.id } : { t: "visita", id: b.visit_id!, bozza: b.id })}>{b.kind === "nuova_richiesta" ? "Nuova richiesta" : "Modifica di una visita"}{b.patient_name ? ` per ${b.patient_name}` : ""}</button>
          {" "}salvata il {quandoSede(b.updated_at, fuso)}{b.stale ? ". La visita è cambiata (!)" : ""}
        </li>
      ))}</ul>
    );
  };

  return (
    <section aria-labelledby={`${uid}-t`}>
      <h2 id={`${uid}-t`}>Oggi in sede{d ? `, ${dataIt(d.day)}` : ""}</h2>
      <Messaggio testo={fatto} tipo="ok" />
      <Messaggio testo={errDisp} />
      <Messaggio testo={errore} />
      {!d && leggo && <p role="status">Caricamento della pagina iniziale…</p>}
      <div className="azioni sezione">
        <button type="button" disabled={leggo} onClick={() => { setFatto(undefined); void rileggi(segnaleRef.current).catch(() => undefined); }}>{leggo && d ? "Aggiornamento…" : "Aggiorna adesso"}</button>
        {d && <button type="button" ref={apriModulo} aria-expanded={modulo !== null} onClick={() => { setFatto(undefined); setModulo((m) => (m ? null : riquadri)); }}>Personalizza i riquadri</button>}
      </div>
      {d && <p className="aiuto">Dati delle {oraSede(d.as_of, fuso)}{errore ? ": l'ultimo aggiornamento non è riuscito, potrebbero essere cambiati" : ". Si aggiornano da soli ogni minuto"}.</p>}

      {modulo && (
        <form className="modulo sezione" aria-labelledby={`${uid}-p`} onSubmit={(e) => { e.preventDefault(); void salva(modulo, "Fatto: disposizione salvata. Vale solo per te e per questa sede."); }}>
          <h3 id={`${uid}-p`}>Personalizzare i riquadri</h3>
          <p>Gli avvisi restano sempre in cima. La scelta vale solo per te.</p>
          <fieldset disabled={salvo}>
            <legend>Riquadri, nell'ordine in cui si vedono</legend>
            <ol>{modulo.map((r, i) => (
              <li key={r.panel} className="campo">
                <strong>{RIQUADRI[r.panel]}</strong>
                <label className="opzione"><input type="checkbox" checked={r.visible} onChange={(e) => cambia(i, { visible: e.target.checked })} aria-label={`Mostra ${RIQUADRI[r.panel]}`} />Mostra</label>
                <label className="opzione"><input type="checkbox" checked={r.wide} onChange={(e) => cambia(i, { wide: e.target.checked })} aria-label={`Largo: ${RIQUADRI[r.panel]}`} />Largo</label>
                <div className="azioni">
                  <button type="button" disabled={i === 0} aria-label={`Sposta su ${RIQUADRI[r.panel]}`} onClick={() => sposta(i, -1)}>Sposta su</button>
                  <button type="button" disabled={i === modulo.length - 1} aria-label={`Sposta giù ${RIQUADRI[r.panel]}`} onClick={() => sposta(i, 1)}>Sposta giù</button>
                </div>
              </li>
            ))}</ol>
          </fieldset>
          <div className="azioni">
            <button type="submit" className="primaria" disabled={salvo}>{salvo ? "Salvataggio in corso…" : "Salva la disposizione"}</button>
            <button type="button" disabled={salvo} onClick={() => void salva(PREDEFINITI, "Fatto: sei tornato alla disposizione normale.")}>Ripristina quella normale</button>
            <button type="button" disabled={salvo} onClick={() => { setModulo(null); apriModulo.current?.focus(); }}>Chiudi senza salvare</button>
          </div>
        </form>
      )}

      {d && (
        <>
          <section className={d.alerts_total > 0 ? "avvisi avvisi-aperti" : "avvisi"} aria-labelledby={`${uid}-a`}>
            <h3 id={`${uid}-a`}>Da sistemare{d.alerts_total > 0 ? ` (${d.alerts_total} ${d.alerts_total === 1 ? "conflitto aperto" : "conflitti aperti"})` : ""}</h3>
            {d.alerts_total === 0 ? <p>Nessun conflitto aperto.</p> : (
              <>
                <ul>{d.alerts.map((a) => (
                  <li key={a.id}>
                    <strong>Attenzione: {testoCausa(a.cause_code)}</strong>{a.agreed_start ? `, visita del ${quandoSede(a.agreed_start, fuso)}` : ""}{" "}
                    {a.visit_id
                      ? <button type="button" className="collegamento" aria-label={`Apri la visita: ${testoCausa(a.cause_code)}${a.agreed_start ? `, ${quandoSede(a.agreed_start, fuso)}` : ""}`} onClick={() => vai({ t: "visita", id: a.visit_id! })}>Apri la visita</button>
                      : a.request_id ? <button type="button" className="collegamento" aria-label={`Apri la richiesta: ${testoCausa(a.cause_code)}`} onClick={() => vai({ t: "richiesta", id: a.request_id! })}>Apri la richiesta</button> : null}
                  </li>
                ))}</ul>
                {d.alerts_total > d.alerts.length && <p>Qui ne vedi {d.alerts.length} su {d.alerts_total}.</p>}
                <div className="azioni"><button type="button" onClick={() => vai({ t: "conflitti" })}>Vedi tutti i conflitti</button></div>
              </>
            )}
          </section>
          {d.to_inform.length > 0 && (
            <section className="avvisi avvisi-aperti" aria-labelledby={`${uid}-i`}>
              <h3 id={`${uid}-i`}>Operatori da avvisare</h3>
              <p>Avevano una visita che non è più loro e il telefono non l'ha ancora confermato, o non abbastanza presto. Chiamali, poi segnalo nella visita.</p>
              <ul>{d.to_inform.map((x) => (
                <li key={x.notice_id}>
                  <strong>{x.operator_name}</strong>: visita del {quandoSede(x.agreed_start, fuso)}, {x.cause === "annullata" ? "annullata" : "affidata ad altri"}.{x.blocking ? " La squadra nuova non può cominciare (!)." : ""}{" "}
                  <button type="button" className="collegamento" aria-label={`Apri la visita del ${quandoSede(x.agreed_start, fuso)}, da avvisare ${x.operator_name}`} onClick={() => vai({ t: "visita", id: x.visit_id })}>Apri la visita</button>
                </li>
              ))}</ul>
            </section>
          )}
          {d.phone_records_to_check > 0 && (
            <section className="avvisi avvisi-aperti" aria-labelledby={`${uid}-r`}>
              <h3 id={`${uid}-r`}>Registrazioni dal telefono da controllare ({d.phone_records_to_check})</h3>
              <p>Sono arrivate senza rete e le visite non le potevano più accettare: serve una persona che dica com'è andata.</p>
              <div className="azioni"><button type="button" onClick={() => vai({ t: "conflitti" })}>Controlla le registrazioni</button></div>
            </section>
          )}
          {d.visits.not_done.length > 0 && (
            <section className="avvisi avvisi-aperti" aria-labelledby={`${uid}-n`}>
              <h3 id={`${uid}-n`}>Visite non eseguite o interrotte oggi ({d.visits.not_done_total})</h3>
              {d.visits.not_done_total > d.visits.not_done.length && <p>Qui vedi le ultime {d.visits.not_done.length}.</p>}
              <p>Niente si riprogramma da solo: senti il paziente e, se serve, crea una nuova richiesta.</p>
              <ul>{d.visits.not_done.map((x) => (
                <li key={x.visit_id}>
                  <strong>{ESECUZIONE[x.execution_state]}</strong> alle {oraSede(x.closed_at, fuso)}: {x.service_name}, prevista {quandoPrevista(x.agreed_start)}. {MOTIVI_ESECUZIONE[x.reason_code]}.{" "}
                  <button type="button" className="collegamento" aria-label={`Apri la visita prevista ${quandoPrevista(x.agreed_start)}: ${ESECUZIONE[x.execution_state]}`} onClick={() => vai({ t: "visita", id: x.visit_id })}>Apri la visita</button>
                </li>
              ))}</ul>
            </section>
          )}
          <Controlli ctx={ctx} oggi={d.day} lettura={d.as_of} suCambiato={() => void rileggi(segnaleRef.current).catch(() => undefined)} />
          <div className="quadro">
            {riquadri.filter((r) => r.visible).map((r) => (
              <section key={r.panel} className={r.wide ? "pannello pannello-largo" : "pannello"} aria-labelledby={`${uid}-${r.panel}`}>
                <h3 id={`${uid}-${r.panel}`}>{RIQUADRI[r.panel]}</h3>
                {corpo(r.panel, d)}
              </section>
            ))}
          </div>
          {riquadri.every((r) => !r.visible) && <p>Hai nascosto tutti i riquadri: rimettili con «Personalizza i riquadri».</p>}
        </>
      )}
    </section>
  );
}
