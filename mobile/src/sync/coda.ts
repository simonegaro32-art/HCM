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

/** Account autenticato a cui la coda è legata. */
export interface Ambito {
  readonly tenantId: string;
  readonly accountId: string;
}

export type StatoVoce = "in_attesa" | "conflitto";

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
  rimuovi(id: string): Promise<void>;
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

export interface Opzioni {
  readonly archivio: Archivio;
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
}

const VUOTO: Resoconto = { inviate: 0, confermate: 0, conflitti: 0, daRitentare: 0, erroreRete: false };

export class Coda {
  private readonly archivio: Archivio;
  private readonly ambito: Ambito;
  private readonly nuovoId: () => string;
  private readonly ora: () => number;
  private readonly lotto: number;
  private readonly attesaBaseMs: number;
  private readonly attesaMassimaMs: number;
  private inCorso = false;

  constructor(opzioni: Opzioni) {
    this.archivio = opzioni.archivio;
    this.ambito = opzioni.ambito;
    this.nuovoId = opzioni.nuovoId;
    this.ora = opzioni.ora ?? Date.now;
    this.lotto = opzioni.lotto ?? 50;
    this.attesaBaseMs = opzioni.attesaBaseMs ?? 2_000;
    this.attesaMassimaMs = opzioni.attesaMassimaMs ?? 15 * 60_000;
    if (this.lotto < 1) throw new Error("lotto deve essere almeno 1");
  }

  async accoda(tipo: string, dati: unknown): Promise<string> {
    if (tipo.trim() === "") throw new Error("tipo obbligatorio");
    const serializzati = JSON.stringify(dati);
    if (serializzati === undefined) throw new Error("dati non serializzabili");
    const adesso = this.ora();
    const voce: Voce = {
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
    await this.archivio.inserisci(voce);
    return voce.id;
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

  async conflitti(): Promise<Voce[]> {
    return (await this.proprie()).filter((v) => v.stato === "conflitto");
  }

  /** Un giro di invio. Chiamate sovrapposte non inviano due volte le stesse voci. */
  async sincronizza(trasporto: Trasporto): Promise<Resoconto> {
    if (this.inCorso) return VUOTO;
    this.inCorso = true;
    try {
      return await this.giro(trasporto);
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
    await this.archivio.aggiorna({ ...voce, tentativi, prossimoTentativo: adesso + this.attesa(tentativi) });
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
      return { ...VUOTO, inviate: pronte.length, daRitentare: pronte.length, erroreRete: true };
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
        await this.archivio.rimuovi(voce.id);
        confermate += 1;
      } else {
        await this.archivio.aggiorna({ ...voce, stato: "conflitto", motivo: `${esito.esito}: ${esito.motivo}` });
        conflitti += 1;
      }
    }
    return { inviate: pronte.length, confermate, conflitti, daRitentare, erroreRete: false };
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

  async rimuovi(id: string): Promise<void> {
    this.voci.delete(id);
  }
}
