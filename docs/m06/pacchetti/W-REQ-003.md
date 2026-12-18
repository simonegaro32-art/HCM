# W-REQ-003 — record di M06 (ondata 2, backend; include W-REQ-006, W-REQ-008, W-REQ-004, W-REQ-002, W-HUB-033, W-HUB-025, W-HUB-026)

Data 2026-12-18, sopra `14f9654` (DoR M06 §6, DEC-91…93), baseline 1.1 integra. Esito `hcm-plan`: **READY** (DoR M06 §6). Questo file copre gli otto pacchetti dell'ondata 2 per la parte **server e dati** (`backend-data`); la pagina Richieste dell'hub (UI-REQ-02/03/04, §6 punto 4) e la revisione indipendente DEC-26 restano fuori da questo record.

## W-REQ-003 — piano

```yaml
stato: READY
work_key: W-REQ-003 (+ W-REQ-006, W-REQ-008, W-REQ-004, W-REQ-002, W-HUB-033, W-HUB-025, W-HUB-026)
requisiti: [REQ-REQ-002, REQ-REQ-003, REQ-REQ-004, REQ-REQ-006, REQ-REQ-008, REQ-HUB-025, REQ-HUB-026, REQ-HUB-033]
accettazione: [CA-REQ-002-01, CA-REQ-003-01, CA-REQ-004-01, CA-REQ-006-01, CA-REQ-008-01, CA-HUB-025-01, CA-HUB-026-01, CA-HUB-033-01]
riferimenti: [HCM-07:106-112 e 116, HCM-08 API-011, HCM-04 PER-021/PER-022, HCM-14 TV/GX-REQ-002/003/004/006/008 e TV/GX-HUB-025/026/033, DoR M06 §1.2 punti 1, 4, 5, 7, 8 e §6, DEC-89, DEC-91, DEC-92, DEC-93]
perimetro_scrittura: [backend/src/hcm_backend/migrations/versions/0046_richieste.py, backend/src/hcm_backend/ricorrenze.py, backend/src/hcm_backend/richieste.py, backend/src/hcm_backend/main.py, backend/src/hcm_backend/storico.py, backend/src/hcm_backend/errori.py, backend/openapi.json, packages/api-types/schema.d.ts, backend/tests/, docs/m06/pacchetti/]
tbd_bloccanti: []
rischi: ["visibilita tra sedi (duplicati, cursori, patient_display)", "chiave idempotente di un altro account", "impronta non canonica", "occorrenze duplicate sotto concorrenza", "ora legale", "nome vietato dal controllo di prodotto unico", "422 che ripetono il corpo"]
```

Scelte tecniche (decide l'agente; scostamenti dal piano in fondo):

1. **0046_richieste** (10 tabelle): `service_request`, `request_line`, `request_line_extra`, `recurrence_rule`, `recurrence_revision`, `occurrence`, `occurrence_role_slot`, `occurrence_equipment_requirement`, `request_command_receipt`, `request_event`. RLS ENABLE+FORCE con una policy USING e WITH CHECK, FK composte `(tenant_id, …)` (anche sede e riga dell'occorrenza: `(tenant_id, site_id, request_id)` e `(tenant_id, request_id, request_line_id)`), privilegi a colonne senza DELETE, REVOKE a manutenzione, conservazione e piattaforma, downgrade che rifiuta con righe o storico `richiesta`. `aggregate_type` `richiesta` nell'elenco chiuso dello storico. Nessuna FK verso `operator_commitment`/`vehicle_commitment`: l'urgenza non le puo toccare (DEC-92). Nomi controllati con `vietati()` (provato in `test_migrazione_0046`).
2. **Stato e trigger.** `service_request` nasce `bozza` e passa solo a `da_pianificare` (mai indietro); `intake_at` e `version` dal database; DELETE e TRUNCATE rifiutati anche al proprietario (anche per `recurrence_rule` e `occurrence`). Sola aggiunta (UPDATE, DELETE, TRUNCATE rifiutati, 55000) per righe, extra, revisioni, posti, dotazioni, ricevute ed eventi. Una riga si aggiunge solo a una richiesta in bozza; l'occorrenza nasce solo per una richiesta `da_pianificare`; la regola solo per una riga ricorrente; la revisione corrente solo se creata nella stessa transazione (come 0028).
3. **`ricorrenze.py`** (regole pure): date da giorni ISO fissi con una e una sola tra fine e conteggio; tetti 366 giorni e 200 occorrenze con rifiuto (mai troncamento; il conteggio che non sta in 366 giorni e rifiutato); chiave `s:AAAA-MM-GG` / `r<n>:AAAA-MM-GG`; finestra assoluta nel fuso della sede (fold=0 per l'ora ambigua; ora inesistente o finestra `servizio` piu corta della durata nel giorno di 23 ore: rifiuto con le date); finestra fino a `24:00`; posti da catalogo piu extra.
4. **Rotte** (`richieste.py`, `main.py`): `GET/POST S/requests`, `GET/PATCH S/requests/{id}`, `GET S/requests/{id}/occurrences`, `POST S/requests/{id}/duplicate-check`. PER-022 sulla sede, anche in lettura, deny compreso; Operatore 403 dalla guardia prima di leggere; richiesta o paziente di altra sede o azienda: 404 uniforme; sede solo dal percorso (corpi `extra=forbid`). `patient_display` solo con PER-021 e paziente ancora visibile nella sede.
5. **Idempotenza** (DEC-93): `Idempotency-Key` UUID obbligatoria sul POST (428 se manca o non e un UUID canonico); ricevuta per azienda, account e operazione con SHA-256 del corpo canonico (chiavi ordinate, extra ordinati, istanti in UTC, default espliciti) piu la sede; stesso corpo = la stessa richiesta (201 con `Idempotent-Replayed: true`, mai una seconda); corpo diverso = 409 `chiave_riutilizzata`; concorrenza serializzata dall'indice unico (`ON CONFLICT DO NOTHING`, la FK verso la richiesta e differita); un invio fallito non consuma la chiave. La replica restituisce la risorsa nel suo stato corrente, non una copia dell'esito originale (nessun dato personale nella ricevuta).
6. **Flusso**: POST crea in `bozza` (nessuna occorrenza); `PATCH` con `If-Match` (428/412) cambia priorita, scadenza (`null` la toglie, deve essere futura rispetto all'orologio del server) e il passaggio `bozza` → `da_pianificare`, che genera le occorrenze nella stessa transazione (riga bloccata `FOR UPDATE`: due PATCH concorrenti = un 200 e i 412). Ricorrenza e finestre si provano a secco gia alla creazione (422 `arco_troppo_lungo`, `troppe_occorrenze`, `finestra_inesistente`, `finestra_troppo_corta`, con le date ISO nel campo `dates`).
7. **Duplicati** (`duplicate-check`): avviso mai bloccante, solo `request_id`, `line_no`, `date`; stessa sede, stesso paziente e stessa prestazione; al piu 50 con `truncated`.
8. **Eventi**: `request_event` e storico operativo (`aggregate_type = richiesta`; `richiesta.creata`, `.priorita_modificata`, `.scadenza_modificata`, `.da_pianificare`) nella stessa transazione con soli codici e UUID; audit con codici fissi `richieste.*`.

## W-REQ-003 — evidenze e residui

Locale, PostgreSQL 16 su `localhost:5433`, ruoli reali non proprietari e senza BYPASSRLS. Esiti reali:

- `tests/test_ricorrenze.py`: PASS (22; senza DB): tetti con rifiuto, chiave stabile, ora legale 29 marzo e 25 ottobre 2026, mezzanotte, finestre fuori griglia, posti da catalogo piu extra.
- `tests/test_migrazione_0046.py`: PASS (14; dopo la revisione DEC-26 +4: espressione esatta delle policy, `slot_no` fino a 100, extra/regola/revisione solo in bozza, `FOR SHARE`): nomi senza termini vietati, RLS+FORCE con USING e WITH CHECK, privilegi per colonna senza DELETE, isolamento fra aziende, stato a senso unico, sola aggiunta anche per il proprietario, regole di riga, ricorrenza e occorrenza, ricevuta con FK differita, storico esteso, downgrade che rifiuta/pulito/su-giu-su.
- `tests/test_richieste_api.py`: PASS (30; dopo la revisione DEC-26 +5: tetti per richiesta, duplicate-check troncato, replica dopo revoca, scadenza 422, storico con PER-022): TV-REQ-006 (prima meta), TV-REQ-003 (singola e ricorrente, ora legale, mezzanotte, tetti, concorrenza della generazione), TV/GX-REQ-008 (parte dati), TV/GX-REQ-004 (terza priorita 422 e CHECK; urgenza che non tocca `operator_commitment`/`vehicle_commitment`, con confronto di hash), TV-REQ-002 parziale (catalogo e altre richieste invariati, confronto di hash), TV/GX-HUB-033 (nessuna rotta `/me/` o di azienda; Operatore 403 su tutte le rotte con corpo valido e non valido), TV/GX-HUB-025 (avviso non bloccante, retry senza seconda richiesta ne occorrenza, stessa chiave concorrente, chiave per account e per sede), TV/GX-HUB-026 (parte dati), INT-16 con 2 aziende × 2 sedi (D, A, A con deny, O negato, 404 uniforme), L12 (nome, telefono e indirizzo assenti da log, audit, eventi, storico, ricevute, outbox ed errori 422/404/409/412/428).
- Aggiornati senza indebolire: elenco esatto delle rotte di sede (`test_sede_architettura`, 2 posti), inventario di isolamento (+10 tabelle), `versione_testa.py` (0046). Nessun test negativo o RLS esistente toccato.
- Suite backend completa in locale, dopo la revisione DEC-26: 2110 PASS, 20 SKIPPED (tutti `HCM_BROKER_URL` assente = NOT_RUN: broker non disponibile in locale), 0 FAIL. Nella corsa precedente alla revisione: 2100 PASS e 1 FAIL isolato, non legato a questo lavoro (issue #141): `test_occupazioni.py::test_sc_03_11_conferme_concorrenti_dello_stesso_mezzo_vince_una` aveva subito un deadlock del database sul vincolo di esclusione di `vehicle_commitment` (tabella e rotta di M05, non toccate qui) nella corsa completa; rieseguito da solo 3 volte e l'intero file `test_occupazioni.py` una volta: PASS. Probabile instabilita preesistente sotto concorrenza (da segnalare, non risolta qui). gitleaks non installato in locale: NOT_RUN.
- `ruff check`, `ruff format --check`, `mypy` (280 file) e `python -m hcm_backend.openapi --check openapi.json`: OK. `packages/api-types/schema.d.ts` rigenerato con `openapi-typescript` 7.13.0 (installato fuori dal repository, stessa versione di `frontend/package.json`).

Residui dichiarati (DoR §6 punto 7):

- Seconda meta di CA-REQ-006-01 (proposte con le sole risorse della sede), rivalutazione della fattibilita di CA-REQ-002-01, esiti distinti di GX-REQ-008, invarianza delle visite di GX-REQ-004 e verifica col paziente di HUB-026: ondata 3 (qui nessuna visita esiste).
- Extra su una singola occorrenza di una serie: ondate 5-6. Annullamento delle bozze e accesso al paziente con base `richiesta` (oggi la richiesta richiede un paziente gia visibile nella sede): ondata 6. Conservazione delle ricevute: TBD-11/12.
- Valori provvisori: durata autorizzata massima 86400 s, 50 risultati nel controllo duplicati, pagina 100, al piu 20 righe per richiesta, 10 posti per extra, tetti 366 giorni e 200 occorrenze (DEC-91).
- Non validata la data nel passato (richiesta o inizio ricorrenza prima di oggi): nessuna fonte la richiede; da decidere con l'hub.
- Hub (pagina Richieste) e revisione indipendente DEC-26: da fare (`frontend-mobile`, `domain-architect`).

## Scostamenti dal piano (DoR §6) — da approvare in revisione

1. **`request_line_extra`** (tabella in piu, non in HCM-07): serve a conservare gli extra della riga fino alla generazione (le occorrenze nascono al passaggio a `da_pianificare`).
2. **Finestra in minuti**: `window_start_min`/`window_end_min` (smallint, 0-1440) al posto di `window_start_local`/`window_end_local` di tipo `time`, perche `time` non rappresenta `24:00` (fine giornata) in Python; nel contratto le finestre sono stringhe `HH:MM` (`24:00` solo come fine).
3. **`frequency_spec`** di HCM-07 diventa `weekdays` (smallint[]).
4. **Dotazione di catalogo legata a un ruolo**: ~~va sul primo posto di quella qualifica~~. Aggiornato il 2026-12-18 (decisione del titolare, DEC-93 p.5): la dotazione e dell'intera visita, condivisa, senza posto e una sola riga per tipo (ondata 3, PR della issue #141).
5. **`dates` nel 422** (`ProblemaValidazione` guadagna un campo facoltativo): date ISO delle occorrenze con finestra non valida; cambia il contratto OpenAPI di tutti i 422 documentati (campo facoltativo, nessuna rotta toccata).
6. **Replica idempotente**: restituisce lo stato corrente della richiesta, non il corpo originale memorizzato.
7. **Validazione a secco alla creazione** (non solo al passaggio a `da_pianificare`): ricorrenza, finestre e tetti si provano subito e rifiutano con 422; il passaggio di stato non puo piu fallire per queste ragioni. Nessun dato e scritto se la prova fallisce (nemmeno la ricevuta).
8. **`# ruff: noqa: E501` a livello di file** in `richieste.py` (docstring e SQL su righe intere). Il `noqa: S608` e invece per riga, solo sulle tre costanti SQL composte con frammenti costanti (`_PER_ID`, `_PER_ID_BLOCCO`, `_ELENCO`).
9. **`request_line_extra` e una tabella dell'agente, fuori da HCM-07** (HCM-07:516 non la prevede): dichiarata come tale anche qui; da riportare in HCM-07 alla prossima revisione della baseline, non prima.
10. **Dotazione di catalogo**: chiusa dal titolare il 2026-12-18, condivisa dalla visita (DEC-93 p.5 aggiornata).
11. **Replica idempotente con lo stato corrente** (DEC-93 p.2, gia aggiornata): la replica ricontrolla PER-022 e la visibilita del paziente nella sede. Con il paziente non piu visibile risponde come una creazione nuova, cioe 404 uniforme `risorsa_non_disponibile` (la stessa risposta della prima creazione con un paziente non visibile), non 422.
12. **Nuovi limiti provvisori per richiesta** (DEC-93 p.6), a secco con 422 `richiesta_oltre_limite` e codice fisso: al piu 400 occorrenze totali, 100 posti per occorrenza e 2000 posti totali (occorrenze x posti); `CHECK slot_no BETWEEN 1 AND 100` nel database; il controllo duplicati legge al piu 500 righe altrui e, se le raggiunge, risponde `truncated = true`.
13. **Storico**: gli eventi con `aggregate_type = richiesta` si leggono solo con PER-022 sulla sede (oltre a PER-028), come DEC-93 p.4. Verifica fatta: gli eventi `paziente` NON sono oggi condizionati a PER-021 nella lettura dello storico (solo PER-028); contengono soli codici e UUID. Non si e toccato: e un punto aperto fuori da questo perimetro, da decidere (vedi residui).
14. **Contratto OpenAPI**: oltre a `ProblemaValidazione.dates`, cambia `EventoStoricoPubblico.aggregate_type` (e il filtro `aggregate_type` di `GET operational-history`) per il valore `richiesta` nell'elenco chiuso. Nessun altro schema preesistente e cambiato; i modelli nuovi delle richieste hanno nomi propri (`ElencoRichiesteServizio` al posto di `ElencoRichieste`, che collideva con quello dei trasferimenti di M05 e ne rinominava lo schema).

## Revisione indipendente DEC-26 — rilievi e chiusura

| # | Gravita | Rilievo | Chiusura |
|---|---|---|---|
| 0 | CI | `frontend-checks` rossa: `components["schemas"]["ElencoRichieste"]` assente (collisione di nome con il modello nuovo: FastAPI aveva prefissato entrambi) | Modello nuovo rinominato `ElencoRichiesteServizio`; `ElencoRichieste` di M05 identico a prima; `schema.d.ts` rigenerato; `tsc --noEmit` del frontend verde |
| 1 | Maggiore | Nessun tetto complessivo per richiesta; inserimenti riga per riga | Tetti 400 occorrenze / 100 posti per occorrenza / 2000 posti, 422 `richiesta_oltre_limite` a secco; `CHECK slot_no BETWEEN 1 AND 100`; generazione con `INSERT ... SELECT unnest(...)` (una istruzione per tabella e per riga di richiesta). Prova: 400 occorrenze e 2000 posti esatti passano e si generano, un posto o un'occorrenza oltre rifiutano |
| 3 | Minore | Extra, regola e revisione si potevano aggiungere dopo `bozza` | Funzione `request_line_in_bozza` usata dai trigger di `request_line_extra`, `recurrence_rule` (INSERT e cambio di `current_revision_id`) e `recurrence_revision`; prove nel test della migrazione |
| 4 | Minore | Lettura dello stato senza blocco | `FOR SHARE` nel trigger di riga e nella lettura della visibilita del paziente (`_PAZIENTE_VISIBILE`); prova: l'inserimento di una riga trattiene la richiesta e il passaggio di stato attende (`lock_timeout`) |
| 5 | Minore | Duplicate-check troncato in silenzio al LIMIT 500 | `truncated = true` se le righe altrui raggiungono il tetto (costante `LIMITE_ALTRE_RIGHE`) |
| 6 | Minore | Storico `richiesta` leggibile senza PER-022 | Filtro per sede con PER-022 (punto 13 sopra) |
| 7 | Minore | Prove negative mancanti | Replica dopo revoca di PER-022 (403) e con paziente non visibile (404 uniforme); scadenza non valida rispetto a `intake_at` e 422 `scadenza_non_valida` (il CHECK 23514 sul vincolo della scadenza e mappato, prima usciva 409); policy: l'espressione esatta `tenant_id = contesto` per USING e WITH CHECK su tutte le tabelle |
| 8 | Minore | `noqa: S608` a livello di file | `noqa: S608` per riga sulle sole tre costanti composte |

Limite dichiarato della prova di concorrenza: `test_generazione_concorrente_...` esercita la **serializzazione con `FOR UPDATE`** della richiesta (un 200 e tre 412), non il ramo `ON CONFLICT DO NOTHING` della generazione, che col blocco non e raggiungibile da due richieste HTTP. La seconda barriera (UNIQUE sulla chiave stabile) e provata con un inserimento diretto col ruolo applicativo.

Issue **#141**: deadlock del database in `test_occupazioni.py::test_sc_03_11_conferme_concorrenti_dello_stesso_mezzo_vince_una` (M05, `vehicle_commitment`), preesistente e non legato a questo lavoro; tracciato li, non corretto qui.

Residuo aggiunto: le letture dello storico per `aggregate_type = paziente` non richiedono PER-021 (solo PER-028): decisione da prendere col titolare; fuori da W-REQ-003.

### Revisione dell'hub (code-reviewer, 2026-12-18)

Nessun rilievo alto. Corretti: qualifica ripetuta negli extra segnalata nel modulo (il server la rifiuta con un 422 generico); extra ordinati per id nel corpo come nell'impronta del server, così togliere e rimettere una voce non cambia la chiave idempotente; stato di caricamento dei pazienti e risposte vecchie scartate con un contatore; il test del retry ora fa arrivare il primo invio al server finto (risposta persa) e verifica la stessa richiesta; etichetta del pulsante di priorità non più legata agli altri invii. Esiti dopo le correzioni: Vitest 348, Playwright 15, `npm run build` verdi.
