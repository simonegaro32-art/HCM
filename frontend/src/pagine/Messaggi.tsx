// Messaggi con gli operatori della sede (W-CHT-001, W-CHT-002, W-CHT-008, W-CHT-009, W-CHT-016, W-CHT-017, W-CHT-019; DEC-172, DEC-173). Chi la usa:
// l'ufficio, per rispondere a chi è in giro. Azione primaria: inviare. Prima di scrivere si vede sempre chi leggerà. Un messaggio
// inviato non si cambia e non si cancella; da qui non si telefona e non si collega nulla a una visita.
import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import type { Client } from "../api/client";
import { Messaggio, Selezione } from "../componenti/moduli";
import { useSede } from "../contesto/sede";
import { useHub } from "../hub/contesto";
import { aggiungi, inviaMessaggio, leggiConversazioni, leggiFermi, leggiMessaggi, mancano, RILETTURA_CHAT_MS, segnaLetti, stessa, TESTO_MASSIMO, unisci, type Conversazione, type Destinazione, type Elenco, type Pagina } from "../messaggi/api";
import { chiLegge, scrittoPrima, statoConversazione, testoErroreMessaggi, TIPO } from "../messaggi/testi";
import { ElencoFile, ScegliFile, useAllegati } from "../messaggi/Allegati";
import { anteprima, testoAllegatiRespinti } from "../messaggi/file";
import { Archivio } from "../messaggi/Archivio";
import { Riepilogo } from "../messaggi/Riepilogo";
import { segno, statoNelMessaggio, type ElencoUrgenze } from "../messaggi/urgenze";
import { Urgenze } from "../messaggi/Urgenze";
import { quandoSede } from "../trasferimenti/ora";

type Scelta = Destinazione & { nome: string };
/** Letture lasciate in attesa prima di abbandonarne una e riprovare. */
const ATTESE = 3;
const FERMI = "messaggi:fermi";
const chiave = (d: Destinazione) => `messaggio:${d.kind}:${d.operator_id}`;

export default function Messaggi({ client, urgenze, urgenzeNonLette, rileggiUrgenze, suNegato, suConteggio }: {
  client: Client; /** Quelle aperte, rilette da chi contiene la pagina. */ urgenze: ElencoUrgenze | null; urgenzeNonLette: boolean; rileggiUrgenze(): void; suNegato(): void; suConteggio(n: number): void;
}) {
  const ctx = useHub(client);
  const { sede, leggiBozza } = useSede();
  const uid = useId();
  const [elenco, setElenco] = useState<Elenco | null>(null);
  const [errore, setErrore] = useState<string | undefined>();
  const [negato, setNegato] = useState(false);
  const [scelta, setScelta] = useState<Scelta | null>(null);
  const [nuovo, setNuovo] = useState<{ operatore: string; kind: Destinazione["kind"] } | null>(null);
  const [giro, setGiro] = useState(0);
  /** `aperto`: davanti. `dietro`: si è aperta una conversazione da un risultato, e i risultati restano. */
  const [archivio, setArchivio] = useState<"aperto" | "dietro" | null>(null);
  const su = useRef({ suNegato, suConteggio });
  su.current = { suNegato, suConteggio };
  const titolo = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    let c = new AbortController();
    let inCorso = false;
    let attese = 0;
    const leggi = () => {
      if (inCorso) {
        // la lettura di prima non è finita: si aspetta e si dice, altrimenti i messaggi sembrerebbero di adesso
        setErrore("Errore: il server non risponde. L'aggiornamento dei messaggi si riprova da solo.");
        if (++attese < ATTESE) return;
      }
      c.abort(); // una risposta vecchia non copre una nuova
      c = new AbortController();
      const { signal } = c;
      inCorso = true;
      attese = 0;
      leggiConversazioni(ctx, signal).then((e) => {
        if (signal.aborted) return;
        inCorso = false;
        if (e.tipo === "ok") { setElenco(e.dati); setErrore(undefined); su.current.suConteggio(e.dati.unread_count); return; }
        if (e.tipo === "problema" && e.problema.stato === 403) { clearInterval(t); setElenco(null); setNegato(true); su.current.suNegato(); return; }
        setErrore(ctx.fallimento(e, "L'aggiornamento dei messaggi", testoErroreMessaggi));
      }, () => undefined);
    };
    const t = setInterval(leggi, RILETTURA_CHAT_MS);
    leggi();
    return () => { clearInterval(t); c.abort(); };
  }, [ctx, giro]);
  const uscito = useRef(false);
  useEffect(() => {
    if (archivio) uscito.current = true;
    else if (uscito.current) titolo.current?.focus();
  }, [archivio]);
  const rileggi = useCallback(() => setGiro((n) => n + 1), []);

  // oltre il limite dell'elenco: la conversazione scelta si cerca da sola, per non dire che non c'è
  const inElenco = scelta && elenco ? elenco.items.find((c) => stessa(c, scelta)) : undefined;
  const [fuori, setFuori] = useState<{ di: string; trovata: Conversazione | undefined } | null>(null);
  const cerca = !!scelta && !!elenco?.truncated && !inElenco;
  useEffect(() => {
    if (!cerca || !scelta) return;
    const c = new AbortController();
    leggiConversazioni(ctx, c.signal, scelta.operator_id).then((e) => {
      if (c.signal.aborted) return;
      if (e.tipo === "ok") setFuori({ di: chiave(scelta), trovata: e.dati.items.find((x) => stessa(x, scelta)) });
      else setErrore(ctx.fallimento(e, "La lettura della conversazione", testoErroreMessaggi));
    }, () => undefined);
    return () => c.abort();
  }, [ctx, cerca, scelta, elenco]);

  if (negato) {
    return (
      <section aria-labelledby={`${uid}-t`}>
        <h2 id={`${uid}-t`}>Messaggi</h2>
        <Messaggio testo="Errore: il tuo accesso non consente di leggere i messaggi. Se ti serve, chiedilo alla Direzione." />
      </section>
    );
  }
  const apri = (s: Scelta) => { setScelta(s); setNuovo(null); };
  const cercata = scelta && fuori?.di === chiave(scelta) ? fuori : null;
  const aperta = inElenco ?? (cerca ? cercata?.trovata : undefined);
  const scelto = elenco?.operators.find((o) => o.operator_id === scelta?.operator_id);
  const tipi = ([["sede", elenco?.can_write_site], ["individuale", elenco?.can_write_direct]] as const).filter(([, si]) => si).map(([k]) => k);
  const conosciuti = new Map([...(elenco?.items ?? []), ...(elenco?.operators ?? [])].map((o) => [o.operator_id, o.operator_name]));
  const operatori = [...conosciuti].map(([id, nome]) => ({ id, nome })).sort((a, b) => a.nome.localeCompare(b.nome, "it"));
  return (
    <>
    {archivio && elenco && (
      <div hidden={archivio === "dietro"}>
        <Archivio ctx={ctx} davanti={archivio === "aperto"} operatori={operatori} puoAllegare={elenco.can_attach} suChiudi={() => setArchivio(null)}
          suApri={(x) => { if (x.kind !== "annuncio" && x.operator_id && x.operator_name) { apri({ kind: x.kind, operator_id: x.operator_id, nome: x.operator_name }); setArchivio("dietro"); } }} />
      </div>
    )}
    {archivio !== "aperto" && <section aria-labelledby={`${uid}-t`}>
      <h2 id={`${uid}-t`} tabIndex={-1} ref={titolo}>Messaggi con gli operatori</h2>
      <p>Se non puoi aspettare telefona: un messaggio può essere letto più tardi. Quello che scrivi qui non cambia le visite e, una volta inviato, non si modifica e non si cancella.</p>
      {elenco && <div className="azioni"><button type="button" onClick={() => setArchivio("aperto")}>{archivio === "dietro" ? "Torna ai risultati della ricerca" : "Cerca nell'archivio"}</button></div>}
      <Messaggio testo={errore && elenco ? `${errore} Qui sotto vedi i messaggi di prima.` : errore} />
      {leggiFermi(leggiBozza(FERMI)).filter((f) => !scelta || !stessa(f, scelta)).map((f) => (
        <div key={chiave(f)}>
          <Messaggio testo={`Attenzione: il messaggio per ${f.nome} (${TIPO[f.kind].toLowerCase()}) potrebbe non essere partito. Il testo è ancora lì.`} />
          <div className="azioni"><button type="button" onClick={() => apri({ kind: f.kind, operator_id: f.operator_id, nome: f.nome })}>Riapri la conversazione con {f.nome}</button></div>
        </div>
      ))}
      <Urgenze ctx={ctx} urgenze={urgenze} nonLette={urgenzeNonLette} rileggi={rileggiUrgenze} suApri={(u) => apri({ kind: "sede", operator_id: u.operator_id, nome: u.operator_name })} />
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
                      <span className="chat-anteprima">{c.last_message.author_side === "ufficio" ? `${c.last_message.author_name}: ` : ""}{anteprima(c.last_message)}</span>
                      <span className="aiuto">{quandoSede(c.last_message.sent_at, ctx.fuso)}</span>
                    </button>
                  </li>
                );
              })}
            </ul>
            {elenco.truncated && <p>Qui vedi {elenco.items.length} conversazioni: ci sono quelle da leggere e le più recenti. Per le altre premi «Scrivi a un operatore».</p>}
          </nav>
          {scelta
            ? <Aperta key={chiave(scelta)} ctx={ctx} scelta={scelta} id={aperta?.id} ultimo={aperta?.last_sequence ?? 0} daLeggere={aperta?.unread_count ?? 0} puoScrivere={aperta ? aperta.can_write : (scelta.kind === "sede" ? scelto?.reads_site : scelto?.reads_direct) === true}
                altrove={aperta ? aperta.can_write && !aperta.operator_here : scelto?.operator_here === false} fuoriTurno={aperta ? aperta.can_write && !aperta.on_shift : scelto?.on_shift === false} permesso={scelta.kind === "sede" ? elenco.can_write_site : elenco.can_write_direct} sede={sede.name} giro={elenco}
                puoAllegare={elenco.can_attach} inRicerca={cerca && !cercata} rileggi={rileggi} urgenze={scelta.kind === "sede" ? urgenze : null} />
            : <Riepilogo ctx={ctx} giro={elenco} urgenze={urgenze} suApri={(c) => apri({ kind: c.kind, operator_id: c.operator_id, nome: c.operator_name })} />}
        </div>
      )}
    </section>}
    </>
  );
}

function Aperta({ ctx, scelta, id, ultimo, daLeggere, puoScrivere, altrove, fuoriTurno, permesso, sede, giro, inRicerca, rileggi, urgenze, puoAllegare }: {
  ctx: ReturnType<typeof useHub>; scelta: Scelta; /** Manca finché non c'è un messaggio. */ id: string | undefined; ultimo: number; daLeggere: number; puoScrivere: boolean;
  /** L'operatore adesso lavora in un'altra sede. */ altrove: boolean; /** Adesso l'app non lo avvisa (DEC-189). */ fuoriTurno: boolean; permesso: boolean; sede: string; /** Cambia a ogni rilettura dell'elenco. */ giro: Elenco; /** Non si sa ancora se una conversazione c'è. */ inRicerca: boolean; rileggi(): void; urgenze: ElencoUrgenze | null; puoAllegare: boolean;
}) {
  const { leggiBozza, scriviBozza } = useSede();
  const bozza = chiave(scelta);
  const uid = useId();
  const [pagina, setPagina] = useState<Pagina | null>(null);
  const [errore, setErrore] = useState<string | undefined>();
  const [erroreInvio, setErroreInvio] = useState(() => leggiFermi(leggiBozza(FERMI)).find((f) => stessa(f, scelta))?.errore);
  const [testo, setTesto] = useState(() => leggiBozza(bozza));
  const [invio, setInvio] = useState(false);
  const [altri, setAltri] = useState(false);
  const [erroreAltri, setErroreAltri] = useState<string | undefined>();
  const [sotto, setSotto] = useState(false); // ci sono messaggi nuovi più in basso di dove si sta leggendo
  const [riprova, setRiprova] = useState(0);
  const viva = useRef(true);
  const allegati = useAllegati(ctx, `file:${bozza}`);
  // stesso contenuto, stesso invio, anche cambiando pagina: niente doppioni dopo un errore di rete. Prima riga l'id, poi i file, poi il testo
  const ricordato = () => {
    const [id = "", file = "", ...righe] = leggiBozza(`invio:${bozza}`).split("\n");
    return id ? { id, file, testo: righe.join("\n") } : null;
  };
  // tenuto anche qui: se si torna mentre l'invio di prima è in corso, quello alla fine lo toglie dalle bozze
  const tentato = useRef(ricordato());
  const tentativo = (corpo: string, file: string): string => {
    if (tentato.current?.testo !== corpo || tentato.current.file !== file) tentato.current = { id: crypto.randomUUID(), file, testo: corpo };
    scriviBozza(`invio:${bozza}`, `${tentato.current.id}\n${file}\n${corpo}`);
    return tentato.current.id;
  };
  const chiudiTentativo = () => { tentato.current = null; scriviBozza(`invio:${bozza}`, ""); };
  const segnaFermo = (errore?: string) => {
    const altri = leggiFermi(leggiBozza(FERMI)).filter((f) => !stessa(f, scelta));
    scriviBozza(FERMI, JSON.stringify(errore ? [...altri, { kind: scelta.kind, operator_id: scelta.operator_id, nome: scelta.nome, errore }] : altri));
  };
  const h = useRef<HTMLHeadingElement>(null);
  const foglio = useRef<HTMLDivElement>(null);
  const inFondo = useRef(true);
  const [fondo, setFondo] = useState(true);
  const segnati = useRef(0);
  useEffect(() => { viva.current = true; h.current?.focus(); segnaFermo(); return () => { viva.current = false; }; }, []);

  const indietro = mancano(pagina, daLeggere);
  // un invio che sembrava non riuscito è invece arrivato: il tentativo è chiuso, e lo stesso testo riscritto è un messaggio nuovo
  useEffect(() => {
    const t = tentato.current;
    if (invio || !t || !pagina?.items.some((m) => m.client_message_id === t.id)) return;
    chiudiTentativo();
    setErroreInvio(undefined);
    allegati.svuota(t.file.split(","));
    if (testo.trim() === t.testo) { setTesto(""); scriviBozza(bozza, ""); }
  }, [pagina, invio, bozza]);
  const letti = pagina?.items.at(-1)?.sequence ?? 0;
  const aperte = segno(urgenze, scelta.operator_id);
  const cambiate = useRef(aperte);
  useEffect(() => {
    if (!id || (pagina && letti >= ultimo && cambiate.current === aperte)) return;
    const c = new AbortController();
    leggiMessaggi(ctx, id, undefined, c.signal).then((e) => {
      if (c.signal.aborted) return;
      if (e.tipo === "ok") { cambiate.current = aperte; setPagina((p) => unisci(p, e.dati)); setErrore(undefined); }
      else setErrore(ctx.fallimento(e, "La lettura della conversazione", testoErroreMessaggi));
    }, () => undefined);
    return () => c.abort();
    // si rilegge quando l'elenco dice che c'è qualcosa di nuovo, o quando cambia un'urgenza
  }, [ctx, id, ultimo, riprova, aperte]);
  // letto è ciò che si è visto davvero: solo in fondo alla conversazione, e non con la finestra nascosta
  useEffect(() => {
    if (!id || !daLeggere || !letti || sotto || indietro || !fondo) return;
    const segna = () => {
      if (document.visibilityState === "hidden" || segnati.current >= letti) return;
      void segnaLetti(ctx, id, letti).then((e) => {
        if (!viva.current || e.tipo !== "ok") return; // resta da leggere: si riprova alla prossima rilettura
        segnati.current = letti;
        rileggi();
      }, () => undefined);
    };
    segna();
    document.addEventListener("visibilitychange", segna);
    return () => document.removeEventListener("visibilitychange", segna);
  }, [ctx, id, daLeggere, letti, sotto, indietro, fondo, giro, rileggi]);
  const aperto = useRef(false);
  useLayoutEffect(() => {
    const f = foglio.current;
    if (!f || !letti) return;
    if (inFondo.current) f.scrollTop = f.scrollHeight;
    else setSotto(true);
    if (!aperto.current) f.scrollIntoView?.({ block: "nearest" }); // appena aperta: il messaggio più nuovo deve vedersi
    aperto.current = true;
  }, [letti]);

  async function invia() {
    const corpo = testo.trim();
    const file = allegati.ids;
    if ((!corpo && !file.length) || !allegati.pronti || invio) return;
    setInvio(true);
    setErroreInvio(undefined);
    const e = await inviaMessaggio(ctx, { kind: scelta.kind, operator_id: scelta.operator_id, body: corpo, attachments: file, client_message_id: tentativo(corpo, file.join()) });
    if (e.tipo === "ok") {
      chiudiTentativo();
      allegati.svuota(file);
      if (leggiBozza(bozza).trim() === corpo) scriviBozza(bozza, ""); // intanto può averne cominciato un altro
    }
    const problema = e.tipo === "ok" ? undefined : e.tipo === "rete" ? "Attenzione: server non raggiungibile. Il messaggio potrebbe non essere partito: premi di nuovo Invia, non arriverà due volte." : ctx.fallimento(e, "L'invio", (p, azione) => testoAllegatiRespinti(p) ?? testoErroreMessaggi(p, azione));
    if (e.tipo === "problema" && e.problema.code === "allegato_non_pronto") allegati.ricontrolla();
    if (!viva.current) {
      if (problema) { segnaFermo(problema); rileggi(); }
      return;
    }
    setInvio(false);
    if (e.tipo !== "ok") return setErroreInvio(problema);
    setTesto("");
    inFondo.current = true;
    setFondo(true);
    setSotto(false);
    setPagina((p) => aggiungi(p, e.dati.message)); // se in mezzo ne è arrivato un altro, si rilegge tutto
    rileggi();
  }
  async function precedenti() {
    const primo = pagina?.items[0]?.sequence;
    if (!id || !primo || altri) return;
    setAltri(true);
    const e = await leggiMessaggi(ctx, id, primo).catch(() => ({ tipo: "rete" }) as const);
    if (!viva.current) return;
    setAltri(false);
    if (e.tipo === "ok") { setPagina((p) => unisci(p, e.dati)); setErroreAltri(undefined); }
    else setErroreAltri(ctx.fallimento(e, "La lettura dei messaggi precedenti", testoErroreMessaggi));
  }

  const lungo = testo.trim().length;
  return (
    <section className="chat-aperta" aria-labelledby={`${uid}-t`}>
      <h3 id={`${uid}-t`} tabIndex={-1} ref={h}>{scelta.nome}: {TIPO[scelta.kind].toLowerCase()}</h3>
      <p className="aiuto">{chiLegge(scelta, scelta.nome, sede)}</p>
      <Messaggio testo={errore} />
      {errore && <div className="azioni"><button type="button" onClick={() => setRiprova((n) => n + 1)}>Rileggi la conversazione</button></div>}
      <Messaggio testo={erroreAltri} />
      {indietro && <p className="messaggio attenzione">Ci sono messaggi da leggere anche più indietro: premi «Mostra i messaggi precedenti».</p>}
      {pagina?.has_more && <button type="button" disabled={altri} onClick={() => void precedenti()}>{altri ? "Caricamento…" : "Mostra i messaggi precedenti"}</button>}
      <div className="chat-foglio" ref={foglio} role="log" aria-label={`Messaggi con ${scelta.nome}`} tabIndex={0} onScroll={(e) => { const x = e.currentTarget; inFondo.current = x.scrollHeight - x.scrollTop - x.clientHeight < 40; setFondo(inFondo.current); if (inFondo.current) setSotto(false); }}>
        {inRicerca && <p role="status">Caricamento della conversazione…</p>}
        {!id && !pagina && !inRicerca && <p>Nessun messaggio: scrivi il primo.</p>}
        {id && !pagina && !errore && <p role="status">Caricamento della conversazione…</p>}
        <ol>
          {pagina?.items.map((m) => (
            <li key={m.id} className={m.author_side === "ufficio" ? "chat-ufficio" : "chat-operatore"}>
              <p className="chat-autore"><strong>{m.mine ? "Tu" : m.author_name}</strong> · {quandoSede(m.sent_at, ctx.fuso)}</p>
              {m.body && <p className="testo-libero">{m.body}</p>}
              <ElencoFile ctx={ctx} file={m.attachments} puo={puoAllegare} />
              {m.urgent && <p className="chat-urgente">{statoNelMessaggio(m, urgenze)}</p>}
              {scrittoPrima(m) && <p className="aiuto">Scritto il {quandoSede(m.written_at, ctx.fuso)}, arrivato quando è tornata la rete.</p>}
            </li>
          ))}
        </ol>
      </div>
      {sotto && <button type="button" onClick={() => { const f = foglio.current; if (f) f.scrollTop = f.scrollHeight; inFondo.current = true; setFondo(true); setSotto(false); }}>Ci sono messaggi nuovi: vai in fondo</button>}
      {altrove && <p className="messaggio attenzione">{scelta.nome} adesso lavora in un'altra sede: leggerà questo messaggio quando torna qui.</p>}
      {fuoriTurno && !altrove && <p>{scelta.nome} adesso non è in turno, quindi l'app non lo segnala. Il messaggio resta da leggere per il prossimo turno.</p>}
      {!permesso || !puoScrivere ? (
        <p className="messaggio attenzione">{permesso ? `${scelta.nome} non può ricevere messaggi in questa sede: il suo accesso non è attivo, non può leggere questi messaggi oppure non lavora più qui. Puoi solo rileggere.` : "Con il tuo accesso puoi solo rileggere questa conversazione."}</p>
      ) : (
        <form onSubmit={(e) => { e.preventDefault(); void invia(); }}>
          <Messaggio testo={erroreInvio} />
          <div className="campo">
            <label htmlFor={`${uid}-x`}>Messaggio per {scelta.nome}</label>
            <textarea id={`${uid}-x`} rows={3} maxLength={TESTO_MASSIMO} value={testo} readOnly={invio} aria-describedby={`${uid}-a`} onChange={(e) => { setTesto(e.target.value); scriviBozza(bozza, e.target.value); }} />
            <p id={`${uid}-a`} className="aiuto">{lungo > TESTO_MASSIMO - 200 ? `Restano ${TESTO_MASSIMO - lungo} caratteri.` : "Non scrivere qui dati sulla salute dei pazienti."}</p>
          </div>
          <ScegliFile a={allegati} fermo={invio} puo={puoAllegare} />
          <button type="submit" className="primaria" disabled={invio || (!lungo && !allegati.ids.length) || !allegati.pronti}>{invio ? "Invio in corso…" : "Invia"}</button>
        </form>
      )}
    </section>
  );
}
