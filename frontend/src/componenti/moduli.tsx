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
        required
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
