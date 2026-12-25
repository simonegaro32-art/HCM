// Richieste passate fra sedi (W-HUB-032, UI-REQ-09): quelle arrivate, da prendere in carico, e quelle cedute. Nessun nome di
// paziente in questo elenco: si vede solo aprendo la richiesta arrivata.
import { useCallback, useEffect, useId, useRef, useState } from "react";
import { Messaggio, Selezione } from "../componenti/moduli";
import { quandoSede } from "../trasferimenti/ora";
import type { ContestoRichieste } from "./contesto";
import { TESTO_RETE, testoPriorita } from "./testi";
import { elencoTrasferimenti, prendiInCarico, type Trasferimento } from "./varApi";
import { testoErroreVar, TESTO_INCERTO, testoMotivoTrasferisci } from "./varTesti";

export default function Trasferimenti({ ctx, suApri, suTorna }: { ctx: ContestoRichieste; suApri(id: string, esordio?: string): void; suTorna(): void }) {
  const { client, tenantId, siteId, fuso, fallimento } = ctx;
  const uid = useId();
  const [verso, setVerso] = useState<"in" | "out">("in");
  const [righe, setRighe] = useState<Trasferimento[]>([]);
  const [seguente, setSeguente] = useState<string | null>(null);
  const [caricamento, setCaricamento] = useState<"carico" | "ok" | "errore">("carico");
  const [errore, setErrore] = useState<string | undefined>();
  const [occupato, setOccupato] = useState<string | null>(null);
  const giro = useRef(0);
  const inCorso = useRef(false);
  const viva = useRef(true);
  const titolo = useRef<HTMLHeadingElement>(null);
  const fallimentoRef = useRef(fallimento);
  fallimentoRef.current = fallimento;
  useEffect(() => { viva.current = true; titolo.current?.focus(); return () => { viva.current = false; giro.current += 1; }; }, []);

  const leggi = useCallback(async (cursore?: string) => {
    const mio = ++giro.current;
    if (!cursore) { setCaricamento("carico"); setRighe([]); setSeguente(null); }
    const e = await elencoTrasferimenti(client, tenantId, siteId, verso, cursore);
    if (mio !== giro.current) return;
    if (e.tipo === "ok") {
      setRighe((r) => (cursore ? [...r, ...e.dati.items.filter((n) => !r.some((x) => x.id === n.id))] : e.dati.items));
      setSeguente(e.dati.next_cursor);
      setCaricamento("ok");
    } else {
      setErrore(e.tipo === "rete" ? TESTO_RETE("Il caricamento dei trasferimenti") : fallimentoRef.current(e, "Il caricamento dei trasferimenti"));
      if (!cursore) setCaricamento("errore");
    }
  }, [client, tenantId, siteId, verso]);
  useEffect(() => { setErrore(undefined); void leggi(); }, [leggi]);

  async function prendi(t: Trasferimento) {
    if (inCorso.current) return;
    inCorso.current = true;
    setOccupato(t.id);
    setErrore(undefined);
    const e = await prendiInCarico(client, tenantId, siteId, t.id);
    inCorso.current = false;
    if (!viva.current) return;
    setOccupato(null);
    if (e.tipo === "ok") { suApri(t.request_id, "Fatto: richiesta presa in carico. Ora la puoi pianificare."); return; }
    const testo = e.tipo === "rete" ? TESTO_INCERTO : fallimento(e, "La presa in carico");
    await leggi();
    setErrore(e.tipo === "problema" ? testoErroreVar(e.problema, "La presa in carico") : testo);
  }

  return (
    <section aria-labelledby={`${uid}-t`}>
      <h3 id={`${uid}-t`} tabIndex={-1} ref={titolo}>Richieste passate fra sedi</h3>
      <div className="azioni sezione"><button type="button" onClick={suTorna}>Torna all'elenco</button></div>
      <form className="filtri" role="search" aria-label="Filtro dei trasferimenti" onSubmit={(e) => e.preventDefault()}>
        <fieldset disabled={occupato !== null} className="sezione"><Selezione id={`${uid}-v`} etichetta="Quali vedere" valore={verso} suCambio={(v) => setVerso(v === "out" ? "out" : "in")} opzioni={[{ valore: "in", testo: "Arrivate da altre sedi" }, { valore: "out", testo: "Cedute ad altre sedi" }]} /></fieldset>
      </form>
      <Messaggio testo={errore} />
      {caricamento === "carico" && <p role="status">Caricamento dei trasferimenti…</p>}
      {caricamento === "ok" && righe.length === 0 && <p role="status">{verso === "in" ? "Nessuna richiesta è arrivata da altre sedi." : "Nessuna richiesta è stata ceduta ad altre sedi."}</p>}
      {righe.length > 0 && (
        <table>
          <caption>{verso === "in" ? "Richieste arrivate" : "Richieste cedute"}, dalla più recente (ora della sede).</caption>
          <thead><tr><th scope="col">{verso === "in" ? "Da" : "A"}</th><th scope="col">Quando</th><th scope="col">Motivo</th><th scope="col">Stato</th>{verso === "in" && <><th scope="col">Priorità</th><th scope="col">Scadenza</th><th scope="col">Azioni</th></>}</tr></thead>
          <tbody>
            {righe.map((t) => {
              const quando = quandoSede(t.transferred_at, fuso);
              return (
                <tr key={t.id}>
                  <th scope="row">{verso === "in" ? t.from_site_name : t.to_site_name}</th>
                  <td>{quando}</td>
                  <td>{testoMotivoTrasferisci(t.reason_code)}</td>
                  <td>{t.state === "in_attesa" ? "Da prendere in carico" : `Presa in carico${t.claimed_at ? ` il ${quandoSede(t.claimed_at, fuso)}` : ""}`}</td>
                  {verso === "in" && (
                    <>
                      <td>{t.priority === null ? "Non più in questa sede" : t.priority === "urgente" ? "Urgente (!)" : testoPriorita(t.priority)}</td>
                      <td>{t.deadline ? quandoSede(t.deadline, fuso) : "Nessuna"}</td>
                      <td>{t.priority !== null && <div className="azioni">
                        {t.state === "in_attesa" && <button type="button" disabled={occupato !== null} aria-label={`Prendi in carico la richiesta arrivata il ${quando}`} onClick={() => void prendi(t)}>{occupato === t.id ? "Presa in carico…" : "Prendi in carico"}</button>}
                        <button type="button" disabled={occupato !== null} aria-label={`Apri la richiesta arrivata il ${quando}`} onClick={() => suApri(t.request_id)}>Apri</button>
                      </div>}</td>
                    </>
                  )}
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
      {seguente && <button type="button" disabled={occupato !== null} onClick={() => void leggi(seguente)}>Mostra altri trasferimenti</button>}
    </section>
  );
}
