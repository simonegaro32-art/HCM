# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2026-12-02 ~10:15 (Roma), sessione cloud Claude Code (fase B: residui prima di H0).
Decisioni e deroghe alla baseline: `docs/DECISIONI.md`. Piano d'azione approvato il 2026-12-02: fasi A riordino (fatta), B residui H0 (eseguita, esiti FAIL), C decisioni e firma H0, D M01.

```yaml
work_key: BOOT passo 6, fase B (Rilievo 1, Rilievo 2, HT-04)
baseline_commit: 3b603f5        # commit iniziale su main
branch: claude/project-thread-bmrr7g   # PR della fase B; partenza da main 4f02963
worktree: null
requirements: []                # bootstrap: nessun REQ applicativo
acceptance: []
read_specs: [HCM-16 §16.3/16.7.1/16.18]
implementation_state: IN_REVIEW
verification_state: FAIL        # i tre residui sono stati eseguiti e nessuno è PASS
changed_files: [HANDOFF.md, docs/DECISIONI.md, docs/boot/README.md, docs/boot/BOOT-10-11_Smoke_Test_e_Checklist_H0.md]
last_verified_commit: null      # il commit di questa PR deve avere ci-ok verde
checks:
  executed: [Rilievo 1 (thread, claude -p con e senza --settings, script diretti), Rilievo 2 (plugin installato, strumento e diagnostica), HT-04 (backend-data in worktree), test harness]
  not_run: [HT-04 con HK-02 corretto (negato dal classificatore della sessione), HT-12, HT-13, HT-21]
  failed: [Rilievo 1 hook non caricati nei thread di progetto, Rilievo 2 strumento LSP assente, HT-04 HK-02 blocca .claude/worktrees/]
blocking_tbd: []
open_decisions:               # dettaglio in docs/DECISIONI.md
  - DEC-08 HT-15 senza branch protection (piano Free): accettare il residuo o valutare GitHub Pro
  - DEC-09 Condizioni del servizio AI, privacy dell'account e tetto di spesa (smoke test circa 2,34 USD)
  - DEC-10 Ruoli umani (HTBD-09): titolare revisore, sicurezza e rilascio
  - DEC-11 Autorizzare la correzione di HK-02 per i worktree degli agenti (HT-04)
  - DEC-12 Hook non attivi nei thread di progetto: accettare il residuo o caricarli dall'ambiente cloud
  - DEC-13 pyright-lsp senza strumento LSP: revocare o tenere non collaudato
next_action: "Il titolare unisce la PR della fase B (solo con ci-ok verde). Poi (fase C) decide DEC-08…13; se autorizza DEC-11, una sessione con HCM_ALLOW_GOVERNANCE_EDIT=1 corregge HK-02, aggiunge il test e riesegue HT-04; infine firma H0 (docs/boot/BOOT-10-11_Smoke_Test_e_Checklist_H0.md)."
```

## Stato BOOT (piano snellito in 6 passi)

| Passo | Contenuto | Stato |
|---|---|---|
| 1 | BOOT-01 integrità baseline | PASS (19/19, anche in CI) |
| 2 | Ambiente + CLI | Sostituito dalla scelta delle sessioni cloud Claude Code (2026-12-02) |
| 3 | Repo e CI | PASS: PR #1 verde in CI. Branch protection assente (residuo HT-15) |
| 4 | Configurazione minima | PASS con residui: Rilievi 1 e 2 FAIL in fase B (BOOT-10-11, DEC-12/13) |
| 5 | Prova a secco difetto RLS | PASS: PR #2 rossa in CI e chiusa senza unire |
| 6 | Smoke test + firma H0 | Smoke test 5/6 PASS; fase B: HT-04 FAIL (DEC-11); firma del titolare NOT_RUN |

## Come riprendere
1. Leggi questo file, `docs/DECISIONI.md`, `docs/boot/BOOT-04-05-09_Repo_CI_Configurazione.md` e `docs/boot/BOOT-10-11_Smoke_Test_e_Checklist_H0.md`.
2. Controlla PR aperte e CI: `gh api repos/simonegaro32-art/hcm/pulls?state=open`.
3. Nessuna PR si unisce con `ci-ok` rosso. Il merge è del titolare.
