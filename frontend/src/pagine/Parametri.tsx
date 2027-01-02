// Pagina «Parametri» (W-CFG-004, HCM-09 UI-CFG-03). Schede «Sede attiva» e «Azienda»; la scheda «Azienda» compare
// solo se il server risponde alla lettura (403 = nascosta: i permessi li decide il backend). Ogni modifica passa da
// un passo di conferma (valore vecchio -> nuovo); la validazione locale e solo una guida, il server resta autoritativo.
// Nessun suggerimento di valori e nessuna simulazione (HCM-09 §8). Nessun "salvato" prima della risposta.
import { NOMI } from "../testi/parole";
import { useCallback, useEffect, useId, useRef, useState } from "react";
import type { Client } from "../api/client";
import { useSede } from "../contesto/sede";
import {
  elencoAzienda,
  elencoSede,
  impostaAzienda,
  impostaSede,
  ripristinaSede,
  type Definizione,
  type Esito,
  type ParametroAzienda,
  type ParametroSede,
  type Revisione,
  type Valore,
} from "../parametri/api";
import { descrivi, unitaInParole } from "../parametri/etichette";

type Ambito = "sede" | "azienda";

/** Vista comune di un parametro, azienda o sede. `revisione` e il numero da inviare in If-Match. */
interface Voce {
  definizione: Definizione;
  valore: Valore;
  origine: "initial" | "company" | "site";
  revisione: number;
  fuoriConsigliato: boolean;
  ereditato?: { valore: Valore; origine: "initial" | "company" };
  storico: Revisione[];
}

const daAzienda = (p: ParametroAzienda): Voce => ({
  definizione: p.definition, valore: p.value, origine: p.origin, revisione: p.revision_no, fuoriConsigliato: p.outside_recommended, storico: p.history,
});
const daSede = (p: ParametroSede): Voce => ({
  definizione: p.definition, valore: p.value, origine: p.origin, revisione: p.site_revision_no, fuoriConsigliato: p.outside_recommended, storico: p.history,
  ereditato: { valore: p.inherited_value, origine: p.inherited_origin },
});

const ORIGINE = { initial: "valore iniziale", company: "valore dell'azienda", site: "valore di questa sede" } as const;

function testoValore(d: Definizione, v: Valore | null | undefined): string {
  if (v === null || v === undefined) return "—";
  if (typeof v === "boolean") return v ? "Attivo" : "Non attivo";
  if (typeof v === "number") {
    const u = unitaInParole(d.unit, v);
    return u === "%" ? `${v}%` : u ? `${v} ${u}` : String(v);
  }
  return v;
}

const minuti = (v: Valore): number => (typeof v === "string" ? Number(v.slice(0, 2)) * 60 + Number(v.slice(3, 5)) : Number(v));

function fuoriDalConsigliato(d: Definizione, v: Valore): boolean {
  if (d.datatype === "boolean" || d.recommended_minimum == null || d.recommended_maximum == null) return false;
  const n = minuti(v);
  return n < minuti(d.recommended_minimum) || n > minuti(d.recommended_maximum);
}

/** Guida locale: messaggio d'errore oppure il valore tipizzato. Il server resta autoritativo. */
function leggiBozza(d: Definizione, testo: string): { errore: string } | { valore: Valore } {
  if (d.datatype === "boolean") return { valore: testo === "true" };
  const min = d.minimum ?? 0;
  const max = d.maximum ?? 0;
  const intervallo = `tra ${testoValore(d, min)} e ${testoValore(d, max)}`;
  if (d.datatype === "integer") {
    if (!/^\d{1,6}$/.test(testo.trim())) return { errore: "Inserisci un numero intero, senza decimali né segni." };
    const n = Number(testo.trim());
    return n < Number(min) || n > Number(max) ? { errore: `Il valore deve essere ${intervallo}.` } : { valore: n };
  }
  if (!/^([01]\d|2[0-3]):[0-5]\d$/.test(testo)) return { errore: "Inserisci un orario nel formato ore:minuti, per esempio 16:00." };
  return testo < String(min) || testo > String(max) ? { errore: `L'orario deve essere ${intervallo}.` } : { valore: testo };
}

function Storico({ voce, fuso }: { voce: Voce; fuso: string }) {
  const righe = [...voce.storico].sort((a, b) => b.revision_no - a.revision_no).slice(0, 5);
  if (righe.length === 0) return <p>Nessuna modifica registrata: vale il valore iniziale.</p>;
  const quando = (iso: string) => {
    try {
      return new Date(iso).toLocaleString("it-IT", { timeZone: fuso, dateStyle: "short", timeStyle: "short" });
    } catch {
      return iso;
    }
  };
  return (
    <table>
      <caption>Ultime modifiche (orari della sede)</caption>
      <thead><tr><th scope="col">Revisione</th><th scope="col">Quando</th><th scope="col">Esito</th></tr></thead>
      <tbody>
        {righe.map((r) => (
          <tr key={r.revision_no}>
            <td className="numeri">{r.revision_no}</td>
            <td className="numeri">{quando(r.created_at)}</td>
            <td>{r.reset_to_inherited ? "Ripristinato il valore dell'azienda" : `Impostato a ${testoValore(voce.definizione, r.value)}`}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

type Modo = "vista" | "modifica" | "conferma" | "ripristino";

interface PropsVoce {
  ambito: Ambito;
  voce: Voce;
  fuso: string;
  salva(valore: Valore, conferma: boolean): Promise<Esito<Voce>>;
  ripristina(): Promise<Esito<Voce>>;
  /** Ricarica l'elenco dopo 412 o conflitto. */
  ricarica(): Promise<void>;
  /** Risposta valida del server: aggiorna la voce e annuncia l'esito. */
  suEsito(voce: Voce, messaggio: string): void;
  /** Esiti che chiudono la pagina o la sessione (401, sede non valida). */
  suFatale(e: Esito<Voce>): void;
}

function VoceParametro({ ambito, voce, fuso, salva, ripristina, ricarica, suEsito, suFatale }: PropsVoce) {
  const d = voce.definizione;
  const testi = descrivi(d.key);
  const id = useId();
  const [modo, setModo] = useState<Modo>("vista");
  const [bozza, setBozza] = useState("");
  const [erroreLocale, setErroreLocale] = useState<string | undefined>();
  const [esitoErrore, setEsitoErrore] = useState<string | undefined>();
  const [serveConferma, setServeConferma] = useState(false);
  const [invio, setInvio] = useState(false);
  const aperto = useRef(false);

  const modificabile = testi.nota;
  const nuovo = modo === "conferma" ? leggiBozza(d, bozza) : null;
  const valoreNuovo = nuovo && "valore" in nuovo ? nuovo.valore : undefined;
  const fuoriProposto = valoreNuovo !== undefined && (serveConferma || fuoriDalConsigliato(d, valoreNuovo));
  const consigliato = d.recommended_minimum != null && d.recommended_maximum != null
    ? `${testoValore(d, d.recommended_minimum)} – ${testoValore(d, d.recommended_maximum)}`
    : null;
  const ammesso = d.minimum != null && d.maximum != null ? `${testoValore(d, d.minimum)} – ${testoValore(d, d.maximum)}` : "Attivo oppure non attivo";

  function apri() {
    setBozza(typeof voce.valore === "boolean" ? String(voce.valore) : String(voce.valore));
    setErroreLocale(undefined);
    setEsitoErrore(undefined);
    setServeConferma(false);
    setModo("modifica");
  }
  function chiudi() {
    setModo("vista");
    setErroreLocale(undefined);
    setServeConferma(false);
  }
  function controlla() {
    const l = leggiBozza(d, bozza);
    if ("errore" in l) return setErroreLocale(l.errore);
    if (l.valore === voce.valore) return setErroreLocale("Il valore è uguale a quello attuale: non c'è nulla da cambiare.");
    setErroreLocale(undefined);
    setModo("conferma");
  }

  /** Esiti comuni a modifica e ripristino. Ritorna true se l'esito e stato gestito qui. */
  async function gestisci(e: Esito<Voce>, ok: string): Promise<void> {
    if (e.tipo === "ok") {
      suEsito(e.dati, ok);
      chiudi();
      return;
    }
    if (e.tipo === "scaduta" || e.tipo === "sede") return suFatale(e);
    if (e.tipo === "versione" || e.tipo === "nessun_override") {
      await ricarica();
      setEsitoErrore(
        e.tipo === "versione"
          ? "Il valore è stato cambiato da qualcun altro mentre lo modificavi. Abbiamo ricaricato i dati: controlla il valore attuale e, se serve, riprova."
          : "Questa sede non ha più un valore proprio: usa già quello dell'azienda. Abbiamo ricaricato i dati.",
      );
      chiudi();
      return;
    }
    if (e.tipo === "non_valido") {
      if (e.codici.includes("conferma_richiesta")) {
        setServeConferma(true);
        setEsitoErrore("Il server richiede di confermare che il valore è fuori dall'intervallo consigliato. Controlla e conferma di nuovo.");
        setModo("conferma");
      } else if (e.codici.includes("fuori_limiti")) {
        setErroreLocale("Il server ha rifiutato il valore: è fuori dai limiti ammessi.");
        setModo("modifica");
      } else if (e.codici.includes("margine_viaggio_incoerente")) {
        setEsitoErrore("Il margine massimo non può essere inferiore a quello minimo, nemmeno per una sede che ha un valore proprio. Controlla i due valori e le sedi con un valore proprio, poi riprova.");
        setModo("modifica");
      } else {
        setErroreLocale("Il server ha rifiutato il valore. Controllalo e riprova.");
        setModo("modifica");
      }
      return;
    }
    setEsitoErrore(
      e.tipo === "negato"
        ? "Il tuo accesso non consente questa modifica."
        : e.tipo === "rete"
          ? "Server non raggiungibile: la modifica non è stata salvata. Riprova tra poco."
          : `Errore: risposta inattesa del server (${e.tipo === "errore" ? e.codice : "?"}). La modifica non è stata salvata.`,
    );
  }

  async function conferma() {
    if (valoreNuovo === undefined || invio) return;
    setInvio(true);
    setEsitoErrore(undefined);
    const e = await salva(valoreNuovo, fuoriProposto);
    if (!aperto.current) return;
    await gestisci(e, `${testi.etichetta}: valore salvato (${testoValore(d, valoreNuovo)}).`);
    setInvio(false);
  }
  async function confermaRipristino() {
    if (invio) return;
    setInvio(true);
    setEsitoErrore(undefined);
    const e = await ripristina();
    if (!aperto.current) return;
    await gestisci(e, `${testi.etichetta}: ora questa sede usa il valore dell'azienda.`);
    setInvio(false);
  }
  useEffect(() => {
    aperto.current = true;
    return () => { aperto.current = false; };
  }, []);

  const campoId = `${id}-campo`;
  const erroreId = `${id}-errore`;
  const suggId = `${id}-aiuto`;
  const titoloId = `${id}-titolo`;

  return (
    <li className="voce" aria-labelledby={titoloId}>
      <h3 id={titoloId}>{testi.etichetta}</h3>
      {!testi.nota && <p className="chiave">Chiave: <code>{d.key}</code></p>}
      <p>{testi.spiegazione}</p>
      <dl className="valori">
        <dt>Valore in uso</dt>
        <dd>{testoValore(d, voce.valore)} <span>({ORIGINE[voce.origine]})</span></dd>
        {ambito === "sede" && voce.ereditato && (
          <>
            <dt>Valore dell'azienda per questa sede</dt>
            <dd>{testoValore(d, voce.ereditato.valore)} <span>({ORIGINE[voce.ereditato.origine]})</span></dd>
          </>
        )}
        <dt>Intervallo ammesso</dt>
        <dd>{ammesso}</dd>
        {consigliato && (
          <>
            <dt>Intervallo consigliato (provvisorio)</dt>
            <dd>{consigliato}</dd>
          </>
        )}
      </dl>
      {voce.fuoriConsigliato && (
        <p className="messaggio attenzione">Attenzione: il valore in uso è fuori dall'intervallo consigliato (provvisorio). È ammesso, ma conviene verificarlo.</p>
      )}
      {esitoErrore && modo !== "conferma" && <p role="alert" className="messaggio errore">Errore: {esitoErrore}</p>}

      {modo === "vista" && modificabile && (
        <div className="azioni">
          <button type="button" onClick={apri} aria-label={`Modifica ${testi.etichetta}`}>Modifica</button>
          {ambito === "sede" && voce.origine === "site" && (
            <button type="button" onClick={() => { setEsitoErrore(undefined); setModo("ripristino"); }} aria-label={`Ripristina il valore dell'azienda per ${testi.etichetta}`}>
              Ripristina il valore dell'azienda
            </button>
          )}
        </div>
      )}

      {modo === "modifica" && (
        <form
          className="modifica"
          aria-label={`Modifica di ${testi.etichetta}`}
          onSubmit={(ev) => { ev.preventDefault(); controlla(); }}
        >
          {d.datatype === "boolean" ? (
            <fieldset aria-describedby={erroreLocale ? erroreId : undefined}>
              <legend>{testi.etichetta}</legend>
              <label className="opzione"><input type="radio" name={campoId} value="true" checked={bozza === "true"} onChange={() => setBozza("true")} /> Attivo</label>
              <label className="opzione"><input type="radio" name={campoId} value="false" checked={bozza === "false"} onChange={() => setBozza("false")} /> Non attivo</label>
            </fieldset>
          ) : (
            <div className="campo">
              <label htmlFor={campoId}>Nuovo valore{d.datatype === "integer" && unitaInParole(d.unit) ? ` (${unitaInParole(d.unit)})` : ""}</label>
              <input
                id={campoId}
                type={d.datatype === "time" ? "time" : "text"}
                {...(d.datatype === "integer" ? { inputMode: "numeric" as const } : {})}
                value={bozza}
                onChange={(ev) => { setBozza(ev.target.value); setErroreLocale(undefined); }}
                aria-invalid={erroreLocale ? true : undefined}
                aria-describedby={`${suggId}${erroreLocale ? ` ${erroreId}` : ""}`}
              />
              <small id={suggId}>Ammesso: {ammesso}. {consigliato ? `Consigliato (provvisorio): ${consigliato}.` : ""}</small>
            </div>
          )}
          {erroreLocale && <p id={erroreId} role="alert" className="messaggio errore">Errore: {erroreLocale}</p>}
          <div className="azioni">
            <button type="submit" className="primaria">Controlla la modifica</button>
            <button type="button" onClick={chiudi}>Annulla</button>
          </div>
        </form>
      )}

      {modo === "conferma" && valoreNuovo !== undefined && (
        <div className="conferma" role="group" aria-label={`Conferma della modifica di ${testi.etichetta}`}>
          <p>
            Stai per cambiare {ambito === "sede" ? "il valore di questa sede" : "il valore dell'azienda"}:
            {" "}<strong>{testoValore(d, voce.valore)}</strong> diventa <strong>{testoValore(d, valoreNuovo)}</strong>.
          </p>
          {ambito === "azienda" && <p>Vale per tutte le sedi che non hanno un valore proprio.</p>}
          {fuoriProposto && (
            <p className="messaggio attenzione">
              Attenzione: il nuovo valore è fuori dall'intervallo consigliato ({consigliato}, provvisorio). È ammesso, ma salvandolo confermi di averlo scelto di proposito.
            </p>
          )}
          {esitoErrore && <p role="alert" className="messaggio errore">Errore: {esitoErrore}</p>}
          <div className="azioni">
            <button type="button" className="primaria" disabled={invio} onClick={() => void conferma()}>
              {fuoriProposto ? "Salva fuori dal consigliato" : "Conferma e salva"}
            </button>
            <button type="button" disabled={invio} onClick={() => { setEsitoErrore(undefined); setModo("modifica"); }}>Torna alla modifica</button>
          </div>
        </div>
      )}

      {modo === "ripristino" && (
        <div className="conferma" role="group" aria-label={`Conferma del ripristino di ${testi.etichetta}`}>
          <p>
            Questa sede smetterà di usare il valore proprio <strong>{testoValore(d, voce.valore)}</strong> e userà quello dell'azienda{voce.ereditato ? <>: <strong>{testoValore(d, voce.ereditato.valore)}</strong></> : ""}.
            Lo storico resta consultabile.
          </p>
          {esitoErrore && <p role="alert" className="messaggio errore">Errore: {esitoErrore}</p>}
          <div className="azioni">
            <button type="button" className="primaria" disabled={invio} onClick={() => void confermaRipristino()}>Conferma il ripristino</button>
            <button type="button" disabled={invio} onClick={chiudi}>Annulla</button>
          </div>
        </div>
      )}

      <details className="storico">
        <summary>Storico recente</summary>
        <Storico voce={voce} fuso={fuso} />
      </details>
    </li>
  );
}

type Elenco = { tipo: "carico" } | { tipo: "ok"; voci: Voce[] } | { tipo: "errore"; testo: string };
type StatoAzienda = Elenco | { tipo: "nascosta" };

export default function Parametri({ client }: { client: Client }) {
  const { tenantId, sede, sessioneScaduta, sedeNonValida } = useSede();
  const [scheda, setScheda] = useState<Ambito>("sede");
  const [elencoSedeStato, setElencoSede] = useState<Elenco>({ tipo: "carico" });
  const [elencoAziendaStato, setElencoAzienda] = useState<StatoAzienda>({ tipo: "carico" });
  const [annuncio, setAnnuncio] = useState("");
  const viva = useRef(true);

  const fatale = useCallback(
    (e: Esito<unknown>) => {
      if (e.tipo === "scaduta") sessioneScaduta();
      else if (e.tipo === "sede") sedeNonValida(e.codice);
    },
    [sessioneScaduta, sedeNonValida],
  );

  const caricaSede = useCallback(
    async (segnale?: AbortSignal) => {
      const e = await elencoSede(client, tenantId, sede.id, segnale);
      if (segnale?.aborted || !viva.current) return;
      if (e.tipo === "ok") setElencoSede({ tipo: "ok", voci: e.dati.map(daSede) });
      else if (e.tipo === "scaduta" || e.tipo === "sede") fatale(e);
      else setElencoSede({ tipo: "errore", testo: e.tipo === "negato" ? "Il tuo accesso non consente di vedere i parametri di questa sede." : e.tipo === "rete" ? "Server non raggiungibile. Riprova tra poco." : "Risposta inattesa del server." });
    },
    [client, tenantId, sede.id, fatale],
  );
  const caricaAzienda = useCallback(
    async (segnale?: AbortSignal) => {
      const e = await elencoAzienda(client, tenantId, segnale);
      if (segnale?.aborted || !viva.current) return;
      if (e.tipo === "ok") setElencoAzienda({ tipo: "ok", voci: e.dati.map(daAzienda) });
      else if (e.tipo === "negato") {
        setElencoAzienda({ tipo: "nascosta" });
        setScheda("sede");
      } else if (e.tipo === "scaduta") fatale(e);
      else setElencoAzienda({ tipo: "errore", testo: e.tipo === "rete" ? "Server non raggiungibile." : "Risposta inattesa del server." });
    },
    [client, tenantId, fatale],
  );

  useEffect(() => {
    viva.current = true;
    const c = new AbortController();
    void caricaSede(c.signal);
    void caricaAzienda(c.signal);
    return () => {
      viva.current = false;
      c.abort();
    };
  }, [caricaSede, caricaAzienda]);

  const schedaAzienda = elencoAziendaStato.tipo !== "nascosta" && elencoAziendaStato.tipo !== "carico";
  const corrente: Ambito = scheda === "azienda" && schedaAzienda ? "azienda" : "sede";
  const stato = corrente === "sede" ? elencoSedeStato : (elencoAziendaStato as Elenco);

  const sostituisci = (voce: Voce, ambito: Ambito, messaggio: string) => {
    const aggiorna = (s: Elenco): Elenco => (s.tipo === "ok" ? { tipo: "ok", voci: s.voci.map((v) => (v.definizione.key === voce.definizione.key ? voce : v)) } : s);
    if (ambito === "sede") setElencoSede(aggiorna);
    else setElencoAzienda((s) => (s.tipo === "nascosta" ? s : aggiorna(s)));
    setAnnuncio(messaggio);
    // Il valore aziendale cambia anche l'ereditato delle sedi: si rilegge l'altro elenco.
    if (ambito === "azienda") void caricaSede();
  };

  return (
    <section aria-labelledby="titolo-parametri">
      <h2 id="titolo-parametri">{NOMI.parametri}</h2>
      <p>
        Valori che regolano margini di viaggio, tolleranze e orari dei controlli. Il valore di una sede, se c'è, prevale su quello dell'azienda.
        Gli intervalli consigliati sono provvisori: sono valori di partenza da calibrare, non un obbligo.
      </p>
      <nav className="pagine" aria-label="Ambito dei parametri">
        <button type="button" aria-current={corrente === "sede" ? "page" : undefined} onClick={() => setScheda("sede")}>Sede attiva</button>
        {schedaAzienda && (
          <button type="button" aria-current={corrente === "azienda" ? "page" : undefined} onClick={() => setScheda("azienda")}>Azienda</button>
        )}
      </nav>
      <div role="status" aria-live="polite" className={annuncio ? "messaggio" : undefined}>{annuncio}</div>
      {corrente === "sede" && <p>Parametri della sede <strong>{sede.name}</strong>.</p>}
      {corrente === "azienda" && <p>Valori dell'azienda, validi per tutte le sedi che non hanno un valore proprio. Li modifica solo la Direzione.</p>}
      {stato.tipo === "carico" && <p>Caricamento…</p>}
      {stato.tipo === "errore" && <p role="alert" className="messaggio errore">Errore: {stato.testo}</p>}
      {stato.tipo === "ok" && stato.voci.length === 0 && <p>Nessun parametro da mostrare.</p>}
      {stato.tipo === "ok" && stato.voci.length > 0 && (
        <ul className="voci" aria-label={corrente === "sede" ? "Parametri della sede" : "Parametri dell'azienda"}>
          {stato.voci.map((v) => (
            <VoceParametro
              key={`${corrente}-${v.definizione.key}`}
              ambito={corrente}
              voce={v}
              fuso={sede.timezone}
              salva={async (valore, conferma) => {
                const k = v.definizione.key;
                if (corrente === "sede") {
                  const e = await impostaSede(client, tenantId, sede.id, k, v.revisione, valore, conferma);
                  return e.tipo === "ok" ? { tipo: "ok", dati: daSede(e.dati) } : e;
                }
                const e = await impostaAzienda(client, tenantId, k, v.revisione, valore, conferma);
                return e.tipo === "ok" ? { tipo: "ok", dati: daAzienda(e.dati) } : e;
              }}
              ripristina={async () => {
                const e = await ripristinaSede(client, tenantId, sede.id, v.definizione.key, v.revisione);
                return e.tipo === "ok" ? { tipo: "ok", dati: daSede(e.dati) } : e;
              }}
              ricarica={async () => {
                await Promise.all([caricaSede(), corrente === "azienda" ? caricaAzienda() : Promise.resolve()]);
              }}
              suEsito={(voce, messaggio) => sostituisci(voce, corrente, messaggio)}
              suFatale={fatale}
            />
          ))}
        </ul>
      )}
    </section>
  );
}
