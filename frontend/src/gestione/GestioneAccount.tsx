// UI-ADM-01 «Account» e UI-ADM-02 dettaglio (W-CFG-003 passo 2; HCM-09 §8). Il server e autoritativo: l'hub non da per
// riuscita nessuna azione prima della risposta e non deduce permessi (403 = messaggio senza dettagli). Password
// temporanee (DEC-53) mostrate UNA volta e mai salvate. Il ruolo non si cambia (DEC-33). Sessioni e dispositivi
// di un account (UI-ADM-03) sono un passo successivo.
import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import type { Profilo } from "../api/accesso";
import type { Client } from "../api/client";
import {
  cambiaStato,
  creaAccount,
  leggiAccount,
  limitaTrattamento,
  modificaAccount,
  reimpostaPassword,
  reimpostaTotp,
  type AccountPubblico,
  type MotivoPrivacy,
  type RuoloAccount,
} from "../api/gestione";
import { Campo, Messaggio, Selezione } from "../componenti/moduli";
import RiquadroPassword, { type PasswordTemporanea } from "../componenti/RiquadroPassword";
import Conferma from "./Conferma";
import SessioniDispositivi from "./SessioniDispositivi";
import ElencoAccount from "./ElencoAccount";
import {
  MOTIVI_DISATTIVAZIONE,
  MOTIVI_PRIVACY,
  MOTIVI_SOSPENSIONE,
  MOTIVI_TOTP,
  RUOLI,
  SPIEGAZIONE_STATI,
  STATI,
  testoErrore,
} from "./testi";
import { usaEsecuzione, type Stato } from "./usaEsecuzione";

export interface PropsGestione {
  client: Client;
  profilo: Profilo;
  sessioneScaduta: () => void;
  fuso?: string | undefined;
  vaiAlMioAccount: () => void;
  /** Solo Direzione (il server decide comunque): apre «Permessi e deleghe» su questo account. */
  vaiAiPermessi: (accountId: string) => void;
}

type Vista = { t: "elenco" } | { t: "nuovo" } | { t: "dettaglio"; id: string };

const AIUTO_USERNAME = "Da 3 a 64 caratteri: lettere minuscole, numeri, punto, trattino e trattino basso. Non si cambia dopo.";

function Esito({ stato }: { stato: Stato }) {
  return stato ? <Messaggio testo={stato.testo} {...(stato.ok ? { tipo: "ok" as const } : {})} /> : null;
}

/** Scelta delle sedi: solo quelle dell'attore (profilo); le sedi gia dell'account ma fuori elenco restano e non si toccano. */
function ScelteSedi({
  sedi,
  scelte,
  suCambio,
  bloccate = [],
}: {
  sedi: { id: string; name: string; code: string }[];
  scelte: string[];
  suCambio: (s: string[]) => void;
  bloccate?: string[];
}) {
  return (
    <fieldset className="sedi-scelta">
      <legend>Sedi</legend>
      {sedi.length === 0 && bloccate.length === 0 && <p>Nessuna sede nel tuo ambito.</p>}
      {sedi.map((s) => (
        <label key={s.id} className="opzione">
          <input
            type="checkbox"
            checked={scelte.includes(s.id)}
            onChange={(e) => suCambio(e.target.checked ? [...scelte, s.id] : scelte.filter((x) => x !== s.id))}
          />
          {s.name} ({s.code})
        </label>
      ))}
      {bloccate.map((id) => (
        <label key={id} className="opzione">
          <input type="checkbox" checked disabled readOnly />
          Altra sede (fuori dal tuo elenco, resta assegnata)
        </label>
      ))}
    </fieldset>
  );
}

// --- Creazione ---

function NuovoAccount({ client, profilo, sessioneScaduta, fuso, suChiudi }: PropsGestione & { suChiudi: () => void }) {
  const ruoliOfferti: RuoloAccount[] = profilo.role === "direzione" ? ["direzione", "amministrativo", "operatore"] : ["amministrativo", "operatore"];
  const [username, setUsername] = useState("");
  const [nome, setNome] = useState("");
  const [ruolo, setRuolo] = useState<RuoloAccount>("operatore");
  const [sedi, setSedi] = useState<string[]>([]);
  const [stato, setStato] = useState<Stato>();
  const [invio, setInvio] = useState(false);
  const [creato, setCreato] = useState<PasswordTemporanea | null>(null);
  const attivo = useRef(true);
  useEffect(() => () => { attivo.current = false; }, []);

  async function invia(ev: FormEvent) {
    ev.preventDefault();
    if (invio) return;
    if (sedi.length === 0) return setStato({ testo: "Errore: scegli almeno una sede." });
    setInvio(true);
    setStato(undefined);
    const e = await creaAccount(client, profilo.tenant_id, { username: username.trim(), display_name: nome.trim(), role_code: ruolo, site_ids: sedi });
    if (!attivo.current) return;
    setInvio(false);
    if (e.tipo === "non_autenticato") return sessioneScaduta();
    if (e.tipo !== "ok") return setStato({ testo: testoErrore(e, { conflitto: "Errore: esiste già un account con questo nome utente. Scegline un altro." }) });
    setCreato({ username: e.dati.account.username, displayName: e.dati.account.display_name, password: e.dati.password_temporanea, scadenza: e.dati.temp_expires_at });
    setUsername(""); setNome(""); setSedi([]);
  }

  if (creato) {
    return <RiquadroPassword dati={creato} titolo="Account creato: password temporanea" fuso={fuso} suChiudi={() => { setCreato(null); suChiudi(); }} />;
  }
  return (
    <form className="modulo" onSubmit={(ev) => void invia(ev)} aria-labelledby="titolo-nuovo-account">
      <h2 id="titolo-nuovo-account">Nuovo account</h2>
      <p>L'account nasce «in attesa»: la persona sceglie la sua password al primo accesso, con la password temporanea che vedrai una sola volta.</p>
      <Esito stato={stato} />
      <Campo id="nuovo-username" etichetta="Nome utente" valore={username} suCambio={setUsername} aiuto={AIUTO_USERNAME} />
      <Campo id="nuovo-nome" etichetta="Nome e cognome" valore={nome} suCambio={setNome} />
      <Selezione
        id="nuovo-ruolo"
        etichetta="Ruolo"
        valore={ruolo}
        suCambio={(v) => setRuolo(v as RuoloAccount)}
        opzioni={ruoliOfferti.map((r) => ({ valore: r, testo: RUOLI[r]! }))}
        aiuto="Il ruolo non si potrà cambiare: per cambiarlo servirà un nuovo account."
      />
      <ScelteSedi sedi={profilo.sites} scelte={sedi} suCambio={setSedi} />
      <div className="azioni">
        <button type="submit" className="primaria" disabled={invio}>{invio ? "Creazione in corso…" : "Crea account"}</button>
        <button type="button" disabled={invio} onClick={suChiudi}>Torna all'elenco</button>
      </div>
    </form>
  );
}

// --- Dettaglio ---

type Pannello = "sospendi" | "riattiva" | "disattiva" | "password" | "totp" | "limita" | null;

function DatiAccount({
  account,
  profilo,
  invio,
  suSalva,
}: {
  account: AccountPubblico;
  profilo: Profilo;
  invio: boolean;
  suSalva: (nome: string | undefined, sedi: string[] | undefined) => void;
}) {
  const [nome, setNome] = useState(account.display_name);
  const [sedi, setSedi] = useState(account.site_ids);
  const [vuoto, setVuoto] = useState(false);
  const note = new Set(profilo.sites.map((s) => s.id));
  const fuori = account.site_ids.filter((s) => !note.has(s));
  const sedeCambiata = new Set(sedi).size !== new Set(account.site_ids).size || sedi.some((s) => !account.site_ids.includes(s));
  function invia(ev: FormEvent) {
    ev.preventDefault();
    const nomePulito = nome.trim();
    const nomeCambiato = nomePulito !== account.display_name;
    if (!nomeCambiato && !sedeCambiata) return setVuoto(true);
    setVuoto(false);
    suSalva(nomeCambiato ? nomePulito : undefined, sedeCambiata ? sedi : undefined);
  }
  return (
    <form className="modulo" onSubmit={invia} aria-labelledby="titolo-dati-account">
      <h3 id="titolo-dati-account">Modifica dati e sedi</h3>
      {vuoto && <Messaggio testo="Attenzione: non hai cambiato nulla." />}
      <Campo id="modifica-nome" etichetta="Nome e cognome" valore={nome} suCambio={setNome} />
      <ScelteSedi sedi={profilo.sites} scelte={sedi} suCambio={setSedi} bloccate={fuori} />
      <button type="submit" className="primaria" disabled={invio}>{invio ? "Salvataggio in corso…" : "Salva modifiche"}</button>
    </form>
  );
}

function DettaglioAccount({ client, profilo, sessioneScaduta, fuso, vaiAlMioAccount, vaiAiPermessi, id, suChiudi }: PropsGestione & { id: string; suChiudi: () => void }) {
  const [account, setAccount] = useState<AccountPubblico | null>(null);
  const [errore, setErrore] = useState<string | undefined>();
  const [pannello, setPannello] = useState<Pannello>(null);
  const [credenziali, setCredenziali] = useState<PasswordTemporanea | null>(null);
  const titolo = useRef<HTMLHeadingElement>(null);
  const { invio, stato, setStato, esegui: eseguiBase, attivo } = usaEsecuzione(sessioneScaduta);

  const nomiSedi = useMemo(() => Object.fromEntries(profilo.sites.map((s) => [s.id, `${s.name} (${s.code})`])), [profilo.sites]);
  const formato = useMemo(() => new Intl.DateTimeFormat("it-IT", { dateStyle: "short", timeStyle: "short", ...(fuso ? { timeZone: fuso } : {}) }), [fuso]);

  /** Rilegge l'account dal server (dopo 412, 409 o un'azione senza account nella risposta). */
  const ricarica = useCallback(async (segnale?: AbortSignal): Promise<boolean> => {
    const e = await leggiAccount(client, profilo.tenant_id, id, segnale);
    if (!attivo.current || segnale?.aborted) return false;
    if (e.tipo === "non_autenticato") { sessioneScaduta(); return false; }
    if (e.tipo === "ok") { setAccount(e.dati); setErrore(undefined); return true; }
    setErrore(testoErrore(e, { nonTrovata: "Errore: l'account non è più disponibile o non rientra nel tuo ambito. Torna all'elenco." }));
    return false;
  }, [client, profilo.tenant_id, id, sessioneScaduta]);

  useEffect(() => {
    const c = new AbortController();
    void ricarica(c.signal);
    return () => c.abort();
  }, [ricarica]);
  const caricato = account !== null;
  useEffect(() => { if (caricato) titolo.current?.focus(); }, [caricato]);

  const esegui = <T,>(chiamata: Parameters<typeof eseguiBase<T>>[0], suOk: Parameters<typeof eseguiBase<T>>[1], opz: { conflitto?: string } = {}) =>
    eseguiBase(chiamata, suOk, { ...opz, ricarica: () => ricarica(), suFallimento: () => setPannello(null) });

  if (errore && !account) {
    return (
      <section>
        <Messaggio testo={errore} />
        <button type="button" onClick={suChiudi}>Torna all'elenco</button>
      </section>
    );
  }
  if (!account) return <p role="status">Caricamento dell'account…</p>;

  const mio = account.id === profilo.account_id;
  const versione = account.version;
  const finito = account.status === "disattivato";
  const apri = (p: Pannello) => { setStato(undefined); setPannello(p); };

  const comune = { invio, suAnnulla: () => setPannello(null) };
  const nuovoStato = (testo: string) => (dati: { account: AccountPubblico; impatti: { tipo: string }[] }) => {
    setAccount(dati.account);
    setPannello(null);
    const n = dati.impatti.length;
    setStato({ ok: true, testo: `Fatto: ${testo}${n > 0 ? ` Elementi da riassegnare: ${n}.` : ""}` });
  };

  return (
    <section aria-labelledby="titolo-dettaglio-account">
      <h2 id="titolo-dettaglio-account" tabIndex={-1} ref={titolo}>Dettaglio account: {account.display_name}</h2>
      <p><button type="button" className="collegamento" onClick={suChiudi}>Torna all'elenco</button></p>
      <Esito stato={stato} />
      {credenziali && (
        <RiquadroPassword dati={credenziali} titolo="Password temporanea reimpostata" fuso={fuso} suChiudi={() => setCredenziali(null)} />
      )}
      <dl className="valori">
        <div><dt>Nome utente</dt><dd>{account.username}</dd></div>
        <div><dt>Ruolo</dt><dd>{RUOLI[account.role_code]}</dd></div>
        <div><dt>Stato</dt><dd>{STATI[account.status]} ({SPIEGAZIONE_STATI[account.status]})</dd></div>
        <div><dt>Sedi</dt><dd>{account.site_ids.length === 0 ? "nessuna" : account.site_ids.map((s) => nomiSedi[s] ?? "altra sede").join(", ")}</dd></div>
        <div><dt>Creato il</dt><dd className="numeri">{formato.format(new Date(account.created_at))}</dd></div>
        <div><dt>Aggiornato il</dt><dd className="numeri">{formato.format(new Date(account.updated_at))}</dd></div>
      </dl>
      <p className="aiuto">Il ruolo non si può cambiare: per cambiarlo si crea un nuovo account con il ruolo giusto e si disattiva questo.</p>

      {mio ? (
        <div className="modulo">
          <p>Questo è il tuo account. Password, verifica in due passaggi e sessioni si gestiscono in «Il mio account»; qui non puoi sospenderti né disattivarti.</p>
          <button type="button" className="primaria" onClick={vaiAlMioAccount}>Vai a Il mio account</button>
        </div>
      ) : finito ? (
        <p>Questo account è disattivato: non si può più modificare né riattivare. Lo storico resta conservato.</p>
      ) : (
        <>
          <DatiAccount
            key={versione}
            account={account}
            profilo={profilo}
            invio={invio}
            suSalva={(nome, sedi) =>
              void esegui(
                () => modificaAccount(client, profilo.tenant_id, id, versione, { ...(nome !== undefined ? { display_name: nome } : {}), ...(sedi ? { site_ids: sedi } : {}) }),
                (a) => { setAccount(a); setStato({ ok: true, testo: "Fatto: dati salvati." }); },
              )
            }
          />
          <section aria-labelledby="titolo-azioni-account">
            <h3 id="titolo-azioni-account">Accesso e stato</h3>
            <div className="azioni">
              <button type="button" disabled={invio} onClick={() => apri("password")}>Reimposta password</button>
              {account.status !== "in_attesa" && <button type="button" disabled={invio} onClick={() => apri("totp")}>Reimposta verifica in due passaggi</button>}
              {account.status === "sospeso" ? (
                <button type="button" disabled={invio} onClick={() => apri("riattiva")}>Riattiva account</button>
              ) : (
                <button type="button" disabled={invio} onClick={() => apri("sospendi")}>Sospendi account</button>
              )}
              <button type="button" disabled={invio} onClick={() => apri("disattiva")}>Disattiva account</button>
              {profilo.role === "direzione" && <button type="button" disabled={invio} onClick={() => apri("limita")}>Limita il trattamento</button>}
              {profilo.role === "direzione" && <button type="button" disabled={invio} onClick={() => vaiAiPermessi(account.id)}>Apri permessi e deleghe di questo account</button>}
            </div>
            {pannello === "password" && (
              <Conferma
                {...comune}
                titolo="Reimpostare la password?"
                conseguenze={[
                  "Si crea una nuova password temporanea, che vedrai una sola volta.",
                  "La password attuale smette di funzionare e tutte le sessioni dell'account vengono chiuse.",
                  "Al prossimo accesso la persona dovrà scegliere una nuova password.",
                ]}
                etichettaConferma="Conferma: reimposta password"
                suConferma={() =>
                  void esegui(() => reimpostaPassword(client, profilo.tenant_id, id, versione), (d) => {
                    setAccount(d.account);
                    setPannello(null);
                    setCredenziali({ username: d.account.username, displayName: d.account.display_name, password: d.password_temporanea, scadenza: d.temp_expires_at });
                  })
                }
              />
            )}
            {pannello === "totp" && (
              <Conferma
                {...comune}
                titolo="Reimpostare la verifica in due passaggi?"
                conseguenze={[
                  "La verifica in due passaggi dell'account viene eliminata e tutte le sue sessioni si chiudono.",
                  "Finché la persona non la riattiva, per accedere basterà la password.",
                  "Se l'account ha un'email verificata, riceve un avviso.",
                  "La password e lo stato dell'account non cambiano.",
                ]}
                motivi={MOTIVI_TOTP}
                dichiarazione="Ho verificato l'identità della persona fuori dall'hub (di persona o per telefono)."
                etichettaConferma="Conferma: reimposta verifica in due passaggi"
                suConferma={({ motivo, dichiarato }) =>
                  dichiarato && void esegui(
                    () => reimpostaTotp(client, profilo.tenant_id, id, versione, motivo, true),
                    (a) => { setAccount(a); setPannello(null); setStato({ ok: true, testo: "Fatto: verifica in due passaggi eliminata. La persona può riattivarla da «Il mio account»." }); },
                    { conflitto: "Attenzione: questo account non ha la verifica in due passaggi attiva, o il suo stato non lo consente." },
                  )
                }
              />
            )}
            {pannello === "sospendi" && (
              <Conferma
                {...comune}
                titolo="Sospendere l'account?"
                conseguenze={[
                  "Dalla richiesta successiva la persona non può più usare l'hub né l'app: sessioni e connessioni si chiudono.",
                  "Dati e storico restano. Potrai riattivare l'account in seguito, ma la persona dovrà accedere di nuovo.",
                  "Eventuali visite assegnate vanno riassegnate: l'esito indica quante.",
                ]}
                motivi={MOTIVI_SOSPENSIONE}
                conNota
                etichettaConferma="Conferma: sospendi account"
                suConferma={({ motivo, nota }) =>
                  void esegui(
                    () => cambiaStato(client, profilo.tenant_id, id, versione, { azione: "suspend", motivo, ...(nota ? { nota } : {}) }),
                    nuovoStato("account sospeso."),
                    { conflitto: "Attenzione: lo stato dell'account non consente la sospensione (o è l'ultima Direzione attiva)." },
                  )
                }
              />
            )}
            {pannello === "riattiva" && (
              <Conferma
                {...comune}
                titolo="Riattivare l'account?"
                conseguenze={[
                  "L'account torna utilizzabile (o «in attesa» se la persona non ha mai scelto la sua password).",
                  "Le sessioni precedenti non si riaprono: la persona deve accedere di nuovo.",
                ]}
                etichettaConferma="Conferma: riattiva account"
                suConferma={() =>
                  void esegui(
                    () => cambiaStato(client, profilo.tenant_id, id, versione, { azione: "reactivate" }),
                    nuovoStato("account riattivato."),
                    { conflitto: "Attenzione: questo account non si può riattivare (per esempio perché il trattamento dei suoi dati è limitato)." },
                  )
                }
              />
            )}
            {pannello === "disattiva" && (
              <Conferma
                {...comune}
                titolo="Disattivare l'account?"
                conseguenze={[
                  "L'operazione è definitiva: un account disattivato non si riattiva e non si modifica più.",
                  "Accessi, sessioni e connessioni si chiudono. Lo storico resta conservato.",
                  "Se la persona torna a lavorare serve un nuovo account.",
                ]}
                motivi={MOTIVI_DISATTIVAZIONE}
                conNota
                pericolo
                etichettaConferma="Conferma: disattiva account definitivamente"
                suConferma={({ motivo, nota }) =>
                  void esegui(
                    () => cambiaStato(client, profilo.tenant_id, id, versione, { azione: "deactivate", motivo, ...(nota ? { nota } : {}) }),
                    nuovoStato("account disattivato."),
                    { conflitto: "Attenzione: lo stato dell'account non consente la disattivazione (o è l'ultima Direzione attiva)." },
                  )
                }
              />
            )}
            {pannello === "limita" && (
              <Conferma
                {...comune}
                titolo="Limitare il trattamento dei dati dell'account?"
                conseguenze={[
                  "L'accesso viene bloccato: l'account risulta sospeso e non si potrà riattivare.",
                  "I dati restano conservati. Una revoca della limitazione non è prevista.",
                  "Solo la Direzione può farlo, mai sul proprio account.",
                ]}
                motivi={MOTIVI_PRIVACY}
                pericolo
                etichettaConferma="Conferma: limita il trattamento"
                suConferma={({ motivo }) =>
                  void esegui(
                    () => limitaTrattamento(client, profilo.tenant_id, id, versione, motivo as MotivoPrivacy),
                    async () => {
                      setPannello(null);
                      await ricarica();
                      setStato({ ok: true, testo: "Fatto: trattamento limitato, accesso bloccato." });
                    },
                    { conflitto: "Attenzione: la limitazione non è possibile in questo momento (per esempio per un blocco legale attivo)." },
                  )
                }
              />
            )}
          </section>
        </>
      )}
      {!mio && (
        <SessioniDispositivi client={client} profilo={profilo} accountId={id} operatore={account.role_code === "operatore"} sessioneScaduta={sessioneScaduta} fuso={fuso} />
      )}
    </section>
  );
}

export default function GestioneAccount(props: PropsGestione) {
  const [vista, setVista] = useState<Vista>({ t: "elenco" });
  const [giro, setGiro] = useState(0); // cambia a ogni ritorno all'elenco: rilegge i dati dal server
  const nomiSedi = useMemo(() => Object.fromEntries(props.profilo.sites.map((s) => [s.id, s.name])), [props.profilo.sites]);
  const alElenco = () => { setGiro((g) => g + 1); setVista({ t: "elenco" }); };
  return (
    <div className="gestione">
      <h1>Account</h1>
      {vista.t === "elenco" && (
        <>
          <p>
            <button type="button" className="primaria" onClick={() => setVista({ t: "nuovo" })}>Nuovo account</button>
          </p>
          <ElencoAccount
            key={giro}
            client={props.client}
            tenantId={props.profilo.tenant_id}
            nomiSedi={nomiSedi}
            sessioneScaduta={props.sessioneScaduta}
            fuso={props.fuso}
            didascalia="Account che puoi gestire"
            etichettaApri={(a) => `Apri ${a.display_name}`}
            suApri={(a) => setVista({ t: "dettaglio", id: a.id })}
          />
        </>
      )}
      {vista.t === "nuovo" && <NuovoAccount {...props} suChiudi={alElenco} />}
      {vista.t === "dettaglio" && <DettaglioAccount key={vista.id} {...props} id={vista.id} suChiudi={alElenco} />}
    </div>
  );
}
