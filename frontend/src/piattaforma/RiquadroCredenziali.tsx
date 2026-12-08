// Riquadro con la password temporanea della prima Direzione (DEC-57). La password e mostrata una sola volta e vive
// solo nello stato del genitore: chiudendo il riquadro il genitore la elimina. Il PDF si crea nel browser.
import { useEffect, useRef } from "react";
import { generaPdfCredenziali, nomeFilePdf, scaricaPdf, dataOraRoma, type CredenzialiPrimoAccesso } from "./pdf";

export default function RiquadroCredenziali({ credenziali, scaricato, suChiudi }: { credenziali: CredenzialiPrimoAccesso; scaricato: boolean; suChiudi: () => void }) {
  const titolo = useRef<HTMLHeadingElement>(null);
  useEffect(() => titolo.current?.focus(), []);
  const scarica = () => scaricaPdf(generaPdfCredenziali(credenziali), nomeFilePdf(credenziali.codiceAzienda));
  return (
    <section className="riquadro" role="alertdialog" aria-labelledby="titolo-credenziali" aria-describedby="avviso-credenziali">
      <h2 id="titolo-credenziali" tabIndex={-1} ref={titolo}>Credenziali del primo accesso</h2>
      <p id="avviso-credenziali" className="messaggio attenzione">
        Attenzione: la password temporanea si vede solo ora e non può essere riletta. {scaricato ? "Il PDF è stato scaricato." : "Scarica il PDF prima di chiudere."} Consegna il file alla Direzione e poi distruggilo.
      </p>
      <dl className="valori">
        <div><dt>Codice azienda</dt><dd>{credenziali.codiceAzienda}</dd></div>
        <div><dt>Nome utente</dt><dd>{credenziali.username}</dd></div>
        <div><dt>Password temporanea</dt><dd><code>{credenziali.passwordTemporanea}</code></dd></div>
        <div><dt>Valida fino a</dt><dd>{dataOraRoma(credenziali.scadenza)}</dd></div>
      </dl>
      <div className="azioni">
        <button type="button" className="primaria" onClick={scarica}>Scarica di nuovo il PDF</button>
        <button type="button" onClick={suChiudi}>Chiudi e dimentica la password</button>
      </div>
    </section>
  );
}
