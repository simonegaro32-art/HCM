// Pagina «Logo e nome» (W-CFG-005, HCM-09 UI-CFG-02, parte marchio): nome mostrato, anteprima del logo, caricamento
// di un PNG e rimozione con conferma. Scrivono Direzione e Amministrativo (DEC-67, chiave su tutte le sedi): i pulsanti
// si mostrano a loro e, al primo 403, la pagina passa in sola lettura. Ogni scrittura usa If-Match con la versione
// letta; nessun «salvato» prima della risposta del server; 412/428 = ricarica e avvisa.
import { useCallback, useEffect, useId, useRef, useState } from "react";
import type { Profilo } from "../api/accesso";
import type { Client } from "../api/client";
import { cambiaNome, caricaLogo, leggiMarchio, MAX_LOGO_BYTE, togliLogo, type Esito, type Marchio } from "../marchio/api";
import { controllaFile, LIMITI_LOGO, testoErrore } from "../marchio/testi";

interface Props {
  client: Client;
  profilo: Profilo;
  /** Anteprima del logo attuale (object URL gestito dall'hub) o null. */
  logoUrl: string | null;
  /** Il server ha risposto: l'intestazione si aggiorna subito. */
  suAggiornato(m: Marchio): void;
  sessioneScaduta(): void;
}

type Stato = { tipo: "carico" } | { tipo: "ok"; m: Marchio } | { tipo: "errore"; testo: string };

export default function MarchioPagina({ client, profilo, logoUrl, suAggiornato, sessioneScaduta }: Props) {
  const tenantId = profilo.tenant_id;
  const idNome = useId();
  const idFile = useId();
  const [stato, setStato] = useState<Stato>({ tipo: "carico" });
  const [negato, setNegato] = useState(false);
  const [nome, setNome] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [erroreNome, setErroreNome] = useState<string | undefined>();
  const [erroreLogo, setErroreLogo] = useState<string | undefined>();
  const [avviso, setAvviso] = useState<string | undefined>();
  const [annuncio, setAnnuncio] = useState("");
  const [conferma, setConferma] = useState(false);
  const [invio, setInvio] = useState(false);
  const viva = useRef(true);
  const campoFile = useRef<HTMLInputElement>(null);
  const puoScrivere = (profilo.role === "direzione" || profilo.role === "amministrativo") && !negato;

  const applica = useCallback((m: Marchio) => {
    setStato({ tipo: "ok", m });
    setNome(m.name_is_custom ? m.display_name : "");
  }, []);

  const carica = useCallback(async (segnale?: AbortSignal): Promise<Marchio | undefined> => {
    const e = await leggiMarchio(client, tenantId, segnale);
    if (segnale?.aborted || !viva.current) return undefined;
    if (e.tipo === "ok") {
      applica(e.dati);
      suAggiornato(e.dati);
      return e.dati;
    }
    if (e.tipo === "scaduta") sessioneScaduta();
    setStato({ tipo: "errore", testo: e.tipo === "rete" ? "Server non raggiungibile. Riprova tra poco." : e.tipo === "negato" ? "Il tuo accesso non consente di vedere logo e nome." : "Risposta inattesa del server." });
    return undefined;
  }, [client, tenantId, applica, suAggiornato, sessioneScaduta]);

  useEffect(() => {
    viva.current = true;
    const c = new AbortController();
    void carica(c.signal);
    return () => { viva.current = false; c.abort(); };
  }, [carica]);

  /** Esito di una scrittura: true se riuscita. */
  async function esito(e: Esito<Marchio>, ok: string, campo: "nome" | "logo"): Promise<boolean> {
    if (!viva.current) return false;
    if (e.tipo === "ok") {
      applica(e.dati);
      suAggiornato(e.dati);
      setAnnuncio(ok);
      return true;
    }
    if (e.tipo === "scaduta") sessioneScaduta();
    if (e.tipo === "negato") setNegato(true);
    const testo = testoErrore(e);
    if (e.tipo === "versione") {
      await carica();
      setConferma(false);
      setAvviso(testo);
    } else if (campo === "nome") setErroreNome(testo);
    else setErroreLogo(testo);
    return false;
  }

  function pulisci() {
    setErroreNome(undefined);
    setErroreLogo(undefined);
    setAvviso(undefined);
    setAnnuncio("");
  }

  async function salvaNome(m: Marchio) {
    pulisci();
    const n = nome.trim();
    if (n.length > 120) return setErroreNome("Il nome può avere al massimo 120 caratteri.");
    if (n === (m.name_is_custom ? m.display_name : "")) return setErroreNome("Il nome è uguale a quello attuale: non c'è nulla da cambiare.");
    setInvio(true);
    const ok = await esito(await cambiaNome(client, tenantId, m.version, n === "" ? null : n), n === "" ? "Si usa di nuovo il nome di registro." : `Nome mostrato cambiato: ${n}.`, "nome");
    if (viva.current) setInvio(false);
    return ok;
  }

  function scegliFile(f: File | null) {
    pulisci();
    if (!f) return setFile(null);
    const msg = controllaFile(f, MAX_LOGO_BYTE);
    if (msg) {
      setFile(null);
      if (campoFile.current) campoFile.current.value = "";
      return setErroreLogo(msg);
    }
    setFile(f);
  }

  async function invia(m: Marchio) {
    if (!file) return;
    pulisci();
    setInvio(true);
    const ok = await esito(await caricaLogo(client, tenantId, m.version, file), "Logo caricato.", "logo");
    if (!viva.current) return;
    if (ok) {
      setFile(null);
      if (campoFile.current) campoFile.current.value = "";
    }
    setInvio(false);
  }

  async function togli(m: Marchio) {
    pulisci();
    setInvio(true);
    const ok = await esito(await togliLogo(client, tenantId, m.version), "Logo tolto.", "logo");
    if (!viva.current) return;
    if (ok) setConferma(false);
    setInvio(false);
  }

  return (
    <section aria-labelledby="titolo-marchio" className="gestione">
      <div>
        <h2 id="titolo-marchio">Logo e nome</h2>
        <p>Il logo e il nome dell'azienda compaiono nell'intestazione dell'hub e dell'app, per tutte le sedi. {LIMITI_LOGO}</p>
        {!puoScrivere && <p className="messaggio">Sola lettura: logo e nome li modificano la Direzione e l'Amministrativo con la delega di configurazione su tutte le sedi.</p>}
        {avviso && <p className="messaggio attenzione" role="alert">Attenzione: {avviso}</p>}
        <div role="status" aria-live="polite" className={annuncio ? "messaggio ok" : undefined}>{annuncio}</div>
      </div>
      {stato.tipo === "carico" && <p role="status">Caricamento di logo e nome…</p>}
      {stato.tipo === "errore" && (
        <div>
          <p className="messaggio errore" role="alert">Errore: {stato.testo}</p>
          <button type="button" onClick={() => { setStato({ tipo: "carico" }); void carica(); }}>Riprova a caricare</button>
        </div>
      )}
      {stato.tipo === "ok" && (
        <>
          <form className="modulo" onSubmit={(ev) => { ev.preventDefault(); void salvaNome(stato.m); }} noValidate>
            <h3>Nome mostrato</h3>
            <div className="campo">
              <label htmlFor={idNome}>Nome mostrato</label>
              <input id={idNome} type="text" value={nome} maxLength={120} disabled={!puoScrivere || invio} aria-describedby={`${idNome}-aiuto`} onChange={(ev) => setNome(ev.target.value)} />
              <p className="aiuto" id={`${idNome}-aiuto`}>Lascia vuoto per usare il nome di registro: {stato.m.registry_name}. Massimo 120 caratteri.</p>
            </div>
            {erroreNome && <p className="messaggio errore" role="alert">Errore: {erroreNome}</p>}
            {puoScrivere && <button type="submit" className="primaria" disabled={invio}>Salva il nome</button>}
          </form>

          <div className="modulo">
            <h3>Logo</h3>
            <div className="anteprima-logo">
              {logoUrl ? <img className="logo-azienda" src={logoUrl} alt={`Logo di ${stato.m.display_name}`} /> : <p>{stato.m.has_logo ? "Logo non disponibile al momento." : "Nessun logo: nell'intestazione compare solo il nome."}</p>}
            </div>
            {puoScrivere && (
              <>
                <div className="campo">
                  <label htmlFor={idFile}>Nuovo logo (PNG)</label>
                  <input ref={campoFile} id={idFile} type="file" accept="image/png" disabled={invio} aria-describedby={`${idFile}-aiuto`} onChange={(ev) => scegliFile(ev.target.files?.[0] ?? null)} />
                  <p className="aiuto" id={`${idFile}-aiuto`}>{LIMITI_LOGO}</p>
                </div>
                {erroreLogo && <p className="messaggio errore" role="alert">Errore: {erroreLogo}</p>}
                <div className="azioni">
                  <button type="button" className="primaria" disabled={!file || invio} onClick={() => void invia(stato.m)}>Carica il logo</button>
                  {stato.m.has_logo && !conferma && <button type="button" disabled={invio} onClick={() => { pulisci(); setConferma(true); }}>Togli il logo</button>}
                </div>
                {conferma && (
                  <div role="group" aria-label="Conferma della rimozione del logo" className="conferma">
                    <p>Il logo sparisce dall'intestazione dell'hub e dell'app; resta il solo nome. Puoi caricarne un altro quando vuoi.</p>
                    <div className="azioni">
                      <button type="button" className="pericolo" disabled={invio} onClick={() => void togli(stato.m)}>Conferma: togli il logo</button>
                      <button type="button" disabled={invio} onClick={() => setConferma(false)}>Annulla</button>
                    </div>
                  </div>
                )}
              </>
            )}
            {!puoScrivere && erroreLogo && <p className="messaggio errore" role="alert">Errore: {erroreLogo}</p>}
          </div>
        </>
      )}
    </section>
  );
}
