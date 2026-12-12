// Riquadro con la password temporanea della prima Direzione (DEC-57). La password e mostrata una sola volta e vive
// solo nello stato del genitore: chiudendo il riquadro il genitore la elimina. Il PDF si crea nel browser.
// Dialogo modale (G-M04): il focus parte dal titolo e resta dentro il riquadro (Tab e Maiusc+Tab girano fra i due
// pulsanti, il resto della pagina e inerte); Esc equivale a «Chiudi e dimentica la password»; alla chiusura, in ogni
// caso, il focus torna al pulsante che ha aperto il riquadro (o, se non c'e piu, a `origineAlternativa`).
import { useEffect, useRef, type KeyboardEvent } from "react";
import { generaPdfCredenziali, nomeFilePdf, scaricaPdf, dataOraRoma, type CredenzialiPrimoAccesso } from "./pdf";

const FOCALIZZABILI = "button:not([disabled]), a[href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex='-1'])";

export default function RiquadroCredenziali({
  credenziali, scaricato, suChiudi, origineAlternativa,
}: { credenziali: CredenzialiPrimoAccesso; scaricato: boolean; suChiudi: () => void; origineAlternativa?: string }) {
  const titolo = useRef<HTMLHeadingElement>(null);
  const riquadro = useRef<HTMLElement>(null);
  const alternativa = useRef(origineAlternativa);
  alternativa.current = origineAlternativa;

  useEffect(() => {
    const el = riquadro.current;
    if (!el) return;
    const attivo = document.activeElement;
    const origine = attivo instanceof HTMLElement && attivo !== document.body ? attivo : null;
    // Il resto della pagina e inerte finche il riquadro e aperto: ne' tastiera ne' lettori di schermo ci arrivano.
    const resto: HTMLElement[] = [];
    for (let nodo: HTMLElement | null = el; nodo && nodo !== document.body; nodo = nodo.parentElement) {
      for (const fratello of Array.from(nodo.parentElement?.children ?? [])) {
        if (fratello !== nodo && fratello instanceof HTMLElement && !fratello.hasAttribute("inert")) {
          fratello.setAttribute("inert", "");
          resto.push(fratello);
        }
      }
    }
    titolo.current?.focus();
    const rientra = (ev: FocusEvent) => {
      if (ev.target instanceof Node && !el.contains(ev.target)) titolo.current?.focus();
    };
    document.addEventListener("focusin", rientra);
    return () => {
      document.removeEventListener("focusin", rientra);
      for (const f of resto) f.removeAttribute("inert");
      const dove = origine?.isConnected ? origine : alternativa.current ? document.getElementById(alternativa.current) : null;
      dove?.focus();
    };
  }, []);

  function tastiera(ev: KeyboardEvent<HTMLElement>) {
    if (ev.key === "Escape") {
      ev.preventDefault();
      ev.stopPropagation();
      suChiudi();
      return;
    }
    if (ev.key !== "Tab") return;
    const lista = Array.from(riquadro.current?.querySelectorAll<HTMLElement>(FOCALIZZABILI) ?? []);
    const primo = lista[0];
    const ultimo = lista[lista.length - 1];
    if (!primo || !ultimo) return ev.preventDefault();
    const su = document.activeElement;
    if (ev.shiftKey && (su === primo || su === titolo.current)) {
      ev.preventDefault();
      ultimo.focus();
    } else if (!ev.shiftKey && su === ultimo) {
      ev.preventDefault();
      primo.focus();
    }
  }

  const scarica = () => scaricaPdf(generaPdfCredenziali(credenziali), nomeFilePdf(credenziali.codiceAzienda));
  return (
    <section
      ref={riquadro}
      className="riquadro"
      role="alertdialog"
      aria-modal="true"
      aria-labelledby="titolo-credenziali"
      aria-describedby="avviso-credenziali"
      onKeyDown={tastiera}
    >
      <h2 id="titolo-credenziali" tabIndex={-1} ref={titolo}>Credenziali del primo accesso</h2>
      <p id="avviso-credenziali" className="messaggio attenzione">
        Attenzione: la password temporanea si vede solo ora e non può essere riletta. {scaricato ? "Il PDF è stato scaricato." : "Scarica il PDF prima di chiudere."} Consegna il file alla Direzione e poi distruggilo. Il tasto Esc chiude il riquadro e dimentica la password.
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
