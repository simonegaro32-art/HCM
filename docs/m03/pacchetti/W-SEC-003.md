# W-SEC-003 — record di M03

Record del pacchetto, spostato senza modifiche da `docs/m03/README.md` il 2026-12-07. Indice di M03: [README.md](../README.md).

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
