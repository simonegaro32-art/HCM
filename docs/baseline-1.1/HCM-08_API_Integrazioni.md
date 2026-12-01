# HCM-08 — API e integrazioni

**Progetto:** HomeCare Management 2.0  
**Versione:** 1.0.0-draft  
**Data:** 29 novembre 2026  
**Stato:** specifica tecnica preliminare, non implementata  
**Dipendenze:** HCM-01–07; HCM-09, HCM-10, HCM-11 e HCM-14 completeranno rispettivamente interfacce, infrastruttura, metriche e prove.

## 1. Scopo, fonti e autorità

Il documento definisce l'interfaccia applicativa tra hub, Android, backend e worker, il protocollo di aggiornamento e le integrazioni esterne. Non costituisce un OpenAPI eseguibile né una dichiarazione di conformità dei fornitori. Le rotte, i nomi dei campi, i codici di errore e gli envelope sono convenzioni ingegneristiche proposte in questa fase (D); i vincoli funzionali e di sicurezza (V) provengono dai documenti precedenti. Non si autorizzano nuove funzionalità, nuove deleghe, integrazioni cliniche, spese o trattamento GPS reale.

Fonti locali effettivamente consultate: HCM-02 v1.0.0-draft.2 (identificativi REQ), HCM-03 (precedenze e procedure), HCM-04 (matrice PER), HCM-05 (ARC-DES-012–022 e integrazioni), HCM-06 (MAT-002–004, modello e validazione), HCM-07 (domini, entità, revisioni, ricevute e outbox); HCM-01 per il perimetro documentale. I dettagli dei provider sono contratti applicativi, non riproduzioni della loro API; versione, disponibilità, quote, licenze e condizioni di conservazione saranno verificati sulle specifiche ufficiali nella progettazione esecutiva. Il limite storico di HCM-02 (riepilogo anziché trascrizione integrale) permane.

## 2. Principi e convenzioni comuni

**API-001 — Confine e versionamento (V/D).** FastAPI espone REST JSON sotto `/api/v1`; OpenAPI generato dal backend e tipi TypeScript generati per hub e app. Gli endpoint non coincidono con tabelle e non espongono CRUD indiscriminato. Le operazioni di dominio sono comandi espliciti, con validazione, audit e autorizzazione server. WebSocket trasmette segnali e aggiornamenti autorizzati, non è un secondo canale di conferma. Worker invocano servizi di dominio interni; nessuna API solver pubblica, accesso diretto client al DB o al broker. Cambi additivi compatibili in v1; rimozioni o cambi semantici richiedono strategia di compatibilità e, ove necessario, nuova versione. Client Android vecchi possono sincronizzare eventi supportati anche durante un rollout; non eliminare code pendenti con un aggiornamento.

**API-002 — Identità, scope e formati (D).** Identificatori UUID opachi; niente autorizzazione basata sull'imprevedibilità. Le rotte nelle tabelle sono relative a `/api/v1`. `T` indica `/tenants/{tenant_id}`; `S` indica `T/sites/{site_id}`; `M` indica `/me`; `P` indica `/platform`. Il server ricava account, ruolo, sessione e scope effettivi dall'autenticazione e valida i riferimenti del percorso; non accetta un tenant autoattestato nel JSON. Le risorse personali `M` sono filtrate alla sede corrente effettiva e alle assegnazioni pertinenti, non all'arbitraria sede selezionata dal client. Direzione può richiedere aggregati solo dello stesso tenant. Campi data ISO 8601 `YYYY-MM-DD`; timestamp RFC 3339 con offset, memorizzazione UTC, fuso sede IANA per giorni operativi e turni. Intervalli `[start,end)`; griglia slot 15 minuti, durate e tempi effettivi non arrotondati. Denaro in decimali stringa e codice valuta, distanze in metri e tempi in secondi nelle API; conversione in UI. Nessun campo clinico; coordinate e recapiti soltanto dove necessari. I campi di esempio sono descrittivi e non rappresentano dati reali.

**API-003 — Risposte, letture e paginazione (D).** Una lettura dettaglio restituisce una risorsa con `id`, `version` ove mutabile e campi autorizzati; liste con `items`, `next_cursor` nullable, `as_of`. Cursor opaco vincolato a tenant, scope, filtri, ordinamento e autorizzazioni; ordinamento stabile con tie-break ID. Dimensioni massime e limiti di ricerca TBD, nessun download indiscriminato via pagina enorme. Filtri/sort/colonne da allowlist, non SQL arbitrario; esportazione asincrona per quantità elevate. Risposta 200 per letture/esiti, 201 per creazione durevole, 202 con riferimento al job o processo non ancora concluso, 204 per revoche/operazioni senza corpo. Nessun 202 interpretato come visita confermata. Cache privata controllata; dati sensibili e credenziali `no-store`; ETag per letture versionate non sensibili dove appropriato. Le proiezioni di calendario e tabella condividono la stessa semantica di filtri.

**API-004 — Errori e retry (D).** Risposte errore `application/problem+json` con `type`, `title`, `status`, `code` stabile, `correlation_id` e, solo se autorizzato, `field_errors` o dettagli di conflitto minimizzati. Nessuna eccezione Python, SQL, stack trace, token, indirizzo o oggetto di altro tenant. Errori di input non si ritentano automaticamente; 429/503 possono indicare `Retry-After`, backoff con jitter e massimo tentativi. I codici funzionali distinguono assenza di slot, input obsoleto e errore tecnico: un esito di ricerca senza soluzione non è necessariamente HTTP 4xx.

| HTTP | Codice proposto | Significato e comportamento |
|---|---|---|
| 400 / 422 | INVALID_REQUEST / VALIDATION_FAILED | Sintassi o vincolo di input; evidenziare i campi ammessi. |
| 401 | AUTH_REQUIRED / SESSION_REVOKED | Nessun nuovo accesso; refresh controllato se appropriato, altrimenti login. |
| 403 | ACTION_FORBIDDEN | Operazione non consentita nel proprio ambito noto; nessuna esposizione di contenuto. |
| 404 | NOT_FOUND | Risorsa assente o non visibile; stessa semantica per accesso a oggetto fuori scope. |
| 409 | RESOURCE_CONFLICT / STALE_PROPOSAL | Versioni o risorse mutate; ricaricare e rivalidare, non sovrascrivere. |
| 409 | HANDOVER_PENDING / PATIENT_VERIFICATION_REQUIRED | Condizioni operative di conferma non soddisfatte. |
| 409 | IDEMPOTENCY_CONFLICT / INVALID_TRANSITION | Chiave riusata con payload differente o comando incompatibile. |
| 412 / 428 | VERSION_MISMATCH / PRECONDITION_REQUIRED | ETag/versione attesa differente o mancante per comando versionato. |
| 413 / 415 | FILE_TOO_LARGE / UNSUPPORTED_MEDIA | File oltre limiti o formato non ammesso. |
| 429 | RATE_LIMITED | Limite tecnico, non decisione di costo; attesa controllata. |
| 503 | DEPENDENCY_UNAVAILABLE | Servizio necessario indisponibile; nessuna nuova conferma senza dati sufficienti. |
| 500 | INTERNAL_ERROR | Messaggio generico e correlation ID, diagnosi tecnica protetta. |

**API-005 — Idempotenza e concorrenza (V/D).** Comandi con effetto durevole ricevono `Idempotency-Key` UUID, stabile tra retry della stessa operazione; per mutazioni concorrenti richiedono `If-Match` su revisione esposta (comandi su più aggregati usano inoltre snapshot/versioni server). Il backend registra chiave, identità, operazione, scope e digest canonico; stessa chiave/stesso contenuto restituisce l'esito originale se ancora autorizzato, diverso contenuto genera 409. Non confondere idempotenza con garanzia di autorizzazione futura: revoca verificata prima di riprodurre risposta. La durata delle ricevute supera il periodo di retry supportato, da calibrare con offline. Per richiesta in corso restituire riferimento stabile o stato in corso senza duplicazione. Effetto di dominio, storico e outbox atomici; ricevute offline coerenti con HCM-07 `client_command_receipt`. La sola ETag della visita non protegge da cambi concorrenti a turno, veicolo o itinerario: lock ordinati o strategia transazionale equivalente, controllo revisioni di scope, exclusion constraints e validatore indipendente prima del commit. Nessuna chiamata a provider esterno sotto lock; se le stime preparate fuori transazione non sono più valide, interrompere e richiedere nuovo calcolo. Bozze e proposte non prenotano risorse. Riferimenti: REQ-ARC-005, REQ-ARC-017, REQ-HUB-010, REQ-HUB-011, REQ-VIS-001, REQ-VIS-002.

## 3. Autenticazione, autorizzazioni e sessioni

**API-006 — Contratto di sicurezza (V/D).** Si propone sessione server revocabile, con cookie web opaco `Secure`, `HttpOnly`, `SameSite` adeguato alla topologia e protezione CSRF per mutazioni (token anti-CSRF e verifica Origin). Web frontend e API preferibilmente stessa origine; eventuale CORS solo allowlist esplicita, mai wildcard con credenziali. Android usa credenziali bearer brevi e rinnovo con segreto ruotato in storage protetto da Keystore. Il server lega rinnovo/sessione/account/device e controlla revoche anche sulle connessioni attive; non fidarsi di claim vecchi o cache permessi. La rotazione deve gestire concorrenza di rinnovi senza revocare sessioni legittime per race; replay anomalo va rilevato. Le scadenze massime online, offline e temporanee restano TBD. Nessun timeout di inattività ordinario; presenza chat separata. Sessione di cambio password obbligatorio o challenge TOTP non può accedere alle API operative. WebSocket web tramite sessione verificata e Origin; Android tramite autenticazione supportata dal client, niente token in query string o log. TOTP facoltativa; biometria locale non sostituisce TOTP. Rate limit login/recupero per account e origine, risposte non enumerabili. Revoca scope, account o tenant applicata anche a job e allegati. Policy PER di HCM-04 prevale sull'elenco rotte; GP non acquisisce accesso operativo tenant, D non riceve implicitamente operazioni non concesse (A* nella matrice), A non può autoattribuirsi permessi.

Legenda delle tabelle: `D` Direzione, `A` amministrativo, `O` operatore, `GP` gestore piattaforma; `A*` eventuale operatività di D secondo HCM-04, `Dg` A con delega; `self` esclusivamente proprie risorse; `auth` utente autenticato nello scope; `public` solo flusso autenticazione protetto. Le colonne specificano l'autorità prevalente, non aggiungono ruoli. Ogni mutazione richiede i controlli del §2, eventuale motivo/conferma sensibile e audit pertinenti.

| Metodo e rotta | Accesso | Contratto essenziale |
|---|---|---|
| POST `/auth/login` | public | username/password, contesto dispositivo; esito sessione o challenge limitata `totp_required` / `password_change_required`; nessun accesso prima del completamento. |
| POST `/auth/totp/verify` | challenge | ID challenge e codice; limite tentativi, consumo monouso. |
| POST `/auth/password/initial-change` | challenge | nuova password robusta; completa il cambio obbligatorio, eventuale TOTP ancora applicata. |
| POST `/auth/refresh` | sessione di rinnovo | rinnova titolo valido, non prolunga indefinitamente durata assoluta. |
| POST `/auth/logout` | self | revoca sessione corrente, cancella cookie/credenziali e dati locali pertinenti. |
| GET `/me` | auth | ruolo, contesto, scope autorizzati, stato sessione, versioni contratto; nessun segreto. |
| POST `/me/context` | D/A | seleziona tenant/sede autorizzati per hub; cambio contesto non amplia permessi, nessuna sede arbitraria per O. |
| POST `/auth/recovery/start` | public | email; esito generico anche se non presente, invio sicuro se idoneo. |
| POST `/auth/recovery/complete` | challenge | token monouso e nuova password; revoca vecchie sessioni; non rimuove TOTP o sospensione. |
| POST `/me/password/change` | self | verifica credenziale corrente, cambio e revoche secondo policy. |
| POST `/me/email/verification/start` | self | avvia verifica email univoca secondo procedura; no cambio senza prova. |
| POST `/me/email/verification/complete` | self/challenge | conferma prova e unicità; audit senza token. |
| POST `/me/totp/setup` | self | secret/provisioning temporaneo protetto, non abilitato fino a verifica. |
| POST `/me/totp/activate` | self | prova TOTP, attiva. |
| POST `/me/totp/disable` | self | verifica identità/credenziale secondo policy, audit; non reset di terzi. |
| GET `/me/sessions` | self | tipo dispositivo/OS, ultima attività, corrente, senza token. |
| DELETE `/me/sessions/{id}` | self | revoca sessione indicata, non quelle non interessate. |
| POST `/me/sessions/revoke-others` | self | revoca tutte salvo corrente. |
| GET `T/accounts` | D/A | elenco account gestibili, filtri scope e stato; no credenziali. |
| POST `T/accounts` | D/A | creazione manuale di ruoli consentiti, password temporanea con consegna sicura; nessun invito automatico. |
| PATCH `T/accounts/{id}` | D/A | campi anagrafici e scope consentiti, senza modifiche indirette di ruolo/delega. |
| POST `T/accounts/{id}/suspend` | D/A | motivo, revoca accessi, indisponibilità e analisi impatti. |
| POST `T/accounts/{id}/reactivate` | D/A | verifica transizione e autorità, preserva storico; non abilita sessioni vecchie. |
| POST `T/accounts/{id}/deactivate` | D/A | disattivazione, revoca, storico; nessun nuovo messaggio all'inattivo. |
| POST `T/accounts/{id}/reset-password` | D/A | identità verificata, password temporanea e revoca; A solo account ordinari interamente gestibili. |
| POST `T/accounts/{id}/reset-totp` | D/A | verifica separata, audit, non potere implicito da reset password. |
| GET `T/accounts/{id}/sessions` | D/A | sessioni di account gestibile, senza segreti. |
| DELETE `T/accounts/{id}/sessions/{sid}` | D/A | revoca circoscritta all'account gestibile. |
| POST `T/accounts/{id}/sessions/revoke-all` | D/A | revoca globale soltanto se autorità copre l'intero account. |
| POST `T/accounts/{id}/devices/{did}/wipe` | D/A | solo dispositivo O in scope, motivo/conferma, stato pending/applicato; richiede riconnessione. |
| GET `T/accounts/{id}/permissions` | D | baseline, eccezioni e deleghe, senza segreti. |
| PUT `T/accounts/{id}/permission-exceptions` | D | revisione eccezioni, limiti non delegabili. |
| PUT `T/accounts/{id}/delegations` | D | GDPR/configurazione, ambito e revoca; non nuovi ruoli. |

Le rotte account multisede devono distinguere mutazione locale e globale: se l'autorità non copre gli effetti, negare; proprietà account e ultimo D restano da formalizzare prima del rilascio. Niente credenziali universali per GP. Riferimenti: REQ-SEC-001, REQ-SEC-002, REQ-SEC-003, REQ-SEC-004, REQ-SEC-005, REQ-SEC-006, REQ-SEC-007, REQ-APP-011.

## 4. Organizzazione, configurazione, risorse e turni

**API-007 — Organizzazione e configurazione.** GP gestisce attivazione tenant e stato tecnico, non anagrafiche operative. D configura valori aziendali ed eventuali override per sede; A soltanto delega pertinente. Ogni parametro ha tipo/unità/limiti/valore effettivo e provenienza company/site; reset elimina override, non sovrascrive baseline. Validazione e conferma, poi normali controlli operativi, non simulazione preventiva obbligatoria. Cataloghi versionati, disattivazione non cancella storico; nessun feature flag commerciale per tenant.

| Metodo e rotta | Accesso | Contratto essenziale |
|---|---|---|
| GET `P/tenants` | GP | stato tecnico, metadati minimi; niente pazienti/turni. |
| POST `P/tenants` | GP | inizializza tenant, standard e primo D, consegna sicura; rollback o stato recuperabile. |
| POST `P/tenants/{id}/activation` | GP | abilita/disabilita con motivo, conferma e audit, blocca elaborazioni/accessi se disattivo. |
| GET `T/sites` | D/A | sedi autorizzate; no aggregato operativo cross-company. |
| POST `T/sites` | D/Dg | anagrafica sede e onboarding. |
| PATCH `S` | D/Dg | modifica campi consentiti della sede. |
| GET `T/onboarding` | D/Dg | progressi e condizioni minime, senza nuova approvazione GP. |
| POST `T/onboarding/complete` | D/Dg | verifica condizioni backend, completa se valide. |
| GET/PATCH `T/branding` | D/Dg | nome e logo; nessun white label. |
| GET `T/parameters` | D/Dg | parametri, tipi, default, revisioni; valori tecnici protetti esclusi. |
| PUT `T/parameters/{key}` | D/Dg | valore validato e confermato, revisionato. |
| GET `S/parameters` | D/Dg | valore efficace e origine, override corrente. |
| PUT/DELETE `S/parameters/{key}` | D/Dg | override o reset; revisione e normale verifica del piano. |
| GET `T/qualifications` | D/A | catalogo, solo lettura operativa per A senza delega. |
| POST/PATCH `T/qualifications[/{id}]` | D/Dg | aggiunta, rinomina, attivo/inattivo, dipendenze; ID invariato. |
| GET/POST/PATCH `T/equipment-types[/{id}]` | D/Dg; A lettura | definizioni tipi attrezzature, non inventario. |
| GET/POST/PATCH `T/services[/{id}]` | D/Dg; A lettura | revisioni catalogo, durata, ruoli/numero, dotazioni; no overwrite retroattivo. |

**API-008 — Operatori, veicoli e dotazioni.** Registri e disponibilità sono distinti dagli impegni. Un'assenza, trasferimento, sospensione o guasto può essere acquisito anche se impatta visite: risposta con conflitti e job proposte, nessuna cancellazione automatica. L'operatore può inviare eventi propri, non modificare registri. Tutte le richieste su risorse verificano sede effettiva nel periodo.

| Metodo e rotta | Accesso | Contratto essenziale |
|---|---|---|
| GET/POST `S/operators` | A/A* | filtri disponibilità e qualifica; creazione collegata ad account, controllo duplicati. |
| GET/PATCH `S/operators/{id}` | A/A* | anagrafica operativa e campi modificabili. |
| PUT `S/operators/{id}/qualifications` | A/A* | qualifiche multiple; cambi che impattano piano evidenziati. |
| POST `S/operators/{id}/site-assignments` | A/A* | intervallo esclusivo, sede destinazione stesso tenant, autorità di scope. |
| GET/POST `S/operators/{id}/unavailability` | A/A* | assenza/disponibilità, motivo operativo minimo; impatti e proposte. |
| PUT `S/operators/{id}/equipment` | A/A* | standard persistente per operatore; no inventario. |
| GET `S/shifts` | A/A* | periodi, operatori e revisioni, segmenti e pause. |
| POST/PATCH `S/shifts[/{id}]` | A/A* | modifiche singole, verifica segmenti; revisione e impatti, no straordinario pianificato. |
| GET/POST `S/vehicles` | A/A* | anagrafica e disponibilità, targa, sede; niente polizze. |
| GET/PATCH `S/vehicles/{id}` | A/A* | stato e dati registro, nessuna compatibilità avanzata. |
| GET/POST `S/vehicles/{id}/unavailability` | A/A* | manutenzione/guasto/preparazione; eventi e proposte se impatto. |
| POST `S/vehicles/{id}/events` | A/A* | registra evento operativo autorizzato, non sostituisce fonte GPS. |
| GET `S/checklists` | A/A* | esiti per operatore/data, carenze e origine dotazioni. |
| GET `S/logistics/vehicles` | A/A* | posizioni correnti autorizzate, timestamp e staleness; solo se abilitazione legittima. |

**API-009 — Importazione Excel in due fasi.** Upload protetto (§10), mapping autorizzato e parsing in P3. Anteprima con copertura sede/periodo, righe interpretate, identificativi operatori, segmenti, pause, anomalie e revisione base. Errori bloccanti impediscono commit; warning distinti. Ultimo Excel confermato e applicato prevale sui turni e sulle modifiche manuali nel perimetro coperto, non fuori. Nessuna scelta automatica tra omonimi; mapping assistito, no parser AI universale. Importazioni concorrenti versionate, un'anteprima vecchia non sovrascrive dati più recenti. L'applicazione è atomica rispetto ai turni coperti; se grande, commit transazionale in job, distinguendo accettato da applicato. Impatti sulle visite rilevati e segnalati; vecchi accordi protetti. Nessuna API turnazione esterna v1.

| Metodo e rotta | Accesso | Contratto essenziale |
|---|---|---|
| GET `T/shift-import-mappings` | A/D | mapping leggibili per import. |
| POST/PATCH `T/shift-import-mappings[/{id}]` | D/Dg | strutture ammesse, mapping versionato. |
| GET `S/shift-imports/template` | A/A* | modello standard scaricabile. |
| POST `S/shift-imports` | A/A* | file_id validato, mapping_id/version, periodo; 202 job parse. |
| GET `S/shift-imports/{id}` | A/A* | stato, anteprima paginata e errori; niente altre sedi. |
| POST `S/shift-imports/{id}/confirm` | A/A* | conferma copertura, revisione e warning; applica o 202 commit job. |

Riferimenti: REQ-CFG-001, REQ-CFG-002, REQ-CFG-003, REQ-CFG-004, REQ-CFG-005, REQ-CFG-006, REQ-CFG-007, REQ-CFG-008, REQ-CFG-009, REQ-CFG-010, REQ-STA-001, REQ-STA-002, REQ-STA-003, REQ-STA-005, REQ-STA-014, REQ-STA-015, REQ-VEH-002, REQ-VEH-006, REQ-VEH-008, REQ-SEC-002.

## 5. Pazienti, richieste e ricorrenze

**API-010 — Acquisizione minima.** Dati paziente nome/cognome/recapito e domicilio operativo con coordinate/qualità, informazioni di accesso non cliniche. Niente anamnesi, diagnosi o PAI. Accesso anagrafico per amministrativo nella sede autorizzata; O riceve soltanto proiezioni di visite assegnate. Nessun archivio attivo/inattivo o calendario paziente dedicato. Una richiesta contiene più righe e frequenze/finestre/date; sede obbligatoria, priorità ordinaria/urgente, catalogo e override circoscritti. Avviso duplicato non bloccante, distinto da idempotenza tecnica. Non confermare una richiesta senza risorse. La richiesta e le singole occorrenze hanno stati separati; la conferma parziale preserva quelle già confermate.

| Metodo e rotta | Accesso | Contratto essenziale |
|---|---|---|
| GET/POST `S/patients` | A/A* | ricerca e inserimento minimi, filtri/paginazione; niente lista globale O. |
| GET/PATCH `S/patients/{id}` | A/A* | anagrafica minima versionata; domicilio nuovo non riscrive visite confermate. |
| POST `S/addresses/geocode` | A/A* | indirizzo minimo, candidati/qualità; amministrativo verifica ambiguità. |
| GET `S/address-correction-proposals` | A/A* | proposte O per sede. |
| POST `S/address-correction-proposals/{id}/resolve` | A/A* | accetta/rifiuta con revisione; nessun aggiornamento automatico futuro di accordi. |
| GET/POST `S/requests` | A/A* | richieste, righe, priorità, ricorrenza, finestre; POST crea richiesta non visita confermata. |
| GET/PATCH `S/requests/{id}` | A/A* | dati e stato, modifica solo parti consentite non confermate. |
| GET `S/requests/{id}/occurrences` | A/A* | stato singola occorrenza, ragioni pendenti e riferimenti visite. |
| POST `S/requests/{id}/duplicate-check` | A/A* | evidenza paziente/servizio/data non cancellati; non vincola la scelta. |
| POST `S/requests/{id}/retry-planning` | A/A* | rivalutazione manuale deduplicata, classe job coerente. |
| POST `S/requests/{id}/transfer` | A/A* | non confermate, stessa azienda e sede destinataria autorizzata, storico. |
| POST `S/request-transfers/{id}/claim` | A/A* | presa in carico lato destinazione, una sola efficace. |
| POST `S/recurrences/{id}/preview-change` | A/A* | singola occorrenza o da data in avanti, revisioni e impatti. |
| POST `S/recurrences/{id}/apply-change` | A/A* | conferma esplicita, solo occorrenze autorizzate; passato intatto. |
| POST `S/recurrences/{id}/terminate` | A/A* | data, motivo e preview confermata; termina future, no sospensione/riattivazione. |

Input richiesta concettuale: `patient_id`, `priority`, `lines[]` con `service_revision_id`, `duration_override?`, `role_requirements[]?`, `equipment_requirements[]?`, `requested_dates/windows`, `recurrence?` con frequenza e numero/orizzonte; note operative minimizzate. Il server risolve il catalogo, verifica i dati e genera occorrenze coerenti con HCM-07. Pianificazione oltre sette giorni possibile quando i turni sono noti; nessun limite di prenotazione imposto dal riesame a sette giorni. Nessun endpoint O per nuova richiesta. Riferimenti: REQ-REQ-001, REQ-REQ-002, REQ-REQ-003, REQ-REQ-004, REQ-REQ-006, REQ-REQ-007, REQ-REQ-008, REQ-LIF-001, REQ-LIF-002, REQ-LIF-004, REQ-OPS-012, REQ-HUB-007, REQ-HUB-024, REQ-HUB-025, REQ-HUB-026, REQ-HUB-029, REQ-HUB-030, REQ-HUB-032, REQ-HUB-033, REQ-OPT-012.

## 6. Pianificazione e conferma delle visite

**API-011 — Ricerca, proposta e conferma.** Ricerca slot ordinari su data richiesta, cinque migliori per costo incrementale, 15 minuti, risorse idonee e nessuna modifica a confermate; altre date ordinate per prossimità se necessario; ulteriori slot tramite continuazione legata allo snapshot. Urgenza con ricerca progressiva territorio/sede/riorganizzazione secondo HCM-03/06; ritardi controllati con effetti su tutte le visite e verifica pazienti interessati. Proposte fino a tre negli scenari previsti, non confondere con cinque slot ordinari. Nessuna promessa di soluzione ottima o indisponibilità definitiva per timeout. Modifica assistita, riassegnazione, rettifica ed esecuzione sono comandi distinti, non un generico PATCH a stato e orari. Cancellazione semplice libera risorse, senza solver dedicato; ETA può aggiornarsi. Una visita in corso consente solo note/istruzioni e stima residua; chiusura, rettifica e riapertura mantengono gli eventi originali.

| Metodo e rotta | Accesso | Contratto essenziale |
|---|---|---|
| POST `S/planning/slot-searches` | A/A* | occorrenza/data, filtri ammessi; 200 risultato o 202 job P2. |
| GET `S/planning/slot-searches/{id}` | A/A* | stato, slot ordinati, altre date, dati insufficienti e continuazione. |
| POST `S/planning/urgent-searches` | A/A* | richiesta/occorrenze urgenti, snapshot; job P1 o esito diretto. |
| GET `S/planning/proposals` | A/A* | alternative, versione base, stato e motivazioni; solo sede. |
| GET `S/planning/proposals/{id}` | A/A* | risorse/tempi/impatti, esito matematico, dati mancanti, prerequisiti conferma. |
| POST `S/planning/proposals/{id}/confirm` | A/A* | selezione parti ammissibili, verifica pazienti, revisioni e conferma; atomico. |
| POST `S/planning/manual-previews` | A/A* | modifica/assegnazione assistita, compatibilità, impatti; non applica piano. |
| POST `S/planning/manual-previews/{id}/confirm` | A/A* | stesso percorso autorevole di rivalidazione; nessuna deroga hard. |
| GET `S/visits` | A/A* | calendario/tabella con filtri condivisi; stato, fattibilità, eseguibilità distinti. |
| GET `S/visits/{id}` | A/A* | dettaglio, revisioni, orari concordati/stimati/effettivi e alert. |
| POST `S/visits/{id}/cancel` | A/A* | motivo e versione, cancella singola, libera risorse, storico; no proposte automatiche dedicate. |
| PATCH `S/visits/{id}/notes` | A/A* | note interne/istruzioni distinte, campi ammessi anche in corso. |
| PATCH `S/visits/{id}/remaining-estimate` | A/A* | stima residua/fine stimata durante corso; effetti ETA e segnalazioni. |
| POST `S/visits/{id}/actual-time-corrections` | A/A* | valori rettificati, motivo, verifica cronologia, preview e conferma. |
| POST `S/visits/{id}/reopen` | A/A* | completata erronea, risorse compatibili, motivo, conserva inizio e fine invalidata. |
| GET `S/visits/{id}/history` | A/A* | storico operativo immutabile, revisions e motivazioni autorizzate. |
| GET `S/operational-history` | A/A* | filtri sede, periodo, attore/visita/risorsa/tipo; non audit sicurezza. |
| GET `S/planning/conflicts` | A/A* | anomalie correnti di fattibilità/risorse/ETA. |
| POST `S/planning/conflicts/{id}/search-remedies` | A/A* | ricerca locale o scenari, priorità per impatto, nessuna applicazione. |
| GET `S/planning/handovers/{id}` | A/A* | precedente e nuova assegnazione, consegna e prerequisiti. |
| POST `S/planning/handovers/{id}/verify-communication` | A/A* | verifica amministrativa della comunicazione agli operatori interessati, audit, nuova rivalidazione. |
| POST `S/planning/checks` | A/A* | controllo manuale del piano, dedup con job programmati; non ripianifica automaticamente. |

**API-012 — Contratto motore.** L'input interno `OptimizationSnapshot` contiene scope, classe lavoro, data di riferimento, occorrenze, impegni protetti, qualifiche, dotazioni, turni, veicoli, posizioni/stime autorizzate, parametri efficaci e revisioni. Non comprende nominativi, recapiti o segreti. Worker non chiama provider direttamente né possiede credenziali di utenti; stime tramite servizi del backend/worker adattatore prima del calcolo. L'output distingue `OPTIMAL`, `FEASIBLE`, `PROVEN_INFEASIBLE`, `TIMEOUT_WITH_INCUMBENT`, `TIMEOUT_WITHOUT_INCUMBENT`, `ERROR` (nomi convenzionali HCM-06; stato job separato). Ogni candidato include risorse, tempi, revisioni, impatti, metriche interne e diagnosi; UI ordinaria espone slot/alternative pertinenti, non score o statistiche economiche riservate. Validatore indipendente verifica vincoli, viaggi, rientri, sincronizzazioni e versione. Un candidato parziale non rende automaticamente eseguibile un piano incompatibile; dettagliare occorrenze non coperte.

Esempio indicativo di risposta ricerca, con identificativi illustrativi abbreviati (in API effettiva UUID):

```json
{
  "search_id": "search-example", "status": "completed",
  "base_revision": 42, "as_of": "2026-11-29T14:00:00Z",
  "solver_outcome": "FEASIBLE",
  "slots": [{"proposal_id":"proposal-example","start":"2026-11-30T09:15:00+01:00","duration_seconds":1800,"resources":[{"operator_id":"operator-example","vehicle_id":"vehicle-example"}]}],
  "next_cursor": null, "uncovered_occurrences": [], "warnings": []
}
```

Il server conserva score e costo; se le risorse non sono necessarie per presentare la scelta, la proiezione slot le minimizza. Il client non può inviare `feasible:true` come prova. Esempio del comando di conferma: `proposal_id` nel path, `Idempotency-Key`, versione attesa, `selected_occurrence_ids[]` e `patient_verifications[]` per nuovi accordi o impatti urgenti, ove necessari; informazioni di verifica strutturate senza contenuti clinici. Non registrare consenso al posto del paziente né considerare il semplice click equivalente a contatto avvenuto. Per una riassegnazione critica offline il comando può registrare un handover pendente, senza abilitare la nuova versione: esito `pending_handover` non è nuova assegnazione eseguibile.

```mermaid
sequenceDiagram
 participant H as Hub
 participant A as API
 participant W as Worker
 participant DB as PostgreSQL
 H->>A: Cerca slot/urgenza
 A->>DB: Snapshot autorizzato
 A->>W: Calcolo su revisioni immutabili
 W-->>A: Candidati + esito
 A->>DB: Valida e registra proposta
 A-->>H: Proposta e revisioni
 H->>A: Conferma + idempotenza + verifiche
 A->>DB: Rilegge scope, lock, rivalida
 alt Obsoleto o non fattibile
 DB-->>A: Nessun commit del piano
 A-->>H: 409/412 con motivo autorizzato
 else Riassegnazione critica non comunicata
 A->>DB: Handover pendente, nuova versione non eseguibile
 A-->>H: Stato pendente
 else Confermabile
 A->>DB: Commit piano + storico + outbox
 A-->>H: Esito conferma e nuova revisione
 end
```

**API-013 — Proiezione visita.** Rappresentare `confirmation_state`, `feasibility_state`, `execution_state`, `assignment_execution_state`, `delivery_state` separatamente; nomi enum definitivi da derivare dalle transizioni HCM-07, non introdurre un unico stato che le confonda. `agreed_start`, `estimated_start`, `actual_arrival/start/end` distinti. Il ritardo stimato non modifica l'accordo; solo conferma autorizzata con verifica del paziente modifica orario concordato. Una visita confermata non fattibile rimane visibile con alert. `assignment_revision` e `detail_opened_version` governano consegna e badge. Pubblicazione immediata delle confermate, anche future; controlli D-1 non sono pubblicazione. Le viste O non includono note interne, altri pazienti o margini.

Riferimenti: REQ-OPT-001, REQ-OPT-003, REQ-OPT-004, REQ-OPT-005, REQ-OPT-006, REQ-OPT-007, REQ-OPT-008, REQ-OPT-009, REQ-OPT-010, REQ-OPT-011, REQ-OPT-013, REQ-OPT-014, REQ-OPT-015, REQ-OPT-016, REQ-STA-004, REQ-STA-010, REQ-STA-013, REQ-STA-016, REQ-VEH-001, REQ-VEH-003, REQ-VEH-004, REQ-VEH-005, REQ-VEH-007, REQ-VEH-009, REQ-HUB-003, REQ-HUB-006, REQ-HUB-008, REQ-HUB-009, REQ-HUB-019, REQ-HUB-020, REQ-HUB-021, REQ-HUB-022, REQ-HUB-028, REQ-HUB-031, REQ-HUB-034, REQ-SCH-001, REQ-SCH-002, REQ-SCH-003, REQ-URG-001, REQ-URG-002, REQ-COM-001, REQ-COM-002, REQ-VIS-001, REQ-VIS-002, REQ-VIS-003, REQ-ECO-001, REQ-ECO-002, REQ-ECO-003, REQ-TER-001, REQ-TER-002.

## 7. Hub amministrativo, notifiche e report

**API-014 — Proiezioni e preferenze.** L'hub utilizza un unico contesto di sede; dashboard operative, calendario e tabella non includono KPI riservati alla Direzione. Dashboard e viste sono personali, configurazioni versionate; impossibile nascondere avvisi critici. Ricerca globale semplice (pazienti, visite, operatori, veicoli) nel contesto corrente. La ricerca avanzata chat è un contratto separato. Bozze personali non riservano risorse e vengono rivalidate alla ripresa; presenza di editing non è lock esclusivo. Le notifiche di altre sedi autorizzate dello stesso tenant non ampliano le autorizzazioni della sede corrente; click comporta cambio contesto. Nessun handover dedicato tra amministrativi, nessun editor massivo di visite. Storico operativo e audit di sicurezza sono separati.

| Metodo e rotta | Accesso | Contratto essenziale |
|---|---|---|
| GET `S/dashboard` | A/A* | quadro operativo, alert obbligatori, riepiloghi non statistici. |
| GET/PUT `S/dashboard-preference` | A/A* self | layout per autore/sede; whitelist moduli, no occultamento alert critici. |
| GET `S/search` | A/A* | testo, categorie autorizzate, risultati raggruppati e paginati. |
| GET/POST `S/drafts` | A/A* self | elenco/creazione bozza personale, base_version, no impegno. |
| GET/PATCH/DELETE `S/drafts/{id}` | A/A* self | recupero, salvataggio, eliminazione; non commit di dominio. |
| POST `S/edit-presence` | A/A* | presenza effimera su oggetto autorizzato; non lock. |
| GET/POST `S/saved-views` | A/A* self | viste personali e default. |
| PATCH/DELETE `S/saved-views/{id}` | A/A* self | nome, filtri, sort, colonne, duplicazione tramite creazione. |
| GET `T/notifications` | D/A | notifiche sedi autorizzate, filtri origine, gravità e stato; per O usare M. |
| POST `T/notifications/{id}/read` | destinatario | apertura/lettura non risolve l'alert. |
| POST `S/notifications/{id}/resolve` | A/A* | solo task/alert risolvibile secondo regola di dominio; non forza fattibilità. |
| GET/POST `S/export-templates` | A/A* self | configurazioni riutilizzabili, dataset operativi autorizzati. |
| PATCH/DELETE `S/export-templates/{id}` | A/A* self | modifica configurazione, non dati esportati. |
| POST `S/exports` | A/A* | dataset operativo, filtri, colonne, CSV/XLSX/PDF; job P4 con controllo scope. |

**API-015 — Reporting direzionale.** Statistiche accessibili unicamente a D, non delegabili. Richieste esplicite, non aggiornamento continuo; filtri su uno o più siti autorizzati dello stesso tenant, periodi e confronti; aggregazione coerente di numeratori e denominatori, dedup risorse e visite. Nessuna classifica individuale o performance target. HCM-11 definisce metriche e denominatori, qui il contratto ne richiede versione e qualità. Nessun invio periodico/email, archivio permanente di report o calcoli a consumo Google dedicati. I tassi economici sono revisionati; non ricalcolare il passato con il tasso corrente per errore. `dataset_key` e `metric_keys` sono allowlist; non consentire formule arbitrarie o query SQL da client. Diritto al download verificato nuovamente anche se il report fu prodotto quando l'utente aveva più privilegi. Gli export operativi non sono un percorso alternativo al report economico.

| Metodo e rotta | Accesso | Contratto essenziale |
|---|---|---|
| GET/PUT `T/reporting/dashboard-preference` | D self | configurazione personale della dashboard statistiche. |
| GET `T/reporting/metrics` | D | definizioni/versioni e filtri supportati, no query arbitrarie. |
| POST `T/reporting/queries` | D | periodo/sedi/metriche/comparazione; 200 o 202 P4. |
| GET `T/reporting/queries/{id}` | D | risultati, qualità/missing, unità, definizione e as_of; paginazione. |
| GET/POST `T/reporting/rates` | D | revisioni tariffa, costo km e ricavo unitario facoltativo; date efficacia. |
| POST `T/reporting/rates/{id}/revise` | D | nuova revisione, no alterazione dello storico. |
| GET/POST `T/reporting/templates` | D self | modelli report manuali, non schedule. |
| PATCH/DELETE `T/reporting/templates/{id}` | D self | configurazioni personali. |
| POST `T/reporting/exports` | D | formati manuali, scope, job P4, download temporaneo. |

Riferimenti: REQ-HUB-001, REQ-HUB-002, REQ-HUB-004, REQ-HUB-005, REQ-HUB-010, REQ-HUB-011, REQ-HUB-012, REQ-HUB-013, REQ-HUB-014, REQ-HUB-015, REQ-HUB-016, REQ-HUB-017, REQ-HUB-018, REQ-LIF-006, REQ-REP-001, REQ-REP-002, REQ-REP-003, REQ-REP-004, REQ-REP-005, REQ-REP-006, REQ-REP-007, REQ-REP-008, REQ-REP-009, REQ-APP-012.

## 8. Android: agenda, azioni sul territorio e offline

**API-016 — Proiezioni operatore.** L'app espone agenda e dettaglio delle visite effettivamente assegnate, con indirizzo, contatti necessari, istruzioni operative, risorse pertinenti, tempi, checklist e navigazione esterna. Non espone note interne, lista generale pazienti, GPS di altri mezzi, statistiche personali o aziendali. Agenda giorno/settimana/mese con filtro; nessun riepilogo di fine turno. Profilo personale e turni, non veicolo fisso in profilo. Il cambio sede temporaneo è determinato server-side; vecchio scope viene invalidato anche in cache. Home agenda e dock sono dettagli HCM-09. L'azione arrivo è confermata dall'O; eventuale prossimità locale aiuta il prompt, non genera automaticamente arrivo, inizio o fine. La navigazione esterna non è prerequisito per confermare l'arrivo; nessuna azione manuale partenza. Nessuna raccolta continua GPS telefono.

| Metodo e rotta | Accesso | Contratto essenziale |
|---|---|---|
| GET `M/agenda` | O self | range data e filtri, visite proprie con versioni, ETA e stato eseguibilità. |
| GET `M/visits/{id}` | O self | dettaglio minimo e revisioni, azioni ammissibili. |
| POST `M/visits/{id}/detail-opened` | O self | marca aperta esattamente quella revisione, non prova comprensione. |
| GET `M/routes` | O self | data, ordine, sedi, tratte e metriche autorizzate; no mappa colleghi. |
| POST `M/visits/{id}/events` | O self | comando arrivo/inizio/fine/interruzione/non eseguita, UUID e versione. |
| GET `M/checklists/daily` | O self | data, standard + extra deduplicati, stato e revisioni. |
| POST `M/checklists/{id}/events` | O self | item, disponibile/non disponibile, UUID e versione; alert carenza. |
| POST `M/incidents` | O self | categoria e nota operativa, riferimento necessario, nessun flusso telefonico. |
| POST `M/operational-events` | O self | fine turno anticipata o altro evento ammesso, alert e proposta; non cambia turni direttamente. |
| POST `M/visits/{id}/address-correction-proposals` | O self | indirizzo/pin/coordinate volontarie se lecite, nota; proposta non modifica registry. |
| GET `M/profile` | O self | anagrafica, qualifica, sede principale/effettiva, sicurezza. |
| GET `M/shifts` | O self | turni personali con segmenti e pause, read-only. |
| GET `M/notifications` | O self | notifiche autorizzate, urgente in evidenza e deep link sicuro. |
| POST `M/notifications/{id}/read` | O self | stato lettura, nessuna chiusura operativa automatica. |
| POST `M/devices/push-registration` | O self | associa token e sessione/device, aggiorna rotazione. |
| DELETE `M/devices/{id}/push-registration` | O self | revoca token pertinente, logout invalida. |
| POST `M/sync/handshake` | O self | verifica sessione/device, scope, titolo offline, versioni, cursore e revoche. |
| GET `M/sync/snapshot` | O self | snapshot minimo consistente con watermark; pagine coerenti o reset. |
| GET `M/sync/changes` | O self | delta scope-aware, tombstone e nuovo cursore. |
| POST `M/sync/commands` | O self | batch limitato di comandi persistenti, risultato per UUID. |
| POST `M/sync/checkpoint` | O self | ack progresso durevole, non prova lettura. |

**API-017 — Contratto dei comandi offline.** DB locale cifrato, coda persistente prima di mostrare azione pendente. L'app non può effettuare conferme amministrative o ripianificazioni. Ogni comando `client_event_id`, `schema_version`, `type`, `target_id`, `observed_version`, `assignment_revision` quando pertinente, `occurred_at`, `payload` e dipendenze semantiche opzionali. Device/account effettivi vengono validati dal server; l'identità dichiarata dal client non fa fede. Il timestamp del telefono è dichiarazione operativa e non prova assoluta di autenticità o validità titolo; conservare timestamp ricezione server. Comandi online e offline usano il medesimo servizio di dominio e identità idempotente; un retry sul canale differente non duplica eventi. Il batch non è un'unica transazione con rollback globale: ciascun comando compatibile si applica con ricevuta durevole; dipendenze di inizio/fine non si saltano. Ordine logico per aggregato, non ordinamento cieco per orologio. UUID e digest persistiti in HCM-07.

```json
{
  "commands": [
    {"client_event_id":"example-event-1","schema_version":1,
     "type":"visit.arrival_confirmed","target_id":"example-visit",
     "observed_version":12,"assignment_revision":4,
     "occurred_at":"2026-11-30T09:10:00+01:00","payload":{}}
  ]
}
```

Risposta per comando: `client_event_id`, `outcome`, `server_version?`, `error_code?`, `conflict_id?`, `received_at`. Esiti convenzionali `applied`, `duplicate`, `conflict`, `rejected`, `retryable`, `dependency_pending`. Solo dopo ack durevole dei primi due esiti l'app rimuove il pendente come riuscito; i conflitti non vengono nascosti o ripetuti senza controllo, le azioni non riuscite conservano una rappresentazione minima secondo retention. Un errore tecnico ritentabile lascia la coda persistente; una dipendenza in attesa mantiene l'ordine. Per risorsa spostata/richiesta revocata non divulgare dettagli del nuovo operatore. La rettifica amministrativa degli effettivi avviene dal percorso dedicato, non impersonando O.

**API-018 — Bootstrap, delta e revoche.** Handshake prima di inviare nuovi dati: verifica titolo, scadenze, account/tenant/sede, protocollo, versione client e wipe/revoche. Restituisce `scope_revision`, `server_time`, `offline_grant_expires_at` se concesso e `sync_cursor` coerente. Snapshot letto con watermark; se l'autorizzazione cambia durante paginazione, invalidare e ricostruire. Delta comprende upsert/tombstone per oggetti autorizzati; cursor opaco, non progressivo globale leggibile e non trasferibile; scope revocato genera pulizia locale del relativo perimetro, non restituisce contenuti non più autorizzati. Snapshot/delta riconciliano gli eventi persi su WS e FCM; watermark viene avanzato soltanto dopo commit locale. Un cursor scaduto richiede snapshot, non perdita dei pendenti. Revoca ricevuta: blocco accesso, cancellazione/rimozione dati secondo policy e invalidazione token; device offline non può riceverla prima di riconnettersi. Titolo offline scaduto blocca nuove operazioni protette. Procedura sicura per consegna di eventi realmente già svolti su device successivamente revocato rimane TBD; non ammettere bypass della revoca né promettere il recupero dei dati dopo wipe. Nessun wipe di dati personali esterni all'app. Non usare dati mappe cached oltre licenze e disponibilità. L'UI indica offline e pendenti per attività, non nuovo centro sync dedicato.

```mermaid
sequenceDiagram
 participant M as Android
 participant L as SQLite cifrato
 participant A as API
 participant D as PostgreSQL
 M->>L: Persisti comando UUID e mostra pendente
 M->>A: Handshake alla riconnessione
 alt Scope valido
 A-->>M: Scope revision + cursore
 M->>A: Invia batch comandi
 A->>D: Dedup e verifica ogni comando
 A-->>M: Esiti per UUID
 M->>A: Leggi delta o snapshot
 A-->>M: Upsert/tombstone + nuovo cursore
 M->>L: Applica dati e ack in transazione locale
 else Revoca o scadenza
 A-->>M: Blocco/accesso limitato alla procedura consentita
 M->>L: Invalida dati autorizzati secondo policy
 end
```

Riferimenti: REQ-OPS-001, REQ-OPS-002, REQ-OPS-003, REQ-OPS-005, REQ-OPS-006, REQ-OPS-007, REQ-OPS-008, REQ-OPS-011, REQ-OPS-012, REQ-OPS-013, REQ-STA-012, REQ-REQ-005, REQ-HUB-023, REQ-APP-001, REQ-APP-002, REQ-APP-003, REQ-APP-004, REQ-APP-005, REQ-APP-006, REQ-APP-007, REQ-APP-008, REQ-APP-009, REQ-APP-010, REQ-APP-011, REQ-OFF-001, REQ-OFF-002, REQ-OFF-003, REQ-ARC-009.

## 9. Chat, annunci e presenza

**API-019 — Comunicazioni.** Canale amministrativo di sede e chat individuali O–A tra partecipanti autorizzati; nessuna telefonia, nessun link diretto chat-visita, nessuna modifica o cancellazione ordinaria dei messaggi inviati. Testo, immagini e file PDF/Word/Excel consentiti secondo limiti tecnici; allegati sottoposti a validazione §10. Consegna almeno una volta sul trasporto, deduplica server. Messaggio urgente O genera caso da prendere in carico; una sola responsabilità attiva, visibile al mittente autorizzato; riassegnazione automatica su indisponibilità A con altra presenza autorizzata, altrimenti caso aperto non assegnato. Nessuna escalation temporizzata. Disponibilità A da sessione/presenza hub e manuale non disponibile, non dal turno A. Archivio ricercabile con filtri e contenuto autorizzato, OCR solo per file ammessi. Visibilità delle chat individuali al di fuori dei partecipanti rimane restrittiva finché HCM-04 non chiarisce i limiti. Annunci read-only O, apertura tracciata, archiviazione manuale o scadenza opzionale, non obbligo di lettura. Trasferimento esclusivo alla sede corrente; cessazione account vieta nuovi messaggi, assenza temporanea no blocco chat.

| Metodo e rotta | Accesso | Contratto essenziale |
|---|---|---|
| GET `S/conversations` | A/A* | canale sede e chat autorizzate; ricerca/filtri. |
| GET `M/conversations` | O self | solo canali e partecipazioni autorizzati in sede corrente. |
| POST `S/conversations/direct` | A/A* | avvia chat individuale con O autorizzato, dedup partecipanti. |
| POST `M/conversations/direct` | O self | seleziona A autorizzato, niente directory telefonica. |
| GET `S/conversations/{id}/messages` | A/A* | paginazione, storico conforme ACL. |
| GET `M/conversations/{id}/messages` | O self | solo partecipante/sede, scope corrente. |
| POST `S/conversations/{id}/messages` | A/A* | testo/allegati validati, UUID; non modifica inviati. |
| POST `M/conversations/{id}/messages` | O self | testo/allegati, eventuale flag urgente, dedup; offline stesso contratto. |
| POST `S/conversations/{id}/read-cursor` | A/A* | stato non letto per utente, non ricevuta obbligatoria di comprensione. |
| POST `M/conversations/{id}/read-cursor` | O self | aggiorna non letti in scope. |
| GET `S/chat/dashboard` | A/A* | casi urgenti, non letti, aggiornamenti recenti. |
| GET `S/chat/search` | A/A* | testo, tipi/nome file, contenuto indicizzato e OCR sotto ACL. |
| GET `M/chat/search` | O self | ricerca autorizzata nelle proprie conversazioni, stesso filtro accessi. |
| GET `S/chat/urgent-cases` | A/A* | stati aperti/in carico/risolti, responsabile. |
| POST `S/chat/urgent-cases/{id}/claim` | A/A* | transazione, un solo assegnatario attivo, versione. |
| POST `S/chat/urgent-cases/{id}/resolve` | A/A* | esito esplicito, storico; nessuna modifica al piano visite. |
| POST `S/chat/urgent-cases/{id}/reassign` | A/A* | amministrativo autorizzato, sede e disponibilità, storico. |
| PUT `S/admin-presence/self` | A/A* self | heartbeat/presenza e stato manuale, non scadenza sessione. |
| GET `S/announcements` | A/A* | attivi/archiviati, filtri. |
| POST `S/announcements` | A/A* | testo/file validati, scadenza opzionale, destinatari di sede. |
| POST `S/announcements/{id}/archive` | A/A* | archivia senza cancellazione, versione. |
| GET `S/announcements/{id}/views` | A/A* | apertura individuale/aggregata, timestamp e qualità. |
| GET `M/announcements` | O self | annunci autorizzati, storico secondo scope. |
| POST `M/announcements/{id}/view` | O self | apertura, anche offline e dedup, non comprensione. |

Per allegato inviato offline l'app conserva coda e file cifrato; al ritorno carica e finalizza secondo §10, poi pubblica messaggio con riferimenti validati. Una bozza/anteprima locale non risulta inviata. Idempotenza separata per file e messaggio; un crash dopo commit restituisce lo stesso ID senza duplicati. Se account/scope nel frattempo revocato, non pubblicare. Una notifica urgente chat non è urgenza del solver. Push O solo nel turno effettivo, comprese pause interne e non intervalli tra turni, anche per urgenze chat; messaggio può essere ricevuto via sincronizzazione all'inizio del prossimo turno. Riferimenti: REQ-CHT-001, REQ-CHT-002, REQ-CHT-003, REQ-CHT-004, REQ-CHT-005, REQ-CHT-006, REQ-CHT-007, REQ-CHT-008, REQ-CHT-009, REQ-CHT-010, REQ-CHT-011, REQ-CHT-012, REQ-CHT-013, REQ-CHT-014, REQ-CHT-015, REQ-CHT-016, REQ-CHT-017, REQ-CHT-018, REQ-CHT-019, REQ-CHT-020.

## 10. Allegati, oggetti e ricerca

**API-020 — Upload e download autorizzati.** Object storage compatibile S3 dietro adapter; DB è fonte di metadati e ACL. Il client richiede intent indicando scopo (`chat`, `announcement`, `shift_import`, `branding`), contesto, nome/size/media type e checksum ove supportato; server autorizza scopo e rilascia URL firmato breve per oggetto quarantena, non URL pubblico o scelta arbitraria key/bucket. Trasferimento diretto quando supportato; completamento verifica dimensione, digest e oggetto realmente presente. Non fidarsi di estensione o MIME dichiarati. Job di scansione malware e validazione del formato (limiti per archivi, immagini e parsing), eventuale OCR/estrazione indicizzata solo su file validati. Nessun contenuto clinico; bloccare pubblicazione di file pendente/rifiutato, stato chiaro. File di import Excel non passa automaticamente all'archivio chat. Output di report/export con scope e TTL di retention. URL di download brevi e ristrette, revocare nuovi accessi immediatamente; URL già emesse potrebbero restare valide fino a scadenza, quindi valutare proxy autorizzante per file più sensibili e TTL minimo prima del rilascio. Niente credenziali S3 permanenti nel client, log di URL firmate o metadati sensibili. Eventuale upload multipart e ripresa da validare sul provider; niente duplicazioni al retry.

| Metodo e rotta | Accesso | Contratto essenziale |
|---|---|---|
| POST `T/files/upload-intents` | auth con scopo | verifica contesto, limiti, UUID; crea file quarantena e upload URL temporanea. |
| POST `T/files/{id}/complete-upload` | autore autorizzato | verifica oggetto, avvia scan; 202 stato non disponibile. |
| GET `T/files/{id}` | auth con ACL | stato `pending`, `quarantined`, `ready`, `rejected`, `expired` (convenzioni), metadati minimi. |
| POST `T/files/{id}/download-intent` | auth con ACL | nuova verifica scope e contesto, URL breve o stream autorizzato. |
| POST `T/files/{id}/abort-upload` | autore autorizzato | solo upload non pubblicato, pulizia tecnica secondo policy. |

Nessun DELETE ordinario di file pubblicato; retention e strumenti GDPR governano oggetti, indici, copie derivate e backup. Ricerca PostgreSQL full-text su testo/nome file/indice OCR con ACL applicata prima di contare, evidenziare o suggerire; evitare leak da snippet e risultati numerici. Formati/limiti/TTL definitivi in HCM-10 e privacy. Riferimenti: REQ-ARC-010, REQ-CHT-003, REQ-CHT-008, REQ-CHT-020, REQ-SEC-008, REQ-SEC-011, REQ-HIS-001, REQ-HIS-002, REQ-HIS-003.

## 11. Job asincroni, eventi e WebSocket

**API-021 — Job.** Celery/RabbitMQ trasportano identificatori e riferimenti minimizzati; PostgreSQL conserva stato autorevole. `job_id`, `kind`, `priority_class`, `state`, `created_at`, `updated_at`, `progress?` solo se misurabile, `result_ref?`, `error_code?`; classe P1 urgenze/assenze/guasti significativi, P2 slot/ripianificazione, P3 controlli/ricorrenze/import, P4 statistiche/export. Le attività tecniche di consegna/revoca devono avere capacità protetta. Stati proposti `queued`, `running`, `succeeded`, `failed`, `superseded`; timeout solver con incumbent può essere job riuscito con esito matematico specifico. Retry limitati, heartbeat e riconciliazione crash; progresso non inventato. Non esporre stacktrace o input solver completi a client. Nessun comando pubblico per variare la priorità o eseguire un job arbitrario; P1 non può essere abusato tramite report. Impedire risultati non più autorizzati. Polling con intervallo controllato/Retry-After; WS come segnale. Proposta e conferma restano separate.

| Metodo e rotta | Accesso | Contratto essenziale |
|---|---|---|
| GET `T/jobs/{id}` | auth con scope del job | stato autorizzato, riferimenti e diagnostica minimizzata. |
| GET `T/jobs/{id}/result` | auth con scope del risultato | esito/proiezione, nuova verifica diritti e revisioni pertinenti. |
| GET `S/changes` | A/A* | delta operativo filtrato e cursore, recupero dopo WebSocket; snapshot via letture correnti. |
| GET `T/notification-changes` | D/A | recupero delta delle notifiche autorizzate anche multisede. |

**API-022 — Evento interno e pubblicazione.** Outbox nello stesso commit di dominio, consumer dedup per ID, ordinamento per aggregato e `aggregate_version`; nessun ordine globale garantito dal trasporto. Il publisher invia solo record committati con conferma broker; crash dopo publish prima di mark può duplicare evento. Lato pubblico non inviare la coda raw, generare proiezione autorizzata o semplice riferimento da ricaricare. Envelope interno proposto `event_id`, `event_type`, `schema_version`, `tenant_id`, `site_id?`, `aggregate_type`, `aggregate_id`, `aggregate_version`, `occurred_at`, `correlation_id`, `safe_payload`, `audience_policy`. Audience è valutata alla consegna e al recupero; versione scope impedisce leakage su canali vecchi. Non full event sourcing; DB e storico sono autorevoli. Job, cache e WebSocket non portano in autonomia il piano in uno stato confermato.

**API-023 — WebSocket `/api/v1/ws`.** Connessione autenticata e TLS, Origin per web, limitazione canali/messaggi/connessioni con policy tecnica. `subscribe` richiede tipo di proiezione e contesto autorizzato, non nome coda o SQL. Server invia `subscribed`, `event`, `scope_changed`, `resync_required`, `error`; unsubscribe per cambio sede, heartbeat solo trasporto, non reset di durata assoluta sessione. Hub usa ambito sede per piano/mappa/chat/alert, ambito tenant solo notifiche autorizzate; O propria agenda/checklist/chat/annunci/notifiche, niente altri mezzi. Direzione report job propri e audit soltanto tramite perimetro D. Al cambio scope interrompere fan-out vecchio, verificare nuova sottoscrizione e recuperare delta. In caso di connessione persa, retry esponenziale e REST; non trattare connessione WS come prova che l'operatore abbia letto la modifica. Con più repliche backend, fan-out instradato verso tutte le istanze interessate, non una singola coda competing-consumers. Rate limiting e backpressure: drop/coalescing segnali non critici e richiesta resync, non perdita dello stato autorevole. Revoca chiude canali e rimuove iscrizioni; cancellare code di consegna non più autorizzate.

| Evento pubblico (nomi D) | Audience / azione client |
|---|---|
| `visit.confirmed` | A sede, O assegnato; ricarica visita e agenda. |
| `visit.plan_changed` | A sede, O interessato; versione, eventuale tombstone e badge modificata. |
| `visit.feasibility_changed` | A sede, O assegnato se pertinente; stato distinto dall'accordo. |
| `visit.eta_changed` | A sede e O proprio; stima, non accordo. |
| `visit.execution_changed` | A sede e O proprio; rilegge evento effettivo autorizzato. |
| `assignment.handover_changed` | A sede; non pubblicare nuova assegnazione eseguibile prima delle condizioni. |
| `shift.updated` | A sede, O proprio; revisione effettiva. |
| `resource.availability_changed` | A sede; impatto operativo e job se pertinente. |
| `planning.proposal_ready` | A autorizzato; ricarica proposta/revisioni, non commit. |
| `planning.conflict_changed` | A sede; alert obbligatorio, non nascondere se non risolto. |
| `vehicle.position_changed` | A sede autorizzata; posizione corrente o riferimento, mai traccia. |
| `vehicle.position_stale` | A sede autorizzata; ultimo timestamp e alert. |
| `checklist.updated` | A sede e O proprio; ricarica esiti e item. |
| `chat.message_created` | Partecipanti autorizzati/canale sede; message ID, ricarica contenuto. |
| `chat.urgent_case_changed` | A sede autorizzati e O mittente per esito; responsabilità. |
| `announcement.published` | Sede autorizzata, aggiorna elenco. |
| `announcement.archived` | Sede autorizzata, aggiorna stato. |
| `announcement.viewed` | A autorizzato; dato di apertura, non comprensione. |
| `notification.changed` | Destinatari autorizzati; ricarica notifica. |
| `file.status_changed` | Autore/contesto autorizzato; stato scan. |
| `job.status_changed` | Titolare o ambito consentito; stato tecnico. |
| `security.alert_changed` | Solo D tenant interessato; diagnostica via REST protetto. |
| `scope.changed` | Sessione interessata; purge vecchio scope e handshake. |
| `session.revoked` | Sessione interessata; chiusura canale, blocco e procedura locale. |

Esempio messaggio pubblico: `{"kind":"event","event_id":"example","event_type":"visit.plan_changed","schema_version":1,"aggregate_id":"example-visit","aggregate_version":13,"occurred_at":"2026-11-29T14:00:00Z"}`. Non inserire indirizzi o payload clinici, segreti o coordinate nella telemetria di WS; eventuali coordinate operative autorizzate richiedono canale separato e autorizzazione, non questo envelope generico. Gap di versione: ricaricare REST, non sovrascrivere una versione successiva con evento ritardato. `scope.changed` e `session.revoked` sono segnali best effort; server non si affida alla loro ricezione per imporre la revoca.

Riferimenti: REQ-ARC-007, REQ-ARC-008, REQ-ARC-009, REQ-ARC-011, REQ-ARC-017, REQ-LIF-006, REQ-HUB-031, REQ-HUB-034, REQ-CHT-013.

## 12. Privacy, audit e sicurezza operativa

**API-024 — Strumenti riservati.** Direzione esclusiva per audit sicurezza e avvisi; A può gestire account/sessioni/dispositivi nello scope, ma non per questo leggere audit. GDPR: D o A individualmente delegato, verifica identità, finalità, terzi, scope, conferma sensibile; applicare conservazione lecita e legal hold. Strumenti, non portale interessato, registro richieste, scadenziario o notifiche automatiche al garante. Le azioni possono essere job autorizzati e tracciati; la delega rivalutata prima degli effetti non ancora committati, non riaprire accesso a risultati dopo revoca. Non cancellare indiscriminatamente lo storico; correzioni operative sono procedure distinte. Risposta incidenti: blocchi certi automatici, anomalie dubbie segnalate a D; niente SOC esterno o modulo registro incidenti. Backup/restore sono operazioni tecniche fuori API hub, nessun endpoint per cambiare retention arbitraria.

| Metodo e rotta | Accesso | Contratto essenziale |
|---|---|---|
| GET `T/security/audit` | D | filtri/paginazione eventi minimi, no log tecnici grezzi. |
| GET `T/security/alerts` | D | anomalie e stato con motivazioni protette. |
| POST `T/security/alerts/{id}/resolve` | D | esito e motivazione, non aggira blocco tecnico. |
| POST `T/privacy/data-searches` | D/Dg | scopo verificato e perimetro, risposta minima/202, filtro terzi. |
| POST `T/privacy/exports` | D/Dg | export dati autorizzati, minimizzazione e download temporaneo. |
| POST `T/privacy/actions/preview` | D/Dg | rettifica/limitazione/cancellazione/anonimizzazione, verifica vincoli e retention, nessun effetto. |
| POST `T/privacy/actions/{id}/confirm` | D/Dg | verifica e conferma, audit, apply atomico dove possibile o job tracciato, esiti espliciti. |

Riferimenti: REQ-SEC-001, REQ-SEC-008, REQ-SEC-009, REQ-SEC-011, REQ-SEC-012, REQ-SEC-013, REQ-HIS-001, REQ-HIS-002, REQ-HIS-003.

## 13. Adattatori dei servizi esterni

**API-025 — Confine comune.** Interfacce applicative tipizzate, implementate nel monolite o nei worker autorizzati secondo HCM-05; il fornitore non diventa l'autorità dei dati di dominio. Ogni chiamata esplicita scopo, timeout/deadline, correlation ID, input minimizzato, classe di errore, qualità/freschezza ove applicabile. Segreti lato server protetti; credenziali pubbliche SDK ristrette per API, applicazione o origine. Distinguere limiti tecnici, errore permanente, quota, timeout, provider degradato, autorizzazione, risposta parziale o non valida; retry soltanto se idempotente o riconciliabile, con limiti, backoff e circuit breaker. Monitorare chiamate, latenza, esiti e unità di costo senza memorizzare indirizzi o payload nei log. Non disattivare automaticamente un servizio perché è stata superata una soglia di spesa: allertare i responsabili e salvaguardare l'operatività. Un timeout esterno non è prova di mancato effetto; per effetti non idempotenti verificare esito prima di ripetere. Nessuna integrazione universale o doppio provider attivo v1. Le firme sotto sono pseudocontratti interni, non API ufficiali dei provider.

| Adattatore | Operazione concettuale | Input minimo | Output normalizzato |
|---|---|---|---|
| `GeocodingAdapter` | `geocode(query)` | indirizzo necessario, eventuale paese/regione | candidati con coordinate, qualità/ambiguità, provenienza; policy di retention |
| `RoutingAdapter` | `estimate(legs, departure_times)` | coordinate/indirizzi strettamente necessari e partenza stimata | stima per tratta, metri, secondi, status, qualità e freschezza |
| `MapsClient` | render e navigazione esterna | marker/route autorizzati, destinazione | visualizzazione o errore locale, nessun ETA autorevole di ritorno |
| `VehicleTelemetryAdapter` | `ingest_or_poll()` | autenticazione fonte, tracker ID, coordinate, tempi | posizione normalizzata, qualità, source event ID se disponibile |
| `PushAdapter` | `send(device_token, hint, ttl)` | token e avviso minimo | accepted/rejected/unknown, codice provider minimizzato |
| `EmailAdapter` | `send_recovery(to, link)` | email verificata, link monouso e template | accepted/rejected/unknown; non prova ricezione |
| `ObjectStorageAdapter` | `init_upload`, `stat`, `read`, `delete` | object key generata dal server, scopo, metadata tecnici | riferimenti/URL temporanee, checksum/size ove supportati, stato |
| `ShiftImportAdapter` | `parse(file, mapping, coverage)` | file validato, mapping versionato, sede/periodo | righe normalizzate, warning/errori, nessuna mutazione turni |

### 13.1 Google Geocoding, Routes e Maps

**API-026 — Routing e qualità.** Google Geocoding valida e propone la posizione; amministrativo risolve ambiguità. Non inviare nome paziente, telefono, descrizione clinica, note accesso o ID account al provider. Per Routes filtrare prima operatori/veicoli incompatibili; preparare soltanto tratte rilevanti e tempi di partenza previsti; non stimare tutte le combinazioni senza necessità. Il contratto distingue tempi di viaggio previsti, buffer applicativo configurato e tempo effettivo osservato. È ammesso riutilizzare dati precedenti solo se ancora pertinenti, affidabili e contrattualmente conservabili; annotare provenienza, orario di stima e classe qualità. Non assumere una cache permanente per dati del provider. Non inventare stima al guasto; se dati insufficienti bloccare nuove conferme dipendenti, mantenere visite esistenti e funzionalità non coinvolte. La navigazione Google Maps esterna gestisce deviazioni/chiusure; HomeCare non crea navigatore proprietario né presume un callback del tempo reale stimato da Google Maps. L'SDK Maps Android/JS mostra itinerari e marker; nessuna Navigation SDK aggiuntiva v1. La posizione smartphone rimane locale salvo azione autorizzata esplicita (es. correzione domicilio), non stream continuo. La prossimità suggerisce conferma arrivo e non prova visita eseguita.

Prima di integrare davvero: verificare endpoints/versioni, abilitazione APIs, limiti richieste e matrici, condizioni traffic-aware e departure time, formato coordinate, attributi/branding, quote e prezzi, regole geocoding e cache, trattamento dati e trasferimenti. Nessun prezzo o soglia provider è qui fissato. Le chiamate reali ai servizi non sono state eseguite. Riferimenti: REQ-OPT-007, REQ-OPT-013, REQ-OPT-014, REQ-OPT-016, REQ-OPS-011, REQ-OPS-012, REQ-OPS-013, REQ-APP-004, REQ-SEC-016.

### 13.2 Tracker 4G e Traccar (candidato)

**API-027 — Telemetria veicolare.** Tracker dedicato 4G/SIM, associazione esclusiva tracker-veicolo con intervallo di validità; backend riceve dati da un adapter Traccar candidato, non da una sessione operatore. Push o polling da verificare sul candidato; se callback usare endpoint di servizio separato da API pubblica utente, autenticazione della fonte (mTLS o firma se supportata, altrimenti canale autenticato/isolato equivalente), allowlist difensiva, anti-replay, schema e rate limit. Non assumere un webhook nativo con uno specifico formato. Il provider deve essere autorizzato nel perimetro di trattamento prima dell'attivazione. Input normalizzato: `tracker_ref`, `observed_at`, `received_at`, `latitude`, `longitude`, `quality?`, `source_event_id?`; tenant risolto dal binding server non da campo esterno. Validare coordinate, binding valido nell'intervallo, ordine e freschezza; dato vecchio non sovrascrive posizione nuova. Dopo elaborazione mantenere solo posizione corrente e metriche lecite, senza archivio percorsi grezzi. Il vincolo vale per tracker/piattaforma/DB/log/code/backup, non solo UI. Fino alla validazione giuridica, uso di coordinate sintetiche e dispositivi di test autorizzati; attivazione GPS reale subordinata a HCM-04. Pausa e fuori turno, frequenza, precisione, soglia staleness, SIM, compatibilità, retention e condizioni giuridiche restano da determinare. Segnalare ultima posizione nota e timestamp; un veicolo fermo non è necessariamente GPS stantio e la posizione del veicolo non prova quella di una persona. Limitare chiamate Routes a trigger selettivi; nessuna chiamata Google obbligatoria per ogni ping GPS.

```mermaid
flowchart LR
 T[Tracker 4G SIM] --> G[Servizio GPS candidato]
 G --> A[Adapter autenticato]
 A --> V[Binding veicolo e validazione]
 V --> C[Posizione corrente e metriche lecite]
 C --> H[Hub autorizzato]
 C --> E[Trigger ETA selettivo]
 E --> R[Routes se necessario]
```

Condizione tecnica di accettazione: se il candidato conserva tracce non eliminabili o non permette di rispettare la policy verificata, non abilitarlo in produzione. Scelta alternativa conforme è decisione tecnica se preserva vincoli/costi concordati; coinvolgere titolare se cambia sostanzialmente trattamento, costo o modalità operative. Riferimenti: REQ-OPS-009, REQ-OPS-010, REQ-SEC-010, REQ-REP-003, REQ-ARC-016.

### 13.3 Firebase Cloud Messaging, email e object storage

**API-028 — FCM.** Token registrato per device/sessione, aggiornabile e invalidabile; validare destinatario, stato account, tenant/sede e turno al momento dell'invio. Niente nomi/indirizzi/pazienti nei payload lock screen: ID notifica opaco, tipo e segnale di aggiornamento. TTL coerente con finestra di turno e azione; lato app non presentare notifica tardiva fuori turno quando tecnicamente controllabile, evitando comunque nuovi invii fuori turno. Il provider può consegnare dopo la finestra o non consegnare; acceptance FCM non equivale a consegna/lettura; definire e provare comportamento in background, modalità offline, permessi Android e TTL prima del rilascio. Registrazione del token non è iscrizione arbitraria a topic di altra sede. Il canale REST resta fonte ufficiale e mostra riepilogo non letti al turno successivo. Riferimenti: REQ-CHT-013, REQ-CHT-015, REQ-APP-008, REQ-ARC-008.

**API-029 — Email.** Provider ancora da scegliere. Invio esclusivamente necessario a recupero/verifica email e comunicazioni di sicurezza previste, non inviti automatici per account, fatture o report. Email verificata univoca, link HTTPS monouso a scadenza, nessun token nei log, no enumerazione account. Stato invio distinto dal consumo challenge; errori non riattivano account, reset manuale resta possibile. Verificare autenticazione dominio, consegna, retry, bounce e riservatezza provider, con segreti e dati minimizzati. Riferimenti: REQ-SEC-002, REQ-SEC-005, REQ-ARC-016.

**API-030 — Object storage e pipeline file.** Firma e accessi temporanei secondo §10; adapter consente implementazione compatibile S3 senza vincolo provider definitivo. Verificare URL, revoca effettiva, limiti upload, checksum, cifratura, scan e regioni; conferma DB solo dopo verifica oggetto, pulizia orphan e retry controllati. Worker OCR non accede ad allegati non validati o fuori scope, non invia automaticamente a servizi esterni, risultati indicizzati secondo ACL e retention. Backup e restore rispettano oggetti e metadati insieme; riconciliare delete già applicate. HCM-10 dettaglierà infrastruttura. Riferimenti: REQ-ARC-010, REQ-ARC-016, REQ-SEC-013, REQ-SEC-014, REQ-SEC-016.

### 13.4 Integrazioni future ed esclusioni

**API-031 — Confini futuri.** Import Excel rimane origine turni v1; l'adapter futuro di turnazione potrà tradurre nel medesimo modello interno di importazione versionato e verificato, senza duplicare la logica di prevalenza. PAI, cartella clinica, sistemi sanitari, contabilità e fatturazione sono fuori perimetro. Nessun endpoint esterno attivo per questi sistemi, nessuna sincronizzazione clinica, nessuna API pubblica paziente o portale. Non definire credenziali, mapping o fornitori non approvati. Nessun servizio terzo per monitoraggio individuale continuo, telefonia, marketplace connettori o provider alternativo di routing v1. Riferimenti: REQ-STA-003, REQ-CFG-008, REQ-ARC-016, REQ-CHT-016, REQ-HUB-033.

## 14. Errori esterni, continuità, osservabilità e rilascio

**API-032 — Degradazione selettiva.** Il comportamento non è un generico fail-open/fail-closed. Le conferme richiedono dati sufficienti e controllo sicurezza; l'esecuzione di piano già noto può continuare offline nei limiti del titolo; un servizio non necessario non blocca l'intero gestionale. Circuit breaker non è disabilitazione commerciale; riapertura controllata, stato e alert. Cache selettiva e invalidazione su revisioni/scope; nessuna conferma basata solo su cache, nessun riuso di dati provider non consentito. Correlation ID attraversa API/job/eventi/adattatori senza segreti; metriche aggregate per latenza, errori, throughput, costo, sync lag, staleness GPS e code, senza labels ad alta cardinalità con dati personali. I limiti per tenant/utente impediscono starvation e abuso; benchmark HCM-14/10 determineranno valori. Nessuna garanzia di failover automatico v1. In caso di restore, invalida cursor/sessioni quando necessario, riconcilia outbox, ricevute e comandi senza duplicare effetti e rispetta cancellazioni legittime; procedura tecnica non endpoint pubblico.

| Guasto o situazione | Comportamento applicativo | Recupero |
|---|---|---|
| PostgreSQL indisponibile | Nessuna conferma, mutate o stato successo inventato; app usa cache autorizzata. | Ripristino e verifica integrità; replay idempotente. |
| RabbitMQ indisponibile dopo commit | Piano committato resta ufficiale, outbox pendente; nuovi job non risultano conclusi. | Publisher riprende, dedup consumer; alert ritardo. |
| Worker crash/timeout | Stato tecnico esplicito, eventuale incumbent solo se validato. | Retry/recovery controllato, non prova infeasibilità. |
| Google Routes senza stima valida | Rifiuta conferma dipendente; mantiene agenda e impegni esistenti. | Retry selettivo e rivalidazione, no fallback inventato. |
| Geocoding ambiguo | Evidenzia candidato/errore, non accetta pin casuale. | Verifica amministrativa, eventuale correzione. |
| GPS stantio | Ultima posizione nota e timestamp; alert, nessun percorso fittizio. | Dato nuovo valido cancella alert, rivaluta ETA se pertinente. |
| WS/FCM interrotti | Nessuna perdita del fatto ufficiale; consegna non garantita. | Delta REST, snapshot se cursor scaduto, recupero non letti. |
| App offline e riassegnazione | Nuova versione critica non eseguibile senza comunicazione verificata. | Handover e rivalidazione, sync o contatto esterno amministrativo. |
| Storage/scan/OCR indisponibili | File pendente, non pubblicato prima di validazione; agenda non dipendente resta. | Retry e pulizia oggetti, ricerca può essere temporaneamente incompleta. |
| Email indisponibile | Recupero autonomo degradato, risposta non enumerabile. | Retry controllato; reset manuale autorizzato. |
| Tenant/sessione revocati | Accessi e nuovi job bloccati, risultati e canali protetti. | Nessun retry con vecchie credenziali; procedura offline circoscritta. |
| API/client incompatibili | Risposta esplicita di compatibilità; preservare dati pendenti. | Aggiornamento controllato o sync supportata; non cancellare dati per forzare update. |

Riferimenti: REQ-ARC-007, REQ-ARC-008, REQ-ARC-011, REQ-ARC-012, REQ-ARC-014, REQ-ARC-015, REQ-ARC-016, REQ-OPT-016, REQ-SEC-013, REQ-SEC-015, REQ-CFG-009.

## 15. Scenari di verifica contrattuale

Le prove sotto sono da implementare in HCM-14, con fixture sintetiche e mock provider; non risultano eseguite. Testare per ogni metodo mutativo almeno autorizzazione, validazione, versione quando applicabile, idempotenza, audit ed effetto osservabile; per liste, filtraggio cross-scope anche in presenza di filtri/cursor malevoli. Generare e diffare OpenAPI in CI; test client compatibili con versione precedente Android. Separare test unitari, integrazione PostgreSQL/RLS, contrattuali adapter, E2E web/app, failure injection e test reali limitati previa autorizzazione. L'eventuale accesso a servizi a pagamento richiede budget e credenziali dedicate, non dati produttivi. I target di latenza e dimensionamento sono quelli preliminari HCM-05/06, da confermare e non certificati da questo documento.

| ID | Scenario | Atteso |
|---|---|---|
| API-T01 | Login valido con TOTP attiva e challenge non completata | Nessuna API operativa accessibile fino a verifica. |
| API-T02 | Reset password di account sospeso o con TOTP | Non riattiva account né aggira TOTP; sessioni precedenti revocate secondo policy. |
| API-T03 | Recupero email inesistente vs esistente | Risposta non enumerabile, rate limit, nessun segreto nei log. |
| API-T04 | Sessioni multiple, revoca una | Solo sessione bersaglio bloccata; altre valide. |
| API-T05 | A tenta concessione delega, o modifica globale account fuori scope | Negata, nessun cambiamento o leak. |
| API-T06 | GP tenta lista pazienti o report tenant | Negato anche se conosce identificativi. |
| API-T07 | Richiesta tenant A con ID oggetto tenant B | Risposta non rivelatrice; RLS e autorizzazione impediscono accesso. |
| API-T08 | CSRF su sessione browser o Origin WS non autorizzato | Nessun effetto, rifiuto. |
| API-T09 | Due conferme concorrenti stesso operatore/veicolo/intervallo | Una sola compatibile committata, altra 409/412; storico e outbox coerenti. |
| API-T10 | Stessa chiave idempotenza, stesso payload e poi diverso | Primo retry stesso effetto; payload diverso conflitto. |
| API-T11 | Conferma dopo modifica turno/config o stima scaduta | Rivalidazione fallisce, nessun piano obsoleto. |
| API-T12 | Ordinaria senza slot o solver timeout senza incumbent | Stato motivato; non dichiarare infeasibilità provata per timeout. |
| API-T13 | Ricerca ordinaria con più slot | Cinque migliori per costo, data/griglia corrette, ulteriori risultati ordinati; nessuna conferma implicita. |
| API-T14 | Urgenza con ritardo entro soglia senza verifica pazienti | Conferma non ammessa fino a prerequisiti; orario concordato distinto. |
| API-T15 | Urgenza oltre soglia anche se confermata da A | Proposta non confermabile; niente deroga hard. |
| API-T16 | Import Excel concorrente con conferma; anteprima vecchia | Nessuna sovrascrittura silenziosa; conflitti di confermate espliciti. |
| API-T17 | Assenza/guasto su visita confermata | Fatto registrato, fattibilità aggiornata, conferma preservata; proposta. |
| API-T18 | Riassegnazione critica O offline | Nuova eseguibilità bloccata; tentativo notifica non prova comunicazione. |
| API-T19 | Cancellazione singola e ricorrenza | Occorrenza cancellata, risorse libere; regola futura intatta salvo terminate esplicito. |
| API-T20 | Evento inizio/fine inviato due volte o fuori ordine | Dedup ed esito per evento; conflitto/dipendenza senza sovrascrittura. |
| API-T21 | Device offline con titolo scaduto o revocato | Blocco nuove azioni; handshake applica revoca, procedura pendenti protetta. |
| API-T22 | Cambio sede O con cursor vecchio | Cursor invalidato, cache vecchio scope rimossa, nessun nuovo dato non autorizzato. |
| API-T23 | Crash app dopo commit locale/server prima di ack | Retry con UUID stabile, un solo effetto e recupero ricevuta. |
| API-T24 | Versione Android precedente con pendenti durante rollout | Compatibilità prevista o procedura sicura; nessuna eliminazione silenziosa. |
| API-T25 | WS riceve evento vecchio/duplicato o perde eventi | Versione più recente preservata, REST recupera stato. |
| API-T26 | Revoca durante sottoscrizione o download | Canale chiuso, nuove URL negate; TTL/proxy e rischio residuo verificati. |
| API-T27 | Push in pausa interna vs intervallo tra turni | Invio ammesso solo nella prima; nessun invio fuori turno, recupero non letti. |
| API-T28 | Due A prendono in carico stessa urgenza chat | Un assegnatario attivo, conflitto leggibile per altro. |
| API-T29 | A assegnatario non disponibile, nessun sostituto | Caso resta aperto non assegnato, nessuna chiusura automatica. |
| API-T30 | File malevolo, tipo falso o scan fallito | Quarantena/rifiuto; nessun download o indicizzazione non valida. |
| API-T31 | Ricerca chat con allegato altro tenant o non partecipante | Nessun risultato, snippet o conteggio rivelatore. |
| API-T32 | Report direzionale richiesto da A anche delegato GDPR | Negato; export operativo non aggira il divieto. |
| API-T33 | Report P4 intenso contemporaneo a urgenza P1 | Capacità urgente protetta e nessun dato perso; misurare SLA. |
| API-T34 | GDPR azione con legal hold e delega revocata | Blocco o esito previsto, audit, no cancellazione illegittima. |
| API-T35 | Routing provider non disponibile, cache scaduta | Nessuna nuova conferma dipendente, altre funzioni disponibili. |
| API-T36 | Ingresso tracker con ID non associato o timestamp vecchio | Rifiuto o ignorato, posizione nuova non sovrascritta; no log coordinate. |
| API-T37 | GPS stantio poi dato valido | Ultimo timestamp e alert, risoluzione automatica del solo alert pertinente. |
| API-T38 | Provider FCM/email risponde accepted senza consegna | Stato invio non confuso con lettura, fallback previsto. |
| API-T39 | Publisher crash dopo invio broker prima del mark | Possibile duplicato, consumer una sola applicazione e recovery. |
| API-T40 | Restore con cancellazione lecita precedente e replay | Dati cancellati non tornano accessibili; riconciliazione e dedup. |
| API-T41 | Export/link job dopo revoca scope | Nuovo accesso negato anche se il risultato esiste. |
| API-T42 | A modifica nota interna e O apre visita | O riceve solo istruzione autorizzata, non nota interna. |

## 16. Tracciabilità delle riconciliazioni e questioni aperte

| Riconciliazione | Contratto che la preserva | Prove principali |
|---|---|---|
| CON-01 | API-011–013: orari distinti, impatti, verifica paziente e approvazione, soglia | API-T14/15 |
| CON-02 | API-011/017/018: handover pendente, comunicazione verificata, revisioni offline | API-T18/20/21 |
| CON-03 | API-008/009/013: disponibilità distinta da conferma, alert e proposte | API-T16/17 |
| CON-04 | API-012: tolleranza continuità ricorrente nel confronto, non deroga | API-T12/13; benchmark continuità HCM-06 |
| CON-05 | API-011/012: urgent search per livelli operativi, costi interni | API-T14/15; test livelli HCM-06 |
| CON-06 | API-006/017/018/023: scadenza, revoca, handshake e purge | API-T04/21/22/26 |
| CON-07 | API-020/024/030: immutabilità ordinaria, cancellazione e conservazione lecite | API-T30/34/40 |

| ID aperto | Oggetto e criterio di chiusura | Dipendenza / impatto |
|---|---|---|
| API-TBD-01 | Schemi Pydantic/OpenAPI esatti, nomi enum, nullability e catalogo codici; diff compatibilità CI. | HCM-07/09; tecnico, non modifica prodotto. |
| API-TBD-02 | Scadenze sessioni/refresh/challenge/link/password temporanea, rotazione e CSRF; test minaccia e concorrenza. | HCM-04 TBD-22; TOTP resta facoltativa salvo decisione esplicita. |
| API-TBD-03 | Ownership account multisede, ultimo D e accesso D alle operazioni A; test minimo privilegio. | HCM-04; coinvolgere titolare solo se richiede ampliamento sostanziale. |
| API-TBD-04 | Accesso archivio chat individuali e deleghe catalogo; policy esplicita prima di ampliare accesso. | HCM-04; default restrittivo provvisorio. |
| API-TBD-05 | Titolo offline, clock, retention ricevute, pendenti da dispositivo revocato, wipe; prove su Android reale. | HCM-04/07; rischio di perdita di dati locali e accesso residuale. |
| API-TBD-06 | Limiti batch, pagine, messaggi, file, retry, quote interne, cursor e timeouts; benchmark. | HCM-10/14, non valori arbitrari. |
| API-TBD-07 | Regola dettagliata handover, prova comunicazione e paziente, confine operatività critica; scenari. | HCM-03/06; preservare controllo A. |
| API-TBD-08 | Contratti Google reali, prezzi, traffico, limiti, licenze e retention; test mock + limitato reale. | HCM-10; budget e trattamento da validare. |
| API-TBD-09 | Traccar candidato, tracker, protocollo, push/poll, frequenza, qualità e configurazione no-history. | HCM-04/10; verifica giuridica obbligatoria prima del GPS reale. |
| API-TBD-10 | FCM TTL, consegne tardive, modalità background e registrazioni per device. | HCM-09/10, prove Android. |
| API-TBD-11 | Provider email/storage/regioni, firma URL e limiti di revoca, gestione scan. | HCM-10, DPA e trasferimenti da verificare. |
| API-TBD-12 | Mapping Excel definitivi e validazione periodi/identità. | HCM-09, dati sintetici e formati reali autorizzati. |
| API-TBD-13 | Metriche report, denominatori, imputazione periodi e tariffe. | HCM-11, non fissare nel contratto API. |
| API-TBD-14 | Regole di retention, legal hold, export, backup e ripristino. | HCM-04/10, validazione giuridica e tecnica. |
| API-TBD-15 | Strategie di compatibilità app minima/aggiornamenti, supporto offline e migrazioni. | HCM-09/10/14; non bloccare impropriamente attività in corso. |

I TBD non sono 15 nuove decisioni aziendali: sono lavorazioni tecniche e rischi da chiudere nei documenti successivi e nei test. Non stabilire costi, durata autorizzazioni, frequenza GPS o obblighi legali senza evidenze. L'eventuale necessità di introdurre 2FA obbligatoria, modificare significativamente il trattamento GPS o ampliare permessi non discende da questa specifica e dovrà essere sottoposta al titolare.

## 17. Validazione documentale, limiti e revisioni

Controlli documentali: corrispondenza degli ID espliciti REQ con HCM-02; univocità degli ID API e test; separazione dei contratti REST da eventi e adapter; presenza dei flussi di conferma, sync, import, ruoli, file, integrazioni e delle sette riconciliazioni. Le tabelle di rotta raggruppano alcuni metodi su path di collezione/dettaglio per compattezza; non sono l'elenco OpenAPI machine-readable definitivo. Non vi sono endpoint realmente implementati né test di esecuzione. Il contratto dei provider è preliminare: non sono state verificate le versioni attuali, quote, licenze o costi dei servizi esterni; non pretendere compatibilità tecnica o conformità privacy dimostrata. HCM-04, HCM-06 e HCM-07 rimangono autorità per i rispettivi vincoli. Risolvere eventuale discordanza nel registro decisioni HCM-12 senza modificare autonomamente i requisiti approvati.

| Versione | Data | Revisione |
|---|---|---|
| 1.0.0-draft | 29/11/2026 | Prima specifica dei contratti applicativi, realtime, offline e adattatori, basata su HCM-01–07. |

**Fine del documento HCM-08.**
