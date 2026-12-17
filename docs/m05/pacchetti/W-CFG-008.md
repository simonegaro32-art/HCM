# W-CFG-008 — record di M05 (formati Excel propri)

## Piano

Data 2026-12-17, partenza da `8dff71c` (branch `claude/project-thread-j30oji`, dopo W-STA-003 e W-STA-015), baseline 1.1 integra. Esito `hcm-plan`: **READY**. D13 della DoR chiusa come consigliata (come DEC-67); le altre scelte sono dell'agente con la delega di piena autonomia del titolare del 2026-12-17: DEC-79.

```yaml
stato: READY
work_key: W-CFG-008
requisiti: [REQ-CFG-008]
accettazione: [CA-CFG-008-01]
riferimenti: [HCM-02:1288, HCM-04:128 PER-055, HCM-07:127, HCM-08:130-136, HCM-09 UI-CFG-05, DoR M05 r.65 e r.110 (D13), DEC-67, DEC-78]
perimetro_scrittura: ["backend/src/hcm_backend/turni_formati.py", "backend/src/hcm_backend/turni_import.py", "backend/src/hcm_backend/xlsx.py", "backend/src/hcm_backend/main.py", "backend/src/hcm_backend/migrations/versions/0039_mapping_excel.py", "backend/tests/", "backend/openapi.json", "packages/api-types/schema.d.ts", "frontend/src/pagine/Formati.tsx", "frontend/src/turni/", "frontend/src/App.tsx", "frontend/test/unit/", "docs/"]
prove_previste: [CA-CFG-008-01, migrazione 0039, lettori righe e calendario, DEC-67, INT-16]
tbd_bloccanti: []
rischi: ["formato che perde dati in silenzio", "file ostile (celle enormi)", "modifiche concorrenti perse", "formato cambiato tra scelta e caricamento", "isolamento tra aziende"]
```

## Scelte (DEC-79)

- Due strutture: **righe** (lettere delle colonne di codice, data, inizio, fine, tipo facoltativo; prima riga dei dati; parole per lavoro e pausa) e **calendario** (una riga per operatore, una colonna per giorno fino a 62; celle `08:00-14:00`, più intervalli con `/`, pausa tra parentesi; parole per il riposo).
- Rotte `GET/POST T/shift-import-mappings` e `PATCH T/shift-import-mappings/{id}` (If-Match = `revision`); caricamento `POST S/shift-imports?mapping_id=&mapping_version=`.
- Versioni di sola lettura in sequenza; il lotto ricorda formato e versione (FK composta, immutabile). Per i messaggi le righe di anteprima ricordano riga e colonna del foglio.
- Scrittura D o A delegato con PER-055 su tutte le sedi (DEC-67); lettura D/A; caricamento con PER-030 sulla sede.
- Hub: pagina «Formati Excel» (elenco, nuovo, modifica, disattiva/riattiva) e scelta del formato nell'import dei turni (solo formati attivi), con la colonna dell'errore nella tabella.

## Revisione DEC-26 (domain-architect)

Prima revisione: 2 bloccanti, 5 maggiori, 5 minori, tutti trattati.

| Rilievo | Correzione |
|---|---|
| B1 cella lunghissima: regex quadratica nel lettore a calendario (2 s per una cella di 20.000 spazi, processo bloccato) | Celle oltre 120 caratteri = errore della cella senza regex; test con cella di 20.000 spazi |
| B2 DEC-79 citata ma non registrata | DEC-79 in `docs/DECISIONI.md` |
| M1 rinomina persa: l'ETag era la versione della definizione | Colonna `revision` scritta solo dal trigger, ETag e If-Match su `revision`; test dell'aggiornamento perso (412) |
| M2 invarianti incompleti (formato senza versione 1, versioni con salti) | Constraint trigger differito (versione 1 al commit) e trigger di sequenza sulle versioni; test negativi |
| M3 colonne oltre `BL` lette come vuote: giorni persi e turni tolti | Colonne oltre le 64 lette rifiutate nella definizione (422); test |
| M4 versione vista dall'utente non verificata | `mapping_version` obbligatorio con `mapping_id`, 409 `formato_cambiato` se non è la corrente; formato ricontrollato e bloccato in condivisione nella transazione dell'anteprima; test |
| M5 test negativi mancanti | Aggiunti: FK e WITH CHECK con un'altra azienda, formato senza versione, privilegi INSERT, caricamento senza PER-030 (Operatore, A con deny) con audit, colonne, cella lunga, If-Match vecchio |
| m1 404 invece di 412 con PATCH concorrenti | Lock del solo formato, poi lettura con la JOIN |
| m2 UPDATE su `updated_at` non necessario | Tolto dal GRANT (lo scrive il trigger) |
| m3 lettura per ruolo, diversa dalla lettura di DEC-67 | Deciso in DEC-79: lettura D/A come HCM-08:132 |
| m4 formato disattivato tra controllo e anteprima | Coperto da M4 (ricontrollo nella transazione) |
| m5 commento del trigger del lotto inesatto | Corretto |

## Prove

- `test_turni_formati_regole.py` 11, `test_migrazione_0039.py` 3, `test_turni_formati_api.py` 5 (CA-CFG-008-01 con due formati, errore con riga e colonna bloccato, validi confermati e prevalenti con storico; versioni e If-Match; DEC-67; isolamento; versione vista, permessi del caricamento, colonne, celle lunghe), `test_migrazione_0038.py` e `test_turni_import_api.py` aggiornati: passate in locale con PostgreSQL 16.
- Hub: Vitest 287 passate (4 nuove), tsc e build ok.
- Verifica: NOT_RUN fino a `ci-ok` verde.

## Residui

- Formati con più fogli, intestazioni cercate per nome o celle unite: non previsti (primo foglio, lettere di colonna).
- Il calendario assume orari nello stesso giorno: turni a cavallo della mezzanotte con M06.
