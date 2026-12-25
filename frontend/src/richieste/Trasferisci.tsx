// Trasferimento di una richiesta a un'altra sede della stessa azienda (W-HUB-032, UI-REQ-09). La richiesta passa subito
// alla destinazione, che la pianifica dopo averla presa in carico; da questa sede non si vede piu. Solo richieste senza
// visite confermate (lo decide il server). Le sedi in elenco sono quelle nell'ambito di chi lavora.
import { useEffect, useId, useRef, useState } from "react";
import { Messaggio, Selezione } from "../componenti/moduli";
import { elencoSediAzienda } from "../sedi/api";
import type { ContestoRichieste } from "./contesto";
import { trasferisciRichiesta, type MotivoTrasferimento } from "./varApi";
import { MOTIVI_TRASFERISCI, testoComando, TESTO_INCERTO } from "./varTesti";

export default function Trasferisci({ ctx, requestId, versione, suFatto, suChiudi, suInvio }: {
  ctx: ContestoRichieste; requestId: string; versione: number; suFatto(nomeSede: string): void; suChiudi(rileggi: boolean): void; suInvio(attivo: boolean): void;
}) {
  const { client, tenantId, siteId, fuso, fallimento } = ctx;
  const uid = useId();
  const [sedi, setSedi] = useState<{ id: string; name: string; code: string }[] | "carico" | "errore">("carico");
  const [sede, setSede] = useState("");
  const [motivo, setMotivo] = useState<MotivoTrasferimento | "">("");
  const [errori, setErrori] = useState<{ sede?: string; motivo?: string }>({});
  const [errore, setErrore] = useState<string | undefined>();
  const [invio, setInvio] = useState(false);
  const [rileggere, setRileggere] = useState(false);
  const silenzio = useRef(false); // un invio e rimasto senza risposta
  const viva = useRef(true);
  const inCorso = useRef(false);
  const titolo = useRef<HTMLHeadingElement>(null);
  const suInvioRef = useRef(suInvio);
  suInvioRef.current = suInvio;
  useEffect(() => { viva.current = true; titolo.current?.focus(); return () => { viva.current = false; suInvioRef.current(false); }; }, []);
  useEffect(() => {
    const c = new AbortController();
    void elencoSediAzienda(client, tenantId, c.signal).then((e) => {
      if (c.signal.aborted) return;
      setSedi(e.tipo === "ok" ? e.dati.items.filter((s) => s.id !== siteId && s.timezone === fuso) : "errore");
    }, () => undefined);
    return () => c.abort();
  }, [client, tenantId, siteId, fuso]);

  async function conferma() {
    if (inCorso.current) return;
    if (!sede || !motivo) {
      setErrori({ ...(sede ? {} : { sede: "Scegli la sede." }), ...(motivo ? {} : { motivo: "Scegli il motivo." }) });
      document.getElementById(`${uid}-${sede ? "m" : "s"}`)?.focus();
      return;
    }
    inCorso.current = true;
    setInvio(true);
    suInvio(true);
    setErrore(undefined);
    const e = await trasferisciRichiesta(client, tenantId, siteId, requestId, versione, sede, motivo);
    inCorso.current = false;
    suInvio(false);
    if (!viva.current) return;
    setInvio(false);
    if (e.tipo === "ok") { suFatto(Array.isArray(sedi) ? (sedi.find((s) => s.id === sede)?.name ?? "l'altra sede") : "l'altra sede"); return; }
    setRileggere(true);
    const testo = e.tipo === "rete" ? TESTO_INCERTO : fallimento(e, "Il trasferimento");
    setErrore(e.tipo !== "problema" ? testo : testoComando(e.problema, "Il trasferimento", silenzio.current));
    if (e.tipo === "rete") silenzio.current = true;
  }

  return (
    <section className="anteprima" aria-labelledby={`${uid}-t`}>
      <h5 id={`${uid}-t`} tabIndex={-1} ref={titolo}>Trasferisci la richiesta a un'altra sede</h5>
      <p className="messaggio attenzione">Attenzione: la richiesta esce subito da questa sede e da qui non la vedrai più. L'altra sede la potrà pianificare dopo averla presa in carico e vedrà i dati del paziente.</p>
      <Messaggio testo={errore} />
      {sedi === "carico" && <p role="status">Caricamento delle sedi…</p>}
      {sedi === "errore" && <p className="messaggio attenzione" role="alert">Attenzione: l'elenco delle sedi non è disponibile. Chiudi e riprova.</p>}
      {Array.isArray(sedi) && sedi.length === 0 && <p role="status">Non ci sono altre sedi nel tuo ambito a cui trasferirla. Se serve, chiedi alla Direzione.</p>}
      <form className="modulo" noValidate onSubmit={(ev) => { ev.preventDefault(); void conferma(); }}>
        {Array.isArray(sedi) && sedi.length > 0 && (
          <fieldset disabled={invio}>
            <legend>Dove e perché</legend>
            <Selezione id={`${uid}-s`} etichetta="Sede di destinazione" valore={sede} vuota="Scegli la sede" errore={errori.sede} opzioni={sedi.map((s) => ({ valore: s.id, testo: `${s.name} (${s.code})` }))} suCambio={(v) => { setSede(v); setErrori({}); }} />
            <Selezione id={`${uid}-m`} etichetta="Motivo del trasferimento" valore={motivo} vuota="Scegli il motivo" errore={errori.motivo} opzioni={MOTIVI_TRASFERISCI} suCambio={(v) => { setMotivo(MOTIVI_TRASFERISCI.find((x) => x.valore === v)?.valore ?? ""); setErrori({}); }} />
          </fieldset>
        )}
        <div className="azioni">
          {Array.isArray(sedi) && sedi.length > 0 && <button type="submit" className="pericolo" disabled={invio}>{invio ? "Trasferimento in corso…" : "Conferma il trasferimento"}</button>}
          <button type="button" disabled={invio} onClick={() => suChiudi(rileggere)}>Chiudi senza trasferire</button>
        </div>
      </form>
    </section>
  );
}
