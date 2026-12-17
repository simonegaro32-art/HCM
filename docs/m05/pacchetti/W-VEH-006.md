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

## W-VEH-006 — evidenze e residui (parte server)

- Migrazione `0035_dotazioni_operatori`: `operator_equipment` come `operator_qualification` (RLS ENABLE+FORCE, FK composte, privilegi a colonne senza DELETE, trigger: tipo attivo all'inserimento e solo chiusura, una sola associazione aperta per tipo), `operator_event` con azione `dotazioni_aggiornate`, downgrade fail closed. Cataloghi: un tipo usato da un operatore conta in `used_by_operators`.
- `PUT S/operators/{id}/equipment` (If-Match, idempotente, 422 `dotazione_non_disponibile`); `equipment` nel dettaglio e nell'elenco; `missing_equipment` con `service_id` (alla data `on`), solo segnalazione; `type_active` marca un tipo richiesto ma disattivato. Funzione pura `idoneita.dotazioni_mancanti`.
- Locale: migrazioni 0009-0035, integrità, inventario, permessi, OpenAPI, architettura 360 PASS (3 SKIPPED broker = NOT_RUN); operatori, dotazioni, idoneità, cataloghi, trasferimenti 100 PASS; dopo la revisione 35 PASS sui file toccati. `ruff`, `mypy`, `tsc` puliti. CI: NOT_RUN fino a `ci-ok`.

### Revisione DEC-26 (domain-architect, 2026-12-17)

Esito OK, nessun bloccante.
1. (maggiore) CA-VEH-006-01 provato solo in parte: la **segnalazione** nella ricerca per prestazione è provata; il **controllo all'assegnazione** di una visita non esiste ancora (M06). Stato: CA-VEH-006-01 e TV-VEH-006 **parziali**, la parte assegnazione resta NOT_RUN e passa al pacchetto di M06 che assegna gli operatori alle visite (scelta dell'agente con delega del titolare, da riportare nel report G-M05).
2. (minore) `equipment` e `missing_equipment` opzionali nel contratto: **corretto**, ora obbligatori.
3. (minore) Tipo disattivato ancora richiesto: **corretto** con la strada a) di BR-EQP-003, resta segnalato con `type_active: false` (prova aggiunta).
4. (minore) `equipment` è oggi, `missing_equipment` alla data `on`: **documentato** nel contratto.
5. (minore) Conversioni 23505/23P01 → 409 e 23514 del trigger → 422 non provate via API: **residuo**, come per le qualifiche di W-STA-001; difficili da provocare senza iniezione di guasti.

## W-VEH-006 — hub (UI-RES-09, parte M05)

- Dettaglio dell'operatore: sezione «Dotazione standard» (tipi attivi, quelli assegnati e disattivati restano visibili e si tolgono, nessuna quantità). Elenco con prestazione: «Dotazione mancante: …» con «(tipo disattivato)», l'operatore non viene mai escluso.
- Revisione del codice (code-reviewer): 3 rilievi, **corretti**: tipo mostrato «disattivato» mentre il catalogo carica o non risponde (corretto anche per le qualifiche); frase «Nessun tipo nei cataloghi» durante il caricamento; prove del 422 reale `dotazione_non_disponibile` e del 409 con ricarica aggiunte.
- Locale: Vitest 272 PASS, `tsc` pulito, build PASS (prima della revisione). Playwright e prova contro il server reale: NOT_RUN.
