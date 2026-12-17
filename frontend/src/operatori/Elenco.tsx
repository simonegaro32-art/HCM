// Elenco operatori della sede (UI-RES-01): filtri di qualifica, stato e idoneita a una prestazione; sempre visibili e
// applicati subito. Nessun ordinamento o indicatore di prestazione: solo dati anagrafici e qualifiche (HCM-09).
import { useCallback, useEffect, useId, useRef, useState } from "react";
import { Messaggio, Selezione } from "../componenti/moduli";
import { elencoOperatori, type FiltriElenco, type Operatore } from "./api";
import type { ContestoOperatori } from "./contesto";
import { testoDotazioneMancante, testoMotivo, testoStato, TESTO_RETE } from "./testi";

type Caricamento = "carico" | "ok" | "errore";

export default function Elenco({ ctx, suApri, suNuovo, aggiornato }: { ctx: ContestoOperatori; suApri(id: string): void; suNuovo(): void; aggiornato: number }) {
  const { client, tenantId, siteId, fuso, qualifiche, prestazioni, fallimento } = ctx;
  const id = useId();
  const [stato, setStato] = useState("");
  const [qualifica, setQualifica] = useState("");
  const [prestazione, setPrestazione] = useState("");
  const [giorno, setGiorno] = useState("");
  const [righe, setRighe] = useState<Operatore[]>([]);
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

  const filtri = useCallback((cursore?: string): FiltriElenco => ({
    stato: stato === "attivo" || stato === "non_attivo" ? stato : undefined,
    qualificazione: qualifica || undefined,
    prestazione: prestazione || undefined,
    giorno: prestazione && giorno ? giorno : undefined,
    cursore,
  }), [stato, qualifica, prestazione, giorno]);

  // Cambio di filtro (o ricarica dopo una modifica): la lista precedente si chiude subito, nessun dato vecchio.
  useEffect(() => {
    const c = new AbortController();
    attivo.current = true;
    generazione.current += 1;
    setCaricamento("carico");
    setErrore(undefined);
    setRighe([]);
    setSeguente(null);
    elencoOperatori(client, tenantId, siteId, filtri(), c.signal).then(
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
    const mia = generazione.current; // risposte di un filtro superato si scartano
    const e = await elencoOperatori(client, tenantId, siteId, filtri(seguente));
    if (!attivo.current || mia !== generazione.current) return;
    setPiu(false);
    if (e.tipo === "ok") {
      setRighe((r) => [...r, ...e.dati.items.filter((n) => !r.some((x) => x.id === n.id))]);
      setSeguente(e.dati.next);
      setQuando(e.dati.asOf);
    } else setErrore(e.tipo === "rete" ? TESTO_RETE("Il caricamento") : fallimento(e, "Il caricamento"));
  }

  const nomeSede = (id: string) => ctx.sedi.find((x) => x.id === id)?.name ?? "un'altra sede";
  const attive = qualifiche.filter((q) => q.active);
  const ora = quando ? new Intl.DateTimeFormat("it-IT", { timeStyle: "short", timeZone: fuso }).format(new Date(quando)) : undefined;
  const conFiltri = Boolean(stato || qualifica || prestazione);
  return (
    <section aria-labelledby={`${id}-titolo`}>
      <h3 id={`${id}-titolo`}>Elenco degli operatori</h3>
      <div className="filtri" role="group" aria-label="Filtri dell'elenco">
        <Selezione id={`${id}-stato`} etichetta="Stato" valore={stato} suCambio={setStato} vuota="Tutti" opzioni={[{ valore: "attivo", testo: "Attivo" }, { valore: "non_attivo", testo: "Non attivo" }]} />
        <Selezione id={`${id}-qualifica`} etichetta="Qualifica" valore={qualifica} suCambio={setQualifica} vuota="Tutte" opzioni={attive.map((q) => ({ valore: q.id, testo: `${q.label} (${q.code})` }))} />
        <Selezione
          id={`${id}-prestazione`}
          etichetta="Idonei alla prestazione"
          valore={prestazione}
          suCambio={(v) => { setPrestazione(v); if (!v) setGiorno(""); }}
          vuota="Nessuna"
          opzioni={prestazioni.filter((p) => p.active).map((p) => ({ valore: p.id, testo: `${p.name} (${p.code})` }))}
          aiuto="Mostra gli operatori attivi con almeno una delle qualifiche richieste dalla prestazione, nel giorno scelto. Se manca una dotazione richiesta lo segnala, ma l'operatore resta nell'elenco."
        />
        <div className="campo">
          <label htmlFor={`${id}-giorno`}>Giorno dell'idoneità</label>
          <input id={`${id}-giorno`} type="date" value={giorno} disabled={!prestazione} onChange={(ev) => setGiorno(ev.target.value)} />
          <p className="aiuto">Se vuoto, vale oggi.</p>
        </div>
      </div>
      {ctx.cataloghi === "errore" && <p className="messaggio attenzione" role="alert">Attenzione: qualifiche e prestazioni non sono disponibili, quindi i filtri sono ridotti. Ricarica la pagina.</p>}
      <div className="azioni sezione"><button type="button" className="primaria" onClick={suNuovo}>Nuovo operatore</button></div>
      <Messaggio testo={errore} />
      {caricamento === "carico" && <p role="status">Caricamento degli operatori…</p>}
      {caricamento === "ok" && righe.length === 0 && (
        <p role="status">
          {conFiltri ? "Nessun operatore corrisponde ai filtri. Cambia o togli un filtro." : "Non c'è ancora nessun operatore in questa sede. Usa «Nuovo operatore» per aggiungere il primo."}
        </p>
      )}
      {righe.length > 0 && (
        <table>
          <caption>Operatori della sede{ora ? ` (aggiornato alle ${ora})` : ""}</caption>
          <thead><tr>
            <th scope="col">Codice</th><th scope="col">Cognome e nome</th><th scope="col">Stato</th><th scope="col">Guida</th>
            <th scope="col">Qualifiche</th><th scope="col">Account</th><th scope="col">Azioni</th>
          </tr></thead>
          <tbody>
            {righe.map((o) => (
              <tr key={o.id}>
                <th scope="row">{o.code}</th>
                <td>
                  {o.last_name} {o.first_name}
                  {o.transfer === "out" && <small><br />In trasferimento presso {nomeSede(o.effective_site_id)}</small>}
                  {o.missing_equipment.length > 0 && <small><br />{testoDotazioneMancante(o.missing_equipment)}</small>}
                  {o.transfer === "in" && <small><br />Ricevuto da {nomeSede(o.main_site_id)}</small>}
                </td>
                <td>{testoStato(o.status)}{o.status_reason_code ? ` (${testoMotivo(o.status_reason_code)})` : ""}</td>
                <td>{o.driving_eligible ? "Abilitato" : "Non abilitato"}</td>
                <td>{o.qualifications.length === 0 ? "Nessuna" : o.qualifications.map((q) => `${q.label} (${q.code})`).join(", ")}</td>
                <td>{o.account_id ? "Collegato" : "Nessuno"}</td>
                <td><button type="button" onClick={() => suApri(o.id)}>Apri {o.last_name} {o.first_name}</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {seguente && <button type="button" disabled={piu} onClick={() => void altri()}>{piu ? "Caricamento…" : "Mostra altri operatori"}</button>}
    </section>
  );
}
