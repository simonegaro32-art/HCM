# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2026-12-17 (Roma), fine dell'ondata 4 di M05 (regole del turno).
Decisioni e deroghe alla baseline: `docs/DECISIONI.md` (DEC-01…82). Record di M05: `docs/m05/README.md`.

```yaml
work_key: M05-ondata-4   # W-STA-014 -> W-STA-016 -> W-STA-006 -> W-STA-011, CHIUSA lato codice
milestone: M05
baseline_commit: c1da4e1        # main dopo PR #129
branch: claude/project-thread-7xeqca
pr: "#130 (W-STA-016 + W-STA-014) e la PR successiva (W-STA-006 server e hub, W-STA-011, questo HANDOFF): da unire con ci-ok verde"
requirements: [REQ-STA-014, REQ-STA-016, REQ-STA-006, REQ-STA-011]
acceptance: [CA-STA-014-01, CA-STA-016-01, CA-STA-006-01, CA-STA-011-01]   # tutti parziali fino a M06 (visite)
implementation_state: IMPLEMENTED   # regole pure (fattibilita.py, idoneita.verifica_conferma), sforamenti server e hub
verification_state: NOT_RUN         # fino al ci-ok delle due PR; CA completi solo con le visite di M06
changed_files: [backend/src/hcm_backend/fattibilita.py, backend/src/hcm_backend/sforamenti.py, backend/src/hcm_backend/idoneita.py, backend/src/hcm_backend/migrations/versions/0040_sforamenti.py, backend/src/hcm_backend/main.py, backend/openapi.json, packages/api-types/schema.d.ts, frontend/src/operatori/Sforamenti.tsx, frontend/src/operatori/Dettaglio.tsx, frontend/src/operatori/api.ts, frontend/test/unit/, backend/tests/, docs/DECISIONI.md, docs/m05/, HANDOFF.md]
last_verified_commit: null          # ci-ok non ancora verde su nessun commit dell'ondata
checks:
  executed: ["W-STA-006: revisione DEC-26 (1 bloccante, 3 maggiori, 8 minori: tutti corretti o dichiarati in DEC-81)", "locale con PostgreSQL 16: test_fattibilita 7, test_turni_import_api -k concorrente 2, migrazione 0040 (4 test), test_sforamenti_api 6, test_idoneita* 21, migrazioni 0038/0039, inventario isolamento, openapi, tenant_ast PASS", "harness 118, Vitest 288, tsc, build, Playwright 12 PASS (HCM_CHROMIUM=/opt/pw-browsers/chromium)"]
  not_run: [ci-ok delle due PR, suite backend completa in locale (solo in CI), Android]
  failed: ["compose-integration della PR #130 al primo giro: avvio dei container fallito (esterno), rilanciato"]
blocking_tbd: []
open_decisions: ["Motivi provvisori (fermo veicoli, 'non attivo' operatori, sforamenti) e limiti provvisori (import 2 MB/5.000 righe/24 ore/120 caratteri; sforamenti 72 ore, 3 giorni, 36 ore) da confermare in blocco col titolare", "Codici di non fattibilità D14 (DEC-80) provvisori: TBD-05 resta aperto", "CA-VEH-006/008, CA-STA-014/016/006/011 parziali (visite e assegnazioni in M06), da riportare nel report G-M05", "Rettifica per aggiunta degli sforamenti (M08)", "Pulizia periodica delle anteprime di import abbandonate (TBD-11/12)"]
residui_harness: ["Nei thread cloud hook e permission di .claude/settings.json non girano: perimetro come regola scritta più CI", "backend-checks: limite 25 minuti (DEC-71); con ondata 4 il job dura circa 25 minuti, da tenere d'occhio", "android-build: npm audit signatures può fallire 3 volte di fila con EMISSINGSIGNATUREKEY (DEC-68); un rilancio dei job falliti basta", "compose-integration: l'avvio dei container può fallire (exit 255) per cause esterne; un rilancio dei job falliti basta", "frontend-checks: due test Vitest con tempi stretti (sessioniDispositivi, operatori) a volte falliscono sotto carico in CI e passano al rilancio", "test locali: PostgreSQL usa e getta come utente postgres, avviato con -o \"-p 5433 -k /tmp -c listen_addresses=localhost\", HCM_PG_ADMIN_DSN=postgresql://postgres@localhost:5433/postgres; mai due pytest in parallelo", "Playwright locale: HCM_CHROMIUM=/opt/pw-browsers/chromium", "test_tenant_ast: l'origine di transazione_async deve essere un nome semplice (es. sessione = sede.sessione)"]
deadlines: []
uso:
  modello: claude-opus-5-5
  sessioni: 1 (thread «Sviluppare M05 ondata 4», 17/12)
  run_ci: non misurati
  limite_raggiunto: no
  token: non misurati
next_action: "1) Se le PR dell'ondata 4 non sono unite: unirle con ci-ok verde (python3 scripts/hcm_merge_pr.py <n>). 2) Ondata 5 di M05 in un THREAD NUOVO: W-VEH-001 -> W-VEH-003 -> W-VEH-004 -> W-STA-008 (DoR docs/m05/01_DoR_M05.md, D16 e D17 con le consigliate per la delega del titolare del 17/12, registrate in DECISIONI). Le regole di fattibilità (fattibilita.py, DEC-80) e di conferma (idoneita.verifica_conferma, DEC-82) servono alle occupazioni. Leggere HANDOFF, DECISIONI, docs/m05/README.md e la DoR."
```

## Stato M01

| # | Consegna | Stato |
|---|---|---|
| 1 | Record, riesame baseline/TBD, stima, piano Git, rischi | IMPLEMENTED (PR #10) |
| 2 | DoR e contratti dei 15 W di M02 | IMPLEMENTED (PR #11) |
| 3 | Piano CI e dati sintetici; DEC-15…19 | IMPLEMENTED (PR #12) |
| 4 | HT-13 e HT-21 | PASS (PR #13) |
| 5 | Report G-M01 | PASS con residui, firmato dal titolare il 2026-12-02 (PR #14) |

## Stato BOOT (piano snellito in 6 passi)

| Passo | Contenuto | Stato |
|---|---|---|
| 1 | BOOT-01 integrità baseline | PASS (19/19, anche in CI) |
| 2 | Ambiente + CLI | Sostituito dalla scelta delle sessioni cloud Claude Code (2026-12-02) |
| 3 | Repo e CI | PASS: PR #1 verde in CI. Branch protection assente (residuo HT-15 accettato, DEC-08) |
| 4 | Configurazione minima | PASS; residuo hook nei thread accettato (DEC-12), pyright-lsp revocato (DEC-13) |
| 5 | Prova a secco difetto RLS | PASS: PR #2 rossa in CI e chiusa senza unire |
| 6 | Smoke test + firma H0 | Smoke test 5/6 PASS; HT-04 PASS dopo DEC-11; **H0 PASS**, firmato il 2026-12-02 |

## Come riprendere
1. Leggi questo file, `docs/DECISIONI.md` e l'indice della milestone in corso (`docs/m05/README.md`); poi solo il record del pacchetto su cui lavori (`docs/m05/pacchetti/W-xxx.md`). I documenti di BOOT (`docs/boot/`) e delle milestone chiuse (`docs/m01/`, `docs/m02/`) si aprono solo se servono per un riferimento preciso.
2. Controlla PR aperte e CI: `gh api repos/simonegaro32-art/hcm/pulls?state=open`.
3. Nessuna PR si unisce con `ci-ok` rosso. Merge dell'agente solo con `scripts/hcm_merge_pr.py`; PR di governance e pubblicazione finale del titolare (DEC-14).
