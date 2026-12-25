// Pagina «Pazienti» (W-REQ-001, HCM-09 UI-REQ-01): elenco della sede attiva con ricerca, creazione, dettaglio con
// anagrafica e domicilio (If-Match) e storico del domicilio. Il permesso lo decide il server: se l'elenco da 403 la
// pagina non mostra azioni e avvisa l'hub, che nasconde la voce. Al cambio sede la pagina si smonta (key = id sede) e
// nessun dato della sede precedente resta. Nessun dato personale in URL, console o archivi del browser.
import { useCallback, useRef, useState } from "react";
import type { Client } from "../api/client";
import { Messaggio } from "../componenti/moduli";
import { useSede } from "../contesto/sede";
import type { Esito } from "../operatori/api";
import type { ContestoPazienti } from "../pazienti/contesto";
import Dettaglio from "../pazienti/Dettaglio";
import Elenco from "../pazienti/Elenco";
import Nuovo from "../pazienti/Nuovo";
import { testoProblema } from "../pazienti/testi";

type Schermata = { t: "elenco" } | { t: "nuovo" } | { t: "dettaglio"; id: string; esordio?: string };

export default function Pazienti({ client, suNegato, iniziale }: { client: Client; suNegato?: (() => void) | undefined; /** Scheda da aprire subito. */ iniziale?: string | undefined }) {
  const { tenantId, sede, sessioneScaduta, sedeNonValida } = useSede();
  const [schermata, setSchermata] = useState<Schermata>(iniziale ? { t: "dettaglio", id: iniziale } : { t: "elenco" });
  const [negato, setNegato] = useState(false);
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
      <section aria-labelledby="titolo-pazienti">
        <h2 id="titolo-pazienti">Pazienti</h2>
        <Messaggio testo="Errore: il tuo accesso non consente di vedere i pazienti di questa sede. Se ti serve, chiedilo alla Direzione." />
      </section>
    );
  }
  const ctx: ContestoPazienti = { client, tenantId, siteId: sede.id, fuso: sede.timezone, fallimento, suNegato: nega };
  const torna = () => setSchermata({ t: "elenco" });
  return (
    <section aria-labelledby="titolo-pazienti">
      <h2 id="titolo-pazienti">Pazienti</h2>
      <p>Pazienti della sede {sede.name} ({sede.code}): nome, cognome, telefono e domicilio con le indicazioni per arrivare. Qui non ci sono dati clinici e nessun paziente si archivia.</p>
      {schermata.t === "elenco" && <Elenco ctx={ctx} suApri={(id) => setSchermata({ t: "dettaglio", id })} suNuovo={() => setSchermata({ t: "nuovo" })} />}
      {schermata.t === "nuovo" && <Nuovo ctx={ctx} suTorna={torna} suApri={(id) => setSchermata({ t: "dettaglio", id, esordio: "Fatto: paziente creato." })} />}
      {schermata.t === "dettaglio" && <Dettaglio key={schermata.id} ctx={ctx} id={schermata.id} esordio={schermata.esordio} suTorna={torna} suCambiato={() => undefined} />}
    </section>
  );
}
