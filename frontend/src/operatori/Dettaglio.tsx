// Dettaglio di un operatore (UI-RES-02): dati, qualifiche multiple, account, sede e trasferimenti (W-STA-002; dalla sede
// di destinazione in sola lettura), assenze (W-STA-004, UI-RES-03) e sforamenti reali del turno (W-STA-006, anche dalla sede di destinazione: la sede
// effettiva la decide il server). Ogni modifica usa If-Match con la versione
// letta e mostra l'esito solo dopo la risposta del server; dopo 412/428/409 si ricaricano i dati. Nessuna prestazione
// o classifica: solo anagrafica, qualifiche e collegamento all'account.
import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState, type FormEvent } from "react";
import { elencoAccount, leggiAccount, type AccountPubblico } from "../api/gestione";
import { Campo, Messaggio, Selezione } from "../componenti/moduli";
import RiquadroPassword, { type PasswordTemporanea } from "../componenti/RiquadroPassword";
import {
  collegaAccount, leggiOperatore, modificaOperatore, sostituisciDotazioni, sostituisciQualifiche,
  type Esito, type MotivoNonAttivo, type Operatore, type OperatoreDettaglio,
} from "./api";
import type { ContestoOperatori } from "./contesto";
import SedeTrasferimenti from "../trasferimenti/SedeTrasferimenti";
import Assenze from "./Assenze";
import Sforamenti from "./Sforamenti";
import { AIUTO_USERNAME_OPERATORE, MOTIVI, testoMotivo, testoStato, TESTO_RETE } from "./testi";

const data = (iso: string) => iso.split("-").reverse().join("/");
const quandoFmt = (iso: string, fuso: string) => new Intl.DateTimeFormat("it-IT", { dateStyle: "short", timeStyle: "short", timeZone: fuso }).format(new Date(iso));
const AZIONI: Record<string, string> = {
  creato: "Operatore creato", anagrafica_modificata: "Nome o cognome modificati", stato_cambiato: "Stato cambiato",
  guida_modificata: "Abilitazione alla guida cambiata", qualifiche_aggiornate: "Qualifiche aggiornate", account_collegato: "Account collegato",
};

type Testo = { testo: string; ok?: boolean } | undefined;

export default function Dettaglio({ ctx, id, suTorna, suCambiato }: { ctx: ContestoOperatori; id: string; suTorna(): void; suCambiato(): void }) {
  const { client, tenantId, siteId, fuso, fallimento } = ctx;
  const uid = useId();
  const [op, setOp] = useState<OperatoreDettaglio | "carico" | { errore: string }>("carico");
  const [avviso, setAvviso] = useState<string | undefined>();
  const attivo = useRef(true);
  const fallimentoRef = useRef(fallimento);
  fallimentoRef.current = fallimento;

  const carica = useCallback(async (segnale?: AbortSignal) => {
    const e = await leggiOperatore(client, tenantId, siteId, id, segnale);
    if (segnale?.aborted || !attivo.current) return;
    const errore = e.tipo === "ok" ? undefined : e.tipo === "rete" ? TESTO_RETE("Il caricamento") : fallimentoRef.current(e, "Il caricamento");
    setAvviso(errore);
    if (e.tipo === "ok") setOp(e.dati);
    // un ricaricamento fallito non smonta il dettaglio gia mostrato (es. password temporanea appena creata): solo avviso
    else setOp((v) => (typeof v === "object" && "id" in v ? v : { errore: errore ?? "" }));
  }, [client, tenantId, siteId, id]);
  useEffect(() => {
    attivo.current = true;
    const c = new AbortController();
    setOp("carico");
    void carica(c.signal).catch(() => undefined);
    return () => { attivo.current = false; c.abort(); };
  }, [carica]);

  const titolo = useRef<HTMLHeadingElement>(null);
  const pronto = typeof op === "object" && "id" in op;
  useEffect(() => { if (pronto) titolo.current?.focus(); }, [pronto]); // il focus passa al titolo del dettaglio

  if (op === "carico") return <p role="status">Caricamento dell'operatore…</p>;
  if ("errore" in op) {
    return (
      <>
        <Messaggio testo={op.errore} />
        <button type="button" onClick={suTorna}>Torna all'elenco</button>
      </>
    );
  }
  const nome = `${op.last_name} ${op.first_name}`;
  // Visto dalla sede di destinazione (l'operatore e di un'altra sede): solo lettura, anagrafica e qualifiche restano
  // della sede principale (DEC-72/73). Il server comunque rifiuterebbe le scritture.
  const soloLettura = op.main_site_id !== ctx.siteId;
  return (
    <article className="gestione" aria-labelledby={`${uid}-titolo`}>
      <div>
        <button type="button" onClick={suTorna}>Torna all'elenco</button>
        <h3 id={`${uid}-titolo`} tabIndex={-1} ref={titolo}>Operatore {nome}</h3>
      </div>
      {avviso && <Messaggio testo={`${avviso} I dati mostrati potrebbero non essere aggiornati.`} />}
      {soloLettura ? (
        <DatiSolaLettura op={op} />
      ) : (
        <>
          <Dati ctx={ctx} op={op} ricarica={() => carica()} suAggiornato={(o) => { setOp(o); suCambiato(); }} />
          <Qualifiche ctx={ctx} op={op} ricarica={() => carica()} suAggiornato={(o) => { setOp((v) => (typeof v === "object" && "id" in v ? { ...v, ...o } : v)); suCambiato(); void carica(); }} />
          <Dotazione ctx={ctx} op={op} ricarica={() => carica()} suAggiornato={(o) => { setOp((v) => (typeof v === "object" && "id" in v ? { ...v, ...o } : v)); suCambiato(); void carica(); }} />
          <AccountSezione ctx={ctx} op={op} ricarica={() => carica()} suAggiornato={(o) => { setOp((v) => (typeof v === "object" && "id" in v ? { ...v, ...o } : v)); suCambiato(); void carica(); }} />
        </>
      )}
      <SedeTrasferimenti ctx={ctx} op={op} soloLettura={soloLettura} ricarica={async () => { await carica(); suCambiato(); }} />
      <Assenze ctx={ctx} operatoreId={op.id} />
      <Sforamenti ctx={ctx} operatoreId={op.id} />
      {!soloLettura && (
        <section className="sezione" aria-labelledby={`${uid}-cron`}>
          <h4 id={`${uid}-cron`}>Cronologia</h4>
          {op.events.length === 0 ? <p>Nessuna modifica registrata.</p> : (
            <table>
              <caption>Modifiche all'operatore (orari della sede)</caption>
              <thead><tr><th scope="col">Quando</th><th scope="col">Che cosa</th><th scope="col">Dettaglio</th></tr></thead>
              <tbody>
                {[...op.events].reverse().map((ev, i) => (
                  <tr key={`${ev.created_at}-${i}`}>
                    <td className="numeri">{quandoFmt(ev.created_at, fuso)}</td>
                    <td>{AZIONI[ev.action] ?? "Modifica"}</td>
                    <td>{[
                      ev.status_after ? `Stato: ${testoStato(ev.status_after)}${ev.reason_code ? ` (${testoMotivo(ev.reason_code)})` : ""}` : "",
                      ev.driving_eligible_after === null || ev.driving_eligible_after === undefined ? "" : `Guida: ${ev.driving_eligible_after ? "abilitato" : "non abilitato"}`,
                      ev.added_qualification_ids.length ? `Aggiunte: ${ev.added_qualification_ids.length}` : "",
                      ev.removed_qualification_ids.length ? `Tolte: ${ev.removed_qualification_ids.length}` : "",
                    ].filter(Boolean).join("; ")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
      )}
    </article>
  );
}

/** Dettaglio visto dalla sede di destinazione: codice, nome e qualifiche, senza moduli, account o cronologia. */
function DatiSolaLettura({ op }: { op: OperatoreDettaglio }) {
  const uid = useId();
  return (
    <section className="modulo" aria-labelledby={`${uid}-t`}>
      <h4 id={`${uid}-t`}>Dati dell'operatore (sola lettura)</h4>
      <p className="messaggio attenzione">Attenzione: questo operatore è di un'altra sede e ti è stato trasferito per un periodo. Nome, qualifiche e account li modifica la sua sede principale.</p>
      <dl className="valori">
        <div><dt>Codice</dt><dd>{op.code}</dd></div>
        <div><dt>Cognome e nome</dt><dd>{op.last_name} {op.first_name}</dd></div>
        <div><dt>Qualifiche</dt><dd>{op.qualifications.length === 0 ? "Nessuna" : op.qualifications.map((q) => `${q.label} (${q.code})`).join(", ")}</dd></div>
      </dl>
    </section>
  );
}

interface PropsSezione { ctx: ContestoOperatori; op: OperatoreDettaglio; ricarica(): Promise<void> }

/** Esito comune di una scrittura: i conflitti di versione e di stato ricaricano i dati, cosi si vede cosa e cambiato. */
async function dopoErrore(e: Exclude<Esito<unknown>, { tipo: "ok" }>, ctx: ContestoOperatori, azione: string, ricarica: () => Promise<void>): Promise<string> {
  const testo = e.tipo === "rete" ? TESTO_RETE(azione) : ctx.fallimento(e, azione);
  if (e.tipo === "problema" && [409, 412, 428].includes(e.problema.stato) && e.problema.code !== "codice_operatore_esistente") await ricarica();
  return testo;
}

// --- Dati ---

function Dati({ ctx, op, ricarica, suAggiornato }: PropsSezione & { suAggiornato(o: OperatoreDettaglio): void }) {
  const uid = useId();
  const [nome, setNome] = useState(op.first_name);
  const [cognome, setCognome] = useState(op.last_name);
  const [guida, setGuida] = useState(op.driving_eligible);
  const [stato, setStato] = useState<string>(op.status);
  const [motivo, setMotivo] = useState<string>("");
  const [conferma, setConferma] = useState(false);
  const [invio, setInvio] = useState(false);
  const [esito, setEsito] = useState<Testo>();
  const viva = useRef(true);
  useEffect(() => () => { viva.current = false; }, []);
  // Dopo un ricaricamento (versione nuova) il modulo riparte dai dati del server.
  // insieme al disegno, non dopo: ciò che si scrive appena salvato non deve essere riportato a prima
  useLayoutEffect(() => { setNome(op.first_name); setCognome(op.last_name); setGuida(op.driving_eligible); setStato(op.status); setMotivo(""); setConferma(false); }, [op.version, op.first_name, op.last_name, op.driving_eligible, op.status]);

  const cambiaStato = stato !== op.status;
  const corpo = {
    ...(nome.trim() !== op.first_name ? { first_name: nome.trim() } : {}),
    ...(cognome.trim() !== op.last_name ? { last_name: cognome.trim() } : {}),
    ...(guida !== op.driving_eligible ? { driving_eligible: guida } : {}),
    ...(cambiaStato ? { status: stato as "attivo" | "non_attivo", ...(stato === "non_attivo" ? { reason_code: motivo as MotivoNonAttivo } : {}) } : {}),
  };
  const modificato = Object.keys(corpo).length > 0;
  const manca = !nome.trim() || !cognome.trim() || (stato === "non_attivo" && cambiaStato && !motivo);

  async function invia(ev: FormEvent) {
    ev.preventDefault();
    if (invio || !modificato || manca) return;
    if (cambiaStato && !conferma) return setConferma(true);
    setInvio(true);
    setEsito(undefined);
    const e = await modificaOperatore(ctx.client, ctx.tenantId, ctx.siteId, op.id, op.version, corpo);
    if (!viva.current) return;
    setInvio(false);
    setConferma(false);
    if (e.tipo === "ok") {
      suAggiornato(e.dati);
      setEsito({ testo: `Fatto: dati di ${e.dati.last_name} ${e.dati.first_name} aggiornati.`, ok: true });
    } else {
      const t = await dopoErrore(e, ctx, "La modifica", ricarica);
      if (viva.current) setEsito({ testo: t });
    }
  }

  return (
    <form className="modulo" onSubmit={(ev) => void invia(ev)} aria-labelledby={`${uid}-t`}>
      <h4 id={`${uid}-t`}>Dati dell'operatore</h4>
      <dl className="valori">
        <div><dt>Codice (non si cambia)</dt><dd>{op.code}</dd></div>
        <div><dt>Stato attuale</dt><dd>{testoStato(op.status)}{op.status_reason_code ? ` (${testoMotivo(op.status_reason_code)})` : ""}</dd></div>
      </dl>
      <Messaggio testo={esito?.testo} {...(esito?.ok ? { tipo: "ok" as const } : {})} />
      <Campo id={`${uid}-nome`} etichetta="Nome" valore={nome} suCambio={setNome} />
      <Campo id={`${uid}-cognome`} etichetta="Cognome" valore={cognome} suCambio={setCognome} />
      <label className="opzione"><input type="checkbox" checked={guida} onChange={(ev) => setGuida(ev.target.checked)} />Abilitato alla guida</label>
      <Selezione
        id={`${uid}-stato`}
        etichetta="Stato"
        valore={stato}
        suCambio={(v) => { setStato(v); setConferma(false); }}
        opzioni={[{ valore: "attivo", testo: "Attivo" }, { valore: "non_attivo", testo: "Non attivo" }]}
      />
      {cambiaStato && stato === "non_attivo" && (
        <Selezione id={`${uid}-motivo`} etichetta="Motivo" valore={motivo} suCambio={setMotivo} vuota="Scegli un motivo" opzioni={MOTIVI.map((m) => ({ valore: m.valore, testo: m.testo }))} aiuto="L'elenco dei motivi è provvisorio: non c'è testo libero." />
      )}
      {conferma && (
        <p className="messaggio attenzione" role="alert">
          Attenzione: stai per impostare l'operatore {op.last_name} {op.first_name} come {testoStato(stato).toLowerCase()}{stato === "non_attivo" ? ` (${testoMotivo(motivo)})` : ""}. Le visite già pianificate non vengono toccate da questa azione. Conferma per procedere.
        </p>
      )}
      <div className="azioni">
        <button type="submit" className="primaria" disabled={invio || !modificato || manca}>
          {invio ? "Salvataggio in corso…" : conferma ? "Conferma il cambio di stato" : cambiaStato ? "Controlla il cambio di stato" : "Salva i dati"}
        </button>
        {conferma && <button type="button" onClick={() => setConferma(false)}>Annulla</button>}
      </div>
    </form>
  );
}

// --- Qualifiche ---

function Qualifiche({ ctx, op, ricarica, suAggiornato }: PropsSezione & { suAggiornato(o: Operatore): void }) {
  const uid = useId();
  const attuali = op.qualifications.map((q) => q.qualification_id);
  const [scelte, setScelte] = useState<string[]>(attuali);
  const [invio, setInvio] = useState(false);
  const [esito, setEsito] = useState<Testo>();
  const viva = useRef(true);
  useEffect(() => () => { viva.current = false; }, []);
  const chiave = attuali.slice().sort().join();
  useLayoutEffect(() => setScelte(attuali), [op.version, chiave]);

  // Si offrono le qualifiche attive; quelle gia assegnate ma disattivate restano visibili e si possono togliere.
  const opzioni = [
    ...ctx.qualifiche.filter((q) => q.active || attuali.includes(q.id)),
    ...op.qualifications.filter((q) => !ctx.qualifiche.some((c) => c.id === q.qualification_id)).map((q) => ({ id: q.qualification_id, code: q.code, label: q.label, active: ctx.cataloghi === "ok" ? false : undefined })),
  ];
  const modificato = scelte.slice().sort().join() !== chiave;
  const dal = (id: string) => op.qualifications.find((q) => q.qualification_id === id)?.valid_from;

  async function salva(ev: FormEvent) {
    ev.preventDefault();
    if (invio || !modificato) return;
    setInvio(true);
    setEsito(undefined);
    const e = await sostituisciQualifiche(ctx.client, ctx.tenantId, ctx.siteId, op.id, op.version, scelte);
    if (!viva.current) return;
    setInvio(false);
    if (e.tipo === "ok") {
      suAggiornato(e.dati);
      setEsito({ testo: `Fatto: qualifiche aggiornate (${e.dati.qualifications.length}).`, ok: true });
    } else {
      const t = await dopoErrore(e, ctx, "L'aggiornamento delle qualifiche", ricarica);
      if (viva.current) setEsito({ testo: t });
    }
  }

  return (
    <form className="modulo" onSubmit={(ev) => void salva(ev)} aria-labelledby={`${uid}-t`}>
      <h4 id={`${uid}-t`}>Qualifiche</h4>
      <p>Un operatore può averne più d'una. Togliere una qualifica la chiude da oggi: lo storico resta.</p>
      <Messaggio testo={esito?.testo} {...(esito?.ok ? { tipo: "ok" as const } : {})} />
      {ctx.cataloghi === "errore" && <p className="messaggio attenzione" role="alert">Attenzione: l'elenco delle qualifiche non è disponibile. Ricarica la pagina.</p>}
      <fieldset>
        <legend>Qualifiche dell'operatore</legend>
        {opzioni.length === 0 && <p>Nessuna qualifica nei cataloghi. Aggiungile dalla pagina Cataloghi.</p>}
        {opzioni.map((q) => (
          <label key={q.id} className="opzione">
            <input type="checkbox" checked={scelte.includes(q.id)} onChange={(ev) => setScelte((s) => (ev.target.checked ? [...s, q.id] : s.filter((x) => x !== q.id)))} />
            {q.label} ({q.code}){q.active === false ? " – disattivata" : ""}{dal(q.id) ? `, dal ${data(dal(q.id)!)}` : ""}
          </label>
        ))}
      </fieldset>
      <button type="submit" className="primaria" disabled={invio || !modificato}>{invio ? "Salvataggio in corso…" : "Salva qualifiche"}</button>
    </form>
  );
}

// --- Dotazione standard (DEC-76) ---

function Dotazione({ ctx, op, ricarica, suAggiornato }: PropsSezione & { suAggiornato(o: Operatore): void }) {
  const uid = useId();
  const attuali = op.equipment.map((q) => q.equipment_type_id);
  const [scelte, setScelte] = useState<string[]>(attuali);
  const [invio, setInvio] = useState(false);
  const [esito, setEsito] = useState<Testo>();
  const viva = useRef(true);
  useEffect(() => () => { viva.current = false; }, []);
  const chiave = attuali.slice().sort().join();
  useLayoutEffect(() => setScelte(attuali), [op.version, chiave]);

  // Si offrono i tipi attivi; quelli gia assegnati ma disattivati restano visibili e si possono togliere.
  const opzioni = [
    ...ctx.dotazioni.filter((t) => t.active || attuali.includes(t.id)),
    ...op.equipment.filter((q) => !ctx.dotazioni.some((c) => c.id === q.equipment_type_id)).map((q) => ({ id: q.equipment_type_id, code: q.code, label: q.label, active: ctx.dotazioniStato === "ok" ? false : undefined })),
  ];
  const modificato = scelte.slice().sort().join() !== chiave;
  const dal = (id: string) => op.equipment.find((q) => q.equipment_type_id === id)?.valid_from;

  async function salva(ev: FormEvent) {
    ev.preventDefault();
    if (invio || !modificato) return;
    setInvio(true);
    setEsito(undefined);
    const e = await sostituisciDotazioni(ctx.client, ctx.tenantId, ctx.siteId, op.id, op.version, scelte);
    if (!viva.current) return;
    setInvio(false);
    if (e.tipo === "ok") {
      suAggiornato(e.dati);
      setEsito({ testo: `Fatto: dotazione standard aggiornata (${e.dati.equipment.length}).`, ok: true });
    } else {
      const t = await dopoErrore(e, ctx, "L'aggiornamento della dotazione", ricarica);
      if (viva.current) setEsito({ testo: t });
    }
  }

  return (
    <form className="modulo" onSubmit={(ev) => void salva(ev)} aria-labelledby={`${uid}-t`}>
      <h4 id={`${uid}-t`}>Dotazione standard</h4>
      <p>I tipi di dotazione che l'operatore ha con sé di solito. Non è un inventario: non ci sono quantità né singoli oggetti. Serve a segnalare, nella ricerca per prestazione, se manca una dotazione richiesta. Togliere un tipo lo chiude da oggi: lo storico resta.</p>
      <Messaggio testo={esito?.testo} {...(esito?.ok ? { tipo: "ok" as const } : {})} />
      {ctx.dotazioniStato === "errore" && <p className="messaggio attenzione" role="alert">Attenzione: l'elenco dei tipi di dotazione non è disponibile. Ricarica la pagina.</p>}
      <fieldset>
        <legend>Tipi di dotazione dell'operatore</legend>
        {ctx.dotazioniStato === "carico" && <p>Caricamento dei tipi di dotazione…</p>}
        {opzioni.length === 0 && ctx.dotazioniStato === "ok" && <p>Nessun tipo di dotazione nei cataloghi. Aggiungili dalla pagina Cataloghi.</p>}
        {opzioni.map((t) => (
          <label key={t.id} className="opzione">
            <input type="checkbox" checked={scelte.includes(t.id)} onChange={(ev) => setScelte((s) => (ev.target.checked ? [...s, t.id] : s.filter((x) => x !== t.id)))} />
            {t.label} ({t.code}){t.active === false ? " – tipo disattivato" : ""}{dal(t.id) ? `, dal ${data(dal(t.id)!)}` : ""}
          </label>
        ))}
      </fieldset>
      <button type="submit" className="primaria" disabled={invio || !modificato}>{invio ? "Salvataggio in corso…" : "Salva dotazione"}</button>
    </form>
  );
}

// --- Account ---

function AccountSezione({ ctx, op, ricarica, suAggiornato }: PropsSezione & { suAggiornato(o: Operatore): void }) {
  const uid = useId();
  const [conto, setConto] = useState<AccountPubblico | "carico" | "assente" | undefined>();
  const [candidati, setCandidati] = useState<AccountPubblico[] | "carico" | "errore">("carico");
  const [scelto, setScelto] = useState("");
  const [modo, setModo] = useState<"collega" | "crea">("collega");
  const [username, setUsername] = useState("");
  const [visualizzato, setVisualizzato] = useState("");
  const [invio, setInvio] = useState(false);
  const [esito, setEsito] = useState<Testo>();
  const [password, setPassword] = useState<PasswordTemporanea | null>(null);
  const viva = useRef(true);
  const { client, tenantId, siteId, fuso } = ctx;
  const accountId = op.account_id;
  const fallimentoRef = useRef(ctx.fallimento);
  fallimentoRef.current = ctx.fallimento;
  useEffect(() => () => { viva.current = false; }, []);

  // Account collegato (best effort): se il server non lo concede resta la dicitura generica.
  useEffect(() => {
    if (!accountId) return setConto(undefined);
    const c = new AbortController();
    setConto("carico");
    void leggiAccount(client, tenantId, accountId, c.signal).then((e) => {
      if (!c.signal.aborted) setConto(e.tipo === "ok" ? e.dati : "assente");
    });
    return () => c.abort();
  }, [client, tenantId, accountId]);

  // Candidati al collegamento: account Operatore non disattivati con ambito esattamente questa sede.
  const senzaAccount = !accountId;
  useEffect(() => {
    if (!senzaAccount) return;
    const c = new AbortController();
    setCandidati("carico");
    // Tutte le pagine (tetto di 20 pagine da 100), poi filtro: il server verifica comunque il collegamento.
    void (async () => {
      const tutti: AccountPubblico[] = [];
      let cursore: string | undefined;
      for (let i = 0; i < 20; i += 1) {
        const e = await elencoAccount(client, tenantId, cursore ? { cursore } : {}, c.signal);
        if (c.signal.aborted) return;
        if (e.tipo !== "ok") return setCandidati("errore");
        tutti.push(...e.dati.items);
        cursore = e.dati.next ?? undefined;
        if (!cursore) break;
      }
      setCandidati(tutti.filter((a) => a.role_code === "operatore" && a.status !== "disattivato" && a.site_ids.length === 1 && a.site_ids[0] === siteId));
    })().catch(() => undefined);
    return () => c.abort();
  }, [client, tenantId, siteId, senzaAccount, op.version]);

  async function invia(ev: FormEvent) {
    ev.preventDefault();
    if (invio) return;
    const corpo = modo === "collega" ? (scelto ? { account_id: scelto } : null) : { new_account: { username: username.trim(), ...(visualizzato.trim() ? { display_name: visualizzato.trim() } : {}) } };
    if (!corpo) return setEsito({ testo: "Errore: scegli l'account da collegare." });
    setInvio(true);
    setEsito(undefined);
    const e = await collegaAccount(client, tenantId, siteId, op.id, op.version, corpo);
    if (!viva.current) return;
    setInvio(false);
    if (e.tipo === "ok") {
      suAggiornato(e.dati.operator);
      setScelto(""); setUsername(""); setVisualizzato("");
      if (e.dati.account && e.dati.password_temporanea && e.dati.temp_expires_at) {
        setPassword({ username: e.dati.account.username, displayName: e.dati.account.display_name, password: e.dati.password_temporanea, scadenza: e.dati.temp_expires_at });
      } else setEsito({ testo: "Fatto: account collegato all'operatore.", ok: true });
    } else {
      const t = await dopoErrore(e, ctx, "Il collegamento", ricarica);
      if (viva.current) setEsito({ testo: t });
    }
  }

  if (password) {
    return (
      <RiquadroPassword
        dati={password}
        titolo="Account creato: password temporanea"
        fuso={fuso}
        suChiudi={() => { setPassword(null); setEsito({ testo: "Fatto: account creato e collegato all'operatore.", ok: true }); }}
      />
    );
  }
  return (
    <section className="modulo" aria-labelledby={`${uid}-t`}>
      <h4 id={`${uid}-t`}>Account</h4>
      <Messaggio testo={esito?.testo} {...(esito?.ok ? { tipo: "ok" as const } : {})} />
      {accountId ? (
        <>
          {conto === "carico" && <p role="status">Caricamento dell'account…</p>}
          {typeof conto === "object" ? (
            <dl className="valori">
              <div><dt>Nome utente</dt><dd>{conto.username}</dd></div>
              <div><dt>Stato dell'account</dt><dd>{{ in_attesa: "In attesa del primo accesso", attivo: "Attivo", sospeso: "Sospeso", disattivato: "Disattivato" }[conto.status]}</dd></div>
            </dl>
          ) : conto === "assente" ? <p>Un account è collegato a questo operatore.</p> : null}
          <p>Sospensione, disattivazione e nuova password si gestiscono dalla pagina Account. Il collegamento non si cambia.</p>
        </>
      ) : (
        <form onSubmit={(ev) => void invia(ev)}>
          <p>Questo operatore non ha un account: senza account non può usare l'app. Collega un account Operatore esistente di questa sede oppure creane uno nuovo.</p>
          <fieldset>
            <legend>Che cosa vuoi fare</legend>
            <label className="opzione"><input type="radio" name={`${uid}-modo`} checked={modo === "collega"} onChange={() => setModo("collega")} />Collega un account esistente</label>
            <label className="opzione"><input type="radio" name={`${uid}-modo`} checked={modo === "crea"} onChange={() => setModo("crea")} />Crea un nuovo account</label>
          </fieldset>
          {modo === "collega" ? (
            candidati === "carico" ? <p role="status">Caricamento degli account…</p>
            : candidati === "errore" ? <p className="messaggio attenzione" role="alert">Attenzione: l'elenco degli account non è disponibile (serve il permesso di gestire gli account). Puoi creare un nuovo account.</p>
            : candidati.length === 0 ? <p>Nessun account Operatore libero con accesso solo a questa sede. Creane uno nuovo.</p>
            : <Selezione id={`${uid}-conto`} etichetta="Account da collegare" valore={scelto} suCambio={setScelto} vuota="Scegli un account" opzioni={candidati.map((a) => ({ valore: a.id, testo: `${a.display_name} (${a.username})` }))} />
          ) : (
            <>
              <Campo id={`${uid}-username`} etichetta="Nome utente" valore={username} suCambio={setUsername} aiuto={AIUTO_USERNAME_OPERATORE} />
              <div className="campo">
                <label htmlFor={`${uid}-visualizzato`}>Nome visualizzato (facoltativo)</label>
                <input id={`${uid}-visualizzato`} type="text" maxLength={120} value={visualizzato} onChange={(ev) => setVisualizzato(ev.target.value)} />
                <p className="aiuto">Se vuoto, si usa nome e cognome dell'operatore. L'account nasce con accesso a questa sola sede e una password temporanea che vedrai una volta.</p>
              </div>
            </>
          )}
          <button type="submit" className="primaria" disabled={invio || (modo === "collega" && !scelto)}>
            {invio ? "Operazione in corso…" : modo === "collega" ? "Collega l'account" : "Crea e collega l'account"}
          </button>
        </form>
      )}
    </section>
  );
}
