// Mappa dei mezzi (W-OPS-009, W-OPS-010, W-VEH-009; DEC-165, DEC-166). Chi la usa: l'ufficio, durante la giornata, per sapere quali
// mezzi sono fuori e quali rientrano tardi. Azione primaria: aprire la visita da sistemare. La posizione è simulata e lo si dice
// sempre; un segnale vecchio non diventa mai «è qui». La squadra è quella prevista: non si segue nessuna persona.
import { useCallback, useEffect, useId, useRef, useState } from "react";
import type { Client } from "../api/client";
import { Messaggio, Selezione } from "../componenti/moduli";
import { useHub } from "../hub/contesto";
import { leggiMappa, RILETTURA_MAPPA_MS, type Mappa as Dati } from "../mappa/api";
import Schema from "../mappa/Schema";
import { oraODi, STATO_TAPPA, testoRientro, testoSegnale } from "../mappa/testi";

export default function Mappa({ client, suNegato, suApriVisita }: { client: Client; suNegato(): void; suApriVisita(id: string): void }) {
  const ctx = useHub(client);
  const uid = useId();
  const [dati, setDati] = useState<Dati | null>(null);
  const [errore, setErrore] = useState<string | undefined>();
  const [negato, setNegato] = useState(false);
  const [mezzo, setMezzo] = useState("");
  const [giro, setGiro] = useState(0);
  const suNegatoRef = useRef(suNegato);
  suNegatoRef.current = suNegato;

  const inCorso = useRef(false);
  const leggi = useCallback((signal: AbortSignal) => {
    inCorso.current = true;
    leggiMappa(ctx, signal).then((e) => {
      if (signal.aborted) return;
      inCorso.current = false;
      if (e.tipo === "ok") { setDati(e.dati); setErrore(undefined); return; }
      if (e.tipo === "problema" && e.problema.stato === 403) { setDati(null); setNegato(true); suNegatoRef.current(); return; }
      setErrore(ctx.fallimento(e, "L'aggiornamento della mappa"));
    }, () => undefined);
  }, [ctx]);
  useEffect(() => {
    let c = new AbortController();
    leggi(c.signal);
    const t = setInterval(() => {
      // la lettura di prima non è ancora finita: senza dirlo i punti sembrerebbero di adesso
      if (inCorso.current) setErrore("Errore: il server non risponde. L'aggiornamento della mappa si riprova da solo.");
      c.abort(); c = new AbortController(); leggi(c.signal); }, RILETTURA_MAPPA_MS);
    return () => { clearInterval(t); c.abort(); };
  }, [leggi, giro]);

  if (negato) {
    return (
      <section aria-labelledby={`${uid}-t`}>
        <h2 id={`${uid}-t`}>Mappa dei mezzi</h2>
        <Messaggio testo="Errore: il tuo accesso non consente di vedere la mappa dei mezzi. Se ti serve, chiedilo alla Direzione." />
      </section>
    );
  }
  const scelto = dati?.vehicles.find((v) => v.vehicle_id === mezzo);
  const inRitardo = dati?.vehicles.filter((v) => v.route?.late || v.route?.conflict).length ?? 0;
  const conGiro = (scelto ? [scelto] : dati?.vehicles ?? []).filter((v) => v.route);
  return (
    <section aria-labelledby={`${uid}-t`}>
      <h2 id={`${uid}-t`}>Mappa dei mezzi</h2>
      <p className="messaggio attenzione"><strong>Posizione simulata (prova).</strong> I punti dei mezzi sono calcolati dal programma, non arrivano da un vero GPS: non usarli per sapere dove si trova qualcuno.</p>
      <Messaggio testo={errore && dati ? `${errore} Qui sotto vedi i dati di prima.` : errore} />
      {!dati && !errore && <p role="status">Caricamento della mappa…</p>}
      {dati && <p>Mezzi in elenco: <strong>{dati.vehicles.length}</strong>. In ritardo: <strong>{inRitardo}</strong>. Aggiornato alle {oraODi(dati.as_of, dati)}.</p>}
      {dati?.vehicles.length === 0 && <p role="status">Nessun mezzo fuori in questo momento. La mappa si riempie quando comincia un giro.</p>}
      {dati && dati.vehicles.length > 0 && (
        <>
          <Selezione id={`${uid}-m`} etichetta="Mezzo da mostrare" valore={scelto ? mezzo : ""} vuota="Tutti i mezzi" suCambio={setMezzo} opzioni={dati.vehicles.map((v) => ({ valore: v.vehicle_id, testo: v.code }))} />
          <div className="azioni"><button type="button" onClick={() => setGiro((n) => n + 1)}>Aggiorna la mappa</button></div>
          <Schema mappa={dati} scelto={scelto} descrizione={`Schema con la sede ${dati.site_name} e ${scelto ? `il mezzo ${scelto.code}` : `${dati.vehicles.length} ${dati.vehicles.length === 1 ? "mezzo" : "mezzi"}`}. Gli stessi dati sono nelle tabelle qui sotto.`} />
          <div className="scorrevole" role="region" aria-label="Elenco dei mezzi" tabIndex={0}>
            <table>
              <caption>Mezzi e rientri.</caption>
              <thead><tr><th scope="col">Mezzo</th><th scope="col">Squadra prevista</th><th scope="col">Segnale simulato</th><th scope="col">Rientro in sede</th></tr></thead>
              <tbody>{(scelto ? [scelto] : dati.vehicles).map((v) => (
                <tr key={v.vehicle_id}>
                  <th scope="row">{v.code}</th>
                  <td>{v.route ? v.route.team.map((p) => p.name).join(", ") || "Non indicata, o non visibile con il tuo accesso" : "Nessun giro adesso"}</td>
                  <td>{testoSegnale(v, dati)}</td>
                  <td>{v.route ? testoRientro(v.route, dati) : "Non previsto"}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
          {conGiro.map((v) => (
            <div key={v.vehicle_id} className="scorrevole" role="region" aria-label={`Giro del mezzo ${v.code}`} tabIndex={0}>
              <table>
                <caption>Giro del mezzo {v.code}, partenza dalla sede prevista alle {oraODi(v.route!.planned_departure, dati)}.</caption>
                <thead><tr><th scope="col">Tappa</th><th scope="col">Paziente</th><th scope="col">Ora concordata</th><th scope="col">Ora attesa</th><th scope="col">Stato</th><th scope="col">Azioni</th></tr></thead>
                <tbody>{v.route!.stops.map((t, i) => (
                  <tr key={t.visit_id}>
                    <td>{i + 1}</td>
                    <th scope="row">{t.patient_name ?? "Nome non visibile"}{!t.coordinates && <div className="aiuto">Senza coordinate: non è sulla mappa.</div>}</th>
                    <td>{oraODi(t.agreed_start, dati)}</td>
                    <td>{oraODi(t.expected_start, dati)}</td>
                    <td>{STATO_TAPPA[t.execution_state]}</td>
                    <td><button type="button" aria-label={`Apri la visita ${i + 1} del mezzo ${v.code}`} onClick={() => suApriVisita(t.visit_id)}>Apri la visita</button></td>
                  </tr>
                ))}</tbody>
              </table>
            </div>
          ))}
        </>
      )}
    </section>
  );
}
