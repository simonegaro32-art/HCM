import { randomUUID } from "expo-crypto";
import { createContext, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { addNetworkStateListener } from "expo-network";
import { AppState } from "react-native";

import { archivioFlagWipe, archivioIdentita, archivioInstallazione, archivioRevocaPendente, archivioSicuro, archivioTitolo, cancellaTitoliERevoche } from "./auth/archivio-sicuro";
import { livelloBloccoSchermo } from "./auth/blocco-schermo";
import { contaVociTenute, marcaPendentiWipe } from "./auth/wipe-pura";
import { biometriaSicura } from "./auth/biometria";
import { GestoreAccesso, type Identita, type StatoSessione } from "./auth/gestore-pura";
import type { VistaTitolo } from "./auth/titolo-offline-pura";
import { URL_API } from "./config";
import { apriDatabase, type DatabaseAperto } from "./db/database";
import { ArchivioMarchioSqlite } from "./marchio/archivio-sqlite";
import { aggiornaMarchio, reteMarchioHttp, type MarchioLocale } from "./marchio/marchio-pura";
import { ArchivioOperazioneSqlite, ArchivioSqlite } from "./sync/archivio-sqlite";
import { Coda, type Porta } from "./sync/coda";

/** Porta del lavoro offline legata al gestore e al DB dell'account (W-OFF-001). */
function creaPorta(gestore: GestoreAccesso, aperto: DatabaseAperto): Porta {
  return {
    vista: () => gestore.vistaPorta(),
    istanti: () => gestore.istantiCorrenti(),
    oraServerStimata: () => gestore.oraServerStimata(),
    grantId: () => gestore.grantCorrente(),
    handshakeRiuscito: () => gestore.handshakeRiuscito,
    operazioni: new ArchivioOperazioneSqlite(aperto.db),
  };
}

export type StatoApp =
  | { readonly fase: "avvio" }
  | { readonly fase: "errore"; readonly messaggio: string }
  | { readonly fase: "sblocco" }
  | Extract<StatoSessione, { fase: "accesso" | "blocco_schermo" | "wipe" }>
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
      /** Logo e nome dell'azienda (W-CFG-005): copia locale, aggiornata dal server; `null` finché non c'è nulla da mostrare. */
      readonly marchio: MarchioLocale | null;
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
  /** Apertura del DB condivisa: il wipe ripreso all'avvio deve aspettarla (l'apertura è asincrona). */
  const dbPromessa = useRef<Promise<DatabaseAperto> | null>(null);
  const ottieniDb = (): Promise<DatabaseAperto> => (dbPromessa.current ??= apriDatabase());
  /** Coda corrente: la marcatura di revoca usa la STESSA istanza del giro di invio (attende il giro in volo). */
  const codaRef = useRef<Coda | null>(null);
  const ambitoCoda = useRef<Identita | null>(null);
  const gestore: GestoreAccesso = useMemo(
    () =>
      new GestoreAccesso({
        baseUrl: URL_API,
        archivio: archivioSicuro,
        identita: archivioIdentita,
        biometria: biometriaSicura,
        titolo: { archivio: archivioTitolo, revocaPendente: archivioRevocaPendente, installazione: archivioInstallazione, nuovoUuid: randomUUID },
        bloccoSchermo: livelloBloccoSchermo,
        wipe: {
          flag: archivioFlagWipe,
          // Tutte le voci non inviate, di ogni account: restano nel DB cifrato, marcate "da verificare" (DEC-44).
          marcaPendenti: async () => marcaPendentiWipe(new ArchivioSqlite((await ottieniDb()).db)),
          contaTenute: async () => contaVociTenute(new ArchivioSqlite((await ottieniDb()).db)),
          cancellaDati: async (ambito) => {
            await new ArchivioOperazioneSqlite((await ottieniDb()).db).rimuoviTutte();
            await new ArchivioMarchioSqlite((await ottieniDb()).db).cancellaTutto(); // logo e nome dell'azienda
            // Tutti gli account del telefono (indice persistente), non solo il corrente; e, per le installazioni
            // scritte prima dell'indice, anche le chiavi dell'account corrente.
            await cancellaTitoliERevoche();
            if (ambito !== null) {
              await archivioTitolo.cancella(ambito);
              await archivioRevocaPendente.cancella(ambito);
            }
          },
        },
        contaPendenti: async (ambito) => {
          const aperto = dbRef.current;
          if (aperto === null) throw new Error("database non pronto");
          // In attesa e "da verificare": le voci revocate contano come non inviate (il logout resta impedito).
          return new Coda({ archivio: new ArchivioSqlite(aperto.db), porta: creaPorta(gestore, aperto), ambito, nuovoId: randomUUID }).nonInviate();
        },
        suRevoca: async (ambito) => {
          const aperto = dbRef.current;
          if (aperto === null) throw new Error("database non pronto");
          const c = codaRef.current;
          const stessa = c !== null && ambitoCoda.current?.tenantId === ambito.tenantId && ambitoCoda.current.accountId === ambito.accountId;
          await (stessa
            ? c
            : new Coda({ archivio: new ArchivioSqlite(aperto.db), porta: creaPorta(gestore, aperto), ambito, nuovoId: randomUUID })
          ).marcaDaVerificare();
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
    ottieniDb().then(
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
      if (!ora) gestore.suReteAssente();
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
  // Marchio dell'azienda (W-CFG-005): prima la copia locale (subito, anche offline), poi il server. Un errore non disturba.
  const [marchio, setMarchio] = useState<{ tenantId: string; valore: MarchioLocale | null } | null>(null);
  const tenantAttivo = identita?.tenantId ?? null;
  const verificataAttiva = sessione.fase === "attiva" && sessione.verificata;
  useEffect(() => {
    if (db === null || tenantAttivo === null) {
      setMarchio(null);
      return;
    }
    let attivo = true;
    const archivio = new ArchivioMarchioSqlite(db.db);
    void archivio.leggi(tenantAttivo).then(
      (l) => { if (attivo) setMarchio((m) => (m?.valore ? m : { tenantId: tenantAttivo, valore: l })); },
      () => undefined,
    );
    void aggiornaMarchio(tenantAttivo, archivio, reteMarchioHttp(URL_API, gestore.sessione.fetch)).then(
      (v) => { if (attivo) setMarchio({ tenantId: tenantAttivo, valore: v }); },
      () => undefined,
    );
    return () => { attivo = false; };
    // Si rilegge quando la sessione viene confermata dal server (rete tornata) o cambia l'azienda.
  }, [db, gestore, tenantAttivo, verificataAttiva]);

  // Uscita o sessione chiusa: la copia locale del marchio si cancella (come gli altri dati dell'azienda).
  const fase = sessione.fase;
  useEffect(() => {
    if (db === null || (fase !== "accesso" && fase !== "wipe")) return;
    void new ArchivioMarchioSqlite(db.db).cancellaTutto().catch(() => undefined);
  }, [db, fase]);

  const coda = useMemo(
    () =>
      db !== null && identita !== null
        ? new Coda({ archivio: new ArchivioSqlite(db.db), porta: creaPorta(gestore, db), ambito: identita, nuovoId: randomUUID })
        : null,
    // L'identità è un oggetto nuovo a ogni stato: la coda si ricrea solo se cambia l'account.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [db, gestore, identita?.tenantId, identita?.accountId],
  );

  codaRef.current = coda;
  ambitoCoda.current = identita;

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
            marchio: marchio !== null && marchio.tenantId === sessione.identita.tenantId ? marchio.valore : null,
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
