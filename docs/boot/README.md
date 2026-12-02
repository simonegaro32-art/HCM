# Bootstrap: dai 11 BOOT ai 6 passi

Il bootstrap segue il piano snellito ([DEC-02](../DECISIONI.md)). Stato corrente e prossima azione: [`HANDOFF.md`](../../HANDOFF.md).

| Passo | BOOT originali (HCM-16 §16.17) | Verbale | Stato |
|---|---|---|---|
| 1 Integrità baseline | BOOT-01 | Verificato da `scripts/check_baseline.sh` e dal job CI `baseline-integrity` | PASS (19/19) |
| 2 Ambiente + CLI | BOOT-02, BOOT-03 | Sostituito dalle sessioni cloud ([DEC-01](../DECISIONI.md)) | NOT_APPLICABLE |
| 3 Repo e CI | BOOT-04, BOOT-09 | [BOOT-04-05-09](BOOT-04-05-09_Repo_CI_Configurazione.md) | PASS; residuo HT-15 |
| 4 Configurazione minima | BOOT-05, BOOT-06, BOOT-07 | [BOOT-04-05-09](BOOT-04-05-09_Repo_CI_Configurazione.md) | PASS con residui (Rilievi 1 e 2) |
| 5 Prova a secco difetto RLS | BOOT-08, BOOT-09 | [BOOT-04-05-09](BOOT-04-05-09_Repo_CI_Configurazione.md) | PASS (PR #2 bloccata) |
| 6 Smoke test + H0 | BOOT-10, BOOT-11 | [BOOT-10-11](BOOT-10-11_Smoke_Test_e_Checklist_H0.md) | Smoke 5/6; fase B: residui FAIL; H0 NOT_RUN |

Fase B eseguita il 2026-12-02 (sezione "Fase B" di [BOOT-10-11](BOOT-10-11_Smoke_Test_e_Checklist_H0.md)):
Rilievo 1 FAIL nei thread di progetto (hook non caricati, ma corretti quando caricati), Rilievo 2 FAIL (LSP assente),
HT-04 FAIL (HK-02 blocca i worktree in `.claude/worktrees/`). Prima della firma H0 restano le decisioni aperte DEC-08…13
e la riesecuzione di HT-04 dopo la correzione di HK-02. La firma H0 sarà registrata in un verbale dedicato in questa cartella.
