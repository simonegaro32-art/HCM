// Annunci di sede (W-CHT-010, W-CHT-011, W-CHT-012; UI-CHT-07, UI-CHT-09; DEC-178, DEC-179). Chi la usa: l'ufficio, per dire una cosa
// a tutti gli operatori della sede. Azione primaria: pubblicare. Un annuncio pubblicato non si cambia: si archivia, e resta leggibile.
import { useCallback, useEffect, useId, useRef, useState } from "react";
import {
  apertoSenzaRete, ARCHIVIA_INCERTO, archiviaAnnuncio, esitoIncerto, leggiAnnunci, leggiAperture, PUBBLICA_INCERTO, pubblicaAnnuncio, RILETTURA_ANNUNCI_MS, TESTO_MASSIMO, testoAperture, testoErroreAnnunci, testoStato, TITOLO_MASSIMO,
  type Annuncio, type Aperture, type ElencoAnnunci, type Stato,
} from "../annunci/api";
import type { Client } from "../api/client";
import { Messaggio } from "../componenti/moduli";
import { useSede } from "../contesto/sede";
import { ElencoFile, ScegliFile, useAllegati } from "../messaggi/Allegati";
import { testoAllegatiRespinti } from "../messaggi/file";
import { useHub, type ContestoHub } from "../hub/contesto";
import { quandoSede } from "../trasferimenti/ora";

/** Ciò che si sta scrivendo. `id` vale per il contenuto già tentato (`inviato`): riprovando non si pubblica due volte. */
interface Bozza { titolo: string; testo: string; giorno: string; id?: string; inviato?: string; errore?: string }
const VUOTA: Bozza = { titolo: "", testo: "", giorno: "" };
const BOZZA = "annuncio";
const BOZZA_FILE = "annuncio:file";
const ATTESE = 3;

interface Vista { dati: ElencoAnnunci; voci: Annuncio[]; /** Nell'archivio ce ne sono di più vecchi. */ altri: boolean }
/** La rilettura della prima pagina non toglie le pagine già caricate; se non si toccano più, si riparte dall'inizio. */
function conPrimaPagina(v: Vista | null, dati: ElencoAnnunci): Vista {
  const nuovi = new Set(dati.items.map((x) => x.id));
  const archivio = v !== null && v.dati.items.some((x) => x.archived_at) && v.voci.some((x) => nuovi.has(x.id));
  return archivio ? { dati, voci: [...dati.items, ...v.voci.filter((x) => !nuovi.has(x.id))], altri: v.altri } : { dati, voci: dati.items, altri: dati.has_more };
}

export default function Annunci({ client }: { client: Client }) {
  const ctx = useHub(client);
  const { sede, leggiBozza, scriviBozza } = useSede();
  const uid = useId();
  const [stato, setStato] = useState<Stato>("attivi");
  const [vista, setVista] = useState<Vista | null>(null);
  const [cerca, setCerca] = useState(false); // si sta caricando una pagina dell'archivio
  const [puoPubblicare, setPuoPubblicare] = useState(false); // resta cambiando elenco: il modulo non sparisce mentre pubblica
  const [puoAllegare, setPuoAllegare] = useState(false);
  const [errore, setErrore] = useState<string | undefined>();
  const [fatto, setFatto] = useState<{ testo: string; tipo: "ok" | "attenzione" } | undefined>();
  const [negato, setNegato] = useState(false);
  const [giro, setGiro] = useState(0);
  const [scrive, setScrive] = useState(() => leggiBozza(BOZZA) !== "" || leggiBozza(BOZZA_FILE) !== "");
  const titolo = useRef<HTMLHeadingElement>(null);
  const viva = useRef(true);
  const quale = useRef(stato);
  quale.current = stato;
  useEffect(() => { viva.current = true; return () => { viva.current = false; }; }, []);

  useEffect(() => {
    let c = new AbortController();
    let inCorso = false;
    let attese = 0;
    const leggi = () => {
      if (inCorso) {
        setErrore("Errore: il server non risponde. L'aggiornamento degli annunci si riprova da solo.");
        if (++attese < ATTESE) return;
      }
      c.abort(); // una risposta vecchia non copre una nuova
      c = new AbortController();
      const { signal } = c;
      inCorso = true;
      attese = 0;
      leggiAnnunci(ctx, stato, undefined, signal).then((e) => {
        if (signal.aborted) return;
        inCorso = false;
        if (e.tipo === "ok") { setVista((v) => conPrimaPagina(v, e.dati)); setPuoPubblicare(e.dati.can_publish); setPuoAllegare(e.dati.can_attach); setErrore(undefined); return; }
        if (e.tipo === "problema" && e.problema.stato === 403) { clearInterval(t); setVista(null); setNegato(true); return; }
        setErrore(ctx.fallimento(e, "La lettura degli annunci", testoErroreAnnunci));
      }, () => undefined);
    };
    const t = setInterval(leggi, RILETTURA_ANNUNCI_MS);
    leggi();
    return () => { clearInterval(t); c.abort(); };
  }, [ctx, stato, giro]);
  const rileggi = useCallback(() => setGiro((n) => n + 1), []);

  function mostra(s: Stato) {
    if (s === quale.current) return;
    setStato(s);
    setVista(null);
    setCerca(false);
    setErrore(undefined);
    setFatto(undefined);
  }
  const visti = vista?.voci ?? [];
  async function piuVecchi() {
    const ultimo = visti.at(-1);
    if (!ultimo || cerca) return;
    setCerca(true);
    const e = await leggiAnnunci(ctx, "archiviati", ultimo.id).catch(() => ({ tipo: "rete" }) as const);
    if (!viva.current || quale.current !== "archiviati") return;
    setCerca(false);
    if (e.tipo === "ok") setVista((v) => (v && v.voci.at(-1)?.id === ultimo.id ? { ...v, voci: [...v.voci, ...e.dati.items], altri: e.dati.has_more } : v));
    else setErrore(ctx.fallimento(e, "La lettura degli annunci precedenti", testoErroreAnnunci));
  }
  function esito(testo: string, tipo: "ok" | "attenzione" = "ok") {
    setFatto({ testo, tipo });
    rileggi();
    titolo.current?.focus(); // il pulsante premuto non c'è più
  }

  if (negato) {
    return (
      <section aria-labelledby={`${uid}-t`}>
        <h2 id={`${uid}-t`}>Annunci</h2>
        <Messaggio testo="Errore: il tuo accesso non consente di leggere gli annunci. Se ti serve, chiedilo alla Direzione." />
      </section>
    );
  }
  return (
    <section aria-labelledby={`${uid}-t`}>
      <h2 id={`${uid}-t`} tabIndex={-1} ref={titolo}>Annunci per gli operatori</h2>
      <p>Li leggono nell'app tutti gli operatori che lavorano adesso nella sede {sede.name}; chi non è in turno lo trova al turno dopo. Non possono rispondere. Un annuncio pubblicato non si modifica: per correggerlo archivialo e pubblicane un altro.</p>
      <Messaggio testo={fatto?.testo} {...(fatto?.tipo === "ok" ? { tipo: "ok" as const } : {})} />
      <Messaggio testo={errore && vista ? `${errore} Qui sotto vedi gli annunci di prima.` : errore} />
      {puoPubblicare && !scrive && <div className="azioni"><button type="button" className="primaria" onClick={() => { setFatto(undefined); setScrive(true); }}>Scrivi un annuncio</button></div>}
      {puoPubblicare && scrive && (
        <Nuovo ctx={ctx} sede={sede.name} puoAllegare={puoAllegare} suChiudi={() => { scriviBozza(BOZZA, ""); scriviBozza(BOZZA_FILE, ""); setScrive(false); titolo.current?.focus(); }} suForse={rileggi}
          suPubblicato={(a) => {
            setScrive(false);
            mostra(a.archived_at ? "archiviati" : "attivi");
            if (a.archived_at) esito(`Attenzione: annuncio «${a.title}» era già stato pubblicato, e ora è in archivio.`, "attenzione"); // si riprovava dopo una risposta persa
            else esito(`Fatto: annuncio «${a.title}» pubblicato.`);
          }} />
      )}
      <nav className="pagine" aria-label="Quali annunci">
        <button type="button" aria-current={stato === "attivi" ? "page" : undefined} onClick={() => mostra("attivi")}>Attivi</button>
        <button type="button" aria-current={stato === "archiviati" ? "page" : undefined} onClick={() => mostra("archiviati")}>Archivio</button>
      </nav>
      {!vista && !errore && <p role="status">Caricamento degli annunci…</p>}
      {vista && visti.length === 0 && <p role="status">{stato === "attivi" ? "Nessun annuncio attivo in questa sede." : "Nessun annuncio in archivio."}</p>}
      <ul className="annunci">
        {visti.map((a) => (
          <Voce key={a.id} ctx={ctx} a={a} puoAllegare={puoAllegare} puoArchiviare={puoPubblicare} puoVedere={vista?.dati.can_see_views === true} rileggi={rileggi} suIncerto={(testo) => esito(testo, "attenzione")} suArchiviato={() => esito(`Fatto: annuncio «${a.title}» archiviato. Lo trovi in Archivio.`)} />
        ))}
      </ul>
      {stato === "archiviati" && vista?.altri && <button type="button" disabled={cerca} onClick={() => void piuVecchi()}>{cerca ? "Caricamento…" : "Mostra gli annunci precedenti"}</button>}
    </section>
  );
}

function Nuovo({ ctx, sede, puoAllegare, suPubblicato, suChiudi, suForse }: { ctx: ContestoHub; sede: string; puoAllegare: boolean; suPubblicato(a: Annuncio): void; suChiudi(): void; /** L'esito non si sa: conviene rileggere. */ suForse(): void }) {
  const { leggiBozza, scriviBozza } = useSede();
  const uid = useId();
  const [b, setB] = useState<Bozza>(() => { const x = leggiBozza(BOZZA); return x ? (JSON.parse(x) as Bozza) : VUOTA; });
  const [invio, setInvio] = useState(false);
  const allegati = useAllegati(ctx, BOZZA_FILE);
  const viva = useRef(true);
  const primo = useRef<HTMLInputElement>(null);
  useEffect(() => { viva.current = true; primo.current?.focus(); return () => { viva.current = false; }; }, []);
  // la bozza resta anche cambiando pagina, con l'esito di un invio che non si è visto finire
  const salva = (x: Bozza) => { scriviBozza(BOZZA, JSON.stringify(x)); if (viva.current) setB(x); };
  const cambia = (x: Partial<Bozza>) => { const { errore: _via, ...resto } = b; salva({ ...resto, ...x }); };
  const pronto = b.titolo.trim() !== "" && b.testo.trim() !== "" && allegati.pronti;

  async function pubblica() {
    if (!pronto || invio) return;
    const corpo = { title: b.titolo.trim(), body: b.testo.trim(), last_day: b.giorno || null, attachments: allegati.ids };
    const inviato = JSON.stringify(corpo);
    const { errore: _via, ...pulita } = b;
    const tentata = { ...pulita, inviato, id: b.id && b.inviato === inviato ? b.id : crypto.randomUUID() };
    salva(tentata);
    setInvio(true);
    const e = await pubblicaAnnuncio(ctx, { ...corpo, client_announcement_id: tentata.id });
    if (e.tipo === "ok") {
      scriviBozza(BOZZA, "");
      allegati.svuota(corpo.attachments);
      if (viva.current) suPubblicato(e.dati);
      return;
    }
    const perche = esitoIncerto(e) ? PUBBLICA_INCERTO : ctx.fallimento(e, "La pubblicazione", (p, azione) => testoAllegatiRespinti(p) ?? testoErroreAnnunci(p, azione));
    if (e.tipo === "problema" && e.problema.code === "allegato_non_pronto") allegati.ricontrolla();
    if (e.tipo === "scaduta") return; // uscito: niente resta in memoria
    salva({ ...tentata, errore: perche });
    if (!viva.current) return;
    setInvio(false);
    suForse();
  }

  const restano = TESTO_MASSIMO - b.testo.length;
  return (
    <form className="riquadro-chat nuovo-annuncio" aria-label="Nuovo annuncio" onSubmit={(e) => { e.preventDefault(); void pubblica(); }}>
      <h3>Nuovo annuncio</h3>
      <div className="campo">
        <label htmlFor={`${uid}-t`}>Titolo</label>
        <input id={`${uid}-t`} ref={primo} type="text" autoComplete="off" maxLength={TITOLO_MASSIMO} value={b.titolo} readOnly={invio} onChange={(e) => cambia({ titolo: e.target.value })} />
      </div>
      <div className="campo">
        <label htmlFor={`${uid}-x`}>Testo</label>
        <textarea id={`${uid}-x`} rows={6} maxLength={TESTO_MASSIMO} value={b.testo} readOnly={invio} aria-describedby={`${uid}-a`} onChange={(e) => cambia({ testo: e.target.value })} />
        <p id={`${uid}-a`} className="aiuto">{restano < 400 ? `Restano ${restano} caratteri.` : "Lo leggono tutti: non scrivere nomi di pazienti né dati sulla salute."}</p>
      </div>
      <div className="campo">
        <label htmlFor={`${uid}-g`}>Ultimo giorno (facoltativo)</label>
        <input id={`${uid}-g`} type="date" value={b.giorno} readOnly={invio} aria-describedby={`${uid}-ga`} onChange={(e) => cambia({ giorno: e.target.value })} />
        <p id={`${uid}-ga`} className="aiuto">A fine giornata passa da solo in archivio. Senza una data resta attivo finché non lo archivi.</p>
      </div>
      <ScegliFile a={allegati} fermo={invio} puo={puoAllegare} />
      <p>Lo leggeranno tutti gli operatori che lavorano nella sede {sede}. Dopo la pubblicazione non si modifica.</p>
      <Messaggio testo={b.errore} />
      <div className="azioni">
        <button type="submit" className="primaria" disabled={invio || !pronto}>{invio ? "Pubblicazione in corso…" : "Pubblica l'annuncio"}</button>
        <button type="button" disabled={invio} onClick={suChiudi}>Butta via la bozza</button>
      </div>
    </form>
  );
}

function Voce({ ctx, a, puoAllegare, puoArchiviare, puoVedere, suArchiviato, suIncerto, rileggi }: { ctx: ContestoHub; a: Annuncio; puoAllegare: boolean; puoArchiviare: boolean; puoVedere: boolean; suArchiviato(): void; /** Forse è già in archivio: la voce può sparire, quindi lo dice la pagina. */ suIncerto(perche: string): void; rileggi(): void }) {
  const uid = useId();
  const [chiede, setChiede] = useState(false);
  const [invio, setInvio] = useState(false);
  const [errore, setErrore] = useState<string | undefined>();
  const [vede, setVede] = useState(false);
  const viva = useRef(true);
  useEffect(() => { viva.current = true; return () => { viva.current = false; }; }, []);
  const conferma = useRef<HTMLButtonElement>(null);
  useEffect(() => { if (chiede) conferma.current?.focus(); }, [chiede]);

  async function archivia() {
    if (invio) return;
    setInvio(true);
    setErrore(undefined);
    const e = await archiviaAnnuncio(ctx, a);
    if (!viva.current) return;
    setInvio(false);
    if (e.tipo === "ok") return suArchiviato();
    setChiede(false);
    const incerto = esitoIncerto(e);
    const perche = incerto ? ARCHIVIA_INCERTO : ctx.fallimento(e, "L'archiviazione", testoErroreAnnunci);
    if (perche && (incerto || (e.tipo === "problema" && e.problema.stato === 409))) return suIncerto(`${perche} (annuncio «${a.title}»)`);
    setErrore(perche);
    rileggi();
  }
  const aperture = testoAperture(a);
  return (
    <li>
      <article aria-labelledby={`${uid}-t`}>
        <h3 id={`${uid}-t`}>{a.title}</h3>
        <p className="aiuto">{a.author_name}, {quandoSede(a.published_at, ctx.fuso)} · {testoStato(a, ctx.fuso)}</p>
        <p className="testo-libero">{a.body}</p>
        <ElencoFile ctx={ctx} file={a.attachments} puo={puoAllegare} />
        {aperture && <p>{aperture}</p>}
        <Messaggio testo={errore} />
        <div className="azioni">
          {puoVedere && <button type="button" aria-expanded={vede} aria-controls={`${uid}-v`} onClick={() => setVede(!vede)}>{vede ? "Nascondi chi l'ha aperto" : "Vedi chi l'ha aperto"}</button>}
          {puoArchiviare && !a.archived_at && !chiede && <button type="button" onClick={() => setChiede(true)}>Archivia</button>}
        </div>
        {chiede && (
          <div className="messaggio attenzione" role="group" aria-label={`Archiviare «${a.title}»?`}>
            <p>Gli operatori non lo vedranno più fra gli annunci attivi. Resta in archivio e non torna attivo.</p>
            <div className="azioni">
              <button type="button" ref={conferma} disabled={invio} onClick={() => void archivia()}>{invio ? "Archiviazione in corso…" : "Sì, archivia"}</button>
              <button type="button" disabled={invio} onClick={() => setChiede(false)}>Lascialo attivo</button>
            </div>
          </div>
        )}
        <div id={`${uid}-v`}>{vede && puoVedere && <ChiHaAperto ctx={ctx} id={a.id} quanti={a.opened_count ?? 0} />}</div>
      </article>
    </li>
  );
}

function ChiHaAperto({ ctx, id, quanti }: { ctx: ContestoHub; id: string; /** Cambia quando qualcun altro lo apre. */ quanti: number }) {
  const [dati, setDati] = useState<Aperture | null>(null);
  const [errore, setErrore] = useState<string | undefined>();
  const [riprova, setRiprova] = useState(0);
  useEffect(() => {
    const c = new AbortController();
    leggiAperture(ctx, id, c.signal).then((e) => {
      if (c.signal.aborted) return;
      if (e.tipo === "ok") { setDati(e.dati); setErrore(undefined); }
      else { if (e.tipo === "problema" && [403, 404].includes(e.problema.stato)) setDati(null); setErrore(ctx.fallimento(e, "La lettura di chi l'ha aperto", testoErroreAnnunci)); }
    }, () => undefined);
    return () => c.abort();
  }, [ctx, id, quanti, riprova]);
  return (
    <>
      <Messaggio testo={errore} />
      {errore && <button type="button" onClick={() => setRiprova((n) => n + 1)}>Riprova</button>}
      {!dati && !errore && <p role="status">Caricamento…</p>}
      {dati && (
        <>
          <p className="aiuto">Sappiamo che è stato aperto, non se è stato letto fino in fondo o capito.</p>
          {dati.items.length === 0 ? <p>Nessuno l'ha ancora aperto.</p> : (
            <ul className="aperture">
              {dati.items.map((x, i) => (
                <li key={i}><strong>{x.operator_name}</strong>: {quandoSede(x.first_opened_at, ctx.fuso)}{apertoSenzaRete(x) ? `, senza rete (arrivato il ${quandoSede(x.received_at, ctx.fuso)})` : ""}</li>
              ))}
            </ul>
          )}
        </>
      )}
    </>
  );
}
