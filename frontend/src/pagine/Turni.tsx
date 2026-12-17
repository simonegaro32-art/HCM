// Pagina «Turni» (W-STA-005, HCM-09 UI-RES-04; import da Excel W-STA-003, UI-RES-05): calendario settimanale dei turni della sede attiva con intervalli di
// lavoro e pause, inserimento e modifica. Serve `operativo.turni.importare` sulla sede (PER-030): lo decide il server;
// se la lettura da 403 la pagina non mostra azioni e avvisa l'hub, che nasconde la voce. Al cambio sede la pagina si
// smonta (key = id sede) e nessun dato della sede precedente resta.
import { useCallback, useRef, useState } from "react";
import type { Client } from "../api/client";
import { Messaggio } from "../componenti/moduli";
import { useSede } from "../contesto/sede";
import type { Esito } from "../operatori/api";
import Calendario from "../turni/Calendario";
import Importa from "../turni/Importa";
import type { ContestoTurni } from "../turni/contesto";
import { testoProblema } from "../turni/testi";

export default function Turni({ client, suNegato }: { client: Client; suNegato?: (() => void) | undefined }) {
  const { tenantId, sede, sessioneScaduta, sedeNonValida } = useSede();
  const [negato, setNegato] = useState(false);
  const [importati, setImportati] = useState(0);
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
      <section aria-labelledby="titolo-turni">
        <h2 id="titolo-turni">Turni</h2>
        <Messaggio testo="Errore: il tuo accesso non consente di gestire i turni di questa sede. Se ti serve, chiedilo alla Direzione." />
      </section>
    );
  }
  const ctx: ContestoTurni = { client, tenantId, siteId: sede.id, fuso: sede.timezone, fallimento, suNegato: nega };
  return (
    <section aria-labelledby="titolo-turni">
      <h2 id="titolo-turni">Turni</h2>
      <p>Turni degli operatori della sede {sede.name} ({sede.code}): intervalli di lavoro, turni spezzati e pause. Ogni modifica crea una nuova versione del turno e la precedente resta nello storico. Un giorno senza turno resta vuoto: il sistema non inventa orari.</p>
      <Calendario ctx={ctx} aggiorna={importati} />
      <Importa ctx={ctx} suConfermato={() => setImportati((n) => n + 1)} />
    </section>
  );
}
