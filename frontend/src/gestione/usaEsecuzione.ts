// Esecuzione di un'azione sul server con le regole comuni dell'hub: un invio alla volta, 401 all'accesso, 412/428 e
// 409 ricaricano i dati e avvisano, tutto il resto mostra l'errore senza dettagli. Il «fatto» lo scrive chi chiama,
// solo dopo la risposta ok del server.
import { useEffect, useRef, useState } from "react";
import type { EsitoAzione } from "../api/account";
import { testoErrore } from "./testi";

export type Stato = { testo: string; ok?: boolean } | undefined;

export interface OpzioniEsegui {
  conflitto?: string;
  nonTrovata?: string;
  /** Rilettura dei dati dal server dopo 412/428 o 409. */
  ricarica?: () => Promise<unknown>;
  /** Dopo un fallimento (chiude il passo di conferma). */
  suFallimento?: () => void;
}

export function usaEsecuzione(sessioneScaduta: () => void) {
  const [invio, setInvioStato] = useState(false);
  // Blocco sincrono contro il doppio clic nello stesso tick (lo stato React arriva solo al render successivo).
  const inCorso = useRef(false);
  const setInvio = (v: boolean) => { inCorso.current = v; setInvioStato(v); };
  const [stato, setStato] = useState<Stato>();
  const attivo = useRef(true);
  useEffect(() => {
    attivo.current = true;
    return () => { attivo.current = false; };
  }, []);

  async function esegui<T>(chiamata: () => Promise<EsitoAzione<T>>, suOk: (dati: T) => void | Promise<void>, opz: OpzioniEsegui = {}) {
    if (inCorso.current) return;
    setInvio(true);
    setStato(undefined);
    const e = await chiamata();
    if (!attivo.current) return;
    if (e.tipo === "non_autenticato") { setInvio(false); return sessioneScaduta(); }
    if (e.tipo === "ok") {
      await suOk(e.dati);
      if (attivo.current) setInvio(false);
      return;
    }
    if ((e.tipo === "versione" || e.tipo === "conflitto") && opz.ricarica) await opz.ricarica();
    if (!attivo.current) return;
    setInvio(false);
    opz.suFallimento?.();
    setStato({ testo: testoErrore(e, { ...(opz.conflitto ? { conflitto: opz.conflitto } : {}), ...(opz.nonTrovata ? { nonTrovata: opz.nonTrovata } : {}) }) });
  }
  return { invio, stato, setStato, esegui, attivo };
}
