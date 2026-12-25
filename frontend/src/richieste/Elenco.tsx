// Elenco delle richieste della sede corrente (UI-REQ-02): filtri per stato e priorita sempre visibili, paginazione a cursore.
// Il nome del paziente compare solo se il server lo manda (`patient_display` puo essere null). Nessun filtro nell'URL.
import { useEffect, useId, useRef, useState } from "react";
import { Messaggio, Selezione } from "../componenti/moduli";
import { quandoSede } from "../trasferimenti/ora";
import { elencoRichieste, type Priorita, type RichiestaRiga, type Stato } from "./api";
import type { ContestoRichieste } from "./contesto";
import { PRIORITA, SENZA_NOME, STATI, TESTO_RETE, testoPriorita, testoStato } from "./testi";

type Caricamento = "carico" | "ok" | "errore";

export default function Elenco({ ctx, suApri, suNuova, suTrasferimenti }: { ctx: ContestoRichieste; suApri(id: string): void; suNuova(): void; suTrasferimenti(): void }) {
  const { client, tenantId, siteId, fuso, fallimento } = ctx;
  const id = useId();
  const [stato, setStato] = useState<"" | Stato>("");
  const [priorita, setPriorita] = useState<"" | Priorita>("");
  const [righe, setRighe] = useState<RichiestaRiga[]>([]);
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

  useEffect(() => {
    const c = new AbortController();
    attivo.current = true;
    generazione.current += 1;
    setCaricamento("carico");
    setErrore(undefined);
    setRighe([]);
    setSeguente(null);
    setPiu(false);
    elencoRichieste(client, tenantId, siteId, { stato: stato || undefined, priorita: priorita || undefined }, undefined, c.signal).then(
      (e) => {
        if (c.signal.aborted) return;
        if (e.tipo === "ok") {
          setRighe(e.dati.items);
          setSeguente(e.dati.next);
          setQuando(e.dati.asOf);
          setCaricamento("ok");
        } else {
          if (e.tipo === "problema" && e.problema.stato === 403) suNegatoRef.current();
          setErrore(e.tipo === "rete" ? TESTO_RETE("Il caricamento dell'elenco") : fallimentoRef.current(e, "Il caricamento dell'elenco"));
          setCaricamento("errore");
        }
      },
      () => undefined,
    );
    return () => { attivo.current = false; c.abort(); };
  }, [client, tenantId, siteId, stato, priorita]);

  async function altri() {
    if (!seguente || piu) return;
    setPiu(true);
    const mia = generazione.current;
    const e = await elencoRichieste(client, tenantId, siteId, { stato: stato || undefined, priorita: priorita || undefined }, seguente);
    if (!attivo.current || mia !== generazione.current) return;
    setPiu(false);
    if (e.tipo === "ok") {
      setRighe((r) => [...r, ...e.dati.items.filter((n) => !r.some((x) => x.id === n.id))]);
      setSeguente(e.dati.next);
    } else {
      if (e.tipo === "problema" && e.problema.stato === 403) suNegatoRef.current();
      setErrore(e.tipo === "rete" ? TESTO_RETE("Il caricamento") : fallimento(e, "Il caricamento"));
    }
  }

  const ora = quando ? new Intl.DateTimeFormat("it-IT", { timeStyle: "short", timeZone: fuso }).format(new Date(quando)) : undefined;
  const filtrato = stato !== "" || priorita !== "";
  return (
    <section aria-labelledby={`${id}-titolo`}>
      <h3 id={`${id}-titolo`}>Elenco delle richieste</h3>
      <form className="filtri" role="search" aria-label="Filtri delle richieste" onSubmit={(e) => e.preventDefault()}>
        <Selezione id={`${id}-stato`} etichetta="Stato" valore={stato} suCambio={(v) => setStato(STATI.find((s) => s.valore === v)?.valore ?? "")} vuota="Tutti gli stati" opzioni={STATI.map((s) => ({ valore: s.valore, testo: s.testo }))} />
        <Selezione id={`${id}-pri`} etichetta="Priorità" valore={priorita} suCambio={(v) => setPriorita(v === "ordinaria" || v === "urgente" ? v : "")} vuota="Tutte le priorità" opzioni={PRIORITA.map((s) => ({ valore: s.valore, testo: s.testo }))} />
        <div className="azioni"><button type="button" disabled={!filtrato} onClick={() => { setStato(""); setPriorita(""); }}>Togli i filtri</button></div>
      </form>
      <div className="azioni sezione"><button type="button" className="primaria" onClick={suNuova}>Nuova richiesta</button> <button type="button" onClick={suTrasferimenti}>Richieste passate fra sedi</button></div>
      <Messaggio testo={errore} />
      {caricamento === "carico" && <p role="status">Caricamento delle richieste…</p>}
      {caricamento === "ok" && righe.length === 0 && (
        <p role="status">{filtrato ? "Nessuna richiesta corrisponde ai filtri. Cambia i filtri o toglili." : "Non c'è ancora nessuna richiesta in questa sede. Usa «Nuova richiesta» per inserire la prima."}</p>
      )}
      {righe.length > 0 && (
        <table>
          <caption>Richieste della sede, dalla più recente{ora ? ` (aggiornato alle ${ora})` : ""}.</caption>
          <thead>
            <tr>
              <th scope="col">Paziente</th><th scope="col">Stato</th><th scope="col">Priorità</th><th scope="col">Ricevuta il</th><th scope="col">Scadenza</th><th scope="col" className="numero">Prestazioni</th><th scope="col">Azioni</th>
            </tr>
          </thead>
          <tbody>
            {righe.map((r) => (
              <tr key={r.id}>
                <th scope="row">{r.patient_display ?? SENZA_NOME}</th>
                <td>{testoStato(r.state)}</td>
                <td>{r.priority === "urgente" ? "Urgente (!)" : testoPriorita(r.priority)}</td>
                <td>{quandoSede(r.intake_at, fuso)}</td>
                <td>{r.deadline ? quandoSede(r.deadline, fuso) : "Nessuna"}</td>
                <td className="numero">{r.lines_count}</td>
                <td><button type="button" onClick={() => suApri(r.id)}>Apri la richiesta del {quandoSede(r.intake_at, fuso)}{r.patient_display ? ` di ${r.patient_display}` : ""}</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {seguente && <button type="button" disabled={piu} onClick={() => void altri()}>{piu ? "Caricamento…" : "Mostra altre richieste"}</button>}
    </section>
  );
}
