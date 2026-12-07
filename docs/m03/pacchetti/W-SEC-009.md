# W-SEC-009 — record di M03

Record del pacchetto, spostato senza modifiche da `docs/m03/README.md` il 2026-12-07. Indice di M03: [README.md](../README.md).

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
