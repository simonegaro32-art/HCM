/**
 * Coda di sincronizzazione offline (W-ARC-004, REQ-ARC-004; HCM-05 ARCH-VAL-011/024).
 *
 * Logica pura TypeScript, senza moduli nativi: l'archivio (SQLite cifrato
 * sul dispositivo, memoria nei test) e il trasporto (REST HTTPS) sono iniettati.
 *
 * Regole:
 * - ogni voce ha un ID generato sul dispositivo e lo conserva per sempre:
 *   un reinvio dopo un ACK perso riusa lo stesso ID, così il server può
 *   applicarla una sola volta ("duplicato" vale come conferma);
 * - una voce lascia la coda solo con una conferma esplicita del server;
 * - un conflitto o un rifiuto non cancella e non sovrascrive nulla: la voce
 *   resta in coda in stato "conflitto" con il motivo, per una scelta umana;
 * - le voci partono nell'ordine in cui sono state fatte: nessuna supera quella prima, anche se è in attesa di un nuovo tentativo;
 * - fa eccezione una voce che aspetta i suoi file (`pronta`, DEC-183): non parte, non viene contata come tentativo e non ferma le altre;
 * - una voce confermata resta da parte ancora otto giorni (`TENUTA_CONFERMATE_MS`): se il server viene ripristinato a un'ora precedente la
 *   dimentica, e il telefono la rimanda con lo stesso id (DEC-222). Chi l'aveva ancora risponde "duplicato";
 * - errori di rete: nuovo tentativo con attesa esponenziale limitata, che chi chiama può saltare quando il server è tornato;
 * - ogni voce appartiene a un account (tenant_id, account_id; W-APP-011): la coda lavora
 *   solo sull'ambito dell'account autenticato, le voci altrui restano cifrate ma non si
 *   leggono, non si contano e non si inviano (anche quelle senza proprietario, precedenti
 *   alla migrazione 2).
 */

import {
  puoOperare,
  puoInviare,
  type MotivoNegato,
  type VistaPorta,
} from "../auth/porta-offline-pura";
import type { Istanti } from "../auth/titolo-offline-pura";

/** Account autenticato a cui la coda è legata. */
export interface Ambito {
  readonly tenantId: string;
  readonly accountId: string;
}

/**
 * "da_verificare" (W-OFF-002, DEC-30): voce non inviata di un account il cui accesso offline è stato revocato.
 * Resta sul telefono e non si cancella. Parte solo dopo un nuovo accesso, con un titolo valido, e segnata: il server non la applica
 * mai, la consegna all'ufficio che decide (DEC-44, DEC-150).
 */
export type StatoVoce = "in_attesa" | "conflitto" | "da_verificare";

/** Motivo registrato sulle voci marcate alla revoca. */
export const MOTIVO_REVOCA = "accesso revocato: da verificare dall'amministrativo";

export interface Voce {
  readonly id: string;
  /** Proprietario della voce; `null` solo per le voci create prima della migrazione 2. */
  readonly tenantId: string | null;
  readonly accountId: string | null;
  readonly tipo: string;
  /** Contenuto serializzato in JSON. */
  readonly dati: string;
  /** Millisecondi epoch di creazione sul dispositivo. */
  readonly creata: number;
  readonly tentativi: number;
  /** Millisecondi epoch prima dei quali non si ritenta. */
  readonly prossimoTentativo: number;
  readonly stato: StatoVoce;
  readonly motivo: string | null;
}

/** Per quanto il telefono sa ancora rimandare ciò che il server aveva confermato: otto giorni, per un ripristino fino a una settimana indietro. */
export const TENUTA_CONFERMATE_MS = 8 * 24 * 3_600_000;
/**
 * Pulizia all'apertura, prima di sapere dal server se c'è stato un ripristino: toglie solo ciò che non servirebbe comunque, perché il server
 * ne parla per 30 giorni. Quella degli otto giorni si fa dopo un invio, quindi quando il telefono lo sa già.
 */
export const TENUTA_MASSIMA_MS = TENUTA_CONFERMATE_MS + 30 * 24 * 3_600_000;

/** Il server è tornato indietro: ciò che aveva ricevuto fra i due istanti (ora del server) può non averlo più. */
export interface Ripristino {
  readonly da: number;
  readonly a: number;
}

export interface Archivio {
  inserisci(voce: Voce): Promise<void>;
  /** Tutte le voci, nell'ordine in cui sono state inserite: l'orologio del telefono può tornare indietro. */
  elenca(): Promise<Voce[]>;
  aggiorna(voce: Voce): Promise<void>;
  /** Aggiorna solo se la voce è ancora nello stato atteso (UPDATE ... WHERE id=? AND stato=?); `false` se no. */
  aggiornaSe(voce: Voce, statoAtteso: StatoVoce): Promise<boolean>;
  rimuovi(id: string): Promise<void>;
  /** Rimuove solo se la voce è ancora nello stato atteso; `false` se no (es. nel frattempo da_verificare). */
  rimuoviSe(id: string, statoAtteso: StatoVoce): Promise<boolean>;
  /** Il server ha questa voce da `ricevuta` (ora sua): se ne tiene una copia da parte, com'è adesso in coda. */
  tieniConfermata(voce: Voce, ricevuta: number): Promise<void>;
  /** Le confermate dell'account in quell'intervallo tornano in coda, prima delle altre e nel loro ordine. Ritorna quante. */
  rimettiConfermate(ambito: Ambito, r: Ripristino): Promise<number>;
  /** Cancella le copie ricevute dal server prima di quell'istante, di ogni account. */
  scordaConfermate(primaDi: number): Promise<void>;
}

export interface VoceInviata {
  readonly id: string;
  readonly tipo: string;
  readonly dati: unknown;
  readonly creata: number;
  /** Rimasta sul telefono a una revoca o cancellazione: decide l'ufficio. */
  readonly daVerificare: boolean;
}

export type Esito =
  /** `ricevuta`: quando il server l'ha ricevuta, ora sua. */
  | { readonly id: string; readonly esito: "applicato"; readonly ricevuta?: number }
  | { readonly id: string; readonly esito: "duplicato"; readonly ricevuta?: number }
  | { readonly id: string; readonly esito: "conflitto"; readonly motivo: string; readonly ricevuta?: number }
  | { readonly id: string; readonly esito: "rifiutato"; readonly motivo: string }
  /** Il server non può ancora applicarla: si ritenta con lo stesso id. */
  | { readonly id: string; readonly esito: "attesa"; readonly motivo: string };

export interface Trasporto {
  /** Lancia un errore se la rete o il server non rispondono. */
  invia(voci: readonly VoceInviata[]): Promise<readonly Esito[]>;
}

/**
 * Porta del lavoro offline (W-OFF-001): ogni accodamento e ogni invio passano da qui. Obbligatoria.
 */
export interface Porta {
  vista(): VistaPorta;
  istanti(): Istanti;
  /** `true` solo dopo un handshake riuscito nella stessa connessione (V4). */
  handshakeRiuscito(): boolean;
}

/** Azione negata dalla porta: nulla è stato accodato né cancellato. */
export class AzioneNegata extends Error {
  constructor(readonly motivo: MotivoNegato) {
    super(`azione negata: ${motivo}`);
  }
}

/** La visita a cui la voce si riferisce, e se ci si è già arrivati (una visita aperta si termina anche dopo la scadenza). */
export interface SuVisita {
  readonly id: string;
  readonly aperta: boolean;
}

export interface Opzioni {
  readonly archivio: Archivio;
  readonly porta: Porta;
  readonly ambito: Ambito;
  readonly nuovoId: () => string;
  /** Chiamata PRIMA di togliere dalla coda una voce confermata. Se fallisce la voce resta: il reinvio è un duplicato. */
  readonly suConferma?: (voce: Voce) => Promise<void>;
  /** `false`: la voce aspetta qualcosa che deve arrivare prima al server (i suoi file). Non si chiede per quelle da verificare. */
  readonly pronta?: (voce: Voce) => boolean;
  readonly ora?: () => number;
  readonly lotto?: number;
  readonly attesaBaseMs?: number;
  readonly attesaMassimaMs?: number;
}

export interface Resoconto {
  readonly inviate: number;
  readonly confermate: number;
  readonly conflitti: number;
  readonly daRitentare: number;
  readonly erroreRete: boolean;
  /** `true`: nessun invio perché manca un handshake riuscito (V4); la coda è intatta. */
  readonly bloccato: boolean;
  /** Che cosa è andato storto, se l'invio o la scrittura sul telefono non sono riusciti: chi chiama lo segnala. */
  readonly errore?: unknown;
}

const VUOTO: Resoconto = { inviate: 0, confermate: 0, conflitti: 0, daRitentare: 0, erroreRete: false, bloccato: false };

export class Coda {
  private readonly archivio: Archivio;
  private readonly ambito: Ambito;
  private readonly nuovoId: () => string;
  private readonly ora: () => number;
  private readonly lotto: number;
  private readonly attesaBaseMs: number;
  private readonly attesaMassimaMs: number;
  private readonly porta: Porta;
  private readonly suConferma: (voce: Voce) => Promise<void>;
  private readonly pronta: (voce: Voce) => boolean;
  private inCorso = false;
  private giroCorrente: Promise<unknown> = Promise.resolve();
  private serie: Promise<unknown> = Promise.resolve();

  constructor(opzioni: Opzioni) {
    this.archivio = opzioni.archivio;
    this.porta = opzioni.porta;
    this.ambito = opzioni.ambito;
    this.nuovoId = opzioni.nuovoId;
    this.suConferma = opzioni.suConferma ?? (async () => undefined);
    this.pronta = opzioni.pronta ?? (() => true);
    this.ora = opzioni.ora ?? Date.now;
    this.lotto = opzioni.lotto ?? 50;
    this.attesaBaseMs = opzioni.attesaBaseMs ?? 2_000;
    this.attesaMassimaMs = opzioni.attesaMassimaMs ?? 15 * 60_000;
    if (this.lotto < 1) throw new Error("lotto deve essere almeno 1");
  }

  /** Esegue le scritture una alla volta. */
  private inSerie<T>(lavoro: () => Promise<T>): Promise<T> {
    const r = this.serie.then(lavoro, lavoro);
    this.serie = r.catch(() => undefined);
    return r;
  }

  /**
   * Accoda una registrazione. Passa dalla porta: se non è consentita lancia `AzioneNegata` e non scrive nulla.
   * `dati` può essere una funzione: riceve l'id della voce, quando la registrazione parla di sé stessa.
   * Revoca (V3): una visita con registrazioni "da verificare" non si continua dal telefono, nemmeno con un nuovo titolo.
   */
  accoda(tipo: string, dati: unknown, visita?: SuVisita): Promise<string> {
    return this.inSerie(async () => {
      const decisione = puoOperare(this.porta.vista(), visita?.aperta === true ? "aperta" : "nuova", this.porta.istanti());
      if (decisione.esito === "nega") throw new AzioneNegata(decisione.motivo);
      if (visita !== undefined && (await this.daVerificare()).some((v) => bersaglio(v) === visita.id)) throw new AzioneNegata("revocato");
      const voce = this.creaVoce(tipo, dati);
      await this.archivio.inserisci(voce);
      return voce.id;
    });
  }

  /** Toglie dal telefono una voce respinta dal server, dopo che l'operatore l'ha letta. Le altre non si toccano. */
  scarta(id: string): Promise<boolean> {
    return this.inSerie(async () => (await this.conflitti()).some((v) => v.id === id) && (await this.archivio.rimuoviSe(id, "conflitto")));
  }

  /** Una voce che non potrà mai partire (un suo file non è ammesso): si mette da parte e l'operatore la vede. `false`: non era in attesa. */
  respingi(id: string, codice: string): Promise<boolean> {
    return this.inSerie(async () => {
      await this.giroCorrente; // se sta partendo adesso, decide la sede
      const voce = (await this.pendenti()).find((v) => v.id === id);
      return voce !== undefined && (await this.archivio.aggiornaSe({ ...voce, stato: "conflitto", motivo: `rifiutato: ${codice}` }, "in_attesa"));
    });
  }

  private creaVoce(tipo: string, dati: unknown): Voce {
    if (tipo.trim() === "") throw new Error("tipo obbligatorio");
    const id = this.nuovoId();
    const serializzati = JSON.stringify(typeof dati === "function" ? (dati as (id: string) => unknown)(id) : dati);
    if (serializzati === undefined) throw new Error("dati non serializzabili");
    const adesso = this.ora();
    return {
      id,
      tenantId: this.ambito.tenantId,
      accountId: this.ambito.accountId,
      tipo,
      dati: serializzati,
      creata: adesso,
      tentativi: 0,
      prossimoTentativo: adesso,
      stato: "in_attesa",
      motivo: null,
    };
  }

  /** Voci dell'account autenticato: l'unica porta di lettura verso l'interfaccia e il trasporto. */
  private async proprie(): Promise<Voce[]> {
    return (await this.archivio.elenca()).filter(
      (v) => v.tenantId === this.ambito.tenantId && v.accountId === this.ambito.accountId,
    );
  }

  async trova(id: string): Promise<Voce | undefined> {
    return (await this.proprie()).find((v) => v.id === id);
  }

  async pendenti(): Promise<Voce[]> {
    return (await this.proprie()).filter((v) => v.stato === "in_attesa");
  }

  /** Quelle che adesso possono partire, nell'ordine in cui sono state fatte. */
  async daInviare(): Promise<Voce[]> {
    const conTitolo = this.porta.vista().stato === "valido";
    return (await this.proprie()).filter((v) => v.stato === "in_attesa" || (conTitolo && v.stato === "da_verificare"));
  }

  /** Voci marcate alla revoca (W-OFF-002): partono solo dopo un nuovo accesso, e decide l'ufficio. */
  async daVerificare(): Promise<Voce[]> {
    return (await this.proprie()).filter((v) => v.stato === "da_verificare");
  }

  /** Voci non ancora arrivate al server: in attesa e da verificare (per il logout e per la Home). */
  async nonInviate(): Promise<number> {
    return (await this.proprie()).filter((v) => v.stato === "in_attesa" || v.stato === "da_verificare").length;
  }

  /**
   * Revoca certa (`device_revoked`, regola A; DEC-30): le voci in attesa dell'account diventano "da_verificare".
   * Nessuna si cancella né si invia; le voci di altri account e i conflitti non si toccano. Idempotente. Ritorna
   * quante ne ha marcate. Per le altre revoche (401, 403, titolo presentato revocato) il telefono NON marca: la
   * classificazione la farà il server alla ricezione (M06, canale V6). Scrittura condizionale su "in_attesa".
   */
  async marcaDaVerificare(): Promise<number> {
    return this.inSerie(async () => {
      // Un giro già partito prima della revoca finisce prima: i suoi aggiornamenti non devono ripristinare "in_attesa".
      await this.giroCorrente;
      const voci = await this.pendenti();
      let marcate = 0;
      for (const v of voci) {
        if (await this.archivio.aggiornaSe({ ...v, stato: "da_verificare", motivo: MOTIVO_REVOCA }, "in_attesa")) marcate += 1;
      }
      return marcate;
    });
  }

  /** Dopo un ripristino del server (DEC-222): le voci che può aver dimenticato tornano in coda. Ripetibile. */
  async riprendi(r: Ripristino): Promise<number> {
    return this.inSerie(async () => {
      await this.giroCorrente;
      return this.archivio.rimettiConfermate(this.ambito, r);
    });
  }

  async conflitti(): Promise<Voce[]> {
    return (await this.proprie()).filter((v) => v.stato === "conflitto");
  }

  /**
   * Un giro di invio. Chiamate sovrapposte non inviano due volte le stesse voci. `subito`: salta l'attesa dopo un errore (il
   * server ha appena risposto, o lo chiede l'operatore).
   */
  async sincronizza(trasporto: Trasporto, opzioni: { readonly subito?: boolean } = {}): Promise<Resoconto> {
    // V4: nessun invio senza handshake riuscito nella stessa connessione (e senza revoca). La coda non si tocca.
    if (!puoInviare(this.porta.handshakeRiuscito(), this.porta.vista())) return { ...VUOTO, bloccato: true };
    if (this.inCorso) return VUOTO;
    this.inCorso = true;
    try {
      const g = this.giro(trasporto, opzioni.subito === true);
      this.giroCorrente = g.catch(() => undefined);
      return await g;
    } finally {
      this.inCorso = false;
    }
  }

  private attesa(tentativi: number): number {
    const esponente = Math.min(tentativi - 1, 30);
    return Math.min(this.attesaBaseMs * 2 ** esponente, this.attesaMassimaMs);
  }

  private async rinvia(voce: Voce, adesso: number): Promise<void> {
    const tentativi = voce.tentativi + 1;
    // Condizionale: una voce marcata nel frattempo "da_verificare" non torna "in_attesa".
    await this.archivio.aggiornaSe({ ...voce, tentativi, prossimoTentativo: adesso + this.attesa(tentativi) }, voce.stato);
  }

  private async giro(trasporto: Trasporto, subito: boolean): Promise<Resoconto> {
    const adesso = this.ora();
    const attesa = (await this.daInviare()).filter((v) => v.stato === "da_verificare" || this.pronta(v));
    // Si ferma alla prima non pronta: un inizio non deve partire prima dell'arrivo che lo precede.
    const ferma = subito ? -1 : attesa.findIndex((v) => v.prossimoTentativo > adesso);
    const candidate = attesa.slice(0, ferma < 0 ? this.lotto : Math.min(ferma, this.lotto));
    const pronte: Voce[] = [];
    const contenuti = new Map<string, unknown>();
    let illeggibili = 0;
    for (const v of candidate) {
      try {
        contenuti.set(v.id, JSON.parse(v.dati));
        pronte.push(v);
      } catch {
        // Una voce rovinata non ferma le altre: si mette da parte e l'operatore la vede.
        if (await this.archivio.aggiornaSe({ ...v, stato: "conflitto", motivo: "rifiutato: comando_non_valido" }, v.stato)) illeggibili += 1;
      }
    }
    if (pronte.length === 0) return { ...VUOTO, conflitti: illeggibili };

    let esiti: readonly Esito[];
    try {
      esiti = await trasporto.invia(
        pronte.map((v) => ({ id: v.id, tipo: v.tipo, dati: contenuti.get(v.id), creata: v.creata, daVerificare: v.stato === "da_verificare" })),
      );
    } catch (errore) {
      for (const voce of pronte) await this.rinvia(voce, adesso);
      return { ...VUOTO, inviate: pronte.length, conflitti: illeggibili, daRitentare: pronte.length, erroreRete: true, errore };
    }

    const perId = new Map<string, Esito>();
    for (const esito of esiti) perId.set(esito.id, esito);

    let confermate = 0;
    let conflitti = illeggibili;
    let daRitentare = 0;
    let errore: unknown;
    for (const voce of pronte) {
      const esito = perId.get(voce.id);
      if (esito === undefined || esito.esito === "attesa") {
        // Nessuna risposta per questa voce: è come un ACK perso, si ritenta con lo stesso ID.
        await this.rinvia(voce, adesso);
        daRitentare += 1;
      } else if (esito.esito === "applicato" || esito.esito === "duplicato") {
        try {
          await this.suConferma(voce);
          await this.archivio.tieniConfermata(voce, esito.ricevuta ?? adesso);
        } catch (e) {
          errore = e;
          await this.rinvia(voce, adesso);
          daRitentare += 1;
          continue;
        }
        // Condizionale: se nel frattempo è "da_verificare" la voce resta (la riconcilia il server, duplicato per ID).
        if (await this.archivio.rimuoviSe(voce.id, voce.stato)) confermate += 1;
      } else {
        // Un conflitto il server lo conserva per l'ufficio: dopo un ripristino va rimandato anche quello.
        if (esito.esito === "conflitto") {
          try {
            await this.archivio.tieniConfermata(voce, esito.ricevuta ?? adesso);
          } catch (e) {
            errore = e; // la voce resta comunque sul telefono, con il suo motivo
          }
        }
        if (await this.archivio.aggiornaSe({ ...voce, stato: "conflitto", motivo: `${esito.esito}: ${esito.motivo}` }, voce.stato)) {
          conflitti += 1;
        }
      }
    }
    if (confermate > 0) await this.archivio.scordaConfermate(adesso - TENUTA_CONFERMATE_MS).catch((e: unknown) => { errore = e; });
    return { inviate: pronte.length, confermate, conflitti, daRitentare, erroreRete: false, bloccato: false, ...(errore !== undefined ? { errore } : {}) };
  }
}

/** La visita (o la checklist) a cui si riferisce la voce, `null` se non si legge. */
export function bersaglio(voce: Voce): string | null {
  try {
    const id = (JSON.parse(voce.dati) as { target_id?: unknown } | null)?.target_id;
    return typeof id === "string" ? id : null;
  } catch {
    return null;
  }
}

/** Archivio in memoria, per i test e per la demo senza dispositivo. */
export class ArchivioMemoria implements Archivio {
  private voci = new Map<string, Voce>();
  readonly confermate = new Map<string, { readonly voce: Voce; readonly ricevuta: number }>();

  async inserisci(voce: Voce): Promise<void> {
    if (this.voci.has(voce.id)) throw new Error(`ID già presente: ${voce.id}`);
    this.voci.set(voce.id, voce);
  }

  async elenca(): Promise<Voce[]> {
    return [...this.voci.values()];
  }

  async aggiorna(voce: Voce): Promise<void> {
    if (!this.voci.has(voce.id)) throw new Error(`ID assente: ${voce.id}`);
    this.voci.set(voce.id, voce);
  }

  async aggiornaSe(voce: Voce, statoAtteso: StatoVoce): Promise<boolean> {
    if (this.voci.get(voce.id)?.stato !== statoAtteso) return false;
    this.voci.set(voce.id, voce);
    return true;
  }

  async rimuovi(id: string): Promise<void> {
    this.voci.delete(id);
  }

  async rimuoviSe(id: string, statoAtteso: StatoVoce): Promise<boolean> {
    if (this.voci.get(id)?.stato !== statoAtteso) return false;
    this.voci.delete(id);
    return true;
  }

  async tieniConfermata(voce: Voce, ricevuta: number): Promise<void> {
    this.confermate.delete(voce.id);
    this.confermate.set(voce.id, { voce, ricevuta });
  }

  async rimettiConfermate(ambito: Ambito, r: Ripristino): Promise<number> {
    const tornano = [...this.confermate.values()].filter(
      ({ voce: v, ricevuta }) => v.tenantId === ambito.tenantId && v.accountId === ambito.accountId && ricevuta >= r.da && ricevuta < r.a,
    );
    const nuove = tornano.filter(({ voce: v }) => (this.voci.get(v.id)?.stato ?? "conflitto") === "conflitto").map(({ voce }) => daCapo(voce));
    for (const { voce } of tornano) this.confermate.delete(voce.id);
    for (const v of nuove) this.voci.delete(v.id);
    this.voci = new Map([...nuove.map((v) => [v.id, v] as const), ...this.voci]);
    return nuove.length;
  }

  async scordaConfermate(primaDi: number): Promise<void> {
    for (const [id, c] of this.confermate) if (c.ricevuta < primaDi) this.confermate.delete(id);
  }
}

const daCapo = (v: Voce): Voce => ({ ...v, tentativi: 0, prossimoTentativo: 0 });
