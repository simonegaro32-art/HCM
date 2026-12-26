// Segnalare il ritardo di una visita (W-OPT-014, CA-OPT-014-01, DEC-138). Chi lo usa: l'Amministrativo al telefono con la
// squadra. A visita cominciata si dice solo quando finira: l'inizio e quello registrato (DEC-155). L'orario concordato non cambia: si salva quello previsto e il server dice se il ritardo si
// assorbe, se fa mancare un orario o se mette a rischio il turno, per questa visita e per quelle dopo nello stesso giro.
import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { Messaggio, Selezione } from "../componenti/moduli";
import { CampoR } from "../richieste/campi";
import { aOraLocale } from "../richieste/modello";
import { oraSede } from "../richieste/pianModello";
import { segnalaRitardo, type EsitoRitardo, type NuovoRitardo } from "../scenari/api";
import Scenari from "../scenari/Scenari";
import { ESITO_RITARDO, MOTIVI_RITARDO } from "../scenari/testi";
import type { Problema } from "../operatori/api";
import { daOraLocale } from "../trasferimenti/ora";
import type { VisitaDettaglio } from "./api";
import type { ContestoHub } from "./contesto";
import { testoErroreHub } from "./testi";

const PER_CODICE: Record<string, string> = {
  istante_non_valido: "gli orari non vanno bene: l'inizio non può essere prima di quello previsto, la fine deve venire dopo l'inizio e il ritardo non può superare le 12 ore.",
  visita_non_modificabile: "questa visita è annullata, conclusa o appena cambiata. Chiudi e riapri la visita.",
  evento_duplicato: "questo invio risulta già registrato con dati diversi. Chiudi e riapri la visita.",
  conflitto_concorrente: "un'altra operazione sta usando lo stesso giro. Riprova tra poco.",
};
const spiega = (p: Problema, azione: string) => {
  const t = p.campi.map((c) => PER_CODICE[c.codice]).find(Boolean) ?? PER_CODICE[p.code];
  return t ? `Errore: ${t}` : testoErroreHub(p, azione);
};

export default function Ritardo({ ctx, visita: v, suSegnalato, suFatto, suChiudi, suInvio }: {
  ctx: ContestoHub; visita: VisitaDettaglio;
  /** Il server ha registrato il ritardo: la pagina rilegga i dati, il pannello resta per mostrare l'esito. */
  suSegnalato(): void;
  suFatto(testo: string): void; suChiudi(rileggi: boolean): void; suInvio(attivo: boolean): void;
}) {
  const { client, tenantId, siteId, fuso, fallimento } = ctx;
  const uid = useId();
  const da = v.delay?.expected_start ?? v.expected_start;
  /** Gia cominciata: resta da dire solo la fine. */
  const iniziata = v.execution?.started_at ?? null;
  const a = v.delay?.expected_end ?? new Date(Date.parse(iniziata ?? v.expected_start) + v.duration_s * 1000).toISOString();
  const [inizio, setInizio] = useState(() => aOraLocale(iniziata ?? da, fuso));
  const [fine, setFine] = useState(() => aOraLocale(a, fuso));
  const [motivo, setMotivo] = useState<NuovoRitardo["reason"] | "">("");
  const [errori, setErrori] = useState<{ inizio?: string; fine?: string; motivo?: string }>({});
  const [errore, setErrore] = useState<string | undefined>();
  const [invio, setInvio] = useState(false);
  const [esito, setEsito] = useState<EsitoRitardo | null>(null);
  const [cerca, setCerca] = useState(false);
  /** Lo stesso id finche l'invio non riesce: ripetere dopo un errore di rete non crea un doppione. */
  const evento = useRef({ id: crypto.randomUUID(), corpo: "" });
  const viva = useRef(true);
  const titolo = useRef<HTMLHeadingElement>(null);
  const titoloEsito = useRef<HTMLHeadingElement>(null);
  const suInvioRef = useRef(suInvio);
  suInvioRef.current = suInvio;
  useEffect(() => { viva.current = true; titolo.current?.focus(); return () => { viva.current = false; suInvioRef.current(false); }; }, []);
  useEffect(() => { if (esito) titoloEsito.current?.focus(); }, [esito]);

  /** Spostando l'inizio la fine lo segue con la stessa durata: si corregge solo se serve. */
  function sposta(x: string) {
    const prima = daOraLocale(inizio, fuso);
    const f = daOraLocale(fine, fuso);
    const dopo = daOraLocale(x, fuso);
    if (prima.tipo === "ok" && f.tipo === "ok" && dopo.tipo === "ok" && f.istante > prima.istante) setFine(aOraLocale(new Date(f.istante + dopo.istante - prima.istante).toISOString(), fuso));
    setInizio(x);
    setErrori({});
  }

  async function invia(ev: FormEvent) {
    ev.preventDefault();
    if (invio) return;
    const i = daOraLocale(inizio, fuso);
    const f = daOraLocale(fine, fuso);
    const err: typeof errori = {};
    if (i.tipo === "errore") err.inizio = "scrivi un'ora valida.";
    if (f.tipo === "errore") err.fine = "scrivi un'ora valida.";
    else if (i.tipo === "ok" && f.istante <= i.istante) err.fine = "la fine deve essere dopo l'inizio.";
    if (!motivo) err.motivo = "scegli il motivo.";
    setErrori(err);
    if (i.tipo === "errore" || f.tipo === "errore" || !motivo || Object.keys(err).length) {
      document.getElementById(`${uid}-${err.inizio ? "da" : err.fine ? "a" : "m"}`)?.focus();
      return setErrore("Errore: controlla i campi segnati. Il ritardo non è stato inviato.");
    }
    const corpo = { ...(iniziata ? {} : { expected_start: i.iso }), expected_end: f.iso, reason: motivo };
    if (evento.current.corpo && evento.current.corpo !== JSON.stringify(corpo)) evento.current.id = crypto.randomUUID();
    evento.current.corpo = JSON.stringify(corpo);
    setErrore(undefined);
    setInvio(true);
    suInvio(true);
    const e = await segnalaRitardo({ client, tenantId, siteId }, v.id, { ...corpo, client_event_id: evento.current.id });
    suInvio(false);
    if (!viva.current) return;
    setInvio(false);
    if (e.tipo !== "ok") return setErrore(fallimento(e, "La segnalazione del ritardo", spiega));
    setEsito(e.dati);
    suSegnalato();
  }

  const colpite = esito?.visits.filter((x) => x.state !== "assorbito").map((x) => x.visit_id) ?? [];
  return (
    <section className="anteprima" aria-labelledby={`${uid}-t`}>
      <h4 id={`${uid}-t`} tabIndex={-1} ref={titolo}>{iniziata ? "Dire quando finirà" : "Segnalare un ritardo"}</h4>
      {!esito && (
        <form className="modulo modulo-largo" noValidate aria-labelledby={`${uid}-t`} onSubmit={(ev) => void invia(ev)}>
          <p>{iniziata ? `La visita è cominciata alle ${oraSede(iniziata, fuso)}: puoi dire quando finirà, anche prima del previsto. ` : ""}L'orario concordato col paziente non cambia. Il sistema ricalcola quando arriverà la squadra, qui e alle visite dopo. Se il ritardo è rientrato, scrivi di nuovo l'orario di prima.</p>
          <Messaggio testo={errore} />
          <fieldset disabled={invio} className="filtri">
            <legend>Orari previsti, nell'ora della sede</legend>
            {!iniziata && <CampoR id={`${uid}-da`} etichetta="Inizio previsto" tipo="datetime-local" valore={inizio} errore={errori.inizio} suCambio={sposta} />}
            <CampoR id={`${uid}-a`} etichetta="Fine prevista" tipo="datetime-local" valore={fine} errore={errori.fine} suCambio={(x) => { setFine(x); setErrori({}); }} />
            <Selezione id={`${uid}-m`} etichetta={iniziata ? "Motivo" : "Motivo del ritardo"} valore={motivo} vuota="Scegli il motivo" errore={errori.motivo} opzioni={MOTIVI_RITARDO} suCambio={(x) => { setMotivo(MOTIVI_RITARDO.find((m) => m.valore === x)?.valore ?? ""); setErrori({}); }} />
          </fieldset>
          <div className="azioni sezione">
            <button type="submit" className="primaria" disabled={invio}>{invio ? "Invio in corso…" : iniziata ? "Salva la fine prevista" : "Segnala il ritardo"}</button>
            <button type="button" disabled={invio} onClick={() => suChiudi(errore !== undefined)}>Chiudi senza segnalare</button>
          </div>
        </form>
      )}
      {esito && (
        <>
          <h5 id={`${uid}-e`} tabIndex={-1} ref={titoloEsito}>{esito.changed ? "Fatto: orari aggiornati" : "Questi orari erano già noti: nulla è cambiato"}</h5>
          <p className={esito.outcome === "assorbito" ? "messaggio ok" : "messaggio attenzione"}>{esito.outcome === "assorbito" ? "" : "Attenzione: "}{ESITO_RITARDO[esito.outcome]}.</p>
          <table>
            <caption>Da questa visita alla fine del giro.</caption>
            <thead><tr><th scope="col">Visita</th><th scope="col">Orario previsto</th><th scope="col" className="numero">Ritardo</th><th scope="col">Esito</th></tr></thead>
            <tbody>{esito.visits.map((x, i) => (
              <tr key={x.visit_id}><th scope="row">{x.visit_id === v.id ? "Questa visita" : `Visita dopo, numero ${i}`}</th><td className="numeri">{oraSede(x.expected_start, fuso)}–{oraSede(x.expected_end, fuso)}</td><td className="numero">{x.delay_minutes} min</td><td>{ESITO_RITARDO[x.state]}</td></tr>
            ))}</tbody>
          </table>
          {!esito.reorganization_needed && esito.outcome !== "assorbito" && <p>Il ritardo è entro la tolleranza della sede: non serve riorganizzare. Se puoi, avvisa i pazienti.</p>}
          {esito.reorganization_needed && !esito.scenario_search && !cerca && (
            <>
              <p>Il ritardo supera la tolleranza della sede.</p>
              <div className="azioni"><button type="button" onClick={() => setCerca(true)}>Cerca come riorganizzare</button></div>
            </>
          )}
          {esito.reorganization_needed && (esito.scenario_search || cerca) && (
            <Scenari ctx={ctx} avvio={esito.scenario_search ? { t: "pronta", ricerca: esito.scenario_search } : { t: "cerca", corpo: { visit_ids: colpite.length ? colpite : [v.id] } }}
              titolo="Riorganizzare le visite dopo il ritardo" suInvio={suInvio} suConfermato={suFatto} suChiudi={suChiudi} />
          )}
          <div className="azioni sezione"><button type="button" onClick={() => suChiudi(false)}>Chiudi il ritardo</button></div>
        </>
      )}
    </section>
  );
}
