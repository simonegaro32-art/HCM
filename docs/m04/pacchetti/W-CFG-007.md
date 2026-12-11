# W-CFG-007 — record di M04

Record del pacchetto. Indice di M04: [README.md](../README.md). DoR: [01_DoR_M04.md](../01_DoR_M04.md) §3 (riga W-CFG-007) e §4.3 (D10).

## W-CFG-007 — piano

REQ-CFG-007 «Cataloghi qualifiche e risorse» (HCM-15:409; HCM-02:1276), CA-CFG-007-01 (HCM-02:1281), TV-CFG-007 (HCM-14:498), BR-CFG-004 (HCM-03:333). Fonti tecniche: HCM-07 DAT-007 r.62-67 (`qualification`, `equipment_type`, `service_catalog`, `service_revision`, `service_role_requirement`, `service_equipment_requirement`), HCM-08 API-007 r.105-108, HCM-09 UI-CFG-04 (r.286). Permesso: PER-054 `configurazione.cataloghi` (D=S, A=Dg).

Stato del piano (`hcm-plan`): **READY** sul commit `9eb3760`, baseline integra. TBD-21 (elenco iniziale) non blocca il server: con D10 il catalogo di una nuova azienda parte **vuoto**; la bozza d'esempio, se scelta, vive solo nell'hub. TBD-18/20/22 non toccano questo pacchetto. Revisione indipendente DEC-26 (migrazione, RLS, permessi, audit).

Scelte applicate:
- **Scrittura** (DEC-67, al posto della proposta iniziale «solo Direzione»): Direzione o Amministrativo con delega di configurazione, con la chiave `configurazione.cataloghi` consentita su **tutte** le sedi dell'azienda: il catalogo è comune alle sedi (HCM-02:1279), quindi è un oggetto di livello azienda e vale D9 c) / DEC-64. Deroga alla colonna «D/Dg» di HCM-08:106-108 come per `PUT T/parameters`: da registrare come estensione di DEC-64.
- **Lettura**: Direzione e Amministrativo con ambito su almeno una sede dell'azienda (HCM-08:105 «solo lettura operativa per A senza delega»). Operatore: 403.
- **Codice immutabile**, ID stabile; rinomina, disattiva e riattiva con `If-Match` = versione; nessuna cancellazione.
- **Prestazioni a revisioni**: ogni cambio di durata, ruoli o dotazioni crea una nuova `service_revision` immutabile e la rende corrente; le revisioni vecchie restano (nessuna modifica retroattiva).
- **Nessuna nuova assegnazione incompatibile**: una nuova revisione non può richiedere qualifiche o tipi di dotazione disattivati (422 con codice fisso). Le assegnazioni di qualifiche agli operatori arrivano in M05 (residuo).
- **Dipendenze visibili**: per qualifiche e tipi di dotazione, l'elenco delle prestazioni la cui revisione corrente li richiede (in M05 anche gli operatori). La disattivazione di un elemento in uso è ammessa e la risposta riporta le dipendenze; l'hub le mostra prima della conferma.
- **Storico**: le revisioni delle prestazioni più un registro di sola aggiunta degli eventi del catalogo (creato, rinominato, disattivato, riattivato, nuova revisione), con attore e data dal DB. Etichette di catalogo non sono dati personali.

| # | Voce | Realizzazione prevista |
|---|---|---|
| 1 | Migrazione 0028 | Tabelle di DAT-007 r.62-67 più `catalog_event`, tutte T con RLS FORCE (come `parameter_revision`), FK composte con `tenant_id`, UNIQUE `(tenant_id, lower(code))`, `version` per `If-Match`, CHECK su durata > 0 e `count` > 0, FK del requisito di dotazione per ruolo nella stessa revisione. Revisioni, requisiti ed eventi di sola aggiunta (trigger anche contro TRUNCATE). Runtime con privilegi a colonne. Downgrade provato |
| 2 | Modulo `cataloghi.py` | Servizio con validazione (codice come le sedi, etichetta NFKC senza caratteri di controllo, limiti di lunghezza), lock consultivo per azienda, audit con codici fissi |
| 3 | Rotte | `GET/POST T/qualifications`, `PATCH T/qualifications/{id}`; stesso schema per `T/equipment-types`; `GET/POST T/services`, `GET/PATCH T/services/{id}` (nome, attivo, e un blocco `revision` facoltativo che crea la nuova revisione); dipendenze nelle risposte di dettaglio e di disattivazione |
| 4 | Hub UI-CFG-04 | Pagina «Cataloghi» con tre schede (qualifiche, dotazioni, prestazioni), aggiungi/rinomina/disattiva/riattiva, dipendenze prima della conferma, storico delle revisioni; bozza d'esempio solo se D10 la prevede. `frontend-mobile`, `hcm-design` |
| 5 | Prove | TV-CFG-007 (rinomina e disattiva qualifica in uso: ID e storico invariati, dipendenze visibili, nuova revisione con qualifica disattivata rifiutata); permessi (O 403, A lettura sì scrittura no, A con delega di configurazione scrittura no, D con mandato parziale no); RLS tra aziende; sola aggiunta; `If-Match`; migrazione su/giù; inventario dei privilegi; OpenAPI; Vitest e Playwright per la pagina |

Perimetro di scrittura: `backend/src/hcm_backend/` (nuovo `cataloghi.py`, `main.py`), `backend/src/hcm_backend/migrations/versions/0028_*`, `backend/tests/`, `backend/openapi.json`, `frontend/src/`, `frontend/e2e/`, `docs/m04/`, `docs/DECISIONI.md` (estensione di DEC-64).

Rischi: scrittura da A delegato o da D con mandato parziale (test negativi); cataloghi visibili tra aziende (RLS e test); revisioni riscritte (trigger e privilegi); requisito di dotazione legato a un ruolo di un'altra revisione (FK composta); NULL come jolly (nessuno).

## W-CFG-007 — evidenze e residui

Stato: **IN_REVIEW** (parte server; l'hub UI-CFG-04 della riga 4 del piano non è in questo passo). Verifica: **NOT_RUN** finché la CI non è verde e la revisione DEC-26 non è eseguita. Commit sul branch locale `wip/w-cfg-007`.

### Come è fatto
- Migrazione `0028_cataloghi`: `qualification`, `equipment_type`, `service_catalog`, `service_revision`, `service_role_requirement`, `service_equipment_requirement` (HCM-07 r.62-67) e `catalog_event`. Tutte con `tenant_id`, RLS ENABLE + FORCE e una policy con USING e WITH CHECK (come `parameter_revision`), FK composte `(tenant_id, id)`, nessun dato iniziale (D10: il catalogo parte vuoto). Entità principali: codice nel formato delle sedi, UNIQUE `(tenant_id, lower(code))`, `version` incrementata dal trigger `catalog_entity_invarianti` (che vieta anche di cambiare `id`, `tenant_id`, `code`, `created_at`). `service_catalog.current_revision_id`: FK composta `(tenant_id, id, current_revision_id)` verso `service_revision (tenant_id, service_id, id)`: la revisione corrente è sempre della stessa prestazione. `service_revision`: `duration_s > 0`, numerazione senza buchi (trigger), UNIQUE per prestazione. `service_role_requirement`: `count > 0`, UNIQUE per qualifica nella revisione. `service_equipment_requirement`: ruolo opzionale con FK composta `(tenant_id, service_revision_id, role_requirement_id)` (stessa revisione; NULL = requisito comune, UNIQUE NULLS NOT DISTINCT). Revisioni, requisiti ed eventi di sola aggiunta per chiunque (trigger contro UPDATE, DELETE, TRUNCATE, 55000). Privilegi: runtime SELECT e INSERT a colonne, UPDATE a colonne solo di `label`/`name`, `active`, `current_revision_id` (`version` la imposta il trigger, non è concessa); niente DELETE; nessun privilegio agli altri ruoli.
- Analisi di rollback: `downgrade` rifiuta (55000, nessuna modifica) se esiste anche una sola riga in una delle sette tabelle (cataloghi, revisioni ed eventi sono storico); con le tabelle vuote toglie tutto (tabelle, trigger, funzioni) e non tocca altro. Dopo l'uso reale il rollback richiede export e rimozione deliberati. Nessuna perdita di dati di altre tabelle.
- `cataloghi.py`: servizio con lock consultivo per azienda (`cataloghi:<azienda>`, preso PRIMA di rileggere l'attore e lo stato), `If-Match` = `version` (412 se diversa, 428 se assente), codice duplicato 409 (`codice_esistente`), etichetta/nome NFKC senza caratteri di controllo, 1-120 caratteri, codice immutabile (`code` in `PATCH` = 422), nessuna modifica effettiva = nessuna scrittura né evento né incremento. Audit con codici fissi `cataloghi.{qualifica,dotazione,prestazione}_{elenco,dettaglio,crea,modifica}` (bersaglio = l'entità, `object_code` = `configurazione.cataloghi`, mai etichette); le letture consentite non generano audit, le negazioni sì (motivo fisso).
- Rotte (tutte nel contratto, ETag = `version`): `GET/POST T/qualifications`, `GET/PATCH T/qualifications/{qualification_id}`; idem `T/equipment-types/{equipment_type_id}`; `GET/POST T/services`, `GET/PATCH T/services/{service_id}`. Elenco e dettaglio di qualifiche e dotazioni riportano `used_by` (prestazioni la cui revisione CORRENTE le richiede); la risposta di `PATCH`, anche di disattivazione, riporta le stesse dipendenze. Il dettaglio di una prestazione riporta tutte le revisioni (con ruoli e dotazioni) e gli eventi.
- Regole: una nuova revisione o prestazione non può richiedere qualifiche o tipi disattivati, inesistenti o di un'altra azienda: 422 con `field_errors` `qualifica_non_disponibile` (campo `revision.roles`) o `tipo_dotazione_non_disponibile` (`revision.equipment`), stesso codice per i tre casi (nessuna rivelazione). Altri 422 fissi: `ruolo_duplicato`, `dotazione_duplicata`, `ruolo_dotazione_non_in_revisione`. Il database ripete la regola (trigger `service_requirement_ammesso`, 23514): elemento non attivo o requisito aggiunto a una revisione di una transazione precedente.
- Permessi (D9 c / DEC-64 applicato a un oggetto di livello azienda): scrittura solo Direzione con `configurazione.cataloghi` consentita su TUTTE le sedi (mandato parziale e deny = 403); lettura Direzione (chiave su almeno una sede) e Amministrativo con ambito su almeno una sede (un deny su tutte le sue sedi la toglie); Operatore 403; Amministrativo con delega di configurazione NON scrive (la delega è per sede).

### Scelte tecniche non coperte dal piano
1. **`revision` obbligatoria in `POST T/services`**: una prestazione nasce sempre con la revisione 1 corrente (il piano diceva «blocco facoltativo» solo per `PATCH`). `current_revision_id` resta nullable nel database come in HCM-07.
2. **`GET` di dettaglio anche per qualifiche e dotazioni** (`GET T/qualifications/{id}`, `GET T/equipment-types/{id}`): servono per mostrare lo storico degli eventi (rinomina, disattivazione) e la `version` da usare in `If-Match`. Aggiunta di contratto nel perimetro del pacchetto.
3. **Ruolo della dotazione identificato dalla qualifica** (`role_qualification_id`): il client non conosce l'ID del requisito di ruolo prima della creazione; nella revisione la qualifica è unica (UNIQUE), quindi identifica il ruolo senza ambiguità.
4. **Limiti di sanità**: durata 1-86400 s, al più 20 ruoli, 40 dotazioni, conteggio 1-20, 200 eventi nel dettaglio. Non sono regole di dominio: modificabili nel codice. Nessun limite di paginazione sugli elenchi (cataloghi piccoli).
5. **Requisiti solo nella transazione della revisione** (`service_revision.created_xact`, `xid8` a 64 bit con default del database, non scrivibile dal runtime, uguale a `pg_current_xact_id()`): rende immutabili anche le righe figlie. Fail closed con i SAVEPOINT (una revisione scritta in una sotto-transazione non accetta requisiti dopo il rilascio del savepoint): il servizio non usa savepoint.
6. **Il deny non si assegna a una Direzione** (trigger di 0008: bersaglio solo Amministrativo/Operatore): la regola «deny prevale» per la Direzione è provata con un test sull'`Attore` senza database; sul database con un Amministrativo.
7. **Nuova revisione su una prestazione disattivata**: ammessa (il piano non la vieta); il controllo riguarda solo qualifiche e dotazioni.
8. **412 e non 409** per `If-Match` diverso, come nel resto del progetto; 409 per codice duplicato.
9. Eventi `rinominato` e `disattivato`/`riattivato` distinti anche se nella stessa `PATCH`; un solo audit per richiesta.
10. **Una prestazione nuova nasce con `version = 2`**: `POST T/services` inserisce la prestazione (versione 1) e poi le assegna la revisione corrente (UPDATE, versione 2). Il client usa l'ETag della risposta per `If-Match`; è scritto nella descrizione della rotta nel contratto OpenAPI. Le qualifiche e i tipi di dotazione nascono con `version = 1`.

### Test modificati (in modo additivo) e perché
- Riferimenti alla testa `0027` → `0028` in 19 file di test (come per la 0027); in `test_migrazione_0027.py` il rifiuto del downgrade ora lascia la testa a `0028` (l'intero downgrade è una transazione).
- `test_isolamento_inventario.py`: le sette tabelle nuove aggiunte all'inventario atteso (il resto dell'inventario si applica da solo: RLS, FORCE, policy, FK, privilegi).
- `test_wipe_remoto.py`: `CORPI_FISSI` ha i corpi validi delle sei rotte di scrittura nuove (il corpo generato dallo schema non passa i validatori e dava 422 prima del 403 della sessione limitata; la guardia non cambia).
- Nessun test RLS esistente (`tests/rls`) modificato; nessun test negativo indebolito.

### Prove eseguite (locale: PostgreSQL 16.15 usa e getta, Python 3.12 dai lock; senza RabbitMQ)
Vedi «Esiti».

### Residui (non PASS)
| Residuo | Nota |
|---|---|
| Chi scrive i cataloghi | Chiuso con DEC-67 (scelta del titolare del 2026-12-11): scrivono la Direzione e l'Amministrativo con la delega di configurazione, entrambi con la chiave su tutte le sedi. `cataloghi._scrittura_consentita` e i test aggiornati |
| Hub UI-CFG-04 | Pagina «Cataloghi» realizzata in `frontend/src/pagine/Cataloghi.tsx` e `frontend/src/cataloghi/` (Vitest `cataloghi.test.tsx`, 2 percorsi Playwright in `hub.spec.ts`). Nessuna bozza d'esempio (DEC-67: cataloghi vuoti). `/me` non espone mandato e deleghe: la pagina mostra i pulsanti a Direzione e Amministrativo e passa in sola lettura al primo 403 |
| Assegnazioni e visite storiche | Le assegnazioni di qualifiche agli operatori (M05) e le visite (M06) non esistono: le dipendenze mostrano solo le prestazioni; «nessuna nuova assegnazione incompatibile» vale per le revisioni di prestazione |
| `catalog_event.object_id` | Nessuna FK (tre tabelle possibili): coerenza garantita dal servizio nella stessa transazione, non dal database |
| Limite noto | Come gli altri registri di sola aggiunta: il proprietario (DDL) può disattivare i trigger |
| Revisione indipendente DEC-26 | Eseguita: rilievi 1-8 chiusi, tranne la scelta sulle scritture riservate alla Direzione (sezione «Revisione DEC-26») |
| Tipi OpenAPI | `packages/api-types/schema.d.ts` rigenerato con `openapi-typescript` 7.13.0 (installato fuori dal repo, generatore deterministico verificato su HEAD); `npm run verifica-tipi` non eseguito (nessun `node_modules` nel worktree) |

## Esiti

Prove locali (PostgreSQL 16 usa e getta, senza RabbitMQ), non sostituiscono la CI:

| Prova | Esito |
|---|---|
| Suite backend completa | 1578 PASS, 1 FAIL (`test_wipe_remoto`, corpi fissi, corretto: vedi sopra), 20 SKIPPED (broker, NOT_RUN); dopo la correzione `test_wipe_remoto.py` 41 PASS |
| Test nuovi | `test_migrazione_0028.py` 14 PASS (RLS cross-tenant col ruolo applicativo, FK composte, sola aggiunta, inventario privilegi, CHECK, continuità, downgrade su/giù/su), `test_cataloghi_api.py` 32 PASS (TV-CFG-007, permessi, RLS tra aziende, `If-Match`, concorrenza, audit, contratto) |
| ruff check, ruff format --check, mypy, `openapi --check` | PASS |
| `tests/harness` | 118 PASS; `scripts/check_baseline.sh` OK |
| `tests/rls` | 17 PASS (PostgreSQL locale, ruolo `hcm_app`) |
| Test con broker | NOT_RUN (nessun broker) |
| CI | NOT_RUN finché non c'è una PR |

## Revisione DEC-26

Rilievi della revisione indipendente e come sono stati chiusi (la 0028 non è unita: modificata direttamente, nessuna 0029).

| # | Rilievo | Chiusura |
|---|---|---|
| 1 | La normalizzazione NFKC può allungare l'etichetta oltre 120 caratteri (es. `U+3392`): il CHECK del database dava un 500 | `_testo_pulito` rifiuta il testo oltre 120 caratteri dopo la normalizzazione: 422 come gli altri errori di campo, prima di qualunque scrittura. Test: `"㎒" * 120` in POST e PATCH di qualifica, tipo di dotazione e prestazione, 422 e nessuna riga scritta |
| 2 | Storico dei nomi non preservato (CA-CFG-007-01): il vecchio nome si perdeva | `catalog_event.label_before` e `label_after` (testo 1-120). CHECK `catalog_event_nomi_coerenti`: `creato` solo `label_after`; `rinominato` entrambi e diversi; le altre azioni nessuno dei due. Il servizio le scrive per creato e rinominato (per le prestazioni, il nome); esposte negli eventi del dettaglio. Privilegio INSERT a colonne aggiornato. Test: CHECK nella migrazione e vecchio nome leggibile nel dettaglio dopo la rinomina |
| 3 | `version` nei GRANT UPDATE del runtime | Tolta dai GRANT UPDATE delle tre entità: la imposta solo il trigger. L'inventario dei privilegi in `test_migrazione_0028.py` è più stretto (insiemi attesi senza `version`; `created_xact` non inseribile) |
| 4 | `service_catalog.current_revision_id` poteva tornare a una revisione vecchia o a NULL | Trigger `service_catalog_revisione`: se la revisione corrente cambia, il nuovo valore deve essere non NULL e una revisione della stessa prestazione creata nella transazione corrente (23514). Test negativi: NULL e revisione vecchia rifiutati dal runtime; positivo con revisione nuova nella stessa transazione |
| 5 | Confronto `xmin = pg_current_xact_id()::xid` a 32 bit (wraparound) | Colonna `service_revision.created_xact xid8 NOT NULL DEFAULT pg_current_xact_id()`, non inseribile né aggiornabile dal runtime (test), confrontata a 64 bit sia nel trigger dei requisiti sia in quello del punto 4 |
| 6 | Versione di una prestazione nuova non documentata | Scritto sopra (scelta 10) e nella descrizione della rotta `POST T/services` |
| 7-8 | Test e inventario | I test della migrazione e dell'API sono aggiornati ai punti precedenti; l'helper di pulizia dei test disattiva anche il nuovo trigger (solo nei test, come per la sola aggiunta). Contratto OpenAPI e `schema.d.ts` rigenerati/aggiornati (`label_before`, `label_after`, descrizione di `POST T/services`) |
| - | Scritture dei cataloghi riservate alla Direzione (deroga alla colonna «D/Dg» di HCM-08) | **In attesa della scelta del titolare**: `docs/DECISIONI.md` non toccato |

Nota: il numero d'ordine dei rilievi 7-8 qui è quello del brief di correzione; la corrispondenza esatta con il testo della revisione va controllata dal revisore.
