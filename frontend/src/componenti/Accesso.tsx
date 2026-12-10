// Accesso (DEC-35): codice azienda + nome utente + password; poi, se serve, cambio della password temporanea e
// codice TOTP. Dalla stessa schermata si chiede il recupero della password (DEC-37: codice azienda + email).
// Gli errori non dicono quale campo e sbagliato e il recupero risponde sempre allo stesso modo.
import { useEffect, useRef, useState, type FormEvent } from "react";
import { accedi, verificaTotp, type EsitoPasso } from "../api/accesso";
import { avviaRecupero, cambioPasswordIniziale, TESTO_ERRORE, TESTO_LIMITE, TESTO_RETE, testoPasswordNonValida } from "../api/account";
import type { Client } from "../api/client";
import { AIUTO_PASSWORD, Campo, Messaggio } from "./moduli";

const TESTO_CONTROLLA = "Errore: controlla i dati e riprova.";

const MESSAGGI: Record<"rifiutato" | "limite" | "errore" | "rete", string> = {
  rifiutato: "Errore: accesso non riuscito. Controlla codice azienda, nome utente e password e riprova.",
  limite: TESTO_LIMITE,
  errore: "Errore: il servizio non è disponibile in questo momento. Riprova tra poco.",
  rete: TESTO_RETE,
};

type Passo = "credenziali" | "cambio" | "totp" | "recupero" | "recupero_inviato";

export default function Accesso({ client, avviso, suAccesso }: { client: Client; avviso?: string | undefined; suAccesso: () => void }) {
  const [passo, setPasso] = useState<Passo>("credenziali");
  const [azienda, setAzienda] = useState("");
  const [utente, setUtente] = useState("");
  const [password, setPassword] = useState("");
  const [nuova, setNuova] = useState("");
  const [ripeti, setRipeti] = useState("");
  const [email, setEmail] = useState("");
  const [codice, setCodice] = useState("");
  const [challenge, setChallenge] = useState<string | null>(null);
  const [errore, setErrore] = useState<string | undefined>(avviso);
  const [invio, setInvio] = useState(false);
  // Un avviso che arriva dopo il montaggio (es. uscita non confermata) va mostrato comunque.
  useEffect(() => { if (avviso) setErrore(avviso); }, [avviso]);
  // A ogni cambio di passo il focus va sul titolo (non al primo caricamento), per chi usa tastiera o lettore di schermo.
  const titoloRef = useRef<HTMLHeadingElement>(null);
  const primo = useRef(true);
  useEffect(() => {
    if (primo.current) { primo.current = false; return; }
    titoloRef.current?.focus();
  }, [passo]);

  function alle(p: Passo) {
    setPasso(p);
    setErrore(undefined);
    setPassword(""); setNuova(""); setRipeti(""); setCodice("");
  }

  async function esito(e: EsitoPasso) {
    setInvio(false);
    if (e.tipo === "ok") {
      setPassword(""); setNuova(""); setRipeti("");
      suAccesso();
    } else if (e.tipo === "totp") {
      setPassword(""); setNuova(""); setRipeti("");
      setChallenge(e.challenge);
      setPasso("totp");
      setErrore(undefined);
    } else if (e.tipo === "cambio_password") {
      setPassword("");
      setChallenge(e.challenge);
      setPasso("cambio");
      setErrore(undefined);
    } else {
      setErrore(passo === "totp" && e.tipo === "rifiutato" ? "Errore: codice non valido o scaduto. Riprova o torna all'accesso." : MESSAGGI[e.tipo]);
    }
  }

  function invia(ev: FormEvent) {
    ev.preventDefault();
    if (invio) return;
    setErrore(undefined);
    if (passo === "totp" && challenge) {
      setInvio(true);
      void verificaTotp(client, challenge, codice.trim()).then(esito);
    } else if (passo === "cambio" && challenge) {
      if (nuova !== ripeti) return setErrore("Errore: le due password non coincidono. Riscrivile.");
      setInvio(true);
      void cambioPasswordIniziale(client, challenge, nuova).then((r) => {
        if (r.tipo === "non_valida") {
          setInvio(false);
          setErrore(testoPasswordNonValida(r.codici));
        } else if (r.tipo === "scaduta") {
          setInvio(false);
          setChallenge(null);
          setNuova(""); setRipeti("");
          setPasso("credenziali");
          setErrore("Attenzione: la richiesta di cambio password è scaduta. Accedi di nuovo per continuare.");
        } else {
          void esito(r);
        }
      });
    } else if (passo === "recupero") {
      setInvio(true);
      // Il server risponde 202 uniforme (account esistente o no): «richiesta ricevuta» solo con quel 202; ogni altro esito e un errore.
      void avviaRecupero(client, azienda.trim(), email.trim()).then((r) => {
        setInvio(false);
        if (r.tipo === "ok") setPasso("recupero_inviato");
        else if (r.tipo === "limite") setErrore(TESTO_LIMITE);
        else if (r.tipo === "rete") setErrore(TESTO_RETE);
        else if (r.tipo === "errore") setErrore(TESTO_ERRORE);
        else setErrore(TESTO_CONTROLLA); // 403, 422 e altro: il server risponde 202 uniforme, tutto il resto e un errore
      });
    } else {
      setInvio(true);
      void accedi(client, azienda.trim(), utente.trim(), password).then(esito);
    }
  }

  const titolo = {
    credenziali: "Accesso a HCM",
    cambio: "Scegli una nuova password",
    totp: "Verifica in due passaggi",
    recupero: "Recupero della password",
    recupero_inviato: "Controlla la tua email",
  }[passo];

  return (
    <main className="accesso">
      <form className="modulo" onSubmit={invia} aria-labelledby="titolo-accesso">
        <h1 id="titolo-accesso" ref={titoloRef} tabIndex={-1}>{titolo}</h1>
        <Messaggio testo={errore} />
        {passo === "totp" && (
          <>
            <Campo id="codice-totp" etichetta="Codice di verifica" valore={codice} suCambio={setCodice} autoComplete="one-time-code" numerico />
            <div className="azioni">
              <button type="submit" className="primaria" disabled={invio}>Verifica codice</button>
              <button type="button" disabled={invio} onClick={() => { setChallenge(null); alle("credenziali"); }}>Torna all'accesso</button>
            </div>
          </>
        )}
        {passo === "cambio" && (
          <>
            <p>La password che hai usato è temporanea. Scegline una nuova per continuare.</p>
            <Campo id="nuova-password" etichetta="Nuova password" tipo="password" autoComplete="new-password" valore={nuova} suCambio={setNuova} aiuto={AIUTO_PASSWORD} />
            <Campo id="ripeti-password" etichetta="Ripeti la nuova password" tipo="password" autoComplete="new-password" valore={ripeti} suCambio={setRipeti} />
            <div className="azioni">
              <button type="submit" className="primaria" disabled={invio}>{invio ? "Salvataggio in corso…" : "Salva nuova password"}</button>
              <button type="button" disabled={invio} onClick={() => { setChallenge(null); alle("credenziali"); }}>Torna all'accesso</button>
            </div>
          </>
        )}
        {passo === "recupero" && (
          <>
            <p>Indica il codice azienda e l'email del tuo account. Se i dati corrispondono a un account con email verificata, ti invieremo un link per scegliere una nuova password.</p>
            <Campo id="codice-azienda-recupero" etichetta="Codice azienda" autoComplete="organization" valore={azienda} suCambio={setAzienda} />
            <Campo id="email-recupero" etichetta="Email dell'account" autoComplete="email" valore={email} suCambio={setEmail} />
            <div className="azioni">
              <button type="submit" className="primaria" disabled={invio}>{invio ? "Invio in corso…" : "Invia link di recupero"}</button>
              <button type="button" disabled={invio} onClick={() => alle("credenziali")}>Torna all'accesso</button>
            </div>
          </>
        )}
        {passo === "recupero_inviato" && (
          <>
            <p role="status">Fatto: richiesta ricevuta. Se i dati corrispondono a un account con email verificata, riceverai un link valido 30 minuti e utilizzabile una sola volta.</p>
            <button type="button" className="primaria" onClick={() => { setEmail(""); alle("credenziali"); }}>Torna all'accesso</button>
          </>
        )}
        {passo === "credenziali" && (
          <>
            <Campo id="codice-azienda" etichetta="Codice azienda" autoComplete="organization" valore={azienda} suCambio={setAzienda} />
            <Campo id="nome-utente" etichetta="Nome utente" autoComplete="username" valore={utente} suCambio={setUtente} />
            <Campo id="password" etichetta="Password" tipo="password" autoComplete="current-password" valore={password} suCambio={setPassword} />
            <div className="azioni">
              <button type="submit" className="primaria" disabled={invio}>{invio ? "Accesso in corso…" : "Accedi"}</button>
              <button type="button" className="collegamento" disabled={invio} onClick={() => alle("recupero")}>Password dimenticata?</button>
            </div>
          </>
        )}
      </form>
    </main>
  );
}
