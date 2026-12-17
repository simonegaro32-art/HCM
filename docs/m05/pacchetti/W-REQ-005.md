# W-REQ-005 — record di M05

## W-REQ-005 — piano

Data 2026-12-17, sopra `fd83c1d` (ondata 5 chiusa), baseline 1.1 integra. Esito `hcm-plan`: **READY**, scelte in DEC-85 (W-REQ-005, D18) e DEC-86 (passi delle risorse dell'onboarding, D19). TBD-21 chiuso per i minimi delle risorse; TBD-23 (telefono fisico) resta residuo.

```yaml
stato: READY
work_key: W-REQ-005 (+ passi risorse dell'onboarding, residuo n.2 di G-M04; logo e nome su emulatore, residuo n.7)
requisiti: [REQ-REQ-005, REQ-CFG-010]
accettazione: [CA-REQ-005-01, CA-CFG-010-01]
riferimenti: [HCM-02:106-111, HCM-03:85-89 BR-EQP-001/002/003, HCM-03:394 SC-03-27, HCM-07:136-149 §8 e DAT-011, HCM-07:460 DBT-23, HCM-08:126 S/checklists, HCM-08:289-290 M/checklists, HCM-08:423 checklist.updated, HCM-13:341, HCM-14:334 TV-REQ-005, DoR M05 §3 r.75 e §4 D18/D19, DEC-67, DEC-69, DEC-70, DEC-76]
perimetro_scrittura: [backend/src/hcm_backend/migrations/versions/0042_checklist.py, backend/src/hcm_backend/migrations/versions/0043_onboarding_risorse.py, backend/src/hcm_backend/checklist.py, backend/src/hcm_backend/onboarding.py, backend/src/hcm_backend/main.py, backend/tests/, backend/openapi.json, packages/api-types/schema.d.ts, frontend/src/checklist/, frontend/src/pagine/Checklist.tsx, frontend/src/pagine/Onboarding.tsx, frontend/src/onboarding/, frontend/src/App.tsx, frontend/test/unit/, mobile/src/checklist/, mobile/src/schermate/, mobile/App.tsx, mobile/src/rotte.ts, mobile/test/, scripts/ci/android_*, docs/]
prove_previste: [TV-REQ-005, CA-REQ-005-01, DBT-23, TV-CFG-010 (minimi aggiornati), INT-16, L04 migrazione e inventario, L05 OpenAPI, L07 hub, prova su emulatore in CI]
tbd_bloccanti: []
rischi: ["checklist di un altro operatore o di un'altra sede (404 uniforme)", "spunta duplicata da un telefono che ripete l'invio", "spunta persa quando le fonti cambiano", "mancanza che annulla una visita (vietato: solo avviso)", "funzioni di inventario (quantita, seriali, magazzino)", "storico cancellato"]
piano:
  - "0042: site_checklist_standard, checklist_extra, daily_checklist, daily_checklist_item, checklist_item_origin, checklist_event; RLS ENABLE+FORCE, FK composte, privilegi a colonne senza DELETE, trigger di sola chiusura/rimozione/spunta, downgrade fail closed"
  - "checklist.py: regola pura (fonti_da, componi), rotte S (standard, esiti, extra) con PER-031 e rotte M (giorno, spunta) con PER-035"
  - "0043 e onboarding: passi delle risorse disponibili, minimi operatore attivo con qualifica e veicolo attivo"
  - "hub: pagina Checklist (esiti con mancanze, checklist della sede, extra); onboarding collegato alle pagine delle risorse"
  - "app: schermata Checklist di oggi (Ce l'ho / Manca), prova su emulatore con logo e nome dell'azienda"
```

Domande di hcm-design (§1): chi usa la pagina dell'hub è l'Amministrativo alla scrivania, l'azione primaria è leggere le mancanze del giorno e decidere; nell'app l'Operatore, in sede prima di partire, con un'azione primaria per voce («Ce l'ho» o «Manca»); dati minimi: nome del tipo di dotazione, nessuna quantità.

## W-REQ-005 — evidenze e residui

- Locale con PostgreSQL 16: `test_checklist_api.py` 5 PASS (CA-REQ-005-01 completo lato server: sede ed extra, destinatari, spunta dall'app, mancanza negli esiti; DBT-23; spunta preservata; idempotenza; finestre; negativi; INT-16), `test_onboarding_api.py` PASS con i nuovi minimi. Vitest hub (checklist, onboarding) e app (checklist) PASS; `tsc` puliti. CI: NOT_RUN fino a `ci-ok`.
- Revisione indipendente (DEC-26) applicata: test delle migrazioni 0042 e 0043; la mancanza gia dichiarata resta negli esiti della sede anche dopo il cambio delle fonti (BR-EQP-003); un extra di un giorno passato non si toglie (422); l'istante del controllo lo fissa il database; un'origine manuale deve puntare all'extra coerente (trigger). Garanzia solo applicativa, documentata: ogni spunta ha il suo evento nella stessa transazione.
- Residui: avviso in tempo reale della mancanza (`checklist.updated` sul WebSocket) e coda offline delle spunte con l'esecuzione delle visite (M08, REQ-APP-005); extra derivati dalle visite confermate (M06, SC-03-27); telefono fisico (TBD-23); valori provvisori delle finestre (60/30/7 giorni) da confermare in blocco col titolare.
