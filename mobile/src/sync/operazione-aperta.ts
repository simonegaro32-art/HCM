import type { Ambito, Archivio, Voce } from "./coda";
import type { OperazioneAperta } from "../auth/porta-offline-pura";

/** Marcatore dell'operazione aperta (W-OFF-001): al massimo uno per account, filtrato per (tenant, account). */
export interface ArchivioOperazione {
  leggi(ambito: Ambito): Promise<OperazioneAperta | null>;
  /** Sostituisce l'eventuale marcatore dell'account. */
  salva(ambito: Ambito, operazione: OperazioneAperta): Promise<void>;
  rimuovi(ambito: Ambito): Promise<void>;
  /** Cancellazione remota (DEC-44): toglie i marcatori di tutti gli account. Idempotente. */
  rimuoviTutte(): Promise<void>;
  /** Atomico: inserisce la voce nella coda e salva il marcatore; se uno dei due fallisce non resta nessuno dei due. */
  apriConVoce(ambito: Ambito, operazione: OperazioneAperta, voce: Voce, voci: Archivio): Promise<void>;
  /** Atomico: inserisce la voce nella coda e rimuove il marcatore; se uno dei due fallisce non cambia nulla. */
  chiudiConVoce(ambito: Ambito, voce: Voce, voci: Archivio): Promise<void>;
}

/** Archivio in memoria, per i test. */
export class ArchivioOperazioneMemoria implements ArchivioOperazione {
  private readonly righe = new Map<string, OperazioneAperta>();
  private chiave(a: Ambito): string {
    return JSON.stringify([a.tenantId, a.accountId]);
  }
  async leggi(a: Ambito): Promise<OperazioneAperta | null> {
    return this.righe.get(this.chiave(a)) ?? null;
  }
  async salva(a: Ambito, o: OperazioneAperta): Promise<void> {
    this.righe.set(this.chiave(a), o);
  }
  async rimuovi(a: Ambito): Promise<void> {
    this.righe.delete(this.chiave(a));
  }
  async rimuoviTutte(): Promise<void> {
    this.righe.clear();
  }
  // Simula la transazione: se il secondo passo fallisce, il primo si annulla.
  async apriConVoce(a: Ambito, o: OperazioneAperta, voce: Voce, voci: Archivio): Promise<void> {
    await voci.inserisci(voce);
    try {
      await this.salva(a, o);
    } catch (e) {
      await voci.rimuovi(voce.id);
      throw e;
    }
  }
  async chiudiConVoce(a: Ambito, voce: Voce, voci: Archivio): Promise<void> {
    await voci.inserisci(voce);
    try {
      await this.rimuovi(a);
    } catch (e) {
      await voci.rimuovi(voce.id);
      throw e;
    }
  }
}
