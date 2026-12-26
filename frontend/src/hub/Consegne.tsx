// Che cosa sanno i telefoni di questa visita (W-OPS-008, W-COM-001, W-COM-002, CON-02; DEC-159, DEC-160). Chi lo usa: l'Amministrativo.
// Chi aveva la visita e non l'ha piu va avvisato: se puo averla ancora sul telefono senza rete, la squadra nuova non comincia finche
// l'ufficio non dice di averci parlato. Sotto, per la squadra di adesso, se la visita e arrivata.
import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { Messaggio, Selezione } from "../componenti/moduli";
import { quandoSede } from "../trasferimenti/ora";
import { verificaAvviso, type Canale, type Passaggio, type VisitaDettaglio } from "./api";
import type { ContestoHub } from "./contesto";
import { CANALI, chiusa, NON_ARRIVATA, testoErroreHub } from "./testi";

const CONSEGNA: Record<VisitaDettaglio["deliveries"][number]["state"], string> = {
  consegnata: "Arrivata al telefono", non_consegnata: "Non ancora arrivata al telefono", aggiornamento_non_consegnato: `${NON_ARRIVATA} (!)`,
};

export default function Consegne({ ctx, visita: v, fermo, suAvvisato, suInvio, suConflitti }: {
  ctx: ContestoHub; visita: VisitaDettaglio; fermo: boolean; suAvvisato(testo: string): void; suInvio(attivo: boolean): void; suConflitti(): void;
}) {
  const { fuso } = ctx;
  // a visita conclusa non c'e piu nessuno da fermare
  const daAvvisare = chiusa(v) ? [] : v.handovers.filter((h) => h.state === "aperto");
  const avvisati = v.handovers.filter((h) => h.state === "comunicato" || h.state === "consegnato");
  // chi c'era prima ha registrato qualcosa: finche e cosi avvisarlo non basta
  const registrata = v.confirmation_state === "confermata" ? v.previous_registration : null;
  if (!registrata && !daAvvisare.length && !avvisati.length && !v.deliveries.length) return null;
  return (
    <>
      {registrata && (
        registrata === "valida" ? <p className="messaggio attenzione">Attenzione: chi aveva la visita prima l'ha già cominciata, e la sua registrazione è stata ritenuta valida. La squadra di adesso non può farla: puoi annullare la visita.</p> : <div className="messaggio attenzione">
          <p>Attenzione: la squadra non può cominciare. Chi aveva la visita prima ha registrato qualcosa dal telefono: forse l'ha già cominciata. Controlla prima la registrazione.</p>
          <button type="button" onClick={suConflitti}>Vedi le registrazioni dal telefono</button>
        </div>
      )}
      {daAvvisare.length > 0 && (
        <section className="avvisi avvisi-aperti" aria-label="Da avvisare">
          <h4>Da avvisare</h4>
          {!registrata && v.assignment_execution_state === "in_attesa_comunicazione" && <p><strong>Attenzione: la squadra nuova non può cominciare</strong> finché chi aveva la visita non sa di non doverla più fare.</p>}
          <ul>{daAvvisare.map((h) => <DaAvvisare key={h.id} ctx={ctx} passaggio={h} fermo={fermo} suAvvisato={suAvvisato} suInvio={suInvio} suConflitti={suConflitti} />)}</ul>
        </section>
      )}
      {v.assignment_execution_state === "non_fattibile" && <p className="messaggio attenzione">Attenzione: l'operatore di prima è stato avvisato, ma la visita non è più fattibile. La squadra non può cominciarla: riorganizza il giro.</p>}
      {avvisati.length > 0 && (
        <ul>{avvisati.map((h) => (
          <li key={h.id}>{h.operator_name} non ha più questa visita: {h.state === "comunicato" && h.verified_at
            ? `avvisato ${CANALI.find((c) => c.valore === h.channel)?.testo.toLowerCase() ?? "dall'ufficio"} da ${h.verified_by_name ?? "un'altra persona"} il ${quandoSede(h.verified_at, fuso)}`
            : `il telefono ha ricevuto la modifica${h.informed_at ? ` il ${quandoSede(h.informed_at, fuso)}` : ""}`}.</li>
        ))}</ul>
      )}
      {v.deliveries.length > 0 && (
        <table>
          <caption>La visita sui telefoni della squadra.</caption>
          <thead><tr><th scope="col">Operatore</th><th scope="col">Sul telefono</th><th scope="col">Dettaglio aperto</th></tr></thead>
          <tbody>{v.deliveries.map((d) => (
            <tr key={d.operator_id}><th scope="row">{d.operator_name}</th><td>{CONSEGNA[d.state]}{d.received_at ? (d.state === "consegnata" ? ` il ${quandoSede(d.received_at, fuso)}` : `. Ha ancora quella del ${quandoSede(d.received_at, fuso)}`) : ""}</td><td>{d.opened ? "Sì" : "No"}</td></tr>
          ))}</tbody>
        </table>
      )}
    </>
  );
}

function DaAvvisare({ ctx, passaggio: h, fermo, suAvvisato, suInvio, suConflitti }: {
  ctx: ContestoHub; passaggio: Passaggio; fermo: boolean; suAvvisato(testo: string): void; suInvio(attivo: boolean): void; suConflitti(): void;
}) {
  const { fuso } = ctx;
  const uid = useId();
  const [aperta, setAperta] = useState(false);
  const [canale, setCanale] = useState<Canale>("telefono");
  const [errore, setErrore] = useState<{ testo: string; registrata: boolean } | undefined>();
  const [invio, setInvio] = useState(false);
  const viva = useRef(true);
  const comando = useRef<HTMLButtonElement>(null);
  const suInvioRef = useRef(suInvio);
  suInvioRef.current = suInvio;
  useEffect(() => { viva.current = true; return () => { viva.current = false; suInvioRef.current(false); }; }, []);
  useEffect(() => { if (aperta) document.getElementById(`${uid}-c`)?.focus(); }, [aperta, uid]);

  async function conferma(ev: FormEvent) {
    ev.preventDefault();
    if (invio) return;
    setErrore(undefined);
    setInvio(true);
    suInvio(true);
    const e = await verificaAvviso(ctx, h.id, canale);
    suInvio(false);
    if (!viva.current) return;
    setInvio(false);
    if (e.tipo !== "ok") return setErrore({ testo: ctx.fallimento(e, "La conferma dell'avviso", testoErroreHub), registrata: e.tipo === "problema" && e.problema.code === "registrazione_da_controllare" });
    const poi = e.dati.assignment_execution_state;
    suAvvisato(`Fatto: ${h.operator_name} risulta avvisato.${poi === "eseguibile" ? " La squadra nuova può cominciare." : poi === "non_fattibile" ? " La visita però non è più fattibile: riorganizza il giro." : ""}`);
  }
  return (
    <li>
      <p><strong>{h.operator_name}</strong> aveva questa visita, ora {h.cause === "annullata" ? "annullata" : "affidata ad altri"} (modifica del {quandoSede(h.created_at, fuso)}). {h.informed_at ? `Il suo telefono ha ricevuto la modifica il ${quandoSede(h.informed_at, fuso)}, ma non basta per esserne sicuri: chiamalo lo stesso.` : "Il suo telefono non ha ancora ricevuto la modifica: chiamalo."}</p>
      {errore && <Messaggio testo={errore.testo} />}
      {errore?.registrata && <div className="azioni"><button type="button" onClick={suConflitti}>Vedi le registrazioni dal telefono</button></div>}
      {aperta ? (
        <form className="modulo" noValidate aria-label={`Confermare l'avviso a ${h.operator_name}`} onSubmit={(ev) => void conferma(ev)}>
          <fieldset disabled={invio}>
            <legend>Hai parlato con {h.operator_name}?</legend>
            <Selezione id={`${uid}-c`} etichetta="Come" valore={canale} opzioni={CANALI} suCambio={(x) => setCanale(CANALI.find((c) => c.valore === x)?.valore ?? "telefono")} aiuto="Conferma solo se sa di non dover più fare questa visita e non l'ha cominciata." />
          </fieldset>
          <div className="azioni">
            <button type="submit" className="primaria" disabled={invio}>{invio ? "Conferma in corso…" : "Conferma: è avvisato"}</button>
            <button type="button" disabled={invio} onClick={() => { setAperta(false); setErrore(undefined); setTimeout(() => comando.current?.focus(), 0); }}>Torna indietro</button>
          </div>
        </form>
      ) : <div className="azioni"><button type="button" ref={comando} disabled={fermo} onClick={() => setAperta(true)}>Ho avvisato {h.operator_name}</button></div>}
    </li>
  );
}
