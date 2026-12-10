// «Il mio account» (W-CFG-003 passo 1; HCM-09 UI-ADM, area account): cambio password, verifica in due passaggi (TOTP),
// email per il recupero e sessioni proprie. Il server decide: nessun «fatto» prima della risposta; il 401 riporta
// all'accesso. Password e codici restano solo nello stato locale e si svuotano dopo l'invio; il segreto TOTP si
// vede solo durante l'attivazione e sparisce a fine procedura. Il profilo non dice se il TOTP e attivo: le due azioni
// restano entrambe disponibili e il server risponde 409 se lo stato non e compatibile.
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import {
  attivaTotp,
  avviaVerificaEmail,
  cambiaPassword,
  configuraTotp,
  disattivaTotp,
  revocaAltre,
  revocaSessione,
  sessioniProprie,
  testoComune,
  testoPasswordNonValida,
  type ConfigurazioneTotp,
  type EsitoAzione,
  type SessionePropria,
} from "../api/account";
import { leggiProfilo } from "../api/accesso";
import type { Client } from "../api/client";
import { AIUTO_PASSWORD, Campo, Messaggio } from "../componenti/moduli";

interface Props {
  client: Client;
  /** 401 su una rotta di sessione: tutto lo stato si chiude e si torna all'accesso. */
  sessioneScaduta: () => void;
  /** Fuso orario per mostrare le date (quello della sede attiva); senza sede, quello del browser. */
  fuso?: string | undefined;
}

type Stato = { testo: string; ok?: boolean } | undefined;

/** Esegue `invia`, gestisce 401 e gli esiti comuni; il resto lo decide la sezione. */
function usaAzione(sessioneScaduta: () => void) {
  const [stato, setStato] = useState<Stato>();
  const [invio, setInvio] = useState(false);
  const attiva = useRef(true);
  useEffect(() => () => { attiva.current = false; }, []);
  async function esegui<T>(chiamata: () => Promise<EsitoAzione<T>>, suEsito: (e: EsitoAzione<T>) => Stato | void): Promise<void> {
    if (invio) return;
    setInvio(true);
    setStato(undefined);
    const e = await chiamata();
    if (!attiva.current) return;
    setInvio(false);
    if (e.tipo === "non_autenticato") return sessioneScaduta();
    const s = suEsito(e) ?? (testoComune(e) ? { testo: testoComune(e)! } : undefined);
    setStato(s ?? { testo: "Errore: operazione non riuscita. Riprova." });
  }
  return { stato, setStato, invio, esegui };
}

function Esito({ stato }: { stato: Stato }) {
  return stato ? <Messaggio testo={stato.testo} {...(stato.ok ? { tipo: "ok" as const } : {})} /> : null;
}

function CambioPassword({ client, sessioneScaduta }: Props) {
  const { stato, setStato, invio, esegui } = usaAzione(sessioneScaduta);
  const [attuale, setAttuale] = useState("");
  const [nuova, setNuova] = useState("");
  const [ripeti, setRipeti] = useState("");
  function invia(ev: FormEvent) {
    ev.preventDefault();
    if (nuova !== ripeti) return setStato({ testo: "Errore: le due password non coincidono. Riscrivile." });
    void esegui(() => cambiaPassword(client, attuale, nuova), (e) => {
      if (e.tipo === "ok") {
        setAttuale(""); setNuova(""); setRipeti("");
        return { ok: true, testo: "Fatto: password cambiata. Le altre sessioni sono state chiuse." };
      }
      if (e.tipo === "negato") return { testo: "Errore: la password attuale non è corretta." };
      if (e.tipo === "non_valida") return { testo: testoPasswordNonValida(e.codici) };
      return undefined;
    });
  }
  return (
    <form className="modulo" onSubmit={invia} aria-labelledby="titolo-password">
      <h2 id="titolo-password">Cambio password</h2>
      <Esito stato={stato} />
      <Campo id="password-attuale" etichetta="Password attuale" tipo="password" autoComplete="current-password" valore={attuale} suCambio={setAttuale} />
      <Campo id="password-nuova" etichetta="Nuova password" tipo="password" autoComplete="new-password" valore={nuova} suCambio={setNuova} aiuto={AIUTO_PASSWORD} />
      <Campo id="password-ripeti" etichetta="Ripeti la nuova password" tipo="password" autoComplete="new-password" valore={ripeti} suCambio={setRipeti} />
      <button type="submit" className="primaria" disabled={invio}>{invio ? "Salvataggio in corso…" : "Cambia password"}</button>
    </form>
  );
}

interface StatoSicurezza {
  /** `null` finche il server non ha risposto. */
  totp: boolean | null;
  email: boolean | null;
}

function Totp({ client, sessioneScaduta, attivo, suCambiato }: Props & { attivo: boolean | null; suCambiato: () => void }) {
  const preparazione = usaAzione(sessioneScaduta);
  const attivazione = usaAzione(sessioneScaduta);
  const disattivazione = usaAzione(sessioneScaduta);
  const [config, setConfig] = useState<ConfigurazioneTotp | null>(null);
  const [passwordA, setPasswordA] = useState("");
  const [codiceA, setCodiceA] = useState("");
  const [passwordD, setPasswordD] = useState("");
  const [codiceD, setCodiceD] = useState("");
  const [concluso, setConcluso] = useState<Stato>();
  const [confermaD, setConfermaD] = useState(false);

  // Il segreto non resta in memoria se lo stato diventa «attiva» (es. attivato da un'altra scheda).
  useEffect(() => { if (attivo === true) setConfig(null); }, [attivo]);

  function prepara() {
    setConcluso(undefined);
    void preparazione.esegui(() => configuraTotp(client), (e) => {
      if (e.tipo === "ok") { setConfig(e.dati); return; }
      if (e.tipo === "conflitto") { suCambiato(); return { testo: "Attenzione: la verifica in due passaggi è già attiva su questo account." }; }
      return undefined;
    });
  }
  function attiva(ev: FormEvent) {
    ev.preventDefault();
    void attivazione.esegui(() => attivaTotp(client, passwordA, codiceA.trim()), (e) => {
      if (e.tipo === "ok") {
        setConfig(null); setPasswordA(""); setCodiceA("");
        setConcluso({ ok: true, testo: "Fatto: verifica in due passaggi attivata. Le altre sessioni sono state chiuse." });
        suCambiato();
        return { ok: true, testo: "" };
      }
      if (e.tipo === "negato") return { testo: "Errore: la password attuale non è corretta." };
      if (e.tipo === "conflitto") { suCambiato(); return { testo: "Attenzione: la verifica in due passaggi è già attiva o la configurazione è scaduta. Ricomincia dall'inizio." }; }
      if (e.tipo === "non_valida") return { testo: "Errore: codice non valido o scaduto. Inserisci il codice di 6 cifre mostrato dall'app di autenticazione." };
      return undefined;
    });
  }
  function annulla() {
    setConfig(null); setPasswordA(""); setCodiceA("");
    attivazione.setStato(undefined);
  }
  function chiediDisattivazione(ev: FormEvent) {
    ev.preventDefault();
    disattivazione.setStato(undefined);
    setConfermaD(true);
  }
  function disattiva() {
    setConfermaD(false);
    void disattivazione.esegui(() => disattivaTotp(client, passwordD, codiceD.trim()), (e) => {
      if (e.tipo === "ok") {
        setPasswordD(""); setCodiceD("");
        setConcluso({ ok: true, testo: "Fatto: verifica in due passaggi disattivata. Le altre sessioni sono state chiuse." });
        suCambiato();
        return { ok: true, testo: "" };
      }
      if (e.tipo === "negato") return { testo: "Errore: la password attuale non è corretta." };
      if (e.tipo === "conflitto") { suCambiato(); return { testo: "Attenzione: la verifica in due passaggi non è attiva su questo account." }; }
      if (e.tipo === "non_valida") return { testo: "Errore: codice non valido o scaduto. Inserisci il codice di 6 cifre mostrato dall'app di autenticazione." };
      return undefined;
    });
  }

  return (
    <section aria-labelledby="titolo-totp">
      <h2 id="titolo-totp">Verifica in due passaggi</h2>
      {concluso && <Messaggio testo={concluso.testo} tipo="ok" />}
      {attivo === null && <p role="status">Lettura dello stato della verifica in due passaggi…</p>}
      {attivo === false && (
        <p>Stato: <strong>non attiva</strong>. L'account si protegge solo con la password.</p>
      )}
      {attivo === true && (
        <p>Stato: <strong>attiva</strong>. Per accedere servono la password e il codice dell'app.</p>
      )}
      {attivo === false && !config && (
        <div className="modulo">
          <h3>Attiva</h3>
          <p>Serve un'app di autenticazione sul telefono. Il segreto si vede una sola volta, durante questa procedura.</p>
          <Esito stato={preparazione.stato} />
          <button type="button" className="primaria" disabled={preparazione.invio} onClick={prepara}>{preparazione.invio ? "Preparazione in corso…" : "Prepara l'attivazione"}</button>
        </div>
      )}
      {attivo === false && config && (
        <form className="modulo" onSubmit={attiva} aria-labelledby="titolo-attiva">
          <h3 id="titolo-attiva">Attivazione in corso</h3>
          <p>Nell'app di autenticazione aggiungi un account con questi dati, poi scrivi qui il primo codice.</p>
          <dl className="valori">
            <dt>Segreto</dt>
            <dd><code>{config.secret}</code></dd>
            <dt>Indirizzo di configurazione</dt>
            <dd><code>{config.otpauth_uri}</code></dd>
          </dl>
          <Esito stato={attivazione.stato} />
          <Campo id="totp-password" etichetta="Password attuale" tipo="password" autoComplete="current-password" valore={passwordA} suCambio={setPasswordA} />
          <Campo id="totp-codice" etichetta="Codice dell'app" autoComplete="one-time-code" numerico valore={codiceA} suCambio={setCodiceA} />
          <div className="azioni">
            <button type="submit" className="primaria" disabled={attivazione.invio}>{attivazione.invio ? "Attivazione in corso…" : "Attiva verifica in due passaggi"}</button>
            <button type="button" disabled={attivazione.invio} onClick={annulla}>Annulla attivazione</button>
          </div>
        </form>
      )}
      {attivo === true && (
        <form className="modulo" onSubmit={chiediDisattivazione} aria-labelledby="titolo-disattiva">
          <h3 id="titolo-disattiva">Disattiva</h3>
          <Esito stato={disattivazione.stato} />
          <Campo id="disattiva-password" etichetta="Password attuale" tipo="password" autoComplete="current-password" valore={passwordD} suCambio={setPasswordD} />
          <Campo id="disattiva-codice" etichetta="Codice dell'app" autoComplete="one-time-code" numerico valore={codiceD} suCambio={setCodiceD} />
          {confermaD ? (
            <div className="modulo" role="group" aria-label="Conferma disattivazione della verifica in due passaggi">
              <p>Senza la verifica in due passaggi l'account è meno protetto: basterà la password per accedere. Le altre sessioni aperte verranno chiuse. Questa sessione resta aperta.</p>
              <div className="azioni">
                <button type="button" className="primaria" disabled={disattivazione.invio} onClick={disattiva}>Conferma: disattiva verifica in due passaggi</button>
                <button type="button" disabled={disattivazione.invio} onClick={() => setConfermaD(false)}>Annulla</button>
              </div>
            </div>
          ) : (
            <button type="submit" disabled={disattivazione.invio}>{disattivazione.invio ? "Disattivazione in corso…" : "Disattiva verifica in due passaggi"}</button>
          )}
        </form>
      )}
    </section>
  );
}

function EmailRecupero({ client, sessioneScaduta, verificata }: Props & { verificata: boolean | null }) {
  const { stato, invio, esegui } = usaAzione(sessioneScaduta);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  function invia(ev: FormEvent) {
    ev.preventDefault();
    void esegui(() => avviaVerificaEmail(client, email.trim(), password), (e) => {
      if (e.tipo === "ok") {
        setPassword("");
        return { ok: true, testo: "Fatto: richiesta ricevuta. Se l'indirizzo può essere verificato, riceverai un link valido 30 minuti: aprilo per confermarlo." };
      }
      if (e.tipo === "negato") return { testo: "Errore: la password attuale non è corretta." };
      if (e.tipo === "non_valida") return { testo: "Errore: controlla l'indirizzo email e riprova." };
      return undefined;
    });
  }
  return (
    <form className="modulo" onSubmit={invia} aria-labelledby="titolo-email">
      <h2 id="titolo-email">Email per il recupero della password</h2>
      {verificata === null && <p role="status">Lettura dello stato dell'email…</p>}
      {verificata === true && <p>Stato: <strong>indirizzo verificato</strong>. Il recupero della password è attivo. Se ne indichi un altro, vale solo dopo la verifica.</p>}
      {verificata === false && <p>Stato: <strong>nessun indirizzo verificato</strong>. Senza un indirizzo verificato non puoi recuperare la password da solo.</p>}
      <p>Il recupero funziona solo con un indirizzo verificato. Dopo l'invio devi aprire il link ricevuto per confermarlo.</p>
      <Esito stato={stato} />
      <Campo id="email-indirizzo" etichetta="Indirizzo email" autoComplete="email" valore={email} suCambio={setEmail} />
      <Campo id="email-password" etichetta="Password attuale" tipo="password" autoComplete="current-password" valore={password} suCambio={setPassword} />
      <button type="submit" className="primaria" disabled={invio}>{invio ? "Invio in corso…" : "Invia link di verifica"}</button>
    </form>
  );
}

function Sessioni({ client, sessioneScaduta, fuso }: Props) {
  const [elenco, setElenco] = useState<SessionePropria[] | null>(null);
  const [errore, setErrore] = useState<string | undefined>();
  const [stato, setStato] = useState<Stato>();
  const [conferma, setConferma] = useState(false);
  const [invio, setInvio] = useState(false);
  const attiva = useRef(true);
  useEffect(() => () => { attiva.current = false; }, []);

  const carica = useCallback(async (segnale?: AbortSignal) => {
    const e = await sessioniProprie(client, segnale);
    if (!attiva.current || segnale?.aborted) return;
    if (e.tipo === "ok") { setElenco(e.dati); setErrore(undefined); }
    else if (e.tipo === "non_autenticato") sessioneScaduta();
    else setErrore(testoComune(e) ?? "Errore: impossibile leggere le sessioni. Riprova.");
  }, [client, sessioneScaduta]);

  useEffect(() => {
    const c = new AbortController();
    void carica(c.signal);
    return () => c.abort();
  }, [carica]);

  const formato = new Intl.DateTimeFormat("it-IT", { dateStyle: "short", timeStyle: "short", ...(fuso ? { timeZone: fuso } : {}) });
  const quando = (iso: string) => formato.format(new Date(iso));
  const altre = (elenco ?? []).filter((s) => !s.current);

  async function chiudi(s: SessionePropria) {
    if (invio) return;
    setInvio(true); setStato(undefined);
    const e = await revocaSessione(client, s.id);
    if (!attiva.current) return;
    setInvio(false);
    if (e.tipo === "non_autenticato") return sessioneScaduta();
    if (e.tipo === "ok" || e.tipo === "non_trovata") {
      setStato({ ok: true, testo: "Fatto: sessione chiusa." });
      await carica();
    } else setStato({ testo: testoComune(e) ?? "Errore: sessione non chiusa. Riprova." });
  }
  async function chiudiAltre() {
    if (invio) return;
    setInvio(true); setStato(undefined);
    const e = await revocaAltre(client);
    if (!attiva.current) return;
    setInvio(false); setConferma(false);
    if (e.tipo === "non_autenticato") return sessioneScaduta();
    if (e.tipo === "ok") {
      setStato({ ok: true, testo: `Fatto: ${e.dati === 1 ? "chiusa 1 sessione" : `chiuse ${e.dati} sessioni`}.` });
      await carica();
    } else setStato({ testo: testoComune(e) ?? "Errore: sessioni non chiuse. Riprova." });
  }

  return (
    <section aria-labelledby="titolo-sessioni">
      <h2 id="titolo-sessioni">Sessioni aperte</h2>
      <Messaggio testo={errore} />
      <Esito stato={stato} />
      {elenco === null ? (
        !errore && <p role="status">Lettura delle sessioni…</p>
      ) : (
        <table>
          <caption>Le tue sessioni attive</caption>
          <thead>
            <tr><th scope="col">Dispositivo</th><th scope="col">Tipo</th><th scope="col">Aperta il</th><th scope="col">Ultima attività</th><th scope="col">Scade il</th><th scope="col">Azione</th></tr>
          </thead>
          <tbody>
            {elenco.length === 0 && <tr><td colSpan={6}>Nessuna sessione attiva.</td></tr>}
            {elenco.map((s) => (
              <tr key={s.id}>
                <td>{s.device_label ?? "Dispositivo senza nome"}{s.current && <> <strong>(questa sessione)</strong></>}</td>
                <td>{s.client_kind === "web" ? "Browser" : s.client_kind === "android" ? "App Android" : s.client_kind}</td>
                <td className="numeri">{quando(s.issued_at)}</td>
                <td className="numeri">{quando(s.last_activity_at)}</td>
                <td className="numeri">{quando(s.expires_at)}</td>
                <td>{s.current ? "—" : <button type="button" disabled={invio} onClick={() => void chiudi(s)}>Chiudi sessione {s.device_label ?? ""}</button>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {elenco !== null && altre.length === 0 && elenco.length > 0 && <p>Non ci sono altre sessioni aperte.</p>}
      {conferma ? (
        <div className="modulo" role="group" aria-label="Conferma uscita dagli altri dispositivi">
          <p>Verranno chiuse {altre.length === 1 ? "1 altra sessione" : `${altre.length} altre sessioni`}: chi le usa dovrà accedere di nuovo. Questa sessione resta aperta.</p>
          <div className="azioni">
            <button type="button" className="primaria" disabled={invio} onClick={() => void chiudiAltre()}>{invio ? "Chiusura in corso…" : "Conferma: esci dagli altri dispositivi"}</button>
            <button type="button" disabled={invio} onClick={() => setConferma(false)}>Annulla</button>
          </div>
        </div>
      ) : (
        <button type="button" disabled={invio || altre.length === 0} onClick={() => setConferma(true)}>Esci dagli altri dispositivi</button>
      )}
    </section>
  );
}

export default function Account(props: Props) {
  const [sicurezza, setSicurezza] = useState<StatoSicurezza>({ totp: null, email: null });
  const [erroreStato, setErroreStato] = useState<string | undefined>();
  const attiva = useRef(true);
  useEffect(() => () => { attiva.current = false; }, []);
  const { client, sessioneScaduta } = props;

  /** Stato di sicurezza dal server (GET /me): mai dedotto dal client. */
  const rileggi = useCallback(async (segnale?: AbortSignal) => {
    const r = await leggiProfilo(client, segnale);
    if (!attiva.current || r.tipo === "annullata") return;
    if (r.tipo === "non_autenticato") return sessioneScaduta();
    if (r.tipo === "errore") return setErroreStato("Attenzione: non è stato possibile leggere lo stato della sicurezza. Riprova tra poco.");
    setErroreStato(undefined);
    setSicurezza({ totp: r.profilo.totp_active, email: r.profilo.recovery_email_verified });
  }, [client, sessioneScaduta]);

  useEffect(() => {
    const c = new AbortController();
    void rileggi(c.signal);
    return () => c.abort();
  }, [rileggi]);

  return (
    <div className="account">
      <h1>Il mio account</h1>
      {erroreStato && (
        <div>
          <Messaggio testo={erroreStato} />
          <button type="button" onClick={() => void rileggi()}>Riprova</button>
        </div>
      )}
      <CambioPassword {...props} />
      <Totp {...props} attivo={sicurezza.totp} suCambiato={() => void rileggi()} />
      <EmailRecupero {...props} verificata={sicurezza.email} />
      <Sessioni {...props} />
    </div>
  );
}
