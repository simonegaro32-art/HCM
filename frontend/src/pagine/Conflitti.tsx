// Pagina «Conflitti operativi» (W-VIS-001, W-VIS-002, HCM-09 UI-VIS-11). Chi la usa: l'Amministrativo alla scrivania, con le
// visite dei prossimi giorni da rimettere a posto. Azione primaria: aprire un conflitto e cercare un rimedio. Dati: causa,
// risorsa, orario della visita e fattibilita; mai il nome del paziente (UI-PR-05). Il permesso lo decide il server (403).
import { NOMI } from "../testi/parole";
import { useCallback, useEffect, useId, useRef, useState } from "react";
import type { Client } from "../api/client";
import { Messaggio, Selezione } from "../componenti/moduli";
import { elencoConflitti, leggiNomi, type Causa, type Conflitto, type FiltriConflitti, type Nomi } from "../conflitti/api";
import Dettaglio, { risorsa } from "../conflitti/Dettaglio";
import Telefono from "../conflitti/Telefono";
import { FATTIBILITA, OPZIONI_CAUSA, STATI, testoCausa, testoErroreConflitti } from "../conflitti/testi";
import { useSede } from "../contesto/sede";
import type { Esito } from "../operatori/api";
import { TESTO_RETE } from "../richieste/testi";
import { oraSede } from "../richieste/pianModello";
import { VISITE_MASSIME } from "../scenari/api";
import Scenari from "../scenari/Scenari";
import { quandoSede } from "../trasferimenti/ora";

export interface PropsConflitti {
  client: Client;
  suNegato?: (() => void) | undefined;
  /** Numero di conflitti aperti letto dal server: aggiorna la voce di menu. */
  suAperti?: ((n: number) => void) | undefined;
  suApriRichiesta?: ((id: string) => void) | undefined;
  suApriVisita?: ((id: string) => void) | undefined;
}

export default function Conflitti({ client, suNegato, suAperti, suApriRichiesta, suApriVisita }: PropsConflitti) {
  const { tenantId, sede, sessioneScaduta, sedeNonValida } = useSede();
  const siteId = sede.id;
  const fuso = sede.timezone;
  const id = useId();
  const [filtri, setFiltri] = useState<FiltriConflitti>({ stato: "aperto" });
  const [righe, setRighe] = useState<Conflitto[]>([]);
  const [seguente, setSeguente] = useState<string | null>(null);
  const [aperti, setAperti] = useState<number | undefined>();
  const [quando, setQuando] = useState<string | undefined>();
  const [caricamento, setCaricamento] = useState<"carico" | "ok" | "errore">("carico");
  const [errore, setErrore] = useState<string | undefined>();
  const [fatto, setFatto] = useState<string | undefined>();
  const [scelto, setScelto] = useState<Conflitto | null>(null);
  const [nomi, setNomi] = useState<Nomi>({ operatori: {}, veicoli: {} });
  const [negato, setNegato] = useState(false);
  const [piu, setPiu] = useState(false);
  const [inInvio, setInInvio] = useState(false);
  const [giro, setGiro] = useState(0);
  /** Visite non fattibili da riorganizzare insieme (W-HUB-005). */
  const [insieme, setInsieme] = useState<string[] | null>(null);
  const generazione = useRef(0);
  const suNegatoRef = useRef(suNegato);
  suNegatoRef.current = suNegato;
  const suApertiRef = useRef(suAperti);
  suApertiRef.current = suAperti;

  const fallimento = useCallback((e: Exclude<Esito<unknown>, { tipo: "ok" }>, azione: string, spiega = testoErroreConflitti): string => {
    if (e.tipo === "scaduta") {
      sessioneScaduta();
      return "Sessione scaduta. Accedi di nuovo.";
    }
    if (e.tipo === "rete") return TESTO_RETE(azione);
    const p = e.problema;
    if ((p.stato === 404 && p.code === "sede_non_disponibile") || (p.stato === 409 && p.code === "contesto_sede_diverso")) sedeNonValida(p.stato);
    return spiega(p, azione);
  }, [sessioneScaduta, sedeNonValida]);
  const fallimentoRef = useRef(fallimento);
  fallimentoRef.current = fallimento;

  useEffect(() => {
    const c = new AbortController();
    generazione.current += 1;
    setCaricamento("carico");
    setErrore(undefined);
    setRighe([]);
    setSeguente(null);
    setScelto(null);
    setInsieme(null);
    setPiu(false);
    elencoConflitti(client, tenantId, siteId, filtri, { segnale: c.signal }).then((e) => {
      if (c.signal.aborted) return;
      if (e.tipo === "ok") {
        setRighe(e.dati.items);
        setSeguente(e.dati.next);
        setAperti(e.dati.aperti);
        setQuando(e.dati.asOf);
        setCaricamento("ok");
        suApertiRef.current?.(e.dati.aperti);
        return;
      }
      if (e.tipo === "problema" && e.problema.stato === 403) {
        setNegato(true);
        suNegatoRef.current?.();
        return;
      }
      setErrore(fallimentoRef.current(e, "Il caricamento dei conflitti"));
      setCaricamento("errore");
    }, () => undefined);
    return () => { generazione.current += 1; c.abort(); };
  }, [client, tenantId, siteId, filtri, giro]);

  useEffect(() => {
    const c = new AbortController();
    void leggiNomi(client, tenantId, siteId, c.signal).then((n) => { if (!c.signal.aborted) setNomi(n); }, () => undefined);
    return () => c.abort();
  }, [client, tenantId, siteId]);

  async function altri() {
    if (!seguente || piu) return;
    const mia = generazione.current;
    setPiu(true);
    const e = await elencoConflitti(client, tenantId, siteId, filtri, { cursore: seguente });
    if (mia !== generazione.current) return;
    setPiu(false);
    if (e.tipo !== "ok") return setErrore(fallimento(e, "Il caricamento degli altri conflitti"));
    setRighe((r) => [...r, ...e.dati.items.filter((n) => !r.some((x) => x.id === n.id))]);
    setSeguente(e.dati.next);
  }

  const cambia = (f: FiltriConflitti) => { setFatto(undefined); setFiltri(f); };
  const aggiorna = () => { setFatto(undefined); setGiro((n) => n + 1); };
  const verificato = () => {
    setFatto("Fatto: conflitto segnato come verificato.");
    setGiro((n) => n + 1);
  };

  const modificata = (_e: unknown, visita: boolean) => {
    setFatto(visita ? "Fatto: visita modificata. Il sistema ha ricontrollato i suoi conflitti." : "Fatto: visita confermata.");
    setGiro((n) => n + 1);
  };

  const riorganizzata = (testo: string) => { setFatto(testo); setGiro((n) => n + 1); };
  const nonFattibili = [...new Set(righe.flatMap((c) => (c.state === "aperto" && c.visit_id && c.feasibility_state === "non_fattibile" ? [c.visit_id] : [])))];

  if (negato) {
    return (
      <section aria-labelledby={`${id}-t`}>
        <h2 id={`${id}-t`}>{NOMI.conflitti}</h2>
        <Messaggio testo="Errore: il tuo accesso non consente di vedere i conflitti di questa sede. Se ti serve, chiedilo alla Direzione." />
      </section>
    );
  }
  const filtrato = filtri.stato !== "aperto" || filtri.causa !== undefined;
  return (
    <section aria-labelledby={`${id}-t`}>
      <h2 id={`${id}-t`}>{NOMI.conflitti}</h2>
      <p>Visite, richieste e turni della sede {sede.name} ({sede.code}) che hanno un problema da guardare. Una visita confermata resta confermata: qui vedi se adesso si può ancora fare.</p>
      <Telefono client={client} tenantId={tenantId} siteId={siteId} fuso={fuso} fallimento={fallimento} giro={giro} suApriVisita={suApriVisita} />
      {aperti !== undefined && <p>Conflitti aperti nella sede: <strong>{aperti}</strong></p>}
      <form role="search" aria-label="Filtri dei conflitti" onSubmit={(e) => e.preventDefault()}>
        <fieldset className="filtri" disabled={inInvio}>
        <legend>Filtri</legend>
        <Selezione id={`${id}-stato`} etichetta="Stato" valore={filtri.stato === "tutti" ? "" : filtri.stato} suCambio={(v) => cambia({ ...filtri, stato: STATI.find((s) => s.valore === v)?.valore ?? "tutti" })} vuota="Tutti gli stati" opzioni={STATI} />
        <Selezione id={`${id}-causa`} etichetta="Causa" valore={filtri.causa ?? ""} suCambio={(v) => cambia({ ...filtri, causa: OPZIONI_CAUSA.find((c) => c.valore === v)?.valore as Causa | undefined })} vuota="Tutte le cause" opzioni={OPZIONI_CAUSA} />
        <div className="azioni">
          <button type="button" disabled={!filtrato} onClick={() => cambia({ stato: "aperto" })}>Togli i filtri</button>
          <button type="button" disabled={caricamento === "carico"} onClick={aggiorna}>Aggiorna l'elenco</button>
        </div>
        </fieldset>
      </form>
      <Messaggio testo={fatto} tipo="ok" />
      <Messaggio testo={errore} />
      {caricamento === "carico" && <p role="status">Caricamento dei conflitti…</p>}
      {caricamento === "ok" && righe.length === 0 && (
        <p role="status">{filtrato ? "Nessun conflitto corrisponde ai filtri. Cambia i filtri o toglili." : "Nessun conflitto aperto in questa sede: per ora non c'è nulla da sistemare."}</p>
      )}
      {righe.length > 0 && (
        <table>
          <caption>Conflitti della sede, dal più recente{quando ? ` (aggiornato alle ${oraSede(quando, fuso)})` : ""}.</caption>
          <thead><tr><th scope="col">Causa</th><th scope="col">Risorsa</th><th scope="col">Visita</th><th scope="col">Fattibilità di adesso</th><th scope="col">Stato</th><th scope="col">Segnalato il</th><th scope="col">Azioni</th></tr></thead>
          <tbody>
            {righe.map((c) => (
              <tr key={c.id}>
                <th scope="row">{testoCausa(c.cause_code)}</th>
                <td>{risorsa(c, nomi)}</td>
                <td>{c.visit_id ? `Confermata${c.agreed_start ? ` per il ${quandoSede(c.agreed_start, fuso)}` : ""}` : c.occurrence_id ? "Da pianificare" : "Nessuna"}</td>
                <td>{c.feasibility_state ? FATTIBILITA[c.feasibility_state] : "Non prevista"}</td>
                <td>{c.state === "aperto" ? "Aperto" : c.state === "risolto" ? "Risolto" : "Verificato"}</td>
                <td>{quandoSede(c.detected_at, fuso)}</td>
                <td><button type="button" disabled={inInvio} aria-label={`Apri il conflitto: ${testoCausa(c.cause_code)}, segnalato il ${quandoSede(c.detected_at, fuso)}`} onClick={() => { setFatto(undefined); setInsieme(null); setScelto(c); }}>Apri</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {seguente && <button type="button" disabled={piu} onClick={() => void altri()}>{piu ? "Caricamento…" : "Mostra altri conflitti"}</button>}
      {nonFattibili.length > 1 && !insieme && (
        <div className="azioni sezione">
          <button type="button" disabled={inInvio} onClick={() => { setFatto(undefined); setScelto(null); setInsieme(nonFattibili.slice(0, VISITE_MASSIME)); }}>
            Riorganizza insieme {nonFattibili.length > VISITE_MASSIME ? `le prime ${VISITE_MASSIME}` : `le ${nonFattibili.length}`} visite non fattibili
          </button>
        </div>
      )}
      {insieme && <Scenari ctx={{ client, tenantId, siteId, fuso, fallimento }} avvio={{ t: "cerca", corpo: { visit_ids: insieme } }} titolo="Riorganizzare insieme le visite non fattibili" suInvio={setInInvio}
        suConfermato={riorganizzata} suChiudi={(rileggi) => { setInsieme(null); if (rileggi) setGiro((n) => n + 1); }} />}
      {scelto && <Dettaglio key={scelto.id} client={client} tenantId={tenantId} siteId={siteId} fuso={fuso} conflitto={scelto} nomi={nomi} fallimento={fallimento} suVerificato={verificato} suModificata={modificata} suRiorganizzata={riorganizzata} suRileggi={() => setGiro((n) => n + 1)} suInvio={setInInvio} suApriRichiesta={suApriRichiesta} suChiudi={() => setScelto(null)} />}
    </section>
  );
}
