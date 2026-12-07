import { randomUUID } from "expo-crypto";
import { createContext, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { addNetworkStateListener } from "expo-network";
import { AppState } from "react-native";

import { archivioIdentita, archivioInstallazione, archivioSicuro, archivioTitolo } from "./auth/archivio-sicuro";
import { biometriaSicura } from "./auth/biometria";
import { GestoreAccesso, type Identita, type StatoSessione } from "./auth/gestore-pura";
import type { VistaTitolo } from "./auth/titolo-offline-pura";
import { URL_API } from "./config";
import { apriDatabase, type DatabaseAperto } from "./db/database";
import { ArchivioSqlite } from "./sync/archivio-sqlite";
import { Coda } from "./sync/coda";

export type StatoApp =
  | { readonly fase: "avvio" }
  | { readonly fase: "errore"; readonly messaggio: string }
  | { readonly fase: "sblocco" }
  | Extract<StatoSessione, { fase: "accesso" }>
  | {
      readonly fase: "pronta";
      readonly coda: Coda;
      readonly versioneCifratura: string;
      readonly identita: Identita;
      /** `false`: sessione presente ma non ancora confermata dal server (rete assente). */
      readonly verificata: boolean;
      readonly biometriaAttiva: boolean;
      /** Titolo offline dell'account (W-OFF-003): solo informativo, il blocco è di W-OFF-001. */
      readonly titolo: VistaTitolo;
    };

export interface AzioniSessione {
  readonly gestore: GestoreAccesso;
  /** Con biometria disponibile sul dispositivo. */
  readonly biometriaDisponibile: boolean;
}

const Contesto = createContext<StatoApp>({ fase: "avvio" });
const ContestoAzioni = createContext<AzioniSessione | null>(null);

export function FornitoreStato({ children }: { children: ReactNode }) {
  const dbRef = useRef<DatabaseAperto | null>(null);
  const gestore = useMemo(
    () =>
      new GestoreAccesso({
        baseUrl: URL_API,
        archivio: archivioSicuro,
        identita: archivioIdentita,
        biometria: biometriaSicura,
        titolo: { archivio: archivioTitolo, installazione: archivioInstallazione, nuovoUuid: randomUUID },
        contaPendenti: async (ambito) => {
          const aperto = dbRef.current;
          if (aperto === null) throw new Error("database non pronto");
          return (await new Coda({ archivio: new ArchivioSqlite(aperto.db), ambito, nuovoId: randomUUID }).pendenti()).length;
        },
      }),
    [],
  );
  const [db, setDb] = useState<DatabaseAperto | null>(null);
  const [errore, setErrore] = useState<string | null>(null);
  const [sessione, setSessione] = useState<StatoSessione>(gestore.corrente);

  useEffect(() => gestore.iscrivi(() => setSessione(gestore.corrente)), [gestore]);

  useEffect(() => {
    let attivo = true;
    apriDatabase().then(
      (aperto) => {
        dbRef.current = aperto;
        if (attivo) setDb(aperto);
      },
      (e: unknown) => {
        if (attivo) setErrore(e instanceof Error ? e.message : String(e));
      },
    );
    void gestore.avvia();
    const abbonamento = AppState.addEventListener("change", (s) => {
      if (s === "background") gestore.suBackground();
      else if (s === "active") void gestore.suRipresa();
    });
    // Alla riconnessione: nuovo handshake (non riattiva un titolo scaduto: lo fa solo un grant nuovo dal server).
    let eraRaggiungibile: boolean | undefined;
    const rete = addNetworkStateListener((e) => {
      const ora = e.isInternetReachable === true;
      if (ora && eraRaggiungibile !== true) void gestore.suRiconnessione();
      eraRaggiungibile = ora;
    });
    return () => {
      attivo = false;
      abbonamento.remove();
      rete.remove();
    };
  }, [gestore]);

  const identita = sessione.fase === "attiva" ? sessione.identita : null;
  const coda = useMemo(
    () =>
      db !== null && identita !== null
        ? new Coda({ archivio: new ArchivioSqlite(db.db), ambito: identita, nuovoId: randomUUID })
        : null,
    // L'identità è un oggetto nuovo a ogni stato: la coda si ricrea solo se cambia l'account.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [db, identita?.tenantId, identita?.accountId],
  );

  let stato: StatoApp;
  if (errore !== null) stato = { fase: "errore", messaggio: errore };
  else if (sessione.fase === "attiva") {
    stato =
      db !== null && coda !== null
        ? {
            fase: "pronta",
            coda,
            versioneCifratura: db.versioneCifratura,
            identita: sessione.identita,
            verificata: sessione.verificata,
            biometriaAttiva: sessione.biometriaAttiva,
            titolo: gestore.titolo,
          }
        : { fase: "avvio" };
  } else stato = sessione;

  const azioni = useMemo<AzioniSessione>(
    () => ({ gestore, biometriaDisponibile: safeDisponibile() }),
    [gestore],
  );
  return (
    <ContestoAzioni.Provider value={azioni}>
      <Contesto.Provider value={stato}>{children}</Contesto.Provider>
    </ContestoAzioni.Provider>
  );
}

function safeDisponibile(): boolean {
  try {
    return biometriaSicura.disponibile();
  } catch {
    return false;
  }
}

export function useStatoApp(): StatoApp {
  return useContext(Contesto);
}

export function useAzioniSessione(): AzioniSessione {
  const a = useContext(ContestoAzioni);
  if (a === null) throw new Error("FornitoreStato mancante");
  return a;
}
