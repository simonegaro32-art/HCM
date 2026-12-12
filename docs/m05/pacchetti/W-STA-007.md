# W-STA-007 — record di M05

## W-STA-007 — piano

Data 2026-12-12, commit di partenza `a159242` (branch `claude/w-sta-007-guida`, da `claude/w-sta-002-trasferimenti`), baseline 1.1. Esito `hcm-plan`: **READY**, nessun TBD bloccante. Scelta del titolare D6 (DoR §4.1, opzione a): tutti guidano per default; A o D segnano «non autorizzato alla guida» con storico. Nessun modulo patenti, nessuna scadenza, nessuna preferenza.

```yaml
stato: READY
work_key: W-STA-007
requisiti: [REQ-STA-007]
accettazione: [CA-STA-007-01]
riferimenti: [HCM-02:243-248, HCM-03:59 BR-RES-005, HCM-07:134, HCM-14:353 TV-STA-007, HCM-14:562 GX-STA-007, DoR M05 §4.1 D6, backend/src/hcm_backend/idoneita.py, backend/src/hcm_backend/operatori.py (driving_eligible, W-STA-001)]
perimetro_scrittura: ["backend/src/hcm_backend/idoneita.py", "backend/src/hcm_backend/operatori.py", "backend/src/hcm_backend/main.py", "backend/tests/test_idoneita.py", "backend/tests/test_operatori_api.py", "backend/openapi.json", "packages/api-types/schema.d.ts", "docs/m05/"]
prove_previste: [TV-STA-007, GX-STA-007, CA-STA-007-01]
tbd_bloccanti: []
rischi: ["un futuro W-VEH-003 che non usi l'oracolo unico renderebbe conducente un non autorizzato", "confusione fra abilitazione aziendale e preferenza personale"]
piano:
  - "idoneita.puo_guidare(profilo, autorizzato): attivo E autorizzato, nessun altro criterio; oracolo unico del conducente"
  - "GET S/operators?driving_eligible=true|false (facoltativo): stesso predicato in SQL; true = solo chi puo fare il conducente"
  - "nessuna modifica di schema (driving_eligible e lo storico esistono dalla 0031): nessuna migrazione, nessun rollback da analizzare"
  - "prove: unita su puo_guidare, API (idonei identici con e senza guida, non autorizzato mai conducente, storico), inventario colonne e OpenAPI senza preferenze"
```

### Scelte

- Il filtro `driving_eligible` non contrasta con il CA: il CA vieta filtri per *preferenza* di guida e chiede che chi non e autorizzato dall'azienda non sia reso disponibile come conducente; il filtro e sull'abilitazione aziendale (campo gia esistente) ed e facoltativo. Il filtro di idoneita alla prestazione (`service_id`) non lo usa.
- `driving_eligible=false` e il complemento di `true` (non attivo oppure non autorizzato), cosi i due insiemi sono sempre disgiunti ed esaustivi.
- Nessuna modifica al frontend: l'etichetta e il campo esistono da W-STA-001.

## W-STA-007 — evidenze e residui

Implementazione: IMPLEMENTED (server). Revisione DEC-26 e CI (`ci-ok`): NOT_RUN.

| Prova | Esito |
|---|---|
| `ruff check`, `ruff format --check`, `mypy` (206 file) | PASS |
| `python -m hcm_backend.openapi --check openapi.json` (dopo `--write`: nuovo parametro `driving_eligible`), `npm run genera-tipi` | PASS |
| `tests/test_idoneita.py`: `puo_guidare` (attivo x autorizzato), guida indipendente dall'idoneita alla prestazione | PASS |
| `tests/test_operatori_api.py`: TV-STA-007/GX-STA-007 (idonei identici con e senza guida, non autorizzato mai conducente, non attivo mai conducente, storico `guida_modificata`, 422 su valore non booleano); nessuna colonna o parametro o schema di preferenza (DB e OpenAPI) | PASS |
| `test_operatori_api.py`, `test_idoneita.py`, `test_trasferimenti_api.py` | PASS (54 prove) |
| Suite completa del backend (PostgreSQL 16 usa e getta, ruolo applicativo non proprietario e senza BYPASSRLS) | PASS (1765 passed, 20 skipped senza broker) |
| `scripts/check_baseline.sh`, `tests/harness` | PASS |
| Prove con broker, revisione DEC-26, CI (`ci-ok`), Vitest (frontend invariato) | NOT_RUN |

### Residui

- Il ruolo di conducente su veicoli ed equipaggi arriva con W-VEH-003 (ondata 2 e 5): deve usare `puo_guidare`; oggi non esiste un conducente reale.
- Prove con broker: NOT_RUN in locale.

### Revisione

Revisione dell'agente principale sul diff (filtro in sola lettura, nessuna migrazione, nessun dato nuovo esposto; la DoR non richiede DEC-26 per W-STA-007): nessun rilievo. Il predicato SQL coincide con `puo_guidare`; `service_id` non dipende dalla guida.
