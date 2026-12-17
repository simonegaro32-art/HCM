# W-VEH-007 — record di M05

## W-VEH-007 — piano

Data 2026-12-12, dopo W-VEH-002 (PR #122) e W-VEH-008, baseline 1.1 integra. Esito `hcm-plan`: **READY**. Scelta del titolare D8 = DEC-75 (rientro ordinario dall'agenda, pulsante per i rientri non previsti, mai dal solo orario stimato; l'Amministrativo dall'hub fino a M08 e poi come riserva). TBD-18 chiuso per il valore iniziale da DEC-63 (preparazione 0 minuti, 0-60); TBD-19 (GPS) non serve: il rientro nasce da un'azione di una persona.

```yaml
stato: READY
work_key: W-VEH-007
requisiti: [REQ-VEH-007]
accettazione: [CA-VEH-007-01]
riferimenti: [HCM-02:357-362, HCM-03 BR-VEH-004, HCM-07:142 vehicle_operational_event, HCM-07:149 DAT-011, HCM-14 TV-VEH-007, HCM-15:435, DEC-63, DEC-75]
perimetro_scrittura: ["backend/src/hcm_backend/migrations/versions/0034_rientri_veicoli.py", "backend/src/hcm_backend/veicoli_rientri.py", "backend/src/hcm_backend/veicoli.py", "backend/src/hcm_backend/parametri.py", "backend/src/hcm_backend/main.py", "backend/tests/", "backend/openapi.json", "packages/api-types/schema.d.ts", "frontend/src/veicoli/", "frontend/test/unit/", "docs/m05/"]
prove_previste: [TV-VEH-007, CA-VEH-007-01, INT-16, L12]
tbd_bloccanti: []
rischi: ["rientro dedotto da un orario stimato", "preparazione retroattiva che riscrive il passato", "rientro registrato da un'altra sede o azienda", "storico dei rientri modificabile"]
piano:
  - "0034: vehicle_operational_event di sola aggiunta (tipo rientro, origine hub, istante reale e di registrazione fissato dal DB, non piu vecchio di 24 ore, preparazione applicata 0-60, FK composta alla preparazione dello stesso veicolo); vehicle_unavailability.source ammette 'rientro'; RLS FORCE, privilegi minimi, downgrade fail closed"
  - "veicoli_rientri: POST/GET S/vehicles/{id}/returns; preparazione indicata o dal parametro della sede; preparazione futura = indisponibilita 'preparazione' con origine 'rientro' nella stessa transazione; regola pura rientro_reale per W-VEH-001"
  - "hub: nel dettaglio del veicolo «Registra rientro» con preparazione facoltativa e storico dei rientri"
```

### Scelte dell'agente

- Il rientro si registra **senza `If-Match`** (fatto reale), adesso o fino a 24 ore prima; nel futuro oltre 5 minuti = 422 `rientro_non_valido`. Il limite delle 24 ore lo garantisce anche il database; il «non nel futuro» l'applicazione (come l'inizio dei fermi).
- La preparazione è un fermo normale (`preparazione`, origine `rientro`): si vede nel calendario, si chiude in anticipo o si annulla come gli altri. Rientro registrato in ritardo: la preparazione parte da adesso (nessun blocco retroattivo); se è già trascorsa non nasce alcun fermo. I minuti applicati restano nel rientro anche se il fermo viene accorciato.
- `rientro_reale(uscita, rientri)`: il mezzo torna libero solo al primo rientro registrato dopo l'uscita; senza rientro è ancora fuori, qualunque sia la stima. Lo userà l'assegnazione dei mezzi (W-VEH-001), quando esisteranno le uscite.
- Un veicolo non attivo può comunque rientrare (è un fatto). Spunta dell'agenda e pulsante dell'app arriveranno in M08 con un nuovo valore di `source`.

### Evidenze

- Locale: `tests/test_rientri_veicoli_api.py` 5 passed, `tests/test_migrazione_0034.py` + `0033` 13 passed, architettura, inventario, permessi e integrità 60 passed insieme alle prove dei veicoli. `ruff` e `mypy` puliti. Contratto OpenAPI e tipi TS rigenerati.
- CI: NOT_RUN fino a `ci-ok`.

### Revisione DEC-26 (domain-architect, 2026-12-12)

Esito: nessun bloccante; 2 maggiori, 6 minori.

1. (maggiore) Rientro nel futuro non limitato dal DB: **corretto**, CHECK `occurred_at <= recorded_at + 5 minuti`; le prove API usano un orologio allineato al database (fixture `t0`) ed esercitano i vincoli temporali via API.
2. (maggiore) Rientro sbagliato o doppio invio permanente: **registrato come decisione aperta** (sotto). Prova del doppio invio aggiunta (oggi = due rientri).
3. (minore) Preparazione collegata non verificata: **corretto**, il trigger esige motivo `preparazione` e origine `rientro` dello stesso veicolo.
4. (minore) Limite delle 24 ore dal DB = 409: **corretto**, il vincolo `vehicle_operational_event_istanti` risponde 422 `rientro_non_valido`.
5. (minore) Prove mancanti: **aggiunte** (409 dal trigger con orologio indietro, 422 dal DB con orologio avanti, veicolo non attivo, doppio invio).
6. (minore) Nessuna voce nello storico del veicolo: **corretto**, nuova azione `rientro_registrato` in `vehicle_event` (vincoli della 0033 ricreati dalla 0034 e ripristinati dal downgrade); motivo `inizio_da_adesso` in audit se la preparazione è ritagliata.
7. (minore) Una query per rientro: **corretto**, `LEFT JOIN` nello storico.
8. (minore) `versione == "0034"` dopo `upgrade head`: lasciato come le altre prove di migrazione del repository (si aggiorna a ogni nuova migrazione).

### Decisione aperta (prima di W-VEH-001)

Rettifica di un rientro registrato per errore (veicolo sbagliato, doppio clic): oggi resta nello storico e la preparazione si chiude o si annulla dal fermo. Quando i rientri libereranno i mezzi (W-VEH-001) servirà un evento di rettifica (nuovo tipo, sola aggiunta) o una chiave di idempotenza: da decidere nel piano di W-VEH-001.

### Revisione del codice dell'hub (code-reviewer, 2026-12-17)

1 rilievo importante, **corretto**: se la lettura dei rientri falliva la pagina mostrava «Nessun rientro registrato.» e poteva indurre un secondo rientro; ora mostra un avviso (prova Vitest aggiunta). Minore corretto: «Invio in corso…» anche sul pulsante del rientro. Vitest dei veicoli 11 PASS, `tsc` pulito.
