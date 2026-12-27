/**
 * Copia locale di ciò che serve per lavorare senza rete (W-APP-010, DEC-149): agenda da ieri ai prossimi 7 giorni, visite di quei
 * giorni e checklist di oggi. Sta nel database cifrato, divisa per account; ogni riga porta l'ora in cui è stata letta.
 */
import type { Ambito } from "../sync/coda";

/**
 * `agenda`, `visita`, `checklist`: dati letti dal server. `inviata`: registrazione confermata, finché i dati letti non la
 * comprendono. `aperta`: visita modificata aperta senza rete, da dire al server. `respinta`: registrazione respinta già vista
 * dall'operatore. `avvisi`, `profilo`, `turni`: dati letti dal server; `letto`: avviso già letto, da dire al server. `chat`: elenco
 * delle conversazioni; `chat_messaggi`: gli ultimi di una; `chat_letto`: fin dove si è letto, da dire al server. `annunci`: quelli
 * attivi della sede; `annuncio_testo`: il testo di uno; `annuncio_aperto`: quando è stato aperto, da dire al server.
 */
export type TipoCopia = "agenda" | "visita" | "checklist" | "inviata" | "aperta" | "respinta" | "avvisi" | "letto" | "profilo" | "turni" | "chat" | "chat_messaggi" | "chat_letto" | "annunci" | "annuncio_testo" | "annuncio_aperto";

export interface Copia {
  readonly tipo: TipoCopia;
  readonly chiave: string;
  readonly dati: string;
  /** Millisecondi epoch: inizio della lettura, oppure quando è arrivata la conferma. */
  readonly letta: number;
}

export interface ArchivioCopie {
  leggi(ambito: Ambito): Promise<Copia[]>;
  salva(ambito: Ambito, copia: Copia): Promise<void>;
  rimuovi(ambito: Ambito, tipo: TipoCopia, chiave: string): Promise<void>;
  /** Toglie le copie degli altri account. */
  tieniSolo(ambito: Ambito): Promise<void>;
  cancellaTutto(): Promise<void>;
}

export class ArchivioCopieMemoria implements ArchivioCopie {
  readonly righe = new Map<string, { ambito: Ambito; copia: Copia }>();
  private k = (a: Ambito, tipo: string, chiave: string) => JSON.stringify([a.tenantId, a.accountId, tipo, chiave]);
  private di = (a: Ambito, b: Ambito) => a.tenantId === b.tenantId && a.accountId === b.accountId;
  async leggi(a: Ambito) {
    return [...this.righe.values()].filter((r) => this.di(r.ambito, a)).map((r) => r.copia);
  }
  async salva(a: Ambito, copia: Copia) {
    this.righe.set(this.k(a, copia.tipo, copia.chiave), { ambito: a, copia });
  }
  async rimuovi(a: Ambito, tipo: TipoCopia, chiave: string) {
    this.righe.delete(this.k(a, tipo, chiave));
  }
  async tieniSolo(a: Ambito) {
    for (const [k, r] of this.righe) if (!this.di(r.ambito, a)) this.righe.delete(k);
  }
  async cancellaTutto() {
    this.righe.clear();
  }
}

/** Fasi in cui sul telefono non deve restare niente da leggere: fuori dall'account o in cancellazione (DEC-149). */
export const senzaCopie = (fase: string): boolean => fase === "accesso" || fase === "wipe";

/** Toglie tutto ciò che è stato letto dal server, di ogni account: agenda, visite, checklist, note, logo, file ricevuti. La coda e i
 * file che devono ancora partire non si toccano. */
export async function cancellaCopie(copie: { cancellaTutto(): Promise<void> }, marchio: { cancellaTutto(): Promise<void> }, file: { cancellaRicevuti(): Promise<void> }): Promise<void> {
  const esiti = await Promise.allSettled([copie.cancellaTutto(), marchio.cancellaTutto(), file.cancellaRicevuti()]); // una che fallisce non salva l'altra
  for (const e of esiti) if (e.status === "rejected") throw e.reason;
}
