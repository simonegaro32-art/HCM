# W-SEC-005 — record di M03

Record del pacchetto, spostato senza modifiche da `docs/m03/README.md` il 2026-12-07. Indice di M03: [README.md](../README.md).

## W-SEC-005 — evidenze e residui (branch `claude/project-thread-20xlia`)

REQ-SEC-005, CA-SEC-005-01, TV-SEC-005 (HCM-14:480), HCM-04 SV-11. Scelta del titolare: recupero con codice azienda + email (DEC-38, rinumerata da DEC-37 perché DEC-37 è graphify).

### Cosa è stato fatto
- `POST /api/v1/auth/recovery/start` (codice azienda + email): risposta sempre `202 {"status":"accepted"}` per azienda, email o account esistenti o no; email solo a un account `attivo` con email verificata; limitazione come il login (429 uniforme); email inviata dopo la risposta.
- `POST /api/v1/auth/recovery/complete`: link monouso di 30 minuti, legato a revisione ed email dell'account; una nuova richiesta annulla i link precedenti; con TOTP attivo serve anche il codice (422 `totp_richiesto` senza consumare il link, codice errato = tentativo, massimo 5); cambia password e revisione (tutte le sessioni cadono); non apre mai una sessione.
- `POST /api/v1/me/email/verification/start|complete`: l'email verificata si scrive solo dopo il link (funzione `auth_email_imposta`, migrazione 0013); serve la password corrente; risposta uguale se l'indirizzo è di un altro account.
- `POST /api/v1/tenants/{tenant_id}/accounts/{account_id}/reset-totp` (PER-014): solo D e A, stesse regole di ambito del reset password più la chiave `secondo_fattore.reset` su ogni sede, dichiarazione `identity_verified` obbligatoria, audit `account.reset_totp`, avviso all'email verificata, alert `secondo_fattore_reimpostato` (D9). Non tocca stato, ruolo, ambiti.
- Adattatore email solo finto (DEC-27): `backend/src/hcm_backend/posta.py`, nessuna rete; token solo nel frammento del link dentro il messaggio, mai in log, audit o risposte.
- Migrazione 0013 (colonne email su `account`, sfide `recovery`/`email_verification`, contatori e regola di alert nuovi) con analisi di rollback nel docstring: al downgrade le email verificate si perdono.

### Valori (confermati da DEC-52 e DEC-54)
| Valore | Scelta provvisoria |
|---|---|
| Durata del link (recupero e verifica) | 30 minuti |
| Invii di link per account | Recupero: nessun tetto (DEC-52); verifica email: 3 all'ora |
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
| Disturbo del recupero altrui | Chi conosce codice azienda ed email può chiedere più link e annullare quello legittimo (risposta sempre 202); frenato solo dal limite dell'avvio, come il login. Rischio accettato dal titolare (DEC-52) |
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
