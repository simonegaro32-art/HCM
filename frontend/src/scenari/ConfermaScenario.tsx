// Uno scenario nel dettaglio e la sua conferma (W-STA-004, W-HUB-005, UI-RES-03): prima e dopo per ogni visita, che cosa resta
// da sistemare, chi sentire. Vale tutto insieme o niente: non si toglie una visita. Una Idempotency-Key per invio, riusata se si
// ripete dopo una risposta incerta. Una verifica per ogni paziente a cui cambia l'orario, un'approvazione per ogni cambio di mezzo.
import { useEffect, useId, useRef, useState } from "react";
import { Messaggio, Selezione } from "../componenti/moduli";
import type { Nomi } from "../conflitti/api";
import { canonico, creaGestoreChiave } from "../richieste/api";
import { CampoR, ErroreCampo } from "../richieste/campi";
import { aOraLocale } from "../richieste/modello";
import { MOTIVI, testoBlocco } from "../richieste/modTesti";
import { erroreVerifica, intervallo, oraSede, verificaVuota, type BozzaVerifica } from "../richieste/pianModello";
import { CANALI, ESITI } from "../richieste/pianTesti";
import { daOraLocale, quandoSede } from "../trasferimenti/ora";
import { confermaScenario, type CambioScenario, type CorpoConferma, type EsitoConferma, type Scenario, type Visite } from "./api";
import { cominciata, type ContestoScenari } from "./Scenari";
import { GIA_FATTO, TESTO_INCERTO, testoErroreScenari, testoMotivoVisita } from "./testi";

type Mezzo = Scenario["vehicle_changes"][number];
const chiaveMezzo = (m: Mezzo) => `${m.operator_id}:${m.other_vehicle_id}:${m.other_departure}`;
const NEGATA = "Senza il sì di questo paziente lo scenario non si può confermare: scegline un altro.";

export default function ConfermaScenario({ ctx, scenario: s, nomi, visite, nomeVisita, suConfermato, suChiudi, suInvio }: {
  ctx: ContestoScenari; scenario: Scenario; nomi: Nomi; visite: Visite; nomeVisita(id: string): string;
  suConfermato(e: EsitoConferma): void; suChiudi(rileggi: boolean): void; suInvio(attivo: boolean): void;
}) {
  const { fuso } = ctx;
  const uid = useId();
  const [motivo, setMotivo] = useState<CorpoConferma["reason_code"] | "">("");
  const [bozze, setBozze] = useState<Record<string, BozzaVerifica>>({});
  const [approvati, setApprovati] = useState<ReadonlySet<string>>(new Set());
  const [errori, setErrori] = useState<Record<string, string>>({});
  const [errore, setErrore] = useState<string | undefined>();
  const [violazioni, setViolazioni] = useState<string[]>([]);
  const [invio, setInvio] = useState(false);
  /** Invio senza risposta certa: campi bloccati, si ripete lo stesso invio o si chiude rileggendo. */
  const [incerto, setIncerto] = useState(false);
  /** Il server ha rifiutato lo scenario: ripetere non serve, va cercato di nuovo. */
  const [finito, setFinito] = useState<"no" | "vecchio" | "fatto">("no");
  const chiavi = useRef(creaGestoreChiave());
  const viva = useRef(true);
  const titolo = useRef<HTMLHeadingElement>(null);
  const suInvioRef = useRef(suInvio);
  suInvioRef.current = suInvio;
  useEffect(() => { viva.current = true; titolo.current?.focus(); return () => { viva.current = false; suInvioRef.current(false); }; }, []);

  const nomeOp = (id: string) => nomi.operatori[id] ?? "operatore non in elenco";
  const nomeVe = (id: string) => nomi.veicoli[id] ?? "non in elenco";
  const cambi = s.changes.slice().sort((a, b) => (a.change.proposed_start < b.change.proposed_start ? -1 : 1));
  const daSentire = cambi.filter((c) => c.patient_verification_required);
  const chi = (c: CambioScenario) => (c.visit_id ? nomeVisita(c.visit_id) : "La visita urgente nuova");
  const breve = (c: CambioScenario) => (c.visit_id ? (visite[c.visit_id]?.nome ?? `la visita delle ${oraSede(c.previous_start ?? c.change.proposed_start, fuso)}`) : "il paziente della visita urgente");
  const squadra = (ids: string[]) => [...new Set(ids)].map(nomeOp).join(", ");

  const cambia = (id: string, parte: Partial<BozzaVerifica>) => {
    setBozze((b) => ({ ...b, [id]: { ...(b[id] ?? verificaVuota()), ...parte } }));
    setErrori(({ [id]: _tolto, ...resto }) => resto);
  };

  async function conferma() {
    if (invio || finito !== "no") return;
    const err: Record<string, string> = {};
    if (!motivo) err["motivo"] = "Scegli il motivo della riorganizzazione.";
    for (const c of daSentire) {
      const e = erroreVerifica(bozze[c.change.occurrence_id], fuso, Date.now(), NEGATA);
      if (e) err[c.change.occurrence_id] = e;
    }
    if (s.vehicle_changes.some((m) => !approvati.has(chiaveMezzo(m)))) err["mezzi"] = "Approva ogni cambio di veicolo, oppure scegli un altro scenario.";
    setErrori(err);
    if (Object.keys(err).length || !motivo) {
      setErrore("Errore: controlla i campi segnati. Nessuna conferma è stata inviata.");
      const i = daSentire.findIndex((c) => err[c.change.occurrence_id]);
      const b = bozze[daSentire[i]?.change.occurrence_id ?? ""];
      document.getElementById(`${uid}-${err["motivo"] ? "mot" : err["mezzi"] ? "mz0" : `${!b?.canale ? "can" : b.esito !== "accettato" ? "esi" : "qua"}${i}`}`)?.focus();
      return;
    }
    const corpo: CorpoConferma = {
      reason_code: motivo,
      patient_verifications: daSentire.flatMap((c) => {
        const b = bozze[c.change.occurrence_id];
        const o = b && daOraLocale(b.quando, fuso);
        return b?.canale && b.esito && o?.tipo === "ok" ? [{ occurrence_id: c.change.occurrence_id, channel: b.canale, outcome: b.esito, declared_at: o.iso }] : [];
      }),
      approved_vehicle_changes: s.vehicle_changes
        .filter((m, i, tutti) => tutti.findIndex((x) => x.operator_id === m.operator_id && x.other_vehicle_id === m.other_vehicle_id) === i)
        .map((m) => ({ operator_id: m.operator_id, other_vehicle_id: m.other_vehicle_id })),
    };
    setErrore(undefined);
    setViolazioni([]);
    setInvio(true);
    suInvio(true);
    const e = await confermaScenario(ctx, s.id, s.digest, corpo, chiavi.current.per({ scenario: s.id, digest: s.digest, corpo: canonico(corpo) }));
    if (e.tipo === "ok") { suInvio(false); return suConfermato(e.dati); } // sempre, anche se questo pannello non c'e piu
    if (!viva.current) { if (e.tipo === "scaduta") ctx.fallimento(e, "La conferma"); return; }
    setInvio(false);
    // rete persa o errore del server: puo essere stata salvata. Dopo un invio incerto un rifiuto generico non dice nulla del primo.
    const nonProva = e.tipo === "scaduta" || (e.tipo === "problema" && (e.problema.stato === 403 || e.problema.code === "conflitto_concorrente"));
    if (e.tipo === "rete" || (e.tipo === "problema" && e.problema.stato >= 500) || (incerto && nonProva)) {
      if (e.tipo === "scaduta") ctx.fallimento(e, "La conferma");
      setIncerto(true);
      return setErrore(TESTO_INCERTO);
    }
    suInvio(false);
    setIncerto(false);
    const testo = ctx.fallimento(e, "La conferma");
    if (e.tipo !== "problema") return setErrore(testo);
    setErrore(testoErroreScenari(e.problema, "La conferma"));
    setViolazioni((e.problema.violazioni ?? []).map((v) => v.codice));
    if (GIA_FATTO.has(e.problema.code)) setFinito("fatto");
    else if ([404, 412].includes(e.problema.stato) || (e.problema.stato === 409 && !["conflitto_concorrente", "cambio_mezzo_da_approvare"].includes(e.problema.code))) setFinito("vecchio");
  }

  const fermo = invio || incerto || finito !== "no";
  const inCorso = s.unresolved.filter(cominciata);
  const irrisolte = s.unresolved.filter((x) => !cominciata(x));
  const rileggi = incerto || finito === "fatto";
  return (
    <section aria-labelledby={`${uid}-t`}>
      <h5 id={`${uid}-t`} tabIndex={-1} ref={titolo}>Scenario {s.rank}: che cosa cambia</h5>
      <div className="scorrevole" role="region" aria-label={`Visite dello scenario ${s.rank}`} tabIndex={0}>
        <table>
          <caption>Le visite dello scenario, prima e dopo.</caption>
          <thead><tr><th scope="col">Visita</th><th scope="col">Orario</th><th scope="col">Operatori</th><th scope="col">Veicolo</th></tr></thead>
          <tbody>{cambi.map((c) => {
            const dopo = c.change;
            const prima = c.previous_start && c.visit_id;
            return (
              <tr key={dopo.occurrence_id}>
                <th scope="row">{chi(c)}</th>
                <td>{c.start_changed || !prima ? <><strong>{intervallo(dopo, fuso)}</strong>{prima && <><br />Prima: {quandoSede(c.previous_start!, fuso)}</>}</> : <>{intervallo(dopo, fuso)}<br />Non cambia</>}</td>
                <td>{c.operators_changed || !prima ? <><strong>{squadra(dopo.assignments.map((a) => a.operator_id))}</strong>{prima && <><br />Prima: {squadra(c.previous_operator_ids)}</>}</> : <>{squadra(dopo.assignments.map((a) => a.operator_id))}<br />Non cambiano</>}</td>
                <td>{c.vehicle_changed || !prima ? <><strong>{nomeVe(dopo.vehicle_id)}</strong>{prima && c.previous_vehicle_id && <><br />Prima: {nomeVe(c.previous_vehicle_id)}</>}</> : <>{nomeVe(dopo.vehicle_id)}<br />Non cambia</>}</td>
              </tr>
            );
          })}</tbody>
        </table>
      </div>
      {inCorso.length > 0 && (
        <>
          <p>Già cominciate, restano come sono:</p>
          <ul>{inCorso.map((x) => <li key={x.visit_id}>{nomeVisita(x.visit_id)}</li>)}</ul>
        </>
      )}
      {irrisolte.length > 0 && (
        <div className="messaggio attenzione">
          <p>Attenzione: queste visite restano confermate com'erano ma non si possono fare. Vanno sistemate a mano:</p>
          <ul>{irrisolte.map((x) => <li key={x.visit_id}>{nomeVisita(x.visit_id)}{x.reason_codes.length ? `. ${x.reason_codes.map(testoMotivoVisita).join("; ")}` : ""}</li>)}</ul>
        </div>
      )}
      {s.affected_visit_ids.length > 0 && <p>Si aggiorna anche il giro di {s.affected_visit_ids.length === 1 ? "un'altra visita" : `altre ${s.affected_visit_ids.length} visite`}: orario, persone e veicolo restano gli stessi, cambiano solo i tragitti.</p>}

      <form className="modulo modulo-largo" aria-labelledby={`${uid}-f`} noValidate onSubmit={(ev) => { ev.preventDefault(); void conferma(); }}>
        <h6 id={`${uid}-f`}>Conferma dello scenario {s.rank}</h6>
        <p className="aiuto">Si conferma tutto insieme. Se intanto una sola di queste visite è cambiata, il server rifiuta e non cambia nulla.</p>
        <fieldset disabled={fermo}>
          <legend>Motivo e accordo coi pazienti</legend>
          <Selezione id={`${uid}-mot`} etichetta="Motivo della riorganizzazione" valore={motivo} vuota="Scegli il motivo" errore={errori["motivo"]} opzioni={MOTIVI}
            suCambio={(v) => { setMotivo(MOTIVI.find((m) => m.valore === v)?.valore ?? ""); setErrori(({ motivo: _tolto, ...resto }) => resto); }} />
          {s.vehicle_changes.map((m, i) => (
            <div className="campo" key={`${chiaveMezzo(m)}-${i}`}>
              <input id={`${uid}-mz${i}`} type="checkbox" checked={approvati.has(chiaveMezzo(m))} {...(errori["mezzi"] ? { "aria-describedby": `${uid}-mze`, "aria-invalid": true } : {})}
                onChange={(ev) => setApprovati((x) => { const n = new Set(x); if (ev.target.checked) n.add(chiaveMezzo(m)); else n.delete(chiaveMezzo(m)); if (s.vehicle_changes.every((y) => n.has(chiaveMezzo(y)))) setErrori(({ mezzi: _tolto, ...resto }) => resto); return n; })} />
              <label htmlFor={`${uid}-mz${i}`}>Approvo il cambio di veicolo in sede: {nomeOp(m.operator_id)} nello stesso turno usa anche il veicolo {nomeVe(m.other_vehicle_id)} ({oraSede(m.other_departure, fuso)}–{oraSede(m.other_return, fuso)})</label>
            </div>
          ))}
          <ErroreCampo id={`${uid}-mze`} testo={errori["mezzi"]} />
          {daSentire.length === 0 ? <p>Nessun orario cambia: non serve sentire i pazienti.</p> : daSentire.map((c, i) => {
            const id = c.change.occurrence_id;
            const b = bozze[id] ?? verificaVuota();
            return (
              <fieldset key={id} className="filtri">
                <legend>Verifica con {breve(c)}: {intervallo(c.change, fuso)}</legend>
                <Selezione id={`${uid}-can${i}`} etichetta="Come hai sentito il paziente" valore={b.canale} vuota="Scegli il canale" errore={!b.canale ? errori[id] : undefined} opzioni={CANALI} suCambio={(v) => cambia(id, { canale: CANALI.find((x) => x.valore === v)?.valore ?? "" })} />
                <Selezione id={`${uid}-esi${i}`} etichetta="Risposta del paziente" valore={b.esito} vuota="Scegli l'esito" errore={b.canale && b.esito !== "accettato" ? errori[id] : undefined} opzioni={ESITI} suCambio={(v) => cambia(id, { esito: ESITI.find((x) => x.valore === v)?.valore ?? "" })} />
                <CampoR id={`${uid}-qua${i}`} etichetta="Quando hai sentito il paziente" tipo="datetime-local" valore={b.quando} errore={b.canale && b.esito === "accettato" ? errori[id] : undefined} suCambio={(v) => cambia(id, { quando: v })} aiuto="Ora della sede; al massimo 72 ore fa, non nel futuro." />
                <div className="azioni"><button type="button" onClick={() => cambia(id, { quando: aOraLocale(new Date().toISOString(), fuso) })}>Usa l'ora attuale</button></div>
              </fieldset>
            );
          })}
        </fieldset>
        <Messaggio testo={errore} />
        {violazioni.length > 0 && <ul>{[...new Set(violazioni)].map((v) => <li key={v}>{testoBlocco(v)}</li>)}</ul>}
        <div className="azioni sezione">
          {finito === "no" && <button type="submit" className="primaria" disabled={invio}>{invio ? "Conferma in corso…" : "Conferma lo scenario"}</button>}
          <button type="button" disabled={invio} onClick={() => suChiudi(rileggi)}>{rileggi ? "Chiudi e rileggi" : "Chiudi questo scenario"}</button>
        </div>
        {invio && <p role="status">Attendi la risposta del server: nulla è ancora cambiato.</p>}
      </form>
    </section>
  );
}
