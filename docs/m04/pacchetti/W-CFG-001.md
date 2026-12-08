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
- **Primo GP da riga di comando**: `python -m hcm_backend.piattaforma crea-gestore --username … --nome …` con `HCM_DATABASE_URL_PIATTAFORMA` e `HCM_TOTP_CHIAVE` nell'ambiente. Password da getpass (due volte) o dalla prima riga di stdin; nessun argomento la accetta; non si stampa mai. Stampa l'URI `otpauth://` una sola volta; da terminale chiede un codice di conferma prima di scrivere. Rifiuta se esiste già un'identità (lock consultivo).
- **Provisioning (DEC-56/57/58)**: in una transazione: `tenant` (id generato dal server), contesto RLS sull'id appena generato (`contesto.imposta`, unico punto), `site`, `account` (Direzione, `in_attesa`, `created_by` NULL), ambito (riferimento a sé stessa come `granted_by`), credenziale temporanea tramite `auth_cred_crea` (8 caratteri, 72 ore, cambio obbligatorio), evento di stato `attivazione_piattaforma` (attore: sé stessa, D2), evento di sicurezza dell'azienda `platform.tenant_provisioned` con `actor_kind = 'piattaforma'` e senza l'identità del GP, evento di piattaforma. Errore: rollback completo; il rifiuto si registra in una transazione a parte, senza dati. Codice duplicato (anche a meno delle maiuscole): 409 uniforme.
- **Rigenerazione (DEC-59)**: `piattaforma_rigenera_credenziale(...)` nel database (SECURITY DEFINER, `session_user = hcm_platform`): trova da sola la prima Direzione creata dalla piattaforma (`created_by IS NULL`, evento di attivazione), ancora `in_attesa`, senza sessioni e con `must_change`, blocca la riga dell'account (serializza col cambio password), aggiorna la credenziale, scrive evento di stato e di sicurezza. Altrimenti 409 uniforme (anche per un'azienda inesistente).
- **Difesa nel database della regola «solo alla creazione» (DEC-56)**: trigger `piattaforma_solo_azienda_nuova` su `site`, `account`, `account_site_scope`, `account_status_event`, `security_audit_event`: gli INSERT diretti di `hcm_platform` passano solo se la riga di `tenant` è stata creata nella stessa transazione (`xmin`). Anche con un contesto impostato a mano il GP non aggiunge righe a un'azienda esistente. Trigger `security_audit_event_piattaforma`: gli eventi `piattaforma` li scrive solo `hcm_platform` (e solo quelli).
- **Privilegi di `hcm_platform`** (inventario esatto in `test_piattaforma_privilegi.py`): SELECT sul registro `tenant` (solo metadati), INSERT a colonne su `tenant`, sulle tabelle `platform_*` e, senza alcun SELECT, su `site`, `account`, `account_site_scope`, `account_status_event`, `security_audit_event`; EXECUTE su `auth_cred_crea` e sulla funzione di rigenerazione. Nessun UPDATE/DELETE su dati d'azienda. `REVOKE ALL` sulle tabelle `platform_*` per runtime, manutenzione e conservazione.
- **Contratto**: sei rotte nuove, parametro di percorso neutro `{id}`, nessun campo d'azienda in nessun corpo; `backend/openapi.json` e `packages/api-types/schema.d.ts` rigenerati. Nuova variabile `HCM_DATABASE_URL_PIATTAFORMA` (DSN del ruolo `hcm_platform`; senza, le rotte rispondono 503; con `sslmode=verify-full` negli ambienti protetti).

### Scelte non coperte dal piano (da rivedere)
1. **Una funzione SECURITY DEFINER nuova** (`piattaforma_rigenera_credenziale`). Il piano diceva «nessuna nuova SECURITY DEFINER», ma D5 richiede di scrivere in un'azienda esistente senza dare al GP né SELECT né UPDATE: la funzione è la via più stretta (un solo scopo, `search_path` fisso, `session_user` verificato, EXECUTE solo a `hcm_platform`). Alternativa scartata: contesto del GP su aziende esistenti con UPDATE su `credential`.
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
| Revisione indipendente DEC-26 | Da fare con `domain-architect` sul diff (RLS, ruoli DB, autenticazione, audit) prima del merge |
| Test con RabbitMQ | 20 test del repository (WebSocket fra repliche, job) sono NOT_RUN senza broker, come prima; la CI li esegue |
| Gestione del GP | Nessun cambio password, recupero, reset del TOTP né secondo GP: serve la riga di comando o un intervento sul database. Da decidere con W-CFG-009 e il piano operativo |
| Limite noto di DEC-56 | Un processo compromesso con il ruolo `hcm_platform` può creare nuove aziende con una Direzione di cui conosce la password temporanea (è lo scopo del ruolo), ma non leggere né modificare aziende esistenti e non aggiungere righe a quelle già attive (trigger). Un DBA con DDL può disattivare i trigger |
| Il ruolo `hcm_platform` può inserire identità di piattaforma | Serve alla riga di comando (la ragione per cui non usa il proprietario dello schema); la rotta HTTP non lo fa. Un SQL arbitrario col ruolo potrebbe aggiungere un'identità: un trigger di «una sola identità» è rinviato |
| Origine dei limiti | Il limite per origine usa l'indirizzo del peer (come l'accesso d'azienda): dietro un proxy serve la configurazione del proxy fidato (TBD-25) |

## Esiti

Prove locali (PostgreSQL 16.15 usa e getta, senza RabbitMQ), non sostituiscono la CI:

| Prova | Esito |
|---|---|
| Suite backend completa | 1401 PASS, 20 SKIPPED (NOT_RUN: richiedono `HCM_BROKER_URL`). Una prima esecuzione ha avuto 1 FAIL in `test_wipe_remoto.py` (classificazione delle rotte per la sessione limitata non conosceva le 7 rotte `platform_*`, che usano un ticket proprio): aggiunte all'insieme delle rotte estranee; rieseguiti `test_wipe_remoto.py` e `test_piattaforma_api.py`, 73 PASS |
| Test harness | 118 PASS |
| `scripts/check_baseline.sh` | OK |
| Registro dipendenze | OK |
| Frontend: verifica tipi e vitest | PASS (24 test) |
| ruff check, ruff format --check, mypy, `openapi --check` | PASS |
| `tests/rls` | NOT_RUN (non eseguiti in locale) |
| Test con broker | NOT_RUN |
| Revisione indipendente DEC-26 e CI | da fare |
