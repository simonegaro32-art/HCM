import type { Ambito } from "./coda";
import type { OperazioneAperta } from "../auth/porta-offline-pura";

/** Marcatore dell'operazione aperta (W-OFF-001): al massimo uno per account, filtrato per (tenant, account). */
export interface ArchivioOperazione {
  leggi(ambito: Ambito): Promise<OperazioneAperta | null>;
  /** Sostituisce l'eventuale marcatore dell'account. */
  salva(ambito: Ambito, operazione: OperazioneAperta): Promise<void>;
  rimuovi(ambito: Ambito): Promise<void>;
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
}
