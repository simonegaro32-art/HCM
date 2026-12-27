// Cercare nell'archivio di messaggi e annunci (W-CHT-020, W-CHT-007; DEC-185…187). Chi la usa: l'ufficio, per ritrovare che cosa si è
// detto o un documento. Azione primaria: cercare. Rileggere da qui non segna letto nulla.
import { useCallback, useEffect, useId, useRef, useState } from "react";
import { Messaggio, Selezione } from "../componenti/moduli";
import type { ContestoHub } from "../hub/contesto";
import { quandoSede } from "../trasferimenti/ora";
import { ElencoFile } from "./Allegati";
import { leggiMessaggi, type MessaggioChat } from "./api";
import { accoda, ALLEGATI, cercaArchivio, DOVE, nonGuardati, PAROLE_MASSIME, SENZA_FILTRI, testoErroreArchivio, URGENTI, type Filtri, type PaginaArchivio, type Trovato } from "./archivio";
import { testoErroreMessaggi, TIPO } from "./testi";
import { statoNelMessaggio } from "./urgenze";

/** Messaggi mostrati attorno a quello trovato. */
const DOPO = 5;
const PRIMA = 5;

export function Archivio({ ctx, davanti, operatori, puoAllegare, suApri, suChiudi }: {
  ctx: ContestoHub; /** Falso mentre si guarda una conversazione aperta da qui. */ davanti: boolean; operatori: { id: string; nome: string }[]; /** PER-051. */ puoAllegare: boolean; suApri(x: Trovato): void; suChiudi(): void;
}) {
  const uid = useId();
  const [filtri, setFiltri] = useState<Filtri>(SENZA_FILTRI);
  const [fatta, setFatta] = useState<{ filtri: Filtri; pagina: PaginaArchivio } | null>(null);
  const [stato, setStato] = useState<"cerca" | "altri" | null>("cerca");
  const [errore, setErrore] = useState<string | undefined>();
  const corsa = useRef<AbortController | null>(null);
  const titolo = useRef<HTMLHeadingElement>(null);

  const cerca = useCallback(async (f: Filtri, dopo?: PaginaArchivio) => {
    corsa.current?.abort(); // la risposta a una ricerca di prima non copre quella nuova
    const c = new AbortController();
    corsa.current = c;
    setStato(dopo ? "altri" : "cerca");
    setErrore(undefined);
    const e = await cercaArchivio(ctx, f, dopo?.next_cursor ?? undefined, c.signal).catch(() => ({ tipo: "rete" }) as const);
    if (c.signal.aborted) return;
    setStato(null);
    if (e.tipo === "ok") return setFatta({ filtri: f, pagina: dopo ? accoda(dopo, e.dati) : e.dati });
    if (!dopo) setFatta(null); // sotto un errore i risultati di prima sembrerebbero di questa ricerca
    setErrore(ctx.fallimento(e, "La ricerca", testoErroreArchivio));
  }, [ctx]);
  useEffect(() => { if (davanti) titolo.current?.focus(); }, [davanti]);
  useEffect(() => { void cerca(SENZA_FILTRI); return () => corsa.current?.abort(); }, [cerca]);

  const metti = (k: keyof Filtri) => (v: string) => setFiltri((f) => ({ ...f, [k]: v }));
  const pagina = fatta?.pagina;
  const cercato = !!fatta?.filtri.q.trim();
  const filtrato = !!fatta && Object.values(fatta.filtri).some((v) => v.trim());
  return (
    <section aria-labelledby={`${uid}-t`}>
      <h2 id={`${uid}-t`} tabIndex={-1} ref={titolo}>Cercare nell'archivio</h2>
      <div className="azioni"><button type="button" onClick={suChiudi}>Torna ai messaggi</button></div>
      <form className="riquadro-chat" role="search" aria-label="Archivio di messaggi e annunci" onSubmit={(e) => { e.preventDefault(); void cerca(filtri); }}>
        <div className="campo">
          <label htmlFor={`${uid}-q`}>Parole da cercare (facoltative)</label>
          <input id={`${uid}-q`} type="search" autoComplete="off" maxLength={PAROLE_MASSIME} value={filtri.q} aria-describedby={`${uid}-qa`} onChange={(e) => metti("q")(e.target.value)} />
          <p id={`${uid}-qa`} className="aiuto">Si cercano nei testi, nei nomi dei file e dentro PDF, Word, Excel, foto e scansioni. Basta l'inizio di una parola. Foto e scansioni si leggono in automatico: qualche parola può sfuggire. Le immagini dentro un documento non si leggono.</p>
        </div>
        <div className="filtri">
          <Selezione id={`${uid}-d`} etichetta="Dove" valore={filtri.kind} suCambio={metti("kind")} vuota="Messaggi e annunci" opzioni={DOVE} />
          <Selezione id={`${uid}-o`} etichetta="Operatore" valore={filtri.operator} suCambio={metti("operator")} vuota="Tutti" opzioni={operatori.map((o) => ({ valore: o.id, testo: o.nome }))} />
          <div className="campo"><label htmlFor={`${uid}-da`}>Dal giorno</label><input id={`${uid}-da`} type="date" value={filtri.from} onChange={(e) => metti("from")(e.target.value)} /></div>
          <div className="campo"><label htmlFor={`${uid}-a`}>Al giorno</label><input id={`${uid}-a`} type="date" value={filtri.to} onChange={(e) => metti("to")(e.target.value)} /></div>
          <Selezione id={`${uid}-f`} etichetta="Allegati" valore={filtri.attachment} suCambio={metti("attachment")} vuota="Con o senza" opzioni={ALLEGATI} />
          <Selezione id={`${uid}-u`} etichetta="Urgenza" valore={filtri.urgent} suCambio={metti("urgent")} vuota="Tutti" opzioni={URGENTI} />
        </div>
        {(filtri.operator || filtri.urgent) && filtri.kind !== "sede" && filtri.kind !== "individuale" && <p className="aiuto">Con un operatore o un'urgenza si cercano solo i messaggi: gli annunci sono per tutti.</p>}
        <div className="azioni">
          <button type="submit" className="primaria" disabled={stato === "cerca"}>Cerca</button>
          <button type="button" onClick={() => { setFiltri(SENZA_FILTRI); void cerca(SENZA_FILTRI); }}>Togli parole e filtri</button>
        </div>
      </form>
      <Messaggio testo={errore} />
      <p role="status">{stato === "cerca" ? "Ricerca in corso…" : pagina ? esito(pagina, filtrato) + (pagina.items.length ? ` Aggiornato al ${quandoSede(pagina.as_of, ctx.fuso)}.` : "") : ""}</p>
      {pagina && stato !== "cerca" && (
        <>
          {nonGuardati(pagina, cercato).map((t) => <p key={t} className={t.startsWith("Attenzione") ? "messaggio attenzione" : "aiuto"}>{t}</p>)}
          <ul className="annunci" aria-label="Risultati">{pagina.items.map((x) => <Risultato key={x.id} ctx={ctx} x={x} puoAllegare={puoAllegare} suApri={suApri} />)}</ul>
          {pagina.next_cursor && <button type="button" disabled={stato === "altri"} onClick={() => void cerca(fatta.filtri, pagina)}>{stato === "altri" ? "Caricamento…" : "Mostra i più vecchi"}</button>}
        </>
      )}
    </section>
  );
}

function esito(p: PaginaArchivio, filtrato: boolean): string {
  const n = p.items.length;
  if (!n) return filtrato ? "Nessun risultato. Prova con meno parole o meno filtri." : "Nell'archivio di questa sede non c'è ancora nulla.";
  return `${p.next_cursor ? "I più recenti: " : ""}${n} ${n === 1 ? "risultato" : "risultati"}.`;
}

function Risultato({ ctx, x, puoAllegare, suApri }: { ctx: ContestoHub; x: Trovato; puoAllegare: boolean; suApri(x: Trovato): void }) {
  const uid = useId();
  const [vicini, setVicini] = useState<MessaggioChat[] | null>(null);
  const [carica, setCarica] = useState(false);
  const [errore, setErrore] = useState<string | undefined>();
  const viva = useRef(true);
  useEffect(() => { viva.current = true; return () => { viva.current = false; }; }, []);
  const dentro = x.attachments.filter((f) => x.found_in_files.includes(f.id)).map((f) => f.name);
  const titolo = x.kind === "annuncio" ? `Annuncio: ${x.title}` : `${x.operator_name}: ${TIPO[x.kind].toLowerCase()}`;
  async function leggiVicini() {
    if (!x.conversation_id || !x.sequence || carica) return;
    setCarica(true);
    setErrore(undefined);
    const e = await leggiMessaggi(ctx, x.conversation_id, x.sequence + DOPO + 1).catch(() => ({ tipo: "rete" }) as const);
    if (!viva.current) return;
    setCarica(false);
    if (e.tipo === "ok") setVicini(e.dati.items.filter((m) => m.sequence >= x.sequence! - PRIMA));
    else setErrore(ctx.fallimento(e, "La lettura dei messaggi vicini", testoErroreMessaggi));
  }
  return (
    <li aria-labelledby={`${uid}-t`}>
      <h3 id={`${uid}-t`}>{titolo}</h3>
      <p className="chat-autore"><strong>{x.mine ? "Tu" : x.author_name}</strong> · {quandoSede(x.sent_at, ctx.fuso)}</p>
      {x.archived_at && <p className="aiuto">In archivio dal {quandoSede(x.archived_at, ctx.fuso)}: non vale più.</p>}
      {x.body && <p className="testo-libero">{x.body}</p>}
      {x.urgent && <p className="chat-urgente">{statoNelMessaggio(x, null)}</p>}
      <ElencoFile ctx={ctx} file={x.attachments} puo={puoAllegare} />
      {dentro.length > 0 && <p className="aiuto">Trovato dentro {dentro.length === 1 ? "il file" : "i file"} {dentro.map((n) => `«${n}»`).join(", ")}.</p>}
      {x.kind !== "annuncio" && (
        <div className="azioni">
          <button type="button" aria-expanded={!!vicini} aria-describedby={`${uid}-t`} disabled={carica} onClick={() => (vicini ? setVicini(null) : void leggiVicini())}>{carica ? "Caricamento…" : vicini ? "Nascondi i messaggi vicini" : "Leggi i messaggi vicini"}</button>
          <button type="button" aria-describedby={`${uid}-t`} onClick={() => suApri(x)}>Apri la conversazione</button>
        </div>
      )}
      <Messaggio testo={errore} />
      {vicini && <Vicini ctx={ctx} messaggi={vicini} trovato={x.id} puoAllegare={puoAllegare} />}
    </li>
  );
}

function Vicini({ ctx, messaggi, trovato, puoAllegare }: { ctx: ContestoHub; messaggi: MessaggioChat[]; trovato: string; puoAllegare: boolean }) {
  const quello = useRef<HTMLLIElement>(null);
  useEffect(() => quello.current?.scrollIntoView?.({ block: "nearest" }), []); // il foglio è basso: quello trovato deve vedersi
  return (
    <div className="chat-foglio" role="region" aria-label="Messaggi vicini" tabIndex={0}>
      <ol>
        {messaggi.map((m) => (
          <li key={m.id} className={m.author_side === "ufficio" ? "chat-ufficio" : "chat-operatore"} {...(m.id === trovato ? { "aria-current": "true" as const, ref: quello } : {})}>
            <p className="chat-autore"><strong>{m.mine ? "Tu" : m.author_name}</strong> · {quandoSede(m.sent_at, ctx.fuso)}{m.id === trovato ? " · quello trovato" : ""}</p>
            {m.body && <p className="testo-libero">{m.body}</p>}
            <ElencoFile ctx={ctx} file={m.attachments} puo={puoAllegare} />
          </li>
        ))}
      </ol>
    </div>
  );
}
