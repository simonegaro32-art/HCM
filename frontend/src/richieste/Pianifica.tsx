// Pianificazione di una richiesta «da pianificare» (UI-REQ-05): «Cerca slot» per occorrenza (5 slot), «Altri slot»
// (pagina successiva degli slot conservati), «Altre date» (solo indicazione: le date alternative stanno solo nella
// risposta) e «Proponi per la serie». Esiti spiegati in italiano semplice. La ricerca non cambia nulla nel calendario:
// una proposta diventa visita solo con la conferma (componente Conferma).
import { useCallback, useEffect, useRef, useState } from "react";
import { Messaggio } from "../componenti/moduli";
import { leggiNomi, type Nomi } from "../conflitti/api";
import type { Esito } from "../operatori/api";
import { FATTIBILITA, testoCausa } from "../conflitti/testi";
import { quandoSede } from "../trasferimenti/ora";
import Annulla, { type BersaglioAnnulla } from "./Annulla";
import { chiediRiesame, type Occorrenza, type RigaUscita } from "./api";
import Conferma from "./Conferma";
import type { ContestoRichieste } from "./contesto";
import Modifica from "./Modifica";
import type { EsitoModifica } from "./modApi";
import type { Bersaglio as BersaglioModifica } from "./modModello";
import { altriSlot, cercaSlot, cercaUrgente, proposteDisponibili, type Cambio, type DataAlternativa, type EsitoConferma, type Proposta, type Ricerca } from "./pianApi";
import { dataSede, giroProposto, intervallo, operatoriDellaSerie, oraSede, stessoGiro } from "./pianModello";
import { AVVISO_ALTRE_DATE, AVVISO_PROPOSTA, mancanoTurni, motiviScarto, NOTA_SERIE_NESSUNA, NOTA_SERIE_SENZA_TURNI, NOTA_URGENTE_ESAURITA, NOTA_URGENTE_RIORGANIZZA, SCADENZA, spiegaEsito, testoErrorePian, testoLivello, testoRiesame, testoScarto } from "./pianTesti";
import { dataIt, TESTO_RETE } from "./testi";
import Scenari from "../scenari/Scenari";
import Urgenza from "./Urgenza";
import type { EsitoAnnulla } from "./varApi";
import { testoMotivoAnnulla } from "./varTesti";

type Bersaglio = { tipo: "occ"; id: string; etichetta: string } | { tipo: "serie" };
interface Vista { ricerca: Ricerca; proposte: Proposta[]; next: number | null; bersaglio: Bersaglio; conAltreDate: boolean }

export interface PropsPianifica {
  ctx: ContestoRichieste;
  requestId: string;
  /** Richiesta urgente: la ricerca di una occorrenza guarda anche i giri in corso e i ritardi ammessi. */
  urgente: boolean;
  /** Sola lettura: richiesta annullata oppure arrivata da un'altra sede e non ancora presa in carico. */
  ferma: boolean;
  /** Un comando di un altro pannello della pagina e in corso: qui si aspetta. */
  bloccata: boolean;
  suInvio(attivo: boolean): void;
  /** Righe con una ricorrenza che si puo ancora cambiare: solo le loro occorrenze in attesa si spostano. */
  righe: RigaUscita[];
  suSposta(riga: RigaUscita, o: Occorrenza): void;
  /** Dopo la risposta 200 di un annullamento. */
  suAnnullata(e: EsitoAnnulla): void;
  occorrenze: Occorrenza[];
  errOccorrenze: string | undefined;
  altreOccorrenze: boolean;
  suAltreOccorrenze(): void;
  /** Dopo la risposta 200 della conferma: la richiesta e le occorrenze vanno rilette. */
  suConfermata(esito: EsitoConferma): void;
  /** Dopo la risposta 200 di una modifica o di un'assegnazione a mano. */
  suModificata(esito: EsitoModifica, visita: boolean): void;
  /** Dopo la conferma di uno scenario che fa posto a un'urgenza. */
  suRiorganizzata(testo: string): void;
  /** La proposta risulta gia confermata: rileggere richiesta e occorrenze (nessun esito da mostrare). */
  suGiaConfermata(): void;
  /** Rilegge richiesta e occorrenze (dopo un riesame). */
  suAggiorna(): void;
}

/** Stato di un'occorrenza: visita confermata con la fattibilita di adesso (distinta dalla conferma), oppure in attesa con i motivi. */
function StatoOccorrenza({ o, fuso }: { o: Occorrenza; fuso: string }) {
  if (o.planning_state === "confermata") {
    const v = o.visit;
    if (!v) return <>Confermata</>;
    return (
      <>
        Confermata{v.agreed_start ? ` per il ${quandoSede(v.agreed_start, fuso)}` : ""}
        <br />Fattibilità di adesso: {FATTIBILITA[v.feasibility_state]}{v.reason_codes.length ? ` (${v.reason_codes.map(testoCausa).join("; ")})` : ""}
        {v.address_changed && <><br />Domicilio del paziente cambiato dopo la conferma (!)</>}
      </>
    );
  }
  if (o.planning_state === "annullata") {
    const a = o.cancellation;
    return <>Annullata{a ? <> il {quandoSede(a.cancelled_at, fuso)}<br />Motivo: {testoMotivoAnnulla(a.reason_code)}</> : ""}</>;
  }
  const motivi = o.pending_reasons ?? [];
  return (
    <>
      {o.planning_state === "non_pianificabile" ? "Per ora non pianificabile" : "Da pianificare"}
      {o.last_reviewed_at && <><br />Ultimo riesame: {quandoSede(o.last_reviewed_at, fuso)}{motivi.length ? ` (${motivi.map(testoScarto).join("; ")})` : ""}</>}
    </>
  );
}

/** A mano si cambia una visita sola, senza ritardarne altre e non in un giro gia partito. */
const aManoSiPuo = (p: Proposta) => p.changes.length === 1 && p.state === "disponibile" && !(p.urgent_impacts ?? []).length && !p.route_in_progress;

export default function Pianifica({ ctx, requestId, urgente, ferma, bloccata, suInvio, righe, suSposta, suAnnullata, occorrenze, errOccorrenze, altreOccorrenze, suAltreOccorrenze, suConfermata, suModificata, suRiorganizzata, suGiaConfermata, suAggiorna }: PropsPianifica) {
  const { client, tenantId, siteId, fuso, fallimento } = ctx;
  const [vista, setVista] = useState<Vista | null>(null);
  const [occupato, setOccupato] = useState<string | null>(null);
  const [errore, setErrore] = useState<string | undefined>();
  const [pronte, setPronte] = useState<{ id: string; etichetta: string; proposte: Proposta[] } | null>(null);
  const [avviso, setAvviso] = useState<string | undefined>();
  const [scelta, setScelta] = useState<Proposta | null>(null);
  const [invioQui, setInvioQui] = useState(false);
  const inInvio = invioQui || bloccata;
  const setInInvio = (v: boolean) => { setInvioQui(v); suInvio(v); };
  const [nomi, setNomi] = useState<Nomi>({ operatori: {}, veicoli: {} });
  const [aMano, setAMano] = useState<{ bersaglio: BersaglioModifica; da?: Cambio; domicilio?: boolean; etichetta: string; n?: number } | null>(null);
  const [annullo, setAnnullo] = useState<{ bersaglio: BersaglioAnnulla; etichetta: string; n: number } | null>(null);
  const viva = useRef(true);
  const giro = useRef(0);
  const risultato = useRef<HTMLHeadingElement>(null);
  const titoloPronte = useRef<HTMLHeadingElement>(null);
  const fallimentoRef = useRef(fallimento);
  fallimentoRef.current = fallimento;
  useEffect(() => { viva.current = true; return () => { viva.current = false; }; }, []);

  // Nomi degli operatori e codici dei veicoli (solo per mostrarli); se la lettura non riesce si mostra «operatore non in elenco».
  useEffect(() => {
    const c = new AbortController();
    void leggiNomi(client, tenantId, siteId, c.signal).then((n) => { if (!c.signal.aborted) setNomi(n); }, () => undefined);
    return () => c.abort();
  }, [client, tenantId, siteId]);

  // il focus va al titolo del risultato a ogni nuova ricerca (non con «Altri slot», che resta nella stessa ricerca)
  const idRicerca = vista?.ricerca.id;
  useEffect(() => { if (idRicerca) risultato.current?.focus(); }, [idRicerca]);

  useEffect(() => { if (pronte) titoloPronte.current?.focus(); }, [pronte]);

  const etichettaOcc = useCallback((id: string, c?: Cambio) => {
    const o = occorrenze.find((x) => x.id === id);
    if (o) return `${dataIt(o.intended_date)} (prestazione ${o.line_no})`;
    return c ? dataSede(c.proposed_start, fuso) : "data non più in elenco";
  }, [occorrenze, fuso]);

  const esito = <T,>(e: Esito<T>, azione: string): e is Extract<Esito<T>, { tipo: "ok" }> => {
    if (e.tipo === "ok") return true;
    setErrore(e.tipo === "rete" ? TESTO_RETE(azione) : e.tipo === "problema" ? testoErrorePian(e.problema, azione) : fallimentoRef.current(e, azione));
    if (e.tipo === "problema" && (e.problema.code === "sede_non_disponibile" || e.problema.code === "contesto_sede_diverso")) fallimentoRef.current(e, azione);
    return false;
  };

  async function cerca(b: Bersaglio, altreDate: boolean) {
    if (occupato || inInvio) return;
    const mio = ++giro.current;
    setOccupato(b.tipo === "serie" ? "serie" : b.id);
    setErrore(undefined);
    const e = await (b.tipo === "occ" && urgente ? cercaUrgente(client, tenantId, siteId, b.id, altreDate) : cercaSlot(client, tenantId, siteId, b.tipo === "serie" ? { requestId } : { occurrenceId: b.id }, altreDate));
    if (!viva.current || mio !== giro.current) return;
    setOccupato(null);
    if (!esito(e, "La ricerca")) return;
    setScelta(null);
    setAMano(null);
    setAnnullo(null);
    setPronte(null);
    setVista({ ricerca: e.dati, proposte: e.dati.proposals, next: e.dati.next_cursor, bersaglio: b, conAltreDate: altreDate });
  }

  async function vediPronte(o: Occorrenza) {
    if (occupato || inInvio) return;
    const mio = ++giro.current;
    setOccupato(`pronte-${o.id}`);
    setErrore(undefined);
    const e = await proposteDisponibili(client, tenantId, siteId, o.id);
    if (!viva.current || mio !== giro.current) return;
    setOccupato(null);
    if (e.tipo !== "ok") { esito(e, "La lettura delle proposte"); return; }
    setScelta(null);
    setAMano(null);
    setAnnullo(null);
    setVista(null);
    setPronte({ id: o.id, etichetta: `${dataIt(o.intended_date)} (prestazione ${o.line_no})`, proposte: e.dati });
  }

  async function riesamina() {
    if (occupato || inInvio) return;
    const mio = ++giro.current;
    setOccupato("riesame");
    setErrore(undefined);
    setAvviso(undefined);
    const e = await chiediRiesame(client, tenantId, siteId, requestId);
    if (!viva.current || mio !== giro.current) return;
    setOccupato(null);
    if (e.tipo !== "ok") { esito(e, "Il riesame"); return; }
    setAvviso(testoRiesame(e.dati));
  }

  async function altri() {
    if (occupato || inInvio || !vista || vista.next === null) return;
    const mio = ++giro.current;
    setOccupato("altri");
    setErrore(undefined);
    const e = await altriSlot(client, tenantId, siteId, vista.ricerca.id, vista.next, vista.ricerca.kind === "urgente" ? 3 : 5);
    if (!viva.current || mio !== giro.current) return;
    setOccupato(null);
    if (!esito(e, "La lettura degli altri slot")) return;
    setVista((v) => v && v.ricerca.id === e.dati.id ? { ...v, proposte: [...v.proposte, ...e.dati.proposals.filter((n) => !v.proposte.some((x) => x.id === n.id))], next: e.dati.next_cursor } : v);
  }

  const aperture = useRef(0); // ogni apertura riparte da capo
  const apriAMano = (x: NonNullable<typeof aMano>) => { setScelta(null); setAnnullo(null); setAMano({ ...x, n: (aperture.current += 1) }); };
  const apriAnnullo = (bersaglio: BersaglioAnnulla, etichetta: string) => { setScelta(null); setAMano(null); setAnnullo({ bersaglio, etichetta, n: (aperture.current += 1) }); };

  const aggiornaInLista = (p: Proposta) => {
    setVista((v) => v && { ...v, proposte: v.proposte.map((x) => (x.id === p.id ? p : x)) });
    setPronte((v) => v && { ...v, proposte: v.proposte.map((x) => (x.id === p.id ? p : x)) });
    setScelta((s) => (s && s.id === p.id ? p : s));
  };

  const bersaglioTesto = vista ? (vista.bersaglio.tipo === "serie" ? "tutta la serie" : `l'occorrenza del ${vista.bersaglio.etichetta}`) : "";
  const conSlot = !!vista && vista.proposte.length > 0;
  const spiegazione = vista ? (vista.bersaglio.tipo === "serie" && !conSlot && ["SEARCH_EXHAUSTED_SUBDOMAIN", "INFEASIBLE_PROVEN"].includes(vista.ricerca.result_class) ? NOTA_SERIE_NESSUNA : vista.ricerca.kind === "urgente" && !conSlot && vista.ricerca.reorganization_search_id ? NOTA_URGENTE_RIORGANIZZA : vista.ricerca.kind === "urgente" && !conSlot && vista.ricerca.result_class === "SEARCH_EXHAUSTED_SUBDOMAIN" ? NOTA_URGENTE_ESAURITA : vista.bersaglio.tipo === "serie" && !conSlot && vista.ricerca.result_class === "DATA_UNAVAILABLE" && mancanoTurni(vista.ricerca.diagnostic_codes) ? NOTA_SERIE_SENZA_TURNI : spiegaEsito(vista.ricerca.result_class, conSlot, false, Object.fromEntries(vista.ricerca.diagnostic_codes.map((c) => [c, 1])))) : undefined;
  const senzaTurni = (vista?.ricerca.uncovered ?? []).filter((u) => u.result_class === "DATA_UNAVAILABLE" && mancanoTurni(Object.keys(u.codes)));
  const scoperte = (vista?.ricerca.uncovered ?? []).filter((u) => !senzaTurni.includes(u));
  const alternative: DataAlternativa[] = vista?.ricerca.alternative_dates ?? [];

  const fermo = occupato !== null || inInvio;
  const inAttesa = !ferma && (occorrenze.length === 0 || altreOccorrenze || occorrenze.some((o) => o.planning_state !== "confermata" && o.planning_state !== "annullata"));

  return (
    <>
      <h4>{ferma ? "Occorrenze" : inAttesa ? "Occorrenze da pianificare" : "Occorrenze pianificate"}</h4>
      {!ferma && <p className="aiuto">La ricerca propone degli orari ma non cambia nulla nel calendario: una visita nasce solo dopo la conferma, con la verifica col paziente.</p>}
      {!ferma && urgente && <p className="aiuto">La richiesta è urgente: «Cerca slot» guarda prima le squadre già in giro, anche ritardando di poco chi viene dopo, poi quelle in sede.</p>}
      <Messaggio testo={errOccorrenze} />
      {occorrenze.length === 0 && !errOccorrenze && <p role="status">Nessuna occorrenza da mostrare.</p>}
      {occorrenze.length > 0 && (
        <>
          <div className="azioni sezione">
            {inAttesa && <button type="button" disabled={occupato !== null || inInvio} onClick={() => void cerca({ tipo: "serie" }, false)}>{occupato === "serie" ? "Ricerca in corso…" : "Proponi per la serie"}</button>}
            {inAttesa && <button type="button" disabled={occupato !== null || inInvio} onClick={() => void riesamina()}>{occupato === "riesame" ? "Invio in corso…" : "Riesamina"}</button>}
            <button type="button" disabled={occupato !== null || inInvio} onClick={() => { setAnnullo(null); suAggiorna(); }}>Aggiorna le occorrenze</button>
          </div>
          <table>
            <caption>Occorrenze della richiesta, per data.</caption>
            <thead><tr><th scope="col" className="numero">Riga</th><th scope="col">Data</th><th scope="col">Finestra (ora della sede)</th><th scope="col">Stato</th><th scope="col">Scadenza</th><th scope="col" className="numero">Posti</th><th scope="col" className="numero">Attrezzature</th><th scope="col">Pianificazione</th></tr></thead>
            <tbody>
              {occorrenze.map((o) => (
                <tr key={o.id}>
                  <td className="numero">{o.line_no}</td>
                  <th scope="row">{dataIt(o.intended_date)}</th>
                  <td>{oraSede(o.window_start, fuso)}–{oraSede(o.window_end, fuso)}</td>
                  <td><StatoOccorrenza o={o} fuso={fuso} /></td>
                  <td>{o.deadline_at ? `${quandoSede(o.deadline_at, fuso)}${o.deadline_state ? `, ${SCADENZA[o.deadline_state]}` : ""}` : "Nessuna"}</td>
                  <td className="numero">{o.role_slots.length}</td>
                  <td className="numero">{o.equipment.length}</td>
                  <td>{ferma || o.planning_state === "annullata" ? "Nessuna azione" : o.planning_state === "confermata" ? (o.visit ? <div className="azioni"><button type="button" disabled={occupato !== null || inInvio} aria-label={`Modifica la visita del ${dataIt(o.intended_date)}, prestazione ${o.line_no}`} onClick={() => apriAMano({ bersaglio: { visitId: o.visit!.visit_id }, etichetta: etichettaOcc(o.id) })}>Modifica</button>
                    {o.visit.address_changed && <button type="button" disabled={occupato !== null || inInvio} aria-label={`Aggiorna il domicilio della visita del ${dataIt(o.intended_date)}, prestazione ${o.line_no}`} onClick={() => apriAMano({ bersaglio: { visitId: o.visit!.visit_id }, domicilio: true, etichetta: etichettaOcc(o.id) })}>Aggiorna il domicilio</button>}
                    <button type="button" disabled={fermo} aria-label={`Annulla la visita del ${dataIt(o.intended_date)}, prestazione ${o.line_no}`} onClick={() => apriAnnullo({ visita: o.visit!.visit_id, versione: o.visit!.version }, etichettaOcc(o.id))}>Annulla</button></div> : "Già confermata") : <div className="azioni"><button type="button" disabled={occupato !== null || inInvio} aria-label={`Cerca slot per il ${dataIt(o.intended_date)}, prestazione ${o.line_no}`} onClick={() => void cerca({ tipo: "occ", id: o.id, etichetta: `${dataIt(o.intended_date)} (prestazione ${o.line_no})` }, false)}>{occupato === o.id ? "Ricerca in corso…" : "Cerca slot"}</button>
                    {o.last_reviewed_at && <button type="button" disabled={occupato !== null || inInvio} aria-label={`Vedi le proposte del riesame per il ${dataIt(o.intended_date)}, prestazione ${o.line_no}`} onClick={() => void vediPronte(o)}>{occupato === `pronte-${o.id}` ? "Lettura in corso…" : "Vedi le proposte"}</button>}
                    {righe.some((l) => l.line_no === o.line_no) && <button type="button" disabled={fermo} aria-label={`Sposta l'occorrenza del ${dataIt(o.intended_date)}, prestazione ${o.line_no}`} onClick={() => suSposta(righe.find((l) => l.line_no === o.line_no)!, o)}>Sposta</button>}
                    <button type="button" disabled={fermo} aria-label={`Annulla l'occorrenza del ${dataIt(o.intended_date)}, prestazione ${o.line_no}`} onClick={() => apriAnnullo({ occorrenza: o.id, versione: o.version }, etichettaOcc(o.id))}>Annulla</button></div>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
      {altreOccorrenze && <button type="button" onClick={suAltreOccorrenze}>Mostra altre occorrenze</button>}
      {avviso && <p role="status" className={`messaggio${avviso.startsWith("Attenzione") ? " attenzione" : ""}`}>{avviso}</p>}
      <Messaggio testo={errore} />
      {occupato && occupato !== "riesame" && !occupato.startsWith("pronte-") && <p role="status">Ricerca in corso: nessuna visita è stata creata.</p>}

      {pronte && (
        <section className="sezione" aria-labelledby="pian-pronte">
          <h4 id="pian-pronte" tabIndex={-1} ref={titoloPronte}>Proposte pronte per l'occorrenza del {pronte.etichetta}</h4>
          <p className="aiuto">Orari nell'ora della sede. {AVVISO_PROPOSTA}</p>
          {pronte.proposte.length === 0 ? <p role="status">Nessuna proposta ancora valida: usa «Cerca slot» per cercarne di nuove.</p> : (
            <ol className="slot">
              {pronte.proposte.map((p) => (
                <li key={p.id}>
                  <strong>Proposta {p.rank}</strong>
                  <ul>{p.changes.map((c) => <li key={c.occurrence_id}>{intervallo(c, fuso)}, durata {Math.round(c.duration_s / 60)} min{stessoGiro(c, fuso) && <><br />{stessoGiro(c, fuso)}</>}</li>)}</ul>
                  <Urgenza proposta={p} fuso={fuso} />
                  <button type="button" aria-label={`Anteprima e conferma della proposta ${p.rank}`} disabled={inInvio} onClick={() => { setAMano(null); setAnnullo(null); setScelta(p); }}>Anteprima e conferma</button>
                  {aManoSiPuo(p) && <button type="button" disabled={inInvio} aria-label={`Cambia a mano la proposta ${p.rank}`} onClick={() => apriAMano({ bersaglio: { occurrenceId: p.changes[0]!.occurrence_id }, da: p.changes[0]!, etichetta: etichettaOcc(p.changes[0]!.occurrence_id, p.changes[0]!) })}>Cambia a mano</button>}
                </li>
              ))}
            </ol>
          )}
        </section>
      )}

      {vista && (
        <section className="sezione" aria-labelledby="pian-risultato">
          <h4 id="pian-risultato" tabIndex={-1} ref={risultato}>Risultato della ricerca per {bersaglioTesto}</h4>
          <p className="aiuto">Orari nell'ora della sede. {AVVISO_PROPOSTA}</p>
          {spiegazione && <p className="messaggio attenzione">Attenzione: {spiegazione}</p>}
          {!conSlot && vista.ricerca.result_class === "FEASIBLE" && <p role="status">La ricerca non ha trovato proposte.</p>}
          {(vista.ricerca.levels ?? []).length > 0 && (
            <>
              <p>Dove abbiamo cercato:</p>
              <ul>{vista.ricerca.levels!.map((l) => <li key={l.level}>{testoLivello(l)}</li>)}</ul>
            </>
          )}
          {vista.ricerca.kind !== "urgente" && vista.ricerca.result_class === "SEARCH_EXHAUSTED_SUBDOMAIN" && vista.ricerca.diagnostic_codes.length > 0 && vista.bersaglio.tipo === "occ" && (
            <p>Perché gli orari sono stati scartati: {vista.ricerca.diagnostic_codes.map(testoScarto).join("; ")}.</p>
          )}

          {vista.ricerca.reorganization_search_id && (
            <Scenari key={vista.ricerca.reorganization_search_id} ctx={ctx} avvio={{ t: "leggi", id: vista.ricerca.reorganization_search_id }} titolo="Fare posto all'urgenza" ripetibile={false} suInvio={setInInvio}
              suConfermato={(testo) => { setVista(null); suRiorganizzata(testo); }} suChiudi={(rileggi) => { setVista(null); if (rileggi) suGiaConfermata(); }} />
          )}
          {conSlot && (
            <ol className="slot">
              {vista.proposte.map((p) => (
                <li key={p.id}>
                  <strong>{vista.bersaglio.tipo === "serie" ? `Proposta per la serie: ${p.changes.length} occorrenze` : `Slot ${p.rank}`}</strong>
                  {vista.bersaglio.tipo === "serie" && <p>Chi ci va: {operatoriDellaSerie(p.changes, nomi.operatori).map((x) => `${x.nome} (${x.visite} ${x.visite === 1 ? "visita" : "visite"})`).join(", ")}.</p>}
                  <ul>
                    {p.changes.slice().sort((a, b) => (a.proposed_start < b.proposed_start ? -1 : 1)).map((c) => <li key={c.occurrence_id}>{vista.bersaglio.tipo === "serie" ? `Occorrenza del ${etichettaOcc(c.occurrence_id, c)}: ` : ""}{intervallo(c, fuso)}, durata {Math.round(c.duration_s / 60)} min{stessoGiro(c, fuso) && <><br />{stessoGiro(c, fuso)}</>}{giroProposto(c, p.changes, fuso) && <><br />{giroProposto(c, p.changes, fuso)}</>}</li>)}
                  </ul>
                  <Urgenza proposta={p} fuso={fuso} />
                  <button type="button" aria-label={`Anteprima e conferma ${vista.bersaglio.tipo === "serie" ? "della serie" : `dello slot ${p.rank}`}`} disabled={inInvio} onClick={() => { setAMano(null); setAnnullo(null); setScelta(p); }}>Anteprima e conferma</button>
                  {aManoSiPuo(p) && <button type="button" disabled={inInvio} aria-label={`Cambia a mano la proposta ${p.rank}`} onClick={() => apriAMano({ bersaglio: { occurrenceId: p.changes[0]!.occurrence_id }, da: p.changes[0]!, etichetta: etichettaOcc(p.changes[0]!.occurrence_id, p.changes[0]!) })}>Cambia a mano</button>}
                </li>
              ))}
            </ol>
          )}
          <div className="azioni sezione">
            {vista.next !== null && <button type="button" disabled={occupato !== null || inInvio} onClick={() => void altri()}>{occupato === "altri" ? "Caricamento…" : "Altri slot"}</button>}
            {vista.bersaglio.tipo === "occ" && !vista.conAltreDate && <button type="button" disabled={occupato !== null || inInvio} onClick={() => void cerca(vista.bersaglio, true)}>Altre date</button>}
          </div>

          {senzaTurni.length > 0 && (
            <div>
              <p><strong>Turni non ancora caricati</strong> per {senzaTurni.length === 1 ? "questa occorrenza" : `queste ${senzaTurni.length} occorrenze`}: {senzaTurni.map((u) => etichettaOcc(u.occurrence_id)).join(", ")}.</p>
              <p className="aiuto">Restano in attesa. Carica i turni di quei giorni in «Turni»: poi cerca di nuovo. Il riesame ricontrolla anche da solo quelle dei prossimi 62 giorni.</p>
            </div>
          )}
          {scoperte.length > 0 && (
            <div>
              <p><strong>Attenzione:</strong> per queste occorrenze non è stato trovato nessuno slot:</p>
              <ul>
                {scoperte.map((u) => (
                  <li key={u.occurrence_id}>Occorrenza del {etichettaOcc(u.occurrence_id)}: {spiegaEsito(u.result_class, false, true, u.codes) ?? "nessuno slot libero"}{Object.keys(u.codes).length ? ` Motivi: ${motiviScarto(u.codes).join("; ")}.` : ""}</li>
                ))}
              </ul>
            </div>
          )}

          {vista.conAltreDate && (
            <section aria-labelledby="pian-date">
              <h5 id="pian-date">Date alternative</h5>
              <p className="aiuto">{AVVISO_ALTRE_DATE}</p>
              {alternative.length === 0 ? <p role="status">Nessuna data libera nei 7 giorni prima e nei 7 giorni dopo.</p> : (
                <table>
                  <caption>Date vicine con almeno un orario libero (solo indicazione).</caption>
                  <thead><tr><th scope="col">Data</th><th scope="col">Primo orario libero</th><th scope="col" className="numero">Orari liberi</th></tr></thead>
                  <tbody>{alternative.map((d) => (
                    <tr key={d.service_date}><th scope="row">{dataIt(d.service_date)}</th><td>{oraSede(d.first_start, fuso)}</td><td className="numero">{d.slots_count}</td></tr>
                  ))}</tbody>
                </table>
              )}
            </section>
          )}
        </section>
      )}

      {scelta && (
        <Conferma
          key={scelta.id}
          ctx={ctx}
          proposta={scelta}
          etichetta={(id, c) => etichettaOcc(id, c)}
          nomiOperatori={nomi.operatori}
          nomiVeicoli={nomi.veicoli}
          suAggiornata={aggiornaInLista}
          suConfermata={(e) => suConfermata(e)}
          suGiaConfermata={suGiaConfermata}
          suInvio={setInInvio}
          suChiudi={() => setScelta(null)}
        />
      )}
      {annullo && (
        <Annulla
          key={`a${annullo.n}`}
          ctx={ctx}
          requestId={requestId}
          bersaglio={annullo.bersaglio}
          etichetta={annullo.etichetta}
          suInvio={setInInvio}
          suFatto={(e) => { setAnnullo(null); setVista(null); setPronte(null); suAnnullata(e); }}
          suChiudi={(rileggi) => { setAnnullo(null); if (rileggi) suGiaConfermata(); }}
        />
      )}
      {aMano && (
        <Modifica
          key={aMano.n}
          ctx={ctx}
          bersaglio={aMano.bersaglio}
          bloccata={occupato !== null}
          da={aMano.da}
          domicilio={aMano.domicilio}
          etichetta={aMano.etichetta}
          nomi={nomi}
          suInvio={setInInvio}
          suConfermata={(e) => { setAMano(null); suModificata(e, "visitId" in aMano.bersaglio); }}
          suChiudi={(rileggi) => { setAMano(null); if (rileggi) suGiaConfermata(); }}
        />
      )}
    </>
  );
}
