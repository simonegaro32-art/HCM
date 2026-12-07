# W-SEC-004 — record di M03

Record del pacchetto, spostato senza modifiche da `docs/m03/README.md` il 2026-12-07. Indice di M03: [README.md](../README.md).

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
