// Passo di conferma di un'azione sull'account (UI-PR-02): spiega le conseguenze, chiede il motivo quando serve e
// non invia nulla finche l'utente non preme il pulsante di conferma. Pulsanti disabilitati durante l'invio.
import { useEffect, useId, useRef, useState } from "react";
import { Nota, Selezione } from "../componenti/moduli";
import { AVVISO_NOTA } from "./testi";

interface Props {
  titolo: string;
  conseguenze: string[];
  /** Elenco dei motivi: se presente, il motivo e obbligatorio. */
  motivi?: { valore: string; testo: string }[];
  conNota?: boolean;
  /** Dichiarazione da spuntare (es. identita verificata): obbligatoria. */
  dichiarazione?: string;
  etichettaConferma: string;
  pericolo?: boolean;
  invio: boolean;
  suConferma: (v: { motivo: string; nota: string; dichiarato: boolean }) => void;
  suAnnulla: () => void;
}

export default function Conferma(p: Props) {
  const id = useId();
  const titolo = useRef<HTMLHeadingElement>(null);
  const [motivo, setMotivo] = useState("");
  const [nota, setNota] = useState("");
  const [dichiarato, setDichiarato] = useState(false);
  useEffect(() => titolo.current?.focus(), []);
  const pronto = (!p.motivi || motivo !== "") && (!p.dichiarazione || dichiarato);
  return (
    <div className="conferma" role="group" aria-labelledby={`${id}-titolo`}>
      <h3 id={`${id}-titolo`} tabIndex={-1} ref={titolo}>{p.titolo}</h3>
      <p>Cosa succede:</p>
      <ul>{p.conseguenze.map((c) => <li key={c}>{c}</li>)}</ul>
      {p.motivi && <Selezione id={`${id}-motivo`} etichetta="Motivo" valore={motivo} suCambio={setMotivo} vuota="Scegli un motivo" opzioni={p.motivi} />}
      {p.conNota && <Nota id={`${id}-nota`} etichetta="Nota" valore={nota} suCambio={setNota} aiuto={AVVISO_NOTA} />}
      {p.dichiarazione && (
        <label className="opzione">
          <input type="checkbox" checked={dichiarato} onChange={(e) => setDichiarato(e.target.checked)} />
          {p.dichiarazione}
        </label>
      )}
      <div className="azioni">
        <button type="button" className={p.pericolo ? "pericolo" : "primaria"} disabled={p.invio || !pronto} onClick={() => p.suConferma({ motivo, nota: nota.trim(), dichiarato })}>
          {p.invio ? "Operazione in corso…" : p.etichettaConferma}
        </button>
        <button type="button" disabled={p.invio} onClick={p.suAnnulla}>Annulla</button>
      </div>
    </div>
  );
}
