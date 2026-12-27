// Messaggi urgenti della sede (W-CHT-004, W-CHT-005; DEC-175). Chi la usa: l'ufficio. Azione primaria: prendere in carico. Il responsabile
// è uno solo e si vede sempre; per chiudere si scrive com'è finita, e lo legge anche l'operatore. Non cambia nessuna visita.
import { useEffect, useId, useState } from "react";
import { Messaggio, Nota, Selezione } from "../componenti/moduli";
import type { ContestoHub } from "../hub/contesto";
import type { Esito } from "../operatori/api";
import { quandoSede } from "../trasferimenti/ora";
import { ESITO_MASSIMO, leggiUrgenze, passa, passaggio, prendi, risolvi, statoUrgenza, testoErroreUrgenze, type ElencoUrgenze, type Urgenza } from "./urgenze";

export function Urgenze({ ctx, urgenze, nonLette, rileggi, suApri }: { ctx: ContestoHub; urgenze: ElencoUrgenze | null; nonLette: boolean; rileggi(): void; suApri(u: Urgenza): void }) {
  const uid = useId();
  const [errore, setErrore] = useState<string | undefined>();
  const [fatto, setFatto] = useState<string | undefined>();
  const [risolte, setRisolte] = useState<ElencoUrgenze | null>(null);
  const [erroreRisolte, setErroreRisolte] = useState<string | undefined>();
  const [prova, setProva] = useState(0);
  const [mostra, setMostra] = useState(false);
  const aperte = urgenze?.items ?? [];
  const chiavi = aperte.map((u) => u.id).join();
  useEffect(() => {
    if (!mostra) return;
    const c = new AbortController();
    leggiUrgenze(ctx, "risolte", c.signal).then((e) => {
      if (c.signal.aborted) return;
      if (e.tipo === "ok") { setRisolte(e.dati); setErroreRisolte(undefined); }
      else setErroreRisolte(ctx.fallimento(e, "La lettura delle urgenze risolte", testoErroreUrgenze));
    }, () => undefined);
    return () => c.abort();
  }, [ctx, mostra, chiavi, prova]);
  if (!urgenze && !nonLette) return null; // non ancora lette, o non si possono vedere

  /** Vero: riuscito. */
  async function fai(azione: string, chiamata: Promise<Esito<Urgenza>>, testo: string): Promise<boolean> {
    setErrore(undefined);
    setFatto(undefined);
    const e = await chiamata;
    if (e.tipo === "ok") setFatto(testo);
    else if (e.tipo === "rete") setErrore("Errore: il server non ha risposto. Può essere già riuscito: guarda l'elenco aggiornato prima di riprovare.");
    else setErrore(ctx.fallimento(e, azione, testoErroreUrgenze));
    rileggi(); // anche dopo un errore: spesso è cambiata intanto
    return e.tipo === "ok";
  }
  return (
    <section className="urgenze" aria-labelledby={`${uid}-t`}>
      <h3 id={`${uid}-t`}>Messaggi urgenti</h3>
      {nonLette && <Messaggio testo={urgenze ? "Attenzione: le urgenze non si aggiornano. Quello che vedi può essere vecchio." : "Errore: le urgenze non si leggono. L'aggiornamento si riprova da solo."} />}
      <Messaggio testo={errore} />
      <Messaggio testo={fatto} tipo="ok" />
      {urgenze && aperte.length === 0 && <p>Nessuna urgenza aperta in questa sede.</p>}
      <ul>
        {aperte.map((u) => (
          <Voce key={u.id} u={u} ctx={ctx} elenco={urgenze!} fai={fai} suApri={() => suApri(u)} />
        ))}
      </ul>
      {urgenze?.truncated && <p>Qui vedi le prime {aperte.length}, da quelle che aspettano da più tempo.</p>}
      <button type="button" aria-expanded={mostra} onClick={() => setMostra(!mostra)}>{mostra ? "Nascondi quelle risolte" : "Mostra quelle risolte"}</button>
      {mostra && <Messaggio testo={erroreRisolte && risolte ? `${erroreRisolte} Qui sotto vedi quelle di prima.` : erroreRisolte} />}
      {mostra && erroreRisolte && <button type="button" onClick={() => setProva(prova + 1)}>Riprova</button>}
      {mostra && risolte?.truncated && <p>Qui vedi le ultime {risolte.items.length}.</p>}
      {mostra && (risolte
        ? risolte.items.length === 0 ? <p>Nessuna urgenza risolta negli ultimi 30 giorni.</p> : (
          <ul aria-label="Urgenze risolte">
            {risolte.items.map((u) => <Voce key={u.id} u={u} ctx={ctx} elenco={risolte} fai={fai} suApri={() => suApri(u)} />)}
          </ul>
        )
        : !erroreRisolte && <p role="status">Caricamento…</p>)}
    </section>
  );
}

function Voce({ u, ctx, elenco, fai, suApri }: { u: Urgenza; ctx: ContestoHub; elenco: ElencoUrgenze; fai(azione: string, chiamata: Promise<Esito<Urgenza>>, testo: string): Promise<boolean>; suApri(): void }) {
  const uid = useId();
  const [modulo, setModulo] = useState<"passa" | "risolvi" | null>(null);
  const [a, setA] = useState("");
  const [esito, setEsito] = useState("");
  const [invio, setInvio] = useState(false);
  const aperta = u.state !== "risolta";
  const altri = elenco.people.filter((p) => !(p.me && u.assigned_to_me)) // due persone possono avere lo stesso nome: non si tolgono per nome;
  const scelta = altri.find((p) => p.account_id === a);
  async function esegui(azione: string, chiamata: () => Promise<Esito<Urgenza>>, testo: string) {
    if (invio) return;
    setInvio(true);
    const ok = await fai(azione, chiamata(), testo);
    setInvio(false);
    if (ok) { setModulo(null); setA(""); setEsito(""); }
  }
  return (
    <li className={u.state === "in_attesa" ? "urgenza-attesa" : undefined}>
      <p><strong>{u.operator_name}</strong> · {quandoSede(u.opened_at, ctx.fuso)}</p>
      <p className="testo-libero">{u.preview}</p>
      <p><strong>{statoUrgenza(u)}</strong>{u.outcome ? `: ${u.outcome}` : ""}</p>
      <div className="azioni">
        {elenco.can_manage && u.state === "in_attesa" && <button type="button" className="primaria" disabled={invio} onClick={() => void esegui("La presa in carico", () => prendi(ctx, u), `Fatto: l'urgenza di ${u.operator_name} è in carico a te.`)}>Prendi in carico</button>}
        {elenco.can_manage && u.state === "in_carico" && u.assigned_to_me && <button type="button" aria-expanded={modulo === "risolvi"} onClick={() => setModulo(modulo === "risolvi" ? null : "risolvi")}>Risolvi</button>}
        {elenco.can_manage && aperta && <button type="button" aria-expanded={modulo === "passa"} onClick={() => setModulo(modulo === "passa" ? null : "passa")}>Affida a una persona</button>}
        <button type="button" onClick={suApri}>Apri la conversazione</button>
      </div>
      {aperta && modulo === "risolvi" && u.assigned_to_me && (
        <form onSubmit={(e) => { e.preventDefault(); void esegui("La chiusura dell'urgenza", () => risolvi(ctx, u, esito.trim()), `Fatto: urgenza di ${u.operator_name} risolta.`); }}>
          <Nota id={`${uid}-e`} etichetta="Com'è finita" valore={esito} suCambio={setEsito} max={ESITO_MASSIMO} aiuto={`Lo legge anche ${u.operator_name}. Non scrivere dati sulla salute. Una volta risolta non si riapre.`} />
          <div className="azioni">
            <button type="submit" className="primaria" disabled={invio || !esito.trim()}>Segna come risolta</button>
            <button type="button" onClick={() => setModulo(null)}>Annulla</button>
          </div>
        </form>
      )}
      {aperta && modulo === "passa" && (
        altri.length === 0 ? <p>Nessun'altra persona dell'ufficio è disponibile adesso.</p> : (
          <form onSubmit={(e) => { e.preventDefault(); if (scelta) void esegui("Il passaggio", () => passa(ctx, u, scelta.account_id), `Fatto: l'urgenza di ${u.operator_name} è in carico a ${scelta.me ? "te" : scelta.name}.`); }}>
            <Selezione id={`${uid}-p`} etichetta="Chi se ne occupa" valore={scelta ? a : ""} vuota="Scegli fra chi è disponibile adesso" suCambio={setA} opzioni={altri.map((p) => ({ valore: p.account_id, testo: p.me ? `${p.name} (tu)` : p.name }))} />
            <div className="azioni">
              <button type="submit" className="primaria" disabled={invio || !scelta}>Conferma</button>
              <button type="button" onClick={() => setModulo(null)}>Annulla</button>
            </div>
          </form>
        )
      )}
      <details>
        <summary>Che cosa è successo</summary>
        <ol>{u.history.map((h, i) => <li key={i}>{passaggio(h, ctx.fuso)}</li>)}</ol>
      </details>
    </li>
  );
}
