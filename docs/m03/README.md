# M03 — Sicurezza e multitenancy: record di milestone

Record datato (HCM-15 §9). Stato del lavoro corrente: [`HANDOFF.md`](../../HANDOFF.md). DoR e ordine dei 22 pacchetti: [01_DoR_M03.md](01_DoR_M03.md).

| Campo | Valore |
|---|---|
| Milestone | M03 — Sicurezza e multitenancy (HCM-15 §M03, r.121–133) |
| Prerequisiti | G-M02 firmato il 2026-12-03 |
| Avvio | 2026-12-03, ondata 1 (W-ARC-005) |
| Ambiente | Solo locale e CI, nessun provider (D-M03-01, consigliata; in attesa di conferma del titolare) |
| Revisione baseline | 1.1, integrità OK sul commit `4632a77` |

## Pacchetti

| Ondata | W | Issue | Stato implementazione | Stato verifica |
|---|---|---|---|---|
| 1 | W-ARC-005 Isolamento multi-tenant | — | NOT_STARTED | NOT_RUN |
| 1 | W-SEC-002 Account | — | NOT_STARTED | NOT_RUN |
| 1 | W-SEC-001 RBAC e permessi individuali | — | NOT_STARTED | NOT_RUN |
| 1 | W-LIF-007 Ruoli e autorizzazioni | — | NOT_STARTED | NOT_RUN |
| 2 | W-SEC-003, W-SEC-004, W-SEC-006, W-SEC-005 | — | NOT_STARTED | NOT_RUN |
| 3 | W-SEC-009, W-LIF-008, W-HIS-001 | — | NOT_STARTED | NOT_RUN |
| 4 | W-HUB-016 | — | NOT_STARTED | NOT_RUN |
| 5 | W-APP-011, W-OFF-003, W-OFF-001, W-OFF-002, W-SEC-007, W-SEC-012 | — | NOT_STARTED (attende D-M03-02…04) | NOT_RUN |
| 6 | W-SEC-008, W-HIS-003, W-HIS-002, W-SEC-011 | — | NOT_STARTED | NOT_RUN |

## W-ARC-005 — piano (hcm-plan)

```yaml
stato: READY
work_key: W-ARC-005
milestone: M03
baseline_commit: 4632a77
requisiti: [REQ-ARC-005]
accettazione: [CA-ARC-005-01]
riferimenti:
  - HCM-02:1334-1339 (REQ e CA-ARC-005-01); HCM-02:1846 (INT-16)
  - HCM-15:121-131,391
  - HCM-04:151-171 (SEC-POL-004..007), 417,420,430,431 (SV-01, SV-04, SV-14, SV-15)
  - HCM-07:24 (DAT-003 FK composte), 58-61 (DAT-007 tenant e site), 373 (DAT-019)
  - HCM-08:19,23 (API-002, API-004)
  - HCM-10:21,106,110 (INF-002, INF-010, INF-011)
  - HCM-05:390-392,400 (ARCH-VAL-005/006/007/015)
  - HCM-14:46-52 (TST-004), 194-215 (TST-019, ST-01..18), 506 (TV-ARC-005), 671 (rimozione policy in CI)
  - backend/src/hcm_backend/migrations/versions/0001_integrita_tecnica.py:22,67-75; 0005_ruoli.py:25-31
  - backend/src/hcm_backend/integrity.py:44-46; jobs.py:124,180,219,239; realtime.py:89,115,182-200; allegati.py:156-158; cache.py:5-7
  - tests/rls/test_rls_isolation.py:37-87; tests/rls/fixture_schema.sql:41-43
  - docs/m02/README.md:258,451,470
perimetro_scrittura:
  - backend/src/hcm_backend/
  - backend/src/hcm_backend/migrations/versions/0006_*.py
  - backend/tests/
  - tests/fixtures/
  - tests/rls/ (solo aggiunte)
  - infrastructure/compose/postgres/01_ruoli.sh (ruolo di manutenzione)
  - docs/m03/
prove_previste:
  - TV-ARC-005 / CA-ARC-005-01 (HCM-14:506)
  - TST-019 matrice negativa, parte tenant; ST-01, ST-03, ST-10; SV-04, SV-14; ARCH-VAL-005, ARCH-VAL-015
  - inventario automatico sullo schema reale migrato (RLS forzata, policy USING e WITH CHECK, FK composte, ruoli senza BYPASSRLS)
  - code, oggetti, cache, WS/outbox e push finto senza fuga tra aziende
  - API con autenticatore di prova lato server; errore uniforme problem+json
  - generatore sintetico deterministico
  - PR sintetica che rimuove una policy: CI rossa, chiusa senza unire
tbd_bloccanti: []
rischi:
  - default privileges di 0005 danno UPDATE/DELETE al runtime: registro aziende in sola lettura per il runtime
  - registro aziende non tenant-scoped: policy che mostra al runtime solo la propria azienda
  - ruolo di manutenzione: alternativa A (NOBYPASSRLS, itera le aziende impostando il contesto), nessuna policy speciale
  - set_config fuori transazione: un solo helper che lo rifiuta
  - API completa da ripetere con sessioni vere dopo W-SEC-004: oggi verifica parziale
piano:
  1. Issue, branch, controllo baseline
  2. Migrazione 0006: registro tenant e site con RLS; FK verso tenant sulle tabelle tec_*; downgrade
  3. Ruolo di manutenzione (alternativa A) per relay e riconcilia su tutte le aziende
  4. Modulo unico di contesto tenant, adottato da integrity, jobs, realtime e allegati
  5. Errori fuori azienda uniformi (problem+json)
  6. Generatore sintetico in tests/fixtures/ (2 aziende, 2 sedi ciascuna, nomi omonimi)
  7. Inventario automatico RLS sullo schema reale
  8. Suite negativa cross-tenant (DB, API, code, oggetti, cache, WS/outbox, push finto, pool riusato)
  9. PR sintetica senza una policy: CI rossa, chiusa senza unire
  10. hcm-verify, /security-review, revisione indipendente di domain-architect
  11. Residui e stato in docs/m03/, HANDOFF.md, merge con scripts/hcm_merge_pr.py
```
