# Bootstrap: dai 11 BOOT ai 6 passi

Il bootstrap segue il piano snellito ([DEC-02](../DECISIONI.md)). Stato corrente e prossima azione: [`HANDOFF.md`](../../HANDOFF.md).

| Passo | BOOT originali (HCM-16 §16.17) | Verbale | Stato |
|---|---|---|---|
| 1 Integrità baseline | BOOT-01 | Verificato da `scripts/check_baseline.sh` e dal job CI `baseline-integrity` | PASS (19/19) |
| 2 Ambiente + CLI | BOOT-02, BOOT-03 | Sostituito dalle sessioni cloud ([DEC-01](../DECISIONI.md)) | NOT_APPLICABLE |
| 3 Repo e CI | BOOT-04, BOOT-09 | [BOOT-04-05-09](BOOT-04-05-09_Repo_CI_Configurazione.md) | PASS; residuo HT-15 |
| 4 Configurazione minima | BOOT-05, BOOT-06, BOOT-07 | [BOOT-04-05-09](BOOT-04-05-09_Repo_CI_Configurazione.md) | PASS con residui (Rilievi 1 e 2) |
| 5 Prova a secco difetto RLS | BOOT-08, BOOT-09 | [BOOT-04-05-09](BOOT-04-05-09_Repo_CI_Configurazione.md) | PASS (PR #2 bloccata) |
| 6 Smoke test + H0 | BOOT-10, BOOT-11 | [BOOT-10-11](BOOT-10-11_Smoke_Test_e_Checklist_H0.md) | Smoke 5/6; HT-04 PASS dopo DEC-11; **H0 PASS** |

Fase B eseguita il 2026-12-02 (Rilievi 1 e 2 e HT-04 FAIL). Il titolare ha approvato DEC-11…13: HK-02 corretto, HT-04 ora PASS,
pyright-lsp revocato, hook nei thread accettati come residuo (sezioni "Fase B" e "Fase C" di [BOOT-10-11](BOOT-10-11_Smoke_Test_e_Checklist_H0.md)).
Il titolare ha deciso anche DEC-08…10: non restano decisioni aperte, manca solo la firma H0. Verbale di firma: [H0_Verbale_Firma.md](H0_Verbale_Firma.md): **H0 PASS**, firmato dal titolare il 2026-12-02.
