# W-STA-002 — record di M05

## W-STA-002 — piano

Data 2026-12-12, commit di partenza `15455c4` (main dopo PR #116), baseline 1.1. Esito `hcm-plan` (analisi di `domain-architect`): **READY**, nessun TBD bloccante. Prerequisito: DEC-72 su `main` (arriva con la PR #117) prima del merge della PR server.

```yaml
stato: READY
work_key: W-STA-002
requisiti: [REQ-STA-002]
accettazione: [CA-STA-002-01]
riferimenti: [HCM-02:208-213, HCM-02:1839 INT-09, HCM-03:35 BR-ORG-003, HCM-03:370 SC-03-03, HCM-04:421 SV-05, HCM-07:126 operator_site_assignment, HCM-07:182-188 EXCLUDE, HCM-08:110 e 117 API-008 site-assignments, HCM-09:165 UI-RES-02, HCM-09:284 UI-CFG-02, HCM-14:348 TV-STA-002, HCM-15:419, DEC-72, D4 (DoR §4.1), G-M04 report §4 residuo 3 (pagina sedi)]
perimetro_scrittura: ["PR1 server: migrations/versions/0032_trasferimenti.py, trasferimenti.py, identita.py, titolo_offline.py, realtime.py, main.py, operatori.py, account.py, backend/tests/, backend/openapi.json, packages/api-types/, docs/m05/", "PR2 hub: pagina Sedi (UI-CFG-02), sezione sede e trasferimenti di UI-RES-02, richieste in arrivo e in uscita, Vitest e Playwright"]
prove_previste: [TV-STA-002, CA-STA-002-01 (trasferito non disponibile all'origine; interaziendale rifiutato in API e DB), SC-03-03, BR-ORG-003 (sovrapposizione 23P01 -> 409), SV-05 (REST, WS, titolo offline: solo destinazione nel periodo, ritorno senza job), INT-09, L04 sulla 0032 (RLS FORCE, privilegi, cross-tenant, EXCLUDE, downgrade), negativi (permessi, deny, persona non idonea, 412, accettazioni concorrenti, candidati con soli campi ammessi), L12, revisione DEC-26]
tbd_bloccanti: []
rischi: [esposizione tra sedi voluta da DEC-72 (candidati con soli codice, nome, qualifiche), ambito dipendente dal tempo (WS e titoli offline vivi oltre il confine), account_site_scope modificabile dopo il collegamento, rivaluta_ws solo sulla replica locale, titolo offline gia emesso valido offline fino a 24 h (INT-09 revoca al reconnect), impatto su visite confermate solo da M06]
```

### Piano tecnico, PR1 server (DEC-26)

1. **0032, `operator_site_assignment`**: id, tenant_id, operator_id, origin_site_id, destination_site_id, `period tstzrange` semiaperto chiuso e non vuoto, kind `'temporaneo'`, request_id NULL, approved_by/at, ended_early_at/by, cancelled_at/by, version. FK composte verso operator e site (interaziendale impossibile per costruzione). CHECK origin <> destination; trigger: origin = `operator.main_site_id` (niente catene). `EXCLUDE USING gist (tenant_id WITH =, operator_id WITH =, period WITH &&) WHERE (cancelled_at IS NULL)`. Trigger: lower immutabile; upper puo solo scendere e mai sotto `now()`; annullamento solo prima di lower. La sede principale resta `operator.main_site_id` (fallback).
2. **0032, `operator_transfer_request`**: id, tenant_id, destination_site_id, origin_site_id, operator_id NULL, qualification_id NULL (esattamente uno), period, state `in_attesa|accettata|rifiutata|ritirata` ("scaduta" calcolata in lettura), requested_by/at, decided_by/at, assignment_id NULL, version. Nessun testo libero. Entrambe: RLS ENABLE + FORCE, policy unica USING + WITH CHECK, REVOKE ALL poi GRANT a colonne, niente DELETE, downgrade fail closed con righe.
3. **Stati**: accettata solo da chi ha PER-029 sull'origine (per figura sceglie operator_id: attivo, principale = origine, qualifica attiva per tutto il periodo, riuso di `idoneita.py`; per persona, solo quella), crea l'assegnazione nella stessa transazione; rifiutata dall'origine; ritirata dalla destinazione; da stato finale 409 `transizione_non_valida`; scaduta 409 `richiesta_scaduta`; inizio gia passato -> l'assegnazione parte dall'accettazione (audit).
4. **Rotte** sotto `S` con PER-029 (`permessi.consentito`, deny compresi) e 404 uniforme: `GET operators/{id}/site-assignments`; `POST operators/{id}/site-assignments` (diretto, s = origine, PER-029 su entrambe altrimenti 403 senza effetti); `POST operators/{id}/site-assignments/{aid}/end` (If-Match; fine anticipata o annullamento); `POST transfer-requests` (s = destinazione); `GET transfer-requests?direction=in|out&state=`; `POST transfer-requests/{rid}/accept|reject` (s = origine), `/withdraw` (s = destinazione), con If-Match; `GET transfer-candidates?origin_site_id=` (s = destinazione, solo codice, nomi, qualifiche degli attivi).
5. **Concorrenza**: advisory lock per (tenant, sede) sulle due sedi in ordine stabile, FOR UPDATE su richiesta e operatore; 23P01 -> 409 `periodo_sovrapposto`; 23503/23514 -> 409/422.
6. **Sede effettiva** in `operatori.py`: `GET S/operators?service_id=&on=` usa la sede effettiva a `on` (esclude trasferiti fuori, include trasferiti dentro); l'elenco dell'origine mostra l'operatore marcato trasferito; PATCH e qualifiche solo dalla sede principale; la destinazione legge il dettaglio durante un'assegnazione corrente o futura.
7. **Ambito dell'account Operatore (D4)** in `identita.py`: {destinazione} se un'assegnazione non annullata contiene now, altrimenti {main_site_id}; insieme vuoto se main_site_id non e nell'ambito dell'account; niente bump di auth_revision, niente job.
8. **Realtime**: `rivaluta_ws` dopo accept, end e diretto; timer in-process al prossimo confine per le connessioni degli operatori; outbox `trasferimento_*` su origine e destinazione con soli id e versione.
9. **Titolo offline**: sede effettiva a `adesso`; scadenza = min(validita, fine sessione, prossimo confine); revoca al reconnect con motivo `scope`.
10. **Residuo `account.modifica`**: cambio di site_ids di un account con operator_id -> 422 `ambito_gestito_da_operatore` senza effetti, audit della negazione.
11. Audit con soli codici e UUID; OpenAPI e tipi rigenerati; revisione DEC-26.

### PR2 hub (dopo PR1 e #117)

12. Pagina Sedi (UI-CFG-02) su `T/sites`; creazione solo Direzione con tutte le sedi (DEC-64/66).
13. UI-RES-02 «Sede e trasferimenti»: sede principale ed effettiva, periodi, trasferimento diretto, fine anticipata.
14. «Richieste di trasferimento» in arrivo e in uscita: per persona (candidati) o per figura; accetta, rifiuta, ritira; ora locale della sede; prove su 412/409/403.

### Scelte A, B, C (confermate dal titolare il 2026-12-12, DEC-73)

- A. Chiusura anticipata o annullamento: chi gestisce l'origine **o** la destinazione.
- B. Durata massima: nessuna in M05, fine obbligatoria.
- C. Motivo del rifiuto: nessuno.
- Dell'agente: anagrafica e qualifiche solo dalla sede principale; dettaglio in sola lettura per la destinazione; inizio passato portato all'accettazione; niente catene.

## W-STA-002 — evidenze e residui

Parte SERVER (PR 1 di 2), branch `claude/w-sta-002-trasferimenti`, sulle scelte provvisorie A, B e C della DoR (se il titolare ne cambia una, si corregge prima del merge). Il testo di DEC-72 non e nel repository al momento dell'implementazione: si e seguito il piano. Implementazione: IMPLEMENTED lato server; la parte hub (pagina sedi) e **NOT_STARTED** (PR 2, `frontend-mobile` e `hcm-design`). Revisione indipendente DEC-26 di `domain-architect` e CI (`ci-ok`): NOT_RUN.

### Cosa c'e

- Migrazione `0032_trasferimenti`: `operator_site_assignment` (periodo `[)` non vuoto con due estremi; `EXCLUDE USING gist (tenant_id, operator_id, period WITH &&) WHERE cancelled_at IS NULL`; origine = sede principale dell'operatore, niente catene; inizio immutabile, fine solo anticipabile e mai prima di `now()`; annullo solo prima dell'inizio; righe concluse o annullate immutabili; versione incrementata dal trigger) e `operator_transfer_request` (persona XOR figura; stati `in_attesa|accettata|rifiutata|ritirata`, «scaduta» calcolata in lettura; transizioni solo da `in_attesa`; `accettata` richiede un'assegnazione coerente). RLS ENABLE + FORCE con policy unica USING e WITH CHECK su `tenant_id`; FK composte; FK circolari `DEFERRABLE INITIALLY IMMEDIATE`; REVOKE ALL poi GRANT a colonne al solo ruolo runtime; niente DELETE; downgrade fail closed (55000) con righe.
- `trasferimenti.py` (`ServizioTrasferimenti`) e 9 rotte `S`: elenco/creazione diretta/fine anticipata o annullo delle assegnazioni; elenco/creazione/accetta/rifiuta/ritira delle richieste; `transfer-candidates`. PER-029 sulla sede del percorso (e su entrambe le sedi nella creazione diretta); If-Match; 404 uniforme; 409 `periodo_sovrapposto` (23P01); blocco consultivo per (azienda, sede) in ordine stabile piu `FOR UPDATE`; audit `trasferimenti.*` anche per i rifiuti; eventi in outbox `site:<uuid>` su origine e destinazione.
- Ambito efficace dell'account Operatore (D4, SV-05) in `identita.ambito_operatore`: destinazione durante un'assegnazione non annullata, altrimenti sede principale (vuoto se questa non e nell'ambito dell'account); nessun job, nessun incremento di `auth_revision`. `Attore.confine` e il prossimo cambio. Timer WS per (azienda, account) in `main.pianifica_confine`, ripianificato da `rivaluta_ws`.
- Titolo offline (INT-09): ambito efficace all'istante di emissione; scadenza = min(24 h, fine sessione, confine); una concessione per una sede non piu nell'ambito e revocata con motivo `scope` alla riconnessione se non ancora scaduta.
- `operatori.py`: `effective_site_id` e `transfer` (`none|out|in`) nell'elenco; la destinazione legge il dettaglio in sola lettura (niente eventi ne account); scritture solo dalla sede principale. `account.modifica` rifiuta con 422 `ambito_gestito_da_operatore` il cambio d'ambito di un account collegato a un operatore.
- Contratto `backend/openapi.json` e `packages/api-types/schema.d.ts` rigenerati con gli script del repo.

### Prove (ambiente locale: PostgreSQL 16 usa e getta su porta 5455, ruoli non superutente e senza BYPASSRLS, dipendenze dal lockfile con Python 3.12)

| Prova | Esito |
|---|---|
| `ruff check backend`, `ruff format --check backend` | PASS |
| `mypy` (206 file) | PASS |
| `python -m hcm_backend.openapi --check openapi.json` | PASS (invariato dopo le correzioni DEC-26: `npm run genera-tipi` non necessario) |
| `npm run genera-tipi` | PASS (schema.d.ts rigenerato) |
| `tests/test_migrazione_0032.py` (L04: schema, RLS FORCE e policy, privilegi a colonne, cross-tenant col ruolo applicativo, FK interaziendali, EXCLUDE, origine = principale, trigger di fine e annullo, transizioni delle richieste, niente DELETE/TRUNCATE, downgrade e nuovo upgrade) | PASS (11 prove, dopo le correzioni DEC-26: inizio passato, indice unico della richiesta) |
| `tests/test_trasferimenti_api.py` (TV-STA-002, CA-STA-002-01, SC-03-03 con ritorno senza job, SV-05 REST e WS con timer, INT-09 titolo offline con due dispositivi, negativi, PER-029 su entrambe le sedi, concorrenza accetta/accetta, accetta/rifiuta, richieste e creazioni sovrapposte, L12) | PASS (26 prove, dopo le correzioni DEC-26: ambito fail closed, qualifiche attive dei candidati, operatore non attivo 404, qualifica disattivata all'accettazione, corsa 409, `_mappa`, `inizio_da_adesso`) |
| `tests/test_isolamento_inventario.py`, `tests/test_sede_architettura.py`, `tests/test_tenant_ast.py`, `tests/test_openapi.py`, `tests/test_operatori_api.py` | PASS (nella suite completa) |
| Suite completa del backend | PASS (1761 passed, 20 skipped senza broker; dopo le correzioni DEC-26) |
| Prove con broker RabbitMQ (`HCM_BROKER_URL`) | NOT_RUN (20 SKIPPED: nessun broker locale; fa fede la CI) |
| `scripts/check_baseline.sh`, `tests/harness` | PASS (118 passed) |
| Revisione DEC-26 di `domain-architect` | Eseguita: correzioni applicate (sezione sopra); riesame NOT_RUN |
| CI (`ci-ok`) | NOT_RUN |

Cambi ai test esistenti (nessuno indebolito): versione di testa 0031 -> 0032 negli asserti delle prove di migrazione; elenco `ATTESE` dell'inventario di isolamento e elenco esatto delle rotte `S`; `operatori_ambiente.svuota_operatori_di_prova` svuota anche le due nuove tabelle (vincoli differiti). Nei due file di test nuovi `# ruff: noqa: E501` (e S608 in 0032) a livello di file, come altri test del repo.

### Scelte da far rivedere

1. Creazione diretta e accettazione: un inizio nel passato e portato a `adesso`.
2. L'elenco semplice mantiene l'operatore trasferito alla sede di origine con `transfer: out`; con `service_id` l'origine lo esclude. Per `on` diverso da oggi l'istante e l'inizio del giorno locale della sede del percorso.
3. Il dettaglio della destinazione e senza eventi e senza `account_id`.
4. Candidati: operatori attivi della sede di origine, solo i campi DEC-72; la lettura e registrata come `consentito`.
5. Destinazione di un'altra azienda o fuori ambito nella creazione diretta: 403 uniforme (non 404).
6. Richiesta per persona con `operator_id` nel corpo dell'accettazione: 422; operatore non idoneo, inesistente o di altra sede: stesso 422 `operatore_non_idoneo`.
7. Nella concorrenza chi perde l'accettazione riceve 412 (versione) o 409.
8. Annullo se `adesso <= inizio`, altrimenti fine anticipata.
9. `account.modifica` non cambia l'ambito di un account collegato a un operatore (422): l'ambito e gestito dai trasferimenti.

### Correzioni della revisione DEC-26 (applicate)

Revisione indipendente della parte server (commit 921ac34); la 0032 non e su `main` e quindi e modificata in place.

1. (medio) Ramo fail closed di `identita.ambito_operatore` provato: con la sede principale non piu nell'ambito dell'account (revoca di `account_site_scope` come proprietario) `GET /me` ha ambito vuoto prima, durante e dopo l'assegnazione, l'handshake non emette titoli e il titolo esistente e revocato con motivo `scope`.
2. (medio) Trigger `operator_site_assignment_invarianti`, ramo INSERT: 23514 se `lower(period) < now() - interval '5 minutes'` (tolleranza breve per lo scarto di orologio fra applicazione e DB; vale anche per il proprietario). Gli helper `IN_CORSO` dei test inseriscono con inizio `now()` e provano lo stato «in corso» in una transazione successiva (nessuna prova indebolita); negativi con inizio 6 minuti, 1 ora e 3 giorni fa, positivo a 1 minuto fa.
3. (basso) Indice unico parziale `operator_site_assignment_richiesta_key (tenant_id, request_id) WHERE request_id IS NOT NULL`: una richiesta genera al piu un'assegnazione (prova con 23505 e controllo della definizione).
4. (basso) `crea_richiesta` per persona: operatore non attivo = stessa risposta di inesistente e di altra sede (404 uniforme, motivo interno `operatore_non_disponibile`; il codice HTTP e `risorsa_non_disponibile`), corpi identici, nessun effetto.
5. (basso) Candidati e filtro `qualification_id`: solo qualifiche ATTIVE al giorno locale della sede di destinazione (`valid_from <= oggi < valid_to`, catalogo attivo, come `idoneita.qualifiche_attive`); prove con associazione futura, scaduta e qualifica disattivata.
6. (basso) Accettazione per figura: ricontrollo della qualifica di catalogo (422 `qualifica_non_disponibile`, senza effetti), con prova e positivo dopo la riattivazione.
7. (basso) Trasferimento diretto con inizio passato: motivo di audit distinto `inizio_da_adesso` (l'accettazione resta `inizio_dall_accettazione`).
8. (basso) Commento del test TV-STA-002 corretto (lo storico lo legge l'origine) e prova esplicita del 404 della destinazione dopo la fine.
9. (basso) Corsa «`adesso <= inizio` ma `now()` del DB oltre la tolleranza»: il 23514 del trigger diventa 409 (`transizione_non_valida`, motivo interno `stato_cambiato`), mai 500; prova end to end con orologio finto portato a 10 minuti prima del `now()` reale e prova di unita su `_mappa`.
10. Residuo confermato (nessun codice): timer e `rivaluta_ws` valgono solo per la replica che tiene la connessione (vedi Residui).

### Residui

- Hub: pagina sedi e trasferimenti (PR 2).
- `rivaluta_ws` e il timer valgono solo per la replica che tiene la connessione.
- Un Operatore puo sottoscrivere solo scope `account:` (la grammatica vieta `site:`): finche M06 non introduce scope per sede, la rivalutazione non ha effetto visibile sui canali.
- Un titolo offline gia emesso resta valido offline fino a 24 h (limitato al confine solo se emesso dopo).
- Impatto sulle visite confermate: M06.
- `sedi.py` (`_SEDI`, `blocco_legale`) legge ancora direttamente `account_site_scope`.
- Nei test l'orologio finto (2030) e il `now()` del database (data reale) differiscono: le regole dei trigger su `now()` sono provate con istanti coerenti col database; la fine anticipata usa `GREATEST(adesso, now())`.
- Prove con broker: NOT_RUN in locale.

## Parte HUB (PR 2 di 2)

Branch `claude/w-sta-002-hub` (da `claude/w-sta-002-trasferimenti`, PR #118 non ancora unita: contratto e tipi vengono da li). Piano punti 12-14, scelte A, B, C = DEC-73. Nessuna modifica a backend, contratto, tipi, CI, baseline. Nessuna nuova libreria npm. Implementazione: **IMPLEMENTED** (hub); revisione del codice (revisori di `hcm-verify`) e CI (`ci-ok`): NOT_RUN.

### Cosa c'e

- **Pagina Sedi (UI-CFG-02)** `frontend/src/pagine/Sedi.tsx`, `frontend/src/sedi/api.ts`, voce di menu «Sedi» per Direzione e Amministrativo. Elenco da `GET T/sites`; creazione (`POST T/sites`) offerta solo alla Direzione; modifica di nome, fuso e indirizzo (`GET`/`PATCH S` con If-Match della versione letta; solo i campi cambiati; indirizzo svuotato = `null`); il cambio di fuso chiede una conferma che spiega l'effetto. Il codice non si cambia. Il server e autoritativo: 403 porta la pagina in sola lettura, 409 `codice_sede_esistente`, 412 ricarica, 404 uniforme. Dopo ogni esito positivo l'hub rilegge l'elenco delle sedi (anche la sede attiva se e cambiata).
- **UI-RES-02 «Sede e trasferimenti»** `frontend/src/trasferimenti/SedeTrasferimenti.tsx` nel dettaglio operatore: sede principale, sede di oggi (`effective_site_id`) e situazione (`transfer`: nessuno, in uscita, ricevuto); elenco dei periodi (`GET .../site-assignments`) con stato programmato, in corso, concluso, chiuso in anticipo, annullato; trasferimento diretto con anteprima e conferma (403 spiegato: serve gestire entrambe le sedi e si rimanda alla richiesta); fine anticipata o annullamento (`.../end`, If-Match = versione dell'assegnazione, conferma prima). Visto dalla sede di destinazione (`main_site_id` diverso dalla sede attiva) il dettaglio e **in sola lettura**: codice, nome e qualifiche, niente moduli, account, cronologia o trasferimento diretto; si puo solo chiudere o annullare (DEC-73 A). Nell'elenco gli operatori in uscita o ricevuti portano una nota.
- **«Richieste di trasferimento»** `Richieste.tsx` e `NuovaRichiesta.tsx` (scheda nella pagina Operatori): in arrivo (la sede e l'origine) e in uscita (la sede e la destinazione), filtro di stato (predefinito «In attesa»); «scaduta» come la manda il server. Accetta (per figura si sceglie la persona fra gli operatori attivi della sede con la qualifica; il server ricontrolla), rifiuta (nessun motivo, DEC-73 C), ritira; conferma prima, If-Match della versione letta, esito solo dopo la risposta, 404/409/412 ricaricano l'elenco lasciando il messaggio. Creazione per persona (candidati da `transfer-candidates?origin_site_id=`: solo codice, nome e qualifiche) o per figura (qualifica attiva), con anteprima e conferma. Nomi delle persone: in arrivo dagli operatori della sede, in uscita dai candidati dell'origine; se non risolvibili il testo dice «nome non disponibile».
- **Ora locale** `trasferimenti/ora.ts`: i periodi si scrivono nell'ora della sede attiva (campi `datetime-local`) e partono con l'offset del suo fuso (es. `2026-12-20T08:00:00+01:00`); un'ora inesistente (salto dell'ora legale) si rifiuta, un'ora che si ripete vale la prima volta. Orari mostrati nello stesso fuso, con l'indicazione «ora di Sede ...».
- **Risposte superate**: ogni caricamento ha un `AbortController` e il controllo `signal.aborted` (elenco richieste, periodi, candidati, operatori, sedi); la paginazione usa un contatore di generazione; al cambio sede la pagina si smonta (key). Nessun dato in `localStorage`/`sessionStorage` (provato nei test unitari e in Playwright). Nessuna password o credenziale tocca questa parte.
- Ritocchi a codice esistente: `operatori/api.ts` esporta `prova` e `ifMatch`; `ContestoOperatori` ha `sedi`, `sediStato` e `fallimento` accetta un `spiega` opzionale; `hub.css` estende la regola dei campi orario a `datetime-local`; il server finto degli operatori risponde anche a `GET T/sites` e a `site-assignments` (vuoto).

### Prove (ambiente locale, da `frontend/`)

| Prova | Esito |
|---|---|
| `npm run verifica-tipi` | PASS |
| `npm test` (Vitest, 255 prove; nuove: `trasferimenti.test.tsx` 28, `sedi.test.tsx` 8; stati vuoto, caricamento ed errore; 403/404/409/412/422; sola lettura dalla destinazione; ora locale con inverno, estate, mezz'ora e ora inesistente; risposte superate con mutazione di controllo) | PASS (255 passed); in cicli ripetuti 1 prova su 255 fallisce ogni tanto per tempi sotto carico anche in file non toccati (vedi Residui) |
| `npm run build` | PASS |
| Playwright (Chromium, `HCM_CHROMIUM`, `--trace off`): 2 percorsi nuovi (accettazione per figura con scelta della persona, nuova richiesta per persona con offset +01:00, ritiro; creazione sede con menu da tastiera) + 10 esistenti | PASS (12 passed) |
| Revisione del codice con i revisori di `hcm-verify`; CI (`ci-ok`) | NOT_RUN |

### Scelte dell'agente (da confermare in revisione)

1. Richieste e trasferimenti stanno dentro la pagina Operatori (due schede «Elenco operatori» e «Richieste di trasferimento»), non in una voce di menu propria: lo stesso permesso PER-029 e lo stesso 403 che chiude la pagina.
2. La pagina Sedi si offre ad Amministrativo oltre che alla Direzione (modifica con delega); la creazione solo alla Direzione. Il server decide; 403 = sola lettura.
3. Il fuso della sede si scrive come nome IANA in un campo di testo (con aiuto), validato dal server (422).
4. Un operatore non attivo non offre il trasferimento diretto (il server darebbe 422 `operatore_non_idoneo`).
5. Una richiesta accettata si mostra in elenco con il nuovo stato (non sparisce) finche non si cambia filtro.

### Checklist hcm-design §7

- [x] Nessun elemento della lista §2: testi in italiano senza marketing, nessuna emoji, niente card o statistiche, niente placeholder al posto delle label, pulsanti con verbo e oggetto («Conferma il trasferimento», «Invia la richiesta»).
- [x] Solo valori dai token: nessun colore o misura inline; classi esistenti (`modulo`, `conferma`, `filtri`, `azioni`, `messaggio`); unico ritocco al CSS: `input[type="datetime-local"]` condivide la regola dei campi orario.
- [ ] Contrasto AA: **NOT_RUN** (nessuno strumento; si riusano i token e le classi gia in uso).
- [x] Web, tastiera: moduli nativi, label su ogni campo, focus spostato sul titolo o sul pannello di conferma (provato in Playwright, voce «Sedi» raggiunta da tastiera); percorso Tab completo di tutte le nuove schermate: NOT_RUN.
- [ ] Android: non applicabile (solo hub).
- [x] Stati vuoto, caricamento, errore e rete progettati e provati (vedi prove); stato offline dell'app: non applicabile all'hub.
- [x] Nessun dato non autorizzato: dell'altra sede si vedono solo codice, nome e qualifiche dei candidati; messaggi d'errore senza nomi o valori inviati.

### Residui

- Sotto carico la suite Vitest ha mostrato fallimenti sporadici (1 prova su 255, in file diversi, anche `sessioniDispositivi` e `operatori` gia esistenti; con il codice di partenza 2 volte su 10 in una serie): sono timeout di `findBy*` a 1 s, non regressioni della funzione; da valutare se alzare il timeout di default.
- I nomi nelle richieste accettate per figura non sono nella risposta del server (solo l'id dell'assegnazione): in elenco si vede la figura, non la persona scelta.
- Nomi nelle richieste in uscita: solo per candidati ancora attivi.
- Elenco operatori: una pagina fino a 10 da 50 per i nomi e la scelta della persona (tetto: oltre 500 operatori attivi non tutti sono selezionabili).
- Nessun aggiornamento in tempo reale dell'elenco richieste (si rilegge su azione o cambio filtro).
- Contrasto AA, percorso Tab completo, audit WCAG (UX-TBD-12): NOT_RUN. Revisione del codice e CI: NOT_RUN.

### Revisione del codice della parte hub (`code-reviewer`, 2026-12-12)

Esito: nessun bloccante; tre rilievi, corretti.
1. (medio) «Mostra altre richieste» restava bloccato su «Caricamento…» se si cambiava filtro durante la seconda pagina: l'effetto dell'elenco azzera lo stato; prova nuova (rossa senza la correzione).
2. (basso) Il 404 `sede_non_disponibile` sui periodi veniva letto come «trasferimento finito»: ora passa alla gestione comune (sede non valida).
3. (basso) Focus perso quando il pulsante diventa il pannello di conferma: il pulsante di conferma riceve il focus (chiusura/annullamento, trasferimento diretto, nuova richiesta).
Nota lasciata al titolare: in Sedi un solo 403 mette tutta la pagina in sola lettura (scelta dichiarata).
Prove dopo le correzioni: `tsc` PASS, `npm test` PASS (256). In CI l'attesa delle query asincrone e stata portata a 5 s (`test/unit/impostazioni.ts`, PR #118) per le prove instabili sui runner carichi.

