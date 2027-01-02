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
  // Migrazione 4 (W-OFF-002): nuovo stato di voce "da_verificare" (revoca con operazioni non inviate, DEC-30).
  // SQLite non modifica un CHECK: si ricostruisce la tabella copiando tutte le voci (nessuna si perde) e si
  // ricreano gli indici. Il DDL è eseguito in una transazione dal migratore.
  `CREATE TABLE coda_sync_nuova (
     id TEXT PRIMARY KEY NOT NULL,
     tipo TEXT NOT NULL,
     dati TEXT NOT NULL,
     creata INTEGER NOT NULL,
     tentativi INTEGER NOT NULL DEFAULT 0,
     prossimo_tentativo INTEGER NOT NULL,
     stato TEXT NOT NULL CHECK (stato IN ('in_attesa', 'conflitto', 'da_verificare')),
     motivo TEXT,
     tenant_id TEXT,
     account_id TEXT
   );
   INSERT INTO coda_sync_nuova (id, tipo, dati, creata, tentativi, prossimo_tentativo, stato, motivo, tenant_id, account_id)
     SELECT id, tipo, dati, creata, tentativi, prossimo_tentativo, stato, motivo, tenant_id, account_id FROM coda_sync;
   DROP TABLE coda_sync;
   ALTER TABLE coda_sync_nuova RENAME TO coda_sync;
   CREATE INDEX coda_sync_ordine ON coda_sync (creata, id);
   CREATE INDEX coda_sync_account ON coda_sync (tenant_id, account_id, creata, id);`,
  // Migrazione 5 (W-CFG-005): copia locale di nome e logo dell'azienda per l'uso offline (una riga per azienda;
  // nessun legame con l'account: è dell'azienda). Il logo è un PNG di al massimo 256 KB, in base64.
  `CREATE TABLE marchio_azienda (
     tenant_id TEXT PRIMARY KEY NOT NULL,
     nome TEXT NOT NULL,
     hash TEXT,
     logo_base64 TEXT,
     aggiornato INTEGER NOT NULL
   );`,
  // Migrazione 6 (W-APP-010): copia locale di agenda, visite e checklist, per account, con l'ora in cui sono state lette. Il
  // marcatore dell'operazione di prova non serve più: se una visita è aperta lo dicono la copia e la coda. La coda non si tocca.
  `CREATE TABLE copia_locale (
     tenant_id TEXT NOT NULL,
     account_id TEXT NOT NULL,
     tipo TEXT NOT NULL,
     chiave TEXT NOT NULL,
     dati TEXT NOT NULL,
     letta INTEGER NOT NULL,
     PRIMARY KEY (tenant_id, account_id, tipo, chiave)
   );
   DROP TABLE operazione_aperta;`,
  // Migrazione 7 (W-CHT-003): foto e file dei messaggi e degli annunci, col contenuto, dentro il DB cifrato. Quelli in uscita restano
  // finché la loro registrazione è sul telefono; quelli ricevuti si cancellano uscendo, come le altre copie.
  `CREATE TABLE file_in_uscita (
     tenant_id TEXT NOT NULL,
     account_id TEXT NOT NULL,
     id TEXT NOT NULL,
     nome TEXT NOT NULL,
     tipo TEXT NOT NULL,
     byte INTEGER NOT NULL,
     stato TEXT NOT NULL CHECK (stato IN ('nuovo', 'mandato', 'in_verifica', 'pronto', 'rifiutato')),
     codice TEXT,
     dati BLOB NOT NULL,
     PRIMARY KEY (tenant_id, account_id, id)
   );
   CREATE TABLE file_ricevuto (
     tenant_id TEXT NOT NULL,
     account_id TEXT NOT NULL,
     id TEXT NOT NULL,
     byte INTEGER NOT NULL,
     arrivato INTEGER NOT NULL,
     dati BLOB NOT NULL,
     PRIMARY KEY (tenant_id, account_id, id)
   );`,
  // Migrazione 8 (W-ARC-019, DEC-222): copia delle registrazioni già confermate, per otto giorni. Se il server torna a un'ora precedente
  // le ha dimenticate, e il telefono le rimanda. `stato`: com'era in coda quando è partita ("da_verificare" resta tale).
  `CREATE TABLE voce_confermata (
     id TEXT PRIMARY KEY NOT NULL,
     tenant_id TEXT NOT NULL,
     account_id TEXT NOT NULL,
     tipo TEXT NOT NULL,
     dati TEXT NOT NULL,
     creata INTEGER NOT NULL,
     stato TEXT NOT NULL CHECK (stato IN ('in_attesa', 'da_verificare')),
     motivo TEXT,
     ricevuta INTEGER NOT NULL
   );
   CREATE INDEX voce_confermata_ricevuta ON voce_confermata (tenant_id, account_id, ricevuta);`,
];
