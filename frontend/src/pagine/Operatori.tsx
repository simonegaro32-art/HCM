// Pagina «Operatori» (W-STA-001, HCM-09 UI-RES-01 e UI-RES-02): elenco della sede attiva con filtri di qualifica, stato e
// idoneita a una prestazione, dettaglio con qualifiche multiple, account e sede e trasferimenti, creazione; richieste di
// trasferimento tra sedi (W-STA-002, DEC-72/73). Serve il permesso
// `operativo.operatori.gestire` sulla sede (PER-029): lo decide il server; se la lettura dell'elenco da' 403 la pagina non mostra azioni e
// avvisa l'hub, che nasconde la voce. Nessun ranking, nessun indicatore di prestazione. Al cambio sede la pagina si
// smonta (key = id sede) e nessun dato della sede precedente resta a schermo.
import { useCallback, useEffect, useRef, useState } from "react";
import { elencoSedi, type Sede } from "../api/accesso";
import type { Client } from "../api/client";
import { elencoPrestazioni, elencoVoci, type Prestazione, type Voce } from "../cataloghi/api";
import { Messaggio } from "../componenti/moduli";
import { useSede } from "../contesto/sede";
import type { Esito, Problema } from "../operatori/api";
import type { ContestoOperatori } from "../operatori/contesto";
import Dettaglio from "../operatori/Dettaglio";
import Elenco from "../operatori/Elenco";
import Nuovo from "../operatori/Nuovo";
import { testoProblema } from "../operatori/testi";
import Richieste from "../trasferimenti/Richieste";

type Schermata = { t: "elenco" } | { t: "nuovo" } | { t: "dettaglio"; id: string } | { t: "richieste" };

export default function Operatori({ client, suNegato, iniziale }: { client: Client; suNegato?: (() => void) | undefined; /** Scheda da aprire subito. */ iniziale?: string | undefined }) {
  const { tenantId, sede, sessioneScaduta, sedeNonValida } = useSede();
  const [schermata, setSchermata] = useState<Schermata>(iniziale ? { t: "dettaglio", id: iniziale } : { t: "elenco" });
  const [negato, setNegato] = useState(false);
  const [qualifiche, setQualifiche] = useState<Voce[]>([]);
  const [prestazioni, setPrestazioni] = useState<Prestazione[]>([]);
  const [cataloghi, setCataloghi] = useState<"carico" | "ok" | "errore">("carico");
  const [dotazioni, setDotazioni] = useState<Voce[]>([]);
  const [dotazioniStato, setDotazioniStato] = useState<"carico" | "ok" | "errore">("carico");
  const [sedi, setSedi] = useState<Sede[]>([]);
  const [sediStato, setSediStato] = useState<"carico" | "ok" | "errore">("carico");
  const [aggiornato, setAggiornato] = useState(0);
  const suNegatoRef = useRef(suNegato);
  suNegatoRef.current = suNegato;

  // Cataloghi dell'azienda: servono ai filtri e alla scelta delle qualifiche. Un errore non blocca la pagina.
  useEffect(() => {
    const c = new AbortController();
    void Promise.all([elencoVoci(client, tenantId, "qualifiche", c.signal), elencoPrestazioni(client, tenantId, c.signal)]).then(([q, p]) => {
      if (c.signal.aborted) return;
      if (q.tipo === "scaduta" || p.tipo === "scaduta") return sessioneScaduta();
      if (q.tipo === "ok") setQualifiche(q.dati);
      if (p.tipo === "ok") setPrestazioni(p.dati);
      setCataloghi(q.tipo === "ok" && p.tipo === "ok" ? "ok" : "errore");
    });
    return () => c.abort();
  }, [client, tenantId, sessioneScaduta]);

  // Tipi di dotazione: servono solo alla sezione «Dotazione standard». Un errore non blocca la pagina.
  useEffect(() => {
    const c = new AbortController();
    void elencoVoci(client, tenantId, "dotazioni", c.signal).then((r) => {
      if (c.signal.aborted) return;
      if (r.tipo === "scaduta") return sessioneScaduta();
      if (r.tipo === "ok") setDotazioni(r.dati);
      setDotazioniStato(r.tipo === "ok" ? "ok" : "errore");
    });
    return () => c.abort();
  }, [client, tenantId, sessioneScaduta]);

  // Sedi dell'azienda: nomi nei trasferimenti e scelta della destinazione. Un errore non blocca la pagina.
  useEffect(() => {
    const c = new AbortController();
    void elencoSedi(client, tenantId, c.signal).then((r) => {
      if (c.signal.aborted) return;
      if (r.tipo === "non_autenticato") return sessioneScaduta();
      if (r.tipo === "ok") setSedi(r.sedi);
      setSediStato(r.tipo === "ok" ? "ok" : "errore");
    });
    return () => c.abort();
  }, [client, tenantId, sessioneScaduta]);

  const fallimento = useCallback(
    (e: Exclude<Esito<unknown>, { tipo: "ok" }>, azione: string, spiega: (p: Problema, azione: string) => string = testoProblema): string => {
      if (e.tipo === "scaduta") {
        sessioneScaduta();
        return "Sessione scaduta. Accedi di nuovo.";
      }
      if (e.tipo === "rete") return `Attenzione: server non raggiungibile. ${azione} non è stato eseguito: riprova tra poco.`;
      const p = e.problema;
      if ((p.stato === 404 && p.code === "sede_non_disponibile") || (p.stato === 409 && p.code === "contesto_sede_diverso")) sedeNonValida(p.stato);
      return spiega(p, azione);
    },
    [sessioneScaduta, sedeNonValida],
  );

  const nega = useCallback(() => {
    setNegato(true);
    suNegatoRef.current?.();
  }, []);
  if (negato) {
    return (
      <section aria-labelledby="titolo-operatori">
        <h2 id="titolo-operatori">Operatori</h2>
        <Messaggio testo="Errore: il tuo accesso non consente di gestire gli operatori di questa sede. Se ti serve, chiedilo alla Direzione." />
      </section>
    );
  }
  const ctx: ContestoOperatori = { client, tenantId, siteId: sede.id, fuso: sede.timezone, qualifiche, prestazioni, dotazioni, dotazioniStato, cataloghi, sedi, sediStato, fallimento, suNegato: nega };
  const torna = () => setSchermata({ t: "elenco" });
  return (
    <section aria-labelledby="titolo-operatori">
      <h2 id="titolo-operatori">Operatori</h2>
      <p>Operatori della sede {sede.name} ({sede.code}) e delle loro qualifiche. Il codice di un operatore non si cambia; nulla si cancella: un operatore che non lavora più si segna come non attivo.</p>
      {(schermata.t === "elenco" || schermata.t === "richieste") && (
        <nav className="pagine" aria-label="Operatori">
          <button type="button" aria-current={schermata.t === "elenco" ? "page" : undefined} onClick={() => setSchermata({ t: "elenco" })}>Elenco operatori</button>
          <button type="button" aria-current={schermata.t === "richieste" ? "page" : undefined} onClick={() => setSchermata({ t: "richieste" })}>Richieste di trasferimento</button>
        </nav>
      )}
      {schermata.t === "richieste" && <Richieste ctx={ctx} suCambiato={() => setAggiornato((n) => n + 1)} />}
      {schermata.t === "elenco" && <Elenco ctx={ctx} aggiornato={aggiornato} suApri={(id) => setSchermata({ t: "dettaglio", id })} suNuovo={() => setSchermata({ t: "nuovo" })} />}
      {schermata.t === "nuovo" && <Nuovo ctx={ctx} suTorna={() => { setAggiornato((n) => n + 1); torna(); }} suApri={(id) => { setAggiornato((n) => n + 1); setSchermata({ t: "dettaglio", id }); }} />}
      {schermata.t === "dettaglio" && <Dettaglio key={schermata.id} ctx={ctx} id={schermata.id} suTorna={torna} suCambiato={() => setAggiornato((n) => n + 1)} />}
    </section>
  );
}
