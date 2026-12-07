# W-SEC-002 — record di M03

Record del pacchetto, spostato senza modifiche da `docs/m03/README.md` il 2026-12-07. Indice di M03: [README.md](../README.md).

## W-SEC-002 — evidenze e residui (branch `claude/w-sec-002-account`)

Stato: implementazione IMPLEMENTED (PR #58 unita); verifica parziale (vedi tabella dei pacchetti). REQ-SEC-002, CA-SEC-002-01, TV-SEC-002, issue #57. Gli esiti locali non sostituiscono la CI.

### Cosa è stato fatto

| Voce | Dove |
|---|---|
| Migrazione 0007: `account`, `account_site_scope`, `credential`, `account_status_event` (RLS forzata, una policy FOR ALL con USING e WITH CHECK, UNIQUE (tenant_id, id), FK composte, REVOKE DELETE su account/ambiti/credenziali, REVOKE UPDATE e DELETE sullo storico, trigger di invarianti, downgrade provato) | `backend/src/hcm_backend/migrations/versions/0007_account.py` |
| Dominio: `autorizza` (funzione pura, default nega), transizioni, username NFKC+casefold, password temporanea 72 h, servizio con lock sui D | `backend/src/hcm_backend/account.py` |
| Identità dell'attore ricaricata dal DB a ogni richiesta | `backend/src/hcm_backend/identita.py` |
| Audit con protocollo `RegistroAudit` e sink log `audit.sicurezza` (provvisorio) | `backend/src/hcm_backend/audit.py` |
| 7 rotte sotto `/api/v1/tenants/{tenant_id}/accounts`, 422 problem+json senza valori, codici 409/412/428, `Hub.revoca_account`, `Sessione.account_id` | `main.py`, `errori.py`, `realtime.py` |
| Contratto e tipi rigenerati | `backend/openapi.json`, `packages/api-types/schema.d.ts` |
| Prove | `backend/tests/test_account_dominio.py`, `test_account_api.py`, `test_account_db.py`, `test_migrazione_0007.py`, `account_ambiente.py`; aggiunte a `test_isolamento_inventario.py` (solo `ATTESE`) |

### Scelte tecniche

- Regole (HCM-04 SV-02/03/09/12, HCM-08 API-006): D gestisce D, A, O; A gestisce A e O (mai D, nemmeno crearlo: 403); O nessuno (403 anche in lettura). Le sedi assegnate e quelle dell'account gestito stanno dentro gli ambiti attivi dell'attore: per modifiche e cambi di stato su un account multisede l'attore deve coprire tutte le sedi, altrimenti 403 (API-T05). D è limitato ai propri ambiti (provvisorio restrittivo, API-TBD-03). Un account senza sedi in comune con l'attore non esiste per lui (assente dall'elenco, 404 uniforme su id, stesso corpo di un id inesistente).
- Nessuna auto-escalation: ambito e ruolo propri non si modificano (403), non ci si riattiva (403), non ci si sospende né disattiva (409 `transizione_non_valida`). `role_code` in PATCH è dichiarato solo per rifiutarlo (403); i campi sconosciuti danno 422 (`extra="forbid"`). Il ruolo e `disattivato` sono immutabili anche a livello DB (trigger `account_invarianti`).
- Ultimo D: le righe dei D attivi si bloccano in ordine (`FOR NO KEY UPDATE`, perché `FOR UPDATE` confliggerebbe con il `FOR KEY SHARE` delle chiavi esterne e darebbe deadlock) prima di rileggere l'attore. Due D che si sospendono a vicenda in parallelo: uno riesce, l'altro riceve 401 (attore ormai sospeso) o 409; mai zero D attivi (6 ripetizioni; provato che senza il lock il test diventa rosso).
- Identità: il ticket porta `(sessione, tenant, account)`; ruolo, stato e ambiti si leggono dal DB sotto RLS nella transazione del comando. Stato diverso da `attivo`, account assente o di altra azienda: stesso 401 `non_autenticato`. `/api/v1/eventi` e il WebSocket applicano lo stesso controllo alle sessioni con account. Nessuna classe `*Prova` in `src/` (test di architettura); senza autenticatore ogni rotta tenant risponde 401.
- Tenant del percorso: solo confrontato con quello dell'identità (diverso: 404 `risorsa_non_disponibile`, stesso corpo di ogni altra non disponibilità). Il contesto RLS arriva solo da `contesto.transazione_async`.
- Sospensione e disattivazione: nella stessa transazione stato, `auth_revision`+1, `version`+1 e riga di storico; poi `AnalisiImpattiSospensione.analizza` (default `NessunaVisita`, visite in M06); se solleva, 503 e tutto annullato. Dopo il commit `Hub.revoca_account(tenant, account)` chiude i WebSocket di quell'account (filtra anche per tenant). La riattivazione incrementa `auth_revision` e porta a `in_attesa` se la password temporanea non è mai stata cambiata.
- Password temporanea (DEC-53, prima 20 caratteri): `secrets`, 8 caratteri senza ambigui con hash dedicato `calcola_hash_temporanea` (le password scelte restano 12-1024), Argon2id, `must_change`, scadenza a 72 h (orologio iniettabile; valida a 72 h esatte, scaduta a 72 h + 1 s). Mostrata una sola volta nella risposta 201 (`no-store`); provato che né password né hash compaiono in log, audit, storico, risposte successive e uscita standard.
- `Cache-Control: no-store` su tutto `/api/v1/tenants/`. ETag = versione; `If-Match` obbligatorio su PATCH e cambi di stato (428 se assente o illeggibile, `*` non ammesso; 412 se diverso). Prova di concorrenza: 4 PATCH con la stessa versione, una sola riesce.
- Il 422 di validazione ora è problem+json con `field_errors` (solo nome campo e codice, nomi fuori forma sostituiti): chiude il residuo 422 di W-ARC-005 per tutte le rotte; il contratto OpenAPI documenta i corpi di errore solo per le nuove rotte (con media type `application/json`, limite di FastAPI: la risposta reale è `application/problem+json`).
- `account_site_scope` ha in più `revoked_by` (CHECK di coerenza con `revoked_at`): la revoca conserva chi l'ha fatta.
- Elenco = account gestibili (API-006): l'elenco filtra per i ruoli che l'attore può gestire (A non vede i D); gli account multisede coperti solo in parte restano visibili ma non gestibili. La lettura per id restava per ambito (un A leggeva un D che condivide una sede e non poteva agire: 403): corretto in W-SEC-001 (m4), vedi sotto.
- Ultimo D e proprietà degli account: regola provvisoria, HCM-08:84 le lascia "da formalizzare prima del rilascio".

### Prove eseguite in locale (PostgreSQL 16 e RabbitMQ locali)

| Comando | Esito |
|---|---|
| `ruff check .` e `ruff format --check .` (da `backend/`) | PASS |
| `mypy` | PASS (66 file) |
| `python -m pytest -q` con `HCM_PG_ADMIN_DSN`, `HCM_BROKER_URL`, `HCM_DB_REQUIRED=1`, `HCM_BROKER_REQUIRED=1` | PASS, 346 test |
| `python -m hcm_backend.openapi --write openapi.json` poi `--check openapi.json` | PASS |
| Node 22.23.5 fissato, `npm ci --ignore-scripts`, `npm run genera-tipi`, `npm run verifica-tipi`, `npm test` (unit) | PASS (5 test) |
| `python -m pytest -q tests/rls` (`HCM_RLS_REQUIRED=1`) | PASS, 17 test |
| `python -m pytest -q tests/harness`, `scripts/check_baseline.sh` | PASS, 118 test; baseline OK |
| Mutazioni locali: lock sui D tolto; `FOR UPDATE` al posto di `FOR NO KEY UPDATE` | il test di gara e i test I1 (`DeadlockDetected`) diventano rossi, poi ripristinati |

### Tenant nel percorso (DEC-31)

Il titolare ha scelto "Come dice il progetto" (DEC-31, 2026-12-03): `tenant_id` ammesso solo come parametro di percorso sotto `/api/v1/tenants/{tenant_id}/` (HCM-08 API-002). `test_api_nessun_parametro_o_corpo_dichiara_il_tenant` è esteso (non indebolito): `tenant_id` solo `in: path`, `required`, formato uuid, una sola volta e solo in quel prefisso; vietato in query, intestazione, cookie, corpo, schemi e altrove; `tenant`, `azienda`, `company`, `x-tenant-id` e la regola su `t` invariati. Nuovi controlli in `backend/tests/test_tenant_percorso.py`: test dinamico su tutte le rotte con `{tenant_id}` (identità A, percorso B: 404 problem+json identico, nessun effetto sul DB di B, audit negato), test che sul mismatch il motore non vede né connessioni né istruzioni, test AST su `main.py` (il parametro è letto solo dalla dipendenza `sessione_tenant`, dentro un confronto; mai a contesto, servizi o SQL). Altri due test esistenti sono stati toccati senza cambiarne il significato: `test_integrity.py` (ultima migrazione 0007) e `test_migrazione_0006.py` (risale a `0006` invece di `head`).

### Revisione indipendente: rilievi corretti

| Rilievo | Correzione | Prova |
|---|---|---|
| B1 errore DB scrive username, nomi e hash nei log | `hide_parameters=True` su tutti i motori; middleware che trasforma l'errore imprevisto in 500 problem+json (`no-store`, correlation id) e registra la sola classe | `test_b1_*` (guasto forzato su creazione, PATCH, stato: nulla in caplog, stdout/stderr, log strutturati) |
| I1 deadlock `FOR UPDATE` con `FOR KEY SHARE` delle FK | `FOR NO KEY UPDATE` | `test_i1_*` (PATCH contro sospensione, creazione D durante sospensione); con `FOR UPDATE` il test dà `DeadlockDetected` |
| I2 la riattivazione riabilita i vecchi ticket | `Sessione.auth_revision`; `carica_attore` restituisce None (401) se manca o differisce dal DB (vale anche per `/eventi` e WebSocket) | `test_sospensione_ha_effetto_subito_sessione_e_websocket` (sospendo, riattivo, vecchio ticket 401 su REST e WS) |
| I3 filtro `site_id` fuori ambito | pagina vuota | `test_i3_*` |
| I4 elenco = account gestibili | filtro per ruoli gestibili | `test_i4_*` |
| I5 audit delle negazioni | `reason_code` fisso su ogni evento; negato per tenant diverso e bersaglio fuori ambito | `test_i5_*`, `test_dinamico_*` |
| I6 lock prima del controllo di ruolo | si legge l'attore, si respinge chi non è D/A, poi lock sui D e rilettura | `test_i6_*` (un O non attende il lock; un D sì) |
| I7 stato della verifica | riga di stato: verifica parziale | questa tabella |
| M1 nomi dei campi extra nel 422 | sempre `sconosciuto` | `test_422_problem_json_senza_valori` |
| M2 422 prima del 401 | l'identità è una dipendenza risolta prima del corpo. Restava un varco: FastAPI valida JSON e formato del percorso prima delle dipendenze, quindi JSON malformato o `tenant_id` non UUID davano 422 anche senza ticket. Chiuso in W-SEC-001 (m1) dal gestore `prima_della_validazione` in `main.py`: senza ticket valido 401; con ticket valido e `tenant_id` malformato 404 uniforme con audit `tenant_diverso`; nessun accesso al DB; il parametro resta `uuid` nel contratto. Limite noto: con ticket valido, tenant altrui e JSON malformato la risposta è ancora 422 (nessun dato dell'altra azienda esce) | `test_senza_autenticatore_ogni_rotta_tenant_e_401`, `test_m1_*` |
| M3 OpenAPI | `If-Match` required, 503 documentato, `ETag` e `Location`; `role_code` fuori dallo schema ma ancora 403 esplicito | `test_m3_*` |
| M4 PATCH su disattivato | 409 `transizione_non_valida` | `test_m4_*` |
| M5 trigger | `account_site_scope` ammette solo la revoca; `version` e `auth_revision` non diminuiscono | `test_trigger_ambiti_solo_revoca_e_versioni_monotone` |
| M6 note del motivo | niente caratteri di controllo | `test_m6_*` |
| M7 revoca WS dopo il commit | `try/except` con log della sola classe | `test_m7_*` |
| M8, M9 | residuo `scope_changed` e riferimento HCM-08:84 | questa sezione |

### Residui (non PASS)

| Residuo | Owner |
|---|---|
| Visite impattate reali (oggi `NessunaVisita`); proposta di gestione delle visite confermate (SV-12 completo) | M06 |
| `operator_id` e anagrafica operatore | M05 |
| Email verificata (nessun invito email, REQ-SEC-002) | W-SEC-005 |
| Primo login, cambio password, scadenza applicata al login (qui solo la regola `credenziale_utilizzabile`); `in_attesa` -> `attivo`; reset password | W-SEC-003 |
| Sessioni persistenti, revoca WebSocket distribuita fra repliche (oggi solo la replica che serve la richiesta; le altre rivalutano a ogni richiesta REST e al nuovo collegamento) | W-SEC-004 |
| Negazione di permessi, eccezioni e deleghe sugli endpoint relativi | W-SEC-001 |
| Audit protetto e append-only (oggi sink su log) | W-SEC-009 |
| Evento outbox di sospensione per i client (solo ambito tenant oggi) | W-SEC-001 / W-HUB-016 / M06 |
| Primo D di ogni azienda inserito da fixture col migrator (provisioning da GP) | M04 (REQ-CFG-001) |
| Catalogo dei codici motivo (oggi pattern `[a-z_]{3,40}`), L13 col titolare, Idempotency-Key sulle POST | M04 e successivi (API-TBD-01) |
| Ruolo DB separato per `credential` | W-SEC-003 |
| Ultimo D, ownership degli account multisede, riattivazione di disattivati (oggi terminali), accesso D alle operazioni di A | TBD-22 / API-TBD-03, prima del rilascio |
| Nessuna notifica `scope_changed` all'Hub quando una PATCH cambia le sedi (le sessioni dell'account si invalidano con `auth_revision`, ma i WebSocket aperti non ricevono l'evento) | W-SEC-004 / W-HUB-016 |
| Un A può dedurre l'esistenza di uno username in sede non propria (409 su duplicato; l'unicità è per azienda) | W-SEC-001 |
| Media type dei corpi di errore nel contratto OpenAPI (`application/json` invece di `application/problem+json`) | agente principale / `frontend-mobile` |
