// Anteprima e conferma di una proposta (UI-REQ-07, UI-PR-02): la proposta (lettura) e separata dalla verifica col paziente
// (modulo) e dall'esito del server (compare solo dopo la risposta 200). Una Idempotency-Key per invio, riusata nei retry
// dello stesso corpo; If-Match = digest della proposta; 409/412 propongono «Aggiorna proposta». Tutto o niente sulla selezione.
import { useEffect, useId, useRef, useState } from "react";
import { Messaggio, Selezione } from "../componenti/moduli";
import { leggiVisita } from "../hub/api";
import { aOraLocale } from "./modello";
import { creaGestoreChiave, canonico } from "./api";
import { CampoR } from "./campi";
import type { ContestoRichieste } from "./contesto";
import { confermaProposta, leggiProposta, type Cambio, type EsitoConferma, type Proposta } from "./pianApi";
import { costruisciConferma, giroProposto, intervallo, minutiDurata, oraSede, selezioneRimasta, stessoGiro, testoImpatto, verificaVuota, type Bozze, type BozzaVerifica, type ErrorePerOccorrenza } from "./pianModello";
import { AVVISO_PROPOSTA, CANALI, ESITI, GIRO_PARTITO, serveAggiornare, testoErrorePian, TESTO_ATTESA, testoViolazione } from "./pianTesti";
import { TESTO_RETE } from "./testi";
import Urgenza from "./Urgenza";

export interface PropsConferma {
  ctx: ContestoRichieste;
  proposta: Proposta;
  /** Nome leggibile di una occorrenza (data e prestazione). */
  etichetta(occorrenzaId: string, cambio?: Cambio): string;
  nomiOperatori: Record<string, string>;
  nomiVeicoli: Record<string, string>;
  suAggiornata(p: Proposta): void;
  suConfermata(esito: EsitoConferma, p: Proposta): void;
  suChiudi(): void;
  /** Invio della conferma in corso (true) o terminato (false): chi sta sopra blocca le altre azioni. */
  suInvio?(inCorso: boolean): void;
  /** La proposta risulta già confermata: la richiesta e le occorrenze vanno rilette (nessun esito da mostrare). */
  suGiaConfermata?(): void;
}

const RUOLO = { conducente: "conducente", passeggero: "passeggero" } as const;

/** Come, con quale esito e quando si e sentito il paziente: uguale per una visita nuova e per una ritardata. */
function CampiVerifica({ id, n, nome, bozza: b, errore: err, fuso, suCambio, aiuto = "Ora della sede; al massimo 72 ore fa, non nel futuro." }: { id: string; n: string; nome: string; bozza: BozzaVerifica; errore: string | undefined; fuso: string; suCambio(x: Partial<BozzaVerifica>): void; aiuto?: string }) {
  return (
    <div className="filtri">
      <Selezione id={`${id}c${n}`} etichetta={`Canale della verifica, ${nome}`} valore={b.canale} suCambio={(v) => suCambio({ canale: CANALI.find((x) => x.valore === v)?.valore ?? "" })} vuota="Scegli il canale" errore={!b.canale ? err : undefined} opzioni={CANALI.map((x) => ({ valore: x.valore, testo: x.testo }))} />
      <Selezione id={`${id}e${n}`} etichetta={`Esito della verifica, ${nome}`} valore={b.esito} suCambio={(v) => suCambio({ esito: ESITI.find((x) => x.valore === v)?.valore ?? "" })} vuota="Scegli l'esito" errore={b.canale && b.esito !== "accettato" ? err : undefined} opzioni={ESITI.map((x) => ({ valore: x.valore, testo: x.testo }))} />
      <CampoR id={`${id}q${n}`} etichetta={`Quando hai sentito il paziente, ${nome}`} tipo="datetime-local" valore={b.quando} errore={b.canale && b.esito === "accettato" ? err : undefined} suCambio={(v) => suCambio({ quando: v })} aiuto={aiuto} />
      <div className="azioni"><button type="button" onClick={() => suCambio({ quando: aOraLocale(new Date().toISOString(), fuso) })}>Usa l'ora attuale per {nome}</button></div>
    </div>
  );
}

export default function Conferma({ ctx, proposta, etichetta, nomiOperatori, nomiVeicoli, suAggiornata, suConfermata, suChiudi, suInvio, suGiaConfermata }: PropsConferma) {
  const { client, tenantId, siteId, fuso, fallimento } = ctx;
  const uid = useId();
  const [p, setP] = useState<Proposta>(proposta);
  const [selezione, setSelezione] = useState<Set<string>>(() => new Set(proposta.changes.map((c) => c.occurrence_id)));
  const [bozze, setBozze] = useState<Bozze>({});
  const [errOcc, setErrOcc] = useState<ErrorePerOccorrenza>({});
  const [errore, setErrore] = useState<string | undefined>();
  const [violazioni, setViolazioni] = useState<{ occorrenza: string; codice: string }[]>([]);
  const [aggiornare, setAggiornare] = useState(false);
  const [info, setInfo] = useState<string | undefined>();
  const [invio, setInvio] = useState(false);
  const [aggiorno, setAggiorno] = useState(false);
  const [esito, setEsito] = useState<EsitoConferma | null>(null);
  const [rivalutata, setRivalutata] = useState(false);
  const [incerto, setIncerto] = useState(false); // un invio precedente può essere arrivato
  const inviato = useRef<Extract<ReturnType<typeof costruisciConferma>, { ok: true }> | null>(null);
  const chiavi = useRef(creaGestoreChiave());
  const viva = useRef(true);
  const titolo = useRef<HTMLHeadingElement>(null);
  const titoloEsito = useRef<HTMLHeadingElement>(null);
  const fallimentoRef = useRef(fallimento);
  fallimentoRef.current = fallimento;
  const [fuoco, setFuoco] = useState<{ id: string; n: number } | null>(null);
  useEffect(() => { if (fuoco) document.getElementById(fuoco.id)?.focus(); }, [fuoco]);
  useEffect(() => { viva.current = true; titolo.current?.focus(); return () => { viva.current = false; }; }, []);
  useEffect(() => { if (esito) titoloEsito.current?.focus(); }, [esito]);

  // chi chiamare: il nome dei pazienti delle visite ritardate (`null` = non leggibile da questo accesso)
  const [ritardate, setRitardate] = useState<Record<string, string | null>>({});
  const daLeggere = (p.urgent_impacts ?? []).map((i) => i.visit_id).join(" ");
  useEffect(() => {
    if (!daLeggere) return undefined;
    const c = new AbortController();
    void Promise.all(daLeggere.split(" ").map(async (id) => {
      const e = await leggiVisita({ client, tenantId, siteId }, id, c.signal);
      return [id, e.tipo === "ok" ? e.dati.patient_name : null] as const;
    })).then((x) => { if (!c.signal.aborted) setRitardate(Object.fromEntries(x)); });
    return () => c.abort();
  }, [client, tenantId, siteId, daLeggere]);

  const cambi = p.changes.slice().sort((a, b) => (a.proposed_start < b.proposed_start ? -1 : 1));
  const impatti = p.urgent_impacts ?? [];
  const confermabile = p.state === "disponibile" && !esito;
  const fermo = invio || incerto || !confermabile;
  const nomeOp = (id: string) => nomiOperatori[id] ?? "operatore non in elenco";

  function spunta(id: string, v: boolean) {
    setSelezione((s) => { const n = new Set(s); if (v) n.add(id); else n.delete(id); return n; });
    setErrOcc((e) => { const { [id]: _tolto, ...resto } = e; return resto; });
  }
  const cambiaBozza = (id: string, parte: Partial<BozzaVerifica>) => {
    setBozze((b) => ({ ...b, [id]: { ...(b[id] ?? verificaVuota()), ...parte } }));
    setErrOcc((e) => { const { [id]: _tolto, ...resto } = e; return resto; });
  };
  function copiaPrima() {
    const prima = cambi.find((c) => selezione.has(c.occurrence_id));
    const v = prima ? bozze[prima.occurrence_id] : undefined;
    if (!prima || !v) return;
    setBozze((b) => ({ ...b, ...Object.fromEntries(cambi.filter((c) => selezione.has(c.occurrence_id)).map((c) => [c.occurrence_id, { ...v }])) }));
    setErrOcc({});
  }

  async function aggiorna() {
    if (aggiorno || invio) return;
    setAggiorno(true);
    setErrore(undefined);
    setInfo(undefined);
    const e = await leggiProposta(client, tenantId, siteId, p.id);
    if (!viva.current) return;
    setAggiorno(false);
    if (e.tipo !== "ok") { setErrore(e.tipo === "rete" ? TESTO_RETE("L'aggiornamento della proposta") : fallimentoRef.current(e, "L'aggiornamento della proposta")); return; }
    const nuova = e.dati;
    chiavi.current.azzera();
    setIncerto(false);
    setViolazioni([]);
    setErrOcc({});
    setAggiornare(false);
    setSelezione((s) => selezioneRimasta(s, nuova.changes));
    setP(nuova);
    suAggiornata(nuova);
    if (nuova.state === "confermata") suGiaConfermata?.();
    if (nuova.state === "confermata") setInfo("Attenzione: questa proposta risulta già confermata. Aggiorna la richiesta per vedere le visite.");
    else if (nuova.state === "superata") setInfo("Attenzione: questa proposta è superata (scaduta o non più valida). Chiudi l'anteprima e cerca di nuovo.");
    else setInfo(nuova.digest === p.digest ? "La proposta non è cambiata. Controlla i dati e riprova." : "Proposta aggiornata: controlla gli slot e conferma di nuovo. Nessuna visita è stata creata.");
  }

  async function conferma() {
    if (invio || !confermabile) return;
    // dopo un invio incerto i campi sono fermi e si rimanda lo stesso corpo, senza ricontrollarlo: potrebbe essere già arrivato
    const c = incerto && inviato.current ? inviato.current : costruisciConferma(p.changes, selezione, bozze, fuso, Date.now(), impatti);
    if (!c.ok) {
      setErrOcc(c.errori);
      setErrore(c.generale ?? "Errore: controlla la verifica col paziente delle visite segnate: nessuna conferma è stata inviata.");
      setViolazioni([]);
      const primo = [...cambi.map((x, i) => ({ id: x.occurrence_id, n: `${i}` })), ...impatti.map((x, i) => ({ id: x.visit_id, n: `r${i}` }))].find((x) => c.errori[x.id] !== undefined);
      if (primo) {
        const b = bozze[primo.id] ?? verificaVuota();
        setFuoco({ id: `${uid}-${!b.canale ? "c" : b.esito !== "accettato" ? "e" : "q"}${primo.n}`, n: (fuoco?.n ?? 0) + 1 });
      } else setFuoco({ id: `${uid}-s0`, n: (fuoco?.n ?? 0) + 1 });
      return;
    }
    setErrOcc({});
    setErrore(undefined);
    setViolazioni([]);
    setInfo(undefined);
    // una chiave per invio: la stessa se il corpo (e la proposta) non cambiano, nuova altrimenti
    const chiave = chiavi.current.per({ proposta: p.id, digest: p.digest, corpo: canonico(c.corpo) });
    inviato.current = c;
    setInvio(true);
    suInvio?.(true);
    const e = await confermaProposta(client, tenantId, siteId, p.id, p.digest, c.corpo, chiave);
    suInvio?.(false);
    // la risposta 200 va sempre notificata a chi sta sopra, anche se questo componente non e piu montato
    if (e.tipo === "ok") suConfermata(e.dati, p);
    if (!viva.current) return;
    setInvio(false);
    if (e.tipo === "ok") {
      chiavi.current.azzera();
      setEsito(e.dati);
      setRivalutata(e.dati.revalidated);
      return;
    }
    // Rete persa o errore del server: la visita può esserci già. Dopo un invio così, un rifiuto che arriva prima della
    // ricevuta (sessione, permesso, risorse occupate) non dice nulla del primo: mai «nessuna visita è stata creata».
    const nonProva = e.tipo === "scaduta" || (e.tipo === "problema" && (e.problema.stato === 403 || e.problema.code === "conflitto_concorrente"));
    if (e.tipo === "rete" || (e.tipo === "problema" && e.problema.stato >= 500) || (incerto && nonProva)) {
      if (e.tipo === "scaduta") fallimentoRef.current(e, "La conferma");
      setIncerto(true);
      setErrore("Attenzione: il server non ha risposto come doveva. Non sappiamo se la conferma è arrivata. Premi di nuovo «Conferma le visite» tra poco: non crea visite doppie. Oppure chiudi: la pagina rilegge le visite dal server.");
      return;
    }
    setIncerto(false);
    if (e.tipo === "scaduta") { setErrore(fallimentoRef.current(e, "La conferma")); return; }
    setErrore(testoErrorePian(e.problema, "La conferma"));
    setViolazioni(e.problema.violazioni ?? []);
    setAggiornare(serveAggiornare(e.problema));
  }

  return (
    <section className="anteprima" aria-labelledby={`${uid}-t`}>
      <h5 id={`${uid}-t`} tabIndex={-1} ref={titolo}>Anteprima e conferma della proposta {p.rank}</h5>
      <div className="azioni sezione"><button type="button" onClick={() => { suChiudi(); if (incerto) suGiaConfermata?.(); }} disabled={invio}>{incerto ? "Chiudi e rileggi" : "Chiudi l'anteprima"}</button></div>

      <h6>Proposta</h6>
      <p className="messaggio attenzione">Attenzione: {AVVISO_PROPOSTA}</p>
      <dl className="riepilogo">
        <div><dt>Stato della proposta:</dt> <dd>{esito ? "Confermata dal server" : p.state === "disponibile" ? "Non confermata" : p.state === "confermata" ? "Già confermata" : "Superata"}</dd></div>
        <div><dt>Valida fino alle:</dt> <dd>{new Intl.DateTimeFormat("it-IT", { dateStyle: "short", timeStyle: "short", timeZone: fuso }).format(new Date(p.expires_at))}</dd></div>
      </dl>
      {!esito && <Urgenza proposta={p} fuso={fuso} />}
      <Messaggio testo={info} {...(info?.startsWith("Attenzione") ? {} : { tipo: "ok" as const })} />
      <Messaggio testo={errore} />
      {violazioni.length > 0 && (
        <div>
          <p>Occorrenze che il server non accetta più:</p>
          <ul>{violazioni.map((v) => <li key={`${v.occorrenza}-${v.codice}`}>Occorrenza del {etichetta(v.occorrenza, p.changes.find((c) => c.occurrence_id === v.occorrenza))}: {testoViolazione(v.codice)}</li>)}</ul>
        </div>
      )}
      {aggiornare && !esito && <div className="azioni sezione"><button type="button" className="primaria" disabled={aggiorno || invio} onClick={() => void aggiorna()}>{aggiorno ? "Aggiornamento in corso…" : "Aggiorna proposta"}</button></div>}

      {!esito && (
        <form className="modulo modulo-largo" onSubmit={(ev) => { ev.preventDefault(); void conferma(); }} aria-labelledby={`${uid}-f`} noValidate>
          <h6 id={`${uid}-f`}>Occorrenze e verifica col paziente</h6>
          <p className="aiuto">Spunta le occorrenze da confermare: la conferma vale per tutte quelle spuntate o per nessuna. Per ognuna scrivi come e quando hai sentito il paziente: serve che abbia accettato.</p>
          {cambi.map((c, i) => {
            const id = c.occurrence_id;
            const sel = selezione.has(id);
            const b = bozze[id] ?? verificaVuota();
            const nome = etichetta(id, c);
            const err = errOcc[id];
            return (
              <fieldset key={id} disabled={fermo}>
                <legend>Occorrenza del {nome}</legend>
                <p>{intervallo(c, fuso)} · durata {minutiDurata(c)} min · partenza dalla sede {new Intl.DateTimeFormat("it-IT", { timeStyle: "short", timeZone: fuso }).format(new Date(c.planned_departure))}, rientro {new Intl.DateTimeFormat("it-IT", { timeStyle: "short", timeZone: fuso }).format(new Date(c.planned_return))}</p>
                <p>Veicolo {nomiVeicoli[c.vehicle_id] ?? "non leggibile"}. Equipaggio: {c.assignments.map((a) => `${nomeOp(a.operator_id)} (${RUOLO[a.member_role]})`).join(", ") || "nessuno"}.</p>
                {stessoGiro(c, fuso) && <p>{stessoGiro(c, fuso)}{impatti.length ? ": l'orario concordato e la squadra non cambiano, ma chi viene dopo comincia più tardi (vedi sotto)" : ": orario e squadra già confermati non cambiano"}.</p>}
                {giroProposto(c, cambi, fuso) && <p>{giroProposto(c, cambi, fuso)}.{sel && (c.same_route_occurrence_ids ?? []).some((x) => !selezione.has(x)) ? " Non tutte sono spuntate: il giro si ricalcola con quelle che confermi, quindi partenza e rientro possono cambiare. L'orario della visita resta questo." : ""}</p>}
                <div className="campo">
                  <input id={`${uid}-s${i}`} type="checkbox" checked={sel} onChange={(ev) => spunta(id, ev.target.checked)} />
                  <label htmlFor={`${uid}-s${i}`}>Conferma l'occorrenza del {nome}</label>
                </div>
                {sel && (
                  <CampiVerifica id={`${uid}-`} n={`${i}`} nome={nome} bozza={b} errore={err} fuso={fuso} suCambio={(x) => cambiaBozza(id, x)} />
                )}
                {err && !sel && <p className="messaggio errore">Errore: {err}</p>}
              </fieldset>
            );
          })}
          {impatti.length > 0 && <h6>Visite già confermate che ritardano</h6>}
          {impatti.length > 0 && <p className="aiuto">Senti ognuno di questi pazienti e chiedi se il nuovo orario va bene. Se uno non accetta, la proposta non si può confermare.</p>}
          {impatti.map((x, i) => {
            const v = ritardate[x.visit_id];
            const nome = `visita delle ${oraSede(x.agreed_start, fuso)}`;
            return (
              <fieldset key={x.visit_id} disabled={fermo}>
                <legend>{nome[0]!.toUpperCase() + nome.slice(1)}{v ? `, ${v}` : ""}</legend>
                <p>{testoImpatto(x, fuso)}.</p>
                {v === null && <p className="aiuto">Il nome del paziente non è disponibile: aprila dal calendario delle visite per sapere chi chiamare.</p>}
                <CampiVerifica id={`${uid}-`} n={`r${i}`} nome={nome} bozza={bozze[x.visit_id] ?? verificaVuota()} errore={errOcc[x.visit_id]} fuso={fuso} suCambio={(y) => cambiaBozza(x.visit_id, y)} aiuto="Ora della sede, dopo aver visto questa proposta: vale solo se il paziente ha sentito il nuovo orario." />
              </fieldset>
            );
          })}
          <div className="azioni sezione">
            {cambi.length > 1 && <button type="button" disabled={fermo} onClick={copiaPrima}>Copia la prima verifica sulle altre spuntate</button>}
            <button type="submit" className="primaria" disabled={invio || !confermabile}>{invio ? "Conferma in corso…" : "Conferma le visite"}</button>
          </div>
          {invio && <p role="status">{TESTO_ATTESA}</p>}
        </form>
      )}

      {esito && (
        <section className="sezione" aria-labelledby={`${uid}-x`}>
          <h6 id={`${uid}-x`} tabIndex={-1} ref={titoloEsito}>Esito del server</h6>
          <Messaggio tipo="ok" testo={`Fatto: il server ha confermato ${esito.visits.length} ${esito.visits.length === 1 ? "visita" : "visite"} (revisione n. ${esito.revision_no} del calendario).`} />
          {rivalutata && <p className="messaggio attenzione">Attenzione: nel frattempo il calendario era cambiato, quindi il server ha ricontrollato tutta la proposta prima di confermare.</p>}
          <ul>{esito.visits.map((v) => <li key={v.visit_id}>Occorrenza del {etichetta(v.occurrence_id, p.changes.find((c) => c.occurrence_id === v.occurrence_id))}: visita creata</li>)}</ul>
          {impatti.length > 0 && <p>{impatti.length === 1 ? "Una visita già confermata comincia" : `${impatti.length} visite già confermate cominciano`} più tardi: l'orario concordato resta scritto e accanto c'è quello previsto.</p>}
          {esito.route_in_progress && <p className="messaggio attenzione">Attenzione: {GIRO_PARTITO}</p>}
          {p.changes.length > esito.visits.length && <p>Le occorrenze non spuntate restano da pianificare.</p>}
        </section>
      )}
    </section>
  );
}
