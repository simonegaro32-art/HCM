// Creazione di un veicolo (UI-RES-06): codice obbligatorio e targa facoltativa (DEC-74). Il veicolo nasce attivo nella
// sede attiva e ci resta. Nessun «creato» prima della risposta del server.
import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { Campo, Messaggio } from "../componenti/moduli";
import { creaVeicolo } from "./api";
import type { ContestoVeicoli } from "./contesto";
import { AIUTO_CODICE, AIUTO_TARGA, CODICE_VEICOLO, TESTO_RETE } from "./testi";

export default function Nuovo({ ctx, suTorna, suApri }: { ctx: ContestoVeicoli; suTorna(): void; suApri(id: string): void }) {
  const { client, tenantId, siteId, fallimento } = ctx;
  const uid = useId();
  const [codice, setCodice] = useState("");
  const [targa, setTarga] = useState("");
  const [invio, setInvio] = useState(false);
  const [errore, setErrore] = useState<string | undefined>();
  const viva = useRef(true);
  const titolo = useRef<HTMLHeadingElement>(null);
  useEffect(() => { viva.current = true; titolo.current?.focus(); return () => { viva.current = false; }; }, []);

  async function invia(ev: FormEvent) {
    ev.preventDefault();
    if (invio) return;
    if (!CODICE_VEICOLO.test(codice.trim())) return setErrore(`Errore: il codice non è valido. ${AIUTO_CODICE}`);
    setInvio(true);
    setErrore(undefined);
    const e = await creaVeicolo(client, tenantId, siteId, { code: codice.trim(), ...(targa.trim() ? { plate: targa.trim() } : {}) });
    if (!viva.current) return;
    setInvio(false);
    if (e.tipo !== "ok") return setErrore(e.tipo === "rete" ? TESTO_RETE("La creazione") : fallimento(e, "La creazione"));
    suApri(e.dati.id);
  }

  return (
    <form className="modulo" onSubmit={(ev) => void invia(ev)} aria-labelledby={`${uid}-t`}>
      <h3 id={`${uid}-t`} tabIndex={-1} ref={titolo}>Nuovo veicolo</h3>
      <p>Il veicolo nasce attivo nella sede attiva e resta sempre di questa sede.</p>
      <Messaggio testo={errore} />
      <Campo id={`${uid}-codice`} etichetta="Codice veicolo" valore={codice} suCambio={setCodice} aiuto={AIUTO_CODICE} />
      <div className="campo">
        <label htmlFor={`${uid}-targa`}>Targa (facoltativa)</label>
        <input id={`${uid}-targa`} type="text" maxLength={20} autoComplete="off" value={targa} aria-describedby={`${uid}-targa-aiuto`} onChange={(ev) => setTarga(ev.target.value)} />
        <p id={`${uid}-targa-aiuto`} className="aiuto">{AIUTO_TARGA}</p>
      </div>
      <div className="azioni">
        <button type="submit" className="primaria" disabled={invio}>{invio ? "Creazione in corso…" : "Crea veicolo"}</button>
        <button type="button" disabled={invio} onClick={suTorna}>Annulla</button>
      </div>
    </form>
  );
}
