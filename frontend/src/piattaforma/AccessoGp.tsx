// Accesso del gestore piattaforma (UI-GP-01): nome utente e password, poi codice TOTP (sempre obbligatorio).
// Nessun codice azienda: il GP non appartiene a nessuna azienda (DEC-55). Gli errori non dicono quale campo e sbagliato.
import { useEffect, useState, type FormEvent } from "react";
import type { ClienteGp } from "./api";

const MESSAGGI = {
  rifiutato: "Errore: accesso non riuscito. Controlla nome utente, password e codice e riprova.",
  limite: "Attenzione: troppi tentativi. Attendi qualche minuto e riprova.",
  errore: "Errore: il servizio non è disponibile in questo momento. Riprova tra poco.",
  rete: "Attenzione: server non raggiungibile. Controlla la connessione e riprova.",
} as const;

export default function AccessoGp({ cliente, avviso, suAccesso }: { cliente: ClienteGp; avviso?: string | undefined; suAccesso: (nome: string) => void }) {
  const [utente, setUtente] = useState("");
  const [password, setPassword] = useState("");
  const [codice, setCodice] = useState("");
  const [challenge, setChallenge] = useState<string | null>(null);
  const [errore, setErrore] = useState<string | undefined>(avviso);
  const [invio, setInvio] = useState(false);
  // Un avviso che arriva dopo il montaggio (es. uscita non confermata) va mostrato comunque.
  useEffect(() => { if (avviso) setErrore(avviso); }, [avviso]);

  async function invia(ev: FormEvent) {
    ev.preventDefault();
    if (invio) return;
    setInvio(true);
    setErrore(undefined);
    if (challenge) {
      const e = await cliente.verificaTotp(challenge, codice.trim());
      setInvio(false);
      if (e.tipo === "ok") { setCodice(""); suAccesso(e.nome); }
      else setErrore(e.tipo === "rifiutato" ? "Errore: codice non valido o scaduto. Riprova o torna all'accesso." : MESSAGGI[e.tipo]);
      return;
    }
    const e = await cliente.accedi(utente.trim(), password);
    setInvio(false);
    setPassword(""); // la password non resta nello stato dopo l'invio
    if (e.tipo === "sfida") setChallenge(e.challenge);
    else setErrore(MESSAGGI[e.tipo]);
  }

  return (
    <main className="accesso">
      <form className="modulo" onSubmit={(ev) => void invia(ev)} aria-labelledby="titolo-accesso-gp">
        <h1 id="titolo-accesso-gp">{challenge ? "Verifica in due passaggi" : "Accesso alla piattaforma"}</h1>
        {errore && <p role="alert" className={`messaggio ${errore.startsWith("Attenzione") ? "attenzione" : "errore"}`}>{errore}</p>}
        {challenge ? (
          <>
            <div className="campo">
              <label htmlFor="gp-totp">Codice di verifica</label>
              <input id="gp-totp" type="text" inputMode="numeric" autoComplete="one-time-code" value={codice} onChange={(e) => setCodice(e.target.value)} required />
            </div>
            <div className="azioni">
              <button type="submit" className="primaria" disabled={invio}>Verifica codice</button>
              <button type="button" disabled={invio} onClick={() => { setChallenge(null); setCodice(""); setErrore(undefined); }}>Torna all'accesso</button>
            </div>
          </>
        ) : (
          <>
            <div className="campo">
              <label htmlFor="gp-utente">Nome utente</label>
              <input id="gp-utente" type="text" autoComplete="username" value={utente} onChange={(e) => setUtente(e.target.value)} required />
            </div>
            <div className="campo">
              <label htmlFor="gp-password">Password</label>
              <input id="gp-password" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
            </div>
            <button type="submit" className="primaria" disabled={invio}>{invio ? "Accesso in corso…" : "Accedi alla piattaforma"}</button>
          </>
        )}
      </form>
    </main>
  );
}
