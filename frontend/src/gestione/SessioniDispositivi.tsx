// UI-ADM-03 «Sessioni e dispositivi» di un account (W-CFG-003 passo 3; HCM-09 §8, FLOW-14). Elenco delle sessioni con
// revoca singola e «chiudi tutte», elenco dei dispositivi con stato del wipe, revoca e wipe HomeCare. Il server decide
// ruolo, ambito e permessi: la UI propone solo le azioni plausibili (wipe solo per Operatori) e traduce gli errori
// senza dettagli. Ogni azione passa da un passo di conferma e il «fatto» appare solo dopo la risposta ok.
import { useCallback, useEffect, useMemo, useState } from "react";
import type { Profilo } from "../api/accesso";
import type { Client } from "../api/client";
import { testoComune } from "../api/account";
import {
  dispositiviAccount,
  revocaDispositivo,
  revocaSessioneAccount,
  revocaTutteAccount,
  richiediWipe,
  sessioniAccount,
  type DispositivoAltrui,
  type MotivoDispositivo,
  type SessioneAltrui,
  type StatoWipe,
} from "../api/sessioniAccount";
import { Messaggio } from "../componenti/moduli";
import Conferma from "./Conferma";
import { MOTIVI_DISPOSITIVO, TESTO_403 } from "./testi";
import { usaEsecuzione } from "./usaEsecuzione";

type Pannello =
  | { t: "sessione"; id: string; nome: string }
  | { t: "tutte" }
  | { t: "revoca"; id: string }
  | { t: "wipe"; id: string }
  | null;

interface Props {
  client: Client;
  profilo: Profilo;
  accountId: string;
  /** Solo gli Operatori hanno dispositivi: per gli altri ruoli la sezione dei dispositivi non c'e. */
  operatore: boolean;
  sessioneScaduta: () => void;
  fuso?: string | undefined;
}

const TIPI_CLIENT: Record<string, string> = { web: "Browser", android: "App Android" };
const tipoClient = (k: string) => TIPI_CLIENT[k] ?? "Altro client";

/** Testo del wipe in parole semplici: richiesto, consegnato al telefono, confermato (completo o con attivita perse). */
export function testoWipe(w: StatoWipe, quando: (iso: string) => string): string {
  switch (w.status) {
    case "nessuno":
      return "Nessuna richiesta";
    case "richiesto":
      return `Richiesto${w.requested_at ? ` il ${quando(w.requested_at)}` : ""}: il telefono non l'ha ancora ricevuto (serve una connessione)`;
    case "consegnato":
      return `Il telefono ha ricevuto la richiesta${w.delivered_at ? ` il ${quando(w.delivered_at)}` : ""}: attesa della conferma`;
    case "confermato": {
      const parte =
        w.result === "parziale_pendenti"
          ? `, con ${w.pending_count ?? "alcune"} attività non sincronizzate perse`
          : w.result === "completo"
            ? ", nessuna attività persa"
            : "";
      return `Dati cancellati${w.acknowledged_at ? ` il ${quando(w.acknowledged_at)}` : ""}${parte}`;
    }
  }
}

const MOTIVI_REVOCA: Record<string, string> = { user: "dall'utente", admin: "dall'amministrazione", account: "con l'account" };

export default function SessioniDispositivi({ client, profilo, accountId, operatore, sessioneScaduta, fuso }: Props) {
  const tenantId = profilo.tenant_id;
  const [sessioni, setSessioni] = useState<SessioneAltrui[] | null>(null);
  const [sessioniTroncate, setSessioniTroncate] = useState(false);
  const [dispositivi, setDispositivi] = useState<DispositivoAltrui[] | null>(null);
  const [dispositiviTroncati, setDispositiviTroncati] = useState(false);
  const [erroreSessioni, setErroreSessioni] = useState<string | undefined>();
  const [erroreDispositivi, setErroreDispositivi] = useState<string | undefined>();
  const [pannello, setPannello] = useState<Pannello>(null);
  const { invio, stato, setStato, esegui: eseguiBase, attivo } = usaEsecuzione(sessioneScaduta);

  const formato = useMemo(() => new Intl.DateTimeFormat("it-IT", { dateStyle: "short", timeStyle: "short", ...(fuso ? { timeZone: fuso } : {}) }), [fuso]);
  const quando = (iso: string) => formato.format(new Date(iso));

  const caricaSessioni = useCallback(async (segnale?: AbortSignal) => {
    const e = await sessioniAccount(client, tenantId, accountId, segnale);
    if (!attivo.current || segnale?.aborted) return;
    if (e.tipo === "ok") { setSessioni(e.dati.items); setSessioniTroncate(e.dati.troncato); setErroreSessioni(undefined); }
    else if (e.tipo === "non_autenticato") sessioneScaduta();
    else {
      setSessioni(null);
      setErroreSessioni(e.tipo === "negato" ? TESTO_403 : (testoComune(e) ?? "Errore: impossibile leggere le sessioni. Riprova."));
    }
  }, [client, tenantId, accountId, sessioneScaduta, attivo]);

  const caricaDispositivi = useCallback(async (segnale?: AbortSignal) => {
    if (!operatore) return;
    const e = await dispositiviAccount(client, tenantId, accountId, segnale);
    if (!attivo.current || segnale?.aborted) return;
    if (e.tipo === "ok") { setDispositivi(e.dati.items); setDispositiviTroncati(e.dati.troncato); setErroreDispositivi(undefined); }
    else if (e.tipo === "non_autenticato") sessioneScaduta();
    else {
      setDispositivi(null);
      setErroreDispositivi(e.tipo === "negato" ? TESTO_403 : (testoComune(e) ?? "Errore: impossibile leggere i dispositivi. Riprova."));
    }
  }, [client, tenantId, accountId, operatore, sessioneScaduta, attivo]);

  useEffect(() => {
    const c = new AbortController();
    void caricaSessioni(c.signal);
    void caricaDispositivi(c.signal);
    return () => c.abort();
  }, [caricaSessioni, caricaDispositivi]);

  const ricarica = async () => { await Promise.all([caricaSessioni(), caricaDispositivi()]); };
  const apri = (p: Pannello) => { setStato(undefined); setPannello(p); };
  const comune = { invio, suAnnulla: () => setPannello(null) };
  const esegui = <T,>(chiamata: Parameters<typeof eseguiBase<T>>[0], suOk: Parameters<typeof eseguiBase<T>>[1], nonTrovata: string) =>
    eseguiBase(chiamata, suOk, { nonTrovata, suFallimento: () => { setPannello(null); void ricarica(); } });

  const dispositivo = pannello && (pannello.t === "revoca" || pannello.t === "wipe") ? dispositivi?.find((d) => d.id === pannello.id) : undefined;
  const ora = (n: number, uno: string, piu: string) => (n === 1 ? uno : piu.replace("{n}", String(n)));

  return (
    <section aria-labelledby="titolo-sessioni-dispositivi">
      <h3 id="titolo-sessioni-dispositivi">Sessioni e dispositivi</h3>
      {stato && <Messaggio testo={stato.testo} {...(stato.ok ? { tipo: "ok" as const } : {})} />}

      <h4>Sessioni aperte</h4>
      <Messaggio testo={erroreSessioni} />
      {sessioni === null ? (
        erroreSessioni ? <button type="button" onClick={() => void caricaSessioni()}>Riprova a leggere le sessioni</button> : <p role="status">Lettura delle sessioni…</p>
      ) : (
        <>
          <table>
            <caption>Sessioni attive di questo account</caption>
            <thead>
              <tr><th scope="col">Tipo</th><th scope="col">Dispositivo</th><th scope="col">Ultima attività</th><th scope="col">Scade il</th><th scope="col">Azione</th></tr>
            </thead>
            <tbody>
              {sessioni.length === 0 && <tr><td colSpan={5}>Nessuna sessione attiva.</td></tr>}
              {sessioni.map((s) => {
                const nome = `${tipoClient(s.client_kind)}${s.device_label ? ` ${s.device_label}` : ""}, aperta il ${quando(s.issued_at)}`;
                return (
                  <tr key={s.id}>
                    <td>{tipoClient(s.client_kind)}</td>
                    <td>{s.device_label ?? "Senza nome"}</td>
                    <td className="numeri">{quando(s.last_activity_at)}</td>
                    <td className="numeri">{quando(s.expires_at)}</td>
                    <td><button type="button" disabled={invio} aria-label={`Chiudi la sessione: ${nome}`} onClick={() => apri({ t: "sessione", id: s.id, nome })}>Chiudi sessione</button></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          {sessioniTroncate && <p className="aiuto">L'elenco è parziale: ci sono altre sessioni non mostrate. «Chiudi tutte le sessioni» le chiude comunque tutte.</p>}
          <div className="azioni">
            <button type="button" disabled={invio || sessioni.length === 0} onClick={() => apri({ t: "tutte" })}>Chiudi tutte le sessioni</button>
          </div>
        </>
      )}
      {pannello?.t === "sessione" && (
        <Conferma
          {...comune}
          titolo="Chiudere questa sessione?"
          conseguenze={[
            `Sessione: ${pannello.nome}.`,
            "Chi la usa dovrà accedere di nuovo. Le altre sessioni dell'account continuano.",
            "Se l'app è offline la chiusura non è istantanea: avviene alla prossima connessione.",
          ]}
          pericolo
          etichettaConferma="Conferma: chiudi la sessione"
          suConferma={() =>
            void esegui(
              () => revocaSessioneAccount(client, tenantId, accountId, pannello.id),
              async () => { setPannello(null); await ricarica(); setStato({ ok: true, testo: "Fatto: sessione chiusa." }); },
              "Attenzione: la sessione non è più attiva (già chiusa o scaduta). Abbiamo aggiornato l'elenco.",
            )
          }
        />
      )}
      {pannello?.t === "tutte" && (
        <Conferma
          {...comune}
          titolo="Chiudere tutte le sessioni dell'account?"
          conseguenze={[
            `Vengono chiuse tutte le sessioni attive${sessioni ? ` (${sessioni.length}${sessioniTroncate ? " o più" : ""} mostrate)` : ""}, su browser e telefoni.`,
            "La persona dovrà accedere di nuovo ovunque.",
            "Se un telefono è offline la chiusura non è istantanea: avviene alla prossima connessione.",
          ]}
          pericolo
          etichettaConferma="Conferma: chiudi tutte le sessioni"
          suConferma={() =>
            void esegui(
              () => revocaTutteAccount(client, tenantId, accountId),
              async (n) => {
                setPannello(null);
                await ricarica();
                setStato({ ok: true, testo: `Fatto: ${ora(n, "chiusa 1 sessione", "chiuse {n} sessioni")}.` });
              },
              "Errore: l'account non è più disponibile. Abbiamo aggiornato l'elenco.",
            )
          }
        />
      )}

      {operatore && (
        <>
          <h4>Dispositivi</h4>
          <Messaggio testo={erroreDispositivi} />
          {dispositivi === null ? (
            erroreDispositivi ? <button type="button" onClick={() => void caricaDispositivi()}>Riprova a leggere i dispositivi</button> : <p role="status">Lettura dei dispositivi…</p>
          ) : (
            <>
              <table>
                <caption>Telefoni registrati per questo account</caption>
                <thead>
                  <tr><th scope="col">Telefono</th><th scope="col">Ultimo contatto</th><th scope="col">Stato</th><th scope="col">Cancellazione dei dati</th><th scope="col">Azioni</th></tr>
                </thead>
                <tbody>
                  {dispositivi.length === 0 && <tr><td colSpan={5}>Nessun dispositivo registrato.</td></tr>}
                  {dispositivi.map((d) => {
                    const nome = `Android registrato il ${quando(d.created_at)}`;
                    return (
                      <tr key={d.id}>
                        <td>{nome}</td>
                        <td className="numeri">{quando(d.last_seen_at)}</td>
                        <td>{d.revoked_at ? `Revocato il ${quando(d.revoked_at)}${d.revoked_reason ? ` ${MOTIVI_REVOCA[d.revoked_reason]}` : ""}` : "Attivo"}</td>
                        <td>{testoWipe(d.wipe, quando)}</td>
                        <td>
                          <div className="azioni">
                            {!d.revoked_at && <button type="button" disabled={invio} aria-label={`Revoca il dispositivo: ${nome}`} onClick={() => apri({ t: "revoca", id: d.id })}>Revoca dispositivo</button>}
                            {d.wipe.status === "nessuno" && <button type="button" disabled={invio} aria-label={`Cancella i dati sul dispositivo: ${nome}`} onClick={() => apri({ t: "wipe", id: d.id })}>Cancella i dati sul telefono</button>}
                            {d.revoked_at && d.wipe.status !== "nessuno" && "—"}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
              {dispositiviTroncati && <p className="aiuto">L'elenco è parziale: ci sono altri dispositivi non mostrati.</p>}
            </>
          )}
          {pannello?.t === "revoca" && (
            <Conferma
              {...comune}
              titolo="Revocare il dispositivo?"
              conseguenze={[
                "Il telefono non potrà più collegarsi e le sue sessioni vengono chiuse; i permessi per lavorare offline sono revocati.",
                "Non cancella i dati sul telefono: per quello serve «Cancella i dati sul telefono».",
                "La revoca non è istantanea se il telefono è offline: ne verrà a conoscenza alla prossima connessione.",
              ]}
              motivi={MOTIVI_DISPOSITIVO}
              pericolo
              etichettaConferma="Conferma: revoca il dispositivo"
              suConferma={({ motivo }) =>
                void esegui(
                  () => revocaDispositivo(client, tenantId, accountId, pannello.id, motivo as MotivoDispositivo),
                  async () => { setPannello(null); await ricarica(); setStato({ ok: true, testo: "Fatto: dispositivo revocato." }); },
                  "Errore: il dispositivo non è più disponibile. Abbiamo aggiornato l'elenco.",
                )
              }
            />
          )}
          {pannello?.t === "wipe" && (
            <Conferma
              {...comune}
              titolo="Cancellare i dati di HomeCare sul telefono?"
              conseguenze={[
                "Alla prossima connessione il telefono cancella i dati di HomeCare salvati sul telefono. Gli altri dati del telefono non sono toccati.",
                "Le attività non ancora sincronizzate (per esempio visite registrate offline) vanno perse e non si possono recuperare.",
                "Se il telefono è offline o spento la cancellazione non è istantanea: avviene solo quando si collega. Fino ad allora i dati restano sul telefono, cifrati.",
                ...(dispositivo?.revoked_at
                  ? ["Questo telefono è già revocato: la cancellazione avviene solo se sul telefono qualcuno accede di nuovo con HomeCare. Se l'account non accede più, i dati restano sul telefono, cifrati."]
                  : ["Il dispositivo viene revocato."]),
                "La richiesta non si può annullare.",
                ...(dispositivo ? [`Telefono: Android registrato il ${quando(dispositivo.created_at)}.`] : []),
              ]}
              motivi={MOTIVI_DISPOSITIVO}
              dichiarazione="Ho capito che le attività non ancora sincronizzate andranno perse e che l'operazione non si può annullare."
              pericolo
              etichettaConferma="Conferma: cancella i dati sul telefono"
              suConferma={({ motivo, dichiarato }) => {
                if (!dichiarato) return; // il pulsante e gia disabilitato: difesa in piu, il rischio va dichiarato
                void esegui(
                  () => richiediWipe(client, tenantId, accountId, pannello.id, motivo as MotivoDispositivo),
                  async () => {
                    setPannello(null);
                    await ricarica();
                    setStato({ ok: true, testo: "Fatto: cancellazione richiesta. I dati restano sul telefono finché non si collega e conferma: controlla lo stato nell'elenco." });
                  },
                  "Errore: il dispositivo non è più disponibile. Abbiamo aggiornato l'elenco.",
                );
              }}
            />
          )}
        </>
      )}
    </section>
  );
}
