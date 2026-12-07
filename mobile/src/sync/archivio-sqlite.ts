import type { SQLiteDatabase } from "expo-sqlite";

import type { OperazioneAperta } from "../auth/porta-offline-pura";
import type { Ambito, Archivio, StatoVoce, Voce } from "./coda";
import type { ArchivioOperazione } from "./operazione-aperta";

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
    const righe = await this.db.getAllAsync<Riga>("SELECT * FROM coda_sync ORDER BY creata, id");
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
}

interface RigaOperazione {
  operazione_id: string;
  aperta_il_server_stimato: number;
  aperta_con_grant_id: string;
}

/** Marcatore dell'operazione aperta sul DB cifrato (migrazione 3). */
export class ArchivioOperazioneSqlite implements ArchivioOperazione {
  constructor(private readonly db: SQLiteDatabase) {}

  async leggi(a: Ambito): Promise<OperazioneAperta | null> {
    const r = await this.db.getFirstAsync<RigaOperazione>(
      "SELECT operazione_id, aperta_il_server_stimato, aperta_con_grant_id FROM operazione_aperta WHERE tenant_id = ? AND account_id = ?",
      [a.tenantId, a.accountId],
    );
    return r === null
      ? null
      : { operazioneId: r.operazione_id, apertaIlServerStimato: r.aperta_il_server_stimato, apertaConGrantId: r.aperta_con_grant_id };
  }

  async salva(a: Ambito, o: OperazioneAperta): Promise<void> {
    await this.db.runAsync(
      "INSERT OR REPLACE INTO operazione_aperta (tenant_id, account_id, operazione_id, aperta_il_server_stimato, aperta_con_grant_id) VALUES (?, ?, ?, ?, ?)",
      [a.tenantId, a.accountId, o.operazioneId, o.apertaIlServerStimato, o.apertaConGrantId],
    );
  }

  async rimuovi(a: Ambito): Promise<void> {
    await this.db.runAsync("DELETE FROM operazione_aperta WHERE tenant_id = ? AND account_id = ?", [a.tenantId, a.accountId]);
  }

  async rimuoviTutte(): Promise<void> {
    await this.db.runAsync("DELETE FROM operazione_aperta");
  }

  /** Una sola transazione SQLite: la voce e il marcatore si scrivono insieme o per niente. */
  async apriConVoce(a: Ambito, o: OperazioneAperta, voce: Voce, voci: Archivio): Promise<void> {
    await this.db.withTransactionAsync(async () => {
      await voci.inserisci(voce);
      await this.salva(a, o);
    });
  }

  async chiudiConVoce(a: Ambito, voce: Voce, voci: Archivio): Promise<void> {
    await this.db.withTransactionAsync(async () => {
      await voci.inserisci(voce);
      await this.rimuovi(a);
    });
  }
}
