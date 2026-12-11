// Schede «Qualifiche» e «Tipi di dotazione» (UI-CFG-04): elenco, aggiunta, rinomina, disattivazione con conferma e
// dipendenze, riattivazione, storico. Il codice non si modifica. Ogni scrittura usa If-Match con la versione letta.
import { useCallback, useEffect, useId, useRef, useState } from "react";
import {
  creaVoce, dettaglioVoce, elencoVoci, modificaVoce,
  type Dipendenza, type Esito, type EventoCatalogo, type TipoVoce, type Voce,
} from "./api";
import { AIUTO_CODICE, controllaCodiceNome, controllaNome, type ContestoCataloghi } from "./contesto";
import Storico from "./Storico";

const NOMI: Record<TipoVoce, { plurale: string; singolare: string; nuova: string }> = {
  qualifiche: { plurale: "qualifiche", singolare: "qualifica", nuova: "Aggiungi qualifica" },
  dotazioni: { plurale: "tipi di dotazione", singolare: "tipo di dotazione", nuova: "Aggiungi tipo di dotazione" },
};

export function UsatoDa({ voci }: { voci: Dipendenza[] }) {
  if (voci.length === 0) return <>Nessuna prestazione</>;
  return <>{voci.map((d, i) => <span key={d.id}>{i > 0 ? ", " : ""}{d.name} ({d.code}){d.active ? "" : " – disattivata"}</span>)}</>;
}

type Pannello = { id: string; modo: "rinomina" | "disattiva" | "storico" };
type Stato = { tipo: "carico" } | { tipo: "ok"; voci: Voce[] } | { tipo: "errore"; testo: string };

export default function VociScheda({ ctx, tipo }: { ctx: ContestoCataloghi; tipo: TipoVoce }) {
  const { client, tenantId, puoScrivere, fuso, fallimento, annuncia } = ctx;
  const nomi = NOMI[tipo];
  const id = useId();
  const [stato, setStato] = useState<Stato>({ tipo: "carico" });
  const [pannello, setPannello] = useState<Pannello | null>(null);
  const [codice, setCodice] = useState("");
  const [nome, setNome] = useState("");
  const [nuovoNome, setNuovoNome] = useState("");
  const [errore, setErrore] = useState<string | undefined>();
  const [erroreForm, setErroreForm] = useState<string | undefined>();
  const [invio, setInvio] = useState(false);
  const [eventi, setEventi] = useState<EventoCatalogo[] | "carico" | "errore">("carico");
  const viva = useRef(true);

  const carica = useCallback(async (segnale?: AbortSignal) => {
    const e = await elencoVoci(client, tenantId, tipo, segnale);
    if (segnale?.aborted || !viva.current) return;
    if (e.tipo === "ok") setStato({ tipo: "ok", voci: e.dati });
    else setStato({ tipo: "errore", testo: e.tipo === "negato" || e.tipo === "scaduta" ? fallimento(e) : e.tipo === "rete" ? "Server non raggiungibile. Riprova tra poco." : "Risposta inattesa del server." });
  }, [client, tenantId, tipo, fallimento]);

  useEffect(() => {
    viva.current = true;
    const c = new AbortController();
    void carica(c.signal);
    return () => { viva.current = false; c.abort(); };
  }, [carica]);

  const voci = stato.tipo === "ok" ? stato.voci : [];
  const scelta = pannello ? voci.find((v) => v.id === pannello.id) : undefined;

  /** Esito di una scrittura. Ritorna true se e riuscita. */
  async function esito(e: Esito<Voce>, ok: (v: Voce) => string): Promise<boolean> {
    if (e.tipo === "ok") {
      setStato((s) => (s.tipo === "ok" ? { tipo: "ok", voci: s.voci.some((v) => v.id === e.dati.id) ? s.voci.map((v) => (v.id === e.dati.id ? e.dati : v)) : [...s.voci, e.dati] } : s));
      annuncia(ok(e.dati));
      return true;
    }
    const testo = fallimento(e);
    if (e.tipo === "versione" || e.tipo === "non_trovato") {
      await carica();
      setPannello(null);
      setErrore(testo);
    } else if (e.tipo === "codice_esistente" || e.tipo === "non_valido") setErroreForm(testo);
    else setErrore(testo);
    return false;
  }

  async function aggiungi() {
    const msg = controllaCodiceNome(codice.trim(), nome);
    if (msg) return setErroreForm(msg);
    setInvio(true);
    setErrore(undefined);
    setErroreForm(undefined);
    const ok = await esito(await creaVoce(client, tenantId, tipo, codice.trim(), nome.trim()), (v) => `Aggiunta: ${v.label} (${v.code}).`);
    if (!viva.current) return;
    if (ok) { setCodice(""); setNome(""); }
    setInvio(false);
  }

  async function rinomina(v: Voce) {
    const msg = controllaNome(nuovoNome);
    if (msg) return setErroreForm(msg);
    if (nuovoNome.trim() === v.label) return setErroreForm("Il nome è uguale a quello attuale: non c'è nulla da cambiare.");
    setInvio(true);
    setErrore(undefined);
    setErroreForm(undefined);
    const ok = await esito(await modificaVoce(client, tenantId, tipo, v.id, v.version, { label: nuovoNome.trim() }), (n) => `Rinominata: ${v.label} diventa ${n.label}.`);
    if (!viva.current) return;
    if (ok) setPannello(null);
    setInvio(false);
  }

  async function attiva(v: Voce, attivo: boolean) {
    setInvio(true);
    setErrore(undefined);
    const ok = await esito(
      await modificaVoce(client, tenantId, tipo, v.id, v.version, { active: attivo }),
      (n) => (attivo ? `Riattivata: ${n.label}.` : `Disattivata: ${n.label}.${n.used_by.length > 0 ? ` Resta richiesta da ${n.used_by.length} prestazioni: controllale nella scheda Prestazioni.` : ""}`),
    );
    if (!viva.current) return;
    if (ok) setPannello(null);
    setInvio(false);
  }

  async function apriStorico(v: Voce) {
    setPannello({ id: v.id, modo: "storico" });
    setEventi("carico");
    const e = await dettaglioVoce(client, tenantId, tipo, v.id);
    if (!viva.current) return;
    if (e.tipo === "ok") setEventi(e.dati.events);
    else { setEventi("errore"); if (e.tipo === "scaduta" || e.tipo === "negato") fallimento(e); }
  }

  const apri = (v: Voce, modo: Pannello["modo"]) => {
    setErrore(undefined);
    setErroreForm(undefined);
    setNuovoNome(v.label);
    if (modo === "storico") void apriStorico(v);
    else setPannello({ id: v.id, modo });
  };

  return (
    <section aria-label={`Scheda ${nomi.plurale}`}>
      {puoScrivere && (
        <form className="modulo sezione" aria-label={nomi.nuova} onSubmit={(ev) => { ev.preventDefault(); void aggiungi(); }}>
          <h3>{nomi.nuova}</h3>
          <div className="campo">
            <label htmlFor={`${id}-codice`}>Codice</label>
            <input id={`${id}-codice`} type="text" value={codice} maxLength={32} onChange={(ev) => { setCodice(ev.target.value); setErroreForm(undefined); }} aria-describedby={`${id}-aiuto`} />
            <p id={`${id}-aiuto`} className="aiuto">{AIUTO_CODICE}</p>
          </div>
          <div className="campo">
            <label htmlFor={`${id}-nome`}>Nome</label>
            <input id={`${id}-nome`} type="text" value={nome} maxLength={120} onChange={(ev) => { setNome(ev.target.value); setErroreForm(undefined); }} />
          </div>
          {!pannello && erroreForm && <p role="alert" className="messaggio errore">Errore: {erroreForm}</p>}
          <button type="submit" className="primaria" disabled={invio}>{nomi.nuova}</button>
        </form>
      )}
      {errore && <p role="alert" className="messaggio errore">Errore: {errore}</p>}
      {stato.tipo === "carico" && <p>Caricamento…</p>}
      {stato.tipo === "errore" && <p role="alert" className="messaggio errore">Errore: {stato.testo}</p>}
      {stato.tipo === "ok" && voci.length === 0 && (
        <p>{puoScrivere ? `Non c'è ancora nessuna ${nomi.singolare}. Usa il modulo qui sopra per aggiungere la prima.` : `Non c'è ancora nessuna ${nomi.singolare}. Le aggiunge chi può modificare i cataloghi.`}</p>
      )}
      {stato.tipo === "ok" && voci.length > 0 && (
        <table>
          <caption>Elenco: {nomi.plurale}</caption>
          <thead>
            <tr><th scope="col">Codice</th><th scope="col">Nome</th><th scope="col">Stato</th><th scope="col">Usato da</th><th scope="col">Azioni</th></tr>
          </thead>
          <tbody>
            {voci.map((v) => (
              <tr key={v.id}>
                <td>{v.code}</td>
                <td>{v.label}</td>
                <td>{v.active ? "Attivo" : "Disattivato"}</td>
                <td><UsatoDa voci={v.used_by} /></td>
                <td>
                  <div className="azioni">
                    <button type="button" disabled={invio} onClick={() => apri(v, "storico")} aria-label={`Storico di ${v.label}`}>Storico</button>
                    {puoScrivere && <button type="button" disabled={invio} onClick={() => apri(v, "rinomina")} aria-label={`Rinomina ${v.label}`}>Rinomina</button>}
                    {puoScrivere && v.active && <button type="button" disabled={invio} onClick={() => apri(v, "disattiva")} aria-label={`Disattiva ${v.label}`}>Disattiva</button>}
                    {puoScrivere && !v.active && <button type="button" disabled={invio} onClick={() => void attiva(v, true)} aria-label={`Riattiva ${v.label}`}>Riattiva</button>}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {pannello && scelta && pannello.modo === "rinomina" && (
        <form className="conferma" aria-label={`Rinomina di ${scelta.label}`} onSubmit={(ev) => { ev.preventDefault(); void rinomina(scelta); }}>
          <p>Codice <strong>{scelta.code}</strong>: non si può cambiare. Lo storico conserva il nome precedente.</p>
          <div className="campo">
            <label htmlFor={`${id}-rin`}>Nuovo nome</label>
            <input id={`${id}-rin`} type="text" value={nuovoNome} maxLength={120} onChange={(ev) => { setNuovoNome(ev.target.value); setErroreForm(undefined); }} />
          </div>
          {erroreForm && <p role="alert" className="messaggio errore">Errore: {erroreForm}</p>}
          <div className="azioni">
            <button type="submit" className="primaria" disabled={invio}>Salva il nuovo nome</button>
            <button type="button" disabled={invio} onClick={() => setPannello(null)}>Annulla</button>
          </div>
        </form>
      )}

      {pannello && scelta && pannello.modo === "disattiva" && (
        <div className="conferma" role="group" aria-label={`Conferma della disattivazione di ${scelta.label}`}>
          {scelta.used_by.length > 0 ? (
            <>
              <p className="messaggio attenzione">
                Attenzione: <strong>{scelta.label}</strong> è richiesta da {scelta.used_by.length === 1 ? "1 prestazione" : `${scelta.used_by.length} prestazioni`}.
              </p>
              <ul aria-label="Prestazioni che la richiedono">
                {scelta.used_by.map((d) => <li key={d.id}>{d.name} ({d.code}){d.active ? "" : " – disattivata"}</li>)}
              </ul>
              <p>Disattivandola non si cancella nulla e le prestazioni già create restano invariate, ma non potrai sceglierla in nuove revisioni.</p>
            </>
          ) : (
            <p>Disattivare <strong>{scelta.label}</strong>? Nessuna prestazione la richiede. Non si potrà più sceglierla nelle nuove prestazioni, ma la puoi riattivare quando vuoi.</p>
          )}
          <div className="azioni">
            <button type="button" className="primaria" disabled={invio} onClick={() => void attiva(scelta, false)}>Conferma la disattivazione</button>
            <button type="button" disabled={invio} onClick={() => setPannello(null)}>Annulla</button>
          </div>
        </div>
      )}

      {pannello && scelta && pannello.modo === "storico" && (
        <div className="sezione" role="group" aria-label={`Storico di ${scelta.label}`}>
          {eventi === "carico" && <p>Caricamento dello storico…</p>}
          {eventi === "errore" && <p role="alert" className="messaggio errore">Errore: non è stato possibile leggere lo storico. Riprova.</p>}
          {Array.isArray(eventi) && <Storico eventi={eventi} {...(fuso ? { fuso } : {})} titolo={`Storico di ${scelta.label}`} />}
          <button type="button" onClick={() => setPannello(null)}>Chiudi lo storico</button>
        </div>
      )}
    </section>
  );
}
