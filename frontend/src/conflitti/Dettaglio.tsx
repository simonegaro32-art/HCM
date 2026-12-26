// Dettaglio di un conflitto (UI-VIS-11): cosa lo ha causato, la visita con la fattibilita di adesso (distinta dalla
// conferma), «Cerca rimedi» (al piu tre anteprime, nulla di salvato),
// «Usa questo rimedio» e «Modifica la visita» (sempre dalla modifica assistita, con la sua conferma) e «Segna verificato» con un passo di conferma.
import { useEffect, useId, useRef, useState } from "react";
import type { Client } from "../api/client";
import { Messaggio } from "../componenti/moduli";
import type { Esito } from "../operatori/api";
import { intervallo, oraSede } from "../richieste/pianModello";
import type { EsitoModifica } from "../richieste/modApi";
import Modifica from "../richieste/Modifica";
import Scenari from "../scenari/Scenari";
import { quandoSede } from "../trasferimenti/ora";
import { cercaRimedi, segnaVerificato, type Conflitto, type Nomi, type Rimedi, type Rimedio } from "./api";
import { altriMotivi, AVVISO_CONFERMA, AVVISO_RIMEDI, eScadenza, FATTIBILITA, RISOLUZIONE, testoCausa, TIPO_RIMEDIO } from "./testi";

export interface PropsDettaglio {
  client: Client;
  tenantId: string;
  siteId: string;
  fuso: string;
  conflitto: Conflitto;
  nomi: Nomi;
  fallimento(e: Exclude<Esito<unknown>, { tipo: "ok" }>, azione: string): string;
  suVerificato(c: Conflitto): void;
  /** Dopo la risposta 200 di una modifica (o della prima conferma) partita da qui. */
  suModificata(e: EsitoModifica, visita: boolean): void;
  /** Dopo la conferma di uno scenario partito da qui. */
  suRiorganizzata(testo: string): void;
  /** Una conferma potrebbe essere arrivata senza risposta: rilegge l'elenco. */
  suRileggi(): void;
  /** Mentre la verifica e in volo la pagina non cambia dettaglio: l'esito non deve andare perso. */
  suInvio(attivo: boolean): void;
  suApriRichiesta?: ((id: string) => void) | undefined;
  suChiudi(): void;
}

export const risorsa = (c: Conflitto, nomi: Nomi): string => {
  const parti = [
    ...(c.operator_id ? [`Operatore ${nomi.operatori[c.operator_id] ?? "non in elenco"}`] : []),
    ...(c.vehicle_id ? [`Veicolo ${nomi.veicoli[c.vehicle_id] ?? "non in elenco"}`] : []),
  ];
  return parti.join(", ") || "Nessuna in particolare";
};

export default function Dettaglio({ client, tenantId, siteId, fuso, conflitto: c, nomi, fallimento, suVerificato, suModificata, suRiorganizzata, suRileggi, suInvio, suApriRichiesta, suChiudi }: PropsDettaglio) {
  const uid = useId();
  const [rimedi, setRimedi] = useState<Rimedi | null>(null);
  const [occupato, setOccupato] = useState<"rimedi" | "verifica" | null>(null);
  const [errore, setErrore] = useState<string | undefined>();
  const [chiede, setChiede] = useState(false);
  const [modifica, setModifica] = useState<{ da?: Rimedio["change"]; n: number } | null>(null);
  const [scenari, setScenari] = useState(false);
  const [inInvio, setInInvio] = useState(false);
  const aperture = useRef(0); // ogni apertura riparte da capo
  const viva = useRef(true);
  const titolo = useRef<HTMLHeadingElement>(null);
  const titoloRimedi = useRef<HTMLHeadingElement>(null);
  useEffect(() => { viva.current = true; titolo.current?.focus(); return () => { viva.current = false; }; }, []);
  useEffect(() => { if (rimedi) titoloRimedi.current?.focus(); }, [rimedi]);

  async function cerca() {
    if (occupato) return;
    setOccupato("rimedi");
    setErrore(undefined);
    setRimedi(null);
    setModifica(null);
    setScenari(false);
    const e = await cercaRimedi(client, tenantId, siteId, c.id);
    if (!viva.current) return;
    setOccupato(null);
    if (e.tipo === "ok") setRimedi(e.dati);
    else setErrore(fallimento(e, "La ricerca dei rimedi"));
  }

  async function verifica() {
    if (occupato) return;
    setOccupato("verifica");
    setErrore(undefined);
    suInvio(true);
    const e = await segnaVerificato(client, tenantId, siteId, c.id, c.version);
    suInvio(false);
    if (e.tipo === "ok") return suVerificato(e.dati);
    if (!viva.current) return;
    setOccupato(null);
    setChiede(false);
    setErrore(fallimento(e, "La verifica"));
  }

  const fermo = occupato !== null || inInvio;
  const apri = (da?: Rimedio["change"]) => { setScenari(false); setModifica({ ...(da ? { da } : {}), n: (aperture.current += 1) }); };
  const aperto = c.state === "aperto";
  const altri = altriMotivi(c);
  const richiesta = c.request_id;
  return (
    <section className="anteprima" aria-labelledby={`${uid}-t`}>
      <h3 id={`${uid}-t`} tabIndex={-1} ref={titolo}>Conflitto: {testoCausa(c.cause_code)}</h3>
      <dl className="riepilogo">
        <div><dt>Risorsa:</dt> <dd>{risorsa(c, nomi)}</dd></div>
        {altri.length > 0 && <div><dt>Altri motivi:</dt> <dd>{altri.join("; ")}</dd></div>}
        {c.visit_id && <div><dt>Visita confermata:</dt> <dd>{c.agreed_start ? quandoSede(c.agreed_start, fuso) : "orario non disponibile"}</dd></div>}
        {c.feasibility_state && <div><dt>Fattibilità di adesso:</dt> <dd>{FATTIBILITA[c.feasibility_state]}</dd></div>}
        {!c.visit_id && c.occurrence_id && <div><dt>Visita:</dt> <dd>non ancora confermata, da pianificare</dd></div>}
        <div><dt>Segnalato il:</dt> <dd>{quandoSede(c.detected_at, fuso)}{c.occurrences > 1 ? `, ripetuto ${c.occurrences} volte (l'ultima il ${quandoSede(c.last_seen_at, fuso)})` : ""}</dd></div>
        {c.resolved_at && <div><dt>Chiuso il:</dt> <dd>{quandoSede(c.resolved_at, fuso)}{c.resolution_code ? `. ${RISOLUZIONE[c.resolution_code]}` : ""}</dd></div>}
      </dl>
      {c.visit_id && aperto && <p className="aiuto">{AVVISO_CONFERMA}</p>}
      <Messaggio testo={errore} />
      <div className="azioni sezione">
        {aperto && c.occurrence_id && <button type="button" className="primaria" disabled={fermo} onClick={() => void cerca()}>{occupato === "rimedi" ? "Ricerca in corso…" : "Cerca rimedi"}</button>}
        {aperto && c.visit_id && <button type="button" disabled={fermo} onClick={() => apri()}>Modifica la visita</button>}
        {aperto && c.visit_id && c.feasibility_state !== "fattibile" && !scenari && <button type="button" disabled={fermo} onClick={() => { setModifica(null); setScenari(true); }}>Riorganizza il giro</button>}
        {aperto && !eScadenza(c.cause_code) && !chiede && <button type="button" disabled={fermo} onClick={() => setChiede(true)}>Segna verificato</button>}
        {richiesta && suApriRichiesta && <button type="button" disabled={fermo} onClick={() => suApriRichiesta(richiesta)}>Apri la richiesta</button>}
        <button type="button" disabled={fermo} onClick={suChiudi}>Chiudi il dettaglio</button>
      </div>
      {aperto && eScadenza(c.cause_code) && <p>Questo avviso si chiude da solo quando la visita viene confermata o la scadenza cambia. Per pianificarla apri la richiesta.</p>}
      {chiede && (
        <div className="conferma" role="group" aria-label="Conferma della verifica">
          <p>{c.visit_id ? "Il server ricontrolla la visita: il conflitto si chiude solo se la visita è di nuovo fattibile o se è già conclusa." : "Confermi di aver controllato questa segnalazione? Il conflitto si chiude e resta nello storico."}</p>
          <div className="azioni">
            <button type="button" className="primaria" disabled={fermo} onClick={() => void verifica()}>{occupato === "verifica" ? "Controllo in corso…" : "Conferma la verifica"}</button>
            <button type="button" disabled={fermo} onClick={() => setChiede(false)}>Non chiudere ora</button>
          </div>
        </div>
      )}
      {rimedi && (
        <section aria-labelledby={`${uid}-r`}>
          <h4 id={`${uid}-r`} tabIndex={-1} ref={titoloRimedi}>Rimedi trovati: {rimedi.remedies.length}</h4>
          <p className="aiuto">Controllo delle {oraSede(rimedi.as_of, fuso)}, orari nell'ora della sede.</p>
          {rimedi.remedies.length > 0 && <p className="messaggio attenzione">Attenzione: {AVVISO_RIMEDI}</p>}
          {rimedi.remedies.length === 0 && (
            <p role="status">{rimedi.feasibility_state === "fattibile"
              ? "La visita adesso è fattibile così com'è: non serve un rimedio. Puoi segnare il conflitto come verificato."
              : `In questo controllo non è stato trovato un altro veicolo, operatore o orario adatto.${rimedi.feasibility_state === "da_verificare" ? " Alcuni dati non sono completi, quindi il controllo può non averli considerati tutti." : ""}${rimedi.reason_codes.length ? ` Motivi: ${rimedi.reason_codes.map(testoCausa).join("; ")}.` : ""} Cambia turni o veicoli e cerca di nuovo.`}</p>
          )}
          {rimedi.remedies.length > 0 && (
            <ol className="slot">
              {rimedi.remedies.map((r, i) => (
                <li key={`${r.kind}-${i}`}>
                  <strong>{TIPO_RIMEDIO[r.kind]}</strong>
                  <ul>
                    <li>Visita: {intervallo(r.change, fuso)}</li>
                    <li>Partenza dalla sede {oraSede(r.change.planned_departure, fuso)}, rientro {oraSede(r.change.planned_return, fuso)}</li>
                    <li>Veicolo {nomi.veicoli[r.change.vehicle_id] ?? "non in elenco"}</li>
                    <li>Equipaggio: {r.change.assignments.map((a) => `${nomi.operatori[a.operator_id] ?? "operatore non in elenco"} (${a.member_role})`).join(", ")}</li>
                  </ul>
                  <button type="button" disabled={fermo} aria-label={`Usa il rimedio ${i + 1}: ${TIPO_RIMEDIO[r.kind].toLowerCase()}`} onClick={() => apri(r.change)}>Usa questo rimedio</button>
                </li>
              ))}
            </ol>
          )}
        </section>
      )}
      {scenari && c.visit_id && (
        <Scenari ctx={{ client, tenantId, siteId, fuso, fallimento }} avvio={{ t: "cerca", corpo: { visit_ids: [c.visit_id] } }} titolo="Riorganizzare il giro di questa visita"
          suInvio={(x) => { setInInvio(x); suInvio(x); }} suConfermato={(testo) => { setScenari(false); suRiorganizzata(testo); }}
          suChiudi={(rileggi) => { setScenari(false); if (rileggi) suRileggi(); }} />
      )}
      {modifica && (c.visit_id || modifica.da) && (
        <Modifica
          key={modifica.n}
          ctx={{ client, tenantId, siteId, fuso, fallimento }}
          bersaglio={c.visit_id ? { visitId: c.visit_id } : { occurrenceId: modifica.da!.occurrence_id }}
          da={modifica.da}
          bloccata={occupato !== null}
          etichetta={c.agreed_start ? quandoSede(c.agreed_start, fuso) : modifica.da ? intervallo(modifica.da, fuso) : "visita"}
          nomi={nomi}
          suInvio={(attivo) => { setInInvio(attivo); suInvio(attivo); }}
          suConfermata={(e) => { setModifica(null); suModificata(e, !!c.visit_id); }}
          suChiudi={(rileggi) => { setModifica(null); if (rileggi) suRileggi(); }}
        />
      )}
    </section>
  );
}
