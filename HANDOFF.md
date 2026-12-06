# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2026-12-06 ~21:00 (Roma), sessione cloud Claude Code (M03: W-SEC-009 unita, W-SEC-005 in PR #73).
Decisioni e deroghe alla baseline: `docs/DECISIONI.md` (DEC-01…37). Record di M01: `docs/m01/README.md`.

```yaml
work_key: W-LIF-008             # ondata 3 di M03
milestone: M03
baseline_commit: f8f1f9c     # main dopo PR #73 (W-SEC-005)
branch: claude/project-thread-20xlia
pr: 74
requirements: [REQ-LIF-008]
acceptance: [CA-LIF-008-01]
implementation_state: IN_REVIEW
verification_state: NOT_RUN     # locale: 929 test backend verdi; manca ci-ok; cambio visita NOT_RUN fino a M06
changed_files: [backend/src/hcm_backend/{recupero,posta,autenticazione,account,main,config,permessi,avvisi}.py, migrations/versions/0013_recupero_accesso.py, backend/tests/*, backend/openapi.json, packages/api-types/schema.d.ts, docs/DECISIONI.md (DEC-38), docs/m03/README.md, HANDOFF.md]
checks:
  executed: ["W-SEC-005 unita (PR #73)", "W-LIF-008: revisione indipendente (2 importanti corretti con L7)", "W-SEC-009 unita (PR #68)", "DEC-37 graphify (PR #70), DEC-39 strumenti (PR #72)", "W-SEC-005: revisione indipendente (0 bloccanti, 5 importanti corretti, minori corretti o registrati come residui), controlli locali verdi"]
  not_run: [ci-ok su PR #73, prova del difetto RLS sulle colonne nuove, prove su browser e dispositivo, staging (DEC-17)]
  failed: []
blocking_tbd: []   # TBD-22/25 provvisori, non bloccanti
open_decisions: ["W-SEC-005: valori provvisori (link 30 min, 3 invii/ora, TOTP richiesto nel recupero) in docs/m03/README.md", "W-SEC-006: un deny su account.*.gestire toglie anche la chiusura delle sessioni? (scheda 2026-12-06)", "W-SEC-009: valori provvisori D2-D8 in docs/m03/README.md da confermare prima del PASS"]
residui_harness: ["graphify: aggiungere uv tool install graphifyy==0.9.127 allo script di configurazione dell'ambiente cloud (impostazione del titolare); senza, gli hook graphify restano inattivi"]
deadlines: ["2026-12-20: scadono le eccezioni npm audit dell'app (cross-spawn): aggiornare Expo tra il 12 e il 20 dicembre"]
uso:
  modello: claude-opus-5-5
  sessioni: 1 (thread M03, sostituto)
  run_ci: non misurati
  limite_raggiunto: no
  token: non misurati
next_action: "Unire la PR #74 con ci-ok verde; poi W-HIS-001 (immutabilità: trigger append-only e rettifica)."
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
1. Leggi questo file, `docs/DECISIONI.md`, `docs/boot/BOOT-04-05-09_Repo_CI_Configurazione.md` e `docs/boot/BOOT-10-11_Smoke_Test_e_Checklist_H0.md`.
2. Controlla PR aperte e CI: `gh api repos/simonegaro32-art/hcm/pulls?state=open`.
3. Nessuna PR si unisce con `ci-ok` rosso. Merge dell'agente solo con `scripts/hcm_merge_pr.py`; PR di governance e pubblicazione finale del titolare (DEC-14).
