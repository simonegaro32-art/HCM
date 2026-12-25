// Pagina «Veicoli» (W-VEH-002, HCM-09 UI-RES-06 e UI-RES-07): elenco della sede attiva con calendario settimanale dei
// fermi, dettaglio con targa, stato e fermi, creazione. Serve il permesso `operativo.risorse.gestire` sulla sede
// (PER-031): lo decide il server; se la lettura dell'elenco da 403 la pagina non mostra azioni e avvisa l'hub, che
// nasconde la voce. Al cambio sede la pagina si smonta (key = id sede) e nessun dato della sede precedente resta.
import { useCallback, useRef, useState } from "react";
import type { Client } from "../api/client";
import { Messaggio } from "../componenti/moduli";
import { useSede } from "../contesto/sede";
import type { Esito } from "../operatori/api";
import type { ContestoVeicoli } from "../veicoli/contesto";
import Dettaglio from "../veicoli/Dettaglio";
import Elenco from "../veicoli/Elenco";
import Nuovo from "../veicoli/Nuovo";
import { testoProblema } from "../veicoli/testi";

type Schermata = { t: "elenco" } | { t: "nuovo" } | { t: "dettaglio"; id: string };

export default function Veicoli({ client, suNegato, iniziale }: { client: Client; suNegato?: (() => void) | undefined; /** Scheda da aprire subito. */ iniziale?: string | undefined }) {
  const { tenantId, sede, sessioneScaduta, sedeNonValida } = useSede();
  const [schermata, setSchermata] = useState<Schermata>(iniziale ? { t: "dettaglio", id: iniziale } : { t: "elenco" });
  const [negato, setNegato] = useState(false);
  const [aggiornato, setAggiornato] = useState(0);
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
      <section aria-labelledby="titolo-veicoli">
        <h2 id="titolo-veicoli">Veicoli</h2>
        <Messaggio testo="Errore: il tuo accesso non consente di gestire i veicoli di questa sede. Se ti serve, chiedilo alla Direzione." />
      </section>
    );
  }
  const ctx: ContestoVeicoli = { client, tenantId, siteId: sede.id, fuso: sede.timezone, fallimento, suNegato: nega };
  const torna = () => setSchermata({ t: "elenco" });
  return (
    <section aria-labelledby="titolo-veicoli">
      <h2 id="titolo-veicoli">Veicoli</h2>
      <p>Veicoli della sede {sede.name} ({sede.code}) e i loro fermi (manutenzione, guasto, preparazione). Un veicolo resta sempre della sua sede e nulla si cancella: un veicolo che non si usa più si segna come non attivo.</p>
      {schermata.t === "elenco" && <Elenco ctx={ctx} aggiornato={aggiornato} suApri={(id) => setSchermata({ t: "dettaglio", id })} suNuovo={() => setSchermata({ t: "nuovo" })} />}
      {schermata.t === "nuovo" && <Nuovo ctx={ctx} suTorna={torna} suApri={(id) => { setAggiornato((n) => n + 1); setSchermata({ t: "dettaglio", id }); }} />}
      {schermata.t === "dettaglio" && <Dettaglio key={schermata.id} ctx={ctx} id={schermata.id} suTorna={torna} suCambiato={() => setAggiornato((n) => n + 1)} />}
    </section>
  );
}
