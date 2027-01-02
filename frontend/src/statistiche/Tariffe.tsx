// «Tariffe» (UI-REP-05; W-REP-005): costo orario, costo al chilometro e ricavo per prestazione, ognuno con il giorno da cui vale. La scrive
// la Direzione, alla scrivania, poche volte l'anno; azione primaria: «Salva tariffa». Cambiare da oggi non tocca i numeri di prima; una data
// passata chiede il motivo. Quale tariffa si sostituisce lo dice il server: se è cambiata nel frattempo non si salva niente.
import { useEffect, useRef, useState, type FormEvent } from "react";
import type { Client } from "../api/client";
import { Campo, Messaggio, Selezione } from "../componenti/moduli";
import { data } from "./api";
import { inVigore, leggiEuro, leggiTariffe, MOTIVI, prossima, salvaTariffa, scriviEuro, testoErroreTariffe, testoMotivo, TIPI, valeIl, type Elenco, type Motivo, type Tipo, type Voce } from "./tariffeApi";

interface Props { client: Client; tenantId: string; sessioneScaduta: () => void; suCambiate: () => void; suTorna: () => void }

export default function Tariffe({ client, tenantId, sessioneScaduta, suCambiate, suTorna }: Props) {
  const [elenco, setElenco] = useState<Elenco | null>(null);
  const [errore, setErrore] = useState<string | undefined>();
  const [fatto, setFatto] = useState<string | undefined>();
  const [giro, setGiro] = useState(0);
  const [vecchio, setVecchio] = useState(false);
  const [tipo, setTipo] = useState<Tipo>("orario_qualifica");
  const [chi, setChi] = useState("");
  const [importo, setImporto] = useState("");
  const [nessuna, setNessuna] = useState(false);
  const [dal, setDal] = useState("");
  const [motivo, setMotivo] = useState("");
  const [sposta, setSposta] = useState("");
  const [inCorso, setInCorso] = useState(false);
  const titolo = useRef<HTMLHeadingElement>(null);
  const modulo = useRef<HTMLFormElement>(null);

  useEffect(() => titolo.current?.focus(), []);
  useEffect(() => {
    const c = new AbortController();
    void leggiTariffe(client, tenantId, c.signal).then((r) => {
      if (c.signal.aborted) return;
      if (r.tipo === "scaduta") return sessioneScaduta();
      if (r.tipo !== "ok") {
        // se si rileggeva dopo un salvataggio incerto, il primo avviso resta: questo si aggiunge
        setVecchio(true);
        return setErrore((prima) => (prima ? `${prima} L'elenco qui sotto può essere vecchio.` : r.tipo === "problema" && r.problema.stato === 403 ? testoErroreTariffe(r.problema) : "Errore: le tariffe non si sono caricate. Controlla la connessione e riprova."));
      }
      setVecchio(false);
      setElenco(r.dati);
      setDal((v) => v || r.dati.today);
    }, () => undefined);
    return () => c.abort();
  }, [client, tenantId, sessioneScaduta, giro]);

  const quale = TIPI.find((t) => t.valore === tipo) ?? TIPI[0]!;
  const voce = elenco?.items.find((v) => v.kind === tipo && (tipo === "chilometro" || v.target_id === chi));
  const stessaData = voce && inVigore(voce).find((r) => r.effective_from === dal);
  const spostabili = voce && !stessaData ? inVigore(voce) : [];
  const spostata = spostabili.find((r) => r.id === sposta);
  const passato = !!elenco && ((!!dal && dal < elenco.today) || (!!spostata && spostata.effective_from < elenco.today));

  const scegli = (v: Voce) => {
    setTipo(v.kind); setChi(v.target_id ?? ""); setImporto(""); setNessuna(false); setMotivo(""); setSposta(""); setErrore(undefined); setFatto(undefined);
    setDal(elenco?.today ?? "");
    modulo.current?.querySelector<HTMLInputElement>("#tar-importo")?.focus();
  };

  async function invia(e: FormEvent) {
    e.preventDefault();
    if (!elenco || inCorso) return;
    setFatto(undefined);
    if (!voce) return setErrore(`Errore: scegli ${tipo === "orario_operatore" ? "la persona" : tipo === "ricavo_prestazione" ? "la prestazione" : "la qualifica"}.`);
    const euro = nessuna ? null : leggiEuro(importo);
    if (euro === undefined) return setErrore("Errore: scrivi l'importo in euro, con la virgola per i centesimi e senza il punto delle migliaia. Per esempio 20,50.");
    if (!/^2[01]\d\d-\d\d-\d\d$/.test(dal)) return setErrore("Errore: scegli il giorno da cui vale la tariffa.");
    if (passato && !motivo) return setErrore("Errore: così cambi il passato. Scegli perché lo correggi.");
    setInCorso(true);
    setErrore(undefined);
    const r = await salvaTariffa(client, tenantId, {
      kind: tipo, target_id: voce.target_id, value: euro, effective_from: dal, replaces: (stessaData ?? spostata)?.id ?? null, correction_reason: passato ? (motivo as Motivo) : null,
    });
    setInCorso(false);
    if (r.tipo === "scaduta") return sessioneScaduta();
    if (r.tipo !== "ok") {
      // dopo un'interruzione di rete non si sa se è salvata: si rilegge, e si vede
      if (r.tipo === "rete" || r.problema.stato === 409) setGiro((n) => n + 1);
      if (r.tipo === "rete") suCambiate();
      return setErrore(r.tipo === "rete" ? "Attenzione: la connessione si è interrotta e non si sa se la tariffa è stata salvata. Controlla l'elenco prima di riprovare." : testoErroreTariffe(r.problema));
    }
    setElenco({ ...elenco, items: elenco.items.map((v) => (v.kind === r.dati.kind && v.target_id === r.dati.target_id ? r.dati : v)) });
    setFatto(`Fatto: ${voce.name ?? "costo al chilometro"}, ${euro === null ? "nessuna tariffa" : `${scriviEuro(euro)} ${quale.per}`} dal ${data(dal)}.`);
    setImporto(""); setNessuna(false); setMotivo(""); setSposta("");
    suCambiate();
  }

  return (
    <section>
      <h1 ref={titolo} tabIndex={-1}>Tariffe</h1>
      <p>Servono a stimare costi, ricavi e margini nelle statistiche. Ogni tariffa vale da un giorno fino alla successiva. Non sono paghe né prezzi da fatturare.</p>
      <div className="azioni"><button type="button" disabled={inCorso} onClick={suTorna}>Torna alle statistiche</button></div>
      {!elenco ? (errore ? <><Messaggio testo={errore} /><button type="button" onClick={() => { setErrore(undefined); setGiro((n) => n + 1); }}>Riprova</button></> : <p role="status">Caricamento…</p>) : (
        <>
          <form ref={modulo} className="modulo-tariffe" onSubmit={(e) => void invia(e)} noValidate>
            <h2>Scrivi una tariffa</h2>
            <div className="filtri dall-alto">
              <Selezione id="tar-tipo" etichetta="Che cosa" valore={tipo} suCambio={(v) => { setTipo(v as Tipo); setChi(""); }} opzioni={TIPI} />
              {tipo !== "chilometro" && (
                <Selezione id="tar-chi" etichetta={quale.quale} valore={chi} suCambio={setChi} vuota="Scegli" opzioni={elenco.items.filter((v) => v.kind === tipo).map((v) => ({ valore: v.target_id ?? "", testo: `${v.name ?? ""}${v.active ? "" : " (non attiva)"}` }))} />
              )}
              {!nessuna && <Campo id="tar-importo" etichetta={`Euro ${quale.per}`} valore={importo} suCambio={setImporto} aiuto="Per esempio 20,50" />}
              <div className="campo"><label htmlFor="tar-dal">Vale dal giorno</label><input id="tar-dal" type="date" value={dal} onChange={(e) => setDal(e.target.value)} /></div>
              {spostabili.length > 0 && <Selezione id="tar-sposta" etichetta="Sostituisce" valore={spostata ? sposta : ""} suCambio={setSposta} vuota="Nessuna: aggiungo una data" opzioni={spostabili.map((r) => ({ valore: r.id, testo: `Dal ${data(r.effective_from)}: ${scriviEuro(r.value)}` }))} />}
              {passato && <Selezione id="tar-motivo" etichetta="Perché correggi il passato" valore={motivo} suCambio={setMotivo} vuota="Scegli" opzioni={MOTIVI} />}
            </div>
            <label className="opzione"><input type="checkbox" checked={nessuna} onChange={(e) => setNessuna(e.target.checked)} /> Da questo giorno nessuna tariffa</label>
            {tipo === "orario_operatore" && <p className="aiuto">Il costo di una persona vale al posto di quello della sua qualifica. È un dato riservato: lo vede solo la Direzione di tutte le sedi.</p>}
            {passato && <Messaggio testo="Attenzione: cambi il passato, quindi cambieranno anche le statistiche di periodi già finiti." />}
            {stessaData && <Messaggio testo={`Attenzione: dal ${data(dal)} c'è già una tariffa (${scriviEuro(stessaData.value)}). Salvando la sostituisci; quella vecchia resta nell'elenco delle date.`} />}
            {spostata && <Messaggio testo={`Attenzione: la tariffa dal ${data(spostata.effective_from)} (${scriviEuro(spostata.value)}) non varrà più. Resta nell'elenco delle date.`} />}
            <Messaggio testo={errore} />
            <Messaggio testo={fatto} tipo="ok" />
            <div className="azioni"><button type="submit" className="primaria" disabled={inCorso}>{inCorso ? "Salvataggio…" : "Salva tariffa"}</button>{vecchio && <button type="button" onClick={() => { setErrore(undefined); setGiro((n) => n + 1); }}>Rileggi l'elenco</button>}</div>
          </form>
          {TIPI.map((t) => <Tabella key={t.valore} titolo={t.titolo} per={t.per} oggi={elenco.today} voci={elenco.items.filter((v) => v.kind === t.valore && (v.revisions.length > 0 || (v.active && t.valore !== "orario_operatore")))} suScegli={scegli} persone={t.valore === "orario_operatore"} />)}
        </>
      )}
    </section>
  );
}

function Tabella({ titolo, per, oggi, voci, suScegli, persone }: { titolo: string; per: string; oggi: string; voci: Voce[]; suScegli: (v: Voce) => void; persone: boolean }) {
  if (voci.length === 0) return <><h2>{titolo}</h2><p>{persone ? "Nessuna persona ha un costo suo: vale quello della qualifica." : "Nessuna voce nei cataloghi."}</p></>;
  return (
    <div className="tabella-statistiche tariffe">
      <table>
        <caption>{titolo}</caption>
        <thead><tr><th scope="col">Voce</th><th scope="col" className="numero">Oggi, {per}</th><th scope="col">Date</th><th scope="col">Azione</th></tr></thead>
        <tbody>
          {voci.map((v) => {
            const ora = valeIl(v, oggi), poi = prossima(v, oggi), nome = v.name ?? "Costo al chilometro";
            return (
              <tr key={v.target_id ?? v.kind}>
                <th scope="row">{nome}{!v.active && <span className="aiuto"> (non attiva)</span>}</th>
                <td className="numero">{ora ? scriviEuro(ora.value) : "Da inserire"}</td>
                <td>
                  {ora && `Dal ${data(ora.effective_from)}`}{ora && poi && ". "}{poi && `Dal ${data(poi.effective_from)}: ${scriviEuro(poi.value)}`}
                  {v.revisions.length > 1 && (
                    <details>
                      <summary>Tutte le date</summary>
                      <ul>
                        {v.revisions.map((r) => (
                          <li key={r.id}>Dal {data(r.effective_from)}: {scriviEuro(r.value)}{r.superseded_at ? ", sostituita" : ""}{r.correction_reason ? `. Correzione: ${testoMotivo(r.correction_reason).toLowerCase()}` : ""}</li>
                        ))}
                      </ul>
                    </details>
                  )}
                </td>
                <td><button type="button" aria-label={`${ora || poi ? "Cambia" : "Inserisci"}: ${nome}`} onClick={() => suScegli(v)}>{ora || poi ? "Cambia" : "Inserisci"}</button></td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
