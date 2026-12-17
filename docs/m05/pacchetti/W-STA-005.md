# W-STA-005 — record di M05

## W-STA-005 — piano

Data 2026-12-17, commit di partenza `2dd9855` (branch `claude/project-thread-j30oji`), baseline 1.1 integra. Esito `hcm-plan`: **READY**, nessun TBD bloccante (TBD-05/14/20 riguardano import, viaggi e fattibilità: W-STA-003, W-STA-016, M06). Nessuna scelta del titolare richiesta: scelte tecniche dell'agente sotto, con la delega di piena autonomia del titolare del 2026-12-17. Parte server in questa PR; pagina hub (UI-RES-04) nella PR successiva.

```yaml
stato: READY
work_key: W-STA-005
requisiti: [REQ-STA-005]
accettazione: [CA-STA-005-01]
riferimenti: [HCM-02:229-234, HCM-03:56 BR-RES-002, HCM-04:93 PER-030, HCM-06 MAT-008, HCM-07:120-134 DAT-010, HCM-08:131-132, HCM-09:168 UI-RES-04, HCM-14:351 TV-STA-005, HCM-14:561 GX-STA-005, DoR M05 §1.2 p.6-7]
perimetro_scrittura: ["backend/src/hcm_backend/migrations/versions/0036_turni.py", "backend/src/hcm_backend/turni.py", "backend/src/hcm_backend/main.py", "backend/tests/", "backend/openapi.json", "packages/api-types/schema.d.ts", "docs/m05/"]
prove_previste: [TV-STA-005, GX-STA-005, CA-STA-005-01, INT-16]
tbd_bloccanti: []
rischi: ["turni inferiti in assenza di dati", "ora legale che sposta o cancella orari", "turno scritto in una sede dove l'operatore non lavora", "modifiche concorrenti perse", "nomi in audit o errori"]
piano:
  - "0036: shift_revision (una corrente per operatore, giorno e sede; catena di revisioni garantita da trigger; nessun DELETE) e shift_segment (lavoro o pausa, non sovrapposti, nati con la revisione e poi di sola lettura); RLS FORCE, FK composte, privilegi a colonne, downgrade fail closed"
  - "turni.py: ore locali HH:MM della sede -> timestamptz con l'ora legale, normalizzazione (pause tolte dal lavoro), oracolo attivita_ammessa, sede effettiva con i trasferimenti"
  - "rotte GET/POST S/shifts e PATCH S/shifts/{id} con PER-030; lock di sede comune ai trasferimenti"
  - "prove: regole pure, migrazione, API (TV-STA-005, GX-STA-005, INT-16)"
```

### Scelte dell'agente

- **Revisioni**: ogni modifica crea una nuova revisione (storico completo, nessuna cancellazione). `POST` crea solo la prima revisione del giorno (poi 409 `turno_esistente`); `PATCH S/shifts/{id}` sostituisce `{id}` solo se è ancora la corrente (409 `revisione_superata`): l'id della revisione fa da versione, senza `If-Match`. Segmenti identici: nessuna scrittura. Lista vuota = giorno esplicitamente senza turno.
- **Scope**: un turno per operatore, giorno e sede (DAT-010 «scope effettivo»): con un trasferimento a metà giornata la mattina è nella sede d'origine e il pomeriggio nella destinazione. Ogni segmento deve stare dove l'operatore lavora per la sede (409 `sede_non_effettiva`); un operatore mai della sede quel giorno è come inesistente (404 uniforme).
- **Orari**: ore locali `HH:MM` della sede, fine `24:00` = mezzanotte. Nessun turno a cavallo della mezzanotte in M05 (residuo). Ora inesistente al passaggio all'ora legale: 422 `ora_inesistente`; ora ripetuta al ritorno all'ora solare: prima occorrenza.
- **Pause**: sempre dentro un intervallo di lavoro e mai al bordo (una pausa al bordo è un orario diverso; una pausa nella lacuna di un turno spezzato non è una pausa). Il sistema non sposta né aggiunge pause (BR-RES-002).
- **Giorni**: da oggi (giorno locale della sede) a 400 giorni avanti; il passato non si riscrive. Elenco al più 62 giorni.
- **Permesso**: PER-030 `operativo.turni.importare` («Importare turni e modificarli») in lettura e scrittura.
- **Lettura dell'Operatore dall'app** (`M/shifts`): con l'app in M08.

## W-STA-005 — evidenze e residui

Implementazione: IMPLEMENTED (server). Verifica: NOT_RUN fino a `ci-ok`.

| Prova | Esito |
|---|---|
| `ruff check`, `ruff format`, `mypy` | PASS (locale) |
| `python -m hcm_backend.openapi --check`, `npm run genera-tipi` | PASS (locale) |
| `tests/test_turni_regole.py` (16 prove: normalizzazione, errori con indice, oracolo TV-STA-005/GX-STA-005, ora legale, fuso con mezzanotte inesistente, sede effettiva) | PASS (locale) |
| `tests/test_migrazione_0036.py` (6 prove: RLS, FK, privilegi, catena delle revisioni, segmenti di sola lettura, downgrade) | PASS (locale) |
| `tests/test_turni_api.py` (4 prove: TV-STA-005 con pausa manuale e storico, errori, trasferimento a metà giornata, INT-16 con audit senza nomi) | PASS (locale) |
| Prove vicine (integrità, migrazioni 0031/0034/0035, operatori, trasferimenti, architettura) | PASS (locale, 77; 3 SKIPPED broker = NOT_RUN) |
| Revisione DEC-26 (`domain-architect`) | Eseguita: nessun bloccante, 1 maggiore e 7 minori (sotto) |
| CI (`ci-ok`) | NOT_RUN fino alla PR |

### Revisione DEC-26

1. (maggiore) Un turno rimasto in una sede dove l'operatore non lavora più (trasferimento o disattivazione arrivati dopo) non si poteva togliere: ora `PATCH` con lista vuota salta i controlli di operatore e sede effettiva (resta lock, permesso e giorno), con prova. Il controllo «segmenti dentro la sede effettiva al momento della lettura» resta un vincolo per W-STA-016 e M06.
2. (minore) Catena delle revisioni ora garantita dal database: la revisione sostituita è dello stesso operatore, giorno e sede, con numero precedente e chiusa nella stessa transazione; un trigger di vincolo differito rifiuta una chiusura senza successore. Con prova.
3. (minore) Solo i vincoli di concorrenza diventano 409; gli altri errori di integrità emergono.
4. (minore) Fusi con mezzanotte inesistente: i confini del giorno non sollevano più errori (prova con America/Santiago).
5. (minore) Tolta l'intestazione `Location` (non esiste `GET S/shifts/{id}`).
6. (minore) `activated_at` di DAT-010 = `created_at` per le revisioni manuali, scritto nella migrazione; da rivalutare per l'import confermato (W-STA-003).
7. (minore) Impatti sugli impegni confermati (HCM-08:121): con W-STA-016 e M06.
8. (minore) Prove aggiunte: 404 su revisione inesistente, `PATCH` vuota dopo un trasferimento. Concorrenza reale con due richieste parallele: residuo (il lock è lo stesso dei trasferimenti, già provato lì).

### Residui

- Turni a cavallo della mezzanotte (notti): fuori da M05, da decidere se serviranno.
- `M/shifts` (lettura dall'app dell'Operatore): M08.
- Impatti delle modifiche sugli impegni e controllo della sede effettiva nell'oracolo: W-STA-016, M06.

## W-STA-005 — pagina hub (UI-RES-04)

Pagina «Turni» (`frontend/src/turni/`, `frontend/src/pagine/Turni.tsx`, voce di menu in `App.tsx`): calendario settimanale della sede (una riga per operatore attivo, più le righe di chi ha turni ma non è più in elenco, così nessun dato resta nascosto), intervalli e pause nel fuso della sede, «—» per i giorni senza turno, inserimento e modifica (righe di lavoro e pausa, fine 00:00 = mezzanotte), «Togli il turno di questo giorno», «Ricarica». Esiti solo dopo la risposta del server; 403 chiude la pagina e nasconde la voce.

| Prova | Esito |
|---|---|
| `frontend/test/unit/turni.test.tsx` (6 prove, orologio finto) | PASS (locale) |
| Vitest completo, `tsc`, build | PASS (locale) |
| Revisione del codice (`code-reviewer`) | Eseguita: 5 importanti e 3 minori, tutti corretti (turni di operatori fuori elenco mostrati e removibili, avviso oltre 500 operatori, errori dell'editor tramite `fallimento`, mezzanotte mostrata come 00:00, pulsante «Ricarica», pause contigue ricostruite, settimana bloccata durante il salvataggio, esito azzerato al cambio settimana, focus sul titolo alla chiusura) |
| CI (`ci-ok`) | NOT_RUN fino alla PR |
