// Configurazione iniziale guidata (W-CFG-010, HCM-09 UI-CFG-01): passi, avanzamento salvato sul server, minimi
// ricalcolati dal server (DEC-69), riuso delle pagine standard (Logo e nome, Cataloghi, Parametri) e completamento.
// Nessun passo è dato per fatto dal client: lo stato arriva sempre dalla risposta. 409 = si rilegge e si spiega.
import { useCallback, useEffect, useRef, useState } from "react";
import type { Profilo } from "../api/accesso";
import type { Client } from "../api/client";
import { completaOnboarding, confermaParametri, leggiOnboarding, salvaPasso, type Esito, type Onboarding, type PassoSalvabile } from "../onboarding/api";
import { NOMI } from "../testi/parole";
import { IN_ARRIVO, MANCANTI, SPIEGAZIONI, statoPasso, testoErrore, TITOLI } from "../onboarding/testi";

export type Destinazione = "marchio" | "cataloghi" | "parametri" | "operatori" | "veicoli" | "turni";

interface Props {
  client: Client;
  profilo: Profilo;
  /** Apre una pagina standard dell'hub (il wizard riusa le schermate ordinarie). */
  vai(d: Destinazione): void;
  /** Il server ha confermato il completamento: l'hub torna all'interfaccia ordinaria. */
  suCompletato(): void;
  sessioneScaduta(): void;
}

type Stato = { tipo: "carico" } | { tipo: "ok"; o: Onboarding } | { tipo: "errore"; testo: string };

const PAGINA: Partial<Record<string, { d: Destinazione; testo: string }>> = {
  azienda: { d: "marchio", testo: "Apri Logo e nome" },
  qualifiche: { d: "cataloghi", testo: `Apri ${NOMI.cataloghi}` },
  operatori: { d: "operatori", testo: "Apri Operatori" },
  veicoli: { d: "veicoli", testo: "Apri Veicoli" },
  turni: { d: "turni", testo: "Apri Turni" },
  prestazioni: { d: "cataloghi", testo: `Apri ${NOMI.cataloghi}` },
  parametri: { d: "parametri", testo: `Apri ${NOMI.parametri}` },
};

export default function OnboardingPagina({ client, profilo, vai, suCompletato, sessioneScaduta }: Props) {
  const tenantId = profilo.tenant_id;
  const [stato, setStato] = useState<Stato>({ tipo: "carico" });
  const [errore, setErrore] = useState<string | undefined>();
  const [annuncio, setAnnuncio] = useState("");
  const [conferma, setConferma] = useState<"parametri" | "completa" | null>(null);
  const [invio, setInvio] = useState(false);
  const viva = useRef(true);

  const carica = useCallback(async (segnale?: AbortSignal): Promise<Onboarding | undefined> => {
    const e = await leggiOnboarding(client, tenantId, segnale);
    if (segnale?.aborted || !viva.current) return undefined;
    if (e.tipo === "ok") {
      setStato({ tipo: "ok", o: e.dati });
      if (e.dati.completed) suCompletato(); // completata altrove: la voce dell'hub sparisce
      return e.dati;
    }
    if (e.tipo === "scaduta") sessioneScaduta();
    setStato({ tipo: "errore", testo: e.tipo === "negato" ? "Il tuo accesso non consente la configurazione iniziale." : testoErrore(e) });
    return undefined;
  }, [client, tenantId, sessioneScaduta, suCompletato]);

  useEffect(() => {
    viva.current = true;
    const c = new AbortController();
    void carica(c.signal);
    return () => { viva.current = false; c.abort(); };
  }, [carica]);

  /** Esito di una scrittura: aggiorna dallo stato del server; dopo un rifiuto rilegge e spiega. */
  async function esito(e: Esito<Onboarding>, ok: string, spiega409: (o: Onboarding) => string): Promise<Onboarding | undefined> {
    if (!viva.current) return undefined;
    if (e.tipo === "ok") {
      setStato({ tipo: "ok", o: e.dati });
      setAnnuncio(ok);
      return e.dati;
    }
    if (e.tipo === "scaduta") {
      sessioneScaduta();
      return undefined;
    }
    const riletto = await carica();
    if (e.tipo === "errore" && e.codice === 409 && riletto) setErrore(spiega409(riletto));
    else setErrore(testoErrore(e));
    return undefined;
  }

  const spiegaCompletato = (o: Onboarding) =>
    o.completed ? "La configurazione iniziale risulta già completata." : "Mancano ancora dei passi: li trovi elencati in Verifica e completamento.";

  async function scegli(o: Onboarding, passo: PassoSalvabile) {
    setErrore(undefined);
    setAnnuncio("");
    setConferma(null);
    if (passo === o.current_step) return;
    setInvio(true);
    await esito(await salvaPasso(client, tenantId, o.version, passo), `Passo: ${TITOLI[passo]}.`, spiegaCompletato);
    if (viva.current) setInvio(false);
  }

  async function confermaPar(o: Onboarding) {
    setErrore(undefined);
    setInvio(true);
    const r = await esito(await confermaParametri(client, tenantId, o.version), "Parametri confermati.", spiegaCompletato);
    if (!viva.current) return;
    if (r) setConferma(null);
    setInvio(false);
  }

  async function completa(o: Onboarding) {
    setErrore(undefined);
    setInvio(true);
    const r = await esito(await completaOnboarding(client, tenantId, o.version), "Configurazione iniziale completata.", spiegaCompletato);
    if (!viva.current) return;
    setInvio(false);
    setConferma(null);
    if (r?.completed) suCompletato();
  }

  return (
    <section aria-labelledby="titolo-onboarding" className="gestione">
      <div>
        <h2 id="titolo-onboarding">Configurazione iniziale</h2>
        <p>Pochi passi per preparare l'azienda al lavoro. Puoi interrompere quando vuoi: alla prossima apertura riprendi dal passo salvato.</p>
        {errore && <p className="messaggio attenzione" role="alert">Attenzione: {errore}</p>}
        <div role="status" aria-live="polite" className={annuncio ? "messaggio ok" : undefined}>{annuncio}</div>
      </div>
      {stato.tipo === "carico" && <p role="status">Caricamento della configurazione iniziale…</p>}
      {stato.tipo === "errore" && (
        <div>
          <p className="messaggio errore" role="alert">Errore: {stato.testo}</p>
          <button type="button" onClick={() => { setStato({ tipo: "carico" }); void carica(); }}>Riprova a caricare</button>
        </div>
      )}
      {stato.tipo === "ok" && (stato.o.completed ? (
        <p className="messaggio ok">La configurazione iniziale è completata.</p>
      ) : (
        <div className="onboarding">
          <nav aria-label="Passi della configurazione iniziale">
            <ol className="passi">
              {stato.o.steps.map((p) => (
                <li key={p.key}>
                  {p.available ? (
                    <button type="button" aria-current={stato.o.current_step === p.key ? "step" : undefined} disabled={invio} onClick={() => void scegli(stato.o, p.key as PassoSalvabile)}>
                      {TITOLI[p.key]} <span className="stato-passo">({statoPasso(p)})</span>
                    </button>
                  ) : (
                    <span className="passo-non-disponibile">{TITOLI[p.key]} <span className="stato-passo">({statoPasso(p)})</span></span>
                  )}
                </li>
              ))}
            </ol>
            {stato.o.steps.some((p) => !p.available) && <p className="aiuto">{IN_ARRIVO}</p>}
          </nav>
          {dettaglio(stato.o)}
        </div>
      ))}
    </section>
  );

  function dettaglio(o: Onboarding) {
    const chiave = o.current_step;
    const pagina = PAGINA[chiave];
    const passo = o.steps.find((p) => p.key === chiave);
    const disponibili = o.steps.filter((p) => p.available).map((p) => p.key as PassoSalvabile);
    const i = disponibili.indexOf(chiave);
    const successivo = disponibili[i + 1];
    return (
      <div className="modulo" aria-labelledby="titolo-passo">
        <h3 id="titolo-passo">{TITOLI[chiave]}</h3>
        <p>{SPIEGAZIONI[chiave]}</p>
        {passo?.required && <p><strong>Stato:</strong> {passo.ready ? "fatto" : "da fare"}.</p>}
        {chiave === "parametri" && (
          o.parameters_confirmed ? (
            <p>Parametri confermati.</p>
          ) : o.can_confirm_parameters ? (
            conferma === "parametri" ? (
              <div role="group" aria-label="Conferma dei parametri" className="conferma">
                <p>Confermi i valori attuali dei parametri dell'azienda? La conferma non si annulla, ma i valori restano modificabili dalla pagina «Regole».</p>
                <div className="azioni">
                  <button type="button" className="primaria" disabled={invio} onClick={() => void confermaPar(o)}>Conferma i parametri</button>
                  <button type="button" disabled={invio} onClick={() => setConferma(null)}>Annulla</button>
                </div>
              </div>
            ) : (
              <button type="button" className="primaria" disabled={invio} onClick={() => setConferma("parametri")}>Conferma i parametri attuali</button>
            )
          ) : (
            <p className="messaggio">I parametri li conferma la Direzione con mandato su tutte le sedi.</p>
          )
        )}
        {chiave === "verifica" && (
          <>
            {o.missing.length > 0 ? (
              <>
                <p>Per completare manca ancora:</p>
                <ul>{o.missing.map((m) => <li key={m}>{MANCANTI[m] ?? "Un passo obbligatorio non è ancora pronto."}</li>)}</ul>
              </>
            ) : (
              <p>È tutto pronto per completare.</p>
            )}
            {conferma === "completa" ? (
              <div role="group" aria-label="Conferma del completamento" className="conferma">
                <p>Dopo il completamento questa procedura guidata sparisce e resta l'hub normale. Prestazioni, logo e regole si cambiano sempre in Impostazioni.</p>
                <div className="azioni">
                  <button type="button" className="primaria" disabled={invio} onClick={() => void completa(o)}>Conferma: completa la configurazione</button>
                  <button type="button" disabled={invio} onClick={() => setConferma(null)}>Annulla</button>
                </div>
              </div>
            ) : (
              <button type="button" className="primaria" disabled={!o.can_complete || invio} onClick={() => { setErrore(undefined); setConferma("completa"); }}>Completa la configurazione iniziale</button>
            )}
          </>
        )}
        <div className="azioni">
          {pagina && <button type="button" onClick={() => vai(pagina.d)}>{pagina.testo}</button>}
          {successivo && <button type="button" disabled={invio} onClick={() => void scegli(o, successivo)}>Vai al passo successivo: {TITOLI[successivo]}</button>}
        </div>
      </div>
    );
  }
}
