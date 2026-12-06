// Contesto di lavoro della sede attiva (W-HUB-016). Il componente che lo fornisce e montato con `key` = id sede:
// al cambio sede ogni pagina figlia si smonta, lo stato locale sparisce e le richieste in volo si annullano
// (AbortController nel cleanup di `useDatiSede`): nessun dato di B sotto A.
import { createContext, useContext, useEffect, useState } from "react";
import type { Sede } from "../api/accesso";

export interface ContestoSede {
  tenantId: string;
  accountId: string;
  sede: Sede;
  leggiBozza(nome: string): string;
  scriviBozza(nome: string, valore: string): void;
  /** 401 su una rotta: torna all'accesso e pulisce lo stato. */
  sessioneScaduta(): void;
  /** 409 `contesto_sede_diverso` o 404 su una rotta di sede: torna alla scelta della sede. */
  sedeNonValida(codice: 404 | 409): void;
}

const Contesto = createContext<ContestoSede | null>(null);
export const ProviderSede = Contesto.Provider;

export function useSede(): ContestoSede {
  const c = useContext(Contesto);
  if (!c) throw new Error("useSede fuori da ProviderSede");
  return c;
}

export type EsitoDati<T> = { tipo: "ok"; dati: T } | { tipo: "stato"; codice: number };
export type StatoDati<T> = { tipo: "carico" } | { tipo: "ok"; dati: T } | { tipo: "stato"; codice: number } | { tipo: "rete" };

/** Carica i dati della sede attiva. `carica` deve essere stabile (useCallback). 401/404/409 sono gestiti qui. */
export function useDatiSede<T>(carica: (segnale: AbortSignal) => Promise<EsitoDati<T>>): StatoDati<T> {
  const { sessioneScaduta, sedeNonValida } = useSede();
  const [stato, setStato] = useState<StatoDati<T>>({ tipo: "carico" });
  useEffect(() => {
    const c = new AbortController();
    setStato({ tipo: "carico" });
    carica(c.signal).then(
      (e) => {
        if (c.signal.aborted) return;
        if (e.tipo === "ok") setStato(e);
        else if (e.codice === 401) sessioneScaduta();
        else if (e.codice === 404 || e.codice === 409) sedeNonValida(e.codice);
        else setStato(e);
      },
      () => !c.signal.aborted && setStato({ tipo: "rete" }),
    );
    return () => c.abort();
  }, [carica, sessioneScaduta, sedeNonValida]);
  return stato;
}
