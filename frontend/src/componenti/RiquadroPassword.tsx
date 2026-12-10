// Password temporanea di un account (DEC-53): si vede UNA volta, non si rilegge, non si salva (nemmeno in storage).
// Vive solo nello stato del genitore; chiudendo il riquadro il genitore la elimina. Nessun PDF: la consegna e a cura
// della persona che gestisce l'account, per un canale diverso da quello del nome utente.
import { useEffect, useRef } from "react";

export interface PasswordTemporanea {
  username: string;
  displayName: string;
  password: string;
  scadenza: string;
}

export default function RiquadroPassword({
  dati,
  titolo,
  fuso,
  suChiudi,
}: {
  dati: PasswordTemporanea;
  titolo: string;
  fuso?: string | undefined;
  suChiudi: () => void;
}) {
  const intestazione = useRef<HTMLHeadingElement>(null);
  useEffect(() => intestazione.current?.focus(), []);
  const scadenza = new Intl.DateTimeFormat("it-IT", { dateStyle: "short", timeStyle: "short", ...(fuso ? { timeZone: fuso } : {}) }).format(
    new Date(dati.scadenza),
  );
  return (
    <section className="riquadro" role="alertdialog" aria-labelledby="titolo-password-temporanea" aria-describedby="avviso-password-temporanea">
      <h2 id="titolo-password-temporanea" tabIndex={-1} ref={intestazione}>{titolo}</h2>
      <p id="avviso-password-temporanea" className="messaggio attenzione">
        Attenzione: la password temporanea si vede solo ora e non può essere riletta. Consegnala alla persona con un canale diverso da quello usato per il nome utente (di persona o per telefono), mai insieme al nome utente nello stesso messaggio. Al primo accesso dovrà sceglierne una nuova.
      </p>
      <dl className="valori">
        <div><dt>Persona</dt><dd>{dati.displayName}</dd></div>
        <div><dt>Nome utente</dt><dd>{dati.username}</dd></div>
        <div><dt>Password temporanea</dt><dd><code>{dati.password}</code></dd></div>
        <div><dt>Valida fino al</dt><dd>{scadenza}</dd></div>
      </dl>
      <button type="button" className="primaria" onClick={suChiudi}>Chiudi e dimentica la password</button>
    </section>
  );
}
