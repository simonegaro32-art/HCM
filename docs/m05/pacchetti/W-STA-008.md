# W-STA-008 — record di M05

## Piano

Data 2026-12-17, dopo W-VEH-004, baseline 1.1 integra. Esito `hcm-plan`: **READY**; TBD-06 (oracoli del motore) e la tolleranza di CON-04 restano aperti ma non bloccano una regola di confronto pura con la tolleranza passata dal chiamante (D17). Scelte dell'agente con la delega del titolare: DEC-84.

```yaml
stato: READY
work_key: W-STA-008
requisiti: [REQ-STA-008]
accettazione: [CA-STA-008-01]
riferimenti: [HCM-02:250-255, HCM-03:113 BR-REC-002, HCM-03:172 BR-OPT-003, HCM-03:376 SC-03-09, HCM-06:204 MAT-015, HCM-06:206-212 MAT-016, HCM-06:380-381 MT-21/22, HCM-13:361, HCM-14:354, DoR M05 r.74 e r.114 (D17)]
perimetro_scrittura: ["backend/src/hcm_backend/continuita.py", "backend/tests/test_continuita.py", "docs/"]
prove_previste: [TV-STA-008 (dominio)]
tbd_bloccanti: []
rischi: ["continuità che compra copertura", "tolleranza economica inventata", "pesi scalari che invertono la gerarchia", "continuità contata sul mezzo o sull'orario"]
```

## Cosa copre

- `continuita.migliore_generale`: ordine lessicografico esplicito (validità, urgenti, coperte, costo, continuità, id): la continuità decide solo a parità dei criteri precedenti.
- `continuita.migliore_ricorrenza`: a pari urgenti e coperte, la più continua entro costo minimo + epsilon, poi la meno costosa; epsilon obbligatorio, senza valore predefinito (CON-04 TBD).
- `continuita.continuita`: occorrenze assegnate all'operatore di riferimento (solo l'operatore conta).
- **Residuo M06:** uso nel motore, scelta dell'operatore di riferimento e della tolleranza (TBD-06, CON-04).

## Evidenze

- `tests/test_continuita.py`: 5 passate. ruff e mypy puliti.
- CI: NOT_RUN fino a `ci-ok`.
