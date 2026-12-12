// Area Piattaforma (UI-GP-01): elenco delle aziende con i soli metadati, attivazione di una nuova azienda e
// rigenerazione della credenziale iniziale. Nessun dato operativo, nessun conteggio (PER-003). Da ogni riga si
// aprono le impostazioni avanzate (UI-GP-02): disattivazione e riattivazione, in `StatoAzienda`.
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import type { Azienda, ClienteGp, Esito } from "./api";
import { generaPdfCredenziali, nomeFilePdf, scaricaPdf, dataOraRoma, type CredenzialiPrimoAccesso } from "./pdf";
import RiquadroCredenziali from "./RiquadroCredenziali";
import StatoAzienda, { MSG_409_STATO } from "./StatoAzienda";

const ERRORI: Record<"limite" | "errore" | "rete" | "non_valido" | "scaduta", string> = {
  limite: "Attenzione: troppe richieste. Attendi qualche minuto e riprova.",
  errore: "Errore: il servizio non è disponibile in questo momento. Riprova tra poco.",
  rete: "Attenzione: server non raggiungibile. Controlla la connessione e riprova.",
  scaduta: "Sessione scaduta. Accedi di nuovo.", // gestita da `scaduta()`: qui solo per completezza dei tipi
  non_valido: "Errore: i dati inseriti non sono validi. Controllali e riprova.",
};
const MSG_409_CREA = "Errore: non è stato possibile creare l'azienda. Cambia il codice azienda o il nome utente della Direzione e riprova.";
const MSG_409_RIGENERA = "Errore: la credenziale non si può rigenerare, perché la Direzione ha già effettuato il primo accesso.";

const dataRoma = (iso: string) => dataOraRoma(iso).replace(" (ora di Roma)", "");

export default function AreaGp({ cliente, nome, sessioneScaduta, suEsci }: { cliente: ClienteGp; nome: string; sessioneScaduta: () => void; suEsci: () => void }) {
  const [aziende, setAziende] = useState<Azienda[] | "carico" | "errore">("carico");
  const [messaggio, setMessaggio] = useState<string | undefined>();
  const [inCorso, setInCorso] = useState(false);
  const [credenziali, setCredenziali] = useState<CredenzialiPrimoAccesso | null>(null);
  const [scaricato, setScaricato] = useState(false);
  // Pulsante di riga a cui tornare dopo la rigenerazione (il modulo che l'ha lanciata sparisce).
  const [origineId, setOrigineId] = useState<string | undefined>();
  const [rigenera, setRigenera] = useState<Azienda | null>(null);
  const [avanzate, setAvanzate] = useState<Azienda | null>(null);
  const [esito, setEsito] = useState<string | undefined>();
  const [dirigente, setDirigente] = useState("");
  const [f, setF] = useState({ codice: "", nome: "", sedeCodice: "", sedeNome: "", fuso: "Europe/Rome", utente: "", visualizzato: "" });
  const attiva = useRef(true);
  useEffect(() => { attiva.current = true; return () => { attiva.current = false; }; }, []);

  /** 401 dopo il rinnovo: si torna all'accesso. Ritorna true se l'esito e gia stato gestito. */
  const scaduta = useCallback((e: Esito<unknown>) => {
    if (e.tipo !== "scaduta") return false;
    sessioneScaduta();
    return true;
  }, [sessioneScaduta]);

  const carica = useCallback(async () => {
    const e = await cliente.elenco();
    if (!attiva.current || scaduta(e)) return;
    setAziende(e.tipo === "ok" ? e.dati : "errore");
  }, [cliente, scaduta]);
  useEffect(() => { void carica(); }, [carica]);

  /** Mostra il riquadro e genera SUBITO il PDF nel browser (nessuna chiamata di rete, nessun salvataggio). */
  function mostraCredenziali(c: CredenzialiPrimoAccesso) {
    setCredenziali(c);
    try {
      scaricaPdf(generaPdfCredenziali(c), nomeFilePdf(c.codiceAzienda));
      setScaricato(true);
    } catch {
      setScaricato(false);
    }
  }

  async function crea(ev: FormEvent) {
    ev.preventDefault();
    if (inCorso) return;
    setInCorso(true);
    setMessaggio(undefined);
    const e = await cliente.attiva({
      code: f.codice.trim(), name: f.nome.trim(),
      first_site: { code: f.sedeCodice.trim(), name: f.sedeNome.trim(), timezone: f.fuso.trim() },
      first_director: { username: f.utente.trim(), display_name: f.visualizzato.trim() },
    });
    if (!attiva.current) return;
    setInCorso(false);
    if (scaduta(e)) return;
    if (e.tipo === "ok") {
      const d = e.dati.first_director;
      setF({ codice: "", nome: "", sedeCodice: "", sedeNome: "", fuso: "Europe/Rome", utente: "", visualizzato: "" });
      setOrigineId("gp-crea-azienda");
      mostraCredenziali({ codiceAzienda: e.dati.code, username: d.username, passwordTemporanea: d.temporary_password, scadenza: d.temp_expires_at });
      void carica();
    } else {
      setMessaggio(e.tipo === "conflitto" ? MSG_409_CREA : ERRORI[e.tipo]);
    }
  }

  async function rigeneraCredenziale(ev: FormEvent) {
    ev.preventDefault();
    if (inCorso || !rigenera) return;
    setInCorso(true);
    setMessaggio(undefined);
    const az = rigenera;
    const utente = dirigente.trim();
    const e = await cliente.rigenera(az.id);
    if (!attiva.current) return;
    setInCorso(false);
    if (scaduta(e)) return;
    if (e.tipo === "ok") {
      setRigenera(null);
      setDirigente("");
      setOrigineId(`gp-rigenera-${az.id}`);
      mostraCredenziali({ codiceAzienda: az.code, username: utente, passwordTemporanea: e.dati.temporary_password, scadenza: e.dati.temp_expires_at });
    } else {
      setMessaggio(e.tipo === "conflitto" ? MSG_409_RIGENERA : ERRORI[e.tipo]);
    }
  }

  const chiudiRiquadro = () => { setCredenziali(null); setScaricato(false); };
  const campo = (id: keyof typeof f, etichetta: string, extra: { maxLength?: number } = {}) => (
    <div className="campo">
      <label htmlFor={`gp-${id}`}>{etichetta}</label>
      <input id={`gp-${id}`} type="text" value={f[id]} onChange={(ev) => setF({ ...f, [id]: ev.target.value })} required {...extra} />
    </div>
  );

  return (
    <>
      <header className="intestazione">
        <span className="marchio">HCM Piattaforma</span>
        <dl className="contesto"><div><dt>Gestore:</dt> <dd>{nome}</dd></div></dl>
        <button type="button" onClick={suEsci}>Esci</button>
      </header>
      <main className="contenuto">
        <h1>Aziende</h1>
        {messaggio && <p role="alert" className={`messaggio ${messaggio.startsWith("Attenzione") ? "attenzione" : "errore"}`}>{messaggio}</p>}
        {credenziali && <RiquadroCredenziali credenziali={credenziali} scaricato={scaricato} suChiudi={chiudiRiquadro} {...(origineId ? { origineAlternativa: origineId } : {})} />}
        {aziende === "carico" && <p role="status">Caricamento delle aziende…</p>}
        {aziende === "errore" && (
          <p role="alert" className="messaggio errore">Errore: elenco delle aziende non disponibile. <button type="button" onClick={() => void carica()}>Riprova a caricare l'elenco</button></p>
        )}
        {Array.isArray(aziende) && (aziende.length === 0 ? (
          <p>Nessuna azienda attivata. Usa il modulo qui sotto per creare la prima.</p>
        ) : (
          <table>
            <caption>Aziende attivate (solo dati di identificazione)</caption>
            <thead><tr><th scope="col">Codice</th><th scope="col">Nome</th><th scope="col">Stato</th><th scope="col">Creata il (ora di Roma)</th><th scope="col">Azioni</th></tr></thead>
            <tbody>
              {aziende.map((a) => (
                <tr key={a.id}>
                  <th scope="row">{a.code}</th>
                  <td>{a.name}</td>
                  <td>{a.status === "attivo" ? "Attiva" : "Disattivata"}</td>
                  <td className="numeri">{dataRoma(a.created_at)}</td>
                  <td>
                    <div className="azioni">
                    <button type="button" id={`gp-rigenera-${a.id}`} onClick={() => { setAvanzate(null); setRigenera(a); setDirigente(""); setMessaggio(undefined); setEsito(undefined); }}>Rigenera credenziale di {a.code}</button>
                    <button type="button" onClick={() => { setRigenera(null); setAvanzate(a); setMessaggio(undefined); setEsito(undefined); }}>Impostazioni avanzate di {a.code}</button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        ))}

        {esito && <p role="status" className="messaggio">{esito}</p>}
        {avanzate && (
          <StatoAzienda
            key={`${avanzate.id}-${avanzate.version}`}
            cliente={cliente}
            azienda={avanzate}
            scaduta={scaduta}
            suFatto={(az) => {
              setAvanzate(null);
              setEsito(az.status === "attivo" ? `Fatto: azienda ${az.code} riattivata. Le persone dell'azienda devono accedere di nuovo.` : `Fatto: azienda ${az.code} disattivata. Nessuno dell'azienda può più accedere.`);
              void carica();
            }}
            suConflitto={() => { setAvanzate(null); setMessaggio(MSG_409_STATO); void carica(); }}
            suAnnulla={() => setAvanzate(null)}
          />
        )}

        {rigenera && (
          <form className="modulo sezione" onSubmit={(ev) => void rigeneraCredenziale(ev)} aria-labelledby="titolo-rigenera">
            <h2 id="titolo-rigenera">Rigenera la credenziale iniziale di {rigenera.code}</h2>
            <p>Possibile solo se la Direzione non è mai entrata. La vecchia password temporanea smette di funzionare. Il server non restituisce il nome utente: scrivilo come lo hai usato alla creazione, perché finisca nel PDF.</p>
            <div className="campo">
              <label htmlFor="gp-dirigente">Nome utente da riportare nel PDF</label>
              <input id="gp-dirigente" type="text" value={dirigente} onChange={(ev) => setDirigente(ev.target.value)} required />
            </div>
            <div className="azioni">
              <button type="submit" className="primaria" disabled={inCorso}>{inCorso ? "Rigenerazione in corso…" : "Rigenera e scarica il PDF"}</button>
              <button type="button" disabled={inCorso} onClick={() => setRigenera(null)}>Annulla</button>
            </div>
          </form>
        )}

        <form className="modulo sezione" onSubmit={(ev) => void crea(ev)} aria-labelledby="titolo-crea">
          <h2 id="titolo-crea">Crea una nuova azienda</h2>
          <fieldset>
            <legend>Azienda</legend>
            {campo("codice", "Codice azienda", { maxLength: 128 })}
            {campo("nome", "Nome dell'azienda", { maxLength: 200 })}
          </fieldset>
          <fieldset>
            <legend>Prima sede</legend>
            {campo("sedeCodice", "Codice della sede", { maxLength: 32 })}
            {campo("sedeNome", "Nome della sede", { maxLength: 120 })}
            {campo("fuso", "Fuso orario della sede", { maxLength: 64 })}
          </fieldset>
          <fieldset>
            <legend>Prima Direzione</legend>
            {campo("utente", "Nome utente della Direzione", { maxLength: 128 })}
            {campo("visualizzato", "Nome visualizzato della Direzione", { maxLength: 120 })}
          </fieldset>
          <button type="submit" id="gp-crea-azienda" className="primaria" disabled={inCorso}>{inCorso ? "Creazione in corso…" : "Crea azienda e scarica il PDF"}</button>
        </form>
      </main>
    </>
  );
}
