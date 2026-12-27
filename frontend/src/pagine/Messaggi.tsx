// Messaggi con gli operatori della sede (W-CHT-001, W-CHT-002, W-CHT-008, W-CHT-009, W-CHT-016…019; DEC-172, DEC-173). Chi la usa:
// l'ufficio, per rispondere a chi è in giro. Azione primaria: inviare. Prima di scrivere si vede sempre chi leggerà. Un messaggio
// inviato non si cambia e non si cancella; da qui non si telefona e non si collega nulla a una visita.
import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import type { Client } from "../api/client";
import { Messaggio, Selezione } from "../componenti/moduli";
import { useSede } from "../contesto/sede";
import { useHub } from "../hub/contesto";
import { inviaMessaggio, leggiConversazioni, leggiMessaggi, RILETTURA_CHAT_MS, segnaLetti, stessa, TESTO_MASSIMO, unisci, type Destinazione, type Elenco, type Pagina } from "../messaggi/api";
import { chiLegge, scrittoPrima, statoConversazione, testoErroreMessaggi, TIPO } from "../messaggi/testi";
import { quandoSede } from "../trasferimenti/ora";

type Scelta = Destinazione & { nome: string };
const chiave = (d: Destinazione) => `messaggio:${d.kind}:${d.operator_id}`;

export default function Messaggi({ client, suNegato, suConteggio }: { client: Client; suNegato(): void; suConteggio(n: number): void }) {
  const ctx = useHub(client);
  const { sede, leggiBozza, scriviBozza } = useSede();
  const uid = useId();
  const [elenco, setElenco] = useState<Elenco | null>(null);
  const [errore, setErrore] = useState<string | undefined>();
  const [negato, setNegato] = useState(false);
  const [scelta, setScelta] = useState<Scelta | null>(null);
  const [nuovo, setNuovo] = useState<{ operatore: string; kind: Destinazione["kind"] } | null>(null);
  const [giro, setGiro] = useState(0);
  const su = useRef({ suNegato, suConteggio });
  su.current = { suNegato, suConteggio };
  const titolo = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    let c = new AbortController();
    const leggi = () => {
      c.abort(); // una risposta vecchia non copre una nuova
      c = new AbortController();
      const { signal } = c;
      leggiConversazioni(ctx, signal).then((e) => {
        if (signal.aborted) return;
        if (e.tipo === "ok") { setElenco(e.dati); setErrore(undefined); su.current.suConteggio(e.dati.unread_count); return; }
        if (e.tipo === "problema" && e.problema.stato === 403) { setElenco(null); setNegato(true); su.current.suNegato(); return; }
        setErrore(ctx.fallimento(e, "L'aggiornamento dei messaggi", testoErroreMessaggi));
      }, () => undefined);
    };
    leggi();
    const t = setInterval(leggi, RILETTURA_CHAT_MS);
    return () => { clearInterval(t); c.abort(); };
  }, [ctx, giro]);
  const rileggi = useCallback(() => setGiro((n) => n + 1), []);

  if (negato) {
    return (
      <section aria-labelledby={`${uid}-t`}>
        <h2 id={`${uid}-t`}>Messaggi</h2>
        <Messaggio testo="Errore: il tuo accesso non consente di leggere i messaggi. Se ti serve, chiedilo alla Direzione." />
      </section>
    );
  }
  const apri = (s: Scelta) => { setScelta(s); setNuovo(null); };
  const aperta = scelta && elenco ? elenco.items.find((c) => stessa(c, scelta)) : undefined;
  const tipi = ([["sede", elenco?.can_write_site], ["individuale", elenco?.can_write_direct]] as const).filter(([, si]) => si).map(([k]) => k);
  return (
    <section aria-labelledby={`${uid}-t`}>
      <h2 id={`${uid}-t`} tabIndex={-1} ref={titolo}>Messaggi con gli operatori</h2>
      <p>Per le cose urgenti telefona: un messaggio può essere letto più tardi. Quello che scrivi qui non cambia le visite e, una volta inviato, non si modifica e non si cancella.</p>
      <Messaggio testo={errore && elenco ? `${errore} Qui sotto vedi i messaggi di prima.` : errore} />
      {!elenco && !errore && <p role="status">Caricamento dei messaggi…</p>}
      {elenco && (
        <div className="chat">
          <nav className="chat-elenco" aria-label="Conversazioni">
            {tipi.length > 0 && elenco.operators.length > 0 && !nuovo && (
              <button type="button" onClick={() => setNuovo({ operatore: "", kind: tipi[0]! })}>Scrivi a un operatore</button>
            )}
            {nuovo && (
              <form className="riquadro-chat" aria-label="Nuovo messaggio" onSubmit={(e) => {
                e.preventDefault();
                const o = elenco.operators.find((x) => x.operator_id === nuovo.operatore);
                if (o) apri({ kind: nuovo.kind, operator_id: o.operator_id, nome: o.operator_name });
              }}>
                <Selezione id={`${uid}-op`} etichetta="Operatore" valore={nuovo.operatore} vuota="Scegli l'operatore" suCambio={(v) => setNuovo({ ...nuovo, operatore: v })} opzioni={elenco.operators.map((o) => ({ valore: o.operator_id, testo: o.operator_name }))} />
                <fieldset>
                  <legend>Chi deve leggerlo</legend>
                  {tipi.map((k) => (
                    <label key={k} className="opzione"><input type="radio" name={`${uid}-tipo`} checked={nuovo.kind === k} onChange={() => setNuovo({ ...nuovo, kind: k })} />{k === "sede" ? "L'operatore e tutto l'ufficio" : "Solo io e l'operatore"}</label>
                  ))}
                </fieldset>
                <div className="azioni">
                  <button type="submit" className="primaria" disabled={!nuovo.operatore}>Apri la conversazione</button>
                  <button type="button" onClick={() => setNuovo(null)}>Annulla</button>
                </div>
              </form>
            )}
            {elenco.items.length === 0 && <p role="status">Nessun messaggio in questa sede. Quando un operatore scrive, lo trovi qui.</p>}
            <ul>
              {elenco.items.map((c) => {
                const stato = statoConversazione(c);
                return (
                  <li key={c.id}>
                    <button type="button" aria-current={scelta && stessa(c, scelta) ? "true" : undefined} onClick={() => apri({ kind: c.kind, operator_id: c.operator_id, nome: c.operator_name })}>
                      <strong>{c.operator_name}</strong>
                      <span>{TIPO[c.kind]}{stato ? <> · <strong>{stato}</strong></> : null}</span>
                      <span className="chat-anteprima">{c.last_message.author_side === "ufficio" ? `${c.last_message.author_name}: ` : ""}{c.last_message.preview}</span>
                      <span className="aiuto">{quandoSede(c.last_message.sent_at, ctx.fuso)}</span>
                    </button>
                  </li>
                );
              })}
            </ul>
            {elenco.truncated && <p>Qui vedi le {elenco.items.length} conversazioni più recenti.</p>}
          </nav>
          {scelta
            ? <Aperta key={chiave(scelta)} ctx={ctx} scelta={scelta} id={aperta?.id} ultimo={aperta?.last_sequence ?? 0} daLeggere={aperta?.unread_count ?? 0} puoScrivere={aperta ? aperta.can_write : elenco.operators.some((o) => o.operator_id === scelta.operator_id)}
                altrove={aperta ? aperta.can_write && !aperta.operator_here : false} permesso={scelta.kind === "sede" ? elenco.can_write_site : elenco.can_write_direct} sede={sede.name}
                bozza={leggiBozza(chiave(scelta))} suBozza={(v) => scriviBozza(chiave(scelta), v)} rileggi={rileggi} />
            : <p className="chat-vuota">Scegli una conversazione per leggerla.</p>}
        </div>
      )}
    </section>
  );
}

function Aperta({ ctx, scelta, id, ultimo, daLeggere, puoScrivere, altrove, permesso, sede, bozza, suBozza, rileggi }: {
  ctx: ReturnType<typeof useHub>; scelta: Scelta; /** Manca finché non c'è un messaggio. */ id: string | undefined; ultimo: number; daLeggere: number; puoScrivere: boolean;
  /** L'operatore adesso lavora in un'altra sede. */ altrove: boolean; permesso: boolean; sede: string; bozza: string; suBozza(v: string): void; rileggi(): void;
}) {
  const uid = useId();
  const [pagina, setPagina] = useState<Pagina | null>(null);
  const [errore, setErrore] = useState<string | undefined>();
  const [erroreInvio, setErroreInvio] = useState<string | undefined>();
  const [testo, setTesto] = useState(bozza);
  const [invio, setInvio] = useState(false);
  const [altri, setAltri] = useState(false);
  const [riprova, setRiprova] = useState(0);
  const viva = useRef(true);
  const tentativo = useRef<{ testo: string; id: string } | undefined>(undefined); // stesso testo, stesso invio: niente doppioni dopo un errore di rete
  const h = useRef<HTMLHeadingElement>(null);
  const foglio = useRef<HTMLDivElement>(null);
  const inFondo = useRef(true);
  useEffect(() => { viva.current = true; h.current?.focus(); return () => { viva.current = false; }; }, []);

  const letti = pagina?.items.at(-1)?.sequence ?? 0;
  useEffect(() => {
    if (!id || (pagina && letti >= ultimo)) return;
    const c = new AbortController();
    leggiMessaggi(ctx, id, undefined, c.signal).then((e) => {
      if (c.signal.aborted) return;
      if (e.tipo === "ok") { setPagina((p) => unisci(p, e.dati)); setErrore(undefined); }
      else setErrore(ctx.fallimento(e, "La lettura della conversazione", testoErroreMessaggi));
    }, () => undefined);
    return () => c.abort();
    // si rilegge quando l'elenco dice che c'è qualcosa di nuovo
  }, [ctx, id, ultimo, riprova]);
  // letto è ciò che si è visto davvero: solo dopo averlo mostrato, e non con la finestra nascosta
  useEffect(() => {
    if (!id || !daLeggere || !letti) return;
    const segna = () => {
      if (document.visibilityState === "hidden") return;
      void segnaLetti(ctx, id, letti).then((e) => { if (viva.current && e.tipo === "ok") rileggi(); }, () => undefined); // se non riesce resta da leggere
    };
    segna();
    document.addEventListener("visibilitychange", segna);
    return () => document.removeEventListener("visibilitychange", segna);
  }, [ctx, id, daLeggere, letti, rileggi]);
  const aperto = useRef(false);
  useLayoutEffect(() => {
    const f = foglio.current;
    if (!f || !letti) return;
    if (inFondo.current) f.scrollTop = f.scrollHeight;
    if (!aperto.current) f.scrollIntoView?.({ block: "nearest" }); // appena aperta: il messaggio più nuovo deve vedersi
    aperto.current = true;
  }, [letti]);

  async function invia() {
    const corpo = testo.trim();
    if (!corpo || invio) return;
    if (tentativo.current?.testo !== corpo) tentativo.current = { testo: corpo, id: crypto.randomUUID() };
    setInvio(true);
    setErroreInvio(undefined);
    const e = await inviaMessaggio(ctx, { kind: scelta.kind, operator_id: scelta.operator_id, body: corpo, client_message_id: tentativo.current.id });
    if (e.tipo === "ok") suBozza("");
    if (!viva.current) return;
    setInvio(false);
    if (e.tipo !== "ok") return setErroreInvio(e.tipo === "rete" ? "Attenzione: server non raggiungibile. Il messaggio potrebbe non essere partito: premi di nuovo Invia, non arriverà due volte." : ctx.fallimento(e, "L'invio", testoErroreMessaggi));
    tentativo.current = undefined;
    setTesto("");
    inFondo.current = true;
    setPagina((p) => (p || e.dati.message.sequence === 1 ? unisci(p, { items: [e.dati.message], has_more: e.dati.message.sequence > 1 }) : p));
    rileggi();
  }
  async function precedenti() {
    const primo = pagina?.items[0]?.sequence;
    if (!id || !primo || altri) return;
    setAltri(true);
    const e = await leggiMessaggi(ctx, id, primo).catch(() => ({ tipo: "rete" }) as const);
    if (!viva.current) return;
    setAltri(false);
    if (e.tipo === "ok") { setPagina((p) => unisci(p, e.dati)); setErrore(undefined); }
    else setErrore(ctx.fallimento(e, "La lettura dei messaggi precedenti", testoErroreMessaggi));
  }

  const lungo = testo.trim().length;
  return (
    <section className="chat-aperta" aria-labelledby={`${uid}-t`}>
      <h3 id={`${uid}-t`} tabIndex={-1} ref={h}>{scelta.nome}: {TIPO[scelta.kind].toLowerCase()}</h3>
      <p className="aiuto">{chiLegge(scelta, scelta.nome, sede)}</p>
      <Messaggio testo={errore} />
      {errore && <div className="azioni"><button type="button" onClick={() => setRiprova((n) => n + 1)}>Rileggi la conversazione</button></div>}
      {pagina?.has_more && <button type="button" disabled={altri} onClick={() => void precedenti()}>{altri ? "Caricamento…" : "Mostra i messaggi precedenti"}</button>}
      <div className="chat-foglio" ref={foglio} role="log" aria-label={`Messaggi con ${scelta.nome}`} tabIndex={0} onScroll={(e) => { const x = e.currentTarget; inFondo.current = x.scrollHeight - x.scrollTop - x.clientHeight < 40; }}>
        {!id && !pagina && <p>Nessun messaggio: scrivi il primo.</p>}
        {id && !pagina && !errore && <p role="status">Caricamento della conversazione…</p>}
        <ol>
          {pagina?.items.map((m) => (
            <li key={m.id} className={m.author_side === "ufficio" ? "chat-ufficio" : "chat-operatore"}>
              <p className="chat-autore"><strong>{m.mine ? "Tu" : m.author_name}</strong> · {quandoSede(m.sent_at, ctx.fuso)}</p>
              <p className="testo-libero">{m.body}</p>
              {scrittoPrima(m) && <p className="aiuto">Scritto il {quandoSede(m.written_at, ctx.fuso)}, arrivato quando è tornata la rete.</p>}
            </li>
          ))}
        </ol>
      </div>
      {altrove && <p className="messaggio attenzione">{scelta.nome} adesso lavora in un'altra sede: leggerà questo messaggio quando torna qui.</p>}
      {!permesso || !puoScrivere ? (
        <p className="messaggio attenzione">{permesso ? `${scelta.nome} non può ricevere messaggi in questa sede: l'accesso all'app non è attivo oppure non lavora più qui. Puoi solo rileggere.` : "Con il tuo accesso puoi solo rileggere questa conversazione."}</p>
      ) : (
        <form onSubmit={(e) => { e.preventDefault(); void invia(); }}>
          <Messaggio testo={erroreInvio} />
          <div className="campo">
            <label htmlFor={`${uid}-x`}>Messaggio per {scelta.nome}</label>
            <textarea id={`${uid}-x`} rows={3} maxLength={TESTO_MASSIMO} value={testo} readOnly={invio} aria-describedby={`${uid}-a`} onChange={(e) => { setTesto(e.target.value); suBozza(e.target.value); }} />
            <p id={`${uid}-a`} className="aiuto">{lungo > TESTO_MASSIMO - 200 ? `Restano ${TESTO_MASSIMO - lungo} caratteri.` : "Non scrivere qui dati sulla salute dei pazienti."}</p>
          </div>
          <button type="submit" className="primaria" disabled={invio || !lungo}>{invio ? "Invio in corso…" : "Invia"}</button>
        </form>
      )}
    </section>
  );
}
