// Campo con label, aiuto ed errore collegati (mai placeholder al posto della label), per i moduli delle richieste.
import type { ReactNode } from "react";

export function CampoR(props: {
  id: string; etichetta: string; valore: string; suCambio(v: string): void; errore?: string | undefined; aiuto?: string;
  tipo?: "text" | "date" | "datetime-local" | "number"; min?: string; max?: string; facoltativo?: boolean; numerico?: boolean; dimensione?: number;
}) {
  const aiutoId = props.aiuto ? `${props.id}-aiuto` : undefined;
  const erroreId = props.errore ? `${props.id}-errore` : undefined;
  const descr = [aiutoId, erroreId].filter(Boolean).join(" ");
  return (
    <div className="campo">
      <label htmlFor={props.id}>{props.etichetta}{props.facoltativo ? " (facoltativo)" : ""}</label>
      <input
        id={props.id} type={props.tipo ?? "text"} autoComplete="off" value={props.valore}
        {...(props.min ? { min: props.min } : {})} {...(props.max ? { max: props.max } : {})}
        {...(props.numerico ? { inputMode: "numeric" as const } : {})}
        {...(props.dimensione ? { size: props.dimensione } : {})}
        {...(descr ? { "aria-describedby": descr } : {})}
        {...(props.errore ? { "aria-invalid": true } : {})}
        onChange={(e) => props.suCambio(e.target.value)}
      />
      {props.aiuto && <p id={aiutoId} className="aiuto">{props.aiuto}</p>}
      {props.errore && <p id={erroreId} className="messaggio errore">Errore: {props.errore}</p>}
    </div>
  );
}

export function ErroreCampo({ id, testo }: { id: string; testo: string | undefined }): ReactNode {
  return testo ? <p id={id} className="messaggio errore">Errore: {testo}</p> : null;
}
