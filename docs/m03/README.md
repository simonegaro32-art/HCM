# M03 — Sicurezza e multitenancy: record di milestone

Record datato (HCM-15 §9). Stato del lavoro corrente: [`HANDOFF.md`](../../HANDOFF.md). DoR e ordine dei 22 pacchetti: [01_DoR_M03.md](01_DoR_M03.md).

| Campo | Valore |
|---|---|
| Milestone | M03 — Sicurezza e multitenancy (HCM-15 §M03, r.121–133) |
| Prerequisiti | G-M02 firmato il 2026-12-03 |
| Avvio | 2026-12-03, ondata 1 (W-ARC-005) |
| Ambiente | Solo locale e CI, nessun provider (DEC-27) |
| Decisioni del titolare | DEC-27…30 (D-M03-01…04), tutte sull'opzione consigliata, 2026-12-03 |
| Revisione baseline | 1.1, integrità OK sul commit `4632a77` |

## Pacchetti

| Ondata | W | Issue | Stato implementazione | Stato verifica |
|---|---|---|---|---|
| 1 | W-ARC-005 Isolamento multi-tenant | #53 | IMPLEMENTED (PR #54, unita dall'agente) | PASS nel perimetro M03-ondata 1 (CI PR #54; revisione indipendente: 11 rilievi corretti; prova difetto PR #55 rossa). API con sessioni vere da ripetere dopo W-SEC-004 |
| 1 | W-SEC-002 Account | #57 | IMPLEMENTED (PR #58, unita dall'agente) | Verifica parziale: NOT_RUN per la modifica dei permessi (TV-SEC-002, ora coperta da W-SEC-001 in IN_REVIEW) e per visite impattate e proposta di gestione (SV-12 completo, M06). Revisione indipendente: rilievi corretti (sotto) |
| 1 | W-SEC-001 RBAC e permessi individuali | #59 | IMPLEMENTED (PR #60, unita dall'agente) | Verifica parziale: TBD-22 aperto, al massimo PASS parziale di TV-SEC-001. Residui nella sezione dedicata |
| 1 | W-LIF-007 Ruoli e autorizzazioni | — | IMPLEMENTED (branch `claude/w-lif-007-ruoli`, nessuna PR) | IN_REVIEW / NOT_RUN finché non gira la CI; TBD-22 aperto: al massimo PASS parziale di TV-LIF-007 |
| 2 | W-SEC-003 Accesso | — | IMPLEMENTED (PR #63, unita): login con codice azienda incluso (DEC-35) | Verifica parziale come nella sezione dedicata (residui elencati) |
| 2 | W-SEC-004 Sessioni | — | IMPLEMENTED (PR #65, unita) | Verifica parziale come nella sezione dedicata (residui elencati) |
| 2 | W-SEC-006 Sessioni di altri account | — | IMPLEMENTED (PR #67, unita) | Verifica parziale come nella sezione dedicata (residui elencati) |
| 2 | W-SEC-005 Recupero accesso | — | IMPLEMENTED (PR #73, unita) | Verifica parziale come nella sezione dedicata (valori TBD-22 provvisori) |
| 3 | W-SEC-009 Registro di sicurezza e alert | — | IMPLEMENTED (PR #68, unita) | Verifica parziale come nella sezione dedicata (valori D2-D8 provvisori) |
| 3 | W-LIF-008 Storici separati | — | IMPLEMENTED (PR #74, unita): storico operativo di sede separato dall'audit | Verifica parziale come nella sezione dedicata (cambio visita reale: M06) |
| 3 | W-HIS-001 Immutabilità operativa | da aprire | IN_REVIEW (branch `claude/project-thread-20xlia`): trigger di immutabilità e rettifica tracciata | NOT_RUN in CI; locale PASS parziale (sezione dedicata) |
| 4 | W-HUB-016 | #76, #77 | IMPLEMENTED parte 1 (server, PR #76 unita); IN_REVIEW parte 2 (hub, PR #77) | Server: CI PASS. Hub: Vitest 24 PASS, revisione indipendente (3 rilievi corretti); E2E su browser, contrasto AA e tastiera NOT_RUN (U6) |
| 5 | W-APP-011, W-OFF-003, W-OFF-001, W-OFF-002, W-SEC-007, W-SEC-012 | #78-#83 | W-APP-011, W-OFF-003, W-OFF-001, W-OFF-002 IMPLEMENTED (PR #78-#82); W-SEC-007 parte 1 e 2 server IMPLEMENTED (PR #83-#85), parte app IN_REVIEW; W-SEC-012 IN_REVIEW (branch `w-sec-012`, sezione dedicata) | W-SEC-007 parte 1: pytest 1103 PASS; parte 2 server: pytest 1138 PASS, revisione indipendente con 2 rilievi importanti (uno corretto, uno al titolare) |
| 6 | W-SEC-008, W-HIS-003, W-HIS-002, W-SEC-011 | — | W-SEC-008 IN_REVIEW (branch `w-sec-008`, sezione dedicata); W-HIS-003 IN_REVIEW (branch `w-his-003`, sezione dedicata); gli altri NOT_STARTED | W-SEC-008 e W-HIS-003: pytest locale PASS parziale (TBD-13); altri NOT_RUN |

## W-ARC-005 — piano (hcm-plan)

```yaml
stato: READY
work_key: W-ARC-005
milestone: M03
baseline_commit: 4632a77
requisiti: [REQ-ARC-005]
accettazione: [CA-ARC-005-01]
riferimenti:
  - HCM-02:1334-1339 (REQ e CA-ARC-005-01); HCM-02:1846 (INT-16)
  - HCM-15:121-131,391
  - HCM-04:151-171 (SEC-POL-004..007), 417,420,430,431 (SV-01, SV-04, SV-14, SV-15)
  - HCM-07:24 (DAT-003 FK composte), 58-61 (DAT-007 tenant e site), 373 (DAT-019)
  - HCM-08:19,23 (API-002, API-004)
  - HCM-10:21,106,110 (INF-002, INF-010, INF-011)
  - HCM-05:390-392,400 (ARCH-VAL-005/006/007/015)
  - HCM-14:46-52 (TST-004), 194-215 (TST-019, ST-01..18), 506 (TV-ARC-005), 671 (rimozione policy in CI)
  - backend/src/hcm_backend/migrations/versions/0001_integrita_tecnica.py:22,67-75; 0005_ruoli.py:25-31
  - backend/src/hcm_backend/integrity.py:44-46; jobs.py:124,180,219,239; realtime.py:89,115,182-200; allegati.py:156-158; cache.py:5-7
  - tests/rls/test_rls_isolation.py:37-87; tests/rls/fixture_schema.sql:41-43
  - docs/m02/README.md:258,451,470
perimetro_scrittura:
  - backend/src/hcm_backend/
  - backend/src/hcm_backend/migrations/versions/0006_*.py
  - backend/tests/
  - tests/fixtures/
  - tests/rls/ (solo aggiunte)
  - infrastructure/compose/postgres/01_ruoli.sh (ruolo di manutenzione)
  - docs/m03/
prove_previste:
  - TV-ARC-005 / CA-ARC-005-01 (HCM-14:506)
  - TST-019 matrice negativa, parte tenant; ST-01, ST-03, ST-10; SV-04, SV-14; ARCH-VAL-005, ARCH-VAL-015
  - inventario automatico sullo schema reale migrato (RLS forzata, policy USING e WITH CHECK, FK composte, ruoli senza BYPASSRLS)
  - code, oggetti, cache, WS/outbox e push finto senza fuga tra aziende
  - API con autenticatore di prova lato server; errore uniforme problem+json
  - generatore sintetico deterministico
  - PR sintetica che rimuove una policy: CI rossa, chiusa senza unire
tbd_bloccanti: []
rischi:
  - default privileges di 0005 danno UPDATE/DELETE al runtime: registro aziende in sola lettura per il runtime
  - registro aziende non tenant-scoped: policy che mostra al runtime solo la propria azienda
  - ruolo di manutenzione: alternativa A (NOBYPASSRLS, itera le aziende impostando il contesto), nessuna policy speciale
  - set_config fuori transazione: un solo helper che lo rifiuta
  - API completa da ripetere con sessioni vere dopo W-SEC-004: oggi verifica parziale
piano:
  1. Issue, branch, controllo baseline
  2. Migrazione 0006: registro tenant e site con RLS; FK verso tenant sulle tabelle tec_*; downgrade
  3. Ruolo di manutenzione (alternativa A) per relay e riconcilia su tutte le aziende
  4. Modulo unico di contesto tenant, adottato da integrity, jobs, realtime e allegati
  5. Errori fuori azienda uniformi (problem+json)
  6. Generatore sintetico in tests/fixtures/ (2 aziende, 2 sedi ciascuna, nomi omonimi)
  7. Inventario automatico RLS sullo schema reale
  8. Suite negativa cross-tenant (DB, API, code, oggetti, cache, WS/outbox, push finto, pool riusato)
  9. PR sintetica senza una policy: CI rossa, chiusa senza unire
  10. hcm-verify, /security-review, revisione indipendente di domain-architect
  11. Residui e stato in docs/m03/, HANDOFF.md, merge con scripts/hcm_merge_pr.py
```

## W-ARC-005 — evidenze e residui (branch `claude/w-arc-005-isolamento`)

Stato: implementazione IN_REVIEW; verifica NOT_RUN finché non girano la CI (`ci-ok`), `/security-review` e la revisione di `domain-architect` (DEC-26). Gli esiti locali sotto non sostituiscono la CI.

### Cosa è stato fatto

| Punto del piano | Esito | Dove |
|---|---|---|
| 2. Migrazione 0006: `tenant`, `site`, FK tenant, FK composta, downgrade | fatto | `backend/src/hcm_backend/migrations/versions/0006_isolamento_tenant.py` |
| 3. Ruolo di manutenzione, alternativa A | fatto (provisioning compose parziale, vedi residui) | `0006`, `infrastructure/compose/postgres/01_ruoli.sh`, `backend/tests/conftest.py`; `jobs.riconcilia_tutti`, `realtime.relay_tutti` |
| 4. Modulo unico di contesto | fatto | `backend/src/hcm_backend/contesto.py`, adottato da `integrity`, `jobs`, `realtime`, `allegati` |
| 5. Errori uniformi problem+json | fatto per gli errori HTTP (401, 403, 404, 503, 405); 422 e contratto OpenAPI no, vedi residui | `backend/src/hcm_backend/errori.py`, `main.py` |
| 6. Generatore sintetico | fatto | `tests/fixtures/sintetici.py`, `seed.json`, `manifest.json`; `backend/tests/test_dati_sintetici.py` |
| 7. Inventario automatico sullo schema reale | fatto | `backend/tests/test_isolamento_inventario.py` |
| 8. Suite negativa cross-tenant | fatto | `backend/tests/test_isolamento_cross_tenant.py`, `test_contesto.py`, `test_migrazione_0006.py` |
| 9. PR sintetica che toglie una policy | non fatto (spetta all'agente principale); l'equivalente locale è `test_l_inventario_rileva_i_difetti` | — |

### Scelte tecniche

- `tenant` ha RLS abilitata ma non forzata: non ha `tenant_id`, il proprietario (migrator) non serve richieste e deve poterla popolare. Due policy solo SELECT: `tenant_proprio` (runtime, vede solo l'azienda del contesto) e `tenant_elenco` (manutenzione, `USING (true)`, ma con privilegio di colonna solo su `id`). Il runtime non ha INSERT/UPDATE/DELETE (REVOKE esplicito sopra i privilegi predefiniti di 0005).
- La manutenzione non ha policy speciali sui dati di dominio: senza contesto non vede nulla, e itera le aziende con lo stesso helper del runtime. Privilegi minimi: `tec_outbox` SELECT, UPDATE (relay con `FOR UPDATE SKIP LOCKED`), `tec_job` SELECT (riconcilia), `tenant(id)` SELECT. Il guasto di un'azienda non ferma le altre; si registra solo la classe dell'errore.
- Validazione delle FK in 0006: con FORCE RLS anche il proprietario vede solo le righe del proprio contesto, quindi un `ADD FOREIGN KEY` non vedrebbe i tenant_id orfani e passerebbe in silenzio (provato con `test_migrazione_0006`). La migrazione toglie FORCE alle tabelle `tec_*`, aggiunge le FK e lo ripristina nella stessa transazione (DDL transazionale, lock esclusivo). L'inventario conferma FORCE al termine.
- `contesto` accetta un `uuid.UUID` o un principal con `tenant_id` (la `Sessione`), mai stringhe; rifiuta l'UUID nullo, rifiuta di operare fuori transazione e rilegge la variabile subito dopo averla scritta (rileva autocommit o pooler a livello di istruzione). Le firme dei moduli restano `tenant_id: uuid.UUID`: nessun cambio di comportamento. `integrity.imposta_tenant` resta come alias.
- Job: un messaggio con tenant o id malformato (anche UUID nullo) viene rifiutato senza eccezioni e senza retry (`"rifiutato"`); un messaggio con tenant diverso da quello del job trova zero righe per la RLS e non esegue nulla (`"duplicato"`, invariato).
- Allegati: `carica` valida il tenant prima di toccare lo storage. Il parametro `t` del link firmato resta l'unico tenant che arriva dal client: è coperto dall'HMAC del server (provato) e il test sul contratto ne consente la presenza solo con `firma` e `scade`.
- Errori: stesso corpo per "non esiste" e "non tuo" (404 `risorsa_non_disponibile`); firma non valida: 403 `link_non_valido`, indipendente dall'esistenza della risorsa. Titoli fissi, nessun testo di eccezione, nessun id dell'input.
- Inventario: ogni tabella con `tenant_id` deve avere una policy `FOR ALL` con USING e WITH CHECK su `tenant_id` e `hcm.tenant_id` (più severo di `tests/rls`, che accetta policy per comando). La regola DAT-003 "UNIQUE (tenant_id, id)" è imposta sulle tabelle referenziate (`site`, `tec_allegato`); sulle altre tabelle `tec_*` non c'è ancora una FK in ingresso.
- Variabile di contesto: il backend usa `hcm.tenant_id`; la fixture di governance `tests/rls` usa `app.tenant_id` (DoR §1.2.2). Non unificate, per non toccare la fixture di governance: l'inventario reale è in `backend/tests`.
- `site` ha code, name, address, timezone (HCM-07 DAT-007); `coordinates?` e stato non ancora, nessun requisito li usa in W-ARC-005.

### Prove eseguite in locale (PostgreSQL 16.15 e RabbitMQ locali)

| Comando (da `backend/`) | Esito |
|---|---|
| `ruff check . && ruff format --check .` | PASS |
| `mypy` | PASS (55 file) |
| `python -m pytest -q` con `HCM_PG_ADMIN_DSN`, `HCM_BROKER_URL`, `HCM_DB_REQUIRED=1`, `HCM_BROKER_REQUIRED=1` | PASS, 173 test |
| `python -m pytest -q` senza DB né broker | PASS 69, SKIPPED 104 = NOT_RUN |
| `python -m hcm_backend.openapi --check openapi.json` | PASS (contratto invariato) |
| `python -m pytest -q tests/rls` (con `HCM_RLS_REQUIRED=1`) | PASS, 17 test (invariati) |
| `python -m pytest -q tests/harness`, `scripts/check_baseline.sh` | PASS, 118 test; baseline OK |
| Mutazioni locali (filtro tenant tolto dall'Hub e dalla cache) | i test negativi diventano rossi, poi ripristinati |

### Residui (con owner)

| Residuo | Motivo | Owner |
|---|---|---|
| Cablaggio del login di manutenzione in compose (`HCM_DB_MAINT_PASSWORD` in `compose.yaml` ed `env.example`; processo che chiama `relay_tutti` e `riconcilia_tutti`) | Password facoltativa cablata in `compose.yaml` ed `env.example` dall'agente principale nella stessa PR. Resta da fare il processo che chiama `relay_tutti` e `riconcilia_tutti` (worker). Volumi già creati: il ruolo di gruppo va creato a mano prima di applicare 0006 | W successivo che collega il worker (ondata 2) |
| Documentare nell'OpenAPI i corpi problem+json e sostituire il 422 predefinito di FastAPI (che riflette l'input) | Cambia `backend/openapi.json` e quindi `packages/api-types/schema.d.ts`, controllato dal job frontend (`frontend/test/unit/tipi.test.ts`): fuori perimetro | agente principale / `frontend-mobile` |
| Errori 500 non gestiti restano in formato predefinito | Un handler su `Exception` farebbe rilanciare l'eccezione al client di test e non cambia l'isolamento | W-SEC-004 |
| API completa con sessioni vere | L'autenticatore di prova sta sul server; le sessioni arrivano con W-SEC-004; da ripetere allora (HCM-14 TST-019) | W-SEC-004 |
| Push finto | Non esiste un modulo notifiche: il test prova il percorso `outbox -> adattatore` con un dispatcher di prova. Da rifare con il modulo reale e il provider FCM | W-APP-011 / provider |
| Allegati: oggetto in quarantena orfano se il tenant non è nel registro | `carica` scrive prima lo storage e poi il database (comportamento invariato); il tenant inesistente è respinto dalla FK solo dopo | W-SEC-004 / W-ARC-010 |
| `relay_tutti` e `riconcilia_tutti` non sono ancora collegati al worker | Fuori dal perimetro (`worker.py` è lo scheletro); funzioni e test pronti | agente principale |
| PR sintetica senza una policy (CI rossa, chiusa senza unire) | Passo 9 del piano, a carico dell'agente principale | agente principale |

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
- Password temporanea (TBD-22 provvisorio): `secrets`, 20 caratteri senza ambigui, Argon2id, `must_change`, scadenza a 72 h (orologio iniettabile; valida a 72 h esatte, scaduta a 72 h + 1 s). Mostrata una sola volta nella risposta 201 (`no-store`); provato che né password né hash compaiono in log, audit, storico, risposte successive e uscita standard.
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

## W-SEC-001 — evidenze e residui (branch `claude/w-sec-001-permessi`)

Stato: implementazione IN_REVIEW; verifica NOT_RUN finché non girano la CI (`ci-ok`), `/security-review` e la revisione di `domain-architect` (DEC-26). REQ-SEC-001, CA-SEC-001-01, TV-SEC-001, issue #59. TBD-22 resta aperto (catalogo delle chiavi provvisorio): al massimo PASS parziale. Gli esiti locali non sostituiscono la CI.

### Cosa è stato fatto

| Voce | Dove |
|---|---|
| Minori della revisione di W-SEC-002: m1 identità prima della validazione (401 senza ticket; 404 uniforme e audit con `tenant_id` malformato), m2 testo del lock, m3 audit di ogni negazione (401 con attore non verificato, 409, 412, username duplicato) registrato fuori dalla transazione annullata, m4 bersaglio non gestibile = 404 con audit `bersaglio_non_gestibile` (cambio deliberato più restrittivo: prima 403), m5 `EventoAudit.tenant_ref` obbligatorio dall'identità, m6 test AST su tutto `src/hcm_backend/` | commit separati; `main.py`, `errori.py`, `account.py`, `audit.py`, `tests/test_tenant_ast.py`, `test_account_audit_negazioni.py` |
| Catalogo dei permessi (una chiave per ogni PER-004…066 tenant; PER-001…003 fuori tenant), valutazione `consentito(attore, chiave, sede)`, ambiti `ambito_consentito` | `backend/src/hcm_backend/permessi.py` |
| Migrazione 0008: `permission_exception`, `delegation` (RLS forzata, una policy FOR ALL con USING e WITH CHECK, FK composte, CHECK, trigger, REVOKE DELETE, downgrade provato) | `migrations/versions/0008_permessi.py` |
| Servizio e 3 rotte solo-D: `GET …/accounts/{id}/permissions`, `PUT …/permission-exceptions`, `PUT …/delegations` | `permessi_servizio.py`, `main.py` |
| Attore con eccezioni e deleghe riletti a ogni richiesta; `Hub.rivaluta_account`; ambiti `tenant`, `site:<uuid>`, `account:<uuid>` su WebSocket e `/api/v1/eventi` | `identita.py`, `realtime.py`, `main.py` |
| Contratto e tipi rigenerati | `backend/openapi.json`, `packages/api-types/schema.d.ts` |
| Revisione indipendente della PR #60 (2 importanti, 9 minori, nessun bloccante) | I1, I2, m-a…m-i come descritto nelle scelte; commit `W-SEC-001 (revisione)` |
| Prove | `test_permessi_catalogo.py` (confronto con la tabella reale di HCM-04), `test_permessi_db.py`, `test_permessi_api.py`; inventario RLS (`ATTESE` +2) |

### Scelte tecniche

- Decisioni del titolare: DEC-32 (nessuna eccezione `allow`: `permessi.ALLOW_AMMESSI` vuoto; l'`allow` è rifiutato con 403 e, se scritto a mano nel DB, non ha effetto) e DEC-33 (nessun cambio di ruolo sullo stesso account: `permessi.CAMBIO_RUOLO_AMMESSO = False`; il trigger di 0007 resta).
- Valutazione: vero se e solo se l'attore è attivo con revisione coincidente (`carica_attore`), la sede è fra i suoi ambiti attivi, il ruolo ha la chiave di base (S, C, P; A* solo per D) o è un A con delega attiva del tipo giusto su quella sede, e nessun `deny` attivo sulla chiave per quella sede o per tutte. Default nega. C e P restano al codice di dominio.
- Non delegabili: PER 4, 8, 13, 15, 16, 17, 19, 57–60 e le operazioni vietate (050, 064–066): 403 `non_delegabile` con qualunque effetto. La delega configurazione copre solo PER 52–56, GDPR solo 61–63 (invariante testato).
- `deny` solo su chiavi che il ruolo del bersaglio ha di base, esclusi recupero, sessioni e credenziali proprie (422 `deny_non_ammesso`, nome del campo fisso). Un A con `deny` su `account.ordinari.gestire` riceve 403 su tutte le rotte account (per sede: le sedi con deny escono dall'ambito di gestione); la tabella di verità di W-SEC-002 è invariata.
- Regole di concessione: solo D (A e O: 403 `ruolo_non_consentito` prima di leggere il bersaglio); mai su se stessi (`auto_escalation`); eccezioni solo su A e O, deleghe solo su A, D bersaglio 403 `bersaglio_non_ammesso`; sedi negli ambiti di bersaglio e D (`ambito_insufficiente`); bersaglio multisede coperto in parte: 403 (nessun potere cross-scope, come W-SEC-002); nessuna sede in comune: 404; disattivato 409, sospeso ammesso; `If-Match` sulla `version` dell'account (428/412) con lock `FOR NO KEY UPDATE`. I PUT sostituiscono l'insieme attivo (diff, idempotenti), max 100 voci, duplicati e chiavi ignote 422 senza valori.
- Revoca effettiva: una riduzione (deny aggiunto, delega revocata, sede tolta) incrementa `auth_revision` e `version` nella stessa transazione: vecchi ticket 401 su REST, `/eventi` e nuove connessioni WebSocket; una concessione incrementa solo `version`. Dopo il commit le connessioni locali dell'account il cui ticket ha una revisione precedente si chiudono (`session_revoked`, come `revoca_account`): il vecchio ticket non vale più nemmeno per la connessione aperta (I2). `Hub.rivaluta_account` resta per le riduzioni senza avanzamento di revisione (toglie gli ambiti non più consentiti con `scope_changed`). Anche la PATCH che cambia le sedi rivaluta il WebSocket (chiude il residuo di W-SEC-002). Una sottoscrizione verifica l'ambito due volte, la seconda sotto il lock della connessione subito prima di aggiungerlo: la rivalutazione prende lo stesso lock dopo il commit, quindi non resta alcuna finestra fra controllo e aggiunta.
- Ambiti: `tenant` solo il D che copre tutte le sedi dell'azienda (m-d; `Attore.sedi_azienda`, fail closed se non caricate); `site:` D e A con quella sede attiva; `account:` solo il proprio; il resto negato; forma canonica dell'UUID. L'autenticatore resta in AND (per le sessioni con account vale anche `permessi.ambito_consentito` sull'attore riletto dal DB).
- Sede tolta (PATCH): nella stessa transazione si revocano le deleghe e gli `allow` su quella sede; riassegnarla non li fa rivivere. **Deviazione dal piano (più restrittiva):** i `deny` NON si revocano alla rimozione della sede, altrimenti un A pari grado potrebbe cancellare un limite imposto dalla Direzione togliendo e riassegnando la sede; il D li toglie con la sostituzione dell'insieme.
- Audit per voce: `permessi.eccezione.concessa|revocata`, `permessi.delega.concessa|revocata`, `permessi.lettura`, con `object_code` (tipo di delega, oppure `<chiave>:<allow|deny>` per le eccezioni: l'effetto non è un motivo, `reason_code` resta vuoto, m-e); negazioni con `reason_code` fisso (`sessione_non_valida` con `attore_verificato=False`, `ruolo_non_consentito`, `auto_escalation`, `bersaglio_non_ammesso`, `non_delegabile`, `eccezione_non_ammessa`, `deny_non_ammesso`, `ambito_insufficiente`, `permesso_negato`, `bersaglio_disattivato`). Sempre `tenant_ref` dall'identità.
- Trigger di 0008: all'INSERT il bersaglio è un A (per le eccezioni anche un O, mai un D), non disattivato, con la sede fra i suoi ambiti attivi, e chi concede è un D attivo, nessun inizio futuro; all'UPDATE è ammessa solo la revoca, con `revoked_by` un D attivo oppure un A attivo (solo per una riduzione: delega o `allow`, mai un `deny`; mai un O) e `revoked_at` non futuro (m-b; `_revoca_per_sede` usa `now()` del database). Il rifiuto 23514 del trigger non è un 500: concedente non più D attivo = 401, altra invariante = 409 `stato_cambiato` (m-g). Nessuna funzione SECURITY DEFINER.
- Deny su sede fuori mandato (I1): il PUT tocca solo le righe senza sede o con sede negli ambiti del D che lo esegue; un D con mandato su S1 che invia `[]` non revoca né vede un deny su S2 (sede tolta al bersaglio), che resta attivo anche se S2 viene riassegnata. Il D che vede quel deny nel GET può rinviarlo tale e quale (200, nessun cambio); una voce NUOVA resta limitata alle sedi del bersaglio (403 `ambito_insufficiente`).
- Revisione 2 (6 minori, OK al merge): (1) il trigger ammette a un A la revoca di una delega o di un `allow` solo se il bersaglio non ha più un ambito attivo su quella sede (la PATCH revoca prima l'ambito, poi i permessi); (2) il rifiuto per «concedente o revocante non più attivo» porta `HINT = 'concedente_non_attivo'` e il backend lo mappa a 401 senza leggere il testo del messaggio (`account.esegui_protetto`), ogni altra invariante 409 `stato_cambiato`; (3) `_revoca_per_sede` usa la stessa mappatura: durante la PATCH mai 500; (4) gli eventi `permessi.eccezione.revocata` della PATCH hanno `object_code` `<chiave>:allow`, come il PUT; (5) `Hub.rivaluta_account` prende `c.lock` anche nel ramo che chiude per revisione superata; (6) CHECK `revoked_at >= effective_from` (eccezioni) e `>= granted_at` (deleghe). Test DB diretti e API per ognuno (tranne il lock del punto 5, senza test dedicato).
- Un A che toglie una sede può revocare con la PATCH le deleghe Direzione su quella sede e gli `allow` (m-f): è solo una riduzione, voluta; non può mai togliere un `deny` né concedere.
- `permessi.eccezioni.gestire` si verifica anche con corpo vuoto e le deleghe in revoca richiedono la chiave della loro delega (m-a).
- Tenant del percorso diverso con ticket valido: 404 uniforme e audit `tenant_diverso` anche con JSON malformato (m-c); resta 422 solo con il proprio tenant e un ticket di revisione precedente o sospeso (nessun accesso al database nel gestore).
- Modulo `permessi_servizio.py` aggiunto accanto a `permessi.py` (il servizio importa `account`, che a sua volta usa il catalogo: un solo file avrebbe creato un ciclo di import).

### Cambi agli attesi dei test esistenti (nessun indebolimento)

| Test | Cambio | Motivo |
|---|---|---|
| `test_a_non_gestisce_i_direzione` | 403 → 404 uniforme (+ audit `bersaglio_non_gestibile`, controllo positivo D e creazione di un D da A ancora 403) | m4, cambio deliberato più restrittivo |
| `test_i5_audit_negato_…` | motivo atteso `bersaglio_non_gestibile` (e 404) al posto di `ruolo_non_consentito` per A su D | m4 |
| `test_audit_successi_e_negazioni_senza_dati_personali` | insieme dei campi + `tenant_ref`, `attore_verificato`, `object_code` (e asserzione su `tenant_ref`) | m3, m5, W-SEC-001 |
| `test_sospensione_ha_effetto_subito_sessione_e_websocket` | ambito di un O: `account:<sé>` al posto di `tenant` | `tenant` è riservato a D (piano); stesso significato (sospensione immediata) |
| `AutenticatoreProva.consentito` (tests) | accetta anche `site:` e `account:` | l'autorizzazione degli ambiti è ora in `permessi` |
| `test_revoca_della_sede_riduce_il_websocket…` (rinominato `…chiude_il_websocket…`) | dopo la PATCH l'evento atteso è `session_revoked` e non `scope_changed` | I2: la revisione avanza, la connessione con il vecchio ticket si chiude |
| `test_ambiti_ws_ed_eventi_…` | `tenant` per un D con una sola sede di due: 403 (prima 200); D con tutte le sedi: 200 (test nuovo) | m-d |
| `test_sostituzione_e_un_diff_…` | `object_code` `<chiave>:deny` al posto di `reason_code` `deny` | m-e |
| `test_integrity`, `test_migrazione_0007` | ultima migrazione 0008; 0007 risale a `0007` invece di `head` | nuova migrazione |
| `test_isolamento_inventario` | `ATTESE` +2 tabelle | solo aggiunta |

### Prove eseguite in locale (PostgreSQL 16 e RabbitMQ locali)

| Comando | Esito |
|---|---|
| `ruff check .`, `ruff format --check .`, `mypy` (da `backend/`) | PASS |
| `python -m pytest -q` con `HCM_PG_ADMIN_DSN`, `HCM_BROKER_URL`, `HCM_DB_REQUIRED=1`, `HCM_BROKER_REQUIRED=1` | PASS, 480 test |
| `python -m hcm_backend.openapi --write` poi `--check` | PASS |
| Node 22.23.5, `npm ci --ignore-scripts`, `genera-tipi`, `verifica-tipi`, `npm test` | PASS (5 test) |
| `python -m pytest -q tests/rls` (`HCM_RLS_REQUIRED=1`) | PASS, 17 test |
| `tests/harness`, `scripts/check_baseline.sh`, gitleaks | PASS (118 test; baseline OK; nessuna fuga) |
| Mutazioni locali: deny ignorato in `consentito`; controllo `non_delegabile` tolto | i test diventano rossi (5 e 30 fallimenti), poi ripristinati |

### Residui (non PASS)

| Residuo | Owner |
|---|---|
| Catalogo delle chiavi e composizione dei permessi ordinari D (TBD-22); TV-SEC-001 al massimo PASS parziale | titolare / HCM-07/08 |
| Matrice sulla UI | M04 / W-HUB-016 |
| Statistiche, GDPR e configurazione delegate reali (oggi solo la valutazione `consentito`, nessuna rotta) | M10, W-SEC-011, M04 |
| L13 col titolare | titolare |
| Revoca dei WebSocket fra repliche (oggi solo la replica che serve la richiesta, più l'aumento di revisione) | W-SEC-004 |
| Job ed esportazioni dell'utente (non esistono ancora) | M04, M10 |
| ~~`deny` per sede rimasto attivo dopo la rimozione della sede (deviazione sopra): conferma~~ **CHIUSO da DEC-34** (2026-12-03): i `deny` restano e tornano in vigore con la sede riassegnata; li toglie solo una Direzione con mandato su quella sede | chiuso |
| Ticket di revisione precedente o account sospeso, tenant del percorso uguale e JSON malformato: 422 invece di 401 (nessun dato esce) | W-SEC-004 |
| Nessuna rilettura del database a ogni consegna di evento fra repliche (la docstring ora lo dice): le altre repliche rivalutano a ogni richiesta REST, collegamento e sottoscrizione | W-SEC-004 |
| Audit ancora su log (non protetto né append-only) | W-SEC-009 |

## W-LIF-007 — evidenze e residui (branch `claude/w-lif-007-ruoli`)

Stato: implementazione IMPLEMENTED (solo test di accettazione; nessun codice di prodotto modificato: nessun test ha rivelato difetti); verifica IN_REVIEW / NOT_RUN finché non gira la CI (`ci-ok`). REQ-LIF-007, CA-LIF-007-01, TV-LIF-007, HCM-04 SV-04. Per DEC-32 in v1 non esistono eccezioni `allow`: l'«eccezione consentita» della CA è un `deny` concesso dalla Direzione oppure una delega `gdpr`/`configurazione` per sede. TBD-22 resta aperto: al massimo PASS parziale. Gli esiti locali non sostituiscono la CI.

### Mappa CA → test (`backend/tests/test_lif_007_ruoli.py`, ruolo applicativo reale, RLS forzata)

| Frase della CA | Test | Cosa prova |
|---|---|---|
| accesso o modifica fuori sede | `..._accesso_e_modifica_fuori_sede_404_uniforme` (A e D con mandato limitato) | GET, PATCH, sospensione, riattivazione, disattivazione di un account di un'altra sede: 404 identico a un id ignoto, nessun effetto, audit `bersaglio_fuori_ambito`; elenco e filtro per sede non lo rivelano |
| idem (account multisede coperto in parte) | `..._modifica_di_account_multisede_coperto_in_parte_403` (A e D) | lettura con le sole sedi proprie, modifiche 403 `non_consentito`, nessuna fuga della sede esterna |
| idem (ruolo senza potere) | `..._ruolo_senza_potere_di_gestione_403` | O: 403 su ogni rotta |
| accesso o modifica fuori azienda | `..._con_altro_tenant_nel_percorso_404_uniforme` (A e D) | elenco, creazione, lettura, modifiche, permessi, eccezioni e deleghe con `tenant_id` altrui: 404 `risorsa_non_disponibile` uniforme, nessun dato, nessun effetto, audit `tenant_diverso` nell'azienda dell'attore |
| delega di statistiche | `..._chiavi_statistiche_per_057_060_non_delegabili_nel_catalogo`; `..._eccezione_su_statistiche_e_audit_403_non_delegabile` (4 chiavi PER-057…060 × `deny`/`allow`); `..._nessun_tipo_di_delega_da_accesso_alle_statistiche` (per ogni tipo); `..._delega_di_statistiche_nemmeno_nel_database` | 403 `non_delegabile` per ogni effetto; nessun tipo di delega copre le chiavi; un tipo di delega «statistiche» o «audit_sicurezza» è 422 (enum chiuso, non 403: la delega non porta una chiave) e il CHECK del database lo rifiuta |
| eccezione consentita e sua revoca | `..._eccezione_deny_concessa_dalla_direzione_e_revocata` | deny su un A: 403 su tutte le rotte account, vecchio ticket 401; revoca via PUT: concessione (nessun cambio di revisione), il ticket emesso con il deny torna a funzionare, il ticket precedente resta 401 |
| idem (delega) | `..._delega_per_sede_concessa_e_revocata` (gdpr e configurazione) | `consentito` vero sulla sede delegata, falso sull'altra e sull'altro tipo; revocata: falso, `auth_revision` +1, vecchio ticket 401, nuovo ticket valido |
| idem (chi concede) | `..._solo_la_direzione_concede_e_revoca_eccezioni_e_deleghe` | A e O non concedono né revocano: 403 `ruolo_non_consentito`, nulla cambia |
| audit | `..._audit_di_concessione_revoca_e_negazioni_senza_dati_personali` | concessione e revoca di eccezione e delega, e una negazione per ogni frase, con codici fissi, `tenant_ref` e nessun nome o username |

### Residui (non PASS)

| Residuo | Owner |
|---|---|
| Catalogo delle chiavi (TBD-22): TV-LIF-007 al massimo PASS parziale | titolare / HCM-07/08 |
| Verifica sulla UI (schermate di ruoli e permessi) | M04 / W-HUB-016 |
| Statistiche reali: oggi si prova solo la negazione sulle chiavi del catalogo, nessuna rotta di statistiche esiste | M10 |
| La delega non ha rotte che la consumino (gdpr, configurazione): provata con `permessi.consentito` sull'attore ricaricato dal database | M04, M10, W-SEC-011 |
| Un tipo di delega statistiche è negato con 422 di validazione e non con 403 `non_delegabile` (comportamento di W-SEC-001, non modificato) | revisione |

## W-SEC-003 — evidenze e residui (branch `claude/w-sec-003-accesso`)

Stato: IN_REVIEW, senza PR. REQ-SEC-003, CA-SEC-003-01, TV-SEC-003 (HCM-14), ST-05, SV-09/SV-10 (HCM-04). **Login: codice azienda + username + password (DEC-35, scheda del titolare 2026-12-04)**: `POST /api/v1/auth/login` è implementata; `company_code` è l'unico campo d'azienda ammesso in tutta l'API, solo nel corpo di quella rotta. Gli esiti locali non sostituiscono la CI.

### Cosa è stato fatto

| Voce | Dove |
|---|---|
| DEC-34 (deny per sede, chiude il residuo di W-SEC-001) | `docs/DECISIONI.md` |
| Dipendenza `cryptography` 50.0.2 (AES-256-GCM e HKDF; Apache-2.0 OR BSD-3-Clause; attestazioni PyPI verificate; registro conforme) | `requirements.*`, `project/dependencies.toml` |
| Migrazione 0009: `totp_credential`, `auth_challenge`, `auth_throttle` (RLS forzata, una policy FOR ALL, FK composte, trigger di invarianti, downgrade provato) e 10 funzioni `auth_*` | `migrations/versions/0009_autenticazione.py` |
| Password: NFKC, 12-1024, niente controlli, lista di comuni offline, sequenze/ripetizioni/righe di tastiera, mai lo username | `password.py`, `password_comuni.py` |
| TOTP RFC 6238 (SHA1, 6 cifre, 30 s, finestra ±1, anti-replay atomico), segreto AES-256-GCM con AAD tenant+account e chiavi ruotabili | `totp.py` |
| Ticket HMAC `v1.` a 15 minuti, chiave da ambiente con rotazione | `ticket.py` |
| Servizio: limitazione prima di Argon2, un Argon2 per ramo con hash fittizio, 401 uniforme, sfide monouso, primo accesso `in_attesa`→`attivo`, TOTP obbligatorio se attivo, `auth_revision`+1 | `autenticazione.py` |
| Rotte: `auth/login` (DEC-35), `auth/totp/verify`, `auth/password/initial-change`, `me/password/change`, `me/totp/setup|activate|disable`, `tenants/{id}/accounts/{id}/reset-password` (If-Match, chiavi PER-008/009) | `main.py`, `account.py`, `permessi.py` |
| Configurazione fail-closed: `HCM_TICKET_CHIAVE`, `HCM_TOTP_CHIAVE` (min 32 byte, distinte, obbligatorie in staging/produzione) e `*_PRECEDENTI` per la rotazione | `config.py` |
| Contratto e tipi rigenerati (`--check`, `genera-tipi`, `verifica-tipi`, `npm test`) | `backend/openapi.json`, `packages/api-types/schema.d.ts` |
| Prove | `test_totp.py`, `test_password_politica.py`, `test_ticket.py`, `test_migrazione_0009.py`, `test_autenticazione_servizio.py`, `test_autenticazione_api.py`, `test_autenticazione_reset.py`, `auth_ambiente.py` |

### Scelte tecniche

- Separazione delle credenziali, R-B (funzioni SECURITY DEFINER) invece di R-A (ruolo e pool di login distinti). `credential` e `totp_credential` non hanno alcun privilegio per `hcm_runtime`; si accede solo con funzioni `auth_*` del migrator, con `search_path=pg_catalog, pg_temp`, tenant preso dal contesto (nessun parametro d'azienda), EXECUTE solo al runtime. Motivo: R-A richiede un secondo ruolo e un secondo pool da predisporre in compose, `01_ruoli.sh`, CI e produzione, fuori dal perimetro. Limite dichiarato: SQL arbitrario eseguito col ruolo del runtime può chiamare le funzioni per un account noto (in contesto della propria azienda). R-A resta come irrigidimento futuro.
- Limitazione: prenotazione prima della verifica, in una transazione propria già committata, con blocco di riga in ordine account poi origine (nessun deadlock, richieste parallele non superano il limite). 5 tentativi liberi, poi 1, 2, 4... fino a 900 s; il contatore decade dopo un'ora di quiete; per origine 20 fallimenti ogni 10 minuti con rimborso al successo. Chiavi = HMAC dell'username normalizzato (esistente o no) e dell'origine. Bloccato = 429 con `Retry-After`, anche con password giusta e senza chiamare Argon2.
- Sfide: token = uuid azienda (16 byte) + 32 byte casuali, base64url, 64 caratteri; nel DB solo lo SHA-256. L'azienda nel token sceglie solo il contesto RLS. Tipi `totp` e `password_change`, 10 minuti, monouso, 5 tentativi, legate a `auth_revision`; una nuova sfida annulla la precedente dello stesso tipo.
- Ticket provvisorio: precursore delle sessioni di W-SEC-004 (cookie e refresh). Payload solo identificativi opachi; l'identità si rilegge dal DB a ogni richiesta (W-SEC-002).
- Lista password comuni: scritta a mano (basi minime), perché non è stata trovata una lista con licenza chiara da portare offline. Residuo TBD-25.

### Cambi agli attesi di test esistenti (solo conseguenze volute)

`test_integrity.py`, `test_permessi_db.py`: versione di testa 0010 (anche `test_migrazione_0009.py`). `test_isolamento_inventario.py`: solo `ATTESE` (tre tabelle nuove). `test_account_db.py`: privilegi su `credential` (nessuno, per R-B); i test RLS/FK della credenziale girano col migrator perché il runtime non la tocca più; rimossa la verifica positiva di UPDATE sulla credenziale. `test_configurazione.py`: le impostazioni valide includono le due chiavi. Nessun test negativo né di isolamento indebolito (`test_isolamento_cross_tenant.py` non toccato). `test_dati_sintetici.py`: il conteggio delle aziende esclude l'azienda segnaposto di 0010 (`WHERE code <> '_segnaposto'`): stesso controllo, due aziende caricate. `test_tenant_ast.py`: eccezione nominata DEC-35 (vedi sotto); nessun controllo esistente allentato.

### Login con codice azienda (DEC-35)

- `POST /api/v1/auth/login` con `{company_code, username, password}`: esiti 200 `authenticated` (ticket), `password_change_required` o `totp_required` (sfida), 401 uniforme `credenziali_non_valide`, 429 con `Retry-After`; `no-store`.
- Risoluzione: migrazione 0010, funzione `login_azienda_per_codice(text)` (SECURITY DEFINER, `search_path` fisso, EXECUTE solo al runtime). Riceve il codice normalizzato (NFKC, minuscolo, formato `[a-z0-9][a-z0-9._-]{0,62}`) e restituisce una sola riga: l'id dell'azienda se attiva, altrimenti l'id di un'azienda segnaposto con `attiva = false`. Il codice non rivela se un'azienda esiste: ignota, disattivata e formato impossibile hanno lo stesso percorso.
- Azienda segnaposto: riga `tenant` disattivata (codice `_segnaposto`, senza account né dati) che dà un `tenant_id` valido alla limitazione dei codici ignoti o disattivati (la tabella dei contatori ha la FK verso `tenant`). Chiave di limitazione: codice normalizzato + username (HMAC); stesso Argon2 fittizio e stesso schema 5 liberi poi attesa crescente di una azienda vera; origine limitata a 20 fallimenti per 10 minuti nella partizione del segnaposto.
- Contesto: l'id risolto è l'unica fonte del contesto RLS della transazione di login (eccezione a «contesto solo dall'identità», DEC-35); dopo il login tutto torna a ticket e sfide autenticate.
- Guardia (DEC-35): `test_tenant_ast.py` ha un'eccezione esplicita e nominata `(autenticazione.py, RichiestaLogin, company_code)`, non una rinomina; `test_tenant_login_eccezione.py` legge il contratto OpenAPI e prova che nessun'altra rotta ha parametri o campi d'azienda (salvo il `tenant_id` di percorso di DEC-31) e che le rotte pubbliche rifiutano un campo d'azienda in più.
- Prove (`test_autenticazione_api.py`): stesso username in due aziende, nessuna interferenza di accessi e limitazione; azienda ignota = disattivata (anche con password giusta) = codice impossibile = password errata (stato, corpo, intestazioni); 429 uniforme; ticket di A sul percorso di B = 404; il client non sceglie l'azienda con query o intestazioni; primo accesso completo (login, cambio iniziale, ticket, rotta tenant); login con TOTP; audit, log e uscita senza username, codice, password o ticket.
- Limite noto: la tabella dei contatori cresce con codici inventati nella partizione del segnaposto (limitata dall'origine); la pulizia è nel residuo già elencato.

### Prove eseguite in locale (PostgreSQL 16 e RabbitMQ locali, ruolo applicativo reale)

| Prova | Esito |
|---|---|
| `pytest` completo con `HCM_DB_REQUIRED=1 HCM_BROKER_REQUIRED=1` | 701 passed (con DEC-35 e revisione del login) |
| `tests/rls` con `HCM_RLS_REQUIRED=1` | 17 passed |
| `tests/harness` | 118 passed |
| ruff check/format, mypy | puliti |
| `openapi --check`, `genera-tipi`, `verifica-tipi`, `npm test` | OK (5 test) |
| `check_baseline.sh`, `check_dependency_registry.py`, gitleaks | OK |
| `check_supply_chain` (Scorecard) | NOT_RUN in locale: l'host è bloccato dal proxy; lo copre la CI |

### Residui (non PASS)

| Residuo | Note / owner |
|---|---|
| Reset del TOTP perso o smarrito (`reset-totp`, con verifica dell'identità) | **Implementato in W-SEC-005** (vedi sezione); resta la procedura di verifica dell'identità, del titolare. Testo originale: owner W-SEC-005 (recupero), da chiudere prima del rilascio (nessun rilascio senza una via di recupero del secondo fattore). Oggi non implementato: chi ha perso il secondo fattore non ha una via; la disattivazione richiede password e codice validi |
| Sessioni, cookie, refresh, logout | W-SEC-004; il ticket HMAC è provvisorio |
| Recupero via e-mail | Implementato in W-SEC-005 (email finta, DEC-27) |
| Un WebSocket aperto resta aperto oltre i 15 minuti del ticket | Il ticket si verifica solo all'apertura; chiusura per scadenza e rinnovo sono di W-SEC-004 (sessioni). Le revoche di revisione (cambio password, reset, sospensione, TOTP) lo chiudono subito sulla replica che le esegue |
| Audit protetto e immutabile | W-SEC-009; oggi sink log; l'origine non è nell'audit |
| Righe `auth_throttle` e sfide scadute non ripulite | Job di pulizia da pianificare |
| Origine dietro proxy | `request.client.host`: dietro un proxy serve la gestione di `X-Forwarded-For` fidata (INF) |
| Rotazione delle chiavi azzera i contatori di limitazione | Le chiavi HMAC derivano dal segreto del ticket |
| Chiavi delle sfide e dei ticket: la rotazione invalida le sfide in corso | La chiave del MAC delle sfide deriva da `HCM_TICKET_CHIAVE` e non ha precedenti: le sfide aperte (10 minuti) si rifanno dopo una rotazione |
| `docker compose config` completo e `compose_smoke.sh` non eseguiti in locale | `compose config -q` con valori finti è OK; lo smoke richiede l'intero stack e gira in CI |
| Lista password comuni minima | TBD-25 |

### Revisione indipendente 1: rilievi corretti

| Rilievo | Correzione | Prova |
|---|---|---|
| B1 (bloccante) TOCTOU su stato e `auth_revision` | La sfida si legge con `FOR NO KEY UPDATE OF c, a`: blocca anche la riga account. Cambio password, attivazione e disattivazione TOTP bloccano l'account prima di rileggere l'attore. Tutti gli `UPDATE` di `auth_revision` sono condizionati a `status` e revisione attesi (`_avanza`): con 0 righe la transazione si annulla (401, o 401 uniforme per la sfida). Anche la riscrittura dell'hash al login blocca la riga | `test_autenticazione_servizio.py`: disattivazione e reset concorrenti, nella finestra fra le due transazioni, per `initial-change`, `/me/password/change`, attivazione e disattivazione TOTP, con la transazione concorrente confermata subito e con la transazione concorrente ancora aperta (la seconda attende il blocco). Mai un account disattivato riportato ad attivo, mai una password o un TOTP sovrascritti |
| I1 WebSocket | `me_password_change`, `me_totp_activate`, `me_totp_disable` chiamano `hub.revoca_account` dopo il commit (come reset e sospensione) | `test_autenticazione_api.py`: i WebSocket aperti ricevono `session_revoked` e si chiudono dopo le tre operazioni |
| I2 password corrente | `/me/totp/activate` richiede `current_password` (Argon2, stessa limitazione, 429 anche con la password giusta; il codice non si consuma se la password è errata). Come per `disable` e `/me/password/change`, la password errata dà 403 `password_corrente_non_valida`, non un 401: il 401 resta riservato a ticket e sfide non validi | `test_attivazione_totp_password_errata_e_limitata_*`, API |
| I3 token di sfida | Formato `azienda \|\| casuale \|\| MAC` (HMAC-SHA256 troncato a 16 byte, chiave derivata da `HCM_TICKET_CHIAVE` con etichetta `sfida`), 86 caratteri, forma canonica. Il MAC si verifica a tempo costante prima di impostare il contesto: un prefisso alterato dà 401 senza contesto e senza audit con il tenant di un'altra azienda | `test_token_con_prefisso_alterato_*`, `test_token_valido_per_un_altra_chiave_non_vale` |
| I4 DEC-34 | Resta; indicata la scheda di decisione del titolare del 2026-12-03 | `docs/DECISIONI.md` |
| Minori | `auth_totp_ricifra` solo se attivo e con `key_version` diversa; `auth_cred_crea`/`imposta` accettano solo hash `$argon2id$`; `initial-change` ricontrolla `temp_expires_at`; `hash_fittizio` calcolato all'avvio del servizio; riferimento di commento in `test_account_db.py` corretto; `HCM_TICKET_CHIAVE` e `HCM_TOTP_CHIAVE` (e precedenti) in `compose.yaml`, `env.example` e `compose_smoke.sh` (valori casuali generati al volo, controllati anche contro la presenza nei log) | `test_migrazione_0009.py`, `test_cambio_iniziale_ricontrolla_la_scadenza_*`, `test_l_hash_fittizio_*`; `docker compose config -q` con valori finti |

### Revisione indipendente del login: rilievi corretti

| Rilievo | Correzione | Prova |
|---|---|---|
| B1 (bloccante) enumerazione dei codici dal limite d'origine | Nel ramo dei codici ignoti o disattivati la partizione è quella del segnaposto, condivisa: ora sia la chiave dello username sia quella dell'**origine** includono il codice normalizzato (`codice/origine`), quindi ogni codice inventato ha il suo contatore, come la partizione di un'azienda vera | `test_limite_d_origine_uguale_per_codici_ignoti_e_attivi` (stesse 25 risposte per un'azienda attiva e per un codice ignoto: 20 × 401 poi 429; dopo l'esaurimento, un altro codice ignoto e un'azienda attiva rispondono 401; l'accesso vero riesce) e `test_origine_esaurita_su_azienda_attiva_non_cambia_le_risposte_per_gli_ignoti` |
| I1 prove della 0010 | `test_migrazione_0010.py`: EXECUTE solo al runtime (non PUBLIC, non manutenzione); `prosecdef`, `search_path` fisso, proprietario non superutente e senza BYPASSRLS; la manutenzione non vede il segnaposto e vede le aziende vere; nel contesto del segnaposto nessun account, sede o ambito; risultati della funzione per codice attivo, disattivato, ignoto, vuoto, `_segnaposto` e maiuscole; downgrade e risalita con contatori del segnaposto presenti. CHECK `account_non_segnaposto` e `site_non_segnaposto`: nessuna riga con il `tenant_id` del segnaposto | idem |
| I2 unicità del codice | Indice UNIQUE su `lower(code)` in 0010 (il downgrade lo elimina). I dati sintetici esistenti non lo violano | `test_codice_unico_a_meno_delle_maiuscole`; suite completa |
| Minori | Il commento iniziale di 0010 spiega che il proprietario aggira la RLS (non forzata) su `tenant` e per questo la funzione restituisce solo `(id, attiva)`; `test_dati_sintetici.py` verifica che il segnaposto ci sia esattamente una volta | `test_dati_sintetici.py` |

Nota: il ramo dei codici ignoti o disattivati esegue una transazione in meno dell'azienda attiva (nessuna ricerca dell'account); il costo è trascurabile rispetto ad Argon2, eseguito in entrambi i rami, ma non è provato con misure di tempo.


## W-SEC-004 — evidenze e residui (branch `claude/w-sec-004-sessioni`)

REQ-SEC-004, CA-SEC-004-01 (HCM-02), TV-SEC-004 (HCM-14), SEC-POL-010/011 (HCM-04), HCM-07 `session`, HCM-08 API-006. Parte dalla testa di W-SEC-003 (migrazione 0010).

### Cosa è stato fatto
- **Migrazione 0011** `session`: `tenant_id` con FK, RLS abilitata e forzata, una policy FOR ALL con USING e WITH CHECK, FK composta verso `account`, UNIQUE `(tenant_id, id)`, indice delle sessioni attive; il runtime ha SELECT, INSERT, UPDATE (nessun DELETE, la storia resta); la manutenzione nessun privilegio. Trigger `session_invarianti`: identità, tipo di client, emissione e scadenza assoluta non cambiano mai (la scadenza non si estende), revisione e generazione non diminuiscono (la generazione avanza di uno), una sessione revocata non cambia. Del refresh token resta solo il digest SHA-256 (corrente e precedente). Downgrade: elimina tabella e funzione (le sessioni si perdono: gli utenti rifanno l'accesso); nessuna tabella precedente è toccata.
- **`sessioni.py`**: emissione a flusso di accesso completato, nella stessa transazione dell'esito (login, `totp/verify`, `password/initial-change`); rinnovo del refresh con rotazione sotto `FOR UPDATE`, grazia di 60 s (il token precedente ruota senza revoca), riuso rilevato (oltre la grazia o più vecchio): revoca `refresh_reuse` committata, audit `auth.refresh_reuse`, 401 uniforme; logout idempotente (anche con il solo refresh a ticket scaduto); elenco e revoca delle proprie sessioni (404 uniforme per sessioni altrui, inesistenti o già chiuse); revoca delle altre. Formato del refresh `azienda(16) || sessione(16) || generazione(4) || casuale(32) || MAC(16)`, base64url di 112 caratteri, MAC verificato a tempo costante prima di usare qualunque campo e prima del contesto, chiavi precedenti accettate (`HCM_TICKET_CHIAVI_PRECEDENTI`).
- **Verifica a ogni richiesta**: il ticket porta `p` + id sessione; `identita.carica_attore` controlla nello stesso contesto RLS che la sessione esista, non sia revocata, non abbia superato i 30 giorni assoluti e abbia la stessa `auth_revision` dell'account (JOIN con `account`). Nessuna scadenza per inattività (SEC-POL-010); `last_activity_at` si aggiorna al massimo ogni 5 minuti. Cambio password, attivazione e disattivazione TOTP aumentano la revisione: la sessione corrente la segue (ticket riemesso, refresh invariato) e le altre decadono.
- **Autenticazione come dipendenza** (`sessione_da_richiesta`): ticket Bearer, oppure cookie `__Host-hcm_at`. Un'intestazione Authorization non valida non ripiega sul cookie. Con i cookie, sulle richieste che modificano: Origin in lista (`HCM_WS_ORIGINI`, usata anche per il web) e `X-CSRF-Token` (HMAC legato alla sessione); 403 altrimenti. Il gestore `prima_della_validazione` usa la stessa funzione (cookie compresi).
- **Client**: `X-HCM-Client: web` seleziona il client web (cookie `__Host-hcm_at`, `__Host-hcm_rt` HttpOnly, `__Host-hcm_csrf` leggibile; tutti Secure, SameSite=Strict, Path=/, senza Domain; nessun token nel corpo). Senza l'intestazione si resta nel modo Bearer (Android e API): ticket e `refresh_token` nel corpo, tipo `android`. Un refresh di un tipo non vale per l'altro.
- **Rotte nuove**: `POST /auth/refresh`, `POST /auth/logout` (204), `GET /me`, `GET /me/sessions`, `DELETE /me/sessions/{session_id}` (204), `POST /me/sessions/revoke-others`. Contratto OpenAPI e `packages/api-types/schema.d.ts` rigenerati.
- **WebSocket legato alla sessione**: mai il ticket nell'URL (con `?ticket=` la connessione è chiusa 1008, anche se il ticket è valido). Web: cookie `__Host-hcm_at` con Origin obbligatorio e in lista. Android: intestazione `Authorization: Bearer`. Ogni connessione rilegge la sessione dal database ogni 60 s (`realtime.INTERVALLO_RICONTROLLO`): revoca, scadenza assoluta, revisione diversa o errore di verifica (fail closed) chiudono il socket con `session_revoked`.
- **Scambio `hcm.revoche`** (fanout, coda esclusiva per replica, come `hcm.eventi`): dopo il commit di logout, revoca singola, revoca delle altre e riuso del refresh, la replica chiude i propri socket e pubblica un messaggio con soli id opachi (`t` azienda, `s` sessione, `a` account, `x` sessione da lasciare). Fail-safe: se il broker non c'è, restano il ricontrollo periodico e la verifica a ogni richiesta.
- **Client web** (`frontend/src/api/sessione.ts`, `creaClientConSessione`): credenziali same-origin, `X-HCM-Client: web`, `X-CSRF-Token` dal cookie leggibile, un solo rinnovo alla volta e un solo nuovo tentativo su 401, nessun token in JavaScript. **Client mobile** (`mobile/src/auth/`): refresh solo in SecureStore (`WHEN_UNLOCKED_THIS_DEVICE_ONLY`), ticket in memoria, mutex di rinnovo, nuovo refresh salvato prima del ticket, logout col refresh. Mancano le schermate di accesso (arrivano con i pacchetti applicativi).

### Cambi agli attesi di test esistenti (solo conseguenze volute)
- `test_isolamento_inventario.ATTESE`: +1 (`session`).
- Versione di testa `0010` → `0011` in `test_integrity.py`, `test_permessi_db.py`, `test_migrazione_0009.py`.
- Il WebSocket non accetta più `?ticket=` (regola nuova di W-SEC-004): i 17 punti di connessione di `test_realtime.py`, `test_account_api.py`, `test_autenticazione_api.py`, `test_permessi_api.py` e `test_isolamento_cross_tenant.py` passano il ticket nell'intestazione `Authorization`; stesse asserzioni di prima. In `test_realtime.py` il test del ticket mancante resta (senza intestazione la connessione è rifiutata).
- Nessun test negativo o RLS esistente indebolito; `tests/rls` invariato.

### Prove
- `test_migrazione_0011.py` (ruoli reali): RLS abilitata e forzata, privilegi, isolamento positivo e negativo (senza contesto, altra azienda, FK composta, DELETE, manutenzione), vincoli, trigger, downgrade e risalita.
- `test_sessioni_api.py` (PostgreSQL reale, ticket e refresh veri, orologio finto): emissione solo a flusso completato, token mai nel database, ticket senza riga o revocato, 29 giorni senza richieste e scadenza assoluta a 30 giorni (il rinnovo non la estende), grazia di 60 s e riuso, refresh alterato o di altro client (401 uniforme), chiavi precedenti, revisione cambiata, logout idempotente, elenco e revoca solo delle proprie sessioni, isolamento fra aziende, cambio password, cookie (attributi), Origin e CSRF, refresh e logout web.

### Residui (non PASS), da fare
| Residuo | Nota |
|---|---|
| WebSocket: autenticazione con primo messaggio | Non realizzata: Android usa l'intestazione `Authorization` dell'handshake (supportata da React Native). Se il runtime non la inviasse, serve il primo messaggio `auth` entro 5 s: da decidere in W-APP |
| Schermate di accesso web e mobile | I client (`sessione.ts`, `mobile/src/auth`) non hanno ancora un'interfaccia di login né il collegamento con `App.tsx`; la prova su dispositivo e su browser reali non è stata eseguita (solo test con `fetch` finto) |
| Prova a due repliche | `test_revoca_fra_repliche_con_lo_scambio_hcm_revoche` usa due app nello stesso processo con RabbitMQ locale; non sono due processi distinti |
| Android e W-APP-011 | Il client Android si autentica con l'intestazione `Authorization` anche sul WebSocket e conserva il refresh in SecureStore: la gestione dell'accesso offline, del logout con visite non inviate e del `device_id` va decisa con W-APP-011 |
| `device_id` | Non c'è (serve l'identificativo di dispositivo di W-APP-011); `device_label` è nullo |
| Logout con visite non inviate (W-APP-011) | Scelta consigliata: impedirlo; da decidere con quel pacchetto |
| Pulizia delle sessioni scadute | Nessun job: le righe restano (audit); da pianificare |
| Revisione fra repliche | Non c'è cache né stato in memoria della revisione: ogni richiesta e ogni rinnovo rileggono sessione, account e azienda dal database, quindi una replica vede subito la revoca fatta su un'altra. I WebSocket aperti si chiudono per `hcm.revoche` (se il broker c'è) o al più tardi al ricontrollo di 60 s |
| Migrazione `session` e `last_activity_at` | Aggiornamento solo in `carica_attore` (non nei percorsi statici di `_blocca_attore` e `permessi_servizio`, che usano l'orologio di sistema) |
| TBD-09, TBD-22, TBD-11 | Parametri (30 giorni, 15 minuti, 60 s) fissati dal piano: da confermare con il titolare |
| `HCM_WS_ORIGINI` come lista Origin anche del web | Rinomina in una variabile unica da fare con l'infrastruttura |

### Revisione indipendente di W-SEC-004: rilievi corretti

| Rilievo | Correzione | Prova |
|---|---|---|
| B1 rinnovi concorrenti con più schede | Client web: lucchetto fra schede (`navigator.locks.request`, nome `hcm-refresh`) con ricaduta sul solo mutex in memoria. Server: un token di una generazione appena superata (fino a 3 rotazioni fa) presentato entro 60 s dall'ultima rotazione è un rinnovo concorrente in ritardo: 401 uniforme, nessuna nuova rotazione e **nessuna revoca** (motivo di audit `refresh_tardivo`). Il token della generazione precedente entro la grazia continua a ruotare. Oltre i 60 s, o più vecchio di 3 generazioni, resta riuso: revoca. Scelta: 401 senza rotazione (la più semplice e sicura: nessun nuovo segreto emesso a chi non lo ha atteso) | `test_tre_rinnovi_concorrenti_*` (3 rinnovi simultanei, poi risposta più vecchia applicata per ultima: la sessione prosegue), `test_terzo_rinnovo_tardivo_*` (200, 200, 401 senza revoca né audit di riuso; dopo 61 s revoca), vitest del lucchetto |
| I1 broker irraggiungibile | `pubblica_revoca`: connessione con timeout di 2 s, un solo nuovo tentativo con attesa di 0,2 s, e `wait_for` di 4 s nel chiamante; l'audit si registra PRIMA della notifica | `test_revoca_con_broker_irraggiungibile_*`: logout 204 entro 8 s e audit presente |
| I2 sessione persistente obbligatoria | `Sessione.da_ticket` (vero solo per i ticket firmati dal server): senza id di sessione persistente `carica_attore` risponde None (401). `riemetti_ticket` senza sid rifiuta. Gli autenticatori di prova dei test non sono `da_ticket` | `test_ticket_firmato_senza_sessione_persistente_non_vale`; in `test_autenticazione_servizio.py` l'helper `sessione_di` ora crea anche la riga di sessione |
| I3 stato dell'azienda | JOIN su `tenant` (`status = 'attivo'`) nella verifica a ogni richiesta e nel rinnovo | `test_azienda_disattivata_blocca_richieste_e_rinnovo` |
| I4 log e prove | Test che cattura log strutturati e audit su login, rinnovo, riuso, logout, login web e WebSocket con `?ticket=` e verifica l'assenza di ticket, refresh, cookie e CSRF. Isolamento: refresh con MAC valido (azienda A, sessione di B) → 401 senza revocare B; id malformato → 422 | `test_nessun_segreto_in_log_e_audit`, `test_isolamento_fra_aziende_*`, `test_elenco_e_revoca_*` |
| I5 revisione nell'elenco | `/me/sessions` e `revoke-others` considerano solo le sessioni con `auth_revision` uguale a quella dell'account | `test_elenco_e_revoca_altre_ignorano_*` |
| I6 riduzione dei permessi | Scelta **provvisoria e restrittiva**: ogni riduzione di permessi o ambiti aumenta `auth_revision` e fa decadere tutte le sessioni dell'account (SEC-POL-011: effetto immediato). Un contatore di scope separato, per ridurre i permessi senza chiudere le sessioni, è demandato a un W successivo | — |
| M1 | Logout col solo refresh: revoca solo se il digest coincide col corrente o col precedente | `test_logout_col_solo_refresh_*` |
| M2 | Trigger: su una riga revocata nessuna colonna è modificabile (migrazione 0011, non ancora rilasciata, modificata sul posto) | `test_migrazione_0011.py` |
| M3 | Il client web torna all'accesso solo sul 401 del rinnovo (non su 403 o 5xx) | vitest |
| M4 | Rimossi `TicketEmesso.client` e il parametro `scade` di `riemetti_ticket` | — |
| M5 | `HCM_TICKET_CHIAVI_PRECEDENTI` va conservata almeno 30 giorni dopo una rotazione (la chiave deriva anche il MAC dei refresh); docstring di `ticket.py` corretta | — |
| M6, M7 | Righe del README sulla revisione fra repliche e sul residuo Android riscritte | — |

### Seconda revisione: minori chiusi
`_ATTIVITA` aggiorna solo sessioni non revocate (nessun errore su revoca concorrente; test sul comando SQL). `pubblica_revoca` termina in tempo con broker irraggiungibile (test sul thread di pubblicazione). Senza `navigator.locks` il client web ritenta una volta, dopo 300 ms, un 401 del rinnovo prima di andare all'accesso. `Sessione.da_ticket` vale vero per impostazione predefinita: gli autenticatori di prova dei test dichiarano esplicitamente `da_ticket=False`. Il test sull'ordine inverso delle risposte vale entro i 60 s dall'ultima rotazione.

## W-SEC-006 — evidenze e residui (branch `claude/w-sec-006-sessioni-altrui`)

REQ-SEC-006, CA-SEC-006-01 (HCM-02:1155-1160), TV-SEC-006 (HCM-14:481), ST-07 (HCM-14:204), HCM-04 PER-011/012/013, §3.6, SEC-POL-011, HCM-07:89,271, HCM-08:65-67,76-78; DEC-31, DEC-32, DEC-36. Parte da `main` con W-SEC-003 e W-SEC-004. **Nessuna migrazione**: `session.revoked_reason` ammette già `'admin'`; nessun catalogo permessi cambiato (le chiavi `sessioni.ordinari.gestire` e `sessioni.direzione.gestire` esistono dal W-SEC-001).

### Cosa è stato fatto
- **Rotte** (`/api/v1/tenants/{tenant_id}/accounts/{account_id}`, tag `sessioni`): `GET /sessions` (solo sessioni attive: non revocate, non scadute, con la `auth_revision` dell'account; campi `id`, `client_kind`, `device_label`, `issued_at`, `last_activity_at`, `expires_at` (come `/me/sessions`) e l'indicatore `truncated`, vero se le sessioni attive superano `LIMITE_ELENCO` (100); mai digest, refresh, IP o User-Agent), `DELETE /sessions/{session_id}` (204), `POST /sessions/revoke-all` (200 con `{"revoked": n}`). Nessun `If-Match`: la revoca è idempotente per natura (la seconda volta 404 sulla singola, `revoked: 0` su tutte).
- **`sessioni_altrui.py`** (`ServizioSessioniAltrui`): riusa `ServizioAccount._bersaglio` (perimetro e ruolo gestibile di W-SEC-002), `ServizioSessioni._notifica` (chiusura dei WebSocket locali e scambio `hcm.revoche`) e `registra_negazioni`/`evento_audit`. Nessun SQL duplicato dal ciclo di vita delle sessioni oltre ai tre comandi nuovi.
- **Chi gestisce chi** (come W-SEC-002): D gestisce D, A, O; A gestisce A e O (un D per lui non esiste: 404); O mai (403 `ruolo_non_consentito` prima di leggere il bersaglio, anche per id inesistenti). Su se stessi 403 `auto_gestione` (per le proprie sessioni ci sono le rotte `/me`). Copertura dell'**intero** account: sedi del bersaglio non tutte nell'ambito dell'attore = 403 `ambito_insufficiente` (§3.6, nessun potere cross-scope); nessuna sede in comune = 404.
- **Chiave di permesso**: `sessioni.ordinari.gestire` (bersaglio A o O) o `sessioni.direzione.gestire` (bersaglio D), valutata su **ogni** sede del bersaglio con `permessi.consentito` (un `deny`, anche per una sola sede, nega: 403 `permesso_negato`, `object_code` = chiave). **Non** si usa `account.ordinari.gestire`: un `deny` sulla gestione degli account non impedisce di chiudere la sessione rubata di un collega (SEC-POL-011). Da segnalare in revisione: è una scelta di W-SEC-006, non c'è una riga della baseline che la imponga.
- **Revoca**: autorizzazione completa **senza lock** (chi non è autorizzato non fa attendere nessuno: un A su un D riceve subito 404 anche se la riga è bloccata), poi riga dell'account bersaglio bloccata con `FOR NO KEY UPDATE` (lo stesso lock di cambio sede e di stato) e **nuova autorizzazione dopo il lock** (con una sola istruzione le sedi commesse durante l'attesa non si vedrebbero: provato con mutazione), poi `UPDATE session` con `revoked_reason = 'admin'` e `revoked_by` = attore. Il rinnovo del refresh blocca la riga della sessione (`FOR UPDATE`): vince la revoca (401 uniforme) o il rinnovo (la revoca poi chiude la sessione ruotata). `auth_revision` non cambia: le altre sessioni dell'account continuano. **Stalli**: `carica_attore` aggiorna l'ultima attività della sessione dell'attore (se più vecchia di 5 minuti) e ne tiene il lock; due revoche incrociate (D1 su D2 e D2 su D1), o una revoca amministrativa contro `revoke-others` dello stesso account, possono quindi incrociare i lock di riga su `session` (40P01, prima un 500). Scelta: la transazione si ripete da capo su 40P01 (`sessioni.ripeti_su_stallo`, 5 tentativi, come `integrity.TENTATIVI_STALLO`) per revoca singola, revoke-all, `/me` revoca e `revoke-others`; audit e notifica restano dopo il commit, quindi non si duplicano. Dopo il commit: audit, poi notifica (solo se almeno una sessione è stata chiusa); una notifica guasta non annulla la revoca né cambia la risposta e nel log resta solo il nome della classe dell'errore.
- **Risposte**: 401 (sessione dell'attore non valida), 403 (ruolo, se stessi, copertura parziale, `deny`), 404 uniforme (tenant diverso con audit `tenant_diverso`, account assente, fuori ambito, non gestibile A→D, sessione di un altro account, scaduta, già chiusa o decaduta), 422 (id malformato). Audit: `sessioni.account.elenco`, `.revoca`, `.revoca_tutte` con soli codici fissi e UUID.
- **Etichetta del dispositivo** (`sessioni.etichetta_dispositivo`): dal solo `User-Agent` del login (anche `totp/verify` e `password/initial-change`) si ricava la famiglia di sistema da un vocabolario fisso (`Android`, `Windows`, `macOS`, `iOS`, `Linux`, `altro`; si esaminano al massimo 512 caratteri). Lo User-Agent grezzo non si salva, non si espone e non si scrive nei log. Una chiamata API senza User-Agent riconoscibile ha `device_label = "altro"`, mai `Android` per il solo `client_kind`. Chiude in parte il residuo di W-SEC-004 («`device_label` è nullo»): resta fuori l'identificativo di dispositivo (`device_id`, W-APP-011).
- **Evidenza dell'opzione A per la deduplica** (non è la prova di CA-SEC-006-01 parte 2, che resta aperta): residuo dichiarato dal DoR. In M03 si mostra la deduplica per `(azienda, tipo, chiave)` del job tecnico (`jobs.invia`, opzione A del piano): due dispositivi dello stesso account inviano in parallelo lo stesso evento, esiste un solo job e un solo esito; una seconda consegna dello stesso messaggio non riesegue il job; la stessa chiave in un'altra azienda è un altro job. L'endpoint di sync è di M04+ e le visite di M06.
- Contratto `backend/openapi.json` e `packages/api-types/schema.d.ts` rigenerati (`genera-tipi`); `tsc --noEmit` del frontend passa.

### Prove (ruolo applicativo reale, RLS forzata; `backend/tests/test_sessioni_altrui.py` e `test_sessioni_altrui_contratto.py`)
- **Multi-dispositivo (CA-SEC-006-01)**: 2 Android + 1 web dello stesso account; elenco con tipo e famiglia; revoca amministrativa di un Android (WebSocket chiuso con `session_revoked`, `refresh` e `/me` dell'altro Android e del web continuano, WebSocket dell'altro ancora aperto), revoca via `/me` dal browser (CSRF), elenco aggiornato, `revoke-all` e ripetizione (`revoked: 0`); `revoke-all` non chiude i WebSocket di un altro account.
- **Matrice chi-gestisce-chi**: 5 attori × bersagli (D su S1+S2, D su S1, A su S1, A su S1+S2, O) per elenco, revoca singola e revoke-all; ogni negazione lascia intatte le sessioni del bersaglio; tutti i 404 hanno lo stesso corpo; O 403 anche per id inesistenti; su se stessi 403 e sessione dell'attore intatta.
- **Chiavi e `deny`**: `deny` su `sessioni.ordinari.gestire` nega elenco, revoca e revoke-all; `deny` su `account.ordinari.gestire` nega la gestione account ma non la revoca di sessioni; `deny` per una sola sede nega gli account che la toccano.
- **Isolamento**: percorso con tenant di un'altra azienda (404 uniforme, audit con l'azienda dell'identità, nessun effetto), id di account e di sessione di un'altra azienda (stesso corpo di un id inesistente), sessione di un altro account della stessa azienda (404); positivi per ciascuna azienda. Il test dinamico di `test_tenant_percorso.py` copre anche le tre rotte nuove senza modifiche.
- **Concorrenza** (lock veri del database, non solo attese): revoca amministrativa contro rinnovo in entrambi gli ordini di arrivo (con il lock della riga sessione tenuto dal migrator) e 8 coppie in parallelo (nessun deadlock né errore, sessioni sempre chiuse); revoke-all contro cambio di sede (lock tenuto, sede aggiunta, commit: 403 `ambito_insufficiente`, sessioni intatte; mutazione senza rilettura: il test fallisce) e 6 coppie in parallelo con esito sempre coerente.
- **Due repliche** (RabbitMQ locale, due app nello stesso processo): revoca singola e revoke-all ordinate alla replica B chiudono i WebSocket aperti sulla A; un altro account resta connesso.
- **Nessun segreto in log e audit**: ticket, refresh, cookie, CSRF, User-Agent, username e password non compaiono in log strutturati né audit; l'audit è registrato prima della notifica.
- **Stalli e lock**: due Direzioni che si revocano a vicenda con l'orologio oltre i 5 minuti (senza la ripetizione il test fallisce con 40P01) e revoke-all contro `revoke-others` dello stesso account (non sempre riproduce lo stallo senza ripetizione: è una prova di stress, non deterministica); il migrator tiene la riga di un D, un A riceve 404 senza attendere e una Direzione autorizzata attende; `truncated` con limite abbassato; revoke-all senza sessioni da chiudere non notifica.
- **Altri**: sospensione del bersaglio (elenco vuoto, `revoked: 0`), attore non valido (401), id malformati (422), Origin e CSRF per il client web, vocabolario fisso dell'etichetta, contratto OpenAPI (codici, nessun `If-Match`, campi pubblici).

### Residui (non PASS)
| Residuo | Nota |
|---|---|
| Evento offline da due dispositivi (CA-SEC-006-01, seconda parte) | Provata solo la deduplica del job tecnico (opzione A). La prova sul dato reale richiede l'endpoint di sync (M04+) e le visite (M06) |
| «Nessuna scelta singola sorgente GPS smartphone» (HCM-02:1159) | Fuori da W-SEC-006: riguarda la posizione e i dispositivi (M06+) |
| Elenco limitato a 100 sessioni | `LIMITE_ELENCO`: oltre c'è solo l'indicatore `truncated`, non la paginazione (la revoca di tutte non ha limite). Con sessioni illimitate per ruolo (REQ-SEC-006) la paginazione va decisa con l'interfaccia di gestione |
| Audit della revoca singola senza id sessione | `EventoAudit` non ha un campo per l'id della sessione (`object_code` e `reason_code` sono codici fissi, `correlation_id` è quello della richiesta): l'audit riporta attore, account bersaglio e sedi. L'id della sessione va aggiunto con il modello di audit di W-SEC-009 |
| `device_id` e nome scelto dall'utente | Non esistono (W-APP-011); l'etichetta è solo la famiglia di sistema |
| Interfaccia di gestione sessioni (hub web, mobile) | Non realizzata: nessuna schermata; i tipi generati sono pronti |
| `revoke-all` e WebSocket di sessioni nate dopo il commit | La chiusura per account riguarda tutte le connessioni dell'account presenti al momento: una sessione creata in quell'istante potrebbe vedere chiuso il WebSocket e riconnettersi (non perde dati; la sessione resta valida) |
| Prova a due repliche | Due app nello stesso processo con RabbitMQ locale, non due processi distinti (come in W-SEC-004) |
| Ripetizione su stallo e audit su database (vincolo per W-SEC-009) | `ripeti_su_stallo` ripete l'intera chiusura, audit e notifica compresi: oggi è innocuo (audit in memoria, notifica che non solleva). Quando l'audit andrà su database, la ripetizione dovrà coprire solo la parte transazionale, altrimenti uno stallo nell'audit dopo il commit ripeterebbe una revoca già confermata. Dopo 5 stalli consecutivi la risposta è 500 senza audit di negazione, come in `integrity` |
| `/me/sessions` senza `truncated` | Resta `LIMIT 100` senza indicatore (W-SEC-004): da allineare alla rotta amministrativa insieme all'interfaccia |

## W-SEC-009 — evidenze e residui (branch `claude/w-sec-009-audit`)

Registro di sicurezza su database (append-only, per azienda) e alert deterministici. REQ-SEC-009, CA-SEC-009-01, SEC-POL-020/021, PER-060, API-024. Migrazione `0012_audit_sicurezza`.

### Valori PROVVISORI da confermare dal titolare (D2-D8)
| Id | Valore adottato | Nota |
|---|---|---|
| D2 | Alert informativo `permessi_modificati` su ogni cambio RIUSCITO di eccezioni, deleghe (concessione e revoca), raggruppato per account bersaglio e ora | Può essere rumoroso; soglia e raggruppamento da calibrare (TBD-11/22) |
| D3 | Una D che copre tutte le sedi vede tutto; con mandato parziale vede solo eventi e avvisi con `scope_site_id` in una sua sede, mai quelli senza sede (per esempio il cross-tenant) | Gli eventi senza sede sono visibili solo a chi ha il mandato pieno |
| D4 | Il filtro per `actor_ref` è ammesso come ricerca puntuale; nessun aggregato né classifica per persona; ogni consultazione è registrata (`audit.consultazione`, con `object_code = eventi_per_attore` se si filtra per attore) | SEC-POL-020: nessuna sorveglianza del personale |
| D5 | Nessun IP né origine memorizzati: solo `client_kind` | L'origine resta fuori dal registro |
| D6 | Nessuna conservazione né cancellazione in M03 (TBD-13); il percorso di purga sarà autorizzato con W-SEC-008 | Il registro cresce senza limite finché non c'è la regola di conservazione |
| D7 | Audit di NEGAZIONE best effort: se la scrittura fallisce la risposta non cambia (mai un 500), si conta e si logga solo la classe dell'errore; l'audit di successo resta fail closed | Scarto da INF-023 (audit completo): da confermare dal titolare |
| D8 | Rifiuti per limitazione dei tentativi (`troppi_tentativi`): al massimo UN evento per azienda, azione e soggetto ogni 10 minuti (le credenziali errate prima della soglia restano singole). Il PRIMO `troppi_tentativi` con soggetto noto (account) apre direttamente un alert `login_falliti_ripetuti` (raggruppato per ora come gli altri); la soglia dei fallimenti singoli passa da 20 a 10 in 15 minuti, su quanto il limitatore per username lascia davvero passare (circa 13 con ritardi crescenti) | Il registro è immutabile e le richieste respinte non devono farlo crescere senza limite; l'aggregazione perde il numero dei rifiuti oltre il primo e l'attribuzione per chiave di limitazione (l'origine non si registra, D5); per il login, dove il soggetto è ignoto, è di fatto per azienda e azione. Due richieste concorrenti possono scrivere due righe. Un attaccante che ruota codici azienda ignoti scrive ancora un evento `azienda_non_disponibile` per tentativo (il limitatore frena solo Argon2): la crescita non è del tutto chiusa, residuo con W-SEC-008 / TBD-13. Soglie da calibrare (TBD-22) |
| Altri | Periodo di consultazione obbligatorio, al massimo 31 giorni; pagina massima 100; codici di risoluzione `verificato_nessuna_azione`, `misura_adottata`, `falso_positivo`; soglie 10 negazioni / 10 accessi falliti in 15 minuti (vedi D8) | Tutti provvisori |

### Cosa è stato fatto
- **Tabelle** `security_audit_event` e `security_alert`: RLS abilitata e FORCE, una policy per tabella con USING e WITH CHECK su `tenant_id`; il ruolo applicativo ha solo INSERT (per colonne, senza `id` e `occurred_at`) e, sugli avvisi, UPDATE per colonne; il ruolo di manutenzione non ha privilegi. Il registro è immutabile anche per il proprietario (trigger BEFORE UPDATE/DELETE per riga e BEFORE TRUNCATE).
- **Scrittura**: l'audit di successo è nella transazione del fatto (se la scrittura fallisce il fatto torna indietro: fail closed, DAT-017). L'audit di negazione è scritto in una transazione nuova dopo il rollback.
- **Alert** (`avvisi.py`): `tenant_diverso` e `negazione_critica` (alta, al primo evento), `permessi_modificati` (informativa), `accessi_negati_ripetuti` e `login_falliti_ripetuti` (media). Valutati nella stessa transazione dell'evento; deduplica con UNIQUE(tenant, regola, chiave) e `occurrences + 1` solo finché l'avviso è aperto; un avviso risolto non si riapre.
- **Rotte** (solo Direzione, chiave `audit_sicurezza.consultare`, non delegabile): `GET /security/audit`, `GET /security/alerts`, `POST /security/alerts/{alert_id}/resolve` (una volta sola, poi 409; non toglie alcun blocco tecnico).
- **Revoca di una sessione**: il bersaglio dell'audit è la sessione (`target_type = session`), con l'account come soggetto. Chiude il residuo «audit della revoca singola senza id sessione» di W-SEC-006.
- **Stallo**: `ripeti_su_stallo` ripete solo la transazione (audit compreso); la notifica sta fuori, una sola volta. Chiude il vincolo lasciato da W-SEC-006.
- **Mismatch del tenant nel percorso** (DEC-31): ora è un evento `negato` / `tenant_diverso` nel registro dell'azienda dell'identità (mai in quella del percorso).

### Audit di negazione best effort (D7, da confermare)
Una negazione che non riesce a scriversi non cambia la risposta (mai un 500, per non trasformare un errore del registro in un oracolo): si incrementa il contatore `AUDIT_SCRITTURA_FALLITA` e si registra nel log solo la classe dell'errore. L'audit di successo invece è fail closed. Senza database (`RegistroSenzaDatabase`) si conta `AUDIT_NON_REGISTRATO`.

### Scarto con la baseline
HCM-07 riporta `security_alert` con una `T?` non risolta: la forma della tabella degli avvisi (regole, stati, codici di risoluzione) è una proposta di questo pacchetto da far approvare. La catena di hash non è prevista in M03: un DBA con potere sui trigger può disattivarli (limite noto).

### Cambi agli attesi di test esistenti (rafforzati, nessuno indebolito)
- `test_sessioni_altrui.py::test_audit_prima_della_notifica...`: la revoca di UNA sessione ora ha `target_type = session`, `target_ref` = sessione, soggetto = account (prima `target_ref` = account); verifica anche tipo e soggetto.
- `test_account_api.py` e `test_autenticazione_servizio.py`: l'insieme dei campi dell'evento comprende `target_type`, `subject_account_ref`, `actor_kind`, `client_kind` (solo codici e UUID).
- `test_account_audit_negazioni.py`: la spia accetta la firma asincrona, verifica che la negazione non usi la transazione annullata e controlla la riga vera sul database.
- `test_autenticazione_servizio.py::test_audit_e_log_senza_credenziali...`: aggiunta la scansione delle righe scritte su `security_audit_event`.
- `test_tenant_percorso.py` (nuovo caso di mismatch nella lista ammessa) e `test_tenant_ast.py` (regola 6 per `audit.py`); marcatori della testa 0011 → 0012 e inventario delle tabelle.
- `test_tenant_percorso.py::test_ogni_rotta_con_tenant_usa_la_dipendenza_unica`: ammesso, solo per le due dipendenze di ruolo delle rotte di sicurezza, un controllo in più davanti a `sessione_tenant`, che a sua volta deve usare solo `sessione_tenant` e nessun parametro di percorso (prima: elenco esattamente `["sessione_tenant"]`).
- Revisione indipendente: 404 su avviso ignoto o fuori ambito ora lascia un evento (`avviso_non_disponibile`); avviso risolto non silenzia più il gruppo (indice unico parziale sugli aperti, nuovo avviso nella stessa ora); A e O con parametri malformati ricevono 403 con audit (controllo di ruolo prima della validazione); `tenant_diverso` con `attore_verificato` falso; ricerca per attore con bersaglio l'account cercato; chiave oraria in UTC; logout col solo refresh con attore e soggetto.
- Le fixture di audit (`CatturaAudit`, `Banco`) scrivono anche sul database reale con lo stesso `RegistroAuditDb` di produzione.

### Prove eseguite in locale (PostgreSQL 16 e RabbitMQ locali, ruolo applicativo reale, `HCM_DB_REQUIRED=1`, `HCM_BROKER_REQUIRED=1`)
- Migrazione: `test_migrazione_0012.py` (RLS, privilegi effettivi, isolamento, immutabilità per applicativo e proprietario, CHECK sui codici, trigger degli avvisi, placeholder, downgrade e upgrade con righe).
- API: `test_sicurezza_api.py` (CA-SEC-009-01 end to end, 404 uniforme del tenant diverso, matrice D/A/O e delega GDPR, mandato pieno e parziale, filtri, 19 filtri malformati, paginazione, soglie 9/10 (negazioni e accessi falliti), finestra di 15 minuti, risoluzione, fallimento dell'audit di successo che annulla il fatto, fallimento dell'audit di negazione che non cambia la risposta, 403 con audit per A e O con parametri malformati, corpo non JSON sulla risoluzione, 404 con audit su avviso ignoto o fuori ambito). Flusso reale in `test_autenticazione_servizio.py`: raffica di codici TOTP errati e raffica di password errate su username noto aprono l'alert; aggregazione dei `troppi_tentativi` sul ramo segnaposto, sul TOTP e per secondo soggetto. `test_migrazione_0012.py`: avviso risolto e aperto con la stessa chiave coesistono.
- Stallo: `test_sicurezza_stallo.py`. Lo stallo è SIMULATO iniettando un `DBAPIError` 40P01 in `registra` dopo la scrittura vera dell'audit, non con un deadlock reale fra due transazioni (la prova di concorrenza reale resta quella di W-SEC-006). Casi: 1 stallo: una riga e una notifica; 5 stalli: nessuna riga di successo né di negazione né notifica, per i quattro percorsi; verifica strutturale che la notifica sta fuori dalla ripetizione) e `test_sicurezza_registro_struttura.py` (nessun registro su log, ogni `registra` attesa).
- Esiti: suite backend 848 passed (0 skipped, 0 failed, 262 s); `tests/rls` 17 passed; `tests/harness` 118 passed; ruff check e format, mypy strict, `openapi --check` puliti; frontend `tsc --noEmit` e `npm test` (12) verdi; `check_baseline.sh` OK.

### Analisi di rollback della migrazione 0012
`downgrade` elimina `security_alert`, `security_audit_event` e le due funzioni dei trigger. Il downgrade DISTRUGGE il registro: in produzione non va eseguito senza averne esportato il contenuto; con il codice precedente (audit su log) il sistema riparte, ma gli eventi scritti sul database dopo la migrazione vanno persi. Nessun dato di altre tabelle dipende dal registro (le chiavi sono solo verso `tenant` e `account`). Provato in `test_migrazione_0012.py` (downgrade e upgrade con righe).

### Residui (non PASS)
| Residuo | Nota |
|---|---|
| TV-SEC-009 | Al più parziale: soglie e regole da calibrare (TBD-11/22) |
| Anomalie sugli export | Non esistono ancora gli export |
| Conservazione e purga | Nessuna in M03 (TBD-13); percorso autorizzato con W-SEC-008 |
| Alert in tempo reale e schermate dell'hub | W-HUB-016 |
| Eventi di piattaforma (GP) | M04 |
| Dispositivi, offline, wipe | W-APP-011 / W-SEC-007 |
| Privacy dell'interessato | W-SEC-011 |
| Catena di hash | Non pianificata |
| Crescita del registro (D8) | Aggregati i rifiuti già limitati, ma un attaccante che ruota codici azienda ignoti scrive ancora un evento `azienda_non_disponibile` per tentativo (il limitatore frena solo Argon2) e restano un evento per ogni credenziale errata prima della soglia e uno per ogni richiesta autenticata. Conservazione e purga: W-SEC-008 / TBD-13. Indice parziale su `troppi_tentativi` per il controllo di aggregazione |
| Corpo non JSON sulla risoluzione | Un corpo come `{` è rifiutato da FastAPI prima delle dipendenze: A e O ricevono 422 senza audit invece del 403. Rimedio (corpo grezzo validato nel servizio) scartato: perde lo schema del corpo nel contratto OpenAPI. Provato con un test che fissa l'esito atteso |
| Costo della dipendenza di ruolo | Le rotte di sicurezza fanno una transazione in più (controllo di ruolo prima della validazione): accettato, da rivedere se diventa un collo di bottiglia |

## W-SEC-005 — evidenze e residui (branch `claude/project-thread-20xlia`)

REQ-SEC-005, CA-SEC-005-01, TV-SEC-005 (HCM-14:480), HCM-04 SV-11. Scelta del titolare: recupero con codice azienda + email (DEC-38, rinumerata da DEC-37 perché DEC-37 è graphify).

### Cosa è stato fatto
- `POST /api/v1/auth/recovery/start` (codice azienda + email): risposta sempre `202 {"status":"accepted"}` per azienda, email o account esistenti o no; email solo a un account `attivo` con email verificata; limitazione come il login (429 uniforme); email inviata dopo la risposta.
- `POST /api/v1/auth/recovery/complete`: link monouso di 30 minuti, legato a revisione ed email dell'account; una nuova richiesta annulla i link precedenti; con TOTP attivo serve anche il codice (422 `totp_richiesto` senza consumare il link, codice errato = tentativo, massimo 5); cambia password e revisione (tutte le sessioni cadono); non apre mai una sessione.
- `POST /api/v1/me/email/verification/start|complete`: l'email verificata si scrive solo dopo il link (funzione `auth_email_imposta`, migrazione 0013); serve la password corrente; risposta uguale se l'indirizzo è di un altro account.
- `POST /api/v1/tenants/{tenant_id}/accounts/{account_id}/reset-totp` (PER-014): solo D e A, stesse regole di ambito del reset password più la chiave `secondo_fattore.reset` su ogni sede, dichiarazione `identity_verified` obbligatoria, audit `account.reset_totp`, avviso all'email verificata, alert `secondo_fattore_reimpostato` (D9). Non tocca stato, ruolo, ambiti.
- Adattatore email solo finto (DEC-27): `backend/src/hcm_backend/posta.py`, nessuna rete; token solo nel frammento del link dentro il messaggio, mai in log, audit o risposte.
- Migrazione 0013 (colonne email su `account`, sfide `recovery`/`email_verification`, contatori e regola di alert nuovi) con analisi di rollback nel docstring: al downgrade le email verificate si perdono.

### Valori PROVVISORI (TBD-22, da confermare prima del PASS)
| Valore | Scelta provvisoria |
|---|---|
| Durata del link (recupero e verifica) | 30 minuti |
| Invii di link per account | 3 all'ora |
| Recupero con TOTP attivo | Serve anche il codice TOTP (opzione B); chi ha perso il TOTP passa dal reset di D/A |
| Email unica per azienda | Sugli account non disattivati (DAT-TBD-01 resta al titolare) |

### Prove (PostgreSQL 16 locale, ruolo applicativo reale, `HCM_DB_REQUIRED=1`)
`backend/tests/test_recupero_api.py` (19 prove end to end, anche in concorrenza e sull'uniformità di intestazioni e 429), `test_migrazione_0013.py`, `test_posta.py`, guardie `test_tenant_ast.py` / `test_tenant_login_eccezione.py` estese per DEC-38.

| Criterio TV-SEC-005 | Prova | Esito locale |
|---|---|---|
| Link usato una volta, secondo uso rifiutato | `test_link_monouso_...`, `test_nuova_richiesta_annulla_...`, `test_token_alterato_...` | PASS |
| Il reset di un sospeso non lo riattiva | `test_recupero_non_riattiva_un_sospeso`, `test_reset_totp_di_un_sospeso_lo_lascia_sospeso` | PASS |
| Con TOTP attivo il recupero non salta il secondo fattore | `test_con_totp_attivo_...`, `test_troppi_codici_errati_...` | PASS |
| Reset fuori ambito negato | `test_reset_totp_fuori_ambito_negato_e_in_ambito_consentito` (A di altra sede, O, altra azienda, se stessi) | PASS |

Al massimo PASS parziale di TV-SEC-005 finché i valori provvisori non sono confermati.

### Residui (non PASS)
| Residuo | Nota |
|---|---|
| Provider email reale | TBD-25, prima di M11 (DEC-27: oggi solo finto) |
| Procedura di verifica dell'identità per il reset del TOTP | Del titolare, prima del rilascio (oggi solo dichiarazione nell'audit) |
| Recupero dell'ultimo account di Direzione | HCM-08:84; HCM-04:202, da formalizzare prima del rilascio |
| Schermate del recupero (hub e app) | W-HUB-016 / W-APP-011 |
| Tempi dell'avvio non identici fra i rami | Il ramo idoneo fa qualche istruzione SQL in più (contatore, annullamento, INSERT). Stato, corpo, intestazioni e soglia del 429 sono uguali (provato); i tempi non sono misurati. Rischio accettato in M03, attenuato dalla limitazione |
| Disturbo del recupero altrui | Chi conosce codice azienda ed email può consumare i 3 invii l'ora e annullare il link legittimo (risposta sempre 202). Coerente con «come il login»; da rivedere con i valori TBD-22 |
| Guardia AST sul contesto | `recupero.py` può aprire un contesto da azienda in tutte le sue funzioni, non solo in `avvia` e in quelle che leggono il token: da restringere a un elenco `(file, funzione)` |
| `auth_email_imposta` | Filtra solo gli account disattivati; lo stato `attivo` lo controlla il chiamante (`_leggi_link`). Barriera in più nel DB da valutare |
| Privilegi a colonne su `account` (0013) | Ogni colonna futura richiede un GRANT esplicito al runtime: non tornare al GRANT di tabella |

### Revisione indipendente (domain-architect, DEC-26): 0 bloccanti, 5 importanti, 7 minori
| Rilievo | Esito |
|---|---|
| `reset-totp` non controllava la chiave di gestione del ruolo del bersaglio (il reset della password sì) | Corretto in `account.py` + prova (A con deny su `account.ordinari.gestire`) |
| Criterio «fuori ambito» provato a metà | Aggiunti A → D (404), account di altra azienda sotto il proprio percorso (404), deny su `secondo_fattore.reset` (403), codici fissati |
| Monouso in concorrenza non provato | Prove parallele su `recovery/complete` e `email/verification/complete`: una sola riuscita |
| Uniformità dell'avvio solo su stato e corpo | Prova di intestazioni e soglia/`Retry-After` del 429 su 5 rami (anche azienda disattivata); tempi: residuo |
| Sospensione simulata nel DB | Prova con l'API vera di sospensione e prova del solo cambio di stato a revisione invariata |
| Dati personali nel `repr` di `_Link` ed `EsitoResetTotp` | Corretto (`repr=False`) |
| Dichiarazione d'identità non nell'audit | Docstring corretta: la dichiarazione è obbligatoria, quindi implicita in ogni evento consentito |
| Scritture del reset TOTP senza `esegui_protetto` | Corretto (409 invece di 500 su rifiuto dei trigger) |
| Guardia AST larga, disturbo del recupero, privilegi a colonne, `auth_email_imposta` | Residui (tabella sopra) |
| Verifica email dopo cambio password | Prova aggiunta: il link cade |

| Pulizia di sfide e contatori scaduti | Job da pianificare (come W-SEC-003) |

### /code-review (livello high): 1 importante, 6 minori
| Rilievo | Esito |
|---|---|
| Email malformata nella verifica consumava un tentativo di accesso (importante) | Corretto: l'email si valida prima della prenotazione; prova aggiunta |
| Recupero riuscito con TOTP non azzerava il contatore dell'account | Corretto (`completa_limiti` come nel login) |
| Guasto inatteso dell'adattatore lasciava la consegna `in_coda` | Corretto: diventa `fallito`; prova aggiunta |
| Codice TOTP consumato anche se la seconda transazione fallisce (link già usato in parallelo, sospensione) | Residuo accettato: il codice vale 30 secondi e la persona ne usa il successivo |
| Avviso del reset TOTP saltato se l'email non è configurata | Residuo: in M03 l'email è sempre configurata in prova (DEC-27); da rendere esplicito con il provider reale (TBD-25) |
| Mappe d'errore OpenAPI più larghe del reale sulle rotte di recupero | Residuo minore: da stringere quando arrivano le schermate (W-HUB-016) |
| Eccezione gitleaks per una password di prova | Vedi PR #73: falso positivo, stessa procedura di W-SEC-002, sottoposta al titolare |

## W-LIF-008 — evidenze e residui (branch `claude/project-thread-20xlia`)

Storico operativo di sede, separato dall'audit di sicurezza. REQ-LIF-008, CA-LIF-008-01 («cambio visita e revoca permessi: eventi distinti e accessi conformi ai ruoli»), HCM-07 `operational_history_event` e DAT-017, HCM-04 PER-028, HCM-08 `GET S/operational-history`. Migrazione `0014_storico_operativo`. TBD-11 (schema audit/storico) non bloccante: si è partiti da HCM-07.

### Scelte PROVVISORIE da confermare dal titolare
| Id | Valore adottato | Nota |
|---|---|---|
| L1 | `aggregate_type` è un elenco chiuso (`account_permessi`, `visita`), esteso solo con una migrazione | L'elenco completo degli aggregati arriva con i pacchetti di dominio (M06) |
| L2 | `before_after_minimal`: oggetto JSON con le sole chiavi `before` e `after`, al massimo 512 byte, solo codici e id (la forma la garantisce il CHECK, il contenuto la funzione `storico.registra`) | Nessun dato personale né testo libero |
| L3 | Lettura: D e A sulle sedi in cui la chiave `operativo.calendario.consultare` è consentita (deny per sede rispettato); O sempre 403 `ruolo_non_consentito`, prima della validazione dei parametri; nessuna sede consentita: 403 `permesso_negato`; filtro su una sede fuori ambito: pagina vuota | PER-028: l'operatore non consulta lo storico centralizzato, solo proprie visite (M06) |
| L4 | Periodo obbligatorio, al massimo 31 giorni; pagina massima 100; filtri sede, aggregato (tipo e id), evento, attore | Come l'audit (W-SEC-009), provvisori |
| L5 | Il filtro per attore è una ricerca puntuale e si registra nell'audit di sicurezza (`storico.consultazione`, `object_code = eventi_per_attore`); le altre letture non generano eventi | Coerente con D4 di W-SEC-009 |
| L6 | Un evento operativo per ogni sede interessata dalla modifica dei permessi: la sede della voce, oppure le sedi del bersaglio coperte dalla Direzione che agisce se il deny vale per tutte | Concessioni e revoche di eccezioni e deleghe |
| L7 | Lo storico dice solo che i permessi dell'account sono stati `ridotti` o `ampliati` (evento `account.permessi_modificati`); chiave, effetto e tipo di delega restano nell'audit di sicurezza, che legge solo la Direzione | Scelta restrittiva dopo la revisione indipendente: l'Amministrativo non deve leggere attraverso lo storico i contenuti dell'audit (BR-HIS-001, PER-060) |

### Cosa è stato fatto
- **Tabella** `operational_history_event` (0014): RLS abilitata e FORCE, una policy `FOR ALL` con USING e WITH CHECK su `tenant_id`, FK composte `(tenant_id, site_id)` e `(tenant_id, actor_account_id)`, `UNIQUE (tenant_id, id)`. Il runtime ha solo SELECT e INSERT per colonne (senza `id` e `occurred_at`); la manutenzione nessun privilegio; nessuna `SECURITY DEFINER`.
- **Scrittura** (`storico.py`, `registra`): nella stessa transazione della modifica (DAT-017); se fallisce, la modifica torna indietro (prova con scrittura forzata in errore).
- **Revoca e concessione di permessi** (`permessi_servizio.py`): oltre all'audit di sicurezza (un evento per voce), un evento operativo `account_permessi` per sede interessata, con il solo esito `ridotti`/`ampliati` (L7). Tabelle, chiavi di permesso (PER-028 contro PER-060), rotte e contenuti diversi (provato: lo storico non contiene chiave, effetto né codici dell'audit).
- **Rotta** `GET /api/v1/tenants/{tenant_id}/operational-history` (`storico_operativo_elenco`): paginazione a chiave, negazioni uniformi e registrate, tenant dal confronto con l'identità (DEC-31).
- **Contratto**: `backend/openapi.json` e `packages/api-types/schema.d.ts` rigenerati.
- **Adeguamenti a test esistenti** (nessun test negativo né policy RLS toccati): la revisione di testa `0013` diventa `0014` in 5 asserzioni (`test_integrity`, `test_migrazione_0009/0012/0013`, `test_permessi_db`); `operational_history_event` aggiunta alle tabelle attese dell'inventario RLS; il controllo di ruolo `solo_storico_consultabile` è ammesso in `test_tenant_percorso` come i due di W-SEC-009.

### Prove (esito locale, PostgreSQL 16, ruolo applicativo reale)
| Prova | Esito locale |
|---|---|
| `tests/test_storico_api.py` (20): CA-LIF-008-01 end to end (1 evento di sicurezza e N eventi operativi distinti; D vede entrambe le sedi, A solo la propria, A non legge l'audit, O 403 su entrambi anche con parametri malformati, altra azienda invisibile, 404 uniforme); visita sintetica scritta dal migrator visibile solo nello storico; deny per sede; atomicità; deleghe; paginazione e filtri; 12 parametri non validi | PASS |
| `tests/test_migrazione_0014.py` (11): RLS FORCE e policy, privilegi, isolamento positivo e negativo, FK composte, CHECK di forma, runtime senza UPDATE/DELETE/TRUNCATE né `id`/`occurred_at`, downgrade e risalita | PASS |
| Inventario RLS automatico (`test_isolamento_inventario`) con la nuova tabella | PASS |
| Suite backend completa | 930 passed, 20 skipped (broker assente: NOT_RUN) |
| `ruff check`, `ruff format --check`, `mypy`, `tests/harness` (118), tipi frontend (`genera-tipi`, `verifica-tipi`) | PASS |
| CI | PR #74: NOT_RUN finché `ci-ok` non è verde |

### Residui
- **Cambio visita reale: M06.** In M03 l'unico evento operativo reale è la modifica dei permessi; l'evento di visita è sintetico (scritto dal migrator nelle prove). La parte «cambio visita» di CA-LIF-008-01 resta NOT_RUN fino a M06 (DoR M03).
- **Retention e cancellazione: TBD-13.** Nessuna conservazione né purga dello storico.
- **Immutabilità completa: W-HIS-001.** Il runtime non può UPDATE/DELETE/TRUNCATE (privilegi), ma mancano i trigger che lo impediscono anche al proprietario, la rettifica tracciata e la cancellazione/anonimizzazione legittima; un DBA con DDL può ancora alterare lo storico.
- **O e le proprie visite**: la lettura delle sole proprie visite da parte dell'operatore (PER-028 «P») non è in M03.
- Stato complessivo: al massimo PASS parziale di TV-LIF-008.

### Revisione indipendente (domain-architect, DEC-26): 0 bloccanti, 2 importanti, 4 minori
| Rilievo | Esito |
|---|---|
| Lo storico ripeteva chiave ed effetto dell'audit, leggibili dall'Amministrativo | Corretto con L7 (solo esito ridotti/ampliati) |
| La prova di "non duplicazione" confrontava solo id casuali | Sostituita da asserzioni sul contenuto |
| Eccezione globale: eventi anche in sedi non coperte dal D | Lo storico usa le sedi bersaglio ∩ attore; il caso è comunque negato prima (403, provato) |
| `before_after` garantito solo dalla forma | Con L7 i valori sono codici fissi scritti dal servizio; elenco chiuso per tipo di aggregato: residuo per W-HIS-001 |
| README senza PR | Corretto |
| Immutabilità parziale (proprietario e DDL) | Residuo esplicito di W-HIS-001, prossimo pacchetto |

### /code-review (livello high): 2 importanti, 3 minori
| Rilievo | Esito |
|---|---|
| Togliere una sede revocava deleghe ed eccezioni `allow` senza evento nello storico | Corretto in `account.py` (`_revoca_per_sede`, motivo `sede_rimossa`) + prova |
| L'esito non considerava l'effetto (revoca di un `allow` = riduzione) | Corretto: esito dall'effetto |
| Forma interna di `before_after` non vincolata nel DB; `Literal` degli aggregati scritto a mano | Residuo per W-HIS-001 (vincoli dello storico) |
| Ricerca per `aggregate_id` non registrata come la ricerca per attore | Residuo: da decidere insieme ai valori L5 |
| HANDOFF e record non allineati | Corretto |

## W-HIS-001 — evidenze e residui (branch `claude/project-thread-20xlia`)

Immutabilità operativa dello storico e rettifica tracciata. REQ-HIS-001, CA-HIS-001-01 («tentare modifica diretta a storico: negata; rettifica consentita produce nuovo evento»), HCM-03 BR-HIS-001, HCM-04 PER-064 e PER-027, HCM-07 `operational_history_event`. Migrazione `0015_storico_immutabile`. Nessun TBD bloccante (TBD-11/12/13 non toccano il meccanismo).

### Scelte PROVVISORIE da confermare dal titolare
| Id | Valore adottato | Nota |
|---|---|---|
| H1 | Si rettificano solo gli eventi di aggregato `visita` di tipo `visita.orari_effettivi` e `visita.completata` (elenco chiuso, PER-027: orari effettivi e riapertura di una visita completata; costante `EVENTI_RETTIFICABILI` e trigger di 0015); ogni altro evento di visita e gli `account_permessi` sono fatti di sistema (409 `evento_non_rettificabile`); rettifica di rettifica 409 `rettifica_non_rettificabile` | Scelta restrittiva |
| H2 | Una sola rettifica per evento (indice unico parziale: il doppio invio dà 409, non duplica) e mai una rettifica di una rettifica (trigger BEFORE INSERT) | Sostituisce l'idempotenza esplicita; più rettifiche successive vanno decise dal titolare |
| H3 | Chiave `operativo.visita.rettificare` (PER-027) sulla sede dell'evento: D (A*) e A (C) con la chiave, O mai (403 prima della validazione del corpo, salvo JSON sintatticamente malformato: 422 di FastAPI prima del ruolo, stesso limite noto di W-SEC-009); deny per sede rispettato. `before`/`after` della rettifica ammettono solo chiavi già presenti nell'evento originale (altrimenti 422 `chiave_non_ammessa`) | La condizione «C» dell'A non è ulteriormente specificata: si applica la sola chiave |
| H4 | Evento di un'altra azienda, inesistente o di una sede fuori ambito/con deny: 404 uniforme (motivi distinti solo nell'audit di sicurezza) | Nessuna rivelazione |
| H5 | La rettifica è un nuovo evento con `event_type = 'rettifica'`, `reason_code` obbligatorio (codice, mai testo libero), stessa sede e stesso aggregato dell'originale (FK composta a cinque colonne nel DB), `before`/`after` minimali piatti | L'originale resta identico; `rettifica` è riservato alle rettifiche (CHECK) |
| H6 | `before_after_minimal`: `before`/`after` assenti, null o oggetti piatti con valori stringa (CHECK nel DB) | Chiude un residuo di W-LIF-008 |
| H7 | `aggregate_type`: `Literal` e tupla del codice derivati da un'unica definizione (`TipoAggregato`); un test confronta il CHECK del database | Chiude un residuo di W-LIF-008 |
| H8 | Il downgrade è fail closed: se esiste anche una sola rettifica (verificata azienda per azienda) fallisce con errore chiaro (55000) e nessuna modifica; senza rettifiche non tocca alcuna riga né FORCE RLS | Nessuna riscrittura dello storico (PER-064); tornare indietro con rettifiche richiede una decisione del titolare (W-SEC-008) |

### Cosa è stato fatto
- **Immutabilità** (0015): REVOKE esplicito di UPDATE/DELETE/TRUNCATE/REFERENCES/TRIGGER al runtime (resta SELECT e INSERT a colonne) e di ogni privilegio alla manutenzione; trigger BEFORE UPDATE/DELETE per riga e BEFORE TRUNCATE per istruzione per chiunque, proprietario compreso (errore 55000), sul modello di 0012. Nessuna `SECURITY DEFINER`, nessun BYPASSRLS.
- **Rettifica**: colonna `corrects_event_id`, FK composta `(tenant_id, corrects_event_id, site_id, aggregate_type, aggregate_id)`, CHECK di coerenza, indice unico parziale, trigger BEFORE INSERT. Rotta `POST /api/v1/tenants/{tenant_id}/operational-history/{event_id}/corrections` (`storico_operativo_rettifica`, 201), audit di sicurezza `storico.rettifica` (consentito e negato). Nessuna rotta di modifica o cancellazione. L'elenco espone `corrects_event_id`.
- **Adeguamenti a test esistenti** (nessun test negativo né policy RLS toccati): revisione di testa `0014` diventa `0015` in 6 asserzioni; `solo_rettifica_consentita` ammesso in `test_tenant_percorso`.
- **Contratto**: `backend/openapi.json` e `packages/api-types/schema.d.ts` rigenerati.

### Prove (esito locale, PostgreSQL 16, ruolo applicativo reale)
| Prova | Esito locale |
|---|---|
| `tests/test_migrazione_0015.py`: privilegi effettivi (nessuna colonna aggiornabile), UPDATE/DELETE/TRUNCATE negati a runtime, manutenzione e proprietario (trigger), forma piatta (12 casi negativi, anche con before/after null, + positivi), elenco chiuso degli eventi rettificabili (e coincidenza con il trigger), coincidenza `TIPI_AGGREGATO`/CHECK, vincoli della rettifica (sede, aggregato, motivo, tipo, doppia, di rettifica, `account_permessi`), nessuna rettifica tra aziende, downgrade rifiutato con rettifiche (tabella intatta) e downgrade/risalita senza rettifiche (FORCE RLS resta attivo) | PASS |
| `tests/test_storico_immutabile_api.py`: CA-HIS-001-01 (rettifica crea un nuovo evento, originale identico campo per campo, audit); modifica diretta negata a runtime e proprietario, nessuna rotta PUT/PATCH/DELETE; rettifica negata a O (anche con corpo malformato), ad A con deny, fuori sede, ad altra azienda (404 uniforme), su `account_permessi`, doppia e di rettifica (409); corpo non valido (422, anche chiavi non presenti nell'originale) senza eventi; altri eventi di visita 409; JSON malformato 422 | PASS |
| Suite backend completa | 969 passed, 20 skipped (broker assente: NOT_RUN) |
| `ruff check`, `ruff format --check`, `mypy`, `tests/harness` (118), gitleaks, tipi frontend | PASS |
| CI | NOT_RUN finché la PR non è aperta e `ci-ok` verde |

### Revisione indipendente: rilievi e esiti
| N. | Rilievo | Esito |
|---|---|---|
| 1 | CHECK `forma_piatta` aggirabile con before o after null (percorso strict+silent restituiva NULL) | Corretto: percorsi strict senza `silent`, valori interni esaminati solo se before/after sono oggetti, tipo dell'oggetto radice verificato. Test: `{"after": null, "before": {"x": 1}}`, `{"after": {"x": 1}, "before": null}`, `{"after": null, "before": {"x": ["1"]}}` e varianti rifiutati; validi (`null`, `{}`, oggetti di stringhe) accettati |
| 2 | Rettifica con chiavi e valori liberi (rischio dati personali) | Corretto: solo chiavi già presenti in before/after dell'originale, valori validati come prima; altrimenti 422 `chiave_non_ammessa`. Test con chiave `nome` e chiave in più |
| 3 | Downgrade H8 riscriveva lo storico (contro PER-064) | Corretto: downgrade fail closed (errore se esistono rettifiche, nessuna modifica; senza rettifiche nessuna riga toccata e FORCE RLS invariato). Test: caso con rettifiche (errore, tabella intatta, revisione 0015) e caso senza (downgrade, risalita, `relforcerowsecurity` true). Per i test, `svuota_rettifiche_di_prova` toglie le rettifiche sintetiche prima del `downgrade base` nelle fixture (limite DDL del proprietario, solo test) |
| 4 | PER-027 riguarda orari effettivi e riapertura di visita completata | Corretto: elenco chiuso `visita.orari_effettivi`, `visita.completata` (costante e trigger BEFORE INSERT, test di coincidenza); altri eventi di visita 409; dati sintetici adeguati. H1/H3 aggiornate. VALORI PROVVISORI, da confermare |
| 5 | JSON malformato: 422 prima del ruolo | Documentato (H3, stesso limite noto di W-SEC-009) e fissato da un test |
| 6 | `IntegrityError` non distinti in `rettifica` | Corretto: indice unico (23505) `evento_gia_rettificato`; trigger 23514 `rettifica_non_rettificabile` o `evento_non_rettificabile` (nome del vincolo); altro: rilanciato |
| 7 | `in (403, 404)` in un test | Corretto: atteso 404 uniforme (H4) |

### Residui
- **Cancellazione/anonimizzazione legittima e retention: W-SEC-008 e TBD-13.** Volutamente non esiste alcuna via dal runtime; la procedura futura sarà separata e auditata e dovrà gestire i trigger solo nel proprio perimetro.
- **Limite DDL**: un DBA con DDL (`ALTER TABLE ... DISABLE TRIGGER`) o superutente può ancora aggirare i trigger; nessuna catena di hash in M03.
- **Storico visite reale: M06; messaggi: M09.** In M03 la rettifica opera su eventi di visita sintetici.
- **Condizione «C» di PER-027 per l'Amministrativo** e rettifiche successive alla prima (H2): da chiarire con il titolare.
- Stato complessivo: al massimo PASS parziale di TV-HIS-001 / CA-HIS-001-01 (storico reale di visite non ancora esistente).

### /code-review di W-HIS-001 (livello high): 3 importanti, 2 minori
| Rilievo | Esito |
|---|---|
| Rettifica oltre i 512 byte del CHECK di 0014: 500 senza audit | Corretto: 422 `troppo_grande` con audit; prova |
| Rettifica vuota (`{}`) accettata e occupava l'unica rettifica ammessa | Corretto: 422; prova che la rettifica vera resta possibile |
| Downgrade: una rettifica poteva arrivare fra il conteggio e il DROP | Corretto: `LOCK TABLE ... SHARE ROW EXCLUSIVE` prima del conteggio |
| Negazione `chiave_non_ammessa` senza evento e sede nell'audit | Corretto |
| Funzione del trigger senza `search_path` fisso | Corretto (`SET search_path = public, pg_temp`, nomi qualificati) |

## W-HUB-016 — parte 1 (server): evidenze e residui (branch `claude/project-thread-20xlia`)

Una sede operativa alla volta. REQ-HUB-016, CA-HUB-016-01 («passare da una sede a un'altra; dati e bozze separati, rifiuto modifica con ID di sede diversa»), HCM-08 API-002 (`S`, `M`), `POST /me/context` e `GET T/sites` (D/A), HCM-09, DEC-31, DEC-36. Migrazione `0016_contesto_sede`. Questa consegna è solo backend: l'hub (parte 2: accesso, header azienda/sede, selettore, bozze in memoria per sede) arriva dopo.

### Scelte PROVVISORIE da confermare dal titolare
| Id | Valore adottato | Nota |
|---|---|---|
| U1 | (segue la baseline: percorso `S`, HCM-08:19, e `POST /me/context`, HCM-08:56; NON è una deroga GOV-03; provvisori solo i dettagli: 409 senza contesto) Sede attiva = sede nel percorso `S` (`/tenants/{t}/sites/{s}/...`) più contesto salvato nella sessione lato server (`session.context_site_id`) con `POST /me/context {site_id}`. Nessun header `X-HCM-Site`, nessuna sede nel ticket | Il ticket resta senza ambiti; il contesto cade con la revoca/scadenza della sessione (DEC-36) |
| U2 | (segue la baseline HCM-08:19 e HCM-08:56, nessuna deroga GOV-03; provvisori solo i dettagli: scritture `T` non vincolate al contesto) Prova del rifiuto con una rotta `S` registrata SOLO nell'app di prova (assente dall'OpenAPI di produzione) + test architetturale che obbliga ogni rotta con segmento `{site_id}` dopo `sites` (altro nome = difetto) a usare la guardia `sessione_sede` e a non leggere il percorso. Le scritture a livello `T` con `site_id` nel corpo (deleghe, eccezioni, rettifiche) restano SENZA controllo del contesto (gestione della Direzione) | Provvisorio, da CONFERMARE dal titolare: da riesaminare quando nascono le rotte operative di sede (M06). Le rotte che scrivono devono rileggere ambito e contesto nella propria transazione con `sedi.verifica_in` (TOCTOU), imposto dal test architetturale |
| U7 | Fuori da D/A (O): `GET /me` restituisce `sites=[]` e `context_site_id=null` e la guardia di sede risponde 403 `ruolo_non_consentito` con audit (non 409). Scelta restrittiva, coerente con `GET T/sites` (403) | Provvisoria: la «sede corrente» dell'O è da definire con M06/W-APP-011 |
| U3 | (parte 2) accesso minimo nell'hub: codice azienda, username, password (DEC-35) e passo TOTP | Frontend |
| U4 | (parte 2) una sola sede: selezionata da sola e visibile nell'header; più sedi: scelta esplicita con conferma; l'ultima sede NON si ricorda tra sessioni (restrittivo) | Il titolare può cambiarlo |
| U5 | (parte 2) font di sistema e token proposti in un solo file, provvisori finché il titolare non conferma (DEC-22) | Frontend |
| U6 | Playwright non registrato (DEC-16): L07 su browser NOT_RUN; prove con Vitest + Testing Library e integrazione | Frontend |

Scelte tecniche della parte 1 (restrittive, registrate qui):
- `POST /me/context` e `GET T/sites`: solo D e A (O: 403 con audit `ruolo_non_consentito`). Il contesto non amplia i permessi: l'ambito resta quello dell'account riletto dal database a ogni richiesta; una sede di un'altra azienda, inesistente o fuori ambito dà lo stesso 404 uniforme.
- Guardia `sessione_sede` (dipende da `sessione_tenant`, DEC-31): sede del percorso fra le sedi dell'attore (altrimenti 404 e audit `sede_non_disponibile`) e uguale al contesto della sessione (altrimenti 409 `contesto_sede_diverso`, audit con `scope_site_id`). Senza contesto: 409 (fail closed) per D/A; per O 403 `ruolo_non_consentito` (U7). La guardia legge `site_id` solo dal percorso (`Path`, `request.path_params`): una query `?site_id=` non lo sostituisce. Sede tolta dall'ambito: il contesto non vale più (`/me` restituisce `context_site_id` nullo) e la richiesta sulla sede tolta è 404.
- `site_id` malformato sotto `/tenants/{t}/sites/`: 404 uniforme prima della validazione, anche con corpo JSON malformato (esteso `prima_della_validazione`). Con sede UUID valida e richiesta non valida (corpo malformato) si esegue lo stesso controllo d'ambito: fuori ambito 404 uniforme con audit, in ambito resta il 422. L'audit di `tenant_diverso` sulle rotte di sede usa il prefisso `sede.`.
- `GET /me`: aggiunti `tenant_id`, `tenant_name` (DEC-40: eccezione nominata alla guardia DEC-31, solo uscita), `sites` (id, code, name, timezone) e `context_site_id`.
- Ultima scrittura vince fra due schede della stessa sessione: la scheda che non ha cambiato sede riceve 409 e deve riselezionare; sessioni diverse dello stesso account hanno contesti indipendenti.

### Cosa è stato fatto
- Migrazione `0016`: `session.context_site_id` nullable, FK composta `(tenant_id, context_site_id)` verso `site (tenant_id, id)`; RLS invariata (FORCE, una policy FOR ALL con USING e WITH CHECK); nessun nuovo privilegio; trigger `session_invarianti` invariato (su sessione revocata nessuna colonna cambia). Indice `session_context_site_idx` su `(tenant_id, context_site_id)`. Downgrade: elimina colonna, FK e indice; i contesti si perdono (gli utenti riselezionano la sede); sessioni intatte.
- Modulo `sedi.py` (servizio, modelli, `SedeAttiva`, `verifica_in` per la rilettura nella transazione della scrittura, errore 409), rotte `GET /tenants/{t}/sites` (`sedi_elenco`) e `POST /me/context` (`me_contesto_imposta`), `app.state.sessione_sede` esposto per le prove.
- Adeguamenti a test esistenti (nessun test negativo né policy RLS toccati): revisione di testa `0015` diventa `0016` in 8 asserzioni.
- Contratto: `backend/openapi.json` e `packages/api-types/schema.d.ts` rigenerati.

### Prove (esito locale, PostgreSQL 16, ruolo applicativo reale)
| Prova | Esito locale |
|---|---|
| `tests/test_sede_attiva.py` (18, più rilettura TOCTOU di contesto e ambito e ramo `rowcount == 0` con orologio iniettato): `/me` con azienda, sedi e contesto senza fughe; elenco sedi (ambito, O 403, altro tenant 404); scelta del contesto e audit; O 403; sede di altra azienda, fuori ambito e inesistente = stesso 404; corpo rigido; contesto A e scrittura su B = 409 senza effetti; senza contesto 409; sede altrui nel percorso 404 con audit e tenant diverso; sede malformata 404 prima della validazione (anche JSON malformato); sede tolta; due schede e due sessioni; il contesto non amplia i permessi (delega su una sede non vale sull'altra); revoca e scadenza| PASS |
| `tests/test_sede_architettura.py` (2, SENZA database, mai SKIPPED): ogni rotta con parametro dopo `sites` usa la guardia, il parametro deve chiamarsi `{site_id}` (`{s}` e un difetto), non legge il percorso e, se scrive, richiama `verifica_in`; il controllo segnala rotte difettose | PASS |
| `tests/test_migrazione_0016.py` (6): colonna, indice e FK composta, RLS/FORCE/policy, positivo e negativi con ruolo applicativo (altra azienda, senza contesto, manutenzione), sessione revocata, downgrade e risalita | PASS |
| Suite backend completa | 1002 passed, 20 skipped (broker assente: NOT_RUN) |
| `ruff check`, `ruff format --check`, `mypy`, tipi e test frontend (12), `tests/harness` (118) | PASS |
| CI, E2E su browser | NOT_RUN |
| CA-HUB-016-01 / TV-HUB-016 lato server | Al massimo PASS PARZIALE: provato solo su una rotta di prova (U2), non su rotte operative; la parte hub e NOT_STARTED. Non e un PASS del criterio |

### Residui
- Rotte operative di sede (M06): oggi la guardia è provata solo su una rotta di prova (U2); le scritture a livello `T` con `site_id` nel corpo non controllano il contesto.
- O non sceglie la sede (HCM-08: «nessuna sede arbitraria per O»): la «sede corrente effettiva» dell'O (assegnazioni) è da definire con M06/W-APP-011; per ora le rotte `S` rispondono 403 a O (U7).
- `scope_changed` NON implementato: al cambio di sede o di ambito le sottoscrizioni WebSocket/realtime già aperte NON si chiudono e l'hub non riceve alcuna notifica (residuo già aperto di W-SEC-004, da chiudere con la parte 2 o M06). Il database resta fonte di verità per ogni scrittura, non per i canali già aperti.
- TOCTOU residuo: la guardia `sessione_sede` legge in una transazione chiusa prima del gestore; `verifica_in` rilegge nella transazione della scrittura (provato: cambio di contesto e ambito fra guardia e scrittura danno 409/404 senza effetti), ma sotto READ COMMITTED senza blocco di riga resta una finestra fra la rilettura e il commit. Le rotte operative future devono usare `verifica_in` (imposto dal test architetturale).
- FK `NO ACTION` + sessioni revocate immutabili (trigger): una sede usata come contesto da una sessione, anche revocata o scaduta, non si potrà cancellare; si disattivano le sedi. Se servisse cancellarle, serve una decisione del titolare (es. `ON DELETE` o pulizia delle sessioni scadute).
- Parte 2 (hub) e prove su browser: NOT_STARTED.

### Revisione indipendente parte 1: rilievi ed esiti
| Rilievo | Esito |
|---|---|
| I1 audit della sede malformata con `attore_verificato=True` senza lettura del DB | Corretto: evento con `verificato=False` come `tenant_diverso`; asserzione su `attore_verificato` in `test_sede_attiva.py` (5 non verificati, 1 verificato per la sede ignota letta dal DB) |
| I2 TOCTOU di `SedeAttiva` | Mitigato: `sedi.verifica_in(conn, sede, adesso)` rilegge ambito e contesto sulla connessione della scrittura; usata nella rotta di prova; documentato in `SedeAttiva` e nel modulo; il test architetturale impone `verifica_in` alle rotte che scrivono; prove di cambio di contesto e di ambito fra guardia e scrittura. Residuo READ COMMITTED nei residui |
| I3 regex `NOME_TENANT` senza `organization` | Applicato dopo DEC-40: regex rafforzata con `organi[sz]zation`, campi rinominati `tenant_id`/`tenant_name` con eccezione nominata per il solo `ProfiloPubblico` |
| M1 test architetturale marcato db e SKIPPED senza PostgreSQL | Corretto: `tests/test_sede_architettura.py` senza marcatore, `create_app` senza database, rotte riconosciute dal segmento dopo `sites` con qualunque nome |
| M2 FK NO ACTION con sessioni immutabili; indice mancante | Residuo registrato; indice `session_context_site_idx` aggiunto in 0016 e verificato nel test della migrazione (anche nel downgrade e nella risalita) |
| M3 ramo `rowcount == 0` non provato | Corretto: prova con orologio iniettato (sessione scaduta fra verifica e scrittura = 401, nessun contesto scritto, negazione registrata) |
| M4 `scope_changed` | Residuo esplicito (sottoscrizioni non chiuse al cambio di sede) |
| M5 stato di CA-HUB-016-01 e di U2 | Dichiarato: CA/TV lato server al massimo PASS parziale (rotta di prova); U2 provvisoria da confermare dal titolare |

### /code-review parte 1: rilievi ed esiti
| Rilievo | Esito |
|---|---|
| 1 test architetturale accettava qualunque nome dopo `sites`, la guardia legge `site_id` | Corretto: il segmento deve essere esattamente `{site_id}` (altrimenti difetto); la guardia legge il parametro di percorso (`Path`, `request.path_params`); test: `{s}` segnalata, query `?site_id=` ignorata |
| 2 sede valida fuori ambito + corpo malformato = 422 senza audit | Corretto: `prima_della_validazione` esegue il controllo d'ambito; fuori ambito 404 uniforme con audit, in ambito resta 422; test |
| 3 `/me` espone `sites` all'Operatore | Corretto: per ruoli fuori da D/A `sites=[]` e `context_site_id=null` (U7 provvisoria); test |
| 4 `registra_tenant_diverso` con codice `account.` sulle rotte di sede | Corretto: prefisso `sede.`; test sull'`action_code` |
| 5 guardia: ruolo fuori da D/A = 409 | Corretto: 403 `ruolo_non_consentito` con audit; test |
| 6 conteggi test discordi fra HANDOFF e README | Allineati: 1002 passed, 20 skipped |
| 7 U1/U2 presentate come scelte provvisorie | Corretto: seguono la baseline (HCM-08:19, HCM-08:56), non sono deroga GOV-03; provvisori solo i dettagli |
| Campi `organization_*` di `/me` e regex `NOME_TENANT` (I3) | Chiuso con DEC-40 (scelta del titolare, 2026-12-06) |
| FK `NO ACTION` con sessioni revocate immutabili | Residuo già registrato (sezione Residui), invariato |

## W-HUB-016 — parte 2 (hub): evidenze e residui (PR #77)
| Voce | Stato |
|---|---|
| Accesso (codice azienda + username + password, TOTP), intestazione azienda/sede, scelta sede con conferma, contesto per sede (AbortController, dati svuotati), bozze in memoria per (azienda, account, sede), 409/404 -> scelta, 401 -> accesso | Vitest 24 PASS |
| Revisione indipendente (code-reviewer): ambito eventi `site:<id>` invece di `sede`; esito del logout controllato con avviso; contatore di generazione contro risposte tardive dopo uscita | Corretti con test |
| Token visivi in `frontend/src/stile/token.css` | Provvisori (U5), da confermare col titolare |
| Prova su browser reale, cookie/CSRF reali, contrasto AA, tastiera | NOT_RUN (Playwright non registrato, DEC-16) |
| Pagina "Appunto provvisorio" | Solo supporto di prova delle bozze: da sostituire con le pagine vere |
| Codice `contesto_sede_diverso` nel corpo non distinto dal 404 | Residuo minore |

## W-APP-011 — evidenze e residui (branch `claude/project-thread-20xlia`)
| Voce | Stato |
|---|---|
| Accesso nell'app (codice azienda + username + password, TOTP), riavvio con refresh valido senza password, 401 -> Accesso con coda conservata, rete assente -> sessione presente non verificata | Vitest PASS |
| Coda locale legata all'account (migrazione locale 2; voci di altri account e precedenti non lette né inviate) | Vitest PASS |
| Biometria facoltativa con `expo-secure-store` (`requireAuthentication`), nessuna libreria nuova; fail closed, orologio di sistema + monotono, generazione contro le corse | Vitest PASS; prompt reale NOT_RUN |
| Permessi di posizione bloccati in `app.json` + test statico | PASS |
| Scelte provvisorie da confermare col titolare | P1 biometria spenta per default; P2 sblocco a freddo e dopo 5 min in background (blocco locale, la sessione non si chiude); P3 logout impedito con pendenti, consentito con soli conflitti; P4 coda per account; P5 fallimento biometrico -> accesso completo |
| Prova su emulatore in CI con accesso vero a un server di prova (scelta del titolare 2026-12-07): accesso, DB cifrato, sessione e coda dopo il riavvio | PASS (android-build) |
| Prompt biometrico reale, permesso biometrico nel manifest finale, `performance.now` in background su Android | NOT_RUN (TBD-23) |
| Cambio iniziale della password nell'app | Residuo: solo avviso, si fa dall'hub |
| Voci della coda create prima della migrazione locale 2 (senza account) | Restano cifrate e invisibili: decidere migrazione o pulizia con dati veri |

## W-OFF-003 — parte 1 (server): evidenze e residui (branch `claude/project-thread-20xlia`)
| Voce | Stato |
|---|---|
| Migrazione 0017: `device`, `offline_grant`, `session.device_id` (FK composte, RLS forzata, niente DELETE, trigger di immutabilità e revoca solo NULL -> valore, CHECK 24 h, controlli in INSERT su dispositivo/sessione revocati e scadenza oltre la sessione) | pytest PASS (up/down/up) |
| `POST /api/v1/me/sync/handshake`: solo O e client android; titolo scaduto mai esteso; revoca prevale su scadenza; scadenza naturale della sessione non registrata come revoca; sessione legata al primo dispositivo (altra installazione: 403) | pytest PASS |
| Revisione indipendente (DEC-26): 2 importanti e 3 minori | Corretti con test |
| Valori provvisori da confermare col titolare | Q1 24 h dall'handshake con tetto alla scadenza assoluta della sessione; Q2 solo O e client android; Q3 un titolo per ogni sede dell'O; Q4 (app) orologio indietro di oltre 2 min = scaduto; Q5 un titolo attivo per dispositivo e sede (precedenti `superseded`); Q6 dispositivo revocato: nessun titolo e sessioni legate revocate; Q7 nessuna pulizia dei titoli (TBD-13) |
| Revoca implicita: sessione revocata o `auth_revision` aumentata (anche cambio password) revocano i titoli emessi prima | Restrittivo, da confermare |
| Identità del dispositivo dichiarata dal client (`app_instance_id`), legata alla sessione al primo handshake | Residuo: nessuna attestazione del dispositivo (TBD-23) |
| `sync_cursor`, wipe, visita in corso (DEC-29), pendenti "da verificare" (DEC-30), rotta di revoca del dispositivo | W-OFF-001/002, W-SEC-007 |
| Parte 2 (app) | Vedi sezione seguente |

## W-OFF-003 — parte 2 (app): evidenze e residui
| Voce | Stato |
|---|---|
| Titolo locale per azienda+account nell'archivio sicuro; stati valido/scaduto/revocato/assente; il client non estende mai la scadenza; i grant ricevuti sostituiscono esattamente i precedenti (scadenza dall'ultimo contatto, DEC-28); sede tolta -> grant sparisce | Vitest PASS |
| Orologio: ora del server + tempo trascorso (massimo fra sistema e monotono); orologio indietro di oltre 2 min = scaduto (Q4) | Vitest PASS |
| Handshake dopo accesso, rinnovo e riconnessione; 401 -> sessione terminata con coda conservata; 403 -> "non disponibile" e titolo revocato anche su disco; 404 sul grant presentato -> scartato; rete assente -> nessun cambiamento | Vitest PASS |
| Revisione indipendente (DEC-26): 1 bloccante (grant sostituiti segnati revocati), 2 importanti, 3 minori | Corretti con test |
| Home: riga di stato del lavoro offline; nessun blocco delle funzioni | Il blocco dell'uso offline e la visita in corso (DEC-29) sono di W-OFF-001 |
| 401 sull'handshake dopo un rinnovo fallito per sola rete: la sessione termina | Restrittivo, coda conservata |
| Tempo monotono azzerato dal riavvio dell'app; listener di rete senza test (nativo); prova su emulatore della riga di stato | Residui; la CI emulatore riprova accesso, DB e coda |

## W-OFF-001 — evidenze e residui (app)
| Voce | Stato |
|---|---|
| Porta offline (`porta-offline-pura.ts`): nuove operazioni solo con titolo valido; con titolo scaduto si chiude solo l'operazione aperta (DEC-29), marcata `dopo_scadenza` con il grant dell'apertura; mai cancellazioni per scadenza | Vitest PASS |
| Operazione aperta (segnaposto della visita, migrazione locale 3): una per account, atomica con la voce in coda (transazione SQLite), sopravvive al riavvio | Vitest PASS (archivio in memoria); SQLite reale solo su emulatore |
| Coda protetta: cifrata e per account (W-APP-011); con titolo non valido si vedono solo i conteggi; nessun invio senza handshake riuscito e titolo salvato | Vitest PASS |
| Revisione indipendente (DEC-26): 3 importanti, 5 minori | Corretti con test |
| Valori provvisori da confermare col titolare | V1 nuova operazione solo con titolo valido anche online; V2 chiusura entro 2 h dalla scadenza (**DEC-41**, confermato dal titolare); V3 con revoca la chiusura è negata e l'operazione resta "da verificare"; V4 nessun invio senza handshake riuscito; V5 coda solo conteggi con titolo non valido |
| Visita reale, ricezione e revisione amministrativa dei pendenti "dopo scadenza", blocco dei dati scaricati in cache | M06 |
| Canale di consegna dei pendenti dopo una revoca (V6, API-018 TBD) | Da decidere col titolare con W-SEC-007 / M06 |

## W-OFF-002 — evidenze e residui
| Voce | Stato |
|---|---|
| Server: 8 prove di revoca alla riconnessione (sessione revocata, account sospeso, permessi ridotti, cambio password, sede tolta, dispositivo revocato, azienda disattivata da fixture, cross-tenant): handshake rifiutato o titolo `revocato`, nessun titolo nuovo, dati server intatti (solo colonne di revoca da NULL a un motivo) | pytest PASS |
| App: handshake prima di ogni invio; revoca applicata alla riconnessione; voci mai cancellate; scritture della coda condizionate allo stato; marcatura in sospeso persistente | Vitest PASS |
| Regola "opzione A" (**DEC-42**, scelta del titolare 2026-12-07): il telefono marca `da_verificare` solo con `device_revoked`; con 401/403/titolo revocato le voci restano in attesa e partono dopo un nuovo accesso valido; la classificazione "da verificare" delle revoche vere la fa il server alla ricezione | Approvata; canale di ricezione e revisione amministrativa: M06 (V6) |
| DEC-30 | Realizzata solo in parte: nessun canale di consegna dei pendenti dopo revoca |
| Rotta di disattivazione dell'azienda (simulata via SQL) e revoca amministrativa del dispositivo | M04 / W-SEC-007 |
| Reinstallazione dopo dispositivo revocato: nuovo `app_instance_id`, nuovi titoli | Da trattare in W-SEC-007 |

## W-SEC-007 — parte 1 (server): evidenze e residui
| Voce | Stato |
|---|---|
| Migrazione 0018: stato della cancellazione remota su `device` (richiesta, consegna, conferma con esito e numero di attività trattenute), un passo alla volta da NULL a valore anche su un dispositivo revocato; il resto della riga revocata resta congelato | pytest PASS (up/down/up, negativi) |
| `GET .../accounts/{id}/devices` e `POST .../devices/{id}/revoke` per D/A (chiave `sessioni.ordinari.gestire`, PER-012; solo dispositivi di operatori; A solo dentro il proprio ambito; mai `app_instance_id`); la revoca chiude sessioni e titoli e avvisa i WebSocket | pytest PASS |
| Revisione indipendente (DEC-26) | OK; R1-R3 bassi corretti |
| Decisioni del titolare per la parte 2 | DEC-43 (sessioni limitate al solo wipe), DEC-44 (attività non inviate tenute cifrate "da verificare"), DEC-45 (`expo-local-authentication`) |
| Rotta di wipe, consegna nell'handshake, conferma | Parte 2 server, sotto |
| App (esecuzione wipe, blocco schermo) | Parte 2 app |
| Schermate dell'hub per i dispositivi (UI-ADM-03) | M04 |

## W-SEC-007 — parte 2 (server): evidenze e residui
| Voce | Stato |
|---|---|
| `POST .../accounts/{a}/devices/{d}/wipe` per D/A (chiave `dispositivo.wipe` su ogni sede dell'operatore, corpo `{reason_code, unsynced_risk_acknowledged: true}`); revoca dispositivo e titoli, non le sessioni (DEC-43); idempotente, non annullabile | pytest PASS |
| Sessione limitata: controllo unico in `identita.carica_attore`; ogni rotta non pubblica tranne handshake e wipe-ack risponde 403 `dispositivo_in_cancellazione` (enumerazione da OpenAPI), anche con corpo non valido; WebSocket rifiutato o chiuso con frame `device_wipe_requested` | pytest PASS |
| Handshake con campo `wipe`, prima consegna registrata; `POST /api/v1/me/sync/wipe-ack` (`completo` / `parziale_pendenti` con `pending_count`), alla conferma chiude le sessioni legate | pytest PASS |
| Audit: `dispositivi.account.wipe`, `offline.wipe_delivered`, `offline.wipe_ack`, negazioni `sessione.limitata_negata` (al più una per sessione al minuto per replica); solo codici e UUID | pytest PASS |
| Concorrenza wipe / primo handshake (barriera, 5 ripetizioni); revoca dopo wipe chiude anche le sessioni limitate | pytest PASS |
| Revisione indipendente (DEC-26) | 2 importanti, 4 minori: R1 (500 su corpo non valido) corretto; R3, R5 corretti; R2, R4, R6 sotto |
| W1. Dispositivo già cancellato e confermato non era più cancellabile se riusato con la stessa installazione (vincolo `device_istanza_key` di 0017) | Risolto con DEC-46, migrazione 0019 (indice unico parziale sulle righe attive; nuova riga al primo handshake dopo la conferma); pytest PASS |
| W2. Una sessione non ancora legata (prima del suo handshake) non è limitata; lo diventa al primo handshake | Residuo dichiarato |
| W3. `reason_code` libero entro `^[a-z][a-z_]{2,39}$` (anche nella revoca): meglio un elenco chiuso di motivi | CHIUSO con W-SEC-012: elenco chiuso (provvisorio) su revoca e wipe |
| W4. Se la risposta del wipe-ack si perde, il telefono riceve 401 e deve rifare accesso e handshake (`wipe=null`; dal DEC-46 `device_revoked=false`, nuova riga attiva, e la ripetizione del wipe-ack resta 200 idempotente) | Da gestire nell'app (parte 2 app) |
| Test con broker (`HCM_BROKER_URL`): diffusione del frame wipe fra repliche | NOT_RUN in locale |
| W5. Revisione indipendente di DEC-46 | OK, nessun bloccante; rilievi bassi sotto |
| W6. Il wipe-ack ripetuto risponde con la riga confermata dell'installazione anche se la sessione è legata alla riga nuova (nessuna scrittura, nessun accesso fra account) | Scelta voluta per l'idempotenza; da rivedere se si preferisce 409 |
| W7. Dopo un riuso reale il downgrade di 0019 fallisce di proposito: il rollback richiede una decisione del titolare | Da scrivere nel runbook di rilascio (M12) |
| W8. Elenco dispositivi con `LIMIT 100` senza paginazione: con molti riusi le righe vecchie possono non comparire | Paginazione con le schermate dell'hub (M04) |
| W9. Prove mancanti: titolo della riga vecchia presentato sulla riga nuova; concorrenza wipe-ack / primo handshake della nuova sessione | CHIUSO con W-SEC-012: `backend/tests/test_wipe_riuso_installazione.py` (pytest PASS) |

## W-SEC-007 — parte app: evidenze e residui
| Voce | Stato |
|---|---|
| Esecutore del wipe (DEC-44, DEC-47): voci non inviate marcate `da_verificare` e tenute cifrate, anche quelle in conflitto (regola unica `contaNelWipe`); cancellati titoli offline e marcature di revoca di tutti gli account del telefono (indice `hcm.ambiti.v1`), operazione aperta e preferenze; conservati `app_instance_id` e chiave del DB; ack `completo`/`parziale_pendenti` con ritentativi (1 s, 3 s); credenziali cancellate solo dopo l'ack o un 401 | Vitest PASS |
| Ripresa: flag persistente `in_corso` / `da_confermare` / `ack_perso`; lettura del flag in errore = `in_corso` (fail closed); `ack_perso` si chiude al primo handshake riuscito con `wipe=null` (anche con `device_revoked=false`, DEC-46) e non vale mai come pulizia già fatta | Vitest PASS |
| 403 `dispositivo_in_cancellazione` su qualsiasi rotta → handshake e wipe; frame WS `device_wipe_requested` → rinnovo + handshake senza logout | Vitest PASS (client WS non ancora presente nell'app) |
| Blocco schermo con `expo-local-authentication` 58.0.3 (DEC-45), registrata in `project/dependencies.toml` | Vitest PASS; registro, licenze e audit conformi |
| Revisione indipendente (DEC-26) | 1 bloccante, 4 importanti, 3 minori: tutti corretti; I2 deciso dal titolare (DEC-47) |
| A1. Senza blocco schermo l'app non apre l'area dati e mostra come impostarlo (il DoR non lo dice) | Valore provvisorio da confermare prima di G-M03 |
| A2. Ack con 409: niente ritentativo, schermata "riprova", credenziali tenute | Valore provvisorio |
| A3. Client WebSocket assente nell'app: `suFrameWs` pronto e provato, da collegare con la schermata di lavoro | M04/M06 |
| A4. Prova su telefono reale (SecureStore, Keystore, `getEnrolledLevelAsync`) e con backend reale | NOT_RUN (emulatore CI: solo accesso) |
| A5. Se il processo muore dopo la pulizia ma prima di salvare `ack_perso`, il wipe non risulta confermato | Innocuo: il server riconsegna il wipe al prossimo handshake |

## W-SEC-012 — evidenze e residui (branch `w-sec-012`)
REQ-SEC-012, CA-SEC-012-01, TV-SEC-012 (HCM-14:487), HCM-04 §8.3, HCM-10 INF-024. Migrazione 0020 (nessuna tabella nuova).

| Voce | Stato |
|---|---|
| Migrazione 0020: il CHECK `security_alert_rule_code_check` ammette anche `export_anomalo` e `dispositivo_intervento`; downgrade come 0013 (CHECK precedente NOT VALID, righe conservate, privilegi e RLS invariati); up/down/up con righe | pytest PASS (`test_migrazione_0020.py`) |
| `export_anomalo` (media): almeno 3 esportazioni consentite (azione che inizia con `avvisi.PREFISSO_EXPORT` = `privacy.export`) dello stesso attore in 60 minuti, valutate in `avvisi.valuta` nella stessa transazione dell'audit; soggetto = attore; raggruppamento per ora come le altre regole; NESSUNA sospensione né blocco (account, sessioni e titoli intatti) | pytest PASS: 2 no, 3 sì, 4a aumenta `occurrences`; fuori finestra, negati, altre azioni e altri attori non contano |
| `dispositivo_intervento`: revoca (informativa) e wipe (media) del dispositivo di un operatore; soggetto = operatore; sede come le altre regole; revoca e wipe hanno gruppi distinti (la gravità del wipe non si perde dietro l'avviso della revoca); la seconda richiesta idempotente non scrive né audit né avviso | pytest PASS |
| Negazioni (A fuori sede, O): audit di negazione, nessun avviso; A e O non leggono `/security/alerts` (403); D vede gli avvisi | pytest PASS |
| Isolamento: eventi e avvisi di B non contano per A, D di A non vede avvisi di B, il ruolo applicativo con contesto di A non legge righe di B; D con mandato parziale vede solo avvisi della propria sede, quelli senza sede solo D piena | pytest PASS (ruolo applicativo reale) |
| Nessun dato personale (username, nome, email) in avvisi, audit e log | pytest PASS |
| W3 chiuso: `reason_code` di revoca e wipe del dispositivo è `Literal` chiuso (`dispositivo_perso`, `dispositivo_rubato`, `compromissione_sospetta`, `cessazione_uso`); fuori elenco = 422. Ordine: 401 (dipendenza) -> 422 (corpo) -> 403/404 (ruolo e ambito, nel servizio): un O con motivo fuori elenco riceve 422 e nessun audit di negazione. `MotivoStato` e reset TOTP invariati. OpenAPI e `packages/api-types/schema.d.ts` rigenerati, `tsc` PASS; `mobile/` e `frontend/` non usano questi campi | pytest PASS |
| W9 chiuso (DEC-46): titolo della riga vecchia presentato sulla riga nuova = 404 uniforme (`titolo_non_disponibile`), nessun titolo legato, nessuna riga creata (la transazione si annulla), riga vecchia invariata; concorrenza conferma wipe / primo handshake della sessione nuova (barriera, 5 ripetizioni): mai due righe attive, convergenza in ogni ordine | pytest PASS |
| V1. Valori PROVVISORI da confermare dal titolare prima di G-M03 (TBD-22): soglia 3 e finestra 60 minuti dell'export; gravità media (export, wipe) e informativa (revoca); elenco dei quattro `reason_code` | Da confermare |
| R1. Il fallimento della scrittura dell'avviso annulla l'azione (fail closed, stessa transazione dell'audit): se fallisce la scrittura, il wipe non si registra | Scelta voluta, residuo dichiarato |
| R2. Raggruppamento per ora: un'esportazione anomala a cavallo dell'ora può dare due avvisi | Residuo dichiarato |
| R2b. Conteggio dell'export senza serializzazione: due esportazioni concorrenti possono vedere entrambe 2 e l'avviso arriva alla successiva | Residuo; lock consultivo per attore con W-SEC-011 |
| R3. L'esportazione è solo simulata (eventi scritti col registro): le rotte `privacy.export*` arrivano con W-SEC-011, che deve usare `avvisi.PREFISSO_EXPORT` | Residuo |
| R4. "O segnala dispositivo perso" non ha rotta (M04/M06): oggi interviene solo D o A | Residuo |
| R5. Il downgrade di 0020 seguito da quello di 0013 e dalla risalita di 0013 fallisce se esistono avvisi delle regole nuove (il CHECK validato di 0013 non le ammette): le righe sono prova e non si cancellano | Residuo dichiarato (runbook M12) |
| R6. Un `grant_id` di un'altra riga presentato nel primo handshake dopo il riuso fa fallire l'intero handshake (404): l'app, che cancella i titoli col wipe, non lo presenta | Residuo dichiarato |
| Revisione indipendente (DEC-26) | NOT_RUN |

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

## W-HIS-003 — evidenze e residui (branch `w-his-003`)
REQ-HIS-003, CA-HIS-003-01 («la scadenza avvia il trattamento previsto; il legal hold impedisce la cancellazione non consentita»), SEC-POL-016, DAT-017/018/019, DEC-49. Base: W-SEC-008 (0021, `conservazione.py`). Solo backend.

| Evidenza | Esito |
|---|---|
| Rotte (DEC-31, `/api/v1/tenants/{tenant_id}/retention/legal-holds`): `POST` (crea, 201), `GET` (elenco a chiave, filtri `state`, `category`), `POST .../{hold_id}/release` (rilascio). Modulo `blocco_legale.py`; ambito: categoria e UN riferimento opaco (UUID di aggregato o di account) come legge il job | pytest PASS |
| Permesso: chiave `conservazione.blocco_legale` (nessuna riga PER propria: precisa PER-064/066), solo D; in `NON_DELEGABILI`, fuori da `ALLOW_AMMESSI` e dalle deleghe, `deny_ammesso` falso. Il servizio controlla il ruolo come primo atto, prima di ogni lettura | pytest PASS |
| CA end to end via API con il job di `hcm_retention`: D impone il blocco → il job conserva l'evento scaduto (un evento scaduto senza blocco è cancellato); D lo toglie → il job cancella; un blocco rilasciato non blocca più e se ne può imporre uno nuovo; vale anche per l'audit di sicurezza | pytest PASS |
| Negativi: A senza e con delega GDPR e O → 403 su tutte le rotte (corpo valido), nessuna riga cambia, audit di negazione; con corpo malformato 422, nessun effetto; altra azienda → 404 uniforme su tutte le rotte; D parziale fuori sede → 403 (creazione) e 404 (rilascio), elenco filtrato; corpo con campi extra, motivo o categoria fuori elenco, UUID malformato → 422; secondo blocco attivo e secondo rilascio → 409 | pytest PASS |
| Audit nella stessa transazione: `conservazione.blocco_legale.crea` e `.rilascia` (negazioni con lo stesso codice o `.elenca`): bersaglio = id del blocco, `object_code` = `<categoria>:<motivo>`; mai il riferimento né dati personali. Nessun avviso nuovo | pytest PASS |
| Migrazione 0022 (nessuna tabella nuova; RLS FORCE e policy con USING e WITH CHECK di 0021 invariate): al runtime solo `INSERT (tenant_id, category, aggregate_ref, basis_ref, authorized_by)` e `UPDATE (lifted_at, lifted_by)`; indice unico parziale sugli attivi; trigger che rifiuta `lifted_at` nel futuro (oltre 5 s). Il runtime non può DELETE, TRUNCATE, cambiare categoria, riferimento o autore, né togliere una revoca; il database rifiuta imposizione e revoca di un non-D e la scrittura fra aziende; `hcm_retention` resta senza scritture. Downgrade: toglie privilegi e indice, nessun blocco perso (restano attivi) | pytest PASS (`test_migrazione_0022.py`) |
| Suite locale: pytest backend con DB 1249 PASS, 20 SKIPPED (broker assente = NOT_RUN); `tests/harness` 118 PASS; `tests/rls` PASS; ruff, ruff format, mypy PASS; `check_baseline.sh` OK | PASS locale |
| Contratto: `openapi.json` e `schema.d.ts` rigenerati, `npm run verifica-tipi` PASS; guardie DEC-31 e test OpenAPI senza eccezioni nuove | PASS |

Nei test esistenti sono cambiati solo i riferimenti alla testa della catena (`0021` → `0022`) e, in `test_migrazione_0021.py`, la prova «il runtime non scrive blocchi»: ora vale per `hcm_retention`, mentre per il runtime resta il DELETE negato (INSERT e UPDATE di colonna sono provati in `test_migrazione_0022.py`, per decisione di DEC-49 «le rotte arrivano con W-HIS-003»).

### Valori PROVVISORI da confermare dal titolare
| Voce | Valore |
|---|---|
| L1. Motivi | Elenco chiuso: `contenzioso`, `richiesta_autorita`, `indagine_interna`, `conservazione_contrattuale` (nessun testo libero); salvato in `basis_ref`. Il database non limita i valori ammessi dal runtime oltre la forma di `basis_ref` (la lista è nel codice) |
| L2. Regola sulle sedi | Categoria storico: le sedi di un oggetto sono quelle degli eventi di storico con quell'aggregato più le sedi attive dell'account omonimo. Categoria `audit_sicurezza`: le sedi delle righe di audit coperte dal riferimento (attore, bersaglio o soggetto), non le sedi correnti dell'account; una riga senza sede o fuori mandato lascia agire solo la D piena (conseguenza: le azioni dell'account stesso senza sede, ad esempio un accesso, rendono l'oggetto di competenza della sola D piena). D che copre tutte le sedi: ogni oggetto, anche senza sede; D con mandato parziale: solo oggetti con almeno una sede, tutte nel mandato (fuori mandato o sconosciuto: 403 in creazione, 404 in rilascio, assente dall'elenco) |
| L3. Rilascio | Append-only (`lifted_at`, `lifted_by`), nessun motivo di rilascio; il secondo rilascio è 409 `transizione_non_valida` (come la risoluzione di un avviso), senza nuovo audit di successo |
| L4. Unicità | Un solo blocco attivo per categoria e riferimento; il secondo è 409 |
| L5. Lettura | L'elenco riuscito è registrato in audit (`conservazione.blocco_legale.elenca`, consentito, `object_code` `elenco`, solo codici, nessun bersaglio, come W-SEC-012); le negazioni hanno lo stesso codice; solo la Direzione lo legge |
| L6. Conflitto d'interesse | Nessuna Direzione, piena o parziale, impone o toglie un blocco il cui riferimento è il proprio account (403 `conflitto_interessi`, audit di negazione); lo fa un'altra Direzione. Con una sola D nell'azienda un blocco sul suo account non è gestibile da API (solo dal proprietario) |

### Residui (non PASS)
- TBD-13 / TV-SEC-008 restano al massimo PARZIALI (stessi della W-SEC-008): nessuna regola reale; il blocco è uno strumento senza regole validate.
- **Ordine 403/422:** nessuna dipendenza di ruolo di rotta, perché la guardia DEC-31 (`test_tenant_percorso`, `CONTROLLI_DI_RUOLO`) ammette un elenco chiuso di nomi e non l'ho modificata: un A o un O con corpo o query malformati riceve 422 prima del 403 (nessun effetto, nessun dato). Per il 403 sempre per primo basta aggiungere una dipendenza e il suo nome all'elenco (decisione del titolare).
- Il blocco è per UN riferimento: nessun blocco per intervallo, per persona su tutte le categorie o per intera azienda; un legal hold su un assistito richiede di conoscerne i riferimenti. Nessuna interfaccia nell'hub (W-HUB).
- La ricerca delle sedi di un aggregato legge lo storico per `aggregate_id`: nessun indice dedicato (da misurare con volumi reali).
- Il riferimento non è verificato contro l'esistenza dell'oggetto (un blocco preventivo su un UUID futuro è ammesso alla sola Direzione piena).
- Una Direzione sospesa o disattivata dopo l'imposizione non toglie il blocco; il rilascio richiede una Direzione attiva.
- **Identità nel database (residuo):** il database verifica il ruolo `direzione` di `authorized_by` e `lifted_by` ma non che coincidano con l'attore della sessione né che l'account sia attivo: un runtime compromesso potrebbe attribuire l'atto a un'altra Direzione. Mitigazione: solo il codice applicativo imposta l'attore dalla sessione.
- **Gara con una cancellazione in corso (residuo, READ COMMITTED):** un blocco imposto mentre la cancellazione del job è in corso e non ancora confermata non è visto dal lotto; l'API può rispondere 201 su righe già cancellate dal lotto in corso. Il blocco vale dal lotto successivo.
- Trigger `legal_hold_lifted_non_futuro` (0022): `lifted_at` oltre `clock_timestamp()` + 5 s è rifiutato (23514); provato con il ruolo runtime.
- Revisione indipendente (DEC-26): NOT_RUN (da rifare dopo queste correzioni). CI: NOT_RUN finché la PR non è aperta.
