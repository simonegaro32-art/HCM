// Accesso minimo (DEC-35): codice azienda + nome utente + password, poi codice TOTP se richiesto.
// Gli errori non dicono quale campo e sbagliato.
import { useEffect, useState, type FormEvent } from "react";
import { accedi, verificaTotp, type EsitoPasso } from "../api/accesso";
import type { Client } from "../api/client";

const MESSAGGI: Record<"rifiutato" | "limite" | "errore" | "rete" | "cambio_password", string> = {
  rifiutato: "Errore: accesso non riuscito. Controlla codice azienda, nome utente e password e riprova.",
  limite: "Attenzione: troppi tentativi. Attendi qualche minuto e riprova.",
  errore: "Errore: il servizio non è disponibile in questo momento. Riprova tra poco.",
  rete: "Attenzione: server non raggiungibile. Controlla la connessione e riprova.",
  cambio_password: "Attenzione: per questo account serve il cambio password, non ancora disponibile in questa schermata. Contatta l'amministratore.",
};

export default function Accesso({ client, avviso, suAccesso }: { client: Client; avviso?: string | undefined; suAccesso: () => void }) {
  const [azienda, setAzienda] = useState("");
  const [utente, setUtente] = useState("");
  const [password, setPassword] = useState("");
  const [codice, setCodice] = useState("");
  const [challenge, setChallenge] = useState<string | null>(null);
  const [errore, setErrore] = useState<string | undefined>(avviso);
  const [invio, setInvio] = useState(false);
  // Un avviso che arriva dopo il montaggio (es. uscita non confermata) va mostrato comunque.
  useEffect(() => { if (avviso) setErrore(avviso); }, [avviso]);

  async function esito(e: EsitoPasso) {
    setInvio(false);
    if (e.tipo === "ok") {
      setPassword("");
      suAccesso();
    } else if (e.tipo === "totp") {
      setPassword("");
      setChallenge(e.challenge);
      setErrore(undefined);
    } else {
      setErrore(challenge && e.tipo === "rifiutato" ? "Errore: codice non valido o scaduto. Riprova o torna all'accesso." : MESSAGGI[e.tipo]);
    }
  }

  function invia(ev: FormEvent) {
    ev.preventDefault();
    if (invio) return;
    setInvio(true);
    setErrore(undefined);
    void (challenge ? verificaTotp(client, challenge, codice.trim()) : accedi(client, azienda.trim(), utente.trim(), password)).then(esito);
  }

  return (
    <main className="accesso">
      <form className="modulo" onSubmit={invia} aria-labelledby="titolo-accesso">
        <h1 id="titolo-accesso">{challenge ? "Verifica in due passaggi" : "Accesso a HCM"}</h1>
        {errore && (
          <p role="alert" className={`messaggio ${errore.startsWith("Attenzione") ? "attenzione" : "errore"}`}>
            {errore}
          </p>
        )}
        {challenge ? (
          <>
            <div className="campo">
              <label htmlFor="codice-totp">Codice di verifica</label>
              <input id="codice-totp" type="text" inputMode="numeric" autoComplete="one-time-code" value={codice} onChange={(e) => setCodice(e.target.value)} required />
            </div>
            <div className="azioni">
              <button type="submit" className="primaria" disabled={invio}>Verifica codice</button>
              <button type="button" disabled={invio} onClick={() => { setChallenge(null); setCodice(""); setErrore(undefined); }}>Torna all'accesso</button>
            </div>
          </>
        ) : (
          <>
            <div className="campo">
              <label htmlFor="codice-azienda">Codice azienda</label>
              <input id="codice-azienda" type="text" autoComplete="organization" value={azienda} onChange={(e) => setAzienda(e.target.value)} required />
            </div>
            <div className="campo">
              <label htmlFor="nome-utente">Nome utente</label>
              <input id="nome-utente" type="text" autoComplete="username" value={utente} onChange={(e) => setUtente(e.target.value)} required />
            </div>
            <div className="campo">
              <label htmlFor="password">Password</label>
              <input id="password" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
            </div>
            <button type="submit" className="primaria" disabled={invio}>{invio ? "Accesso in corso…" : "Accedi"}</button>
          </>
        )}
      </form>
    </main>
  );
}
