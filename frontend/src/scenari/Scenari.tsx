// Scenari a confronto (W-STA-004, W-STA-010, W-VEH-005, W-HUB-005, UI-RES-03/07). Chi li usa: l'Amministrativo quando un
// operatore manca, un mezzo si ferma o un giro ritarda. Azione primaria: confrontare e aprirne uno. Al piu tre, con le stesse
// voci per tutti: quante visite si sistemano, quante no, quanti pazienti richiamare. Nulla cambia prima della conferma.
import { useCallback, useEffect, useId, useRef, useState } from "react";
import { Messaggio } from "../componenti/moduli";
import { leggiNomi, type Nomi } from "../conflitti/api";
import type { Luogo } from "../hub/api";
import type { Esito } from "../operatori/api";
import { oraSede } from "../richieste/pianModello";
import { TESTO_RETE } from "../richieste/testi";
import { quandoSede } from "../trasferimenti/ora";
import { cercaScenari, leggiScenari, leggiVisiteScenario, type CorpoRicerca, type EsitoConferma, type Ricerca, type Scenario, type Visite } from "./api";
import ConfermaScenario from "./ConfermaScenario";
import { AVVISO_SCENARI, spiegaNessuno, testoErroreScenari, testoMotivoVisita } from "./testi";

export interface ContestoScenari extends Luogo {
  fuso: string;
  /** 401 (esce) e sede non valida (torna alla scelta): ritorna il testo da mostrare. */
  fallimento(e: Exclude<Esito<unknown>, { tipo: "ok" }>, azione: string): string;
}
/** Da dove si parte: una ricerca nuova, una gia fatta dal server (da leggere), una appena ricevuta. */
export type Avvio = { t: "cerca"; corpo: CorpoRicerca } | { t: "leggi"; id: string } | { t: "pronta"; ricerca: Ricerca };

export interface PropsScenari {
  ctx: ContestoScenari;
  avvio: Avvio;
  titolo?: string;
  /** Falso quando la ricerca non si puo rifare da qui (urgenza: si rifa dalla richiesta). */
  ripetibile?: boolean;
  /** Dopo la risposta 200 della conferma, con il testo da mostrare. */
  suConfermato(testo: string, e: EsitoConferma): void;
  /** `rileggi`: una conferma potrebbe essere arrivata: la pagina rilegga i dati. */
  suChiudi(rileggi: boolean): void;
  suInvio?: ((attivo: boolean) => void) | undefined;
}

const quante = (n: number, una: string, tante: string) => `${n} ${n === 1 ? una : tante}`;
/** Una visita gia cominciata resta com'e: non e da sistemare. */
export const cominciata = (x: { reason_codes: string[] }) => x.reason_codes.includes("gia_iniziata");
export const testoFatto = (e: EsitoConferma, s: Pick<Scenario, "unresolved">) => {
  const inCorso = new Set(s.unresolved.filter(cominciata).map((x) => x.visit_id));
  const u = e.unresolved_visit_ids.filter((id) => !inCorso.has(id)).length;
  return `Fatto: riorganizzazione confermata (revisione n. ${e.revision_no} del calendario). ${quante(e.visits.length, "visita sistemata", "visite sistemate")}.${u ? ` Attenzione: ${quante(u, "visita resta", "visite restano")} da sistemare.` : ""}`;
};
/** Le stesse voci per ogni scenario, nello stesso ordine in cui il server li mette in fila. */
export function confronto(s: Scenario) {
  const c = s.changes;
  return {
    sistemate: c.length, irrisolte: s.unresolved.filter((x) => !cominciata(x)).length, telefonate: c.filter((x) => x.patient_verification_required).length,
    orari: c.filter((x) => x.start_changed).length, operatori: c.filter((x) => x.operators_changed).length, veicoli: c.filter((x) => x.vehicle_changed).length, mezzi: s.vehicle_changes.length,
  };
}
const VOCI: [keyof ReturnType<typeof confronto>, string][] = [
  ["sistemate", "Visite sistemate"], ["irrisolte", "Visite che restano da sistemare"], ["telefonate", "Pazienti da sentire"], ["orari", "Visite a un altro orario"],
  ["operatori", "Visite con altri operatori"], ["veicoli", "Visite con un altro veicolo"], ["mezzi", "Cambi di veicolo da approvare"],
];

export default function Scenari({ ctx, avvio, titolo = "Riorganizzare le visite", ripetibile = true, suConfermato, suChiudi, suInvio }: PropsScenari) {
  const { client, tenantId, siteId, fuso } = ctx;
  const uid = useId();
  const [r, setR] = useState<Ricerca | null>(avvio.t === "pronta" ? avvio.ricerca : null);
  const [nomi, setNomi] = useState<Nomi>({ operatori: {}, veicoli: {} });
  const [visite, setVisite] = useState<Visite>({});
  const [occupato, setOccupato] = useState(avvio.t !== "pronta");
  const [inInvio, setInInvio] = useState(false);
  const [errore, setErrore] = useState<string | undefined>();
  const [scelto, setScelto] = useState<Scenario | null>(null);
  const [arrivata, setArrivata] = useState(0); // ogni risposta porta il focus sul risultato
  const viva = useRef(true);
  const intestazione = useRef<HTMLHeadingElement>(null);
  const esito = useRef<HTMLHeadingElement>(null);
  const ctxRef = useRef(ctx);
  ctxRef.current = ctx;
  const avvioRef = useRef(avvio);
  const ultimo = useRef<CorpoRicerca | null>(null); // le visite dell'ultima risposta: servono per riprovare dopo un errore
  if (r && r.affected.length > 0) ultimo.current = { visit_ids: r.affected.map((x) => x.visit_id).slice(0, 20) };

  const carica = useCallback(async (a: Avvio) => {
    if (a.t === "pronta") return;
    setOccupato(true);
    setErrore(undefined);
    setScelto(null);
    const azione = a.t === "cerca" ? "La ricerca degli scenari" : "La lettura degli scenari";
    const e = await (a.t === "cerca" ? cercaScenari(ctxRef.current, a.corpo) : leggiScenari(ctxRef.current, a.id));
    if (!viva.current) return;
    setOccupato(false);
    if (e.tipo === "ok") { setR(e.dati); setArrivata((n) => n + 1); return; }
    if (e.tipo === "rete") return setErrore(TESTO_RETE(azione));
    const testo = ctxRef.current.fallimento(e, azione);
    setErrore(e.tipo === "problema" ? testoErroreScenari(e.problema, azione) : testo);
  }, []);
  useEffect(() => {
    viva.current = true;
    intestazione.current?.focus();
    void carica(avvioRef.current);
    return () => { viva.current = false; };
    // una sola volta: chi la apre su altro usa una `key` diversa
  }, [carica]);
  useEffect(() => { if (arrivata) esito.current?.focus(); }, [arrivata]);
  useEffect(() => {
    const c = new AbortController();
    void leggiNomi(client, tenantId, siteId, c.signal).then((n) => { if (!c.signal.aborted) setNomi(n); }, () => undefined);
    return () => c.abort();
  }, [client, tenantId, siteId]);
  const ids = r ? [...new Set([...r.affected.map((x) => x.visit_id), ...r.scenarios.flatMap((s) => [...s.changes.flatMap((c) => (c.visit_id ? [c.visit_id] : [])), ...s.unresolved.map((x) => x.visit_id)])])].join(" ") : "";
  useEffect(() => {
    if (!ids) return undefined;
    const c = new AbortController();
    void leggiVisiteScenario({ client, tenantId, siteId }, ids.split(" "), c.signal).then((v) => { if (!c.signal.aborted) setVisite(v); }, () => undefined);
    return () => c.abort();
  }, [client, tenantId, siteId, ids]);

  const nomeVisita = (id: string) => {
    const v = visite[id];
    return v ? `${v.nome ?? "Paziente non visibile"}, ${v.prestazione}, ${quandoSede(v.inizio, fuso)}` : v === null ? "Visita non leggibile con il tuo accesso" : "Lettura della visita…";
  };
  // le visite da cercare di nuovo: quelle di questa ricerca
  const ripeti = () => {
    const corpo: CorpoRicerca | null = !ripetibile ? null : avvio.t === "cerca" ? avvio.corpo : ultimo.current;
    return corpo && (() => { setR(null); void carica({ t: "cerca", corpo }); });
  };
  const cercaAncora = ripeti();
  const disponibili = r?.scenarios.filter((s) => s.state === "disponibile") ?? [];
  const mio = r?.scenarios.find((s) => s.state === "confermata");
  const chiudi = () => suChiudi(false);
  return (
    <section className="anteprima" aria-labelledby={`${uid}-t`}>
      <h4 id={`${uid}-t`} tabIndex={-1} ref={intestazione}>{titolo}</h4>
      <div className="azioni sezione">
        {!occupato && cercaAncora && <button type="button" disabled={inInvio} onClick={cercaAncora}>Cerca di nuovo</button>}
        <button type="button" disabled={inInvio} onClick={chiudi}>Chiudi senza cambiare</button>
      </div>
      <Messaggio testo={errore} />
      {occupato && <p role="status">Ricerca degli scenari in corso, può durare qualche secondo: nessuna visita cambia.</p>}
      {r && !occupato && (
        <>
          <h5 id={`${uid}-r`} tabIndex={-1} ref={esito}>{r.scenarios.length === 0 ? "Nessuno scenario trovato" : `Scenari trovati: ${r.scenarios.length}`}</h5>
          <p className="aiuto">Situazione delle {quandoSede(r.reference_at, fuso)}, orari nell'ora della sede.{r.scenarios.length > 0 ? ` ${AVVISO_SCENARI}` : ""}</p>
          {r.affected.length > 0 && (
            <>
              <p>Visite da sistemare:</p>
              <ul>{r.affected.map((x) => <li key={x.visit_id}>{nomeVisita(x.visit_id)}{x.reason_codes.length ? `. ${x.reason_codes.map(testoMotivoVisita).join("; ")}` : ""}</li>)}</ul>
            </>
          )}
          {r.scenarios.length === 0 && <p className="messaggio attenzione">Attenzione: {spiegaNessuno(r)}{r.diagnostic_codes.length ? ` Motivi: ${r.diagnostic_codes.map(testoMotivoVisita).join("; ")}.` : ""}</p>}
          {mio && <p role="status" className="messaggio attenzione">Attenzione: lo scenario {mio.rank} è già stato confermato.</p>}
          {!mio && r.scenarios.length > 0 && disponibili.length === 0 && <p role="status" className="messaggio attenzione">Attenzione: questi scenari sono scaduti, valgono 15 minuti. Cerca di nuovo per averne di aggiornati.</p>}
          {r.result_class === "TIME_LIMIT_FEASIBLE" && r.scenarios.length > 0 && <p>Il tempo di calcolo è finito: questi sono i migliori trovati finora.</p>}
          {r.scenarios.length > 0 && (
            <div className="scorrevole" role="region" aria-label="Scenari a confronto" tabIndex={0}>
              <table>
                <caption>Scenari a confronto. Il primo sistema più visite e cambia meno orari.</caption>
                <thead><tr><th scope="col">Che cosa succede</th>{r.scenarios.map((s) => <th scope="col" className="numero" key={s.id}>Scenario {s.rank}</th>)}</tr></thead>
                <tbody>
                  {VOCI.map(([k, testo]) => <tr key={k}><th scope="row">{testo}</th>{r.scenarios.map((s) => { const n = confronto(s)[k]; return <td className="numero" key={s.id}>{k === "irrisolte" && n > 0 ? <strong>{n} (!)</strong> : n}</td>; })}</tr>)}
                  <tr><th scope="row">Vale fino alle</th>{r.scenarios.map((s) => <td className="numero" key={s.id}>{s.state === "disponibile" ? oraSede(s.expires_at, fuso) : s.state === "confermata" ? "Confermato" : "Scaduto"}</td>)}</tr>
                  <tr><th scope="row">Azioni</th>{r.scenarios.map((s) => <td key={s.id}>{s.state === "disponibile" ? <button type="button" aria-pressed={scelto?.id === s.id} disabled={inInvio} onClick={() => setScelto(s)}>Vedi lo scenario {s.rank}</button> : "Nessuna"}</td>)}</tr>
                </tbody>
              </table>
            </div>
          )}
          {scelto && (
            <ConfermaScenario key={scelto.id} ctx={ctx} scenario={scelto} nomi={nomi} visite={visite} nomeVisita={nomeVisita}
              suInvio={(x) => { setInInvio(x); suInvio?.(x); }} suConfermato={(e) => suConfermato(testoFatto(e, scelto), e)}
              suChiudi={(rileggi) => { setScelto(null); esito.current?.focus(); if (rileggi) suChiudi(true); }} />
          )}
        </>
      )}
    </section>
  );
}
