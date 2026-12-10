// UI-ADM-04 «Permessi e deleghe» (W-CFG-003 passo 2; HCM-09 §8; DEC-32, DEC-33). Solo la Direzione: il server decide
// (403 senza dettagli). Il ruolo da i permessi di base; le eccezioni possono solo togliere (deny), mai aggiungere;
// le deleghe (GDPR, configurazione) si danno solo agli Amministrativi, per sede. Ogni sostituzione usa If-Match con la
// versione letta: se nel frattempo e cambiata (412/428) l'hub ricarica e avvisa.
import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import type { Profilo } from "../api/accesso";
import type { Client } from "../api/client";
import {
  leggiAccount,
  leggiPermessi,
  sostituisciDeleghe,
  sostituisciEccezioni,
  type AccountPubblico,
  type TipoDelega,
  type VistaPermessi,
} from "../api/gestione";
import { Messaggio, Selezione } from "../componenti/moduli";
import Conferma from "./Conferma";
import ElencoAccount from "./ElencoAccount";
import { areaDelPermesso, negabile, RUOLI, TIPI_DELEGA, testoErrore, VALORI_PERMESSO } from "./testi";
import { usaEsecuzione } from "./usaEsecuzione";

export interface PropsPermessi {
  client: Client;
  profilo: Profilo;
  sessioneScaduta: () => void;
  fuso?: string | undefined;
  /** Account da aprire subito (arrivo dal dettaglio account). */
  accountIniziale?: string | undefined;
}

type Passo =
  | { t: "nessuno" }
  | { t: "eccezione"; chiave: string; sede: string | null }
  | { t: "togli-eccezione"; chiave: string; sede: string | null }
  | { t: "delega"; kind: TipoDelega; sede: string }
  | { t: "revoca-delega"; kind: TipoDelega; sede: string };

function Esito({ testo, ok }: { testo: string; ok?: boolean | undefined }) {
  return <Messaggio testo={testo} {...(ok ? { tipo: "ok" as const } : {})} />;
}

function DettaglioPermessi({ client, profilo, sessioneScaduta, fuso, id, suChiudi }: PropsPermessi & { id: string; suChiudi: () => void }) {
  const [vista, setVista] = useState<VistaPermessi | null>(null);
  const [account, setAccount] = useState<AccountPubblico | null>(null);
  const [errore, setErrore] = useState<string | undefined>();
  const [passo, setPasso] = useState<Passo>({ t: "nessuno" });
  const [chiave, setChiave] = useState("");
  const [sedeEcc, setSedeEcc] = useState("");
  const [tipo, setTipo] = useState<"" | TipoDelega>("");
  const [sedeDelega, setSedeDelega] = useState("");
  const { invio, stato, setStato, esegui: eseguiBase, attivo } = usaEsecuzione(sessioneScaduta);
  const titolo = useRef<HTMLHeadingElement>(null);

  const nomiSedi = useMemo(() => Object.fromEntries(profilo.sites.map((s) => [s.id, `${s.name} (${s.code})`])), [profilo.sites]);
  const nomeSede = (s: string | null) => (s === null ? "Tutte le sedi" : (nomiSedi[s] ?? "Altra sede"));
  const formato = useMemo(() => new Intl.DateTimeFormat("it-IT", { dateStyle: "short", timeStyle: "short", ...(fuso ? { timeZone: fuso } : {}) }), [fuso]);

  const ricarica = useCallback(async (segnale?: AbortSignal): Promise<boolean> => {
    const [p, a] = await Promise.all([leggiPermessi(client, profilo.tenant_id, id, segnale), leggiAccount(client, profilo.tenant_id, id, segnale)]);
    if (!attivo.current || segnale?.aborted) return false;
    if (p.tipo === "non_autenticato" || a.tipo === "non_autenticato") { sessioneScaduta(); return false; }
    if (p.tipo !== "ok") { setErrore(testoErrore(p, { nonTrovata: "Errore: l'account non è più disponibile o non rientra nel tuo ambito. Torna all'elenco." })); return false; }
    setVista(p.dati);
    if (a.tipo === "ok") setAccount(a.dati);
    setErrore(undefined);
    return true;
  }, [client, profilo.tenant_id, id, sessioneScaduta, attivo]);

  useEffect(() => {
    const c = new AbortController();
    void ricarica(c.signal);
    return () => c.abort();
  }, [ricarica]);
  const caricato = vista !== null;
  useEffect(() => { if (caricato) titolo.current?.focus(); }, [caricato]);

  if (errore && !vista) {
    return (
      <section>
        <Messaggio testo={errore} />
        <button type="button" onClick={suChiudi}>Torna all'elenco</button>
      </section>
    );
  }
  if (!vista) return <p role="status">Caricamento dei permessi…</p>;

  const mio = vista.account_id === profilo.account_id;
  const negabili = vista.baseline.filter((b) => !b.permission_key.startsWith("vietato.") && negabile(b.value));
  const conDeleghe = vista.role_code === "amministrativo";
  const esegui = <T,>(chiamata: Parameters<typeof eseguiBase<T>>[0], suOk: Parameters<typeof eseguiBase<T>>[1]) =>
    eseguiBase(chiamata, suOk, { ricarica: () => ricarica(), suFallimento: () => setPasso({ t: "nessuno" }) });

  const vociEccezioni = vista.exceptions.map((x) => ({ effect: x.effect, permission_key: x.permission_key, site_id: x.site_id }));
  const vociDeleghe = vista.delegations.map((d) => ({ kind: d.kind, site_id: d.site_id }));
  const aggiornata = (testo: string) => (v: VistaPermessi) => { setVista(v); setPasso({ t: "nessuno" }); setStato({ ok: true, testo: `Fatto: ${testo}` }); };

  function proponiEccezione(ev: FormEvent) {
    ev.preventDefault();
    if (!chiave) return setStato({ testo: "Errore: scegli il permesso da togliere." });
    setStato(undefined);
    setPasso({ t: "eccezione", chiave, sede: sedeEcc || null });
  }
  function proponiDelega(ev: FormEvent) {
    ev.preventDefault();
    if (!tipo || !sedeDelega) return setStato({ testo: "Errore: scegli il tipo di delega e la sede." });
    if (vista!.delegations.some((d) => d.kind === tipo && d.site_id === sedeDelega)) {
      return setStato({ testo: "Attenzione: questa delega è già attiva su questa sede." });
    }
    setStato(undefined);
    setPasso({ t: "delega", kind: tipo, sede: sedeDelega });
  }
  const annulla = () => setPasso({ t: "nessuno" });
  const comune = { invio, suAnnulla: annulla };

  return (
    <section aria-labelledby="titolo-permessi-account">
      <h2 id="titolo-permessi-account" tabIndex={-1} ref={titolo}>
        Permessi di {account ? account.display_name : "questo account"} ({RUOLI[vista.role_code]})
      </h2>
      <p><button type="button" className="collegamento" onClick={suChiudi}>Torna all'elenco</button></p>
      {stato && <Esito testo={stato.testo} ok={stato.ok} />}
      <p>
        Il ruolo dà i permessi di base. Qui puoi solo <strong>togliere</strong> un permesso con un'eccezione (mai aggiungerne) e dare deleghe agli Amministrativi, sede per sede.
        Statistiche, audit di sicurezza, concessione di deleghe ed eccezioni e le altre funzioni riservate alla Direzione non sono delegabili.
      </p>
      {mio && <Messaggio testo="Attenzione: questo è il tuo account. Non puoi modificare i tuoi permessi: puoi solo consultarli." />}

      <section aria-labelledby="titolo-eccezioni">
        <h3 id="titolo-eccezioni">Eccezioni: permessi tolti</h3>
        <table>
          <caption>Permessi tolti a questo account</caption>
          <thead><tr><th scope="col">Permesso</th><th scope="col">Sede</th><th scope="col">Dal</th><th scope="col">Azione</th></tr></thead>
          <tbody>
            {vista.exceptions.length === 0 && <tr><td colSpan={4}>Nessuna eccezione: l'account ha i permessi del suo ruolo.</td></tr>}
            {vista.exceptions.map((x) => (
              <tr key={`${x.permission_key}|${x.site_id ?? ""}`}>
                <td><code>{x.permission_key}</code> ({x.effect === "deny" ? "tolto" : "aggiunto"})</td>
                <td>{nomeSede(x.site_id)}</td>
                <td className="numeri">{formato.format(new Date(x.effective_from))}</td>
                <td>
                  {!mio && (
                    <button type="button" disabled={invio} onClick={() => { setStato(undefined); setPasso({ t: "togli-eccezione", chiave: x.permission_key, sede: x.site_id }); }}>
                      Rimuovi eccezione {x.permission_key}
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {!mio && (
          <form className="modulo" onSubmit={proponiEccezione} aria-labelledby="titolo-nuova-eccezione">
            <h4 id="titolo-nuova-eccezione">Togli un permesso</h4>
            <Selezione
              id="eccezione-permesso"
              etichetta="Permesso da togliere"
              valore={chiave}
              suCambio={setChiave}
              vuota="Scegli un permesso"
              opzioni={negabili.map((b) => ({ valore: b.permission_key, testo: `${areaDelPermesso(b.permission_key)}: ${b.permission_key}` }))}
              aiuto="Solo permessi che il ruolo ha di base. Alcuni non sono modificabili: il server li rifiuta."
            />
            <Selezione
              id="eccezione-sede"
              etichetta="Sede dell'eccezione"
              valore={sedeEcc}
              suCambio={setSedeEcc}
              vuota="Tutte le sedi"
              opzioni={profilo.sites.map((s) => ({ valore: s.id, testo: `${s.name} (${s.code})` }))}
            />
            <button type="submit" disabled={invio}>Togli permesso</button>
          </form>
        )}
        {passo.t === "eccezione" && (
          <Conferma
            {...comune}
            titolo="Togliere questo permesso?"
            conseguenze={[
              `Dalla richiesta successiva l'account non potrà usare «${passo.chiave}» (${nomeSede(passo.sede).toLowerCase()}), anche se il suo ruolo lo prevede.`,
              "Puoi rimuovere l'eccezione in qualsiasi momento.",
            ]}
            etichettaConferma="Conferma: togli permesso"
            suConferma={() =>
              void esegui(
                () => sostituisciEccezioni(client, profilo.tenant_id, id, vista.version, [...vociEccezioni, { effect: "deny", permission_key: passo.chiave, site_id: passo.sede }]),
                (v) => { setChiave(""); setSedeEcc(""); aggiornata("permesso tolto.")(v); },
              )
            }
          />
        )}
        {passo.t === "togli-eccezione" && (
          <Conferma
            {...comune}
            titolo="Rimuovere l'eccezione?"
            conseguenze={[`Dalla richiesta successiva l'account riavrà «${passo.chiave}» (${nomeSede(passo.sede).toLowerCase()}), se il suo ruolo lo prevede.`]}
            etichettaConferma="Conferma: rimuovi eccezione"
            suConferma={() =>
              void esegui(
                () => sostituisciEccezioni(client, profilo.tenant_id, id, vista.version, vociEccezioni.filter((x) => !(x.permission_key === passo.chiave && x.site_id === passo.sede))),
                aggiornata("eccezione rimossa."),
              )
            }
          />
        )}
      </section>

      <section aria-labelledby="titolo-deleghe">
        <h3 id="titolo-deleghe">Deleghe</h3>
        {!conDeleghe ? (
          <p>Le deleghe si danno solo agli Amministrativi. Questo account è {RUOLI[vista.role_code].toLowerCase()}.</p>
        ) : (
          <>
            <table>
              <caption>Deleghe attive di questo account</caption>
              <thead><tr><th scope="col">Tipo</th><th scope="col">Sede</th><th scope="col">Concessa il</th><th scope="col">Azione</th></tr></thead>
              <tbody>
                {vista.delegations.length === 0 && <tr><td colSpan={4}>Nessuna delega attiva.</td></tr>}
                {vista.delegations.map((d) => (
                  <tr key={`${d.kind}|${d.site_id}`}>
                    <td>{TIPI_DELEGA[d.kind]}</td>
                    <td>{nomeSede(d.site_id)}</td>
                    <td className="numeri">{formato.format(new Date(d.granted_at))}</td>
                    <td>
                      <button type="button" disabled={invio} onClick={() => { setStato(undefined); setPasso({ t: "revoca-delega", kind: d.kind, sede: d.site_id }); }}>
                        Revoca delega {d.kind === "gdpr" ? "GDPR" : "di configurazione"} {nomeSede(d.site_id)}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <form className="modulo" onSubmit={proponiDelega} aria-labelledby="titolo-nuova-delega">
              <h4 id="titolo-nuova-delega">Concedi una delega</h4>
              <Selezione
                id="delega-tipo"
                etichetta="Tipo di delega"
                valore={tipo}
                suCambio={(v) => setTipo(v as "" | TipoDelega)}
                vuota="Scegli il tipo"
                opzioni={(Object.keys(TIPI_DELEGA) as TipoDelega[]).map((k) => ({ valore: k, testo: TIPI_DELEGA[k] }))}
              />
              <Selezione
                id="delega-sede"
                etichetta="Sede della delega"
                valore={sedeDelega}
                suCambio={setSedeDelega}
                vuota="Scegli la sede"
                opzioni={profilo.sites.map((s) => ({ valore: s.id, testo: `${s.name} (${s.code})` }))}
                aiuto="La delega vale solo per la sede scelta e solo per le funzioni del tipo scelto."
              />
              <button type="submit" disabled={invio}>Concedi delega</button>
            </form>
            {passo.t === "delega" && (
              <Conferma
                {...comune}
                titolo="Concedere questa delega?"
                conseguenze={[
                  passo.kind === "gdpr"
                    ? `L'Amministrativo potrà usare gli strumenti GDPR (esportazione, rettifica, cancellazione) sulla sede ${nomeSede(passo.sede)}.`
                    : `L'Amministrativo potrà modificare parametri e dati della sede ${nomeSede(passo.sede)}. I valori aziendali restano alla Direzione.`,
                  "Vale dalla richiesta successiva e solo per questa sede. La puoi revocare in qualsiasi momento.",
                ]}
                etichettaConferma="Conferma: concedi delega"
                suConferma={() =>
                  void esegui(
                    () => sostituisciDeleghe(client, profilo.tenant_id, id, vista.version, [...vociDeleghe, { kind: passo.kind, site_id: passo.sede }]),
                    (v) => { setTipo(""); setSedeDelega(""); aggiornata("delega concessa.")(v); },
                  )
                }
              />
            )}
            {passo.t === "revoca-delega" && (
              <Conferma
                {...comune}
                titolo="Revocare questa delega?"
                conseguenze={[
                  `L'Amministrativo perde subito le funzioni ${passo.kind === "gdpr" ? "GDPR" : "di configurazione"} sulla sede ${nomeSede(passo.sede)}, anche con la sessione già aperta.`,
                  "Le modifiche già fatte restano. Potrai concedere di nuovo la delega.",
                ]}
                pericolo
                etichettaConferma="Conferma: revoca delega"
                suConferma={() =>
                  void esegui(
                    () => sostituisciDeleghe(client, profilo.tenant_id, id, vista.version, vociDeleghe.filter((d) => !(d.kind === passo.kind && d.site_id === passo.sede))),
                    aggiornata("delega revocata."),
                  )
                }
              />
            )}
          </>
        )}
      </section>

      <section aria-labelledby="titolo-baseline">
        <h3 id="titolo-baseline">Permessi di base del ruolo</h3>
        <table>
          <caption>Permessi di base del ruolo {RUOLI[vista.role_code]}</caption>
          <thead><tr><th scope="col">Area</th><th scope="col">Permesso</th><th scope="col">Valore</th><th scope="col">Delegabile</th></tr></thead>
          <tbody>
            {vista.baseline.filter((b) => !b.permission_key.startsWith("vietato.")).map((b) => (
              <tr key={b.permission_key}>
                <td>{areaDelPermesso(b.permission_key)}</td>
                <td><code>{b.permission_key}</code></td>
                <td>{VALORI_PERMESSO[b.value] ?? b.value}</td>
                <td>{b.delegable ? "Sì, con delega" : "No"}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="aiuto">Le operazioni vietate a tutti i ruoli (per esempio alterare lo storico) non compaiono.</p>
      </section>
    </section>
  );
}

export default function Permessi(props: PropsPermessi) {
  const [scelto, setScelto] = useState<string | null>(props.accountIniziale ?? null);
  const nomiSedi = useMemo(() => Object.fromEntries(props.profilo.sites.map((s) => [s.id, s.name])), [props.profilo.sites]);
  return (
    <div className="gestione">
      <h1>Permessi e deleghe</h1>
      {scelto ? (
        <DettaglioPermessi key={scelto} {...props} id={scelto} suChiudi={() => setScelto(null)} />
      ) : (
        <ElencoAccount
          client={props.client}
          tenantId={props.profilo.tenant_id}
          nomiSedi={nomiSedi}
          sessioneScaduta={props.sessioneScaduta}
          fuso={props.fuso}
          didascalia="Scegli l'account di cui vedere permessi e deleghe"
          etichettaApri={(a) => `Permessi di ${a.display_name}`}
          suApri={(a) => setScelto(a.id)}
        />
      )}
    </div>
  );
}
