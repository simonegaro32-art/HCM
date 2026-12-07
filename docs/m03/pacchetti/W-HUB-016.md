# W-HUB-016 — record di M03

Record del pacchetto, spostato senza modifiche da `docs/m03/README.md` il 2026-12-07. Indice di M03: [README.md](../README.md).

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
