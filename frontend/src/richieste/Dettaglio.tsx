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
import { aOraLocale } from "./modello";
import { daOraLocale } from "../trasferimenti/ora";
import { AVVISO_DUPLICATI, AVVISO_PIANIFICAZIONE, AVVISO_PIU_DUPLICATI, dataIt, PRIORITA, TESTO_RETE, testoGiorni, testoModo, testoPriorita, testoStato } from "./testi";

type Nomi = Record<string, string>;
const quandoRiga = (r: RigaUscita) =>
  r.recurrence
    ? `Ogni ${testoGiorni(r.recurrence.weekdays)} dal ${dataIt(r.recurrence.start_date)}${r.recurrence.end_date ? ` al ${dataIt(r.recurrence.end_date)}` : ` per ${r.recurrence.occurrence_count} occorrenze`}`
    : r.requested_date ? dataIt(r.requested_date) : "Data non indicata";

export default function Dettaglio({ ctx, id, esordio, suTorna }: { ctx: ContestoRichieste; id: string; esordio?: string | undefined; suTorna(): void }) {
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
      if (e.dati.state === "da_pianificare") await leggiOcc(undefined, segnale);
      else { setOcc([]); setOccSeg(null); }
    } else {
      if (e.tipo === "problema" && e.problema.stato === 403) suNegatoRef.current();
      setErrore(e.tipo === "rete" ? TESTO_RETE("Il caricamento") : fallimentoRef.current(e, "Il caricamento"));
      setCaricamento("errore");
    }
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
        <caption>Righe della richiesta: non si modificano dopo la creazione.</caption>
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

      {r.state === "da_pianificare" && (
        <>
          <h4>Occorrenze da pianificare</h4>
          <p className="aiuto">Nessuna proposta e nessuna conferma di visita: la pianificazione arriva dopo. Qui si vedono solo le date, le finestre e i posti da coprire.</p>
          <Messaggio testo={errOcc} />
          {occ.length === 0 && !errOcc && <p role="status">Nessuna occorrenza da mostrare.</p>}
          {occ.length > 0 && (
            <table>
              <caption>Occorrenze della richiesta, per data.</caption>
              <thead><tr><th scope="col" className="numero">Riga</th><th scope="col">Data</th><th scope="col">Finestra (ora della sede)</th><th scope="col">Stato</th><th scope="col" className="numero">Posti</th><th scope="col" className="numero">Attrezzature</th></tr></thead>
              <tbody>
                {occ.map((o) => (
                  <tr key={o.id}>
                    <td className="numero">{o.line_no}</td>
                    <th scope="row">{dataIt(o.intended_date)}</th>
                    <td>{new Intl.DateTimeFormat("it-IT", { timeStyle: "short", timeZone: fuso }).format(new Date(o.window_start))}–{new Intl.DateTimeFormat("it-IT", { timeStyle: "short", timeZone: fuso }).format(new Date(o.window_end))}</td>
                    <td>{o.planning_state === "da_pianificare" ? "Da pianificare" : o.planning_state}</td>
                    <td className="numero">{o.role_slots.length}</td>
                    <td className="numero">{o.equipment.length}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {occSeg && <button type="button" onClick={() => void leggiOcc(occSeg)}>Mostra altre occorrenze</button>}
        </>
      )}

      <form className="modulo sezione" onSubmit={(ev) => void salva(ev)} aria-labelledby={`${uid}-m`} noValidate>
        <h4 id={`${uid}-m`}>Priorità e scadenza</h4>
        <fieldset disabled={invio} className="sezione">
          <Selezione id={`${uid}-pri`} etichetta="Priorità" valore={priorita} suCambio={(v) => setPriorita(v === "urgente" ? "urgente" : "ordinaria")} opzioni={PRIORITA.map((p) => ({ valore: p.valore, testo: p.testo }))} aiuto="Un'urgenza non sposta mai visite già confermate." />
          <CampoR id={`${uid}-scad`} etichetta="Scadenza" tipo="datetime-local" facoltativo valore={scadenza} suCambio={setScadenza} errore={errScad} aiuto="Data e ora della sede, nel futuro. Vuoto = nessuna scadenza." />
        </fieldset>
        <div className="azioni"><button type="submit" disabled={invio}>{invio ? "Salvataggio in corso…" : "Salva priorità e scadenza"}</button></div>
      </form>

      {r.state === "bozza" && (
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
