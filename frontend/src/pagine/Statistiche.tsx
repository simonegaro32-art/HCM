// Pagina «Statistiche» (UI-REP-01 e UI-REP-02, visite, operatori, mezzi e viaggi; W-REP-001…004, W-REP-006, W-REP-008). Solo la Direzione: la voce di
// menu si vede a quel ruolo, il server decide (403). Ogni numero dice su quanti fatti è calcolato e che cosa vuol dire; un dato che manca si
// dice a parole. Nessun calcolo qui: periodo, sedi e filtri mostrati sopra le tabelle sono quelli della risposta, non quelli del modulo.
import { Fragment, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import type { Profilo } from "../api/accesso";
import type { Client } from "../api/client";
import { elencoPrestazioni, type Prestazione } from "../cataloghi/api";
import { Messaggio, Selezione } from "../componenti/moduli";
import { MOTIVI_ESECUZIONE } from "../hub/testi";
import { PRIORITA, testoPriorita, TESTO_RETE } from "../richieste/testi";
import { testoMotivoAnnulla } from "../richieste/varTesti";
import {
  calcola, controllaDate, data, ESITI, giorniDi, GRUPPI, gruppoDi, leggiRegistro, mancaSempre, nomeRiga, oggiIn, ore, percento, PERCHE_MANCA, PERIODI, piuGiorni, SENZA_FILTRI, STATO_PERIODO, suCheCosa, testoErroreStatistiche, NASCOSTO, valore,
  type Definizione, type Domanda, type EsitoStatistiche, type Periodo, type Qualifica, type Registro,
} from "../statistiche/api";

interface Props { client: Client; profilo: Profilo; sessioneScaduta: () => void; fuso?: string | undefined }

const TIPI = [{ valore: "singola", testo: "Singole" }, { valore: "ricorrente", testo: "Ricorrenti" }];
const testoMotivo = (esito: string, codice: string) => {
  const t = esito === "annullata" ? testoMotivoAnnulla(codice) : ((MOTIVI_ESECUZIONE as Record<string, string>)[codice] ?? "motivo non indicato");
  return t.charAt(0).toUpperCase() + t.slice(1);
};

export default function Statistiche({ client, profilo, sessioneScaduta, fuso = "Europe/Rome" }: Props) {
  const [registro, setRegistro] = useState<Registro | null>(null);
  const [prestazioni, setPrestazioni] = useState<Prestazione[] | null>(null);
  const [senzaPrestazioni, setSenzaPrestazioni] = useState(false);
  const [errore, setErrore] = useState<string | undefined>();
  const [giro, setGiro] = useState(0);
  const [periodo, setPeriodo] = useState<Periodo>("mese_scorso");
  const [da, setDa] = useState("");
  const [a, setA] = useState("");
  const [sedi, setSedi] = useState<string[]>([]);
  const [prestazione, setPrestazione] = useState("");
  const [priorita, setPriorita] = useState("");
  const [tipo, setTipo] = useState("");
  const [inCorso, setInCorso] = useState(false);
  const [risposta, setRisposta] = useState<{ esito: EsitoStatistiche; domanda: string } | null>(null);
  const invio = useRef<AbortController | null>(null);
  const titolo = useRef<HTMLHeadingElement>(null);
  const tenant = profilo.tenant_id;

  useEffect(() => {
    const c = new AbortController();
    void Promise.all([leggiRegistro(client, tenant, c.signal), elencoPrestazioni(client, tenant, c.signal)]).then(([r, p]) => {
      if (c.signal.aborted) return;
      if (r.tipo === "scaduta" || p.tipo === "scaduta") return sessioneScaduta();
      if (r.tipo !== "ok") return setErrore(r.tipo === "problema" && r.problema.stato === 403 ? testoErroreStatistiche(r.problema) : "Errore: la pagina non si è caricata. Controlla la connessione e riprova.");
      setErrore(undefined);
      setRegistro(r.dati);
      setSedi(r.dati.sites.map((s) => s.id));
      setPrestazioni(p.tipo === "ok" ? p.dati : []);
      setSenzaPrestazioni(p.tipo !== "ok");
    });
    return () => c.abort();
  }, [client, tenant, sessioneScaduta, giro]);
  useEffect(() => () => invio.current?.abort(), []);
  useEffect(() => { if (risposta) titolo.current?.focus(); }, [risposta]);

  const giorni = periodo === "date" ? { da, a } : giorniDi(periodo, oggiIn(fuso));
  const domanda: Domanda | null = giorni.da && giorni.a
    ? {
        period_start: giorni.da, period_end: piuGiorni(giorni.a, 1), site_ids: [...sedi].sort(),
        filters: { service_id: prestazione || null, priority: (priorita || null) as "urgente" | null, kind: (tipo || null) as "singola" | null },
      }
    : null;

  async function invia(e: FormEvent) {
    e.preventDefault();
    if (!registro || inCorso) return;
    const sbaglio = controllaDate(giorni.da, giorni.a, registro.max_days) ?? (sedi.length === 0 ? "Errore: scegli almeno una sede." : undefined);
    if (sbaglio || !domanda) return setErrore(sbaglio);
    const c = new AbortController();
    invio.current = c;
    setInCorso(true);
    setErrore(undefined);
    const r = await calcola(client, tenant, domanda, c.signal);
    if (c.signal.aborted) return;
    setInCorso(false);
    if (r.tipo === "scaduta") return sessioneScaduta();
    if (r.tipo !== "ok") return setErrore(r.tipo === "rete" ? TESTO_RETE("Il calcolo") : testoErroreStatistiche(r.problema));
    setRisposta({ esito: r.dati, domanda: JSON.stringify(domanda) });
  }

  if (!registro || !prestazioni) {
    return (
      <section>
        <h1>Statistiche</h1>
        {errore ? <><Messaggio testo={errore} /><button type="button" onClick={() => { setErrore(undefined); setGiro((n) => n + 1); }}>Riprova</button></> : <p role="status">Caricamento…</p>}
      </section>
    );
  }
  const vecchia = risposta !== null && risposta.domanda !== JSON.stringify(domanda);
  return (
    <section>
      <h1>Statistiche</h1>
      <p>Come sono andate le visite in un periodo, per una o più sedi, e quanto sono stati impegnati operatori e mezzi. I numeri si calcolano al momento e non vengono salvati.</p>
      <form onSubmit={(e) => void invia(e)} noValidate>
        <div className="filtri">
          <Selezione id="stat-periodo" etichetta="Periodo" valore={periodo} suCambio={(v) => { if (v === "date" && periodo !== "date") { setDa(giorni.da); setA(giorni.a); } setPeriodo(v as Periodo); }} opzioni={PERIODI} />
          {periodo === "date" && (
            <>
              <div className="campo"><label htmlFor="stat-da">Primo giorno</label><input id="stat-da" type="date" value={da} onChange={(e) => setDa(e.target.value)} /></div>
              <div className="campo"><label htmlFor="stat-a">Ultimo giorno (compreso)</label><input id="stat-a" type="date" value={a} onChange={(e) => setA(e.target.value)} /></div>
            </>
          )}
          <Selezione id="stat-prestazione" etichetta="Prestazione" valore={prestazione} suCambio={setPrestazione} vuota="Tutte" opzioni={prestazioni.map((p) => ({ valore: p.id, testo: p.name }))} />
          <Selezione id="stat-priorita" etichetta="Priorità" valore={priorita} suCambio={setPriorita} vuota="Tutte" opzioni={PRIORITA} />
          <Selezione id="stat-tipo" etichetta="Tipo di richiesta" valore={tipo} suCambio={setTipo} vuota="Singole e ricorrenti" opzioni={TIPI} />
        </div>
        {senzaPrestazioni && <Messaggio testo="Attenzione: l'elenco delle prestazioni non si è caricato, quindi non puoi filtrare per prestazione. Ricarica la pagina." />}
        {registro.sites.length > 1 && (
          <fieldset>
            <legend>Sedi</legend>
            {registro.sites.map((s) => (
              <label key={s.id} className="opzione">
                <input type="checkbox" checked={sedi.includes(s.id)} onChange={(e) => setSedi((v) => (e.target.checked ? [...v, s.id] : v.filter((x) => x !== s.id)))} /> {s.name}
              </label>
            ))}
          </fieldset>
        )}
        <Messaggio testo={errore} />
        <div className="azioni"><button type="submit" className="primaria" disabled={inCorso}>{inCorso ? "Calcolo in corso…" : "Calcola"}</button></div>
      </form>
      {risposta && (
        <>
          <h2 className="titolo-statistiche" ref={titolo} tabIndex={-1}>Dal {data(risposta.esito.period_start)} al {data(piuGiorni(risposta.esito.period_end, -1))}</h2>
          {vecchia && <Messaggio testo="Attenzione: hai cambiato periodo, sedi o filtri. I numeri qui sotto sono ancora quelli di prima: premi Calcola per aggiornarli." />}
          <Messaggio testo={STATO_PERIODO[risposta.esito.period_state]} />
          <Risultato esito={risposta.esito} definizioni={registro.items} prestazioni={prestazioni} fuso={fuso} />
        </>
      )}
    </section>
  );
}

function Risultato({ esito, definizioni, prestazioni, fuso }: { esito: EsitoStatistiche; definizioni: Definizione[]; prestazioni: Prestazione[]; fuso: string }) {
  const perChiave = useMemo(() => new Map(definizioni.map((d) => [d.metric_key, d])), [definizioni]);
  const f = esito.filters;
  const filtri = [
    f.service_id ? `prestazione ${prestazioni.find((p) => p.id === f.service_id)?.name ?? "scelta"}` : "", f.priority ? `priorità ${testoPriorita(f.priority).toLowerCase()}` : "", f.kind ? `solo richieste ${f.kind === "singola" ? "singole" : "ricorrenti"}` : "",
  ].filter(Boolean);
  const letti = new Date(esito.data_as_of);
  const ora = new Intl.DateTimeFormat("it-IT", { hour: "2-digit", minute: "2-digit", timeZone: fuso }).format(letti);
  return (
    <>
      <p>
        {esito.sites.length === 1 ? "Sede" : "Sedi"}: {esito.sites.map((s) => s.name).join(", ")}. {filtri.length ? `Filtri: ${filtri.join(", ")}.` : "Nessun filtro."} Dati aggiornati alle {ora} del {data(oggiIn(fuso, letti))}.
      </p>
      {GRUPPI.map(({ gruppo, titolo }) => {
        const tutte = esito.results.flatMap((m) => { const d = perChiave.get(m.metric_key); return d && gruppoDi(m, d) === gruppo ? [{ m, d }] : []; });
        // con un filtro sulle visite questi gruppi non hanno numeri: lo dice una frase sola, sotto
        const righe = tutte.filter(({ m }) => !mancaSempre(m) && !(SENZA_FILTRI.includes(gruppo) && m.quality.reason === "filter_not_supported"));
        const mancano = PERCHE_MANCA.flatMap((p) => { const nomi = tutte.filter(({ m }) => mancaSempre(m) && m.quality.reason === p.motivo).map(({ m, d }) => nomeRiga(m, d)); return nomi.length ? [{ ...p, nomi }] : []; });
        if (righe.length === 0 && mancano.length === 0) return null;
        return (
          <Fragment key={gruppo}>
            {righe.length > 0 && (
              <div className="tabella-statistiche">
                <table>
                  <caption>{titolo}</caption>
                  <thead><tr><th scope="col">Indicatore</th><th scope="col" className="numero">Valore</th><th scope="col">Su che cosa è calcolato</th></tr></thead>
                  <tbody>
                    {righe.map(({ m, d }, i) => (
                      <tr key={`${m.metric_key}-${m.measure}`}>
                        <th scope="row">{nomeRiga(m, d)}{righe[i - 1]?.d !== d && <p className="aiuto">{d.definition}</p>}</th>
                        <td className="numero">{valore(m)}</td>
                        <td>{suCheCosa(m)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            {mancano.map((x) => <p key={x.motivo} className="aiuto">{x.titolo}: {x.nomi.map((t) => t.charAt(0).toLowerCase() + t.slice(1)).join(", ")}. {x.perche}</p>)}
            {gruppo === "operatori" && esito.qualifications && <PerQualifica righe={esito.qualifications} definizione={perChiave.get("KPI-RIS-08")?.definition} />}
          </Fragment>
        );
      })}
      {filtri.length > 0 && <p>Operatori, mezzi e viaggi non dipendono da prestazione, priorità o tipo di richiesta: togli i filtri per vederli.</p>}
      {esito.reasons && (
        <>
          <h3>Perché le visite non sono state completate</h3>
          {esito.reasons.length === 0 ? <p>Nessuna visita annullata, interrotta o non eseguita nel periodo.</p> : (
            <div className="tabella-statistiche">
              <table>
                <caption>Motivi</caption>
                <thead><tr><th scope="col">Esito</th><th scope="col">Motivo</th><th scope="col" className="numero">Visite</th><th scope="col" className="numero">Parte di quell'esito</th></tr></thead>
                <tbody>
                  {esito.reasons.map((r) => (
                    <tr key={`${r.outcome}-${r.reason_code}`}>
                      <th scope="row">{ESITI[r.outcome]}</th><td>{testoMotivo(r.outcome, r.reason_code)}</td><td className="numero">{r.count.toLocaleString("it-IT")}</td>
                      <td className="numero">{r.share.toLocaleString("it-IT", { minimumFractionDigits: 1, maximumFractionDigits: 1 })}%</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </>
  );
}

/** Il numero, o perché non c'è: quello di una persona sola non si mostra, né quello che lo farebbe ricavare. */
const cella = (q: Qualifica, campo: Qualifica["hidden"][number], scrivi: (x: number | null) => string) => (q.hidden.includes(campo) ? NASCOSTO : scrivi(q[campo]));

function PerQualifica({ righe, definizione }: { righe: Qualifica[]; definizione: string | undefined }) {
  if (righe.length === 0) return <p>Nessuna qualifica con ore lavorabili o visite nel periodo.</p>;
  return (
    <>
      <div className="tabella-statistiche">
        <table>
          <caption>Operatori per qualifica</caption>
          <thead>
            <tr>
              <th scope="col">Qualifica</th><th scope="col" className="numero">Persone</th><th scope="col" className="numero">Ore lavorabili</th><th scope="col" className="numero">Parte impegnata</th>
              <th scope="col" className="numero">Ore di visita previste</th><th scope="col" className="numero">Ore di visita svolte</th>
            </tr>
          </thead>
          <tbody>
            {righe.map((q, i) => (
              <tr key={`${q.name}-${i}`}>
                <th scope="row">{q.name}</th><td className="numero">{q.people.toLocaleString("it-IT")}</td>
                <td className="numero">{cella(q, "available_hours", ore)}</td><td className="numero">{cella(q, "saturation", percento)}</td><td className="numero">{cella(q, "planned_service_hours", ore)}</td>
                <td className="numero">{cella(q, "actual_service_hours", ore)}{q.actual_service_hours !== null && q.actual_quality.status === "partial" && <span className="aiuto"> (dato parziale)</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="aiuto">{definizione}</p>
      {righe.some((q) => q.hidden.length > 0) && <p className="aiuto">«Non mostrato»: il numero riguarda una persona sola, o permetterebbe di ricavare quello di una persona sola.</p>}
    </>
  );
}
