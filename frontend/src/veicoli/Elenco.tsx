// Elenco e calendario settimanale dei veicoli della sede (UI-RES-06): per ogni giorno il veicolo e «Libero» o mostra i
// fermi con motivo e orari nel fuso della sede. Il filtro di stato e la settimana sono sempre visibili; nessun dato della
// settimana o del filtro precedente resta a schermo durante il caricamento.
import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import { Messaggio, Selezione } from "../componenti/moduli";
import { elencoVeicoli, type FiltriVeicoli, type Veicolo } from "./api";
import { fasciaNelGiorno, lunedi, nomeGiorno, oggiSede, piuGiorni, settimana } from "./calendario";
import type { ContestoVeicoli } from "./contesto";
import { testoMotivo, testoStato, TESTO_RETE } from "./testi";

type Caricamento = "carico" | "ok" | "errore";

export default function Elenco({ ctx, suApri, suNuovo, aggiornato }: { ctx: ContestoVeicoli; suApri(id: string): void; suNuovo(): void; aggiornato: number }) {
  const { client, tenantId, siteId, fuso, fallimento } = ctx;
  const id = useId();
  const [stato, setStato] = useState("");
  const [primo, setPrimo] = useState(() => lunedi(oggiSede(Date.now(), fuso)));
  const [righe, setRighe] = useState<Veicolo[]>([]);
  const [seguente, setSeguente] = useState<string | null>(null);
  const [quando, setQuando] = useState<string | undefined>();
  const [caricamento, setCaricamento] = useState<Caricamento>("carico");
  const [errore, setErrore] = useState<string | undefined>();
  const [piu, setPiu] = useState(false);
  const attivo = useRef(true);
  const generazione = useRef(0);
  const fallimentoRef = useRef(fallimento);
  fallimentoRef.current = fallimento;
  const suNegatoRef = useRef(ctx.suNegato);
  suNegatoRef.current = ctx.suNegato;
  const giorni = useMemo(() => settimana(primo, fuso), [primo, fuso]);

  const filtri = useCallback((cursore?: string): FiltriVeicoli => ({
    stato: stato === "attivo" || stato === "non_attivo" ? (stato as FiltriVeicoli["stato"]) : undefined,
    da: new Date(giorni[0]!.inizio).toISOString(),
    a: new Date(giorni[6]!.fine).toISOString(),
    cursore,
  }), [stato, giorni]);

  useEffect(() => {
    const c = new AbortController();
    attivo.current = true;
    generazione.current += 1;
    setCaricamento("carico");
    setErrore(undefined);
    setRighe([]);
    setSeguente(null);
    setPiu(false);
    elencoVeicoli(client, tenantId, siteId, filtri(), c.signal).then(
      (e) => {
        if (c.signal.aborted) return;
        if (e.tipo === "ok") {
          setRighe(e.dati.items);
          setSeguente(e.dati.next);
          setQuando(e.dati.asOf);
          setCaricamento("ok");
        } else {
          if (e.tipo === "problema" && e.problema.stato === 403) suNegatoRef.current();
          setErrore(e.tipo === "rete" ? TESTO_RETE("L'elenco") : fallimentoRef.current(e, "Il caricamento dell'elenco"));
          setCaricamento("errore");
        }
      },
      () => undefined,
    );
    return () => { attivo.current = false; c.abort(); };
  }, [client, tenantId, siteId, filtri, aggiornato]);

  async function altri() {
    if (!seguente || piu) return;
    setPiu(true);
    const mia = generazione.current;
    const e = await elencoVeicoli(client, tenantId, siteId, filtri(seguente));
    if (!attivo.current || mia !== generazione.current) return;
    setPiu(false);
    if (e.tipo === "ok") {
      setRighe((r) => [...r, ...e.dati.items.filter((n) => !r.some((x) => x.id === n.id))]);
      setSeguente(e.dati.next);
    } else setErrore(e.tipo === "rete" ? TESTO_RETE("Il caricamento") : fallimento(e, "Il caricamento"));
  }

  const ora = quando ? new Intl.DateTimeFormat("it-IT", { timeStyle: "short", timeZone: fuso }).format(new Date(quando)) : undefined;
  const titoloSettimana = `${nomeGiorno(giorni[0]!.data)} – ${nomeGiorno(giorni[6]!.data)}`;
  return (
    <section aria-labelledby={`${id}-titolo`}>
      <h3 id={`${id}-titolo`}>Veicoli e calendario dei fermi</h3>
      <div className="filtri" role="group" aria-label="Filtri dell'elenco">
        <Selezione id={`${id}-stato`} etichetta="Stato" valore={stato} suCambio={setStato} vuota="Tutti" opzioni={[{ valore: "attivo", testo: "Attivo" }, { valore: "non_attivo", testo: "Non attivo" }]} />
        <div className="campo" role="group" aria-label="Settimana">
          <span>Settimana: {titoloSettimana}</span>
          <div className="azioni">
            <button type="button" onClick={() => setPrimo((p) => piuGiorni(p, -7))}>Settimana precedente</button>
            <button type="button" onClick={() => setPrimo(lunedi(oggiSede(Date.now(), fuso)))}>Questa settimana</button>
            <button type="button" onClick={() => setPrimo((p) => piuGiorni(p, 7))}>Settimana successiva</button>
          </div>
        </div>
      </div>
      <div className="azioni sezione"><button type="button" className="primaria" onClick={suNuovo}>Nuovo veicolo</button></div>
      <Messaggio testo={errore} />
      {caricamento === "carico" && <p role="status">Caricamento dei veicoli…</p>}
      {caricamento === "ok" && righe.length === 0 && (
        <p role="status">{stato ? "Nessun veicolo corrisponde al filtro. Cambia o togli il filtro." : "Non c'è ancora nessun veicolo in questa sede. Usa «Nuovo veicolo» per aggiungere il primo."}</p>
      )}
      {righe.length > 0 && (
        <table>
          <caption>Veicoli della sede, settimana {titoloSettimana}{ora ? ` (aggiornato alle ${ora})` : ""}. Orari nel fuso della sede.</caption>
          <thead><tr>
            <th scope="col">Codice</th><th scope="col">Targa</th><th scope="col">Stato</th><th scope="col">Adesso</th>
            {giorni.map((g) => <th scope="col" key={g.data}>{nomeGiorno(g.data)}</th>)}
            <th scope="col">Azioni</th>
          </tr></thead>
          <tbody>
            {righe.map((v) => (
              <tr key={v.id}>
                <th scope="row">{v.code}</th>
                <td>{v.plate ?? "Nessuna"}</td>
                <td>{testoStato(v.status)}</td>
                <td>{v.status !== "attivo" ? "Non utilizzabile" : v.available_now ? "Disponibile" : "Fermo"}</td>
                {giorni.map((g) => {
                  const fasce = v.unavailability.map((f) => ({ f, testo: fasciaNelGiorno(f, g, fuso) })).filter((x) => x.testo);
                  return (
                    <td key={g.data}>
                      {v.status !== "attivo" ? "—" : fasce.length === 0 ? "Libero" : fasce.map((x) => <span key={x.f.id}>Fermo: {testoMotivo(x.f.reason_code)}, {x.testo}<br /></span>)}
                    </td>
                  );
                })}
                <td><button type="button" onClick={() => suApri(v.id)}>Apri {v.code}</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {seguente && <button type="button" disabled={piu} onClick={() => void altri()}>{piu ? "Caricamento…" : "Mostra altri veicoli"}</button>}
    </section>
  );
}
