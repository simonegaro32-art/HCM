# W-STA-009 — record di M05

## W-STA-009 — piano

Data 2026-12-12, commit di partenza `f2d1316` (branch di W-STA-007, PR #120), baseline 1.1. Esito `hcm-plan`: **READY**, nessun TBD bloccante, nessuna decisione del titolare necessaria.

```yaml
stato: READY
work_key: W-STA-009
requisiti: [REQ-STA-009]
accettazione: [CA-STA-009-01]
riferimenti: [HCM-02:257-262, HCM-03:55 BR-RES-001, HCM-09:641, HCM-14:355 TV-STA-009, HCM-14:563 GX-STA-009, DoR M05 §2 (solo prove: inventario schema e OpenAPI)]
perimetro_scrittura: [backend/tests/test_idoneita.py, backend/tests/test_operatori_api.py, docs/m05/]
prove_previste: [TV-STA-009, GX-STA-009]
tbd_bloccanti: []
rischi: [una futura colonna o parametro di preferenza introdotto senza decisione: le prove d'inventario lo bloccano]
```

Piano: nessun codice applicativo (il modello non ha preferenze né zone). Si aggiungono prove che lo fissano: (1) l'oracolo di idoneità guarda solo identità, stato e qualifiche; (2) operatori con lo stesso profilo hanno lo stesso esito e la copertura non dipende dall'ordine; (3) nessuna colonna delle tabelle delle risorse e nessun parametro o campo delle rotte operatori e trasferimenti parla di preferenze, zone o territori.

## W-STA-009 — evidenze e residui

Implementazione: IMPLEMENTED (solo prove). Verifica CI (`ci-ok`): NOT_RUN fino alla PR.

| Prova | Esito |
|---|---|
| `test_idoneita.py::test_sta_009_il_profilo_di_idoneita_non_ha_preferenze_ne_zone` (campi esatti di `ProfiloOperatore` e `QualificaOperatore`) | PASS |
| `test_idoneita.py::test_sta_009_stesso_profilo_qualifiche_stesso_esito_in_ogni_ordine` (GX-STA-009: 5 operatori gemelli, tutte le 120 permutazioni) | PASS |
| `test_operatori_api.py::test_sta_009_nessuna_preferenza_ne_zona_nello_schema_ne_nell_openapi` (TV-STA-009: colonne di `operator`, `operator_qualification`, `operator_event`, `operator_site_assignment`, `operator_transfer_request`; parametri e campi delle rotte operatori, richieste e candidati) | PASS (PostgreSQL 16 locale) |
| `ruff check`, `ruff format --check`, `mypy` | PASS |
| Suite completa | NOT_RUN in locale (solo prove aggiunte, nessun sorgente cambiato): fa fede la CI |

### Residui

- GX-STA-009 parla di «costo e fattibilità»: il costo della selezione arriva con il pianificatore (M06); oggi si prova che l'esito non dipende dall'ordine né da preferenze. Da riprendere in M06 con la funzione di costo.
- La priorità territoriale urgente (HCM-02:261) è una strategia operativa, non una preferenza: fuori da M05.
