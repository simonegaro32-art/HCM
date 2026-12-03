import * as SQLite from "expo-sqlite";

import { pragmaChiave } from "./chiave-pura";
import { chiaveDatabase } from "./chiave";
import { MIGRAZIONI } from "./schema";

export interface DatabaseAperto {
  readonly db: SQLite.SQLiteDatabase;
  readonly versioneCifratura: string;
}

/**
 * Apre il DB locale cifrato (SQLCipher, plugin expo-sqlite useSQLCipher).
 * Fallisce chiuso: se SQLCipher non è attivo o la chiave è sbagliata, l'app
 * non usa un DB in chiaro.
 *
 * Ogni query deve passare da questa connessione: una connessione nuova
 * (useNewConnection, withExclusiveTransactionAsync) non ha la chiave.
 */
export async function apriDatabase(nome = "hcm.db"): Promise<DatabaseAperto> {
  const db = await SQLite.openDatabaseAsync(nome);
  try {
    await db.execAsync(pragmaChiave(await chiaveDatabase()));
    const riga = await db.getFirstAsync<{ cipher_version: string }>("PRAGMA cipher_version;");
    const versioneCifratura = riga?.cipher_version ?? "";
    if (versioneCifratura === "") throw new Error("SQLCipher non attivo: DB in chiaro rifiutato");
    // Con chiave errata la prima lettura fallisce ("file is not a database").
    await db.getFirstAsync("SELECT count(*) FROM sqlite_master;");
    await db.execAsync("PRAGMA foreign_keys = ON; PRAGMA journal_mode = WAL;");
    await migra(db);
    return { db, versioneCifratura };
  } catch (errore) {
    await db.closeAsync();
    throw errore;
  }
}

async function migra(db: SQLite.SQLiteDatabase): Promise<void> {
  const riga = await db.getFirstAsync<{ user_version: number }>("PRAGMA user_version;");
  const attuale = riga?.user_version ?? 0;
  for (let versione = attuale; versione < MIGRAZIONI.length; versione += 1) {
    const sql = MIGRAZIONI[versione];
    if (sql === undefined) break;
    // Stessa connessione, già aperta con la chiave. withExclusiveTransactionAsync apre invece una
    // connessione nuova senza PRAGMA key, che su un file cifrato fallisce con "file is not a database".
    await db.withTransactionAsync(async () => {
      await db.execAsync(sql);
      await db.execAsync(`PRAGMA user_version = ${versione + 1};`);
    });
  }
}
