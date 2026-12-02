import { randomUUID } from "expo-crypto";
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";

import { apriDatabase } from "./db/database";
import { ArchivioSqlite } from "./sync/archivio-sqlite";
import { Coda } from "./sync/coda";

export type StatoApp =
  | { readonly fase: "avvio" }
  | { readonly fase: "errore"; readonly messaggio: string }
  | { readonly fase: "pronta"; readonly coda: Coda; readonly versioneCifratura: string };

const Contesto = createContext<StatoApp>({ fase: "avvio" });

export function FornitoreStato({ children }: { children: ReactNode }) {
  const [stato, setStato] = useState<StatoApp>({ fase: "avvio" });
  useEffect(() => {
    let attivo = true;
    apriDatabase().then(
      ({ db, versioneCifratura }) => {
        if (!attivo) return;
        setStato({ fase: "pronta", coda: new Coda({ archivio: new ArchivioSqlite(db), nuovoId: randomUUID }), versioneCifratura });
      },
      (errore: unknown) => {
        if (attivo) setStato({ fase: "errore", messaggio: errore instanceof Error ? errore.message : String(errore) });
      },
    );
    return () => {
      attivo = false;
    };
  }, []);
  return <Contesto.Provider value={stato}>{children}</Contesto.Provider>;
}

export function useStatoApp(): StatoApp {
  return useContext(Contesto);
}
