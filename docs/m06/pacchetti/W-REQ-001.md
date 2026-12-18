# W-REQ-001 — record di M06 (ondata 1, backend; include W-REQ-007 e W-HUB-029)

Data 2026-12-18, sopra `f5abce5` (DoR M06), baseline 1.1 integra. Esito `hcm-plan`: **READY** (DoR M06 §5; DEC-87…90). Questo file copre i tre pacchetti dell'ondata 1 per la parte **backend e dati**; la PR di governance del job CI (D20/DEC-87) restano fuori da questo record. Schede brevi di W-REQ-007 e W-HUB-029 in fondo.

## W-REQ-001 — piano

```yaml
stato: READY
work_key: W-REQ-001 (+ W-REQ-007, W-HUB-029, helper della versione di testa, colonna di origine delle occupazioni)
requisiti: [REQ-REQ-001, REQ-REQ-007, REQ-HUB-029]
accettazione: [CA-REQ-001-01, CA-REQ-007-01, CA-HUB-029-01]
riferimenti: [HCM-07:97-116 §6 DAT-009, HCM-08 API-010, HCM-04 PER-021, HCM-14 TV-REQ-001/GX-REQ-001/TV-REQ-007/GX-REQ-007/TV-HUB-029/GX-HUB-029, DoR M06 §1.2 punti 1-4 e 12, DEC-88, DEC-89, DEC-90]
perimetro_scrittura: [backend/src/hcm_backend/migrations/versions/0044_pazienti.py, backend/src/hcm_backend/migrations/versions/0045_occupazioni_origine.py, backend/src/hcm_backend/pazienti.py, backend/src/hcm_backend/main.py, backend/src/hcm_backend/storico.py, backend/src/hcm_backend/conservazione.py, backend/src/hcm_backend/blocco_legale.py, backend/src/hcm_backend/osservabilita.py, backend/openapi.json, backend/tests/, docs/m06/]
tbd_bloccanti: []
rischi: ["accesso al paziente da un'altra sede o azienda", "enumerazione tramite ricerca", "dati clinici nelle note libere", "dati personali nei log", "storico del domicilio riscritto", "nome vietato dal controllo di prodotto unico"]
```

Scelte tecniche (decide l'agente, DoR §1.2):

1. **Versione di testa** (punto 12): `backend/tests/versione_testa.py` (`VERSIONE_TESTA`) sostituisce `"0043"` in 35 file di test; ogni prova continua ad asserire un valore esatto. `test_versione_testa.py` confronta la costante con la testa reale dello script Alembic, quindi una costante dimenticata fa fallire un test (non passa in silenzio).
2. **0044_pazienti**: `patient`, `patient_site_access`, `patient_address`, `patient_event`. RLS ENABLE+FORCE con una policy USING e WITH CHECK, FK composte `(tenant_id, …)`, privilegi a colonne senza DELETE, REVOKE a manutenzione, conservazione e piattaforma, downgrade fail closed. Nessuno stato, codice fiscale, data di nascita o email (DEC-90, REQ-HUB-029). Nomi controllati con `vietati()`: `coordinates point` (est/nord), `geocode_quality`, nessun latitude/longitude/plan/flag.
3. **0045_occupazioni_origine**: `source_schedule_revision_id` nullable, `GRANT INSERT`, funzione di trigger sostituita partendo dalla definizione installata (una sola riga in più, verificata). Nessuna FK (ondata 3). Downgrade rifiuta se esiste un'origine valorizzata.
4. **Elenchi chiusi estesi nella 0044** (per espansione, nessuna riga toccata): `operational_history_event.aggregate_type` + `paziente`; `retention_rule_revision.category` e `legal_hold.category` + `paziente`. Il downgrade rifiuta se esistono righe `paziente` in queste tabelle.
5. **Rotte** `S/patients` (GET, POST), `S/patients/{id}` (GET, PATCH con If-Match: 412 versione diversa, 428 assente), `S/patients/{id}/addresses` (GET), `S/addresses/geocode` (POST, finta). PER-021 sulla sede; l'Operatore riceve 403 dalla guardia di sede prima di leggere qualunque riga. Paziente di altra sede o azienda, o con accesso revocato: 404 uniforme `paziente_non_disponibile`.
6. **Visibilità** (DEC-89): filtro applicativo con `patient_site_access` (accesso attivo = `revoked_at IS NULL`), RLS per azienda. La ricerca `q` (ogni parola in nome, cognome o telefono; jolly neutralizzati; al massimo 5 parole) lavora solo nella sede corrente. Cursore = id dell'ultimo paziente (nessun dato personale nel cursore; un cursore non visibile dà pagina vuota).
7. **Omonimi**: `homonym_ids` (stesso nome e cognome, senza distinzione di maiuscole, visibili nella stessa sede, al massimo 20) è un avviso nella risposta; mai unione né UNIQUE.
8. **Domicilio versionato**: un domicilio diverso dal corrente chiude il corrente (`superseded_at`, istante del DB) e ne inserisce uno nuovo; la riga storica non si riscrive (trigger anche per il proprietario). Un domicilio identico non scrive nulla. Anche con il solo domicilio nuovo la versione del paziente avanza. Coordinate `{east, north}` con qualità dichiarata (`manuale` se inserite a mano).
9. **Geocodifica finta** (DEC-88): tre candidati sintetici deterministici (qualità alta, media, bassa) da `sha256` dell'indirizzo, in una zona artificiale (est 100-101, nord 10-11), `provider: "finto"`, `synthetic: true`, nessuna rete né scrittura.
10. **Log di accesso e query string**: il middleware registra la rotta modello (`api.richiesta`) e uvicorn gira con `--no-access-log`: la query string **non** è nel log applicativo, quindi la ricerca resta `GET`. Provato in `test_pazienti_api.py` (con controllo positivo che il log di accesso esiste). Residuo di infrastruttura: un proxy davanti all'app non deve registrare i parametri delle rotte `patients` (HCM-10).
11. **Eventi**: `patient_event` (sola aggiunta) e storico operativo (`storico.registra`, `aggregate_type = paziente`, eventi `paziente.creato`, `paziente.anagrafica_modificata`, `paziente.domicilio_registrato`, `before_after` vuoto) nella stessa transazione, solo codici e UUID. Audit con codici fissi (`pazienti.*`).
12. **Conservazione**: `paziente` aggiunta a `conservazione.Categoria`. Senza regola si conserva. L'esecutore per i pazienti non esiste ancora (cancellazione dei pazienti con visite: ondata 7): `_esegui_lotto` non tocca nulla per questa categoria, **nemmeno con una regola finta scaduta**, e il ruolo di conservazione non ha privilegi sulle tabelle `patient*`. `blocco_legale` risolve le sedi di un blocco `paziente` da `patient_site_access`.
13. **Log** (punto 4): `CHIAVI_VIETATE` estesa con first_name, last_name, phone, street, civic, city, postal_code, contact_name, contact_phone, access_notes, intercom, floor, parking, coordinates, geocode_quality, address, q, query, search, east, north.

## W-REQ-001 — evidenze e residui

Locale, PostgreSQL 16 su `localhost:5433`, ruoli reali non proprietari e senza BYPASSRLS (fixture di `conftest.py`). Esiti reali (comandi ed esiti completi nel messaggio di consegna):

- `tests/test_migrazione_0044.py`: 9 PASS (schema senza dati vietati, RLS+FORCE con USING e WITH CHECK, privilegi per colonna, isolamento fra aziende col ruolo applicativo, versione dal trigger, un solo accesso attivo e sola revoca, un solo domicilio corrente e storico mai riscritto, coordinate coerenti e note ≤ 500, registro di sola aggiunta, elenchi chiusi estesi, downgrade fail closed e su/giù/su).
- `tests/test_migrazione_0045.py`: 5 PASS (colonna nullable senza FK, INSERT sì e UPDATE no, origine immutabile anche alla disattivazione con controllo positivo, esclusione invariata, downgrade fail closed e funzione ripristinata).
- `tests/test_pazienti_api.py`: 13 PASS (TV-REQ-001, GX-REQ-001, TV-REQ-007, GX-REQ-007 senza la parte dell'operatore assegnato, TV-HUB-029, GX-HUB-029, INT-16 con 2 aziende × 2 sedi: D, A, A con deny, O negato, 404 uniforme; L12 su log, audit, eventi, storico, outbox ed errori).
- `tests/test_log_dati_paziente.py` (L12, senza DB), `tests/test_versione_testa.py`, inventario di isolamento aggiornato (4 tabelle), elenco esatto delle rotte di sede aggiornato (2 posti), `test_tenant_ast`, `test_prodotto_unico`.
- Suite backend completa in locale: 2027 PASS, 20 SKIPPED (tutti `HCM_BROKER_URL` assente = NOT_RUN: broker non disponibile in locale), 0 FAIL, più `test_pazienti_api.py` eseguito a parte (15 PASS dopo la revisione). In CI il file è raccolto da una delle due parti di DEC-87 (ripartizione per file su `tests/test_*.py`). `ruff check`, `ruff format --check`, `mypy` e `openapi --check`: OK. gitleaks non installato in locale: NOT_RUN.
- Modifiche a test esistenti, tutte per adeguarsi allo schema nuovo e senza indebolirli: `test_migrazione_0041` (l'insieme esatto dei privilegi di INSERT ora include la colonna della 0045), `test_conservazione_decidi` (l'elenco delle categorie = 0021 più `paziente`; la parte sul CHECK reale è in `test_migrazione_0044`). Nessun test negativo o RLS esistente toccato.

Residui:

- **Operatore assegnato** di GX-REQ-007 e CA-REQ-007-01 («l'operatore assegnato consulta le istruzioni»): `GET M/visits/{id}` e la visita arrivano con l'ondata 3; qui è provato solo che l'Operatore non legge l'anagrafica (403 prima di ogni lettura).
- **Export** di GX-REQ-001 («cercare ed esportare»): non esiste una rotta di export dei pazienti in M06 ondata 1; è provata la ricerca. Da decidere se l'export dei pazienti entra in M06 o con la privacy (M10).
- **Idempotency-Key**: non richiesta per la creazione del paziente (HUB-025 vale per richieste e conferma, ondata 2); l'omonimo è un avviso, non una deduplica.
- **Esecutore di conservazione dei pazienti** e cancellazione dei pazienti con visite: ondata 7 (W-HUB-029 completo). Valori delle regole: TBD-13.
- **Lettura audit**: come per i veicoli, l'audit registra le scritture e le negazioni; le letture consentite dell'anagrafica non generano evento. Se il titolare vuole la traccia delle consultazioni dei pazienti, è una scelta da registrare.
- Valori provvisori: note d'accesso 500 caratteri (DEC-90), omonimi al massimo 20, ricerca al massimo 5 parole, pagina 100.
- Revisione indipendente DEC-26 (`domain-architect`, 2026-12-18): 0 bloccanti, 2 maggiori, 6 minori. Corretti: cursore di ricerca limitato alla sede corrente (prima un UUID di un'altra sede dava la sua posizione alfabetica), prova di concorrenza su due domicili in parallelo (primo e sostituzione: 200 e 412, un solo corrente), prova dell'omonimo di un'altra sede assente dall'avviso, asserzione sempre vera tolta. Verificato: le chiavi generiche aggiunte ai log vietati (`q`, `query`, `search`, `floor`, `address`, `east`, `north`) non sono usate da altri log. Dichiarati: DELETE e TRUNCATE di `patient_address` e `patient_site_access` non bloccati da trigger (solo privilegi del runtime) perché la cancellazione lecita arriva con l'esecutore di conservazione dell'ondata 7, che deciderà la barriera; `source_schedule_revision_id` senza FK fino all'ondata 3 (nessun codice la scrive); audit delle letture consentite da decidere (sopra). Pagina Pazienti dell'hub, Vitest e Playwright: `frontend-mobile`. OpenAPI: `backend/openapi.json` rigenerato, `--check` invariato.
- Stato: implementazione **IMPLEMENTED** (backend); verifica **NOT_RUN** finché la CI della PR non è verde.

## W-REQ-001 — hub: pagina Pazienti (UI-REQ-01)

Data 2026-12-18, `frontend-mobile`. Contratto: `backend/openapi.json` (tipi rigenerati in `packages/api-types/schema.d.ts` con `npm run genera-tipi`, nessuna rotta o semantica cambiata).

- **Codice**: `frontend/src/pagine/Pazienti.tsx` e `frontend/src/pazienti/` (`api.ts`, `contesto.ts`, `testi.ts`, `Elenco.tsx`, `Nuovo.tsx`, `Dettaglio.tsx`, `Domicilio.tsx`); voce «Pazienti» in `App.tsx` (Direzione e Amministrativo; nascosta dopo un 403; l'Operatore non la vede e il server risponde 403).
- **Funzioni**: elenco della sede con ricerca per parole (max 5, nome, cognome, telefono) e cursore `next_cursor`; creazione con nome, cognome, telefono e domicilio facoltativo (nessun campo clinico, codice fiscale, data di nascita o email, DEC-90); avviso omonimi non bloccante dal campo `homonym_ids` (mai fusione); dettaglio con anagrafica e domicilio modificabili con `If-Match` (412 e 428: «qualcuno ha modificato il paziente: ricarica», i dati si ricaricano); note d'accesso con avviso «niente dati clinici» e limite 500; geocodifica FINTA (candidati dichiarati «stima di prova», scelta di uno, oppure coordinate a mano con qualità «manuale»); storico del domicilio in sola lettura dalla versione più recente; 404 «paziente non trovato»; nessuno stato attivo/inattivo né archivio (W-HUB-029).
- **Privacy**: la ricerca vive nello stato del componente e va al server solo nella richiesta GET; nessun nome in URL della pagina, `console`, `localStorage`, `sessionStorage`; messaggi di errore senza dati del paziente. Provato in Vitest e Playwright.
- **Prove** (esiti reali): `npx tsc --noEmit -p .` OK; `npx vitest run` 313 PASS, 1 skipped (progetto di integrazione, richiede il backend vivo = NOT_RUN), eseguito tre volte senza instabilità; 19 prove nuove in `test/unit/pazienti.test.tsx` con `servitorePazienti.ts`; `npm run build` OK; Playwright locale (`HCM_CHROMIUM=/opt/pw-browsers/chromium`, `--trace off`) 13 PASS, di cui 1 nuovo (`pazienti: …`), con API simulata. Lint: nessuno script nel package (NOT_RUN). Le funzioni native Android non rientrano.
- **Checklist `hcm-design` §7**: lista §2 nessun elemento (solo classi esistenti, testi italiani, niente emoji); token: nessun colore o misura nuovi, solo classi di `hub.css`; contrasto AA: stesse classi dei messaggi esistenti, nessuna verifica nuova (NOT_RUN, audit UX-TBD-12); tastiera: etichette su ogni campo, focus sul titolo all'apertura di creazione e dettaglio, errori collegati con `aria-describedby` e `aria-invalid` (focus visibile ereditato, nessuna prova manuale: NOT_RUN); Android non applicabile; stati vuoto, caricamento, errore, rete provati in Vitest; nessun dato non autorizzato in conteggi o errori.
- **Limiti noti**: nessuna Idempotency-Key (non richiesta dal contratto); l'avviso degli omonimi non elenca gli altri pazienti (il contratto dà solo gli id e mostrare nomi altrui è fuori da UI-REQ-01); la ricerca parte con «Cerca», non a ogni tasto; dopo un 412 le modifiche non salvate si perdono (come per i veicoli); il campo «qualità» resta modificabile a mano dopo una stima; l'export dei pazienti non esiste (vedi residui sopra).
- Stato: hub **IMPLEMENTED**; verifica **NOT_RUN** finché la CI della PR non è verde.

## W-REQ-007 — scheda

Domicilio e accesso (REQ-REQ-007, CA-REQ-007-01, TV-REQ-007, GX-REQ-007). Implementato in `0044_pazienti` (`patient_address`) e `pazienti.py` (versione del domicilio, storico, geocodifica finta). Evidenze e residui: sezione di W-REQ-001. Stato: IMPLEMENTED (backend, senza la parte dell'operatore assegnato) / NOT_RUN.

## W-HUB-029 — scheda

Nessun archivio pazienti attivi/inattivi (REQ-HUB-029, CA-HUB-029-01, TV-HUB-029, GX-HUB-029). Nessuno stato sul paziente nello schema, nelle risposte e nel contratto; categoria di conservazione `paziente` senza regole (si conserva). Evidenze e residui: sezione di W-REQ-001; la cancellazione dei pazienti con visite è dell'ondata 7. Stato: IMPLEMENTED (backend) / NOT_RUN.

### Hub — revisione (code-reviewer, 2026-12-18)

2 rilievi alti, 3 medi, 4 bassi. Corretti: dopo un salvataggio la versione viene subito dalla risposta del server e i pulsanti restano disattivati fino alla rilettura dello storico (prima un secondo salvataggio poteva partire con la versione vecchia e ricevere 412); salvare un modulo non cancella più le modifiche non salvate dell'altro; errori separati per anagrafica e domicilio; messaggio del 412 chiarito e 428 senza ricarica; errori di qualità e note collegati al campo (`aria-describedby`, `aria-invalid`); 403 su «Mostra altri pazienti» tratta la voce come negata; tolta un'asserzione sempre vera; nuovo test anagrafica → domicilio con lo storico tenuto in attesa. Dichiarato: la geocodifica di prova non si annulla se si esce dalla scheda durante la ricerca (rischio basso, una sola ricerca alla volta). Vitest 314 PASS (1 file di integrazione SKIPPED = NOT_RUN), Playwright 13 PASS, `tsc` e build OK.
