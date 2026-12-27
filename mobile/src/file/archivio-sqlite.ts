import type { SQLiteDatabase } from "expo-sqlite";

import type { Ambito } from "../sync/coda";
import type { ArchivioFile, FileInUscita, FileRicevuto, StatoFile } from "./file-pura";

const MIO = "tenant_id = ? AND account_id = ?";

/** Foto e file nel DB cifrato (migrazione 7), in due tabelle: ciò che deve partire e ciò che si è ricevuto. */
export class ArchivioFileSqlite implements ArchivioFile {
  constructor(private readonly db: SQLiteDatabase) {}

  inUscita(a: Ambito): Promise<FileInUscita[]> {
    return this.db.getAllAsync<FileInUscita>(`SELECT id, nome, tipo, byte, stato, codice FROM file_in_uscita WHERE ${MIO} ORDER BY rowid`, [a.tenantId, a.accountId]);
  }

  async aggiungi(a: Ambito, f: FileInUscita, dati: Uint8Array): Promise<void> {
    await this.db.runAsync("INSERT INTO file_in_uscita (tenant_id, account_id, id, nome, tipo, byte, stato, codice, dati) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", [
      a.tenantId, a.accountId, f.id, f.nome, f.tipo, f.byte, f.stato, f.codice, dati,
    ]);
  }

  private async contenuto(tabella: "file_in_uscita" | "file_ricevuto", a: Ambito, id: string): Promise<Uint8Array | null> {
    return (await this.db.getFirstAsync<{ dati: Uint8Array }>(`SELECT dati FROM ${tabella} WHERE ${MIO} AND id = ?`, [a.tenantId, a.accountId, id]))?.dati ?? null;
  }

  contenutoInUscita(a: Ambito, id: string): Promise<Uint8Array | null> {
    return this.contenuto("file_in_uscita", a, id);
  }

  async segna(a: Ambito, id: string, stato: StatoFile, codice: string | null): Promise<void> {
    await this.db.runAsync(`UPDATE file_in_uscita SET stato = ?, codice = ? WHERE ${MIO} AND id = ?`, [stato, codice, a.tenantId, a.accountId, id]);
  }

  async togliInUscita(a: Ambito, id: string): Promise<void> {
    await this.db.runAsync(`DELETE FROM file_in_uscita WHERE ${MIO} AND id = ?`, [a.tenantId, a.accountId, id]);
  }

  ricevuti(a: Ambito): Promise<FileRicevuto[]> {
    return this.db.getAllAsync<FileRicevuto>(`SELECT id, byte, arrivato FROM file_ricevuto WHERE ${MIO}`, [a.tenantId, a.accountId]);
  }

  async ricevi(a: Ambito, f: FileRicevuto, dati: Uint8Array): Promise<void> {
    await this.db.runAsync("INSERT OR REPLACE INTO file_ricevuto (tenant_id, account_id, id, byte, arrivato, dati) VALUES (?, ?, ?, ?, ?, ?)", [a.tenantId, a.accountId, f.id, f.byte, f.arrivato, dati]);
  }

  contenutoRicevuto(a: Ambito, id: string): Promise<Uint8Array | null> {
    return this.contenuto("file_ricevuto", a, id);
  }

  async togliRicevuto(a: Ambito, id: string): Promise<void> {
    await this.db.runAsync(`DELETE FROM file_ricevuto WHERE ${MIO} AND id = ?`, [a.tenantId, a.accountId, id]);
  }

  async tieniSolo(a: Ambito): Promise<void> {
    await this.db.runAsync(`DELETE FROM file_ricevuto WHERE NOT (${MIO})`, [a.tenantId, a.accountId]);
  }

  async cancellaRicevuti(): Promise<void> {
    await this.db.runAsync("DELETE FROM file_ricevuto");
  }

  async cancellaTutto(): Promise<void> {
    await this.db.runAsync("DELETE FROM file_ricevuto");
    await this.db.runAsync("DELETE FROM file_in_uscita");
  }
}
