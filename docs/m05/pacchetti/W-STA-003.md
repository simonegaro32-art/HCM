# W-STA-003 — record di M05 (con issue #102 e le prove di W-STA-015)

## Piano

Data 2026-12-17, partenza da `48f9953` (branch `claude/project-thread-j30oji`, dopo W-STA-005), baseline 1.1 integra. Esito `hcm-plan`: **READY**. TBD-20 (formato Excel) chiuso per il modello standard con D9 e D10 della DoR; formati propri e mapping restano a W-CFG-008. Scelte prese dall'agente con la delega di piena autonomia del titolare del 2026-12-17: DEC-77 (issue #102) e DEC-78 (D9-D12).

```yaml
stato: READY
work_key: W-STA-003
requisiti: [REQ-STA-003, REQ-STA-015]
accettazione: [CA-STA-003-01, CA-STA-015-01]
riferimenti: [HCM-02:215-220, HCM-02:299-304, HCM-04 PER-030, HCM-07:127-128, HCM-08:129-138, HCM-08:382 API-020, HCM-09:168 UI-RES-05, DoR M05 r.42-43 e r.106-109]
perimetro_scrittura: ["backend/src/hcm_backend/xlsx.py", "backend/src/hcm_backend/turni_import.py", "backend/src/hcm_backend/turni.py", "backend/src/hcm_backend/jobs.py", "backend/src/hcm_backend/main.py", "backend/src/hcm_backend/migrations/versions/0037_job_revisione_azienda.py", "backend/src/hcm_backend/migrations/versions/0038_import_turni.py", "backend/tests/", "backend/openapi.json", "packages/api-types/schema.d.ts", "frontend/src/turni/", "frontend/src/pagine/Turni.tsx", "frontend/test/unit/", "docs/"]
prove_previste: [CA-STA-003-01, CA-STA-015-01, INT-16, migrazione 0037 e 0038, lettore xlsx]
tbd_bloccanti: []
rischi: ["file ostile (zip bomb, XXE, macro)", "anteprima vecchia che sovrascrive turni nuovi", "oracolo sui codici operatore di altre sedi", "dati del file conservati", "passato riscritto"]
```

## Scelte (DEC-78)

- Modello standard `.xlsx` per righe: codice operatore, data, inizio, fine, tipo (`lavoro`/`pausa`, vuoto = lavoro). Intestazioni in qualsiasi ordine. Date seriali Excel (anche sistema 1904) o testo `AAAA-MM-GG`/`GG/MM/AAAA`; ore come frazione di giorno o `HH:MM`; fine `24:00` o `00:00` = mezzanotte.
- Perimetro = sede del percorso + periodo dichiarato (da oggi, al più 62 giorni): tutto si sostituisce. Chi non compare nel file perde i turni del perimetro (avviso e `accept_removals`, revisione vuota). Turni uguali: nessuna nuova revisione.
- Nessuna libreria esterna: lettore interno su `zipfile` ed `expat`. Il file si legge in un thread, prima della transazione e del lock di sede, e non si conserva (solo SHA-256). Restano righe di anteprima minime, cancellate alla conferma o quando un'anteprima più nuova della stessa sede la supera.
- Conferma sotto il lock di sede (DAT-020): impronta delle revisioni correnti del perimetro, nuova validazione delle righe, periodo non ancora iniziato, anteprima entro 24 ore.

## Revisione DEC-26 (domain-architect)

Esito: nessun bloccante, 5 maggiori e 8 minori.

| Rilievo | Correzione |
|---|---|
| M1 oracolo: un codice di un'altra sede con data fuori periodo rispondeva `fuori_periodo`, uno inesistente `operatore_sconosciuto` | Il fuori periodo si controlla prima di cercare il codice; test con codice della sede 1 caricato nella sede 2 |
| M2 la conferma dopo la mezzanotte poteva riscrivere un giorno passato | La conferma rifiuta (409 `anteprima_scaduta`) se il periodo è già iniziato; test con orologio avanzato |
| M3 #102: un job `scartato` non si poteva rilanciare (chiave unica) | `invia` rimette in coda un job `scartato` con la revisione e i parametri di adesso; test |
| M4 lettura del file nel loop e sotto il lock di sede | Lettura in un thread prima della transazione; righe inserite in blocco |
| M5 DOCTYPE in UTF-16 sfuggiva al filtro sui byte | Prima analisi con expat che rifiuta DOCTYPE ed ENTITY in qualunque codifica; test UTF-16 |
| m1 deflate corrotto o voce cifrata = 500 | `zlib.error` e `RuntimeError` diventano `file_danneggiato`; test |
| m2 riga `operatore_sconosciuto` con l'UUID di un operatore di un'altra sede | `operator_id` NULL per quelle righe; test |
| m5 422 `file_troppo_grande` prima del 403 | Il permesso si controlla prima dei rifiuti del file |
| m6 job senza revisione = eseguito sempre | `invia` fallisce se la revisione manca |
| m7 indice mancante su `import_batch_id` | Indice parziale in 0038 |
| m8 anteprima di un'altra sede dopo il cambio sede | Già coperto: la pagina si smonta al cambio sede (`key` = id sede) |
| m3 righe di anteprime abbandonate | Residuo: restano fino al caricamento successivo nella stessa sede; pulizia periodica con le regole di conservazione (TBD-11/12) |
| m4 codice numerico (`001` letto `1`) | Residuo accettato: i codici numerici interi si accettano; il modello usa celle di testo |

## Prove

- `test_turni_import_regole.py`: 29 passate (lettore, conversioni, zip bomb, DOCTYPE anche UTF-16, macro, formule, zip corrotto, gruppi).
- `test_migrazione_0038.py` 4, `test_migrazione_0037.py` 2, `test_turni_import_api.py` 7 (CA-STA-003-01, CA-STA-015-01, errori, anteprima superata e scaduta, conferma dopo la mezzanotte, file e periodo, INT-16 con audit senza nomi), `test_azienda_stato.py` (rilancio del job scartato): passate in locale con PostgreSQL 16.
- Hub: Vitest 283 passate (5 nuove per l'import), tsc e build ok, Playwright 12 passate.
- Verifica: NOT_RUN fino a `ci-ok` verde.

## Residui

- Formati propri e mapping riusabili: W-CFG-008. Conflitti con visite confermate: M06 (oggi non ci sono visite).
- Turni notturni a cavallo della mezzanotte: M06.
- Pulizia periodica delle anteprime abbandonate (m3), limiti 2 MB, 5.000 righe e 24 ore provvisori.
- Prova di concorrenza reale (due conferme in parallelo) non eseguita: la serializzazione viene dal lock di sede comune e dall'impronta.
