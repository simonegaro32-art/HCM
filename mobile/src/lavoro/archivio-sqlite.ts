import type { SQLiteDatabase } from "expo-sqlite";

import type { Ambito } from "../sync/coda";
import type { ArchivioCopie, Copia, TipoCopia } from "./copia-pura";

/** Copia locale nel DB cifrato (tabella `copia_locale`, migrazione 6). */
export class ArchivioCopieSqlite implements ArchivioCopie {
  constructor(private readonly db: SQLiteDatabase) {}

  leggi(a: Ambito): Promise<Copia[]> {
    return this.db.getAllAsync<Copia>("SELECT tipo, chiave, dati, letta FROM copia_locale WHERE tenant_id = ? AND account_id = ?", [a.tenantId, a.accountId]);
  }

  async salva(a: Ambito, c: Copia): Promise<void> {
    await this.db.runAsync("INSERT OR REPLACE INTO copia_locale (tenant_id, account_id, tipo, chiave, dati, letta) VALUES (?, ?, ?, ?, ?, ?)", [
      a.tenantId, a.accountId, c.tipo, c.chiave, c.dati, c.letta,
    ]);
  }

  async rimuovi(a: Ambito, tipo: TipoCopia, chiave: string): Promise<void> {
    await this.db.runAsync("DELETE FROM copia_locale WHERE tenant_id = ? AND account_id = ? AND tipo = ? AND chiave = ?", [a.tenantId, a.accountId, tipo, chiave]);
  }

  async tieniSolo(a: Ambito): Promise<void> {
    await this.db.runAsync("DELETE FROM copia_locale WHERE NOT (tenant_id = ? AND account_id = ?)", [a.tenantId, a.accountId]);
  }

  async cancellaTutto(): Promise<void> {
    await this.db.runAsync("DELETE FROM copia_locale");
  }
}
