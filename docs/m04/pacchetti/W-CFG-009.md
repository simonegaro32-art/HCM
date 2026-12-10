# W-CFG-009 — record di M04

Record del pacchetto. Indice di M04: [README.md](../README.md). DoR: [01_DoR_M04.md](../01_DoR_M04.md) §1.2 n. 6-7 e §5 «W-CFG-009».

## W-CFG-009 — piano

REQ-CFG-009 «Disattivazione azienda» (HCM-15:410), CA-CFG-009-01 (HCM-02:1295), TV-CFG-009, SV-31; HCM-04 SEC-POL-001 e SEC-POL-020; HCM-07 DAT-019 e r.91; HCM-08 API-002 e API-006. Decisione del titolare: D7 (scelte consigliate accettate nel thread M04 ondata 1), registrata come **DEC-62** (primo numero libero dopo DEC-60).

**Questo passo realizza solo la parte server** (backend, migrazione, contratto OpenAPI e tipi, test, documenti). L'hub (UI-GP-02) non è in questo passo.

| Voce del piano (DoR §5) | Realizzazione |
|---|---|
| 1. Migrazione 0026 | `tenant.access_revision` e `status_changed_at`, `session.tenant_access_revision`, tabella `tenant_status_event`, UPDATE del GP solo su `tenant.status`, SELECT `(status, access_revision)` a manutenzione e conservazione |
| 2. Rotta | `POST /api/v1/platform/tenants/{id}/activation` (`active`, `reason_code`, `confirm_code`, `If-Match`), audit di piattaforma ed evento di sicurezza dell'azienda senza identità del GP |
| 3. Blocchi | sessioni e titoli offline legati alla revisione; WebSocket chiusi; job, relay, riconciliazione; link firmati; recupero e verifica email; cache |
| 4. Prove | `test_azienda_stato.py` (TV-CFG-009, SV-31), `test_migrazione_0026.py`, inventari aggiornati in modo additivo |

### Come è fatto
- **Registro `tenant` (0026)**. `access_revision` (bigint, da 1) e `status_changed_at` li assegna SOLO il trigger `tenant_cambio_stato` (INVOKER, `search_path` fisso) quando `status` cambia: revisione + 1 e `now()` del database. Chi scrive lo stato non sceglie né revisione né istante (un valore esplicito è sovrascritto). Vale per ogni autore del cambio, anche il proprietario del database. La revisione è anche la versione del controllo di concorrenza (`If-Match`). Le aziende già disattivate (non la segnaposto) partono da 2: una loro riattivazione non fa rivivere sessioni.
- **Sessioni e titoli offline (D7-i)**. `session.tenant_access_revision` è la revisione dell'azienda all'emissione; una sessione vale solo se coincide con l'attuale e l'azienda è attiva (`identita._SESSIONE`, quindi ogni richiesta, il WebSocket e il ricontrollo periodico; `sessioni.rinnova`; l'INSERT di emissione non produce righe con l'azienda non attiva). I titoli offline dipendono dalla sessione che li ha emessi: `valuta` dà motivo `tenant` se la revisione è cambiata, anche con l'azienda di nuovo attiva (nessuna colonna su `offline_grant`).
- **GP: privilegi minimi**. `hcm_platform`: UPDATE della sola colonna `status` con la policy FOR UPDATE dedicata `tenant_piattaforma_aggiornamento` (come le altre due, esclusa la segnaposto, niente FOR ALL); SELECT e INSERT a colonne su `tenant_status_event`. Nessun UPDATE di revisione e istante. Un trigger DEFERRED (`tenant_cambio_stato_con_evento`) rifiuta a fine transazione (23514) un cambio di stato del GP senza l'evento della stessa revisione.
- **`tenant_status_event`** (sola aggiunta, trigger per chiunque, riuso di `platform_audit_immutabile`): da/a, `reason_code` da due elenchi chiusi distinti (disattivazione e riattivazione, CHECK), attore GP (FK a `platform_identity`), istante e revisione riempiti dal trigger `tenant_status_event_riempi` dalla riga di `tenant` modificata NELLA STESSA transazione (`xmin`, `status_changed_at = now()`, stato coerente); UNIQUE (`tenant_ref`, `access_revision`). Colonna `tenant_ref`, non `tenant_id`: la tabella non è tenant-scoped (come `platform_audit_event`), `REVOKE ALL` per runtime, manutenzione e conservazione.
- **Audit dell'azienda (D7-iii)**. Il trigger `tenant_status_event_audit_azienda` (AFTER INSERT, INVOKER) scrive `platform.tenant_deactivated` / `platform.tenant_reactivated` con `actor_kind = 'piattaforma'`, `actor_ref` NULL, nella stessa transazione; imposta il contesto RLS solo dentro il trigger e lo ripristina. **Nessuna nuova SECURITY DEFINER.** Il codice del GP non imposta contesto per aziende esistenti: la guardia DEC-56 (una sola `contesto.imposta`, in `crea_azienda`) resta intatta. Per consentirlo `piattaforma_solo_azienda_nuova` ammette sulla sola `security_audit_event` SOLO l'INSERT annidato nel trigger di audit (`pg_trigger_depth() >= 2`), in forma esatta e legato all'evento di stato del cambio (vedi «Revisione DEC-26»).
- **Rotta**. Riga bloccata (`FOR UPDATE`); conferma = codice dell'azienda riscritto (confronto sul formato normalizzato); controllo della versione; UPDATE con stato e revisione attesi; evento di stato; audit di piattaforma con codice e motivo; tutto in una transazione. Rifiuti: 404 azienda inesistente (anche segnaposto), 422 conferma non valida (`confirm_code`/`conferma_non_valida`), 409 uniforme se lo stato non cambierebbe o la versione è vecchia (stesso corpo), 428 senza `If-Match`, 401. Ogni rifiuto ha il suo audit di piattaforma (transazione a parte, solo codici), compresi 428 (`if_match_mancante`) e 422 di validazione del corpo o del percorso (`platform.tenant_status_change`, `richiesta_non_valida`); senza GP identificato (401) non c'è attore e non si scrive nulla. Dopo il commit `dopo_cambio_stato` (impostato da `main`) chiude i WebSocket (replica locale e, col broker, le altre via `hcm.revoche` con `k = azienda`) e svuota le cache dell'azienda (anche le altre repliche, nel ricevitore della revoca); un errore lì non cambia l'esito. Risposta con `version` e `ETag`.
- **Job e manutenzione (D7-ii)**. `contesto.tenant_registrati` e `per_ogni_tenant` restituiscono per predefinizione solo le aziende attive (relay e riconciliazione); `conservazione.applica_tutte` passa `solo_attivi=False`: conservazione e anonimizzazione continuano. `jobs._esegui` prende il job solo se l'azienda è attiva (nello stesso UPDATE di presa): il job resta `in_coda` e il messaggio si consuma; `jobs.invia` solleva `AziendaNonAttiva`; `riconcilia` e `relay` non fanno nulla per un'azienda non attiva.
- **Allegati, recupero, cache**. `Allegati.scarica` rifiuta con `LinkNonValido` (stesso errore di un link non valido) se l'azienda non è attiva. Il link di recupero e di verifica email (`recupero._leggi_link`) si legge solo con l'azienda attiva: stesso 401 uniforme di un link scaduto; l'avvio del recupero era già uniforme (la funzione di login per codice dà «ignota» per le disattivate). `CacheLocale.invalida_tenant` toglie tutte le voci dell'azienda (`app.state.cache`).
- **Finestre TOCTOU dichiarate nel codice** (READ COMMITTED, come `sedi.py`): presa del job e download già avviati prima del commit si completano; l'emissione di una sessione fra la verifica del login e l'INSERT è chiusa dalla condizione dell'INSERT; l'elenco delle aziende per relay e riconciliazione è istantaneo (un'azienda disattivata subito dopo la lettura è trattata ancora in quel giro, mai nel successivo).

### Scelte tecniche non coperte dal piano
1. **Evento di sicurezza dell'azienda scritto da un trigger INVOKER**, non da una SECURITY DEFINER né dal codice del GP con un secondo contesto: la prima è esclusa dal piano, il secondo avrebbe richiesto di toccare la guardia DEC-56. Estensione stretta e provata di `piattaforma_solo_azienda_nuova` (DEC-62 la dichiara).
2. **Trigger DEFERRED «niente cambio di stato senza evento»** per il GP (non nel piano): senza, l'UPDATE della colonna `status` darebbe al GP un cambio senza audit.
3. **`If-Match` come intestazione** (come le rotte degli account) invece di un campo del corpo: la guardia sui parametri delle rotte di piattaforma (`test_piattaforma_guardie.py`) ammette ora, per la sola rotta `/activation`, l'intestazione `if-match` obbligatoria; ogni altro parametro resta vietato.
4. **Motivi: due elenchi chiusi provvisori** (disattivazione: `richiesta_cliente`, `fine_rapporto`, `sospetta_compromissione`, `inadempimento_contrattuale`, `altro_motivo_documentato`; riattivazione: `richiesta_cliente`, `rapporto_ripreso`, `compromissione_risolta`, `disattivazione_errata`). Da confermare col titolare; il cambio è un `ALTER` del CHECK e del `Literal`.
5. **Downgrade**: rifiuta (55000) solo con eventi di stato (prova); per le aziende rimaste disattivate revoca le sessioni aperte (`admin`), perché senza la revisione una riattivazione a mano le farebbe rivivere. Una prima versione rifiutava anche con aziende disattivate: rompeva il downgrade di tutti i moduli di test che disattivano un'azienda; la revoca delle sessioni dà la stessa garanzia senza bloccare.
6. **Default sicuro di `per_ogni_tenant`**: solo aziende attive; la conservazione lo dichiara esplicitamente. `app.state.cache` e `app.state.servizio_piattaforma` in `main` (la seconda solo per le prove); nessuna rotta legge ancora dalla cache.
7. **404 per azienda inesistente e 422 per conferma errata** (il piano nominava solo il 409): sono errori diversi, non «nessun cambio o versione vecchia».
8. **Modifiche a test esistenti** (nessuna guardia indebolita; ogni cambio è la conseguenza diretta di un privilegio voluto dal piano): `test_piattaforma_privilegi.py` (il GP non ha più «nessun UPDATE su `tenant`»: l'elenco dei vietati diventa nome, codice, revisione, istante, DELETE, TRUNCATE; l'inventario dei privilegi e le colonne visibili crescono in modo additivo; la terza policy), `test_isolamento_inventario.py`, `test_migrazione_0021.py` e `test_contesto.py` (manutenzione e conservazione leggono `status` e `access_revision`, nient'altro), `test_piattaforma_guardie.py` (tabella `tenant_status_event`, rotta `/activation`, header `if-match`, UPDATE di `tenant` ammesso solo nella forma esatta, con quattro frammenti difettosi che restano respinti), `test_piattaforma_api.py` (campo `version`), `test_wipe_remoto.py` (la rotta è del modulo di piattaforma), `tests/piattaforma_ambiente.py` (la pulizia di prova toglie anche gli eventi di stato), e la testa della migrazione `0025` → `0026` in 17 file.

## W-CFG-009 — evidenze e residui

### Prove eseguite (locale: PostgreSQL 16 effimero senza RabbitMQ; Python 3.12 dai lock del backend)
Vedi la sezione «Esiti» in fondo.

### Residui (non PASS)
| Residuo | Nota |
|---|---|
| Attività offline nate durante la disattivazione | Un telefono offline può registrare attività dopo la disattivazione: si classificano lato server alla riconnessione in M06 (DEC-42) |
| WebSocket fra repliche | La chiusura immediata fra repliche usa lo scambio `hcm.revoche` (richiede il broker, NOT_RUN qui); senza, ogni replica chiude al ricontrollo periodico (60 s, provato con intervallo ridotto: `test_un_websocket_di_un_altra_replica_si_chiude_al_ricontrollo_periodico`) |
| Prova su emulatore (L08) e telefono fisico | Titolo revocato con motivo `tenant` provato via API; non sul dispositivo |
| Hub UI-GP-02 | Passo successivo (`frontend-mobile`); contratto e tipi sono pronti |
| Test con RabbitMQ | `jobs.invia` per un'azienda attiva (pubblica), relay verso il broker, diffusione della revoca: NOT_RUN senza broker; la CI li esegue |
| Job vecchi alla riattivazione | Restano `in_coda`; li ripubblica `riconcilia` (>= 60 s) o la prossima consegna; nessuna rivalidazione dei parametri |
| Elenchi dei motivi | Provvisori, da confermare |
| Limite noto | Il proprietario del database (DDL) può disattivare i trigger; il vincolo «niente cambio di stato senza evento» vale per `hcm_platform`, non per il DBA |
| Revisione indipendente DEC-26 | Eseguita: rilievi 1-5 corretti, 6 residuo, 7 accettato (sezione «Revisione DEC-26»). Rilettura del commit di correzione 9ca7f68 il 2026-12-10: OK con note |
| 422 da JSON malformato senza audit | Nota della rilettura del 2026-12-10: con un corpo che non è JSON valido FastAPI risponde 422 prima di verificare il GP, quindi quel rifiuto non entra nel registro di piattaforma (non si sa ancora chi chiama). I 422 di corpi JSON validi sono auditati e provati |

## Revisione DEC-26: rilievi e correzioni

Revisione indipendente del diff (sicurezza e dati). Correzioni in un commit successivo, la 0026 modificata direttamente (non è su `main`).

| N. | Rilievo | Correzione e prova |
|---|---|---|
| 1 | IMPORTANTE. L'eccezione di `piattaforma_solo_azienda_nuova` permetteva al GP, dopo un cambio reale, di scrivere a mano eventi `platform.tenant_deactivated/reactivated` nel registro dell'azienda (anche doppi, con account, sede, correlazione e bersaglio liberi). | Ammesso solo l'INSERT annidato nel trigger di audit: `pg_trigger_depth() >= 2` (l'INSERT diretto del GP è a profondità 1; l'unico percorso a profondità 2 è `tenant_status_event` -> trigger di audit). In più forma esatta (`actor_kind = 'piattaforma'`, `actor_ref`, `reason_code`, `client_kind`, account e sede NULL, `attore_verificato` vero, `object_code = 'piattaforma.stato'`, `target_type = 'tenant'`, `target_ref` = azienda), `correlation_id` = id dell'evento di stato del cambio (join con `tenant_status_event`, stesso stato e stessa revisione) e codice coerente con lo stato. Un evento per cambio: UNIQUE (`tenant_ref`, `access_revision`) più il solo percorso annidato. Prova: `test_l_insert_diretto_del_gp_nell_audit_dell_azienda_e_rifiutato_anche_dopo_un_cambio_reale` (dopo un cambio reale, INSERT diretto coerente, duplicato in forma esatta, correlazione scelta, con account, con sede: tutti 42501; resta un solo evento, quello del trigger). |
| 2 | MINORE. Il `correlation_id` dell'evento d'azienda veniva dal testo scelto dal client e collegava l'azienda a `platform_audit_event` (con `actor_ref`). | Generato dal database: l'id dell'evento di stato (`NEW.id::text`), nessun legame con la richiesta. Prova: `test_il_correlation_id_dell_evento_d_azienda_non_viene_dalla_richiesta_del_gp` (la richiesta porta `X-Correlation-ID` scelto; l'evento d'azienda ha l'id dell'evento di stato, l'audit di piattaforma conserva il valore della richiesta). |
| 3 | MINORE. 428 e 422 di validazione su `/activation` senza audit, contro «ogni rifiuto ha il suo audit». | Auditati: 428 con l'azione della direzione richiesta e motivo `if_match_mancante`; 422 di validazione (corpo, motivo dell'altro elenco, percorso) con `platform.tenant_status_change` e `richiesta_non_valida`, tramite una classe di rotta del router di piattaforma che intercetta `RequestValidationError` solo per questa rotta e solo con il GP già identificato; nessun bersaglio (il percorso non è verificato). Senza ticket (401) nessun audit: manca l'attore. Prova: `test_428_e_422_di_validazione_hanno_il_loro_audit_e_nessun_effetto`. |
| 4 | MINORE. Il ricevitore del fanout (`k = azienda`) chiudeva i WebSocket ma non svuotava la cache locale della replica. | `revoca_ricevuta` (estratta da `lifespan`, esposta in `app.state` per le prove) chiama anche `cache_locale.invalida_tenant`. Prova: `test_il_ricevitore_della_revoca_d_azienda_svuota_anche_la_cache_locale` (A svuotata, B intatta, messaggio malformato ignorato; senza broker). |
| 5 | MINORE. `_SFIDA_LEGGI` non leggeva lo stato dell'azienda: TOTP e cambio password iniziale nella finestra di disattivazione non davano il 401 uniforme. | JOIN su `tenant` e condizione di stato attivo in `_leggi_sfida` (come `recupero._LINK_LEGGI`): stesso esito di una sfida scaduta, con audit `negato`. Prova: `test_sfide_aperte_prima_della_disattivazione_non_valgono_dopo_401_uniforme_con_audit` (`auth_totp_verify` e `auth_password_initial_change`; controllo positivo con azienda attiva; verificato che fallisce senza la correzione). |
| 6 | Residuo. I job vecchi (`in_coda`) non vengono rivalidati alla riattivazione. | Accettato come residuo (già nella tabella dei residui): li ripubblica `riconcilia` o la prossima consegna, con i parametri originali. |
| 7 | Accettato. L'helper di pulizia dei test disattiva i trigger. | Solo in `tests/`, con il DSN del proprietario del database; mai nel codice dell'applicazione né con ruoli applicativi. Nessuna modifica. |

## Esiti

Prove locali (PostgreSQL 16 usa e getta, senza RabbitMQ), non sostituiscono la CI:

| Prova | Esito |
|---|---|
| Suite backend completa (dopo la revisione DEC-26) | 1447 PASS, 20 SKIPPED (NOT_RUN: richiedono `HCM_BROKER_URL`, gli stessi 20 di prima). Una prima esecuzione aveva 1 FAIL (`test_migrazione_0023`: l'elenco dei privilegi di colonna di `hcm_retention` su `tenant`, aggiornato a `id, status, access_revision`) e, prima ancora, il downgrade rifiutava le aziende disattivate (vedi «Scelte tecniche» n. 5) |
| Test nuovi | `test_azienda_stato.py` 15 PASS (TV-CFG-009, SV-31; +4 della revisione), `test_migrazione_0026.py` 21 PASS (+1) |
| `tests/harness` | 118 PASS |
| `scripts/check_baseline.sh` | OK |
| ruff check, ruff format --check, mypy (src e tests), `openapi --check` | PASS |
| `packages/api-types/schema.d.ts` | rigenerato con `openapi-typescript` 7.13.0 dal contratto; il hub non lo usa ancora |
| `tests/rls` | NOT_RUN (non eseguiti in locale) |
| Test con broker | NOT_RUN (`jobs.invia` per un'azienda attiva, relay verso il broker, diffusione della revoca fra repliche) |
| Prova su emulatore e telefono fisico | NOT_RUN |
| Revisione indipendente DEC-26 | rilievi corretti (sezione sopra); ripassata la verifica del commit di correzione |
| CI sul commit di correzione | PASS: `ci-ok` verde su d4e6763 (dopo l'allineamento a `main`, DEC-61 → DEC-62); PR #99 unita il 2026-12-10 (ed1d92d) |
