// Pezzi comuni dei moduli dell'accesso e dell'account: campo con label (mai placeholder al posto della label) e messaggi
// con testo e simbolo, mai solo colore (hcm-design §3).
import type { ChangeEvent } from "react";

export function Campo(props: {
  id: string;
  etichetta: string;
  valore: string;
  suCambio: (v: string) => void;
  tipo?: "text" | "password";
  autoComplete?: string;
  aiuto?: string;
  numerico?: boolean;
  required?: boolean;
}) {
  const aiutoId = props.aiuto ? `${props.id}-aiuto` : undefined;
  return (
    <div className="campo">
      <label htmlFor={props.id}>{props.etichetta}</label>
      <input
        id={props.id}
        type={props.tipo ?? "text"}
        value={props.valore}
        autoComplete={props.autoComplete ?? "off"}
        {...(props.numerico ? { inputMode: "numeric" as const } : {})}
        {...(aiutoId ? { "aria-describedby": aiutoId } : {})}
        onChange={(e: ChangeEvent<HTMLInputElement>) => props.suCambio(e.target.value)}
        required={props.required ?? true}
      />
      {props.aiuto && <p id={aiutoId} className="aiuto">{props.aiuto}</p>}
    </div>
  );
}

/** Messaggio: «Errore:», «Attenzione:» e «Fatto:» sono il simbolo testuale insieme al colore. */
export function Messaggio({ testo, tipo }: { testo: string | undefined; tipo?: "ok" }) {
  if (!testo) return null;
  if (tipo === "ok") return <p role="status" className="messaggio ok">{testo}</p>;
  return <p role="alert" className={`messaggio ${testo.startsWith("Attenzione") ? "attenzione" : "errore"}`}>{testo}</p>;
}

export const AIUTO_PASSWORD = "Da 12 a 1024 caratteri. Evita password comuni o che contengono il tuo nome utente.";

/** Elenco a discesa con label. `vuota` aggiunge una prima voce senza valore (per i filtri). */
export function Selezione(props: {
  id: string;
  etichetta: string;
  valore: string;
  suCambio: (v: string) => void;
  opzioni: { valore: string; testo: string }[];
  vuota?: string;
  aiuto?: string;
  errore?: string | undefined;
}) {
  const aiutoId = props.aiuto ? `${props.id}-aiuto` : undefined;
  const erroreId = props.errore ? `${props.id}-errore` : undefined;
  const descr = [aiutoId, erroreId].filter(Boolean).join(" ");
  return (
    <div className="campo">
      <label htmlFor={props.id}>{props.etichetta}</label>
      <select
        id={props.id}
        value={props.valore}
        {...(descr ? { "aria-describedby": descr } : {})}
        {...(props.errore ? { "aria-invalid": true } : {})}
        onChange={(e: ChangeEvent<HTMLSelectElement>) => props.suCambio(e.target.value)}
      >
        {props.vuota !== undefined && <option value="">{props.vuota}</option>}
        {props.opzioni.map((o) => <option key={o.valore} value={o.valore}>{o.testo}</option>)}
      </select>
      {props.aiuto && <p id={aiutoId} className="aiuto">{props.aiuto}</p>}
      {props.errore && <p id={erroreId} className="messaggio errore">Errore: {props.errore}</p>}
    </div>
  );
}

/** Nota facoltativa su piu righe, con label e limite di lunghezza. */
export function Nota(props: { id: string; etichetta: string; valore: string; suCambio: (v: string) => void; aiuto?: string; max?: number }) {
  const aiutoId = props.aiuto ? `${props.id}-aiuto` : undefined;
  return (
    <div className="campo">
      <label htmlFor={props.id}>{props.etichetta}</label>
      <textarea
        id={props.id}
        rows={2}
        maxLength={props.max ?? 500}
        value={props.valore}
        {...(aiutoId ? { "aria-describedby": aiutoId } : {})}
        onChange={(e: ChangeEvent<HTMLTextAreaElement>) => props.suCambio(e.target.value)}
      />
      {props.aiuto && <p id={aiutoId} className="aiuto">{props.aiuto}</p>}
    </div>
  );
}
