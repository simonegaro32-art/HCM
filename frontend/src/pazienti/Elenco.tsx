// Elenco dei pazienti della sede corrente (UI-REQ-01) con ricerca per parole (nome, cognome, telefono; al massimo 5) e
// paginazione a cursore. La ricerca resta nello stato del componente: mai nell'URL della pagina, in console o nel browser.
// Nessuno stato attivo/inattivo e nessun archivio (W-HUB-029).
import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { Messaggio } from "../componenti/moduli";
import { elencoPazienti, type PazienteRiga } from "./api";
import type { ContestoPazienti } from "./contesto";
import { MAX_PAROLE, TESTO_RETE } from "./testi";

type Caricamento = "carico" | "ok" | "errore";

export default function Elenco({ ctx, suApri, suNuovo }: { ctx: ContestoPazienti; suApri(id: string): void; suNuovo(): void }) {
  const { client, tenantId, siteId, fuso, fallimento } = ctx;
  const id = useId();
  const [testo, setTesto] = useState("");
  const [ricerca, setRicerca] = useState("");
  const [righe, setRighe] = useState<PazienteRiga[]>([]);
  const [seguente, setSeguente] = useState<string | null>(null);
  const [quando, setQuando] = useState<string | undefined>();
  const [caricamento, setCaricamento] = useState<Caricamento>("carico");
  const [errore, setErrore] = useState<string | undefined>();
  const [avviso, setAvviso] = useState<string | undefined>();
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
    elencoPazienti(client, tenantId, siteId, ricerca, undefined, c.signal).then(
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
  }, [client, tenantId, siteId, ricerca]);

  function cerca(ev: FormEvent) {
    ev.preventDefault();
    const parole = testo.trim().split(/\s+/).filter(Boolean);
    if (parole.length > MAX_PAROLE) return setAvviso(`Attenzione: scrivi al massimo ${MAX_PAROLE} parole.`);
    setAvviso(undefined);
    setRicerca(parole.join(" "));
  }
  function azzera() {
    setTesto("");
    setAvviso(undefined);
    setRicerca("");
  }
  async function altri() {
    if (!seguente || piu) return;
    setPiu(true);
    const mia = generazione.current;
    const e = await elencoPazienti(client, tenantId, siteId, ricerca, seguente);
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
  return (
    <section aria-labelledby={`${id}-titolo`}>
      <h3 id={`${id}-titolo`}>Elenco dei pazienti</h3>
      <form className="filtri" role="search" aria-label="Ricerca dei pazienti" onSubmit={cerca}>
        <div className="campo">
          <label htmlFor={`${id}-q`}>Cerca per nome, cognome o telefono</label>
          <input id={`${id}-q`} type="search" autoComplete="off" value={testo} aria-describedby={`${id}-q-aiuto`} onChange={(e) => setTesto(e.target.value)} />
          <p id={`${id}-q-aiuto`} className="aiuto">Fino a {MAX_PAROLE} parole: ogni parola deve comparire nel nome, nel cognome o nel telefono.</p>
        </div>
        <div className="azioni">
          <button type="submit">Cerca</button>
          <button type="button" onClick={azzera}>Togli la ricerca</button>
        </div>
      </form>
      <Messaggio testo={avviso} />
      <div className="azioni sezione"><button type="button" className="primaria" onClick={suNuovo}>Nuovo paziente</button></div>
      <Messaggio testo={errore} />
      {caricamento === "carico" && <p role="status">Caricamento dei pazienti…</p>}
      {caricamento === "ok" && righe.length === 0 && (
        <p role="status">{ricerca ? "Nessun paziente corrisponde alla ricerca. Cambia le parole o togli la ricerca." : "Non c'è ancora nessun paziente in questa sede. Usa «Nuovo paziente» per aggiungere il primo."}</p>
      )}
      {righe.length > 0 && (
        <table>
          <caption>Pazienti della sede{ora ? ` (aggiornato alle ${ora})` : ""}.</caption>
          <thead><tr><th scope="col">Cognome</th><th scope="col">Nome</th><th scope="col">Telefono</th><th scope="col">Azioni</th></tr></thead>
          <tbody>
            {righe.map((p) => (
              <tr key={p.id}>
                <th scope="row">{p.last_name}</th>
                <td>{p.first_name}</td>
                <td>{p.phone}</td>
                <td><button type="button" onClick={() => suApri(p.id)}>Apri {p.last_name} {p.first_name}</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {seguente && <button type="button" disabled={piu} onClick={() => void altri()}>{piu ? "Caricamento…" : "Mostra altri pazienti"}</button>}
    </section>
  );
}
