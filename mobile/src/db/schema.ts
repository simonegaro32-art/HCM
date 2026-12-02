/** Migrazioni del DB locale, in ordine. Mai modificare una voce già rilasciata. */
export const MIGRAZIONI: readonly string[] = [
  `CREATE TABLE coda_sync (
     id TEXT PRIMARY KEY NOT NULL,
     tipo TEXT NOT NULL,
     dati TEXT NOT NULL,
     creata INTEGER NOT NULL,
     tentativi INTEGER NOT NULL DEFAULT 0,
     prossimo_tentativo INTEGER NOT NULL,
     stato TEXT NOT NULL CHECK (stato IN ('in_attesa', 'conflitto')),
     motivo TEXT
   );
   CREATE INDEX coda_sync_ordine ON coda_sync (creata, id);`,
];
