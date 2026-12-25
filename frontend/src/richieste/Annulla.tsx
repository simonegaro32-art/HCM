// Annullamento di una visita confermata o di un'occorrenza in attesa (W-HUB-008, UI-VIS-06). Chi la usa: l'Amministrativo
// alla scrivania, spesso al telefono. Azione primaria: «Conferma l'annullamento», dopo aver letto che cosa succede e scelto
// il motivo. E definitivo: nessun ripristino e nessuna nuova ricerca parte da qui.
import { useEffect, useId, useRef, useState } from "react";
import { Messaggio, Selezione } from "../componenti/moduli";
import type { ContestoRichieste } from "./contesto";
import { annullaOccorrenza, annullaVisita, type EsitoAnnulla, type MotivoAnnulla } from "./varApi";
import { MOTIVI_ANNULLA, testoErroreVar, TESTO_INCERTO, TESTO_FORSE_FATTO, dopoSilenzio } from "./varTesti";

export type BersaglioAnnulla = { visita: string; versione: number } | { occorrenza: string; versione: number };

export default function Annulla({ ctx, requestId, bersaglio, etichetta, suFatto, suChiudi, suInvio }: {
  ctx: ContestoRichieste; requestId: string; bersaglio: BersaglioAnnulla; etichetta: string;
  suFatto(e: EsitoAnnulla): void; /** `rileggi`: i dati potrebbero essere cambiati. */ suChiudi(rileggi: boolean): void; suInvio?(attivo: boolean): void;
}) {
  const { client, tenantId, siteId, fallimento } = ctx;
  const uid = useId();
  const visita = "visita" in bersaglio;
  const [motivo, setMotivo] = useState<MotivoAnnulla | "">("");
  const [errMotivo, setErrMotivo] = useState<string | undefined>();
  const [errore, setErrore] = useState<string | undefined>();
  const [invio, setInvio] = useState(false);
  const [rileggere, setRileggere] = useState(false);
  const silenzio = useRef(false); // un invio e rimasto senza risposta
  const viva = useRef(true);
  const inCorso = useRef(false);
  const titolo = useRef<HTMLHeadingElement>(null);
  const suInvioRef = useRef(suInvio);
  suInvioRef.current = suInvio;
  useEffect(() => { viva.current = true; titolo.current?.focus(); return () => { viva.current = false; suInvioRef.current?.(false); }; }, []);

  async function conferma() {
    if (inCorso.current) return;
    if (!motivo) {
      setErrMotivo("Scegli il motivo.");
      document.getElementById(`${uid}-m`)?.focus();
      return;
    }
    inCorso.current = true;
    setInvio(true);
    suInvio?.(true);
    setErrore(undefined);
    const e = "visita" in bersaglio
      ? await annullaVisita(client, tenantId, siteId, bersaglio.visita, bersaglio.versione, motivo)
      : await annullaOccorrenza(client, tenantId, siteId, requestId, bersaglio.occorrenza, bersaglio.versione, motivo);
    inCorso.current = false;
    suInvio?.(false);
    if (e.tipo === "ok") { suFatto(e.dati); return; }
    if (!viva.current) return;
    setInvio(false);
    setRileggere(true);
    const testo = e.tipo === "rete" ? TESTO_INCERTO : fallimento(e, "L'annullamento");
    setErrore(e.tipo !== "problema" ? testo : silenzio.current && dopoSilenzio(e.problema) ? TESTO_FORSE_FATTO : testoErroreVar(e.problema, "L'annullamento"));
    if (e.tipo === "rete") silenzio.current = true;
  }

  return (
    <section className="anteprima" aria-labelledby={`${uid}-t`}>
      <h5 id={`${uid}-t`} tabIndex={-1} ref={titolo}>Annulla {visita ? "la visita" : "l'occorrenza"} del {etichetta}</h5>
      <p className="messaggio attenzione">Attenzione: l'annullamento è definitivo. {visita ? "Operatori e veicolo tornano liberi in quell'orario; il paziente va avvisato da te." : "Questa data non sarà più pianificata."}</p>
      <p>Le altre occorrenze della richiesta non cambiano e nessuna nuova ricerca parte da sola.</p>
      <Messaggio testo={errore} />
      <form className="modulo" noValidate onSubmit={(ev) => { ev.preventDefault(); void conferma(); }}>
        <fieldset disabled={invio}>
          <legend>Perché si annulla</legend>
          <Selezione id={`${uid}-m`} etichetta="Motivo dell'annullamento" valore={motivo} vuota="Scegli il motivo" errore={errMotivo} opzioni={MOTIVI_ANNULLA} suCambio={(v) => { setMotivo(MOTIVI_ANNULLA.find((x) => x.valore === v)?.valore ?? ""); setErrMotivo(undefined); }} />
        </fieldset>
        <div className="azioni">
          <button type="submit" className="pericolo" disabled={invio}>{invio ? "Annullamento in corso…" : `Conferma l'annullamento ${visita ? "della visita" : "dell'occorrenza"}`}</button>
          <button type="button" disabled={invio} onClick={() => suChiudi(rileggere)}>Chiudi senza annullare</button>
        </div>
      </form>
    </section>
  );
}
