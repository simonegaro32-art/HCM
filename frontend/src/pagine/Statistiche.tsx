// Pagina «Statistiche» (UI-REP-01…04; visite, operatori, mezzi, viaggi, costi; W-REP-001…006, W-REP-008). Solo la Direzione: la voce di
// menu si vede a quel ruolo, il server decide (403). Ogni numero dice su quanti fatti è calcolato e che cosa vuol dire; un dato che manca si
// dice a parole. Nessun calcolo qui: periodo, sedi e filtri mostrati sopra le tabelle sono quelli della risposta, non quelli del modulo.
// Che cosa vedere, in che ordine e le viste salvate sono di chi guarda (DEC-204).
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import type { Profilo } from "../api/accesso";
import type { Client } from "../api/client";
import { elencoPrestazioni, type Prestazione } from "../cataloghi/api";
import { Messaggio, Selezione } from "../componenti/moduli";
import { PRIORITA, testoPriorita, TESTO_RETE } from "../richieste/testi";
import {
  calcola, data, GRUPPI, leggiRegistro, oggiIn, PERIODI, piuGiorni, STATO_PERIODO, testoErroreStatistiche, type Calcolato, type Domanda, type Periodo, type Registro,
} from "../statistiche/api";
import Approfondisci from "../statistiche/Approfondisci";
import { Andamento, DuePeriodi, FraSedi } from "../statistiche/Confronti";
import Disponi from "../statistiche/Disponi";
import Report from "../statistiche/Report";
import { oraFino } from "../statistiche/reportApi";
import Risultato from "../statistiche/Risultato";
import Scarica from "../statistiche/Scarica";
import { componi, CONFRONTA, giorniScelti, leggiDisposizione, MOSTRA, PARTENZA, PASSI, salvaDisposizione, scelteDa, vistaDa, type Confronta, type Disposizione, type Mostra, type Pannello, type Passo, type Scelte, type Vista } from "../statistiche/scelte";
import Tariffe from "../statistiche/Tariffe";
import Viste from "../statistiche/Viste";

interface Props { client: Client; profilo: Profilo; sessioneScaduta: () => void; fuso?: string | undefined }

/** Una risposta con le scelte che l'hanno chiesta: le righe sopra i numeri e «Torna indietro» vengono da qui, non dal modulo. */
interface Risposta { esito: Calcolato; domanda: Domanda; scelte: Scelte; /** Quante volte erano cambiate le tariffe quando è stata chiesta. */ tariffe: number }

const TIPI = [{ valore: "singola", testo: "Singole" }, { valore: "ricorrente", testo: "Ricorrenti" }];
const TUTTI: Pannello[] = [...GRUPPI.map((g) => ({ panel: g.gruppo, visible: true })), { panel: "motivi", visible: true }];
const VISTA_CAMBIATA = "Attenzione: questa vista ricordava una sede o una prestazione che non c'è più. Controlla le scelte prima di calcolare.";

export default function Statistiche({ client, profilo, sessioneScaduta, fuso = "Europe/Rome" }: Props) {
  const [registro, setRegistro] = useState<Registro | null>(null);
  const [prestazioni, setPrestazioni] = useState<Prestazione[] | null>(null);
  const [senzaPrestazioni, setSenzaPrestazioni] = useState(false);
  // nulla = non letta: la pagina si vede com'è di partenza, e non si può salvare sopra quella che c'è
  const [disposizione, setDisposizione] = useState<Disposizione | null>(null);
  const [errDisposizione, setErrDisposizione] = useState<string | undefined>();
  const [fatto, setFatto] = useState<string | undefined>();
  const [salvo, setSalvo] = useState(false);
  const [dispongo, setDispongo] = useState(false);
  const [vista, setVista] = useState("");
  const [errore, setErrore] = useState<string | undefined>();
  const [avviso, setAvviso] = useState<string | undefined>();
  const [giro, setGiro] = useState(0);
  const [scelte, setScelte] = useState<Scelte>(PARTENZA);
  const [inCorso, setInCorso] = useState(false);
  const [inCoda, setInCoda] = useState(false);
  const [risposta, setRisposta] = useState<Risposta | null>(null);
  // da dove si è arrivati approfondendo, dalla prima risposta in poi
  const [strada, setStrada] = useState<Risposta[]>([]);
  const [erroreStrada, setErroreStrada] = useState<string | undefined>();
  const [report, setReport] = useState(false);
  const [tariffe, setTariffe] = useState(false);
  const [cambiTariffe, setCambiTariffe] = useState(0);
  // calcoli lunghi che non si è voluto o potuto aspettare: la stessa domanda li ritrova invece di metterne in coda un altro
  const lasciati = useRef(new Map<string, string>());
  const [nota, setNota] = useState<string | undefined>();
  const invio = useRef<AbortController | null>(null);
  const viva = useRef(true);
  const titolo = useRef<HTMLHeadingElement>(null);
  const tenant = profilo.tenant_id;
  const metti = (parte: Partial<Scelte>) => setScelte((s) => ({ ...s, ...parte }));

  useEffect(() => {
    const c = new AbortController();
    void Promise.all([leggiRegistro(client, tenant, c.signal), elencoPrestazioni(client, tenant, c.signal), leggiDisposizione(client, tenant, c.signal)]).then(([r, p, d]) => {
      if (c.signal.aborted) return;
      if (r.tipo === "scaduta" || p.tipo === "scaduta" || d.tipo === "scaduta") return sessioneScaduta();
      if (r.tipo !== "ok") return setErrore(r.tipo === "problema" && r.problema.stato === 403 ? testoErroreStatistiche(r.problema) : "Errore: la pagina non si è caricata. Controlla la connessione e riprova.");
      setErrore(undefined);
      setRegistro(r.dati);
      setPrestazioni(p.tipo === "ok" ? p.dati : []);
      setSenzaPrestazioni(p.tipo !== "ok");
      if (d.tipo !== "ok") return setErrDisposizione("Attenzione: la tua disposizione e le tue viste non si sono caricate. Vedi la pagina di partenza; ricaricala per riprovare.");
      setDisposizione(d.dati);
      const prima = d.dati.views.find((v) => v.is_default);
      if (!prima) return;
      const { scelte: s, manca } = scelteDa(prima, r.dati.sites.map((x) => x.id), p.tipo === "ok" ? p.dati.map((x) => x.id) : null);
      setScelte(s);
      setVista(prima.label);
      if (manca) setAvviso(VISTA_CAMBIATA);
    });
    return () => c.abort();
  }, [client, tenant, sessioneScaduta, giro]);
  useEffect(() => { viva.current = true; return () => { viva.current = false; invio.current?.abort(); }; }, []);
  useEffect(() => { if (risposta) titolo.current?.focus(); }, [risposta]);

  const pannelli = disposizione?.panels ?? TUTTI;
  const pronta = registro ? componi(scelte, registro, pannelli, fuso) : null;

  /** Chiede i numeri; ciò che non va torna a chi chiama, che lo scrive accanto al pulsante premuto. `smesso`: nessuna risposta, perché non si è voluto aspettare. */
  async function chiedi(s: Scelte, domanda: Domanda, prima: Risposta[]): Promise<{ sbaglio?: string; smesso?: true }> {
    const c = new AbortController();
    invio.current = c;
    setInCorso(true);
    setErrore(undefined);
    setErroreStrada(undefined);
    setAvviso(undefined);
    setFatto(undefined);
    setNota(undefined);
    const chiave = JSON.stringify([domanda, cambiTariffe]);
    const r = await calcola(client, tenant, domanda, c.signal, (id) => { lasciati.current.set(chiave, id); setInCoda(true); }, lasciati.current.get(chiave)).catch((): { tipo: "rete" } => ({ tipo: "rete" }));
    if (c.signal.aborted) return { smesso: true };
    setInCorso(false);
    setInCoda(false);
    if (r.tipo === "scaduta") { sessioneScaduta(); return {}; }
    const avanti = r.tipo === "rete" && lasciati.current.has(chiave);
    if (!avanti) lasciati.current.delete(chiave);
    if (r.tipo !== "ok") return { sbaglio: avanti ? "Attenzione: server non raggiungibile. Il calcolo va avanti lo stesso: tra poco chiedi di nuovo gli stessi numeri per ritrovarlo." : r.tipo === "rete" ? TESTO_RETE("Il calcolo") : testoErroreStatistiche(r.problema) };
    setStrada(prima);
    setRisposta({ esito: r.dati, domanda, scelte: s, tariffe: cambiTariffe });
    return {};
  }
  async function invia(e: FormEvent) {
    e.preventDefault();
    if (!registro || inCorso) return;
    const ora = componi(scelte, registro, pannelli, fuso); // rifatta adesso: dopo mezzanotte «mese scorso» può essere un altro
    setErrore("errore" in ora ? ora.errore : (await chiedi(scelte, ora.domanda, [])).sbaglio);
  }
  const smetti = () => { invio.current?.abort(); setInCorso(false); setInCoda(false); setNota("Il calcolo va avanti da solo. Se più tardi chiedi gli stessi numeri da questa pagina, lo ritrovi."); };
  async function approfondisci(parte: Partial<Scelte>) {
    if (!registro || !risposta || inCorso) return;
    const { esito } = risposta;
    // i giorni della risposta: dopo mezzanotte «mese scorso» non deve cambiare sotto i piedi
    const s: Scelte = { ...risposta.scelte, periodo: "date", da: esito.period_start, a: piuGiorni(esito.period_end, -1), ...parte };
    const ora = componi(s, registro, pannelli, fuso);
    if ("errore" in ora) return setErroreStrada(ora.errore);
    const prima = scelte;
    setScelte(s);
    const { sbaglio, smesso } = await chiedi(s, ora.domanda, [...strada, risposta]);
    if (!sbaglio && !smesso) return;
    setScelte(prima);
    setErroreStrada(sbaglio);
  }
  const indietro = () => {
    const p = strada.at(-1);
    if (!p || inCorso) return;
    setScelte(p.scelte);
    setStrada(strada.slice(0, -1));
    setErroreStrada(undefined);
    setRisposta(p);
  };

  async function scrivi(panels: Pannello[], views: Vista[], testo: string): Promise<boolean> {
    if (!disposizione || salvo) return false;
    setSalvo(true);
    setErrDisposizione(undefined);
    setFatto(undefined);
    const r = await salvaDisposizione(client, tenant, disposizione.version, { panels, views });
    if (!viva.current) return false;
    if (r.tipo === "ok") {
      setSalvo(false);
      setDisposizione(r.dati);
      setFatto(testo);
      return true;
    }
    if (r.tipo === "scaduta") { sessioneScaduta(); return false; }
    if (r.tipo === "problema" && r.problema.stato === 412) {
      const n = await leggiDisposizione(client, tenant);
      if (!viva.current) return false;
      if (n.tipo === "ok") { setDisposizione(n.dati); setDispongo(false); }
      setErrDisposizione(n.tipo === "ok" ? "Attenzione: avevi già cambiato disposizione o viste in un'altra finestra. Ora vedi quelle: rifai la modifica e salva di nuovo." : "Errore: disposizione e viste sono cambiate in un'altra finestra. Ricarica la pagina.");
    } else {
      setErrDisposizione(r.tipo === "rete" ? TESTO_RETE("Il salvataggio") : r.problema.stato === 403 ? testoErroreStatistiche(r.problema) : r.problema.stato === 422 ? "Errore: la vista non è valida. Scrivi il nome con lettere e numeri normali, diverso da quello delle altre viste." : "Errore: il salvataggio non è riuscito. Riprova tra poco.");
    }
    setSalvo(false);
    return false;
  }

  if (!registro || !prestazioni) {
    return (
      <section>
        <h1>Statistiche</h1>
        {errore ? <><Messaggio testo={errore} /><button type="button" onClick={() => { setErrore(undefined); setGiro((n) => n + 1); }}>Riprova</button></> : <p role="status">Caricamento…</p>}
      </section>
    );
  }
  if (tariffe) return <Tariffe client={client} tenantId={tenant} sessioneScaduta={sessioneScaduta} suCambiate={() => setCambiTariffe((n) => n + 1)} suTorna={() => setTariffe(false)} />;
  if (report) {
    return (
      <Report client={client} tenantId={tenant} sessioneScaduta={sessioneScaduta} registro={registro} prestazioni={senzaPrestazioni ? null : prestazioni} pannelli={pannelli} fuso={fuso}
        daSalvare={(nome) => (pronta && "errore" in pronta ? pronta.errore : vistaDa(scelte, nome, false))} suTorna={() => setReport(false)} />
    );
  }
  const tutte = registro.sites.map((s) => s.id);
  const sedi = scelte.sedi ?? tutte;
  const giorni = giorniScelti(scelte, fuso);
  const spunta = (id: string, si: boolean) => { const n = tutte.filter((x) => (x === id ? si : sedi.includes(x))); metti({ sedi: n.length === tutte.length ? null : n }); };
  const apriVista = (nome: string) => {
    if (salvo) return; // al termine del salvataggio il nome scelto sarebbe di una vista e le scelte di un'altra
    const v = disposizione?.views.find((x) => x.label === nome);
    setVista(nome);
    setFatto(undefined);
    setErrore(undefined);
    if (!v) return setAvviso(undefined);
    const { scelte: s, manca } = scelteDa(v, tutte, senzaPrestazioni ? null : prestazioni.map((x) => x.id));
    setScelte(s);
    setAvviso(manca ? VISTA_CAMBIATA : undefined);
  };
  const vecchia = risposta !== null && (!pronta || "errore" in pronta || JSON.stringify(pronta.domanda) !== JSON.stringify(risposta.domanda));
  // elenco non caricato: il filtro della vista vale lo stesso, e si deve vedere e poter togliere
  const nascosta = scelte.prestazione !== "" && !prestazioni.some((p) => p.id === scelte.prestazione);
  const indicatori = GRUPPI.flatMap((g) => registro.items.filter((d) => d.group === g.gruppo && d.comparable).map((d) => ({ valore: d.metric_key, testo: `${g.titolo}: ${d.label}` })));
  return (
    <section>
      <h1>Statistiche</h1>
      <p>Come sono andate le visite in un periodo, per una o più sedi, quanto sono stati impegnati operatori e mezzi, e quanto costano e rendono le visite. I numeri si calcolano al momento; restano disponibili per un'ora, solo per te, così puoi scaricarli.</p>
      <Messaggio testo={errDisposizione} />
      <Messaggio testo={fatto} tipo="ok" />
      {disposizione && (
        <Viste viste={disposizione.views} scelta={vista} salvo={salvo} suApri={apriVista}
          suSalva={async (v, aperta, testo) => { const si = await scrivi(disposizione.panels, v, testo); if (si) setVista(aperta); return si; }}
          daSalvare={(nome, predefinita) => (pronta && "errore" in pronta ? pronta.errore : vistaDa(scelte, nome, predefinita))} />
      )}
      {dispongo && <Disponi pannelli={pannelli} salvo={salvo} suChiudi={() => setDispongo(false)} suSalva={(p) => void scrivi(p, disposizione?.views ?? [], "Fatto: disposizione salvata. Vale solo per te.").then((si) => { if (si) setDispongo(false); })} />}
      <form onSubmit={(e) => void invia(e)} noValidate>
        <div className="filtri">
          <Selezione id="stat-mostra" etichetta="Che cosa vedere" valore={scelte.mostra} suCambio={(v) => metti({ mostra: v as Mostra })} opzioni={MOSTRA.filter((x) => x.valore !== "sedi" || tutte.length > 1)} />
          <Selezione id="stat-periodo" etichetta="Periodo" valore={scelte.periodo} suCambio={(v) => metti({ periodo: v as Periodo, ...(v === "date" && scelte.periodo !== "date" ? { da: giorni.da, a: giorni.a } : {}) })} opzioni={PERIODI} />
          {scelte.periodo === "date" && (
            <>
              <div className="campo"><label htmlFor="stat-da">Primo giorno</label><input id="stat-da" type="date" value={scelte.da} onChange={(e) => metti({ da: e.target.value })} /></div>
              <div className="campo"><label htmlFor="stat-a">Ultimo giorno (compreso)</label><input id="stat-a" type="date" value={scelte.a} onChange={(e) => metti({ a: e.target.value })} /></div>
            </>
          )}
        </div>
        {scelte.mostra === "periodo" && (
          <div className="filtri">
            <Selezione id="stat-confronta" etichetta="Confronta con" valore={scelte.confronta} suCambio={(v) => metti({ confronta: v as Confronta })} opzioni={CONFRONTA} />
            {scelte.confronta === "date" && (
              <>
                <div className="campo"><label htmlFor="stat-altro-da">Primo giorno dell'altro periodo</label><input id="stat-altro-da" type="date" value={scelte.altroDa} onChange={(e) => metti({ altroDa: e.target.value })} /></div>
                <div className="campo"><label htmlFor="stat-altro-a">Ultimo giorno dell'altro periodo (compreso)</label><input id="stat-altro-a" type="date" value={scelte.altroA} onChange={(e) => metti({ altroA: e.target.value })} /></div>
              </>
            )}
          </div>
        )}
        {scelte.mostra === "andamento" && (
          <div className="filtri">
            <Selezione id="stat-indicatore" etichetta="Indicatore da seguire" valore={scelte.indicatore} suCambio={(v) => metti({ indicatore: v })} vuota="Scegli un indicatore" opzioni={indicatori} />
            <Selezione id="stat-passo" etichetta="Un punto" valore={scelte.passo} suCambio={(v) => metti({ passo: v as Passo })} opzioni={PASSI} />
          </div>
        )}
        <div className="filtri">
          <Selezione id="stat-prestazione" etichetta="Prestazione" valore={scelte.prestazione} suCambio={(v) => metti({ prestazione: v })} vuota="Tutte" opzioni={[...(nascosta ? [{ valore: scelte.prestazione, testo: "Quella della vista (nome non caricato)" }] : []), ...prestazioni.map((p) => ({ valore: p.id, testo: p.name }))]} />
          <Selezione id="stat-priorita" etichetta="Priorità" valore={scelte.priorita} suCambio={(v) => metti({ priorita: v })} vuota="Tutte" opzioni={PRIORITA} />
          <Selezione id="stat-tipo" etichetta="Tipo di richiesta" valore={scelte.tipo} suCambio={(v) => metti({ tipo: v })} vuota="Singole e ricorrenti" opzioni={TIPI} />
        </div>
        {senzaPrestazioni && <Messaggio testo="Attenzione: l'elenco delle prestazioni non si è caricato, quindi non puoi sceglierne una. Ricarica la pagina." />}
        {tutte.length > 1 && (
          <fieldset>
            <legend>Sedi</legend>
            {registro.sites.map((s) => <label key={s.id} className="opzione"><input type="checkbox" checked={sedi.includes(s.id)} onChange={(e) => spunta(s.id, e.target.checked)} /> {s.name}</label>)}
          </fieldset>
        )}
        <Messaggio testo={avviso} />
        <Messaggio testo={errore} />
        <div className="azioni">
          <button type="submit" className="primaria" disabled={inCorso}>{inCorso ? "Calcolo in corso…" : "Calcola"}</button>
          {disposizione && <button type="button" aria-expanded={dispongo} disabled={salvo} onClick={() => { setFatto(undefined); setDispongo((v) => !v); }}>Disponi la pagina</button>}
          <button type="button" disabled={inCorso} onClick={() => setTariffe(true)}>Tariffe per costi e ricavi</button>
          <button type="button" disabled={inCorso} onClick={() => setReport(true)}>Report</button>
        </div>
        <Messaggio testo={nota} tipo="ok" />
        {inCoda && (
          <div className="azioni">
            <p role="status">È un calcolo lungo: può servire qualche minuto. I numeri compaiono qui sotto appena sono pronti.</p>
            <button type="button" onClick={smetti}>Non aspettare</button>
          </div>
        )}
      </form>
      {risposta && (
        <>
          <h2 className="titolo-statistiche" ref={titolo} tabIndex={-1}>Dal {data(risposta.esito.period_start)} al {data(piuGiorni(risposta.esito.period_end, -1))}</h2>
          {vecchia && <Messaggio testo="Attenzione: hai cambiato le scelte qui sopra. I numeri qui sotto sono ancora quelli di prima: premi Calcola per aggiornarli." />}
          {risposta.tariffe !== cambiTariffe && !vecchia && <Messaggio testo="Attenzione: hai cambiato le tariffe. Costi e ricavi qui sotto sono ancora quelli di prima: premi Calcola per aggiornarli." />}
          <Messaggio testo={STATO_PERIODO[risposta.esito.period_state]} />
          {strada.length > 0 && <div className="azioni"><button type="button" disabled={inCorso} onClick={indietro}>Torna ai numeri di prima</button></div>}
          <Numeri {...risposta} registro={registro} pannelli={pannelli} prestazioni={prestazioni} fuso={fuso}
            file={<Scarica key={risposta.esito.query_id} client={client} tenantId={tenant} sessioneScaduta={sessioneScaduta} calcolo={{ id: risposta.esito.query_id, da: risposta.esito.period_start, dopo: risposta.esito.period_end }} />}
            strade={<Approfondisci key={`strade-${risposta.esito.query_id}`} esito={risposta.esito} definizioni={registro.items} passo={risposta.domanda.comparison?.kind === "andamento" ? risposta.domanda.comparison.step : null} inCorso={inCorso} errore={erroreStrada} suVai={(p) => void approfondisci(p)} />} />
        </>
      )}
    </section>
  );
}

/** Sedi, filtri e ora dei dati, poi la forma che risponde alla domanda fatta: quella della risposta, non quella scelta ora nel modulo. */
function Numeri({ esito, domanda, scelte, registro, pannelli, prestazioni, fuso, file, strade }: Risposta & { file: ReactNode; strade: ReactNode; registro: Registro; pannelli: Pannello[]; prestazioni: Prestazione[]; fuso: string }) {
  const f = esito.filters;
  const filtri = [
    f.service_id ? `prestazione ${prestazioni.find((p) => p.id === f.service_id)?.name ?? "scelta"}` : "", f.priority ? `priorità ${testoPriorita(f.priority).toLowerCase()}` : "", f.kind ? `solo richieste ${f.kind === "singola" ? "singole" : "ricorrenti"}` : "",
  ].filter(Boolean);
  const letti = new Date(esito.data_as_of);
  const ora = new Intl.DateTimeFormat("it-IT", { hour: "2-digit", minute: "2-digit", timeZone: fuso }).format(letti);
  const comuni = { esito, definizioni: registro.items, pannelli, filtrato: filtri.length > 0 };
  const c = domanda.comparison;
  return (
    <>
      <p>
        {esito.sites.length === 1 ? "Sede" : "Sedi"}: {esito.sites.map((s) => s.name).join(", ")}. {filtri.length ? `Filtri: ${filtri.join(", ")}.` : "Nessun filtro."} Dati aggiornati alle {ora} del {data(oggiIn(fuso, letti))}.
      </p>
      {file}
      <p className="aiuto">Nel file ci sono gli stessi numeri, con periodo, sedi e filtri; in PDF ed Excel anche le definizioni. Puoi scaricarlo fino alle {oraFino(esito.available_until, fuso)}.</p>
      {strade}
      {!c ? <Risultato {...comuni} /> : c.kind === "periodo" ? <DuePeriodi {...comuni} /> : c.kind === "sedi" ? <FraSedi {...comuni} indicatore={scelte.indicatore} /> : <Andamento esito={esito} definizioni={registro.items} passo={c.step} />}
    </>
  );
}
