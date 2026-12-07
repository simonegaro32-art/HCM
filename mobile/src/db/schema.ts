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
  // Migrazione 2 (W-APP-011): la coda è legata all'account. Le voci precedenti restano con NULL:
  // cifrate e conservate, ma non appartengono a nessun account e non si leggono né si inviano.
  `ALTER TABLE coda_sync ADD COLUMN tenant_id TEXT;
   ALTER TABLE coda_sync ADD COLUMN account_id TEXT;
   CREATE INDEX coda_sync_account ON coda_sync (tenant_id, account_id, creata, id);`,
  // Migrazione 3 (W-OFF-001): marcatore dell'operazione aperta, al massimo una per account. Sopravvive al riavvio.
  `CREATE TABLE operazione_aperta (
     tenant_id TEXT NOT NULL,
     account_id TEXT NOT NULL,
     operazione_id TEXT NOT NULL,
     aperta_il_server_stimato INTEGER NOT NULL,
     aperta_con_grant_id TEXT NOT NULL,
     PRIMARY KEY (tenant_id, account_id)
   );`,
];
