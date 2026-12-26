// Note di una visita (W-HUB-019, W-HUB-020, DEC-155). Chi le usa: l'Amministrativo, anche a visita gia cominciata. Due testi
// separati: la nota interna, che resta in ufficio, e le istruzioni, che l'operatore legge sull'app anche senza rete. Ogni
// salvataggio e una versione nuova: quelle vecchie si vedono sotto e non si cancellano.
import { useCallback, useEffect, useId, useRef, useState, type FormEvent } from "react";
import { Messaggio, Nota } from "../componenti/moduli";
import type { Problema } from "../operatori/api";
import { quandoSede } from "../trasferimenti/ora";
import { leggiNote, salvaNota, type NoteVisita, type TestoNota, type TipoNota } from "./api";
import type { ContestoHub } from "./contesto";
import { testoErroreHub } from "./testi";

const TITOLO: Record<TipoNota, string> = { istruzioni: "Istruzioni per l'operatore", interna: "Nota interna dell'ufficio" };
const CHI: Record<TipoNota, string> = {
  istruzioni: "Le legge chi va dal paziente, sull'app, anche senza rete.",
  interna: "La vede solo l'ufficio. Non arriva mai all'operatore.",
};
export const NOTA_MASSIMA = 500;

const spiega = (p: Problema, azione: string) =>
  p.code === "visita_non_modificabile" ? "Errore: la visita è conclusa o annullata, questa nota non si può più cambiare. Chiudi e riapri la visita." : testoErroreHub(p, azione);

/** `lettura` cambia quando la pagina rilegge la visita: si rileggono anche le note. */
export default function Note({ ctx, visita, lettura, suSalvata }: { ctx: ContestoHub; visita: string; lettura: number; suSalvata(): void }) {
  const [note, setNote] = useState<NoteVisita | null>(null);
  const [errore, setErrore] = useState<string | undefined>();
  const viva = useRef(true);
  const l = useRef(ctx);
  l.current = ctx;
  useEffect(() => { viva.current = true; return () => { viva.current = false; }; }, []);
  const leggi = useCallback(async (s?: AbortSignal): Promise<NoteVisita | undefined> => {
    const e = await leggiNote(l.current, visita, s);
    if (!viva.current || s?.aborted) return undefined;
    if (e.tipo !== "ok") {
      setErrore(l.current.fallimento(e, "La lettura delle note"));
      return undefined;
    }
    setErrore(undefined);
    setNote(e.dati);
    return e.dati;
  }, [visita]);
  useEffect(() => {
    const c = new AbortController();
    void leggi(c.signal).catch(() => undefined);
    return () => c.abort();
  }, [leggi, lettura]);
  return (
    <>
      <h4>Note</h4>
      <Messaggio testo={errore} />
      {!note && !errore && <p role="status">Caricamento delle note…</p>}
      {note && (["istruzioni", "interna"] as const).map((t) => {
        const x = t === "interna" ? note.internal : note.instructions;
        return x && <UnaNota key={t} ctx={ctx} visita={visita} tipo={t} nota={x} suLette={(n) => { setNote(n); suSalvata(); }} suRileggi={leggi} />;
      })}
    </>
  );
}

function UnaNota({ ctx, visita, tipo, nota, suLette, suRileggi }: {
  ctx: ContestoHub; visita: string; tipo: TipoNota; nota: TestoNota; suLette(n: NoteVisita): void; suRileggi(): Promise<NoteVisita | undefined>;
}) {
  const uid = useId();
  const [aperta, setAperta] = useState(false);
  const [testo, setTesto] = useState("");
  /** La versione che si aveva davanti: quando si e cominciato a scrivere, o dopo un avviso di versione diversa. */
  const [base, setBase] = useState(0);
  const [errore, setErrore] = useState<string | undefined>();
  const [fatto, setFatto] = useState<string | undefined>();
  const [invio, setInvio] = useState(false);
  const viva = useRef(true);
  const comando = useRef<HTMLButtonElement>(null);
  const torna = useRef(false);
  useEffect(() => { viva.current = true; return () => { viva.current = false; }; }, []);
  useEffect(() => {
    if (aperta) document.getElementById(`${uid}-testo`)?.focus();
    else if (torna.current) comando.current?.focus();
    torna.current = aperta;
  }, [aperta, uid]);

  function apri() {
    setTesto(nota.body ?? "");
    setBase(nota.revision);
    setErrore(undefined);
    setFatto(undefined);
    setAperta(true);
  }
  async function salva(ev: FormEvent) {
    ev.preventDefault();
    if (invio) return;
    setInvio(true);
    setErrore(undefined);
    const e = await salvaNota(ctx, visita, { kind: tipo, body: testo.trim() || null, observed_revision: base });
    if (!viva.current) return;
    setInvio(false);
    if (e.tipo === "problema" && e.problema.code === "nota_cambiata") {
      const altra = (await suRileggi())?.[tipo === "interna" ? "internal" : "instructions"];
      if (!viva.current) return;
      if (!altra) return setErrore("Errore: un'altra persona ha salvato questa nota mentre scrivevi, e ora non riesco a leggere la sua versione. Il tuo testo è ancora nel campo: riprova fra poco.");
      setBase(altra.revision);
      setErrore("Errore: un'altra persona ha salvato questa nota mentre scrivevi. Qui sopra c'è la sua versione, il tuo testo è ancora nel campo: controlla e salva di nuovo.");
      return;
    }
    if (e.tipo !== "ok") return setErrore(ctx.fallimento(e, "Il salvataggio della nota", spiega));
    setAperta(false);
    setFatto(tipo === "istruzioni" ? "Fatto: istruzioni salvate. L'operatore le vede appena il telefono ha rete." : "Fatto: nota salvata.");
    suLette(e.dati);
  }
  const ultima = nota.history[0];
  return (
    <section className="sezione" aria-labelledby={`${uid}-t`}>
      <h5 id={`${uid}-t`}>{TITOLO[tipo]}</h5>
      <p className="aiuto">{CHI[tipo]}</p>
      <Messaggio testo={fatto} tipo="ok" />
      {nota.body ? <p className="testo-libero">{nota.body}</p> : <p>Nessun testo.</p>}
      {ultima && <p className="aiuto">{nota.body ? "Scritta" : "Tolta"} da {ultima.author_name} il {quandoSede(ultima.created_at, ctx.fuso)}.</p>}
      {aperta ? (
        <form className="modulo modulo-largo" noValidate aria-labelledby={`${uid}-t`} onSubmit={(ev) => void salva(ev)}>
          <Messaggio testo={errore} />
          <fieldset disabled={invio}>
            <legend>{TITOLO[tipo]}</legend>
            <Nota id={`${uid}-testo`} etichetta="Testo" valore={testo} suCambio={setTesto} max={NOTA_MASSIMA} aiuto={`Non scrivere informazioni sulla salute. ${testo.length} caratteri su ${NOTA_MASSIMA}. Lascia vuoto per togliere la nota.`} />
          </fieldset>
          <div className="azioni sezione">
            <button type="submit" className="primaria" disabled={invio}>{invio ? "Salvataggio in corso…" : tipo === "istruzioni" ? "Salva le istruzioni" : "Salva la nota"}</button>
            <button type="button" disabled={invio} onClick={() => setAperta(false)}>Chiudi senza salvare</button>
          </div>
        </form>
      ) : nota.editable && (
        <div className="azioni"><button type="button" ref={comando} onClick={apri}>{tipo === "istruzioni" ? "Scrivi le istruzioni" : "Scrivi la nota interna"}</button></div>
      )}
      {nota.history.length > 1 && (
        <details>
          <summary>Versioni precedenti ({nota.history.length - 1})</summary>
          <ul>{nota.history.slice(1).map((r) => <li key={r.revision}>{quandoSede(r.created_at, ctx.fuso)}, {r.author_name}: <span className="testo-libero">{r.body ?? "nota tolta"}</span></li>)}</ul>
        </details>
      )}
    </section>
  );
}
