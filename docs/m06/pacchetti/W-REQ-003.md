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
- `tests/test_migrazione_0046.py`: PASS (10): nomi senza termini vietati, RLS+FORCE con USING e WITH CHECK, privilegi per colonna senza DELETE, isolamento fra aziende, stato a senso unico, sola aggiunta anche per il proprietario, regole di riga, ricorrenza e occorrenza, ricevuta con FK differita, storico esteso, downgrade che rifiuta/pulito/su-giu-su.
- `tests/test_richieste_api.py`: PASS (25): TV-REQ-006 (prima meta), TV-REQ-003 (singola e ricorrente, ora legale, mezzanotte, tetti, concorrenza della generazione), TV/GX-REQ-008 (parte dati), TV/GX-REQ-004 (terza priorita 422 e CHECK; urgenza che non tocca `operator_commitment`/`vehicle_commitment`, con confronto di hash), TV-REQ-002 parziale (catalogo e altre richieste invariati, confronto di hash), TV/GX-HUB-033 (nessuna rotta `/me/` o di azienda; Operatore 403 su tutte le rotte con corpo valido e non valido), TV/GX-HUB-025 (avviso non bloccante, retry senza seconda richiesta ne occorrenza, stessa chiave concorrente, chiave per account e per sede), TV/GX-HUB-026 (parte dati), INT-16 con 2 aziende × 2 sedi (D, A, A con deny, O negato, 404 uniforme), L12 (nome, telefono e indirizzo assenti da log, audit, eventi, storico, ricevute, outbox ed errori 422/404/409/412/428).
- Aggiornati senza indebolire: elenco esatto delle rotte di sede (`test_sede_architettura`, 2 posti), inventario di isolamento (+10 tabelle), `versione_testa.py` (0046). Nessun test negativo o RLS esistente toccato.
- Suite backend completa in locale: 2100 PASS, 20 SKIPPED (tutti `HCM_BROKER_URL` assente = NOT_RUN: broker non disponibile in locale), 1 FAIL isolato e non legato a questo lavoro: `test_occupazioni.py::test_sc_03_11_conferme_concorrenti_dello_stesso_mezzo_vince_una` ha subito un deadlock del database sul vincolo di esclusione di `vehicle_commitment` (tabella e rotta di M05, non toccate qui) nella corsa completa; rieseguito da solo 3 volte e l'intero file `test_occupazioni.py` una volta: PASS. Probabile instabilita preesistente sotto concorrenza (da segnalare, non risolta qui). gitleaks non installato in locale: NOT_RUN.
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
4. **Dotazione di catalogo legata a un ruolo**: va sul primo posto di quella qualifica (`role_slot_id`); l'associazione a un posto specifico fra piu dello stesso ruolo non e determinabile dal catalogo.
5. **`dates` nel 422** (`ProblemaValidazione` guadagna un campo facoltativo): date ISO delle occorrenze con finestra non valida; cambia il contratto OpenAPI di tutti i 422 documentati (campo facoltativo, nessuna rotta toccata).
6. **Replica idempotente**: restituisce lo stato corrente della richiesta, non il corpo originale memorizzato.
