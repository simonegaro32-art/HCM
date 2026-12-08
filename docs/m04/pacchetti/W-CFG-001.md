# W-CFG-001 — record di M04

Record del pacchetto. Indice di M04: [README.md](../README.md). DoR: [01_DoR_M04.md](../01_DoR_M04.md) §5 «W-CFG-001».

## W-CFG-001 — piano

REQ-CFG-001 «Attivazione delle aziende», CA-CFG-001-01 (HCM-02:1239), TV-CFG-001; HCM-04 PER-001/002/003, SEC-POL-001 e SEC-POL-020; HCM-07 r.91 e DAT-019; HCM-08 API-002. Decisioni del titolare: DEC-55 (identità GP separata), DEC-56 (eccezione nominata di provisioning), DEC-57 (credenziali della prima Direzione, PDF lato browser), DEC-58 (prima sede all'attivazione), DEC-59 (rigenerazione della credenziale), DEC-60 (M04 solo locale e CI).

**Questo passo realizza solo la parte server** (backend, migrazione, ruolo DB, contratto OpenAPI e tipi, test, documenti). L'hub (UI-GP-01, PDF delle credenziali nel browser) è il passo successivo, a cura di `frontend-mobile`.

| Voce del piano (DoR §5) | Realizzazione |
|---|---|
| 1. Migrazione e ruolo | `0025_piattaforma.py`; ruolo `hcm_platform` (provisioning: `01_ruoli.sh`, compose, `env.example`, `conftest.py`) |
| 2. Provisioning atomico | `POST /api/v1/platform/tenants` (`piattaforma.ServizioPiattaforma.crea_azienda`), una transazione, 409 uniforme, password una sola volta |
| 3. Altre rotte | `GET /api/v1/platform/tenants`, `POST /api/v1/platform/tenants/{id}/initial-credentials`, login/TOTP/rinnovo/uscita sotto `/api/v1/platform/auth/` |
| 4. Permessi | PER-001/002 nel solo modulo `piattaforma.py` (nessuna voce in `CATALOGO`); PER-003 per costruzione: la sessione del GP non carica mai un `Attore` e il ruolo DB non legge le tabelle d'azienda |
| 5. Hub | NON in questo passo (UI-GP-01) |
| 6. Prove | vedi «evidenze» |

### Come è fatto
- **Identità separata (DEC-55)**: tabelle `platform_identity`, `platform_credential` (Argon2id), `platform_totp` (segreto cifrato con lo stesso `totp.Cifratore`, dati associati diversi da ogni azienda), `platform_session` (refresh ruotato con rilevamento del riuso, sessione assoluta di 8 ore), `platform_throttle` (limiti di tentativi come il login d'azienda: 5 liberi, attese esponenziali fino a 15 minuti, 20 falliti per origine ogni 10 minuti) e `platform_audit_event` (sola aggiunta, trigger per chiunque, solo codici e UUID). Nessuna ha `tenant_id`.
- **Titoli separati**: ticket `gp1.…` con chiave derivata `ticket-piattaforma` (15 minuti), sfida `gs1.…` (5 minuti), refresh `<sessione>.<casuale>` con HMAC diversi; il verificatore d'azienda (`v1`) rifiuta il ticket del GP alla prima verifica di forma e viceversa. Il ticket vale solo se la sessione nel database è valida (non revocata, non scaduta, identità attiva, stessa revisione). Solo `Authorization: Bearer` (nessun cookie, nessuna superficie CSRF).
- **Accesso**: `POST /auth/login` (username e password) → sfida `totp_required`; `POST /auth/totp/verify` → sessione. Il TOTP è obbligatorio: un GP senza TOTP non entra. Ogni rifiuto è lo stesso 401 `credenziali_non_valide`; 429 con `Retry-After`. Codice TOTP monouso (contatore consumato in modo atomico).
- **Primo GP da riga di comando**: `python -m hcm_backend.piattaforma crea-gestore --username … --nome …` con `HCM_DATABASE_URL_MIGRATOR` (DSN del ruolo proprietario/migrator, come le altre operazioni amministrative; NON il DSN di `hcm_platform`) e `HCM_TOTP_CHIAVE` nell'ambiente. Password da getpass (due volte) o dalla prima riga di stdin; nessun argomento la accetta; non si stampa mai. Stampa l'URI `otpauth://` una sola volta; da terminale chiede un codice di conferma prima di scrivere. Senza terminale rifiuta (exit 2, nulla stampato né scritto) salvo il flag esplicito `--senza-conferma-totp`. Rifiuta se esiste già un'identità (lock consultivo).
- **Provisioning (DEC-56/57/58)**: in una transazione: `tenant` (id generato dal server), contesto RLS sull'id appena generato (`contesto.imposta`, unico punto), `site`, `account` (Direzione, `in_attesa`, `created_by` NULL), ambito (riferimento a sé stessa come `granted_by`), credenziale temporanea con INSERT a colonne su `credential`, senza `auth_cred_crea` (8 caratteri, 72 ore, cambio obbligatorio; il trigger esige hash Argon2id e `must_change`), evento di stato `attivazione_piattaforma` (attore: sé stessa, D2), evento di sicurezza dell'azienda `platform.tenant_provisioned` con `actor_kind = 'piattaforma'` e senza l'identità del GP, evento di piattaforma. Errore: rollback completo; il rifiuto si registra in una transazione a parte, senza dati. Codice duplicato (anche a meno delle maiuscole): 409 uniforme.
- **Rigenerazione (DEC-59)**: `piattaforma_rigenera_credenziale(tenant, hash, parametri, correlation id)` nel database (SECURITY DEFINER, `session_user = hcm_platform`): trova da sola la prima Direzione creata dalla piattaforma (`created_by IS NULL` ed evento di sicurezza `platform.tenant_provisioned` del GP su quell'account, scrivibile solo da `hcm_platform`), ancora `in_attesa`, senza sessioni e con `must_change`, blocca la riga dell'account (serializza col cambio password), calcola da sola l'istante e la scadenza (72 ore) e restituisce la scadenza (NULL se non rigenerabile), aggiorna la credenziale, avanza `auth_revision` e `version` dell'account e consuma le sfide aperte (la vecchia temporanea non completa più il primo accesso), scrive evento di stato e di sicurezza. Altrimenti 409 uniforme (anche per un'azienda inesistente).
- **Difesa nel database della regola «solo alla creazione» (DEC-56)**: trigger `piattaforma_solo_azienda_nuova` (`search_path` fisso) su `site`, `account`, `account_site_scope`, `credential`, `account_status_event`, `security_audit_event`: gli INSERT diretti di `hcm_platform` passano solo se la riga di `tenant` è stata creata nella stessa transazione (`xmin` E `creato_il = now()`, colonna che il GP non scrive: regge al wraparound degli xid). In un savepoint si chiude per difetto (xmin della sotto-transazione). Anche con un contesto impostato a mano il GP non aggiunge righe a un'azienda esistente. Trigger `security_audit_event_piattaforma`: gli eventi `piattaforma` li scrive solo `hcm_platform` (e solo quelli).
- **Privilegi di `hcm_platform`** (inventario esatto in `test_piattaforma_privilegi.py`): SELECT sul registro `tenant` (solo metadati), INSERT a colonne su `tenant` (due policy separate, SELECT e INSERT) e, senza alcun SELECT, su `site`, `account`, `account_site_scope`, `credential`, `account_status_event`, `security_audit_event` (solo le colonne che `crea_azienda` scrive); sulle tabelle `platform_*` solo SELECT, UPDATE a colonne di sessione, TOTP (contatore e ricifratura) e limiti, INSERT dell'audit di piattaforma; NESSUN INSERT su identità, credenziale e TOTP del GP; EXECUTE solo sulla funzione di rigenerazione (non su `auth_cred_crea`). Le colonne di `tenant` visibili sono fissate da un test. Nessun UPDATE/DELETE su dati d'azienda. `REVOKE ALL` sulle tabelle `platform_*` per runtime, manutenzione e conservazione.
- **Contratto**: sei rotte nuove, parametro di percorso neutro `{id}`, nessun campo d'azienda in nessun corpo; `backend/openapi.json` e `packages/api-types/schema.d.ts` rigenerati. Nuova variabile `HCM_DATABASE_URL_PIATTAFORMA` (DSN del ruolo `hcm_platform`; senza, le rotte rispondono 503; negli ambienti protetti la configurazione la RIFIUTA finché TBD-25 è aperto, DEC-60). Nuova variabile `HCM_DATABASE_URL_MIGRATOR` solo per la riga di comando.

### Scelte tecniche non coperte dal piano
1. **Una funzione SECURITY DEFINER nuova** (`piattaforma_rigenera_credenziale`), scelta tecnica e non decisione del titolare (DEC-59 dice solo cosa può fare il GP, non come). Il piano diceva «nessuna nuova SECURITY DEFINER», ma D5 richiede di scrivere in un'azienda esistente senza dare al GP né SELECT né UPDATE: la funzione è la via più stretta (un solo scopo, `search_path` fisso, `session_user` verificato, EXECUTE solo a `hcm_platform`). Alternativa scartata: RLS più grant a `hcm_platform` su aziende esistenti, che richiederebbe SELECT su `account` e `session` (per verificare «in attesa e mai entrato») e UPDATE su `credential`, contro PER-003. Accettata dalla revisione indipendente DEC-26, con i rilievi 1 e 9 (invalidazione delle sfide, istante calcolato nel database, regola ancorata all'evento di piattaforma), corretti sotto.
2. **Trigger `xmin`** che limita il GP alle sole aziende create nella stessa transazione: non era nel piano, rafforza DEC-56. Richiede SELECT di tabella (non a colonne) su `tenant`: il registro contiene solo metadati.
3. **Niente UPDATE di `tenant.status`** al GP: il piano lo prevedeva, ma questo W non lo usa; lo concede la 0026 di W-CFG-009 (minimo privilegio).
4. **Solo Bearer, niente cookie** per il GP: l'hub dovrà tenere ticket e refresh in memoria (alla ricarica si rifà l'accesso). Se si vuole la modalità cookie `__Host-` con CSRF come l'accesso d'azienda, è un'aggiunta.
5. **Due tabelle in più** del piano: `platform_throttle` (limiti di tentativi) e la sfida TOTP senza tabella (token firmato di 5 minuti; il codice resta monouso e limitato).
6. **`CHECK tenant_code_forma`** sul formato del codice a meno delle maiuscole (compatibile con la 0010 e col test esistente di unicità, che inserisce `Azienda-Unica` e `_SEGNAPOSTO`).
7. **Il GP scrive `platform_audit_event` anche per l'elenco** (`platform.tenant_list`): ogni azione del GP ha un evento, comprese le letture.
8. **`conftest.py`** (fixture `platform_dsn` e creazione del ruolo `hcm_platform` come per `hcm_retention`), **11 test esistenti** con la sola testa della migrazione `0024` → `0025`, e **`test_isolamento_inventario.py`**: la lista delle policy di `tenant` ammette in più `tenant_piattaforma` (riservata a `hcm_platform`, verificato altrove); le asserzioni sulle altre policy restano uguali. Nessuna guardia è stata indebolita e nessun test RLS è stato tolto.
9. `sicurezza.EventoAuditPublico.actor_kind` ammette `piattaforma` (la Direzione vede l'evento di attivazione nel proprio audit, senza identità del GP).

## W-CFG-001 — evidenze e residui

### Prove eseguite (locale: PostgreSQL 16.15 effimero senza RabbitMQ; Python 3.12 dai lock del backend)
Vedi la sezione «Esiti» in fondo.

### Residui (non PASS)
| Residuo | Nota |
|---|---|
| Hub UI-GP-01 | Passo successivo (`frontend-mobile`): accesso separato, elenco, attivazione, rigenerazione, PDF lato browser (DEC-57). Contratto e tipi sono pronti |
| L07 browser | Nessuna prova nel browser: Playwright non è registrato (D13) |
| Ruolo del GP in produzione | TBD-25: `hcm_platform` non è cablato in `pg_hba.conf` né nel servizio API di compose (come `hcm_retention`); in locale il DSN si imposta a mano con `HCM_DATABASE_URL_PIATTAFORMA` |
| L13 e UA-12 | Da fare col titolare (prova d'uso dell'attivazione di due aziende) |
| Revisione indipendente DEC-26 | Fatta sul commit 4ddcf5a; 16 rilievi corretti nel commit successivo (sezione «Revisione DEC-26: rilievi e correzioni»). Da rifare sul diff corretto prima del merge |
| Test con RabbitMQ | 20 test del repository (WebSocket fra repliche, job) sono NOT_RUN senza broker, come prima; la CI li esegue |
| Gestione del GP | Nessun cambio password, recupero, reset del TOTP né secondo GP: serve la riga di comando o un intervento sul database. Da decidere con W-CFG-009 e il piano operativo |
| Limite noto di DEC-56 | Un processo compromesso con il ruolo `hcm_platform` può creare nuove aziende con una Direzione di cui conosce la password temporanea (è lo scopo del ruolo), ma non leggere né modificare aziende esistenti e non aggiungere righe a quelle già attive (trigger). Un DBA con DDL può disattivare i trigger |
| Riuso del refresh oltre il precedente | Il riuso del refresh IMMEDIATAMENTE precedente revoca la sessione; uno più vecchio si rifiuta (401) senza revoca, perché il token non è autenticato prima del confronto (la testa è l'id di sessione) e revocare permetterebbe a chi conosce l'id di chiudere la sessione altrui. Limite accettato |
| Autore della prima Direzione | In `account_status_event.actor_account_id` e `account_site_scope.granted_by` la prima Direzione punta a sé stessa (non esiste ancora un altro account); l'autore reale, la piattaforma, si ricava dall'evento di sicurezza `piattaforma` con lo stesso correlation id |
| Orologio delle prove | La scadenza della temporanea rigenerata la calcola il database (`now()`); le prove usano un orologio finto nel 2030, quindi l'helper di prova `allinea_scadenza_temporanea` la porta a 72 ore dall'orologio finto prima di un login |
| Origine dei limiti | Il limite per origine usa l'indirizzo del peer (come l'accesso d'azienda): dietro un proxy serve la configurazione del proxy fidato (TBD-25) |

## Revisione DEC-26: rilievi e correzioni

Revisione indipendente (`domain-architect`, sola lettura) del commit 4ddcf5a. Correzioni nel commit successivo (migrazione 0025 modificata direttamente: non è ancora su `main`).

| # | Gravità | Rilievo | Correzione |
|---|---|---|---|
| 1 | Bloccante | La rigenerazione non invalidava le sfide `password_change` aperte: la vecchia temporanea poteva completare il primo accesso | La funzione avanza `auth_revision` e `version` dell'account e consuma le sfide aperte. Prova: login con la vecchia temporanea, rigenerazione, `initial-change` con la vecchia sfida: 401 (`test_la_rigenerazione_invalida_la_sfida_aperta_con_la_vecchia_temporanea`) |
| 2 | Importante | `auth_cred_crea` (definer) permetteva al GP di creare una credenziale in un'azienda esistente impostando il contesto | EXECUTE tolto a `hcm_platform`; INSERT a colonne su `credential` senza SELECT; `credential` aggiunta ai trigger «solo azienda nuova», che esige anche hash Argon2id e `must_change`. Prove: 42501 su azienda esistente, 22023 per hash o stato fuori forma, nessun EXECUTE |
| 3 | Governance | DEC-59 riportava un dettaglio implementativo; il record diceva «da rivedere» | DEC-59 riformulata; la scelta tecnica è nel record, motivata e accettata con i rilievi 1 e 9 |
| 4 | Importante | `hcm_platform` aveva INSERT su identità, credenziale e TOTP solo per la riga di comando | La riga di comando gira col ruolo proprietario/migrator (`HCM_DATABASE_URL_MIGRATOR`); tolti a `hcm_platform` tutti e tre gli INSERT (resta UPDATE di `secret_cipher`, `key_version`, contatore: il servizio ricifra il TOTP al login). Quindi nessun trigger «una sola identità» necessario per il GP (il lock consultivo e il controllo restano nella riga di comando). Prova: INSERT del GP su quelle tabelle: 42501; la riga di comando non usa il DSN del GP |
| 5 | Importante | Controllo `xmin` esposto al wraparound | Aggiunto `t.creato_il = now()` (colonna che il GP non scrive). Prova con superutente: riga con `creato_il` diverso e stessa transazione: rifiutata; con `creato_il = now()`: ammessa; la condizione è nella sorgente |
| 6 | Importante | Nessun controllo sui ruoli membri di `hcm_platform` | Migrazione rifiuta se un ruolo è membro di `hcm_platform` (`pg_auth_members.roleid`); l'inventario lo verifica; prova di rifiuto dell'upgrade |
| 7 | Importante | Colonne di `tenant` visibili al GP non fissate | Test sull'insieme esatto (`id, code, name, status, creato_il`); il grant a colonna non è fattibile perché il trigger legge `xmin` |
| 8 | Medio | Policy `tenant_piattaforma` FOR ALL | Separata in `tenant_piattaforma_lettura` (SELECT) e `tenant_piattaforma_inserimento` (INSERT) |
| 9 | Importante | Rigenerazione: istante e scadenza dal chiamante; regola ancorata al testo del motivo | Istante e scadenza (72 ore) calcolati nella funzione, che restituisce la scadenza; la regola «creata dalla piattaforma» si ancora all'evento `platform.tenant_provisioned` (`actor_kind = 'piattaforma'`, scrivibile solo da `hcm_platform`) |
| 10 | Medio | Colonne concesse in eccesso | Tolti: `reason_note`, `actor_ref`, `reason_code`, `client_kind`, `status`, `created_by`, `updated_by`, `created_at`, `updated_at` di `account` (default della tabella). Inventario esatto aggiornato |
| 11 | Medio | Funzioni trigger senza `search_path` | `SET search_path = pg_catalog, pg_temp` su `piattaforma_solo_azienda_nuova` e `security_audit_event_piattaforma` (verificato da un test) |
| 12 | Medio | CLI senza terminale stampava l'URI senza conferma | Rifiuto senza terminale, salvo `--senza-conferma-totp` |
| 13 | Medio | DSN di piattaforma ammesso negli ambienti protetti | `Settings.verifica` lo rifiuta in `staging` e `produzione` (DEC-60, TBD-25) |
| 14 | Medio | Riuso del refresh oltre il precedente | Documentato come limite accettato (vedi residui) |
| 15 | Medio | Test negativi mancanti | Trigger su azienda esistente anche per `account_site_scope`, `account_status_event`, `credential`; caso savepoint (rifiuto per difetto) |
| 16 | Basso | Autori della prima Direzione | Scritto qui e in DEC-56 |

Modifiche ai test esistenti per questi rilievi (nessuna guardia indebolita): `test_piattaforma_guardie.py` ammette `credential` tra gli INSERT iniziali e sostituisce il frammento negativo `INSERT INTO credential` con `UPDATE credential` e `INSERT INTO session` (che restano vietati); `test_piattaforma_privilegi.py` e `test_migrazione_0025.py` seguono l'inventario ridotto, le due policy e la nuova firma; i test dell'evento `piattaforma` del GP omettono `actor_ref` (non più concesso: ora è il privilegio di colonna a rifiutarlo, 42501); i test della riga di comando usano il ruolo proprietario e il flag; due prove di rigenerazione allineano la scadenza all'orologio finto (helper di prova).

### Seconda revisione DEC-26 (commit 55e5f31)

Esito: OK con correzioni, nessun bloccante. Rilievi 1-16 della prima revisione verificati chiusi.

| # | Gravità | Rilievo | Esito |
|---|---|---|---|
| R1 | Governance | Il testo di DEC-56 e DEC-59 è stato riformulato dopo la scelta del titolare | Sostanza invariata (scelte D2 e D5 consigliate); le righe lo dichiarano e la PR lo segnala al titolare |
| R2 | Minore | L'helper di prova `allinea_scadenza_temporanea` sovrascriveva senza controllare e senza filtro per account | Ora verifica che la scadenza salvata sia `now() + 72 ore` del database e aggiorna una sola credenziale. Provisioning (orologio dell'applicazione) e rigenerazione (`now()` del database) usano due fonti di tempo: coerenti con orologi allineati |
| R3 | Minore | Chi controlla il ruolo `hcm_platform` può sostituire il segreto TOTP, abbassare il contatore o inserire `platform_session` direttamente | Limite accettato: chi ha il ruolo e le chiavi del servizio è già equivalente al GP; il TOTP protegge l'accesso via API, non il ruolo DB |
| R4 | Minore | Filtro per prefisso nel test d'inventario | Esclusi i due nomi esatti |
| R5 | Minore | Il GP può scrivere una `temp_expires_at` lontana nell'azienda nuova | Limite accettato: il servizio la fissa a 72 ore (DEC-53) e chi controlla il ruolo conosce comunque la temporanea che crea; un vincolo sul DB romperebbe la doppia fonte di tempo (R2) |

## Esiti

Prove locali (PostgreSQL 16.15 usa e getta, senza RabbitMQ), non sostituiscono la CI:

| Prova | Esito |
|---|---|
| Suite backend completa (dopo la revisione DEC-26) | 1411 PASS, 20 SKIPPED (NOT_RUN: richiedono `HCM_BROKER_URL`). Una prima esecuzione ha avuto 1 FAIL in `test_isolamento_inventario.py` (elenco delle policy di `tenant`, aggiornato alle due policy separate); rieseguito: 17 PASS |
| Test harness | 118 PASS |
| `scripts/check_baseline.sh` | OK |
| Registro dipendenze | OK |
| Frontend: verifica tipi e vitest | PASS (24 test) |
| ruff check, ruff format --check, mypy, `openapi --check` | PASS |
| `tests/rls` | NOT_RUN (non eseguiti in locale) |
| Test con broker | NOT_RUN |
| Revisione indipendente DEC-26 sul diff corretto e CI | da fare |

## Hub (UI-GP-01)

Parte hub di W-CFG-001 (HCM-09 UI-GP-01; DEC-55, DEC-57, DEC-59). Nessuna nuova dipendenza npm (DEC-16): il PDF è generato a mano. Le sezioni server sopra non sono modificate.

### Scelte di progetto (hcm-design §1)
- **Chi, dove, quando**: il gestore piattaforma (GP), alla scrivania, in momenti rari (attivazione di un'azienda).
- **Azione primaria**: «Crea azienda e scarica il PDF». Dopo la risposta del server (201) compare il riquadro con la password, mai prima.
- **Dati minimi**: elenco con codice, nome, stato e data di creazione in ora di Roma; nessun conteggio e nessun dato operativo (PER-003).
- **Accesso separato**: l'area si apre con `#/piattaforma` (nessun link dall'accesso d'azienda, nessuna rotta lato server da configurare); `Radice.tsx` monta l'una o l'altra, mai insieme.

### File
| File | Ruolo |
|---|---|
| `frontend/src/Radice.tsx`, `frontend/src/main.tsx` | scelta dell'area; `main.tsx` monta `Radice` al posto di `App` |
| `frontend/src/piattaforma/api.ts` | client GP: ticket e refresh solo in memoria del modulo, `Authorization: Bearer` aggiunto solo alle rotte che lo richiedono, `credentials: omit`, rinnovo unico con un solo nuovo tentativo sul 401 |
| `frontend/src/piattaforma/pdf.ts` | generatore PDF 1.4 minimale (Helvetica, Helvetica-Bold, Courier; WinAnsi; escaping di parentesi e backslash; data in Europe/Rome), modulo puro |
| `frontend/src/piattaforma/Piattaforma.tsx`, `AccessoGp.tsx`, `AreaGp.tsx`, `RiquadroCredenziali.tsx` | accesso con TOTP, elenco, creazione, rigenerazione, riquadro delle credenziali |
| `frontend/src/stile/hub.css` | tabella, riquadro e valori (solo token di `token.css`) |
| `frontend/test/unit/pdf.test.ts`, `piattaforma.test.tsx`, `servitoreGp.ts` | prove e server finto |

### Comportamento
- Il PDF si crea nel browser subito dopo la risposta (`Blob`, link di download, URL revocato subito); nessuna chiamata di rete, nessun salvataggio in localStorage, sessionStorage o IndexedDB. La password sta solo nello stato React del riquadro e sparisce alla chiusura («Chiudi e dimentica la password»), all'uscita e allo smontaggio. Resta a schermo con avviso, e «Scarica di nuovo il PDF» funziona finché il riquadro è aperto.
- Errori: 401 (anche dopo il rinnovo) riporta all'accesso con «Sessione scaduta»; 409 sulla creazione ha un solo messaggio che non distingue tra codice azienda e nome utente; 409 sulla rigenerazione dice che la Direzione è già entrata; 422/429/503/rete hanno messaggi propri.

### Prove
| Prova | Esito |
|---|---|
| `npm run verifica-tipi` (tsc strict) | PASS |
| `npm test` (vitest, progetto unit): 50 test, di cui 26 nuovi (8 PDF, 18 area Piattaforma) | PASS |
| `npm run build` | PASS |
| Test d'integrazione contro l'API vera (`npm run test:integrazione`) | NOT_RUN (serve la prova compose) |
| L07 su browser vero (Playwright non registrato): download reale del PDF, apertura in un lettore, tastiera, contrasto | NOT_RUN |
| Verifica che il PDF si apra in lettori diversi (Acrobat, Preview, pdf.js) | NOT_RUN: provata solo la struttura (header, offset xref, `startxref`, lunghezza del flusso) |

### Residui e limiti
1. **Contratto**: `CredenzialiIniziali` (rigenerazione) non restituisce il nome utente della Direzione e l'elenco aziende non lo riporta. Per il PDF il GP lo riscrive a mano nel modulo di rigenerazione; un errore di battitura produce un PDF con un nome sbagliato. Soluzione pulita: aggiungere `username` alla risposta (modifica di contratto lato server, da decidere).
2. Il refresh token del GP vive solo in memoria: ricaricare la pagina richiede un nuovo accesso (scelta voluta, nessuna archiviazione).
3. Nessun cambio password del GP né elenco dei GP: fuori da UI-GP-01.
4. Font e palette sono i token provvisori esistenti (U5); nessun nuovo colore o misura.
5. Checklist `hcm-design` §7: elenco §2 nessuna voce usata; solo token; contrasto AA non misurato con strumento (usati i token esistenti: NOT_RUN); tastiera e focus visibile NOT_RUN (nessun browser); Android non applicabile; stati vuoto, caricamento, errore e rete progettati e provati; nessun dato non autorizzato in anteprime o errori.

Nota dell'agente principale sul limite 1 dell'hub (username assente nella risposta di rigenerazione): resta così per scelta. Restituire lo username richiederebbe al GP di leggere `account`, contro PER-003 e DEC-56; il GP lo riscrive a mano nel modulo di rigenerazione (è un valore che ha scelto lui alla creazione). Un errore di battitura produce solo un PDF con un nome sbagliato, che la Direzione segnala al GP.
