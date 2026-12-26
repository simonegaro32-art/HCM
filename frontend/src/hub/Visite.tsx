// Calendario e tabella delle visite (W-HUB-002, UI-PLN-01/02/03/05): lo STESSO insieme di visite in due forme, con date,
// filtri, ricerca e visita scelta condivisi. Chi la usa: l'Amministrativo alla scrivania, tutto il giorno. Il calendario fa
// vedere le giornate, la tabella e l'alternativa completa per tastiera e lettori di schermo. Nessun trascinamento: un
// orario si cambia solo dal dettaglio, con anteprima e conferma.
import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import type { Client } from "../api/client";
import { Messaggio, Selezione } from "../componenti/moduli";
import { leggiNomi, type Nomi } from "../conflitti/api";
import { CampoR } from "../richieste/campi";
import { oraSede, ritardoPrevisto } from "../richieste/pianModello";
import { dataIt, PRIORITA, testoPriorita } from "../richieste/testi";
import { nomeGiorno, oggiSede } from "../veicoli/calendario";
import { elencoViste, leggiVisite, type Visita, type VisiteLette, type Vista } from "./api";
import { useHub, type Vai } from "./contesto";
import DettaglioVisita from "./DettaglioVisita";
import { avvisoTelefoni, chiusa, COLONNE, SENZA_PAZIENTE, statoVisita, testoFattibilita } from "./testi";
import Viste from "./Viste";
import { conData, conLayout, daVista, giorniDi, intervalloDi, nomeOperatori, ordina, partenza, passa, sposta, TUTTE, type Colonna, type Impostazioni } from "./vista";

const NUMERICHE: ReadonlySet<Colonna> = new Set(["durata"]);
const problema = (v: Visita) => v.confirmation_state === "confermata" && !chiusa(v) && (v.open_conflicts > 0 || v.feasibility_state !== "fattibile");

/** Per chi ascolta: prima cio che e gia successo, altrimenti se si puo fare. */
const daDire = (v: Visita) => (statoVisita(v) === "Confermata" ? testoFattibilita(v) : problema(v) ? `${statoVisita(v).toLowerCase()}, ${testoFattibilita(v)}` : statoVisita(v).toLowerCase());

export default function Visite({ client, vai, iniziale, suInvio }: { client: Client; vai: Vai; /** Visita da aprire subito, con l'eventuale bozza. */ iniziale?: { id: string; bozza?: string | undefined } | undefined; /** Una conferma e in viaggio: non si cambia pagina. */ suInvio?(attivo: boolean): void }) {
  const ctx = useHub(client);
  const { tenantId, siteId, fuso } = ctx;
  const uid = useId();
  const [imp, setImp] = useState<Impostazioni | null>(null);
  const [viste, setViste] = useState<Vista[]>([]);
  const [errViste, setErrViste] = useState<string | undefined>();
  const [sceltaVista, setSceltaVista] = useState("");
  const [dati, setDati] = useState<(VisiteLette & { da: string; a: string }) | null>(null);
  const [errore, setErrore] = useState<string | undefined>();
  const [carico, setCarico] = useState(true);
  const [giro, setGiro] = useState(0);
  const [nomi, setNomi] = useState<Nomi>({ operatori: {}, veicoli: {} });
  const [aperta, setAperta] = useState<{ id: string; bozza?: string | undefined; daFuori: boolean } | null>(iniziale ? { ...iniziale, daFuori: true } : null);
  const [inInvio, setInInvio] = useState(false);
  const invio = useCallback((x: boolean) => { setInInvio(x); suInvio?.(x); }, [suInvio]);
  const origine = useRef<HTMLElement | null>(null);
  const ctxRef = useRef(ctx);
  ctxRef.current = ctx;
  const conIniziale = useRef(iniziale !== undefined).current;

  // Prima le viste salvate: quella «che si apre da sola» decide le prime date, cosi non si caricano due periodi.
  useEffect(() => {
    const c = new AbortController();
    void elencoViste(ctxRef.current, c.signal).then((e) => {
      if (c.signal.aborted) return;
      const ora = Date.now();
      if (e.tipo !== "ok") {
        setErrViste(ctxRef.current.fallimento(e, "La lettura delle viste salvate"));
        return setImp((x) => x ?? partenza(ora, fuso));
      }
      setViste(e.dati.items);
      const p = conIniziale ? undefined : e.dati.items.find((x) => x.is_default);
      setImp((x) => x ?? (p ? daVista(p, ora, fuso) : partenza(ora, fuso)));
      if (p) setSceltaVista(p.id);
    }, () => undefined);
    void leggiNomi(client, tenantId, siteId, c.signal).then((n) => { if (!c.signal.aborted) setNomi(n); }, () => undefined);
    return () => c.abort();
  }, [client, tenantId, siteId, fuso, conIniziale]);

  const periodo = imp ? intervalloDi(imp) : null;
  const da = periodo?.da;
  const a = periodo?.a;
  useEffect(() => {
    if (!da || !a) return;
    const c = new AbortController();
    setCarico(true);
    void leggiVisite(ctxRef.current, da, a, c.signal).then((e) => {
      if (c.signal.aborted) return;
      setCarico(false);
      if (e.tipo === "ok") { setDati({ ...e.dati, da, a }); setErrore(undefined); return; }
      setErrore(ctxRef.current.fallimento(e, "Il caricamento delle visite"));
      if (e.tipo === "problema") setDati(null);
    }, () => undefined);
    return () => c.abort();
  }, [da, a, giro]);

  const cambia = useCallback((parte: Partial<Impostazioni>) => setImp((x) => x && { ...x, ...parte }), []);
  const apri = (id: string) => { origine.current = document.activeElement instanceof HTMLElement ? document.activeElement : null; setAperta({ id, daFuori: false }); };
  const chiudi = () => { setAperta(null); setTimeout(() => { if (origine.current?.isConnected) origine.current.focus(); }, 0); };

  const oggi = oggiSede(Date.now(), fuso);
  // dati di un altro periodo (caricamento in corso o fallito): non si mostrano sotto le date nuove
  const attuali = dati && dati.da === da && dati.a === a ? dati : null;
  const righe = useMemo(() => (imp && attuali ? ordina(attuali.items.filter((v) => passa(v, imp)), imp.ordine) : []), [imp, attuali]);
  const nascosteConProblemi = useMemo(() => (imp && attuali ? attuali.items.filter((v) => problema(v) && !passa(v, imp)).length : 0), [imp, attuali]);
  const cronologiche = useMemo(() => ordina(righe, { column: "inizio", direction: "asc" }), [righe]);

  if (!imp) return <p role="status">Caricamento delle viste salvate…</p>;
  const normale = partenza(Date.now(), fuso);
  const filtrato = imp.stato !== normale.stato || !!(imp.fattibilita || imp.priorita || imp.operatore || imp.veicolo || imp.testo);
  const togli = () => cambia({ stato: normale.stato, fattibilita: "", priorita: "", operatore: "", veicolo: "", testo: "" });
  const scegliVista = (id: string) => {
    setSceltaVista(id);
    const v = viste.find((x) => x.id === id);
    if (v) setImp(daVista(v, Date.now(), fuso));
  };
  const salvata = (v: Vista, applica: boolean) => {
    setSceltaVista(v.id);
    if (applica) setImp(daVista(v, Date.now(), fuso));
  };
  const conQuella = (o: Record<string, string>, scelto: string) => [...Object.entries(o).map(([valore, testo]) => ({ valore, testo })).sort((x, y) => x.testo.localeCompare(y.testo, "it")), ...(scelto && !o[scelto] ? [{ valore: scelto, testo: "Non più in elenco" }] : [])];
  const prevista = (v: Visita) => { const r = v.confirmation_state === "confermata" ? ritardoPrevisto(v, fuso) : undefined; return r ? ` (prevista alle ${r.ora})` : ""; };
  const cella = (v: Visita, c: Colonna) => {
    if (c === "inizio") return `${dataIt(oggiSede(Date.parse(v.agreed_start), fuso))}, ${oraSede(v.agreed_start, fuso)}${prevista(v)}`;
    if (c === "durata") return Math.round(v.duration_s / 60);
    if (c === "paziente") return v.patient_name ?? SENZA_PAZIENTE;
    if (c === "prestazione") return v.service_name;
    if (c === "operatori") return nomeOperatori(v);
    if (c === "veicolo") return v.vehicle?.code ?? "Non visibile";
    if (c === "priorita") return v.priority === "urgente" ? "Urgente (!)" : testoPriorita(v.priority);
    if (c === "stato") return `${statoVisita(v)}${avvisoTelefoni(v) ? `. ${avvisoTelefoni(v)}` : ""}`;
    return testoFattibilita(v);
  };
  const nomeVisita = (v: Visita) => `Apri la visita del ${dataIt(oggiSede(Date.parse(v.agreed_start), fuso))} alle ${oraSede(v.agreed_start, fuso)}${prevista(v)}, ${v.patient_name ?? SENZA_PAZIENTE}`;
  // settimana: una colonna per giorno; giorno: una colonna per veicolo (chi viaggia insieme sta insieme)
  const colonne = imp.layout === "settimana"
    ? giorniDi(imp).map((g) => ({ k: g, titolo: `${nomeGiorno(g)}${g === oggi ? " (oggi)" : ""}`, visite: cronologiche.filter((v) => oggiSede(Date.parse(v.agreed_start), fuso) === g) }))
    : [...new Map(cronologiche.map((v) => [v.vehicle?.id ?? "", v.vehicle?.code ?? "non visibile"]))].sort((x, y) => x[1].localeCompare(y[1], "it", { numeric: true })).map(([k, code]) => ({ k, titolo: `Veicolo ${code}`, visite: cronologiche.filter((v) => (v.vehicle?.id ?? "") === k) }));
  const testoPeriodo = imp.layout === "settimana" ? `Settimana dal ${dataIt(da!)} al ${dataIt(a!)}` : `Giorno ${nomeGiorno(da!)}`;

  return (
    <section aria-labelledby={`${uid}-t`}>
      <h2 id={`${uid}-t`}>Visite</h2>
      <Messaggio testo={errViste} />
      <Viste ctx={ctx} imp={imp} viste={viste} scelta={sceltaVista} suViste={setViste} suScelta={scegliVista} suSalvata={salvata} suRipristina={() => { setSceltaVista(""); setImp(partenza(Date.now(), fuso)); }} />
      <form role="search" aria-label="Date e filtri delle visite" onSubmit={(e) => e.preventDefault()}>
        <fieldset className="filtri">
          <legend>Date</legend>
          <Selezione id={`${uid}-lay`} etichetta="Mostra" valore={imp.layout} suCambio={(v) => setImp(conLayout(imp, v === "giorno" ? "giorno" : "settimana", oggi))} opzioni={[{ valore: "settimana", testo: "Una settimana" }, { valore: "giorno", testo: "Un giorno" }]} />
          <CampoR id={`${uid}-data`} etichetta="Vai alla data" tipo="date" valore={imp.data} suCambio={(v) => { if (/^\d{4}-\d{2}-\d{2}$/.test(v)) setImp(conData(imp, v)); }} />
          <div className="azioni">
            <button type="button" onClick={() => setImp(sposta(imp, -1))}>{imp.layout === "settimana" ? "Settimana prima" : "Giorno prima"}</button>
            <button type="button" onClick={() => setImp(conData(imp, oggi))}>Oggi</button>
            <button type="button" onClick={() => setImp(sposta(imp, 1))}>{imp.layout === "settimana" ? "Settimana dopo" : "Giorno dopo"}</button>
          </div>
        </fieldset>
        <fieldset className="filtri">
          <legend>Filtri</legend>
          <Selezione id={`${uid}-st`} etichetta="Stato" valore={imp.stato} vuota="Tutte" suCambio={(v) => cambia({ stato: v as Impostazioni["stato"] })} opzioni={[{ valore: "confermata", testo: "Confermate" }, { valore: "annullata", testo: "Annullate" }]} />
          <Selezione id={`${uid}-fa`} etichetta="Fattibilità" valore={imp.fattibilita} vuota="Tutte" suCambio={(v) => cambia({ fattibilita: v as Impostazioni["fattibilita"] })} opzioni={[{ valore: "fattibile", testo: "Fattibile" }, { valore: "non_fattibile", testo: "Non fattibile" }, { valore: "da_verificare", testo: "Da verificare" }]} />
          <Selezione id={`${uid}-pr`} etichetta="Priorità" valore={imp.priorita} vuota="Tutte" suCambio={(v) => cambia({ priorita: v as Impostazioni["priorita"] })} opzioni={PRIORITA} />
          <Selezione id={`${uid}-op`} etichetta="Operatore" valore={imp.operatore} vuota="Tutti" suCambio={(v) => cambia({ operatore: v })} opzioni={conQuella(nomi.operatori, imp.operatore)} />
          <Selezione id={`${uid}-ve`} etichetta="Veicolo" valore={imp.veicolo} vuota="Tutti" suCambio={(v) => cambia({ veicolo: v })} opzioni={conQuella(nomi.veicoli, imp.veicolo)} />
          <CampoR id={`${uid}-q`} etichetta="Trova fra queste visite" valore={imp.testo} suCambio={(v) => cambia({ testo: v })} aiuto="Paziente, prestazione, operatore o veicolo. Non si salva nelle viste." />
          <div className="azioni">
            <button type="button" disabled={!filtrato} onClick={togli}>Togli i filtri</button>
            <button type="button" disabled={carico} onClick={() => setGiro((n) => n + 1)}>Aggiorna</button>
          </div>
        </fieldset>
        <details className="sezione">
          <summary>Colonne e ordine della tabella</summary>
          <fieldset>
            <legend>Colonne visibili</legend>
            {TUTTE.map((c) => (
              <label key={c} className="opzione"><input type="checkbox" checked={imp.colonne.includes(c)} disabled={imp.colonne.length === 1 && imp.colonne.includes(c)}
                onChange={(e) => cambia({ colonne: TUTTE.filter((x) => (x === c ? e.target.checked : imp.colonne.includes(x))) })} />{COLONNE[c]}</label>
            ))}
          </fieldset>
          <div className="filtri">
            <Selezione id={`${uid}-ord`} etichetta="Ordina per" valore={imp.ordine.column} suCambio={(v) => cambia({ ordine: { ...imp.ordine, column: v as Colonna } })} opzioni={TUTTE.map((c) => ({ valore: c, testo: COLONNE[c] }))} />
            <Selezione id={`${uid}-ver`} etichetta="Verso" valore={imp.ordine.direction} suCambio={(v) => cambia({ ordine: { ...imp.ordine, direction: v === "desc" ? "desc" : "asc" } })} opzioni={[{ valore: "asc", testo: "Crescente" }, { valore: "desc", testo: "Decrescente" }]} />
          </div>
        </details>
      </form>

      <Messaggio testo={errore} />
      <p role="status">{carico ? "Caricamento delle visite…" : attuali ? `${testoPeriodo}: ${righe.length} ${righe.length === 1 ? "visita" : "visite"}${righe.length !== attuali.items.length ? ` su ${attuali.items.length}` : ""}. Aggiornato alle ${oraSede(attuali.asOf, fuso)}.` : `${testoPeriodo}: dati non disponibili.`}</p>
      {attuali?.parziale && <p className="messaggio attenzione">Attenzione: le visite di questo periodo sono troppe, l'elenco è parziale. Scegli un giorno solo.</p>}
      {nascosteConProblemi > 0 && (
        <div className="messaggio attenzione">
          <p>Attenzione: i filtri nascondono {nascosteConProblemi === 1 ? "una visita con un problema" : `${nascosteConProblemi} visite con problemi`} in questo periodo.</p>
          <button type="button" onClick={togli}>Togli i filtri e mostrale</button>
        </div>
      )}
      {attuali && righe.length === 0 && <p>{attuali.items.length === 0 ? "Nessuna visita in questo periodo. Le visite nascono confermando una proposta dalla pagina Richieste." : "Nessuna visita corrisponde ai filtri: cambiali o toglili."}</p>}

      {attuali && righe.length > 0 && (
        <>
          <h3 id={`${uid}-cal`}>Calendario</h3>
          <div className="calendario" role="region" aria-labelledby={`${uid}-cal`} tabIndex={0}>
            {colonne.map((c) => (
              <section key={c.k} className="calendario-colonna" aria-label={c.titolo}>
                <h4>{c.titolo}</h4>
                {c.visite.length === 0 ? <p className="aiuto">Nessuna visita</p> : (
                  <ol>{c.visite.map((v) => (
                    <li key={v.id}>
                      <button type="button" className={problema(v) ? "visita visita-problema" : v.confirmation_state === "annullata" ? "visita visita-annullata" : "visita"} aria-pressed={aperta?.id === v.id} aria-label={`${nomeVisita(v)}, ${daDire(v)}${avvisoTelefoni(v) ? `, ${avvisoTelefoni(v)}` : ""}`} disabled={inInvio} onClick={() => apri(v.id)}>
                        <strong>{oraSede(v.agreed_start, fuso)}–{oraSede(new Date(Date.parse(v.agreed_start) + v.duration_s * 1000).toISOString(), fuso)}</strong>
                        {prevista(v) && <span>Prevista alle {ritardoPrevisto(v, fuso)!.ora}</span>}
                        <span>{v.patient_name ?? SENZA_PAZIENTE}</span>
                        <span>{v.service_name}</span>
                        <span>{nomeOperatori(v)}{imp.layout === "settimana" && v.vehicle ? `, ${v.vehicle.code}` : ""}</span>
                        {problema(v) && <span>{testoFattibilita(v)}</span>}
                        {statoVisita(v) !== "Confermata" && <span>{statoVisita(v)}</span>}
                        {avvisoTelefoni(v) && <span>{avvisoTelefoni(v)}</span>}
                        {v.priority === "urgente" && <span>Urgente (!)</span>}
                      </button>
                    </li>
                  ))}</ol>
                )}
              </section>
            ))}
          </div>

          <h3 id={`${uid}-tab`}>Tabella</h3>
          <div className="scorrevole" role="region" aria-labelledby={`${uid}-tab`} tabIndex={0}>
            <table>
              <caption>Le stesse visite del calendario, nell'ora della sede.</caption>
              <thead><tr>
                {imp.colonne.map((c) => (
                  <th key={c} scope="col" className={NUMERICHE.has(c) ? "numero" : undefined} aria-sort={imp.ordine.column === c ? (imp.ordine.direction === "asc" ? "ascending" : "descending") : undefined}>{COLONNE[c]}</th>
                ))}
                <th scope="col">Azioni</th>
              </tr></thead>
              <tbody>{righe.map((v) => (
                <tr key={v.id} className={aperta?.id === v.id ? "riga-scelta" : undefined}>
                  {imp.colonne.map((c) => <td key={c} className={NUMERICHE.has(c) ? "numero" : undefined}>{cella(v, c)}</td>)}
                  <td><button type="button" aria-label={nomeVisita(v)} aria-pressed={aperta?.id === v.id} disabled={inInvio} onClick={() => apri(v.id)}>Apri</button></td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        </>
      )}
      {aperta && (
        <DettaglioVisita key={aperta.id} ctx={ctx} id={aperta.id} bozza={aperta.bozza} nomi={nomi} vai={vai} suInvio={invio} suChiudi={chiudi} suCambiata={() => setGiro((n) => n + 1)}
          {...(aperta.daFuori ? { suLetta: (inizio: string) => { setAperta((x) => x && { ...x, daFuori: false }); setImp((x) => x && conData(x, oggiSede(Date.parse(inizio), fuso))); } } : {})} />
      )}
    </section>
  );
}
