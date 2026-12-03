# M03 — Sicurezza e multitenancy: record di milestone

Record datato (HCM-15 §9). Stato del lavoro corrente: [`HANDOFF.md`](../../HANDOFF.md). DoR e ordine dei 22 pacchetti: [01_DoR_M03.md](01_DoR_M03.md).

| Campo | Valore |
|---|---|
| Milestone | M03 — Sicurezza e multitenancy (HCM-15 §M03, r.121–133) |
| Prerequisiti | G-M02 firmato il 2026-12-03 |
| Avvio | 2026-12-03, ondata 1 (W-ARC-005) |
| Ambiente | Solo locale e CI, nessun provider (D-M03-01, consigliata; in attesa di conferma del titolare) |
| Revisione baseline | 1.1, integrità OK sul commit `4632a77` |

## Pacchetti

| Ondata | W | Issue | Stato implementazione | Stato verifica |
|---|---|---|---|---|
| 1 | W-ARC-005 Isolamento multi-tenant | #53 | IN_REVIEW | NOT_RUN (locale PASS, CI e revisione indipendente da fare) |
| 1 | W-SEC-002 Account | — | NOT_STARTED | NOT_RUN |
| 1 | W-SEC-001 RBAC e permessi individuali | — | NOT_STARTED | NOT_RUN |
| 1 | W-LIF-007 Ruoli e autorizzazioni | — | NOT_STARTED | NOT_RUN |
| 2 | W-SEC-003, W-SEC-004, W-SEC-006, W-SEC-005 | — | NOT_STARTED | NOT_RUN |
| 3 | W-SEC-009, W-LIF-008, W-HIS-001 | — | NOT_STARTED | NOT_RUN |
| 4 | W-HUB-016 | — | NOT_STARTED | NOT_RUN |
| 5 | W-APP-011, W-OFF-003, W-OFF-001, W-OFF-002, W-SEC-007, W-SEC-012 | — | NOT_STARTED (attende D-M03-02…04) | NOT_RUN |
| 6 | W-SEC-008, W-HIS-003, W-HIS-002, W-SEC-011 | — | NOT_STARTED | NOT_RUN |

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
- La manutenzione non ha policy speciali sui dati di dominio: senza contesto non vede nulla, e itera le aziende con lo stesso helper del runtime. Privilegi minimi: `tec_outbox` SELECT e UPDATE della sola colonna `pubblicato_il` (relay con `FOR UPDATE SKIP LOCKED`), `tec_job` SELECT delle sole colonne id, priorita, stato, aggiornato_il, lease_fino (riconcilia), `tenant(id)` SELECT. `tenant_registrati` rifiuta chi non è membro di `hcm_maintenance`; `contesto` accetta solo `UUID` o `PrincipalServer` (base nominale di `Sessione`), non il duck typing. Il guasto di un'azienda non ferma le altre; si registra solo la classe dell'errore.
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
| Saltare le aziende disattivate (`tenant.status`) in relay e riconcilia | Questione aperta della revisione: la manutenzione legge solo `id`; serve una decisione prima di concedere la colonna `status` | titolare / agente principale |

### Revisione indipendente e prova del difetto

- Revisione indipendente di `domain-architect` fatta sulla PR #54: 11 rilievi, tutti corretti tranne la questione aperta del salto delle aziende disattivate (riga nei residui).
- Prova del difetto (HCM-14:671): la PR #55 sintetica, senza la policy di `site`, ha reso rosso `backend-checks` con "site: nessuna policy" in `test_schema_reale_conforme` (10 failed, 37 errors). Chiusa senza unire il 2026-12-03.
