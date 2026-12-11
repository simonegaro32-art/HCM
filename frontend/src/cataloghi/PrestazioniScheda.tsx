// Scheda «Prestazioni» (UI-CFG-04): elenco, creazione con la prima revisione, rinomina, disattivazione, riattivazione,
// nuova revisione (le precedenti restano) e dettaglio con storico delle revisioni e degli eventi.
import { useCallback, useEffect, useId, useRef, useState } from "react";
import {
  creaPrestazione, dettaglioPrestazione, elencoPrestazioni, elencoVoci, modificaPrestazione,
  type BloccoRevisione, type Esito, type Prestazione, type PrestazioneDettaglio, type Revisione, type Voce,
} from "./api";
import { AIUTO_CODICE, controllaCodiceNome, controllaNome, type ContestoCataloghi } from "./contesto";
import ModuloRevisione from "./ModuloRevisione";
import Storico from "./Storico";
import { secondiInParole } from "./tempo";
import { quando } from "./testi";

type Pannello = { id: string; modo: "dettaglio" | "revisione" | "rinomina" } | { id: null; modo: "crea" };
type Stato = { tipo: "carico" } | { tipo: "ok"; voci: Prestazione[] } | { tipo: "errore"; testo: string };

const riassunto = (r: Revisione | null) =>
  !r ? "—" : `${secondiInParole(r.duration_s)}; ruoli: ${r.roles.length > 0 ? r.roles.map((x) => `${x.count} × ${x.label}`).join(", ") : "nessuno"}; dotazioni: ${r.equipment.length > 0 ? r.equipment.map((x) => x.label).join(", ") : "nessuna"}`;

function TabellaRevisioni({ revisioni, fuso, correnteId }: { revisioni: Revisione[]; fuso?: string | undefined; correnteId?: string | undefined }) {
  const righe = [...revisioni].sort((a, b) => b.revision_no - a.revision_no);
  return (
    <table>
      <caption>Revisioni (le precedenti non cambiano mai)</caption>
      <thead><tr><th scope="col">Revisione</th><th scope="col">Dal</th><th scope="col">Durata</th><th scope="col">Ruoli</th><th scope="col">Dotazioni</th></tr></thead>
      <tbody>
        {righe.map((r) => (
          <tr key={r.id}>
            <td className="numeri">{r.revision_no}{r.id === correnteId ? " (in uso)" : ""}</td>
            <td className="numeri">{quando(r.effective_at, fuso)}</td>
            <td className="numeri">{secondiInParole(r.duration_s)}</td>
            <td>{r.roles.length > 0 ? r.roles.map((x) => `${x.count} × ${x.label} (${x.code})`).join(", ") : "Nessuno"}</td>
            <td>
              {r.equipment.length > 0
                ? r.equipment.map((x) => {
                    const ruolo = x.role_qualification_id ? r.roles.find((y) => y.qualification_id === x.role_qualification_id) : undefined;
                    return `${x.label} (${x.code})${ruolo ? ` per ${ruolo.label}` : ""}`;
                  }).join(", ")
                : "Nessuna"}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export default function PrestazioniScheda({ ctx }: { ctx: ContestoCataloghi }) {
  const { client, tenantId, puoScrivere, fuso, fallimento, annuncia } = ctx;
  const id = useId();
  const [stato, setStato] = useState<Stato>({ tipo: "carico" });
  const [qualifiche, setQualifiche] = useState<Voce[]>([]);
  const [dotazioni, setDotazioni] = useState<Voce[]>([]);
  const [pannello, setPannello] = useState<Pannello | null>(null);
  const [dettaglio, setDettaglio] = useState<PrestazioneDettaglio | "carico" | "errore">("carico");
  const [codice, setCodice] = useState("");
  const [nome, setNome] = useState("");
  const [erroreForm, setErroreForm] = useState<string | undefined>();
  const [errore, setErrore] = useState<string | undefined>();
  const [invio, setInvio] = useState(false);
  const viva = useRef(true);

  const carica = useCallback(async (segnale?: AbortSignal) => {
    const [p, q, d] = await Promise.all([
      elencoPrestazioni(client, tenantId, segnale),
      elencoVoci(client, tenantId, "qualifiche", segnale),
      elencoVoci(client, tenantId, "dotazioni", segnale),
    ]);
    if (segnale?.aborted || !viva.current) return;
    if (q.tipo === "ok") setQualifiche(q.dati);
    if (d.tipo === "ok") setDotazioni(d.dati);
    if (p.tipo === "ok") setStato({ tipo: "ok", voci: p.dati });
    else setStato({ tipo: "errore", testo: p.tipo === "negato" || p.tipo === "scaduta" ? fallimento(p) : p.tipo === "rete" ? "Server non raggiungibile. Riprova tra poco." : "Risposta inattesa del server." });
  }, [client, tenantId, fallimento]);

  useEffect(() => {
    viva.current = true;
    const c = new AbortController();
    void carica(c.signal);
    return () => { viva.current = false; c.abort(); };
  }, [carica]);

  const voci = stato.tipo === "ok" ? stato.voci : [];
  const scelta = pannello?.id ? voci.find((v) => v.id === pannello.id) : undefined;

  function applica(d: PrestazioneDettaglio) {
    setStato((s) => (s.tipo === "ok" ? { tipo: "ok", voci: s.voci.some((v) => v.id === d.id) ? s.voci.map((v) => (v.id === d.id ? d : v)) : [...s.voci, d] } : s));
    setDettaglio(d);
  }

  async function esito(e: Esito<PrestazioneDettaglio>, ok: (d: PrestazioneDettaglio) => string): Promise<boolean> {
    if (e.tipo === "ok") {
      applica(e.dati);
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

  const apri = (p: Pannello) => { setErrore(undefined); setErroreForm(undefined); setPannello(p); };

  async function apriDettaglio(v: Prestazione) {
    apri({ id: v.id, modo: "dettaglio" });
    setDettaglio("carico");
    const e = await dettaglioPrestazione(client, tenantId, v.id);
    if (!viva.current) return;
    if (e.tipo === "ok") setDettaglio(e.dati);
    else { setDettaglio("errore"); if (e.tipo === "scaduta" || e.tipo === "negato") fallimento(e); }
  }

  async function crea(blocco: BloccoRevisione) {
    const msg = controllaCodiceNome(codice.trim(), nome);
    if (msg) return setErroreForm(msg);
    setInvio(true);
    setErroreForm(undefined);
    const ok = await esito(await creaPrestazione(client, tenantId, codice.trim(), nome.trim(), blocco), (d) => `Prestazione creata: ${d.name} (${d.code}), revisione 1.`);
    if (!viva.current) return;
    if (ok) { setPannello(null); setCodice(""); setNome(""); }
    setInvio(false);
  }

  async function nuovaRevisione(v: Prestazione, blocco: BloccoRevisione) {
    setInvio(true);
    setErroreForm(undefined);
    const ok = await esito(await modificaPrestazione(client, tenantId, v.id, v.version, { revision: blocco }), (d) => `${d.name}: creata la revisione ${d.current_revision?.revision_no ?? ""}. Le revisioni precedenti restano consultabili.`);
    if (!viva.current) return;
    if (ok) setPannello(null);
    setInvio(false);
  }

  async function rinomina(v: Prestazione, nuovo: string) {
    const msg = controllaNome(nuovo);
    if (msg) return setErroreForm(msg);
    if (nuovo.trim() === v.name) return setErroreForm("Il nome è uguale a quello attuale: non c'è nulla da cambiare.");
    setInvio(true);
    setErroreForm(undefined);
    const ok = await esito(await modificaPrestazione(client, tenantId, v.id, v.version, { name: nuovo.trim() }), (d) => `Rinominata: ${v.name} diventa ${d.name}.`);
    if (!viva.current) return;
    if (ok) setPannello(null);
    setInvio(false);
  }

  async function attiva(v: Prestazione, attivo: boolean) {
    setInvio(true);
    setErrore(undefined);
    await esito(await modificaPrestazione(client, tenantId, v.id, v.version, { active: attivo }), (d) => (attivo ? `Riattivata: ${d.name}.` : `Disattivata: ${d.name}.`));
    if (viva.current) setInvio(false);
  }

  return (
    <section aria-label="Scheda prestazioni">
      {puoScrivere && !pannello && (
        <div className="azioni sezione"><button type="button" className="primaria" onClick={() => apri({ id: null, modo: "crea" })}>Aggiungi prestazione</button></div>
      )}
      {errore && <p role="alert" className="messaggio errore">Errore: {errore}</p>}
      {stato.tipo === "carico" && <p>Caricamento…</p>}
      {stato.tipo === "errore" && <p role="alert" className="messaggio errore">Errore: {stato.testo}</p>}
      {stato.tipo === "ok" && voci.length === 0 && (
        <p>{puoScrivere ? "Non c'è ancora nessuna prestazione. Premi «Aggiungi prestazione» per crearne una." : "Non c'è ancora nessuna prestazione. Le aggiunge chi può modificare i cataloghi."}</p>
      )}
      {stato.tipo === "ok" && voci.length > 0 && (
        <table>
          <caption>Elenco: prestazioni</caption>
          <thead>
            <tr><th scope="col">Codice</th><th scope="col">Nome</th><th scope="col">Stato</th><th scope="col">Revisione in uso</th><th scope="col">Azioni</th></tr>
          </thead>
          <tbody>
            {voci.map((v) => (
              <tr key={v.id}>
                <td>{v.code}</td>
                <td>{v.name}</td>
                <td>{v.active ? "Attivo" : "Disattivato"}</td>
                <td>{v.current_revision ? <>n. {v.current_revision.revision_no}: {riassunto(v.current_revision)}</> : "—"}</td>
                <td>
                  <div className="azioni">
                    <button type="button" disabled={invio} onClick={() => void apriDettaglio(v)} aria-label={`Dettaglio di ${v.name}`}>Dettaglio</button>
                    {puoScrivere && <button type="button" disabled={invio} onClick={() => apri({ id: v.id, modo: "revisione" })} aria-label={`Modifica ${v.name}`}>Modifica</button>}
                    {puoScrivere && <button type="button" disabled={invio} onClick={() => apri({ id: v.id, modo: "rinomina" })} aria-label={`Rinomina ${v.name}`}>Rinomina</button>}
                    {puoScrivere && v.active && <button type="button" disabled={invio} onClick={() => void attiva(v, false)} aria-label={`Disattiva ${v.name}`}>Disattiva</button>}
                    {puoScrivere && !v.active && <button type="button" disabled={invio} onClick={() => void attiva(v, true)} aria-label={`Riattiva ${v.name}`}>Riattiva</button>}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {pannello?.modo === "crea" && (
        <div className="modulo sezione" role="group" aria-label="Nuova prestazione">
          <h3>Nuova prestazione</h3>
          <div className="campo">
            <label htmlFor={`${id}-codice`}>Codice</label>
            <input id={`${id}-codice`} type="text" value={codice} maxLength={32} onChange={(ev) => { setCodice(ev.target.value); setErroreForm(undefined); }} aria-describedby={`${id}-aiuto`} />
            <p id={`${id}-aiuto`} className="aiuto">{AIUTO_CODICE}</p>
          </div>
          <div className="campo">
            <label htmlFor={`${id}-nome`}>Nome</label>
            <input id={`${id}-nome`} type="text" value={nome} maxLength={120} onChange={(ev) => { setNome(ev.target.value); setErroreForm(undefined); }} />
          </div>
          <ModuloRevisione
            qualifiche={qualifiche}
            dotazioni={dotazioni}
            conferma="Crea la prestazione"
            spiegazione="Stai per creare una prestazione nuova, con questa prima revisione."
            invio={invio}
            errore={erroreForm}
            suInvia={(b) => void crea(b)}
            suAnnulla={() => setPannello(null)}
          />
        </div>
      )}

      {pannello?.modo === "revisione" && scelta && (
        <div className="modulo sezione" role="group" aria-label={`Nuova revisione di ${scelta.name}`}>
          <h3>Modifica di {scelta.name}</h3>
          <p>Salvare crea una <strong>nuova revisione</strong>. Le revisioni precedenti restano consultabili e non cambiano.</p>
          <ModuloRevisione
            iniziale={scelta.current_revision ?? undefined}
            qualifiche={qualifiche}
            dotazioni={dotazioni}
            conferma="Crea la nuova revisione"
            spiegazione={`Stai per creare la revisione ${(scelta.current_revision?.revision_no ?? 0) + 1} di ${scelta.name}. Le revisioni precedenti restano e non cambiano.`}
            invio={invio}
            errore={erroreForm}
            suInvia={(b) => void nuovaRevisione(scelta, b)}
            suAnnulla={() => setPannello(null)}
          />
        </div>
      )}

      {pannello?.modo === "rinomina" && scelta && <FormRinomina key={scelta.id} v={scelta} invio={invio} errore={erroreForm} suInvia={(n) => void rinomina(scelta, n)} suAnnulla={() => setPannello(null)} />}

      {pannello?.modo === "dettaglio" && scelta && (
        <div className="sezione" role="group" aria-label={`Dettaglio di ${scelta.name}`}>
          <h3>{scelta.name} ({scelta.code})</h3>
          {dettaglio === "carico" && <p>Caricamento del dettaglio…</p>}
          {dettaglio === "errore" && <p role="alert" className="messaggio errore">Errore: non è stato possibile leggere il dettaglio. Riprova.</p>}
          {typeof dettaglio === "object" && dettaglio.id === scelta.id && (
            <>
              <TabellaRevisioni revisioni={dettaglio.revisions} fuso={fuso} correnteId={dettaglio.current_revision?.id} />
              <Storico eventi={dettaglio.events} {...(fuso ? { fuso } : {})} titolo="Eventi (nomi precedenti e successivi)" />
            </>
          )}
          <button type="button" onClick={() => setPannello(null)}>Chiudi il dettaglio</button>
        </div>
      )}
    </section>
  );
}

function FormRinomina({ v, invio, errore, suInvia, suAnnulla }: { v: Prestazione; invio: boolean; errore: string | undefined; suInvia(n: string): void; suAnnulla(): void }) {
  const id = useId();
  const [n, setN] = useState(v.name);
  return (
    <form className="conferma" aria-label={`Rinomina di ${v.name}`} onSubmit={(ev) => { ev.preventDefault(); suInvia(n); }}>
      <p>Codice <strong>{v.code}</strong>: non si può cambiare. Lo storico conserva il nome precedente. La rinomina non crea una nuova revisione.</p>
      <div className="campo">
        <label htmlFor={`${id}-n`}>Nuovo nome</label>
        <input id={`${id}-n`} type="text" value={n} maxLength={120} onChange={(ev) => setN(ev.target.value)} />
      </div>
      {errore && <p role="alert" className="messaggio errore">Errore: {errore}</p>}
      <div className="azioni">
        <button type="submit" className="primaria" disabled={invio}>Salva il nuovo nome</button>
        <button type="button" disabled={invio} onClick={suAnnulla}>Annulla</button>
      </div>
    </form>
  );
}
