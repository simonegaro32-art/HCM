// Registrazioni dal telefono da controllare (W-ARC-009, W-OPS-007; PER-027, PER-028, DEC-150). Chi la usa: l'Amministrativo.
// Un operatore ha registrato qualcosa senza rete e, quando è arrivata, la visita non la poteva più accettare: la visita non cambia da
// sola, la registrazione resta qui finché una persona dice se era vera. Se non ce ne sono, la sezione non compare.
import { useCallback, useEffect, useId, useRef, useState } from "react";
import type { Client } from "../api/client";
import { Messaggio } from "../componenti/moduli";
import { AZIONE_ESECUZIONE, ESECUZIONE, MOTIVI_ESECUZIONE } from "../hub/testi";
import type { Esito } from "../operatori/api";
import { quandoSede } from "../trasferimenti/ora";
import { controllaRegistrazione, registrazioniDaControllare, type Registrazione, type Registrazioni } from "./api";
import { MOTIVI_TELEFONO, testoErroreTelefono } from "./testi";

type Giudizio = "valida" | "non_valida";

export default function Telefono({ client, tenantId, siteId, fuso, fallimento, giro, suApriVisita }: {
  client: Client; tenantId: string; siteId: string; fuso: string;
  fallimento(e: Exclude<Esito<unknown>, { tipo: "ok" }>, azione: string, spiega?: typeof testoErroreTelefono): string;
  /** Cambia quando si preme «Aggiorna l'elenco». */
  giro: number;
  suApriVisita?: ((id: string) => void) | undefined;
}) {
  const uid = useId();
  const [dati, setDati] = useState<Registrazioni | null>(null);
  const [errore, setErrore] = useState<string | undefined>();
  const [fatto, setFatto] = useState<string | undefined>();
  const [scelta, setScelta] = useState<{ id: string; esito: Giudizio } | null>(null);
  const [invio, setInvio] = useState(false);
  const viva = useRef(true);
  const titolo = useRef<HTMLHeadingElement>(null);
  const fallimentoRef = useRef(fallimento);
  fallimentoRef.current = fallimento;
  useEffect(() => { viva.current = true; return () => { viva.current = false; }; }, []);

  const leggi = useCallback(async (segnale?: AbortSignal) => {
    const e = await registrazioniDaControllare(client, tenantId, siteId, segnale);
    if (!viva.current || segnale?.aborted) return;
    if (e.tipo === "ok") { setDati(e.dati); setErrore(undefined); return; }
    if (e.tipo === "problema" && e.problema.stato === 403) { setDati(null); return; } // il permesso lo dice già la pagina
    setErrore(fallimentoRef.current(e, "La lettura delle registrazioni dal telefono", testoErroreTelefono));
  }, [client, tenantId, siteId]);
  useEffect(() => {
    const c = new AbortController();
    void leggi(c.signal).catch(() => undefined);
    return () => c.abort();
  }, [leggi, giro]);

  async function conferma(r: Registrazione, esito: Giudizio) {
    if (invio) return;
    setInvio(true);
    setErrore(undefined);
    setFatto(undefined);
    const e = await controllaRegistrazione(client, tenantId, siteId, r.id, esito);
    if (!viva.current) return;
    setInvio(false);
    setScelta(null);
    if (e.tipo === "ok") setFatto(`Fatto: registrazione segnata come ${esito === "valida" ? "valida" : "non valida"}. La visita non è cambiata${esito === "valida" ? ": se serve, aprila e decidi che cosa fare" : ""}.`);
    else setErrore(fallimento(e, "Il controllo della registrazione", testoErroreTelefono));
    titolo.current?.focus();
    if (e.tipo === "ok" || (e.tipo === "problema" && (e.problema.stato === 409 || e.problema.stato === 404))) {
      const detto = e.tipo === "ok" ? undefined : fallimento(e, "Il controllo della registrazione", testoErroreTelefono);
      await leggi().catch(() => undefined);
      if (viva.current && detto) setErrore(detto);
    }
  }

  const righe = dati?.items ?? [];
  if (righe.length === 0 && !errore && !fatto) return null;
  return (
    <section className={righe.length > 0 ? "avvisi avvisi-aperti" : "avvisi"} aria-labelledby={`${uid}-t`}>
      <h3 id={`${uid}-t`} tabIndex={-1} ref={titolo}>Registrazioni dal telefono da controllare{dati && dati.open_count > 0 ? ` (${dati.open_count})` : ""}</h3>
      <Messaggio testo={fatto} tipo="ok" />
      <Messaggio testo={errore} />
      {righe.length > 0 && (
        <>
          <p>Un operatore le ha fatte senza rete e, quando sono arrivate, la visita non le poteva più accettare. La visita non è cambiata: senti l'operatore e segna com'è andata.</p>
          {dati && dati.open_count > righe.length && <p>Qui vedi le ultime {righe.length}.</p>}
          <ul>{righe.map((r) => {
            const nome = `${AZIONE_ESECUZIONE[r.action]} del ${quandoSede(r.occurred_at, fuso)}, ${r.operator_name}`;
            const aperta = scelta?.id === r.id ? scelta.esito : undefined;
            return (
              <li key={r.id} className="sezione">
                <p>
                  <strong>{AZIONE_ESECUZIONE[r.action]} registrato da {r.operator_name} per il {quandoSede(r.occurred_at, fuso)}</strong>
                  {r.reason_code ? `. ${MOTIVI_ESECUZIONE[r.reason_code]}` : ""}{r.note ? `. Nota: ${r.note}` : ""}
                </p>
                <p>Visita: {r.service_name}, concordata per il {quandoSede(r.agreed_start, fuso)}. Stato di adesso: {ESECUZIONE[r.execution_state]}.</p>
                <p>Perché è da controllare: {MOTIVI_TELEFONO[r.code]} Arrivata il {quandoSede(r.received_at, fuso)}.</p>
                {aperta ? (
                  <div className="azioni" role="group" aria-label={`Conferma: ${nome}`}>
                    <p>Segnarla come {aperta === "valida" ? "valida" : "non valida"}? Dopo non si può cambiare.</p>
                    <button type="button" className="primaria" disabled={invio} onClick={() => void conferma(r, aperta)}>{invio ? "Salvataggio in corso…" : "Conferma"}</button>
                    <button type="button" disabled={invio} onClick={() => setScelta(null)}>Torna indietro</button>
                  </div>
                ) : (
                  <div className="azioni">
                    <button type="button" disabled={invio} aria-label={`È andata così: ${nome}`} onClick={() => { setFatto(undefined); setScelta({ id: r.id, esito: "valida" }); }}>È andata così</button>
                    <button type="button" disabled={invio} aria-label={`Non è andata così: ${nome}`} onClick={() => { setFatto(undefined); setScelta({ id: r.id, esito: "non_valida" }); }}>Non è andata così</button>
                    {suApriVisita && <button type="button" disabled={invio} aria-label={`Apri la visita: ${nome}`} onClick={() => suApriVisita(r.visit_id)}>Apri la visita</button>}
                  </div>
                )}
              </li>
            );
          })}</ul>
        </>
      )}
    </section>
  );
}
