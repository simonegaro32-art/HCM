// Riaprire una visita chiusa troppo presto (W-HUB-022, CA-HUB-022-01, DEC-158). Chi lo usa: l'Amministrativo, quando la squadra e
// ancora dal paziente. La visita torna in corso: arrivo e inizio restano, la fine di prima non vale piu e si vede nella tabella.
import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { Messaggio, Nota, Selezione } from "../componenti/moduli";
import type { Problema } from "../operatori/api";
import { riapriVisita, type MotivoRiapertura, type VisitaDettaglio } from "./api";
import type { ContestoHub } from "./contesto";
import { NOTA_MASSIMA } from "./Note";
import { MOTIVI_RIAPERTURA, testoErroreHub } from "./testi";

const SERVE_NOTA = "Errore: con «Altro motivo» serve una nota.";
const spiega = (p: Problema, azione: string) => (p.code === "nota_obbligatoria" || p.campi.some((c) => c.codice === "nota_obbligatoria") ? SERVE_NOTA : testoErroreHub(p, azione));

export default function Riapri({ ctx, visita: v, suFatto, suChiudi, suInvio }: {
  ctx: ContestoHub; visita: VisitaDettaglio; suFatto(testo: string): void; suChiudi(rileggi: boolean): void; suInvio(attivo: boolean): void;
}) {
  const uid = useId();
  const revisione = useRef(v.execution?.revision ?? 0).current;
  const [motivo, setMotivo] = useState<MotivoRiapertura | "">("");
  const [nota, setNota] = useState("");
  const [errMotivo, setErrMotivo] = useState<string | undefined>();
  const [errore, setErrore] = useState<string | undefined>();
  const [invio, setInvio] = useState(false);
  const viva = useRef(true);
  const titolo = useRef<HTMLHeadingElement>(null);
  const suInvioRef = useRef(suInvio);
  suInvioRef.current = suInvio;
  useEffect(() => { viva.current = true; titolo.current?.focus(); return () => { viva.current = false; suInvioRef.current(false); }; }, []);

  async function invia(ev: FormEvent) {
    ev.preventDefault();
    if (invio) return;
    if (!motivo) {
      setErrMotivo("scegli il motivo.");
      document.getElementById(`${uid}-m`)?.focus();
      return setErrore("Errore: manca il motivo. La visita non è stata riaperta.");
    }
    if (motivo === "altro" && !nota.trim()) {
      document.getElementById(`${uid}-nota`)?.focus();
      return setErrore(SERVE_NOTA);
    }
    setErrore(undefined);
    setInvio(true);
    suInvio(true);
    const e = await riapriVisita(ctx, v.id, { observed_revision: revisione, reason_code: motivo, note: nota.trim() || null });
    suInvio(false);
    if (!viva.current) return;
    setInvio(false);
    if (e.tipo !== "ok") return setErrore(ctx.fallimento(e, "La riapertura della visita", spiega));
    suFatto("Fatto: la visita è di nuovo in corso. La squadra la chiude dall'app quando finisce.");
  }
  return (
    <section className="anteprima" aria-labelledby={`${uid}-t`}>
      <h4 id={`${uid}-t`} tabIndex={-1} ref={titolo}>Riaprire la visita</h4>
      <form className="modulo modulo-largo" noValidate aria-labelledby={`${uid}-t`} onSubmit={(ev) => void invia(ev)}>
        <p>La visita torna in corso con la stessa squadra. Arrivo e inizio restano; la fine registrata non vale più, ma si vede ancora qui. Avvisa la squadra: deve chiuderla di nuovo dall'app.</p>
        <Messaggio testo={errore} />
        <fieldset disabled={invio} className="filtri">
          <legend>Perché si riapre</legend>
          <Selezione id={`${uid}-m`} etichetta="Motivo" valore={motivo} vuota="Scegli il motivo" errore={errMotivo} opzioni={MOTIVI_RIAPERTURA} suCambio={(x) => { setMotivo(MOTIVI_RIAPERTURA.find((m) => m.valore === x)?.valore ?? ""); setErrMotivo(undefined); }} />
          <Nota id={`${uid}-nota`} etichetta={motivo === "altro" ? "Nota" : "Nota (facoltativa)"} valore={nota} suCambio={setNota} max={NOTA_MASSIMA} aiuto="Non scrivere informazioni sulla salute." />
        </fieldset>
        <div className="azioni sezione">
          <button type="submit" className="primaria" disabled={invio}>{invio ? "Riapertura in corso…" : "Riapri la visita"}</button>
          <button type="button" disabled={invio} onClick={() => suChiudi(errore !== undefined)}>Chiudi senza riaprire</button>
        </div>
      </form>
    </section>
  );
}
