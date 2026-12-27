// Quello che le pagine dell'hub condividono: dove si lavora e come si spiega un errore (401 esce, sede non valida torna alla
// scelta). Il permesso lo decide il server: 403 diventa un testo, mai un dato.
import { useCallback, useMemo } from "react";
import type { Client } from "../api/client";
import { useSede } from "../contesto/sede";
import type { Esito, Problema } from "../operatori/api";
import { TESTO_RETE } from "../richieste/testi";
import type { Luogo } from "./api";
import { testoErroreHub } from "./testi";

export type Fallito = Exclude<Esito<unknown>, { tipo: "ok" }>;
export interface ContestoHub extends Luogo {
  fuso: string;
  fallimento(e: Fallito, azione: string, spiega?: (p: Problema, azione: string) => string): string;
}

/** Destinazioni fuori dalla pagina corrente. */
export type Meta =
  | { t: "visita"; id: string; bozza?: string }
  | { t: "nuova"; bozza: string }
  | { t: "richiesta" | "paziente" | "operatore" | "veicolo"; id: string }
  | { t: "conflitti" | "richieste" | "mappa" | "indirizzi" | "messaggi" };
export type Vai = (m: Meta) => void;

export function useHub(client: Client): ContestoHub {
  const { tenantId, sede, sessioneScaduta, sedeNonValida } = useSede();
  const fallimento = useCallback((e: Fallito, azione: string, spiega = testoErroreHub): string => {
    if (e.tipo === "scaduta") {
      sessioneScaduta();
      return "Sessione scaduta. Accedi di nuovo.";
    }
    if (e.tipo === "rete") return TESTO_RETE(azione);
    const p = e.problema;
    if ((p.stato === 404 && p.code === "sede_non_disponibile") || (p.stato === 409 && p.code === "contesto_sede_diverso")) sedeNonValida(p.stato);
    return spiega(p, azione);
  }, [sessioneScaduta, sedeNonValida]);
  return useMemo(() => ({ client, tenantId, siteId: sede.id, fuso: sede.timezone, fallimento }), [client, tenantId, sede.id, sede.timezone, fallimento]);
}
