// Pagine aperte dal link di un'email (DEC-27: in M04 l'email e finta e il link e un URL dell'hub): scelta della nuova
// password dopo il recupero e conferma dell'indirizzo email. Il token resta solo nello stato del componente: non e in
// storage, non e nell'URL (l'indirizzo e gia stato ripulito da `leggiLinkDaUrl`) e non e mai scritto in console.
import { useState, type FormEvent } from "react";
import { completaRecupero, completaVerificaEmail, testoComune, testoPasswordNonValida } from "../api/account";
import type { Client } from "../api/client";
import type { LinkEmail } from "../api/link";
import { AIUTO_PASSWORD, Campo, Messaggio } from "./moduli";

const LINK_NON_VALIDO = "Errore: il link non è valido, è scaduto o è già stato usato. Richiedi un nuovo link dalla schermata di accesso.";

export function RecuperoPassword({ client, token, suFine }: { client: Client; token: string; suFine: () => void }) {
  const [nuova, setNuova] = useState("");
  const [ripeti, setRipeti] = useState("");
  const [totp, setTotp] = useState("");
  const [errore, setErrore] = useState<string | undefined>();
  const [fatto, setFatto] = useState(false);
  const [invio, setInvio] = useState(false);
  // Link rifiutato dal server (401): non si puo riprovare con lo stesso token, solo chiederne un altro.
  const [rifiutato, setRifiutato] = useState(false);

  function invia(ev: FormEvent) {
    ev.preventDefault();
    if (invio) return;
    setErrore(undefined);
    if (nuova !== ripeti) return setErrore("Errore: le due password non coincidono. Riscrivile.");
    setInvio(true);
    void completaRecupero(client, token, nuova, totp.trim() || undefined).then((r) => {
      setInvio(false);
      if (r.tipo === "ok") {
        setNuova(""); setRipeti(""); setTotp("");
        setFatto(true);
      } else if (r.tipo === "non_valida") {
        setErrore(testoPasswordNonValida(r.codici));
      } else if (r.tipo === "non_autenticato") {
        // 401 uniforme: link non valido o scaduto, oppure codice di verifica errato. Il server non lo distingue.
        setErrore("Errore: link non valido o scaduto, oppure codice di verifica errato. Se hai attivato la verifica in due passaggi, controlla il codice e riprova; altrimenti richiedi un nuovo link.");
        setRifiutato(false);
      } else if (r.tipo === "conflitto" || r.tipo === "negato") {
        setErrore(LINK_NON_VALIDO);
        setRifiutato(true);
      } else {
        setErrore(testoComune(r));
      }
    });
  }

  if (fatto) {
    return (
      <main className="accesso">
        <section className="modulo" aria-labelledby="titolo-recupero">
          <h1 id="titolo-recupero">Password cambiata</h1>
          <Messaggio tipo="ok" testo="Fatto: la nuova password è attiva. Le sessioni aperte con la vecchia password sono state chiuse." />
          <button type="button" className="primaria" onClick={suFine}>Vai all'accesso</button>
        </section>
      </main>
    );
  }
  return (
    <main className="accesso">
      <form className="modulo" onSubmit={invia} aria-labelledby="titolo-recupero">
        <h1 id="titolo-recupero">Scegli una nuova password</h1>
        <Messaggio testo={errore} />
        {!rifiutato && (
          <>
            <Campo id="nuova-password" etichetta="Nuova password" tipo="password" autoComplete="new-password" valore={nuova} suCambio={setNuova} aiuto={AIUTO_PASSWORD} />
            <Campo id="ripeti-password" etichetta="Ripeti la nuova password" tipo="password" autoComplete="new-password" valore={ripeti} suCambio={setRipeti} />
            <div className="campo">
              <label htmlFor="codice-totp-recupero">Codice di verifica (solo se hai attivato la verifica in due passaggi)</label>
              <input id="codice-totp-recupero" type="text" inputMode="numeric" autoComplete="one-time-code" value={totp} onChange={(e) => setTotp(e.target.value)} />
            </div>
          </>
        )}
        <div className="azioni">
          {!rifiutato && <button type="submit" className="primaria" disabled={invio}>{invio ? "Salvataggio in corso…" : "Salva nuova password"}</button>}
          <button type="button" disabled={invio} onClick={suFine}>Vai all'accesso</button>
        </div>
      </form>
    </main>
  );
}

export function VerificaEmail({ client, token, suFine }: { client: Client; token: string; suFine: () => void }) {
  const [esito, setEsito] = useState<"attesa" | "fatto" | "errore">("attesa");
  const [errore, setErrore] = useState<string | undefined>();
  const [invio, setInvio] = useState(false);

  // Azione esplicita (il token vale una sola volta): niente chiamata automatica al caricamento della pagina.
  function conferma() {
    if (invio) return;
    setInvio(true);
    setErrore(undefined);
    void completaVerificaEmail(client, token).then((r) => {
      setInvio(false);
      if (r.tipo === "ok") setEsito("fatto");
      else if (r.tipo === "conflitto") { setEsito("errore"); setErrore("Errore: questo indirizzo risulta già collegato a un altro account e non può essere verificato."); }
      else if (r.tipo === "non_autenticato" || r.tipo === "negato" || r.tipo === "non_valida") { setEsito("errore"); setErrore(LINK_NON_VALIDO); }
      else setErrore(testoComune(r));
    });
  }

  return (
    <main className="accesso">
      <section className="modulo" aria-labelledby="titolo-verifica">
        <h1 id="titolo-verifica">Conferma dell'indirizzo email</h1>
        <Messaggio testo={errore} />
        {esito === "fatto" && <Messaggio tipo="ok" testo="Fatto: l'indirizzo email è stato verificato. Ora puoi usarlo per recuperare la password." />}
        {esito === "attesa" && <p>Conferma che questo indirizzo è tuo per poterlo usare nel recupero della password.</p>}
        <div className="azioni">
          {esito === "attesa" && <button type="button" className="primaria" disabled={invio} onClick={conferma}>{invio ? "Conferma in corso…" : "Conferma indirizzo email"}</button>}
          <button type="button" disabled={invio} onClick={suFine}>Vai all'hub</button>
        </div>
      </section>
    </main>
  );
}

export function PaginaLink({ client, link, suFine }: { client: Client; link: LinkEmail; suFine: () => void }) {
  return link.tipo === "recupero" ? (
    <RecuperoPassword client={client} token={link.token} suFine={suFine} />
  ) : (
    <VerificaEmail client={client} token={link.token} suFine={suFine} />
  );
}
