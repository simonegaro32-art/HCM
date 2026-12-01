# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2026-12-02 (notte), sessione cloud Claude Code.

```yaml
work_key: BOOT-04/05/09 (passi 3-5 del piano snellito)
baseline_commit: null          # SHA del commit iniziale su main, da registrare dopo il primo push
branch: boot/harness-ci
worktree: null
requirements: []               # bootstrap: nessun REQ applicativo
acceptance: []
read_specs: [HCM-16 §16.3/16.5/16.7/16.8/16.9.1/16.13/16.14, HCM-07 DAT-003/DAT-019, HCM-04 SEC-POL-005]
implementation_state: IN_REVIEW
verification_state: NOT_RUN    # la CI su GitHub non è ancora girata
changed_files: []
last_verified_commit: null
checks:
  executed: [vedi docs/boot/BOOT-04-05-09_Repo_CI_Configurazione.md §Esiti locali]
  not_run: [CI GitHub Actions, osv-scanner (rete bloccata in locale), caricamento hook/plugin in una sessione Claude Code reale]
  failed: []
blocking_tbd: []
open_decisions:
  - Digest dell'immagine postgres:16 da fissare (residuo)
next_action: "Il titolare crea il repo privato vuoto simonegaro32-art/hcm e lo aggiunge al progetto; poi push di main e dei branch boot/harness-ci e boot/dryrun-rls-defect, apertura delle 2 PR e verifica che la CI blocchi la PR del difetto."
```

## Stato BOOT (piano snellito in 6 passi)

| Passo | Contenuto | Stato |
|---|---|---|
| 1 | BOOT-01 integrità baseline | PASS (hash 19/19, verificati anche in CI dal job baseline-integrity) |
| 2 | Ambiente + CLI | Sostituito dalla scelta delle sessioni cloud Claude Code (2026-12-02) |
| 3 | Repo e CI | IN_REVIEW — CI scritta e provata in locale; da eseguire su GitHub |
| 4 | Configurazione minima | IN_REVIEW — file creati, hook testati in locale; caricamento in sessione reale NOT_RUN |
| 5 | Prova a secco difetto RLS | IN_PROGRESS — difetto bloccato in locale; blocco in CI NOT_RUN |
| 6 | Smoke test + firma H0 | NOT_RUN — del titolare |

## Come riprendere
1. Leggi questo file e `docs/boot/BOOT-04-05-09_Repo_CI_Configurazione.md`.
2. Controlla PR aperte e CI: `gh api repos/simonegaro32-art/hcm/pulls?state=open`.
3. Nessuna PR si unisce con `ci-ok` rosso. Il merge è del titolare.
