# W-VEH-001 — record di M05

## Piano

Data 2026-12-17, inizio dell'ondata 5, baseline 1.1 integra (main 4c4f05a). Esito `hcm-plan`: **READY**, nessun TBD bloccante (TBD-14/18/19 non servono a vincoli e regola pura con dati sintetici). Scelte dell'agente con la delega del titolare: DEC-83.

```yaml
stato: READY
work_key: W-VEH-001
requisiti: [REQ-VEH-001]
accettazione: [CA-VEH-001-01]
riferimenti: [HCM-02:322-327, HCM-03:79 BR-VEH-001, HCM-03:128 BR-TIM-007, HCM-03:378 SC-03-11, HCM-06:143 MAT-009, HCM-07:167-168, HCM-07:176, HCM-07:182-186, HCM-13:371, HCM-14:364, HCM-15:157, DoR M05 r.41 e r.71]
perimetro_scrittura: ["backend/src/hcm_backend/migrations/versions/0041_occupazioni.py", "backend/src/hcm_backend/occupazioni.py", "backend/src/hcm_backend/assegnazione_veicoli.py", "backend/tests/", "docs/"]
prove_previste: [TV-VEH-001 (dominio), L04 migrazione e inventario d'isolamento, INT con due aziende, concorrenza SC-03-11]
tbd_bloccanti: []
rischi: ["doppia occupazione con conferme concorrenti", "veicolo di un'altra sede", "operatore impegnato in due sedi durante un trasferimento", "stato intermedio visibile in una sostituzione", "occupazioni scrivibili da API prima del validatore di M06"]
```

## Cosa copre

- **Migrazione 0041**: `operator_commitment` e `vehicle_commitment` (HCM-07 §9) con `EXCLUDE USING gist (tenant, risorsa, occupied_range &&) WHERE (active)` senza `site_id`; RLS FORCE; FK composte; il veicolo deve essere della sede (FK verso il nuovo `vehicle (tenant_id, site_id, id)`); l'operatore deve avere quella sede come sede OPERATIVA per tutto l'intervallo (trasferimento o sede principale, trigger); risorse non attive rifiutate; sola disattivazione, nessun DELETE o TRUNCATE; downgrade fail closed.
- **`occupazioni.conferma`** (servizio interno, nessuna rotta): sostituzione atomica in un SAVEPOINT, esiti `veicolo_indisponibile` e `sovrapposizione` (codici D14). Il trigger della 0041 legge operatore e veicolo `FOR SHARE` (serializzazione con trasferimenti, fermi, rientri e cambi di stato) e rifiuta un veicolo fermo anche con un INSERT diretto.
- **`assegnazione_veicoli.proponi`** (regola pura): proposta deterministica, solo veicoli della sede, liberi da fermi e occupazioni, sempre da confermare.
- **Residuo M06:** la proposta e la conferma vere delle visite (blocchi di percorso, FK di `route_block_id` e colonna della revisione di origine, tolta in M05 perché il nome di HCM-07 contiene un termine vietato da TV-CFG-006), la verifica del rientro reale nell'eseguibilità del giorno e gli alert quando un trasferimento o un fermo nasce dopo un'occupazione già confermata.

## Evidenze

- `tests/test_migrazione_0041.py` (6), `tests/test_occupazioni.py` (5, poi 9 con le correzioni della revisione), `tests/test_assegnazione_veicoli.py` (7, poi 8): tutte passate in locale con PostgreSQL 16. Con inventario d'isolamento, tenant AST, architettura, migrazioni 0031/0033/0040 e integrità: 157 passate. ruff e mypy puliti.
- Revisione DEC-26 (domain-architect): nessun bloccante; 3 maggiori (lock dell'operatore nel trigger, fermo verificato solo nel servizio, controllo inverso non documentato) e 3 minori (errori mappati troppo larghi, `*_by` non legati alla sessione, id duplicati nella proposta): tutti corretti, il controllo inverso e i `*_by` dichiarati in DEC-83 e nella migrazione. Prove aggiunte: conferme concorrenti dello stesso operatore, conferma in corso che blocca trasferimento/fermo/cambio di stato, INSERT diretto su un mezzo fermo, id duplicati. Totale 23 passate.
- Non eseguite: corsa con il servizio vero dei trasferimenti e dei fermi (provata la serializzazione dei lock, non il flusso HTTP completo).
- CI: NOT_RUN fino a `ci-ok`.
