# W-CFG-003 — record di M04 (con le schermate account, residuo 1 di G-M03)

Record del pacchetto. Indice di M04: [README.md](../README.md). DoR: [01_DoR_M04.md](../01_DoR_M04.md) §3 (riga W-CFG-003) e ondata 2 (r.69: «con il residuo G-M03 delle schermate account/permessi/dispositivi e la UAT L13»).

## W-CFG-003 — piano

REQ-CFG-003 «Delega configurazione» (HCM-15:405; HCM-02:1248), CA-CFG-003-01 (HCM-02:1253), TV-CFG-003 (HCM-14:494), SV-08 (HCM-04:424), INT-15. Decisioni: DEC-32 (deleghe per sede, niente allow), DEC-33, DEC-51, DEC-64 (valori aziendali solo dalla Direzione). Residuo G-M03 n.1 (`docs/m03/G-M03_Report_Gate.md:69`): L13 UAT degli account col titolare (creazione, sospensione, recupero, TOTP sull'hub). Interfaccia: HCM-09 §8 UI-ADM-01…04 (r.279-282).

Stato del piano (`hcm-plan`): **READY**, baseline integra, nessun TBD bloccante (TBD-22 chiuso per le parti usate da DEC-36, DEC-37, DEC-53, DEC-64). Il server delle deleghe e degli account esiste già (W-SEC-001…006): questo pacchetto aggiunge le prove end-to-end della delega di configurazione sulle rotte nuove di M04 e le schermate dell'hub che mancano.

Lacuna trovata: l'hub oggi non permette il **cambio della password al primo accesso** (`Accesso.tsx`: «non ancora disponibile»), quindi la prima Direzione creata dal GP non può entrare dall'hub. Si chiude per prima.

Passi (una PR ciascuno, in quest'ordine):

| # | Passo | Contenuto |
|---|---|---|
| 1 | Accesso completo all'hub | Cambio password al primo accesso (`POST /auth/password/initial-change`), recupero password con codice azienda + email (`/auth/recovery/start` e `/complete`, DEC-37), secondo passo TOTP già presente verificato. Area «Il mio account»: cambio password (`/me/password/change`), attivazione e disattivazione TOTP (`/me/totp/setup`, `activate`, `disable`), sessioni proprie (`/me/sessions`, revoca, «esci dagli altri dispositivi»). Nessun segreto in localStorage; il segreto TOTP mostrato solo durante l'attivazione |
| 2 | W-CFG-003 server + UI-ADM-01, 02, 04 | Prove TV-CFG-003/SV-08 con PostgreSQL vero: D concede ad A la delega di configurazione sulla sede A; A modifica parametri, override, reset e dati della sede A; negati sede B, `PUT T/parameters`, `POST T/sites` (DEC-64) e la concessione di deleghe a terzi; revoca → blocco immediato anche con contesto di sede già impostato. Hub: elenco account con stati e ricerca, creazione (password temporanea mostrata una volta, DEC-53), dettaglio con sospensione, riattivazione, disattivazione, reset password e TOTP (UI-ADM-01/02); «Permessi e deleghe» solo per la Direzione: baseline del ruolo, eccezioni (solo deny, DEC-32), deleghe GDPR e configurazione per sede, revoca (UI-ADM-04) |
| 3 | UI-ADM-03 | Sessioni e dispositivi di un account: elenco, revoca, wipe solo per dispositivi di Operatori in ambito, con motivo, conferma e avviso sui dati non sincronizzati |
| 4 | L07 nel browser | Playwright (DEC-65) registrato in `project/tools-register.yaml`, job CI con Chromium preinstallato: percorsi principali dell'hub (accesso con cambio password, parametri, account) |
| 5 | L13 col titolare | Guida passo passo per provare l'hub in locale sul Mac (docker compose), con i casi: creazione, sospensione, recupero, TOTP, delega. Esito registrato dal titolare |

Perimetro di scrittura: `frontend/src/`, `frontend/test/`, `backend/tests/` (passo 2), eventuali correzioni minime del server se una schermata scopre un difetto (dichiarate), `project/tools-register.yaml` e `.github/workflows/ci.yml` (passo 4, governance DEC-20), `docs/m04/`.

Regole: `hcm-design` prevale su `ui-ux-pro-max`; il server è autoritativo; nessun dato personale oltre il necessario nelle schermate; nessuna funzione clinica.

## W-CFG-003 — evidenze e residui

### Passo 1 — Accesso completo all'hub (IN_PROGRESS del pacchetto; passo IMPLEMENTED, CI non ancora eseguita)

Fatto (solo `frontend/`, nessuna dipendenza npm nuova, nessuna modifica al server):
- Accesso (`componenti/Accesso.tsx`): schermata «Scegli una nuova password» quando il login risponde `password_change_required` (`POST /auth/password/initial-change`, errori del server mostrati: troppo corta/lunga/comune, contiene il nome utente, uguale alla precedente), poi prosegue con TOTP, profilo e sede. Tolto il messaggio «non ancora disponibile». «Password dimenticata?» (codice azienda + email, DEC-37): `recovery/start` mostra sempre lo stesso testo; si distinguono solo 429 e rete.
- Link delle email (`api/link.ts`, `componenti/LinkEmail.tsx`): il server genera `<URL pubblico>/recupero#t=<token>` e `/verifica-email#t=<token>`. `main.tsx` legge il token dal frammento prima del rendering, riscrive la barra a `/` (`history.replaceState`) e lo passa a `Radice` solo in memoria. Recupero: nuova password (+ codice TOTP facoltativo) con `recovery/complete`; verifica email: conferma con pulsante esplicito (il token vale una volta).
- «Il mio account» (`pagine/Account.tsx`, pulsante nell'intestazione): cambio password, TOTP (setup con segreto e URI otpauth in testo, senza QR; attivazione; disattivazione), email per il recupero (`/me/email/verification/start`), sessioni proprie (elenco, chiusura di una, «esci dagli altri dispositivi» con conferma). 401 → accesso con «Sessione scaduta»; 429 e 503 con messaggi chiari.
- Token visivi: aggiunti `--colore-ok` e `--colore-ok-sfondo` (messaggi di esito, sempre con la parola «Fatto:»).

Prove (esiti reali, locale): `npm test` 90 test PASS (14 nuovi in `test/unit/account.test.tsx`: primo accesso con cambio password poi TOTP, senza TOTP, sfida scaduta, recupero uniforme e 429, token tolto dall'URL, link errato, verifica email, cambio password, attivazione/disattivazione TOTP, annulla attivazione, email, sessioni e revoca, 401, 429/503, uscita, nessun segreto in storage e console); `npm run verifica-tipi` PASS; `npm run build` PASS; `test:integrazione` SKIPPED (serve l'API, NOT_RUN). Non eseguiti in locale: `npm audit`, `npm audit signatures`, controllo licenze (nessuna dipendenza cambiata). CI del job `frontend-checks`: NOT_RUN finché la PR non c'è. Browser reale (Playwright) e L13: NOT_RUN (passi 4 e 5).

Limiti e difetti noti:
- Il profilo (`GET /me`) non dice se il TOTP è attivo: l'hub mostra entrambe le azioni e il server risponde 409 se lo stato non è compatibile. Utile aggiungere un campo al contratto (decisione del titolare, non fatto).
- Il server deve servire `/recupero` e `/verifica-email` come l'indice della SPA (stesso fallback di `/`); non verificato (nessun proxy/compose in questo pacchetto): da provare in L13.
- Una password errata nelle rotte `/me/*` è 403 (`password_corrente_non_valida`), ma lo stesso 403 copre anche altri motivi (es. chiave TOTP non disponibile): l'hub dice «la password attuale non è corretta» in ogni caso.
- Checklist `hcm-design` §7: §2 nessun elemento vietato (nessuna icona, gradiente, emoji; moduli a colonna singola come l'accesso esistente); solo token (aggiunti due nel file dei token); contrasto AA del nuovo verde: calcolo #14532d su #e6f2e8 circa 9:1 (non con strumento, NOT_RUN); tastiera e focus: solo pulsanti e campi nativi con label, focus visibile dagli stili esistenti, non provati in browser (NOT_RUN); stati vuoto («Nessuna sessione attiva»), caricamento, errore e rete progettati e provati; Android non applicabile; nessun dato non necessario (token e segreti solo in memoria).

Note aggiunte dopo la revisione (Passo 1):
- La cronologia del browser può conservare l'URL con il frammento (`/recupero#t=...`) prima che `main.tsx` lo riscriva: rischio accettato (token monouso, validità 30 minuti).
- Contrasto di `button.collegamento` e di `--colore-ok` su `--colore-ok-sfondo`: da verificare con strumento in L07 (finora solo calcolo a mano).
- Prove dopo la revisione: `npm test` 94 test PASS; `npm run verifica-tipi` PASS; `npm run build` PASS.

#### Revisione DEC-26 (Passo 1)

Rilievi della revisione indipendente e chiusura (solo `frontend/`):
1. Disattivazione del TOTP senza conferma: ora il pulsante apre un passo di conferma che dice l'effetto (protezione ridotta, altre sessioni chiuse, questa resta aperta); la chiamata parte solo dopo «Conferma: disattiva verifica in due passaggi», con «Annulla». Chiuso (`Account.tsx`, test «disattivazione»).
2. Recupero: 403 e 422 dicevano «richiesta ricevuta». Il server (`recupero.py`, rotta `/auth/recovery/start`) risponde 202 uniforme, più 429 e 503; 409 non è usato. Ora «richiesta ricevuta» solo con 202; ogni altro esito non previsto mostra «Errore: controlla i dati e riprova.»; 429, rete e 503 restano distinti. Chiuso (`Accesso.tsx`).
3. 422 `totp_richiesto` in `recovery/complete`: ora «Inserisci il codice di verifica della tua app.» (non «link non valido»), si può riprovare con lo stesso token. Chiuso (`api/account.ts`, test dedicato).
4. Test del recupero uniforme: ora confronta con `toBe` il testo per account esistente e inesistente e copre 403, 422 e 429. Chiuso.
5. Test «nessun segreto in console»: esteso a token di recupero, token di verifica email, `secret` e `otpauth_uri` del TOTP, anche in storage. Chiuso.
6. Accessibilità: a ogni cambio di passo in `Accesso.tsx` il focus va sul titolo (`h1` con `tabIndex=-1`), non al primo caricamento. Chiuso, con test.
7. Annotazioni su cronologia del browser e contrasto: sopra. Il contrasto resta aperto fino a L07.

### Passo 2 — parte server (prove della delega e profilo `/me`; IMPLEMENTED lato server, CI non ancora eseguita)

Fatto:
- `backend/tests/test_delega_configurazione.py` (6 test, PostgreSQL vero, ruolo applicativo reale, sessioni vere): TV-CFG-003 / SV-08 / CA-CFG-003-01 end to end. La Direzione concede la delega `configurazione` sulla sede A con `PUT .../accounts/{id}/delegations` e `If-Match` (non con INSERT). A con contesto sulla sede A: GET, PUT, DELETE di `S/parameters`, GET e PATCH di `S` riescono; sulla sede B (nell'ambito ma non delegata) 403 in ogni verbo senza effetti; `GET`/`PUT T/parameters` e `POST T/sites` negati (DEC-64), la Direzione le esegue (controllo positivo). A non concede né revoca deleghe né eccezioni (a sé, a un terzo A, alla Direzione): 403 `ruolo_non_consentito` e nessun effetto; la delega GDPR non dà configurazione; la revoca blocca la richiesta successiva (401, ticket superato) anche con il contesto di sede già impostato, e il nuovo accesso resta 403; un deny `configurazione.parametri` sulla sede A prevale sulla delega (inserito dal provisioning: l'API rifiuta un deny su una chiave che A non ha di base, 422); audit di concessione, revoca e negazioni con codici fissi; altra azienda: 404 uniforme identico a quello di un'azienda inesistente (confronto senza `correlation_id`).
- `GET /me`: due booleani in sola lettura, `totp_active` e `recovery_email_verified` (`sessioni.py`, stessa transazione del profilo; il TOTP si legge solo con la funzione `auth_totp_leggi` prendendo `enabled_at IS NOT NULL`, l'email con `email_verified_at IS NOT NULL`). Nessun indirizzo, nessun segreto. Test dei valori prima/dopo setup, attivazione, richiesta e conferma della verifica email, disattivazione (`test_recupero_api.py`); insieme esatto dei campi fissato in modo additivo in `test_sede_attiva.py`.
- Nome del campo: `totp_active` e non `totp_enabled`: il test di prodotto unico (`test_prodotto_unico.py`, TV-CFG-006) vieta nel contratto la parola «enabled» (interruttori). Test non modificato.
- `backend/openapi.json` e `packages/api-types/schema.d.ts` rigenerati; la finta del profilo dell'hub (`frontend/test/unit/servitore.ts`) ha ricevuto i due campi (solo per la verifica tipi).

Prove (locale, PostgreSQL 16 usa e getta): nuovi test 6 PASS; suite backend completa 1532 passed, 20 skipped (broker assente, NOT_RUN), 1 errore di teardown dovuto a un database di prova rimasto da una mia esecuzione interrotta (ripulito, rieseguito test_worker + nuovi: 12 passed); ruff, ruff format --check, mypy, openapi --check PASS; verifica-tipi e npm test (94) PASS; tests/harness 118 passed. Nessun difetto del server trovato dalle nuove prove.

### Passo 2 — parte hub (UI-ADM-01, 02, 04 e «Il mio account» coerente; IMPLEMENTED lato hub, CI non ancora eseguita)

Fatto (solo `frontend/`, nessuna dipendenza npm nuova, nessuna modifica al server):
- «Il mio account» (`pagine/Account.tsx`): legge `totp_active` e `recovery_email_verified` da `GET /me` (all'apertura e dopo ogni cambio) e mostra solo l'azione TOTP coerente: «non attiva» con l'attivazione, «attiva» con la disattivazione (conferma già presente). Tolta la doppia scelta del Passo 1. Stato dell'email: verificata o no. Se lo stato cambia sotto i piedi (409) si rilegge; il segreto TOTP in memoria sparisce se lo stato diventa «attiva».
- Menu (`App.tsx`): «Account» per Direzione e Amministrativo, «Permessi e deleghe» solo per la Direzione (voci di menu dal ruolo del profilo; i permessi veri li decide il server a ogni richiesta), «Torna al lavoro» da ogni pagina. Pagine caricate a richiesta.
- UI-ADM-01 (`gestione/GestioneAccount.tsx`, `gestione/ElencoAccount.tsx`): elenco con stato (in attesa, attivo, sospeso, disattivato), ruolo, sedi, filtro per stato dal server, ricerca per nome o nome utente sugli account già caricati (il server non ha un parametro di ricerca), «Carica altri account» col cursore, «aggiornato alle», stati vuoto, caricamento ed errore con «Riprova». Creazione (`POST T/accounts`): ruoli offerti Direzione/Amministrativo/Operatore alla Direzione, Amministrativo/Operatore all'Amministrativo; sedi dal profilo; password temporanea in un riquadro (`componenti/RiquadroPassword.tsx`) con l'avviso di consegna per canale separato (DEC-53), mostrata una volta, mai in storage o console, dimenticata alla chiusura.
- UI-ADM-02 (stesso file): dettaglio con dati, sedi e `PATCH` con If-Match = versione letta; ruolo non modificabile (DEC-33, nessun campo e nota esplicita); reset password (password mostrata una volta) e reset TOTP (motivo e dichiarazione di identità verificata); sospensione, riattivazione, disattivazione e restrizione (solo Direzione) ciascuna con passo di conferma (`gestione/Conferma.tsx`) che spiega le conseguenze, motivo da elenco e nota facoltativa; nulla parte prima della conferma e dopo la risposta ok. Il proprio account rimanda a «Il mio account», senza azioni.
- UI-ADM-04 (`gestione/Permessi.tsx`): scelta dell'account, baseline del ruolo (area, permesso, valore, delegabile; senza le voci «vietato.»), eccezioni solo deny (DEC-32) con aggiunta e rimozione confermate, deleghe GDPR e configurazione per sede (solo Amministrativi) con concessione e revoca confermate; If-Match dalla versione letta; testo che spiega che statistiche, audit di sicurezza e concessione di deleghe non sono delegabili; il proprio account si consulta e non si modifica.
- Errori (`gestione/testi.ts`, `api/account.ts`, `gestione/usaEsecuzione.ts`): 401 all'accesso con «Sessione scaduta»; 403 sempre «il tuo accesso non consente questa operazione», senza dettagli; 404 «non più disponibile»; 409 messaggio dello stato e rilettura; 412 e 428 rileggono i dati e avvisano che sono cambiati; 422 con testo per campo (nome utente, nome, sedi, motivo, permesso), mai il codice tecnico né il valore; 429, 503 e rete come il resto dell'hub.
- Token e stile: solo `var(--...)` esistenti (nuove regole in `hub.css` per `select`, filtri, passo di conferma, pulsante di pericolo).

Prove (esiti reali, locale): `npm test` 125 test PASS (94 prima di questo passo, più 1 sull'email, più 30 nuovi in `test/unit/gestione.test.tsx`; i test TOTP del Passo 1 riscritti per lo stato letto dal server, più il test dello stato dell'email): menu per ruolo, elenco (stati, filtro, ricerca, vuoto, errore, pagine), creazione (password una volta e avviso, ruoli per D e A, 422 e 409 tradotti, nessuna sede, 403 e 401), dettaglio e modifica con If-Match, 412 e 428 con rilettura, 403 e 404, proprio account, sospensione e riattivazione con conferma e 409, disattivazione, reset password, reset TOTP (con 409), restrizione, 401 durante un'azione, permessi (baseline, concessione e revoca di deleghe con If-Match, doppia delega, 412, eccezioni deny, 422, 403 per l'Amministrativo, proprio account), nessun segreto in storage o console. `npm run verifica-tipi` PASS; `npm run build` PASS. `test:integrazione`, `npm audit`, controllo licenze: NOT_RUN (nessuna dipendenza cambiata). CI `frontend-checks`, browser reale (Playwright) e L13: NOT_RUN.

Scelte e limiti noti:
- Catalogo dei motivi (sospensione, disattivazione, reset TOTP): provvisorio e fissato nell'hub (`gestione/testi.ts`), perché API-TBD-01 è aperto; il server accetta qualunque codice ben formato. Da confermare dal titolare.
- Ricerca solo sugli account caricati (nessun parametro di ricerca nel contratto); l'elenco carica pagine da 100.
- Permessi: i nomi dei permessi sono mostrati come chiavi tecniche con l'area in italiano (non c'è un catalogo di etichette nel contratto); l'elenco dei permessi «toglibili» è dedotto dal valore di base (esclusi «No», «Solo con delega», «vietato.»): il server resta l'autorità e rifiuta il resto (403 senza dettagli o 422 tradotto).
- «Limita il trattamento» e «Permessi e deleghe» nel dettaglio si vedono solo alla Direzione (come suggerimento di interfaccia; il server decide).
- Il server finto dei test (`test/unit/servitoreGestione.ts`) riproduce il contratto ma non le regole complete di ambito: le regole vere restano provate dai test del backend (PostgreSQL).
- Checklist `hcm-design` §7: §2 nessun elemento vietato (nessuna icona, gradiente, emoji; tabelle e moduli, un solo accento; pulsante di pericolo con bordo e testo rosso più la parola «definitivamente»/«limita»); solo token (nessun colore o misura nuova nei componenti); contrasto AA per testo e stati: calcolo a mano del rosso `--colore-errore` su bianco circa 8,9:1, nessuno strumento (NOT_RUN; resta aperto fino a L07 come per il Passo 1); tastiera e focus: elementi nativi con label, focus sul titolo del dettaglio, del riquadro password e del passo di conferma, non provati in browser (NOT_RUN); Android non applicabile; stati vuoto, caricamento, errore progettati e provati; nessun dato non necessario (password solo in memoria, note con avviso di non scrivere dati personali; sedi fuori dall'elenco mostrate come «altra sede»).
- Sessioni e dispositivi di un account (UI-ADM-03): non in questo passo (Passo 3).


### Passo 2 — revisione DEC-26 (domain-architect, 2026-12-10)

Esito: OK con osservazioni, nessun rilievo bloccante. Corretti: il test del deny prova ora anche la sessione già aperta (il deny vale dalla richiesta successiva, senza nuovo accesso); tolta l'affermazione non provata «la configurazione non dà GDPR» (le rotte GDPR delegate sono provate in `test_privacy_delegata.py`) e due asserzioni senza valore; hub: blocco sincrono contro il doppio invio (`usaEsecuzione.ts`, `useRef`), `identity_verified` del reset TOTP passato solo dopo la dichiarazione spuntata, riquadro della password temporanea con `role="region"` (non è un modale). Residuo: `RiquadroCredenziali.tsx` del pannello GP usa ancora `role="alertdialog"` senza trappola del focus (accessibilità, bassa).
