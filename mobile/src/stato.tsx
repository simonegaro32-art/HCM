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
import { ArchivioFileSqlite } from "./file/archivio-sqlite";
import { chiudiDocumenti, chiudiTutto } from "./file/telefono";
import { conLimite } from "./rete-pura";
import { ArchivioCopieSqlite } from "./lavoro/archivio-sqlite";
import { cancellaCopie, senzaCopie } from "./lavoro/copia-pura";
import { conFilePronti, Lavoro } from "./lavoro/lavoro-pura";
import { ArchivioSqlite } from "./sync/archivio-sqlite";
import { Coda, TENUTA_CONFERMATE_MS, type Porta } from "./sync/coda";
import { trasportoHttp } from "./sync/trasporto";

/** Ogni quanto l'app, se è davanti, invia ciò che è in attesa e si aggiorna: una visita confermata compare entro 30 secondi. */
const GIRO_MS = 30_000;

/** Le registrazioni partono in ordine: una che non passa non deve tenere ferme le altre a lungo dopo che il server è tornato. */
const ATTESA_MASSIMA_MS = 60_000;

/** Porta del lavoro offline legata al gestore (W-OFF-001). */
function creaPorta(gestore: GestoreAccesso): Porta {
  return {
    vista: () => gestore.vistaPorta(),
    istanti: () => gestore.istantiCorrenti(),
    handshakeRiuscito: () => gestore.handshakeRiuscito,
  };
}

export type StatoApp =
  | { readonly fase: "avvio" }
  | { readonly fase: "errore"; readonly messaggio: string }
  | { readonly fase: "sblocco" }
  | Extract<StatoSessione, { fase: "accesso" | "blocco_schermo" | "wipe" }>
  | {
      readonly fase: "pronta";
      /** Agenda, checklist e registrazioni, con o senza rete. */
      readonly lavoro: Lavoro;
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

/** Copie in chiaro dei file che si stavano guardando. `tutto`: anche la foto sullo schermo. */
function chiudiFile(tutto: boolean): void {
  try {
    if (tutto) chiudiTutto();
    else chiudiDocumenti();
  } catch (e) {
    segnalaErrore("file_aperti", e);
  }
}

/** Errori del telefono: solo dove e il tipo di errore. Il messaggio di SQLite può contenere i dati, quindi non si scrive. */
function segnalaErrore(dove: string, e: unknown): void {
  console.error(`hcm_errore_locale dove=${dove} tipo=${e instanceof Error ? e.name : typeof e}`);
}

/** Coda e lavoro di un account. */
function creaLavoro(gestore: GestoreAccesso, aperto: DatabaseAperto, identita: Identita): { coda: Coda; lavoro: Lavoro } {
  const attiva = () => {
    const c = gestore.corrente;
    return c.fase === "attiva" && c.identita.tenantId === identita.tenantId && c.identita.accountId === identita.accountId;
  };
  const fetch = (u: string, i?: RequestInit) => gestore.sessione.fetch(u, i);
  const lavoro: Lavoro = new Lavoro({
    ambito: identita,
    coda: new Coda({ archivio: new ArchivioSqlite(aperto.db), porta: creaPorta(gestore), ambito: identita, nuovoId: randomUUID, attesaMassimaMs: ATTESA_MASSIMA_MS, suConferma: (v) => lavoro.confermata(v), pronta: (v) => conFilePronti(lavoro.istantanea(), v) }),
    file: new ArchivioFileSqlite(aperto.db),
    nuovoId: randomUUID,
    copie: new ArchivioCopieSqlite(aperto.db),
    trasporto: trasportoHttp(URL_API, fetch),
    fetch,
    base: URL_API,
    vista: () => gestore.vistaPorta(),
    istanti: () => gestore.istantiCorrenti(),
    oraServerStimata: () => gestore.oraServerStimata(),
    handshakeRiuscito: () => gestore.handshakeRiuscito,
    ricontrolla: () => gestore.suRiconnessione(),
    suReteAssente: () => gestore.suReteAssente(),
    attiva,
    suErrore: segnalaErrore,
  });
  return { coda: lavoro.coda, lavoro };
}

export function FornitoreStato({ children }: { children: ReactNode }) {
  const dbRef = useRef<DatabaseAperto | null>(null);
  /** Apertura del DB condivisa: il wipe ripreso all'avvio deve aspettarla (l'apertura è asincrona). */
  const dbPromessa = useRef<Promise<DatabaseAperto> | null>(null);
  const ottieniDb = (): Promise<DatabaseAperto> => (dbPromessa.current ??= apriDatabase());
  /** Coda corrente: la marcatura di revoca usa la STESSA istanza del giro di invio (attende il giro in volo). */
  const codaRef = useRef<Coda | null>(null);
  const ambitoCoda = useRef<Identita | null>(null);
  const codaDi = (ambito: Identita): Coda => {
    const aperto = dbRef.current;
    if (aperto === null) throw new Error("database non pronto");
    const c = codaRef.current;
    const stessa = c !== null && ambitoCoda.current?.tenantId === ambito.tenantId && ambitoCoda.current.accountId === ambito.accountId;
    return stessa ? c : new Coda({ archivio: new ArchivioSqlite(aperto.db), porta: creaPorta(gestore), ambito, nuovoId: randomUUID });
  };
  const gestore: GestoreAccesso = useMemo(
    () =>
      new GestoreAccesso({
        baseUrl: URL_API,
        fetchImpl: conLimite(globalThis.fetch.bind(globalThis)),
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
            const { db } = await ottieniDb();
            await cancellaCopie(new ArchivioCopieSqlite(db), new ArchivioMarchioSqlite(db), new ArchivioFileSqlite(db));
            await new ArchivioSqlite(db).scordaConfermate(Number.MAX_SAFE_INTEGER);
            await new ArchivioFileSqlite(db).cancellaTutto(); // anche quelli non partiti: le registrazioni restano, le foto no (DEC-184)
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
          return new Coda({ archivio: new ArchivioSqlite(aperto.db), porta: creaPorta(gestore), ambito, nuovoId: randomUUID }).nonInviate();
        },
        suRevoca: async (ambito) => void (await codaDi(ambito).marcaDaVerificare()),
        suRipristino: (ambito, r) => codaDi(ambito).riprendi(r),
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
        void new ArchivioSqlite(aperto.db).scordaConfermate(Date.now() - TENUTA_CONFERMATE_MS).catch((e: unknown) => segnalaErrore("confermate", e));
        if (attivo) setDb(aperto);
      },
      (e: unknown) => {
        if (attivo) setErrore(e instanceof Error ? e.message : String(e));
      },
    );
    chiudiFile(true); // l'app può essere stata chiusa con un file aperto
    void gestore.avvia();
    const abbonamento = AppState.addEventListener("change", (s) => {
      if (s === "background") gestore.suBackground();
      else if (s === "active") {
        chiudiFile(false); // è tornato dal documento
        void gestore.suRipresa();
      }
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

  // Uscita o sessione chiusa: le copie locali (agenda, visite, checklist, marchio) si cancellano. La coda resta.
  const fase = sessione.fase;
  useEffect(() => {
    if (db === null || !senzaCopie(fase)) return;
    chiudiFile(true);
    void cancellaCopie(new ArchivioCopieSqlite(db.db), new ArchivioMarchioSqlite(db.db), new ArchivioFileSqlite(db.db)).catch((e: unknown) => segnalaErrore("copia_cancellazione", e));
  }, [db, fase]);

  const lavorante = useMemo(
    () => (db !== null && identita !== null ? creaLavoro(gestore, db, identita) : null),
    // L'identità è un oggetto nuovo a ogni stato: coda e lavoro si ricreano solo se cambia l'account.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [db, gestore, identita?.tenantId, identita?.accountId],
  );
  const lavoro = lavorante?.lavoro ?? null;

  // Il giro automatico: all'avvio, ogni 30 secondi, al ritorno in primo piano e appena l'handshake riesce. In background niente.
  useEffect(() => {
    if (lavoro === null) return;
    const giro = () => {
      if (AppState.currentState === "active") void lavoro.giro();
    };
    giro();
    const id = setInterval(giro, GIRO_MS);
    const app = AppState.addEventListener("change", (s) => {
      if (s === "active") void lavoro.giro();
    });
    let riuscito = gestore.handshakeRiuscito;
    const lascia = gestore.iscrivi(() => {
      const ora = gestore.handshakeRiuscito;
      if (ora && !riuscito) giro();
      riuscito = ora;
    });
    return () => {
      clearInterval(id);
      app.remove();
      lascia();
    };
  }, [gestore, lavoro]);

  codaRef.current = lavorante?.coda ?? null;
  ambitoCoda.current = identita;

  let stato: StatoApp;
  if (errore !== null) stato = { fase: "errore", messaggio: errore };
  else if (sessione.fase === "attiva") {
    stato =
      db !== null && lavoro !== null
        ? {
            fase: "pronta",
            lavoro,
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
