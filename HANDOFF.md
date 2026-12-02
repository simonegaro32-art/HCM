# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2026-12-02 ~01:10 (Roma), sessione cloud Claude Code.

```yaml
work_key: BOOT passi 3-6 del piano snellito
baseline_commit: 3b603f5        # commit iniziale su main
branch: boot/harness-ci         # PR #1, da unire dal titolare se ci-ok è verde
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
open_decisions:
  - HT-15 senza branch protection (piano Free): accettare il residuo o valutare GitHub Pro
  - Condizioni del servizio AI e costi (smoke test circa 2,34 USD)
next_action: "Il titolare rivede e unisce la PR #1 se ci-ok è verde. Poi, in una sessione cloud normale sul repo: verifica del contesto di avvio (Rilievo 1), strumento LSP (Rilievo 2) e HT-04; infine decisione su HT-15 e firma H0 (docs/boot/BOOT-10-11_Smoke_Test_e_Checklist_H0.md)."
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
1. Leggi questo file, `docs/boot/BOOT-04-05-09_Repo_CI_Configurazione.md` e `docs/boot/BOOT-10-11_Smoke_Test_e_Checklist_H0.md`.
2. Controlla PR aperte e CI: `gh api repos/simonegaro32-art/hcm/pulls?state=open`.
3. Nessuna PR si unisce con `ci-ok` rosso. Il merge è del titolare.
