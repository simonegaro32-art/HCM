// Dettaglio di una richiesta (UI-REQ-04): righe, ricorrenze e occorrenze «da pianificare» (nessuna proposta e nessuna
// conferma: arrivano con la pianificazione), modifica di priorita e scadenza con If-Match, invio alla pianificazione dopo
// l'avviso (non bloccante) sui duplicati. 412/409: si invita a ricaricare. Nessun «fatto» prima della risposta del server.
import { useCallback, useEffect, useId, useRef, useState, type FormEvent } from "react";
import { elencoVoci } from "../cataloghi/api";
import { Messaggio, Selezione } from "../componenti/moduli";
import { quandoSede } from "../trasferimenti/ora";
import { controllaDuplicati, inviaPerPianificazione, leggiOccorrenze, leggiRichiesta, modificaRichiesta, type EsitoDuplicati, type Occorrenza, type RichiestaDettaglio, type RigaUscita } from "./api";
import { CampoR } from "./campi";
import type { ContestoRichieste } from "./contesto";
import Presenza from "../hub/Presenza";
import Serie from "./Serie";
import type { Azione } from "./serieModello";
import Trasferisci from "./Trasferisci";
import { prendiInCarico, type EsitoAnnulla, type EsitoSerie } from "./varApi";
import { testoErroreVar } from "./varTesti";
import { aOraLocale } from "./modello";
import Pianifica from "./Pianifica";
import type { EsitoModifica } from "./modApi";
import type { EsitoConferma } from "./pianApi";
import { daOraLocale } from "../trasferimenti/ora";
import { AVVISO_DUPLICATI, AVVISO_PIANIFICAZIONE, AVVISO_PIU_DUPLICATI, dataIt, PRIORITA, TESTO_RETE, testoGiorni, testoModo, testoPriorita, testoStato } from "./testi";

type Nomi = Record<string, string>;
const quandoRiga = (r: RigaUscita) =>
  r.recurrence
    ? `Ogni ${testoGiorni(r.recurrence.weekdays)} dal ${dataIt(r.recurrence.start_date)}${r.recurrence.end_date ? ` al ${dataIt(r.recurrence.end_date)}` : ` per ${r.recurrence.occurrence_count} occorrenze`}${r.recurrence.ended_from ? `; terminata dal ${dataIt(r.recurrence.ended_from)}` : ""}`
    : r.requested_date ? dataIt(r.requested_date) : "Data non indicata";

export default function Dettaglio({ ctx, id, esordio, suTorna, suTrasferita }: { ctx: ContestoRichieste; id: string; esordio?: string | undefined; suTorna(): void; suTrasferita(nomeSede: string): void }) {
  const { client, tenantId, siteId, fuso, fallimento } = ctx;
  const uid = useId();
  const [r, setR] = useState<RichiestaDettaglio | null>(null);
  const [occ, setOcc] = useState<Occorrenza[]>([]);
  const [occSeg, setOccSeg] = useState<string | null>(null);
  const [errOcc, setErrOcc] = useState<string | undefined>();
  const [nomi, setNomi] = useState<Nomi>({});
  const [caricamento, setCaricamento] = useState<"carico" | "ok" | "errore">("carico");
  const [errore, setErrore] = useState<string | undefined>();
  const [fatto, setFatto] = useState<string | undefined>(esordio);
  const [invio, setInvio] = useState(false);
  const [priorita, setPriorita] = useState<"ordinaria" | "urgente">("ordinaria");
  const [scadenza, setScadenza] = useState("");
  const [errScad, setErrScad] = useState<string | undefined>();
  const [conferma, setConferma] = useState<EsitoDuplicati | null>(null);
  const [ricaricare, setRicaricare] = useState(false);
  /** Pannello aperto: una variazione della ricorrenza (di una riga) o il trasferimento. */
  const [pannello, setPannello] = useState<{ t: "serie"; riga: RigaUscita; azione: Azione; n: number } | { t: "trasferisci" } | null>(null);
  const aperture = useRef(0);
  /** Un comando definitivo e in corso in un pannello: nessun altro pannello si apre o si chiude finche non risponde. */
  const [comando, setComando] = useState(false);
  /** Cambia a ogni variazione riuscita: proposte e pannelli della pianificazione ripartono da capo. */
  const [variazioni, setVariazioni] = useState(0);
  const viva = useRef(true);
  const titolo = useRef<HTMLHeadingElement>(null);
  const fallimentoRef = useRef(fallimento);
  fallimentoRef.current = fallimento;
  const suNegatoRef = useRef(ctx.suNegato);
  suNegatoRef.current = ctx.suNegato;
  useEffect(() => { viva.current = true; return () => { viva.current = false; }; }, []);
  const caricato = r !== null;
  useEffect(() => { if (caricato) titolo.current?.focus(); }, [caricato]);

  const applica = useCallback((d: RichiestaDettaglio) => {
    setR(d);
    setPriorita(d.priority);
    setScadenza(d.deadline ? aOraLocale(d.deadline, fuso) : "");
    setErrScad(undefined);
  }, [fuso]);

  const leggiOcc = useCallback(async (cursore?: string, segnale?: AbortSignal) => {
    const o = await leggiOccorrenze(client, tenantId, siteId, id, cursore, segnale);
    if (!viva.current || segnale?.aborted) return;
    if (o.tipo === "ok") {
      setOcc((x) => (cursore ? [...x, ...o.dati.items.filter((n) => !x.some((y) => y.id === n.id))] : o.dati.items));
      setOccSeg(o.dati.next);
      setErrOcc(undefined);
    } else setErrOcc(o.tipo === "rete" ? TESTO_RETE("La lettura delle occorrenze") : fallimentoRef.current(o, "La lettura delle occorrenze"));
  }, [client, tenantId, siteId, id]);

  const ricarica = useCallback(async (segnale?: AbortSignal) => {
    const e = await leggiRichiesta(client, tenantId, siteId, id, segnale);
    if (!viva.current || segnale?.aborted) return;
    if (e.tipo === "ok") {
      applica(e.dati);
      setCaricamento("ok");
      setRicaricare(false);
      setErrore(undefined);
      setConferma(null);
      if (e.dati.state !== "bozza") await leggiOcc(undefined, segnale);
      else { setOcc([]); setOccSeg(null); }
      return e.dati;
    }
    if (e.tipo === "problema" && e.problema.stato === 403) suNegatoRef.current();
    const testo = e.tipo === "rete" ? TESTO_RETE("Il caricamento") : fallimentoRef.current(e, "Il caricamento");
    const via = e.tipo === "problema" && e.problema.stato === 404;
    if (e.tipo === "problema" && (via || e.problema.stato === 403)) { setR(null); setOcc([]); setOccSeg(null); setPannello(null); setFatto(undefined); } // niente dati vecchi a video
    setErrore(via ? "Attenzione: la richiesta non è più in questa sede. Se è stata trasferita, la trovi in «Richieste passate fra sedi»." : testo);
    setCaricamento("errore");
    return undefined;
  }, [client, tenantId, siteId, id, applica, leggiOcc]);

  useEffect(() => {
    const c = new AbortController();
    void ricarica(c.signal).catch(() => undefined);
    return () => c.abort();
  }, [ricarica]);

  // Nomi di qualifiche e attrezzature (solo per mostrare i posti in piu); se la lettura non riesce si mostrano i numeri.
  useEffect(() => {
    const c = new AbortController();
    void Promise.all([elencoVoci(client, tenantId, "qualifiche", c.signal), elencoVoci(client, tenantId, "dotazioni", c.signal)]).then((v) => {
      if (c.signal.aborted) return;
      const n: Nomi = {};
      for (const e of v) if (e.tipo === "ok") for (const x of e.dati) n[x.id] = x.label;
      setNomi(n);
    }, () => undefined);
    return () => c.abort();
  }, [client, tenantId]);

  function esitoErrore(e: Parameters<typeof fallimento>[0], azione: string) {
    if (e.tipo === "problema" && (e.problema.stato === 412 || e.problema.stato === 409)) setRicaricare(true);
    setErrore(e.tipo === "rete" ? TESTO_RETE(azione) : fallimento(e, azione));
  }

  async function salva(ev: FormEvent) {
    ev.preventDefault();
    if (!r || invio) return;
    const corpo: { priority?: "ordinaria" | "urgente"; deadline?: string | null } = {};
    if (priorita !== r.priority) corpo.priority = priorita;
    const iniziale = r.deadline ? aOraLocale(r.deadline, fuso) : "";
    if (scadenza !== iniziale) {
      if (!scadenza) corpo.deadline = null;
      else {
        const o = daOraLocale(scadenza, fuso);
        if (o.tipo !== "ok") return setErrScad(o.motivo === "inesistente" ? "Questa ora non esiste nel giorno scelto (cambio dell'ora legale)." : "Scrivi data e ora della scadenza.");
        corpo.deadline = o.iso;
      }
    }
    setErrScad(undefined);
    if (Object.keys(corpo).length === 0) return setErrore("Attenzione: non hai cambiato né la priorità né la scadenza.");
    setInvio(true);
    setErrore(undefined);
    setFatto(undefined);
    const e = await modificaRichiesta(client, tenantId, siteId, r.id, r.version, corpo);
    if (!viva.current) return;
    setInvio(false);
    if (e.tipo !== "ok") return esitoErrore(e, "Il salvataggio");
    applica(e.dati);
    setFatto("Fatto: priorità e scadenza salvate.");
  }

  async function preparaInvio() {
    if (!r || invio) return;
    setInvio(true);
    setErrore(undefined);
    setFatto(undefined);
    const e = await controllaDuplicati(client, tenantId, siteId, r.id);
    if (!viva.current) return;
    setInvio(false);
    if (e.tipo !== "ok") return esitoErrore(e, "Il controllo dei duplicati");
    setConferma(e.dati);
  }

  async function confermaInvio() {
    if (!r || invio) return;
    setInvio(true);
    setErrore(undefined);
    const e = await inviaPerPianificazione(client, tenantId, siteId, r.id, r.version);
    if (!viva.current) return;
    setInvio(false);
    if (e.tipo !== "ok") { setConferma(null); return esitoErrore(e, "L'invio per la pianificazione"); }
    setConferma(null);
    applica(e.dati);
    setFatto("Fatto: richiesta inviata per la pianificazione. Le occorrenze sono da pianificare.");
    await leggiOcc();
  }

  // Dopo la risposta 200 della conferma (mai prima): messaggio dell'esito e rilettura di richiesta e occorrenze.
  async function dopoConferma(e: EsitoConferma) {
    setErrore(undefined);
    setFatto(`Fatto: il server ha confermato ${e.visits.length} ${e.visits.length === 1 ? "visita" : "visite"}.`);
    await ricarica();
  }

  async function dopoModifica(e: EsitoModifica, visita: boolean) {
    setErrore(undefined);
    setFatto(visita ? `Fatto: visita modificata (revisione n. ${e.revision_no} del calendario).` : "Fatto: il server ha confermato 1 visita.");
    await ricarica();
  }

  const n = (q: number, una: string, tante: string) => `${q} ${q === 1 ? una : tante}`;
  async function dopoVariazione(testo: string) {
    setPannello(null);
    setVariazioni((x) => x + 1);
    setErrore(undefined);
    setFatto(testo);
    titolo.current?.focus();
    await ricarica();
  }
  const dopoAnnullo = (e: EsitoAnnulla) => dopoVariazione(`Fatto: ${e.visit_id ? "visita annullata. Operatori e veicolo sono di nuovo liberi" : "occorrenza annullata"}.${e.request_state === "annullata" ? " Non restano altre occorrenze: la richiesta è annullata." : ""}`);
  const dopoSerie = (e: EsitoSerie, tipo: Azione["tipo"]) => dopoVariazione(
    tipo === "occorrenza" ? "Fatto: occorrenza spostata. Le altre non sono cambiate."
      : tipo === "futuro" ? `Fatto: ricorrenza cambiata. ${n(e.added, "nuova occorrenza", "nuove occorrenze")} da pianificare, ${n(e.cancelled, "annullata", "annullate")}.`
        : `Fatto: ricorrenza terminata. ${n(e.cancelled, "occorrenza annullata", "occorrenze annullate")}${e.cancelled_visits ? `, di cui ${n(e.cancelled_visits, "visita confermata", "visite confermate")}` : ""}.`,
  );
  const chiudiPannello = (rileggi: boolean) => { setPannello(null); titolo.current?.focus(); if (rileggi) void ricarica(); };
  const apriSerie = (riga: RigaUscita, azione: Azione) => { setFatto(undefined); setPannello({ t: "serie", riga, azione, n: (aperture.current += 1) }); };

  async function prendi() {
    if (!r?.pending_transfer_id || invio) return;
    setInvio(true);
    setErrore(undefined);
    setFatto(undefined);
    const e = await prendiInCarico(client, tenantId, siteId, r.pending_transfer_id);
    if (!viva.current) return;
    setInvio(false);
    if (e.tipo === "ok") return dopoVariazione("Fatto: richiesta presa in carico. Ora la puoi pianificare.");
    const testo = e.tipo === "rete" ? undefined : fallimento(e, "La presa in carico");
    const adesso = await ricarica(); // un silenzio o un rifiuto possono voler dire che e gia presa: si guarda com'e andata
    if (!viva.current) return;
    if (adesso && adesso.pending_transfer_id === null) setFatto("La richiesta risulta presa in carico: ora si può pianificare.");
    else if (adesso) setErrore(e.tipo === "problema" ? testoErroreVar(e.problema, "La presa in carico") : e.tipo === "rete" ? TESTO_RETE("La presa in carico") : testo);
  }

  if (caricamento === "carico") return <p role="status">Caricamento della richiesta…</p>;
  if (!r) {
    return (
      <div>
        <Messaggio testo={errore} />
        <div className="azioni"><button type="button" onClick={suTorna}>Torna all'elenco</button></div>
      </div>
    );
  }
  const nome = (m: string) => nomi[m] ?? "voce del catalogo";
  const ora = (iso: string) => quandoSede(iso, fuso);
  const inArrivo = r.pending_transfer_id !== null;
  const attiva = !inArrivo && r.state !== "annullata";
  const serieVive = attiva && r.state !== "bozza" ? r.lines.filter((l) => l.recurrence && !l.recurrence.ended_from) : [];
  return (
    <section aria-labelledby={`${uid}-t`}>
      <h3 id={`${uid}-t`} tabIndex={-1} ref={titolo}>Richiesta {r.patient_display ? `di ${r.patient_display}` : "(paziente non visibile con il tuo accesso)"}</h3>
      <div className="azioni sezione"><button type="button" onClick={suTorna}>Torna all'elenco</button></div>
      <Messaggio testo={fatto} tipo="ok" />
      <Messaggio testo={errore} />
      {ricaricare && <div className="azioni sezione"><button type="button" onClick={() => void ricarica()}>Ricarica la richiesta</button></div>}
      <dl className="riepilogo">
        <div><dt>Stato:</dt> <dd>{testoStato(r.state)}</dd></div>
        <div><dt>Priorità:</dt> <dd>{r.priority === "urgente" ? "Urgente (!)" : testoPriorita(r.priority)}</dd></div>
        <div><dt>Ricevuta il:</dt> <dd>{ora(r.intake_at)}</dd></div>
        <div><dt>Scadenza:</dt> <dd>{r.deadline ? ora(r.deadline) : "Nessuna"}</dd></div>
        <div><dt>Prestazioni:</dt> <dd>{r.lines_count}</dd></div>
      </dl>

      <h4>Prestazioni richieste</h4>
      <table>
        <caption>Righe della richiesta: la prestazione non si modifica dopo la creazione.</caption>
        <thead><tr><th scope="col" className="numero">N.</th><th scope="col">Prestazione</th><th scope="col">Quando</th><th scope="col">Finestra (ora della sede)</th><th scope="col" className="numero">Durata (min)</th><th scope="col" className="numero">Occorrenze</th><th scope="col">In più</th></tr></thead>
        <tbody>
          {r.lines.map((l) => (
            <tr key={l.line_no}>
              <td className="numero">{l.line_no}</td>
              <th scope="row">{l.service_name}</th>
              <td>{quandoRiga(l)}</td>
              <td>{l.window.start}–{l.window.end}: {testoModo(l.window.mode)}</td>
              <td className="numero">{Math.round(l.authorized_duration_s / 60)}</td>
              <td className="numero">{l.occurrences}</td>
              <td>
                {l.extra_roles.length === 0 && l.extra_equipment.length === 0 ? "Niente" : (
                  <ul>
                    {l.extra_roles.map((x) => <li key={x.qualification_id}>{x.count} × {nome(x.qualification_id)}</li>)}
                    {l.extra_equipment.map((x) => <li key={x.equipment_type_id}>{nome(x.equipment_type_id)}</li>)}
                  </ul>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>

      {inArrivo && (
        <section className="sezione" aria-labelledby={`${uid}-a`}>
          <h4 id={`${uid}-a`}>Richiesta arrivata da un'altra sede</h4>
          <p className="messaggio attenzione">Attenzione: finché non la prendi in carico non si può pianificare né modificare. Le scadenze intanto corrono.</p>
          <div className="azioni"><button type="button" className="primaria" disabled={invio} onClick={() => void prendi()}>{invio ? "Presa in carico…" : "Prendi in carico"}</button></div>
        </section>
      )}

      {serieVive.length > 0 && (
        <section className="sezione" aria-labelledby={`${uid}-s`}>
          <h4 id={`${uid}-s`}>Ricorrenze</h4>
          <ul>
            {serieVive.map((l) => (
              <li key={l.line_no}>
                {l.service_name} (riga {l.line_no}): {quandoRiga(l)}
                <div className="azioni">
                  <button type="button" aria-label={`Cambia da una data in avanti, riga ${l.line_no}`} disabled={comando} onClick={() => apriSerie(l, { tipo: "futuro" })}>Cambia da una data in avanti</button>
                  <button type="button" aria-label={`Termina la ricorrenza, riga ${l.line_no}`} disabled={comando} onClick={() => apriSerie(l, { tipo: "termine" })}>Termina la ricorrenza</button>
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}
      {pannello && attiva && <Presenza luogo={ctx} fuso={fuso} tipo="richiesta" id={r.id} />}
      {pannello?.t === "serie" && attiva && <Serie key={pannello.n} ctx={ctx} riga={pannello.riga} azione={pannello.azione} suInvio={setComando} suFatto={(e, t) => void dopoSerie(e, t)} suChiudi={chiudiPannello} />}

      {r.state !== "bozza" && (
        <>
          <Pianifica key={`${variazioni}-${attiva}`} bloccata={comando} suInvio={setComando} ctx={ctx} requestId={r.id} urgente={r.priority === "urgente"} ferma={!attiva} righe={serieVive} suSposta={(l, o) => apriSerie(l, { tipo: "occorrenza", occorrenza: o })} suAnnullata={(e) => void dopoAnnullo(e)} occorrenze={occ} errOccorrenze={errOcc} altreOccorrenze={occSeg !== null} suAltreOccorrenze={() => { if (occSeg) void leggiOcc(occSeg); }} suConfermata={(e) => void dopoConferma(e)} suModificata={(e, v) => void dopoModifica(e, v)} suRiorganizzata={(t) => void dopoVariazione(t)} suGiaConfermata={() => void ricarica()} suAggiorna={() => { setFatto(undefined); void ricarica(); }} />
        </>
      )}

      {attiva && <form className="modulo sezione" onSubmit={(ev) => void salva(ev)} aria-labelledby={`${uid}-m`} noValidate>
        <h4 id={`${uid}-m`}>Priorità e scadenza</h4>
        <fieldset disabled={invio || comando} className="sezione">
          <Selezione id={`${uid}-pri`} etichetta="Priorità" valore={priorita} suCambio={(v) => setPriorita(v === "urgente" ? "urgente" : "ordinaria")} opzioni={PRIORITA.map((p) => ({ valore: p.valore, testo: p.testo }))} aiuto="Un'urgenza può far cominciare un po' più tardi una visita già confermata, ma solo se il suo paziente accetta." />
          <CampoR id={`${uid}-scad`} etichetta="Scadenza" tipo="datetime-local" facoltativo valore={scadenza} suCambio={setScadenza} errore={errScad} aiuto="Data e ora della sede, nel futuro. Vuoto = nessuna scadenza." />
        </fieldset>
        <div className="azioni"><button type="submit" disabled={invio || comando}>Salva priorità e scadenza</button></div>
      </form>}

      {attiva && (r.state === "bozza" || r.state === "da_pianificare") && (
        <section className="sezione" aria-labelledby={`${uid}-x`}>
          <h4 id={`${uid}-x`}>Passaggio a un'altra sede</h4>
          {pannello?.t === "trasferisci"
            ? <Trasferisci key={r.version} ctx={ctx} requestId={r.id} versione={r.version} suInvio={setComando} suFatto={suTrasferita} suChiudi={chiudiPannello} />
            : <div className="azioni"><button type="button" disabled={invio || comando} onClick={() => { setFatto(undefined); setPannello({ t: "trasferisci" }); }}>Trasferisci a un'altra sede</button></div>}
        </section>
      )}

      {attiva && r.state === "bozza" && (
        <section className="sezione" aria-labelledby={`${uid}-i`}>
          <h4 id={`${uid}-i`}>Invio per la pianificazione</h4>
          {!conferma ? (
            <>
              <p>{AVVISO_PIANIFICAZIONE}</p>
              <div className="azioni"><button type="button" className="primaria" disabled={invio} onClick={() => void preparaInvio()}>{invio ? "Controllo in corso…" : "Controlla e prepara l'invio"}</button></div>
            </>
          ) : (
            <div role="group" aria-label="Conferma dell'invio per la pianificazione">
              {conferma.duplicates.length > 0 && (
                <div>
                  <p><strong>Attenzione:</strong> {AVVISO_DUPLICATI}</p>
                  <ul>
                    {conferma.duplicates.map((d) => <li key={`${d.request_id}-${d.line_no}-${d.date}`}>Prestazione {d.line_no} del {dataIt(d.date)} in un'altra richiesta della sede</li>)}
                  </ul>
                  {conferma.truncated && <p>{AVVISO_PIU_DUPLICATI}</p>}
                </div>
              )}
              {conferma.duplicates.length === 0 && <p>Nessun possibile duplicato trovato.</p>}
              <p>{AVVISO_PIANIFICAZIONE}</p>
              <div className="azioni">
                <button type="button" className="primaria" disabled={invio} onClick={() => void confermaInvio()}>{invio ? "Invio in corso…" : "Invia per la pianificazione"}</button>
                <button type="button" disabled={invio} onClick={() => setConferma(null)}>Non inviare ora</button>
              </div>
            </div>
          )}
        </section>
      )}
    </section>
  );
}
