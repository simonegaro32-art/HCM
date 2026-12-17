# W-VEH-008 — record di M05

## W-VEH-008 — piano

Data 2026-12-12, dopo W-VEH-002 (PR #122), baseline 1.1 integra. Esito `hcm-plan`: **READY**, nessun TBD bloccante (TBD-14/18/19 riguardano occupazioni dei mezzi, rientri e GPS: W-VEH-001/007, M07).

```yaml
stato: READY
work_key: W-VEH-008
requisiti: [REQ-VEH-008]
accettazione: [CA-VEH-008-01]
riferimenti: [HCM-02:366-369, HCM-03:38 BR-ORG-006, HCM-03:83 BR-VEH-005, HCM-03:392 SC-03-25, HCM-06:300-309 §11, HCM-07:149 DAT-011, HCM-14:370 TV-VEH-008, HCM-15:436, DoR M05 §2]
perimetro_scrittura: ["backend/src/hcm_backend/veicoli_impatti.py", "backend/tests/test_veicoli_impatti.py", "docs/m05/"]
prove_previste: [TV-VEH-008 (parte di dominio)]
tbd_bloccanti: []
rischi: ["regola di conflitto diversa dall'oracolo di disponibilita", "modifica o cancellazione silente di impegni confermati", "alternative di un'altra sede"]
piano:
  - "veicoli_impatti.impegni_in_conflitto: impegni non piu eseguibili, con lo stesso predicato di veicoli.disponibile; lista nuova ordinata, impegni mai modificati"
  - "veicoli_impatti.veicoli_alternativi: fino a tre veicoli della sede liberi per tutto l'impegno, ordine stabile per codice; sono proposte da approvare"
  - "prove pure TV-VEH-008: conflitto evidente, adiacenza, blocco senza fine, veicolo non attivo, alternative al massimo tre"
```

### Cosa copre in M05 e cosa no

- **Già fatto da W-VEH-002:** l'amministrativo registra subito l'indisponibilità, anche su un veicolo già prenotato, senza `If-Match` e senza guardare le visite (UI-RES-07, BR-VEH-005 «registrati immediatamente»); la disponibilità si aggiorna nello stesso istante (calendario e filtro `available`, stessa regola dell'oracolo).
- **Questa PR:** le regole pure del «conflitto evidente» e delle «alternative da approvare» (al massimo tre, HCM-06 §11), costruite sull'oracolo `veicoli.disponibile` così la prenotazione, la disponibilità e il conflitto non possono divergere. Nessun impegno viene toccato: niente cambio silente, niente cancellazione automatica (BR-VEH-005, BR-ORG-006).
- **Residuo:** in M05 non esistono ancora prenotazioni di veicoli (occupazioni: W-VEH-001, ondata 5) né visite confermate (M06). Il collegamento delle regole alla registrazione (alert, elenco dei conflitti nella risposta e nell'hub, scenari da approvare) e la prova con un veicolo davvero prenotato (CA-VEH-008-01 completa, SC-03-25) vanno con W-VEH-001 e M06. Nessuna modifica all'hub in questa PR.

### Evidenze

- `python -m pytest -q tests/test_veicoli_impatti.py`: 4 passed (locale). `ruff` e `mypy` puliti sul modulo.
- CI: NOT_RUN fino a `ci-ok`.
