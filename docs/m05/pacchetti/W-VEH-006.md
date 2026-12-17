# W-VEH-006 — record di M05

## W-VEH-006 — piano

Data 2026-12-17, sopra W-VEH-007 (migrazione 0034), baseline 1.1 integra. Esito `hcm-plan`: **READY**, scelte in DEC-76. TBD-14/18/19 (occupazioni, rientri, GPS) non servono: questa parte non tocca i mezzi.

```yaml
stato: READY
work_key: W-VEH-006
requisiti: [REQ-VEH-006]
accettazione: [CA-VEH-006-01]
riferimenti: [HCM-02:350-355, HCM-03:39 BR-ORG-007, HCM-03:85-87 BR-EQP-001/003, HCM-06:149 MAT-010, HCM-07:143 operator_equipment, HCM-07:149 DAT-011, HCM-08:119, HCM-09:172 UI-RES-09, HCM-14:368 TV-VEH-006, DoR M05 §2 punto 8, DEC-67, DEC-76]
perimetro_scrittura: ["backend/src/hcm_backend/migrations/versions/0035_dotazioni_operatori.py", "backend/src/hcm_backend/operatori.py", "backend/src/hcm_backend/idoneita.py", "backend/src/hcm_backend/cataloghi.py", "backend/src/hcm_backend/main.py", "backend/tests/", "backend/openapi.json", "packages/api-types/schema.d.ts", "frontend/src/operatori/", "frontend/test/unit/", "docs/m05/"]
prove_previste: [TV-VEH-006, CA-VEH-006-01, INT-16, L04 migrazione e inventario, L05 OpenAPI, L07 hub]
tbd_bloccanti: []
rischi: ["dotazione mancante che esclude l'operatore (deve solo segnalare)", "tipo di dotazione disattivato ancora assegnabile", "dotazione di un'altra azienda", "storico cancellato", "funzioni di inventario (quantità, seriali, veicolo)"]
piano:
  - "0035: operator_equipment come operator_qualification (valid_from/valid_to per giorni della sede, origin 'standard', FK composte, una sola associazione aperta per tipo, trigger: tipo attivo all'inserimento), RLS ENABLE+FORCE, privilegi minimi, downgrade fail closed; dipendenze dei cataloghi estese (un tipo usato non si cancella)"
  - "PUT S/operators/{id}/equipment sostituisce l'insieme (permesso e ambito come le qualifiche), evento operatore 'dotazioni_aggiornate'; il dettaglio e l'elenco mostrano le dotazioni aperte"
  - "GET S/operators?service_id=: per ogni operatore missing_equipment = tipi richiesti dalla revisione corrente della prestazione e non posseduti; nessun filtro; funzione pura dotazioni_mancanti"
  - "hub UI-RES-09 (parte M05): dotazione standard nel dettaglio dell'operatore, avviso «Dotazione mancante» nella ricerca per prestazione"
```
