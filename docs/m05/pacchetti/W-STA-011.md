# W-STA-011 — record di M05

## Piano

Data 2026-12-17, dopo W-STA-006, baseline 1.1 integra. Esito `hcm-plan`: **READY**, nessun TBD bloccante (TBD-05/14/20 non servono alla regola pura). Scelta dell'agente con la delega del titolare: DEC-82.

```yaml
stato: READY
work_key: W-STA-011
requisiti: [REQ-STA-011]
accettazione: [CA-STA-011-01]
riferimenti: [HCM-02:271-276, HCM-03:55 BR-RES-001, HCM-13:364, DoR M05 r.70, idoneita.py (W-STA-001, copertura GX-STA-001)]
perimetro_scrittura: ["backend/src/hcm_backend/idoneita.py", "backend/tests/test_idoneita_conferma.py", "docs/"]
prove_previste: [TV-STA-011 (dominio)]
tbd_bloccanti: []
rischi: ["deroga manuale a una qualifica mancante", "operatore multiqualificato contato due volte", "qualifica chiusa considerata valida"]
```

## Cosa copre

- `idoneita.verifica_conferma` e `verifica_sostituzione`: la squadra si conferma solo se copre tutti i posti con professionisti distinti e idonei e ogni assegnato occupa un posto; nessun parametro di deroga (provato anche sulla firma della funzione). Sostituto senza qualifica: `qualifica_mancante`.
- Già da W-STA-001: la ricerca per prestazione (`GET S/operators?service_id=`) propone solo gli idonei.
- **Residuo M06:** la conferma vera delle visite e la sostituzione dall'hub (CA-STA-011-01 completo). Nessuna API nuova in M05.

## Evidenze

- `tests/test_idoneita_conferma.py`: 3 passate (CA-STA-011-01 con sostituzione, nessuna deroga, non idonei, qualifica chiusa, non attivo, numero, multiqualificato). Con `test_idoneita*.py`: 21 passate. ruff e mypy puliti.
- CI: NOT_RUN fino a `ci-ok`.
