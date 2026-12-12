import type { SQLiteDatabase } from "expo-sqlite";

import type { ArchivioMarchio, MarchioLocale } from "./marchio-pura";

interface Riga {
  nome: string;
  hash: string | null;
  logo_base64: string | null;
}

/** Copia locale del marchio nel DB cifrato (tabella `marchio_azienda`, una riga per azienda). */
export class ArchivioMarchioSqlite implements ArchivioMarchio {
  constructor(private readonly db: SQLiteDatabase) {}

  async leggi(tenantId: string): Promise<MarchioLocale | null> {
    const r = await this.db.getFirstAsync<Riga>("SELECT nome, hash, logo_base64 FROM marchio_azienda WHERE tenant_id = ?", [tenantId]);
    return r ? { nome: r.nome, hash: r.hash, logoBase64: r.logo_base64 } : null;
  }

  async salva(tenantId: string, m: MarchioLocale): Promise<void> {
    await this.db.runAsync(
      "INSERT INTO marchio_azienda (tenant_id, nome, hash, logo_base64, aggiornato) VALUES (?, ?, ?, ?, ?) " +
        "ON CONFLICT (tenant_id) DO UPDATE SET nome = excluded.nome, hash = excluded.hash, logo_base64 = excluded.logo_base64, aggiornato = excluded.aggiornato",
      [tenantId, m.nome, m.hash, m.logoBase64, Date.now()],
    );
  }

  async cancellaTutto(): Promise<void> {
    await this.db.runAsync("DELETE FROM marchio_azienda");
  }
}
