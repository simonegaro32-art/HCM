import type { SQLiteDatabase } from "expo-sqlite";

import type { Ambito, Archivio, Ripristino, StatoVoce, Voce } from "./coda";

interface Riga {
  id: string;
  tenant_id: string | null;
  account_id: string | null;
  tipo: string;
  dati: string;
  creata: number;
  tentativi: number;
  prossimo_tentativo: number;
  stato: StatoVoce;
  motivo: string | null;
}

/** Archivio della coda sul DB locale cifrato: i pendenti sopravvivono a riavvii e aggiornamenti. */
export class ArchivioSqlite implements Archivio {
  constructor(private readonly db: SQLiteDatabase) {}

  async inserisci(v: Voce): Promise<void> {
    await this.db.runAsync(
      "INSERT INTO coda_sync (id, tenant_id, account_id, tipo, dati, creata, tentativi, prossimo_tentativo, stato, motivo) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
      [v.id, v.tenantId, v.accountId, v.tipo, v.dati, v.creata, v.tentativi, v.prossimoTentativo, v.stato, v.motivo],
    );
  }

  async elenca(): Promise<Voce[]> {
    const righe = await this.db.getAllAsync<Riga>("SELECT * FROM coda_sync ORDER BY rowid");
    return righe.map((r) => ({
      id: r.id,
      tenantId: r.tenant_id,
      accountId: r.account_id,
      tipo: r.tipo,
      dati: r.dati,
      creata: r.creata,
      tentativi: r.tentativi,
      prossimoTentativo: r.prossimo_tentativo,
      stato: r.stato,
      motivo: r.motivo,
    }));
  }

  async aggiorna(v: Voce): Promise<void> {
    const esito = await this.db.runAsync(
      "UPDATE coda_sync SET tentativi = ?, prossimo_tentativo = ?, stato = ?, motivo = ? WHERE id = ?",
      [v.tentativi, v.prossimoTentativo, v.stato, v.motivo, v.id],
    );
    if (esito.changes !== 1) throw new Error(`ID assente: ${v.id}`);
  }

  async aggiornaSe(v: Voce, statoAtteso: StatoVoce): Promise<boolean> {
    const esito = await this.db.runAsync(
      "UPDATE coda_sync SET tentativi = ?, prossimo_tentativo = ?, stato = ?, motivo = ? WHERE id = ? AND stato = ?",
      [v.tentativi, v.prossimoTentativo, v.stato, v.motivo, v.id, statoAtteso],
    );
    return esito.changes === 1;
  }

  async rimuovi(id: string): Promise<void> {
    await this.db.runAsync("DELETE FROM coda_sync WHERE id = ?", [id]);
  }

  async rimuoviSe(id: string, statoAtteso: StatoVoce): Promise<boolean> {
    const esito = await this.db.runAsync("DELETE FROM coda_sync WHERE id = ? AND stato = ?", [id, statoAtteso]);
    return esito.changes === 1;
  }

  async tieniConfermata(v: Voce, ricevuta: number): Promise<void> {
    await this.db.runAsync(
      "INSERT OR REPLACE INTO voce_confermata (id, tenant_id, account_id, tipo, dati, creata, stato, motivo, ricevuta) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
      [v.id, v.tenantId, v.accountId, v.tipo, v.dati, v.creata, v.stato, v.motivo, ricevuta],
    );
  }

  /** Tre passi ripetibili, senza transazione: se l'app si ferma a metà, la copia da parte c'è ancora e si ricomincia da lì. */
  async rimettiConfermate(a: Ambito, r: Ripristino): Promise<number> {
    const quali = "FROM voce_confermata WHERE tenant_id = ? AND account_id = ? AND ricevuta >= ? AND ricevuta < ?";
    const p = [a.tenantId, a.accountId, r.da, r.a];
    await this.db.runAsync(`DELETE FROM coda_sync WHERE stato = 'conflitto' AND id IN (SELECT id ${quali})`, p);
    // Numeri di riga prima di tutti gli altri: la coda parte nell'ordine in cui le cose sono state fatte.
    const esito = await this.db.runAsync(
      `INSERT INTO coda_sync (rowid, id, tenant_id, account_id, tipo, dati, creata, tentativi, prossimo_tentativo, stato, motivo)
       SELECT (SELECT COALESCE(MIN(rowid), 1) FROM coda_sync) - ROW_NUMBER() OVER (ORDER BY rowid DESC),
              id, tenant_id, account_id, tipo, dati, creata, 0, 0, stato, motivo
       ${quali} AND id NOT IN (SELECT id FROM coda_sync)`,
      p,
    );
    await this.db.runAsync(`DELETE ${quali} AND id IN (SELECT id FROM coda_sync)`, p);
    return esito.changes;
  }

  async scordaConfermate(primaDi: number): Promise<void> {
    await this.db.runAsync("DELETE FROM voce_confermata WHERE ricevuta < ?", [primaDi]);
  }
}
