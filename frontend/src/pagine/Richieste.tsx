// Pagina «Richieste» (W-REQ-003, HCM-09 UI-REQ-02/03/04): elenco della sede attiva con filtri, nuova richiesta (bozza) e
// dettaglio con invio alla pianificazione. Il permesso lo decide il server: se l'elenco da 403 la pagina non mostra azioni
// e avvisa l'hub, che nasconde la voce. Al cambio sede la pagina si smonta (key = id sede) e nessun dato della sede
// precedente resta. Nessun dato del paziente in URL, console o archivi del browser. Nessuna proposta di pianificazione qui.
import { useCallback, useRef, useState } from "react";
import type { Client } from "../api/client";
import { Messaggio } from "../componenti/moduli";
import { useSede } from "../contesto/sede";
import type { Esito } from "../operatori/api";
import type { ContestoRichieste } from "../richieste/contesto";
import Dettaglio from "../richieste/Dettaglio";
import Elenco from "../richieste/Elenco";
import Nuova from "../richieste/Nuova";
import Trasferimenti from "../richieste/Trasferimenti";
import { testoProblema } from "../richieste/testi";

type Schermata = { t: "elenco" } | { t: "nuova"; bozza?: string } | { t: "trasferimenti" } | { t: "dettaglio"; id: string; esordio?: string };

export default function Richieste({ client, suNegato, richiestaIniziale, bozzaIniziale }: { client: Client; suNegato?: (() => void) | undefined; /** Richiesta da aprire subito (arrivo dai conflitti operativi). */ richiestaIniziale?: string | undefined; /** Bozza personale di nuova richiesta da riprendere subito. */ bozzaIniziale?: string | undefined }) {
  const { tenantId, sede, sessioneScaduta, sedeNonValida } = useSede();
  const [schermata, setSchermata] = useState<Schermata>(richiestaIniziale ? { t: "dettaglio", id: richiestaIniziale } : bozzaIniziale ? { t: "nuova", bozza: bozzaIniziale } : { t: "elenco" });
  const [negato, setNegato] = useState(false);
  /** Esito mostrato sopra l'elenco: la richiesta trasferita da qui non si vede piu. */
  const [avviso, setAvviso] = useState<string | undefined>();
  const suNegatoRef = useRef(suNegato);
  suNegatoRef.current = suNegato;

  const fallimento = useCallback(
    (e: Exclude<Esito<unknown>, { tipo: "ok" }>, azione: string): string => {
      if (e.tipo === "scaduta") {
        sessioneScaduta();
        return "Sessione scaduta. Accedi di nuovo.";
      }
      if (e.tipo === "rete") return `Attenzione: server non raggiungibile. ${azione} non è stato eseguito: riprova tra poco.`;
      const p = e.problema;
      if ((p.stato === 404 && p.code === "sede_non_disponibile") || (p.stato === 409 && p.code === "contesto_sede_diverso")) sedeNonValida(p.stato);
      return testoProblema(p, azione);
    },
    [sessioneScaduta, sedeNonValida],
  );
  const nega = useCallback(() => {
    setNegato(true);
    suNegatoRef.current?.();
  }, []);

  if (negato) {
    return (
      <section aria-labelledby="titolo-richieste">
        <h2 id="titolo-richieste">Richieste</h2>
        <Messaggio testo="Errore: il tuo accesso non consente di vedere le richieste di questa sede. Se ti serve, chiedilo alla Direzione." />
      </section>
    );
  }
  const ctx: ContestoRichieste = { client, tenantId, siteId: sede.id, fuso: sede.timezone, fallimento, suNegato: nega };
  const torna = () => setSchermata({ t: "elenco" });
  const vai = (s: Schermata) => { setAvviso(undefined); setSchermata(s); };
  return (
    <section aria-labelledby="titolo-richieste">
      <h2 id="titolo-richieste">Richieste</h2>
      <p>Richieste di servizio della sede {sede.name} ({sede.code}): una richiesta nasce come bozza e passa alla pianificazione solo quando la invii. Dal dettaglio di una richiesta inviata puoi cercare gli orari, vedere le proposte e confermarle con la verifica col paziente.</p>
      {schermata.t === "elenco" && <Messaggio testo={avviso} tipo="ok" />}
      {schermata.t === "elenco" && <Elenco ctx={ctx} suApri={(id) => vai({ t: "dettaglio", id })} suNuova={() => vai({ t: "nuova" })} suTrasferimenti={() => vai({ t: "trasferimenti" })} />}
      {schermata.t === "trasferimenti" && <Trasferimenti ctx={ctx} suTorna={torna} suApri={(id, esordio) => vai(esordio ? { t: "dettaglio", id, esordio } : { t: "dettaglio", id })} />}
      {schermata.t === "nuova" && <Nuova ctx={ctx} bozzaIniziale={schermata.bozza} suTorna={torna} suApri={(id, esordio) => vai({ t: "dettaglio", id, esordio })} />}
      {schermata.t === "dettaglio" && <Dettaglio key={schermata.id} ctx={ctx} id={schermata.id} esordio={schermata.esordio} suTorna={torna} suTrasferita={(nome) => { setAvviso(`Fatto: richiesta trasferita a ${nome}. La pianificherà quella sede dopo averla presa in carico.`); torna(); }} />}
    </section>
  );
}
