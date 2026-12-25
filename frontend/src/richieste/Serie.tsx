// Variazioni di una ricorrenza (W-HUB-007, W-HUB-024, UI-REQ-08): una sola occorrenza in attesa, tutte da una data in
// avanti, oppure il termine definitivo. Sempre in due passi: «Calcola l'anteprima» dice che cosa nasce, che cosa si toglie e
// quali visite confermate restano (o si annullano, solo con il termine); poi si conferma. Se cambia un campo l'anteprima
// sparisce; se nel frattempo e cambiato qualcosa il server risponde 412 e non applica nulla.
import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { Messaggio, Selezione } from "../componenti/moduli";
import { quandoSede } from "../trasferimenti/ora";
import type { RigaUscita } from "./api";
import { CampoR, ErroreCampo } from "./campi";
import type { ContestoRichieste } from "./contesto";
import { oraSede } from "./pianModello";
import { bozzaSerie, corpoSerie, domaniSede, type Azione, type BozzaSerie, type ErroriSerie } from "./serieModello";
import { dataIt, GIORNI, TESTO_RETE, testoGiorni } from "./testi";
import { anteprimaSerie, applicaSerie, terminaSerie, type AnteprimaSerie, type CorpoAnteprimaSerie, type EsitoSerie, type MotivoAnnulla } from "./varApi";
import { MOTIVI_ANNULLA, SALTATA, testoComando, testoErroreVar, TESTO_INCERTO } from "./varTesti";

const TITOLO: Record<Azione["tipo"], string> = { occorrenza: "Sposta una sola occorrenza", futuro: "Cambia la ricorrenza da una data in avanti", termine: "Termina la ricorrenza" };
const VERBO: Record<Azione["tipo"], string> = { occorrenza: "Conferma lo spostamento", futuro: "Conferma la nuova ricorrenza", termine: "Conferma il termine della ricorrenza" };

export default function Serie({ ctx, riga, azione, suFatto, suChiudi, suInvio }: {
  ctx: ContestoRichieste; riga: RigaUscita; azione: Azione; suFatto(e: EsitoSerie, azione: Azione["tipo"]): void; suChiudi(rileggi: boolean): void; suInvio(attivo: boolean): void;
}) {
  const { client, tenantId, siteId, fuso, fallimento } = ctx;
  const uid = useId();
  const id = riga.recurrence!.id;
  const [b, setB] = useState<BozzaSerie>(() => bozzaSerie(azione, riga, fuso));
  const [errori, setErrori] = useState<ErroriSerie>({});
  const [errore, setErrore] = useState<string | undefined>();
  const [vista, setVista] = useState<{ p: AnteprimaSerie; corpo: CorpoAnteprimaSerie } | null>(null);
  const [motivo, setMotivo] = useState<MotivoAnnulla | "">("");
  const [errMotivo, setErrMotivo] = useState<string | undefined>();
  const [occupato, setOccupato] = useState<"anteprima" | "conferma" | null>(null);
  const [rileggere, setRileggere] = useState(false);
  /** Conferma senza risposta: i campi restano fermi, si ripete lo stesso comando o si chiude rileggendo. */
  const [incerto, setIncerto] = useState(false);
  const viva = useRef(true);
  const inCorso = useRef(false);
  const titolo = useRef<HTMLHeadingElement>(null);
  const titoloP = useRef<HTMLHeadingElement>(null);
  const suInvioRef = useRef(suInvio);
  suInvioRef.current = suInvio;
  useEffect(() => { viva.current = true; titolo.current?.focus(); return () => { viva.current = false; suInvioRef.current(false); }; }, []);
  useEffect(() => { if (vista) titoloP.current?.focus(); }, [vista]);

  const cambia = (parte: Partial<BozzaSerie>) => { setB((x) => ({ ...x, ...parte })); setVista(null); setErrori({}); };

  async function calcola() {
    if (inCorso.current) return;
    const c = corpoSerie(azione, b);
    if (!c.ok) {
      setErrori(c.errori);
      const primo = (["data", "giorni", "fine", "da", "a"] as const).find((k) => c.errori[k]);
      document.getElementById(`${uid}-${primo === "fine" ? (b.fineModo === "data" ? "fine" : "conta") : primo}`)?.focus();
      return;
    }
    inCorso.current = true;
    setOccupato("anteprima");
    setErrori({});
    setErrore(undefined);
    const e = await anteprimaSerie(client, tenantId, siteId, id, c.corpo);
    inCorso.current = false;
    if (!viva.current) return;
    setOccupato(null);
    if (e.tipo === "ok") { setVista({ p: e.dati, corpo: c.corpo }); return; }
    setVista(null);
    const testo = e.tipo === "rete" ? TESTO_RETE("Il calcolo dell'anteprima") : fallimento(e, "L'anteprima");
    setErrore(e.tipo === "problema" ? testoErroreVar(e.problema, "Il calcolo dell'anteprima") : testo);
  }

  async function conferma() {
    if (!vista || inCorso.current) return;
    if (azione.tipo === "termine" && !motivo) {
      setErrMotivo("Scegli il motivo.");
      document.getElementById(`${uid}-m`)?.focus();
      return;
    }
    inCorso.current = true;
    setOccupato("conferma");
    suInvio(true);
    setErrore(undefined);
    const { p, corpo } = vista;
    const e = corpo.termination
      ? await terminaSerie(client, tenantId, siteId, id, p.digest, corpo.termination.from_date, motivo as MotivoAnnulla)
      : await applicaSerie(client, tenantId, siteId, id, p.digest, corpo.occurrence ? { occurrence: corpo.occurrence } : { future: corpo.future! });
    inCorso.current = false;
    suInvio(false);
    if (e.tipo === "ok") { suFatto(e.dati, azione.tipo); return; }
    if (!viva.current) return;
    setOccupato(null);
    setRileggere(true);
    if (e.tipo === "rete") { setIncerto(true); setErrore(TESTO_INCERTO); return; }
    const testo = fallimento(e, "La conferma");
    if (incerto && e.tipo === "problema") { setErrore(testoComando(e.problema, "Il comando", true)); return; } // campi fermi: si ripete o si chiude
    setIncerto(false);
    setVista(null); // l'anteprima vista non vale piu: se ne calcola un'altra
    setErrore(e.tipo === "problema" ? (e.problema.stato === 412 ? "Errore: nel frattempo la ricorrenza o le sue visite sono cambiate. Nulla è stato applicato: calcola di nuovo l'anteprima." : testoErroreVar(e.problema, "Il comando")) : testo);
  }

  const p = vista?.p;
  const domani = domaniSede(fuso);
  return (
    <section className="anteprima" aria-labelledby={`${uid}-t`}>
      <h5 id={`${uid}-t`} tabIndex={-1} ref={titolo}>{TITOLO[azione.tipo]}: {riga.service_name}{azione.tipo === "occorrenza" ? `, ${dataIt(azione.occorrenza.intended_date)}` : ""}</h5>
      <p>{azione.tipo === "occorrenza" ? "Cambia solo questa occorrenza: le altre e la regola restano come sono." : azione.tipo === "futuro" ? `Regola di oggi: ogni ${testoGiorni(riga.recurrence!.weekdays)}, dalle ${riga.window.start} alle ${riga.window.end}. Le date precedenti e le visite confermate non cambiano; durata e prestazione restano le stesse.` : "Il termine è definitivo: dalla data scelta tutte le occorrenze si annullano, comprese le visite già confermate. Quelle precedenti restano. Per ricominciare servirà una nuova richiesta."}</p>
      <Messaggio testo={errore} />
      <form className="modulo modulo-largo" noValidate onSubmit={(ev) => { ev.preventDefault(); void calcola(); }}>
        <fieldset disabled={occupato !== null || incerto}>
          <legend>{azione.tipo === "termine" ? "Da quando" : "Nuovi dati (ora della sede)"}</legend>
          <CampoR id={`${uid}-data`} tipo="date" etichetta={azione.tipo === "occorrenza" ? "Nuova data" : azione.tipo === "futuro" ? "Da questa data in avanti" : "Prima data senza più visite"} valore={b.data} {...(azione.tipo === "occorrenza" ? {} : { min: domani, aiuto: "Almeno da domani." })} suCambio={(v) => cambia({ data: v })} errore={errori.data} />
          {azione.tipo === "futuro" && (
            <>
              <fieldset id={`${uid}-giorni`} tabIndex={-1} aria-describedby={`${uid}-giorni-errore`}>
                <legend>Giorni della settimana</legend>
                {GIORNI.map((g) => <label key={g.n} className="giorno"><input type="checkbox" checked={b.giorni.includes(g.n)} onChange={(ev) => cambia({ giorni: ev.target.checked ? [...b.giorni, g.n] : b.giorni.filter((x) => x !== g.n) })} /> {g.testo}</label>)}
                <ErroreCampo id={`${uid}-giorni-errore`} testo={errori.giorni} />
              </fieldset>
              <div role="radiogroup" aria-label="Come finisce la nuova ricorrenza" className="campo">
                <label><input type="radio" name={`${uid}-fm`} checked={b.fineModo === "data"} onChange={() => cambia({ fineModo: "data" })} /> Finisce in una data</label>{" "}
                <label><input type="radio" name={`${uid}-fm`} checked={b.fineModo === "conteggio"} onChange={() => cambia({ fineModo: "conteggio" })} /> Dopo un numero di occorrenze</label>
              </div>
              {b.fineModo === "data"
                ? <CampoR id={`${uid}-fine`} tipo="date" etichetta="Ultima data" min={b.data || domani} valore={b.fine} suCambio={(v) => cambia({ fine: v })} errore={errori.fine} />
                : <CampoR id={`${uid}-conta`} etichetta="Numero di occorrenze" numerico valore={b.conteggio} suCambio={(v) => cambia({ conteggio: v })} errore={errori.fine} aiuto="Contate dalla data scelta sopra." />}
            </>
          )}
          {azione.tipo !== "termine" && (
            <div className="filtri">
              <CampoR id={`${uid}-da`} etichetta="Dalle (HH:MM)" valore={b.da} suCambio={(v) => cambia({ da: v })} errore={errori.da} dimensione={6} aiuto="Ogni 15 minuti." />
              <CampoR id={`${uid}-a`} etichetta="Alle (HH:MM)" valore={b.a} suCambio={(v) => cambia({ a: v })} errore={errori.a} dimensione={6} aiuto="24:00 = fine giornata." />
            </div>
          )}
        </fieldset>
        <div className="azioni">
          <button type="submit" {...(p ? {} : { className: "primaria" })} disabled={occupato !== null || incerto}>{occupato === "anteprima" ? "Calcolo in corso…" : "Calcola l'anteprima"}</button>
          <button type="button" disabled={occupato !== null} onClick={() => suChiudi(rileggere)}>Chiudi senza cambiare</button>
        </div>
      </form>
      {p && (
        <form className="modulo modulo-largo sezione" noValidate aria-labelledby={`${uid}-p`} onSubmit={(ev) => { ev.preventDefault(); void conferma(); }}>
          <h6 id={`${uid}-p`} tabIndex={-1} ref={titoloP}>Che cosa succede se confermi</h6>
          <p className="aiuto">È solo un'anteprima: finora nulla è cambiato.</p>
          <Voci titolo="Nuove occorrenze da pianificare" vuoto={azione.tipo !== "termine" ? "Nessuna nuova occorrenza." : undefined}>{p.added.map((o) => <li key={`${o.service_date}-${o.window_start}`}>{dataIt(o.service_date)}, {oraSede(o.window_start, fuso)}–{oraSede(o.window_end, fuso)}</li>)}</Voci>
          <Voci titolo={azione.tipo === "occorrenza" ? "Com'è adesso" : "Occorrenze in attesa che si annullano"} vuoto={azione.tipo !== "occorrenza" ? "Nessuna occorrenza in attesa si annulla." : undefined}>{p.removed.map((o) => <li key={o.occurrence_id}>{dataIt(o.service_date)}, {oraSede(o.window_start, fuso)}–{oraSede(o.window_end, fuso)}</li>)}</Voci>
          {azione.tipo === "futuro" && p.kept > 0 && <p>Occorrenze in attesa che restano com'erano: {p.kept}.</p>}
          <Voci titolo="Visite confermate che restano">{p.confirmed_visits.filter((v) => v.outcome === "resta").map((v) => <li key={v.occurrence_id}>{v.agreed_start ? quandoSede(v.agreed_start, fuso) : dataIt(v.service_date)}</li>)}</Voci>
          <Voci titolo="Visite confermate che si annullano (!)">{p.confirmed_visits.filter((v) => v.outcome === "si_annulla").map((v) => <li key={v.occurrence_id}>{v.agreed_start ? quandoSede(v.agreed_start, fuso) : dataIt(v.service_date)}: operatori e veicolo tornano liberi, il paziente va avvisato da te</li>)}</Voci>
          <Voci titolo="Date della nuova regola che non si creano">{p.skipped_dates.map((s) => <li key={s.service_date}>{dataIt(s.service_date)}: {SALTATA[s.reason]}</li>)}</Voci>
          {azione.tipo === "termine" && <Selezione id={`${uid}-m`} etichetta="Motivo del termine" valore={motivo} vuota="Scegli il motivo" errore={errMotivo} opzioni={MOTIVI_ANNULLA} suCambio={(v) => { setMotivo(MOTIVI_ANNULLA.find((x) => x.valore === v)?.valore ?? ""); setErrMotivo(undefined); }} />}
          <div className="azioni"><button type="submit" className={azione.tipo === "termine" ? "pericolo" : "primaria"} disabled={occupato !== null}>{occupato === "conferma" ? "Conferma in corso…" : VERBO[azione.tipo]}</button></div>
        </form>
      )}
    </section>
  );
}

function Voci({ titolo, vuoto, children }: { titolo: string; vuoto?: string | undefined; children: ReactNode[] }) {
  if (children.length === 0) return vuoto ? <p>{vuoto}</p> : null;
  return <div><p><strong>{titolo}: {children.length}</strong></p><ul>{children}</ul></div>;
}
