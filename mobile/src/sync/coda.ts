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
 * - errori di rete: nuovo tentativo con attesa esponenziale limitata;
 * - ogni voce appartiene a un account (tenant_id, account_id; W-APP-011): la coda lavora
 *   solo sull'ambito dell'account autenticato, le voci altrui restano cifrate ma non si
 *   leggono, non si contano e non si inviano (anche quelle senza proprietario, precedenti
 *   alla migrazione 2).
 */

import {
  puoOperare,
  puoInviare,
  type DecisionePorta,
  type MotivoNegato,
  type OperazioneAperta,
  type TipoAzione,
  type VistaPorta,
} from "../auth/porta-offline-pura";
import type { Istanti } from "../auth/titolo-offline-pura";
import type { ArchivioOperazione } from "./operazione-aperta";

/** Account autenticato a cui la coda è legata. */
export interface Ambito {
  readonly tenantId: string;
  readonly accountId: string;
}

/**
 * "da_verificare" (W-OFF-002, DEC-30): voce non inviata di un account il cui accesso offline è stato revocato.
 * Resta sul telefono, non si invia dal trasporto ordinario e non si cancella; decide l'amministrativo.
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

export interface Archivio {
  inserisci(voce: Voce): Promise<void>;
  /** Tutte le voci, in ordine di creazione (poi per ID). */
  elenca(): Promise<Voce[]>;
  aggiorna(voce: Voce): Promise<void>;
  /** Aggiorna solo se la voce è ancora nello stato atteso (UPDATE ... WHERE id=? AND stato=?); `false` se no. */
  aggiornaSe(voce: Voce, statoAtteso: StatoVoce): Promise<boolean>;
  rimuovi(id: string): Promise<void>;
  /** Rimuove solo se la voce è ancora nello stato atteso; `false` se no (es. nel frattempo da_verificare). */
  rimuoviSe(id: string, statoAtteso: StatoVoce): Promise<boolean>;
}

export interface VoceInviata {
  readonly id: string;
  readonly tipo: string;
  readonly dati: unknown;
  readonly creata: number;
}

export type Esito =
  | { readonly id: string; readonly esito: "applicato" }
  | { readonly id: string; readonly esito: "duplicato" }
  | { readonly id: string; readonly esito: "conflitto"; readonly motivo: string }
  | { readonly id: string; readonly esito: "rifiutato"; readonly motivo: string };

export interface Trasporto {
  /** Lancia un errore se la rete o il server non rispondono. */
  invia(voci: readonly VoceInviata[]): Promise<readonly Esito[]>;
}

/**
 * Porta del lavoro offline (W-OFF-001): ogni accodamento e ogni invio passano da qui. Obbligatoria.
 * `grantId` è il grant da registrare all'apertura di un'operazione.
 */
export interface Porta {
  vista(): VistaPorta;
  istanti(): Istanti;
  /** Ora del server stimata (ms epoch) e grant corrente, per l'apertura. */
  oraServerStimata(): number | null;
  grantId(): string | null;
  /** `true` solo dopo un handshake riuscito nella stessa connessione (V4). */
  handshakeRiuscito(): boolean;
  readonly operazioni: ArchivioOperazione;
}

/** Azione negata dalla porta: nulla è stato accodato né cancellato. */
export class AzioneNegata extends Error {
  constructor(readonly motivo: MotivoNegato) {
    super(`azione negata: ${motivo}`);
  }
}

export interface Opzioni {
  readonly archivio: Archivio;
  readonly porta: Porta;
  readonly ambito: Ambito;
  readonly nuovoId: () => string;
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
  private inCorso = false;
  private giroCorrente: Promise<unknown> = Promise.resolve();
  private serie: Promise<unknown> = Promise.resolve();

  constructor(opzioni: Opzioni) {
    this.archivio = opzioni.archivio;
    this.porta = opzioni.porta;
    this.ambito = opzioni.ambito;
    this.nuovoId = opzioni.nuovoId;
    this.ora = opzioni.ora ?? Date.now;
    this.lotto = opzioni.lotto ?? 50;
    this.attesaBaseMs = opzioni.attesaBaseMs ?? 2_000;
    this.attesaMassimaMs = opzioni.attesaMassimaMs ?? 15 * 60_000;
    if (this.lotto < 1) throw new Error("lotto deve essere almeno 1");
  }

  /** Esegue le azioni della porta una alla volta (apri/chiudi/evento non si sovrappongono). */
  private inSerie<T>(lavoro: () => Promise<T>): Promise<T> {
    const r = this.serie.then(lavoro, lavoro);
    this.serie = r.catch(() => undefined);
    return r;
  }

  private async decidi(tipo: TipoAzione): Promise<{ decisione: DecisionePorta; aperta: OperazioneAperta | null }> {
    const aperta = await this.porta.operazioni.leggi(this.ambito);
    return { decisione: puoOperare(this.porta.vista(), aperta, tipo, this.porta.istanti()), aperta };
  }

  /** L'operazione aperta dell'account (marcatore locale), o `null`. */
  operazioneAperta(): Promise<OperazioneAperta | null> {
    return this.porta.operazioni.leggi(this.ambito);
  }

  /** Accoda un evento. Passa dalla porta: con titolo non valido lancia `AzioneNegata`. */
  accoda(tipo: string, dati: unknown): Promise<string> {
    return this.inSerie(async () => {
      const { decisione } = await this.decidi("evento");
      if (decisione.esito !== "consenti") throw new AzioneNegata(decisione.esito === "nega" ? decisione.motivo : "scaduto");
      return this.inserisci(tipo, dati);
    });
  }

  /** Apre l'operazione (una sola per account): accoda "operazione_apri" e salva il marcatore. */
  apriOperazione(): Promise<string> {
    return this.inSerie(async () => {
      const { decisione } = await this.decidi("apri");
      if (decisione.esito !== "consenti") throw new AzioneNegata(decisione.esito === "nega" ? decisione.motivo : "scaduto");
      const grantId = this.porta.grantId();
      const server = this.porta.oraServerStimata();
      if (grantId === null || server === null) throw new AzioneNegata("grant_mancante");
      const operazioneId = this.nuovoId();
      // Voce e marcatore in un'unica transazione: o entrambi o nessuno (niente voce orfana, niente doppia apertura).
      const voce = this.creaVoce("operazione_apri", { operazione_id: operazioneId, grant_id: grantId });
      await this.porta.operazioni.apriConVoce(
        this.ambito,
        { operazioneId, apertaIlServerStimato: server, apertaConGrantId: grantId },
        voce,
        this.archivio,
      );
      return operazioneId;
    });
  }

  /**
   * Chiude l'operazione aperta. Dopo la scadenza (solo_chiusura) il payload porta `dopo_scadenza: true`; in ogni
   * caso riporta il grant usato all'apertura. Negata: il marcatore resta (l'operazione è "da verificare").
   */
  chiudiOperazione(): Promise<string> {
    return this.inSerie(async () => {
      const { decisione, aperta } = await this.decidi("chiudi");
      // Revoca (V3): l'apertura è "da verificare", quindi l'operazione non si chiude più dal telefono, nemmeno con un nuovo titolo.
      if (aperta !== null && (await this.apertaDaVerificare(aperta))) throw new AzioneNegata("revocato");
      if (decisione.esito === "nega" || aperta === null) throw new AzioneNegata(decisione.esito === "nega" ? decisione.motivo : "nessuna_operazione");
      const dati: Record<string, unknown> = { operazione_id: aperta.operazioneId, grant_id: aperta.apertaConGrantId };
      if (decisione.esito === "solo_chiusura") dati["dopo_scadenza"] = true;
      const voce = this.creaVoce("operazione_chiudi", dati);
      await this.porta.operazioni.chiudiConVoce(this.ambito, voce, this.archivio);
      return voce.id;
    });
  }

  private async inserisci(tipo: string, dati: unknown): Promise<string> {
    const voce = this.creaVoce(tipo, dati);
    await this.archivio.inserisci(voce);
    return voce.id;
  }

  private creaVoce(tipo: string, dati: unknown): Voce {
    if (tipo.trim() === "") throw new Error("tipo obbligatorio");
    const serializzati = JSON.stringify(dati);
    if (serializzati === undefined) throw new Error("dati non serializzabili");
    const adesso = this.ora();
    return {
      id: this.nuovoId(),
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

  async pendenti(): Promise<Voce[]> {
    return (await this.proprie()).filter((v) => v.stato === "in_attesa");
  }

  /** Voci marcate alla revoca (W-OFF-002): non inviabili dal trasporto ordinario. */
  async daVerificare(): Promise<Voce[]> {
    return (await this.proprie()).filter((v) => v.stato === "da_verificare");
  }

  /** Voci non ancora arrivate al server: in attesa e da verificare (per il logout e per la Home). */
  async nonInviate(): Promise<number> {
    return (await this.proprie()).filter((v) => v.stato === "in_attesa" || v.stato === "da_verificare").length;
  }

  /** `true` se l'apertura dell'operazione aperta è tra le voci da verificare. */
  private async apertaDaVerificare(aperta: OperazioneAperta): Promise<boolean> {
    return (await this.daVerificare()).some((v) => {
      if (v.tipo !== "operazione_apri") return false;
      try {
        return (JSON.parse(v.dati) as { operazione_id?: unknown }).operazione_id === aperta.operazioneId;
      } catch {
        return false;
      }
    });
  }

  /** `true` se l'operazione aperta è bloccata dalla revoca (per la Home). */
  async operazioneDaVerificare(): Promise<boolean> {
    const aperta = await this.operazioneAperta();
    return aperta !== null && (await this.apertaDaVerificare(aperta));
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

  async conflitti(): Promise<Voce[]> {
    return (await this.proprie()).filter((v) => v.stato === "conflitto");
  }

  /** Un giro di invio. Chiamate sovrapposte non inviano due volte le stesse voci. */
  async sincronizza(trasporto: Trasporto): Promise<Resoconto> {
    // V4: nessun invio senza handshake riuscito nella stessa connessione (e senza revoca). La coda non si tocca.
    if (!puoInviare(this.porta.handshakeRiuscito(), this.porta.vista())) return { ...VUOTO, bloccato: true };
    if (this.inCorso) return VUOTO;
    this.inCorso = true;
    try {
      const g = this.giro(trasporto);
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
    await this.archivio.aggiornaSe({ ...voce, tentativi, prossimoTentativo: adesso + this.attesa(tentativi) }, "in_attesa");
  }

  private async giro(trasporto: Trasporto): Promise<Resoconto> {
    const adesso = this.ora();
    const pronte = (await this.pendenti())
      .filter((v) => v.prossimoTentativo <= adesso)
      .slice(0, this.lotto);
    if (pronte.length === 0) return VUOTO;

    let esiti: readonly Esito[];
    try {
      esiti = await trasporto.invia(
        pronte.map((v) => ({ id: v.id, tipo: v.tipo, dati: JSON.parse(v.dati) as unknown, creata: v.creata })),
      );
    } catch {
      for (const voce of pronte) await this.rinvia(voce, adesso);
      return { ...VUOTO, inviate: pronte.length, daRitentare: pronte.length, erroreRete: true, bloccato: false };
    }

    const perId = new Map<string, Esito>();
    for (const esito of esiti) perId.set(esito.id, esito);

    let confermate = 0;
    let conflitti = 0;
    let daRitentare = 0;
    for (const voce of pronte) {
      const esito = perId.get(voce.id);
      if (esito === undefined) {
        // Nessuna risposta per questa voce: è come un ACK perso, si ritenta con lo stesso ID.
        await this.rinvia(voce, adesso);
        daRitentare += 1;
      } else if (esito.esito === "applicato" || esito.esito === "duplicato") {
        // Condizionale: se nel frattempo è "da_verificare" la voce resta (la riconcilia il server, duplicato per ID).
        if (await this.archivio.rimuoviSe(voce.id, "in_attesa")) confermate += 1;
      } else {
        if (await this.archivio.aggiornaSe({ ...voce, stato: "conflitto", motivo: `${esito.esito}: ${esito.motivo}` }, "in_attesa")) {
          conflitti += 1;
        }
      }
    }
    return { inviate: pronte.length, confermate, conflitti, daRitentare, erroreRete: false, bloccato: false };
  }
}

/** Archivio in memoria, per i test e per la demo senza dispositivo. */
export class ArchivioMemoria implements Archivio {
  private readonly voci = new Map<string, Voce>();

  async inserisci(voce: Voce): Promise<void> {
    if (this.voci.has(voce.id)) throw new Error(`ID già presente: ${voce.id}`);
    this.voci.set(voce.id, voce);
  }

  async elenca(): Promise<Voce[]> {
    return [...this.voci.values()].sort((a, b) => a.creata - b.creata || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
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
}
