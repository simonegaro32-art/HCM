# W-CFG-002 — record di M04

Record del pacchetto. Indice di M04: [README.md](../README.md). DoR: [01_DoR_M04.md](../01_DoR_M04.md) §3 (riga W-CFG-002) e §4.3 (D8, D9).

## W-CFG-002 — piano

REQ-CFG-002 «Parametri azienda e sede» (HCM-15:404; HCM-02:1241), CA-CFG-002-01 (HCM-02:1246), TV-CFG-002 (HCM-14:493), INT-15 (HCM-02:1845), SC-03-25 (HCM-03:392). Fonti tecniche: HCM-03 §14.1 (r.337-360, registro dei parametri), HCM-07 DAT-007 e r.68-73 (`parameter_definition`, `parameter_revision`), HCM-08 API-007 (r.88-104). Permessi: PER-052 `configurazione.azienda_sedi`, PER-053 `configurazione.parametri` (D `S`, A `Dg`, O `-`), deleghe per sede (DEC-32, `permessi.DELEGA_COPRE`).

Stato del piano (`hcm-plan`): **READY** sul commit `13256a7`, baseline integra. TBD-18 non è bloccante: i valori sono provvisori (scelta consigliata D8) e modificabili; TBD-20/21/22 non toccano questo passo (D9 consigliata). Questo passo realizza **solo la parte server** (backend, migrazione, contratto OpenAPI, test, documenti). La pagina dei parametri (UI-CFG-03) è di W-CFG-004.

Scelte del titolare usate (chieste nel thread M04 ondata 2 il 2026-12-10, accettate dal titolare il 2026-12-10, registrate come DEC-63 e DEC-64; D13 come DEC-65):
- **D8 b)** valori iniziali provvisori, nel codice: margine di viaggio attivo sì, 10 % (0-50), minimo 5 min (0-30), massimo 20 min (0-60, mai sotto il minimo efficace); soglia di rientro intermedio 60 min (15-240); tolleranza ritardo 15 min (5-60); GPS non aggiornato 10 min (2-60); controllo D-1 16:00 (12:00-20:00, consolidato HCM-03); controllo pre-avvio 07:00 (05:00-10:00); preparazione del mezzo 0 min (0-60); riesame delle pendenti ogni 30 min (5-240). «Massimo urgente» escluso: TBD-01, M06.
- **D9 c)** i valori aziendali li cambia solo la Direzione (e solo se la chiave le è consentita su tutte le sedi dell'azienda); l'Amministrativo con delega di configurazione cambia solo override e reset delle sedi delegate. Deroga alla colonna «D/Dg» di `PUT T/parameters/{key}` e `POST T/sites` (HCM-08:96,102): DEC-64.

| # | Voce | Realizzazione prevista |
|---|---|---|
| 1 | Definizioni | Modulo `parametri.py`: allowlist codificata (chiave, tipo, unità, limiti ammessi, valore iniziale, ambito azienda+sede, versione). Nessuna tabella `parameter_definition` in DB: la definizione tecnica è nel codice (HCM-07 r.68 «allowlist codificata»). Nessun parametro per operatore, nessun vincolo duro o di sicurezza |
| 2 | Migrazione 0027 | `parameter_revision` (T, RLS FORCE come `site`): `tenant_id`, `site_id` NULL = valore aziendale, `parameter_key`, `definition_version`, `value` jsonb tipato, `reset_to_inherited`, `revision_no`, `actor_account_id`, `created_at` dal DB. Sola aggiunta (trigger contro UPDATE/DELETE/TRUNCATE), UNIQUE (tenant, chiave, sede NULLS NOT DISTINCT, revision_no); reset solo con `site_id` non NULL. `site.version` per l'`If-Match` di `PATCH S`. Grant minimi a `hcm_runtime` (SELECT, INSERT). Downgrade provato |
| 3 | Rotte parametri | `GET T/parameters` (definizioni, valore aziendale efficace, origine `iniziale`/`azienda`, revisioni recenti); `PUT T/parameters/{key}` (D, `If-Match` = revisione corrente); `GET S/parameters` (valore efficace e origine `iniziale`/`azienda`/`sede`); `PUT`/`DELETE S/parameters/{key}` (override e reset, D o A con delega di configurazione sulla sede). Guardia di sede e `verifica_in` nella stessa transazione della scrittura (`sedi.py`). Chiave ignota 404, valore fuori limiti o tipo errato 422, versione vecchia 409, senza `If-Match` 428 |
| 4 | Rotte sedi | `POST T/sites` (D: codice, nome, fuso, indirizzo; chi crea riceve l'ambito della nuova sede, audit); `PATCH S` (nome, fuso, indirizzo; codice immutabile; D o A con delega `configurazione.azienda_sedi` su quella sede; `If-Match`) |
| 5 | Nessuna simulazione | La modifica valida si salva e basta; nessuna proposta automatica, nessun cambio a visite confermate (SC-03-25: il controllo ordinario è di M06, residuo) |
| 6 | Audit e storico | Ogni revisione è lo storico; evento di audit con codici fissi senza valori personali, come gli altri moduli. Negazioni con motivo fisso |
| 7 | Prove | TV-CFG-002 (azienda → ereditarietà → override → reset → storico); INT-15; permessi: O 403, A senza delega 403, A con delega su sede A sì su A e no su B, A con delega mai su `T/parameters` e `POST T/sites`, deny per sede; RLS cross-tenant; sola aggiunta; concorrenza (`If-Match`); migrazione 0027 su/giù; inventari dei privilegi aggiornati in modo additivo; OpenAPI rigenerato |

Perimetro di scrittura: `backend/src/hcm_backend/` (nuovo `parametri.py`, `sedi.py`, `main.py`), `backend/src/hcm_backend/migrations/versions/0027_*`, `backend/tests/`, `backend/openapi.json`, `packages/` (tipi generati, se presenti), `docs/m04/`.

Rischi: scrittura su sede fuori ambito (guardia + `verifica_in`); A delegato che cambia valori aziendali (test negativo); revisioni concorrenti (UNIQUE + `If-Match`); NULL come jolly (vietato: `site_id NULL` solo nella tabella con ambito aziendale esplicito, HCM-07 r.73); valori retroattivi sulle visite (nessuna visita esiste ancora; M06).

## W-CFG-002 — evidenze e residui

Stato: **IN_REVIEW** (parte server). Verifica: **NOT_RUN** finché la CI non è verde. Commit sul branch `claude/project-thread-cyanpk`: `e911800` (migrazione), `191e893` (parametri, sedi, rotte, test), `02e83bc` (contratto OpenAPI e tipi).

### Come è fatto
- `parametri.py`: allowlist di 11 definizioni (chiave, tipo, unità, limiti, valore iniziale, versione) con i valori **provvisori** di D8 b) (TBD-18, DEC-63, da calibrare in M06; marcati nel codice e `provisional: true` nel contratto). «Massimo urgente» escluso. Valore efficace = override di sede, poi valore aziendale, poi iniziale. Chiavi in inglese (come i campi dell'API): `travel_buffer_enabled/percent/min_minutes/max_minutes`, `intermediate_return_threshold_minutes`, `delay_tolerance_minutes`, `gps_stale_minutes`, `plan_check_d1_time`, `plan_check_prestart_time`, `vehicle_preparation_minutes`, `pending_review_minutes`.
- Migrazione `0027_parametri_sede`: `parameter_revision` (RLS FORCE, policy unica con USING e WITH CHECK, FK composte verso `site` e `account`, UNIQUE NULLS NOT DISTINCT su azienda/chiave/sede/revisione, CHECK valore-o-reset, trigger di continuità e di sola aggiunta anche contro TRUNCATE, `created_at` dal database e non concesso al runtime, runtime solo SELECT e INSERT a colonne, nessun privilegio per manutenzione, conservazione e piattaforma) e `site.version` con trigger che la incrementa e vieta di cambiare `id` e `code`. Downgrade: rifiuta (55000, nessuna modifica) se esiste una sola revisione; senza revisioni toglie tutto. Analisi di rollback: lo storico è prova, quindi dopo l'uso reale il rollback richiede export e rimozione deliberati; i dati delle sedi non si perdono (sparisce solo `version`).
- Rotte (tutte nel contratto): `GET/PUT T/parameters[/{key}]`, `GET S/parameters`, `PUT/DELETE S/parameters/{key}`, `POST T/sites` (201), `PATCH S`. Le scritture di sede aprono la transazione nel gestore e richiamano `sedi.verifica_in` sulla stessa connessione della scrittura (il test architetturale lo verifica per ogni rotta `S`).
- Concorrenza: lock consultivo per azienda (`pg_advisory_xact_lock`) nelle scritture dei parametri, `If-Match` = numero di revisione dello stesso (chiave, ambito), 0 se non ce n'è; UNIQUE e trigger di continuità come seconda barriera.
- Margine di viaggio: il massimo efficace non scende mai sotto il minimo efficace; il controllo si fa sullo stato RISULTANTE per l'azienda (sedi senza override) e per ogni sede con almeno un override, anche sul reset. Un valore aziendale che renderebbe incoerente un override di sede già esistente è **rifiutato** con 422 e codice fisso `margine_viaggio_incoerente` (campo `value`): gli override esistenti non si toccano né si cancellano in silenzio.
- Autorizzazioni (D9 c): `PUT T/parameters/{key}` e `POST T/sites` solo la Direzione, con la chiave consentita su **tutte** le sedi dell'azienda (`attore.sedi_azienda`, deny compresi; mandato parziale = 403); `GET T/parameters` la Direzione con la chiave su almeno una sede; `GET/PUT/DELETE S/parameters` e `PATCH S` la Direzione o l'Amministrativo con la delega di configurazione su quella sede (`permessi.consentito`); l'Operatore sempre 403. Negazioni con motivo fisso (`ruolo_non_consentito`, `permesso_negato`, `versione_diversa`, ...) e audit `parametri.*` e `sede.*` con `object_code` = chiave di permesso, bersaglio = la revisione o la sede, mai valori.

### Scelte tecniche non coperte dal piano
1. **412 e non 409 per l'`If-Match` vecchio**: come tutto il resto del progetto (`account.VersioneDiversa`, 412 «Versione diversa da If-Match»); 409 resta per «nessun override da togliere» (`DELETE S` senza override) e per codice sede già usato. Se si vuole 409, è un cambio di contratto da decidere.
2. **Origini in inglese** (`initial`, `company`, `site`) come HCM-08 API-007 («provenienza company/site») e come gli altri campi dell'API, non `iniziale/azienda/sede`.
3. **`DELETE S` senza override attivo = 409** (`nessun_override`); il reset richiede un override attivo anche nel database.
4. **`GET T/parameters`** (lettura): la Direzione con la chiave consentita su almeno una sede; mostra le revisioni recenti (10) del solo valore aziendale, non quelle delle sedi (un mandato parziale non deve leggere sedi altrui). `GET S/parameters` mostra le revisioni recenti della sola sede.
5. **`POST T/sites`**: chi crea riceve l'ambito della nuova sede nella stessa transazione, senza aumentare `auth_revision` (l'ambito è riletto dal database a ogni richiesta). Dopo la revisione DEC-26 (DEC-66, PROPOSTA) lo ricevono anche le altre Direzioni con mandato su tutta l'azienda; gli altri account no (vedi «Revisione DEC-26»).
6. **Corpi**: `PATCH S` ammette `name`, `timezone`, `address` (`null` toglie l'indirizzo); `code` o campi ignoti = 422; nome e fuso non si tolgono. Nome e indirizzo normalizzati come nelle altre rotte (NFKC, niente caratteri di controllo); il fuso è validato con `zoneinfo`.
7. **Il numero di revisione è l'`ETag`** di `PUT/DELETE` dei parametri; per le sedi l'`ETag` è `site.version`. Il contratto marca `If-Match` obbligatorio e documenta l'`ETag`.
8. **Audit senza valori**: `object_code` è la chiave di permesso (convenzione del registro), la chiave del parametro si ricava dalla revisione bersaglio.

### Test modificati (in modo additivo) e perché
- `test_sede_architettura.py`: l'asserzione «l'unica rotta di sede è quella di prova» ora elenca in modo ESATTO anche le tre rotte `S` di produzione (una rotta `S` nuova va dichiarata); `difetti(app)` controlla tutte (guardia, nessuna lettura del percorso, `verifica_in` se scrivono). Non è indebolito.
- `test_tenant_percorso.py`: la dipendenza unica ammessa ora include `sessione_sede`, solo se dipende a sua volta soltanto da `sessione_tenant` e il percorso ha `{site_id}`.
- `test_wipe_remoto.py`: `CORPI_FISSI` ha il corpo valido di `sedi_crea` (il corpo generato dallo schema non passa il validatore del fuso e dava 422 prima del 403 della sessione limitata; la guardia della sessione limitata non cambia).
- `test_isolamento_inventario.py`: `parameter_revision` aggiunta alle tabelle attese (il resto dell'inventario si applica da solo: RLS, FORCE, policy, FK, privilegi di manutenzione).
- Riferimenti alla testa `0026` → `0027` in 18 file (come per la 0026).
- Nessun test RLS esistente (`tests/rls`) modificato.

### Prove eseguite (locale: PostgreSQL 16 effimero, Python 3.12 dai lock; senza RabbitMQ)
Vedi «Esiti» in fondo.

### Residui (non PASS)
| Residuo | Nota |
|---|---|
| Valori e limiti iniziali | DEC-63 (D8 confermata il 2026-12-10); calibrazione in M06. Cambiano solo nel codice, con nuova versione della definizione |
| Deroga D9 c) | La colonna «D/Dg» di HCM-08:96,102 per `PUT T/parameters` e `POST T/sites` è ristretta alla sola Direzione: DEC-64 |
| Direzioni con ambito «tutta l'azienda» | Chiuso dalla revisione DEC-26 con DEC-66 (stato **PROPOSTA**, in attesa di conferma del titolare): la nuova sede va anche alle Direzioni con mandato su tutta l'azienda. Se il titolare la rifiuta si torna al comportamento precedente (solo chi crea) |
| Versione della sede per la UI | `GET T/sites` e `/me` non espongono `version` né `address` (cambierebbe contratti esistenti: `/me` ha un test sull'insieme esatto dei campi); la UI ottiene la versione dall'`ETag` di `POST T/sites`/`PATCH S`. Serve un `GET` di dettaglio sede o un campo aggiunto: decisione per W-CFG-004 |
| Effetto sulle visite | Nessuna: SC-03-25, controllo ordinario del piano dopo la modifica, è di M06 (nessuna visita esiste ancora) |
| `DELETE` di `site` per il runtime | I privilegi predefiniti di 0005 danno ancora DELETE su `site` al runtime (fuori perimetro; nessuna rotta lo usa e le FK verso `site` lo impediscono se la sede è usata). Non modificato |
| Limite noto | Come gli altri registri di sola aggiunta: il proprietario (DDL) può disattivare i trigger |
| Revisione indipendente DEC-26 | Da eseguire (`domain-architect`) prima del merge |
| UI-CFG-03 | È di W-CFG-004 |

### Revisione DEC-26
Revisione indipendente (`domain-architect`): 5 correzioni, chiuse nel commit che segue `de5618f`.
1. **Nuova sede e Direzioni con mandato pieno** (DEC-66, **PROPOSTA**, in attesa del titolare): `sedi.crea_sede` legge, prima di inserire la sede, le Direzioni attive con ambito non revocato su tutte le sedi esistenti e, nella stessa transazione, dà loro l'ambito della nuova sede (`granted_by` = chi crea; il creatore è sempre incluso). Mandato parziale, Amministrativi, Operatori, Direzioni sospese e ambiti revocati: nulla. `auth_revision` NON avanza: è un ampliamento, come per il creatore, e l'ambito è riletto dal database a ogni richiesta (nessun ticket diventa invalido; la rivalutazione dei WebSocket usa la revisione corrente). Lock consultivo per azienda (`parametri.blocca_azienda`, lo stesso di `_scrivi`) preso PRIMA di rileggere l'attore sia in `crea_sede` sia in `imposta_azienda`: chiude il TOCTOU fra `PUT T/parameters` e una sede creata in parallelo (chi non copre più tutte le sedi non scrive il valore aziendale). Audit: `sede.crea` più un `sede.ambito_esteso` per ogni altra Direzione (bersaglio = account, sede = la nuova, nessun valore personale). Test: ambiti ricevuti e non ricevuti, `granted_by`, `auth_revision` ferma, audit, lock (il POST attende chi tiene il lock dell'azienda).
2. **WebSocket dopo `POST T/sites`**: `main.rivaluta_azienda_ws` rivaluta, dopo il commit, le connessioni di tutti gli account dell'azienda connessi a questa replica (`scope_changed` per l'ambito perso). Nota: con DEC-66 chi aveva `tenant` per mandato pieno lo conserva, quindi in condizioni normali nessuno lo perde; la rivalutazione serve alle connessioni con sottoscrizione ormai non più valida. Test con WebSocket reale: una connessione sottoscritta a `tenant` il cui mandato era stato ridotto direttamente nel DB riceve `scope_changed`; la Direzione con tutta l'azienda conserva `tenant` e sottoscrive la nuova sede.
3. **`_fuso_valido`**: validato contro `zoneinfo.available_timezones()` (calcolato una volta, `lru_cache`) meno `localtime`, `posixrules`, `Factory` (presenti in alcune installazioni, non sono fusi). Test: `posix/Europe/Rome`, `right/UTC`, `localtime`, `europe/rome`, nome con spazio: 422 su `POST T/sites` e `PATCH S`.
4. **Codice sede senza distinzione di maiuscole**: migrazione 0027, indice UNIQUE `(tenant_id, lower(code))` (`site_tenant_code_lower_key`), downgrade lo toglie. Rollback: nessuna perdita di dati. Su un database con codici che differiscono solo per le maiuscole la migrazione si ferma (fail closed). Test: `NORD-1` dopo `nord-1` = 409, un'altra azienda può usare lo stesso codice.
5. **`verifica_margine`**: per le scritture di sede controlla solo quella sede e il valore aziendale; per le scritture aziendali resta il controllo su tutte le sedi con override. Test unitario.
Test modificato in modo additivo: `test_crea_sede_assegna_l_ambito...` (prima «gli altri non ricevono la sede»; ora la Direzione con mandato pieno la riceve, le altre categorie no). Fixture `amb` con `origini_ws` per i WebSocket. `openapi.json` e `schema.d.ts`: solo la descrizione di `sedi_crea`.

## Esiti

Prove locali (PostgreSQL 16 usa e getta, senza RabbitMQ), non sostituiscono la CI:

| Prova | Esito |
|---|---|
| Dopo la revisione DEC-26 | Suite backend completa: 1515 PASS, 0 FAIL, 20 SKIPPED (broker, NOT_RUN); `tests/harness` PASS; ruff, format, mypy, `openapi --check` PASS; `schema.d.ts` rigenerato |
| Suite backend completa (HEAD `02e83bc` più i soli documenti) | 1506 PASS, 0 FAIL, 20 SKIPPED (NOT_RUN: richiedono `HCM_BROKER_URL`, gli stessi 20 di prima). Una prima esecuzione aveva 3 FAIL, corretti: un campo `company_*` nel modello (vietato da `test_tenant_ast`, rinominato `inherited_revision_no`), `test_tenant_percorso` e `test_wipe_remoto` (vedi «Test modificati») |
| Test nuovi | `test_parametri_definizioni.py` 20 PASS (senza DB), `test_parametri_api.py` 26 PASS (TV-CFG-002, INT-15, permessi, concorrenza, margine, sedi), `test_migrazione_0027.py` 7 PASS (RLS cross-tenant con il ruolo applicativo, sola aggiunta, grant, continuità, downgrade su/giù/su) |
| ruff check, ruff format --check, mypy (src e tests), `openapi --check` | PASS |
| `packages/api-types/schema.d.ts` | rigenerato con `openapi-typescript` 7.13.0; `npm run verifica-tipi` PASS |
| `tests/harness` | 118 PASS; `scripts/check_baseline.sh` OK |
| `tests/rls` | NOT_RUN (non eseguiti in locale) |
| Test con broker | NOT_RUN (nessun broker; 20 SKIPPED come prima) |
| CI | NOT_RUN finché non c'è una PR |
