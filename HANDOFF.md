# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2026-12-02 ~10:00 (Roma), sessione cloud Claude Code (riordino documentazione).
Decisioni e deroghe alla baseline: `docs/DECISIONI.md`. Piano d'azione approvato il 2026-12-02: fasi A riordino, B residui H0, C decisioni e firma H0, D M01.

```yaml
work_key: BOOT passo 6 + fase A del piano d'azione (riordino documentazione)
baseline_commit: 3b603f5        # commit iniziale su main
branch: claude/project-thread-djek2a   # PR di riordino; PR #1 (boot/harness-ci) da unire prima
worktree: null
requirements: []                # bootstrap: nessun REQ applicativo
acceptance: []
read_specs: [HCM-16 §16.3/16.5/16.7/16.8/16.9.1/16.13/16.14/16.18, HCM-07 DAT-003/DAT-019, HCM-04 SEC-POL-005]
implementation_state: IN_REVIEW
verification_state: PASS        # CI della PR #1 verde; prova a secco PR #2 rossa come atteso
changed_files: []
last_verified_commit: 7dbaac7   # il commit successivo (correzioni e verbali) deve avere ci-ok verde
checks:
  executed: [CI PR #1 run 46774317126 verde, CI PR #2 run 46774321609 rossa (atteso), smoke test S1-S6 e R1/R3/R5]
  not_run: [HT-04 worktree, HT-12, HT-13, HT-21]
  failed: [S6 strumento LSP non disponibile, S1/S3 hook non eseguiti in una cartella non trusted]
blocking_tbd: []
open_decisions:               # dettaglio in docs/DECISIONI.md
  - DEC-08 HT-15 senza branch protection (piano Free): accettare il residuo o valutare GitHub Pro
  - DEC-09 Condizioni del servizio AI, privacy dell'account e tetto di spesa (smoke test circa 2,34 USD)
  - DEC-10 Ruoli umani (HTBD-09): titolare revisore, sicurezza e rilascio
next_action: "Il titolare unisce la PR #1 e poi la PR di riordino (fase A). Poi (fase B), in una sessione cloud normale sul repo: verifica del contesto di avvio (Rilievo 1), strumento LSP (Rilievo 2) e HT-04; infine (fase C) decisioni DEC-08…10 e firma H0 (docs/boot/BOOT-10-11_Smoke_Test_e_Checklist_H0.md)."
```

## Stato BOOT (piano snellito in 6 passi)

| Passo | Contenuto | Stato |
|---|---|---|
| 1 | BOOT-01 integrità baseline | PASS (19/19, anche in CI) |
| 2 | Ambiente + CLI | Sostituito dalla scelta delle sessioni cloud Claude Code (2026-12-02) |
| 3 | Repo e CI | PASS: PR #1 verde in CI. Branch protection assente (residuo HT-15) |
| 4 | Configurazione minima | PASS con residui: Rilievi 1 e 2 in BOOT-10-11 |
| 5 | Prova a secco difetto RLS | PASS: PR #2 rossa in CI e chiusa senza unire |
| 6 | Smoke test + firma H0 | Smoke test eseguito (5/6 PASS); checklist H0 pronta; firma del titolare NOT_RUN |

## Come riprendere
1. Leggi questo file, `docs/DECISIONI.md`, `docs/boot/BOOT-04-05-09_Repo_CI_Configurazione.md` e `docs/boot/BOOT-10-11_Smoke_Test_e_Checklist_H0.md`.
2. Controlla PR aperte e CI: `gh api repos/simonegaro32-art/hcm/pulls?state=open`.
3. Nessuna PR si unisce con `ci-ok` rosso. Il merge è del titolare.
