// UI-RES-02 «Sede e trasferimenti» (W-STA-002): sede principale ed effettiva, periodi di trasferimento, trasferimento
// diretto e fine anticipata o annullamento. Il server decide permessi, sovrapposizioni e stato: nessun esito si mostra
// prima della sua risposta, ogni scrittura usa If-Match con la versione letta e le risposte di un caricamento superato
// si scartano. Orari nel fuso della sede attiva.
import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { Messaggio, Selezione } from "../componenti/moduli";
import type { OperatoreDettaglio } from "../operatori/api";
import type { ContestoOperatori } from "../operatori/contesto";
import { TESTO_RETE } from "../operatori/testi";
import { creaAssegnazione, elencoAssegnazioni, terminaAssegnazione, type Assegnazione } from "./api";
import { daOraLocale, quandoSede } from "./ora";
import { DIRETTO_NEGATO, FINE_PRIMA_INIZIO, ORA_INESISTENTE, PERIODO_INCOMPLETO, testoPeriodo, testoTrasferimento } from "./testi";

type Testo = { testo: string; ok?: boolean } | undefined;
type Periodi = Assegnazione[] | "carico" | { errore: string };
interface Anteprima { destinazione: string; da: string; a: string }

export default function SedeTrasferimenti({ ctx, op, soloLettura, ricarica }: { ctx: ContestoOperatori; op: OperatoreDettaglio; soloLettura: boolean; ricarica(): Promise<void> }) {
  const { client, tenantId, siteId, fuso, sedi, sediStato, fallimento } = ctx;
  const uid = useId();
  const [periodi, setPeriodi] = useState<Periodi>("carico");
  const [giro, setGiro] = useState(0);
  const [esito, setEsito] = useState<Testo>();
  const [conferma, setConferma] = useState<string | undefined>();
  const [invio, setInvio] = useState(false);
  const [destinazione, setDestinazione] = useState("");
  const [inizio, setInizio] = useState("");
  const [fine, setFine] = useState("");
  const [anteprima, setAnteprima] = useState<Anteprima | undefined>();
  const viva = useRef(true);
  const fallimentoRef = useRef(fallimento);
  fallimentoRef.current = fallimento;
  useEffect(() => { viva.current = true; return () => { viva.current = false; }; }, []);

  const nomeSede = (id: string) => {
    const s = sedi.find((x) => x.id === id);
    return s ? `${s.name} (${s.code})` : "un'altra sede";
  };
  const principale = nomeSede(op.main_site_id);
  const effettiva = nomeSede(op.effective_site_id);

  // Elenco dei periodi: una risposta di un'altra sede, di un altro operatore o di un giro superato non si applica mai.
  useEffect(() => {
    const c = new AbortController();
    setPeriodi("carico");
    void elencoAssegnazioni(client, tenantId, siteId, op.id, c.signal).then(
      (e) => {
        if (c.signal.aborted) return;
        if (e.tipo === "ok") return setPeriodi(e.dati.items);
        if (e.tipo === "problema" && e.problema.stato === 404 && e.problema.code !== "sede_non_disponibile") {
          return setPeriodi({ errore: "Errore: questo operatore non è più visibile da questa sede: il trasferimento è finito. Torna all'elenco." });
        }
        setPeriodi({ errore: e.tipo === "rete" ? TESTO_RETE("Il caricamento dei periodi") : fallimentoRef.current(e, "Il caricamento dei periodi", testoTrasferimento) });
      },
      () => undefined,
    );
    return () => c.abort();
  }, [client, tenantId, siteId, op.id, giro]);

  async function chiudi(a: Assegnazione) {
    if (invio) return;
    setInvio(true);
    setEsito(undefined);
    const prima = a.state === "programmata";
    const e = await terminaAssegnazione(client, tenantId, siteId, op.id, a.id, a.version);
    if (!viva.current) return;
    setInvio(false);
    setConferma(undefined);
    if (e.tipo === "ok") {
      setEsito({ testo: prima ? "Fatto: trasferimento annullato." : "Fatto: trasferimento chiuso. Da ora l'operatore torna alla sua sede principale.", ok: true });
      setGiro((n) => n + 1);
      if (!soloLettura) void ricarica();
    } else {
      setEsito({ testo: e.tipo === "rete" ? TESTO_RETE("La chiusura") : fallimento(e, "La chiusura", testoTrasferimento) });
      if (e.tipo === "problema" && [404, 409, 412, 428].includes(e.problema.stato)) setGiro((n) => n + 1);
    }
  }

  const altre = sedi.filter((s) => s.id !== siteId);
  const puoTrasferire = !soloLettura && op.status === "attivo";

  function controlla(ev: FormEvent) {
    ev.preventDefault();
    setEsito(undefined);
    const da = daOraLocale(inizio, fuso);
    const a = daOraLocale(fine, fuso);
    if (!destinazione) return setEsito({ testo: "Errore: scegli la sede di destinazione." });
    if (da.tipo === "errore" || a.tipo === "errore") {
      const inesistente = (da.tipo === "errore" && da.motivo === "inesistente") || (a.tipo === "errore" && a.motivo === "inesistente");
      return setEsito({ testo: inesistente ? ORA_INESISTENTE : PERIODO_INCOMPLETO });
    }
    if (a.istante <= da.istante) return setEsito({ testo: FINE_PRIMA_INIZIO });
    setAnteprima({ destinazione, da: da.iso, a: a.iso });
  }

  async function invia() {
    if (!anteprima || invio) return;
    setInvio(true);
    setEsito(undefined);
    const e = await creaAssegnazione(client, tenantId, siteId, op.id, { destination_site_id: anteprima.destinazione, starts_at: anteprima.da, ends_at: anteprima.a });
    if (!viva.current) return;
    setInvio(false);
    if (e.tipo === "ok") {
      setEsito({ testo: `Fatto: trasferimento registrato verso ${nomeSede(e.dati.destination_site_id)}. Se l'inizio era già passato, parte da adesso.`, ok: true });
      setAnteprima(undefined); setDestinazione(""); setInizio(""); setFine("");
      setGiro((n) => n + 1);
      void ricarica();
    } else {
      setAnteprima(undefined);
      const testo = e.tipo === "problema" && e.problema.stato === 403 ? DIRETTO_NEGATO : e.tipo === "rete" ? TESTO_RETE("Il trasferimento") : fallimento(e, "Il trasferimento", testoTrasferimento);
      setEsito({ testo });
      if (e.tipo === "problema" && [404, 409].includes(e.problema.stato)) setGiro((n) => n + 1);
    }
  }

  const stato = op.transfer === "out" ? `In trasferimento presso ${effettiva}` : op.transfer === "in" ? `Ricevuto da ${principale}` : "Nella sede principale";
  return (
    <section className="modulo" aria-labelledby={`${uid}-t`}>
      <h4 id={`${uid}-t`}>Sede e trasferimenti</h4>
      <dl className="valori">
        <div><dt>Sede principale</dt><dd>{principale}</dd></div>
        <div><dt>Sede oggi</dt><dd>{effettiva}</dd></div>
        <div><dt>Situazione</dt><dd>{stato}</dd></div>
      </dl>
      <Messaggio testo={esito?.testo} {...(esito?.ok ? { tipo: "ok" as const } : {})} />
      {periodi === "carico" && <p role="status">Caricamento dei periodi di trasferimento…</p>}
      {typeof periodi === "object" && "errore" in periodi && <Messaggio testo={periodi.errore} />}
      {Array.isArray(periodi) && periodi.length === 0 && <p role="status">Nessun trasferimento registrato per questo operatore.</p>}
      {Array.isArray(periodi) && periodi.length > 0 && (
        <table>
          <caption>Periodi di trasferimento (ora di {nomeSede(siteId)})</caption>
          <thead><tr><th scope="col">Dal</th><th scope="col">Al</th><th scope="col">Da</th><th scope="col">A</th><th scope="col">Stato</th><th scope="col">Azioni</th></tr></thead>
          <tbody>
            {periodi.map((a) => {
              const dal = quandoSede(a.starts_at, fuso);
              const chiudibile = a.state === "programmata" || a.state === "in_corso";
              return (
                <tr key={a.id}>
                  <td className="numeri">{dal}</td>
                  <td className="numeri">{quandoSede(a.ends_at, fuso)}</td>
                  <td>{nomeSede(a.origin_site_id)}</td>
                  <td>{nomeSede(a.destination_site_id)}</td>
                  <td>{testoPeriodo(a)}</td>
                  <td>
                    {chiudibile && conferma !== a.id && (
                      <button type="button" disabled={invio} onClick={() => { setEsito(undefined); setConferma(a.id); }}>
                        {a.state === "programmata" ? `Annulla il trasferimento dal ${dal}` : `Chiudi ora il trasferimento dal ${dal}`}
                      </button>
                    )}
                    {conferma === a.id && (
                      <>
                        <p className="messaggio attenzione" role="alert">
                          Attenzione: {a.state === "programmata" ? "il trasferimento non è ancora iniziato e verrà annullato" : "il trasferimento è in corso e finirà adesso: l'operatore torna alla sede principale"}. Conferma per procedere.
                        </p>
                        <div className="azioni">
                          <button type="button" className="primaria" autoFocus disabled={invio} onClick={() => void chiudi(a)}>{invio ? "Operazione in corso…" : a.state === "programmata" ? "Conferma l'annullamento" : "Conferma la chiusura"}</button>
                          <button type="button" disabled={invio} onClick={() => setConferma(undefined)}>Indietro</button>
                        </div>
                      </>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
      {soloLettura && <p>Sola lettura: l'operatore appartiene a un'altra sede. Da qui si può solo chiudere o annullare il trasferimento.</p>}
      {puoTrasferire && (
        <form onSubmit={controlla} aria-labelledby={`${uid}-d`}>
          <h5 id={`${uid}-d`}>Trasferimento diretto</h5>
          <p>Trasferisce l'operatore subito, senza richiesta, a un'altra sede della stessa azienda per un periodo con fine. Serve poter gestire gli operatori di entrambe le sedi: se non puoi, la sede di destinazione può farne richiesta. Se l'inizio è già passato, il trasferimento parte da adesso.</p>
          {sediStato === "errore" && <p className="messaggio attenzione" role="alert">Attenzione: l'elenco delle sedi non è disponibile. Ricarica la pagina.</p>}
          <Selezione id={`${uid}-dest`} etichetta="Sede di destinazione" valore={destinazione} suCambio={(v) => { setDestinazione(v); setAnteprima(undefined); }} vuota="Scegli una sede" opzioni={altre.map((s) => ({ valore: s.id, testo: `${s.name} (${s.code})` }))} />
          <div className="campo">
            <label htmlFor={`${uid}-da`}>Inizio (ora di {nomeSede(siteId)})</label>
            <input id={`${uid}-da`} type="datetime-local" value={inizio} required onChange={(ev) => { setInizio(ev.target.value); setAnteprima(undefined); }} />
          </div>
          <div className="campo">
            <label htmlFor={`${uid}-a`}>Fine (ora di {nomeSede(siteId)})</label>
            <input id={`${uid}-a`} type="datetime-local" value={fine} required onChange={(ev) => { setFine(ev.target.value); setAnteprima(undefined); }} />
          </div>
          {anteprima && (
            <p className="messaggio attenzione" role="alert">
              Attenzione: {op.last_name} {op.first_name} passerà a {nomeSede(anteprima.destinazione)} dal {quandoSede(anteprima.da, fuso)} al {quandoSede(anteprima.a, fuso)} (ora di {nomeSede(siteId)}). In quel periodo lavorerà solo là. Conferma per procedere.
            </p>
          )}
          <div className="azioni">
            {anteprima ? (
              <button type="button" className="primaria" autoFocus disabled={invio} onClick={() => void invia()}>{invio ? "Operazione in corso…" : "Conferma il trasferimento"}</button>
            ) : (
              <button type="submit" className="primaria" disabled={invio || !destinazione}>Controlla il trasferimento</button>
            )}
            {anteprima && <button type="button" disabled={invio} onClick={() => setAnteprima(undefined)}>Modifica</button>}
          </div>
        </form>
      )}
    </section>
  );
}
