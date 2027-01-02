// Dettaglio di una visita dal calendario (UI-VIS-01, UI-VIS-09): dati di adesso, problemi aperti, storia e i due comandi
// gia esistenti, «Modifica» (con anteprima) e «Annulla la visita», piu ritardo, sostituzione e riorganizzazione del giro
// (ondata 6 di M07). Nessuna scorciatoia: passano dalle stesse regole.
import { useCallback, useEffect, useId, useRef, useState } from "react";
import { leggiCentro, type Avviso } from "../avvisi/api";
import { dettaglio } from "../avvisi/testi";
import { Messaggio } from "../componenti/moduli";
import type { Nomi } from "../conflitti/api";
import { testoCausa } from "../conflitti/testi";
import Annulla from "../richieste/Annulla";
import type { ContestoRichieste } from "../richieste/contesto";
import Modifica from "../richieste/Modifica";
import { oraSede, ritardoPrevisto } from "../richieste/pianModello";
import { testoPriorita } from "../richieste/testi";
import { scenariPronti } from "../scenari/api";
import Scenari from "../scenari/Scenari";
import { ESITO_RITARDO } from "../scenari/testi";
import { quandoSede } from "../trasferimenti/ora";
import { chiediRecupero, leggiStoria, leggiVisita, type Evento, type VisitaDettaglio } from "./api";
import type { ContestoHub, Vai } from "./contesto";
import Consegne from "./Consegne";
import Giro from "./Giro";
import Note from "./Note";
import Orari from "./Orari";
import Riapri from "./Riapri";
import Ritardo from "./Ritardo";
import Sostituisci from "./Sostituisci";
import Storia from "./Storia";
import { AZIONE_ESECUZIONE, chiusa, MOTIVI_ESECUZIONE, SENZA_PAZIENTE, statoVisita, testoErroreHub, testoFattibilita, testoMotivo } from "./testi";

type Pannello = "modifica" | "annulla" | "ritardo" | "sostituisci" | "riorganizza" | "pronti" | "orari" | "riapri";

/** Con la rete la registrazione arriva subito: oltre due minuti vuol dire che era rimasta sul telefono. */
const arrivataDopo = (e: { occurred_at: string; received_at: string }) => Date.parse(e.received_at) - Date.parse(e.occurred_at) > 120_000;

const treOrari = (o: VisitaDettaglio["execution_changes"][number]["before"], fuso: string) =>
  `Arrivo ${quandoSede(o.arrived_at, fuso)}; inizio ${quandoSede(o.started_at, fuso)}; ${o.ended_at ? `fine ${quandoSede(o.ended_at, fuso)}` : "senza fine"}`;

export default function DettaglioVisita({ ctx, id, nomi, bozza, vai, suChiudi, suCambiata, suLetta, suInvio }: {
  ctx: ContestoHub; id: string; nomi: Nomi; /** Apre subito la modifica e riprende questa bozza. */ bozza?: string | undefined; vai: Vai;
  suChiudi(): void; suCambiata(): void; suLetta?(inizio: string): void; suInvio?(attivo: boolean): void;
}) {
  const { client, tenantId, siteId, fuso, fallimento } = ctx;
  const uid = useId();
  const [v, setV] = useState<VisitaDettaglio | null>(null);
  const [errore, setErrore] = useState<string | undefined>();
  const [fatto, setFatto] = useState<string | undefined>();
  const [carico, setCarico] = useState(true);
  const [eventi, setEventi] = useState<Evento[]>([]);
  const [etichette, setEtichette] = useState<Record<string, string>>({});
  const [seguente, setSeguente] = useState<string | null>(null);
  const [errStoria, setErrStoria] = useState<string | undefined>();
  const [leggoStoria, setLeggoStoria] = useState(true);
  const [pannello, setPannello] = useState<{ t: Pannello; n: number; bozza?: string | undefined } | null>(bozza ? { t: "modifica", n: 0, bozza } : null);
  const [inInvio, setStatoInvio] = useState(false);
  const setInInvio = (x: boolean) => { setStatoInvio(x); suInvio?.(x); };
  const [lettura, setLettura] = useState(0);
  /** Una ricerca gia fatta dal server per questa visita, con proposte ancora valide. */
  const [pronti, setPronti] = useState<string | undefined>();
  /** Imprevisti segnalati dagli operatori su questa visita e non ancora gestiti (W-APP-007). */
  const [imprevisti, setImprevisti] = useState<Avviso[]>([]);
  const [errImprevisti, setErrImprevisti] = useState(false);
  const viva = useRef(true);
  const titolo = useRef<HTMLHeadingElement>(null);
  const suLettaRef = useRef(suLetta);
  suLettaRef.current = suLetta;
  const l = useRef(ctx);
  l.current = ctx;
  useEffect(() => { viva.current = true; return () => { viva.current = false; }; }, []);
  const letta = v !== null;
  useEffect(() => { if (letta && !bozza) titolo.current?.focus(); }, [letta, bozza]);

  const storia = useCallback(async (cursore?: string, segnale?: AbortSignal) => {
    setLeggoStoria(true);
    const e = await leggiStoria(l.current, id, cursore, segnale);
    if (!viva.current || segnale?.aborted) return;
    setLeggoStoria(false);
    if (e.tipo !== "ok") return setErrStoria(l.current.fallimento(e, "La lettura della storia"));
    setErrStoria(undefined);
    setEventi((x) => (cursore ? [...x, ...e.dati.items.filter((n) => !x.some((y) => y.id === n.id))] : e.dati.items));
    setEtichette((x) => (cursore ? { ...x, ...e.dati.labels } : (e.dati.labels ?? {})));
    setSeguente(e.dati.next_cursor);
  }, [id]);
  const leggi = useCallback(async (segnale?: AbortSignal) => {
    const e = await leggiVisita(l.current, id, segnale);
    if (!viva.current || segnale?.aborted) return;
    setCarico(false);
    if (e.tipo !== "ok") {
      if (e.tipo === "problema" && (e.problema.stato === 404 || e.problema.stato === 403)) { setV(null); setEventi([]); setPannello(null); }
      return setErrore(l.current.fallimento(e, "La lettura della visita"));
    }
    setErrore(undefined);
    setV(e.dati);
    setLettura((n) => n + 1);
    // un ritardo, un'assenza o un turno finito prima: il server può aver già cercato le alternative
    const conProposte = (e.dati.delay !== null && e.dati.delay.state !== "assorbito") || e.dati.feasibility_state === "non_fattibile";
    void (conProposte ? scenariPronti(l.current, id, segnale) : Promise.resolve(undefined)).then((x) => { if (viva.current && !segnale?.aborted) setPronti(x); }).catch(() => undefined);
    suLettaRef.current?.(e.dati.agreed_start);
    void leggiCentro(l.current.client, l.current.tenantId, { stato: "aperto", categoria: "segnalazione", visita: id }, segnale).then((x) => {
      if (!viva.current || segnale?.aborted) return;
      setImprevisti(x.tipo === "ok" ? x.dati.items.filter((n) => n.code === "imprevisto_segnalato") : []);
      setErrImprevisti(x.tipo !== "ok" && !(x.tipo === "problema" && x.problema.stato === 403)); // chi non vede gli avvisi vede il resto
    }).catch(() => undefined);
    await storia(undefined, segnale);
  }, [id, storia]);
  useEffect(() => {
    const c = new AbortController();
    void leggi(c.signal).catch(() => undefined);
    return () => c.abort();
  }, [leggi]);

  function dopo(testo: string) {
    setPannello(null);
    setFatto(testo);
    titolo.current?.focus();
    suCambiata();
    void leggi();
  }
  async function recupera() {
    if (!v) return;
    setFatto(undefined);
    setInInvio(true);
    const e = await chiediRecupero(l.current, v.id);
    if (!viva.current) return;
    setInInvio(false);
    if (e.tipo !== "ok") return setErrore(fallimento(e, "La richiesta del recupero", testoErroreHub));
    suCambiata();
    vai({ t: "richiesta", id: e.dati.request_id });
  }
  const chiudiPannello = (rileggi: boolean) => { setPannello(null); titolo.current?.focus(); if (rileggi) { suCambiata(); void leggi(); } };
  const apri = (t: Pannello) => { setFatto(undefined); setPannello((x) => ({ t, n: (x?.n ?? 0) + 1 })); };
  const ctxR: ContestoRichieste = { client, tenantId, siteId, fuso, fallimento, suNegato: () => undefined };
  const vera = v?.execution;
  const viva_ = v?.confirmation_state === "confermata";
  // cominciata o chiusa sul posto: piano, squadra e orario non cambiano piu
  const cominciata = v !== null && v.execution_events.length > 0;
  const a = v?.address;
  const oraFine = v ? Date.parse(v.expected_start) + v.duration_s * 1000 : 0;
  const nuoviOrari = v?.delay && (Date.parse(v.delay.expected_start) !== Date.parse(v.expected_start) || Date.parse(v.delay.expected_end) !== oraFine) ? v.delay : undefined;
  const ritardo = v && viva_ ? ritardoPrevisto(v, fuso) : undefined;
  return (
    <section className="anteprima" aria-labelledby={`${uid}-t`}>
      <h3 id={`${uid}-t`} tabIndex={-1} ref={titolo}>{v ? `Visita del ${quandoSede(v.agreed_start, fuso)}, ${v.patient_name ?? SENZA_PAZIENTE}` : "Visita"}</h3>
      <div className="azioni sezione">
        <button type="button" disabled={inInvio} onClick={suChiudi}>Chiudi la visita</button>
        {v && <button type="button" disabled={inInvio} onClick={() => vai({ t: "richiesta", id: v.request_id })}>Apri la richiesta</button>}
        {v && <button type="button" disabled={inInvio} onClick={() => vai({ t: "paziente", id: v.patient_id })}>Apri il paziente</button>}
      </div>
      <Messaggio testo={fatto} tipo="ok" />
      <Messaggio testo={errore} />
      {carico && <p role="status">Caricamento della visita…</p>}
      {v && (
        <>
          <dl className="riepilogo">
            <div><dt>Prestazione:</dt> <dd>{v.service_name}</dd></div>
            <div><dt>Orario concordato:</dt> <dd>{oraSede(v.agreed_start, fuso)}–{oraSede(new Date(Date.parse(v.agreed_start) + v.duration_s * 1000).toISOString(), fuso)} ({Math.round(v.duration_s / 60)} min)</dd></div>
            {ritardo && <div><dt>Orario previsto:</dt> <dd>{ritardo.ora}, {ritardo.minuti} dopo il concordato: ritardo per un'urgenza, approvato col paziente</dd></div>}
            {nuoviOrari && <div><dt>Orario previsto adesso:</dt> <dd>{v.execution?.started_at ? "cominciata" : "comincerà"} alle {oraSede(nuoviOrari.expected_start, fuso)} e finirà alle {oraSede(nuoviOrari.expected_end, fuso)}. {ESITO_RITARDO[nuoviOrari.state]}</dd></div>}
            {v.delay?.return_to_site_possible && <div><dt>Prima di questa visita:</dt> <dd>la squadra ha il tempo di rientrare in sede. È un consiglio, il giro non cambia</dd></div>}
            {vera?.started_at && vera.arrived_at && <div><dt>Orari veri:</dt> <dd>arrivo {quandoSede(vera.arrived_at, fuso)}, inizio {quandoSede(vera.started_at, fuso)}{vera.ended_at ? `, fine ${quandoSede(vera.ended_at, fuso)}` : ""}{vera.corrected ? ". Corretti dall'ufficio" : ""}</dd></div>}
            <div><dt>Stato:</dt> <dd>{statoVisita(v)}{vera?.reopened_at && !chiusa(v) ? `. Riaperta il ${quandoSede(vera.reopened_at, fuso)}: la squadra deve chiuderla di nuovo dall'app` : ""}</dd></div>
            <div><dt>Fattibilità:</dt> <dd>{testoFattibilita(v)}</dd></div>
            <div><dt>Priorità:</dt> <dd>{v.priority === "urgente" ? "Urgente (!)" : testoPriorita(v.priority)}</dd></div>
            <div><dt>Operatori:</dt> <dd>{v.operators.map((o) => `${o.name}${v.assignments.some((x) => x.operator_id === o.id && x.member_role === "conducente") ? " (guida)" : ""}`).join(", ")}</dd></div>
            <div><dt>Veicolo:</dt> <dd>{v.vehicle?.code ?? "Non visibile"}</dd></div>
            {a && <div><dt>Domicilio:</dt> <dd>{a.street} {a.civic}, {a.city}{a.access_notes ? `. Per arrivare: ${a.access_notes}` : ""}</dd></div>}
            {v.cancellation && <div><dt>Annullata il:</dt> <dd>{quandoSede(v.cancellation.cancelled_at, fuso)}. Motivo: {testoMotivo(v.cancellation.reason_code)}</dd></div>}
          </dl>
          <Giro giro={v.route_block} visita={v.id} fuso={fuso} fermo={inInvio} annullata={v.cancellation !== null} suApri={(x) => vai({ t: "visita", id: x })} />
          <Consegne ctx={ctx} visita={v} fermo={inInvio || pannello !== null} suAvvisato={dopo} suInvio={setInInvio} suConflitti={() => vai({ t: "conflitti" })} />
          {v.address_changed && viva_ && !cominciata && <p className="messaggio attenzione">Attenzione: il domicilio del paziente è cambiato dopo la conferma. Questa visita vale ancora per quello di prima: per aggiornarla usa «Modifica la visita».</p>}
          {errImprevisti && <Messaggio testo="Attenzione: non si è potuto controllare se ci sono imprevisti segnalati su questa visita. Chiudi e riapri la visita." />}
          {imprevisti.length > 0 && (
            <div className="messaggio attenzione">
              <p>Attenzione: {imprevisti.length === 1 ? "un operatore ha segnalato un imprevisto" : "gli operatori hanno segnalato degli imprevisti"}. Quando te ne sei occupato, chiudilo dalla pagina «Avvisi».</p>
              <ul>{imprevisti.map((n) => <li key={n.id}>{dettaglio({ ...n, visits: [] })}, il {quandoSede(n.report?.occurred_at ?? n.last_at, fuso)}{n.report?.note ? `. Nota: ${n.report.note}` : ""}</li>)}</ul>
            </div>
          )}
          {v.open_conflicts > 0 && !chiusa(v) && (
            <div className="messaggio attenzione">
              <p>Attenzione: {v.open_conflicts === 1 ? "c'è un problema aperto" : `ci sono ${v.open_conflicts} problemi aperti`} su questa visita{v.feasibility_reasons.length ? `: ${v.feasibility_reasons.map(testoCausa).join(", ")}` : ""}.</p>
              <button type="button" onClick={() => vai({ t: "conflitti" })}>Vedi le visite con problemi</button>
            </div>
          )}
          {v.execution_events.length > 0 && (
            <div className="scorrevole" role="region" aria-label="Che cosa è successo sul posto" tabIndex={0}>
              <table>
                <caption>Che cosa è successo sul posto, registrato dagli operatori con l'app. L'orario concordato resta quello di prima.</caption>
                <thead><tr><th scope="col">Che cosa</th><th scope="col">Quando</th><th scope="col">Chi l'ha registrato</th><th scope="col">Motivo e nota</th></tr></thead>
                <tbody>{v.execution_events.map((e) => (
                  <tr key={e.id}><th scope="row">{AZIONE_ESECUZIONE[e.event_type]}{e.invalidated ? " (non vale più: visita riaperta)" : ""}</th><td>{quandoSede(e.occurred_at, fuso)}{arrivataDopo(e) ? ` (senza rete, arrivato il ${quandoSede(e.received_at, fuso)})` : ""}</td><td>{e.operator_name}</td><td>{e.reason_code ? MOTIVI_ESECUZIONE[e.reason_code] : "Nessuno"}{e.note ? `. ${e.note}` : ""}</td></tr>
                ))}</tbody>
              </table>
            </div>
          )}
          {v.execution_changes.length > 0 && (
            <div className="scorrevole" role="region" aria-label="Orari cambiati dall'ufficio" tabIndex={0}>
              <table>
                <caption>Orari cambiati dall'ufficio dopo la chiusura, dal più recente.</caption>
                <thead><tr><th scope="col">Quando</th><th scope="col">Che cosa</th><th scope="col">Prima</th><th scope="col">Dopo</th><th scope="col">Motivo e nota</th><th scope="col">Chi</th></tr></thead>
                <tbody>{v.execution_changes.map((c) => (
                  <tr key={`${c.kind}-${c.changed_at}`}><th scope="row">{quandoSede(c.changed_at, fuso)}</th><td>{c.kind === "rettifica" ? "Orari corretti" : "Visita riaperta"}</td><td>{treOrari(c.before, fuso)}</td><td>{treOrari(c.after, fuso)}</td><td>{testoMotivo(c.reason_code)}{c.note ? `. ${c.note}` : ""}</td><td>{c.changed_by_name}</td></tr>
                ))}</tbody>
              </table>
            </div>
          )}
          {viva_ && v.execution_state === "completata" && !pannello && (
            <div className="azioni sezione">
              <button type="button" onClick={() => apri("orari")}>Correggi gli orari veri</button>
              <button type="button" onClick={() => apri("riapri")}>Riapri la visita</button>
            </div>
          )}
          {viva_ && pannello?.t === "orari" && <Orari key={pannello.n} ctx={ctx} visita={v} suInvio={setInInvio} suFatto={dopo} suChiudi={chiudiPannello} />}
          {viva_ && pannello?.t === "riapri" && <Riapri key={pannello.n} ctx={ctx} visita={v} suInvio={setInInvio} suFatto={dopo} suChiudi={chiudiPannello} />}
          {(v.execution_state === "non_eseguita" || v.execution_state === "interrotta") && (
            <p className="messaggio attenzione">Attenzione: questa visita {v.execution_state === "interrotta" ? "è stata interrotta" : "non è stata eseguita"}. Niente si riprogramma da solo{v.recovery ? "" : `: senti il paziente e, se serve, ${v.recoverable ? "chiedi il recupero in giornata" : "crea una nuova richiesta"}`}.</p>
          )}
          {v.recoverable && (
            <div className="azioni sezione"><button type="button" className="primaria" disabled={inInvio} onClick={() => void recupera()}>{inInvio ? "Richiesta in corso…" : "Recupera in giornata"}</button></div>
          )}
          {v.recovery && (
            <div className="messaggio">
              <p>{v.recovery.visit_id ? "Il recupero in giornata è confermato." : "Recupero in giornata chiesto: va ancora cercato un orario e sentito il paziente."}</p>
              <button type="button" onClick={() => vai(v.recovery!.visit_id ? { t: "visita", id: v.recovery!.visit_id } : { t: "richiesta", id: v.request_id })}>{v.recovery.visit_id ? "Apri la visita di recupero" : "Cerca un orario"}</button>
            </div>
          )}
          {v.recovers_visit_id && (
            <p>Questa visita ne recupera una non eseguita. <button type="button" className="collegamento" onClick={() => vai({ t: "visita", id: v.recovers_visit_id! })}>Apri quella di prima</button></p>
          )}
          {cominciata && !chiusa(v) && <p>La visita è già cominciata: orario, squadra e veicolo non si possono più cambiare. Puoi cambiare le note e dire quando finirà.</p>}
          {viva_ && !cominciata && !v.changeable && <p>L'ora d'inizio è passata: orario, squadra e veicolo non si possono più cambiare. {v.cancellable ? "La squadra è ancora ferma: puoi annullare la visita." : "Se la squadra è in ritardo, segnalalo."}</p>}
          {pronti && !pannello && !chiusa(v) && (
            <div className="messaggio attenzione">
              <p>Attenzione: {v.delay !== null && v.delay.state !== "assorbito" ? "questa visita è in ritardo" : "questa visita non si può più fare così"} e ci sono già proposte per riorganizzare il giro. Niente cambia finché non ne confermi una.</p>
              <button type="button" onClick={() => apri("pronti")}>Vedi le proposte</button>
            </div>
          )}
          {viva_ && !cominciata && !pannello && (
            <div className="azioni sezione">
              {v.changeable && <button type="button" onClick={() => apri("modifica")}>Modifica la visita</button>}
              <button type="button" onClick={() => apri("ritardo")}>Segnala un ritardo</button>
              {v.changeable && <button type="button" onClick={() => apri("sostituisci")}>Sostituisci una persona</button>}
              {v.feasibility_state !== "fattibile" && <button type="button" onClick={() => apri("riorganizza")}>Riorganizza il giro</button>}
              {v.cancellable && <button type="button" className="pericolo" onClick={() => apri("annulla")}>Annulla la visita</button>}
            </div>
          )}
          {viva_ && cominciata && !chiusa(v) && !pannello && (
            <div className="azioni sezione"><button type="button" onClick={() => apri("ritardo")}>{v.execution?.started_at ? "Cambia la fine prevista" : "Segnala un ritardo"}</button></div>
          )}
          {viva_ && pannello?.t === "modifica" && (
            <Modifica key={pannello.n} ctx={ctxR} bersaglio={{ visitId: v.id }} versione={v.version} riprendi={pannello.bozza} etichetta={quandoSede(v.agreed_start, fuso)} nomi={nomi} suInvio={setInInvio}
              suConfermata={(e) => dopo(`Fatto: visita modificata (revisione n. ${e.revision_no} del calendario).`)} suChiudi={chiudiPannello} />
          )}
          {viva_ && pannello?.t === "annulla" && (
            <Annulla key={pannello.n} ctx={ctxR} requestId={v.request_id} bersaglio={{ visita: v.id, versione: v.version }} etichetta={quandoSede(v.agreed_start, fuso)} suInvio={setInInvio}
              suFatto={() => dopo("Fatto: visita annullata. Operatori e veicolo sono di nuovo liberi, o lo saranno appena rientrano in sede.")} suChiudi={chiudiPannello} />
          )}
          {viva_ && pannello?.t === "ritardo" && (
            <Ritardo key={pannello.n} ctx={ctx} visita={v} suInvio={setInInvio} suSegnalato={() => { suCambiata(); void leggi(); }} suFatto={dopo} suChiudi={chiudiPannello} />
          )}
          {viva_ && pannello?.t === "sostituisci" && <Sostituisci key={pannello.n} ctx={ctx} visita={v} nomi={nomi} suInvio={setInInvio} suFatto={dopo} suChiudi={chiudiPannello} />}
          {viva_ && pannello?.t === "riorganizza" && (
            <Scenari key={pannello.n} ctx={ctx} avvio={{ t: "cerca", corpo: { visit_ids: [v.id] } }} titolo="Riorganizzare il giro di questa visita" suInvio={setInInvio} suConfermato={dopo} suChiudi={chiudiPannello} />
          )}
          {viva_ && pannello?.t === "pronti" && pronti && (
            <Scenari key={pannello.n} ctx={ctx} avvio={{ t: "leggi", id: pronti }} titolo={v.delay !== null && v.delay.state !== "assorbito" ? "Riorganizzare le visite dopo il ritardo" : "Riorganizzare le visite"} suInvio={setInInvio} suConfermato={dopo} suChiudi={chiudiPannello} />
          )}
          <Note ctx={ctx} visita={v.id} lettura={lettura} suSalvata={() => void storia()} />
          <h4>Storia della visita</h4>
          <Messaggio testo={errStoria} />
          {leggoStoria && eventi.length === 0 && <p role="status">Caricamento della storia…</p>}
          {!leggoStoria && !errStoria && eventi.length === 0 && <p>Nessun evento registrato.</p>}
          {eventi.length > 0 && <Storia eventi={eventi} nomi={etichette} fuso={fuso} didascalia="Che cosa è successo, dal più recente. Non si può modificare." />}
          {seguente && <button type="button" disabled={leggoStoria} onClick={() => void storia(seguente)}>{leggoStoria ? "Caricamento…" : "Mostra gli eventi precedenti"}</button>}
        </>
      )}
    </section>
  );
}
