# W-STA-014 e W-STA-016 — record di M05

## Piano

Data 2026-12-17, partenza da `c1da4e1` (main dopo PR #129), branch `claude/project-thread-7xeqca`, baseline 1.1 integra. Esito `hcm-plan`: **READY** per entrambi. Nessun TBD bloccante: TBD-05 (codici di non fattibilità) chiuso in via provvisoria con D14 = DEC-80; TBD-14/20 non servono alle regole pure. Scelte prese dall'agente con la delega di piena autonomia del titolare del 2026-12-17.

```yaml
stato: READY
work_key: [W-STA-014, W-STA-016]
requisiti: [REQ-STA-014, REQ-STA-016]
accettazione: [CA-STA-014-01, CA-STA-016-01]
riferimenti: [HCM-02:292-297, HCM-02:306-311, HCM-03:38 BR-ORG-006, HCM-03:57 BR-RES-003, HCM-03:69-70 BR-IMP-002/003, HCM-03:126-128 BR-TIM-005/006/007, HCM-03:369 SC-03-02, HCM-03:377 SC-03-10, HCM-07:122 DAT-010, HCM-14:360-362 TV-STA-014/016, HCM-15:159 import concorrente, DoR M05 r.47 e r.67-68, parametri travel_buffer_* (DEC-63)]
perimetro_scrittura: ["backend/src/hcm_backend/fattibilita.py", "backend/tests/test_fattibilita.py", "backend/tests/test_turni_import_api.py", "docs/"]
prove_previste: [TV-STA-016 (dominio), TV-STA-014 (dominio), prova dell'import concorrente HCM-15:159]
tbd_bloccanti: []
rischi: ["visita spezzata o straordinario pianificato per aggirare il turno", "pausa attraversata da un viaggio", "import rifiutato per salvare il piano (vietato da BR-IMP-003)", "impegno confermato toccato in silenzio", "conferma dell'import e modifica manuale che si sovrascrivono"]
piano:
  - "fattibilita.verifica_entro_turno: occupazione (andata + margine, servizio, ritorno + margine) dentro UN segmento di lavoro; codici fissi D14"
  - "fattibilita.impatti_import: impegni del perimetro non più fattibili con i nuovi segmenti, conferma invariata, impegni mai modificati"
  - "prova dell'import concorrente con PostgreSQL: due conferme simultanee; conferma contro modifica manuale"
```

## Cosa copre in M05 e cosa no

- **W-STA-016:** validatore puro `fattibilita.verifica_entro_turno` (CA-STA-016-01, SC-03-02). Tutta l'occupazione, dalla partenza al rientro, sta in un solo segmento di lavoro; una pausa non si attraversa; nessun parametro di deroga (niente straordinario pianificato). Margine di viaggio dai parametri `travel_buffer_*` già esistenti (W-CFG-002). Anche la parte «rifiutare una nuova visita che termina dopo il turno includendo ritorno» di CA-STA-006-01 usa questo validatore.
- **W-STA-014:** l'import autorevole (perimetro sostituito, prevalenza, storico) c'è già da W-STA-003/015 (DEC-78). Qui si aggiunge la regola pura `fattibilita.impatti_import` (impegni non più fattibili dopo il nuovo import, conferma invariata, nulla modificato: BR-IMP-003) e la **prova dell'import concorrente** chiesta da HCM-15:159, residuo della revisione di W-STA-003.
- **Residuo M06:** in M05 non esistono visite né impegni degli operatori. Il collegamento alla conferma dell'import (alert, scenario di soluzione, «visita ancora confermata ma non fattibile» su una visita vera, SC-03-10) e l'uso del validatore nella proposta e nella conferma delle visite vanno con M06. CA-STA-014-01 e CA-STA-016-01 restano parziali fino ad allora e vanno riportati nel report G-M05.

## Evidenze

- `tests/test_fattibilita.py`: 7 passate (rientro oltre turno rifiutato ed entro turno ammesso, pause mai attraversate, lacuna del turno spezzato, nessun turno, margine proporzionale e limitato, sovrapposizione, impatti del turno ridotto con conferma invariata e perimetro).
- `tests/test_turni_import_api.py -k concorrente`: 2 passate con PostgreSQL 16 in locale (richieste HTTP vere lanciate insieme da due thread: doppia conferma = una sola revisione; conferma contro modifica manuale = una vince, l'altra 409, storico senza biforcazioni).
- `ruff`, `mypy` puliti. CI: NOT_RUN fino a `ci-ok`.
