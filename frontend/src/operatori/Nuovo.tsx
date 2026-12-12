// Creazione di un operatore (UI-RES-02): anagrafica, abilitazione alla guida, qualifiche multiple e, se serve, un account
// nuovo con password temporanea (mostrata una sola volta). Il server crea l'operatore e poi le qualifiche si assegnano con
// una seconda richiesta (il contratto non le accetta nella creazione): se la seconda fallisce, l'operatore esiste e lo si
// dice chiaramente. Nessun «creato» prima della risposta del server.
import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { Campo, Messaggio } from "../componenti/moduli";
import RiquadroPassword, { type PasswordTemporanea } from "../componenti/RiquadroPassword";
import { creaOperatore, sostituisciQualifiche, type CreaOperatore, type Operatore } from "./api";
import type { ContestoOperatori } from "./contesto";
import { AIUTO_CODICE, AIUTO_USERNAME_OPERATORE, CODICE_OPERATORE, testoProblema, TESTO_RETE } from "./testi";

interface Fatto { operatore: Operatore; omonimi: number; avviso?: string | undefined; conAccount: boolean }

export default function Nuovo({ ctx, suTorna, suApri }: { ctx: ContestoOperatori; suTorna(): void; suApri(id: string): void }) {
  const { client, tenantId, siteId, fuso, qualifiche, fallimento } = ctx;
  const uid = useId();
  const [codice, setCodice] = useState("");
  const [nome, setNome] = useState("");
  const [cognome, setCognome] = useState("");
  const [guida, setGuida] = useState(true);
  const [scelte, setScelte] = useState<string[]>([]);
  const [account, setAccount] = useState(false);
  const [username, setUsername] = useState("");
  const [visualizzato, setVisualizzato] = useState("");
  const [invio, setInvio] = useState(false);
  const [errore, setErrore] = useState<string | undefined>();
  const [password, setPassword] = useState<PasswordTemporanea | null>(null);
  const [fatto, setFatto] = useState<Fatto | null>(null);
  const viva = useRef(true);
  const titolo = useRef<HTMLHeadingElement>(null);
  const titoloFatto = useRef<HTMLHeadingElement>(null);
  useEffect(() => { viva.current = true; return () => { viva.current = false; }; }, []);
  useEffect(() => { (fatto && !password ? titoloFatto : titolo).current?.focus(); }, [fatto, password]); // il focus segue il passo

  async function invia(ev: FormEvent) {
    ev.preventDefault();
    if (invio) return;
    if (!CODICE_OPERATORE.test(codice.trim())) return setErrore(`Errore: il codice non è valido. ${AIUTO_CODICE}`);
    setInvio(true);
    setErrore(undefined);
    const corpo: CreaOperatore = {
      code: codice.trim(), first_name: nome.trim(), last_name: cognome.trim(), driving_eligible: guida,
      ...(account ? { new_account: { username: username.trim(), ...(visualizzato.trim() ? { display_name: visualizzato.trim() } : {}) } } : {}),
    };
    const e = await creaOperatore(client, tenantId, siteId, corpo);
    if (!viva.current) return;
    if (e.tipo !== "ok") {
      setInvio(false);
      return setErrore(e.tipo === "rete" ? TESTO_RETE("La creazione") : fallimento(e, "La creazione"));
    }
    // L'operatore esiste: da qui in poi nessun errore cancella questo fatto.
    let operatore = e.dati.operator;
    let avviso: string | undefined;
    if (scelte.length > 0) {
      const q = await sostituisciQualifiche(client, tenantId, siteId, operatore.id, operatore.version, scelte);
      if (!viva.current) return;
      if (q.tipo === "ok") operatore = q.dati;
      else avviso = `Attenzione: l'operatore è stato creato ma le qualifiche non sono state assegnate. ${q.tipo === "rete" ? TESTO_RETE("L'assegnazione") : q.tipo === "problema" ? testoProblema(q.problema, "L'assegnazione").replace(/^Errore: /, "") : fallimento(q, "L'assegnazione")} Aprilo e assegnale da lì.`;
    }
    setInvio(false);
    if (e.dati.account && e.dati.password_temporanea && e.dati.temp_expires_at) {
      setPassword({ username: e.dati.account.username, displayName: e.dati.account.display_name, password: e.dati.password_temporanea, scadenza: e.dati.temp_expires_at });
    }
    setFatto({ operatore, omonimi: e.dati.homonym_operator_ids.length, avviso, conAccount: Boolean(e.dati.account) });
  }

  if (password) {
    return <RiquadroPassword dati={password} titolo="Account creato: password temporanea" fuso={fuso} suChiudi={() => setPassword(null)} />;
  }
  if (fatto) {
    const o = fatto.operatore;
    return (
      <section className="modulo" aria-labelledby={`${uid}-fatto`}>
        <h3 id={`${uid}-fatto`} tabIndex={-1} ref={titoloFatto}>Operatore creato</h3>
        <Messaggio testo={`Fatto: operatore ${o.last_name} ${o.first_name} (${o.code}) creato${fatto.conAccount ? " con un account collegato" : ""}.`} tipo="ok" />
        <Messaggio testo={fatto.avviso} />
        {fatto.omonimi > 0 && (
          <p className="messaggio attenzione" role="alert">
            Attenzione: in questa sede {fatto.omonimi === 1 ? "c'è già un operatore con lo stesso nome e cognome" : `ci sono già ${fatto.omonimi} operatori con lo stesso nome e cognome`}. Non sono stati uniti: controlla l'elenco che non sia un doppione.
          </p>
        )}
        <div className="azioni">
          <button type="button" className="primaria" onClick={() => suApri(o.id)}>Apri {o.last_name} {o.first_name}</button>
          <button type="button" onClick={suTorna}>Torna all'elenco</button>
        </div>
      </section>
    );
  }
  const attive = qualifiche.filter((q) => q.active);
  return (
    <form className="modulo" onSubmit={(ev) => void invia(ev)} aria-labelledby={`${uid}-t`}>
      <h3 id={`${uid}-t`} tabIndex={-1} ref={titolo}>Nuovo operatore</h3>
      <p>L'operatore nasce attivo nella sede attiva e vi resta come sede principale.</p>
      <Messaggio testo={errore} />
      <Campo id={`${uid}-codice`} etichetta="Codice operatore" valore={codice} suCambio={setCodice} aiuto={AIUTO_CODICE} />
      <Campo id={`${uid}-nome`} etichetta="Nome" valore={nome} suCambio={setNome} />
      <Campo id={`${uid}-cognome`} etichetta="Cognome" valore={cognome} suCambio={setCognome} />
      <label className="opzione"><input type="checkbox" checked={guida} onChange={(ev) => setGuida(ev.target.checked)} />Abilitato alla guida</label>
      <fieldset>
        <legend>Qualifiche (anche più di una)</legend>
        {ctx.cataloghi === "errore" && <p className="messaggio attenzione" role="alert">Attenzione: l'elenco delle qualifiche non è disponibile. Puoi assegnarle più tardi.</p>}
        {ctx.cataloghi === "ok" && attive.length === 0 && <p>Nessuna qualifica attiva nei cataloghi. Aggiungila dalla pagina Cataloghi.</p>}
        {attive.map((q) => (
          <label key={q.id} className="opzione">
            <input type="checkbox" checked={scelte.includes(q.id)} onChange={(ev) => setScelte((s) => (ev.target.checked ? [...s, q.id] : s.filter((x) => x !== q.id)))} />
            {q.label} ({q.code})
          </label>
        ))}
      </fieldset>
      <fieldset>
        <legend>Account per l'app</legend>
        <label className="opzione"><input type="checkbox" checked={account} onChange={(ev) => setAccount(ev.target.checked)} />Crea subito un account collegato</label>
        <p className="aiuto">Serve anche il permesso di gestire gli account. Senza account l'operatore si può creare ora e collegare dopo.</p>
        {account && (
          <>
            <Campo id={`${uid}-username`} etichetta="Nome utente" valore={username} suCambio={setUsername} aiuto={AIUTO_USERNAME_OPERATORE} />
            <div className="campo">
              <label htmlFor={`${uid}-visualizzato`}>Nome visualizzato (facoltativo)</label>
              <input id={`${uid}-visualizzato`} type="text" maxLength={120} value={visualizzato} onChange={(ev) => setVisualizzato(ev.target.value)} />
              <p className="aiuto">Se vuoto, si usa nome e cognome. L'account nasce con una password temporanea che vedrai una sola volta.</p>
            </div>
          </>
        )}
      </fieldset>
      <div className="azioni">
        <button type="submit" className="primaria" disabled={invio}>{invio ? "Creazione in corso…" : "Crea operatore"}</button>
        <button type="button" disabled={invio} onClick={suTorna}>Annulla</button>
      </div>
    </form>
  );
}
