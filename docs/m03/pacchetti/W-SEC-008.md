# W-SEC-008 — record di M03

Record del pacchetto, spostato senza modifiche da `docs/m03/README.md` il 2026-12-07. Indice di M03: [README.md](../README.md).

## W-SEC-008 — evidenze e residui (branch `w-sec-008`)
REQ-SEC-008, CA-SEC-008-01, TV-SEC-008 (HCM-14:483), HCM-04 SEC-POL-016/017, HCM-07 DAT-017/018/019; DEC-48, DEC-49 (DEC-50, DEC-51 servono a W-HIS-002 e W-SEC-011). Migrazione 0021, modulo `backend/src/hcm_backend/conservazione.py`.

| Voce | Stato |
|---|---|
| Migrazione 0021: `retention_rule_revision` (categoria da elenco chiuso con CHECK, base in codice, evento di decorrenza, azione, durata, efficacia, versione; append-only per chiunque; il CHECK `solo_sintetiche` ammette solo regole dichiarate finte, `basis_ref` che inizia con `finta:`) e `legal_hold` (circoscritto a categoria e riferimento; lo impone e lo toglie solo la Direzione, DEC-49, verificato dal database; l'unico cambio ammesso è la revoca unica). Entrambe: `tenant_id` con FK, RLS abilitata e FORZATA, una policy con USING e WITH CHECK, `UNIQUE (tenant_id, id)`, FK composte verso `account`; il runtime ha solo SELECT | pytest PASS (`test_migrazione_0021.py`, 24 prove) |
| Ruolo `hcm_retention` (DEC-48): LOGIN, NOBYPASSRLS, nessun DDL né proprietà, nessuna appartenenza a gruppi. Privilegi: SELECT su regole e blocchi, SELECT (id) su `tenant` con policy dedicata, SELECT e DELETE su storico, evento e avviso, INSERT dell'evento di audit (stesse colonne del runtime), UPDATE solo delle sei colonne che l'anonimizzazione azzera; nessun TRUNCATE. La migrazione si rifiuta di procedere se il ruolo manca o ha attributi speciali | pytest PASS (matrice dei privilegi su tutte le tabelle) |
| Trigger di immutabilità: i file 0012 e 0015 non cambiano; la 0021 riaggancia BEFORE DELETE (storico, evento, avviso) e BEFORE UPDATE (evento) a funzioni NUOVE che ammettono l'eccezione solo se `current_user = 'hcm_retention'` e solo nella forma ammessa (avviso solo se risolto; evento solo se azzera i riferimenti senza altro cambiamento). TRUNCATE, UPDATE dello storico e UPDATE dell'avviso restano vietati a tutti | pytest PASS: proprietario, runtime e manutenzione restano esclusi |
| CA, riga 1: record scaduto con regola → cancellato (l'evento di storico insieme alla sua rettifica); riga 2: record vincolato (blocco circoscritto, avviso aperto) o recente → conservato; riga 3: record utile → anonimizzato in modo irreversibile (riferimenti NULL, nessun hash né pseudonimo, marcatura `anonimizzato`; nessun id originale in nessuna colonna) | pytest PASS con il ruolo reale (`test_conservazione_job.py`) |
| Negativi: senza regola nulla si cancella né si anonimizza; il blocco di un'azienda non vale per un'altra; il job di B non tocca A; senza contesto `hcm_retention` non vede né cancella nulla; `hcm_app` non fa DELETE/UPDATE/TRUNCATE sulle tabelle immutabili né inserisce regole o blocchi; un blocco revocato non protegge più; i record conservati non affamano i lotti (cursore) | pytest PASS |
| Audit `retention.applicata` nella stessa transazione del lotto: solo categoria, conteggi ed esito in `object_code` (`<categoria>:c<n>:a<n>:k<n>`, tutti in righe), nessun id; se l'audit fallisce (INSERT revocato in prova) la cancellazione torna indietro; un lotto che fallisce lascia un evento `negato` senza dati. Nessun dato cancellato nei log (solo categoria, conteggi, classe dell'errore) | pytest PASS |
| Rivalidazione dell'azienda in ogni lotto (DAT-017) e contesto RLS impostato dal job con `contesto.transazione`; un'azienda che fallisce non ferma le altre (`applica_tutte`) | pytest PASS |
| Up/down/up: downgrade fail closed (55000, nessuna modifica) se esiste una riga in regole o blocchi; senza righe riporta i trigger alle funzioni di 0012/0015 e toglie privilegi, policy, tabelle e funzioni; le righe di storico e audit restano. Inventario RLS reale (`test_isolamento_inventario.py`) aggiornato con le due tabelle e la policy `tenant_elenco_retention`; `tests/rls` (fixture sintetica) invariato e verde | pytest PASS |
| Infrastruttura: `infrastructure/compose/postgres/01_ruoli.sh` crea sempre il ruolo `hcm_retention` (come gli altri ruoli, con `GRANT CONNECT`) e ne imposta la password solo se `HCM_DB_RETENTION_PASSWORD` è nell'ambiente (facoltativa, come `hcm_maint`, perché lo smoke di CI non la fornisce); `compose.yaml` e `env.example` la inoltrano. Non cablati: `pg_hba.conf` e un processo dedicato del job. In test il ruolo lo crea `backend/tests/conftest.py` con password costante di prova | Modifica a infrastruttura, nessuna a workflow CI |

### Valori PROVVISORI da confermare dal titolare
| Voce | Valore |
|---|---|
| P1. Lotti | 500 eventi di storico (con le loro rettifiche) o di audit per transazione |
| P2. Frequenza | Giornaliera, fuori dal percorso critico; lo schedulatore non è ancora cablato (`python -m hcm_backend.conservazione` con `HCM_RETENTION_DATABASE_URL`) |
| P3. Storico | Si cancella un evento solo insieme alle sue rettifiche e solo quando è scaduto anche l'ultimo membro; lo storico non si anonimizza (CHECK) |
| P4. Audit | Un evento dietro un avviso aperto si conserva; con avvisi tutti risolti si cancella insieme a loro; con avvisi (anche risolti) non si anonimizza |
| P5. Ambito del blocco | Storico: id di aggregato e account attore; audit: attore, bersaglio e soggetto (non la sede) |
| P6. Decorrenza | Solo `creazione_record` (ora dell'evento); durate di prova 30 giorni, dichiarate finte |
| P7. Nessuna regola reale in produzione | Le regole esistono solo come fixture di test; una regola reale richiede una migrazione dopo la validazione legale |

### Residui (non PASS)
- **TBD-13 / TV-SEC-008: al massimo PARZIALE.** Manca la validazione legale di categorie, durate, decorrenze e basi (HCM-04:268); «regola validata» del CA resta aperto fino alla verifica legale, prima dei dati reali.
- **Aggregati statistici anonimi (SEC-POL-017, M10):** qui l'anonimizzazione è dell'evento di audit; non si ricavano statistiche prima della rimozione degli originali.
- **Altre categorie di DAT-018** (anagrafiche, allegati, GPS, sessioni, file di import, cache, indici, backup): non coperte; le categorie sono un elenco chiuso che si estende con una migrazione. Cancellazione da copie, cache, indici e backup non verificata (SEC-POL-017).
- **Rotte e archivio dei blocchi:** il runtime ha solo SELECT su `legal_hold`; le rotte arrivano con W-HIS-003. I blocchi e le regole non si cancellano (prova): i volumi di prova si svuotano solo con DDL del proprietario.
- **Anonimizzazione dell'account** (DEC-50) con W-HIS-002; **delega privacy** (DEC-51) con W-SEC-011.
- Un avviso risolto concorrentemente o aperto tra la lettura e la cancellazione fa fallire il lotto (trigger), che torna indietro: nessun dato perso.
- Crescita del registro (D8 di W-SEC-009): il job la rende governabile, ma finché non esiste una regola validata il registro cresce senza limite.
- **Anonimizzazione dell'audit, reidentificazione (DAT-018):** dopo l'anonimizzazione restano `occurred_at`, `action_code`, `object_code`, `target_type` e `attore_verificato`: incrociati con altre fonti possono ancora reidentificare (rischio residuo). Gli originali restano nel WAL e nei backup finché questi non scadono (SEC-POL-017): TBD fino a M12.
- **Volumi compose già esistenti:** `01_ruoli.sh` gira solo alla creazione del volume, quindi `hcm_retention` non nasce da solo e la 0021 si rifiuta di procedere. Prima di `alembic upgrade`, come superutente: `CREATE ROLE hcm_retention LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE; GRANT CONNECT ON DATABASE hcm TO hcm_retention;` e, se serve il login, `ALTER ROLE hcm_retention PASSWORD '<da env>'` (senza password non si collega, coerente con `01_ruoli.sh`).
- **Forma consentita nel database:** trigger AFTER DELETE per istruzione (tabella di transizione) rifiutano per `hcm_retention` la cancellazione di una rettifica senza il suo originale nella stessa istruzione e di righe di storico o audit coperte da un legal hold attivo della stessa azienda: chiude la corsa fra la lettura dei blocchi e la DELETE (prova: blocco inserito in mezzo, lotto annullato, nessun audit di successo). Il rifiuto fa fallire il lotto, non lo salta.
- **Unità di `object_code`:** c, a e k contano sempre RIGHE (per lo storico un evento con le sue rettifiche sono più righe).
- Limite DDL: un DBA con DDL o un superutente aggira ancora i trigger.
- **Identità nel database (residuo):** il database verifica il ruolo `direzione` di `authorized_by` e `lifted_by` ma non che coincidano con l'attore della sessione né che l'account sia attivo: un runtime compromesso potrebbe attribuire l'atto a un'altra Direzione. Mitigazione: solo il codice applicativo imposta l'attore dalla sessione.
- **Gara con una cancellazione in corso (residuo, READ COMMITTED):** un blocco imposto mentre la cancellazione del job è in corso e non ancora confermata non è visto dal lotto; l'API può rispondere 201 su righe già cancellate dal lotto in corso. Il blocco vale dal lotto successivo.
- Trigger `legal_hold_lifted_non_futuro` (0022): `lifted_at` oltre `clock_timestamp()` + 5 s è rifiutato (23514); provato con il ruolo runtime.
- Revisione indipendente (DEC-26): NOT_RUN (da rifare dopo queste correzioni). CI: NOT_RUN finché la PR non è aperta.
